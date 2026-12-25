"""CLI for AsliRate: check, analyze, purge (§15.3, §18.9)."""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from asli_rate.config import (
    APR_CONVENTION,
    DOCUMENTS_DIR,
    ENGINE_VERSION,
    META_PATH,
    get_retention_days,
    is_gemini_key_present,
    resolve_mode,
)
from asli_rate.domain.schemas import Offer
from asli_rate.engine.analyze import analyze_offer
from asli_rate.engine.errors import IrrError, UnsupportedStructure
from asli_rate.services import service, storage


def _cmd_check() -> int:
    retention = get_retention_days()
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    ok_count = 0
    review_count = 0
    for stem, fmeta in sorted(meta["fixtures"].items()):
        doc_path = DOCUMENTS_DIR / f"{stem}.txt"
        if not doc_path.exists():
            print(f"MISSING document: {stem}", file=sys.stderr)
            return 1
        resp = service.run_text(doc_path.read_text(encoding="utf-8"), mode="offline")
        if resp.status != fmeta["expected_status"]:
            print(
                f"MISMATCH {stem}: got {resp.status}, expected {fmeta['expected_status']}",
                file=sys.stderr,
            )
            return 1
        if resp.status == "ok":
            ok_count += 1
        else:
            review_count += 1
    print(
        json.dumps(
            {
                "status": "ok",
                "engine_version": ENGINE_VERSION,
                "apr_convention": APR_CONVENTION,
                "mode": resolve_mode(),
                "gemini_key_present": is_gemini_key_present(),
                "retention_days": retention,
                "fixtures_ok": ok_count,
                "fixtures_needs_review": review_count,
            },
            indent=2,
        )
    )
    return 0


def _cmd_analyze(file_path: str) -> int:
    path = Path(file_path)
    if not path.exists():
        print(f"File not found: {file_path}", file=sys.stderr)
        return 2
    if path.suffix.lower() == ".json":
        raw = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
        offer = Offer.model_validate(raw)
        try:
            analysis = analyze_offer(offer)
        except (UnsupportedStructure, IrrError) as exc:
            print(json.dumps({"status": "needs_review", "reason": str(exc)}, indent=2))
            return 0
        print(json.dumps({"status": "ok", "analysis": analysis.model_dump(mode="json")}, indent=2))
        return 0
    resp = service.run_file(path.read_bytes(), path.name, mode="offline")
    print(json.dumps(resp.model_dump(mode="json"), indent=2))
    return 0


def _cmd_purge() -> int:
    removed = storage.purge_expired()
    print(f"Purged {removed} expired audit row(s).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="asli_rate.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="Run offline fixture & configuration self-check")
    p_analyze = sub.add_parser("analyze", help="Analyze an offer JSON, TXT, or text-PDF file")
    p_analyze.add_argument("path", help="Path to offer JSON or document file")
    sub.add_parser("purge", help="Purge expired SQLite audit rows")

    args = parser.parse_args(argv)
    if args.command == "check":
        return _cmd_check()
    if args.command == "analyze":
        return _cmd_analyze(args.path)
    if args.command == "purge":
        return _cmd_purge()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
