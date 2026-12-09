"""E2-ii amendment A1 (account C): the monotonicity premise of P-ii-1, decided per unit.

tau+ for (profile, tool) is the chain stage_sfts(profile, tool, domain): Domain, BMP, Tokenise,
TypeOK, the modifier stages, Erase. In argfuscator_global.GlobalModel.__init__ only `typeok`
depends on `tool`; tok, the modifier stages and erase are built from the profile alone. So if
  (1) L(type_ok(p, tool)) <= L(type_ok(p, None))   (decided here, sfa.included), and
  (2) every other stage of the two chains is the same automaton or transducer (checked here:
      equal stage names and equal structural signatures, i.e. start, final and transitions
      with their guards and outputs, for every stage except TypeOK),
then, since the image of a language through a composition of relations and restrictions is
monotone in each restriction, tau_i(L) <= tau_ii(L) for every L and every group, hence
rho_i = L | tau_i(L) <= L | tau_ii(L) = rho_ii. This is an exact decision of the premise by the
Python procedure plus a paper argument; it is not a certificate and not a group-level check.

  python e2ii_premise.py --units UNITS.jsonl --rules DIR --models DIR
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import certify  # noqa: E402
import exp_certify as xc  # noqa: E402
from ruleproof import argfuscator_global as ag, sfa  # noqa: E402


def sig(obj):
    """Structural signature of an SNFA or SFT (start, final, transitions with guards as repr)."""
    eps = getattr(obj, "eps", None)
    return (sorted(obj.start), sorted(obj.final),
            [sorted(repr(e) for e in row) for row in obj.trans],
            None if eps is None else [sorted(repr(e) for e in row) for row in eps])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--units", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--models", required=True)
    a = ap.parse_args()
    xc.load(a.rules, a.models)
    done, res = set(), {"units": 0, "pairs_checked": 0, "premise_true": 0, "premise_false": 0,
                        "premise_undecided": 0, "other_stages_same": 0}
    for line in open(a.units):
        rule, title, tool, pidx, domain = json.loads(line)
        res["units"] += 1
        if (tool, pidx, domain) in done:
            continue
        done.add((tool, pidx, domain))
        p = xc._profile(tool, pidx)
        s1 = certify.stage_sfts(p, tool, domain)
        s2 = certify.stage_sfts(p, None, domain)
        same = ([n for n, _ in s1] == [n for n, _ in s2] and
                all(sig(o1) == sig(o2) for (n, (_, o1)), (_, (_, o2)) in zip(s1, s2)
                    if n != "TypeOK"))
        res["other_stages_same"] += same
        ok, _ = sfa.included(ag.GlobalModel.of(p, tool).typeok, ag.GlobalModel.of(p, None).typeok)
        res["pairs_checked"] += 1
        res["premise_true" if ok is True else "premise_false" if ok is False
            else "premise_undecided"] += 1
    print(json.dumps(res))


if __name__ == "__main__":
    main()
