"""Adversarial certificate harness.

For random rules in the literal fragment, under both semantic profiles:
1. every certificate that `certify` emits must verify, and its claim must hold on every event
   of a finite domain evaluated by the independent matcher;
2. for claims that are false (a counterexample exists in the domain), forged proof trees with
   the correct header must all be rejected by `verify`;
3. a verified `unsat` or inclusion claim must never contradict a replayed engine witness.
Usage: certfuzz.py SEED N
"""
import itertools
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))
from ruleproof import analyses, certificate as C, matcher  # noqa: E402
from ruleproof.sigma import compile_rule, dump_rule  # noqa: E402

FIELDS = ["F", "G"]
LITS = ["a", "A", "b", "ab", ""]
WILD = ["a", "ab", "b", "a*", "*b", "a?", "", "A", "ba", 5]
WILDCARDS = "--wild" in sys.argv or "--mods" in sys.argv
MODS = "--mods" in sys.argv
MOD_CHOICES = [["windash", "contains"], ["base64offset", "contains"], ["base64"], ["wide", "contains"],
               ["utf16le", "endswith"], ["windash"], ["contains"], [], ["windash", "startswith"]]
MOD_VALUES = ["-a", "/b", "ab", "a", "-ab"]
_MISSING = object()


def item(r):
    field = r.choice(FIELDS)
    kind = r.random()
    if kind < 0.15:
        return f"{field}|exists", r.choice([True, False])
    if kind < 0.25:
        return field, None
    if MODS:
        mods = r.choice(MOD_CHOICES)
        vals = r.sample(MOD_VALUES, r.randint(1, 3))
    elif WILDCARDS:
        mods = r.choice([[], ["contains"], ["startswith"], ["endswith"], ["contains", "all"], ["cased", "endswith"]])
        vals = r.sample(WILD, r.randint(1, 3))
    else:
        mods = r.choice([[], [], ["cased"], ["all"]])
        vals = r.sample(LITS, r.randint(1, 3))
    if "all" in mods or (len(vals) > 1 and r.random() < 0.7):
        return "|".join([field] + mods), vals
    return "|".join([field] + mods), vals[0]


def search(r):
    if r.random() < 0.2:
        return [dict([item(r)]), dict([item(r)])]
    return dict(item(r) for _ in range(r.randint(1, 2)))


def cond(r, ids, depth=0):
    x = r.random()
    if depth > 2 or x < 0.35:
        return r.choice(ids)
    if x < 0.5:
        return "not " + cond(r, ids, depth + 1)
    if x < 0.6:
        return r.choice(["1 of sel*", "all of sel*"])
    return f"({cond(r, ids, depth + 1)} {r.choice(['and', 'or'])} {cond(r, ids, depth + 1)})"


def rule(r):
    ids = [f"sel{i}" for i in range(r.randint(1, 3))]
    det = {i: search(r) for i in ids}
    det["condition"] = cond(r, ids)
    return {"title": "t", "logsource": {"product": "x"}, "detection": det}


def _instances(docs):
    """Strings that realise the rules' own expanded patterns (stars as '' or 'z'), for --mods."""
    out = {"", "z"}
    for doc in docs:
        for name, sel in doc["detection"].items():
            if name == "condition":
                continue
            for part in sel if isinstance(sel, list) else [sel]:
                for key, values in part.items():
                    mods = tuple(m.lower() for m in key.split("|")[1:] if m.lower() != "all")
                    for value in values if isinstance(values, list) else [values]:
                        try:
                            patterns = matcher._value_patterns(mods, value)
                        except Exception:  # noqa: BLE001 - unsupported combinations are skipped
                            continue
                        for pattern in patterns:
                            if pattern[0] != "wild":
                                continue
                            for fill in ("", "z"):
                                out.add("".join(fill if t is matcher._STAR else "q" if t is matcher._ONE else t
                                                for t in pattern[1]))
    return sorted(out)


def events(profile, docs=None):
    if MODS:
        strings = _instances(docs)
        strings = strings + [a + b for a in strings[:10] for b in strings[:10]]
        domain = [_MISSING, None] + strings
        if profile != "scalar-v1":
            domain += [[x, y] for x in strings[:8] for y in strings[:8] if x < y]
        for values in itertools.product(domain, repeat=len(FIELDS)):
            yield {f: v for f, v in zip(FIELDS, values) if v is not _MISSING}
        return
    if WILDCARDS:
        strings = [""] + ["".join(t) for n in range(1, 5) for t in itertools.product("abz5", repeat=n)] + ["A", "AB", "aB", "Ba"]
        if profile == "scalar-v1":
            domain = [_MISSING, None] + strings
        else:
            short = [s for s in strings if len(s) <= 2]
            domain = [_MISSING, None, [], [None]] + short + [[x, y] for x in short[:12] for y in short[:12] if x < y]
        for values in itertools.product(domain, repeat=len(FIELDS)):
            yield {f: v for f, v in zip(FIELDS, values) if v is not _MISSING}
        return
    if profile == "scalar-v1":
        domain = [_MISSING, None, "a", "A", "b", "ab", "", "zz"]
    else:
        domain = [_MISSING, None, [], [None], "a", ["A"], ["a", "b"], ["ab", "zz"], ["", "A"], ["zz"],
                  ["a", "ab", "b"], "b"]
    for values in itertools.product(domain, repeat=len(FIELDS)):
        yield {f: v for f, v in zip(FIELDS, values) if v is not _MISSING}


def holds(claim, docs, profile, evs):
    for ev in evs:
        a = matcher.evaluate(docs[0], ev, semantic_profile=profile)
        if claim == "unsat":
            if a is not False:
                return False, ev
            continue
        b = matcher.evaluate(docs[1], ev, semantic_profile=profile)
        if a is None or b is None:
            return False, ev
        if claim == "subsumes" and a and not b:
            return False, ev
        if claim == "equivalent" and a != b:
            return False, ev
    return True, None


def forge(r, partitions, depth=0):
    if depth > 3 or r.random() < 0.3 or not partitions:
        return 0
    field = r.choice(sorted(partitions))
    rest = {k: v for k, v in partitions.items() if k != field}
    size = len(partitions[field]) + (r.choice([0, 0, 0, -1, 1]))
    return [field, [forge(r, rest, depth + 1) for _ in range(max(size, 0))]]


def main(seed, n):
    r = random.Random(seed)
    stats = dict(certified=0, verified=0, false_claims=0, forged_rejected=0, unsupported=0, bad=0)
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(n):
            profile = r.choice(["scalar-v1", "indexed-values-v1"])
            claim = r.choice(["unsat", "subsumes", "equivalent"])
            docs = [rule(r)]
            if claim != "unsat":
                other = rule(r) if r.random() < 0.5 else dict(docs[0], detection=dict(
                    docs[0]["detection"], condition=cond(r, [k for k in docs[0]["detection"] if k != "condition"])))
                docs.append(other)
            paths = []
            for j, d in enumerate(docs):
                p = os.path.join(tmp, f"r{i}_{j}.yml")
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write(dump_rule(d))
                paths.append(p)
            evs = list(events(profile, docs))
            truth, counterexample = holds(claim, docs, profile, evs)
            try:
                cert = C.certify(paths, claim, semantic_profile=profile)
            except C.CertificateError as exc:
                if "counterexample" not in str(exc):
                    stats["unsupported"] += 1
                    continue
                cert = None
            if cert is not None:
                stats["certified"] += 1
                C.verify(cert, paths, semantic_profile=profile, claim=claim)
                stats["verified"] += 1
                if not truth:
                    stats["bad"] += 1
                    print("FALSE CERTIFIED CLAIM", profile, claim, docs, counterexample)
                rules = [compile_rule(d) for d in docs]
                cfg = {"semantic_profile": profile}
                engine = (analyses.check(rules[0], cfg)["rule_satisfiable"]["status"] if claim == "unsat"
                          else analyses.subsumes(rules[0], rules[1], cfg).status)
                if engine == "SAT":
                    stats["bad"] += 1
                    print("ENGINE WITNESS CONTRADICTS CERTIFICATE", profile, claim, docs)
                continue
            if truth:
                continue          # a counterexample outside the finite domain; not a soundness issue
            stats["false_claims"] += 1
            try:
                header, _, partitions = C._query(paths, claim, profile)
                make = lambda: forge(r, partitions)
            except C.CertificateError:
                header, _, atoms = C._query_v2(paths, claim, profile)
                fields = sorted({a[0] for a in atoms.atoms})
                def make(depth=0, used=()):
                    x = r.random()
                    if depth > 4 or x < 0.25:
                        return 0
                    if x < 0.45:
                        return ["empty", r.choice(fields)]
                    free = [i for i in range(len(atoms.atoms)) if i not in used] or [0]
                    i = r.choice(free)
                    return [i, make(depth + 1, used + (i,)), make(depth + 1, used + (i,))]
            for _ in range(30):
                forged = dict(header, proof=make())
                try:
                    C.verify(forged, paths, semantic_profile=profile, claim=claim)
                except C.CertificateError:
                    stats["forged_rejected"] += 1
                    continue
                stats["bad"] += 1
                print("FORGED PROOF ACCEPTED", profile, claim, docs, forged["proof"])
                break
    print(seed, stats)


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]))  # add --wild for the v2 wildcard fragment
