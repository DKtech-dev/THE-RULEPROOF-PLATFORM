# sigmaoracle — design, interpretation choices and proofs

`sigmaoracle` is an independent reference oracle for the `scalar-v1` semantics of Sigma
detection rules described in `docs/concepts/semantics.md` (the normative text).  It was
written without reading, importing or running any RuleProof code, tests or experiments.
Sources consulted: `docs/concepts/semantics.md`, `docs/concepts/support-matrix.md`, the public
Sigma rules specification and modifier appendix (sigmahq.io), and the pinned SigmaHQ rules
(only as test inputs and to confirm known encodings).  pySigma's source was **not** read;
where semantics.md defers to "pySigma behaviour" that it does not spell out, the oracle
abstains (see §4).

Guiding rule: **abstain rather than guess.**  Every verdict is one of `sat` (with a witness
event that the concrete matcher has re-checked), `unsat` (exact refutation under the model
below), `unknown` (solver gave up, ambiguity, witness rejected, engine disagreement, code
point transfer failed), or `unsupported` (outside the domain; `kind` = unsupported |
malformed | budget).

## 0. Usage

```
cd independent/oracle
PY=python    # an environment with z3-solver, cvc5, ruamel.yaml and pytest
$PY -m sigmaoracle sat A.yml --json [--engine z3|cvc5|enum|z3,cvc5|all] [--timeout 5]
$PY -m sigmaoracle relation A.yml B.yml --json [--engine ...] [--timeout 5]
$PY -m sigmaoracle match A.yml event.json [--json]          # true / false / null
$PY -m pytest tests                                          # ~2 min
$PY run_corpus.py /path/to/sigma/rules corpus-sat.json --engine z3 --timeout 5 --procs 2
```

`relation` JSON: `status` (`same-logsource` | `logsource-differs` | `unsupported`),
`logsource.identical`, `directions.{sat_A, sat_B, A_and_not_B, B_and_not_A, A_and_B}` each
with `status`, `witness`, `reasons`, `per_engine` (status, witness, reasons, `time_s`,
solver version), `detection_relation` (equivalent / A_strictly_narrower_than_B /
B_strictly_narrower_than_A / incomparable / one-sided subset / unknown), `relation`
(= detection_relation only when logsources are identical), `overlap`, `timings`, `meta`
(engines, timeout, Python and Unicode versions).

## 1. Architecture

| Module | Role | Shared by |
|---|---|---|
| `yamlload.py` | ruamel.yaml *event stream* parser; own YAML 1.1 plain-scalar typing | all |
| `rule.py`, `condition.py`, `wildcard.py`, `model.py` | rule → Boolean formula over atoms (modifier expansion, condition parsing) | all |
| `casefold.py` | per-code-point fold table and case classes | all |
| `matcher.py` | concrete evaluation: Python `re` fullmatch on folded text for wildcards, `re.search` for regex, `Decimal` for numbers, `ipaddress` for CIDR | witness checks |
| `ir.py`, `regexfrag.py`, `numeric.py`, `smt.py` | exact regular-language IR per atom, SMT encoding, Z3 / cvc5 back ends | SMT path |
| `enumerate.py` | solver-free decision procedure for the wildcard fragment (NFA configuration BFS) | enum path |
| `decide.py`, `__main__.py` | queries, engine combination, CLI | — |

The three semantic implementations of wildcard matching are deliberately different: the
matcher translates the folded pattern to a Python regex; the SMT path builds a regular
language over code points (case classes, or folded literals); the enumerator steps an NFA
with per-character fold tests.  **Single point of failure:** YAML typing, modifier
expansion and condition parsing (`rule.py`) are shared by all three paths, so an error there
would not be caught by cross-engine agreement.  They are covered by hand-written tests with
values from the specification and the corpus (e.g. the `base64offset` fragments of
`http://` from the Sigma appendix and the hand-written UTF‑16LE fragments of
`::FromBase64String` in a SigmaHQ rule are reproduced exactly).

## 2. Event model (scalar-v1, oracle reading)

* An event is a finite map from exact (case-sensitive) field names to `null` or a string.
  The model is open: events may carry any other fields.
* JSON events (`match` CLI): strings and `null` as is; booleans → `true`/`false`; JSON
  integers → `str(int)`; non-integer or non-finite numbers, arrays, objects → rejected
  (undecided).  Duplicate keys are rejected.
* Witness strings never contain surrogate code points (U+D800–DFFF): if a solver model
  contains one, the query is re-solved with surrogates excluded.  UNSAT answers are over a
  superset domain (surrogates allowed), so they remain sound for the scalar-value domain.

## 3. YAML layer

* File ≤ 1,000,000 bytes, strict UTF‑8, exactly one YAML document (multi-document
  collections and `action:` documents → unsupported; semantics.md says RuleProof merges
  them like pySigma — the oracle does not implement merging).
* Aliases, anchors, explicit tags, duplicate keys → rejected.  Non-string mapping keys →
  unsupported.
* Quoted and block scalars are strings.  Plain scalars are typed by transcriptions of
  PyYAML's YAML 1.1 `SafeLoader` implicit resolvers (including the first-character trigger
  sets), then restricted:

| YAML 1.1 reading | Oracle value |
|---|---|
| null (`~`, `null`, `Null`, `NULL`, empty) | null |
| bool, spelled exactly `true` / `false` | boolean |
| any other YAML 1.1 bool (`yes`, `No`, `on`, `True`, `TRUE`, …) | **ambiguous** |
| int spelled `-?(0|[1-9][0-9]*)`, not `-0` | integer (text `str(int)`) |
| any other int (`010`, `+5`, `-0`, `0x1F`, `0b1`, `1_000`, `1:30`) | **ambiguous** |
| float spelled `-?(0|[1-9][0-9]*)\.[0-9]+` whose YAML 1.1 float `repr` has the same decimal value | decimal |
| other float spellings (`.5`, `1.`, `1.0e+3`, `.inf`, …) or decimals the float rounds (`12345678901234567890.5`) | **ambiguous** |
| timestamp, `=`, `<<` | **ambiguous** |
| string, and YAML 1.2 core would read a non-string: all-ASCII-digit spellings (`00000429`, `09`) | string (semantics.md's explicit rule) |
| string, YAML 1.2 reads a non-string otherwise (`1e3`, `0o17`, `-09`) | **ambiguous** |
| string otherwise | string |

  Any predicate that uses an ambiguous value is unsupported.  A decimal value is exact in
  comparisons; in string matching it is used only if `repr(float(text)) == text` (so `1.50`
  is unsupported in string matching, `1.5` is the text `1.5`).
* Assumption: ruamel.yaml's scanner produces the same scalar *text* and style as PyYAML for
  every rule in scope (differences could arise in exotic escapes or tab handling; not
  verified exhaustively).

## 4. Rule structure and modifiers

**Detection.** `detection` must be a map with `condition` (string or non-empty list of
strings → disjunction).  `timeframe` → unsupported.  Top-level `correlation`/`filter`
→ unsupported.  A search is a non-empty map (conjunction of items) or a non-empty list
whose elements are non-empty maps (conjunction) or scalar keywords (disjunction of all
elements).  A scalar search, empty search, nested lists/maps as values → unsupported.
Searches not referenced by the condition do not affect the formula; if they are themselves
unsupported a note is recorded.

**Values.** A list value is a disjunction (conjunction with `all`).  `null` alone (no
modifiers) matches a missing key or explicit null.  `null` inside a list → unsupported (the
Sigma specification forbids it).  `all` on a non-list value → unsupported (the Sigma
appendix forbids single-item `all`).  Integers, booleans and admissible decimals are
compared as their text; string-transforming modifiers (anything other than `cased`/`all`)
on non-string values → unsupported.

**Wildcards.** `*` = any (possibly empty) code point sequence, `?` = exactly one code point;
`\*`, `\?`, `\\` escape; a backslash before any other character or at the end is a literal
backslash.  Whole-value match.

**Case.** Default comparison: v matches p iff `fold(v)` matches `fold(p)` case-sensitively,
where `fold` maps each code point to its single-code-point `casefold()`, else its
single-code-point `lower()`, else itself (length preserving; table from the running
Python's Unicode database, Python 3.13 / Unicode 15.1.0; recorded in every JSON output).
The fold map is idempotent and no case class contains a code point above 0x2FFFF (checked
at development time).  `cased` compares the original code points.

**Modifiers** must be lower case, not repeated, and drawn from the supported set below;
`m`/`multiline`, `utf16`, `neq`, `fieldref`, `expand`, time parts and unknown modifiers →
unsupported.  String modifiers are applied left to right:

| Modifier | Oracle interpretation |
|---|---|
| `contains` / `startswith` / `endswith` | add `*` at both / right / left end (not doubled). At most one of the three. |
| `cased` | case-sensitive comparison of the final patterns |
| `all` | conjunction of the list values; each value's expansion alternatives stay a disjunction |
| `windash` | on each maximal run of literal symbols, every position selected by Python `re.finditer(r"\B[-/]\b", run)` (Unicode `str` semantics) becomes a one-code-point class {`-`, `/`, U+2013, U+2014, U+2015}. More than 8 positions → unsupported (budget). **Note:** semantics.md says RuleProof expands up to three positions; the oracle answers up to 8 (the class encoding is exact, no blow-up). |
| `wide` / `utf16le`, `utf16be` | input must be a pure literal, ASCII, without `*`, `?`, `\`; text = `s.encode('utf-16le' / 'utf-16be').decode('utf-8')` |
| `utf16` (BOM) | unsupported (how pySigma represents the BOM as text was not determinable from the specification) |
| `base64` | same input restriction; `b64encode(s.encode('utf-8'))` |
| `base64offset` | same input restriction; the three fragments `b64encode(i*b' ' + b)[start[i]:end[(len(b)+i)%3]]` with start (0,2,3), end (None,-3,-2) |
| `windash` combined with any encoding | unsupported |
| `re` (+ `i`/`ignorecase`, `s`/`dotall`, optionally `all`) | `re.search(value, v, re.ASCII | [re.I] | [re.S])` over the admitted fragment (§6) |
| `cidr` (alone) | strict IPv4 network (`ipaddress.IPv4Network(strict=True)`; host bits set or IPv6 → unsupported); matches canonical dotted-decimal strings (octets `0` or `[1-9][0-9]{0,2}` ≤ 255, no other characters) inside the network |
| `lt` `lte` `gt` `gte` (alone) | bound must be a YAML integer or admissible decimal (exact `Decimal` of the spelling, ≤ 512 digits, |exponent| ≤ 1000); see §5 |
| `exists` (alone) | value must be boolean `true`/`false`; `true` = key present (even if null), `false` = key missing |

Restricting encoding inputs to ASCII literals without `*?\` is a deliberate abstention: for
those inputs `bytes(value)` is unambiguous (UTF‑8 = ASCII, no escape characters), so the
result does not depend on pySigma internals that semantics.md does not specify.

**Keywords.** A keyword string k is the pattern `*k*` (wildcards inside k keep their
meaning; always case-insensitive).  It holds iff *some* non-null field value of the event
matches.  A negated keyword therefore excludes the pattern from every field.

**Conditions.** Own recursive-descent parser: precedence `or` < `and` < `not` <
`1 of`/`any of`/`all of` < parentheses.  Tokens are `(`, `)`, lower-case keywords
`and or not of them all any`, `1`, and identifiers/patterns over `[A-Za-z0-9_*]`.
Upper-case keywords, `N of` with N ≠ 1, pipes, `count`, `near`, other characters, bare
wildcard identifiers outside `of`, unresolved identifiers and patterns matching nothing →
unsupported/malformed.  `them` and patterns that do not start with `_` omit identifiers
that start with `_`.  `1 of`/`any of` = disjunction, `all of` = conjunction.

**Logsource.** Two rules have the same logsource iff their loaded `logsource` maps are
equal (typed values, order-insensitive).  `relation` always computes the detection-only
result; if the logsources differ, `status` is `logsource-differs` and `relation` is null
while `detection_relation` still reports the detection-only relation.

## 5. Numbers in event values

The specification fixes exact decimal comparison and "non-numeric strings satisfy no
positive comparison", but not the event-side grammar of a numeric string.  The oracle splits
strings into three classes:

* **C** canonical: `-?(0|[1-9][0-9]*)(\.[0-9]+)?` (ASCII digits).  Compared exactly.
* **U** ambiguous: not in C, and containing a Unicode `Nd` digit or a case variant of `inf`
  or `nan` (e.g. `+5`, `05`, `1e3`, `.5`, `5.`, ` 5`, `0x10`, `NaN`, Arabic-Indic digits).
  The matcher returns *undecided*.
* **N** everything else (no digit at all, no inf/nan): not a number, comparison false.

SMT: in C the comparison language is an exact regular language (digit-wise construction in
`numeric.py`, validated against `Decimal` by property tests).  In U the comparison is
over-approximated: per field one unknown "is a number" Boolean and one unknown real `y_f`
are introduced, and every comparison on that field reads `isnum_f ∧ y_f op bound`.  This
covers every interpretation that gives each ambiguous spelling one consistent value or none
(+/-infinity behaves like a large real for finitely many bounds; NaN like "not a number").
Queries first exclude U values (witness search); if that is UNSAT, the over-approximation
is solved: UNSAT → `unsat`; SAT → `unknown` ("only witnesses use ambiguous number
spellings").  A negated comparison is true on N strings, null and missing fields (it is the
negation of a false atom).

## 6. Regular expressions

Python's own parser (`re._parser`) produces the syntax tree, so the syntax is exactly
Python's; the oracle re-implements the semantics of each admitted node:

* literals, `.` (all code points but `\n`, or all with `s`), classes with ranges, negation
  and `\d \D \w \W \s \S` in ASCII meaning (`\d`=[0-9], `\w`=[0-9A-Za-z_],
  `\s`=[\t\n\v\f\r ]), alternation, capturing/non-capturing groups without inline flags,
  greedy and lazy `* + ? {m,n}` with counters ≤ 1000;
* `i`: with `re.ASCII`, code point c matches a set S iff `ascii_lower(c) ∈ ascii_lower(S)`
  (only A–Z/a–z are case-equivalent; validated exhaustively per class against `re` on all
  code points < 0x3000 and a stride sample above);
* anchors `^`/`\A` (start), `$` (end or before a final `\n`), `\Z` (end), handled by
  normalising each sub-expression into a set of *forms* (start-anchored?, anchor-free core,
  end-anchor ∈ {none, `$`, `\Z`}); concatenation is defined only when anchors sit at the
  ends of the consuming content; a form denotes `Σ*?·core·(Σ* | ε | ε∪"\n")`; the regex
  language is the union of its forms (≤ 64 forms).
* Unsupported: inline flags, `m`, word boundaries, lookarounds, backreferences, conditional
  groups, atomic groups, possessive quantifiers, anchors inside quantified groups or in
  non-edge positions, counters > 1000, IR > 20,000 nodes.

Search semantics is exact for this fragment because backtracking search succeeds iff some
substring with the anchor constraints is in the language (laziness changes only which match
is found).  The translation is property-tested against `re.search` (400 random
fragment regexes × random strings, with all flag combinations).

## 7. SMT encoding

Per field f referenced by either rule: `pres_f`, `null_f` (with `null_f → pres_f`), and a
string `val_f`.  Plus K anonymous fields, K = number of distinct keyword atoms in the
query (enough: in any satisfying event keep the named fields and, for each keyword atom
that is true, one field witnessing it; removing other fields cannot make a false keyword
atom true or change a named-field atom, so the reduced event satisfies the same atoms).

Atoms: `null` ↦ `¬pres ∨ null`; `exists:b` ↦ `pres` / `¬pres`; other value atoms ↦
`pres ∧ ¬null ∧ val ∈ L` with L from `ir.py`; keyword ↦ disjunction over all named and
anonymous fields.  Exact rewrites used for performance (each is a propositional identity
given `ok_f := pres_f ∧ ¬null_f`; they apply only to wildcard/regex/CIDR memberships of a
named field, never to numeric atoms):
* OR: `∨ᵢ (ok_f ∧ v_f ∈ Lᵢ) ≡ ok_f ∧ v_f ∈ ∪ᵢ Lᵢ`; keyword atoms in one OR become one union
  per field;
* AND with at least one positive membership on f:
  `∧ᵢ(ok_f ∧ v_f∈Pᵢ) ∧ ∧ⱼ¬(ok_f ∧ v_f∈Nⱼ) ≡ ok_f ∧ v_f ∈ ∩ᵢPᵢ ∩ ∩ⱼ comp(Nⱼ)`;
* AND with only negative memberships on f: `∧ⱼ¬(ok_f ∧ v_f∈Nⱼ) ≡ ¬ok_f ∨ v_f ∉ ∪ⱼNⱼ`;
* unions whose members all begin (end) with Σ* are factored as Σ*·(∪) (·Σ*).
(z3 decides one intersection membership far faster than several memberships of one
variable.)

**Branch phase.** `solve` first converts the query to negation normal form and lazily
enumerates its DNF disjuncts (at most 64).  Each disjunct is solved on its own with a quarter
of the per-query time, within 60 % of it in total.  A verified `sat` disjunct is a `sat`
answer for the query (the query is the disjunction).  If the DNF was enumerated completely
and every disjunct is `unsat`, the query is `unsat`.  Otherwise the whole query is solved
with the remaining time.  Both paths are property-tested separately (`branch_phase=False`).

**Case folding.** Two exact encodings:
1. *class encoding*: each case-insensitive literal c becomes the class {d : fold(d) =
   fold(c)} (e.g. `k` ↦ {k, K, U+212A}).  Used for fields that also carry `cased`, `re`,
   `cidr` or numeric predicates.
2. *folded encoding* (default for fields whose value predicates are all case-insensitive
   wildcard/keyword atoms): `val_f` stands for w = fold(v) and literals become fold(c).
   Every predicate on f depends on v only through fold(v), so SAT over w ⇔ SAT over v,
   provided w ranges over images of fold.  The encoding does not restrict w (a superset, so
   UNSAT is sound); a model w is turned into a value by replacing each code point x with
   fold(x) ≠ x by a fresh fold-fixed code point z that equals no folded literal of f
   (x already fails every literal test because all folded literals are fold-fixed, so the
   replacement preserves every predicate), after which fold(w) = w.
Both encodings are property-tested against each other and against the enumerator.

**Code point limit.** SMT-LIB strings range over code points 0..0x2FFFF; Unicode goes to
0x10FFFF.  `unsat` over the smaller alphabet transfers to all events if every membership
profile — the vector of memberships in every character set that occurs in the query's
languages — realised by a code point above 0x2FFFF is also realised at or below 0x2FFFF
(substituting such a code point position-wise preserves membership in every language built
from those sets, by induction over the IR).  `smt.cp_check` decides this by a sweep over the
interval boundaries of all sets.  If it fails (e.g. a pattern containing U+30000), an
`unsat` answer is downgraded to `unknown`.  Literals above 0x2FFFF are encoded as the empty
language (so SAT answers never rely on them).

**Engines.** `z3` (default) and `cvc5` share the encoding; `--engine all` also runs the
enumerator.  Combination: any `sat`+`unsat` mix → `unknown` with `ENGINE DISAGREEMENT`;
otherwise a decided status wins over unknown/unsupported.  Every `sat` witness is
re-checked by `matcher.match_formula`; rejection → `unknown`.  Each query has a wall-clock
deadline (`--timeout`, default 5 s, shared by the retries of one query).

## 8. Enumerator and its small-model theorem

**Fragment.** Atoms: wildcard matches (literal, `?`, `*`; `cased` or default fold; field or
keyword), `null`, `exists`; arbitrary Boolean structure.  Windash classes, regex, CIDR and
numeric atoms → unsupported.

**Setting.** Fix a field f and the finite list of patterns p₁..p_k evaluated on f's value
(f's own wildcard atoms plus all keyword patterns).  A *letter test* is `x = c` (cased
literal c) or `fold(x) = fold(c)` (case-insensitive literal c).  The *profile* of a code
point is the vector of its letter-test results.  Let fixed(p) be the number of non-`*`
symbols of p, P = Σᵢ fixed(pᵢ), r = the longest run of consecutive `?` symbols in any pᵢ,
t = r + 1, and n = P + (P + 1)·t.  Let A contain one representative of every profile realised
by a code point, including a *fresh* code point z failing every letter test (all profiles
except z's are realised by literal code points or members of their case classes, so A is
computable).

**Theorem.** For every string v there is v′ ∈ A* with |v′| ≤ n such that for every i,
pᵢ matches v′ iff pᵢ matches v.

**Proof.** (1) *Alphabet.* Wildcard matching depends on a code point only through its
letter tests (`?`/`*` accept anything; a literal symbol accepts exactly the code points
passing its test), so replacing each code point of v by its profile representative preserves
every match and non-match.  Now v ∈ A*.
(2) *Pinning.* For each matching pattern choose one embedding (assignment of v's positions
to its symbols).  A position is *pinned* if some chosen embedding covers it with a literal
or `?`.  At most P positions are pinned; the others form at most P + 1 maximal unpinned
stretches, each covered in every chosen embedding only by `*` symbols.
(3) *Recolouring.* Replace every unpinned position by z.  Matching patterns still match (a
`*` accepts anything).  A non-matching p cannot start matching: in an embedding of p into
the new string each z is covered by `?` or `*` (z fails every literal test), and those
symbols accept the original code points as well, giving an embedding into v.
(4) *Shortening.* Let a stretch have length L > t; replace it by zᵗ.  Matching patterns keep
matching (the stretch was covered by consecutive `*` symbols only — a fixed symbol between
them would pin a position — so one `*` absorbs the new length).  Suppose a non-matching p
matched the new string.  The symbols of p covering the zᵗ block form a contiguous range
containing only `?` and `*` (z fails literal tests).  If the range contained no `*`, it
would be t consecutive `?` symbols, impossible since t > r.  So it contains a `*`; let it
contain k `?` symbols (k ≤ t < L).  Keep the embedding outside the block; inside, let the k
`?` cover k code points of the original stretch in order and give the remaining L − k code
points to one `*` of the range (the other `*` keep their in-block share or 0).  This is an
embedding of p into the string with the stretch restored — contradiction.  Repeating (4)
for every stretch gives |v′| ≤ P + (P + 1)·t = n. ∎

**Global small model.** Atoms on different fields are independent, except keyword atoms,
which are disjunctions over fields.  The realisable atom valuations are therefore exactly
the combinations of one realisable per-field vector per named field (states: absent, null,
or a string vector from the theorem) and the OR of at most K anonymous-field keyword vectors
(K = number of keyword atoms, by the argument in §7).  The enumerator computes all of these
and evaluates the formula on each combination.

**Implementation.** Breadth-first exploration of strings over A up to length n, stepping
all k pattern NFAs in parallel; prefixes reaching an already seen configuration vector are
pruned (equal configurations have equal futures, so the set of vectors reached within length
n is unchanged).  Budgets: 2,000,000 NFA symbol-steps and 30 s per query, 2,000,000
valuation combinations; exceeding any → `unsupported` (kind budget).  Every witness is
re-checked by the matcher.

## 9. Tests

`tests/` (pytest): YAML typing and rejection; condition grammar, precedence, underscore rule,
unsupported conditions; modifier expansion (escapes, windash positions, base64/base64offset
known values, UTF‑16); 23 unsupported constructs; hand-proved relations (each with its proof
in a comment) on z3, cvc5 and the enumerator — containment, case folding (Kelvin sign,
length-preserving ß), `?` lengths, keywords vs fields, null vs exists, windash = explicit
list, numeric bounds and ambiguity, CIDR, regex `$` before final newline, ASCII `re|i` vs
Unicode fold, regex search, the code-point limit abstention, logsource handling; exhaustive
per-class regex semantics vs `re`; random-regex translation vs `re.search`; numeric and CIDR
languages vs `Decimal`/`ipaddress`; solver IR membership vs the matcher on both solvers;
hypothesis properties: z3 vs enumerator (250 random rule pairs × 3 queries), cvc5 vs
enumerator (80), folded vs class encoding × branch phase on/off × z3/cvc5 vs enumerator
(200); brute-force UNSAT soundness for regex/CIDR/numeric/cased/windash/exists atoms
(50 random rule pairs × 2 queries × 2 solvers × 2 paths: if any event over a fixed pool of
20 values per field satisfies the query per the matcher, no configuration may answer
`unsat`).

## 10. Not implemented (abstains)

Rule collections / `action:` merging; correlation and filter rules; `timeframe`, pipes,
`count`, `near`, `N of` (N ≠ 1), upper-case condition keywords; scalar searches, empty
searches, `null` in lists, nested values, field-less modifier keys; `neq`, `fieldref`,
`expand`, time-part modifiers, `utf16`, regex `m` and inline flags, word boundaries,
lookarounds, backreferences, atomic/possessive constructs; IPv6 and non-strict CIDR;
encodings of non-ASCII or wildcard/escape-bearing input; windash with encodings or > 8 dash
positions; string modifiers on numeric/boolean values; YAML-ambiguous plain scalars;
explicit YAML tags; the `indexed-values-v1` profile; threat profiles, capability bounds,
certificates; JSON events with non-integer numbers, arrays or objects.

## 11. Known gaps and failure modes

* Shared front end (§1): a modifier-expansion or condition-parsing bug would affect all
  engines alike.
* `re._parser` is a private CPython module; the admitted fragment's meaning is
  re-implemented and tested, but a CPython parser change could alter what is admitted.
* The Unicode fold table follows the running Python's Unicode version; RuleProof may use a
  different version (record `meta.unicode`).
* YAML text-level parity between ruamel.yaml and PyYAML is assumed, not proven.
* The event-side number grammar (§5) is the oracle's own conservative choice.  Because every
  string containing a digit is "ambiguous" unless canonical, a query that needs a value which
  both satisfies a comparison-related constraint and contains letters (e.g. `0x40` against a
  `lt` bound) ends as `unknown`, by design.
* Windash beyond three positions and `any of` are answered although semantics.md describes
  RuleProof limits/keywords differently in places; compare support, not only verdicts.
* Solver `unknown`s (timeouts) are reported, never converted.  z3 does not always honour its
  timeout inside regex preprocessing; the corpus runner adds a hard wall-clock guard.
