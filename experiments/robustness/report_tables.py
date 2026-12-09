"""Markdown tables for docs/robustness-hardening.md §4, from the committed summaries.

Every number in §4 is printed by this script from ``data/*summary*.json``; nothing is typed by
hand. Files read (missing ones are skipped):

    universal_summary_{all,six,regular}.json   exp_universal.py
    exact_summary_{all,six,regular}.json       exp_exact.py
    crosscheck_summary.json                    exp_crosscheck.py
    recall_summary.json                        exp_recall.py
    amides_fidelity_exact.json                 amides_fidelity_exact.py

Usage: python report_tables.py [--data data/]
"""
from __future__ import annotations

import argparse
import json
import os

MODELS = ("all", "six", "regular")
LABEL = {"all": "all ten modifiers", "six": "six (previous model)", "regular": "regular four"}


def load(d, name):
    p = os.path.join(d, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def pct(a, b):
    return f"{a} ({100 * a / b:.1f}%)" if b else str(a)


def universal(d):
    rows = []
    for m in MODELS:
        s = load(d, f"universal_summary_{m}.json")
        if not s:
            continue
        for dom in ("trimmed", "all"):
            x = s[dom]
            pv = x["pair_verdicts"]
            n = sum(pv.values())
            prof = x["profile_verdicts"]
            rows.append(
                f"| {LABEL[m]} | {dom} | {s['rule_tool_pairs']} | {pct(pv.get('EVADABLE', 0), n)} | "
                f"{pct(pv.get('ROBUST', 0), n)} | {pv.get('UNDETERMINED', 0)} | {pv.get('INCOMPLETE', 0)} | "
                f"{s['timeouts'] + s['errors']} | {x['unique_rules_evadable']} | "
                f"{x['witness_replay'].get('CONFIRMED', 0)}/{prof.get('EVADABLE', 0)} |")
    if not rows:
        return ""
    head = ("| model | domain | rule-tool pairs | EVADABLE | ROBUST | UNDETERMINED | incomplete "
            "(a profile timed out) | pairs lost (timeout/crash) | rules evadable | witnesses replayed |\n"
            "|---|---|---|---|---|---|---|---|---|---|")
    return head + "\n" + "\n".join(rows)


def mechanisms(d):
    s = load(d, "universal_summary_all.json")
    if not s:
        return ""
    m = s["trimmed"]["evadable_profiles_by_mechanism_in_trace"]
    rows = [f"| {k} | {v} |" for k, v in sorted(m.items(), key=lambda kv: -kv[1])]
    return "| modifier in the witness's trace | EVADABLE profiles (trimmed) |\n|---|---|\n" + "\n".join(rows)


def undetermined(d):
    s = load(d, "universal_summary_all.json")
    if not s:
        return ""
    rows = []
    for dom in ("trimmed", "all"):
        for k, v in s[dom]["undetermined_reasons"].items():
            rows.append(f"| {dom} | {k or '(none)'} | {v} |")
    return ("| domain | UNDETERMINED reason (profile level) | profiles |\n|---|---|---|\n" + "\n".join(rows)
            if rows else "")


def hardening(d):
    rows = []
    for m in MODELS:
        s = load(d, f"universal_summary_{m}.json")
        if not s:
            continue
        h = s["hardening"]
        rows.append(
            f"| {LABEL[m]} | {h['attempted']} | {sum(h['timeout_or_error'].values())} | {h['emitted']} | "
            f"{h['p1_proved']} | {h['p3_proved']} | {h['p3_refuted_filter_entry']} | "
            f"{h['p3_refuted'] - h['p3_refuted_filter_entry']} | {h['median_seconds']} | "
            f"{h['benign_original_hits']} -> {h['benign_hardened_hits']} | {h['rules_with_new_benign_hits']} |")
    if not rows:
        return ""
    head = ("| model | rules attempted | timeout/error | emitted | P1 proved | P3 proved | "
            "P3 refuted: filter entry | P3 refuted: residual | median s | benign hits (orig -> hardened) | "
            "rules with new benign hits |\n|---|---|---|---|---|---|---|---|---|---|---|")
    return head + "\n" + "\n".join(rows)


def exact(d):
    rows = []
    for m in MODELS:
        s = load(d, f"exact_summary_{m}.json")
        if not s:
            continue
        for layer in ("A", "B"):
            x = s.get("layer_" + layer)
            if not x:
                continue
            rc = x["rule_command_verdicts"]
            n = sum(rc.values())
            rows.append(
                f"| {LABEL[m]} | {layer} | {n} | {pct(rc.get('EVADABLE', 0), n)} | {pct(rc.get('ROBUST', 0), n)} | "
                f"{rc.get('UNDETERMINED', 0)} | {x['unique_rules_evadable']} | "
                f"{x['witness_replay']['confirmed']}/{x['witness_replay']['confirmed'] + x['witness_replay']['refuted']} |")
    if not rows:
        return ""
    head = ("| model | layer | (rule, command) pairs | EVADABLE | ROBUST | UNDETERMINED | rules evadable | "
            "witnesses replayed |\n|---|---|---|---|---|---|---|---|")
    return head + "\n" + "\n".join(rows)


def crosscheck(d):
    s = load(d, "crosscheck_summary.json")
    if not s:
        return ""
    out = ["| check | (pair, profile, domain) checks | timeouts/errors | matched commands | per-command EVADABLE | "
           "generator outputs simulated | outputs missed | P1 losses | contradictions |",
           "|---|---|---|---|---|---|---|---|---|"]
    for k, name in (("robust", "ROBUST verdicts"), ("p3", "hardened rules (P1, P3)")):
        x = s.get(k) or {}
        out.append(f"| {name} | {x.get('checks', 0)} | {x.get('timeout', 0) + x.get('error', 0)} | "
                   f"{x.get('commands', 0)} | {x.get('per_command_EVADABLE', 0)} | {x.get('outputs', 0)} | "
                   f"{x.get('forward_misses', 0)} | {x.get('p1_lost', 0)} | "
                   f"{sum(1 for c in s.get('contradiction_examples', []) if c.get('check') == k)} |")
    out.append(f"\nTotal contradictions: {s['contradictions']}.")
    return "\n".join(out)


def recall(d):
    s = load(d, "recall_summary.json")
    if not s:
        return ""
    return ("| events | rules | replayed generator outputs | original rule detects | hardened rule detects | "
            "events with an original miss | events with a hardened miss |\n|---|---|---|---|---|---|---|\n"
            f"| {s.get('events', 0)} | {s.get('rules', 0)} | {s.get('replayed', 0)} | "
            f"{s.get('original_detects', 0)} ({s.get('original_recall')}) | "
            f"{s.get('hardened_detects', 0)} ({s.get('hardened_recall')}) | "
            f"{s.get('events_with_original_miss', 0)} | {s.get('events_with_hardened_miss', 0)} |")


def amides(d):
    s = load(d, "amides_fidelity_exact.json")
    if not s:
        return ""
    rows = [f"| {r['case']} | {r['component']} | {r['verdict']} | {r.get('replay') or ''} |" for r in s["records"]]
    return ("| AMIDES case | component | in ArgFuscator's support? | replay |\n|---|---|---|---|\n" + "\n".join(rows))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
    a = ap.parse_args(argv)
    for title, fn in (("Universal decision", universal), ("Mechanisms", mechanisms),
                      ("UNDETERMINED reasons", undetermined), ("Hardening", hardening),
                      ("Per-command decision", exact), ("Cross-check", crosscheck),
                      ("End-to-end recall", recall), ("AMIDES fidelity (exact generator)", amides)):
        t = fn(a.data)
        if t:
            print(f"#### {title}\n\n{t}\n")


if __name__ == "__main__":
    main()
