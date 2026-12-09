# RuleProof reference semantics for Sigma

A result describes detection logic under the semantics below. Field mapping, source routing,
external filters, aggregation, correlation, and backend query behavior require separate validation.
The Sigma specification defines the rule format and standardized modifiers. RuleProof fixes a
specific event and string model wherever backend interpretations can differ.
[Sigma rules specification](https://sigmahq.io/sigma-specification/specification/sigma-rules-specification.html)
[Sigma modifiers specification](https://sigmahq.io/sigma-specification/specification/sigma-appendix-modifiers.html)

## Events and inputs for scalar-v1

An event is a finite, flat map with exact field names. A field can be absent, present with null,
or present with a string. Finite numbers and booleans are projected to text, with `true` and
`false` for booleans. JSONL decimal numbers and YAML decimal rule values are read as decimal
values without rounding. Python API floats use their shortest decimal representation.
To preserve the decimal spelling of a bound through the Python API, use `Decimal` or a string.
Arrays, nested event objects, and non-finite numeric objects are outside this reference domain.
JSONL replay rejects duplicate object keys.

A rule value of `null` matches a missing key or an explicit null. `exists: true` matches any
present key, including one holding null. `exists: false` matches a missing key. Other predicates
require a non-null value. Rule files use UTF-8, a 1,000,000-byte limit, and duplicate-key and alias
rejection.

Plain (unquoted) YAML scalars are read once by RuleProof and compared with the reading of
PyYAML's YAML 1.1 `SafeLoader`, which pySigma uses to build deployed queries. Implicit booleans
are `true` and `false`. Implicit integers are decimal without a leading zero, or carry an explicit
base prefix. Decimals have ASCII digits, an optional sign, an optional point and an optional
exponent, without a leading zero. A leading-zero spelling such as `00000429` is a string, as in
YAML 1.1. When the two readings differ, the value loads as a `YamlAmbiguity`. Examples are `010`
(octal 8 in YAML 1.1), `1_000`, `1:30`, `yes`, `1e3` (a string in YAML 1.1), `0o17`, and a decimal
that YAML 1.1 rounds to a different float. The value keeps its spelling through a YAML round
trip. Every predicate using it is unsupported, and the matcher is undecided on it. A decimal
with the same value and a different YAML 1.1 spelling, such as `1.50`, is exact in comparisons
and unsupported in string matching. A malformed rule or an unsupported document yields an
explicit diagnostic.

## indexed-values-v1

Select this profile with `--semantic-profile indexed-values-v1`. A field may hold a scalar
or a flat array of scalars. Null array elements are ignored. A missing key, explicit null,
empty array, and all-null array are unvalued. An empty string is a value. `exists` tests
whether the field has a value, and `null` matches an unvalued field.

Every string, regex, CIDR and numeric predicate is existential over the field's values.
Separate predicates on the same field can use different elements. This includes `all`.
A negated predicate excludes every element in that field. Keywords range over all values
of all fields. Unrecognized values are undecided. Nested objects and arrays have no
interpretation in this profile.

In each Boolean conjunction, all negative value predicates constrain every element.
One independently selected value per positive predicate suffices. When presence is
the only positive requirement, a single value satisfying the negative predicates suffices.
This bounds the witness size without a fixed bound on input array sizes. An unresolved
numeric/text intersection on any required element remains unknown unless another
contradiction refutes the conjunction.

Check, diff, subsumption, exclusion suppression, repair verification and replay use the
selected profile. Threat catalogues and bounds currently apply only to `scalar-v1`.
Cross-field references remain unsupported. The pySigma SQLite adapter accepts `scalar-v1`.
The indexed profile shares existential and presence behavior with some keyword mappings.
A backend guarantee requires its actual mapping, pipeline, collation and query behavior.
[Elasticsearch arrays](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/array)
[Elasticsearch exists query](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-exists-query)

## Strings and modifiers

`*` matches zero or more code points and `?` matches one. `\*`, `\?` and `\\` escape the
corresponding character. A backslash before other characters is literal. Patterns are matched
against the whole value. Default case equivalence maps each code point to its single-code-point
`casefold()` result, falling back to its single-code-point `lower()` result and then to itself.
This preserves length. `cased` uses the original characters.

| Modifier | Supported interpretation |
|---|---|
| `contains`, `startswith`, `endswith` | Ordered transformations adding wildcard tokens at the relevant ends |
| `all` | Conjunction of values from a value list. The default is disjunction |
| `cased` | Case-sensitive wildcard comparison |
| `windash` | Expand up to three dash positions per literal value using pySigma's `\B[-/]\b` rule and five dash forms |
| `wide`, `utf16le`, `utf16be`, `utf16` | pySigma-style UTF-16 encoded text on encodable literals. Encoding symbolic dash expansions is unsupported |
| `base64`, `base64offset` | Base64 text or the three alignment-independent fragments. Wildcard and symbolic input is unsupported |
| `re` with `i` or `s` | Python regex search over the admitted regular fragment, with ASCII character classes and ASCII regex case matching |
| `cidr` | Canonical IPv4 dotted-decimal strings in the network |
| `lt`, `lte`, `gt`, `gte` | Exact order comparison of finite decimal values. Bounds admit up to 512 significant digits and an absolute decimal scale of 1,000. Nonnumeric strings satisfy no positive comparison |
| `exists` | Key presence tested with a Boolean rule value |

The compiler rejects ambiguous modifier combinations and unsupported modifiers, including
`neq`, `fieldref`, `expand`, timestamp-parts and multiline flag `m`. Regex backreferences,
lookarounds, word boundaries, comments, atomic groups, possessive quantifiers and alternate
character-class modes are outside the admitted fragment. Regex repetition and automaton sizes
are bounded. `$` is zero width at the end or before a final newline and `\Z` is strict end.
IPv6, fieldless modifier keys, empty searches and nested detection values are unsupported.
String modifiers (`contains`, `startswith`, `endswith`, `windash`, the encodings and `cased`) on
an unquoted number or Boolean are unsupported: pySigma rejects them with a type error, so such a
rule does not deploy; quote the value to match its text. For the same reason a comparison
(`lt`, `lte`, `gt`, `gte`) on a quoted string is unsupported: write the bound unquoted.

Pure numeric conjunctions are decided with exact rational interval bounds. A conjunction that
also restricts the spelling of the value is decided exactly when a positive constraint is a
literal or a list of literals (a literal fixes the numeric reading of every text it admits, since
case folding never maps a character into or out of the numeric alphabet), or when a positive
comparison meets a positive pattern with a character no numeral contains. Otherwise a witness is
searched among plain spellings of small numerals in the feasible interval (`5`, `5.0`, `+5`).
An unresolved lexical/numeric intersection yields `UNKNOWN`. Numeric witness values are plain
decimals (`9.5`, `-0.05`), never exponent spellings such as `95e-1`, whose numeric reading the
Sigma specification does not fix.

## Searches and conditions

A file with collection actions (`action: global`, `reset`, `repeat`) is expanded exactly as
pySigma's `SigmaCollection` does: a global document is merged into each following rule and
its values win on conflicts, `repeat` merges into the previous document, and `reset` clears
the global document. Unknown actions are an error.


A map is a conjunction of items. A list joins its maps and keyword strings by disjunction.
Each keyword matches when some non-null field value contains the pattern. Different keywords
can be satisfied in different fields. A negated keyword excludes its pattern from every field.
An ordinary field name such as `_keyword_1` retains its normal meaning.

Conditions support `and`, `or`, `not`, parentheses, `1 of`, `any of` and `all of` with `*`
identifier patterns or `them`. Keywords must be lower case, and `N of` with N > 1 is
unsupported: the specification defines neither and pySigma rejects both. `them` and patterns without a leading underscore omit
underscore-prefixed identifiers. Condition lists are disjunctions. Oversized quantified
expansions, unresolved identifiers, timeframes and pipes surface as errors.

The shadow replaces each maximal negated subterm in positive context with true after removing
adjacent pairs of negations. Exclusion analysis leaves nested mixed-polarity subterms
undetermined. A branch is attributed to a suppressed event only if its excluded predicate and
the positive guard of its path both match. This allows multiple active filters to contribute
to one suppression.

## Results and assurance

- `UNSAT` records an exact refutation under this model. An opaque predicate can be bypassed
  only when a contradiction holds independently of its value.
- `SAT` at an analysis boundary requires an independently replayed event. Branch and
  capability findings also replay the branch guard and the selected profile constraints.
- `UNKNOWN` records unsupported or incomplete analysis, a rejected or undecidable replay, or
  resource exhaustion. A clean CLI run requires completion. Exit 3 and SARIF `RP004` mark
  undetermined analyses.
- Diff and subsumption compare rules within the same declared logsource. The comparison uses
  every logsource key except `definition` (documentation). `category`, `product` and `service`
  must be strings; other keys are custom attributes, may hold any YAML value (for example a
  `references` list) and are compared by equality. Repair additionally
  proves that every edited exclusion stays within its original matches and that the rule
  loses no detection. A newly detected event must replay successfully before the repair is
  accepted.

## Threat profiles and capability claims

A profile defines four levels, `FREE`, `UNPRIV`, `PRIV` and `FORGE`, in two sections that
support different claims.

- `levels` is a **catalogue** of curated, realistic values, such as known-abusable system
  binaries and typical user-writable paths. It can be incomplete. A catalogue query only
  produces witnesses.
- `bounds` is a **capability bound**. It over-approximates every event whose malicious content
  an attacker at that level controls, under assumptions stated in the profile file. Only a
  refutation under the bound counts as evidence that a level cannot use an exclusion.

For each suppressing branch and level, the result is one of four statuses.

| Level status | Meaning |
|---|---|
| `SAT` | A replayed event built from catalogue values is suppressed. It also satisfies the bound |
| `UNSAT` | No event within the capability bound is suppressed |
| `POSSIBLE` | A replayed event within the bound is suppressed, and no catalogue event is |
| `UNKNOWN` | Unsupported constructs, locked integrity fields, budgets, or a profile without bounds |

A branch's `capability` is a witnessed level whose lower levels are all `UNSAT`. Rule verdicts
are `EVADABLE_FREE`, `EVADABLE_UNPRIV`, `RESISTS_UNPRIV` (minimum `PRIV`) and `RESISTS_PRIV`
(minimum `FORGE`) when every lower level is refuted for every branch. `POSSIBLY_EVADABLE_<level>`
reports a complete analysis that refutes every lower level and finds only `POSSIBLE` or
refuted branches at that level. `UNDETERMINED` reports an incomplete analysis. The default
Windows and Linux bounds leave paths, command lines and module names unbounded at every
level, because standard users can run installed binaries, write to world-writable system
subdirectories and use removable or mapped drives. Those bounds constrain only the attacker's
own identity and integrity level, and the fields a sensor always emits. Locked integrity
constraints with relevant predicates remain undetermined.

## What a result does and does not establish

| Claim | Established by |
|---|---|
| Mathematical satisfiability of the compiled formula | Solver `SAT` or `UNSAT` over the reference event model |
| Feasibility within the event model | A witness replayed by the independent matcher |
| Feasibility under a profile | A replayed catalogue witness (`SAT`) or bound witness (`POSSIBLE`) |
| Infeasibility under a profile | A refutation under the capability bound, relative to its stated assumptions |
| Deployed behaviour | Not established. It needs the pipeline, backend and field mapping (see `xcheck`) |
| Real-world maliciousness | Never established. A witness is a synthetic event, not observed attacker behaviour |

The event model is open: events are flat, may carry any additional fields, and hold one value
per field. A refutation therefore holds for any real event of that shape. It does not hold for
backends that store arrays (one field holding several values) or compare case-sensitively.
SQLite checks report disagreements on tested samples and record skipped or undecided coverage.
