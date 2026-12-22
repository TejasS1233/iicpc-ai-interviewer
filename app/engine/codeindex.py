"""A small, deterministic code index for repository facts.

This is the project's own "IDE engine". It parses source files without running
or building them, and records what a language-aware tool records:

- imported modules and symbols;
- function, method and class definitions with their file and line;
- test cases;
- identifiers that occur in code (not in comments or string literals).

The parser is deterministic and uses only the standard library. Python files
are parsed with ``ast``. JavaScript, TypeScript and other languages use a small
comment/string stripper plus declaration patterns, which is best-effort by
design: a missing index entry never proves a claim false, it only means the
index has no evidence. No model is involved.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

from ..ingest.lexicon import form_search

MAX_INDEX_FILE_BYTES = 512 * 1024
MAX_SYMBOLS_PER_FILE = 5_000

# Languages worth a real parse attempt.
INDEXED_LANGUAGES = (
    "python",
    "javascript",
    "typescript",
    "java",
    "kotlin",
    "go",
    "rust",
    "c",
    "cpp",
    "csharp",
    "ruby",
    "php",
    "swift",
    "dart",
)

_IDENTIFIER = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
_KEYWORDS = frozenset(
    """
    abstract and as async await bool break byte case catch char class const constructor continue
    debugger def default defer del delete do double elif else enum except export extends extern
    false final finally float fn for from func function get global go goto if impl implements
    import in include instanceof int interface is lambda let long match mod module mut namespace
    new nil none nonlocal not null operator or package pass private protected pub public raise
    return self short signed sizeof static struct super switch synchronized template this throw
    throws trait true try type typedef typevar typeof uint undefined union unsafe unsigned use
    using var virtual void volatile where while with yield
    """.split()
)


@dataclass(frozen=True)
class Symbol:
    name: str
    kind: str  # function | method | class | interface | struct | type | test
    path: str
    line: int
    container: str = ""


@dataclass(frozen=True)
class ImportRef:
    module: str
    path: str
    line: int


@dataclass
class CodeIndex:
    symbols: list[Symbol] = field(default_factory=list)
    imports: list[ImportRef] = field(default_factory=list)
    identifiers: dict[str, tuple[str, int]] = field(default_factory=dict)
    files_indexed: int = 0
    warnings: list[str] = field(default_factory=list)

    # ------------------------------------------------------------------ lookup
    def definitions(self, forms: tuple[str, ...]) -> list[Symbol]:
        """Symbols whose name matches one of `forms`, in path/line order."""
        found = [
            symbol
            for symbol in sorted(self.symbols, key=lambda item: (item.path, item.line, item.name))
            if any(form_search(form.lower(), symbol.name.lower()) for form in forms)
        ]
        return found

    def imported(self, forms: tuple[str, ...]) -> list[ImportRef]:
        """Imports whose module matches one of `forms`."""
        found = [
            ref
            for ref in sorted(self.imports, key=lambda item: (item.path, item.line, item.module))
            if any(form_search(form.lower(), ref.module.lower()) for form in forms)
        ]
        return found

    def identifier(self, forms: tuple[str, ...]) -> tuple[str, str, int] | None:
        """First code identifier matching one of `forms`, ignoring comments and strings."""
        for name in sorted(self.identifiers):
            if any(form_search(form.lower(), name.lower()) for form in forms):
                path, line = self.identifiers[name]
                return name, path, line
        return None

    def find(self, forms: tuple[str, ...]) -> tuple[str, str, int] | None:
        """First indexed evidence for `forms`.

        Returns ``(kind, path, line)`` where kind is ``symbol``, ``import`` or
        ``identifier``. Definitions rank above imports, imports above bare uses.
        """
        symbols = self.definitions(forms)
        if symbols:
            return "symbol", symbols[0].path, symbols[0].line
        imports = self.imported(forms)
        if imports:
            return "import", imports[0].path, imports[0].line
        ident = self.identifier(forms)
        if ident is not None:
            return "identifier", ident[1], ident[2]
        return None

    def test_count(self) -> int:
        return sum(1 for symbol in self.symbols if symbol.kind == "test")

    def names(self) -> set[str]:
        return {symbol.name for symbol in self.symbols}

    def summary(self) -> dict:
        return {
            "files_indexed": self.files_indexed,
            "symbols": len(self.symbols),
            "imports": len(self.imports),
            "identifiers": len(self.identifiers),
            "tests": self.test_count(),
        }


# ------------------------------------------------------------------ build API
def build_index(files) -> CodeIndex:
    """Index source and test CodeFile objects. Never runs or imports project code."""
    index = CodeIndex()
    for item in sorted(files, key=lambda entry: entry.path):
        if item.kind not in ("source", "test"):
            continue
        if item.language not in INDEXED_LANGUAGES:
            continue
        if len(item.text.encode("utf-8", "replace")) > MAX_INDEX_FILE_BYTES:
            index.warnings.append("%s is too large to index" % item.path)
            continue
        index.files_indexed += 1
        is_test = item.kind == "test"
        if item.language == "python":
            _index_python(item.path, item.text, is_test, index)
        elif item.language in ("javascript", "typescript"):
            _index_js(item.path, item.text, is_test, index)
        else:
            _index_generic(item.path, item.text, is_test, index)
    return index


def _add_identifier(index: CodeIndex, name: str, path: str, line: int) -> None:
    if len(name) < 2 or name.lower() in _KEYWORDS:
        return
    key = name.lower()
    existing = index.identifiers.get(key)
    if existing is None or (path, line) < existing:
        index.identifiers[key] = (path, line)


def _cap(index: CodeIndex, path: str) -> int:
    count = sum(1 for symbol in index.symbols if symbol.path == path)
    if count >= MAX_SYMBOLS_PER_FILE:
        return count
    return count


# ---------------------------------------------------------------------- Python
def _index_python(path: str, text: str, is_test: bool, index: CodeIndex) -> None:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        # A broken or partial file still has identifiers worth counting, but
        # no trusted definitions.
        index.warnings.append("%s could not be parsed as Python" % path)
        quoted = _strip_js_like(text)
        for number, line in enumerate(quoted.splitlines(), 1):
            for match in _IDENTIFIER.finditer(line):
                _add_identifier(index, match.group(0), path, number)
        return
    parents: dict[int, str] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[id(child)] = type(node).__name__
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                index.imports.append(ImportRef(module=alias.name, path=path, line=node.lineno))
        elif isinstance(node, ast.ImportFrom):
            module = "." * (node.level or 0) + (node.module or "")
            index.imports.append(ImportRef(module=module, path=path, line=node.lineno))
            for alias in node.names:
                _add_identifier(index, alias.name, path, node.lineno)
        elif isinstance(node, ast.FunctionDef) or isinstance(node, ast.AsyncFunctionDef):
            container = ""
            if isinstance(node, ast.ClassDef):
                container = node.name
            name = node.name
            is_nested_method = parents.get(id(node)) == "ClassDef"
            kind = "method" if is_nested_method else "function"
            if is_test and name.startswith("test"):
                kind = "test"
            if _cap(index, path) < MAX_SYMBOLS_PER_FILE:
                index.symbols.append(Symbol(name=name, kind=kind, path=path, line=node.lineno, container=container))
        elif isinstance(node, ast.ClassDef):
            if _cap(index, path) < MAX_SYMBOLS_PER_FILE:
                index.symbols.append(Symbol(name=node.name, kind="class", path=path, line=node.lineno))
    # Identifiers: names and attributes in code. Comments and docstrings are
    # string constants in the AST, so they are intentionally excluded.
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            _add_identifier(index, node.id, path, getattr(node, "lineno", 1))
        elif isinstance(node, ast.Attribute):
            _add_identifier(index, node.attr, path, getattr(node, "lineno", 1))
        elif isinstance(node, ast.alias) and node.asname:
            _add_identifier(index, node.asname, path, 1)


# --------------------------------------------------------- JavaScript/TypeScript
_JS_KEYWORDS_PATTERN = "|".join(sorted(_KEYWORDS, key=len, reverse=True))
_JS_FUNCTION = re.compile(
    r"(?:^|[;}\n])\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*\("
)
_JS_CLASS = re.compile(r"(?:^|[;}\n])\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)\b")
_JS_VAR_FUNCTION = re.compile(
    r"(?:^|[;}\n])\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*"
    r"(?:async\s+)?(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>|[A-Za-z_$][\w$]*\s*=>)"
)
_JS_TS_DECL = re.compile(
    r"(?:^|[;}\n])\s*(?:export\s+)?(?:declare\s+)?(?:interface|type|enum)\s+([A-Za-z_$][\w$]*)\b"
)
_JS_IMPORT_FROM = re.compile(r"""(?:^|[;}\n])\s*import\s+(?:type\s+)?[^;\n]*?from\s*['"]([^'"]+)['"]""")
_JS_IMPORT_SIDE = re.compile(r"""(?:^|[;}\n])\s*import\s*['"]([^'"]+)['"]""")
_JS_REQUIRE = re.compile(r"""\brequire\s*\(\s*['"]([^'"]+)['"]\s*\)""")
_JS_DYNAMIC_IMPORT = re.compile(r"""\bimport\s*\(\s*['"]([^'"]+)['"]\s*\)""")
_JS_TEST_CALL = re.compile(r"""\b(?:it|test)\s*\(\s*['"`]([^'"`]+)['"`]""")
_JS_METHOD = re.compile(
    r"(?:^|\n)\s*(?:public\s+|private\s+|protected\s+|static\s+|async\s+|override\s+|readonly\s+)*"
    r"(?!if\b|for\b|while\b|switch\b|catch\b|function\b|return\b|new\b|else\b|do\b)"
    r"([A-Za-z_$][\w$]*)\s*\([^()]*\)\s*(?::\s*[^={;\n]+)?\{"
)


def _strip_js_like(text: str) -> str:
    """Remove comments and string literals, keeping line structure and length.

    Template literals are blanked as well; imports are parsed before stripping.
    """
    out: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        nxt = text[index + 1] if index + 1 < length else ""
        if char == "/" and nxt == "/":
            end = text.find("\n", index)
            if end < 0:
                end = length
            out.append(" " * (end - index))
            index = end
            continue
        if char == "/" and nxt == "*":
            end = text.find("*/", index + 2)
            if end < 0:
                end = length
            else:
                end += 2
            chunk = text[index:end]
            out.append("".join("\n" if item == "\n" else " " for item in chunk))
            index = end
            continue
        if char in ("'", '"', "`"):
            quote = char
            index += 1
            out.append(" ")
            while index < length:
                current = text[index]
                if current == "\\":
                    index += 2
                    out.append("  ")
                    continue
                if current == quote:
                    index += 1
                    out.append(" ")
                    break
                out.append("\n" if current == "\n" else " ")
                index += 1
            continue
        out.append(char)
        index += 1
    return "".join(out)


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _index_js(path: str, text: str, is_test: bool, index: CodeIndex) -> None:
    for pattern in (_JS_IMPORT_FROM, _JS_IMPORT_SIDE, _JS_REQUIRE, _JS_DYNAMIC_IMPORT):
        for match in pattern.finditer(text):
            module = match.group(1)
            line = _line_of(text, match.start())
            index.imports.append(ImportRef(module=module, path=path, line=line))
    stripped = _strip_js_like(text)
    for pattern, kind in (
        (_JS_FUNCTION, "function"),
        (_JS_CLASS, "class"),
        (_JS_VAR_FUNCTION, "function"),
        (_JS_TS_DECL, "type"),
    ):
        for match in pattern.finditer(stripped):
            name = match.group(1)
            line = _line_of(stripped, match.start())
            if _cap(index, path) >= MAX_SYMBOLS_PER_FILE:
                break
            index.symbols.append(Symbol(name=name, kind=kind, path=path, line=line))
    if is_test:
        for match in _JS_TEST_CALL.finditer(text):
            if _cap(index, path) >= MAX_SYMBOLS_PER_FILE:
                break
            index.symbols.append(
                Symbol(name=match.group(1).strip(), kind="test", path=path, line=_line_of(text, match.start()))
            )
    for match in _JS_METHOD.finditer(stripped):
        name = match.group(1)
        if name in _KEYWORDS:
            continue
        if _cap(index, path) >= MAX_SYMBOLS_PER_FILE:
            break
        line = _line_of(stripped, match.start())
        if not any(symbol.path == path and symbol.name == name and symbol.line == line for symbol in index.symbols):
            index.symbols.append(Symbol(name=name, kind="method", path=path, line=line))
    for number, line_text in enumerate(stripped.splitlines(), 1):
        for match in _IDENTIFIER.finditer(line_text):
            _add_identifier(index, match.group(0), path, number)


# ------------------------------------------------------ other common languages
_GENERIC_DECLS = (
    (re.compile(r"(?:^|\n)\s*(?:public\s+|private\s+|protected\s+)?(?:abstract\s+|final\s+|static\s+|sealed\s+)*"
                r"(?:class|interface|struct|enum|trait|protocol)\s+([A-Za-z_][A-Za-z0-9_]*)"), "class"),
    (re.compile(r"(?:^|\n)\s*(?:pub\s+)?(?:async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)"), "function"),
    (re.compile(r"(?:^|\n)\s*func\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\("), "function"),
    (re.compile(r"(?:^|\n)\s*(?:pub\s+)?(?:static\s+|async\s+|final\s+|override\s+|synchronized\s+|virtual\s+)*"
                r"[A-Za-z_][\w<>\[\],.?]*\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;{}]*\)\s*(?:throws\s+[\w.,\s]+)?\{"),
     "function"),
)
_PYTEST_STYLE = {
    "python": "def",
    "rust": "fn",
    "go": "func",
}


def _index_generic(path: str, text: str, is_test: bool, index: CodeIndex) -> None:
    source = text
    for line_number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith(("#include", "import ", "use ", "using ")):
            module = stripped.split(None, 1)[1] if " " in stripped else stripped
            module = module.strip("<>;\"' ")
            if module:
                index.imports.append(ImportRef(module=module, path=path, line=line_number))
    code = _strip_c_like(source, path)
    for pattern, kind in _GENERIC_DECLS:
        for match in pattern.finditer(code):
            name = match.group(1)
            if name in _KEYWORDS:
                continue
            if _cap(index, path) >= MAX_SYMBOLS_PER_FILE:
                break
            index.symbols.append(Symbol(name=name, kind=kind, path=path, line=_line_of(code, match.start())))
    if is_test:
        for match in re.finditer(r"(?:^|\n)\s*(?:TEST|TEST_F|TEST_CASE|CHECK|ASSERT_TEST)\s*\(([^)]*)\)", code):
            if _cap(index, path) >= MAX_SYMBOLS_PER_FILE:
                break
            index.symbols.append(Symbol(name=match.group(1).strip(" \"") or "test", kind="test", path=path,
                                        line=_line_of(code, match.start())))
        for match in re.finditer(r"(?:^|\n)\s*(?:pub\s+)?(?:async\s+)?(?:def|fn|func|void|bool)\s+(test[A-Za-z0-9_]*)\s*\(", code):
            if _cap(index, path) >= MAX_SYMBOLS_PER_FILE:
                break
            index.symbols.append(Symbol(name=match.group(1), kind="test", path=path, line=_line_of(code, match.start())))
    for number, line_text in enumerate(code.splitlines(), 1):
        for match in _IDENTIFIER.finditer(line_text):
            _add_identifier(index, match.group(0), path, number)


def _strip_c_like(text: str, path: str) -> str:
    """Strip comments and strings for C-family languages (single-line comments vary)."""
    language = ""
    lowered = path.lower()
    if lowered.endswith((".rb", "rakefile")):
        language = "ruby"
    elif lowered.endswith(".php"):
        language = "php"
    out: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        nxt = text[index + 1] if index + 1 < length else ""
        if char == "/" and nxt == "/":
            end = text.find("\n", index)
            end = length if end < 0 else end
            out.append(" " * (end - index))
            index = end
            continue
        if char == "/" and nxt == "*":
            end = text.find("*/", index + 2)
            end = length if end < 0 else end + 2
            out.append("".join("\n" if item == "\n" else " " for item in text[index:end]))
            index = end
            continue
        if language == "ruby" and char == "#":
            end = text.find("\n", index)
            end = length if end < 0 else end
            out.append(" " * (end - index))
            index = end
            continue
        if language == "php" and char == "#":
            end = text.find("\n", index)
            end = length if end < 0 else end
            out.append(" " * (end - index))
            index = end
            continue
        if char in ("'", '"'):
            quote = char
            out.append(" ")
            index += 1
            while index < length:
                current = text[index]
                if current == "\\":
                    index += 2
                    out.append("  ")
                    continue
                if current == quote:
                    index += 1
                    out.append(" ")
                    break
                out.append("\n" if current == "\n" else " ")
                index += 1
            continue
        out.append(char)
        index += 1
    return "".join(out)
