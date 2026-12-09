# Repair review

`ruleproof repair` treats an exclusion repair as a decision with separate questions, each
answered by its own kind of evidence:

| Question | Evidence |
|---|---|
| 1. Are existing detections preserved? | Proof: `Rule_old ∧ ¬Rule_new` is UNSAT |
| 2. Is the change confined to excluded events? | Proof: `Rule_new ∧ ¬Shadow_old` is UNSAT, so every new alert is an event the selection describes and only an exclusion suppressed |
| 3. Does it change anything? | Replayed witness of `Rule_new ∧ ¬Rule_old` |
| 4. Defensive benefit | Catalogue exposure and evasion levels before and after, plus replay of the original evasion witnesses |
| 5. Newly introduced matches | The effect witness, and every new alert on each benign slice |
| 6. Observed benign alert impact | New alerts per slice over previously suppressed benign events |
| 7. Generalization uncertainty | One-sided 95% Clopper–Pearson bound on the validation alert rate. Held-out test reported separately |
| 8. Analyst approval | Nothing is written without `--accept`. Accepting anything but the recommendation is recorded |

Proofs 1–3 are whole-rule queries, so they hold however the candidate is written. That
includes changes to the condition and new identifiers.

## Candidates

| Candidate | Construction | Uses telemetry |
|---|---|---|
| `anchor` | Rooted `contains` becomes `startswith`, rooted `endswith` becomes exact | no |
| `evidence-exact` | Each exclusion item is replaced by the exact values seen in training suppressions | training |
| `carve-out` | Each exclusion that a catalogue witness used gets a positive exception for every catalogued abusable value it admits: `not filter` becomes `(not filter or filter_rp_abusable)` | no |
| `carve-out-unobserved` | Like `carve-out`, but keeps catalogued values seen in benign training suppressions | training |
| `anchor+carve-out` | Both | no |

## Defensive benefit

**Catalogue exposure** at a level is the set of catalogued values (for example LOLBin paths for
`Image` at FREE) for which some event at that level, carrying exactly that value, is suppressed
by an exclusion. Each element comes from a solver query over the threat profile. A candidate is
beneficial when it lowers exposure at FREE or UNPRIV, or raises a branch's minimum catalogue
level, and when it never increases either.

## Decision

Candidates are built from the training slice, chosen on the validation slice, and reported on
the held-out test slice, which never affects the choice.

- **RECOMMEND**: a proven, beneficial candidate within the alert budget. By default that means
  zero validation alerts and a one-sided 95% bound of at most 0.3 on the alert rate, which
  needs at least nine validation suppressions. `--max-alert-rate R` instead admits candidates
  whose bound is at most R. Ranking is by exposure, then level gain, then validation alerts,
  then fewer values copied from training. Approval is still required.
- **ANALYST_REVIEW**: beneficial candidates exist but none fits the budget, or there is too
  little validation evidence. The output names the benefit/alert frontier and the least
  alerting beneficial candidate.
- **ABSTAIN**: no candidate is proven, or no proven candidate is beneficial.

A finite benign sample never establishes that a repair adds no future false positives. The
bound describes the sampled host and period.

## Goodware study (E4)

Data: the public Nextron Systems `evtx-baseline` v0.8.5 Win7 Sysmon log (126,036 records, see
[data provenance](../data-provenance.md)). Rules: every pinned SigmaHQ Windows Sysmon rule whose
baseline verdict is `EVADABLE_FREE` and whose exclusions suppress at least one benign
training event. That gave 33 rules, one of which hit the 600 s cap. Each rule's category events
were split chronologically 50/25/25. The legacy workflow is `harden_from_evidence` on the
training suppressions, accepted when its gate passes. Both workflows were scored on the same
held-out test slice. Command: `experiments/exp_repair_review.py`.

| Workflow | Deployed without review | Held-out new benign alerts | Still catalogue-evadable at FREE |
|---|---|---|---|
| Legacy evidence repair | 26 accepted | 161 over 551 suppressed benign events | 23 of 26 |
| Carve out every catalogued value (first design, rejected) | 18 recommended | 253 over the recommended rules | level gains 92 |
| Reviewed, zero-validation-alert budget | 10 recommended; 12 analyst review; 10 abstain | 13 over 61 | FREE exposure 230 → 161, level gains 25 |

The third row is a clean held-out evaluation: the policy was fixed before the test slice was
read. All 13 held-out alerts came from one rule recommended on only two validation suppressions.
That observation led to the minimum-evidence rule now in the default policy. Its effect on this
dataset is post-hoc and is recorded in [validation](../benchmarks.md#repair).

For the analyst-review cases, the least alerting beneficial candidates would have added 77
held-out alerts over 419 suppressed events. RuleProof shows those costs and does not deploy
them.

### Second host: Win10 client (clean evaluation of the final policy)

Data: Nextron `win10-client.tgz` from the same release (749,437 Sysmon records, each EventID
stride-sampled to 30,000 in time order, see [data provenance](../data-provenance.md)). The final
policy was fixed before any Win10 event was read, so these are clean held-out numbers. Every
repair is also scored on all Win7 events of its category, a host neither workflow saw
(cross-host transfer).

| Win10, 68 load-bearing `EVADABLE_FREE` rules (1 timeout) | Legacy auto-accept | Reviewed, final policy |
|---|---|---|
| Deployed without further review | 59 accepted | 6 recommended. 33 analyst review, 28 abstain |
| Held-out Win10 new benign alerts | 127 over 2,326 suppressed | 0 over 758 |
| Cross-host Win7 new benign alerts | 306 over 1,506 | 5 over 744 |
| Defensive effect | 55 of 59 still FREE-evadable | FREE exposure 251 → 210, 5 level gains |

All five cross-host alerts come from one recommended rule (*Potential Defense Evasion Via Rename
Of Highly Relevant Binaries*: 0 of 12 validation, 0 of 7 held-out, 5 of 31 on Win7). Benign
behaviour that one host never shows can still alert on another. The analyst-review suggestions
would cost 89 held-out alerts (over 947) and 304 cross-host alerts (over 1,156). They are
presented with those costs, not deployed.

### Transfer from Win7 to Win10

Repairs built and chosen on Win7 were scored on all Win10 events of their category (stride cap
30,000 per EventID). The Win7 within-host results reproduced the earlier final-policy run
exactly.

| Built on Win7, scored on Win10 | Legacy auto-accept | Reviewed, final policy |
|---|---|---|
| Deployed | 26 | 1 recommended |
| Win10 new benign alerts | 4,862 over 10,573 suppressed (46%) | 1 over 35 |

Exact narrowing to one host's observed values fails badly on another host. The single
recommended repair, which carves out unobserved catalogued values, transferred with one alert.
The 21 analyst-review suggestions would cost 770 alerts over 6,310 on Win10.

### Third host: Win11 client (clean evaluation, with a failure)

Nextron `win11-client.tgz` (1,725,047 Sysmon records over 25.6 hours, capped at 30,000 per
EventID), with Win10 as the transfer host. The policy was fixed before this data was read.

| Win11, 62 load-bearing `EVADABLE_FREE` rules (1 timeout) | Legacy auto-accept | Reviewed, final policy |
|---|---|---|
| Deployed | 53 | 9 recommended. 26 analyst review, 26 abstain |
| Held-out Win11 new benign alerts | 137 over 1,946 | **36 over 1,667** |
| Cross-host Win10 new benign alerts | 1,851 over 9,727 | 15 over 6,564 |
| Defensive effect | 49 of 53 still FREE-evadable | FREE exposure 355 → 239 |

The 36 held-out alerts come from four recommended rules that showed zero alerts on large
validation slices and then alerted later: *Execution Of Non-Existing File* and *Execution of
Suspicious File Type Extension* (which share an exclusion, 0 of 561 validation then 14 of 562 test
each), *System File Execution Location Anomaly* (0 of 309, then 5 of 186) and *Potential Defense
Evasion Via Binary Rename* (0 of 223, then 3 of 86). That exceeds what the one-sided 95% bound
allows. The bound assumes exchangeable events. A time-ordered capture is not exchangeable,
because benign activity drifts within a day. The bound is therefore a screening rule, not a
guarantee, and approval stays with the analyst. Longer validation windows and validation on more
than one host reduce this risk.

### Fourth host: Windows Server 2022 (clean evaluation)

Nextron `win2022-0-20348-azure.tgz` (1,393,959 Sysmon records over 5 hours, 64% process-access
events, capped at 30,000 per EventID), with Win10 as the transfer host.

| Server, 59 load-bearing `EVADABLE_FREE` rules (1 timeout) | Legacy auto-accept | Reviewed, final policy |
|---|---|---|
| Deployed | 51 | 5 recommended. 32 analyst review, 21 abstain |
| Held-out server new benign alerts | 96 over 1,488 | 9 over 1,715 |
| Cross-host Win10 new benign alerts | 2,098 over 9,901 | 54 over 5,641 |
| Defensive effect | 46 of 51 still FREE-evadable | FREE exposure 226 → 135 |

The residual alerts come from the same rule families as on Win11 (*Execution Of Non-Existing File*,
*Execution of Suspicious File Type Extension*, *System File Execution Location Anomaly*, *Binary
Rename*). Their benign variants drift over time and differ between hosts.

## Limits

Four hosts (Win7, Win10 and Win11 clients and a Windows Server 2022), each over one period. The catalogue that defines exposure is curated, so exposure measures
known-abusable values, not every attacker option. The capability bound, not the catalogue,
supports resistance claims. Exposure counts are decision-engine results without witness replay.
An undecided query counts as exposed, so a reported reduction is never overstated by
undecided values.

The validation rate bound assumes exchangeable events. Within-day drift can exceed it (Win11 study).
