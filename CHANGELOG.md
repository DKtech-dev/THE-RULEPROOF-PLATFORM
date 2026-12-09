# Changelog

## 1.0.0rc4 (2026-12-09)

The release that accompanies the article "Certified Robustness and Optimal Repair of Detection
Rules against Command-Line Obfuscation".

**New: certified robustness against command-line obfuscation**
- Decides whether a rule detects every obfuscation of every command line it matches, against a
  symbolic-transducer model of ArgFuscator (10 modifiers, 71 profiles), and computes the least
  repair (`src/ruleproof/universal.py`, `robustness.py`, `obf_repair.py`, `sfa.py`).
- ROBUST verdicts and least repairs are accepted only with a certificate verified by a checker
  extracted from Coq (`src/ruleproof/pcert.py`, `pcc/`, `formal/`; no axioms).
- Experiment drivers, the experiment registry, the theorem ledger and the reproduction guide for
  the article are in `experiments/infinity/` and `docs/infinity/`.

**New**
- Project website (https://dktech-dev.github.io/THE-RULEPROOF-PLATFORM/) with an in-browser playground that runs
  the released wheel on Pyodide, interactive evidence charts and a research page. The browser
  engine gave the native verdict on 9,952 of 9,979 SigmaHQ history edits, left 27 undetermined on
  one side within the time budget, and contradicted none (`site/tests`).

**Research**
- Experiment E19 (`experiments/exp_commit_disclosure.py`): of the 3,853 same-log-source SigmaHQ
  edits RuleProof proved to lose detections, 2,168 (56.3%) have a commit message that names no
  reduction (base rate among edits that changed nothing: 13.8% of messages name one). Results in
  `docs/benchmarks.md` and on the evidence page.

**Changed**
- An undetermined witness replay now says which construct the replay matcher refused, for example
  "witness replay was undecided: re combination", and certificate errors name the construct
  outside the certificate fragment. The new `matcher.refusal()` gives that reason for any rule.
- Website redesigned: one light theme, Schibsted Grotesk and JetBrains Mono (self-hosted, OFL),
  every verdict, event and command output on the home page computed by the release wheel at build
  time, and live editing of the examples with the in-browser engine. The figures, banner and
  social preview use the same type and palette; the CHANGED colour is now crimson (#c92038),
  chosen for separation from the other verdict colours under the three common colour-vision
  deficiencies.

- Comparison with other Sigma tools on the website and in the README (`docs/assets/compare.svg`,
  `scripts/render_comparison.py`): rules decided on the same 2,427 SigmaHQ rules (RuleProof 98.9%,
  sigma-blindspot 74.5%, which skips 551 rules outside its Sysmon scope; 99.2% and 96.4% on the
  rules it does not skip; agreeing wherever both decided), planted semantic defects found (5 of 5
  against 0 of 5 for pySigma's and SigmaHQ's validators) and how often cheaper signals get the
  direction of 8,221 decided edits right, all computed from recorded runs; plus the sourced
  capability matrix, including where other tools are stronger.
- Website layout: wider on large screens, sections sized to their content, the hero window shows
  the verdict, set relation and lost event together.

**Testing**
- Replay-matcher contract tests (`tests/test_matcher_contract.py`, `tests/test_matcher_refusals.py`)
  pin every modifier, encoding, condition form and refusal reason, with expected values derived
  independently of the matcher.
- Mutation testing of the replay matcher (`docs/mutation-testing.md`): 1,198 mutants, every one
  executed; raw score 96.6% (1,157 killed or timed out; 96.0% in the full run before a fourth round
  of tests), adjusted 100% after 41 mutants argued one by one to be equivalent or unobservable.
- Every test now starts with RuleProof's module-level caches empty (`tests/conftest.py`). A cached
  result could otherwise stand in for the code under test; mutation testing showed this happening
  in workers forked from a process that had already run the suite.

**Release integrity**
- The 1.0.0rc3 wheel and sdist were rebuilt from the tag in CI, byte-identical to the published
  assets, and carry a GitHub build-provenance attestation (`gh attestation verify`). Release builds
  now fix the source archive's file modes, so a build as root reproduces too.

**Fixed**
- On macOS a wall-clock alarm that expired just before it was cancelled could terminate the
  process after the default SIGALRM handler was restored. The pending signal is now discarded.

**Documentation**
- Competitive analysis re-checked against primary sources on 2026-12-01 (sigma-blindspot's
  configuration-relative verdicts and SARIF, RSigma and Elastic duplicate checks, the Exclusion
  Ratchet's attacker-effort classification, new heuristic tools).
- Corrected: the 1.0.0rc3 entry below listed mutation testing of the matcher; that run had not
  finished at release.

## 1.0.0rc3 (2026-12-01)

Third release candidate: confirmatory validation at a frozen commit under a protocol
written before them, a separately written oracle and a second certificate checker, an unseen
benchmark (RSAC holdout), Windows and Python 3.15 testing, and two
adversarial reviews with every finding answered. See
[docs/validation-confirmatory.md](docs/validation-confirmatory.md).

**New**
- `diff --logsource-contract windows-sysmon`: compare versions with different logsource
  declarations under the pySigma sysmon and windows-logsources pipelines (`contracts` extra).
- `count()` aggregations over an edited base selection are decided, with replayed window
  witnesses.
- Certificates cover numeric comparisons and IPv4 `cidr` (`scalar-v1`).
- A getting-started guide and a command reference generated from the argument parser.

- Mixed numeric and string constraints on one field (`Size: 5` against `Size|gte: 5` and
  `Size|lte: 5`) are decided: exactly when a positive constraint is a literal, otherwise by a
  bounded search for a witness spelling.

**Fixed (production-readiness review)**
- A rule whose text holds a lone surrogate (YAML `"\ud800"`) no longer aborts `check`, `diff`,
  `exclusions`, `review` or `assure`: it is shown as `\ud800`, and JSON and SARIF stay valid for
  strict parsers. `assure --html` renders before it writes, so a failure cannot truncate a report.
- Directory walks skip symbolic links, and YAML errors report the problem and position without
  quoting the file, so a link in a repository cannot copy local content into a report.
- An unreadable file is an undetermined row (exit 3) instead of aborting the run; `certify` exits 3
  on an unreadable input, like `verify`.
- `--jobs`: the per-file deadline is only started for files a worker has taken, so a slow file can
  no longer cause a different file to be reported as over its limit.
- SARIF locations are percent-encoded in every command; durations above 1,000,000 seconds are
  rejected; review policies accept decimal `rule_seconds`; text rows without a title name their
  file; a Git step over its review budget is an undetermined result, not a usage error.
- The GitHub Action pins `upload-sarif` by commit.

**Fixed**
- Windows: text output redirected to a file or pipe no longer fails on rule titles outside the
  ANSI code page; the CLI writes UTF-8 when the stream would use a legacy code page.
- `logsource.definition` is documentation, not scope: diff, overlap, repair and certificates
  no longer treat a definition-only change as a logsource change.
- The regex flag spellings `ignorecase` and `dotall` are accepted, as in pySigma.
- Certificates keep the case mode in each wildcard member's identity.
- Non-ASCII witness characters prefer the case-fold canonical form (`μ`, not the micro sign
  `µ`), so backends with simple lower-casing also match them.
- Numeric witnesses are printed as plain decimals instead of exponent spellings (`9.5`, not `95e-1`).
- `diff --logsource-contract` reports UNDETERMINED with the reason when pySigma cannot serialise a
  rule (it raised `SigmaDetectionError` before).
- String modifiers on an unquoted number or Boolean (`startswith: 202`) are reported as
  unsupported instead of being matched as text: pySigma rejects such rules and RSigma never
  matches them.
- A numeric comparison on a quoted string (`gt: '202'`) is reported as unsupported: pySigma
  rejects it. Write the bound unquoted; certificates now accept unquoted decimal bounds.
- Search identifiers whose names fall outside the condition token characters (`filter_notepad++`)
  are accepted when a condition pattern reaches them, as in pySigma.
- A logsource custom attribute holding a non-string value (such as a `references` list) no longer
  makes the rule invalid; `category`, `product` and `service` must still be strings.

## 1.0.0rc2

Second release candidate: an adversarial audit, three new analyses, wider certificates,
experiments on SigmaHQ's history under a protocol written before their confirmatory runs, and
reproducible release builds. See [docs/history/audit-1.0.0rc2.md](docs/history/audit-1.0.0rc2.md).

**New**
- `ruleproof overlap`: semantic duplicate, redundant and refinement rules across a repository,
  proven by refutation and optionally certified (SARIF `RP007`).
- Redundant search identifiers in `check`: selections and filters that can be removed without
  changing any match (SARIF `RP008`). Found in 13 SigmaHQ rules, including one whose location
  selections are void because a `selection_parent_*` pattern also matches a required selection.
- `ruleproof assure`: one versioned JSON report and an offline HTML report over a rule set,
  with an evidence label (PROVEN, CERTIFIED, WITNESSED, POSSIBLE, UNDETERMINED) on every
  finding.
- `diff` and `review` report the change of the detection logic when only the logsource
  declaration changed; the verdict stays undetermined.
- Certificates cover `windash`, `base64`, `base64offset`, `wide` and `utf16` values.
- `scripts/release.py` builds byte-identical sdist and wheel twice, with SHA256SUMS, a
  CycloneDX SBOM and a provenance record. `scripts/check_claims.py` checks the evidence index.

**Fixed**
- Critical: Sigma rule collections (`action: global`, `reset`, `repeat`) were analysed one
  document at a time, which could report a false dead rule. They are now merged exactly as
  pySigma does.
- Conditions pySigma rejects (`AND` in upper case, `2 of`) received verdicts; they are now
  unsupported.
- Certificate checking could exhaust memory on a hostile proof and exit 1, and `verify()` had no
  deadline of its own off the main thread; both now have work and time budgets.
- `overlap` and `assure` could report a clean or proven result when a Sigma filter document, an
  unsupported rule, or an incomplete analysis was involved.
- A plain YAML mapping key that YAML 1.1 reads differently (`010`, `yes`) was accepted.
- A policy file overrode options given explicitly with their default value; `review` ignored
  undetermined exclusion analysis; an event bomb exited with the findings code; `repair` exited
  0 on unparsable rules; line breaks in titles could forge output lines; and further smaller
  defects listed in the audit record.

**Faster**
- Certificate emptiness checks prune monotonically, and the checker reuses emptiness results
  within one proof: 88.1% of decided verdicts on SigmaHQ's history edits now carry a verified
  certificate.
- `overlap` keeps matcher patterns cached: about 3.5 times faster; the whole corpus takes 72 s.
- The whole-corpus sweep takes 37.6 s instead of 70.4 s, with 10 exclusion timeouts instead of 22.
  Peak worker memory rose from 69 MB to 216 MB.

## 1.0.0rc1

First release candidate. See the [release scope](docs/release.md) for what is stable.

**New**
- `ruleproof repair`: several repair candidates, each proven to keep every detection and to
  alert only on events the original rule excluded. Candidates are scored on catalogue exposure
  and on benign impact over time-ordered train, validation and test splits. A budgeted decision
  is made, and nothing is written without `--accept`.
- Certificate format v2 with an independent wildcard-automata checker. Corpus coverage rose from
  9% to 90% of SigmaHQ rules. Accepted repairs ship with a preservation certificate.
- `ruleproof review` flags pull requests that introduce a low-capability exclusion evasion
  (SARIF `RP006`), and reads a YAML policy file.
- A composite GitHub Action, an example workflow and policy, and `ruleproof-exclusions` for
  pre-commit.
- `indexed-values-v1` semantic profile for multi-valued fields; literal certificates; Git review
  in isolated workers; SQLite execution with field-mapping pipelines.
- `--jobs` and `--memory-mib` for `check`, `exclusions` and `repair`: isolated workers with memory
  caps, per-file hard deadlines and crash containment.
- Tested on CPython 3.10 to 3.14. The `xcheck` extra requires Python 3.11+ (pySigma 2.x).
- The source distribution includes the tests, examples, experiments and documentation, so the
  suite and the benchmarks can be run from it.

**Fixed**
- Threat profiles could certify `RESISTS_UNPRIV` for exclusions that standard users can reach.
  Profiles now separate a witness catalogue from a capability bound.
- The replay matcher's cache confused `1.0` and `1.00`.
- Unquoted values that YAML 1.1 reads differently (for example `00000429`, `010` and `yes`) were
  silently reinterpreted. They are now preserved or flagged.
- A deeply nested event line crashed the CLI. Rule titles could inject terminal escape sequences.

**Benchmarks**
- Public attack recordings (EVTX-ATTACK-SAMPLES, OTRF Security-Datasets), three public goodware
  hosts, SQLite and OpenSearch execution, certificate coverage, and pySigma and sigma-cli
  comparisons. See [docs/benchmarks.md](docs/benchmarks.md).

**Faster**
- The full SigmaHQ corpus runs in 70 s instead of 204 s, with 22 timeouts instead of 218 and peak
  memory of 69 MB instead of 239 MB. Per-rule results are identical.

## 0.1.0

Initial working release: exact solver for Sigma field predicates, independent matcher,
`check`, `exclusions`, `diff`, `harden`, SQLite cross-check, text, JSON and SARIF output.
