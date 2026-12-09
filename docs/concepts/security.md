# Security analysis of RuleProof

| Risk | Current control |
|---|---|
| Ambiguous or oversized rule YAML | Safe construction, duplicate-key and alias rejection, strict UTF-8, bounded file reads |
| Excessive N-of expansion or regex compilation | Combination, repetition and NFA size limits |
| Expensive search | Node and product-state budgets, cooperative deadlines, CLI wall-clock guard on POSIX |
| Unsafe positive verdict | Independent rule replay plus branch and profile replay where applicable |
| Incomplete verification reported as clean | Explicit unknown results, CLI exit 3 and SARIF RP004 |
| Unsafe repair artifact | Exact proofs for exclusion containment and detection preservation, replayed gain, checked YAML round trip and exclusive output creation |
| Stale or unjustified profile assumptions | Explicit scope and schema checks, conditional verdicts, undetermined integrity locks without an event model |
| Backend drift | Independently evaluated SQLite samples with disagreements and incomplete coverage reported |

The Python regex matcher can backtrack on concrete events. The CLI guard interrupts work on
the POSIX main thread. Standalone or service use needs worker isolation and hard memory limits.
Worker isolation (`--jobs`, `--memory-mib`) provides these limits on Linux; see the [CI guide](../guides/ci.md).
