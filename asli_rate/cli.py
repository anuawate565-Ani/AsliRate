"""CLI for AsliRate: check, analyze, purge (§15.3, §18.9)."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from pydantic import ValidationError

from asli_rate.config import (
    APR_CONVENTION,
    DOCUMENTS_DIR,
    ENGINE_VERSION,
    META_PATH,
    get_retention_days,
    is_gemini_key_present,
    resolve_mode,
)
from asli_rate.domain.enums import ReconCode, ReconSeverity, ReconStatus
from asli_rate.domain.schemas import AnalyzeResponse, Offer, Reconciliation, ReconIssue
from asli_rate.engine.analyze import analyze_offer
from asli_rate.engine.errors import IrrError, UnsupportedStructure
from asli_rate.extract.reconcile import reconcile_offer
from asli_rate.services import service, storage


def _cmd_check() -> int:
    retention = get_retention_days()
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    ok_count = 0
    review_count = 0
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_db = str(Path(tmpdir) / "check.db")
        for stem, fmeta in sorted(meta["fixtures"].items()):
            doc_path = DOCUMENTS_DIR / f"{stem}.txt"
            if not doc_path.exists():
                print(f"MISSING document: {stem}", file=sys.stderr)
                return 1
            resp = service.run_text(
                doc_path.read_text(encoding="utf-8"),
                mode="offline",
                db_path=tmp_db,
            )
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


def _analyze_json_offer(path: Path) -> AnalyzeResponse:
    raw = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    offer = Offer.model_validate(raw)
    rmeta = reconcile_offer(offer)
    recon = rmeta.reconciliation
    if recon.status != ReconStatus.PASS or recon.offer is None:
        blocking = [i for i in recon.issues if i.severity == ReconSeverity.BLOCKING]
        reason: ReconCode | None = None
        if any(not isinstance(i.code, ReconCode) for i in blocking):
            reason = ReconCode.UNSUPPORTED_STRUCTURE
        else:
            for i in blocking:
                if isinstance(i.code, ReconCode):
                    reason = i.code
                    break
        return AnalyzeResponse(
            status="needs_review",
            reason_code=reason or ReconCode.UNSUPPORTED_STRUCTURE,
            reconciliation=recon,
            analysis=None,
        )
    try:
        analysis = analyze_offer(recon.offer)
    except UnsupportedStructure as exc:
        issue = ReconIssue(
            code=exc.reason_code,
            severity=ReconSeverity.BLOCKING,
            path=exc.path,
            message=exc.message,
        )
        return AnalyzeResponse(
            status="needs_review",
            reason_code=ReconCode.UNSUPPORTED_STRUCTURE,
            reconciliation=Reconciliation(
                status=ReconStatus.NEEDS_REVIEW,
                issues=[*recon.issues, issue],
                draft=recon.draft,
                offer=recon.offer,
            ),
            analysis=None,
        )
    except IrrError as exc:
        code = "UNSUPPORTED_NEGATIVE_IRR" if exc.code == "NO_BRACKET" else "UNSUPPORTED_APR_RANGE"
        from asli_rate.domain.enums import UnsupportedCode

        issue = ReconIssue(
            code=UnsupportedCode(code),
            severity=ReconSeverity.BLOCKING,
            path="",
            message="Cash flows fall outside the supported IRR domain.",
        )
        return AnalyzeResponse(
            status="needs_review",
            reason_code=ReconCode.UNSUPPORTED_STRUCTURE,
            reconciliation=Reconciliation(
                status=ReconStatus.NEEDS_REVIEW,
                issues=[*recon.issues, issue],
                draft=recon.draft,
                offer=recon.offer,
            ),
            analysis=None,
        )
    return AnalyzeResponse(
        status="ok",
        reason_code=None,
        reconciliation=recon,
        analysis=analysis,
    )


def _cmd_analyze(file_path: str) -> int:
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        print("File not found.", file=sys.stderr)
        return 2
    try:
        if path.suffix.lower() == ".json":
            resp = _analyze_json_offer(path)
        else:
            resp = service.run_file(path.read_bytes(), path.name, mode="offline")
    except (json.JSONDecodeError, UnicodeDecodeError, ValidationError):
        print("Input file failed validation.", file=sys.stderr)
        return 2
    except service.NotCached:
        print("Document is not in the bundled synthetic cache.", file=sys.stderr)
        return 2
    except service.TooLarge:
        print("Input file exceeds the configured size limit.", file=sys.stderr)
        return 2
    except service.UnsupportedFile:
        print("Unsupported file type or unreadable document.", file=sys.stderr)
        return 2
    except (OSError, ValueError):
        print("Could not analyze input file.", file=sys.stderr)
        return 2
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
