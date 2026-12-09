<p align="center">
  <img src="docs/assets/banner-platform.png" alt="RuleProof: proofs, not guesses, for Sigma detection rules" width="100%">
</p>

<h1 align="center">THE RULEPROOF PLATFORM</h1>

<p align="center">
  <b>Proofs, not guesses, for <a href="https://sigmahq.io/">Sigma</a> detection rules.</b><br>
  Answers that hold for every possible event, each backed by evidence you can check yourself.
</p>

<p align="center">
  <a href="https://github.com/DKtech-dev/THE-RULEPROOF-PLATFORM/actions/workflows/verification.yml"><img alt="Verification" src="https://github.com/DKtech-dev/THE-RULEPROOF-PLATFORM/actions/workflows/verification.yml/badge.svg"></a>
  <a href="https://github.com/DKtech-dev/THE-RULEPROOF-PLATFORM/releases"><img alt="Release" src="https://img.shields.io/github/v/release/DKtech-dev/THE-RULEPROOF-PLATFORM?style=flat-square&color=2f6fd6"></a>
  <img alt="Python 3.10 to 3.14" src="https://img.shields.io/badge/python-3.10%E2%80%933.14-0f1f35?style=flat-square">
  <img alt="Coq 8.18" src="https://img.shields.io/badge/Coq-8.18-c9821a?style=flat-square">
  <img alt="Proofs with no axioms" src="https://img.shields.io/badge/proofs-no%20axioms-0f9488?style=flat-square">
  <img alt="SARIF output" src="https://img.shields.io/badge/output-SARIF%20%C2%B7%20JSON%20%C2%B7%20HTML-6d5bd0?style=flat-square">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-0f9488?style=flat-square"></a>
</p>


<table align="center">
<tr>
<td align="center" width="25%"><b>Decide</b><br><sub>Can a rule fire? What did an edit change? Can an attacker hide in an exclusion?</sub></td>
<td align="center" width="25%"><b>Harden</b><br><sub>Does a rule survive command-line obfuscation? If not, what is its least repair?</sub></td>
<td align="center" width="25%"><b>Certify</b><br><sub>Every positive answer comes with a certificate a small, separate checker verifies.</sub></td>
<td align="center" width="25%"><b>Ship</b><br><sub>CLI, SARIF for pull requests, HTML assurance reports and a browser playground.</sub></td>
</tr>
</table>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#what-it-does">Features</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#evidence">Evidence</a> ·
  <a href="#certified-robustness-against-command-line-obfuscation">Obfuscation robustness</a> ·
  <a href="#in-continuous-integration">CI</a> ·
  <a href="#guarantees-and-limits">Limits</a> ·
  <a href="#repository-map">Repository map</a> ·
  <a href="#citing">Cite</a>
</p>

---

## Quick start

```bash
git clone https://github.com/DKtech-dev/THE-RULEPROOF-PLATFORM.git && cd THE-RULEPROOF-PLATFORM
python -m venv .venv && .venv/bin/pip install -e .
.venv/bin/ruleproof check examples/comparison/inert_alternatives.yml
```

Then try `ruleproof diff`, `ruleproof exclusions` and `ruleproof assure` (see [Install](#install)),
or build the Coq development with `make -C formal`.


## At a glance

| | Semantic review of rules and edits | Robustness against command-line obfuscation |
|---|---|---|
| **The question** | Can this rule fire? What did this edit change? Is this rule a duplicate? Can an attacker hide in this exclusion? | Does this rule detect every obfuscated variant of every command line it matches? If not, what is the least repair? |
| **The answer** | EQUIVALENT, BROADENED, NARROWED or CHANGED, with a replayed example event for each direction | ROBUST or EVADABLE (with a replayed evasion), and the least repair |
| **The proof** | Certificates bound to the rule bytes, checked without the solver | Certificates checked by a checker extracted from Coq |
| **At scale** | 10,415 SigmaHQ edits analysed; 80.6% of detection-changing edits given a verdict | 457 of 581 SigmaHQ command-line units evadable; 5 stay certified robust under renaming |

Each answer comes with evidence. That is either a concrete example event that a separately
written matcher replays, or a refutation exported as a small certificate and verified by a checker
that never calls the solver. Anything RuleProof cannot decide is reported as undetermined, with
the reason, and never counted as a pass.

On SigmaHQ's own history, no answer was contradicted by Z3, by a separately written oracle, by a
second certificate checker or by the RSigma engine, in a confirmatory run at a frozen commit
([results](docs/validation-confirmatory.md)).

**[Try it in your browser](https://dktech-dev.github.io/THE-RULEPROOF-PLATFORM/playground.html)**: the
playground runs the released engine locally through WebAssembly, and rules never leave your
machine. The [website](https://dktech-dev.github.io/THE-RULEPROOF-PLATFORM/) also has the
[interactive evidence](https://dktech-dev.github.io/THE-RULEPROOF-PLATFORM/evidence.html).

## How it compares

RuleProof is the only surveyed tool that decides how two Sigma rules, or two versions of one rule,
relate over every event, and the only one whose answers come with independently checkable
certificates. Where the same question can be put to another tool, the results are below: sigma-blindspot and the
validators were run on the same rules; the edit-direction signals are baselines rebuilt from each
method's rule and scored against RuleProof's verdicts.

<p align="center"><img src="docs/assets/compare.svg" alt="RuleProof compared with sigma-blindspot, pySigma validators, sigma-cli and cheaper edit signals on the same rules and edits" width="860"></p>

| Capability (checked in each tool's source or documentation, 2026-12-01) | RSigma 0.28.0 | pySigma 2.2.0 | SigmaHQ CI | sigma-blindspot | RuleScope 1.0.0 | SIGMASimTest | **RuleProof** |
|---|---|---|---|---|---|---|---|
| Lint (syntax, conventions) | yes | yes | yes | no | partly | no | partly |
| Runtime matching on logs | yes | yes | yes | partly | no | no | partly (its own witnesses) |
| Can the rule fire, over all events | no | no | no | yes (Sysmon rules) | no | no | **yes** |
| Semantic diff of two versions | partly (text of the AST) | no | no | no | partly (counts) | partly (overlap thresholds) | **yes** |
| Subsumption and duplicates | partly (ids, names) | partly | partly | no | partly (similarity) | partly (heuristic) | **yes** |
| Exclusion evasion under an attacker model | no | no | no | no | no | no | **yes** |
| Repair proven to keep every detection | partly (supplied events) | no | no | no | no | no | **yes**, experimental |
| Certificates a separate checker verifies | no | no | no | no | no | no | **yes**, supported fragments |

RSigma, pySigma and SigmaHQ CI are better linters and runtime engines, and RuleProof complements
them. The edit-direction scores use RuleProof's verdicts as the reference; those verdicts were
contradicted by none of the seven cross-checks. Details, versions and the remaining tools are in
the [competitive analysis](docs/competitive-analysis.md).

## Why detection rules need semantic review

A detection rule decides which attacker activity a security team ever sees, and rules change
constantly: SigmaHQ alone has over ten thousand detection edits in its history. Those edits are
reviewed with three kinds of evidence, and none of them can say what an edit does to the set of
events a rule matches:

- **Linters** (pySigma validators, RSigma's 102 lint checks, SigmaHQ CI) check how a rule is
  written. A rule can pass every check and never fire.
- **Replay tests** run the rule on recorded events. They cover what someone happened to record;
  an edit that drops an unrecorded variant passes.
- **Diffs and proxies** compare text, values or converted queries. On 8,221 SigmaHQ edits whose
  effect RuleProof decided, a structural value diff labels the direction of 427 edits wrongly (an
  edit called "narrowed" that only broadened, or the reverse), and the criterion of a recent study
  of exclusion drift labels 1,014 edits that only lost detections as neither suppression nor
  relaxation
  ([E15](docs/validation-confirmatory.md#proxy-error-e15)).

RuleProof treats a rule as what it is: a predicate over events. Comparing two versions then has a
precise answer: equivalent, broadened, narrowed, changed in both directions, or undetermined.

## What it does

| Question | Command | Answer |
|---|---|---|
| Can this rule fire at all? Does every selection matter? | `check` | an event that fires, or a proof none exists; selections proven to have no effect |
| What did this edit do to detection? | `diff`, `review` | EQUIVALENT, BROADENED, NARROWED or CHANGED, with an example event for each direction |
| Which rules duplicate or sit inside other rules? | `overlap` | proven duplicate, redundant and refinement pairs |
| Can a low-privilege attacker hide in an exclusion? | `exclusions` | the evading event and the lowest attacker level that produces it |
| Is this false-positive fix safe? | `repair` | proof that no detection is lost, the measured benign cost, a decision |
| Can someone check the proof without trusting the solver? | `certify`, `verify` | a JSON certificate bound to the rule bytes, and a separate checker |
| What is the state of a whole rule set? | `assure` | one JSON document and an offline HTML report |

An edit that tightened an exclusion, analysed and then proved:

<p align="center"><img src="docs/assets/term-diff.svg" alt="ruleproof diff reports a narrowing edit with the lost detection" width="760"></p>
<p align="center"><img src="docs/assets/term-verify.svg" alt="ruleproof certify and verify: a certificate that the new rule is contained in the old one" width="760"></p>

The lost detection is a real event the new version no longer matches; the certificate proves
that nothing was gained, and `verify` checks it against the exact bytes of both files.

<details>
<summary>More examples: dead logic, overlap, exclusion evasion, the assurance report</summary>

<p align="center"><img src="docs/assets/term-check.svg" alt="ruleproof check finds two selections that never affect the rule" width="760"></p>
<p align="center"><img src="docs/assets/term-overlap.svg" alt="ruleproof overlap finds a rewritten duplicate and a redundant rule" width="760"></p>
<p align="center"><img src="docs/assets/term-exclusions.svg" alt="ruleproof exclusions finds an exclusion an unprivileged attacker can satisfy" width="760"></p>

`ruleproof assure` writes one offline HTML file (no external resources, strict content security
policy). A real report over SigmaHQ's 1,193 Windows process-creation rules:

<p align="center"><img src="docs/assets/report.png" alt="RuleProof assurance report over SigmaHQ process-creation rules" width="860"></p>
</details>

### Defects it found in public rules

Run over the pinned SigmaHQ corpus, RuleProof found defects for which `sigma check` (sigma-cli
4.1.0 with the SigmaHQ validators) reports no issue. Write-ups for maintainers are in
[docs/reports](docs/reports/); they have not been submitted upstream yet.

- **A location filter that does nothing.** In *PUA - PingCastle Execution From Potentially
  Suspicious Parent*, the condition `1 of selection_parent_* and selection_parent_ext and
  selection_cli` lets the pattern match `selection_parent_ext` itself, so the two folder
  selections never change the result.
- **A branch that cannot fire once deployed.** A macOS rule names a selection
  `select_tree_execution|endswith`. pySigma accepts it, drops the modifier and deploys an exact
  match that `/usr/bin/tree` never satisfies.
- **Rules inside other rules.** 120 proven subsumptions, 34 of them redundant: the narrower rule
  never alerts unless a rule of equal or higher level also does. SigmaHQ CI's duplicate check,
  which compares raw mappings, catches none of them.
- **A defect in pySigma's matcher**: values with an escaped `*` or `?` are compared in escaped form.

## How it works

<p align="center"><img src="docs/assets/verification.svg" alt="How an answer is produced and checked" width="860"></p>

A rule compiles to a Boolean formula over field predicates under an explicit
[event semantics](docs/concepts/semantics.md) that follows what pySigma deploys where the Sigma
specification leaves room. A decision procedure (Boolean search with per-field theories for
presence, exact decimals and regular languages, decided over a lazily built automaton product)
either constructs an event or refutes the formula. Neither answer is trusted on its own:

- an event is replayed by a matcher written separately from the solver; a candidate it rejects is
  reported as undetermined, not as a witness;
- a refutation can be exported as a certificate whose leaves a checker re-derives with its own
  wildcard automata, bound to the SHA-256 of the rule files. The core of that checker is modelled
  in Coq ([formal/](formal/): 49 theorems, no axioms).

<details>
<summary>Architecture of the analyses</summary>

<p align="center"><img src="docs/assets/architecture.svg" alt="RuleProof architecture" width="860"></p>

Details: [architecture](docs/concepts/architecture.md), [algorithms](docs/concepts/algorithms.md),
[theorems](docs/concepts/theorems.md), [certificates](docs/guides/certificates.md),
[support matrix](docs/concepts/support-matrix.md).
</details>

## Evidence

The 1.0.0rc3 evidence comes from confirmatory runs at one frozen commit, under a
[protocol](docs/benchmark-protocol.md#100rc3-confirmatory-protocol) written before them, on the
pinned SigmaHQ repository (`ddf1d4f8`, 3,164 rules, 39,991 rule-file revisions). Every figure below
is generated from the recorded runs ([full results](docs/validation-confirmatory.md)), including
the ones that are not favourable.

<p align="center"><img src="docs/assets/val-evidence.svg" alt="Cross-checks of RuleProof's answers" width="860"></p>

The checks differ in how independent they are. Z3 decides the same compiled formula, so it shares
RuleProof's parser; the separately written oracle and the second certificate checker share no code
with RuleProof but were written from its semantics document; RSigma is an unrelated engine with its
own interpretation of Sigma. Undecided cases are listed per check and are not counted as agreement.

<p align="center"><img src="docs/assets/val-history.svg" alt="Semantic verdicts for 10,415 SigmaHQ rule edits" width="860"></p>

**Coverage.** 80.6% of detection-changing edits received a verdict. The protocol's target was 80%;
scoring edits to the logsource `definition` text the way 1.0.0rc2 did gives 78.6%, below it. Both
figures are reported, as is the 1.0.0rc2 result (77.9%, [record](docs/validation-results.md)).
Most undetermined edits change the logsource (comparing them needs a field mapping) or have a
version that pySigma itself rejects.

<p align="center"><img src="docs/assets/val-proxy.svg" alt="Proxy labels compared with semantic verdicts" width="860"></p>

**What proxies miss.** The proxies are not wrong everywhere: query identity never called a changed
edit unchanged. But a structural diff misreads the direction of hundreds of edits, and it cannot
separate, among the edits it labels mixed, the 1,567 that both lost and gained detections from the 580 that changed nothing.

**What commit messages miss.** Of the 3,853 same-log-source SigmaHQ edits that provably removed
detections, 2,168 (56.3%) have a commit message with no word for a reduction (false positive,
filter, exclusion, tighten, narrow, remove), against 13.8% of edits that changed nothing; some call
themselves typo fixes, such as "fix: typo in field name". Each comes with a lost event that a
separate matcher replays ([E19](docs/benchmarks.md#commit-messages-and-detection-loss-e19)). For
more than half of these edits, the message alone gives a reviewer no sign that detections were removed.

<p align="center"><img src="docs/assets/val-rsac.svg" alt="Held-out benchmark results" width="860"></p>

**Held-out benchmark.** RSAC is a 1,278-item benchmark built from the semantics document by a
separate process, with labels from its own reference model. On the 794 held-out items RuleProof
gave 694 definitive answers, all correct, and abstained on every construct outside its documented
semantics. The benchmark itself is not published yet, so that its hidden split stays unseen.

<details>
<summary>More measurements: comparison with sigma-blindspot, runtime, platforms, earlier experiments</summary>

**sigma-blindspot** ([AbrASM1/sigma-blindspot](https://github.com/AbrASM1/sigma-blindspot), commit
`6405134`) is the other tool that reasons over all events: it proves Sysmon rules unsatisfiable
with Z3. On 2,427 Windows rules, neither tool found a dead rule; sigma-blindspot decided 1,808 and
RuleProof 2,401 (sigma-blindspot skips categories it does not model). Where both decided, they
agree ([data](docs/evidence/e17-sigma-blindspot.json), compared with the 1.0.0rc2 corpus run).
sigma-blindspot does not compare rules or versions.

<p align="center"><img src="docs/assets/val-ablation.svg" alt="Runtime with optimisations disabled" width="860"></p>

**Runtime.** The whole corpus takes about a minute on a laptop (Intel Core i5-12450H, 5 workers).
Each optimisation is an exact rewrite: disabling one never contradicts an answer; it costs time,
and under the same budget some answers then time out.

**Mutation testing.** Of 1,198 mutants of the replay matcher, 1,157 are killed or time out
(96.6%; 96.0% in the full run before a fourth round of tests), and each of the other 41 is argued,
one by one, to be equivalent or unobservable ([accounting](docs/mutation-testing.md)).

**Platforms.** The test suite (1,934 tests) passes in hosted CI on Linux with Python 3.10 to 3.14
and on Windows and macOS (CPython 3.13), and locally on Python 3.15; the optional pySigma integrations need Python 3.11 to 3.14.

**Earlier experiments** (1.0.0rc2, [benchmarks](docs/benchmarks.md)): repairs proved to keep
every detection were replayed on 4,029 attack events from public recordings without a miss;
moved from Win7 to Win10, naive host-specific repairs turned 4,862 of 10,573 benign suppressions
into alerts; pySigma queries executed in SQLite and OpenSearch on about 20,400 boundary events
traced every disagreement to a deployment assumption such as value typing or case folding.
</details>

## Install

```bash
git clone https://github.com/DKtech-dev/THE-RULEPROOF-PLATFORM.git && cd THE-RULEPROOF-PLATFORM
python -m venv .venv && .venv/bin/pip install -e .
```

The core needs Python 3.10 or newer and depends only on PyYAML. Optional extras: `test` (pytest,
Z3), `xcheck` and `contracts` (pySigma, for SQLite cross-checks and deployment contracts).
Release artifacts with checksums and an SBOM are attached to each
[release](https://github.com/DKtech-dev/THE-RULEPROOF-PLATFORM/releases).

```bash
.venv/bin/ruleproof check examples/comparison/inert_alternatives.yml
.venv/bin/ruleproof diff examples/rule_v1.yml examples/rule_v2.yml
.venv/bin/ruleproof exclusions examples/rule_vss.yml
.venv/bin/ruleproof assure examples --html assurance.html --on-unknown report
```

Exit codes: `0` clean, `1` finding, `2` usage error, `3` the analysis could not finish (including
an unsupported construct or an unreadable file). An unfinished analysis never reads as a pass.
The [getting-started guide](docs/guides/getting-started.md) walks through each command with its
real output; the [command reference](docs/reference/cli.md) lists every option.

## In continuous integration

<p align="center"><img src="docs/assets/review-flow.svg" alt="Pull-request review flow" width="860"></p>

```bash
ruleproof review --base origin/main --pathspec rules --sarif > ruleproof.sarif
```

`review` compares every changed rule between two commits in isolated workers with time and memory
limits, and emits SARIF with the example events as annotations. A composite GitHub Action, a
policy file and pre-commit hooks are included ([CI guide](docs/guides/ci.md)).

## Guarantees and limits

What a result guarantees:

- **Witnessed** answers carry an event that the replay matcher confirms under the
  [reference semantics](docs/concepts/semantics.md).
- **Proven** answers are refutations by the decision procedure; **certified** ones were also
  accepted by the certificate checker, which re-derives every leaf without the solver.
- A budget or an unsupported construct can turn an answer into undetermined, never into a verdict.

What it does not:

- Results describe the reference semantics, not a particular SIEM. Field mapping, routing,
  collation and typing of a deployment need separate validation (`xcheck` covers SQLite).
- Not modelled: correlation rules, timeframes, external filters, `fieldref`, `expand`, `neq`,
  IPv6 CIDR, regex outside the supported fragment, nested objects, and YAML values that YAML 1.1
  reads differently. These come back undetermined ([limitations](docs/concepts/limitations.md)).
- The separately written oracle and certificate checker follow RuleProof's semantics document,
  so agreement with them shows conformance to that specification. Every history edit had been
  analysed in development runs before the confirmatory run; the held-out benchmark is the only
  evidence no version had seen, and its hand-crafted part had labels in the repository during
  development.
- Exclusion findings are relative to a [threat profile](docs/concepts/threat-model.md); a witness
  is a synthetic event, not an observed attack. No external human review has taken place yet.

## Reproducing the results

Every input is public and pinned ([data provenance](docs/data-provenance.md)). With a full clone
of SigmaHQ at `ddf1d4f8`:

```bash
experiments/run_confirmatory.sh /path/to/sigma results/
```

runs the tests, all experiments, the separately written [oracle](independent/oracle/) and
[certificate checker](independent/certificate-checker/), and regenerates the results page. The
recorded outputs of the published run are attached to the release. Earlier experiments:
[docs/reproduce.md](docs/reproduce.md).

## Repository map

| Path | What is there |
|---|---|
| [`src/ruleproof/`](src/ruleproof/) | The engine: Sigma semantics, decision procedures, repairs, certificates and the CLI |
| [`formal/`](formal/) | The Coq development: robustness, least repair, Theorem W and the certificate checkers, with no axioms |
| [`pcc/`](pcc/) | The certificate checker extracted from Coq to OCaml, and its driver |
| [`independent/`](independent/) | Separately written oracle, certificate checker and generator replay used to cross-check results |
| [`experiments/`](experiments/) | Every experiment driver and analysis script; obfuscation-robustness work is in `experiments/infinity/` |
| [`docs/`](docs/) | Guides, concepts, evidence, figures and the experiment registry (`docs/infinity/`) |
| [`tests/`](tests/) | The test suite run on every push |
| [`site/`](site/) · [`integrations/`](integrations/) | Website and playground, and CI integrations |

## Documentation

| Document | Contents |
|---|---|
| [Technical report](docs/report.md) | Problem, models, algorithms, certificates, evaluation and limits |
| [Confirmatory results](docs/validation-confirmatory.md) · [benchmarks](docs/benchmarks.md) | Every measurement, its method and its limits |
| [Getting started](docs/guides/getting-started.md) · [CI](docs/guides/ci.md) · [repair](docs/guides/repair.md) · [assurance](docs/guides/assurance.md) | Using RuleProof |
| [Semantics](docs/concepts/semantics.md) · [threat model](docs/concepts/threat-model.md) · [support matrix](docs/concepts/support-matrix.md) | What a result means |
| [Competitive analysis](docs/competitive-analysis.md) · [references](docs/references.md) | Related tools and research |
| [Release scope](docs/release.md) · [changelog](CHANGELOG.md) · [audit records](docs/history/) | What is stable, what changed, what was found and fixed |

## Certified robustness against command-line obfuscation

Attackers rewrite command lines into equivalent forms: quotes the shell ignores, carets,
look-alike letters, other option characters, shortened options. RuleProof models the
[ArgFuscator](https://argfuscator.net) generator (10 modifiers, 71 profiles of 68 Windows
executables) as a chain of symbolic finite transducers. For a rule it then decides, over every
matched command line, whether any obfuscated variant escapes. When one does, it computes the
**least repair**: the smallest rule that keeps every detection and also catches every obfuscation.
ROBUST verdicts and least repairs are accepted only with a certificate that a checker extracted
from Coq verifies.

<p align="center">
  <img src="docs/figures/graphical_abstract.png" alt="Graphical abstract: rule meets obfuscator, decide robustness, repair with proof" width="92%">
</p>

| Result on the SigmaHQ `process_creation` rules | |
|---|---|
| Command-line units an obfuscation evades, each with a replayed witness | **457 of 581** |
| ... of which the real generator realises an evasion (units with a matching event) | **456 of 456** |
| Units still certified robust once the binary may be renamed | **5**, from 3 rules |
| Earlier robust verdicts refused by the certifier, which exposed a soundness defect | **15 of 148** |
| Least repairs certified within the registered budgets (census and its registered rerun) | **308 of 577** units |
| Pattern characters a least wildcard repair needs under the Windows length bound (Coq) | about **1.34** × 10⁸ |
| Sampled obfuscations of real attack commands caught by the hardened rules (29 pairs) | **3,993 of 3,993** (original rules: 1,489) |
| Detectors run in a real Sigma back-end (pySigma, SQLite) that agree with RuleProof on every event | **679 of 680**; 5 differences in 351 million evaluations |

The theory behind it is proved in Coq, with no axioms. The least repair L ∪ τ(L) always exists.
In Sigma's wildcard fragment, though, a rule can have no least and no minimal robust repair at
all (Theorem W). In practice, a single modifier is enough to evade most rules: QuoteInsertion
alone evades 361 units.

<table>
<tr>
<td width="50%"><img src="docs/figures/fig_rq1.png" alt="Corpus robustness and the funnel to certified robust units"></td>
<td width="50%"><img src="docs/figures/fig_modifiers.png" alt="Units evaded by each modifier on its own"></td>
</tr>
<tr>
<td><img src="docs/figures/fig_conformance.png" alt="Model conformance against the real generator"></td>
<td><img src="docs/figures/fig_baselines.png" alt="Baselines: windash, normalisation, hardening and a learned classifier"></td>
</tr>
</table>

Start here: [reproduction guide](docs/infinity/REPRODUCTION_GUIDE.md) ·
[experiment registry](docs/infinity/EXPERIMENT_REGISTRY.md) (each experiment's specification,
amendments and result) · [formal contract](docs/infinity/FORMAL_CONTRACT.md) ·
[theorems](docs/infinity/THEOREM_LEDGER.md) · [limitations](docs/infinity/LIMITATIONS_REGISTER.md) ·
[Coq development](formal/). This repository publishes aggregates only: it names no evadable rule
and contains no evasion witness.

## Citing

If you use RuleProof in research, please cite it using [CITATION.cff](CITATION.cff) (GitHub's
**Cite this repository** button reads it).

## License

MIT. See [LICENSE](LICENSE).
