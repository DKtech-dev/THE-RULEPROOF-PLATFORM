"""Compare pySigma's core validators with RuleProof on synthetic semantic-defect fixtures (five planted defects).
Usage: exp_validator_comparison.py [fixture_dir]"""
import inspect, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from ruleproof import analyses  # noqa: E402
from ruleproof.sigma import load_rules  # noqa: E402

FIXTURES = {
    "dead_rule.yml": "title: Dead rule (contradictory values)\nid: 11111111-1111-4111-8111-111111111111\nstatus: test\n"
                     "logsource: {product: windows, category: process_creation}\ndetection:\n"
                     "  a: {Image|endswith: '\\cmd.exe'}\n  b: {Image|endswith: '\\powershell.exe'}\n  condition: a and b\nlevel: high\n",
    "inert_selection.yml": "title: Exclusion swallows the selection\nid: 22222222-2222-4222-8222-222222222222\nstatus: test\n"
                           "logsource: {product: windows, category: process_creation}\ndetection:\n"
                           "  selection: {CommandLine|contains: ' -enc '}\n  filter: {CommandLine|contains: 'enc'}\n"
                           "  condition: selection and not filter\nlevel: high\n",
    "lolbin_exclusion.yml": "title: LOLBin parent exclusion\nid: 33333333-3333-4333-8333-333333333333\nstatus: test\n"
                            "logsource: {product: windows, category: process_creation}\ndetection:\n"
                            "  selection: {CommandLine|contains: ' -enc '}\n  filter: {ParentImage|endswith: '\\explorer.exe'}\n"
                            "  condition: selection and not filter\nlevel: high\n",
    "yaml_leading_zero.yml": "title: Unquoted leading-zero value\nid: 44444444-4444-4444-8444-444444444444\nstatus: test\n"
                             "logsource: {product: windows, category: registry_set}\ndetection:\n"
                             "  selection: {Details: 0427}\n  condition: selection\nlevel: high\n",
    "inert_alternatives.yml": "title: Script launched from a user-writable folder (illustrative)\nid: 7d2b9f3e-0000-4000-8000-000000000010\nstatus: experimental\ndescription: >\n  Illustrates a defect class found in a public rule: the pattern 'selection_parent_*' also\n  matches 'selection_parent_ext', which the condition requires anyway. The two folder\n  selections therefore never change the result, and the rule fires for these extensions in\n  any folder.\nlogsource: {category: process_creation, product: windows}\ndetection:\n  selection_parent_ext:\n    ParentCommandLine|contains: ['.bat', '.vbs', '.ps1']\n  selection_parent_temp:\n    ParentCommandLine|contains: ['\\AppData\\Local\\Temp\\', ':\\Windows\\Temp\\']\n  selection_parent_public:\n    ParentCommandLine|contains: ':\\Users\\Public\\'\n  selection_tool:\n    Image|endswith: '\\example-tool.exe'\n  condition: 1 of selection_parent_* and selection_parent_ext and selection_tool\nlevel: medium\n",
}


def pysigma(text):
    from sigma.collection import SigmaCollection
    import sigma.validators.core as core
    validators = [obj for mod in vars(core).values() if inspect.ismodule(mod)
                  for name, obj in vars(mod).items()
                  if inspect.isclass(obj) and name.endswith("Validator") and obj.__module__ == mod.__name__]
    try:
        rule = SigmaCollection.from_yaml(text).rules[0]
    except Exception as exc:  # noqa: BLE001
        return len(validators), [f"parse error: {type(exc).__name__}"]
    found = []
    for validator in validators:
        try:
            found += [type(issue).__name__ for issue in validator().validate(rule)]
        except Exception:  # noqa: BLE001 - some validators need configuration
            pass
    return len(validators), found


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "examples", "comparison")
    os.makedirs(root, exist_ok=True)
    rows = []
    for name, text in FIXTURES.items():
        path = os.path.join(root, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        count, issues = pysigma(text)
        rule = load_rules(path)[0]
        check = analyses.check(rule)
        excl = analyses.exclusions(rule)
        unsupported = sorted({a.payload for a in __import__("ruleproof.logic", fromlist=["atoms"]).atoms(rule.formula)
                              if a.kind == "unsup"}) if rule.ok else [rule.error]
        try:
            from sigma.backends.sqlite import sqliteBackend
            from sigma.collection import SigmaCollection
            query = sqliteBackend().convert(SigmaCollection.from_yaml(text))[0]
        except Exception as exc:  # noqa: BLE001
            query = f"conversion error: {type(exc).__name__}"
        rows.append({"fixture": name, "pysigma_validators": count, "pysigma_issues": issues, "pysigma_sqlite": query,
                     "ruleproof_satisfiable": check["rule_satisfiable"]["status"],
                     "ruleproof_redundant_identifiers": check.get("redundant_identifiers", {}),
                     "ruleproof_exclusions": excl.get("verdict"),
                     "ruleproof_witness": next((b.get("evasion_witness") for b in excl.get("branches", [])
                                                if b.get("evasion_witness")), None),
                     "ruleproof_unsupported": unsupported})
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
