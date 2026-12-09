"""Proof-carrying certificates for universal robustness verdicts and least repairs.

RULEPROOF INFINITY research extension; supersedes nothing in the submitted manuscript.

For a (rule, tool, profile, domain): every realisable assignment group v of the rule's
non-command-line atoms gets a certificate that the stage chain of ArgFuscator's generator
(the global rational relation tau+ of ruleproof.argfuscator_global, exact case flips) maps
L_v (restricted to the domain) into L_v -- or a counterexample of that chain. Certificates are
verified by pcc/pcc-check, extracted from formal/theories/Pcc.v.
"""
from __future__ import annotations

import hashlib
import os
import resource
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(ROOT, "src"))

from ruleproof import argfuscator_global as ag, pcert, sfa, universal as uv  # noqa: E402

CHECKER = os.path.join(ROOT, "pcc", "pcc-check")


def stage_sfts(profile, tool, domain):
    """[(name, char-level SFT)] of tau+ for the profile, as images in order."""
    G = ag.GlobalModel.of(profile, tool)
    out = []
    if domain == "trimmed":
        out.append(("Domain", ("restrict", uv.trimmed_commands())))
    out.append(("BMP", ("restrict", sfa.any_string(ag.BMP))))
    out.append(("Tokenise", ("sft", G.tok)))
    out.append(("TypeOK", ("restrict", G.typeok)))
    for name, D in G.stages:
        out.append((name, ("sft", D)))
    out.append(("Erase", ("sft", G.erase)))
    return out


def charsets(stages, langs):
    sets, singles, flip = [], [], False
    for m in langs:
        sets.extend(m.charsets())
    for _, (kind, obj) in stages:
        if kind == "restrict":
            sets.extend(obj.charsets())
            continue
        for row in obj.trans:
            for guard, o, _ in row:
                if guard is not None:
                    sets.append(guard)
                if o[0] == "set":
                    sets.append(o[1])
                elif o[0] == "str":
                    singles.append(o[1])
                elif o[0] == "flip":
                    flip = True
    return sets, "".join(singles), flip


def convert(P, stages):
    """Class transducers for the stages; each is checked against the independently derived
    class abstraction of its character stage (pcert.check_csft; raises pcert.WFError)."""
    out = []
    for _, (kind, obj) in stages:
        C = pcert.csft_restrict(obj, P) if kind == "restrict" else pcert.csft_of(obj, P)
        pcert.check_csft(P, kind, obj, C)
        out.append(C)
    return out


def check(text):
    """(verdict line, seconds) of the extracted checker on a certificate."""
    with tempfile.NamedTemporaryFile("w", suffix=".pcc", delete=False) as fh:
        fh.write(text)
        path = fh.name
    t0 = time.time()
    r = subprocess.run([CHECKER, path], capture_output=True, text=True, preexec_fn=_big_stack)
    dt = time.time() - t0
    os.unlink(path)
    out = r.stdout.strip()
    if r.returncode not in (0, 1, 2) or not out:
        out = f"CHECKER_ERROR exit={r.returncode} {out} {r.stderr.strip()[-200:]}".strip()
    return out, round(dt, 3)


def _big_stack():
    # the extracted checker uses non-tail-recursive list functions; large certificates need a
    # large native stack (a crash is reported as CHECKER_ERROR, never as a verdict)
    try:
        resource.setrlimit(resource.RLIMIT_STACK, (resource.RLIM_INFINITY, resource.RLIM_INFINITY))
    except (ValueError, OSError):
        pass


def convert_chars(P, stages):
    """Character-level one-output expansions of the stages (PCC 2; pcert.ccsft_of)."""
    return [pcert.ccsft_restrict(obj, P) if kind == "restrict" else pcert.ccsft_of(obj, P)
            for _, (kind, obj) in stages]


def certify_group(rule, profile, tool, domain, phi, meta=None, keep=None, max_configs=2_000_000,
                  chars=False):
    """One assignment group: dict with the outcome, sizes and timings. With ``chars``, the
    certificate is PCC 2: it carries the character-level stages, and the checker derives the
    class stages and decides the conditions of Proposition A itself (CharStage.v)."""
    t0 = time.time()
    Lv = uv.language(phi)
    stages = stage_sfts(profile, tool, domain)
    sets, singles, flip = charsets(stages, [Lv])
    P = pcert.Partition(sets, singles, flip)
    # independent check of Proposition A's conditions (raises pcert.WFError)
    pcert.check_wf(P, [("restrict", Lv)] + [obj for _, obj in stages])
    sfts = convert(P, stages)
    A = pcert.cnfa_of(Lv, P)
    t1 = time.time()
    ch = pcert.Chain(P, A, sfts, max_configs=max_configs)
    t2 = time.time()
    inv, cex = pcert.inclusion(ch.last, A)
    t3 = time.time()
    rec = {"classes": P.n, "A_states": len(A), "wf_checked": True, "csft_checked": True,
           "format": "PCC 2" if chars else "PCC 1",
           "stage_states": [len(b) for b in ch.langs[1:]],
           "dead": [len(d) for d in ch.deads], "convert_s": round(t1 - t0, 2),
           "chain_s": round(t2 - t1, 2), "inclusion_s": round(t3 - t2, 2)}
    if inv is None:
        rec["outcome"] = "COUNTEREXAMPLE"
        rec["cex_len"] = len(cex)
        return rec, None
    if chars:
        cert = pcert.Certificate2(P, meta)
        st = pcert.write_chars(ch, cert, convert_chars(P, stages))
        cert.inv("INV", inv)
        cert.claim("robust_c", "A", st, "INV")
    else:
        cert = pcert.Certificate(P, meta)
        st = ch.write(cert)
        cert.inv("INV", inv)
        cert.claim("robust", "A", st, "INV")
    text = cert.text()
    t4 = time.time()
    verdict, check_s = check(text)
    rec.update(outcome=verdict, cert_bytes=len(text), inv_entries=len(inv),
               write_s=round(t4 - t3, 2), check_s=check_s,
               sha256=hashlib.sha256(text.encode()).hexdigest())
    if keep:
        with open(keep, "w") as fh:
            fh.write(text)
    return rec, (P, A, ch, sfts)
