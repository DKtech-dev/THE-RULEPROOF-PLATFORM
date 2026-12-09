# Semantic support matrix

What each Sigma construct supports, by layer. "Replay" is the independent matcher used to
confirm every witness. "SAT" means the solver can construct a witness event; "UNSAT" means it
can refute exactly; "Certificate" means a proof the separate checker
(`ruleproof verify`) can validate. Anything marked unsupported yields `UNKNOWN` /
`UNDETERMINED` (exit code 3, SARIF `RP004`), never a verdict.

Profiles: **S** = `scalar-v1`, **I** = `indexed-values-v1`. Backend columns record which
constructs have been executed in a real backend and compared with the reference semantics
(E6 SQLite and E8 OpenSearch on the pinned corpus, 3,047 rules, 20,407 boundary events), with
the number of executed rules using the construct. Execution does not imply agreement:
disagreements and their causes are documented in [benchmarks](../benchmarks.md#backend-execution-e6).

| Construct | Parse | Replay | SAT | UNSAT | Certificate | Profiles | Executed in backend |
|---|---|---|---|---|---|---|---|
| Field equality (case-insensitive default) | Yes | Yes | Yes | Yes | v1, v2 | S, I | SQLite, OpenSearch |
| `*`, `?` wildcards, `\*` `\?` `\\` escapes | Yes | Yes | Yes | Yes | v2 | S, I | SQLite, OpenSearch |
| `contains`, `startswith`, `endswith` | Yes | Yes | Yes | Yes | v2 | S, I | SQLite, OpenSearch |
| `all` | Yes | Yes | Yes | Yes | v1, v2 (S only) | S, I | SQLite, OpenSearch |
| `cased` | Yes | Yes | Yes | Yes | v1, v2 | S, I | Not executed (no corpus rule uses it) |
| `null` value | Yes | Yes | Yes | Yes | v1, v2 | S, I (different presence rules) | SQLite, OpenSearch (80 rules; SQLite explicit-null discrepancy) |
| `exists` | Yes | Yes | Yes | Yes | v1, v2 | S, I | Not executed (no corpus rule uses it) |
| Integer and Boolean values | Yes | Yes | Yes | Yes | v2 | S, I | SQLite, OpenSearch (394 rules with integers, 3 with Booleans) |
| `windash` | Yes | Yes | Yes | Yes | v2 | S, I | SQLite, OpenSearch (82 rules) |
| `base64offset` | Yes (literal input) | Yes | Yes | Yes | v2 | S, I | SQLite, OpenSearch (7 rules) |
| `wide` / `utf16*`, `base64` | Yes (literal input) | Yes | Yes | Yes | v2 | S, I | Not executed |
| `re` with `i`, `s` (admitted fragment) | Yes | Yes | Yes | Yes | No | S, I | SQLite, OpenSearch (86 rules; Lucene anchoring differs) |
| `re` with `m`, backreferences, lookarounds, word boundaries | Unsupported | — | — | — | — | — | — |
| `cidr` IPv4 | Yes | Yes | Yes | Yes | v2 (S only) | S, I | SQLite, OpenSearch (1 rule; keyword fields differ) |
| `cidr` IPv6 | Unsupported | — | — | — | — | — | — |
| `lt`, `lte`, `gt`, `gte` (exact decimals, unquoted bounds) | Yes | Yes | Yes | Yes | v2 (S only) | S, I | Not executed (no compared corpus rule) |
| Keywords (field-less values) | Yes | Yes | Yes | Yes | No | S, I | Not executed (skipped by both harnesses) |
| `and`, `or`, `not`, parentheses, condition lists | Yes | Yes | Yes | Yes | v1, v2 | S, I | SQLite, OpenSearch |
| `1 of`, `any of`, `all of`, `them`, `*` patterns | Yes | Yes | Yes | Yes | v1, v2 | S, I | SQLite, OpenSearch |
| Modifiers not spelled in lower case (`Contains`, ` cased`) | Unsupported (pySigma rejects them) | — | — | — | — | — | — |
| `N of` with N > 1, upper-case keywords (`AND`) | Unsupported (outside the specification; pySigma rejects them) | — | — | — | — | — | — |
| Collections (`action: global`, `reset`, `repeat`) | Yes, merged as pySigma does | Yes | Yes | Yes | No (certificates need one document) | S, I | SQLite (four collection fixtures in tests) |
| Correlation rules, external filters, `timeframe`, pipes | Unsupported | — | — | — | — | — | — |
| `fieldref`, `expand`, `neq`, timestamp parts | Unsupported | — | — | — | — | — | — |
| Plain YAML scalars read differently by YAML 1.1 (`010`, `yes`, `1e3`) | Unsupported (kept as an explicit ambiguity) | — | — | — | — | — | — |
| Nested event objects, arrays of objects | Unsupported | — | — | — | — | — | — |
| Processing pipelines | Field-name mapping in `xcheck` only | — | — | — | — | S | SQLite |

## Analyses by layer

| Analysis | Decides | Evidence for a positive finding | Evidence for a negative finding | Certificate claim |
|---|---|---|---|---|
| `check` | Rule and search identifier satisfiability | Replayed witness event | Solver refutation | `unsat` |
| `diff` / `review` | EQUIVALENT, BROADENED, NARROWED, CHANGED | Replayed lost or new event | Solver refutation | `equivalent`, `subsumes` |
| `overlap` | Duplicate and subsumed rules | Solver refutation of A ∧ ¬B | Replayed event in A and not in B | `subsumes` |
| `exclusions` | Exclusion evasion under a threat profile | Replayed catalogue event (S only) | Refutation under the capability bound (S only) | None |
| `repair` | Proven candidates and their benign cost | Proofs P1–P3 plus measured alerts | Proof failure or abstention | `subsumes` (preservation, on `--accept`) |

Threat catalogues and capability bounds apply to `scalar-v1` only. Diff, subsumption and
overlap compare rules with equal logsource declarations.
