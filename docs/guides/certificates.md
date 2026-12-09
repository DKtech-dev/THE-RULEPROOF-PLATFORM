# Refutation certificates

`ruleproof certify` exports a JSON proof that a rule is unsatisfiable (`--claim unsat`), that
every match of the first rule is a match of the second (`--claim subsumes`), or both directions
(`--claim equivalent`). `ruleproof verify proof.json RULE [RULE] --claim CLAIM` checks it; the claim is required, so a certificate for a weaker claim cannot pass unnoticed. The verifier never
calls the decision engine (solver, regex compiler, automata product). It prints the checked
claim, the ordered SHA-256 digests of the complete input files, the semantic profile and the
Unicode version, and it exits 3 on any rejection.

```sh
ruleproof certify old.yml new.yml --claim subsumes > preservation.json
ruleproof verify preservation.json old.yml new.yml --claim subsumes
```

`ruleproof repair --accept ID --out DIR` writes `DIR/<rule>.preservation.json` for the
accepted candidate when the pair is inside a certificate fragment. It reports why when the
pair is outside.

## Two proof schemas

`certify` uses the literal schema when the rules allow it and otherwise the item schema.
`verify` dispatches on the `schema` field.

| | `ruleproof-literal-refutation-v1` | `ruleproof-refutation-v2` |
|---|---|---|
| Predicates | exact strings, `cased`, `all`, `exists`, `null` | v1 plus `contains`, `startswith`, `endswith`, embedded `*` and `?`, `windash`, `base64`, `base64offset`, `wide`/`utf16*`, integer and Boolean values; `lt`/`lte`/`gt`/`gte` with integer or unquoted decimal bounds and IPv4 `cidr` on fields without wildcard patterns (`scalar-v1`) |
| Proof node | split a field into a derived finite partition (missing, null, each literal class, other text) | split an atom (one map item) into false and true |
| Leaf | Boolean closure | Boolean closure, or `["empty", field]`: the assigned atoms on that field are unrealizable |
| Leaf check | evaluate the claim on the partition cell | re-derive emptiness with the checker's own position-set wildcard automata |
| Indexed values | cells are subsets of at most eight element classes | positive items need some element, negated items exclude every element; `all` is outside |

Closure uses three-valued (strong Kleene) evaluation. A leaf closes only if the claim holds
for every completion of the partial assignment. In v2 the checker explores the product of the
assigned atoms' wildcard patterns over an alphabet made of the pattern characters plus one
character that occurs in none of them. A character outside the patterns can only match `?` or
`*`, so one representative is exact. Folded fields compare folded text, as the matcher does.
Under indexed values the checker realizes each positive item with its own element, and that
element avoids every pattern of the negated items.

`windash` and the encoding modifiers need no new checker code: the independent matcher expands
each such value into a finite set of wildcard patterns, and the automata check those patterns.

Numeric comparisons and IPv4 `cidr` are decided without automata. A numeric member's truth
depends only on whether the text spells a decimal and on its value, and an IPv4 member's only on
whether the text is a canonical address and on its integer value. Truths are constant between
consecutive bounds and between consecutive network boundaries, so the checker evaluates one
representative text per region (each bound, the midpoints, one point outside, each network
edge, and a text that is neither), which is exact.

The scalar emptiness search uses two monotone facts, both exact. A pattern whose position set
contains the start of its all-star suffix accepts the text read so far and every extension, so
all such states are merged into one. An empty position set never accepts again. Each field
literal is evaluated three-valued over these settled patterns: a state whose literals are
already false for every extension is pruned, and a state whose literals are already true for
every extension is accepted. This removes the exponential tracking of which patterns have
matched, which made equivalence certificates for real rule edits time out.

## Trust base

The checker shares with the rest of RuleProof only its bounded YAML reader, the independent
matcher's condition parser, modifier expansion, escaping and Unicode folding, and three-valued
evaluation. These define the reference semantics that replay also uses. The partition
derivation, the item abstraction and the position-set automata are written separately from
the solver's regular-expression parser, Thompson construction and lazy-DFA product, and the
checker never calls them.

Two qualifications, from the 1.0.0rc2 certificate audit. First, the certificate *generator* is
not independent of the checker: `certify` searches with the checker's own query, closure and
emptiness functions, so a soundness bug there would both produce and accept a false
certificate. The independent evidence for the checker is therefore external: the adversarial
harness compares every emitted claim with brute-force enumeration, and the audit fuzzed it
against a separately written matcher that imports nothing from RuleProof (2,100 random rules,
307 certificates checked by brute force, 16,640 forged trees rejected, no unsound
certificate). Second, the command-line program imports the solver modules at start-up; they
are loaded but not called during verification.

## Limits and rejection

The verifier rejects:

- digest, claim, profile, Unicode-version or atom-count mismatches;
- a missing or extra child, a repeated split or an out-of-range atom;
- a leaf that does not close, or an `empty` leaf that is realizable;
- more than 100,000 nodes or 2,000,000 explored automaton states (200,000 per leaf);
- automaton work above its budget: each explored state is charged its alphabet size times its
  pattern positions (at most 2,000,000 per state and 400,000,000 per certificate), which bounds
  memory as well as time;
- a check that exceeds its own deadline (60 seconds by default in the Python API, `--rule-seconds`
  on the command line), enforced inside the checker without signals, so it also holds off the
  main thread;
- header fields of the wrong JSON type (`2.0` for `2`), and `NaN` or `Infinity`;
- more than 2,000,000 bytes, 256 atoms or 4,096-character values;
- JSON with duplicate keys or nesting deeper than the parser allows;
- a certificate for a different claim than `--claim`, which is required.

Every rejection, unreadable input and memory exhaustion exits 3.

In the Python API, `certificate.verify(cert, paths)` without `claim=` checks the claim the
certificate states and returns it; pass `claim=` to require a specific claim, as the command
line always does.

The generator can fail on a true claim when it exceeds a budget, and v2 generation is
exponential in the number of atoms it must split. Outside both schemas are regular
expressions, IPv6 `cidr`, numeric comparisons or `cidr` on a field that also has wildcard
patterns, keywords, `fieldref`, collections (a certificate input
must hold exactly one rule document), mixed `cased` and folded predicates on one field,
capability-bound (threat profile) claims, and any claim across different logsources. Those results remain decision-engine
results with replayed witnesses. They are never labelled as independently certified.

## Portability

The header binds the Unicode database version, because folding is part of the semantics.
A certificate produced on CPython 3.13 (Unicode 15.1.0) is rejected on 3.12 (15.0.0), and the
reverse also holds.

## Validation

See [validation](../benchmarks.md#certificates). An adversarial harness
(`experiments/harness/certfuzz.py`, with `--wild` for v2 wildcards and `--mods` for `windash` and
encodings) compares every emitted certificate's claim with brute-force enumeration through the
matcher. In `--mods` mode the event domain is built from the rules' own pattern expansions, so
the encoded and dash-substituted strings are actually present. For false claims it attempts thirty
forged proof trees with correct headers; every forged tree must be rejected.
