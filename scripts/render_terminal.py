"""Render real RuleProof command output as terminal-style SVG images for the documentation.

Usage: python scripts/render_terminal.py   (runs the commands below, writes docs/assets/term-*.svg)"""
import html
import os
import subprocess
import sys
import textwrap

import figure_style as fs

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
COMMANDS = {
    "term-check.svg": (["check", "examples/comparison/inert_alternatives.yml"], 6),
    "term-overlap.svg": (["overlap", "examples/overlap"], 8),
    "term-exclusions.svg": (["exclusions", "examples/rule_vss.yml"], 16),
    "term-diff.svg": (["diff", "examples/rule_v1.yml", "examples/rule_v2.yml"], 10),
    "term-repair.svg": (["repair", "examples/repair/raw_disk.yml", "--benign", "examples/repair/benign.jsonl"], 22),
    # A sequence: certify writes proof.json (shown as a redirect), then a separate checker verifies it.
    "term-verify.svg": ([(["certify", "examples/rule_v2.yml", "examples/rule_v1.yml", "--claim", "subsumes"], "proof.json"),
                         (["verify", "proof.json", "examples/rule_v2.yml", "examples/rule_v1.yml", "--claim", "subsumes"],
                          None)], 14),
}
WIDTH_CHARS, CHAR_W, LINE_H = 104, 7.6, 18
COLORS = {"bg": "#ffffff", "bar": fs.PAPER_2, "edge": fs.RULE, "fg": fs.INK, "dim": fs.MUTED, "prompt": fs.ACCENT_INK,
          "warn": fs.T_NARROW, "bad": fs.ERR, "good": fs.T_BROAD}


def colour(line):
    if any(word in line for word in ("EVADABLE_FREE", "NARROWED", "lost detections", "CHANGED")):
        return COLORS["warn"]
    if any(word in line for word in ("RECOMMEND", "UNSAT", "cannot suppress", "EQUIVALENT", "redundant identifier",
                                     "DUPLICATE", "REDUNDANT")):
        return COLORS["good"]
    if line.startswith(("      e.g.", "      bound witness", "  benign split", "  benefit/alert")):
        return COLORS["dim"]
    return COLORS["fg"]


def _run(args, workdir):
    env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"), COLUMNS="120")
    real = [os.path.join(workdir, a) if a == "proof.json" else a for a in args]
    return subprocess.run([sys.executable, "-m", "ruleproof", *real], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=300)


def _wrap(text):
    lines = []
    for raw in text.rstrip().splitlines():
        indent = len(raw) - len(raw.lstrip())
        lines.extend(textwrap.wrap(raw, WIDTH_CHARS, subsequent_indent=" " * (indent + 2)) or [""])
    return lines


def render(args, max_lines):
    import tempfile
    steps = args if isinstance(args[0], tuple) else [(args, None)]
    rows, code = [], 0
    with tempfile.TemporaryDirectory() as workdir:
        for step_args, redirect in steps:
            result = _run(step_args, workdir)
            code = result.returncode
            shown_cmd = "$ ruleproof " + " ".join(step_args) + (f" > {redirect}" if redirect else "")
            rows.append((shown_cmd, COLORS["prompt"]))
            if redirect:
                with open(os.path.join(workdir, redirect), "w", encoding="utf-8") as fh:
                    fh.write(result.stdout)
                continue
            lines = _wrap(result.stdout)
            shown = lines[:max_lines] + (["…"] if len(lines) > max_lines else [])
            rows.extend((l, colour(l)) for l in shown)
    args = steps[-1][0]
    width = int(WIDTH_CHARS * CHAR_W + 40)
    height = 44 + len(rows) * LINE_H + 16
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
           f'role="img" aria-label="Output of ruleproof {html.escape(args[0])}">',
           f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="12" fill="{COLORS["bg"]}" stroke="{COLORS["edge"]}"/>',
           f'<path d="M0.5 30 V12.5 a12 12 0 0 1 12 -12 H{width - 12.5} a12 12 0 0 1 12 12 V30 Z" fill="{COLORS["bar"]}" stroke="{COLORS["edge"]}"/>',
           fs.text(20, 20, "Terminal", 11.5, COLORS["dim"])]
    for i, (line, fill) in enumerate(rows):
        y = 52 + i * LINE_H
        out.append(fs.text(20, y, line, 12.5, fill, family=fs.MONO))
    out.append("</svg>\n")
    return "".join(out), code


def main():
    for name, (args, max_lines) in COMMANDS.items():
        svg, code = render(args, max_lines)
        fs.write(os.path.join(ROOT, "docs", "assets", name), svg)
        print(f"wrote {name} (exit {code})")


if __name__ == "__main__":
    main()
