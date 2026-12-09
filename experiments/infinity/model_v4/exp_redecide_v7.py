#!/usr/bin/env python3
"""F-ORD: decide units under model v7 (v6 with CharacterInsertion made sound after other modifiers;
model_v7.py). Same interface and settings as exp_redecide_v6.py, which it runs after enabling v7;
the records' "model" field is then set to "v7".
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model_v7 as m7  # noqa: E402
m7.enable()
import exp_redecide_v6 as r6  # noqa: E402  (its m6.enable() keeps v7's transducer wrapper)

if __name__ == "__main__":
    r6.main()
    out = sys.argv[sys.argv.index("--out") + 1]
    recs = [json.loads(l) for l in open(out, encoding="utf-8")]
    with open(out, "w", encoding="utf-8") as fh:
        for r in recs:
            r["model"] = "v7"
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
