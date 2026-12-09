# Audit record: 1.0.0rc2

Adversarial review of everything between 1.0.0rc1 and 1.0.0rc2, run from 2026-11-30.

## Method and independence

Four reviews (the last in two passes) were run without access to how the code had been written.
Each was asked to disprove a claim rather than to approve the project, built its own oracle (a
brute-force Sigma matcher written from the specification, importing nothing from RuleProof), and
kept its fixtures outside the repository. The reviews were automated and used the same kind of
tooling as the implementation, so they are not independent in the way an external human review
would be; no external human review has taken place. Every confirmed finding was reproduced again
before it was fixed, and each fix carries a regression test (`tests/test_audit_regressions.py`
unless named) that fails on 1.0.0rc1.

| Review | Scope | Search effort | Critical | High | Medium | Low |
|---|---|---|---|---|---|---|
| Solver and semantics | `check`, `diff`, both profiles, modifiers, conditions, Unicode, numbers, YAML | 13,200 random rules, 3,300 rule pairs, 11,500 regex and wildcard queries, ~90 hand probes | 1 | 0 | 0 | 2 |
| Repair, review and input security | repair proofs P1–P2, written YAML, CI exit codes, policy, Git input, injection, resource limits | ~540 random rules and ~690 proven candidates on ~3,000 events each, 5,461 escaping strings, 25 hostile files | 0 | 3 | 2 | 5 |
| Certificates | verifier trust base, forgery, substitution, semantic gaps, resource limits | 2,100 random rules against a matcher importing nothing from RuleProof, 524 targeted mutations, 16,640 forged trees | 0 | 2 | 1 | 4 |
| New analyses (two passes) | `overlap`, redundant identifiers, collections, certificate pruning and modifiers, `assure`, policy flags | about 16,750 certificates, 8,000 overlap findings, 6,000 redundancy claims; 1,500 random collections against pySigma; 2,584 modifier expansions against pySigma's classes | 3 | 6 | 3 | 6 |

## Solver and semantics review

**Held up:** no false UNSAT, false dead identifier, false EQUIVALENT, BROADENED or NARROWED, and
no invalid witness, across 13,200 random `check` rules (about 1,650 UNSAT), 4,000 indexed-profile
rules, 3,300 `diff` pairs (about 1,140 EQUIVALENT), 6,000 regex pairs against Python `re` and 5,500
wildcard pairs including Unicode case-folding traps (Kelvin sign, long s, sharp s, dotted and
dotless i, final sigma). On rules RuleProof called SAT, the reviewer's finite event domain contained
a matching event 92% of the time, so the domain is a meaningful check rather than a vacuous one.

**Critical, fixed:** Sigma rule collections (`action: global`, `reset`, `repeat`)
were analysed document by document. A member whose global document adds a selection or
overrides the condition was reported UNSAT (a false dead-rule verdict) while pySigma deploys a
rule that matches events; the reverse case gave a false SAT. Collections are now expanded exactly
as pySigma's `SigmaCollection` does, and tests execute pySigma's SQLite queries for four
collections, including `repeat` and `reset`, requiring identical matches.

**Low, fixed:** conditions that pySigma rejects (`AND` in upper case, `2 of`) were
given definitive verdicts. They are now unsupported. **Low, documented:** replaying a witness
through Python's backtracking regex engine can take tens of seconds; the CLI deadline turns it
into UNKNOWN.

## Repair, review and input security review

**Held up:** no repair candidate lost a detection or alerted outside its original exclusion when
checked by the reviewer's own matcher; every written YAML re-parsed to the proven candidate;
`escape_sigma_string` was correct on all 5,461 strings of length 0–6 over `\ * ? a`; no test-split
leakage in repair selection; UNKNOWN never became RECOMMEND; no tracebacks or false clean
verdicts on 25 hostile files; worker isolation turned memory exhaustion into UNDETERMINED.

**Fixed** (each with a regression test):

| Severity | Finding | Fix |
|---|---|---|
| High | A policy file overrode options given explicitly with their default value (`--on-unknown fail` became `report`); the example workflow read the policy from the pull request itself | Given options detected by re-parsing with suppressed defaults; the action reads the policy from the base commit |
| High | `review` ignored undetermined exclusion analysis (exit 0, no RP004) | Counted as incomplete, RP004 emitted |
| High | A 116 KB gzip event bomb crashed `repair` with exit code 1, the findings code | `--max-events` cap; MemoryError and internal errors exit 3 |
| Medium | `repair` exited 0 on unparsable rules and undetermined baselines | Exit 3 |
| Medium | `review` crashed in text mode on a non-UTF-8 file name | Paths rendered with backslash escapes |
| Low | `\r`/`\n` in titles or paths forged verdict lines; SARIF carried raw control and bidi characters | Fields kept on one line; SARIF text sanitised |
| Low | A proven repair with `0.0000001` could not be written (`1E-7`) | Positional decimal spelling |
| Low | A deleted rule reported under the path of a rename partner; `*.YML` skipped; directory order not deterministic | Fixed |
| Low | The action's argument rewrite matched any argument containing `--sarif` | Explicit argument arrays |

## Certificate review

**Held up:** no certificate was accepted for a false claim. 524 targeted mutations (re-pointed
digests, swapped profiles, header and tree mutations, malformed JSON) were rejected, apart from
re-pointings onto rules that are genuinely dead. A fuzz against the reviewer's own brute-force
matcher, which imports nothing from RuleProof, checked 196 scalar and 111 indexed certificates
by enumeration and rejected 8,737 and 7,903 forged trees, covering Unicode folding traps,
escapes, `?`, null, `exists`, `all`, `cased` and the wildcard modifiers.

**Fixed:**

| Severity | Finding | Fix |
|---|---|---|
| High | The emptiness check limited states but not the cost per state; a hostile rule and proof exhausted memory and exited 1 | Per-step work cap and a per-certificate work budget; memory exhaustion exits 3 |
| High | `verify()` had no deadline of its own; `SIGALRM` only works on the main thread | Deadline checked inside the checker's loops |
| Medium | Plain mapping keys skipped the YAML 1.1 ambiguity guard (`010:` was certified though PyYAML reads 8) | Ambiguous plain keys are refused |
| Low | Header types not compared; `NaN` accepted; unreadable inputs exited 2; `--claim` optional | Exact types, constants refused, exit 3, `--claim` required |

**Documented, not changed:** the certificate generator uses the checker's own functions, so the
checker's independence rests on external evidence (the harness and the reviewer's oracle), not
on a second implementation. The guide now says so.

## Review of the new analyses

Two passes reviewed `overlap`, redundant search identifiers, collection merging, the certificate
changes, `assure` and the policy flags.

**Held up:** no false PROVEN, CERTIFIED, duplicate or redundant claim in random testing against
the reviewers' own matchers (about 16,750 certificates, 8,000 overlap findings and 6,000
redundancy claims in the first pass; 109 certificates, 92 overlap findings and 68 redundancy
claims with Unicode, escape and encoding traps in the second); 1,500 random collections produced
the same SQLite query as pySigma; 2,584 modifier expansions agreed with pySigma's own modifier
classes; the case fold is idempotent over all 1,114,112 code points.

**Fixed:**

| Severity | Finding | Fix |
|---|---|---|
| Critical | A file holding only a collection action (`action: reset`) was certified as a rule, so a false subsumption verified | Collection documents are outside the certificate fragment |
| Critical | `assure` reported no findings and exited 0 when `check` left an identifier undetermined | Undetermined identifiers are undetermined findings |
| Critical | `overlap` reported a rule as its own duplicate when its file was given twice | Inputs are de-duplicated |
| High | A Sigma filter document in the input was ignored, so `overlap` certified a duplicate that the deployed filter breaks | Pairs involving a filtered rule are undetermined |
| High | `overlap` exited 0 when rules were skipped as unsupported | Any skipped rule makes the run incomplete (exit 3) |
| High | `assure` reported no findings when the redundancy analysis ran out of budget or overlap skipped rules | Both are undetermined findings |
| High | A collection member whose `detection` is not a mapping aborted the whole run | An error row for that file |
| High | A non-UTF-8 path crashed `assure --html` | Paths are rendered with escapes |
| High | Modifiers were lower-cased, so `Contains` and ` cased`, which pySigma rejects, received verdicts | Non-canonical spellings are unsupported |
| Medium | A subsumption without levels was reported as redundant | Reported as `subsumed`, non-blocking |
| Medium | `assure --sarif` printed text | SARIF output |
| Medium | Conditions referencing identifiers outside pySigma's grammar (`a.b`) received verdicts | Unsupported; patterns may still reach such names |
| Low | The HTML report kept bidirectional control characters | Escaped |
| Low | `check` did not count incomplete redundancy analysis as incomplete | Exit 3 |
| Low | A policy's `exclusions: false` or `on_findings: report` could not be overridden | `--exclusions` and `--on-findings` |
| Low | The support matrix listed `windash` and encodings as not certifiable | Corrected |

**Not changed:** `utf16le` was reported as rejected by pySigma; pySigma 2.2.0 accepts it, so it
stays supported.
