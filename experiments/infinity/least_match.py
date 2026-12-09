"""Evaluate saved least repairs (rho) on concrete events: the rho detector of E6-A1.

A least repair is computed per assignment group v of a rule's non-command-line atoms, as a class
NFA H_v with L(H_v) = L_v | tau+(L_v) (exp_certify.py --mode least --save-least DIR). The
repaired rule rho flags an event e when:
- the original rule matches e (B0), or
- e's values of the non-command-line atoms fall in a group v whose repair was saved, and
  e's CommandLine is in L(H_v).

Membership is decided on characters: each character is mapped to its class by the certificate's
class table, then H_v is simulated. Groups whose least repair was not built (timeout, memory,
infeasible) are reported as missing, so rho is reported for complete (rule, tool, profile)
units only.
"""
from __future__ import annotations

import bisect
import glob
import gzip
import os
import pickle
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

from ruleproof import matcher, robustness as rb  # noqa: E402


def _ivs(s):
    out = []
    for part in s.split(","):
        lo, _, hi = part.partition("-")
        out.append((int(lo), int(hi or lo)))
    return out


class SavedRepair:
    """One group's least repair, loaded from a --save-least file."""

    def __init__(self, obj):
        self.key, self.tool, self.profile = obj["key"], obj["tool"], obj["profile"]
        self.group, self.cubes, self.free = obj["group"], obj["cubes"], obj["free"]
        self.outcome = obj["outcome"]
        cl = sorted((lo, hi, k) for k, lo, hi in obj["classes"])
        self._lo = [lo for lo, _, _ in cl]
        self._cls = [k for _, _, k in cl]
        H = obj["H"]
        self.init, self.fin = set(H["init"]), set(H["fin"])
        self.eps, self.lab = {}, {}
        for q, lab, q2 in H["edges"]:
            if lab is None:
                self.eps.setdefault(q, []).append(q2)
            else:
                self.lab.setdefault(q, []).append((_ivs(lab), q2))

    def cls(self, ch: str) -> int:
        return self._cls[bisect.bisect_right(self._lo, ord(ch)) - 1]

    def _close(self, S):
        stack, S = list(S), set(S)
        while stack:
            q = stack.pop()
            for q2 in self.eps.get(q, ()):
                if q2 not in S:
                    S.add(q2)
                    stack.append(q2)
        return S

    def accepts(self, text: str) -> bool:
        S = self._close(self.init)
        for ch in text:
            c = self.cls(ch)
            S = self._close({q2 for q in S for ivs, q2 in self.lab.get(q, ())
                             if any(lo <= c <= hi for lo, hi in ivs)})
            if not S:
                return False
        return bool(S & self.fin)

    def in_group(self, event):
        """True / False, or None when an atom's truth on the event is not fixed (abstain)."""
        try:
            for cube in self.cubes:
                if all(rb._atom_holds_on_event(self.free[k], event) == b for k, b in cube.items()):
                    return True
            return False
        except rb._Abstain:
            return None


def load_dir(dirname):
    """{(rule, title, tool, profile): [SavedRepair]}"""
    out = {}
    for fn in sorted(glob.glob(os.path.join(dirname, "*.pkl.gz"))):
        with gzip.open(fn, "rb") as fh:
            r = SavedRepair(pickle.load(fh))
        out.setdefault((r.key[0], r.key[1], r.tool, r.profile), []).append(r)
    return out


def rho_flags(repairs, event, b0_match):
    """Does rho flag the event? True / False, or None if a group decision abstained."""
    if b0_match:
        return True
    cl = event.get(rb.DEFAULT_TARGET)
    if cl is None:
        return False
    text = matcher._text(cl)
    undecided = False
    for r in repairs:
        m = r.in_group(event)
        if m is None:
            undecided = True
        elif m:
            return r.accepts(text)
    return None if undecided else False
