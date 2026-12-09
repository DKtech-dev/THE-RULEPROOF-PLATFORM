# Formal model, guarantees and proofs

This page states what RuleProof's results mean mathematically and proves the statements its
verdicts rely on. It separates three kinds of evidence:

- **Proved here**: a mathematical argument about the model. It says nothing about whether the
  Python code implements the model.
- **Mechanized**: proved in Coq; see [`formal/`](../../formal/) and the
  correspondence notes there. The mechanized model is a model of the algorithm, not of the code.
- **Validated**: tested against independent implementations and enumeration. Validation can find
  counterexamples; it cannot establish their absence.

Notation: `⟦R⟧` is the set of events a rule matches; `A ⊆ B` means `⟦A⟧ ⊆ ⟦B⟧`.

## 1. Model

**Fields and values.** `F` is an infinite set of field names (Unicode strings). `Σ` is the set of
Unicode scalar values and `Σ*` the set of strings over it. A value is `null` or a string.
Numbers and Booleans in events are projected to their decimal or `true`/`false` spelling.

**Events (`scalar-v1`).** An event is a partial map `e : F ⇀ {null} ∪ Σ*` with finite domain.
`e(f)↑` means `f` is absent. The model is *open*: an event may carry any field the rule does not
mention.

**Events (`indexed-values-v1`).** An event maps finitely many fields to finite multisets of
values; a field whose values are all `null` is *unvalued*.

**Case equivalence.** `κ : Σ → Σ` maps `c` to the single-code-point result of `casefold(c)` if
there is one, else to that of `lower(c)`, else to `c`. It is extended letter by letter to
strings. `κ` preserves length and `κ ∘ κ = κ` (checked exhaustively over all 1,114,112 code points).

**Atoms.** An atom `a` concerns one field `fld(a)` and denotes a predicate `P_a` on the field's
state `s ∈ {↑, null} ∪ Σ*`:

| Atom | `P_a(s)` holds iff |
|---|---|
| `null` | `s = ↑` or `s = null` |
| `exists: true` / `false` | `s ≠ ↑` / `s = ↑` |
| wildcard pattern `p`, cased | `s ∈ Σ*` and `s ∈ L(p)` |
| wildcard pattern `p`, default | `s ∈ Σ*` and `κ(s) ∈ L(κ(p))` |
| regular expression `r` (admitted fragment) | `s ∈ Σ*` and some substring of `s` is in `L(r)` (search semantics) |
| comparison `op q` | `s ∈ Σ*`, `s` spells a finite decimal `d`, and `d op q` |
| unsupported | an unknown predicate (Section 6) |

`L(p)` for a wildcard pattern is the usual language: `*` any string, `?` any one character,
other tokens themselves. Every modifier chain in the supported fragment compiles to a finite
Boolean combination of these atoms (support matrix). The compilation is part of the
reference semantics, not of the proofs below.

**Keywords.** A keyword atom `k_p` holds on `e` iff some field `f` has a string value `s` with
`κ(s) ∈ L(κ(p))`.

**Rules.** A detection compiles to a formula `φ_R` built from atoms with `∧`, `∨`, `¬`, `⊤`, `⊥`.
`⟦R⟧ = {e : e ⊨ φ_R}` with the obvious satisfaction relation. Two atoms are the same variable
only when they denote the identical construct; every unsupported atom is a distinct variable.

**Scope.** A rule also carries a logsource declaration. Comparisons between two rules are made
only when their *scopes* agree, where the scope is the declaration without `definition`
(Section 9).

## 2. Relations and verdicts

For rules `A`, `B` with the same scope:

| Relation | Definition |
|---|---|
| satisfiable | `⟦A⟧ ≠ ∅` |
| subsumption `A ⊆ B` | `A ∧ ¬B` is unsatisfiable |
| equivalence | `A ⊆ B` and `B ⊆ A` |
| broadened (edit `A → B`) | `A ⊆ B` and not `B ⊆ A` |
| narrowed | `B ⊆ A` and not `A ⊆ B` |
| changed (incomparable) | neither inclusion holds |
| redundant identifier `X` of `R` | `φ_R ≡ φ_R[X:=⊥]` (removable) or `φ_R ≡ φ_R[X:=⊤]` |

**Proposition 2.1 (diff verdicts).** Let `ℓ = status(A ∧ ¬B)` and `g = status(B ∧ ¬A)`, each
`SAT`, `UNSAT` or `UNKNOWN`. RuleProof reports EQUIVALENT for `(UNSAT, UNSAT)`, BROADENED for
`(UNSAT, SAT)`, NARROWED for `(SAT, UNSAT)`, CHANGED for `(SAT, SAT)` and UNDETERMINED otherwise.
If every `SAT` and `UNSAT` status is correct, every reported verdict is the true relation.

*Proof.* Immediate from the definitions: `A ⊆ B` iff `A ∧ ¬B` is unsatisfiable, and the four
decided combinations are exactly the four relations. ∎

The rest of this page establishes when `SAT` and `UNSAT` are correct.

## 3. Satisfiability: decomposition and decidability

**Lemma 3.1 (field independence).** In `scalar-v1`, a conjunction `C` of atom literals without
keywords is satisfiable iff for every field `f` the conjunction `C_f` of its literals on `f` is
satisfied by some field state.

*Proof.* (⇒) restrict a model. (⇐) choose a state `s_f` for each mentioned field and leave every
other field absent; atoms concern one field each, so the event satisfies `C`. The domain is
finite because `C` is. ∎

A positive keyword literal is satisfied by a fresh field name that no atom mentions; negated
keywords constrain every field, so the keyword case reduces to adding the negated keyword
patterns to each field's (and the fresh field's) constraint. RuleProof's solver implements
this reduction.

**Lemma 3.2 (minterm abstraction).** Let `S_1 … S_m ⊆ Σ` be the character sets occurring in the
automata of the literals on one field (`κ`-closed for folded atoms). Partition `Σ` into the
non-empty cells `μ = ⋂ S_i^{±}`. For any string `s` and any string `s'` obtained by replacing
each character with another character of the same cell, `s` and `s'` satisfy the same literals.

*Proof.* Every transition of every automaton is labelled with one of the `S_i` or `Σ`; two
characters of one cell take exactly the same transitions, so the runs on `s` and `s'` are the
same sequences of states. ∎

**Theorem 3.3 (decidability of the supported fragment).** Satisfiability of formulas over
`null`, `exists`, wildcard, admitted regular-expression and comparison atoms is decidable, and
RuleProof's procedure is a decision procedure for it when no budget is exceeded.

*Proof sketch.* The Boolean search enumerates partial assignments of finitely many atoms (DPLL
with exhaustive case splits). For a fixed assignment, Lemma 3.1 reduces the problem to one
field at a time. Presence and `null` are a finite case split. Text literals define regular
languages; their conjunction with the complement of the union of the negated ones is a regular
language, and emptiness of a product automaton over the minterm alphabet of Lemma 3.2 is
decidable by reachability over finitely many subset states. Comparison literals define unions of
intervals of `ℚ`, decidable exactly with rational arithmetic. For the intersection of a numeric
constraint and a lexical constraint on the same field the procedure is exact in two cases and
otherwise only searches for a witness:

1. a positive lexical atom is a literal or a list of literals: by Lemma 3.4 every text it admits
   has the same numeric reading, so the numeric constraint is evaluated once per literal and the
   rest is the exact text search above;
2. a positive comparison meets a positive wildcard atom with a literal character outside the
   numeric alphabet `A = {0–9, +, -, ., e, E, \t, \n, \v, \f, \r, space}`: no numeral matches, so
   the conjunction is unsatisfiable (Lemma 3.4 again: folding never maps into `A`).

Otherwise a bounded search over plain spellings of small numerals in the feasible interval may
find a replayed witness; if it does not, the answer is `UNKNOWN`. The procedure is therefore a
decision procedure for the fragment without mixed fields outside cases 1 and 2. ∎

**Lemma 3.4 (folding preserves numerals).** For every character `c`, `c ∈ A` iff `κ(c) ∈ A`, and
for `c ∈ A`, `κ(c) ≠ c` only for `E ↦ e`. Hence two texts with equal fold have the same numeric
reading or are both non-numeric.

*Proof.* By exhaustive check of the fold table over all code points (the test
`test_case_folding_never_crosses_the_numeric_alphabet` runs it against the Unicode database of
the interpreter); `e` and `E` denote the same exponent marker in the numeral grammar. ∎

The budget (search nodes, automaton states, wall time) makes the implementation incomplete:
on exhaustion it returns `UNKNOWN`, never a verdict.

## 4. Wildcard languages and certificates

**Lemma 4.1 (one fresh character suffices).** Let `P`, `N` be finite sets of wildcard patterns,
`Σ_P` the literal characters occurring in them and `# ∉ Σ_P`. Let `h : Σ → Σ_P ∪ {#}` be the
identity on `Σ_P` and map every other character to `#`. For every string `s` and pattern `q`
over `Σ_P`: `s ∈ L(q)` iff `h(s) ∈ L(q)`. Hence some string lies in `⋂_{p∈P} L(p) \ ⋃_{n∈N} L(n)`
iff one over `Σ_P ∪ {#}` does.

*Proof.* `s ∈ L(q)` iff there is an alignment of the positions of `s` to the tokens of `q` in
which each literal token `c` is aligned to a position holding `c`, each `?` to one position and
each `*` to a (possibly empty) block. `h` is injective on `Σ_P` and `h(x) ∉ Σ_P` for `x ∉ Σ_P`, so
`s_i = c ⟺ h(s)_i = c` for every literal `c ∈ Σ_P`; `?` and `*` accept anything. The same
alignment therefore works for `s` and `h(s)` and conversely. ∎

For folded atoms apply the lemma to `κ(s)` and `κ(p)`: by length preservation and
idempotence of `κ`, `κ(s) ∈ L(κ(p))` for all atoms of a field depends only on `κ(s)`, and every
string over the image of `κ` is `κ` of itself, so a witness `κ(s)` can be returned directly.
Mixing folded and `cased` atoms on one field is outside the certificate fragment.

**Lemma 4.2 (position-set automaton).** For a pattern `q` with `n` tokens, the set of positions
reachable after reading `s` (with `ε`-closure through `*`) determines `s ∈ L(q)` and every
future membership. The product of these sets over all patterns of a field is a finite
deterministic automaton, so emptiness is decided by exploring reachable product states over
`Σ_P ∪ {#}`. The two pruning rules of the checker are exact: a set containing the start of the
all-star suffix accepts every extension, and the empty set accepts no extension.

*Proof.* Standard subset construction for the position automaton of a pattern; the pruning
facts follow from the definition of `L(q)` on suffixes `*…*` and from the absence of
transitions out of the empty set. ∎

**Lemma 4.3 (strong Kleene closure).** Let `K(φ, ρ) ∈ {T, F, U}` be the strong Kleene value of
`φ` under a partial assignment `ρ` of atoms. If `K(φ, ρ) = t ≠ U`, then `φ(σ) = t` for every
total assignment `σ ⊇ ρ`.

*Proof.* Induction on `φ`. Atoms: `K` is defined only when `ρ` assigns the atom. `¬`: swaps
`T` and `F`. `∧`: `K = F` requires some conjunct `F` under `ρ`, which stays `F` under `σ` by
induction; `K = T` requires all conjuncts `T`. `∨` is dual. ∎

**Theorem 4.4 (soundness of `ruleproof-refutation-v2`).** Let `ψ` be the claim formula
(`A` for `unsat`, `A ∧ ¬B` for `subsumes`, both directions for `equivalent`), built from map-item
atoms. Suppose the checker accepts a tree in which (i) every internal node splits one atom into
a `false` and a `true` child, (ii) every leaf is either *closed*, meaning `K(ψ, ρ) = F` for the
path assignment `ρ`, or *empty on `f`*, meaning no state of field `f` satisfies the literals of
`ρ` on `f`. Then `ψ` is unsatisfiable, provided the checker's atom semantics is the reference
semantics (assumption A1) and its emptiness test is correct (Lemmas 4.1 and 4.2).

*Proof.* Let `e ⊨ ψ` and let `σ_e` be the truth values `e` gives every atom. Starting at the
root, follow the child chosen by `σ_e` at each split; by (i) this reaches a leaf whose path
assignment `ρ ⊆ σ_e`. If the leaf is closed, Lemma 4.3 gives `ψ(σ_e) = F`, contradicting
`e ⊨ ψ`. If it is empty on `f`, then `e(f)` satisfies the literals of `ρ` on `f`, contradicting
emptiness. ∎

**Theorem 4.5 (soundness of `ruleproof-literal-refutation-v1`).** For a field whose atoms are
exact literals (one case mode per field), `exists` and `null`, the cells *missing*, *null*,
*one class per literal* and *other text* partition the field's states, and every atom is
constant on every cell. A tree of cell splits whose leaves are closed by `K` proves `ψ`
unsatisfiable under A1.

*Proof.* The cells partition the states by construction; *other* is non-empty because finitely
many literal classes cannot cover the infinite set `Σ*`. An exact-literal atom is true exactly on
its own class (and false on *missing*, *null* and other classes); `exists` and `null` are
constant on each cell. Replacing atoms by cells, the argument of Theorem 4.4 applies. ∎

**Lemma 4.6 (numeric and IPv4 representatives).** Let a field's literals use only `null`,
`exists`, comparison members with bounds `b_1 < … < b_k` and IPv4 network members with ranges
`[lo_j, hi_j]`. Let `R` contain one non-numeric, non-address text; the decimal spellings of each
`b_i`, of `b_1 − 1`, `b_k + 1` and `(b_i + b_{i+1})/2`; and the canonical addresses of `0`,
`2^32 − 1`, every `lo_j` and every `hi_j + 1 < 2^32`. Some text value satisfies the literals iff
some value in `R` does.

*Proof.* A text value is exactly one of: a decimal spelling of some `d ∈ ℚ` (every address
member false), a canonical IPv4 address with integer `a` (every comparison member false, since
an address has three dots), or neither (all members false). Comparison members are constant on
each of the sets `{b_i}`, `(b_i, b_{i+1})`, `(−∞, b_1)`, `(b_k, ∞)`, each of which contains a
representative with a finite decimal spelling. Address members are constant on each maximal
interval between consecutive points of `{0} ∪ {lo_j} ∪ {hi_j + 1}`, and `R` contains its left
endpoint. ∎

**Assumption A1 (correspondence).** The checker evaluates atoms with the matcher's modifier
expansion and folding, which define the reference semantics. A defect there is a defect of the
semantics shared by replay and certificates (a common-mode risk; see the independent oracle).

## 5. Witnesses, overlap pruning and redundancy

**Proposition 5.1 (witness validity).** A reported `SAT` carries an event `w` that the matcher,
written separately from the solver, evaluates as required (for `A ∧ ¬B`: `A(w) = T`,
`B(w) = F`). If the matcher implements the reference semantics, `w` proves the direction.
Replay does not protect against defects shared by the compiler and the matcher (YAML reading,
modifier semantics as specified).

**Proposition 5.2 (overlap pruning).** If `w ∈ ⟦A⟧` (replayed) and the matcher gives
`B(w) = F`, then `A ⊄ B`. Overlap computes one replayed witness per rule and refutes every
ordered pair it separates; only the remaining pairs go to the solver. The pruning never
produces a subsumption; it only removes pairs whose answer is "not subsumed", with evidence.

**Proposition 5.3 (redundancy).** `X` is removable iff both `φ_R ∧ ¬φ_R[X:=⊥]` and
`φ_R[X:=⊥] ∧ ¬φ_R` are unsatisfiable; it never affects the result iff in addition the same holds
for `⊤`. RuleProof decides these as ordinary satisfiability queries, so Sections 3–4 apply.

## 6. Conservative handling of unsupported constructs

**Theorem 6.1 (opaque abstraction).** Replace every unsupported atom `u` of `φ` by a fresh
Boolean variable `b_u` (distinct atoms, even if textually equal, get distinct variables) to obtain
`φ̂`. If `φ̂` is unsatisfiable, so is `φ`.

*Proof.* Any event `e ⊨ φ` gives each `u` a truth value; setting `b_u` to it yields a model of `φ̂`
on the supported atoms (they are evaluated identically). ∎

A model of `φ̂` does not give a witness of `φ`, because the opaque atoms' values may be
unrealizable. RuleProof therefore reports `SAT` only after replay, and the matcher returns
"undecided" on unsupported constructs, so such directions become `UNKNOWN`.

## 7. Aggregation edits (T-AGG)

**Stream model.** A stream is a finite sequence of events with timestamps. A rule with base
selection `S` and aggregation `(count, F, G, op, N, T)` alerts on a window `W` of length `T` and
a group `g` when `agg_F({e ∈ W : e ∈ ⟦S⟧, G(e) = g}) op N`, where `agg` of `count()` is the
number of events and of `count(F)` the number of distinct non-null values of `F`.

**Theorem 7.1 (lifting).** Two rules share `(count, F, G, op, N, T)` with `op ∈ {>, ≥}`.
(1) If `⟦S_1⟧ = ⟦S_2⟧`, both raise the same alerts on every stream. (2) If `⟦S_1⟧ ⊆ ⟦S_2⟧`,
every alert of rule 1 is an alert of rule 2 on every stream. (3) If there are `k` events in
`⟦S_2⟧ \ ⟦S_1⟧` with equal non-null group values, and for `count(F)` pairwise distinct non-null
values of `F`, where `k = N + 1` for `>` and `k = N ≥ 1` for `≥`, then the window holding exactly
those events makes rule 2 alert and rule 1 not.

*Proof.* (1) The selected multisets coincide in every window and group. (2) The selected
multiset of rule 1 is contained in that of rule 2 for every window and group; `count` and
distinct count are monotone under multiset inclusion and `{x : x op N}` is upward closed. (3)
Rule 2 selects all `k` events (aggregate `k`, which satisfies `op N`); rule 1 selects none
(aggregate `0`, which does not satisfy `> N` for `N ≥ 0` or `≥ N` for `N ≥ 1`). ∎

Condition (3) is sufficient, not necessary (a stream may mix events of `⟦S_1⟧`); RuleProof
abstains when it cannot construct such a stream. The same argument applies to any correlation
whose alert predicate is upward closed in the selected multisets (Sigma `event_count` and
`value_count` with `gt`/`gte`, and `temporal` correlations); antitone conditions (`lt`, `lte`)
reverse the inclusion in (2) and are not lifted.

## 8. Deployment contracts

**Definition.** A contract `C` maps a rule `R` to a rule `C(R)` over one common event store
together with a *resolved* flag. Hypothesis `H_C`: for every resolved `R`, the events the
deployment evaluates `R` on, and the events it reports, are exactly the store events in `⟦C(R)⟧`.

**Proposition 8.1.** Under `H_C`, if `C(A)` and `C(B)` are resolved, the verdict of `diff(C(A), C(B))`
is the relation between the deployed rules.

*Proof.* By `H_C`, the deployed match sets are `⟦C(A)⟧` and `⟦C(B)⟧`; apply Proposition 2.1. ∎

For `windows-sysmon`, `C` is pySigma's `sysmon` then `windows-logsources` pipeline; *resolved*
means the pipeline added a `Channel` condition. The rewritten rule is obtained by serialising
pySigma's processed rule. RuleProof does not trust that serialisation: it serialises each
original rule the same way without the pipeline and requires a proof that the result is
equivalent to the original. The remaining trusted step is pySigma's pipeline itself, which is
the deployment's own definition of `C`.

## 9. Logsource scope

**Proposition 9.1.** For pySigma 2.2 processing pipelines and backends that select by log
source, two declarations that differ only in `definition` receive the same processing.

*Argument.* pySigma's `LogsourceCondition` uses `SigmaLogSource.__contains__`, which compares
`category`, `product` and `service` only; the Sigma specification describes `definition` as free
text for the analyst. This is an argument about pySigma 2.2.0's code, not a theorem about every
backend. Other keys are kept in the scope, because a custom pipeline could select on them.

## 10. `indexed-values-v1`: bounded witnesses

**Proposition 10.1.** In a conjunction of literals on one multi-valued field with positive value
predicates `p_1 … p_m` and negated value predicates `n_1 … n_r`, a satisfying event exists iff
there are values `v_1 … v_m` with `v_i ⊨ p_i` and `v_i ⊭ n_j` for all `j` (and, if `m = 0` and
presence is required, one value `v` with `v ⊭ n_j`). The field holding exactly those values is a
witness.

*Proof.* Positive predicates are existential over the values and negated ones universal. (⇒)
pick, for each `p_i`, an element that satisfies it; it satisfies no `n_j` because negated
predicates exclude every element. (⇐) the constructed multiset satisfies each `p_i` through
`v_i` and each `¬n_j` because no element satisfies `n_j`. ∎

## 11. What is not proved

- That the Python implementation implements these algorithms. Evidence: differential tests
  against an independent end-to-end oracle, exhaustive enumeration, Z3 and cvc5, metamorphic
  testing and fuzzing (see the benchmarks).
- The modifier semantics (windash, base64 offsets, UTF-16) beyond their definition as pySigma's
  expansions; these are validated against pySigma, not proved.
- That the reference semantics matches any particular SIEM backend. Backend agreement is
  measured (SQLite, OpenSearch), not proved.
- Completeness under budgets.
