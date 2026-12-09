# Architecture

RuleProof is about 7,000 lines of pure Python. The only runtime dependency is PyYAML. pySigma,
the SQLite backend and Z3 are optional: they are used for backend cross-checks and tests.

![Architecture](../assets/architecture.svg)

## The idea in one paragraph

A Sigma rule compiles into a Boolean formula over field predicates. The decision engine either
finds an event that satisfies the formula or proves that no such event exists. Neither answer is
taken on trust. Every event the engine produces is replayed through a separately written
matcher, and every refutation can be exported as a proof that a separately written checker
verifies. A construct that no component models becomes `UNKNOWN`, together with its reason.

## Modules

| Module | Lines | Role |
|---|---|---|
| `sigma.py` | 910 | Safe YAML loading, collections, the reference semantics of modifiers, the condition language, compilation to formulas |
| `solver.py` | 520 | Boolean search with per-field theories: presence, text languages, exact decimal intervals, value sets |
| `product.py` | 310 | Lazy determinisation and best-first emptiness search over the product of regular languages |
| `regex.py` / `charset.py` | 430 / 160 | Regex parser for the supported fragment, Thompson automata, interval character sets, Unicode folding |
| `matcher.py` | 530 | Independent evaluation of a rule on one concrete event. It shares no code with the engine |
| `certificate.py` | 720 | Proof generation and the independent checker (literal partitions, item trees, wildcard automata) |
| `analyses.py` | 620 | `check` (dead and redundant identifiers), `diff`, `exclusions`, `harden` |
| `overlap.py` | 140 | Repository-wide duplicate and subsumption analysis with witness-replay filtering |
| `repair.py` | 480 | Repair candidates, whole-rule proofs, catalogue exposure, benign splits and the decision policy |
| `profiles.py` + `profiles/*.yml` | 180 | Threat profiles: catalogue for witnesses, capability bound for refutation |
| `review.py` | 200 | Git-based review in isolated worker processes |
| `workers.py` | 150 | Isolated per-file worker pool: memory caps, hard deadlines, crash containment |
| `report.py` | 220 | Versioned assurance report and its offline HTML view |
| `xcheck.py` / `pipeline.py` | 160 / 80 | pySigma conversion executed in SQLite, field-mapping pipelines |
| `cli.py` | 970 | Command line, text, JSON and SARIF output, policy files |

## Where trust lives

| Component | Decides | Checked by |
|---|---|---|
| Decision engine (`solver`, `product`, `regex`) | `SAT` with a candidate event, or `UNSAT` | `SAT`: the independent matcher replays the event. `UNSAT`: optionally an exported certificate |
| Independent matcher | Whether one concrete event matches | Differential tests against Z3, pySigma's SQLite backend and SigmaHQ's recorded regression events |
| Certificate checker | Whether a proof tree closes | Adversarial tests: forged proofs for false claims must all be rejected |
| Threat profile | Which events an attacker level can cause | Human review. Each bound states its assumptions in the profile file |

The engine is fast because it is clever: unions, tries, universal-state merging, batched theory
checks. The matcher and the checker are deliberately plain. When they disagree with the engine,
the engine loses: the answer becomes `UNKNOWN`.

## Design rules

1. **No silent approximation.** Anything outside the modelled fragment becomes an opaque
   predicate with a reason, and a proof is never derived through it.
2. **Two implementations of meaning.** Engine-side and matcher-side semantics are written
   independently, and differential tests keep them honest.
3. **Budgets only weaken answers.** Node, state, time and memory limits can turn an answer into
   `UNKNOWN`. They never turn it into `SAT` or `UNSAT`.
4. **Assumptions are data.** Attacker capability lives in reviewable YAML, not in code.
5. **Untrusted inputs are bounded.** Rule files, events, certificates and policies each have size
   and nesting limits. Text output is escaped for the terminal.

More detail: [algorithms](algorithms.md), [semantics](semantics.md), [threat model](threat-model.md).
