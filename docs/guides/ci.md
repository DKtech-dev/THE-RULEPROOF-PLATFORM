# CI integration

Install RuleProof from a reviewed source checkout or an internally distributed wheel. It is not
published on a public package index.

## Pull-request review

```sh
ruleproof review --base origin/main --head HEAD --pathspec rules --sarif > ruleproof.sarif
ruleproof review --base origin/main --config .ruleproof.yml --json > ruleproof-review.json
```

Review resolves both revisions to commit IDs and reads committed blob contents, never the working
tree. It pairs documents by rule ID when they have one and follows Git renames. Each changed file
is analysed in its own spawned worker with a wall-clock budget, and on Linux with a 512 MiB
address-space limit by default. For every changed rule it reports:

| SARIF rule | Finding |
|---|---|
| RP003 | The change loses detections. The result includes a replayed event the old rule matches and the new one does not |
| RP001 | An added rule or identifier can never match |
| RP006 | The change introduces a catalogued low-capability exclusion evasion: a replayed `EVADABLE_*` witness at a lower capability than the old version had |
| RP004 | The analysis is undetermined (unsupported construct, budget, worker failure) |

Other commands use RP002 and RP005 (`exclusions`), RP007 (`overlap`, `assure`) and RP008
(redundant search identifiers in `check` and `assure`).

Exit 1 means a finding and exit 3 means undetermined analysis. `--no-fail` reports findings
without failing. `--on-unknown report` does the same for undetermined analysis.
`--no-exclusions` skips the RP006 exclusion analysis.

### Policy file

`--config` reads a YAML policy with a single `review` mapping. Unknown keys and invalid values
are rejected (exit 2). Options given on the command line take precedence, including an option
given with its default value (`--on-unknown fail` is kept even if the policy says `report`). See
[the example policy](../../integrations/examples/ruleproof-policy.yml).

A policy read from the pull request's own checkout can be edited by that pull request. The
composite action therefore reads the policy file from the base commit. Note that in a
`pull_request` workflow the workflow file and any local action also come from the pull request,
so a gate that contributors cannot weaken also needs branch protection that requires the check
and review of changes to `.github/`.

```yaml
review:
  semantic_profile: scalar-v1   # or indexed-values-v1
  on_findings: fail             # or report
  on_unknown: fail              # or report
  exclusions: true
  pathspec: [rules]
  rule_seconds: 60
  memory_mib: 512
  max_changes: 200
```

### GitHub Actions

[`integrations/github-action/action.yml`](../../integrations/github-action/action.yml) is a composite
action for detection repositories, with an [example workflow](../../integrations/examples/detection-repo-workflow.yml).
It installs the RuleProof requirement you give it, such as a pinned wheel, and runs review
against the pull request base. It uploads SARIF before applying the gate, so annotations
survive a failing check, and it keeps a JSON report. Inputs reach the shell only through
environment variables. Pin `github/codeql-action/upload-sarif` to a reviewed commit in your
organisation. The workflow needs `fetch-depth: 0`. SARIF upload needs `security-events: write`.

The action's review step was executed locally, as written, in a demonstration repository. A
commit adding a LOLBin parent exclusion produced RP003 and RP006 and exit code 1. The project's own
workflow (`.github/workflows/verification.yml`) runs on GitHub Actions; the composite action has not
yet been exercised in a hosted pull request.

### pre-commit

[`.pre-commit-hooks.yaml`](../../.pre-commit-hooks.yaml) provides `ruleproof-check` and
`ruleproof-exclusions`. Restrict them with a `files:` pattern in mixed repositories.

## Large or untrusted rule sets

`check`, `exclusions` and `repair` accept `--jobs N` to analyse files in N isolated worker
processes, and `--memory-mib M` to cap each worker's address space (Linux). A file that exhausts
its memory, crashes its worker or exceeds a hard per-file deadline is reported as UNDETERMINED
(exit 3). It never takes down the run. Results are identical to the in-process mode. The per-file
deadline is `max(120, 10 × --rule-seconds)` seconds; a multi-rule collection file shares one
deadline. `assure --memory-mib` bounds only the check and exclusion workers: the overlap,
certification and verification stages run in the parent process. Directory walks skip symbolic
links, so a link in a repository cannot pull local files into a report; files named explicitly on
the command line are read as given.

```sh
ruleproof exclusions rules/ --jobs 8 --memory-mib 1024 --sarif > exclusions.sarif
```

## Repair review

```sh
ruleproof repair rules/rule.yml --benign benign.jsonl.gz --show-patch
ruleproof repair rules/rule.yml --benign benign.jsonl.gz --accept carve-out-unobserved --out reviewed/
```

The benign telemetry should come from the rule's log source. It is ordered by `--time-field`
(default `UtcTime`) and split into training, validation and held-out test slices (default
`0.5,0.25,0.25`). See [repair review](repair.md) for the candidates, proofs, benefit metric and
decisions. Nothing is written without `--accept`. An accepted candidate is written next to an
preservation certificate checked by the separate checker when the pair is inside a certificate
fragment. Existing files are never overwritten.

## SQLite deployment samples

```sh
ruleproof xcheck rules/example.yml --pipeline mapping.yml --json
```

Field mapping accepts a sequence of unconditional `field_name_mapping` transformations with
single-target strings. The reference engine maps field names itself, and pySigma applies the
pipeline during conversion. SQLite then executes each converted query on solver-generated
boundary events. This is sampled execution against one backend, not an equivalence proof.
Stateful transformations, conditions, mapped-key collisions and indexed values produce a scope
diagnostic. [pySigma pipeline format](https://sigmahq.io/docs/digging-deeper/pipelines.html)
