"""Static hygiene & spec checks for UI helpers and sample catalog."""

from __future__ import annotations

import ast
from pathlib import Path

from asli_rate.services import service
from ui.helpers import SAMPLE_DESCRIPTIONS

ROOT = Path(__file__).resolve().parent.parent


def test_ui_helpers_has_no_streamlit_or_floats() -> None:
    path = ROOT / "ui" / "helpers.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("streamlit")
        if isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("streamlit")
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            raise AssertionError(f"Float literal {node.value!r} found at line {node.lineno}")


def test_all_registered_fixtures_have_sample_descriptions() -> None:
    fixtures = service.list_fixtures()
    assert len(fixtures) == 13
    for f in fixtures:
        assert f.stem in SAMPLE_DESCRIPTIONS, f"Missing SAMPLE_DESCRIPTIONS entry for {f.stem}"
        meta = SAMPLE_DESCRIPTIONS[f.stem]
        assert meta["title"] and meta["summary"] and meta["learning"]


def test_no_secret_api_keys_committed_in_source() -> None:
    for folder in (ROOT / "asli_rate", ROOT / "api", ROOT / "ui"):
        for py in folder.rglob("*.py"):
            txt = py.read_text(encoding="utf-8")
            assert "AIzaSy" not in txt, f"Potential Google API key found in {py}"
            assert "sk-" not in txt or "task-" in txt, f"Potential key string found in {py}"
