"""Deterministic code index and alias data."""
from __future__ import annotations

from app.engine.codeindex import build_index
from app.engine.repo import CodeFile
from app.ingest import lexicon, pdf


def _file(path: str, text: str, language: str = "python", kind: str = "source") -> CodeFile:
    return CodeFile(path=path, text=text, lines=text.splitlines(), kind=kind, language=language)


def test_python_index_finds_definitions_and_imports_not_comments():
    text = (
        "import redis\n"
        "from fastapi import FastAPI\n"
        "# kafka is only mentioned in a comment\n"
        "def test_cache():\n"
        "    return redis.Redis()\n"
    )
    index = build_index([_file("app.py", text), _file("test_app.py", text, kind="test")])
    redis_hit = index.find(("redis",))
    assert redis_hit is not None
    assert redis_hit[0] == "import"
    assert index.definitions(("test_cache",))
    assert index.test_count() == 1
    assert index.find(("kafka",)) is None


def test_js_index_finds_functions_classes_imports_and_ignores_strings():
    text = (
        "import { createServer } from 'node:http';\n"
        "// redis only in a comment\n"
        "const msg = 'mongodb';\n"
        "export function start() { return createServer(); }\n"
        "class Store {}\n"
    )
    index = build_index([_file("server.js", text, language="javascript")])
    assert index.find(("node:http",))[0] == "import"
    assert index.definitions(("start",))[0].kind == "function"
    assert index.definitions(("Store",))[0].kind == "class"
    assert index.find(("redis",)) is None
    assert index.find(("mongodb",)) is None


def test_aliases_and_typos_merge_into_lexicon():
    assert "k8s" in lexicon.TECHNOLOGIES["kubernetes"]
    assert "postgres" in lexicon.TECHNOLOGIES["postgresql"]
    assert "kuberneties" in lexicon.TECHNOLOGIES["kubernetes"]
    assert "js" in lexicon.LANGUAGES["javascript"]
    assert lexicon.form_in("k8s", lexicon.form_in and "use k8s for deploy")
    assert lexicon.normalize_typos("deployed on kuberneties") == "deployed on kubernetes"


def test_pdf_decodes_tex_ligatures_and_symbol_bullets_without_a_cmap():
    assert pdf._decode_text("\x0c", "cp1252", {}) == "fi"
    assert pdf._decode_text("\x0f", "cp1252", {}) == "ffl"
    assert pdf._decode_text("\x0f", "symbol", {}) == "\u2022"
    assert pdf._decode_text("j", "icon", {}) == ""
