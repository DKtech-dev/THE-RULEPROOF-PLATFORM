# Rule-set assurance: overlap and the assurance report

Two commands work on a whole rule set rather than on one rule or one change.

## `ruleproof overlap`: duplicate and redundant rules

```bash
ruleproof overlap rules/ [--certify] [--json | --sarif]
```

Rule A is *subsumed* by rule B when every event A matches is also matched by B, in the same
logsource scope. Two rules that subsume each other are *semantic duplicates*, however
differently they are written. A finding is reported as:

| Kind | Meaning | Fails the run |
|---|---|---|
| `DUPLICATE` | The two rules match exactly the same events | Yes |
| `REDUNDANT` | B always alerts at an equal or higher level, so A never adds an alert | Yes |
| `REFINEMENT` | B is broader and lower level: the usual pattern of a specific rule escalating severity | No |
| `SUBSUMED` | Subsumption holds, but a level is missing | No |

Output on the bundled examples:

```text
[scalar-v1] 4 rules in 1 logsource scopes; 12 ordered pairs, 8 refuted by a replayed witness, 4 decided by the solver, 0 undetermined
examples/overlap/broad_cmd.yml: DUPLICATE by examples/overlap/rewritten_broad.yml (medium within high): the two rules match exactly the same events
examples/overlap/specific_cmd.yml: REDUNDANT by examples/overlap/broad_cmd.yml (medium within medium): every event the rule matches is also matched by the other rule
examples/overlap/specific_cmd.yml: REDUNDANT by examples/overlap/rewritten_broad.yml (medium within high): every event the rule matches is also matched by the other rule
```

`broad_cmd.yml` uses two selections and value lists. `rewritten_broad.yml` uses one selection
per parent and a list of maps. A comparison of the raw `detection` mappings, as in SigmaHQ's CI
duplicate test, sees two different rules.

**How it decides.** Each rule gets one witness event from the solver, replayed by the
independent matcher. If A's witness does not match B, then A ⊄ B is established by that event
alone. Only surviving pairs reach the solver (A ∧ ¬B), and a SAT answer is replayed before a
pair is cleared. On the pinned SigmaHQ corpus this filter refutes 99.96% of 1.56 million
ordered pairs, and the whole analysis takes about 75 seconds (see
[benchmarks](../benchmarks.md#repository-overlap-e11)).

**Certificates.** `--certify` exports a `subsumes` certificate for each finding and checks it
with the separate verifier. A finding whose rule uses constructs outside the certificate
fragment (regex, CIDR, numeric comparison) stays PROVEN by the solver, and the certificate is
reported as unavailable with the reason.

**Exit codes.** 1 when a duplicate or redundant rule is found, 3 when a pair or a rule's own
satisfiability is undetermined, 0 otherwise. Rules whose satisfiability is undetermined are
skipped and counted in the summary.

**Scope.** Rules are compared only within an identical logsource declaration. A rule declared
under `category: process_creation` is not compared with one under `service: sysmon` with
`EventID: 1`, although both may describe the same events after field mapping.

## `ruleproof assure`: one report for a rule set

```bash
ruleproof assure rules/ --html assurance.html [--json] [--jobs 8 --memory-mib 1024]
```

`assure` runs `check`, `exclusions`, `overlap` and certificate export on one rule set and writes
a versioned JSON report (`ruleproof-assurance-report-v1`) and, with `--html`, an offline HTML
report. Each analysis keeps its own findings. Each finding carries an evidence label:

| Label | Meaning |
|---|---|
| `PROVEN` | Holds for every event under the semantic profile (solver refutation) |
| `CERTIFIED` | PROVEN, and an exported certificate was accepted by the separate checker |
| `WITNESSED` | An example event was constructed and replayed by the independent matcher |
| `POSSIBLE` | Not refuted within the capability bound; no catalogued example exists |
| `UNDETERMINED` | Not decided within the budget or outside the supported semantics. Never a pass |

The HTML report has no external resources, a restrictive content security policy, and escapes
every value taken from rules, paths and events. It shows the assumptions (semantic profile,
threat profile, budgets, constructs not covered) next to the findings, with search and filters.

**Exit codes.** 3 when any analysis is undetermined (unless `--on-unknown report`), 1 for a dead
rule, dead identifier, witnessed exclusion evasion, duplicate or redundant rule, 0 otherwise.
`--no-overlap` and `--no-certify` skip the slower parts.
