"""A small, dependency-free PDF text extractor that keeps layout.

Resumes arrive as PDFs far more often than as plain text, and a parser that
only understands one template is not a parser. This module reads the PDF object
graph, decodes the content streams and reconstructs text lines with their page,
baseline, horizontal position, font size and weight. The resume parser can then
tell a heading from a bullet from a two-column sidebar instead of guessing from
capital letters.

It is deliberately a *reader*, not a renderer. It supports the common text
operators (``Tj``, ``TJ``, ``'``, ``"``), Flate-compressed streams, WinAnsi,
single-byte ToUnicode maps and two-byte Type0/Identity-H CMaps with CID
``/W`` widths. Anything it cannot decode is reported in ``warnings``; it never
invents characters or silently drops a page.

The public surface is small:

    extracted = extract(path)      # pages, lines, text, warnings
    text = extract_text(path)      # plain text, for callers that do not need layout
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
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


@dataclass(frozen=True)
class PdfLink:
    """A clickable link annotation on a page.

    Resumes often print only a label such as "Code" or "Website" and keep the
    real URL in a PDF link annotation. The extractor keeps the rectangle so a
    caller can attach the URL to the text line that carries the label.
    """

    url: str
    page: int
    x0: float
    y0: float
    x1: float
    y1: float

    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "page": self.page,
            "x0": round(self.x0, 2),
            "y0": round(self.y0, 2),
            "x1": round(self.x1, 2),
            "y1": round(self.y1, 2),
        }


@dataclass
class ExtractedPdf:
    pages: int
    lines: list[PdfLine]
    warnings: list[str] = field(default_factory=list)
    links: list[PdfLink] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)

    @property
    def usable(self) -> bool:
        return sum(1 for line in self.lines if line.text.strip()) >= 3

    def page_text(self, page: int) -> str:
        return "\n".join(line.text for line in self.lines if line.page == page)


def extract(path: str, ocr: bool | None = None) -> ExtractedPdf:
    with open(path, "rb") as handle:
        data = handle.read()
    if not data.lstrip().startswith(b"%PDF"):
        raise PdfError("the file does not start with a PDF header")
    if len(data) > MAX_STREAM_BYTES:
        raise PdfError("the PDF is larger than %d bytes" % MAX_STREAM_BYTES)
    document = _Document(data)
    lines: list[PdfLine] = []
    links: list[PdfLink] = []
    warnings = list(document.warnings)
    page_count = document.page_count()
    use_ocr = _ocr_enabled() if ocr is None else bool(ocr)
    dropped_pages: list[int] = []
    empty_pages: list[int] = []
    for number, page in enumerate(document.pages(), 1):
        runs = _page_runs(document, page)
        page_lines, page_warnings = _layout_page(runs, number, page.width)
        kept = [line for line in page_lines if not _line_looks_corrupt(line.text)]
        corrupt = len(page_lines) - len(kept)
        if corrupt:
            dropped_pages.append(number)
            # When a page's font has no ToUnicode map (or a scan's OCR layer is
            # garbage), most of its lines decode to symbol salad and a few
            # fragments survive. Those fragments are not a partial resume: drop
            # the whole page and let OCR or a manual page range/review handle
            # it, rather than inventing a name and claims from the scraps.
            if corrupt >= 3 and corrupt >= len(page_lines) * 0.25:
                kept = []
                warnings.append(
                    "page %d dropped undecodable text instead of guessing at the claims" % number
                )
            else:
                warnings.append(
                    "page %d: dropped %d undecodable text line(s) instead of guessing at the claims"
                    % (number, corrupt)
                )
        if not kept:
            empty_pages.append(number)
            if use_ocr:
                recovered, note = _ocr_page(path, number)
                if recovered:
                    kept = recovered
                    warnings.append(
                        "page %d was read by local OCR (%d text line(s)); check the quotes against the scan"
                        % (number, len(recovered))
                    )
                elif note:
                    warnings.append("page %d could not be read by OCR: %s" % (number, note))
        if not kept:
            # Page-scoped warnings are worded so a caller that selects a page
            # range can drop the warnings belonging to pages it did not use.
            if use_ocr:
                warnings.append(
                    "page %d had no decodable text and no OCR text was recovered" % number
                )
            else:
                warnings.append(
                    "page %d had no decodable text (an image-only scan or a PDF font without a ToUnicode map); "
                    "give a text copy, a manual page range or review file, or set INTERVIEW_OCR=1 where Tesseract "
                    "and Poppler are installed" % number
                )
        lines.extend(kept)
        links.extend(replace(link, page=number) for link in page.links)
        warnings.extend(page_warnings)
    if not lines:
        warnings.append("no text was found; the PDF may be a scan or use an unsupported encoding")
    return ExtractedPdf(pages=page_count, lines=lines, warnings=_unique(warnings), links=links)


# Characters that show up in runs from a symbol or subset font that has no
# ToUnicode map. Normal prose in any script does not contain them in clusters.
_MOJIBAKE = set("\ufffd\u203a\u0152\u0178\u0161\u00b5\u00c7\u00cc\u00cd\u00ce\u00c0\u00c1\u00c2\u00c3\u00c5\u00e3\u00e2\u00c6\u00b8")


def _line_looks_corrupt(text: str) -> bool:
    stripped = (text or "").strip()
    if not stripped:
        return False
    if "\ufffd" in stripped:
        return True
    letters = sum(1 for char in stripped if char.isalpha())
    if letters < 4:
        return False
    odd = sum(1 for char in stripped if char in _MOJIBAKE)
    if odd >= 3 and odd / max(1, letters) > 0.12:
        return True
    # Words made of mixed symbol clusters ("u.�Zoo›Pu]oX}u") have almost no
    # normal alphabetic runs. A word is suspect only when it contains a
    # mojibake character, so e-mail addresses, pipes and phone numbers in a
    # contact line never count against it.
    words = stripped.split()
    bad = sum(1 for word in words if any(char in _MOJIBAKE for char in word))
    if len(words) >= 3 and bad / len(words) >= 0.45:
        return True
    return False


def _ocr_enabled() -> bool:
    return os.environ.get("INTERVIEW_OCR", "").strip().lower() in ("1", "true", "yes", "auto")


def _ocr_page(path: str, number: int) -> tuple[list["PdfLine"], str]:
    """Read one page with local Tesseract, if both Tesseract and Poppler exist.

    OCR is opt-in (``INTERVIEW_OCR=1``) because it is slow and its output is a
    guess about the scan. Every OCR line carries page geometry and a warning
    tells the reader to check quotes against the original.
    """
    pdftoppm = shutil.which("pdftoppm")
    tesseract = shutil.which("tesseract")
    if not pdftoppm or not tesseract:
        missing = "Poppler (pdftoppm)" if not pdftoppm else "Tesseract"
        return [], "%s is not installed" % missing
    with tempfile.TemporaryDirectory(prefix="interview-ocr-") as folder:
        prefix = os.path.join(folder, "page")
        try:
            subprocess.run(
                [pdftoppm, "-f", str(number), "-l", str(number), "-r", "200", "-png", "-singlefile", path, prefix],
                check=True,
                capture_output=True,
                timeout=120,
            )
            image = prefix + ".png"
            if not os.path.exists(image):
                return [], "the page could not be rendered"
            result = subprocess.run(
                [tesseract, image, "stdout", "--psm", "3", "-l", os.environ.get("INTERVIEW_OCR_LANG", "eng")],
                check=True,
                capture_output=True,
                timeout=180,
            )
        except (OSError, subprocess.SubprocessError) as error:
            return [], str(error)
    text = result.stdout.decode("utf-8", "replace")
    out: list[PdfLine] = []
    for index, raw in enumerate(text.splitlines()):
        cleaned = _WS.sub(" ", raw).strip()
        if cleaned:
            # OCR has no reliable geometry or font size; use the reading order
            # and a neutral body size so headings are judged by their text.
            out.append(
                PdfLine(
                    text=cleaned,
                    page=number,
                    x=0.0,
                    y=float(-index * 12),
                    size=10.0,
                    bold=False,
                )
            )
    return out, ""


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
        fonts: dict[str, _Font] = {}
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
        return _Page(
            number=number,
            width=width,
            height=height,
            contents=contents,
            fonts=fonts,
            links=self._page_links(number, body),
        )

    def _page_links(self, number: int, body: bytes) -> list[PdfLink]:
        """Resolve /Link annotations on a page that carry an /URI action."""
        annots = re.search(rb"/Annots\s*(?:(\d+)\s+\d+\s+R|\[(.*?)\])", body, re.DOTALL)
        if annots is None:
            return []
        if annots.group(1):
            block = self.objects.get(int(annots.group(1)), b"")
        else:
            block = annots.group(2) or b""
        out: list[PdfLink] = []
        entries: list[bytes] = []
        for reference in _REF.finditer(block):
            target = self.objects.get(int(reference.group(1)))
            if target:
                entries.append(target)
        if not entries and block:
            # A direct annotation dictionary in the /Annots array.
            entries.append(block)
        for target in entries:
            if b"/Subtype" not in target or b"/Link" not in target:
                continue
            rect = re.search(
                rb"/Rect\s*\[\s*([+-]?(?:\d+\.?\d*|\.\d+))\s+([+-]?(?:\d+\.?\d*|\.\d+))\s+"
                rb"([+-]?(?:\d+\.?\d*|\.\d+))\s+([+-]?(?:\d+\.?\d*|\.\d+))\s*\]",
                target,
            )
            if rect is None:
                continue
            try:
                x0, y0, x1, y1 = (float(rect.group(index)) for index in range(1, 5))
            except ValueError:
                continue
            url = _annotation_uri(target)
            if not url:
                continue
            out.append(
                PdfLink(
                    url=url,
                    page=number,
                    x0=min(x0, x1),
                    y0=min(y0, y1),
                    x1=max(x0, x1),
                    y1=max(y0, y1),
                )
            )
        return out

    def _fonts(self, resources: bytes) -> dict[str, "_Font"]:
        fonts: dict[str, _Font] = {}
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

    def _font(self, body: bytes) -> "_Font":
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
        widths.update(self._cid_widths(body))
        code_bytes = 2 if re.search(rb"/Subtype\s*/Type0\b", body) else 1
        cmap: dict[int, str] = {}
        unicode_ref = re.search(rb"/ToUnicode\s+(\d+)\s+\d+\s+R", body)
        if unicode_ref is not None:
            stream = self.objects.get(int(unicode_ref.group(1)))
            if stream:
                cmap, codespace = _parse_cmap_with_codespace(stream)
                if codespace:
                    code_bytes = codespace
        if cmap and max(cmap) > 0xFF:
            code_bytes = 2
        if encoding in ("icon", "symbol"):
            code_bytes = 1
        return _Font(encoding=encoding, cmap=cmap, bold=bold, widths=widths, code_bytes=code_bytes)

    def _cid_widths(self, body: bytes) -> dict[int, float]:
        """Widths from a Type0 font's ``/W`` array, in text-space units."""
        match = re.search(rb"/W\s*(?:(\d+)\s+\d+\s+R|\[(.*?)\])", body, re.DOTALL)
        if match is None:
            return {}
        raw = self.objects.get(int(match.group(1)), b"") if match.group(1) else (match.group(2) or b"")
        tokens = re.findall(rb"\[|\]|[+-]?(?:\d+\.?\d*|\.\d+)", raw)
        widths: dict[int, float] = {}
        index = 0
        while index < len(tokens):
            token = tokens[index]
            if token in (b"[", b"]"):
                index += 1
                continue
            try:
                first = int(float(token))
            except ValueError:
                index += 1
                continue
            if index + 1 < len(tokens) and tokens[index + 1] == b"[":
                code = first
                index += 2
                while index < len(tokens) and tokens[index] != b"]":
                    try:
                        widths[code] = float(tokens[index]) / 1000.0
                    except ValueError:
                        pass
                    code += 1
                    index += 1
                index += 1
                continue
            if index + 2 < len(tokens):
                try:
                    last = int(float(tokens[index + 1]))
                    value = float(tokens[index + 2]) / 1000.0
                except ValueError:
                    index += 1
                    continue
                if 0 <= last - first <= 65535:
                    for code in range(first, last + 1):
                        widths[code] = value
                index += 3
                continue
            break
        return widths


@dataclass(frozen=True)
class _Font:
    encoding: str = "cp1252"
    cmap: dict[int, str] = field(default_factory=dict)
    bold: bool = False
    widths: dict[int, float] = field(default_factory=dict)
    code_bytes: int = 1


_DEFAULT_FONT = _Font()


@dataclass
class _Page:
    number: int
    width: float
    height: float
    contents: list[bytes]
    fonts: dict[str, _Font]
    links: list[PdfLink] = field(default_factory=list)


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


def _annotation_uri(body: bytes) -> str:
    """Read a /URI action from a link annotation object."""
    literal = re.search(rb"/URI\s*\(", body)
    if literal is not None:
        url, _ = _literal(body, literal.end() - 1)
        return url.strip()
    hexed = re.search(rb"/URI\s*<([0-9A-Fa-f\s]+)>", body)
    if hexed is not None:
        return _hex_string(hexed.group(1)).strip()
    return ""


def _parse_cmap(stream: bytes) -> dict[int, str]:
    return _parse_cmap_with_codespace(stream)[0]


def _parse_cmap_with_codespace(stream: bytes) -> tuple[dict[int, str], int]:
    """Return the code-to-text map and the width of a source code in bytes.

    A ToUnicode CMap declares its source codes in ``codespacerange``. For a
    Type0 font that is usually ``<0000> <FFFF>`` (two bytes per code); for a
    simple font it is ``<00> <FF>``. The codespace is authoritative because a
    partial map can have keys below 256 even when the content stream still
    writes two bytes per glyph.
    """
    mapping: dict[int, str] = {}
    code_bytes = 0
    for block in re.finditer(rb"begincodespacerange(.*?)endcodespacerange", stream, re.DOTALL):
        for low, high in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block.group(1)):
            if len(low) == len(high) and len(low) in (2, 4):
                width = len(low) // 2
                if code_bytes == 0:
                    code_bytes = width
                elif code_bytes != width:
                    code_bytes = 0  # mixed codespace: do not guess
                    break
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
    return mapping, code_bytes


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
    width: float = 0.0


# Row-vector affine matrices (a, b, c, d, e, f) as PDF defines them:
# (x, y) -> (a*x + c*y + e, b*x + d*y + f).
_IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _mul(left: tuple, right: tuple) -> tuple:
    """Compose two PDF matrices: apply ``left`` first, then ``right``."""
    a1, b1, c1, d1, e1, f1 = left
    a2, b2, c2, d2, e2, f2 = right
    return (
        a1 * a2 + b1 * c2,
        a1 * b2 + b1 * d2,
        c1 * a2 + d1 * c2,
        c1 * b2 + d1 * d2,
        e1 * a2 + f1 * c2 + e2,
        e1 * b2 + f1 * d2 + f2,
    )


def _translate(tx: float, ty: float) -> tuple:
    return (1.0, 0.0, 0.0, 1.0, tx, ty)


@dataclass
class _State:
    # Text and graphics matrices. A PDF may set the font size to 1 and carry
    # the real size in the text matrix ("15.96 0 0 15.96 36 741 Tm"), which is
    # what Word and LibreOffice exports do. Ignoring the matrix leaves every
    # run at size 1 with the wrong widths, so unrelated columns collide.
    ctm: tuple = _IDENTITY
    tm: tuple = _IDENTITY
    tlm: tuple = _IDENTITY
    stack: list = field(default_factory=list)
    x: float = 0.0
    y: float = 0.0
    leading: float = 0.0
    font_size: float = 10.0
    hscale: float = 1.0
    char_space: float = 0.0
    word_space: float = 0.0
    size: float = 10.0
    bold: bool = False
    font: str = ""
    widths: dict[int, float] = field(default_factory=dict)
    run_x: float = 0.0
    run_y: float = 0.0
    run_size: float = 10.0
    run_bold: bool = False
    run_width: float = 0.0
    _device_scale_x: float = 1.0
    parts: list[str] = field(default_factory=list)
    runs: list[_Run] = field(default_factory=list)

    def _sync(self) -> None:
        """Recompute the device position and effective font size from Tm x CTM."""
        combined = _mul(self.tm, self.ctm)
        self.x, self.y = combined[4], combined[5]
        scale_x = (combined[0] ** 2 + combined[1] ** 2) ** 0.5
        scale_y = (combined[2] ** 2 + combined[3] ** 2) ** 0.5
        self._device_scale_x = scale_x if scale_x > 1e-9 else 1.0
        self.size = self.font_size * (scale_y if scale_y > 1e-9 else 1.0)

    def reset_matrix(self) -> None:
        self.ctm = _IDENTITY
        self.tm = _IDENTITY
        self.tlm = _IDENTITY
        self._sync()

    def move_line(self, tx: float, ty: float) -> None:
        self.tlm = _mul(_translate(tx, ty), self.tlm)
        self.tm = self.tlm
        self._sync()

    def set_matrix(self, a: float, b: float, c: float, d: float, e: float, f: float) -> None:
        self.tm = (a, b, c, d, e, f)
        self.tlm = self.tm
        self._sync()

    def advance(self, text_units: float) -> None:
        """Move the text position by ``text_units`` along the text baseline."""
        self.tm = _mul(_translate(text_units, 0.0), self.tm)
        self._sync()

    def flush(self) -> None:
        text = "".join(self.parts)
        if text:
            self.runs.append(
                _Run(text=text, x=self.run_x, y=self.run_y, size=self.run_size, bold=self.run_bold, width=self.run_width)
            )
        self.parts = []
        self.run_width = 0.0

    def _begin(self) -> None:
        if not self.parts:
            self.run_x, self.run_y = self.x, self.y
            self.run_size, self.run_bold = self.size, self.bold
            self.run_width = 0.0
        elif abs(self.size - self.run_size) > 1e-6 or self.bold != self.run_bold:
            self.flush()
            self.run_x, self.run_y = self.x, self.y
            self.run_size, self.run_bold = self.size, self.bold
            self.run_width = 0.0

    def show_codes(self, codes: list[tuple[int, str]]) -> None:
        text = "".join(chunk for _, chunk in codes)
        if not text:
            return
        self._begin()
        self.parts.append(text)
        # Advance by the source code's width, not by the Unicode character's
        # ordinal: a two-byte CID is not its low byte.
        advance = 0.0
        for code, chunk in codes:
            if self.widths and code in self.widths:
                advance += self.widths[code]
            else:
                advance += _default_advance(chunk)
        text_units = (advance * self.font_size + self.char_space * len(text) + self.word_space * text.count(" ")) * self.hscale
        self.run_width += abs(text_units) * self._device_scale_x
        self.advance(text_units)

    def show_text(self, text: str) -> None:
        if not text:
            return
        self._begin()
        self.parts.append(text)
        advance = _advance(text, self.font_size)
        text_units = (advance + self.char_space * len(text) + self.word_space * text.count(" ")) * self.hscale
        self.run_width += abs(text_units) * self._device_scale_x
        self.advance(text_units)

    def kern(self, amount: float) -> None:
        """Apply a TJ numeric adjustment (thousandths of a text-space unit)."""
        if not amount:
            return
        # A large negative adjustment is a word gap; keep a visible space.
        text_units = -amount / 1000.0 * self.font_size * self.hscale
        self.run_width += abs(text_units) * self._device_scale_x if self.parts else 0.0
        self.advance(text_units)


def _default_advance(text: str) -> float:
    char = text[:1] or " "
    if char == " ":
        return 0.28
    if char in "il.,'|!:;":
        return 0.28
    if char in "mwMW@%":
        return 0.82
    return 0.5


def _advance(text: str, size: float, widths: dict[int, float] | None = None) -> float:
    total = 0.0
    for char in text:
        code = ord(char) & 0xFF
        if widths and code in widths:
            total += widths[code]
        else:
            total += _default_advance(char)
    return total * size


def _page_runs(document: _Document, page: _Page) -> list[_Run]:
    runs: list[_Run] = []
    for content in page.contents:
        if not content:
            continue
        runs.extend(_interpret(content, page.fonts))
    return runs


def _interpret(content: bytes, fonts: dict[str, _Font]) -> list[_Run]:
    state = _State()
    state.reset_matrix()
    operands: list[tuple] = []
    for token in _tokenize(content):
        if token[0] != "op":
            operands.append(token)
            continue
        op = token[1]
        args = [item[1] for item in operands]
        if op == "q":
            state.stack.append(state.ctm)
        elif op == "Q":
            if state.stack:
                state.ctm = state.stack.pop()
                state._sync()
        elif op == "cm" and len(args) >= 6:
            matrix = tuple(_number(value) for value in args[-6:])
            state.ctm = _mul(matrix, state.ctm)
            state._sync()
        elif op == "BT":
            state.flush()
            state.tm = _IDENTITY
            state.tlm = _IDENTITY
            state._sync()
            state.parts = []
        elif op == "ET":
            state.flush()
        elif op == "Tf" and len(args) >= 2:
            if isinstance(args[0], str):
                state.font = args[0]
            if isinstance(args[1], (int, float)):
                state.font_size = abs(float(args[1]))
                state._sync()
        elif op == "TL" and args:
            if isinstance(args[0], (int, float)):
                state.leading = float(args[0])
        elif op == "Tc" and args:
            state.char_space = _number(args[-1])
        elif op == "Tw" and args:
            state.word_space = _number(args[-1])
        elif op == "Tz" and args:
            value = _number(args[-1])
            state.hscale = value / 100.0 if value else 1.0
        elif op == "Td" and len(args) >= 2:
            state.flush()
            state.move_line(_number(args[-2]), _number(args[-1]))
        elif op == "TD" and len(args) >= 2:
            state.flush()
            state.leading = -_number(args[-1])
            state.move_line(_number(args[-2]), _number(args[-1]))
        elif op == "Tm" and len(args) >= 6:
            state.flush()
            state.set_matrix(*(_number(value) for value in args[-6:]))
        elif op == "T*":
            state.flush()
            state.move_line(0.0, -(state.leading or state.font_size * 1.2))
        elif op == "Tj" and args and isinstance(args[-1], str):
            _show(state, args[-1], fonts)
        elif op == "'" and args and isinstance(args[-1], str):
            state.flush()
            state.move_line(0.0, -(state.leading or state.font_size * 1.2))
            _show(state, args[-1], fonts)
        elif op == '"' and len(args) >= 3 and isinstance(args[-1], str):
            state.flush()
            state.word_space = _number(args[-3])
            state.char_space = _number(args[-2])
            state.move_line(0.0, -(state.leading or state.font_size * 1.2))
            _show(state, args[-1], fonts)
        elif op == "TJ" and args and isinstance(args[-1], list):
            _show_array(state, args[-1], fonts)
        operands = []
    state.flush()
    return [run for run in state.runs if run.text.strip()]


def _number(value) -> float:
    return float(value) if isinstance(value, (int, float)) else 0.0


def _show(state: _State, text: str, fonts: dict[str, _Font]) -> None:
    font = fonts.get(state.font, _DEFAULT_FONT)
    state.bold = font.bold
    state.widths = font.widths
    state.show_codes(_decode_codes(text, font))


def _show_array(state: _State, items: list, fonts: dict[str, _Font]) -> None:
    font = fonts.get(state.font, _DEFAULT_FONT)
    state.bold = font.bold
    state.widths = font.widths
    for item in items:
        if isinstance(item, str):
            state.show_codes(_decode_codes(item, font))
        elif isinstance(item, (int, float)):
            if item < -120:
                state.show_text(" ")
            state.kern(float(item))


def _decode_codes(text: str, font: _Font) -> list[tuple[int, str]]:
    """Decode a PDF string into (source code, text) pairs.

    The tokenizer returns raw PDF bytes as latin-1 characters. For a two-byte
    CID font those pairs of bytes are the character codes, even when the
    ToUnicode map has small numeric keys, so they must never be treated as two
    independent single-byte characters.
    """
    if font.encoding == "icon":
        return []
    data = text.encode("latin-1", "replace")
    if font.code_bytes == 2:
        out: list[tuple[int, str]] = []
        for offset in range(0, len(data) - 1, 2):
            code = (data[offset] << 8) | data[offset + 1]
            decoded = font.cmap.get(code)
            if decoded:
                out.append((code, decoded))
        return out
    out = []
    for byte in data:
        char = chr(byte)
        if font.cmap and byte in font.cmap:
            decoded = font.cmap[byte]
        elif font.cmap:
            decoded = char if byte >= 32 else ""
        elif font.encoding == "symbol":
            decoded = _SYMBOL_FALLBACK.get(char, "") if byte < 32 else char
        elif byte < 32:
            # Without a ToUnicode map, TeX Type1 fonts use control codes for
            # ligatures.
            decoded = _LIGATURE_FALLBACK.get(char, "")
        else:
            try:
                decoded = bytes([byte]).decode(font.encoding, "replace")
            except LookupError:
                decoded = char
        if decoded:
            out.append((byte, decoded))
    return out


def _decode_text(text: str, encoding: str, cmap: dict[int, str], code_bytes: int = 1) -> str:
    return "".join(chunk for _, chunk in _decode_codes(text, _Font(encoding=encoding, cmap=cmap, code_bytes=code_bytes)))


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
_FUNCTION_WORDS = frozenset(
    "a an the of to in on for and or by with from at as is are was were be been being "
    "that this these those it its into over under across within without".split()
)


def _needs_space_between(text: str, current: str, following: str = "") -> bool:
    """Recover a space that a PDF encoder dropped at a run boundary.

    Some generators split a word across text runs when a symbol or digit font
    changes (``an`` + ``SE(3)``, ``by`` + ``11.5%``) and the glyph widths make
    the geometric gap look negative or zero. These rules only fire at a run
    boundary and only on unambiguous patterns, so identifiers inside one run
    are untouched.
    """
    if not text or not current:
        return False
    last = text[-1]
    first = current[0]
    if last.isspace() or first.isspace():
        return False
    if last == "|" or first == "|":
        return True
    if last in ":;" and first.isalnum():
        return True
    if not last.islower():
        return False
    if first.isdigit():
        token = re.match(r"\d[\d.,]*%?", current)
        if token and any(ch in token.group(0) for ch in ".%,"):
            return True
    if first.isupper():
        if re.match(r"^[A-Z]{2,}$", current) and following[:1] in ("(", "-"):
            return True
        if re.match(r"^[A-Z]{2,}[(\-]", current):
            return True
    if first.islower():
        prev_match = re.search(r"([A-Za-z]+)$", text)
        next_match = re.match(r"([A-Za-z]+)", current)
        prev_word = prev_match.group(1) if prev_match else ""
        next_word = next_match.group(1) if next_match else ""
        if next_word and next_word.lower() in _FUNCTION_WORDS:
            return True
        if prev_word and prev_word.lower() in _FUNCTION_WORDS:
            return True
    return False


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
        for position, run in enumerate(group):
            if previous is not None:
                gap = run.x - (previous.x + previous.width)
                if gap > 0.9 and text and not text.endswith(" "):
                    text += " "
                elif not text.endswith(" "):
                    following = group[position + 1] if position + 1 < len(group) else None
                    if _needs_space_between(text, run.text, following.text if following else ""):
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
