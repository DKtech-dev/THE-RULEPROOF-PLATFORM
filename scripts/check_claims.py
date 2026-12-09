"""Check the evidence index (docs/evidence/claims.yml) against the repository.

For every claim: required keys and a known evidence class; every referenced implementation,
test, result and document exists (a test may name a function as file::name); every registered
value appears verbatim in each document listed under appears_in. Finally, every figure in the
README (numbers with a thousands separator, a decimal point or a percent sign) must be a
registered value of some claim, so a figure cannot change in the README without its claim.

Usage: python scripts/check_claims.py
"""
from __future__ import annotations

from pathlib import Path
import re
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
CLASSES = {
    "formally-established": "follows from the algorithm under stated assumptions",
    "certificate-verified": "accepted by the separate certificate checker",
    "replay-confirmed": "a witness replayed by the independent matcher",
    "exhaustively-verified-bounded": "checked on every case of a bounded domain",
    "empirically-supported": "measured on stated data, no guarantee beyond it",
    "conditional": "holds under an explicitly stated assumption",
    "approximate": "an estimate with stated uncertainty",
}
REQUIRED = {"id", "claim", "class", "evidence", "limitations"}
FIGURE = re.compile(r"(?<![\w.])(?:\d+ of \d{1,3}(?:,\d{3})*|\d{1,3}(?:,\d{3})+|\d+\.\d+|\d+(?:\.\d+)?%)(?![\w.])")
IGNORED_FIGURES = {"3.10", "3.14", "2.17", "1.1"}      # Python, OpenSearch and YAML versions


def _exists(reference):
    path, _, name = reference.partition("::")
    target = ROOT / path.split("#")[0]
    if not target.exists():
        return False
    return not name or re.search(rf"^\s*def {re.escape(name)}\b", target.read_text(encoding="utf-8"), re.M) is not None


def main():
    claims = yaml.safe_load((ROOT / "docs" / "evidence" / "claims.yml").read_text(encoding="utf-8"))
    errors, registered, seen = [], set(), set()
    for claim in claims:
        cid = claim.get("id", "?")
        missing = REQUIRED - claim.keys()
        if missing:
            errors.append(f"{cid}: missing {sorted(missing)}")
        if cid in seen:
            errors.append(f"{cid}: duplicate id")
        seen.add(cid)
        if claim.get("class") not in CLASSES:
            errors.append(f"{cid}: unknown class {claim.get('class')!r}")
        evidence = claim.get("evidence") or {}
        for key in ("implementation", "tests", "results", "documents"):
            for reference in evidence.get(key, []):
                if not _exists(reference):
                    errors.append(f"{cid}: {key} reference does not exist: {reference}")
        for value in claim.get("values", []):
            registered.add(str(value))
            for document in claim.get("appears_in", []):
                text = (ROOT / document).read_text(encoding="utf-8")
                if str(value) not in text:
                    errors.append(f"{cid}: value {value!r} not found in {document}")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    prose = re.sub(r"<[^>]+>|https?://\S+|```.*?```", " ", readme, flags=re.S)
    for figure in sorted(set(FIGURE.findall(prose)) - IGNORED_FIGURES):
        if figure not in registered:
            errors.append(f"README figure {figure!r} is not a registered value of any claim")
    for error in errors:
        print(error)
    print(f"{len(claims)} claims checked, {len(errors)} problems")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
