# Mutation testing of the replay matcher

Every witness event RuleProof reports is replayed by `src/ruleproof/matcher.py`, a matcher written
separately from the solver. A bug there could let a wrong answer through unnoticed, so it is the
file whose tests were measured by mutation testing.

## Setup

- Tool: mutmut 3.9.0, Python 3.13.17, Linux, on `src/ruleproof/matcher.py` as of commit `1a75c03`.
  `refusal()` was hardened after this run (it now refuses non-string keys, empty value lists and
  empty mappings, and never raises); those added lines are covered by tests but not by this
  measurement.
- Tests: the whole suite except `tests/test_repository.py` (repository housekeeping), each test
  run with RuleProof's module-level caches cleared first (see below).
- Every mutant was executed against the tests. None is counted without having run; timeouts are
  reported separately.

## Result

| | Mutants | Share |
|---|---|---|
| Generated | 1,198 | |
| Killed by the full run | 1,148 | 95.8% |
| Full-run score, killed and timed out | 1,150 | 96.0% |
| Timed out (an infinite loop the CPU limit stopped) | 2 | 0.2% |
| Killed by the fourth round of tests, each re-executed | 7 | 0.6% |
| Survived, equivalent or unobservable (below) | 41 | 3.4% |
| **Raw score**, killed and timed out over all mutants | **1,157 of 1,198** | **96.6%** |
| **Adjusted score**, over mutants that can be distinguished | **1,157 of 1,157** | **100%** |

The full run measured the suite before the fourth round of tests was added; those tests were then
run against each of the seven mutants they target (`MUTANT_UNDER_TEST`, in a fresh process) and
killed all seven. Adding tests cannot revive a killed mutant, so the other figures stand.

## The 41 surviving mutants

Each was read and classified; for none could a change in any result the matcher returns be found.
These are arguments, one per mutant, not mechanical proofs of equivalence.

| Mutants | Change | Why it cannot be observed |
|---|---|---|
| `_value_patterns` 168, 170, 172, 174, 175, 182, 184, 185, 192, 194 | Add a wildcard where one is already present | Two adjacent `*` match exactly what one does |
| `_value_patterns` 223, 228, 238, 264 | Codec name in capitals (`UTF-16LE`, `UTF-8`) | Python looks codec names up case-insensitively |
| `_value_patterns` 135, `_parse_cond` 88 | `False` replaced by `None` | Both are only tested for truth |
| `_value_patterns` 215 | `windash` expansion check `> 1` to `> 2` | An expansion has either 1 variant (no dash) or at least 5 |
| `_value_patterns` 295, 297 | The `total % 3 == 0` test of `base64offset` | When it holds, the other branch computes the same `stop` |
| `_value_patterns` 320 | Deduplication set records `None` | Duplicate patterns are only evaluated twice |
| `_value_patterns` 41, 42, 43 | Text of "comparison requires a finite decimal" | Unreachable: earlier checks reject every value that would reach it |
| `_wild_match` 5, 6, 7 | Initial value of `star` or `retry` | Both are overwritten before first use |
| `_windash_tokens` 29 | A list is shared instead of copied | The shared list is never modified |
| `_match_item` 25 | The cache key always includes the value's spelling | A finer cache key returns the same results |
| `_matches_value` 10 | Profile argument `None` instead of the indexed profile | The profile is only compared with the scalar profile |
| `_matches_value` 31, 36 | `present` flag `None` or `False` | The flag is only read for `null` and `exists`, handled before |
| `_eval_tree` 44, 64, 65 | Branches for `true`/`false` nodes | The parser never produces these nodes in that position |
| `_values` 12, 13, 14; `_shadow` 7, 8, 9; `_eval_tree` 69 | Text of a reason raised while matching an event | `evaluate()` reports an undecided event as `None`; the reason is not returned at event time (rule-level reasons are, through `matcher.refusal`) |

The two timeouts (`_wild_match` 24 and 29) turn the wildcard matcher's loop into one that never
ends; the CPU limit stopped them, which is how mutation testing detects such a mutant.

## A measurement pitfall: warm caches in forked workers

An earlier run reported mutants as surviving that the tests do kill. mutmut forks each mutant's
worker from a process that has already run the suite, so the matcher's `lru_cache` held results
computed by the original code, and a mutated function was never called. Mutants 288, 293 and 299
of `_value_patterns` "survived" that run but fail the tests in a fresh process. The suite now
clears every module-level cache before each test (`tests/conftest.py`), and the run above was
started from scratch after that change. The earlier run's log is kept with the release evidence;
its survivor count is not used anywhere.

## Reproduce

```
pip install -e .[test,xcheck] mutmut==3.9.0
# setup.cfg: [mutmut] paths_to_mutate=src/ruleproof/matcher.py
mutmut run --max-children 4
mutmut results
```

With 4 workers the run takes about 90 minutes on a laptop.
