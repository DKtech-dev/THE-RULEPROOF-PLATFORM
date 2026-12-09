#!/usr/bin/env python3
"""G4-X (registry): replay D's blind EVADABLE witnesses through RuleProof's own components.

For each D witness file (D's private repository, witnesses/<uid>_<domain>.json):
  1. RuleProof's matcher: the rule matches D's event with D's base command line and does not
     match it with D's obfuscated command line;
  2. the key decision's domain: trimmed (JavaScript trim set) and D4 (model v4);
  3. v4's exact per-command semantics: generates4(profile, base, obfuscated).
Outcome per witness: CONFIRMED, MATCHER_DISAGREES, OUT_OF_DOMAIN, NOT_GENERATED, ERROR. Records
(private) to --out; aggregates, crossed with the key's verdict, on stdout.

  python replay_d_witnesses.py --key D_key_v1.jsonl --witnesses DIR --rules DIR --models DIR --out FILE
"""
import argparse, ast, collections, glob, json, os, signal, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
for p in ("src", "experiments/robustness", "experiments/infinity", "experiments/infinity/model_v4"):
    sys.path.insert(0, os.path.join(ROOT, p))
from ruleproof import argfuscator as af, matcher, universal as uv  # noqa: E402
import exp_universal as eu  # noqa: E402
import model_v4 as m4  # noqa: E402


class _TO(BaseException):
    pass


def main():
    ap = argparse.ArgumentParser()
    for k in ("--key", "--witnesses", "--rules", "--models", "--out"):
        ap.add_argument(k, required=True)
    ap.add_argument("--timeout", type=int, default=600)
    a = ap.parse_args()
    key = {}
    for l in open(a.key, encoding="utf-8"):
        r = json.loads(l)
        if "uid" in r:
            key[r["uid"]] = (ast.literal_eval(r["key"]) if isinstance(r["key"], str) else r["key"],
                             ast.literal_eval(r["recorded"]) if isinstance(r["recorded"], str) else r["recorded"])
    af.set_enabled("all")
    eu._load(a.models, a.rules, None)
    byname = {(os.path.basename(p), r.title or ""): r for p, rs in eu.G["rules"].items() for r in rs}
    trimmed = uv.trimmed_commands()
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(_TO()))
    agg = collections.Counter()
    with open(a.out, "w", encoding="utf-8") as fh:
        for fn in sorted(glob.glob(os.path.join(a.witnesses, "*.json"))):
            w = json.load(open(fn, encoding="utf-8"))
            u, dom = w["uid"], w["domain"]
            k, rec_v = key[u]
            kv = rec_v.get(dom)
            rec = {"uid": u, "domain": dom, "key_verdict": kv}
            signal.alarm(a.timeout)
            try:
                rule = byname[(k[0], k[1])]
                prof = next(q for q in eu.G["models"][k[2]] if q.index == int(k[3]))
                assert k[2] == w["tool"] and int(k[3]) == int(w["profile_index"]), "unit mismatch"
                ev = w["event"] if isinstance(w["event"], dict) else ast.literal_eval(w["event"])
                base, obf = w["base_commandline"], w["obfuscated_commandline"]
                e1 = dict(ev); e1["CommandLine"] = base
                e2 = dict(ev); e2["CommandLine"] = obf
                m1, m2 = matcher.evaluate(rule.doc, e1), matcher.evaluate(rule.doc, e2)
                rec.update(match_base=m1, match_obf=m2)
                if not (m1 is True and m2 is False):
                    rec["outcome"] = "MATCHER_DISAGREES"
                elif (dom == "trimmed" and not trimmed.accepts(base)) or not m4.in_domain4(base):
                    rec["outcome"] = "OUT_OF_DOMAIN"
                elif not m4.generates4(prof, base, obf):
                    rec["outcome"] = "NOT_GENERATED"
                else:
                    rec["outcome"] = "CONFIRMED"
            except _TO:
                rec["outcome"] = "ERROR"; rec["error"] = "timeout"
            except Exception as e:  # noqa: BLE001
                rec["outcome"] = "ERROR"; rec["error"] = f"{type(e).__name__}: {e}"[:300]
            finally:
                signal.alarm(0)
            agg[(kv, rec["outcome"])] += 1
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n"); fh.flush()
    for kk, v in sorted(agg.items(), key=str):
        print(kk, v)


if __name__ == "__main__":
    main()
