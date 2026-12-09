import sys, random, time, json
import os; _ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")); sys.path[:0] = [os.path.join(_ROOT, "experiments", "infinity"), os.path.join(_ROOT, "src")]
import exp_certify as X
from ruleproof import sfa, argfuscator_global as ag
SP = sys.argv[1]
X.load(SP + "/ext/sigma/rules/windows/process_creation", SP + "/ext/argfuscator/models")
rnd = random.Random(11)
frags = ["/", "-", "--", ":", "\"", "'", " ", "=", ".", "\\", "a", "S", "x", "0", "1", "9", "127.0.0.1", "http://", "c:\\windows\\system32\\",
         "/s", "-e", "ab", chr(0xDF), chr(0xFB05), chr(0x130), chr(0x131), chr(0x17F), chr(0x212A), chr(0xFB01), "%", "^", ","]
stats = {"checked": 0, "over_violations": 0, "local_violations": 0, "errors": 0}
viol = []
t0 = time.time()
for tool in sorted(X.G["models"]):
    for pidx, prof in enumerate(X.G["models"][tool][:2]):
        Gm = ag.GlobalModel.of(prof, tool); Lm = ag.LocalModel.of(prof)
        for _ in range(2):
            c = prof.tool + " " + "".join(rnd.choice(frags) for _ in range(rnd.randint(2, 7)))
            L = sfa.literal(c)
            try:
                ex = Gm.chain(L, multi_flip="exact")[-1]
                ov = Gm.chain(L, multi_flip="over")[-1]
                lo = Lm.image(L, max_states=200000)
            except Exception:
                stats["errors"] += 1; continue
            stats["checked"] += 1
            for name, big in (("over", ov), ("local", lo)):
                ok, w = sfa.included(ex, big)
                if ok is False:
                    stats[name + "_violations"] += 1
                    viol.append({"tool": tool, "profile": pidx, "which": name,
                                 "nonascii": [hex(ord(ch)) for ch in c if ord(ch) > 127]})
    if time.time() - t0 > 2400: stats["stopped_early_at_tool"] = tool; break
stats["seconds"] = round(time.time() - t0)
print(json.dumps(stats)); print(json.dumps(viol[:20]))
