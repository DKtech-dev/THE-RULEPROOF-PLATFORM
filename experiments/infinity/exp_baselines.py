"""E6 (G23): research baselines against certified hardening. See EXPERIMENT_REGISTRY.md, E6.

Two modes.

``--mode decide``: for every rule x tool pair of a universal_records.jsonl (the v3 OMEGA
records), build the baseline rules (B1 windash everywhere, B2 generic normalisation N1, B3
model-informed normalisation N2_tool; see baselines.py) and decide each with the same
``universal_robustness`` procedure as OMEGA (frozen code, called, not modified), per profile and
domain, each pair in its own forked process under a memory limit and a time limit. A baseline
rule identical to the original is not re-decided; its record says so and points to B0.

``--mode empirical``: detection of obfuscated real attack commands (the population of
exp_recall.py: AMIDES Match events that the original rule matches and that invoke the pair's
tool; forward samples through the exact per-stage images and random closure words, each
replayed by the independent re-implementation) and false positives on SOCBED benign events, for
B0-B3, the OMEGA hardened rule H and the AMIDES misuse classifier B4 (needs scikit-learn and the
AMIDES package; run with the AMIDES venv). Command lines are never written to the outputs:
rows carry counts and hashes only.

    python exp_baselines.py --mode decide --records <v3>/universal_records.jsonl \
        --rules <sigma>/rules/windows/process_creation --models <argfuscator>/models \
        --out <dir> --jobs 1 --timeout 240
    <amides-venv>/bin/python exp_baselines.py --mode empirical --records ... --rules ... \
        --models ... --attacks experiments/robustness/data/amides_matches.json \
        --benign <amides>/data/socbed/process_creation --amides-model <zip> --out <dir>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import subprocess
import sys
import time
from collections import Counter

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
ROB = os.path.join(ROOT, "experiments", "robustness")
sys.path.insert(0, HERE)
sys.path.insert(0, ROB)
sys.path.insert(0, os.path.join(ROOT, "src"))

import baselines as B  # noqa: E402
from ruleproof import argfuscator as af, matcher, sigma  # noqa: E402

DETECTORS_RULE = ("B0", "B1", "B2", "B3")


def code_version():
    try:
        h = subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"],
                           capture_output=True, text=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--", "src",
                                "experiments", "pcc"], capture_output=True, text=True).stdout.strip()
        return h + ("+dirty" if dirty else "")
    except Exception:
        return "unknown"


def rule_paths(rules_dir):
    paths = {}
    for dp, _, names in os.walk(rules_dir):
        for n in names:
            paths[n] = os.path.join(dp, n)
    return paths


def original_doc(path, title):
    docs = [d for d in yaml.safe_load_all(open(path, encoding="utf-8")) if isinstance(d, dict)]
    for d in sigma.expand_collection(docs):
        r = sigma.compile_rule(d)
        if not r.error and (r.title or "") == title:
            return d
    return None


class Builder:
    """Baseline rule documents for a pair; normalisers cached (N1 global, N2 per tool)."""

    def __init__(self, models_dir):
        self.models_dir = models_dir
        self.N1 = B.generic_normaliser()
        self.E1 = B._Emitter(self.N1)
        self._n2 = {}

    def n2(self, tool):
        if tool not in self._n2:
            N = B.model_normaliser(tool, B.load_profiles_json(self.models_dir, tool))
            self._n2[tool] = (N, B._Emitter(N))
        return self._n2[tool]

    def docs(self, doc, tool):
        out = {"B0": (doc, 0)}
        try:
            out["B1"] = B.windash_everywhere(doc)
        except Exception as e:
            out["B1"] = (None, f"{type(e).__name__}: {e}")
        try:
            out["B2"] = B.normalised(doc, self.N1, self.E1)
        except Exception as e:
            out["B2"] = (None, f"{type(e).__name__}: {e}")
        try:
            N, E = self.n2(tool)
            out["B3"] = B.normalised(doc, N, E)
        except Exception as e:
            out["B3"] = (None, f"{type(e).__name__}: {e}")
        return out


# ----------------------------------------------------------------------------- decide mode
def decide_main(a):
    import exp_universal as eu
    from ruleproof import universal as uv
    from exp_exact import mechanisms

    af.set_enabled(a.modifiers)
    recs = [json.loads(l) for l in open(a.records, encoding="utf-8")]
    paths = rule_paths(a.rules)
    bld = Builder(a.models)
    eu.G["models"] = af.load_models(a.models)
    eu.G["rules"] = {}
    eu.G["benign"] = []
    meta = {}
    tasks = []
    skipped = Counter()
    for r in recs:
        if a.only and a.only not in r["rule"]:
            continue
        if r["rule"] not in paths or r["tool"] not in eu.G["models"]:
            skipped["rule file or tool model missing"] += 1
            continue
        doc = original_doc(paths[r["rule"]], r["title"])
        if doc is None:
            skipped["rule not recompiled"] += 1
            continue
        for name, (d, info) in bld.docs(doc, r["tool"]).items():
            if name == "B0" or name not in a.detectors:
                continue
            key = f"{name}#{len(meta)}"
            m = {"detector": name, "rule": r["rule"], "title": r["title"], "tool": r["tool"]}
            if d is None:
                meta[key] = dict(m, status="transform error", error=info)
                continue
            if info == 0:
                meta[key] = dict(m, status="unchanged (identical to B0; see the v3 record)")
                continue
            c = sigma.compile_rule(d)
            if c.error:
                meta[key] = dict(m, status="compile error", error=str(c.error)[:200])
                continue
            m["changed_items"] = info
            m["regex_bytes"] = len(json.dumps(d.get("detection", {}), ensure_ascii=True))
            meta[key] = dict(m, status="decided")
            eu.G["rules"][key] = [c]
            tasks.append((key, c.title or "", r["tool"], len(eu.G["models"][r["tool"]])))

    def run_one(args):
        task, timeout = args
        key, title, tool = task[:3]
        rule = eu.G["rules"][key][0]
        rec = dict(meta[key], profiles=[])
        t0 = time.time()
        try:
            for p in eu.G["models"][tool]:
                pr = {"profile": p.index}
                for dom in uv.DOMAINS:
                    res, err = eu._timed(timeout, lambda: uv.universal_robustness(rule, p, tool, domain=dom))
                    if res is None:
                        pr[dom] = {"verdict": "TIMEOUT" if err == "timeout" else "ERROR",
                                   "reason": err}
                        continue
                    dd = {"verdict": res.verdict, "reason": res.reason, "seconds": res.seconds}
                    if res.verdict == uv.EVADABLE:
                        dd["replay"] = eu._replay(p, res)
                        dd["mechanisms"] = mechanisms(res.trace or {"identity": True})
                        dd["witness_sha256_12"] = hashlib.sha256(
                            (res.witness or "").encode("utf-8", "surrogatepass")).hexdigest()[:12]
                    pr[dom] = dd
                rec["profiles"].append(pr)
        except BaseException as e:
            rec["error"] = f"{type(e).__name__}: {e}"[:300]
        rec["seconds"] = round(time.time() - t0, 2)
        return rec

    eu._run = run_one
    os.makedirs(a.out, exist_ok=True)
    out = os.path.join(a.out, "baseline_decide_records.jsonl")
    ver = code_version()
    # resume: records already written (complete lines) are kept and their pairs skipped
    from resume_universal import read_records
    old, bad = read_records(out)
    ident = lambda m: (m.get("detector"), m.get("rule"), m.get("title"), m.get("tool"))
    done = {ident(r) for r in old if "profiles" in r or r.get("status") != "decided"}
    if bad:
        with open(out, "w", encoding="utf-8") as fh:
            for r in old:
                fh.write(json.dumps(r, ensure_ascii=True) + "\n")
    tasks = [t for t in tasks if ident(meta[t[0]]) not in done]
    print(f"{len(tasks)} baseline rules to decide ({len(done)} done before); skipped "
          f"{dict(skipped)}", flush=True)
    t0 = time.time()
    with open(out, "a", encoding="utf-8") as fh:
        for key, m in meta.items():
            if m["status"] != "decided" and ident(m) not in done:
                fh.write(json.dumps(dict(m, code_version=ver), ensure_ascii=True) + "\n")
        for i, rec in enumerate(eu._schedule(tasks, a.timeout, a.jobs), 1):
            if "detector" not in rec:      # killed or died: the scheduler's blank record
                key = rec["rule"]
                rec = dict(meta.get(key, {"key": key}), **{k: v for k, v in rec.items() if k != "rule"})
            rec["code_version"] = ver
            fh.write(json.dumps(rec, ensure_ascii=True) + "\n")
            fh.flush()
            if i % 10 == 0:
                print(f"  {i}/{len(tasks)} decided, {time.time() - t0:.0f}s", flush=True)
    print("done", flush=True)


# ----------------------------------------------------------------------------- empirical mode
class Amides:
    """The AMIDES misuse model: AMIDES's own Normalizer (dummy-character filter, lowercase,
    word tokens, token elimination, sorted comma-separated), TF-IDF vectoriser, linear SVC,
    symmetric MCC min-max scaler. Raw command lines go through the Normalizer first, as in the
    authors' validate.py."""

    def __init__(self, path):
        from amides.persist import Dumper
        from amides.features.normalize import Normalizer
        r = Dumper().load_object(path)
        self.vec = r.feature_extractors[0]
        self.svc = r.estimator
        self.scaler = r.scaler
        self.norm = Normalizer()

    def scores_normalized(self, samples):
        import numpy as np
        if not samples:
            return []
        df = self.svc.decision_function(self.vec.transform(list(samples)))
        return [float(x) for x in self.scaler.transform(np.asarray(df).reshape(-1, 1)).ravel()]

    def scores(self, cmds):
        return self.scores_normalized([self.norm.normalize(c) for c in cmds])


def benign_events(path):
    """The public SOCBED sample (raw, JSON-quoted command lines), as exp_universal builds its
    benign events: Image and OriginalFileName derived from the first token."""
    out = []
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        cl = json.loads(line)
        exe = cl[1:].split('"', 1)[0] if cl.startswith('"') else cl.split(" ", 1)[0]
        base = exe.replace("/", "\\").split("\\")[-1]
        out.append({"CommandLine": cl, "Image": exe, "OriginalFileName": base})
    return out


def split_lines(path):
    return [l.rstrip("\n") for l in open(path, encoding="utf-8") if l.strip()]


def _safe_eval(doc, ev):
    try:
        return matcher.evaluate(doc, ev) is True
    except Exception:
        return None


def empirical_main(a):
    from exp_crosscheck import forward_outputs
    from exp_recall import replayed
    from argfuscator_profiles import executable_of
    from ruleproof import robustness as rb, sfa

    af.set_enabled(a.modifiers)
    rnd = random.Random(a.seed)
    models = af.load_models(a.models)
    paths = rule_paths(a.rules)
    bld = Builder(a.models)
    am = Amides(a.amides_model) if a.amides_model else None
    attacks = [r["event"] for r in json.load(open(a.attacks, encoding="utf-8"))
               if r["event"].get("CommandLine")]
    attacks = [{k: v for k, v in ev.items() if not k.startswith("_")} for ev in attacks]
    ben_all = benign_events(os.path.join(a.benign, "all"))
    # the train/validation splits are stored in AMIDES's normalised form; a raw event belongs to
    # the validation split when its normal form is there and not in the training split
    val_norm = split_lines(os.path.join(a.benign, "validation"))
    train_norm = set(split_lines(os.path.join(a.benign, "train")))
    seen = set()
    ben_distinct = [e for e in ben_all if not (e["CommandLine"] in seen or seen.add(e["CommandLine"]))]
    ver = code_version()
    thr = {}
    ben_val = ben_all
    if am:
        vs = set(val_norm) - train_norm
        ben_val = [e for e in ben_all if am.norm.normalize(e["CommandLine"]) in vs]
        # B4 operating points: the SVM boundary and the zero-FP threshold on the validation split
        bv = am.scores_normalized(val_norm)
        thr = {"B4@0.5": 0.5, "B4@zeroFP": max(bv) + 1e-9 if bv else 0.5}
    recs = [json.loads(l) for l in open(a.records, encoding="utf-8")]
    rows, tot = [], Counter()
    fp = {}
    for r in recs:
        if r["rule"] not in paths or r["tool"] not in models:
            continue
        doc = original_doc(paths[r["rule"]], r["title"])
        if doc is None:
            continue
        dets = {k: d for k, (d, info) in bld.docs(doc, r["tool"]).items() if d is not None}
        h = r.get("hardening") or {}
        if h.get("p1") is True and h.get("p3") is True and h.get("yaml"):
            dets["H"] = yaml.safe_load(h["yaml"])
        orig = sigma.compile_rule(doc)
        tool = r["tool"]
        key = r["rule"] + "|" + r["title"]
        if key not in fp:          # false positives depend on the rule, not on the tool...
            fp[key] = {}
        for k, d in dets.items():  # ...except for B3 and H, which are per tool
            fk = k if k in ("B0", "B1", "B2") else f"{k}|{tool}"
            if fk in fp[key]:
                continue
            fp[key][fk] = {
                "validation": sum(bool(_safe_eval(d, b)) for b in ben_val),
                "all": sum(bool(_safe_eval(d, b)) for b in ben_all),
                "distinct_all": sum(bool(_safe_eval(d, b)) for b in ben_distinct)}
        row = {"rule_sha256_12": hashlib.sha256(r["rule"].encode()).hexdigest()[:12],
               "tool": tool, "events": 0, "replayed": 0,
               "detected": Counter(), "undecided": Counter()}
        for ev in attacks:
            exe = executable_of(ev["CommandLine"])
            if (exe[:-4] if exe.endswith(".exe") else exe) != tool:
                continue
            if _safe_eval(orig.doc, ev) is not True:
                continue
            c = ev["CommandLine"]
            row["events"] += 1
            for p in models[tool]:
                try:
                    clo, _ = p.closure_sound(c)
                except af.OutOfDomain:
                    continue
                xs = []
                res = rb.robustness(orig, ev, p)
                if res.verdict == rb.EVADABLE:
                    xs.append(res.witness)
                xs.extend(forward_outputs(p, c, rnd, a.samples))
                for _ in range(max(1, a.samples // 4)):
                    x = sfa.random_word(clo, rnd, max_len=2 * len(c) + 64)
                    if x is not None:
                        xs.append(x)
                xs = [x for x in xs if replayed(p, c, x)]
                row["replayed"] += len(xs)
                sc = am.scores(xs) if am else []
                for i, x in enumerate(xs):
                    e2 = dict(ev, CommandLine=x)
                    for k, d in dets.items():
                        v = _safe_eval(d, e2)
                        if v is None:
                            row["undecided"][k] += 1
                        elif v:
                            row["detected"][k] += 1
                    for k, t in thr.items():
                        if sc[i] >= t:
                            row["detected"][k] += 1
                    row.setdefault("present", sorted(set(dets) | set(thr)))
        if row["replayed"]:
            row["detected"] = dict(row["detected"])
            row["undecided"] = dict(row["undecided"])
            rows.append(row)
            tot["pairs"] += 1
            tot["events"] += row["events"]
            tot["replayed"] += row["replayed"]
    # aggregate: per detector, over the pairs where it is present (H only where P1 and P3)
    agg = {}
    for k in list(DETECTORS_RULE) + ["H"] + list(thr):
        pres = [x for x in rows if k in x.get("present", [])]
        n = sum(x["replayed"] for x in pres)
        dct = sum(x["detected"].get(k, 0) for x in pres)
        und = sum(x["undecided"].get(k, 0) for x in pres)
        agg[k] = {"pairs": len(pres), "replayed": n, "detected": dct, "undecided": und,
                  "recall": round(dct / n, 4) if n else None,
                  "pairs_with_a_miss": sum(x["detected"].get(k, 0) < x["replayed"] for x in pres)}
    # same population for every detector: the pairs where H exists
    hp = [x for x in rows if "H" in x.get("present", [])]
    agg_h = {}
    for k in list(DETECTORS_RULE) + ["H"] + list(thr):
        n = sum(x["replayed"] for x in hp)
        dct = sum(x["detected"].get(k, 0) for x in hp)
        agg_h[k] = {"replayed": n, "detected": dct, "recall": round(dct / n, 4) if n else None}
    # false positives
    fpa = {}
    for k in list(DETECTORS_RULE) + ["H"]:
        vals = [v for d in fp.values() for fk, v in d.items() if fk.split("|")[0] == k]
        fpa[k] = {"rules_or_pairs": len(vals),
                  "with_any_fp_validation": sum(v["validation"] > 0 for v in vals),
                  "with_any_fp_all": sum(v["all"] > 0 for v in vals),
                  "with_any_fp_distinct": sum(v["distinct_all"] > 0 for v in vals),
                  "fp_distinct_total": sum(v["distinct_all"] for v in vals),
                  "fp_events_validation_total": sum(v["validation"] for v in vals),
                  "fp_events_all_total": sum(v["all"] for v in vals)}
    if am:
        bv = am.scores_normalized(val_norm)
        disj = sorted(set(val_norm) - train_norm)
        bd = am.scores_normalized(disj)
        ba = am.scores([e["CommandLine"] for e in ben_all])
        bdist = am.scores(sorted({e["CommandLine"] for e in ben_all}))
        for k, t in thr.items():
            fpa[k] = {"fp_events_validation": sum(x >= t for x in bv), "threshold": t,
                      "benign_validation": len(bv),
                      "fp_validation_forms_not_in_training": sum(x >= t for x in bd),
                      "validation_forms_not_in_training": len(bd),
                      "fp_events_all": sum(x >= t for x in ba),
                      "fp_distinct_all": sum(x >= t for x in bdist), "distinct_all": len(bdist),
                      "note": "the classifier was trained on the training split, so 'all' "
                              "includes its training data"}
    ev_cmd = [r["event"] for r in json.load(open(a.evasions, encoding="utf-8"))
              if r["event"].get("CommandLine")] if a.evasions else []
    evs = {}
    if am and ev_cmd:
        s = am.scores([e["CommandLine"] for e in ev_cmd])
        evs = {k: sum(x >= t for x in s) for k, t in thr.items()}
        evs["events"] = len(ev_cmd)
    summary = {"code_version": ver, "totals": dict(tot), "detection": agg,
               "detection_on_pairs_with_H": agg_h, "false_positives": fpa,
               "benign_events": {"validation_raw_events": len(ben_val), "all": len(ben_all),
                                 "distinct_all": len(ben_distinct),
                                 "validation_split_lines": len(val_norm)},
               "amides_evasions_cmdline": evs, "samples": a.samples, "seed": a.seed,
               "normalisers": {"N1": bld.N1.describe(),
                               "N2": {t: v[0].describe() for t, v in bld._n2.items()}}}
    os.makedirs(a.out, exist_ok=True)
    json.dump({"summary": summary, "rows": rows}, open(os.path.join(a.out, "baseline_empirical.json"),
              "w"), indent=1, ensure_ascii=True)
    print(json.dumps(summary["detection"], indent=1))
    print(json.dumps(summary["false_positives"], indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("decide", "empirical"), required=True)
    ap.add_argument("--records", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--modifiers", choices=("all", "six", "regular"), default="all")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--timeout", type=int, default=240)
    ap.add_argument("--only", default="")
    ap.add_argument("--detectors", default="B1,B2,B3")
    ap.add_argument("--attacks")
    ap.add_argument("--evasions")
    ap.add_argument("--benign")
    ap.add_argument("--amides-model")
    ap.add_argument("--samples", type=int, default=40)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    a.detectors = set(a.detectors.split(","))
    (decide_main if a.mode == "decide" else empirical_main)(a)


if __name__ == "__main__":
    main()
