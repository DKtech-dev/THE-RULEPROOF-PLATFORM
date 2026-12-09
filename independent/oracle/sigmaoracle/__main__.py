"""CLI:
    python -m sigmaoracle relation A.yml B.yml [--json] [--engine z3|cvc5|enum|all] [--timeout S]
    python -m sigmaoracle sat A.yml [--json] [--engine ...] [--timeout S]
    python -m sigmaoracle match A.yml event.json [--json]
"""

import argparse
import json
import sys

from .decide import ENGINES, check_sat, relation
from .errors import Unsupported
from .matcher import load_event, match
from .rule import load_rule


def _engines(s):
    if s == "all":
        return ENGINES
    return tuple(x for x in s.split(",") if x)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sigmaoracle")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, nargs in (("relation", 2), ("sat", 1)):
        p = sub.add_parser(name)
        p.add_argument("rules", nargs=nargs)
        p.add_argument("--json", action="store_true")
        p.add_argument("--engine", default="z3", help="z3, cvc5, enum, comma list, or all")
        p.add_argument("--timeout", type=float, default=5.0, help="seconds per solver query")
    p = sub.add_parser("match")
    p.add_argument("rule")
    p.add_argument("event")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "match":
        rule = load_rule(a.rule)
        try:
            ev = load_event(a.event)
            r = match(rule, ev)
            reason = rule.unsupported
        except (Unsupported, ValueError) as e:
            r, reason = None, str(e)
        out = {"rule": a.rule, "event": a.event, "match": r, "reason": reason}
        print(json.dumps(out, ensure_ascii=False, indent=1) if a.json else json.dumps(r))
        return 0
    engines = _engines(a.engine)
    for e in engines:
        if e not in ENGINES:
            ap.error(f"unknown engine {e}")
    if a.cmd == "sat":
        out = check_sat(load_rule(a.rules[0]), engines, a.timeout)
        if a.json:
            print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
        else:
            print(out["status"], json.dumps(out.get("witness"), ensure_ascii=False), *out.get("reasons", []))
        return 0
    out = relation(load_rule(a.rules[0]), load_rule(a.rules[1]), engines, a.timeout)
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
    else:
        print(out["status"], out.get("detection_relation"),
              {k: v["status"] for k, v in out.get("directions", {}).items()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
