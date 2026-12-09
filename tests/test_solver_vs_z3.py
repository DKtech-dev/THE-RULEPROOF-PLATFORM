"""Differential test: RuleProof solver vs an independent Z3 string-theory encoding, on
randomly generated Sigma detections (wildcards, contains/startswith/endswith, cased, null,
exists, |all, lists, nested boolean conditions with negation). Every SAT witness is also
replayed through the independent matcher."""
import random
import pytest
from ruleproof.sigma import compile_rule
from ruleproof.solver import solve
from ruleproof import matcher
from z3_oracle import z3_status

ALPHA = ["a", "b", "A", "\\", "-"]
FIELDS = ["Image", "CommandLine", "User"]
MODS = [[], ["contains"], ["startswith"], ["endswith"], ["cased"], ["contains", "cased"],
        ["endswith", "cased"], ["contains", "all"], ["startswith", "all"]]


def rnd_value(rng):
    s = "".join(rng.choice(ALPHA + ["*", "?"]) if rng.random() < 0.2 else rng.choice(ALPHA)
                for _ in range(rng.randint(0, 3)))
    return s


def rnd_map(rng):
    m = {}
    for _ in range(rng.randint(1, 2)):
        f = rng.choice(FIELDS)
        r = rng.random()
        if r < 0.08:
            m[f] = None
            continue
        if r < 0.14:
            m[f + "|exists"] = rng.random() < 0.5
            continue
        mods = rng.choice(MODS)
        key = "|".join([f] + mods)
        vals = [rnd_value(rng) for _ in range(rng.randint(1, 3))]
        m[key] = vals if len(vals) > 1 or "all" in mods else vals[0]
    return m


def rnd_cond(rng, ids, depth=0):
    if depth > 2 or rng.random() < 0.35:
        return rng.choice(ids)
    op = rng.choice(["and", "or", "not"])
    if op == "not":
        return f"not {rnd_cond(rng, ids, depth + 1)}"
    return f"({rnd_cond(rng, ids, depth + 1)} {op} {rnd_cond(rng, ids, depth + 1)})"


def rnd_rule(rng):
    ids = [f"s{i}" for i in range(rng.randint(1, 3))]
    det = {i: (rnd_map(rng) if rng.random() < 0.85 else [rnd_map(rng), rnd_map(rng)]) for i in ids}
    det["condition"] = rnd_cond(rng, ids)
    return {"title": "rnd", "logsource": {"category": "x"}, "detection": det}


@pytest.mark.parametrize("seed", range(1500))
def test_random_rule(seed):
    rng = random.Random(seed)
    doc = rnd_rule(rng)
    r = compile_rule(doc)
    assert r.ok, r.error
    for formula in (r.formula, ("not", r.formula)):
        mine = solve(formula)
        theirs = z3_status(formula)
        if theirs != "UNKNOWN":
            assert mine.status == theirs, (doc, mine, theirs)
        if mine.status == "SAT":
            want = formula is r.formula
            got = matcher.evaluate(doc, mine.witness)
            assert got == want, (doc, mine.witness, got)
