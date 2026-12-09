"""E2-ii: least repairs under attacker scope (ii), an arbitrary first token (account C, WS-C3).

Runs exp_certify.py's least mode unchanged, except that the tau+ chain is built with
`GlobalModel.of(profile, None)`, as exp_certify_scope2.py does for robust mode. The patch is
applied in this process before any worker forks, so no frozen file is edited.

In addition, every group's least repair under scope (ii), rho_ii = L | tau_ii(L), is compared
with the least repair under scope (i), rho_i = L | tau_i(L), built in the same worker over the
same class partition:
  - `certify.charsets` is given the scope-(i) stages as well, so the partition refines the
    guards of both chains (the scope-(ii) certificate is then written over that finer partition;
    the checker verifies it as any other certificate);
  - `pcert.least_certificate` is wrapped to keep (P, A, rho_ii) of the current group;
  - after the extracted checker has checked the scope-(ii) certificate, the scope-(i) chain is
    built over the same partition (`certify.convert` checks each class transducer against its
    character stage) and `pcert.inclusion` decides rho_i <= rho_ii, rho_ii <= rho_i and, as a
    consistency check, rho_i <= L (true exactly when the group is robust under scope (i)).
These two inclusions are exact decisions of the Python procedure, not certificates.

Prediction (registered, coordination/C/REGISTRATIONS.md, E2-ii): rho_i <= rho_ii in
every group where both are decided, because type_ok(p, tool) <= type_ok(p, None) and every
other stage is identical, so the image is monotone. A violation is a blocker.

Units come from --units (JSONL, one key [rule, title, tool, profile, domain] per line), in file
order. The hardened YAML and size come from the v3 records. Every record also carries scope,
host, code fingerprint and the TypeOK state counts of both scopes.

  python exp_certify_least_scope2.py --units UNITS.jsonl --records V3.jsonl --rules DIR \
      --models DIR --out DIR [--timeout 1800]      (always --mode least --domain trimmed)
  python exp_certify_least_scope2.py --selftest --rules DIR --models DIR   (patch check only)
"""
from __future__ import annotations

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import certify  # noqa: E402
import exp_certify as xc  # noqa: E402
from exp_certify_shard import code_fingerprint, host_info  # noqa: E402
from ruleproof import argfuscator_global as ag, pcert  # noqa: E402

_stage_sfts = certify.stage_sfts
_charsets = certify.charsets
_least_certificate = pcert.least_certificate
_check = certify.check
_run_one = xc.run_one
S = {}


def stage_sfts_scope2(profile, tool, domain):
    s2 = _stage_sfts(profile, None, domain)
    s1 = _stage_sfts(profile, tool, domain)
    typeok2 = [obj for name, (_, obj) in s2 if name == "TypeOK"][0]
    assert typeok2 is ag.GlobalModel.of(profile, None).typeok, "scope (ii) chain not tool-free"
    S.update(s1=s1, typeok_states=[len(ag.GlobalModel.of(profile, tool).typeok), len(typeok2)])
    return s2


def charsets_both(stages, langs):
    return _charsets(list(stages) + list(S.get("s1", [])), langs)


def least_certificate_keep(P, A, sfts, meta=None, max_configs=None, chain=None):
    text, H, ch = _least_certificate(P, A, sfts, meta=meta, max_configs=max_configs, chain=chain)
    S.update(P=P, A=A, H=H)
    return text, H, ch


def check_then_compare(text):
    out = _check(text)
    rec = xc.G["partial"]["groups"][-1]
    rec["typeok_states_i_ii"] = S.get("typeok_states")
    P, A, Hii = S.pop("P"), S.pop("A"), S.pop("H")
    rec["outcome"], rec["check_s"] = out          # keep the verdict if the comparison times out
    rec["step"] = "least checked"
    t0 = time.time()
    s1 = S["s1"]
    pcert.check_wf(P, [obj for _, obj in s1])
    ch1 = pcert.Chain(P, A, certify.convert(P, s1))
    Hi = pcert.union(A, ch1.last)
    del ch1
    rec["least_states_scope_i"] = len(Hi)
    # amendment A1 (R-C-2): the cheap consistency check first, each result stored as soon as
    # it is decided. rho_i <= L iff the group is robust under scope (i) (true for E10 flips,
    # false for groups of E2's scope-(i) EVADABLE units that are not already robust)
    inc3, _ = pcert.inclusion(Hi, A)
    rec["rho_i_subset_L"] = inc3 is not None
    inc, _ = pcert.inclusion(Hi, Hii)
    rec["rho_i_subset_rho_ii"] = inc is not None
    inc2, _ = pcert.inclusion(Hii, Hi)
    rec["rho_ii_subset_rho_i"] = inc2 is not None
    rec["compare_s"] = round(time.time() - t0, 2)
    rec["scope_compared"] = True
    return out


def main(argv):
    if "--selftest" in argv:
        xc.load(argv[argv.index("--rules") + 1], argv[argv.index("--models") + 1])
        for tool in ("tasklist", "schtasks", "powershell"):
            p = xc.G["models"][tool][0]
            st = stage_sfts_scope2(p, tool, "trimmed")
            names = [n for n, _ in st]
            print(json.dumps({"tool": tool, "profile": p.index, "typeok_states_i_ii":
                              S["typeok_states"], "stages": names}))
            assert S["typeok_states"][0] != S["typeok_states"][1]
        return
    for flag, val in (("--mode", "least"), ("--domain", "trimmed")):
        if flag in argv and argv[argv.index(flag) + 1] != val:
            sys.exit(f"E2-ii: {flag} must be {val}")
    for bad in ("--closure", "--limit", "--chars", "--order", "--save-least"):
        if bad in argv:
            sys.exit(f"E2-ii: {bad} is not part of the registration")
    i = argv.index("--units")
    units_path = argv[i + 1]
    del argv[i:i + 2]
    units = [tuple(json.loads(line)) for line in open(units_path) if line.strip()]
    order = {k: n for n, k in enumerate(units)}
    records = argv[argv.index("--records") + 1]
    hy, size = {}, {}
    for line in open(records, encoding="utf-8"):
        r = json.loads(line)
        for pr in r.get("profiles", []):
            for dom in ("trimmed",):
                k = (r["rule"], r["title"], r["tool"], pr["profile"], dom)
                if k in order:
                    hy[k] = (r.get("hardening") or {}).get("yaml")
                    size[k] = (len(pr.get("modelled", [])), (pr.get(dom) or {}).get("seconds") or 0)
    missing = [k for k in units if k not in hy]
    if missing:
        sys.exit(f"E2-ii: {len(missing)} units not in the v3 records")
    fp, host = code_fingerprint(), host_info()
    if fp["dirty"]:
        sys.exit("uncommitted changes in fingerprinted code: refusing to run E2-ii")

    def plan(path, mode):
        return [((k[0], k[1]), k[2], k[3], k[4], hy[k], size[k]) for k in units]

    def run_one(fn, args, timeout):
        import os as _os
        load0 = _os.getloadavg()
        res = _run_one(fn, args, timeout)
        res.update(experiment="E2-ii", scope="ii (first token unrestricted)", units_file=units_path,
                   code_fingerprint=fp,
                   host=dict(host, load_before=[round(x, 2) for x in load0],
                             load_after=[round(x, 2) for x in _os.getloadavg()]))
        return res

    xc.plan = plan
    xc.run_one = run_one
    if "--timeout" not in argv:
        argv += ["--timeout", "1800"]
    print(f"E2-ii: {len(units)} units; host {host}", flush=True)
    xc.main(["--mode", "least", "--domain", "trimmed", "--order", "record"] + argv)


certify.stage_sfts = stage_sfts_scope2
certify.charsets = charsets_both
pcert.least_certificate = least_certificate_keep
certify.check = check_then_compare

if __name__ == "__main__":
    main(sys.argv[1:])
