"""Independent checks for the exact reference fragment and every verdict gate."""

import ast
import itertools
import random
import re
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from time import monotonic

import pytest
import z3

from ruleproof import analyses, matcher
from ruleproof.logic import Not
from ruleproof.product import search, union_nfa
from ruleproof.sigma import YamlAmbiguity, atom_nfa, compile_rule, compile_value, dump_rule, load_rules, load_yaml_docs
from ruleproof.solver import Budget, SAT, UNKNOWN, UNSAT, solve


def rule(condition="s", *, source=None, **items):
    return compile_rule({"logsource": {"product": "windows"} if source is None else source,
                         "detection": {"condition": condition, **items}})


@pytest.mark.parametrize("low,high", [
    (2**53, 2**53 + 2),
    ("0.10000000000000000000000001", "0.10000000000000000000000002"),
    ("1.00000000000000000001e400", "1.00000000000000000002e400"),
    ("-1.00000000000000000002e400", "-1.00000000000000000001e400"),
    ("1e-900", "2e-900"),
])
def test_narrow_open_intervals_have_exact_replayable_witnesses(low, high):
    # Bounds are numbers (an unquoted YAML decimal loads as Decimal); a quoted string bound is
    # unsupported because pySigma rejects it.
    as_number = (lambda v: Decimal(v) if isinstance(v, str) else v)
    r = rule("lo and hi", lo={"N|gt": as_number(low)}, hi={"N|lt": as_number(high)})
    result = analyses.check(r)["rule_satisfiable"]
    assert result["status"] == SAT, result
    assert Fraction(str(low)) < Fraction(result["witness"]["N"]) < Fraction(str(high))
    assert result["witness_confirmed"] is True


def test_comparison_on_quoted_string_is_unsupported():
    r = rule("s", s={"N|gt": "202"})
    out = analyses.check(r)["rule_satisfiable"]
    assert out["status"] == "UNKNOWN" and "pySigma rejects it" in out["reasons"][0]
    assert matcher.evaluate(r.doc, {"N": "300"}) is None


def test_yaml_preserves_numeric_lexemes_through_round_trip(tmp_path):
    p = tmp_path / "precision.yml"
    p.write_text("""detection:
  low: {Score|gt: 0.10000000000000000000000001}
  high: {Score|lt: 0.10000000000000000000000002}
  condition: low and high
""")
    r, = load_rules(p)
    assert r.ok
    # YAML 1.1, which pySigma deploys, rounds this bound to the float 0.1. The exact reading
    # would describe a rule that is never deployed, so the spelling is kept and the bound is
    # unsupported (independent review D3). Integers are exact in both readings.
    bound = r.doc["detection"]["low"]["Score|gt"]
    assert isinstance(bound, YamlAmbiguity) and bound.ours == Decimal("0.10000000000000000000000001")
    assert load_yaml_docs(dump_rule(r.doc)) == [r.doc]
    assert analyses.check(r)["rule_satisfiable"]["status"] == UNKNOWN
    # Plain keys such as `on` are Booleans under YAML 1.1, so pySigma would see a different
    # identifier name; they are refused rather than silently read as text (1.0.0rc2 certificate audit).
    q = tmp_path / "keys.yml"
    q.write_text("detection:\n  on: {Score: 1}\n  condition: on\n")
    keyed, = load_rules(q)
    assert not keyed.ok and "reads as True under YAML 1.1" in keyed.error
    p.write_text("detection:\n  low: {Score|gt: 9007199254740992}\n  high: {Score|lt: 9007199254740994}\n"
                 "  condition: low and high\n")
    r, = load_rules(p)
    result = analyses.check(r)["rule_satisfiable"]
    assert result["status"] == SAT and result["witness"]["Score"] == "9007199254740993"


@pytest.mark.parametrize("bad", [".inf", ".NaN", "true", '"1_000"', "1e1000000"])
def test_unmodelled_numeric_bounds_are_undetermined(bad):
    doc, = load_yaml_docs(f"detection: {{s: {{N|gt: {bad}}}, condition: s}}")
    assert analyses.check(compile_rule(doc))["rule_satisfiable"]["status"] == UNKNOWN


def test_independent_z3_numeric_differential():
    rng = random.Random(4219)
    values = ["-1e400", "-0.0000000000000000004", "0", ".10000000000000001",
              ".10000000000000002", str(2**53), str(2**53 + 1), str(2**53 + 2), "1e400"]
    ops = {"lt": lambda x, y: x < y, "lte": lambda x, y: x <= y,
           "gt": lambda x, y: x > y, "gte": lambda x, y: x >= y}
    variables = {f: (z3.Int("kind_" + f), z3.Real("value_" + f)) for f in ("X", "Y")}
    for _ in range(400):
        searches, encoded = {}, {}
        for i in range(6):
            name, field = f"s{i}", rng.choice(tuple(variables))
            kind, value = variables[field]
            op = rng.choice([*ops, "exists", "null"])
            if op == "exists":
                flag = rng.choice([True, False])
                searches[name] = {field + "|exists": flag}
                encoded[name] = (kind != 0) == flag
            elif op == "null":
                searches[name] = {field: None}
                encoded[name] = kind <= 1
            else:
                bound = rng.choice(values)
                searches[name] = {field + "|" + op: Decimal(bound)}
                q = Fraction(bound)
                encoded[name] = z3.And(kind == 3, ops[op](value, z3.Q(q.numerator, q.denominator)))
        condition = "s0 and (s1 or not s2) and (not s3 or s4) and s5"
        statement = z3.And(encoded["s0"], z3.Or(encoded["s1"], z3.Not(encoded["s2"])),
                           z3.Or(z3.Not(encoded["s3"]), encoded["s4"]), encoded["s5"])
        r = rule(condition, **searches)
        for positive in (True, False):
            oracle = z3.Solver()
            oracle.add(*(z3.And(kind >= 0, kind <= 3) for kind, _ in variables.values()))
            oracle.add(statement if positive else z3.Not(statement))
            verdict = oracle.check()
            assert verdict in (z3.sat, z3.unsat)
            expected = SAT if verdict == z3.sat else UNSAT
            result = solve(r.formula if positive else Not(r.formula))
            assert result.status == expected, (searches, positive, result)
            if result.status == SAT:
                assert matcher.evaluate(r.doc, result.witness) is positive


def _language(pattern, *flags):
    formula = compile_value("A", ["re", *flags], pattern, "A|re")
    assert formula[1].kind == "regex", (pattern, formula)
    return atom_nfa(formula[1])


def _literal(text):
    return atom_nfa(compile_value("A", ["cased"], text, "A")[1])


def test_regex_nfa_and_product_against_python_on_finite_language():
    patterns = [
        (r"^$", ""), (r"a$\n", ""), (r"\A(?:a$\n|b)\Z", ""), (r"$\n$", ""),
        (r"^$\n", ""), (r"\Z\n", ""), (r"^a{,2}$", ""), (r"^a{,}$", ""), (r"a{٢}", ""),
        (r"(?:a|A)*?b", ""), (r"(?:a$)*\n", ""), (r"[^a-z]+", "i"),
        (r"[\D\s]+", "i"), (r"\012|\141|[\11\0]", ""), (r"\018", ""),
        (r"\A.{2}\Z", "s"), (r"\A.{2}\Z", ""), (r"(?i:a)(?s:.)", ""),
        (r"[a\-b]\w?", "i"), (r"(?i)\u212a", ""), (r"(?i)[A-Z]", ""),
    ]
    subjects = ["", "a{٢}", "\t", "\0", "K", "١", "\x018", "a\n\n", "aaaaa"]
    subjects.extend("".join(chars) for k in range(1, 4) for chars in itertools.product("aAb\n", repeat=k))
    sections = [subjects[i:i+11] for i in range(0, len(subjects), 11)]
    domains = [union_nfa([_literal(s) for s in section]) for section in sections]
    for pattern, modifier in patterns:
        flags = re.ASCII | {"": 0, "i": re.I, "s": re.S}[modifier]
        oracle = re.compile(pattern, flags)
        nfa = _language(pattern, *modifier)
        for subject in subjects:
            assert nfa.accepts(subject) == bool(oracle.search(subject)), (pattern, subject)
        for section, domain in zip(sections, domains):
            for positive in (True, False):
                gold = {s for s in section if bool(oracle.search(s)) is positive}
                result, witness = search([domain, nfa], []) if positive else search([domain], [nfa])
                assert result == (SAT if gold else UNSAT), (pattern, section, positive, witness)
                if gold:
                    assert witness in gold


def test_product_intersections_with_negated_anchors_against_enumeration():
    patterns = [r"a$", r"^b", r"\A(?:a$\n|b)\Z", r"(?:b|a?)+", r"^A?\n$", r"(?s:a.*a)",
                r"\d+", r"[^a\n]$", r"\Z", r"^\n?\Z", r"(?:$\n|b)$"]
    nfas = {pat: _language(pat) for pat in patterns}
    texts = ["".join(cs) for n in range(4) for cs in itertools.product("abA\n", repeat=n)]
    domain = union_nfa([_literal(s) for s in texts])
    rng = random.Random(79)
    for _ in range(160):
        pos = rng.sample(patterns, rng.randrange(0, 4))
        neg = rng.sample(patterns, rng.randrange(0, 4))
        accepted = {s for s in texts if all(re.search(p, s, re.ASCII) for p in pos)
                    and not any(re.search(p, s, re.ASCII) for p in neg)}
        status, witness = search([domain, *(nfas[p] for p in pos)], [nfas[p] for p in neg])
        assert status == (SAT if accepted else UNSAT), (pos, neg)
        if accepted:
            assert witness in accepted


@pytest.mark.parametrize("a,b", [("k", "K"), ("s", "ſ"), ("σ", "ς"), ("ß", "ẞ"), ("Å", "Å")])
def test_unicode_string_equivalence_and_regex_ascii_are_exact(a, b):
    r = rule(s={"X": a, "X|cased": b})
    assert analyses.check(r)["rule_satisfiable"]["witness"] == {"X": b}
    assert not matcher.evaluate(rule(s={"X|re|i": r"\A" + a + r"\Z"}).doc, {"X": b})


def test_keywords_range_over_all_fields_and_can_use_distinct_witnesses():
    r = rule("a and b and not both and named",
             a=["tea"], b=["mint"], both=["tea*mint", "mint*tea"],
             named={"_keyword_1|cased": "note"})
    result = analyses.check(r)["rule_satisfiable"]
    assert result["status"] == SAT
    assert result["witness"]["_keyword_1"] == "note"
    assert len(result["witness"]) == 3
    r = rule("named and not key", named={"_keyword|cased": "tea"}, key=["tea"])
    assert solve(r.formula).status == UNSAT


def test_keywords_differential_on_named_fields_and_boolean_combinations():
    # Each selected event may add independent arbitrary fields. For these anchored literal
    # cases the representatives cover every possible value's membership vector.
    a = {"A|cased": "a"}
    alphabet = (None, "", "a", "b", "ab", "ba", "note")
    events = [{f: v for f, v in zip(("A", "extra1", "extra2"), vals) if v is not None}
              for vals in itertools.product(alphabet, repeat=3)]
    clauses = ("a", "b", "both", "named", "not a", "not b", "not both", "not named")
    for left, right in itertools.product(clauses, repeat=2):
        r = rule(f"{left} and {right}", a=["a"], b=["b"], both=["a*b", "b*a"], named=a)
        expected = SAT if any(matcher.evaluate(r.doc, e) is True for e in events) else UNSAT
        assert solve(r.formula).status == expected


def test_explicit_null_presence_and_strict_cidr():
    r = rule(s={"X|exists": True, "X": None})
    assert solve(r.formula).witness == {"X": None}
    assert matcher.evaluate(r.doc, {"X": None}) is True
    assert matcher.evaluate(r.doc, {}) is False
    r = rule(s={"Address|cidr": "192.0.2.7/32", "Address|cased": "192.0.2.7\n"})
    assert solve(r.formula).status == UNSAT
    assert matcher.evaluate(r.doc, {"Address": "192.0.2.7\n"}) is False


@pytest.mark.parametrize("item", [
    {"X|exists|unknown": True}, {"X|gt|cased": 5}, {"X|gt|lt": 5},
    {"X|cidr|contains": "192.0.2.0/24"}, {"X|unknown": None}, {"X|neq": "a"},
    {"X|all": "a"}, {"X|re": r"(?u)\w"}, {"X|re": r"a(?#comment)*"}, {},
])
def test_unsupported_constructs_cannot_look_proven(item):
    result = analyses.check(rule(s=item))["rule_satisfiable"]
    assert result["status"] == UNKNOWN, result
    assert "witness" not in result


def test_deep_and_duplicate_input_yield_explicit_errors(tmp_path):
    p = tmp_path / "duplicate.yml"
    p.write_text("detection: {s: {X: alpha, X: beta}, condition: s}")
    loaded, = load_rules(p)
    assert "duplicate YAML key" in loaded.error
    p.write_text("detection: {s: {X: alpha}, condition: '" + "(" * 1500 + "s" + ")" * 1500 + "'}")
    assert not load_rules(p)[0].ok
    assert matcher.evaluate({"detection": {"s": {"X": "alpha"}, "condition": "s trailing"}}, {}) is None
    p.write_text("title: Sequence\ncorrelation: {type: temporal}\n")
    assert "correlation" in load_rules(p)[0].error
    p.write_text("detection: {s: {X: alpha}, timeframe: 5m, condition: s}")
    assert "timeframe" in load_rules(p)[0].error


def test_opaque_occurrences_are_never_equated_across_rules():
    a = rule(s={"X|expand": "%a%"})
    b = rule(s={"X|expand": "%a%"})
    assert analyses.diff(a, b)["verdict"] == "UNDETERMINED"
    assert solve(rule("s and not s", s={"X|expand": "%a%"}).formula).status == UNSAT


def test_witness_rejection_closes_every_public_gate(monkeypatch):
    a = rule("s and not f", s={"Mark": "sample"}, f={"File|contains": "/demo/"})
    b = rule(s={"Mark": "sample"})
    monkeypatch.setattr(matcher, "evaluate", lambda *args, **kw: None)
    assert analyses.check(a)["rule_satisfiable"]["status"] == UNKNOWN
    assert analyses.exclusions(a)["verdict"] == "UNDETERMINED"
    assert analyses.subsumes(b, a).status == UNKNOWN
    assert analyses.diff(a, b)["verdict"] == "UNDETERMINED"
    proposal, = analyses.harden(a)["proposals"]
    assert proposal["accepted"] is False
    assert proposal["newly_detected"]["status"] == UNKNOWN
    assert "hardened_rule" not in proposal


def test_different_logsource_and_incomplete_budget_are_undetermined():
    a = rule(s={"X": "a"})
    b = rule(s={"X": "a"}, source={"product": "linux"})
    assert analyses.diff(a, b)["verdict"] == "UNDETERMINED"
    assert analyses.check(a, {"max_nodes": 0})["rule_satisfiable"]["status"] == UNKNOWN
    assert analyses.check(a, {"deadline": monotonic() - 1})["rule_satisfiable"]["status"] == UNKNOWN
    r = rule(s={"X": "abc"})
    assert solve(r.formula, Budget(product_states=1)).status == UNKNOWN


def test_only_active_exclusion_paths_are_credited():
    r = rule("(base and not a) or (other and not b)",
             base={"X": "sample"}, other={"X": "unrelated"},
             a={"X": "sample"}, b={"X": "sample"})
    result = analyses.exclusions(r)
    assert result["any_suppression"] == SAT
    assert {b["branch"]: b["suppresses_hits"]["status"] for b in result["branches"]} == {"a": SAT, "b": UNSAT}


def test_double_negation_is_not_an_exclusion_and_mixed_structure_is_unknown():
    r = rule("not (not s)", s={"X": "a"})
    assert analyses.exclusions(r)["verdict"] == "NO_EXCLUSIONS"
    assert matcher.evaluate(r.doc, {}, shadow=True) is False
    r = rule("not (not s or f)", s={"X": "a"}, f={"X": "b"})
    assert analyses.exclusions(r)["verdict"] == "UNDETERMINED"
    assert matcher.evaluate(r.doc, {}, shadow=True) is None


def test_incomplete_profile_does_not_certify_resistance(tmp_path, monkeypatch):
    r = rule("s and not f", s={"Mark": "sample"}, f={"Signed": True})
    result = analyses.exclusions(r)
    b, = result["branches"]
    assert result["verdict"] == "UNDETERMINED"
    assert b["level_statuses"] == {"FREE": UNKNOWN, "UNPRIV": UNKNOWN, "PRIV": UNKNOWN, "FORGE": SAT}
    assert b["witnessed_level"] == "FORGE"
    assert b["capability"] is None
    assert b["lower_levels_undecided"]

    p = tmp_path / "invalid.yml"
    p.write_text("name: sample\napplies_to: {product: [windows]}\nlevels: {FREE: {}}\n")
    result = analyses.exclusions(r, profile=str(p))
    assert result["verdict"] == "UNDETERMINED" and "profile_error" in result
    result = analyses.exclusions(r, profile="linux")
    assert result["verdict"] == "UNDETERMINED" and "does not apply" in result["profile_error"]
    (tmp_path / "windows").write_text("name: wrong-source\n")
    monkeypatch.chdir(tmp_path)
    assert analyses.exclusions(r)["profile"] == "windows-default"


def test_profile_witness_is_independently_checked(monkeypatch):
    r = rule("s and not f", s={"Mark": "sample"}, f={"Tag": "quiet"})
    monkeypatch.setattr(analyses, "matches_level", lambda *args: False)
    result = analyses.exclusions(r)
    assert result["verdict"] == "UNDETERMINED"
    assert result["branches"][0]["capability"] is None


def test_repair_refuses_widening_even_outside_detection_scope():
    r = rule("s and not f", s={"Tag": "sample"}, f={"Tag": "a"})
    widened = {"logsource": r.logsource, "detection": {"s": {"Tag": "sample"},
                                                      "f": {"Tag": ["a", "b"]},
                                                      "condition": "s and not f"}}
    result = {}
    analyses._repair_gate(result, r, widened, None, None)
    assert not result["accepted"]
    assert result["exclusion_widening"]["f"]["status"] == SAT


def test_matcher_has_no_decision_engine_imports():
    parsed = ast.parse(Path(matcher.__file__).read_text())
    for node in ast.walk(parsed):
        if isinstance(node, ast.ImportFrom) and (node.level or (node.module or "").startswith("ruleproof")):
            assert (node.level, node.module) in {(1, "semantics"), (0, "ruleproof.semantics")}
        if isinstance(node, ast.Import):
            assert not any(alias.name.startswith("ruleproof") for alias in node.names)


def test_mixed_comparison_may_resolve_after_boolean_branching():
    common = {"numeric": {"X|gt": 0}, "mixed": {"X|re": r"\A(?:a|0007)\Z"},
              "specific": {"X|cased": "0007"}, "wrong": {"X|cased": "other"}}
    result = solve(rule("numeric and mixed", **common).formula)
    assert result.status == UNKNOWN
    result = analyses.check(rule("numeric and mixed and (specific or wrong)", **common))["rule_satisfiable"]
    assert result["status"] == SAT and result["witness"] == {"X": "0007"}


def test_encoding_after_windash_expansion_is_opaque():
    result = analyses.check(rule(s={"X|windash|wide": " -a"}))["rule_satisfiable"]
    assert result["status"] == UNKNOWN


def test_unknown_matcher_operands_can_be_bypassed_by_definitive_values():
    r = rule("u and n or p", u={"X|expand": "%opaque%"}, n={"Y": "no"}, p={"Y": "yes"})
    assert matcher.evaluate(r.doc, {"Y": "yes"}) is True
    assert matcher.evaluate(r.doc, {"Y": "unrelated"}) is False
    assert matcher.evaluate(r.doc, {"Y": "no"}) is None


def test_deadline_after_replay_discards_candidate(monkeypatch):
    t = monotonic()
    r = rule(s={"X": "sample"})
    times = iter((t, t + 2, t + 2))
    monkeypatch.setattr(analyses, "monotonic", lambda: next(times))
    result = analyses.check(r, {"deadline": t + 1})["rule_satisfiable"]
    assert result["status"] == UNKNOWN and result["reasons"] == ["timeout during witness replay"]


def test_seeded_regex_grammar_differential():
    rng = random.Random(902)

    def generate(depth):
        if depth == 0:
            return rng.choice([r"a", r"B", r"\n", r".", r"[^a]", r"[\d_]", r"\A", r"$", r"\Z",
                               r"[\x41-\x5a]", r"\013", r""])
        left, right = generate(depth - 1), generate(depth - 1)
        return rng.choice([left + right, f"(?:{left}|{right})", f"(?:{left}){rng.choice(('*', '+?', '{0,2}'))}",
                           f"(?i:{left})", f"(?s:{left})"])

    subjects = ["", "\n", "\n\n"]
    subjects.extend("".join(rng.choices("aB\n0K١_", k=rng.randrange(1, 8))) for _ in range(45))
    for _ in range(240):
        pattern = generate(3)
        oracle = re.compile(pattern, re.ASCII)
        language = _language(pattern)
        for subject in subjects:
            assert language.accepts(subject) == bool(oracle.search(subject)), (pattern, subject)
