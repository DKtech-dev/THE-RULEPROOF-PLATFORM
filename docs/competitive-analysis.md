# Competitive analysis

Surveyed 2026-11-30 and re-checked 2026-12-01 from primary sources (documentation, release pages and source code read
without being executed). Versions are those current on that date. Where a capability was not
confirmed in source or documentation it is marked unverified.

## Summary

One other tool decides a property of Sigma rules over all events:
[sigma-blindspot](https://github.com/AbrASM1/sigma-blindspot) (Z3 prover added 2026-10-18; last
commit 2026-10-27; not on PyPI). Its main question is whether a rule can fire *under a given
Sysmon configuration*: `BLIND` names the configuration lines responsible, `PARTIAL` lists
top-level OR branches that cannot fire with the lines responsible, `MISSED` compares with
SigmaHQ's regression events, and `RULE_UNSAT` reports a rule that contradicts itself. It confirms
its Z3 example events with a Sysmon emulator and a Sigma evaluator, writes SARIF 2.1.0 (for
`BLIND`, `PARTIAL` and `MISSED`) and fails CI with `--fail-on-blind`
([reference](https://github.com/AbrASM1/sigma-blindspot/blob/main/docs/reference.md)). It returns
unknown for regular expressions, CIDR, numeric comparisons, `cased`, keywords, `exists`,
`fieldref`, timestamp modifiers and `expand`, skips correlation, filter and non-Sysmon rules, and
has no edit comparison, subsumption, exclusion analysis or certificates. (An earlier version of this page, written before that prover
was located, said no tool decided anything over all events; that was wrong.)

No surveyed tool or paper decides the relation between two Sigma rules or two versions of one
rule over all events (equivalence, broadening, narrowing, subsumption), decides per rule whether
an exclusion can be satisfied under an explicit attacker-capability model, proves repairs over the
whole event space, or emits independently checkable certificates for these relations. Tools that
label edit direction or near-duplicates in CI (RuleScope, sigmalint, SIGMASimTest) do so with
counts and similarity scores, and the Exclusion Ratchet study classifies exclusions by attacker
effort from rule text (see [related research](#related-research)). The closest scientific analogue is
outside detection engineering: Zelkova (Backes et al., FMCAD 2018) classifies AWS access
policies as equivalent, more or less permissive, or incomparable with an automata-based string
solver, and Cedar's symbolic compiler
([cedar-policy-symcc](https://github.com/cedar-policy/cedar/tree/main/cedar-policy-symcc) 0.9.1)
checks implication, equivalence and disjointness with counterexamples, its encoding verified in
Lean. RuleProof applies the same
kind of semantic comparison to Sigma rules and their history. A recorded comparison with
sigma-blindspot on the same rules is in [docs/evidence](evidence/e17-sigma-blindspot.json).

Several things RuleProof does are covered well, and often better, by existing tools: syntax and
convention linting (RSigma, pySigma validators, SigmaHQ CI), fast runtime matching on EVTX and
JSON (RSigma, Chainsaw, Hayabusa, Zircolite, pySigma `sigma.matching`, `sigma match`), replay of
regression and benign events in CI (SigmaHQ CI, RSigma `rule backtest`), example-driven
exclusion tuning (RSigma `rule tune`), and real backend execution (Splunk contentctl, Zircolite).
RuleProof complements these rather than replacing them.

## The strongest existing tool: RSigma

[RSigma](https://rsigma.io/) 0.28.0 (2026-11-24, MIT, Rust, maintained by Timescale):

- `rule lint`: 102 checks from Sigma v2.1.0 ([lint rules](https://rsigma.io/reference/lint-rules/)), all
  syntactic or structural. No satisfiability check was found in the parser or IR sources; the IR
  pass `eliminate_dead_detections` removes detections the condition never references.
- `engine eval` / `engine daemon`: runtime evaluation including all correlation types and
  filter rules, on JSON, syslog, CEF, EVTX and OTLP input. Its published corpus benchmark reports
  about 19k–106k events/s on one core for offline evaluation
  ([BENCHMARKS.md](https://github.com/timescale/rsigma/blob/main/BENCHMARKS.md)).
- `rule test` and `rule backtest`: replay of hand-written exemplars and event folders against
  expected match counts.
- `rule tune` ([guide](https://rsigma.io/guide/rule-tuning/)): builds a filter from labelled
  false-positive and true-positive events and checks with the evaluator that every supplied true
  positive still fires. The guarantee is over the supplied events; whether an attacker could
  satisfy the benign pattern is left to human review.
- `ruleset diff` and `pipeline diff`: lockfile field changes and a text diff of the processed AST.
  Neither compares what two rules match.
- `rule hygiene`: "broken-fields" flags rules whose fields never appear in observed telemetry, a
  data-driven rather than logical notion of a rule that cannot fire.
- `engine explain` (why a rule did or did not match one event), `rule draft` (a rule from
  exemplar events, checked to match them) and `rule visibility --fail-on-blind-spots` (rules for
  log sources that are not received). None of them reasons over all events.
- Its duplicate lint checks (`duplicate_tags`, `duplicate_references`, `duplicate_fields`) look
  inside one rule; across rules, only duplicate ids and names are rejected.
- CI through [rsigma-action](https://github.com/timescale/rsigma-action): annotations and a PR
  comment. No SARIF output was found. 0.28.0 is still the latest release on 2026-12-01.

## Capability matrix

Y = yes, P = partial, N = no, U = unverified. Evidence links are in the sections above and below.

| Tool | Lint | Runtime matching | Static satisfiability | Semantic diff | Subsumption / duplicates | Exclusion evasion | Repair | Proof certificates | Backend execution |
|---|---|---|---|---|---|---|---|---|---|
| RSigma 0.28.0 | Y | Y | N | P (lockfile, AST text) | P (duplicate ids and names) | N | P (over supplied events) | N | P (developer tests only) |
| pySigma 2.2.0 | Y | Y (`sigma.matching`, 2.1.0+) | N | N | P (duplicate ids, titles, names, file names) | N | N | N | N |
| sigma-cli 4.1.0 | Y | Y (`match`) | N | N | N | N | N | N | N |
| SigmaHQ CI | Y | Y (regression, goodlog) | N (replays positive samples only) | N | P (dict-equal detections; never for lists of maps) | N | N | N | P (golangexpr + json_matcher) |
| Zircolite 4.9.0 (LGPL-3.0) | P | Y (pySigma → SQLite) | N | N | N | N | N | N | P |
| Chainsaw 2.18.1, Hayabusa 4.5.0 | P (load and convert errors) | Y | N | N | N | N | N | N | N |
| Elastic detection-rules (Elastic License 2.0) | Y | P (KQL evaluator) | N | N | P (rule id and name collisions) | N | N | N | P (remote validation) |
| Splunk contentctl 5.6.3 | Y | Y (real Splunk) | N | N | N | N | N | N | Y |
| SIGMASimTest | N | N | N | P (containment label from overlap thresholds) | P (heuristic) | N (similarity penalty, no attacker model) | N | N | N |
| SigmaFilterCheck | N | N | N | N | N | P (leading-wildcard heuristic) | N | N | N |
| sigma-blindspot (Oct 2026) | N | P (Sysmon emulator) | Y (`RULE_UNSAT`, `PARTIAL`; Sysmon categories, no regex, CIDR or numbers) | N | N | N | N | N | N |
| RuleScope 1.0.0 | P | N | N | P (broader or tighter from wildcard and field counts) | P (near-duplicate score) | N | N | N | N |
| sigmalint 0.1.7 | Y | N | N | N | P (token Jaccard against SigmaHQ) | N | N | N | N |
| **RuleProof** | P (YAML ambiguity, structure) | P (replays its own witnesses) | Y | Y | Y (pairwise) | Y (catalogue and bound) | Y, experimental (proven, evidence-scored) | Y (supported fragments) | Y, experimental (SQLite CLI; OpenSearch benchmark) |

Sources: [pySigma validators](https://github.com/SigmaHQ/pySigma/tree/main/sigma/validators/core),
[pySigma 2.1.0](https://github.com/SigmaHQ/pySigma/releases/tag/v2.1.0),
[sigma-cli](https://github.com/SigmaHQ/sigma-cli),
[SigmaHQ test_rules.py](https://github.com/SigmaHQ/sigma/blob/master/tests/test_rules.py),
[regression runner](https://github.com/SigmaHQ/sigma/blob/master/tests/regression_tests_runner.py),
[Zircolite](https://github.com/wagga40/Zircolite), [Chainsaw](https://github.com/WithSecureLabs/chainsaw),
[Hayabusa](https://github.com/Yamato-Security/hayabusa),
[Elastic detection-rules](https://github.com/elastic/detection-rules),
[contentctl testing](https://github.com/splunk/contentctl/blob/main/docs/ContentTestingGuide.md),
[SIGMASimTest](https://github.com/dfirtnt/SIGMASimTest), [SigmaFilterCheck](https://github.com/Karneades/SigmaFilterCheck),
[sigma-blindspot](https://github.com/AbrASM1/sigma-blindspot). Other heuristic tools found on
2026-12-01, not compared: sigharvest (canonical-form duplicate hashing), detection-gate
(telemetry-based "cannot fire"), crossfire (regex overlap by sampling) and Ordeal (mutation of
attacker-controlled command fields, a detection-side evasion test). An unrelated Sigma
unit-test harness on GitHub is also named `ruleproof`.

## The strongest combination of existing tools

1. `sigma check` with pySigma-validators-sigmahq, or `rsigma rule lint` and `rule fmt --check`.
2. Exemplars and regression events: `rsigma rule test`, or SigmaHQ's regression runner.
3. Benign regression: `rsigma rule backtest` over goodware event folders.
4. Exclusion tuning: `rsigma rule tune` with labelled events.
5. Backend execution: Zircolite or contentctl.
6. PR review: rsigma-action plus a text diff.

Every step in this pipeline is either syntactic or evaluates finitely many events someone
already has. It cannot say that a rule can never fire, that an edit is a pure refactor, that an
edit drops some event class nobody recorded, or that an exclusion is satisfiable by an attacker
who controls a file name. RuleProof answers those questions with a witness event or a proof, and
for supported fragments with a certificate a separate checker validates. The experiments in
[benchmarks](benchmarks.md) compare against the parts of this pipeline that address the same
question with the same information.

## Related research

- Uetz, Herzog, Hackländer, Schwarz, Henze. *You Cannot Escape Me: Detecting Evasions of SIEM Rules
  in Enterprise Networks.* USENIX Security 2024
  ([paper](https://www.usenix.org/conference/usenixsecurity24/presentation/uetz)). A manual
  analysis of 292 Sigma process-creation rules found 129 evadable, and the authors' ML detector
  (AMIDES) caught about 70% of evasions at runtime. RuleProof's exclusion analysis is static and
  addresses a different part of the problem: attacker-satisfiable filter clauses.
- Dhananjeyan and U. *The Exclusion Ratchet: False-Positive Suppression Accumulates and Persists in
  Detection Rule Repositories.* arXiv:2608.31062, 2026, not peer reviewed
  ([abs](https://arxiv.org/abs/2608.31062)). Over 8,234 SigmaHQ revisions, exclusions are added
  5.4 times as often as withdrawn, and the authors estimate that 31% of narrowing is invisible to
  structural comparison. They also classify 5,336 path-valued exclusion literals by what an
  adversary must do to occupy them, and find 64.1% satisfiable by an unprivileged process choosing
  a filename: an attacker-model analysis of exclusions, done by classifying rule text across the
  corpus rather than by deciding each rule. Code, data and a blinded validation sample are public
  ([Zenodo](https://doi.org/10.5281/zenodo.22107282)). Their method counts predicates with fixed
  rules; it does not use a solver. Experiments E10 and E15 measure the same phenomenon with solver
  verdicts backed by replayed events and certificates.
- Long and Evans. *Evolution of Log-Based Detection Rules in Public Repositories.* arXiv:2605.05383,
  2026 (v5, 2026-09-28). Structural (tree-alignment) diffs of 6,859 Sigma and Splunk rule
  histories; the direction of a change is inferred by an LLM with human validation. Read from the
  abstract only; details unverified.
- Prelipcean and Dima. *Bridging Threat Models and Detections: Formal Verification via CADP.*
  FROM 2025, EPTCS 427. Verifies a generic detection language against attack trees; not Sigma.
- Shukla et al. *RuleGenie: SIEM Detection Rule Set Optimization.* arXiv:2505.06701, 2025.
  Redundancy via embeddings and an LLM; not sound.
- Methodological prior art from access-control and firewall analysis, which RuleProof's
  change-impact and anomaly analyses follow: Al-Shaer and Hamed, *Firewall Policy Advisor*,
  IFIP/IEEE IM 2003; Nelson et al., *The Margrave Tool for Firewall Analysis*, USENIX LISA 2010
  (scenario finding, the analogue of witness events); Backes et al., *Semantic-based Automated
  Reasoning for AWS Access Policies using SMT* (Zelkova), FMCAD 2018; Bouchet et al., *Block Public
  Access*, ESEC/FSE 2020.

RuleProof's satisfiability, automata and certificate techniques are established methods. Its
contribution is their engineering for Sigma's semantics, with replay-checked witnesses, a
separate certificate checker, an attacker-capability model for exclusions, and evidence-scored
repair.
