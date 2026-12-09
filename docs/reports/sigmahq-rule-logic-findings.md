# Draft report: logic defects in SigmaHQ rules

**Status:** draft for the SigmaHQ maintainers, not yet submitted. Rules are from `SigmaHQ/sigma` at
`ddf1d4f87fd283513ac1dbf7e178c8a4064047df` (2026-11-28). Finding 1 was checked by converting
the rule with pySigma 2.2.0. Findings 2 and 3 were proven by RuleProof's solver and confirmed by
Z3 on the compiled formulas, and, where the table says so, by a certificate checked by RuleProof's
separate verifier. `sigma check` (sigma-cli 4.1.0, pySigma-validators-sigmahq 0.30.0) reports no
issue for any of the rules below. No finding discloses a way to evade a detection; two describe detections that are
broader or narrower than their authors intended.

## 1. A modifier on a search identifier is silently ignored

`rules/macos/process_creation/proc_creation_macos_file_and_directory_discovery.yml`

```yaml
    select_tree_execution|endswith:
        Image: '/tree'
    condition: 1 of select*
```

The `|endswith` is part of the identifier name, not of the field. pySigma 2.2.0 parses the rule
without error and deploys `Image='/tree'` (checked with the SQLite backend), an exact match that
a real executable path such as `/usr/local/bin/tree` never satisfies, so the `tree` branch of
the rule cannot fire in deployment.

**Suggested fix:** move the modifier to the field.

```yaml
    select_tree_execution:
        Image|endswith: '/tree'
```

**Possible validator:** reject search identifiers containing `|`.

## 2. A pattern that also matches a required selection makes two selections inert

`rules/windows/process_creation/proc_creation_win_pua_pingcastle_script_parent.yml`
(*PUA - PingCastle Execution From Potentially Suspicious Parent*)

```yaml
    condition: 1 of selection_parent_* and selection_parent_ext and selection_cli
```

`selection_parent_*` matches `selection_parent_ext`, `selection_parent_path_1` and
`selection_parent_path_2`. Because `selection_parent_ext` is also required on its own, the
`1 of` is always satisfied by it, and the two path selections never change whether the rule
matches. The rule therefore fires for a script-like parent command line in any folder, not
only in the user-writable folders the path selections list. Proven by refutation in both
directions (the rule is equivalent to itself with either path selection replaced by true and
by false) and by Z3.

**Suggested fix:** exclude the extension selection from the pattern, for example by renaming
the path selections to `selection_path_*`:

```yaml
    condition: 1 of selection_path_* and selection_parent_ext and selection_cli
```

## 3. Selections and filters that never affect the result (clean-up)

In each case below, replacing the named selection or filter with `false` provably leaves the
rule's matches unchanged: the selection is covered by another selection, or the filter can never
apply to an event the rule matches. None of these changes detection coverage; they are
maintenance clean-ups. "Certificate" means an equivalence certificate between the rule and the
rewritten rule was accepted by the separate checker.

| Rule | Identifier | Why it has no effect | Certificate |
|---|---|---|---|
| `windows/process_creation/proc_creation_win_wmic_recon_service.yml` | `filter_main_manipulation` | `stopservice` and `startservice` are covered case-insensitively by `filter_main_win32_methods` (`StopService`, `StartService`) | yes |
| `windows/process_creation/proc_creation_win_hktl_sharpersist.yml` | `selection_cli_4` | ` -t schtask -c ` with ` -m add` is covered by `selection_cli_1` (` -t schtask -c `) | yes |
| `windows/file/file_event/file_event_win_creation_system_file.yml` | `filter_main_healtray` | its path lies under `C:\Windows\System32\`, already excluded by `filter_main_generic` | no (budget) |

The final run found 17 identifiers in 13 rules; the complete list of identifiers and
their kinds is in [validation results](../validation-results.md#redundant-search-identifiers-e13).
`filter_main_healtray` is not in that list: it was proven, and confirmed by Z3, with a full
10-second budget for this analysis, while the final run gives the analysis half of each rule's
budget and reports it as incomplete.

## How these were found

`ruleproof check` decides, for each search identifier, whether the rule is equivalent to itself
with that identifier replaced by `true` or by `false`, and whether the rule can match at all.
Both are refutation queries over every event the rule can match, so a finding is a proof, not
a heuristic.
