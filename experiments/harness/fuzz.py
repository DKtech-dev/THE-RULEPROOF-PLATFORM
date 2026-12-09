"""Whole-pipeline differential fuzzer: random rules; UNSAT/EQUIVALENT claims vs exhaustive enumeration."""
import sys, random, itertools, json
from decimal import Decimal
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__file__), '..', '..', 'src'))
from ruleproof.sigma import compile_rule
from ruleproof import analyses as A, matcher

VALS = ["", "a", "A", "ab", "ba", "b", "a\n", "5", "10", "-1", "1e1", " 5", "5.0", "x*y", "\\", "K", "K", "abab", None]
F = ["F1", "F2"]
MODS = [[], ["contains"], ["startswith"], ["endswith"], ["cased"], ["contains", "cased"], ["re"], ["re", "i"],
        ["gt"], ["lte"], ["exists"], ["contains", "all"], ["endswith", "windash"]]
PATS = ["a", "A", "ab", "b", "*", "?", "a*", "*b", "\\*", "x\\*y", "5", "1", "k", ""]
REGS = ["^a", "a$", "a\\Z", "^$", "b", "a|b", "^a.*b$", "[^a]", "(?i)K", "^.?$", "\\d", "\\n", "^a$\\n?"]

def rnd_item(r):
    f = r.choice(F); m = r.choice(MODS)
    if m and m[0] == "re":
        v = r.choice(REGS)
    elif m and m[0] in ("gt", "lte"):
        v = r.choice([5, 1, Decimal("5.0"), 10, -1])
    elif m == ["exists"]:
        v = r.choice([True, False])
    else:
        v = r.choice(PATS + [None]) if not m else r.choice(PATS)
    key = "|".join([f] + m)
    if "all" in m:
        v = r.sample(PATS, 2)
    elif r.random() < 0.3 and m != ["exists"]:
        v = [v, r.choice(PATS)] if not (m and m[0] in ("gt", "lte", "re")) else [v]
    return key, v

def rnd_search(r):
    if r.random() < 0.15:
        return [r.choice(["a", "b", "5", "ab"])] + ([r.choice(PATS)] if r.random() < .5 else [])
    d = {}
    for _ in range(r.randint(1, 2)):
        k, v = rnd_item(r)
        d[k] = v
    return d

def rnd_cond(r, ids, depth=0):
    x = r.random()
    if depth > 2 or x < 0.35:
        return r.choice(ids)
    if x < 0.5:
        return "not " + rnd_cond(r, ids, depth + 1)
    if x < 0.6:
        return r.choice(["1 of sel*", "all of sel*", "1 of them"])
    op = r.choice(["and", "or"])
    return f"({rnd_cond(r, ids, depth+1)} {op} {rnd_cond(r, ids, depth+1)})"

def rnd_rule(r):
    n = r.randint(1, 3)
    ids = [f"sel{i}" for i in range(n)]
    det = {i: rnd_search(r) for i in ids}
    det["condition"] = rnd_cond(r, ids)
    return {"title": "t", "logsource": {"product": "x"}, "detection": det}

PROFILE = "scalar-v1"
LISTS = [[], [None], ["a", "b"], ["A", "5"], ["ab", "10"], ["x*y", ""], ["a\n", "K"], ["-1", "1e1", "ba"]]


def events():
    extra = LISTS if PROFILE == "indexed-values-v1" else []
    for vals in itertools.product(VALS + extra + ["<absent>"], repeat=2):
        ev = {f: v for f, v in zip(F, vals) if v != "<absent>"}
        yield ev
        for extra in ("a", "ab", "5"):
            e2 = dict(ev); e2["Other"] = extra; yield e2

EVS = None

def main(seed, n):
    global EVS
    EVS = list(events())
    cfg = {"semantic_profile": PROFILE}
    ev = lambda doc, e, **k: matcher.evaluate(doc, e, semantic_profile=PROFILE, **k)
    r = random.Random(seed)
    bad = []
    stats = {"SAT": 0, "UNSAT": 0, "UNKNOWN": 0, "eq": 0}
    for it in range(n):
        doc = rnd_rule(r)
        rule = compile_rule(doc)
        if not rule.ok:
            continue
        res = A.check(rule, cfg)["rule_satisfiable"]
        stats[res["status"]] += 1
        if res["status"] == "UNSAT":
            for e in EVS:
                if ev(doc, e) is True:
                    bad.append(("false UNSAT", doc, e)); break
        # diff vs a mutated rule
        doc2 = json.loads(json.dumps(doc, default=str)) if False else None
        doc2 = rnd_rule(r) if r.random() < 0.5 else dict(doc, detection=dict(doc["detection"], condition=rnd_cond(r, [k for k in doc["detection"] if k != "condition"])))
        rule2 = compile_rule(doc2)
        if rule2.ok:
            d = A.diff(rule, rule2, cfg)
            if d["verdict"] in ("EQUIVALENT", "BROADENED", "NARROWED"):
                stats["eq"] += 1
                for e in EVS:
                    a, b = ev(doc, e), ev(doc2, e)
                    if a is None or b is None: continue
                    if (a and not b and d["lost_detections"]["status"] == "UNSAT") or (b and not a and d["new_matches"]["status"] == "UNSAT"):
                        bad.append(("false diff " + d["verdict"], doc, doc2, e)); break
        ex = A.exclusions(rule, cfg)
        for b in ex.get("branches", []):
            if b["suppresses_hits"]["status"] == "UNSAT":
                pass
        if ex.get("any_suppression") == "UNSAT":
            for e in EVS:
                if ev(doc, e) is False and ev(doc, e, shadow=True) is True:
                    bad.append(("false INERT", doc, e)); break
    print(seed, stats, len(bad))
    for b in bad[:5]:
        print(repr(b))

if __name__ == "__main__":
    if len(sys.argv) > 3:
        PROFILE = sys.argv[3]
    main(int(sys.argv[1]), int(sys.argv[2]))
