"""Compare browser (Pyodide) and native verdicts; replay every browser witness natively.

    python site/tests/compare.py PAIRS.json PYODIDE_RESULTS.json OUT.json
"""
import collections
import json
import sys

sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__file__), "..", "..", "src"))
from ruleproof import matcher  # noqa: E402
from ruleproof.sigma import load_yaml_docs  # noqa: E402


def main():
    pairs = {p["id"]: p for p in json.load(open(sys.argv[1]))["items"]}
    browser = json.load(open(sys.argv[2]))
    table, disagreements, replay = collections.Counter(), [], collections.Counter()
    for r in browser["results"]:
        p = pairs[r["id"]]
        nat, web = p["native"], r["verdict"]
        if nat == web:
            kind = "same verdict"
        elif "UNDETERMINED" in (nat, web):
            budget = p["native_timeout"] or any("timeout" in str(x) for x in r.get("reasons", []))
            kind = "one side undetermined (time budget)" if budget else "one side undetermined (other)"
        else:
            kind = "CONTRADICTION"
            disagreements.append({"id": r["id"], "native": nat, "browser": web})
        table[kind] += 1
        a, b = load_yaml_docs(p["old"])[0], load_yaml_docs(p["new"])[0]
        for key, want in (("lost_detections", (True, False)), ("new_matches", (False, True))):
            w = (r.get("witness") or {}).get(key)
            if w is not None:
                got = (matcher.evaluate(a, w), matcher.evaluate(b, w))
                replay["valid" if got == want else "undecided" if None in got else "INVALID"] += 1
    out = {"runtime": browser["runtime"], "budget_seconds": 5.0, "pairs": len(browser["results"]),
           "same_verdict": table["same verdict"], "outcomes": dict(table),
           "browser_witnesses_replayed_natively": dict(replay),
           "contradictions": len(disagreements) + replay["INVALID"], "contradiction_items": disagreements,
           "browser_seconds": round(browser.get("seconds", 0), 1)}
    json.dump(out, open(sys.argv[3], "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
