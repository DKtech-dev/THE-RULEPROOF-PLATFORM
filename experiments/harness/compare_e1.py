import json, sys, collections
a = {(r["path"], r["id"]): r for r in json.load(open(sys.argv[1]))["rows"]}
b = {(r["path"], r["id"]): r for r in json.load(open(sys.argv[2]))["rows"]}
DEC = {"SAT", "UNSAT"}
contra, regress, trans = [], [], collections.Counter()
for k in a:
    x, y = a[k], b.get(k)
    if y is None: continue
    if x.get("satisfiable") in DEC and y.get("satisfiable") in DEC and x["satisfiable"] != y["satisfiable"]:
        contra.append(("check", k))
    if x.get("satisfiable") in DEC and y.get("satisfiable") not in DEC:
        regress.append(("check", k, x.get("seconds_rule"), y.get("seconds_rule")))
    ev, fv = x.get("exclusion_verdict"), y.get("exclusion_verdict")
    trans[(ev, fv)] += ev != fv
    # branch-level decided statuses
    bx = {br["branch"]: br for br in x.get("branches", [])}
    for br in y.get("branches", []):
        o = bx.get(br["branch"])
        if not o: continue
        s1, s2 = o["suppresses_hits"]["status"], br["suppresses_hits"]["status"]
        if s1 in DEC and s2 in DEC and s1 != s2: contra.append(("branch", k, br["branch"], s1, s2))
        l1, l2 = o.get("level_statuses", {}), br.get("level_statuses", {})
        for L in set(l1) & set(l2):
            if l1[L] in DEC and l2[L] in DEC and l1[L] != l2[L]: contra.append(("level", k, br["branch"], L, l1[L], l2[L]))
    if ev not in ("TIMEOUT", "UNDETERMINED", None) and fv in ("TIMEOUT", "UNDETERMINED"):
        regress.append(("excl", k, ev, fv, x.get("seconds_rule"), y.get("seconds_rule")))
print("contradictions", len(contra)); [print(c) for c in contra[:10]]
print("regressions", len(regress)); [print(r) for r in regress[:20]]
print("verdict transitions", [(t, n) for t, n in trans.most_common() if n][:20])
