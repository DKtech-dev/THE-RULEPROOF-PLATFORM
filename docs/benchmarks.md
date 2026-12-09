# Benchmarks

The 1.0.0rc3 confirmatory results, with their protocol, deviations and every cross-check, are on
their own generated page: [confirmatory validation results](validation-confirmatory.md) (charts
`assets/val-*.svg`, rendered by `scripts/render_validation_figures.py`). This page records the
earlier experiments; every other number in the README comes from here or from the generated
1.0.0rc2 [validation results](validation-results.md). All runs used one laptop: Intel Core i5-12450H
(12 threads), 16 GB RAM, Fedora 45, CPython 3.13.17 unless stated. Inputs are public and pinned:
SigmaHQ at `ddf1d4f8`, the Nextron `evtx-baseline` v0.8.5 Sysmon logs, EVTX-ATTACK-SAMPLES and OTRF
Security-Datasets (see [data provenance](data-provenance.md)). Commands are in
[reproducing the results](reproduce.md). The figures are rendered by `scripts/render_figures.py`
from [`assets/benchmarks.json`](assets/benchmarks.json) and
[`assets/validation-results.json`](assets/validation-results.json).

E1 was run at 1.0.0rc2 (commit `7890f30`); E2 and E12 at `05d061c` (the E1, E2 and E12 result files
do not record a commit); E10's first pass, which computed the Z3 checks and pySigma baselines, at
the development commit `299126c`, with its verdicts and certificates recomputed at `c65f18c`; and
E11, E13 and E14 at `c65f18c`. The repair, attack, backend and matcher experiments (E4–E9) were
run on 1.0.0rc1; the analysis code they exercise is unchanged in its verdicts (E1 shows no
decided-verdict change between the two).

| Benchmark | Headline | Section |
|---|---|---|
| Whole SigmaHQ corpus | 3,164 rules in 37.6 s, 10 timeouts at 3 s per rule, 216 MB peak per worker | [E1](#corpus-e1-and-regression-events-e2) |
| SigmaHQ attack recordings | Matcher agrees with SigmaHQ CI on 442 of 447 counted cases, with 0 definitive disagreements | [E2](#corpus-e1-and-regression-events-e2) |
| Repairs on attack recordings | 0 of 69 proven repair candidates lost an attack detection | [E5](#repairs-on-real-attack-recordings-e5) |
| Repairs on benign telemetry (4 hosts) | Held-out new alerts, reviewed vs automatic: Win7 0 vs 161 (post-hoc), Win10 0 vs 127, Win11 36 vs 137 (drift), Server 2022 9 vs 96 | [E4](#repair) |
| Cross-host transfer | Automatic repairs moved between hosts: 4,862, 2,098, 1,851 and 306 new alerts. Reviewed recommendations: 1, 54, 15 and 5 | [E4](#second-host-and-cross-host-transfer) |
| Backend execution | SQLite and OpenSearch run pySigma queries on about 20,400 events. Every disagreement explained: value typing, case-sensitive mappings, Lucene regex anchoring, CIDR on keyword fields, Unicode folding | [E6](#backend-execution-e6), [E8](#opensearch-execution-e8) |
| Attack recordings (public) | Detected: 209 of 267 EVTX-ATTACK-SAMPLES and 111 of 117 OTRF recordings. 427 proven repair checks missed 0 of 4,029 caught attack events | [E7](#detection-on-public-attack-recordings-e7) |
| Certificates | 93.3% of corpus rules inside the certificate fragment. Median proof 303 B, verified in 2.5 ms | [Certificates](#certificates) |
| Differential and fuzz harnesses | No counterexample and no accepted forged proof | [Harnesses](#differential-and-adversarial-harnesses) |
| SigmaHQ's own matcher (pySigma `sigma.matching`) | Agrees on 472 of 473 recorded regression events. Boundary differences are type-strict integers (402 rules) and a pySigma escaping defect (7 rules) | [E9](#agreement-with-sigmahqs-own-matcher-e9) |
| Compared with pySigma validators and sigma-cli | 0 of 5 planted semantic defects reported by either, 5 of 5 by RuleProof | [Conventional checkers](#conventional-checkers) |

Hosted CI (GitHub Actions): the test suite on CPython 3.10–3.14 (Ubuntu) and on Windows and macOS,
the separately written oracle's tests, the Coq build, lint, documentation checks, harness smoke runs,
the reproducible build and an isolated wheel install. Not measured: Elasticsearch, Splunk or
Sentinel execution.

## Methods and results

All runs started from an idle machine unless stated.

### Tests

- 1.0.0rc2: 1,710 passed on CPython 3.11.18, 3.12.16, 3.13.17 and 3.14.9. On 3.10.22, 1,686 passed
  and 7 pySigma-dependent tests were skipped by design (`xcheck` needs pySigma 2, which needs Python 3.11+).
- 1.0.0rc1: 1,659 passed on 3.11–3.14; 1,639 passed with 3 suites skipped on 3.10.
- Lint: `ruff` defect rules (E9, F, B) clean on `src`, `tests`, `experiments` and `scripts`.
- Final harness pass on the restructured tree: scalar and indexed pipeline fuzz, regex fuzz, literal and
  wildcard certificate fuzz (42 certificates, 2,580 forged proofs rejected) and 1,000 malformed inputs,
  all with zero counterexamples or failures.
- Clean install: `uv build` produced the sdist and wheel. A fresh 3.12 environment installed the
  wheel offline from the local cache, and the README's quick-start commands ran against it with the
  documented exit codes. Under `python -I` it ran `--version`, certified and verified
  a v2 refutation, ran `repair` and loaded the bundled profiles.

### Differential and adversarial harnesses

| Harness | Inputs | Result |
|---|---|---|
| `harness/fuzz.py` (scalar) | 2,400 random rules × 1,368 events | 0 counterexamples. Seeds 1–4 reproduce earlier verdict counts exactly |
| `harness/fuzz.py ... indexed-values-v1` | 1,500 random rules × about 3,100 list-valued events | 0 counterexamples |
| `harness/certfuzz.py` (v1) | 1,800 random claims, both profiles | 317 certificates, all true. 22,710 forged proofs all rejected |
| `harness/certfuzz.py --wild` (v2) | 720 random wildcard and integer claims | 101 certificates, all true. 9,000 forged proofs all rejected |
| `harness/rxfuzz.py` | 2,800 regex and wildcard product queries (743 UNSAT claims) | 0 counterexamples. Seeds 11 and 12 reproduce earlier counts |
| `harness/parserfuzz.py` | 18,000 mutated rules, conditions, certificates and events | 0 unexpected exceptions, none over 5 s |

### Certificates

Coverage of the pinned corpus at 1.0.0rc2 (E14): 289 rules in the literal fragment and
2,663 more in the item fragment, 2,952 of 3,164 (93.3%). Earlier: 289 (9.1%) with literal
proofs only, and 2,865 (90.5%) at 1.0.0rc1, before `windash` and the encoding modifiers were
admitted. Outside: modifiers such as `re`, `cidr` and comparisons (128), keyword lists (74), and
others (10). Stress test: each in-fragment rule was certified equivalent to a byte-identical copy and
verified: 2,922 verified, 10 at the 10 s generation cap, 20 over the work budget, 0 rejected.

| | p50 | p95 | max |
|---|---|---|---|
| Generation | 0.0051 s | 0.0413 s | 8.08 s |
| Verification | 0.0025 s | 0.0058 s | 5.24 s |
| Certificate size | 303 B | 405 B | 10,214 B |

The stress test shares atoms between the two inputs, so it is easier than a real diff.
Certificates bind the Unicode database version (15.1.0 on 3.13, 15.0.0 on 3.12): verify with the
interpreter family that produced them.

### Corpus (E1) and regression events (E2)

| Measure | Performance work complete | 1.0.0rc1 | 1.0.0rc2 |
|---|---|---|---|
| E1 wall / peak worker RSS | 69.5 s / 68 MB | 70.4 s / 69 MB | 37.6 s / 216 MB |
| Check SAT / UNKNOWN | 3,125 / 38 | 3,125 / 38 | 3,125 / 38 |
| Exclusion timeouts at 3 s | 22 | 22 | 10 |
| Replayed branch / capability witnesses | 1,411 / 1,372 | 1,417 / 1,378 | 1,595 / 1,556 |
| Per-rule decided-status contradictions with 1.0.0rc1 | | | 0, with 0 verdict transitions |
| E2 agreement / undecided / solver timeouts | 442 of 447 / 5 / 5 | 442 of 447 / 5 / 5 | 442 of 447 / 5 / 4 |

All runs on an idle machine. In 1.0.0rc2, `check` also decides redundant search identifiers. The
larger matcher pattern cache makes witness replay faster, which turns 12 exclusion timeouts into
verdicts, and raises the peak memory of a worker from 69 MB to 216 MB.

### Repair

E4 (`experiments/exp_repair_review.py`, 5 workers, about 15.5 min per run) is described in
[repair review](guides/repair.md#goodware-study-e4). It ran on 33 load-bearing `EVADABLE_FREE` rules,
with one 600 s timeout.

| Run | Recommended | Analyst review | Abstain | Held-out new alerts on recommended | Notes |
|---|---|---|---|---|---|
| Legacy auto-accept | 26 accepted | n/a | n/a | 161 / 551 | 23 of 26 still FREE-evadable |
| Carve-out-all (first design) | 18 | 4 | 10 | 253 | Negative result, design rejected |
| Zero-validation-alert budget | 10 | 12 | 10 | 13 / 61 | Clean held-out. FREE exposure 230 → 161 |
| Final policy (bound ≤ 0.3), post-hoc | 1 | 21 | 10 | 0 / 0 | Exposure 3 → 1. The evidence rule was motivated by the previous row's test result |

For the final policy's 21 analyst-review cases, the least alerting beneficial candidates would
cost 90 held-out alerts over 480 suppressions and reduce FREE exposure from 525 to 278. They are
presented, not deployed.

#### Server host

Windows Server 2022 (1,393,959 records, 30,000 per EventID, 3 workers, 14.1 min): 59 load-bearing
rules (1 timeout). Legacy: 51 accepted, 96 of 1,488 held-out new alerts, and 2,098 of 9,901 on
Win10. Reviewed: 5 recommended, 9 of 1,715 held-out and 54 of 5,641 on Win10, with 32 analyst
review and 21 abstain.

#### Third host

Win11 client (1,725,047 records, 30,000 per EventID, 3 workers, 18.5 min): 62 load-bearing rules
(1 timeout). Legacy: 53 accepted, 137 of 1,946 held-out new alerts, and 1,851 of 9,727 on Win10.
Reviewed: 9 recommended, 36 of 1,667 held-out and 15 of 6,564 on Win10, with 26 analyst review
and 26 abstain. See [the repair guide](guides/repair.md#third-host-win11-client-clean-evaluation-with-a-failure)
for the drift analysis.

#### Second host and cross-host transfer

`win10-client` (749,437 Sysmon records, 30,000 per EventID): 68 load-bearing `EVADABLE_FREE`
rules, 1 timeout, about 19.4 min with 4 workers. The policy was fixed before this data was read.

| Run | Legacy accepted, held-out / cross-host new alerts | Reviewed recommended, held-out / cross-host new alerts | Analyst review / abstain |
|---|---|---|---|
| Win10 built, Win10 held-out, Win7 transfer | 59: 127 / 2,326 and 306 / 1,506 | 6: 0 / 758 and 5 / 744 | 33 / 28 |
| Win7 built, Win7 held-out, Win10 transfer | 26: 161 / 551 and 4,862 / 10,573 | 1: 0 / 0 and 1 / 35 | 21 / 10 |

Worker memory reached about 1.8–2.0 GB per worker with both pools loaded. Four workers used
about 7.4 GB, with some swap on the 16 GB laptop.

### Backend execution (E6)

`experiments/exp_xcheck_sqlite.py` converts every rule with pySigma's SQLite backend and executes
the query in SQLite over solver-generated boundary events. The events are witnesses, non-matches,
exclusion and identifier events, and their case mutations. It then compares each answer with the
reference matcher. `experiments/exp_xcheck_typed.py` repeats the run with NUMERIC column affinity.
Each run takes about 47 s with 5 workers. 117 rules were skipped (keywords or unsupported
predicates).

| Column typing | Rules tested | Rules with a disagreement (portable / unicode mode) | Events disagreeing |
|---|---|---|---|
| Text columns | 3,047 | 396 / 393 | 741 of 20,407 |
| Numeric affinity | 3,047 | 8 / 6 | 14 of 20,407 |

Every disagreement was classified. With text columns, 393 rules contain integer rule values:
pySigma emits `logtype=2000`, and SQLite does not equal the text `'2000'` to the integer `2000`.
A direct check returned 0 rows on a text column and 1 row with numeric affinity or integer
storage. The other 3 come from SQLite's `LIKE` and `NOCASE`, which fold only ASCII case, while
the reference folds Unicode (`µ`/`Μ`, `É`/`é`). With numeric affinity, 4 rules disagree because
SQLite rewrites numeric-looking text (`" 10."` becomes `10.0`), and 4 are the same Unicode
folding cases. No disagreement pointed to a translation or reference-semantics error. Both
classes are real deployment differences: how event values are typed, and which case folding the
backend uses.

### Repairs on real attack recordings (E5)

`experiments/exp_attack_preservation.py` takes SigmaHQ's `regression_data` (events recorded while
the technique ran) for every rule that has exclusions. It builds the telemetry-free repair
candidates, checks the three proofs, and replays the attack events.

| Measure | Result |
|---|---|
| Rules with regression data and exclusions | 128, with 1 timeout |
| Rules firing on their own attack events | 125 |
| Candidates built / proven | 70 / 69 |
| Proven candidates that stopped firing on any attack event | 0 |
| Wall time | 148 s, 3 workers |

### Detection on public attack recordings (E7)

`experiments/exp_attack_detection.py` replays every pinned SigmaHQ Windows rule over each
recording. Events are routed to rules by logsource the way SigmaHQ's Windows conventions do:
Sysmon event IDs to categories, PowerShell 4103/4104/400/600 to `ps_*` categories, and other
channels to services. Security 4688 is not routed to `process_creation`, because those rules use
Sysmon field names. For each firing rule with exclusions, it builds the telemetry-free repair
candidates, proves them, and replays the attack events the rule caught.

| Dataset | Recordings (routable) | Detected by ≥1 rule | Rules fired | Alerts | Proven repair checks | Attack events missed by a proven repair |
|---|---|---|---|---|---|---|
| EVTX-ATTACK-SAMPLES (278 EVTX, 37,364 events) | 278 (267) | 209 (78%) | 368 | 1,446 | 169 over 350 caught events | 0 |
| OTRF Security-Datasets, atomic Windows (155 archives, 788,932 events) | 155 (117) | 111 (95%) | 267 | 9,908 | 258 over 3,679 caught events | 0 |

1,855 (EVTX) and 4,639 (OTRF) rule-event evaluations were undecided by the matcher (unsupported constructs or event
shapes). They count as not detected. Detection rate measures SigmaHQ's coverage of these
recordings under the reference semantics. It is not a property of RuleProof, which is evaluating
the rules.

### OpenSearch execution (E8)

`experiments/exp_opensearch.py` uses OpenSearch 2.17.1 (Lucene 9.11.1) in a local container,
bound to `127.0.0.1` with the security plugin disabled and a 3 GB heap, through the pySigma
OpenSearch Lucene backend 2.0.3. It indexes the same boundary events as E6 and runs each rule's
query as a `query_string` filtered to that rule's events. Rules whose events use dotted field
names get their own index. One query (a hash list) exceeded 200 KB and was not run. A first
attempt with a 1 GB heap ran out of memory on that query.

| Mapping | Rules executed | Rules disagreeing | Events disagreeing |
|---|---|---|---|
| every string a `keyword` | 3,046 | 2,935 (96.4%) | 5,982 of 20,404 |
| `keyword` with a lowercase normalizer | 3,046 | 75 (2.5%) | 118 of 20,404 |

With plain `keyword` fields, Sigma's case-insensitive values meet case-sensitive terms: almost
every rule misses a case variant. With a lowercase normalizer the 75 remaining rules divide into
three classes. **72 use `|re`**: pySigma writes them as Lucene regular expressions, which must
match the whole term and do not treat `^`/`$` as anchors, while Sigma's `re` is an unanchored
search; the normalizer also makes case-sensitive regexes such as `/-D/` match `-d`. **2** are
the Unicode folding cases seen in SQLite. **1** is `cidr` on a `keyword` field (`10.0.0.0\/8` as a
literal string), which never matches a single address. That last one needs an `ip` mapping. The
regex and CIDR classes are translation or mapping gaps a deployment should know about.

### Agreement with SigmaHQ's own matcher (E9)

pySigma 2.1.2 ships SigmaHQ's own event matcher (`sigma.matching`), a fully independent Sigma
implementation. `experiments/exp_pysigma_matcher.py` runs it alongside RuleProof's matcher on every
rule, over the boundary events of E6 and over SigmaHQ's recorded regression events. It takes 45 s
with 4 workers.

| Event set | Rules compared | Events compared | Rules disagreeing | Events disagreeing |
|---|---|---|---|---|
| SigmaHQ regression recordings | 443 | 473 | 1 | 1 |
| Solver-generated boundary events | 3,153 | 20,948 | 414 | 786 |

Classification of the 414 rules:

- **402** contain integer or Boolean rule values. pySigma's matcher compares them type-strictly:
  checked directly, `F: 401` matches the integer `401` but not the text `'401'`, and `true` matches
  `True` but not `'true'`. RuleProof's reference semantics compares their text. This is a modelling
  choice, and it is the same effect as SQLite's text columns. The single regression disagreement is
  of this kind (`HasFullTrust: true`).
- **7** come from a **defect in pySigma's matcher**. For values without wildcards,
  `MatchCompiler._compile_string_match` compares against `str(value)`, the re-escaped
  representation (`'a\\*b'`), instead of the parsed literal (`a*b`). A rule value with an escaped
  `*` or `?` therefore matches the wrong string (reproduced for `\*` and `\?`; an escaped `\\` was
  not reproduced). pySigma's own parser and RuleProof agree on
  the literal. An affected SigmaHQ rule is *Hiding Files with Attrib.exe*. Not yet reported
  upstream.
- **2** use keywords: pySigma searches the serialized raw event, field names included, while the
  reference searches field values.
- **3** are null and empty-value, CIDR or base64 edge cases inside rules that also carry integer
  values.

### Conventional checkers

Five planted semantic defects in `examples/comparison`, checked with `experiments/exp_validator_comparison.py`
and with the current `sigma check`.

| | pySigma 2.2.0 validators | sigma-cli 4.1.0 with SigmaHQ validators 0.30.0 | RuleProof |
|---|---|---|---|
| Planted semantic defects found | 0 of 5 | 0 of 5 (only naming and metadata conventions reported) | 5 of 5 |
| Whole SigmaHQ corpus (sigma-cli 3.1.0, earlier run) | n/a | 88.1 s, 71 issues (58 escaped wildcards, 8 numbers as strings, 4 logsource, 1 ATT&CK tag) | 390 rules with a catalogued FREE evasion, 239 possible at FREE, 3 with only inert exclusions |

pySigma's SQLite backend converts all five fixtures, one of them silently to `Details=279`.
RuleProof reports the dead rule and the swallowed selection as UNSAT, the LOLBin exclusion as
`EVADABLE_FREE` with a witness, the ambiguous scalar as undetermined with the YAML 1.1 reading
stated, and the two inert selections as redundant identifiers. The two kinds of check are
complementary: `sigma check` enforces conventions, RuleProof reasons about what a rule can match.

### Not validated

macOS and Windows, Kali Linux (same Python stack, not executed),
and executing Elasticsearch, Splunk or Sentinel backends. OpenSearch is executed in [E8](#opensearch-execution-e8) as a
benchmark, not yet as a CLI adapter. Benign evidence covers four public Windows hosts (three clients
and one server) and no Linux hosts.

## 1.0.0rc2 validation

E10–E12 follow the [protocol](benchmark-protocol.md) written before their confirmatory runs; E13
and E14 were added afterwards and are not covered by it. Their tables
are generated from the raw result files by `scripts/summarize_results.py` into
[validation results](validation-results.md).

### SigmaHQ history (E10)

Every edit to a rule file in SigmaHQ's history, classified by `diff`, compared with a structural
and a pySigma query baseline, cross-checked by Z3 and certified where the fragment allows. See
[validation results](validation-results.md#sigmahq-history-e10).

### Repository overlap (E11)

Duplicate and subsumed rules across the corpus, each certified where the fragment allows and
compared with SigmaHQ CI's own duplicate test. See
[validation results](validation-results.md#repository-overlap-e11).

### Metamorphic mutations (E12)

Mutations of real rules whose effect on detection follows from Sigma's semantics alone. See
[validation results](validation-results.md#metamorphic-mutations-e12).

### Redundant search identifiers (E13)

Search identifiers that can provably be replaced by `false` (15 of 17) or that never affect the
result either way (2 of 17) without changing any match, confirmed by Z3 and by certificates. See [validation results](validation-results.md#redundant-search-identifiers-e13).

### Certificate coverage (E14)

Which rules a separate checker can certify, and at what cost. See
[validation results](validation-results.md#certificate-coverage-e14).

## After 1.0.0rc3

### Commit messages and detection loss (E19)

Do SigmaHQ commit messages tell a reviewer that an edit removed detections? The 1.0.0rc3
confirmatory history run (`e18-history.jsonl` in the release's evidence archive) holds 9,979 rule
edits. E19 keeps the 8,203 whose two versions declare the same log source and that RuleProof
proved to lose detections, to change nothing or only to broaden, and joins each with its commit
message (SigmaHQ at `ddf1d4f8`, git trailers such as "Co-authored-by" removed). Two published
patterns classify the message: it *names a reduction* (false positives, a filter or exclusion,
tightening, narrowing, noise, removal), it describes the edit only in *cosmetic or metadata* terms
(typos, formatting, refactoring, titles, references, tags, renames), or it is *generic* (for example
GitHub's default "Update file.yml"). Script: `experiments/exp_commit_disclosure.py`; output:
[e19-commit-disclosure.json](evidence/e19-commit-disclosure.json).

| Edits, by RuleProof's verdict | Message names a reduction | Cosmetic or metadata only | Generic |
|---|---|---|---|
| Lost detections, each with a replayed event (3,853) | 1,685 (43.7%) | 316 (8.2%) | 1,852 (48.1%) |
| Equivalent: nothing changed (1,775) | 245 (13.8%) | 231 (13.0%) | 1,299 (73.2%) |
| Broadened only (2,575) | 357 (13.9%) | 231 (9.0%) | 1,987 (77.2%) |

2,168 of the 3,853 edits that provably removed detections (56.3%) have a commit message with no
word for a reduction; classified on the subject line alone, the share is 65.6%. Among the edits
whose subject line calls them cosmetic, "fix: typo in field name" changed which events a malware
rule matches and "CobaltStrike typo" dropped a signature; each has a lost event that the
separately written matcher replays (eight are in the output file with their events).

Limits: the classes are keyword patterns, not a judgement of intent, and a reduction word can
appear for other reasons (13.8% of the messages of edits that changed nothing contain one). Some of
these edits removed detections on purpose and may explain it in words the patterns do not catch.
The unit is a rule edit, so one commit that touches several rules counts once per rule. The finding
is about what a reviewer can see from the message: for more than half of the edits that removed
detections, it gives no sign of it.
