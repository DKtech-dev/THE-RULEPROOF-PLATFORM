"""Generate docs/reference/cli.md from the argument parser, so the reference cannot drift.

Usage: python scripts/gen_cli_reference.py [--check]
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ["COLUMNS"] = "100"

from ruleproof.cli import build_parser  # noqa: E402

EXIT_CODES = """| Code | Meaning |
|---|---|
| 0 | analysis complete, no finding |
| 1 | analysis complete, at least one finding (for example a dead rule or lost detections) |
| 2 | usage error |
| 3 | incomplete: an unsupported construct, an exhausted budget, a rejected certificate or an unreadable input |
"""


def render():
    parser = build_parser()
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    out = ["# Command reference", "",
           "Generated from the command-line parser by `scripts/gen_cli_reference.py`; do not edit by hand.", "",
           "```text", parser.format_help().rstrip(), "```", "", "## Exit codes", "", EXIT_CODES]
    for name, sp in sub.choices.items():
        out += [f"## `ruleproof {name}`", "", "```text", sp.format_help().rstrip(), "```", ""]
    return "\n".join(out)


def main():
    target = ROOT / "docs" / "reference" / "cli.md"
    text = render()
    if "--check" in sys.argv:
        if not target.exists() or target.read_text(encoding="utf-8") != text:
            print("docs/reference/cli.md is out of date; run scripts/gen_cli_reference.py")
            return 1
        print("command reference up to date")
        return 0
    target.parent.mkdir(exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"wrote {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
