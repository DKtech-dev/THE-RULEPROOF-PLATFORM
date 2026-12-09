# RuleProof 1.0 release scope

RuleProof is a witnessed and certified assurance engine for Sigma detection content. It answers, with a
replayed example event or an exact refutation, whether a rule can fire, whether a change
loses detections, whether an exclusion lets a catalogued low-capability attacker hide, and
whether a proposed repair keeps every detection, at what defensive benefit and at what
measured benign cost. It does not run detections in production, collect telemetry or replace
a SIEM.

## Classification

### Stable and validated

| Capability | Scope | Evidence |
|---|---|---|
| `check` | Dead rules, dead and redundant search identifiers, `scalar-v1` and `indexed-values-v1` | Z3 and enumeration differentials, pinned-corpus sweeps, regression events, adversarial solver audit (13,200 random rules), redundancy findings confirmed by Z3 and certificates (E13) |
| `overlap` | Duplicate, redundant and refinement rules in equal logsource scopes | Exhaustive-replay tests in both directions, certificates for findings, SigmaHQ corpus run (E11) |
| Rule collections | `action: global`, `reset`, `repeat`, merged as pySigma does | Executed pySigma SQLite queries on four collections |
| `diff` / review of changed rules | Equal logsources; EQUIVALENT, BROADENED, NARROWED, CHANGED with replayed witnesses; detection-logic verdict when only the logsource changed | Enumeration differential, Git review tests, SigmaHQ history (E10) with Z3 and certificates, metamorphic mutations (E12), adversarial audit (3,300 rule pairs) |
| `exclusions` | Two-sided Windows and Linux profiles, `scalar-v1` | Catalogue and bound replay, false-resistance regressions |
| `review` | Git commits, isolated workers, SARIF RP001, RP003, RP004 and RP006, YAML policy | Local demonstration repositories, action steps executed locally |
| `certify` / `verify` | Literal (v1) and item (v2) schemas; wildcards, `windash` and encodings | Adversarial harness with forged-proof rejection (including `--mods`); corpus coverage measured; adversarial certificate audit |
| Witness replay | Independent matcher, both semantic profiles | Every public SAT result |
| Input handling | Bounded YAML, JSON Lines, certificates, policies, terminal-safe text | Malformed-input campaign, hostile-input tests |
| Worker isolation | `--jobs` / `--memory-mib` for `check`, `exclusions` and `repair`; per-file hard deadline; crash containment | Identical pooled and in-process results; memory-limit, deadline and crash tests |
| Platforms | CPython 3.10–3.14 on Linux. The SQLite cross-check (`xcheck`) needs Python 3.11+ (pySigma 2.x) | Full suite on all five interpreters |

### Experimental

| Capability | Why experimental |
|---|---|
| `assure` and the HTML report | New in rc2. The JSON schema is versioned (`ruleproof-assurance-report-v1`) but may gain fields |
| `repair` (proven candidates, exposure metric, split benign impact, budgeted decision) | Benign evidence covers four public Windows hosts (three clients and a server). The catalogue defining exposure is curated |
| `harden` (single-candidate repair) | Superseded by `repair`. It checks preservation but not defensive benefit |
| `xcheck` with pySigma SQLite | Executed on 20,407 boundary events across 3,047 rules. Unconditional field-name pipelines only. OpenSearch execution is a benchmark (E8), not yet a CLI adapter |
| `indexed-values-v1` | Flat scalar elements only. No capability bounds |
| GitHub composite action | Steps executed locally; not yet exercised in a hosted pull request |

### Unsupported (reported as UNKNOWN or as an error, never as a verdict)

Correlation rules, timeframes, external filters, `fieldref`, `neq`, `expand`, timestamp parts,
IPv6 CIDR, fieldless modifier keys, regex constructs outside the admitted fragment, nested
objects, ambiguous YAML scalars, pipelines beyond field-name mapping, and threat profiles under
indexed values.

### Deferred

An OpenSearch adapter in `xcheck` (the benchmark harness exists), and Elasticsearch, Splunk and
Sentinel execution. Automata closure certificates for regular expressions, and certificates for
CIDR and numeric comparisons. IPv6 CIDR. Estate-calibrated capability bounds. Overlap across
different logsource declarations, which needs field mapping. Overlap and redundancy checks of
new rules inside `review`.

## Release checklist

| Gate | Status |
|---|---|
| Full test suite on CPython 3.10, 3.11, 3.12, 3.13 and 3.14 | See [benchmarks](benchmarks.md#tests). 1.0.0rc3: hosted CI passes on Linux (3.10–3.14), Windows and macOS (3.13); Python 3.15 passed locally (pySigma extras need 3.11–3.14) |
| Confirmatory validation at a frozen commit | 1.0.0rc3: done under a protocol written before the runs; 0 contradictions with Z3, the separately written oracle and both certificate checkers; 0 incorrect answers on the RSAC holdout ([results](validation-confirmatory.md)) |
| Release analysis identical to the frozen analysis | 1.0.0rc3: the only source changes after the frozen commit are CLI input/output hardening; E1 and E11–E14 rerun at the release commit with identical verdicts |
| Adversarial reviews | 1.0.0rc3: two automated reviews, of the evaluation and of production readiness and security; every code finding is fixed with a regression test (`tests/test_hardening.py`). Not human review |
| Differential harnesses (pipeline, indexed, regex, certificate, malformed input) | Passed: no counterexample, no accepted forgery |
| Pinned SigmaHQ corpus sweep and per-rule comparison with the previous release | Passed: 0 contradictions, 0 decided-verdict changes, 10 timeouts (22 in 1.0.0rc1) |
| Regression-event agreement | Passed: 442 of 447, 0 definitive disagreements |
| Goodware repair study with chronological splits | Done on four hosts (Win7, Win10, Win11, Server 2022) with cross-host transfer |
| Clean install of the wheel and the source distribution | Passed. Both artifacts are rebuilt byte for byte identically by `scripts/release.py`. The README quick-start runs from the installed wheel with the documented exit codes, and the full suite runs from the installed sdist on 3.13 (1,710 passed) and 3.10 (1,686 passed, 7 skipped) |
| CLI and local CI workflow checks | Passed locally. Composite action step executed in a demo repository |
| Documentation reviewed for unsupported claims | Done: every public figure recomputed from raw results; `scripts/check_claims.py` passes |
| Lint (ruff defect rules) | Clean |
| Hosted CI run | Passed on GitHub Actions: tests on CPython 3.10–3.14 (Ubuntu) and 3.13 (Windows, macOS), the separately written oracle, the Coq kernel build, lint, documentation, claims and figure checks, harness smoke runs, reproducible build and isolated wheel install |
| Build provenance | 1.0.0rc3: the `attest release` workflow rebuilt the wheel and the sdist from the tag in Fedora 45 (the release build environment), found both byte-identical to the published assets, and recorded a GitHub build-provenance attestation for them. Check with `gh attestation verify ruleproof-1.0.0rc3-py3-none-any.whl --repo DKtech-dev/RuleProof`. The wheel's bytes depend on the zlib implementation: a rebuild on Ubuntu has identical file contents but different compressed bytes |
| Published package | Not done: no PyPI upload |

## Version

`1.0.0rc3`. Hosted CI now covers Linux, Windows and macOS. A final `1.0.0` should follow an
external human review.
