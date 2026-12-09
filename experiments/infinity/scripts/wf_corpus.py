"""check_wf and check_csft on one pair per ArgFuscator tool profile (trimmed domain).

Produced experiments/infinity/data/wf_csft_corpus.json (run on the v2 partial records).
Usage: python wf_corpus.py <scratch>
"""
import json, sys, time, resource, collections
resource.setrlimit(resource.RLIMIT_AS, (5 << 30, 5 << 30))
import os; _ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")); sys.path[:0] = [os.path.join(_ROOT, "experiments", "infinity"), os.path.join(_ROOT, "experiments", "robustness"), os.path.join(_ROOT, "src")]
import exp_certify as ec, certify
from ruleproof import pcert, universal as uv
SP = sys.argv[1]
ec.load(SP + "/ext/sigma/rules/windows/process_creation", SP + "/ext/argfuscator/models")
plan = ec.plan(SP + "/out/v2/universal/universal_records.partial_buggy_gadget.jsonl", "robust") + \
       ec.plan(SP + "/out/v2/universal/universal_records.partial_buggy_gadget.jsonl", "least")
plan = [t for t in plan if t[3] == "trimmed"]
seen, todo = set(), []
for t in plan:          # one per (tool, profile): the stages depend only on these and the rule's sets
    k = (t[1], t[2])
    if k not in seen:
        seen.add(k); todo.append(t)
res = collections.Counter(); out = []
for key, tool, pidx, dom, hy, _ in todo:
    rule = ec.G["rules"][key]
    prof = ec._profile(tool, pidx)
    t0 = time.time()
    try:
        stages = certify.stage_sfts(prof, tool, dom)
        for g in uv.phi_groups(rule):
            Lv = uv.language(g.phi)
            sets, singles, flip = certify.charsets(stages, [Lv])
            P = pcert.Partition(sets, singles, flip)
            n = pcert.check_wf(P, [("restrict", Lv)] + [obj for _, obj in stages])
            m = [pcert.check_csft(P, "restrict", Lv, pcert.csft_restrict(Lv, P))]
            m += [pcert.check_csft(P, k, o, pcert.csft_restrict(o, P) if k == "restrict" else pcert.csft_of(o, P)) for _, (k, o) in stages]
            n["csft_paths"] = sum(x["paths"] for x in m); n["csft_fresh_states"] = sum(x["fresh_states"] for x in m)
            break
        res["pass"] += 1; r = "pass"
    except pcert.WFError as e:
        res["WFError"] += 1; r = "WFError: " + str(e)
    except Exception as e:
        res["other"] += 1; r = type(e).__name__ + ": " + str(e)[:80]
    out.append({"tool": tool, "profile": pidx, "result": r, "classes": P.n if r == "pass" else None, "s": round(time.time() - t0, 2), **(n if r == "pass" else {})})
    print(tool, pidx, r, round(time.time() - t0, 2), flush=True)
json.dump({"counts": dict(res), "per_tool_profile": out}, open(SP + "/wf_csft_corpus.json", "w"), indent=1)
print(dict(res))
