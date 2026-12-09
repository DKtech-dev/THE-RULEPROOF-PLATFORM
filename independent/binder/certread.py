"""Reader for the parts of a PCC certificate the binder needs: the class table and the class NFA
named as A in the claim. Format as documented in pcc/driver.ml (the checker's parser)."""

from __future__ import annotations

import gzip


class CertNFA:
    def __init__(self, init, fin, edges, nclasses):
        self.init = init
        self.fin = set(fin)
        self.n = 1 + max([0] + init + fin + [q for q, _l, _r in edges] + [r for _q, _l, r in edges])
        self.eps = [[] for _ in range(self.n)]
        self.out = [[] for _ in range(self.n)]   # (class bitmask, dst)
        for q, lab, r in edges:
            if lab is None:
                self.eps[q].append(r)
            else:
                m = 0
                for lo, hi in lab:
                    if hi >= nclasses:
                        raise ValueError(f"label class {hi} >= {nclasses}")
                    m |= ((1 << (hi - lo + 1)) - 1) << lo
                self.out[q].append((m, r))

    def closure(self, S):
        seen = set(S)
        st = list(S)
        while st:
            q = st.pop()
            for r in self.eps[q]:
                if r not in seen:
                    seen.add(r)
                    st.append(r)
        return frozenset(seen)


def _ivs(s):
    out = []
    for p in s.split(","):
        a, b = p.split("-")
        out.append((int(a), int(b)))
    return out


def read_cert(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    classes = None
    table = []
    nfas = {}
    claim = None
    meta = {}
    header = None
    cur = None
    with opener(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            i = line.find("#")
            if i >= 0:
                line = line[:i]
            w = line.split()
            if not w:
                continue
            if header is None:
                header = " ".join(w)
                continue
            if cur is not None:
                if w == ["end"]:
                    nfas[cur[0]] = cur[1]
                    cur = None
                else:
                    cur[1].append(w)
                continue
            if w[0] == "meta":
                meta[w[1] if len(w) > 1 else ""] = " ".join(w[2:])
            elif w[0] == "classes":
                classes = int(w[1])
            elif w[0] == "class":
                table.append((int(w[2]), int(w[3]), int(w[1])))
            elif w[0] == "nfa":
                cur = (w[1], [])
            elif w[0] in ("sft", "csft", "stage", "cstage", "inv", "rej", "wstage"):
                cur = ("__skip__" + w[0] + w[1], [])
            elif w[0] == "claim":
                claim = w[1:]
    if header not in ("PCC 1", "PCC 2"):
        raise ValueError(f"bad header {header!r}")
    # validate the class table: a partition of [0, 0x10FFFF]
    t = sorted(table)
    nxt = 0
    for lo, hi, k in t:
        if lo != nxt or hi < lo or not 0 <= k < classes:
            raise ValueError(f"class table is not a partition at {lo}")
        nxt = hi + 1
    if nxt != 0x110000:
        raise ValueError("class table does not cover all code points")
    if not claim:
        raise ValueError("no claim")
    aname = claim[1]
    lines = nfas[aname]
    init, fin, edges = [], [], []
    for w in lines:
        if w[0] == "i":
            init += [int(x) for x in w[1:]]
        elif w[0] == "f":
            fin += [int(x) for x in w[1:]]
        elif w[0] == "e":
            edges.append((int(w[1]), None if w[2] == "-" else _ivs(w[2]), int(w[3])))
        else:
            raise ValueError(f"bad nfa line {w}")
    return {"header": header, "classes": classes, "table": t, "claim": claim, "meta": meta,
            "A": CertNFA(init, fin, edges, classes)}
