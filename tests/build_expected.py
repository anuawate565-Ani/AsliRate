"""Deliberate generator for tests/expected/expected.json (§12.5).

Refuses to write unless --confirm-oracle-change is supplied.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF_PATH = ROOT / "tests" / "reference.py"
EXPECTED_PATH = ROOT / "tests" / "expected" / "expected.json"
META_PATH = ROOT / "fixtures" / "meta.json"
OFFERS_DIR = ROOT / "fixtures" / "offers"
BENCHMARK_PATH = ROOT / "tests" / "benchmarks" / "rbi_kfs_illustration.json"

sys.path.insert(0, str(ROOT))
from tests import reference  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Regenerate tests/expected/expected.json from oracle")
    parser.add_argument("--confirm-oracle-change", action="store_true", required=False)
    args = parser.parse_args()
    if not args.confirm_oracle_change:
        print("Refusing to overwrite expected.json without --confirm-oracle-change", file=sys.stderr)
        return 2

    oracle_sha = hashlib.sha256(REF_PATH.read_bytes()).hexdigest()
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))

    offers_out: dict[str, dict | None] = {}
    for stem, fmeta in sorted(meta["fixtures"].items()):
        if fmeta["expected_status"] != "ok":
            offers_out[stem] = None
            continue
        raw = json.loads((OFFERS_DIR / f"{stem}.json").read_text(encoding="utf-8"))
        offers_out[stem] = reference.compute_offer(raw, scenario=fmeta.get("scenario"))

    bench = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    bench_out = reference.compute_offer(bench["offer"])

    payload = {
        "oracle_sha256": oracle_sha,
        "offers": offers_out,
        "rbi_kfs_illustration": bench_out,
    }
    EXPECTED_PATH.parent.mkdir(parents=True, exist_ok=True)
    EXPECTED_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {EXPECTED_PATH} (oracle_sha256={oracle_sha})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
