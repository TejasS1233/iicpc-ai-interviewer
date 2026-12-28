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
    end_line: int = 0


@dataclass(frozen=True)
class Constant:
    """A module- or class-scoped numeric constant extracted from real syntax."""

    name: str
    value: str
    path: str
    line: int
    scope: str  # "module" | "class"
    has_comment: bool = False
    is_ratio: bool = False


@dataclass(frozen=True)
class ImportRef:
    module: str
    path: str
    line: int


@dataclass
class CodeIndex:
    symbols: list[Symbol] = field(default_factory=list)
    imports: list[ImportRef] = field(default_factory=list)
    constants: list[Constant] = field(default_factory=list)
    identifiers: dict[str, tuple[str, int]] = field(default_factory=dict)
    file_identifiers: dict[str, dict[str, int]] = field(default_factory=dict)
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

    def primary_symbol(self, path: str) -> Symbol | None:
        """Largest/most central non-test function or class defined in `path`."""
        candidates = [
            symbol
            for symbol in self.symbols
            if symbol.path == path and symbol.kind in ("function", "method", "class")
        ]
        if not candidates:
            return None
        candidates.sort(
            key=lambda s: (
                s.name.startswith("_"),
                -((s.end_line - s.line) if s.end_line >= s.line else 0),
                s.line,
                s.name,
            )
        )
        return candidates[0]

    def summary(self) -> dict:
        return {
            "files_indexed": self.files_indexed,
            "symbols": len(self.symbols),
            "imports": len(self.imports),
            "constants": len(self.constants),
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
    if len(name) >= 4:
        per_file = index.file_identifiers.setdefault(path, {})
        per_file[name] = per_file.get(name, 0) + 1


def _has_comment_near(lines: list[str], line_no: int, prefix: str = "#") -> bool:
    start = max(0, line_no - 3)
    end = min(len(lines), line_no + 1)
    for idx in range(start, end):
        text = lines[idx]
        if idx == line_no - 1 and prefix in text:
            return True
        if idx < line_no - 1 and text.lstrip().startswith(prefix):
            return True
    return False


def _eval_numeric_ast(node: ast.AST) -> tuple[float | int | None, bool]:
    """Evaluate a pure numeric literal AST node (never arbitrary expressions)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value, False
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner, is_ratio = _eval_numeric_ast(node.operand)
        if inner is None:
            return None, False
        return -inner, is_ratio
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Mult)):
        left, _ = _eval_numeric_ast(node.left)
        right, _ = _eval_numeric_ast(node.right)
        if left is None or right is None:
            return None, False
        if isinstance(node.op, ast.Div):
            if right == 0:
                return None, False
            return left / right, True
        return left * right, False
    return None, False


def _is_trivial_number(val: float | int) -> bool:
    return val in (0, 0.0, 1, -1, 1.0, -1.0)


def _format_constant_source(source_line: str, value_node: ast.AST) -> str:
    segment = ast.get_source_segment(source_line, value_node) if source_line else None
    if segment:
        cleaned = re.sub(r"\s+", " ", segment.strip())
        if len(cleaned) <= 16:
            return cleaned
    val, _ = _eval_numeric_ast(value_node)
    if val is None:
        return ""
    if isinstance(val, float):
        return ("%.4f" % val).rstrip("0").rstrip(".")
    return str(val)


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
    raw_lines = text.splitlines()

    def _collect_constants(stmts: list[ast.stmt], scope: str) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.ClassDef) and scope == "module":
                _collect_constants(stmt.body, "class")
                continue
            target_name = None
            value_node = None
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                target_name = stmt.targets[0].id
                value_node = stmt.value
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value is not None:
                target_name = stmt.target.id
                value_node = stmt.value
            if not target_name or value_node is None or len(target_name) <= 1 or target_name.startswith("__"):
                continue
            numeric, is_ratio = _eval_numeric_ast(value_node)
            if numeric is None or _is_trivial_number(numeric):
                continue
            line_no = stmt.lineno
            rendered = _format_constant_source(text, value_node)
            if not rendered or len(rendered) > 16:
                continue
            index.constants.append(
                Constant(
                    name=target_name,
                    value=rendered,
                    path=path,
                    line=line_no,
                    scope=scope,
                    has_comment=_has_comment_near(raw_lines, line_no, "#"),
                    is_ratio=is_ratio,
                )
            )

    if not is_test:
        _collect_constants(tree.body, "module")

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
            _add_identifier(index, name, path, node.lineno)
            is_nested_method = parents.get(id(node)) == "ClassDef"
            kind = "method" if is_nested_method else "function"
            if is_test and name.startswith("test"):
                kind = "test"
            if _cap(index, path) < MAX_SYMBOLS_PER_FILE:
                index.symbols.append(
                    Symbol(
                        name=name,
                        kind=kind,
                        path=path,
                        line=node.lineno,
                        container=container,
                        end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
                    )
                )
        elif isinstance(node, ast.ClassDef):
            _add_identifier(index, node.name, path, node.lineno)
            if _cap(index, path) < MAX_SYMBOLS_PER_FILE:
                index.symbols.append(
                    Symbol(
                        name=node.name,
                        kind="class",
                        path=path,
                        line=node.lineno,
                        end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
                    )
                )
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
    if not is_test:
        _extract_top_level_constants(text, stripped, path, index, comment_prefix="//")


_TOP_CONST = re.compile(
    r"^\s*(?:export\s+)?(?:(?:public|private|protected)\s+)?(?:static\s+)?(?:readonly\s+|final\s+)?const\s+([A-Za-z_][A-Za-z0-9_]{1,})\s*(?::[^=]+)?=\s*(-?\d+(?:\.\d+)?(?:\s*[*/]\s*\d+(?:\.\d+)?)?)\s*;?\s*$"
)
_JAVA_CONST = re.compile(
    r"^\s*(?:public|private|protected)?\s*static\s+final\s+(?:int|long|double|float|short|byte)\s+([A-Z][A-Z0-9_]{1,})\s*=\s*(-?\d+(?:\.\d+)?(?:\s*[*/]\s*\d+(?:\.\d+)?)?)\s*;?\s*$"
)


def _extract_top_level_constants(
    raw_text: str, stripped_text: str, path: str, index: CodeIndex, comment_prefix: str = "//"
) -> None:
    """Extract numeric constants only at module/class brace depth 0-1 (never inside functions)."""
    raw_lines = raw_text.splitlines()
    depth = 0
    for number, line in enumerate(stripped_text.splitlines(), 1):
        if depth <= 1:
            match = _TOP_CONST.match(line) or _JAVA_CONST.match(line)
            if match is not None:
                name = match.group(1)
                expr = re.sub(r"\s+", " ", match.group(2).strip())
                is_ratio = "/" in expr
                valid = True
                if is_ratio:
                    parts = expr.split("/", 1)
                    try:
                        left, right = float(parts[0].strip()), float(parts[1].strip())
                        valid = right != 0 and not _is_trivial_number(left / right)
                    except ValueError:
                        valid = False
                elif "*" in expr:
                    parts = expr.split("*", 1)
                    try:
                        left, right = float(parts[0].strip()), float(parts[1].strip())
                        valid = not _is_trivial_number(left * right)
                    except ValueError:
                        valid = False
                else:
                    try:
                        valid = not _is_trivial_number(float(expr))
                    except ValueError:
                        valid = False
                if valid and len(name) > 1 and len(expr) <= 16:
                    index.constants.append(
                        Constant(
                            name=name,
                            value=expr,
                            path=path,
                            line=number,
                            scope="module" if depth == 0 else "class",
                            has_comment=_has_comment_near(raw_lines, number, comment_prefix),
                            is_ratio=is_ratio,
                        )
                    )
        depth = max(0, depth + line.count("{") - line.count("}"))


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
    if not is_test:
        prefix = "#" if path.lower().endswith((".rb", ".php")) else "//"
        _extract_top_level_constants(source, code, path, index, comment_prefix=prefix)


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
