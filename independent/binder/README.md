# Independent binder (limitation L21, rule side)

A RuleProof PCC certificate states that the image of L(A) under a chain of character
transducers is included in L(A). `pcc-check` verifies whatever automaton A the file
contains. Nothing in the checker ties A to the Sigma rule named in the `meta` lines: the
binding is trusted (FORMAL_CONTRACT §5, item 3). This directory holds an independent
re-implementation of that binding. Run it on exported certificates to check it.

From the Sigma rule YAML alone, the binder computes L_v, the set of command lines on which
the rule holds under an assignment v of the rule's non-CommandLine atoms. It then decides, at
the character level, whether L_v equals L(A_cert) on the certificate's domain.

## Files

| File | Purpose |
|---|---|
| `fa.py` | Own automata library: charsets as code-point intervals, NFA, alphabet partition (common refinement), dense complete DFA, product, Moore minimisation, shortest-word BFS |
| `binder.py` | Sigma loader, condition parser, CommandLine atom compiler (wildcards, modifiers, regex), Kleene evaluation, direct reference matcher, domains |
| `certread.py` | Reads the class table and the NFA named as A in the claim (format from `pcc/driver.ml`) |
| `run_binder.py` | `--certs DIR --rules DIR --out FILE.jsonl`: one record per certificate |
| `tests/test_binder.py` | Unit tests with expected values from the specifications (23 tests) |

## Pipeline per certificate

1. **Load the rule.** The YAML is loaded strictly: duplicate keys are rejected, and
   multi-document files and collections are unsupported. Build a Boolean formula: a map is
   a conjunction, a list of maps is a disjunction, and a list of values is a disjunction
   (a conjunction with `all`). Each non-CommandLine value becomes an opaque atom, identified
   by its source text `"<key>: <repr(value)>"`, which is the format of the `atoms` field in
   the metadata. Each CommandLine value becomes a regular atom.
2. **Partition the alphabet.** Collect every charset used by the CommandLine atoms, plus the
   domain sets (BMP, JavaScript whitespace). Split [0, 0x10FFFF] into the coarsest symbols
   that no such charset distinguishes. Each atom gets a minimal DFA over these symbols. The
   language at the character level does not depend on the partition.
3. **One language per cube.** Rewrite the cube's atom ids as source texts. Evaluate the
   formula with strong Kleene logic (Kleene.v `eval3`): atoms the cube does not mention are
   *unknown*. This gives two DFAs, T (definitely true) and F (definitely false), and
   L_v = T. The claim that unmentioned atoms do not matter is checked as
   "T ∪ F covers the domain". If it fails, an exact fallback enumerates every assignment of
   the free atoms (up to 10) and compares their intersection with their union. A cube whose
   free atoms do matter is a MISMATCH.
4. **One language per group.** All cubes of the group must give the same language on the
   domain. The comparison is a product BFS with a shortest witness.
5. **Compare with A.** The joint alphabet is the pairs (binder symbol, certificate class)
   that share a code point. The binder side uses the class table from the certificate,
   checked to be a partition of [0, 0x10FFFF], as in `validate_classes`. A BFS runs over
   (binder DFA state, subset of A, domain state) and looks for the shortest word in the
   domain on which the two sides differ. The certificate side is determinised on the fly.
   It also reports whether the two sides agree on all of Σ*. They do not need to, since the
   claim is about the domain.
6. **Report the witness.** For a MISMATCH, the witness is reported as code points. It is
   re-evaluated with the direct matcher, which uses no automata (a DP glob matcher and
   Python `re.search`). This confirms the binder side.

Outcomes: `BOUND` (all checks pass), `MISMATCH` (with a witness and the failing check),
`UNSUPPORTED` (the construct is named), `ERROR` (timeout, memory, exception).

## Semantics implemented and their sources

| Topic | Choice | Source |
|---|---|---|
| Alphabet | Unicode code points [0, 0x10FFFF] | FORMAL_CONTRACT §1 |
| Domain `trimmed` | Non-empty words over the BMP (U+0000–U+D7FF, U+E000–U+FFFF), whose first and last characters are not whitespace in the sense of ECMAScript `String.prototype.trim` (WhiteSpace and LineTerminator: U+0009, U+000A, U+000B, U+000C, U+000D, U+0020, U+00A0, U+1680, U+2000–U+200A, U+2028, U+2029, U+202F, U+205F, U+3000, U+FEFF) | FORMAL_CONTRACT §1; manuscript Definition 4 ("in the sense of JavaScript's `trim`"); ECMA-262 |
| Domain `all` | BMP* | FORMAL_CONTRACT §1 |
| Wildcards | `*` matches any string of code points and `?` exactly one; the match is against the whole value. `\*`, `\?` and `\\` are escapes; a backslash before any other character, or at the end, is literal | semantics.md; Glob.v `gmatch`; pySigma `SigmaString` (same rule) |
| Case | Default case-insensitive. Literal c matches d iff fold(c) = fold(d), where fold is the single-code-point `casefold()`, else the single-code-point `lower()`, else the code point itself. No multi-character expansion. `cased` compares the original characters | semantics.md; CaseFold.v `cimatch`; limitations.md |
| contains / startswith / endswith | Add `*` at both ends / the end / the start, unless one is already there | semantics.md; Sigma spec |
| `all` | Conjunction of the values; the default is disjunction | semantics.md; Sigma spec |
| `windash` | Python `re` `\B[-/]\b` applied to each plain run between wildcards (Unicode `\b`). Each match becomes one of `-` `/` U+2013 U+2014 U+2015. More than 3 positions: UNSUPPORTED | semantics.md ("up to three dash positions ... pySigma's rule and five dash forms"); pySigma 2.4 `SigmaWindowsDashModifier` (max 3, else error) |
| `base64offset` | The three pySigma fragments of the UTF-8 bytes. They are matched with the default case folding, like every other string pattern. Values with wildcards or windash: UNSUPPORTED | semantics.md; pySigma `SigmaBase64OffsetModifier` |
| `re` | Python `re.search` with `re.ASCII`: `\s` = [ \t\n\r\f\v], `\d` = [0-9], `\w` = [A-Za-z0-9_]. Case-sensitive by default. `i` = ASCII-only case matching; `s` = DOTALL. `^`/`\A` hold at position 0; `$` at the end or before a final newline; `\Z` at the end only. Lazy quantifiers have the same language. Parsing uses Python's own `re._parser` | semantics.md ("Python regex search ... ASCII character classes and ASCII regex case matching"; "`$` is zero width at the end or before a final newline and `\Z` is strict end") |
| `re` unsupported | `m`, word boundaries, back-references, lookarounds, atomic groups, possessive quantifiers, comments, inline `x`/`L`/`u`, local flags other than `i`/`s`, repetition bounds > 200 | semantics.md |
| `null` on CommandLine | False: a command line is a present string | semantics.md (null matches missing or explicit null) |
| `exists` on CommandLine | `true` is true, `false` is false | semantics.md |
| Conditions | `and`, `or`, `not`, parentheses; `1 of`, `any of`, `all of` over `*` patterns or `them`; `them`, and patterns without a leading `_`, omit `_`-prefixed identifiers; a list of conditions is a disjunction; precedence not > and > or. `N of` with N > 1, upper-case keywords and pipes: UNSUPPORTED | semantics.md; Sigma spec |
| Keywords (fieldless values) | UNSUPPORTED, because they also range over CommandLine | semantics.md |
| Other modifiers on CommandLine (`wide`, `utf16*`, `base64`, `cidr`, comparisons, `fieldref`, `expand`, `neq`, ...) | UNSUPPORTED | — |
| Non-CommandLine atoms | Opaque Boolean variables, taking the cube's value by source text. Correlations between atoms on the same field are not used | FORMAL_CONTRACT §1 ("other atoms are arbitrary predicates") |
| Certificate language | {w : the class sequence of w under the class table is in L(A)} | task statement; `pcc/driver.ml` (`char_ctx` keeps every class of the table) |

### Differences between RuleProof's documents and the Sigma specification

These were implemented the RuleProof way.

- **windash.** The Sigma spec says "all possible permutations" of the five dash characters,
  with no position rule. RuleProof, like pySigma, expands only `\B[-/]\b` positions, at most 3.
- **Regex flavour.** The Sigma spec says PCRE with a restricted metacharacter set. RuleProof
  uses Python `re` with ASCII classes, and its `$` also matches before a final newline.
  The spec does not define Unicode behaviour for `\s\d\w` or for `i`.
- **Case-insensitivity.** The Sigma spec says "case-insensitive" without a Unicode model.
  RuleProof fixes a per-code-point fold, with no multi-character expansion.
- **Wildcard escaping.** The Sigma modifiers appendix says nothing about it. RuleProof's rule
  is pySigma's.
- **`N of` (N > 1) and upper-case operators.** RuleProof leaves them unsupported.
- **Greenery.** It was not used. Its `\s\d\w` are ASCII too, but the binder relies on Python's
  own regex parser, so the regex syntax accepted is exactly Python's.

## Independence statement

**Read:**

- `pcc/driver.ml` (the checker's parser);
- `docs/infinity/FORMAL_CONTRACT.md` §1 and §5;
- `docs/concepts/semantics.md`, `support-matrix.md` and `limitations.md`;
- `formal/theories/Glob.v`, `CaseFold.v`, `Kleene.v` (first 80 lines) and `Events.v` (first
  120 lines);
- greps of `docs/` for the definition of "trimmed": the manuscript's Definition 4 and
  `robustness-hardening.md`;
- the Sigma modifiers appendix (GitHub `sigma-specification`);
- the pySigma 2.4 sources for `SigmaString` escaping, `windash`, `base64offset` and
  `contains`, from the third-party package in the scratch venv;
- the exported certificates and their JSON metadata.

**Not read:** anything under `src/ruleproof/`, `experiments/infinity/certify.py`,
`exp_certify.py`, `export_certs.py`, `least_match.py`, or `experiments/robustness/`. No
`ruleproof` module is imported. The code shares nothing with the producer: the automata
library, the fold tables (computed from Python's `unicodedata`), the regex-to-NFA translation
with anchor contexts, and the condition parser were all written here.

**Unicode.** The fold depends on the Python Unicode database. The version used is recorded
in each output record (`binder.unicode`; 15.1.0 here). A different database can change
fold classes.

## Usage

```
nice -n 19 python3 run_binder.py --certs DIR --rules DIR --out out.jsonl [--timeout 1800] [--resume]
python3 -m pytest independent/binder/tests
```

Memory is capped with `RLIMIT_AS` (default 1.9 GB, `--mem-gb`). Each record carries:

- the outcome and the failing checks;
- the witness: code points, `U+` form, text, which side accepts it, and the direct matcher's verdict;
- whether the two sides are equal on all of Σ* (and a witness if not);
- partition and DFA sizes;
- timings.
