"""Independent cross-check of the universal ROBUST verdicts and of hardening's P3.

Research extension; supersedes nothing in the submitted manuscript.

A universal ROBUST verdict (``exp_universal.py``) says: no event the rule matches has a
generator output the rule misses. It is reached through the global/local whole-language
models, Shannon-expanded assignments of the other atoms, term decomposition and closed-literal
shortcuts. This experiment checks it along routes that share none of those:

1. **Matched commands.** For each assignment of the rule's non-command-line atoms
   (:func:`ruleproof.universal.valuations`, with a solver-built example event), random words of
   the rule's command-line language for that assignment are drawn (restricted to the verdict's
   domain). Each must be matched by the Sigma matcher (a disagreement would expose an error in
   the language construction).
2. **Exact per-command decision.** Each matched command goes through
   :func:`ruleproof.robustness.robustness`, the per-command decision of the submitted tool's
   extension (token-level exact closure, no global model). An EVADABLE verdict contradicts the
   universal ROBUST and is replayed by ``independent/argfuscator-replay``.
3. **Forward simulation.** Concrete generator outputs of the command are built forwards, token
   by token, from the per-stage word images (no language inclusion involved); the matcher must
   still match each one. A miss contradicts ROBUST; its trace is derived and replayed.

For each hardened rule with P3 proved, steps 1 and 3 are repeated with the matched commands of
the *original* rule and the matcher run on the *hardened* rule (P3: every obfuscation of an
event the original matched is caught by the hardened rule); the hardened rule must also match
each matched command itself (P1, whose all-events solver re-check is often inconclusive on the
large widened patterns).

A clean run is evidence, not proof: it samples. A contradiction would be a soundness defect and
is recorded with its command and output, never hidden.

Usage:
    python exp_crosscheck.py --records out/universal_records.jsonl --rules ... --models ... \
        --out data/ [--commands 12] [--outputs 25] [--jobs 4] [--timeout 300]
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exp_universal as eu  # noqa: E402
from ruleproof import argfuscator as af, matcher, robustness as rb, sfa, sigma  # noqa: E402
from ruleproof import universal as uv  # noqa: E402

G = eu.G


def forward_outputs(profile, command, rnd, n):
    """Random generator outputs of ``command``, built forwards through the exact per-stage word
    images of each token (the generator's per-token pipeline, joined as it joins tokens)."""
    toks = af.tokenize(command, profile.args)
    trs = profile.transducers()
    out = set()
    for _ in range(n):
        pieces = []
        for tok in toks:
            y = tok.content
            for _name, T, active in profile._token_stages(trs, tok, sfa.literal(y)):
                if not active:
                    continue
                img = T.word_image(y) if hasattr(T, "word_image") else sfa.image(sfa.literal(y), T)
                y = sfa.random_word(img, rnd, max_len=max(60, 2 * len(y) + 20)) or y
            pieces.append(y)
        s = ""
        for i, (tok, piece) in enumerate(zip(toks, pieces)):
            s += piece
            if i < len(toks) - 1 and tok.content[-1:] not in af.VALUE_CHARS:
                s += " "
        out.add(s)
    return sorted(out)


PRINTABLE = [(0x20, 0x7E)]
BMP = sfa.CharSet([(0, 0xD7FF), (0xE000, 0xFFFF)])


def sample_word(m, rnd, max_len=80, stop=0.3, greedy=0.5):
    """A random word of L(m): a walk that, with probability ``greedy``, takes a move towards a
    final state (so long, unconstrained languages still yield words), stops at a final state
    with probability ``stop``, and picks characters from printable ASCII when the label allows
    (otherwise, and one time in five, anywhere in the label)."""
    m = sfa.remove_eps(m).trim()
    if not m.start or not m.final:
        return None
    dist = {f: 0 for f in m.final}
    rev = {}
    for q, moves in enumerate(m.trans):
        for _cs, t in moves:
            rev.setdefault(t, []).append(q)
    frontier = list(m.final)
    while frontier:
        nxt = []
        for t in frontier:
            for q in rev.get(t, ()):
                if q not in dist:
                    dist[q] = dist[t] + 1
                    nxt.append(q)
        frontier = nxt
    s = rnd.choice(sorted(m.start))
    out = []
    while True:
        moves = m.trans[s]
        if s in m.final and (not moves or rnd.random() < stop or len(out) >= max_len):
            return "".join(out)
        if not moves:
            return None
        closer = [mv for mv in moves if dist.get(mv[1], 1 << 30) < dist.get(s, 1 << 30)]
        if closer and (len(out) >= max_len or rnd.random() < greedy):
            cs, t = rnd.choice(closer)
        else:
            cs, t = rnd.choice(moves)
        nice = sfa.cs_and(cs, sfa.CharSet(PRINTABLE))
        bmp = sfa.cs_and(cs, BMP)            # the generator's domain (no astral, no surrogate)
        pick = nice if (not nice.is_empty() and rnd.random() < 0.8) else bmp if not bmp.is_empty() else cs
        lo, hi = rnd.choice(pick.iv)
        out.append(chr(rnd.randint(lo, hi)))
        s = t
        if len(out) > 4 * max_len:
            return None


def matched_commands(rule, profile, domain, k, rnd):
    """[(event, command)]: up to ``k`` random matched commands per assignment of the other
    atoms, half of them invocations ``tool ...`` (the form the generator models)."""
    out = []
    for _val, phi, ev in uv.valuations(rule):
        L = uv.language(phi)
        if domain == "trimmed":
            L = sfa.intersect(L, uv.trimmed_commands())
        L = sfa.compact(L)
        Ltool = sfa.compact(sfa.intersect(L, sfa.concat(sfa.literal(profile.tool + " "),
                                                         sfa.any_string())))
        seen = set()
        for M in (Ltool, L):
            for _ in range(4 * k):
                if len(seen) >= k * (1 if M is Ltool else 2):
                    break
                w = sample_word(M, rnd)
                if w is None:
                    break
                seen.add(w)
        out.extend((ev, c) for c in sorted(seen))
    return out


def check_pair(rule, judge_doc, profile, domain, ncmd, nout, seed):
    """Counts and contradictions for one (rule, profile, domain): matched commands of ``rule``,
    outputs judged by ``judge_doc`` (the rule itself for ROBUST, the hardened rule for P3)."""
    rnd = random.Random(seed)
    c = Counter()
    bad = []
    target = rb.DEFAULT_TARGET
    for ev, cmd in matched_commands(rule, profile, domain, ncmd, rnd):
        event = dict(ev, **{target: cmd})
        if matcher.evaluate(rule.doc, event) is not True:
            c["language_matcher_disagreement"] += 1
            bad.append({"kind": "language", "command": cmd})
            continue
        try:
            profile.check_domain(cmd, af.tokenize(cmd, profile.args))
        except af.OutOfDomain:
            c["out_of_domain"] += 1
            continue
        c["commands"] += 1
        if judge_doc is not rule.doc:       # P1: the hardened rule keeps the original's match
            if matcher.evaluate(judge_doc, event) is True:
                c["p1_kept"] += 1
            else:
                c["p1_lost"] += 1
                bad.append({"kind": "p1", "command": cmd})
        if judge_doc is rule.doc:
            try:
                v = rb.robustness(rule, event, profile, target_field=target)
                c["per_command_" + v.verdict] += 1
                if v.verdict == rb.EVADABLE:
                    trace = profile.explain(cmd, v.witness)
                    bad.append({"kind": "per-command", "command": cmd, "witness": v.witness,
                                "replay": eu._replay(profile, _R(cmd, v.witness, trace))})
            except af.OutOfDomain:
                c["per_command_out_of_domain"] += 1
            except rb._Abstain:
                c["per_command_abstain"] += 1
        try:
            outs = forward_outputs(profile, cmd, rnd, nout)
        except af.OutOfDomain:
            c["forward_out_of_domain"] += 1
            continue
        for x in outs:
            c["outputs"] += 1
            if matcher.evaluate(judge_doc, dict(event, **{target: x})) is not True:
                trace = profile.explain(cmd, x)
                bad.append({"kind": "forward", "command": cmd, "output": x,
                            "replay": eu._replay(profile, _R(cmd, x, trace))})
                c["forward_misses"] += 1
    return c, bad


class _R:
    def __init__(self, original, witness, trace):
        self.original, self.witness, self.trace = original, witness, trace


def run(task, timeout):
    path, title, tool = task[:3]
    rule = next(r for r in G["rules"][path] if (r.title or "") == title)
    profiles = {p.index: p for p in G["models"][tool]}
    key = (os.path.basename(path), title, tool)
    rec = {"rule": key[0], "title": title, "tool": tool, "checks": []}
    for kind, pidx, dom, doc in G["todo"][key]:
        p = profiles[pidx]
        judge = rule.doc if doc is None else doc
        seed = f"{key}|{pidx}|{dom}|{kind}"
        r, err = eu._timed(timeout, check_pair, rule, judge, p, dom, G["ncmd"], G["nout"], seed)
        d = {"kind": kind, "profile": pidx, "domain": dom}
        if r is None:
            d["error"] = err
        else:
            d["counts"], d["contradictions"] = dict(r[0]), r[1]
        rec["checks"].append(d)
    return rec


def plan(records_path):
    """{(rule, title, tool): [(kind, profile, domain, hardened doc or None)]}."""
    todo = {}
    with open(records_path, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            key = (r["rule"], r["title"], r["tool"])
            items = []
            for pr in r.get("profiles", []):
                for dom in uv.DOMAINS:
                    if pr.get(dom, {}).get("verdict") == uv.ROBUST:
                        items.append(("robust", pr["profile"], dom, None))
            h = r.get("hardening") or {}
            if h.get("p3") is True and h.get("yaml"):
                import yaml
                doc = sigma.compile_rule(yaml.safe_load(h["yaml"])).doc
                for pr in r.get("profiles", []):
                    items.append(("p3", pr["profile"], "all", doc))
            if items:
                todo[key] = items
    return todo


def summarise(recs):
    s = Counter()
    by_kind = {"robust": Counter(), "p3": Counter()}
    contradictions = []
    for r in recs:
        if "error" in r or r.get("killed"):
            s["pairs_failed"] += 1
        for d in r.get("checks", []):
            k = by_kind[d["kind"]]
            k["checks"] += 1
            if "error" in d:
                k["timeout" if d["error"] == "timeout" else "error"] += 1
                continue
            for name, v in d["counts"].items():
                k[name] += v
            for b in d["contradictions"]:
                contradictions.append(dict(b, rule=r["rule"], tool=r["tool"], profile=d["profile"],
                                           domain=d["domain"], check=d["kind"]))
    return {"pairs": len(recs), "pairs_failed": s["pairs_failed"],
            "robust": dict(by_kind["robust"]), "p3": dict(by_kind["p3"]),
            "contradictions": len(contradictions),
            "contradiction_examples": contradictions[:20]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--modifiers", choices=("all", "six", "regular"), default="all")
    ap.add_argument("--out", required=True)
    ap.add_argument("--commands", type=int, default=12, help="matched commands per assignment")
    ap.add_argument("--outputs", type=int, default=25, help="forward outputs per command")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=300, help="seconds per (profile, domain) check")
    a = ap.parse_args(argv)
    af.set_enabled(a.modifiers)
    os.makedirs(a.out, exist_ok=True)
    G["todo"] = plan(a.records)
    G["ncmd"], G["nout"] = a.commands, a.outputs
    eu.run = run                      # the scheduler's workers call exp_universal.run
    ts = [t for t in eu.tasks(a.models, a.rules) if (os.path.basename(t[0]), t[1], t[2]) in G["todo"]]
    ts = [(t[0], t[1], t[2], len(G["todo"][(os.path.basename(t[0]), t[1], t[2])])) for t in ts]
    print(f"{len(ts)} rule-tool pairs, {sum(t[3] for t in ts)} checks", flush=True)
    eu._load(a.models, a.rules, None)
    t0 = time.time()
    recs = []
    with open(os.path.join(a.out, "crosscheck_records.jsonl"), "w", encoding="utf-8") as fh:
        # the scheduler's hard kill allows timeout * (2 + HARDEN_FACTOR) * task[3]: checks per pair here
        for i, rec in enumerate(eu._schedule(ts, a.timeout, a.jobs), 1):
            recs.append(rec)
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            if i % 10 == 0:
                print(f"  {i}/{len(ts)} pairs, {time.time() - t0:.0f}s", flush=True)
    s = summarise(recs)
    s.update(modifiers=sorted(af.ENABLED), commands_per_assignment=a.commands,
             outputs_per_command=a.outputs, elapsed_s=round(time.time() - t0, 1))
    with open(os.path.join(a.out, "crosscheck_summary.json"), "w", encoding="utf-8") as fh:
        json.dump(s, fh, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
