# RuleProof: witnessed and certified assurance for Sigma detection content

*Technical report, release candidate 1.0.0rc2, 2026-11-30. Figures come from
[benchmarks](benchmarks.md) and the generated [validation results](validation-results.md); commands
are in [reproducing the results](reproduce.md).*

## Abstract

Detection rules are code that decides which attacker activity a security team ever sees, yet
they are reviewed with linters that check how a rule is written and replay tests that check the
events someone happened to record. Neither can say that a rule can never fire, that an edit
silently drops a class of events nobody recorded, that two differently written rules are the
same rule, or that an exclusion can be satisfied by a standard user who controls a file name.
RuleProof answers these questions for Sigma rules over every event a rule can match under an
explicit event model. It compiles a rule into a Boolean formula over field predicates and
decides satisfiability with a purpose-built solver for Sigma's string, wildcard, regular,
numeric and presence predicates. Every satisfiable answer carries a witness event that a
separately written matcher replays; every refutation for the supported fragment can be exported
as a certificate that a separately written checker verifies, bound to the exact rule bytes;
everything else is reported as undetermined with a reason. On the pinned SigmaHQ corpus
(3,164 rules) RuleProof analyses satisfiability, redundant selections and exclusions in 38 seconds on a laptop (E1);
a separate redundancy run with its own budget (E13) found 13 rules with a selection or filter that can be removed without changing any match (in one,
a location restriction is void), a rule whose branch pySigma deploys as an exact match that a real
binary path does not satisfy, and 117 proven subsumptions between rules, and gave a semantic
verdict to 78% of the 10,457 detection edits in SigmaHQ's history (1.0.0rc3, confirmatory: 80.6% of
10,415, with no contradiction against Z3, a separately written oracle or a second certificate
checker; see [confirmatory results](validation-confirmatory.md)). Adversarial reviews (four reviews
in five passes) found four critical defects (rule collections and three integration defects in the
new analyses), all fixed. The core techniques are established; the
contribution is their engineering for Sigma's semantics, an evidence discipline in which no
answer is trusted without replay or proof, an attacker-capability model for exclusions, and
evidence-scored repair.

## 1. The problem

A Sigma rule (a YAML document with field predicates and a Boolean condition) is converted by
pySigma into a SIEM query. Mistakes in rules are common and silent:

- *Dead logic.* Contradictory values (`Image|endswith: \cmd.exe` and `Image|endswith:
  \powershell.exe` in one conjunction), a filter that swallows its selection, or a glob in the
  condition that captures more selections than intended. The rule converts and deploys; it
  just never fires, or fires more broadly than its author meant.
- *Silent regressions.* A typical edit adds values to an exclusion list. Structurally it is
  small; semantically it can drop a whole family of events. A recent study of 8,234 SigmaHQ
  revisions estimated that 31% of narrowing is invisible to structural comparison
  ([Dhananjeyan and U, 2026](https://arxiv.org/abs/2608.31062)).
- *Evadable exclusions.* An exclusion on `ParentImage|endswith: \explorer.exe` suppresses
  benign activity and also every event an attacker launches from a process with that name.
  Uetz et al. found 129 of 292 process-creation rules evadable by manual analysis
  ([USENIX Security 2024](https://www.usenix.org/conference/usenixsecurity24/presentation/uetz)).
- *Unsafe repairs.* A false-positive fix that narrows an exclusion to values one host produced
  looks safe on that host and pages analysts on the next one.

Most existing tools address syntax and conventions (pySigma validators, RSigma's 102 lint
checks, SigmaHQ CI) or runtime matching on finite event sets (RSigma, pySigma `sigma.matching`,
Chainsaw, Hayabusa, Zircolite). One tool reasons over all events: sigma-blindspot (Z3, October
2026) proves rules and branches unsatisfiable. It does not compare rule versions, produce
certificates or model exclusion evasion. Closest in technique outside the Sigma domain is
Zelkova (AWS, FMCAD 2018), which decides relations between access policies with SMT; closest
in domain is the Exclusion Ratchet (Dhananjeyan and U, 2026), which classifies SigmaHQ edits
with structural and count-based criteria; RuleProof's E15 measures how often such proxies
mislabel the direction of an edit. Virkud et al. detect duplicate detection rules
([competitive analysis](competitive-analysis.md)).

## 2. Semantic and threat models

**Events.** The default profile `scalar-v1` models an event as a finite flat map; a field is
absent, null, or holds one text value (numbers and Booleans are projected to text, decimals are
exact). The profile `indexed-values-v1` lets a field hold a set of values, with existential
matching per element. A rule's meaning follows the Sigma specification, with every point where
backends differ fixed explicitly: escaping, single-code-point case folding, regex dialect,
`windash` expansion, base64 offsets, numeric comparison, null versus missing
([semantics](concepts/semantics.md), [support matrix](concepts/support-matrix.md)). YAML values
that PyYAML's YAML 1.1 loader (used by pySigma) reads differently from YAML 1.2 are reported as
ambiguous instead of silently reinterpreted. Sigma rule collections are merged exactly as
pySigma does.

**Threat profiles.** For exclusions, an attacker level (FREE, UNPRIV, PRIV, FORGE) is described
twice: a *catalogue* of realistic values (known abusable binaries, user-writable folders) used
only to construct example evasions, and a *capability bound* that over-approximates every event
the level controls, used only to refute. A level is reported safe only if the bound refutes it.
Profiles are reviewable YAML with their assumptions stated ([threat model](concepts/threat-model.md)).

**Evidence classes.** Every result is one of: PROVEN (solver refutation), CERTIFIED (PROVEN, plus
a certificate accepted by the separate checker), WITNESSED (an event replayed by the
independent matcher), POSSIBLE (reachable within the capability bound, no catalogue example), or
UNDETERMINED (budget exhausted or outside the model). Budgets can only weaken an answer to
UNDETERMINED; they never produce a verdict.

## 3. Related work

*Sigma tooling* is surveyed in the [competitive analysis](competitive-analysis.md). The closest
tool, RSigma, offers linting, fast evaluation, exemplar and backtest testing, and example-driven
exclusion tuning whose guarantee covers the supplied events. *Detection-rule research* includes
manual evasion analysis and ML-based evasion detection (Uetz et al. 2024), structural histories
of rule repositories (Dhananjeyan and U 2026; Long and Evans 2026, abstract only), and heuristic redundancy
detection (RuleGenie 2025, SIGMASimTest). *Methodologically*, RuleProof follows policy analysis
for firewalls and access control: anomaly and redundancy discovery (Al-Shaer and Hamed, IM
2003), scenario finding with witnesses (Margrave, LISA 2010), and SMT-based policy reasoning at
scale (Zelkova, FMCAD 2018; Block Public Access, ESEC/FSE 2020). Its decision procedures use
textbook constructions: DPLL-style Boolean search, Thompson automata, lazy subset construction,
and exact rational interval reasoning.

## 4. What is new here

1. **A decision procedure for Sigma's predicate language**, designed to be sound and differentially
   tested against Z3 and brute force, that covers wildcards,
   modifiers (`contains`, `startswith`, `endswith`, `all`, `cased`, `windash`, encodings), an
   admitted regex fragment, IPv4 CIDR, exact decimal comparisons, presence and null, keywords
   across arbitrary fields, and both event profiles. Engineering for the real corpus (union
   literals, prefix tries, universal-state merging, batched theory checks) brings the whole
   SigmaHQ corpus to under 40 seconds.
2. **An evidence discipline.** No SAT answer is published without replay through an
   independently written matcher; refutations in the certificate fragment can be checked by a
   separate verifier with its own automata; disagreement downgrades the answer.
3. **Semantic change and overlap analysis** for detection content: EQUIVALENT, BROADENED,
   NARROWED and CHANGED with an example event per direction; repository-wide duplicate and
   subsumption detection made practical by witness-replay filtering (99.96% of pairs refuted
   without the solver); redundant search identifiers decided by two equivalence queries each.
4. **Exclusion evasion against a two-sided attacker model** that separates example construction
   (catalogue) from refutation (bound).
5. **Evidence-scored repair**: candidates proven to preserve every detection and to stay inside
   the original exclusion, scored by catalogue exposure and by benign impact on time-ordered
   splits with a one-sided upper confidence bound, with abstention and analyst review instead of
   automatic acceptance.

## 5. Architecture and algorithms

The compiler turns a rule into a formula over atoms (field predicates, keyword quantifiers,
opaque unsupported predicates). The solver normalises negations and splits disjunctions; each
conjunction decides its fields independently: presence and null directly, text by intersecting
the positive regular languages with the complements of the negative ones, numbers by exact
intervals, keywords by assigning fresh field names. Text emptiness is decided over the product
of lazily determinised automata with interval alphabets. A subset of NFA states that accepts
every suffix is interned as one universal state, which removes the exponential tracking of
which `contains` patterns have already matched. Details: [algorithms](concepts/algorithms.md),
[architecture](concepts/architecture.md).

**Overlap.** Each rule gets one witness from the solver, replayed by the matcher. For an
ordered pair (A, B) in one logsource scope, if A's witness does not match B, A ⊄ B is
established by that event; otherwise the solver decides A ∧ ¬B, and a SAT answer is replayed.

**Redundant identifiers.** Identifier X is redundant when the rule R is equivalent to R[X:=true]
or to R[X:=false]. Each equivalence is two refutations. When both hold, X never affects the
result; when one holds, X can be replaced by that constant (removed) without changing any match.

## 6. Certificates

A certificate is a JSON proof tree for `unsat`, `subsumes` or `equivalent`, bound to the SHA-256
digests of the complete rule files, the semantic profile and the Unicode database version.
Schema v1 splits fields into derived finite partitions; schema v2 splits atoms (one map item)
into true and false and closes branches either by three-valued evaluation of the claim or by an
`empty` leaf: the assigned atoms on one field are unrealizable. The checker re-derives every
`empty` leaf with its own position-set wildcard automata over the pattern characters plus one
fresh character, which is exact because a character outside every pattern can only match `?`
or `*`. Two monotone facts keep the search small and exact: a pattern that has reached its
all-star suffix accepts every extension, and an empty position set never accepts again.

The checker's trusted base is the YAML reader, the independent matcher's condition parser,
modifier expansion, escaping and case folding (which define the reference semantics), and
three-valued evaluation. It shares no code with the solver's regex parser, automata
construction or product search ([certificates](guides/certificates.md)). The adversarial
harness compares every emitted claim with brute-force enumeration and attempts forged proofs
for every false claim.

## 7. Validation methodology

Correctness evidence is layered, and each layer is reported separately:

| Layer | Method | Independence |
|---|---|---|
| Solver vs semantics | Z3 string theory on compiled formulas; exhaustive enumeration on small domains | Z3 shares the compiled formula, not the solver |
| Matcher vs deployment | SigmaHQ regression recordings, pySigma `sigma.matching`, SQLite and OpenSearch execution | Different implementations of the same specification |
| Certificates | Forged-proof rejection; brute-force truth of every emitted claim | Separate checker and automata |
| End-to-end | Four adversarial reviews (five passes) with their own oracles | Automated, not external human review |
| Real content | SigmaHQ corpus, its full history, public attack recordings, four public benign hosts | Real data |

E10–E12 followed a [protocol](benchmark-protocol.md) written before their confirmatory runs, with
development and confirmatory evidence separated; E13 and E14 were added afterwards.

## 8. Results

All runs: Intel Core i5-12450H, 16 GB RAM, Fedora, CPython 3.13, SigmaHQ at `ddf1d4f8`.

### 8.1 Correctness

- Adversarial solver audit: 13,200 random rules and 3,300 rule pairs against a brute-force
  oracle, with no false UNSAT, false EQUIVALENT or invalid witness; one critical defect outside
  the solver (collections) found and fixed ([audit](history/audit-1.0.0rc2.md)).
- Metamorphic mutations of real rules (E12): 13,996 mutations of 3,163 rules, **0 verdicts
  outside the direction implied by Sigma's semantics**, 201 undetermined (1.4%).
- SigmaHQ regression recordings (E2): agreement on 442 of 447 counted cases, 5 undecided, 0
  definitive disagreements.
- Differential harnesses: no counterexample, no accepted forged certificate.

### 8.2 Real rule content

- Redundant search identifiers (E13): 17 identifiers in 13 rules; Z3 confirms 15 in both
  directions (one has an undecided direction, one uses atoms Z3 cannot encode), and the separate
  checker verified an equivalence certificate for 14; the other 3 exceed the checker's work
  budget. In one rule a location restriction is void; another rule (a malformed identifier name)
  is deployed by pySigma as an exact match that a real binary path does not satisfy. `sigma check`
  with the SigmaHQ validators reports no issue for either ([draft report](reports/sigmahq-rule-logic-findings.md)).
- Overlap (E11): 1.56 million ordered pairs in 207 scopes, 117 proven subsumptions (33 redundant,
  84 refinements, 0 duplicates), none detectable by SigmaHQ CI's duplicate test.
- History (E10): 10,457 detection edits; 8,149 (77.9%) decided, below the protocol's 80% target,
  mostly because 1,511 edits changed the logsource; every SAT direction replayed; Z3 decided 7,210
  UNSAT directions with no contradiction; 5,759 of 6,536 decided verdicts certified, none rejected
  ([validation results](validation-results.md#sigmahq-history-e10)).
- A defect in pySigma's own matcher (escaped wildcards compared in escaped form), present in
  pySigma 2.2.0 ([draft report](reports/pysigma-matcher-escaped-literals.md)).
- 1.0.0rc3 confirmatory runs at a frozen commit, under a protocol written before them
  ([confirmatory results](validation-confirmatory.md)): history 10,415 detection edits, 8,392
  (80.6%) decided (78.6% when definition-only logsource edits are scored as in rc2); 0
  contradictions with Z3 (7,254 UNSAT directions), with a separately written oracle (9,323 UNSAT
  directions refuted by both, witnesses replayed across both matchers) and with a second certificate
  checker (981 of 1,000 sampled certificates accepted, the rest outside its reach; all 1,233 forged
  false claims rejected by both checkers); RSigma fires on every corpus witness; overlap 120
  subsumptions (all 117 of rc2 kept; 3 new from the `definition` fix); 0 incorrect answers and full
  abstention on unsupported constructs on the 794-item RSAC holdout.

### 8.3 Attack preservation and benign impact

On EVTX-ATTACK-SAMPLES and OTRF Security-Datasets, 427 proven repair checks missed none of the
4,029 attack events their rules had caught. This shows preservation of existing detections, not
detection of new attacks. On four public Windows hosts, reviewed repair recommendations added far
fewer held-out benign alerts than automatic narrowing (for example Win10: 0 versus 127), but one
host shows that a finite validation window does not bound future alerts (Win11: 36 later alerts
from recommendations silent during validation) ([E4](benchmarks.md#repair), [E5, E7](benchmarks.md#detection-on-public-attack-recordings-e7)).

### 8.4 Backends

pySigma queries executed in SQLite and OpenSearch 2.17 on about 20,400 boundary events: every
disagreement with the reference matcher was traced to a deployment dependency (value typing,
case normalisation of keyword fields, Lucene's whole-term regex, CIDR on keyword fields, Unicode
case folding, SQLite's numeric affinity)
([E6, E8](benchmarks.md#backend-execution-e6)).

### 8.5 Performance

Whole-corpus satisfiability, redundancy and exclusion analysis (E1) takes 37.6 seconds on five workers with
a 216 MiB peak per worker (the redundancy findings quoted in this report come from the separate E13 run); overlap takes about 75 seconds; CLI start-up is about 0.1 seconds and a
single-rule check about 0.25 seconds; a certificate verifies in milliseconds at the median
([benchmarks](benchmarks.md)).

## 9. Limitations

- Results describe the reference semantics, not a particular SIEM. Field mapping, routing,
  backend collation and typing need separate validation (`xcheck` covers SQLite).
- Unsupported: correlation rules, `fieldref`, `expand`, `neq`, IPv6 CIDR, regex outside the
  admitted fragment, nested objects. These are undetermined, never verdicts.
- Certificates cover literals, presence, Boolean structure, wildcards, `windash`, encodings,
  and under `scalar-v1` numeric comparisons and IPv4 `cidr`; regex, keyword and threat-bound
  refutations are solver results only.
- Exclusion findings are relative to a threat profile; the default bounds refute path-based
  exclusions only at PRIV and above.
- Benign impact describes the hosts measured; it does not predict another estate.
- The adversarial reviews were automated; no external human review has taken place.

## 10. Reproducibility and responsible use

All inputs are public and pinned ([data provenance](data-provenance.md)); every experiment has a
script and command ([reproduce](reproduce.md)); release artifacts are built twice and compared
byte for byte. Witness events are synthetic and describe reachability under the model, not
attack procedures. Findings in other projects are written up as maintainer reports
([docs/reports](reports/)); none discloses an evasion technique, and they had not yet been submitted
upstream when this release was prepared.

## 11. Future work

Certificates for regular expressions (automata closure proofs) and CIDR; an OpenSearch adapter
in `xcheck`; overlap across logsource declarations through field mapping; checking new rules for
overlap inside `review`; IPv6; estate-calibrated capability bounds.
