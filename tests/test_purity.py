"""Purity, independence, and oracle-hash integrity tests (§12.4, §12.5, §18.3)."""

from __future__ import annotations

import ast
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE_DIR = ROOT / "asli_rate" / "engine"
REFERENCE_PATH = ROOT / "tests" / "reference.py"
EXPECTED_PATH = ROOT / "tests" / "expected" / "expected.json"


def test_engine_has_no_floats() -> None:
    violations: list[str] = []
    for py_file in sorted(ENGINE_DIR.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, float):
                violations.append(f"{py_file.name}:{node.lineno}: float literal {node.value!r}")
            if isinstance(node, ast.Name) and node.id == "float":
                violations.append(f"{py_file.name}:{node.lineno}: float name reference")
    assert violations == [], f"Float usage found in engine: {violations}"


def test_engine_imports_pure_without_io() -> None:
    code = """
import builtins, os, pathlib, socket
import asli_rate.domain.schemas  # pre-load pydantic plugins before blocking I/O

def _blocked(*args, **kwargs):
    raise RuntimeError("I/O or env access attempted during engine import")

builtins.open = _blocked
socket.socket = _blocked
pathlib.Path.open = _blocked
pathlib.Path.read_text = _blocked
pathlib.Path.write_text = _blocked

import asli_rate.engine
import asli_rate.engine.analyze
import asli_rate.engine.apr
import asli_rate.engine.charges
import asli_rate.engine.compare
import asli_rate.engine.dates
import asli_rate.engine.errors
import asli_rate.engine.flags
import asli_rate.engine.money
import asli_rate.engine.regulatory
import asli_rate.engine.scenario
import asli_rate.engine.schedules
import asli_rate.engine.verdict
print("PURE_OK")
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr: {proc.stderr}\nstdout: {proc.stdout}"
    assert "PURE_OK" in proc.stdout


def test_oracle_does_not_import_asli_rate() -> None:
    source = REFERENCE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("asli_rate")
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert not mod.startswith("asli_rate")


def _canonical_sha256(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def test_expected_json_oracle_hash_matches() -> None:
    expected = json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))
    actual_sha = _canonical_sha256(REFERENCE_PATH.read_bytes())
    assert expected["oracle_sha256"] == actual_sha, (
        "Oracle changed. Regenerate deliberately, review the diff, then update the hash."
    )


def test_canonical_sha256_normalizes_crlf_and_lf() -> None:
    lf_bytes = b"line 1\nline 2\nline 3\n"
    crlf_bytes = b"line 1\r\nline 2\r\nline 3\r\n"
    assert _canonical_sha256(crlf_bytes) == _canonical_sha256(lf_bytes)
    assert _canonical_sha256(b"line 1\nline 2\nline 3!\n") != _canonical_sha256(lf_bytes)
    assert _canonical_sha256(b"line 1\rline 2\n") != _canonical_sha256(b"line 1\nline 2\n")


def test_analysis_is_deterministic_byte_identical() -> None:
    from asli_rate.engine import analyze_offer
    from asli_rate.services import service

    offer = service.load_fixture_offer("02_nbfc_flat_insured")
    a1 = analyze_offer(offer).model_dump_json()
    a2 = analyze_offer(offer).model_dump_json()
    assert a1 == a2
