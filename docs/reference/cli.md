# Command reference

Generated from the command-line parser by `scripts/gen_cli_reference.py`; do not edit by hand.

```text
usage: ruleproof [-h] [--version]
                 {check,exclusions,diff,harden,repair,replay,xcheck,review,overlap,assure,certify,verify} ...

ruleproof command line.

positional arguments:
  {check,exclusions,diff,harden,repair,replay,xcheck,review,overlap,assure,certify,verify}
    check               find dead rules and dead or redundant search identifiers
    exclusions          test whether exclusions let a low-capability attacker hide
    diff                compare two versions of a rule
    harden              single-candidate exclusion repair (superseded by repair)
    repair              review proven repair candidates against split benign telemetry
    replay              count alerts and suppressions on a JSON Lines event log
    xcheck              execute pySigma SQLite queries and compare with the reference
    review              check committed Sigma changes
    overlap             find rules that duplicate or are subsumed by other rules
    assure              run every rule-set analysis and write one assurance report
    certify             export a proof that a separate checker can verify
    verify              check an exported proof against its exact rule files

options:
  -h, --help            show this help message and exit
  --version             show program's version number and exit
```

## Exit codes

| Code | Meaning |
|---|---|
| 0 | analysis complete, no finding |
| 1 | analysis complete, at least one finding (for example a dead rule or lost detections) |
| 2 | usage error |
| 3 | incomplete: an unsupported construct, an exhausted budget, a rejected certificate or an unreadable input |

## `ruleproof check`

```text
usage: ruleproof check [-h] [--json] [--sarif] [--no-fail] [--max-nodes MAX_NODES]
                       [--max-states MAX_STATES] [--rule-seconds RULE_SECONDS]
                       [--semantic-profile {scalar-v1,indexed-values-v1}] [--jobs JOBS]
                       [--memory-mib MEMORY_MIB]
                       rules [rules ...]

positional arguments:
  rules

options:
  -h, --help            show this help message and exit
  --json
  --sarif
  --no-fail             exit 0 even when findings exist
  --max-nodes MAX_NODES
  --max-states MAX_STATES
  --rule-seconds RULE_SECONDS
  --semantic-profile {scalar-v1,indexed-values-v1}
  --jobs JOBS           analyse files in this many isolated worker processes
  --memory-mib MEMORY_MIB
                        address-space limit per worker (Linux); implies worker isolation
```

## `ruleproof exclusions`

```text
usage: ruleproof exclusions [-h] [--json] [--sarif] [--no-fail] [--max-nodes MAX_NODES]
                            [--max-states MAX_STATES] [--rule-seconds RULE_SECONDS]
                            [--semantic-profile {scalar-v1,indexed-values-v1}] [--jobs JOBS]
                            [--memory-mib MEMORY_MIB] [--profile PROFILE]
                            rules [rules ...]

positional arguments:
  rules

options:
  -h, --help            show this help message and exit
  --json
  --sarif
  --no-fail             exit 0 even when findings exist
  --max-nodes MAX_NODES
  --max-states MAX_STATES
  --rule-seconds RULE_SECONDS
  --semantic-profile {scalar-v1,indexed-values-v1}
  --jobs JOBS           analyse files in this many isolated worker processes
  --memory-mib MEMORY_MIB
                        address-space limit per worker (Linux); implies worker isolation
  --profile PROFILE     threat profile name (windows, linux) or path
```

## `ruleproof diff`

```text
usage: ruleproof diff [-h] [--json] [--sarif] [--no-fail] [--max-nodes MAX_NODES]
                      [--max-states MAX_STATES] [--rule-seconds RULE_SECONDS]
                      [--semantic-profile {scalar-v1,indexed-values-v1}]
                      [--logsource-contract {windows-sysmon}]
                      old new

positional arguments:
  old
  new

options:
  -h, --help            show this help message and exit
  --json
  --sarif
  --no-fail             exit 0 even when findings exist
  --max-nodes MAX_NODES
  --max-states MAX_STATES
  --rule-seconds RULE_SECONDS
  --semantic-profile {scalar-v1,indexed-values-v1}
  --logsource-contract {windows-sysmon}
                        compare versions with different logsource declarations under a deployment
                        contract (pySigma sysmon and windows-logsources pipelines; needs the
                        contracts extra)
```

## `ruleproof harden`

```text
usage: ruleproof harden [-h] [--json] [--no-fail] [--max-nodes MAX_NODES]
                        [--max-states MAX_STATES] [--rule-seconds RULE_SECONDS]
                        [--semantic-profile {scalar-v1,indexed-values-v1}] [--evidence EVIDENCE]
                        [--max-events MAX_EVENTS] [--out OUT] [--profile PROFILE] [--show-patch]
                        rules [rules ...]

positional arguments:
  rules

options:
  -h, --help            show this help message and exit
  --json
  --no-fail             exit 0 even when findings exist
  --max-nodes MAX_NODES
  --max-states MAX_STATES
  --rule-seconds RULE_SECONDS
  --semantic-profile {scalar-v1,indexed-values-v1}
  --evidence EVIDENCE   benign events (JSONL[.gz]) the exclusions were observed suppressing
  --max-events MAX_EVENTS
                        refuse event files with more events than this (default 2000000)
  --out OUT             write accepted hardened rules here
  --profile PROFILE
  --show-patch          print the proposed YAML diff
```

## `ruleproof repair`

```text
usage: ruleproof repair [-h] [--json] [--no-fail] [--max-nodes MAX_NODES]
                        [--max-states MAX_STATES] [--rule-seconds RULE_SECONDS]
                        [--semantic-profile {scalar-v1,indexed-values-v1}] [--jobs JOBS]
                        [--memory-mib MEMORY_MIB] [--benign BENIGN] [--max-events MAX_EVENTS]
                        [--split SPLIT] [--time-field TIME_FIELD]
                        [--max-alert-rate MAX_ALERT_RATE] [--profile PROFILE] [--show-patch]
                        [--accept ACCEPT] [--out OUT]
                        rules [rules ...]

positional arguments:
  rules

options:
  -h, --help            show this help message and exit
  --json
  --no-fail             exit 0 even when findings exist
  --max-nodes MAX_NODES
  --max-states MAX_STATES
  --rule-seconds RULE_SECONDS
  --semantic-profile {scalar-v1,indexed-values-v1}
  --jobs JOBS           analyse files in this many isolated worker processes
  --memory-mib MEMORY_MIB
                        address-space limit per worker (Linux); implies worker isolation
  --benign BENIGN       benign events (JSONL[.gz]) of the rule's log source
  --max-events MAX_EVENTS
                        refuse event files with more events than this (default 2000000)
  --split SPLIT         train,validation,test fractions in time order
  --time-field TIME_FIELD
  --max-alert-rate MAX_ALERT_RATE
                        abstain when the validation new-alert rate bound exceeds this
  --profile PROFILE
  --show-patch
  --accept ACCEPT       write this proven candidate (an analyst decision)
  --out OUT             directory for an accepted candidate; existing files are never overwritten
```

## `ruleproof replay`

```text
usage: ruleproof replay [-h] [--json] [--no-fail] [--max-nodes MAX_NODES]
                        [--max-states MAX_STATES] [--rule-seconds RULE_SECONDS]
                        [--semantic-profile {scalar-v1,indexed-values-v1}] --events EVENTS
                        rules [rules ...]

positional arguments:
  rules

options:
  -h, --help            show this help message and exit
  --json
  --no-fail             exit 0 even when findings exist
  --max-nodes MAX_NODES
  --max-states MAX_STATES
  --rule-seconds RULE_SECONDS
  --semantic-profile {scalar-v1,indexed-values-v1}
  --events EVENTS
```

## `ruleproof xcheck`

```text
usage: ruleproof xcheck [-h] [--json] [--no-fail] [--max-nodes MAX_NODES]
                        [--max-states MAX_STATES] [--rule-seconds RULE_SECONDS]
                        [--semantic-profile {scalar-v1,indexed-values-v1}] [--pipeline PIPELINE]
                        rules [rules ...]

positional arguments:
  rules

options:
  -h, --help            show this help message and exit
  --json
  --no-fail             exit 0 even when findings exist
  --max-nodes MAX_NODES
  --max-states MAX_STATES
  --rule-seconds RULE_SECONDS
  --semantic-profile {scalar-v1,indexed-values-v1}
  --pipeline PIPELINE   pySigma pipeline containing unconditional field-name mappings
```

## `ruleproof review`

```text
usage: ruleproof review [-h] [--json] [--sarif] [--no-fail] [--max-nodes MAX_NODES]
                        [--max-states MAX_STATES] [--rule-seconds RULE_SECONDS]
                        [--semantic-profile {scalar-v1,indexed-values-v1}] [--repo REPO]
                        --base BASE [--head HEAD] [--pathspec PATHSPEC]
                        [--on-unknown {fail,report}] [--memory-mib MEMORY_MIB]
                        [--max-changes MAX_CHANGES] [--config CONFIG] [--exclusions]
                        [--no-exclusions] [--on-findings {fail,report}]

options:
  -h, --help            show this help message and exit
  --json
  --sarif
  --no-fail             exit 0 even when findings exist
  --max-nodes MAX_NODES
  --max-states MAX_STATES
  --rule-seconds RULE_SECONDS
  --semantic-profile {scalar-v1,indexed-values-v1}
  --repo REPO
  --base BASE
  --head HEAD
  --pathspec PATHSPEC   Git pathspec for rule files or directories
  --on-unknown {fail,report}
  --memory-mib MEMORY_MIB
  --max-changes MAX_CHANGES
  --config CONFIG       YAML review policy (a 'review' mapping); flags override it
  --exclusions          run exclusion-regression analysis of changed rules (default; overrides a
                        policy)
  --no-exclusions       skip exclusion-regression analysis of changed rules
  --on-findings {fail,report}
                        exit 1 (fail, default) or 0 (report) on findings; overrides a policy
```

## `ruleproof overlap`

```text
usage: ruleproof overlap [-h] [--json] [--sarif] [--no-fail] [--max-nodes MAX_NODES]
                         [--max-states MAX_STATES] [--rule-seconds RULE_SECONDS]
                         [--semantic-profile {scalar-v1,indexed-values-v1}]
                         [--pair-seconds PAIR_SECONDS] [--total-seconds TOTAL_SECONDS] [--certify]
                         rules [rules ...]

positional arguments:
  rules

options:
  -h, --help            show this help message and exit
  --json
  --sarif
  --no-fail             exit 0 even when findings exist
  --max-nodes MAX_NODES
  --max-states MAX_STATES
  --rule-seconds RULE_SECONDS
  --semantic-profile {scalar-v1,indexed-values-v1}
  --pair-seconds PAIR_SECONDS
                        solver budget for one rule pair (default 2.0)
  --total-seconds TOTAL_SECONDS
                        wall-clock limit for the whole analysis (default 3600.0)
  --certify             export and independently verify a certificate for each finding
```

## `ruleproof assure`

```text
usage: ruleproof assure [-h] [--json] [--sarif] [--no-fail] [--max-nodes MAX_NODES]
                        [--max-states MAX_STATES] [--rule-seconds RULE_SECONDS]
                        [--semantic-profile {scalar-v1,indexed-values-v1}] [--jobs JOBS]
                        [--memory-mib MEMORY_MIB] [--profile PROFILE] [--html HTML]
                        [--on-unknown {fail,report}] [--no-overlap] [--no-certify]
                        [--pair-seconds PAIR_SECONDS] [--total-seconds TOTAL_SECONDS]
                        rules [rules ...]

positional arguments:
  rules

options:
  -h, --help            show this help message and exit
  --json
  --sarif
  --no-fail             exit 0 even when findings exist
  --max-nodes MAX_NODES
  --max-states MAX_STATES
  --rule-seconds RULE_SECONDS
  --semantic-profile {scalar-v1,indexed-values-v1}
  --jobs JOBS           analyse files in this many isolated worker processes
  --memory-mib MEMORY_MIB
                        address-space limit per worker (Linux); implies worker isolation
  --profile PROFILE     threat profile name (windows, linux) or path
  --html HTML           write an offline HTML report to this path
  --on-unknown {fail,report}
                        exit 3 (fail, default) or 0 (report) when an analysis is undetermined
  --no-overlap          skip duplicate and subsumption analysis
  --no-certify          skip certificate export and verification
  --pair-seconds PAIR_SECONDS
  --total-seconds TOTAL_SECONDS
```

## `ruleproof certify`

```text
usage: ruleproof certify [-h] [--claim {unsat,subsumes,equivalent}]
                         [--semantic-profile {scalar-v1,indexed-values-v1}]
                         [--rule-seconds RULE_SECONDS]
                         rules [rules ...]

positional arguments:
  rules

options:
  -h, --help            show this help message and exit
  --claim {unsat,subsumes,equivalent}
  --semantic-profile {scalar-v1,indexed-values-v1}
  --rule-seconds RULE_SECONDS
```

## `ruleproof verify`

```text
usage: ruleproof verify [-h] --claim {unsat,subsumes,equivalent}
                        [--semantic-profile {scalar-v1,indexed-values-v1}]
                        [--rule-seconds RULE_SECONDS]
                        certificate rules [rules ...]

positional arguments:
  certificate
  rules

options:
  -h, --help            show this help message and exit
  --claim {unsat,subsumes,equivalent}
                        the claim you expect; a certificate for any other claim is rejected
  --semantic-profile {scalar-v1,indexed-values-v1}
  --rule-seconds RULE_SECONDS
```
