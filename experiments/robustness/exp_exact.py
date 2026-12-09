"""Obfuscation-robustness of SigmaHQ process-creation rules under ArgFuscator's exact semantics.

Supersedes ``exp_robustness_sound.py`` and ``exp_windash_gap.py``, whose obfuscation model
over-approximated three of ArgFuscator's modifiers (see docs/robustness-correction.md). Here the
adversary is exactly the support of ArgFuscator's generator -- all ten of its modifiers
(``--modifiers six`` keeps the six of the previous model, ``regular`` the original four) -- under
each Windows profile of the command's executable (:mod:`ruleproof.argfuscator`).

For every EVADABLE verdict the witness is

* confirmed by RuleProof's matcher to miss the rule (inside ``robustness``),
* decomposed into a per-token, per-modifier generation trace (``ToolProfile.explain``), and
* replayed by ``independent/argfuscator-replay/replay.py``, which re-tokenises the command and
  checks every step against a transliteration of the generator, without automata.

Each evasion is also *attributed*: the analysis is re-run with each modelled modifier alone, and
the modifiers that suffice on their own are recorded.

Layers:
  A. attack-seeded: real AMIDES attack command lines that a rule matches;
  B. target-seeded: per rule, a satisfying event whose command line starts with the rule's
     target executable (a solver witness, prefixed with the executable name if needed, and
     re-confirmed by the matcher).

Usage:
    python exp_exact.py --rules $EXT/sigma/rules/windows/process_creation \
        --attacks data/amides_matches.json --models $EXT/argfuscator/models --out data/
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))

from ruleproof import argfuscator as af, matcher, robustness as rb  # noqa: E402
from ruleproof.solver import solve, Budget, SAT  # noqa: E402
from exp_robustness_corpus import compiled_rules  # noqa: E402
from exp_robustness_sound import rule_target_exes  # noqa: E402
from argfuscator_profiles import executable_of  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "af_replay", os.path.join(ROOT, "independent", "argfuscator-replay", "replay.py"))
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)

WINDASH = set("-/–—―")     # pySigma SigmaWindowsDashModifier


def lookup(models, exe):
    if not exe:
        return None, None
    base = exe[:-4] if exe.endswith(".exe") else exe
    for key in (base, exe):
        if key in models:
            return key, models[key]
    return None, None


def declared_typing_divergent(models_dir):
    """Tools whose saved sample command is typed differently by the generator itself."""
    out = set()
    for fn in sorted(os.listdir(models_dir)):
        if not fn.endswith(".json"):
            continue
        m = json.load(open(os.path.join(models_dir, fn), encoding="utf-8"))
        for p in m.get("profiles", []):
            if p.get("platform") != "windows":
                continue
            cmd, entries = af.declared_command(p)
            toks = af.tokenize(cmd, af.arguments_roundtrip(p["parameters"].get("arguments")))
            if [(t.content, t.type) for t in toks] != [(t, ty) for ty, t in entries]:
                out.add(fn[:-5].lower())
    return out


def single(profile, name):
    mods = [(n, p) for n, p in profile.modifiers if n == name]
    return af.ToolProfile(profile.tool, profile.index, mods, profile.args, profile.platform)


def mechanisms(trace):
    """Modifiers whose step changed some token in the trace."""
    if trace.get("identity"):
        return []
    used = set()
    for t in trace["tokens"]:
        for name, before, after in t["steps"]:
            if before != after:
                used.add(name)
    return sorted(used)


def lead_outside_windash(trace):
    for t in trace.get("tokens", []):
        for name, before, after in t["steps"]:
            if name == "OptionCharSubstitution" and before != after and after[0] not in WINDASH:
                return True
    return False


def analyse(rule, event, profile, budget_ms):
    b = Budget(deadline=time.monotonic() + budget_ms / 1000.0)
    res = rb.robustness(rule, event, profile, budget=b)
    rec = {"profile": profile.index, "modelled": profile.modelled(), "verdict": res.verdict,
           "reason": res.reason}
    if res.verdict != rb.EVADABLE:
        return rec
    cmd = event[rb.DEFAULT_TARGET]
    trace = profile.explain(cmd, res.witness)
    doc = {"command": cmd, "witness": res.witness, "trace": trace,
           "model": profile.replay_model()}
    ok, why = replay.check(doc) if trace is not None else (False, "no trace")
    rec.update(witness=res.witness, dropped=res.dropped, trace_mechanisms=mechanisms(trace or {}),
               normalisation_only=bool(trace) and not trace.get("identity") and not mechanisms(trace),
               replay="CONFIRMED" if ok else f"REFUTED: {why}",
               lead_outside_windash=bool(trace) and lead_outside_windash(trace))
    alone = []
    for name in profile.modelled():
        r1 = rb.robustness(rule, event, single(profile, name),
                           budget=Budget(deadline=time.monotonic() + budget_ms / 1000.0))
        if r1.verdict == rb.EVADABLE:
            alone.append(name)
    rec["sufficient_alone"] = alone
    return rec


def canonical(command, args=()):
    """The generator's own spelling of an unmodified command (trimmed, single separators)."""
    toks = af.tokenize(command, args)
    return af.assemble(toks, [t.content for t in toks]) if toks else command


def _matches(rule, ev):
    try:
        return matcher.evaluate(rule.doc, ev) is True
    except Exception:
        return False


def realistic_seed(rule, seed, exe):
    """A matched event whose command line starts with the executable -- in the generator's
    canonical spelling when that still matches -- or None."""
    cl = seed.get(rb.DEFAULT_TARGET, "")
    cands = []
    if executable_of(cl) in (exe, exe[:-4] if exe.endswith(".exe") else exe):
        cands.append(cl)
    cands.append(exe + " " + cl.lstrip())
    if exe.endswith(".exe"):
        cands.append(exe[:-4] + " " + cl.lstrip())
    # Prefer the generator's canonical spelling; a seed that ends in a separator (the rule
    # requires a space after a flag) gets a trailing argument, as a real command line would.
    for variant in [canonical(c) for c in cands] + [canonical(c + "x") for c in cands
                                                    if c.endswith(" ")] + cands:
        ev = dict(seed)
        ev[rb.DEFAULT_TARGET] = variant
        if _matches(rule, ev):
            return ev
    return None


def uses_windash(doc):
    det = json.dumps(doc.get("detection", {}), default=str)
    return "|windash" in det


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", required=True)
    ap.add_argument("--attacks", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--modifiers", choices=("all", "six", "regular"), default="all",
                    help="all: the ten modifiers; six: without Regex, ReorderArgs, Shorthands and "
                         "UrlTransformer (the previous model); regular: CharacterInsertion, "
                         "OptionCharSubstitution, QuoteInsertion and RandomCase only")
    ap.add_argument("--out", default=os.path.join(HERE, "data"))
    ap.add_argument("--budget-ms", type=int, default=6000)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    af.set_enabled(args.modifiers)

    models = af.load_models(args.models, platform="windows")
    divergent = declared_typing_divergent(args.models)
    attacks = [r["event"] for r in json.load(open(args.attacks)) if r["event"].get("CommandLine")]
    for ev in attacks:
        ev["_exe"] = executable_of(ev["CommandLine"])
    rules = [(p, r) for p, r, err in compiled_rules(args.rules) if r is not None and not r.error]
    if args.limit:
        rules = rules[:args.limit]
    print(f"{len(rules)} rules, {len(attacks)} attacks, {len(models)} Windows tools", file=sys.stderr)

    recs = []
    t0 = time.time()
    for i, (path, rule) in enumerate(rules):
        rel = os.path.relpath(path, args.rules)
        wd = uses_windash(rule.doc)
        for ev in attacks:
            try:
                if matcher.evaluate(rule.doc, ev) is not True:
                    continue
            except Exception:
                continue
            tool, profs = lookup(models, ev["_exe"])
            base = {"layer": "A", "rule": rel, "windash": wd, "exe": ev["_exe"], "tool": tool,
                    "command": ev["CommandLine"]}
            if not profs:
                recs.append(dict(base, verdict="NO_MODEL"))
                continue
            clean = {k: v for k, v in ev.items() if not k.startswith("_")}
            for p in profs:
                recs.append(dict(base, typing_divergent=tool in divergent,
                                 **analyse(rule, clean, p, args.budget_ms)))
        res = solve(rule.formula, Budget(deadline=time.monotonic() + args.budget_ms / 1000.0))
        if res.status == SAT and isinstance(res.witness, dict) and rb.DEFAULT_TARGET in res.witness:
            exes = sorted(rule_target_exes(rule))
            hit = [(e,) + lookup(models, e) for e in exes]
            hit = [h for h in hit if h[2]]
            base = {"layer": "B", "rule": rel, "windash": wd, "title": rule.title}
            if not hit:
                recs.append(dict(base, verdict="NO_MODEL"))
            else:
                exe, tool, profs = hit[0]
                seed = realistic_seed(rule, res.witness, exe)
                if seed is None:
                    recs.append(dict(base, exe=exe, tool=tool, verdict="NO_REALISTIC_SEED",
                                     solver_seed=res.witness.get(rb.DEFAULT_TARGET)))
                else:
                    for p in profs:
                        recs.append(dict(base, exe=exe, tool=tool, typing_divergent=tool in divergent,
                                         command=seed[rb.DEFAULT_TARGET],
                                         **analyse(rule, seed, p, args.budget_ms)))
        if (i + 1) % 100 == 0:
            print(f"  {i+1}/{len(rules)} rules, {time.time()-t0:.0f}s", file=sys.stderr, flush=True)

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "exact_records.jsonl"), "w", encoding="utf-8") as fh:
        for r in recs:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    summary = summarise(recs, time.time() - t0, len(models), divergent)
    summary["modifiers"] = sorted(af.ENABLED)
    json.dump(summary, open(os.path.join(args.out, "exact_summary.json"), "w"), indent=2)
    print(json.dumps(summary, indent=2))


def summarise(recs, elapsed, n_models, divergent):
    def tally(rs):
        c = {}
        for r in rs:
            c[r["verdict"]] = c.get(r["verdict"], 0) + 1
        return dict(sorted(c.items()))

    def by_rule(rs):
        """Rule-level verdict for one (layer, rule, command): EVADABLE if any profile is."""
        groups = {}
        for r in rs:
            groups.setdefault((r["rule"], r.get("command")), []).append(r["verdict"])
        out = {}
        for k, vs in groups.items():
            v = ("EVADABLE" if "EVADABLE" in vs else "ROBUST" if all(x == "ROBUST" for x in vs)
                 else "UNDETERMINED")
            out[k] = v
        return out

    s = {"elapsed_s": round(elapsed, 1), "windows_tools_modelled": n_models,
         "tools_with_divergent_declared_typing": sorted(divergent)}
    for layer in ("A", "B"):
        rs = [r for r in recs if r["layer"] == layer]
        mod = [r for r in rs if r["verdict"] not in ("NO_MODEL", "NO_REALISTIC_SEED")]
        ev = [r for r in mod if r["verdict"] == "EVADABLE"]
        rl = by_rule(mod)
        mech = {}
        for r in ev:
            for m in r.get("sufficient_alone", []):
                mech[m] = mech.get(m, 0) + 1
        s["layer_" + layer] = {
            "records": len(rs), "no_model": sum(r["verdict"] == "NO_MODEL" for r in rs),
            "no_realistic_seed": sum(r["verdict"] == "NO_REALISTIC_SEED" for r in rs),
            "profile_verdicts": tally(mod),
            "rule_command_verdicts": dict(sorted({v: list(rl.values()).count(v) for v in set(rl.values())}.items())),
            "unique_rules_evadable": len({k[0] for k, v in rl.items() if v == "EVADABLE"}),
            "unique_commands_evadable": len({k[1] for k, v in rl.items() if v == "EVADABLE"}),
            "witness_replay": {"confirmed": sum(r.get("replay") == "CONFIRMED" for r in ev),
                               "refuted": sum(str(r.get("replay", "")).startswith("REFUTED") for r in ev)},
            "evadable_records_by_sufficient_single_modifier": dict(sorted(mech.items())),
            "evadable_records_needing_combination": sum(1 for r in ev if not r.get("sufficient_alone")),
            "evadable_records_normalisation_only": sum(1 for r in ev if r.get("normalisation_only")),
            "unique_rules_evadable_by_obfuscation": len({r["rule"] for r in ev if not r.get("normalisation_only")}),
            "evadable_records_on_typing_divergent_tools": sum(1 for r in ev if r.get("typing_divergent")),
            "undetermined_reasons": _reasons([r for r in mod if r["verdict"] == "UNDETERMINED"]),
        }
        wd = [r for r in mod if r.get("windash")]
        wrl = by_rule(wd)
        s["layer_" + layer]["windash"] = {
            "rule_command_pairs": len(wrl),
            "evadable": sum(v == "EVADABLE" for v in wrl.values()),
            "unique_rules_evadable": len({k[0] for k, v in wrl.items() if v == "EVADABLE"}),
            "rules_evadable_by_option_char_alone": len({r["rule"] for r in wd if "OptionCharSubstitution" in r.get("sufficient_alone", [])}),
            "rules_with_lead_outside_windash_in_witness": len({r["rule"] for r in wd if r.get("lead_outside_windash")}),
        }
    return s


def _reasons(rs):
    c = {}
    for r in rs:
        key = (r.get("reason") or "")[:70]
        c[key] = c.get(key, 0) + 1
    return dict(sorted(c.items(), key=lambda kv: -kv[1]))


if __name__ == "__main__":
    main()
