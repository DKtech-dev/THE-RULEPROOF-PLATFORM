# Audit record: 1.0.0rc1

An adversarial review of the prototype and of the first complete build, before release
candidate 1. It re-derived the claims, reproduced the reported results on the pinned SigmaHQ
corpus (`ddf1d4f8`, 3,164 rules), and looked for cases where RuleProof proves something false,
certifies something unjustified, or reports unfinished work as finished. Machine: Intel Core
i5-12450H, 16 GB RAM, Fedora Linux, CPython 3.13 and 3.12. Every defect below was reproduced,
corrected and covered by a regression test (`tests/test_independent_review.py` unless named).

## Correctness defects

**D1. The replay matcher answered according to evaluation history.** Compiled value patterns
were cached by value, and `Decimal('1.0')`, `Decimal('1.00')` and `Decimal('1E+1')` compare
equal while spelling different strings. After a rule with `F: 1.0`, a rule with `F: 1.00`
matched `"1.0"`. The decimal spelling is now part of the cache key.

**D2. A curated threat profile produced false security guarantees.** A refutation under a
catalogue of 51 LOLBin paths and eight user-writable folders was reported as `RESISTS_UNPRIV`.
Counterexamples replayed by the matcher included a world-writable folder under
`C:\Windows\System32\spool\drivers\color\`, tools run from a removable drive, and any user
launching an installed vendor agent. On the corpus, 40 `RESISTS_UNPRIV` and 80 `EVADABLE_UNPRIV`
verdicts depended on the catalogue being complete. Profiles now separate a catalogue, used only
for witnesses, from a capability bound, the only source of refutation; afterwards there are no
such verdicts, and the affected rules are reported `POSSIBLY_EVADABLE_FREE` with a replayed bound
witness.

**D3. Rules were analysed under a YAML reading pySigma does not deploy.** The integer resolver
accepted leading zeros, so `Details|contains: [00000429, 00050429]` in a SigmaHQ rule was
analysed as `contains '429'`, a far broader rule than pySigma deploys. Plain scalars are now
compared with PyYAML's YAML 1.1 reading; when the readings differ the value becomes an explicit
ambiguity and every predicate using it is unsupported.

## Product defects

**R1. Accepted repairs did not disclose new alerts.** Every accepted repair alerts on events the
original rule excluded, and the output did not say so. Repairs now carry their benign impact.

**R2. Verified repairs bought no demonstrated defence.** The repair gate proved preservation but
not that the motivating evasion was closed; on goodware with chronological splits it accepted 26
repairs that added 161 held-out benign alerts, and 23 of the 26 still had a catalogued FREE
evasion. This led to `ruleproof repair` with a defensive-benefit metric (catalogue exposure).

**R3. The first replacement design was also wrong.** Carving every catalogued binary out of an
exclusion re-enabled benign activity such as `svchost.exe` and cost 253 held-out alerts. That
run is kept as a negative result; candidates now also include a carve-out limited to values
unseen in benign training, under an explicit alert budget.

**R4. Zero alerts on a tiny validation slice is not evidence.** A rule recommended on two
validation events added 13 held-out alerts. Recommendation now also requires the one-sided 95%
Clopper–Pearson upper bound on the alert rate to be at most 0.3. This rule was adopted after
seeing that result, so figures for it on that dataset are labelled post-hoc.

**C1. Certificates covered 9.1% of real rules.** Only 289 of 3,164 rules were inside the literal
fragment. Certificate schema v2 (item atoms with independently checked wildcard emptiness)
raised this to 90.5%.

**P1. Exclusion timeouts came from redundant work.** Profiling 25 timed-out rules showed 80% of
the time in the automaton product: per-prefix product searches, value lists branched one value
at a time, one loop state per `contains` pattern in a union, no merging of subsets that accept
every suffix, linear literal membership and CIDR octets as 256-way alternations. Each fix is an
exact transformation (see [algorithms](../concepts/algorithms.md)); corpus time fell from 204 s
to 70 s and timeouts from 218 to 22, with identical per-rule verdicts.

**P2. Pull-request review could not see new evasions.** A change adding a LOLBin exclusion passed
unless it also lost detections. Review now compares exclusion verdicts of both versions (`RP006`).

## Input handling

**S1.** A deeply nested JSON event line crashed `replay` and `harden`, and rule titles reached the
terminal unescaped. Event lines are bounded and validated, and output escapes control and
bidirectional characters. A campaign of 18,000 malformed rules, conditions, certificates and
events produced no unexpected exception.

**S2.** Evidence-guided narrowing on indexed values kept unmatched list elements, so its own
containment proof rejected the repair. It now keeps only the matched elements.
