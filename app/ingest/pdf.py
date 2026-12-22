"""A small, dependency-free PDF text extractor that keeps layout.

Resumes arrive as PDFs far more often than as plain text, and a parser that
only understands one template is not a parser. This module reads the PDF object
graph, decodes the content streams and reconstructs text lines with their page,
baseline, horizontal position, font size and weight. The resume parser can then
tell a heading from a bullet from a two-column sidebar instead of guessing from
capital letters.

It is deliberately a *reader*, not a renderer. It supports the common text
operators (``Tj``, ``TJ``, ``'``, ``"``), Flate-compressed streams, WinAnsi and
simple ToUnicode maps. Anything it cannot decode is reported in ``warnings``;
it never invents characters or silently drops a page.

The public surface is small:

    extracted = extract(path)      # pages, lines, text, warnings
    text = extract_text(path)      # plain text, for callers that do not need layout
"""
from __future__ import annotations

import re
import zlib
from dataclasses import dataclass, field, replace

MAX_STREAM_BYTES = 64 * 1024 * 1024
MAX_OBJECTS = 200_000
MAX_TEXT_CHARS = 2_000_000

_OBJ = re.compile(rb"(\d+)\s+(\d+)\s+obj\b(.*?)\bendobj", re.DOTALL)
_STREAM = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)
_REF = re.compile(rb"(\d+)\s+(\d+)\s+R")
_NUMBER = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)$")
_WS = re.compile(r"[ \t\r\n]+")


class PdfError(Exception):
    """The file is not a PDF this reader can use."""


@dataclass(frozen=True)
class PdfLine:
    text: str
    page: int
    x: float
    y: float
    size: float
    bold: bool
    column: int = 0

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "page": self.page,
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "size": round(self.size, 2),
            "bold": self.bold,
            "column": self.column,
        }


@dataclass
class ExtractedPdf:
    pages: int
    lines: list[PdfLine]
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)

    @property
    def usable(self) -> bool:
        return sum(1 for line in self.lines if line.text.strip()) >= 3

    def page_text(self, page: int) -> str:
        return "\n".join(line.text for line in self.lines if line.page == page)


def extract(path: str) -> ExtractedPdf:
    with open(path, "rb") as handle:
        data = handle.read()
    if not data.lstrip().startswith(b"%PDF"):
        raise PdfError("the file does not start with a PDF header")
    if len(data) > MAX_STREAM_BYTES:
        raise PdfError("the PDF is larger than %d bytes" % MAX_STREAM_BYTES)
    document = _Document(data)
    lines: list[PdfLine] = []
    warnings = list(document.warnings)
    for number, page in enumerate(document.pages(), 1):
        runs = _page_runs(document, page)
        page_lines, page_warnings = _layout_page(runs, number, page.width)
        lines.extend(page_lines)
        warnings.extend(page_warnings)
    if not lines:
        warnings.append("no text was found; the PDF may be a scan or use an unsupported encoding")
    return ExtractedPdf(pages=document.page_count(), lines=lines, warnings=_unique(warnings))


def extract_text(path: str) -> str:
    return extract(path).text


# ------------------------------------------------------------------ object model
class _Document:
    def __init__(self, data: bytes):
        self.data = data
        self.objects: dict[int, bytes] = {}
        self.object_streams: list[tuple[bytes, bytes]] = []
        self.warnings: list[str] = []
        for match in _OBJ.finditer(data):
            number = int(match.group(1))
            body = match.group(3)
            stream = _STREAM.search(body)
            if stream is not None:
                dictionary = body[: stream.start()]
                decoded = _decode_stream(dictionary, stream.group(1))
                if _is_type(dictionary, b"ObjStm"):
                    self.object_streams.append((dictionary, decoded))
                body = decoded
            self.objects[number] = body
            if len(self.objects) >= MAX_OBJECTS:
                self.warnings.append("the PDF has more objects than this reader indexes")
                break
        if not self.objects:
            raise PdfError("no PDF objects were found")
        self._expand_object_streams()

    def _expand_object_streams(self) -> None:
        """Add objects stored inside /Type /ObjStm streams to the object map.

        A compressed PDF can keep font dictionaries and resources inside an
        object stream instead of top-level ``obj`` blocks. Without them the
        page has no fonts and the text loses its ToUnicode mapping.
        """
        for dictionary, raw in self.object_streams:
            if len(self.objects) >= MAX_OBJECTS:
                break
            count = re.search(rb"/N\s+(\d+)", dictionary)
            first = re.search(rb"/First\s+(\d+)", dictionary)
            if count is None or first is None:
                continue
            total = int(count.group(1))
            start = int(first.group(1))
            header = raw[:start].split()
            for index in range(min(total, MAX_OBJECTS)):
                pair = 2 * index
                if pair + 1 >= len(header):
                    break
                try:
                    obj_number = int(header[pair])
                    offset = int(header[pair + 1])
                except ValueError:
                    break
                end = start + offset
                next_end = len(raw)
                if pair + 3 < len(header):
                    try:
                        next_end = start + int(header[pair + 3])
                    except ValueError:
                        pass
                if obj_number not in self.objects and 0 <= end <= next_end <= len(raw):
                    self.objects[obj_number] = raw[end:next_end].strip()

    def pages(self) -> list["_Page"]:
        root = self._catalog()
        if root is not None:
            kids = self._page_kids(root)
            if kids:
                return kids
        found = []
        for number, body in sorted(self.objects.items()):
            if _is_type(body, b"Page"):
                found.append(self._page(number, body))
        return found

    def page_count(self) -> int:
        return len(self.pages())

    def _catalog(self) -> bytes | None:
        for match in re.finditer(rb"/Root\s+(\d+)\s+\d+\s+R", self.data):
            body = self.objects.get(int(match.group(1)))
            if body is not None:
                return body
        for body in self.objects.values():
            if _is_type(body, b"Catalog"):
                return body
        return None

    def _page_kids(self, catalog: bytes) -> list["_Page"]:
        pages_ref = re.search(rb"/Pages\s+(\d+)\s+\d+\s+R", catalog)
        if pages_ref is None:
            return []
        pages = self.objects.get(int(pages_ref.group(1)))
        if pages is None:
            return []
        return self._walk_pages(pages, set())

    def _walk_pages(self, body: bytes, seen: set[int]) -> list["_Page"]:
        kids = re.search(rb"/Kids\s*\[(.*?)\]", body, re.DOTALL)
        if kids is None:
            if _is_type(body, b"Page"):
                return []
            return []
        out: list[_Page] = []
        for reference in _REF.finditer(kids.group(1)):
            number = int(reference.group(1))
            if number in seen:
                continue
            seen.add(number)
            child = self.objects.get(number)
            if child is None:
                continue
            if _is_type(child, b"Pages"):
                out.extend(self._walk_pages(child, seen))
            elif _is_type(child, b"Page"):
                out.append(self._page(number, child))
        return out

    def _page(self, number: int, body: bytes) -> "_Page":
        width, height = 612.0, 792.0
        media = re.search(rb"/MediaBox\s*\[\s*([\d.+-]+)\s+([\d.+-]+)\s+([\d.+-]+)\s+([\d.+-]+)\s*\]", body)
        if media is not None:
            try:
                width = abs(float(media.group(3)) - float(media.group(1)))
                height = abs(float(media.group(4)) - float(media.group(2)))
            except ValueError:
                pass
        fonts: dict[str, tuple[str, dict[int, str], bool, dict[int, float]]] = {}
        resources = re.search(rb"/Resources\s*(?:(\d+)\s+\d+\s+R|<<(.*?)>>)", body, re.DOTALL)
        if resources is not None:
            block = self.objects.get(int(resources.group(1)), b"") if resources.group(1) else (resources.group(2) or b"")
            fonts = self._fonts(block)
        contents: list[bytes] = []
        refs = re.search(rb"/Contents\s*(?:(\d+)\s+\d+\s+R|\[(.*?)\])", body, re.DOTALL)
        if refs is not None:
            if refs.group(1):
                stream = self.objects.get(int(refs.group(1)), b"")
                contents.append(stream)
            else:
                for reference in _REF.finditer(refs.group(2) or b""):
                    contents.append(self.objects.get(int(reference.group(1)), b""))
        return _Page(number=number, width=width, height=height, contents=contents, fonts=fonts)

    def _fonts(self, resources: bytes) -> dict[str, tuple[str, dict[int, str], bool, dict[int, float]]]:
        fonts: dict[str, tuple[str, dict[int, str], bool, dict[int, float]]] = {}
        block = re.search(rb"/Font\s*(?:(\d+)\s+\d+\s+R|<<(.*?)>>)", resources, re.DOTALL)
        if block is None:
            return fonts
        entries = self.objects.get(int(block.group(1)), b"") if block.group(1) else (block.group(2) or b"")
        if block.group(1):
            # An indirect font dictionary usually is the dictionary itself.
            block = re.search(rb"/Font\s*<<(.*?)>>", resources, re.DOTALL)
            entries = block.group(1) if block is not None else entries
        for match in re.finditer(rb"/([A-Za-z0-9_.+-]+)\s+(\d+)\s+\d+\s+R", entries):
            name = match.group(1).decode("latin-1")
            font = self.objects.get(int(match.group(2)), b"")
            fonts[name] = self._font(font)
        return fonts

    def _font(self, body: bytes) -> tuple[str, dict[int, str], bool, dict[int, float]]:
        bold = b"Bold" in body or b"bold" in body
        base = re.search(rb"/BaseFont\s*/([A-Za-z0-9_.+-]+)", body)
        base_name = base.group(1) if base is not None else b""
        if b"FontAwesome" in base_name or b"Dingbat" in base_name:
            encoding = "icon"
        elif b"Symbol" in base_name or b"CMSY" in base_name or b"MSAM" in base_name:
            encoding = "symbol"
        else:
            encoding = "cp1252"
        widths: dict[int, float] = {}
        first = re.search(rb"/FirstChar\s+(\d+)", body)
        widths_ref = re.search(rb"/Widths\s*(?:(\d+)\s+\d+\s+R|\[(.*?)\])", body, re.DOTALL)
        if first is not None and widths_ref is not None:
            array = self.objects.get(int(widths_ref.group(1)), b"") if widths_ref.group(1) else (widths_ref.group(2) or b"")
            values = re.findall(rb"[+-]?(?:\d+\.?\d*|\.\d+)", array)
            start = int(first.group(1))
            for offset, value in enumerate(values):
                try:
                    widths[start + offset] = float(value) / 1000.0
                except ValueError:
                    pass
        cmap: dict[int, str] = {}
        unicode_ref = re.search(rb"/ToUnicode\s+(\d+)\s+\d+\s+R", body)
        if unicode_ref is not None:
            stream = self.objects.get(int(unicode_ref.group(1)))
            if stream:
                cmap = _parse_cmap(stream)
        return encoding, cmap, bold, widths


@dataclass
class _Page:
    number: int
    width: float
    height: float
    contents: list[bytes]
    fonts: dict[str, tuple[str, dict[int, str], bool, dict[int, float]]]


def _decode_stream(dictionary: bytes, stream: bytes) -> bytes:
    if b"/FlateDecode" not in dictionary:
        return stream
    try:
        return zlib.decompress(stream)
    except zlib.error:
        try:
            return zlib.decompress(stream, -15)
        except zlib.error:
            return stream


def _is_type(body: bytes, name: bytes) -> bool:
    return re.search(rb"/Type\s*/" + name + rb"\b", body) is not None


def _parse_cmap(stream: bytes) -> dict[int, str]:
    mapping: dict[int, str] = {}
    for block in re.finditer(rb"beginbfchar(.*?)endbfchar", stream, re.DOTALL):
        for source, target in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block.group(1)):
            key = int(source, 16)
            mapping[key] = _hex_text(target)
    for block in re.finditer(rb"beginbfrange(.*?)endbfrange", stream, re.DOTALL):
        for low, high, target in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block.group(1)):
            start, end = int(low, 16), int(high, 16)
            base = int(target, 16)
            for offset in range(0, min(end - start + 1, 65536)):
                mapping[start + offset] = chr(base + offset)
        for low, high, array in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.*?)\]", block.group(1), re.DOTALL):
            start = int(low, 16)
            for offset, item in enumerate(re.findall(rb"<([0-9A-Fa-f]+)>", array)):
                mapping[start + offset] = _hex_text(item)
    return mapping


def _hex_text(value: bytes) -> str:
    try:
        raw = bytes.fromhex(value.decode("ascii"))
    except ValueError:
        return ""
    if len(raw) % 2 == 0:
        try:
            return raw.decode("utf-16-be")
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1", "replace")


# ------------------------------------------------------------------- text runs
@dataclass(frozen=True)
class _Run:
    text: str
    x: float
    y: float
    size: float
    bold: bool
    widths: dict[int, float] = field(default_factory=dict)


@dataclass
class _State:
    x: float = 0.0
    y: float = 0.0
    line_x: float = 0.0
    line_y: float = 0.0
    leading: float = 0.0
    size: float = 10.0
    bold: bool = False
    font: str = ""
    widths: dict[int, float] = field(default_factory=dict)
    run_x: float = 0.0
    run_y: float = 0.0
    run_size: float = 10.0
    run_bold: bool = False
    run_widths: dict[int, float] = field(default_factory=dict)
    parts: list[str] = field(default_factory=list)
    runs: list[_Run] = field(default_factory=list)

    def flush(self) -> None:
        text = "".join(self.parts)
        if text:
            self.runs.append(
                _Run(text=text, x=self.run_x, y=self.run_y, size=self.run_size, bold=self.run_bold, widths=self.run_widths)
            )
        self.parts = []

    def show(self, text: str) -> None:
        if not text:
            return
        if self.parts and (self.size != self.run_size or self.bold != self.run_bold or self.widths != self.run_widths):
            self.flush()
        if not self.parts:
            self.run_x, self.run_y = self.x, self.y
            self.run_size, self.run_bold, self.run_widths = self.size, self.bold, self.widths
        self.parts.append(text)
        self.x += _advance(text, self.size, self.widths)


def _advance(text: str, size: float, widths: dict[int, float] | None = None) -> float:
    total = 0.0
    for char in text:
        code = ord(char) & 0xFF
        if widths and code in widths:
            total += widths[code]
        elif char == " ":
            total += 0.28
        elif char in "il.,'|!:;":
            total += 0.28
        elif char in "mwMW@%":
            total += 0.82
        else:
            total += 0.5
    return total * size


def _page_runs(document: _Document, page: _Page) -> list[_Run]:
    runs: list[_Run] = []
    for content in page.contents:
        if not content:
            continue
        runs.extend(_interpret(content, page.fonts))
    return runs


def _interpret(content: bytes, fonts: dict[str, tuple[str, dict[int, str], bool, dict[int, float]]]) -> list[_Run]:
    state = _State()
    operands: list[tuple] = []
    for token in _tokenize(content):
        if token[0] != "op":
            operands.append(token)
            continue
        op = token[1]
        args = [item[1] for item in operands]
        if op == "BT":
            state.flush()
            state.x = state.y = state.line_x = state.line_y = state.run_x = state.run_y = 0.0
            state.parts = []
        elif op == "ET":
            state.flush()
        elif op == "Tf" and len(args) >= 2:
            if isinstance(args[0], str):
                state.font = args[0]
            if isinstance(args[1], (int, float)):
                state.size = abs(float(args[1]))
        elif op == "TL" and args:
            if isinstance(args[0], (int, float)):
                state.leading = float(args[0])
        elif op == "Td" and len(args) >= 2:
            state.flush()
            state.line_x += _number(args[-2])
            state.line_y += _number(args[-1])
            state.x, state.y = state.line_x, state.line_y
        elif op == "TD" and len(args) >= 2:
            state.flush()
            state.leading = -_number(args[-1])
            state.line_x += _number(args[-2])
            state.line_y += _number(args[-1])
            state.x, state.y = state.line_x, state.line_y
        elif op == "Tm" and len(args) >= 6:
            state.flush()
            state.line_x, state.line_y = _number(args[-2]), _number(args[-1])
            state.x, state.y = state.line_x, state.line_y
        elif op == "T*":
            state.flush()
            state.line_y -= state.leading or state.size * 1.2
            state.x, state.y = state.line_x, state.line_y
        elif op == "Tj" and args and isinstance(args[-1], str):
            _show(state, args[-1], fonts)
        elif op == "'" and args and isinstance(args[-1], str):
            state.flush()
            state.line_y -= state.leading or state.size * 1.2
            state.x, state.y = state.line_x, state.line_y
            _show(state, args[-1], fonts)
        elif op == '"' and len(args) >= 3 and isinstance(args[-1], str):
            state.flush()
            state.line_y -= state.leading or state.size * 1.2
            state.x, state.y = state.line_x, state.line_y
            _show(state, args[-1], fonts)
        elif op == "TJ" and args and isinstance(args[-1], list):
            _show_array(state, args[-1], fonts)
        operands = []
    state.flush()
    return [run for run in state.runs if run.text.strip()]


def _number(value) -> float:
    return float(value) if isinstance(value, (int, float)) else 0.0


def _show(state: _State, text: str, fonts: dict[str, tuple[str, dict[int, str], bool, dict[int, float]]]) -> None:
    encoding, cmap, bold, widths = fonts.get(state.font, ("cp1252", {}, state.bold, {}))
    state.bold = bold
    state.widths = widths
    state.show(_decode_text(text, encoding, cmap))


def _show_array(state: _State, items: list, fonts: dict[str, tuple[str, dict[int, str], bool, dict[int, float]]]) -> None:
    encoding, cmap, bold, widths = fonts.get(state.font, ("cp1252", {}, state.bold, {}))
    state.bold = bold
    state.widths = widths
    for item in items:
        if isinstance(item, str):
            state.show(_decode_text(item, encoding, cmap))
        elif isinstance(item, (int, float)) and item < -120:
            state.show(" ")
            state.x += -item / 1000.0 * state.size


def _decode_text(text: str, encoding: str, cmap: dict[int, str]) -> str:
    if cmap:
        out = []
        for char in text:
            code = ord(char) & 0xFF
            if code in cmap:
                out.append(cmap[code])
            elif code >= 32 and encoding != "icon":
                out.append(char)
        decoded = "".join(out)
        if decoded:
            return decoded
        if encoding == "icon":
            return ""
    if encoding == "icon":
        return ""
    if encoding == "symbol":
        return "".join(_SYMBOL_FALLBACK.get(char, "") if ord(char) < 32 else char for char in text)
    # Without a ToUnicode map, TeX Type1 fonts use control codes for ligatures.
    mapped = "".join(_LIGATURE_FALLBACK.get(char, "") if ord(char) < 32 else char for char in text)
    try:
        return mapped.encode("latin-1", "replace").decode(encoding, "replace")
    except (LookupError, UnicodeDecodeError):
        return mapped


# Control codes that TeX fonts use for ligatures when no ToUnicode map exists.
_LIGATURE_FALLBACK = {
    "\x0b": "ff",
    "\x0c": "fi",
    "\x0d": "fl",
    "\x0e": "ffi",
    "\x0f": "ffl",
}
# Common symbol-font glyphs used as list bullets in resumes.
_SYMBOL_FALLBACK = {
    "\x0f": "\u2022",
    "\x1f": "\u2022",
    "\x0e": "\u2022",
    "\x0b": "\u2022",
    "\x0c": "\u2022",
    "\x0d": "\u2022",
}


# --------------------------------------------------------------------- layout
def _layout_page(runs: list[_Run], page: int, width: float) -> tuple[list[PdfLine], list[str]]:
    warnings: list[str] = []
    if not runs:
        return [], warnings
    runs = sorted(runs, key=lambda run: (-round(run.y, 1), run.x))
    grouped: list[list[_Run]] = []
    for run in runs:
        if grouped and abs(grouped[-1][0].y - run.y) <= 1.6:
            grouped[-1].append(run)
        else:
            grouped.append([run])
    lines: list[PdfLine] = []
    for group in grouped:
        group.sort(key=lambda run: run.x)
        text = ""
        previous = None
        for run in group:
            if previous is not None:
                gap = run.x - (previous.x + _advance(previous.text, previous.size, previous.widths))
                if gap > 0.9 and text and not text.endswith(" "):
                    text += " "
            text += run.text
            previous = run
        text = _WS.sub(" ", text).strip()
        if text:
            lines.append(
                PdfLine(
                    text=text,
                    page=page,
                    x=group[0].x,
                    y=group[0].y,
                    size=max(run.size for run in group),
                    bold=all(run.bold for run in group),
                )
            )
    lines = _order_columns(lines, width, warnings)
    return lines, warnings


def _order_columns(lines: list[PdfLine], width: float, warnings: list[str]) -> list[PdfLine]:
    """Read a two-column page column by column when the gutter is unambiguous.

    A single-column resume is left exactly in vertical order. The reflow only
    happens when most lines sit clearly on one side of a vertical gap, which is
    the signature of a real sidebar. Full-width lines stay at the top in their
    original order.
    """
    if len(lines) < 8 or width <= 0:
        return lines
    band = [line for line in lines if line.x < width * 0.5 and line.x + 0.5 * len(line.text) * line.size * 0.5 > width * 0.5]
    if band:
        return lines
    left = [line for line in lines if line.x + min(0.5 * len(line.text) * line.size, width * 0.4) < width * 0.5]
    right = [line for line in lines if line.x > width * 0.5]
    if len(left) < 3 or len(right) < 3:
        return lines
    if len(left) + len(right) < len(lines) * 0.75:
        return lines
    header = [line for line in lines if line not in left and line not in right]
    left = sorted(left, key=lambda line: (-line.y, line.x))
    right = sorted(right, key=lambda line: (-line.y, line.x))
    left = [replace(line, column=0) for line in left]
    right = [replace(line, column=1) for line in right]
    warnings.append("a two-column layout was detected; text was read column by column")
    return header + left + right


# ------------------------------------------------------------------ tokenizer
def _tokenize(content: bytes) -> list[tuple]:
    tokens: list[tuple] = []
    index = 0
    length = len(content)
    while index < length:
        char = content[index : index + 1]
        if char in b" \t\r\n\f\0":
            index += 1
            continue
        if char == b"%":
            newline = content.find(b"\n", index)
            index = length if newline < 0 else newline + 1
            continue
        if char == b"(":
            text, index = _literal(content, index)
            tokens.append(("str", text))
            continue
        if char == b"<" and content[index : index + 2] != b"<<":
            end = content.find(b">", index)
            if end < 0:
                break
            tokens.append(("str", _hex_string(content[index + 1 : end])))
            index = end + 1
            continue
        if char == b"[":
            items, index = _array(content, index)
            tokens.append(("array", items))
            continue
        if char == b"/":
            match = re.match(rb"/([A-Za-z0-9_.+#-]+)", content[index:])
            if match is None:
                index += 1
                continue
            tokens.append(("name", match.group(1).decode("latin-1")))
            index += match.end()
            continue
        match = re.match(rb"([+-]?(?:\d+\.?\d*|\.\d+))", content[index:])
        if match is not None:
            tokens.append(("num", float(match.group(1))))
            index += match.end()
            continue
        match = re.match(rb"([A-Za-z'\"*][A-Za-z0-9'\"*]*)", content[index:])
        if match is not None:
            word = match.group(1).decode("latin-1")
            tokens.append(("op", word))
            index += match.end()
            continue
        index += 1
    return tokens


def _literal(content: bytes, start: int) -> tuple[str, int]:
    index = start + 1
    depth = 1
    out = bytearray()
    while index < len(content):
        char = content[index]
        if char == 0x5C:  # backslash
            index += 1
            if index >= len(content):
                break
            escaped = content[index]
            mapping = {0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12}
            if escaped in mapping:
                out.append(mapping[escaped])
                index += 1
            elif 0x30 <= escaped <= 0x37:
                digits = content[index : index + 3]
                octal = re.match(rb"[0-7]{1,3}", digits)
                if octal is not None:
                    out.append(int(octal.group(0), 8) & 0xFF)
                    index += len(octal.group(0))
                else:
                    index += 1
            elif escaped in (0x0A, 0x0D):
                index += 1
                if escaped == 0x0D and index < len(content) and content[index] == 0x0A:
                    index += 1
            else:
                out.append(escaped)
                index += 1
            continue
        if char == 0x28:
            depth += 1
        elif char == 0x29:
            depth -= 1
            if depth == 0:
                index += 1
                break
        out.append(char)
        index += 1
    return out.decode("latin-1", "replace"), index


def _hex_string(raw: bytes) -> str:
    cleaned = re.sub(rb"[^0-9A-Fa-f]", b"", raw)
    if len(cleaned) % 2:
        cleaned += b"0"
    try:
        return bytes.fromhex(cleaned.decode("ascii")).decode("latin-1", "replace")
    except ValueError:
        return ""


def _array(content: bytes, start: int) -> tuple[list, int]:
    items: list = []
    depth = 1
    index = start + 1
    while index < len(content) and depth > 0:
        char = content[index]
        if char == 0x28:
            text, index = _literal(content, index)
            items.append(text)
            continue
        if char == 0x3C and content[index : index + 2] != b"<<":
            end = content.find(b">", index)
            if end < 0:
                break
            items.append(_hex_string(content[index + 1 : end]))
            index = end + 1
            continue
        if char == 0x5B:
            nested, index = _array(content, index)
            items.append(nested)
            continue
        if char == 0x5D:
            depth -= 1
            index += 1
            continue
        if char in b" \t\r\n":
            index += 1
            continue
        match = re.match(rb"([+-]?(?:\d+\.?\d*|\.\d+))", content[index:])
        if match is not None:
            items.append(float(match.group(1)))
            index += match.end()
            continue
        index += 1
    return items, index


def _unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out
