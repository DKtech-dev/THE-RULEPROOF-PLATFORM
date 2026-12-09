"""Decision API: satisfiability of a rule and the relation between two rules."""

import time
from decimal import Decimal

from .casefold import unicode_version
from .model import mk_and, mk_not
from .rule import Rule
from .yamlload import YInt, YBool, YDec, Ambiguous

ENGINES = ("z3", "cvc5", "enum")


def jsonable(x):
    if isinstance(x, dict):
        return {k: jsonable(v) for k, v in x.items()}
    if isinstance(x, list):
        return [jsonable(v) for v in x]
    if isinstance(x, YInt):
        return x.value
    if isinstance(x, YBool):
        return x.value
    if isinstance(x, YDec):
        return {"decimal": x.text}
    if isinstance(x, Ambiguous):
        return {"ambiguous_plain_scalar": x.text}
    if isinstance(x, Decimal):
        return str(x)
    return x


def _run(engine, formula, timeout):
    if engine == "enum":
        from .enumerate import enum_solve
        return enum_solve(formula)
    from .smt import solve
    return solve(formula, engine, timeout)


def solve_formula(formula, engines=("z3",), timeout=5.0):
    """Run one or several engines; combine conservatively."""
    per = {e: _run(e, formula, timeout) for e in engines}
    statuses = {e: r["status"] for e, r in per.items()}
    out = {"engines": list(engines), "per_engine": per, "reasons": [],
           "time_s": round(sum(r.get("time_s", 0) for r in per.values()), 4)}
    vals = set(statuses.values())
    if "sat" in vals and "unsat" in vals:
        out["status"] = "unknown"
        out["reasons"].append(f"ENGINE DISAGREEMENT: {statuses}")
        out["disagreement"] = True
        out["witness"] = None
        return out
    for st in ("sat", "unsat"):
        if st in vals:
            out["status"] = st
            src = next(e for e in engines if statuses[e] == st)
            out["decided_by"] = [e for e in engines if statuses[e] == st]
            out["witness"] = per[src].get("witness") if st == "sat" else None
            return out
    out["status"] = "unsupported" if vals == {"unsupported"} else "unknown"
    out["witness"] = None
    for e, r in per.items():
        out["reasons"].extend(f"{e}: {x}" for x in r.get("reasons", []))
    return out


def _rule_info(rule: Rule):
    return {"path": rule.path, "title": rule.title, "supported": rule.supported,
            "unsupported_reason": rule.unsupported, "unsupported_kind": rule.unsupported_kind,
            "notes": rule.notes}


def _meta(engines, timeout):
    import platform
    return {"engines": list(engines), "timeout_s": timeout,
            "python": platform.python_version(), "unicode": unicode_version(),
            "event_model": "scalar-v1 (oracle interpretation, see DESIGN.md)"}


def check_sat(rule: Rule, engines=("z3",), timeout=5.0):
    t0 = time.monotonic()
    out = {"rule": _rule_info(rule), "meta": _meta(engines, timeout)}
    if not rule.supported:
        out.update(status="unsupported", witness=None, reasons=[rule.unsupported])
    else:
        r = solve_formula(rule.formula, engines, timeout)
        out.update(status=r["status"], witness=r["witness"], reasons=r["reasons"], result=r)
    out["time_s"] = round(time.monotonic() - t0, 4)
    return out


def _derive(a_not_b, b_not_a):
    if a_not_b == "unsat" and b_not_a == "unsat":
        return "equivalent"
    if a_not_b == "unsat" and b_not_a == "sat":
        return "A_strictly_narrower_than_B"
    if a_not_b == "sat" and b_not_a == "unsat":
        return "B_strictly_narrower_than_A"
    if a_not_b == "sat" and b_not_a == "sat":
        return "incomparable"
    if a_not_b == "unsat":
        return "A_subset_of_B (converse undetermined)"
    if b_not_a == "unsat":
        return "B_subset_of_A (converse undetermined)"
    return "unknown"


def relation(ra: Rule, rb: Rule, engines=("z3",), timeout=5.0):
    t0 = time.monotonic()
    same_ls = ra.logsource == rb.logsource and ra.logsource is not None
    out = {"A": _rule_info(ra), "B": _rule_info(rb), "meta": _meta(engines, timeout),
           "logsource": {"identical": same_ls, "A": jsonable(ra.logsource),
                         "B": jsonable(rb.logsource)}}
    if not (ra.supported and rb.supported):
        out["status"] = "unsupported"
        out["reasons"] = [x for x in (ra.unsupported and f"A: {ra.unsupported}",
                                      rb.unsupported and f"B: {rb.unsupported}") if x]
        out["directions"] = {}
        out["detection_relation"] = None
        out["relation"] = None
        out["time_s"] = round(time.monotonic() - t0, 4)
        return out
    A, B = ra.formula, rb.formula
    queries = {
        "sat_A": A,
        "sat_B": B,
        "A_and_not_B": mk_and([A, mk_not(B)]),
        "B_and_not_A": mk_and([B, mk_not(A)]),
        "A_and_B": mk_and([A, B]),
    }
    dirs = {k: solve_formula(q, engines, timeout) for k, q in queries.items()}
    out["directions"] = dirs
    det = _derive(dirs["A_and_not_B"]["status"], dirs["B_and_not_A"]["status"])
    out["detection_relation"] = det
    out["overlap"] = {"sat": "overlapping", "unsat": "disjoint"}.get(dirs["A_and_B"]["status"], "unknown")
    out["status"] = "same-logsource" if same_ls else "logsource-differs"
    out["relation"] = det if same_ls else None
    out["timings"] = {k: v["time_s"] for k, v in dirs.items()}
    out["time_s"] = round(time.monotonic() - t0, 4)
    return out
