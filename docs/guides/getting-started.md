# Getting started

Ten minutes from installation to a checked proof. Every command and output below was run on
the repository's examples; your timings will differ.

## Install

RuleProof needs Python 3.10 or newer and depends only on PyYAML. The test suite passes on
Linux with Python 3.10 to 3.15 and on Windows and macOS (CPython 3.13). The optional pySigma extras
(`xcheck`, `contracts`) need Python 3.11 to 3.14: pySigma depends on `google-re2`, which has no
Python 3.15 build yet.

```bash
git clone https://github.com/DKtech-dev/THE-RULEPROOF-PLATFORM.git && cd THE-RULEPROOF-PLATFORM
python -m venv .venv && .venv/bin/pip install -e .
```

Optional extras: `test` (pytest and Z3 for the test suite), `xcheck` (pySigma and its SQLite
backend for backend cross-checks), `contracts` (pySigma's Sysmon and Windows pipelines for
comparing rules across logsource changes), `evtx` (EVTX conversion).

## 1. Can the rule fire, and does every selection matter?

```bash
.venv/bin/ruleproof check examples/rule_v1.yml
```

```text
[scalar-v1] Example v1 - encoded PowerShell: rule SAT
```

`SAT` means the solver built an event that matches the rule and a separately written matcher
confirmed it. A dead rule is reported as `UNSAT` (an exact refutation) and a selection that
never changes the result is listed as redundant. Exit code 1 marks a finding.

## 2. What did an edit change?

```bash
.venv/bin/ruleproof diff examples/rule_v1.yml examples/rule_v2.yml
```

```text
[scalar-v1] Example v2 - encoded PowerShell (tightened): NARROWED
  lost detections: e.g. {"CommandLine": " -enc ", "Image": "\\pwsh.exe"}
```

The verdict is one of EQUIVALENT, BROADENED, NARROWED, CHANGED or UNDETERMINED. Each
direction that is not empty comes with a replayed example event: here, an encoded `pwsh.exe`
command that the old version caught and the new one does not.

When the logsource changes, the default answer is UNDETERMINED with the detection-logic
comparison shown separately. With the `contracts` extra, `--logsource-contract windows-sysmon`
compares the versions as pySigma's Sysmon and Windows pipelines deploy them.

## 3. Which rules duplicate or contain others?

```bash
.venv/bin/ruleproof overlap examples/overlap
```

```text
[scalar-v1] 4 rules in 1 logsource scopes; 12 ordered pairs, 8 refuted by a replayed witness, 4 sent to the solver, 0 undetermined
examples/overlap/broad_cmd.yml: DUPLICATE by examples/overlap/rewritten_broad.yml (medium within high): the two rules match exactly the same events
examples/overlap/specific_cmd.yml: REDUNDANT by examples/overlap/broad_cmd.yml (medium within medium): every event the rule matches is also matched by the other rule
```

## 4. Can an attacker hide inside an exclusion?

```bash
.venv/bin/ruleproof exclusions examples/rule_agent.yml
```

The report names, for each exclusion branch, an event that it suppresses and the lowest
attacker level that can produce it. A catalogue witness (`SAT`) is a realistic example; a
capability-bound refutation (`UNSAT`) is the only result that says a level cannot use the
exclusion. See the [threat model](../concepts/threat-model.md).

## 5. Export a proof and check it without the solver

```bash
.venv/bin/ruleproof certify examples/rule_v2.yml examples/rule_v1.yml --claim subsumes > proof.json
.venv/bin/ruleproof verify proof.json examples/rule_v2.yml examples/rule_v1.yml --claim subsumes
```

The verifier prints the checked claim, the SHA-256 digests of the exact rule files, the
semantic profile and the Unicode version. With the files in the wrong order it exits 3:

```text
ruleproof: certificate rejected: certificate header, semantic profile or rule digest mismatch
```

## Reading results

| Result | Evidence | Exit |
|---|---|---|
| SAT, BROADENED, NARROWED, CHANGED | a replayed example event per non-empty direction | 0 or 1 |
| UNSAT, EQUIVALENT | an exact refutation under the [event model](../concepts/semantics.md); optionally a certificate | 0 or 1 |
| UNKNOWN, UNDETERMINED | the reason: an unsupported construct or an exhausted budget | 3 |

A result describes the rule under RuleProof's reference semantics. Whether a SIEM backend
executes the rule the same way is a separate question; see the
[support matrix](../concepts/support-matrix.md) and the [command reference](../reference/cli.md).
