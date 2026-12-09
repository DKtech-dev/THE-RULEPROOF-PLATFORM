"""Regression and differential tests added by the independent review (see docs/history/audit-1.0.0rc1.md).

Each test is derived from a reproduced defect or from an exactness argument for a solver
transformation, and checks it against an independent oracle: Python's `re`, the matcher, or
exhaustive enumeration over a finite domain."""
import itertools
import json
import random
import re
import time
from decimal import Decimal

import pytest

from ruleproof import analyses as A, clear_caches, matcher, product, solver
from ruleproof.logic import nnf
from ruleproof.regex import build_nfa, parse_regex
from ruleproof.sigma import Atom, atom_nfa, compile_rule, compile_value, load_yaml_docs


def _rule(text):
    return compile_rule(load_yaml_docs(text)[0])


# --------------------------------------------------------------------------- D1 matcher cache
def test_matcher_pattern_cache_distinguishes_decimal_spellings():
    """Decimal('1.0') == Decimal('1.00') and they hash equal, but spell different strings."""
    def doc(value):
        return {"logsource": {"product": "x"}, "detection": {"s": {"F": value}, "condition": "s"}}
    one, two, ten, exp = (doc(Decimal(v)) for v in ("1.0", "1.00", "10.0", "1E+1"))
    assert matcher.evaluate(one, {"F": "1.0"}) is True
    assert matcher.evaluate(two, {"F": "1.0"}) is False
    assert matcher.evaluate(two, {"F": "1.00"}) is True
    assert matcher.evaluate(ten, {"F": "10.0"}) is True
    assert matcher.evaluate(exp, {"F": "10.0"}) is False
    assert matcher.evaluate(exp, {"F": "1E+1"}) is True
    # The decision engine and the replay now agree regardless of evaluation order.
    for d in (two, one, exp, ten):
        assert A.check(compile_rule(d))["rule_satisfiable"]["status"] == "SAT"


# --------------------------------------------------------------------------- D3 YAML readings
def test_leading_zero_values_keep_their_spelling_as_in_yaml_1_1():
    """SigmaHQ registry_set_susp_keyboard_layout_load uses unquoted 00000429."""
    rule = _rule("logsource: {product: windows}\ndetection:\n"
                 "  s: {Details|contains: [00000429, 00050429]}\n  condition: s")
    assert rule.doc["detection"]["s"]["Details|contains"] == ["00000429", "00050429"]
    assert matcher.evaluate(rule.doc, {"Details": "dword:00000429"}) is True
    assert matcher.evaluate(rule.doc, {"Details": "dword:429"}) is False


@pytest.mark.parametrize("plain", ["010", "1_000", "1:30", "yes", "On", "1e3", "0o17", "tRuE", "00.5",
                                   "0.1000000000000000000001"])
def test_plain_scalars_read_differently_by_yaml_1_1_are_never_silently_chosen(plain):
    import yaml
    from ruleproof.sigma import YamlAmbiguity, dump_rule
    text = f"logsource: {{product: x}}\ndetection: {{s: {{F: {plain}, G|gt: {plain}}}, condition: s}}"
    rule = _rule(text)
    value = rule.doc["detection"]["s"]["F"]
    theirs = yaml.safe_load(text)["detection"]["s"]["F"]
    assert isinstance(value, YamlAmbiguity) and value.theirs == theirs
    atoms = __import__("ruleproof.logic", fromlist=["atoms"]).atoms(rule.formula)
    assert {a.kind for a in atoms} == {"unsup"}
    assert A.check(rule)["rule_satisfiable"]["status"] == "UNKNOWN"
    assert matcher.evaluate(rule.doc, {"F": plain, "G": "1"}) is None
    assert load_yaml_docs(dump_rule(rule.doc)) == [rule.doc]


@pytest.mark.parametrize("plain,reading", [("0x10", 16), ("10", 10), ("-0", 0), ("0.5", Decimal("0.5")),
                                           ("1.5", Decimal("1.5")), ("true", True), ("9007199254740993", 9007199254740993)])
def test_plain_scalars_with_one_reading_are_unchanged(plain, reading):
    rule = _rule(f"logsource: {{product: x}}\ndetection: {{s: {{F: {plain}}}, condition: s}}")
    assert rule.doc["detection"]["s"]["F"] == reading and type(rule.doc["detection"]["s"]["F"]) is type(reading)


# --------------------------------------------------------------------------- union literals
def _solve_without_grouping(formula, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(solver, "group_text_disjunctions", lambda f: f)
        m.setattr(solver, "_member_probe", lambda *a, **k: ("UNKNOWN", None))
        clear_caches()
        return solver.solve(formula).status


VALUES = ["a", "b", "ab", "*a", "b*", "?", "*", "A*b", "", "x\\*"]
MODS = ["", "|contains", "|startswith", "|endswith", "|cased", "|re"]
REGEXES = ["^a", "b$", "a|b", "^$", "[ab]{2}"]


def _value_list_rule(r):
    det = {}
    for i in range(r.randint(2, 3)):
        item = {}
        for _ in range(r.randint(1, 2)):
            mod = r.choice(MODS)
            vals = r.sample(REGEXES if mod == "|re" else VALUES, r.randint(1, 4))
            item[r.choice(["F", "G"]) + mod] = vals
        det[f"sel{i}"] = item if r.random() < 0.8 else r.sample(["a", "b", "ab"], 2)
    det["condition"] = r.choice(["sel0 and not sel1", "sel0 and not 1 of sel*", "all of sel*",
                                 "sel0 and not (sel1 or sel2)", "1 of sel* and not sel0"])
    return {"logsource": {"product": "x"}, "detection": det}


def test_union_literals_preserve_every_decided_status(monkeypatch):
    rng = random.Random(20261129)
    checked = 0
    for _ in range(150):
        rule = compile_rule(_value_list_rule(rng))
        if not rule.ok:
            continue
        clear_caches()
        grouped = solver.solve(rule.formula).status
        plain = _solve_without_grouping(rule.formula, monkeypatch)
        if "UNKNOWN" not in (grouped, plain):
            assert grouped == plain, rule.doc
            checked += 1
    assert checked > 100


def test_grouping_produces_one_literal_per_field_and_keyword_union():
    rule = _rule("logsource: {product: x}\ndetection:\n  s: {F|endswith: [a, b, c]}\n"
                 "  k: [one, two]\n  condition: s and k")
    grouped = solver.group_text_disjunctions(nnf(rule.formula))
    kinds = sorted((lit[1].field or "", lit[1].kind, len(lit[1].payload)) for lit in grouped[1])
    assert kinds == [("", "union", 2), ("F", "union", 3)]
    w = A.check(rule)["rule_satisfiable"]
    assert w["status"] == "SAT" and w["witness_confirmed"]


def test_trie_union_has_the_language_of_its_members():
    rng = random.Random(7)
    alphabet = ["a", "b", "A", "\n", "-"]
    strings = [""] + ["".join(t) for n in range(1, 5) for t in itertools.product(alphabet, repeat=n)]
    patterns = ["a", "ab", "a*", "*b", "*ab*", "?b", "a?", "*", "", "a*b", "b-a", "*-*"]
    for _ in range(60):
        members = []
        for v in rng.sample(patterns, rng.randint(2, 6)):
            mods = rng.choice([[], ["cased"], ["windash"]])
            f = compile_value("F", mods, v, "F")
            members.extend(a for a in ([f[1]] if f[0] == "atom" else [x[1] for x in f[1]]))
        trie = solver._trie_nfa(members)
        separate = [atom_nfa(m) for m in members]
        for s in strings:
            assert trie.accepts(s) == any(n.accepts(s) for n in separate), (members, s)


# --------------------------------------------------------------------------- universal states
def test_universal_states_detect_only_true_universality():
    def univ(pattern, dotall=False):
        anyc = ("rep", ("set", __import__("ruleproof.charset", fromlist=["CharSet"]).CharSet.any()), 0, None)
        return product._universal_states(build_nfa(("cat", [anyc, parse_regex(pattern, False, dotall), anyc])))

    assert univ("abc")              # search semantics: after a match every suffix is accepted
    assert not product._universal_states(build_nfa(parse_regex("abc", False, False)))
    assert not product._universal_states(build_nfa(parse_regex("a.*", False, False)))   # '.' excludes \n
    assert product._universal_states(build_nfa(parse_regex("a.*", False, True)))
    # Every universal state must accept every probe string.
    nfa = build_nfa(parse_regex("(?:ab|b.*)c.*", False, True))
    for state in product._universal_states(nfa):
        for s in ["", "x", "\n", "abc", "\n\n", "zzzz"]:
            cur = nfa.closure({state}, False, False)
            for ch in s:
                cur = nfa.closure(nfa.step(cur, ch), False, False)
            assert nfa.accept in nfa.closure(cur, False, True)


def test_excluded_contains_lists_are_decided_within_a_small_product():
    """Shape of SigmaHQ registry and command-line filters that previously exhausted budgets:
    many `contains` positives against many `contains` negatives on one field."""
    positives = [f"needle{i}" for i in range(8)]
    negatives = [f"other{i}" for i in range(12)] + ["needle3"]
    pos = [atom_nfa(compile_value("F", ["contains"], p, "F")[1]) for p in positives]
    negs = [atom_nfa(compile_value("F", ["contains"], n, "F")[1]) for n in negatives]
    assert product.search(pos, negs, 5_000)[0] == "UNSAT"     # needle3 is excluded
    status, witness = product.search(pos, negs[:-1], 5_000)
    assert status == "SAT"
    assert all(p in witness.lower() for p in positives)
    assert not any(n in witness.lower() for n in negatives[:-1])


def test_large_value_lists_do_not_regress_satisfiable_checks():
    rng = random.Random(3)
    hashes = ["SHA256=" + "".join(rng.choice("0123456789abcdef") for _ in range(64)) for _ in range(3000)]
    doc = {"title": "synthetic hash list", "logsource": {"product": "windows", "category": "driver_load"},
           "detection": {"selection": {"Hashes|contains": hashes},
                         "filter": {"Hashes|contains": hashes[:200]}, "condition": "selection and not filter"}}
    rule = compile_rule(doc)
    started = time.perf_counter()
    assert A.check(rule)["rule_satisfiable"]["status"] == "SAT"
    suppressed = A.exclusions(rule)["suppression_result"]
    assert suppressed["status"] == "SAT" and suppressed["witness_confirmed"]
    assert time.perf_counter() - started < 30


@pytest.mark.parametrize("seed", range(4))
def test_product_search_agrees_with_python_regex_enumeration(seed):
    """Independent oracle: Python `re` over every string of length <= 4 on a small alphabet."""
    rng = random.Random(seed)
    alphabet = ["a", "b", "A", "\n", "0"]
    strings = [""] + ["".join(t) for n in range(1, 5) for t in itertools.product(alphabet, repeat=n)]
    pieces = ["a", "b", ".", "\\n", "[^a]", "^", "$", "\\Z", "a*", "(?:a|b)", "b+", "\\d", "(?i:a)"]
    for _ in range(80):
        atoms = []
        for _ in range(rng.randint(1, 4)):
            pattern = "".join(rng.choice(pieces) for _ in range(rng.randint(1, 3)))
            dotall = rng.random() < 0.3
            try:
                rx = re.compile(pattern, re.ASCII | (re.S if dotall else 0))
            except re.error:
                continue
            atoms.append((atom_nfa(Atom("F", "regex", (pattern, False, dotall), pattern)), rx, rng.random() < 0.5))
        if not atoms:
            continue
        status, witness = product.search([n for n, _, p in atoms if p], [n for n, _, p in atoms if not p], 100_000)
        holds = lambda s: all((rx.search(s) is not None) == p for _, rx, p in atoms)
        if status == "SAT":
            assert holds(witness)
        elif status == "UNSAT":
            assert not any(holds(s) for s in strings)


# --------------------------------------------------------------------------- D2 profile soundness
def _windows(category, detection):
    return compile_rule({"title": "synthetic", "logsource": {"product": "windows", "category": category},
                         "detection": detection})


@pytest.mark.parametrize("category,detection,real_event", [
    # Standard users can write to this default world-writable System32 subdirectory.
    ("file_event",
     {"selection": {"TargetFilename|endswith": ".ps1"},
      "filter": {"TargetFilename|startswith": "C:\\Windows\\System32\\"}, "condition": "selection and not filter"},
     {"Image": "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
      "TargetFilename": "C:\\Windows\\System32\\spool\\drivers\\color\\x.ps1"}),
    # Standard users can execute from removable or mapped drives.
    ("process_creation",
     {"selection": {"CommandLine|contains": " -nop "}, "filter": {"Image|startswith": "E:\\"},
      "condition": "selection and not filter"},
     {"Image": "E:\\tool.exe", "ParentImage": "C:\\Windows\\explorer.exe", "CommandLine": "tool -nop x"}),
    # Standard users can launch any installed binary with an arbitrary command line.
    ("process_creation",
     {"selection": {"CommandLine|contains": " -enc "},
      "filter": {"Image": "C:\\Program Files\\Vendor\\agent.exe"}, "condition": "selection and not filter"},
     {"Image": "C:\\Program Files\\Vendor\\agent.exe", "ParentImage": "C:\\Windows\\explorer.exe",
      "CommandLine": "agent.exe -enc x"}),
])
def test_catalogue_gaps_never_certify_resistance(category, detection, real_event):
    rule = _windows(category, detection)
    assert matcher.evaluate(rule.doc, real_event) is False
    assert matcher.evaluate(rule.doc, real_event, shadow=True) is True     # a reachable suppression
    result = A.exclusions(rule)
    assert result["verdict"] == "POSSIBLY_EVADABLE_FREE" and result["lowest_unrefuted_level"] == "FREE"
    b, = result["branches"]
    assert b["level_statuses"]["FREE"] == "POSSIBLE" and b["capability"] is None
    assert matcher.evaluate(rule.doc, b["possible_witness"]) is False
    assert matcher.evaluate(rule.doc, b["possible_witness"], shadow=True) is True


def test_bound_refutations_still_certify_justified_resistance():
    # Only SYSTEM itself can produce a SYSTEM-identity process (bound assumption B1).
    rule = _windows("process_creation", {"selection": {"CommandLine|contains": " -enc "},
                                         "filter": {"User": "NT AUTHORITY\\SYSTEM"},
                                         "condition": "selection and not filter"})
    result = A.exclusions(rule)
    b, = result["branches"]
    assert b["level_statuses"] == {"FREE": "UNSAT", "UNPRIV": "UNSAT", "PRIV": "SAT"}
    assert b["capability"] == "PRIV" and result["verdict"] == "RESISTS_UNPRIV"
    # A substring of the principal is not one of the exact privileged names: not refuted.
    rule = _windows("process_creation", {"selection": {"CommandLine|contains": " -enc "},
                                         "filter": {"User|contains": "AUTHORI"},
                                         "condition": "selection and not filter"})
    result = A.exclusions(rule)
    assert result["verdict"] == "POSSIBLY_EVADABLE_FREE"
    assert result["branches"][0]["level_statuses"]["FREE"] == "POSSIBLE"


def test_profile_without_bounds_cannot_refute_and_inconsistent_catalogue_is_rejected(tmp_path):
    rule = _windows("process_creation", {"selection": {"CommandLine|contains": "x"},
                                         "filter": {"User": "NT AUTHORITY\\SYSTEM"},
                                         "condition": "selection and not filter"})
    base = ("name: custom\napplies_to: {product: [windows]}\nfields: {who: [User]}\n"
            "sets: {ROOT: ['NT AUTHORITY\\SYSTEM']}\n"
            "levels: {FREE: {who_not: [ROOT]}, UNPRIV: {who_not: [ROOT]}, PRIV: {}, FORGE: {}}\n")
    unbounded = tmp_path / "unbounded.yml"
    unbounded.write_text(base)
    b, = A.exclusions(rule, profile=str(unbounded))["branches"]
    assert b["level_statuses"]["FREE"] == "UNKNOWN" and "no capability bound" in b["level_reasons"]["FREE"][-1]
    assert b["witnessed_level"] == "PRIV" and b["capability"] is None
    # A catalogue that allows more than its bound contradicts itself; its witness is not used.
    inconsistent = tmp_path / "inconsistent.yml"
    inconsistent.write_text(base.replace("PRIV: {}, FORGE: {}}", "PRIV: {}, FORGE: {}}\n")
                            + "bounds: {FREE: {who_not: [ROOT]}, UNPRIV: {who_not: [ROOT]}, "
                              "PRIV: {who_not: [ROOT]}, FORGE: {}}\n")
    b, = A.exclusions(rule, profile=str(inconsistent))["branches"]
    assert b["level_statuses"]["PRIV"] != "SAT" and b["witnessed_level"] == "FORGE"


def test_accepted_repairs_disclose_false_positive_impact():
    rule = _windows("process_creation", {"selection": {"CommandLine|contains": "evil"},
                                         "filter": {"Image|endswith": "C:\\Windows\\System32\\svchost.exe"},
                                         "condition": "selection and not filter"})
    proposal, = A.harden(rule)["proposals"]
    assert proposal["accepted"] and proposal["no_lost_detections"] == "UNSAT"
    fp = proposal["false_positive_impact"]
    assert fp["adds_alerts_on_previously_excluded_events"] and not fp["measured"]
    example = fp["example"]
    assert matcher.evaluate(rule.doc, example) is False
    assert matcher.evaluate(proposal["hardened_rule"], example) is True


# --------------------------------------------------------------------------- compact CIDR ranges
def test_octet_ranges_match_integer_semantics():
    """The full sweep of all 32,896 ranges was run during the review; this keeps boundaries."""
    from ruleproof.sigma import _octet_range
    marks = [0, 1, 9, 10, 11, 19, 20, 99, 100, 101, 109, 110, 199, 200, 249, 250, 254, 255]
    rng = random.Random(5)
    ranges = {(a, b) for a in marks for b in marks if a <= b}
    ranges |= {tuple(sorted(rng.sample(range(256), 2))) for _ in range(300)}
    spellings = [str(n) for n in range(1000)] + ["0" + str(n) for n in range(100)] + ["00", "", "-1", " 1"]
    for lo, hi in ranges:
        rx = re.compile(_octet_range(lo, hi))
        for s in spellings:
            canonical = s.isdigit() and str(int(s)) == s and lo <= int(s) <= hi
            assert (rx.fullmatch(s) is not None) == canonical, (lo, hi, s)


def test_cidr_witnesses_replay_against_ipaddress():
    import ipaddress
    nets = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "13.107.4.0/22", "100.64.0.0/10", "0.0.0.0/0", "8.8.8.8/32"]
    for i, net in enumerate(nets):
        rule = compile_rule({"logsource": {"product": "x"}, "detection": {
            "s": {"DestinationIp|cidr": net}, "f": {"DestinationIp|cidr": nets[:i] + nets[i + 1:]},
            "condition": "s and not f"}})
        result = A.check(rule)["rule_satisfiable"]
        if result["status"] == "SAT":
            ip = ipaddress.ip_address(result["witness"]["DestinationIp"])
            assert ip in ipaddress.ip_network(net) and not any(
                ip in ipaddress.ip_network(n) for n in nets if n != net)
        else:          # only possible when net is covered by the other networks
            assert result["status"] == "UNSAT"
            assert any(ipaddress.ip_network(net).subnet_of(ipaddress.ip_network(n)) for n in nets if n != net)


# --------------------------------------------------------------------------- certificate schema v2
def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text)
    return str(p)


def test_item_certificates_cover_wildcards_and_reject_forged_emptiness(tmp_path):
    from ruleproof import certificate as C
    dead = _write(tmp_path, "dead.yml", "title: d\nlogsource: {product: x}\ndetection:\n"
                  "  a: {Image|endswith: '\\cmd.exe', EventID: 1}\n  b: {Image|startswith: 'C:\\Users\\'}\n"
                  "  c: {Image|contains: Temp}\n  condition: a and not b and c and not a\n")
    wild = _write(tmp_path, "wild.yml", "title: w\nlogsource: {product: x}\ndetection:\n"
                  "  a: {Image|endswith: '\\cmd.exe'}\n  b: {Image|startswith: '\\'}\n  condition: a and not b\n")
    # endswith '\cmd.exe' and not startswith '\' is satisfiable ('x\cmd.exe'): no certificate.
    with pytest.raises(C.CertificateError, match="counterexample"):
        C.certify([wild], "unsat")
    tight = _write(tmp_path, "tight.yml", "title: t\nlogsource: {product: x}\ndetection:\n"
                   "  a: {Image|endswith: '\\cmd.exe', Image|startswith: 'C:\\'}\n  b: {Image|contains: 'cmd'}\n"
                   "  condition: a and not b\n")
    cert = C.certify([tight], "unsat")
    assert cert["schema"] == C.SCHEMA_V2 and C.verify(cert, [tight])["claim"] == "unsat"
    assert "empty" in json.dumps(cert["proof"])
    forged = dict(C.certify([dead], "unsat"))
    satisfiable = _write(tmp_path, "sat.yml", open(tight).read().replace("contains: 'cmd'", "contains: 'zzz'"))
    header, _, _ = C._query_v2([satisfiable], "unsat", "scalar-v1")
    for proof in (["empty", "Image"], [0, ["empty", "Image"], ["empty", "Image"]], [1, 0, 0], 0):
        with pytest.raises(C.CertificateError):
            C.verify(dict(header, proof=proof), [satisfiable])
    with pytest.raises(C.CertificateError, match="digest"):
        C.verify(forged, [tight])


def test_item_certificate_proves_repair_preservation_and_rejects_the_reverse(tmp_path):
    from ruleproof import certificate as C
    from ruleproof.sigma import dump_rule
    original = {"title": "r", "logsource": {"product": "windows", "category": "raw_access_thread"},
                "detection": {"selection": {"Device|contains": "Harddisk"},
                              "filter": {"Image|startswith": ["C:\\Windows\\System32\\", "C:\\Program Files\\"]},
                              "condition": "selection and not filter"}}
    repaired = json.loads(json.dumps(original))
    repaired["detection"]["filter_rp_abusable"] = {"Image": ["C:\\Windows\\System32\\certutil.exe", "C:\\Windows\\System32\\cmd.exe"]}
    repaired["detection"]["condition"] = "(selection and (not filter or filter_rp_abusable))"
    a, b = _write(tmp_path, "a.yml", dump_rule(original)), _write(tmp_path, "b.yml", dump_rule(repaired))
    cert = C.certify([a, b], "subsumes")
    assert C.verify(json.loads(C.serialize(cert)), [a, b], claim="subsumes")["schema"] == C.SCHEMA_V2
    with pytest.raises(C.CertificateError, match="counterexample"):
        C.certify([b, a], "subsumes")


def test_indexed_item_certificates_use_existential_elements(tmp_path):
    from ruleproof import certificate as C
    rule = _write(tmp_path, "i.yml", "title: i\nlogsource: {product: x}\ndetection:\n"
                  "  a: {Tags|startswith: x}\n  b: {Tags|endswith: y}\n  condition: a and b and not a\n")
    cert = C.certify([rule], "unsat", semantic_profile="indexed-values-v1")
    assert C.verify(cert, [rule], semantic_profile="indexed-values-v1")
    both = _write(tmp_path, "both.yml", "title: b\nlogsource: {product: x}\ndetection:\n"
                  "  a: {Tags|startswith: x}\n  n: {Tags|contains: x}\n  condition: a and not n\n")
    cert = C.certify([both], "unsat", semantic_profile="indexed-values-v1")   # every x... element contains x
    assert C.verify(cert, [both], semantic_profile="indexed-values-v1")
    split = _write(tmp_path, "split.yml", "title: s\nlogsource: {product: x}\ndetection:\n"
                   "  a: {Tags|startswith: x}\n  b: {Tags|endswith: y}\n  n: {Tags|contains: xy}\n  condition: a and b and not n\n")
    with pytest.raises(C.CertificateError, match="counterexample"):          # elements 'x' and 'y'
        C.certify([split], "unsat", semantic_profile="indexed-values-v1")
    assert matcher.evaluate(load_yaml_docs(open(split).read())[0], {"Tags": ["x", "y"]},
                            semantic_profile="indexed-values-v1") is True
