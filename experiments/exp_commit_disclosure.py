"""E19: do SigmaHQ commit messages disclose the detections an edit removed?

RuleProof's history run (E18, in the 1.0.0rc3 evidence archive) decided, for each detection-relevant
rule edit, whether the old version matches an event the new one does not ("lost detections") and
the reverse, each satisfiable answer with a replayed witness event. This experiment joins those
verdicts with the commit message of the edit and asks how often a message that a reviewer reads
says that coverage was reduced.

Each message is put in the first class whose pattern it matches (case-insensitive):
  discloses  names a reduction or its usual reason: false positives, a filter or exclusion,
             tightening, narrowing, noise, removal
  cosmetic   describes only presentation or metadata: typos, formatting, titles, descriptions,
             references, tags, dates, authors, renames
  generic    anything else, including the "Update <file>.yml" default of GitHub's web editor
The patterns are below and are the whole method; they are a transparent heuristic, not a judgement
of intent. The comparison group is the edits RuleProof proved equivalent (no event changes). Edits
whose two versions declare different log sources are left out of every group, as RuleProof's diff
reports them undetermined. The message is the whole commit message without git trailers
("Co-authored-by:" and the like).

Usage:
  python experiments/exp_commit_disclosure.py --history e18-history.jsonl --sigma path/to/sigma \
      --out docs/evidence/e19-commit-disclosure.json [--witnesses 8]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter

DISCLOSES = re.compile(r"\bfps?\b|false[ -]?positiv|\bfilter|\bexclu|\bwhitelist|\ballow ?list|\btighten|\bnarrow|"
                       r"\breduc|\bnoise|\bnoisy|too broad|\brestrict|\bremov|\bdrop", re.I)
COSMETIC = re.compile(r"\btypos?\b|\bformat(?:s|ting|ted)?\b|\brefactor|\bclean ?up|\bstyle\b|\blint|\bindent|"
                      r"\bwhitespace|\bcosmetic|\brenam|\btitles?\b|\bdescriptions?\b|\breferences?\b|\btags?\b|"
                      r"\bmetadata\b|\bdates?\b|\bauthors?\b|\bspelling|\bgrammar", re.I)
# git trailers ("Co-authored-by: ...", "Signed-off-by: ...") are not the author's description of the edit
TRAILER = re.compile(r"^[A-Za-z][A-Za-z-]*-by:.*$", re.M)


def classify(message):
    message = TRAILER.sub("", message)
    if DISCLOSES.search(message):
        return "discloses"
    if COSMETIC.search(message):
        return "cosmetic"
    return "generic"


def messages(sigma, commits):
    out = subprocess.run(["git", "-C", sigma, "log", "--no-walk=unsorted", "--stdin", "--format=%H%x00%B%x01"],
                         input="\n".join(commits), capture_output=True, text=True, errors="replace").stdout
    found = {}
    for chunk in out.split("\x01"):
        chunk = chunk.strip("\n")
        if "\x00" in chunk:
            h, body = chunk.split("\x00", 1)
            found[h.strip()] = body.strip()
    return found


def group(rec):
    d = rec.get("dirs")
    if not d:
        return None
    if rec.get("oracle_status") == "logsource-differs":
        return None          # a log-source change is undetermined for RuleProof's diff: left out
    lost, gained = d["A_and_not_B"]["rp"], d["B_and_not_A"]["rp"]
    if lost == "SAT":
        return "lost"
    if lost == "UNSAT" and gained == "UNSAT":
        return "equivalent"
    if lost == "UNSAT" and gained == "SAT":
        return "broadened"
    return None


def witness(sigma, commit, path):
    """Re-run RuleProof on one edit and return its replayed lost-detection event."""
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for rev, name in ((f"{commit}^", "old.yml"), (commit, "new.yml")):
            text = subprocess.run(["git", "-C", sigma, "show", f"{rev}:{path}"], capture_output=True, text=True,
                                  errors="replace").stdout
            if not text.strip():
                return None
            p = os.path.join(tmp, name)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(text)
            files.append(p)
        try:
            r = subprocess.run([sys.executable, "-m", "ruleproof", "diff", *files, "--json", "--no-fail"],
                               capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            return None
    try:
        out = json.loads(r.stdout)
    except ValueError:
        return None
    if isinstance(out, list):
        out = out[0] if out else {}
    lost = out.get("lost_detections") or {}
    if not lost.get("witness_confirmed"):
        return None
    return {"verdict": out.get("verdict"), "event": lost.get("witness")}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--history", required=True)
    ap.add_argument("--sigma", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--witnesses", type=int, default=8)
    a = ap.parse_args()
    rows = [json.loads(line) for line in open(a.history, encoding="utf-8")]
    rows = [(r, g) for r in rows if (g := group(r))]
    msg = messages(a.sigma, sorted({r["commit"] for r, _ in rows}))
    table, subject_table, examples = Counter(), Counter(), []
    for r, g in rows:
        m = msg.get(r["commit"])
        if m is None:
            table[(g, "missing")] += 1
            continue
        c = classify(m)
        table[(g, c)] += 1
        subject = m.splitlines()[0] if m else ""
        subject_table[(g, classify(subject))] += 1
        if g == "lost" and c == "cosmetic" and classify(subject) == "cosmetic":
            examples.append({"commit": r["commit"], "path": r["path"], "message": m.splitlines()[0][:120]})
    examples.sort(key=lambda x: (x["path"], x["commit"]))
    picked = []
    for ex in examples:
        if len(picked) >= a.witnesses:
            break
        w = witness(a.sigma, ex["commit"], ex["path"])
        if w and w["event"]:
            picked.append(dict(ex, **w))
    groups = sorted({g for g, _ in table})
    result = {
        "experiment": "E19 commit-message disclosure of detection loss in SigmaHQ history",
        "inputs": {"history": os.path.basename(a.history), "sigma_head": subprocess.run(
            ["git", "-C", a.sigma, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()},
        "ruleproof_version": subprocess.run([sys.executable, "-m", "ruleproof", "--version"], capture_output=True,
                                            text=True).stdout.strip(),
        "unit": "rule edit (one file in one commit); a commit touching several rules counts once per rule",
        "patterns": {"discloses": DISCLOSES.pattern, "cosmetic": COSMETIC.pattern, "ignored_trailers": TRAILER.pattern},
        "counts": {g: {c: table[(g, c)] for c in ("discloses", "cosmetic", "generic", "missing")} for g in groups},
        "counts_subject_line_only": {g: {c: subject_table[(g, c)] for c in ("discloses", "cosmetic", "generic")} for g in groups},
        "cosmetic_subject_losses": len(examples),
        "examples": picked,
    }
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1)
        fh.write("\n")
    print(json.dumps(result["counts"], indent=1))


if __name__ == "__main__":
    main()
