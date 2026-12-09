# Differential and adversarial harnesses

These scripts check RuleProof against independent oracles. They use synthetic values only, and
the pinned SigmaHQ checkout for the corpus comparisons. Results are recorded in
[benchmarks](../../docs/benchmarks.md#differential-and-adversarial-harnesses).

| Script | What it checks |
|---|---|
| `fuzz.py SEED N [indexed-values-v1]` | Random rules with modifiers, value lists, keywords and conditions. Every `UNSAT`, one-sided diff and inert-exclusion claim is checked against every event of a finite domain through the matcher |
| `rxfuzz.py SEED N` | Random regexes and wildcard atoms. Automaton membership against Python `re`, plus every product `SAT` witness and `UNSAT` claim by enumeration |
| `certfuzz.py SEED N [--wild]` | Every emitted certificate denotes a true claim. Thirty forged proofs per false claim must all be rejected |
| `parserfuzz.py SEED N` | Mutated and deeply nested rules, conditions, certificates and events raise only documented errors, each within 5 s |
| `compare_e1.py A B` / `summarize_e1.py OUT` | Per-rule, per-branch and per-level comparison of two corpus runs, and run summaries |

A clean run ends with `0` (or `bad: 0`, `failures 0`). Enumeration finds counterexamples inside
its domain. It cannot prove that none exist.
