# Machine-checked kernel of the RuleProof certificate checker (Coq 8.18)

This directory mechanizes the mathematical core that `ruleproof verify` relies on
(`src/ruleproof/certificate.py`). It covers the event model, strong Kleene closure, the v2
decision-tree certificate with its emptiness leaves, the v1 finite-partition certificate, the
wildcard small-model lemma and the position-set emptiness check, the numeric and IPv4
representative sets, witnesses and redundancy, and case folding.

It verifies the **algorithmic design** of the checker, not the Python program. The
correspondence to the Python code is a hand-written, line-by-line modelling claim, stated
below together with everything it leaves out.

## Build

```sh
cd formal
./build.sh            # make clean && make check && make all, log in build.log
# or: make clean all  (needs only coqc 8.18 and the Coq standard library)
```

The build including the research extension (`Robust.v`) is recorded in `build-research.log`; `build.log` is kept as recorded for the submitted kernel.

`make check` fails if any source contains `Admitted`, `admit`, `Axiom`, `Parameter`,
`Conjecture` or `Abort`. `theories/Audit.v` runs `Print Assumptions` on 58 main theorems (49 for the submitted kernel, 9 for the research extension in `Robust.v`). Each
reports `Closed under the global context`: no axiom, no admitted lemma, and no functional
extensionality or classical logic. The full build takes about 21 s. `build.log` is the
recorded output of `./build.sh`.

| File | Content |
|---|---|
| `theories/Kleene.v` | formulas, two- and three-valued evaluation, Python's n-ary `_decide`, `_three`, the `of` counting loop |
| `theories/Events.v` | events, field atoms, rule semantics, claims, witnesses, redundancy |
| `theories/CertV2.v` | v2 certificates and checker with an abstract emptiness oracle |
| `theories/Glob.v` | wildcard patterns, their language, a decision procedure, the small-model lemma |
| `theories/PosSet.v` | position-set automata (`_Automata`), FOREVER/dead facts, closed-set emptiness, the search loop |
| `theories/ScalarOracle.v` | the concrete scalar emptiness oracle, its soundness, and end-to-end v2 soundness |
| `theories/CertV1.v` | v1 partition certificates; scalar and indexed-values instances |
| `theories/NumRep.v` | representative values for numeric comparisons and IPv4 ranges (`_representatives`) |
| `theories/CaseFold.v` | case-insensitive matching through a per-code-point fold |
| `theories/Robust.v` | research extension: obfuscation-robustness meta-theory -- all-events robustness reduces to one language inclusion per realised assignment, cover (DNF) splitting, compositional closure of conjunctions, P1 monotonicity of polarity-aware widening, P3 soundness of hardening; for an arbitrary obfuscation relation (the automata constructions and ArgFuscator's semantics are not mechanised) |
| `theories/Example.v` | concrete certificates checked by computation (`vm_compute`) |
| `theories/Audit.v` | `Print Assumptions` for every main theorem |

## What is proved

Notation: an event `e : F -> fval V` with `fval V = Absent | Null | Str v`. An atom `a` has a
field `afield a` and a decidable predicate `apred a : fval V -> bool`. `holds e a := apred a
(e (afield a))`, `sat e φ := eval2 (holds e) φ`, and `σ ⊑ ρ` means the total assignment
`ρ` extends the partial assignment `σ`.

### 1. Events, atoms, formulas, rule semantics (`Events.v`, `Kleene.v`)

| Theorem | Statement |
|---|---|
| `valid_unsat`, `valid_subsumes`, `valid_equiv` | ∀e. sat e (¬A) ⇔ A = ∅; ∀e. sat e (¬A ∨ B) ⇔ A ⊆ B; ∀e. sat e ((A∧B) ∨ (¬A∧¬B)) ⇔ A ≡ B |
| `subsumes_iff_unsat` | A ⊆ B ⇔ A ∧ ¬B is unsatisfiable |
| `equiv_iff_two_unsat` | A ≡ B ⇔ UNSAT(A ∧ ¬B) and UNSAT(B ∧ ¬A) |
| `sat_local`, `finite_witness` | a formula only reads the fields of its atoms; every event can be replaced by a finite map with the same truth value |
| `eval3_bind`, `eval2_bind` | evaluating a condition whose identifiers denote searches equals evaluating the flattened formula (models `_eval_tree(cond, lambda name: …)`) |

### 2. Strong Kleene evaluation (`Kleene.v`)

| Theorem | Statement |
|---|---|
| `eval3_sound` | σ ⊑ ρ and eval3 σ φ = b ⇒ eval2 ρ φ = b (a definite value holds in every total extension) |
| `eval3_sound_on` | the same, with agreement required only on atoms of φ |
| `eval3_mono` | σ ⊑ σ′ (refinement) and eval3 σ φ = b ⇒ eval3 σ′ φ = b |
| `eval3_total` | on total assignments, eval3 = eval2 |
| `decide_and`, `decide_or` | Python `_decide(values, target)` is the n-ary Kleene AND/OR |
| `three_and`, `three_or` | `_three(values, conj)` is the n-ary Kleene AND/OR |
| `of_eval_one`, `of_eval_all` | the counting loop of `_eval_tree`'s `of` branch equals Kleene OR for `1 of`/`any of` and Kleene AND for `all of` (nonempty name lists) |

### 3. Certificates

**v2 (`CertV2.v`).** A certificate is `CLeaf | CEmpty f | CSplit i t0 t1`. `check` follows
`verify_v2.check`. A leaf closes when `closed_py` (= `_closed_v2`) holds. An empty leaf needs
a nonempty literal list for field `f` and an `empty f lits = true` answer. A split needs an
in-range, unassigned atom and both children.

| Theorem | Statement |
|---|---|
| `closed_py_iff` | `_closed_v2` closes a leaf ⇔ eval3 σ (claim formula) = true, for unsat (¬A), subsumes (¬A ∨ B) and equivalent ((A∧B) ∨ (¬A∧¬B)) |
| `check_sound` | **Hypothesis** `empty_sound`: if `empty f lits = true` for literals all on field f, then no `v : fval V` satisfies every literal. ⇒ check [] t = true implies ∀e. claim formula is true |
| `v2_unsat_sound`, `v2_subsumes_sound`, `v2_equiv_sound` | under the same hypothesis: ∀e. ¬A(e); ∀e. A(e) ⇒ B(e); ∀e. A(e) = B(e) |

**v2 with the concrete scalar-v1 oracle (`ScalarOracle.v`). The oracle hypothesis is
discharged here.** Atoms are `(field, item)`. An item is `conj` plus groups of members
`exists b | null | wild p`, which models `_members`/`_search_v2`. An item's truth on a value
uses the field's text normalisation `g f`, an **arbitrary** function. Cased fields use the
identity and other fields use `_fold`. `scalar_empty` models `_realizable(SCALAR)`: missing,
then null, then a search over pattern characters plus `fresh`, with judge-based pruning and a
fuel budget.

| Theorem | Statement |
|---|---|
| `scalar_empty_sound` | `scalar_empty fuel f lits = true` and all literals on field f ⇒ no field value satisfies them (exactly CertV2's `empty_sound`) |
| `scalar_v2_sound` | check (with `scalar_empty`) [] t = true ⇒ ∀e. claim formula true. **No oracle hypothesis remains.** |
| `scalar_v2_subsumes`, `scalar_v2_unsat`, `scalar_v2_equiv` | the three claims, end to end |
| `item_val_py`, `settled_item_py` | `_item_value` and `_settled_item` are the 2- and 3-valued values of the item formula |
| `text_empty_sound_all` | if the search certifies emptiness, no text at all (over any alphabet) satisfies the literals |

**v1 (`CertV1.v`).** A certificate is `T1Leaf | T1Split f children`. The children correspond
in order to the derived partition `part f`, and a leaf closes by `_closed` on cells.
`check1_sound` is generic. It assumes that every value is represented by some cell
(`part_cover`) and that predicates agree on a value and on any cell representing it
(`cell_faithful`). Both hypotheses are **proved** for the two partitions Python derives:

| Theorem | Statement |
|---|---|
| `check1_sound` | accepted v1 certificate ⇒ ∀e. claim formula true (under the two partition hypotheses) |
| `scalar_v1_sound` | scalar-v1 partition (missing, null, each literal class, other). Literals compare `g f s = L`, via `gmatch_lits`, the literal-only special case of the wildcard language. ⇒ claim true on every event |
| `indexed_v1_sound` | indexed-values-v1 partition (all subsets of literal classes + other; existential element semantics, `exists` = has a value, `null` = no value) ⇒ claim true on every event |

### 4. Wildcard languages (`Glob.v`, `PosSet.v`, `NumRep.v`)

Patterns are lists of `Star | One | Lit c` over an **arbitrary** alphabet `C` with decidable
equality. `gmatch p s` is the whole-string language (inductive). `gm` is a structural decision
procedure, and `gm_spec` proves `gm p s = true ⇔ gmatch p s`.

| Theorem | Statement |
|---|---|
| `gmatch_proj` | if lits(p) ⊆ S and x ∉ S, then s ∈ L(p) ⇔ map (c ↦ c∈S ? c : x) s ∈ L(p) |
| `small_model` | for patterns ps and x ∉ chars(ps), every s has an s′ of the same length over chars(ps) ∪ {x} with s ∈ L(p) ⇔ s′ ∈ L(p) for **every** p ∈ ps |
| `small_model_pos_neg` | if some s is in all positives and in no negatives, such an s′ exists over chars(P ∪ N) ∪ {x} |
| `cinv_start`, `cinv_step` | the position-set component after reading w denotes exactly {u : w·u ∈ L(p)}. This covers closure, steps and the FOREVER replacement. |
| `cacc_correct` | acceptance of the component ⇔ w ∈ L(p) |
| `csettled_correct` | FOREVER ⇒ every extension accepted; empty position set ⇒ no extension accepted (the two "monotone facts" of the documentation) |
| `macc_correct`, `msettled_correct` | the same for the product state of all patterns |
| `closed_ok_empty` | if a list of states contains the start, and every listed state is pruned or is a non-goal whose successors are all listed, then no word over the alphabet reaches the goal. Pruning must be sound and the goal test complete. |
| `explore_closed`, `explore_validates` | the search loop (`_Automata.search`) returns only such closed sets, so "search exhausted without a goal" is an emptiness proof |
| `num_reps_complete`, `python_num_reps_complete` | for bounds B ≠ ∅, every rational q has a point r in Python's set (bounds, min−1, max+1, consecutive midpoints) with the same truth for every `lt/lte/gt/gte` against every bound |
| `ipv4_reps_complete`, `python_ipv4_reps_complete` | every address in [0, 2³²) has an edge in Python's edge set with the same membership in every [network, broadcast] range |

A length bound is **not** proved, and neither is completeness of the emptiness search. Neither
is needed for soundness: the checker explores the full reachable state set, and `closed_ok`
certifies emptiness without a bound. Python, unlike this model, does not re-validate the
explored set after the search. `explore_closed` shows that its search loop returns only closed
sets, under the modelling correspondence below.

### 5. Witnesses and redundancy (`Events.v`)

| Theorem | Statement |
|---|---|
| `witness_refutes_subsumption`, `witness_refutes_unsat`, `witness_refutes_equiv` | A(e) ∧ ¬B(e) ⇒ ¬(A ⊆ B); A(e) ⇒ A ≠ ∅; A(e) ≠ B(e) ⇒ A ≢ B |
| `variant_is_subst` | Python's variant `cond_to_formula(ast, ids[X ↦ TRUE/FALSE])` is the flattening of R[X:=b] |
| `redundant_with_iff_two_unsat` | R ≡ R[X:=b] ⇔ UNSAT(R ∧ ¬R[X:=b]) ∧ UNSAT(R[X:=b] ∧ ¬R) (the two `solve` calls of `analyses._equivalent`) |
| `redundant_iff_unsat_checks` | X redundant (R ≡ R[X:=true] or R ≡ R[X:=false]) ⇔ one of the two pairs of UNSAT checks |
| `redundant_with_pointwise`, `redundant_both_irrelevant` | for the "both" verdict, the rule's value on every event is the same whatever value X is forced to |

### 6. Case folding (`CaseFold.v`)

For any per-code-point map `f : C → C`, case-insensitive matching `cimatch` is defined with
literal `c` matching character `d` iff `ceq c d`.

| Theorem | Statement |
|---|---|
| `ci_iff` | **Assumption** `ceq c d ⇔ f c = f d`. Then cimatch p s ⇔ gmatch (fold_pat p) (map f s), where fold_pat folds each literal token |
| `fold_str_length` | folding preserves length (built into the per-code-point model) |
| `fold_pat_idem`, `ci_folded_pattern`, `image_iff_fixed` | **Assumption** f∘f = f. Folding a folded pattern changes nothing, a stored folded pattern matched case-sensitively against folded text is case-insensitive matching, and folded strings are exactly the fixed points of f |

`ci_iff` needs only that "same fold" *is* the case equivalence. Idempotence is used only for
canonical patterns and the image characterization, which matter for completeness. Soundness of
the emptiness oracle holds for an arbitrary normalisation `g` (`ScalarOracle.v`).

## Modelling parameters and hypotheses (there are no axioms)

All of these are universally quantified section variables. They appear as explicit arguments
or premises of the exported theorems.

- `F`, `V`, `C`: field names, values and characters, with decidable equality where needed.
  The event model quantifies over **all** functions `F → fval V`, a superset of the finite maps
  of `semantics.md`, so unsatisfiability results are at least as strong (`finite_witness`
  gives the converse direction for witnesses).
- `afield`, `apred`: the **abstract atom semantics** (generic v2/v1 theorems). The only
  property used is field locality: an atom reads one field.
- `empty`, with hypothesis `empty_sound`: the **emptiness oracle** of the generic v2 theorem.
  It is discharged for scalar wildcard/exists/null atoms by `scalar_empty_sound`, but not for
  the indexed-values v2 oracle or for numeric/cidr atoms (see below).
- `fresh : list C → C` with `fresh l ∉ l`: Python's first code point not occurring in the
  patterns.
- `g : F → list C → list C`: the per-field text normalisation (identity or `_fold`).
  Arbitrary.
- `fuel`: the search budget. Running out yields "not empty", so the leaf is rejected.
- `CaseFold.v`: `ceq c d ⇔ f c = f d` for `ci_iff`; `f (f c) = f c` for the idempotence
  corollaries.
- `NumRep.v`: the representative theorems are value-level. The text layer is an unproved
  assumption: `matcher._decimal(t)` defined ⇔ t spells a decimal; such a text is never an IPv4
  address; any other text makes every numeric and cidr member false, which `"x"` realizes; and
  `_decimal_text(q)` parses back to `q`, which the Python code re-checks.

## Correspondence to the Python code

Line numbers refer to commit `0a465c8` (`src/ruleproof/certificate.py`, `matcher.py`,
`analyses.py`).

| Python | Coq | Fidelity |
|---|---|---|
| `certificate._closed` (l. 200), `_closed_v2` (l. 487) | `CertV1.closed1`, `CertV2.closed_py` | line by line; `closed_py_iff`, `closed1_iff` |
| `certificate.verify_v2.check` (l. 854–880) | `CertV2.check` | leaf / `["empty", f]` / `[i, f, t]` and their tests; JSON typing, budgets, deadline and the emptiness cache are not modelled (the cache is sound because emptiness depends only on the key) |
| `certificate._empty_check` (l. 765) | `CertV2.field_lits` + the `[] => false` case | exact |
| `certificate.verify.check` (v1, l. 284–304) | `CertV1.check1` | exact: field in partitions, not yet assigned, one child per cell |
| `certificate._query` partitions (l. 159–168) | `CertV1.part1` (scalar), `partI` (indexed) | same cells. Indexed subsets are enumerated as subsequences (the same set of subsets as `combinations`) |
| `certificate._matches.predicate` (l. 177) | `cpred1`, `cpredI` | exact |
| `certificate._literal` (l. 73), `_search` (l. 83) | atoms `PExists/PNull/PLit` | literals are stored folded; parsing not modelled |
| `certificate._members` (l. 385), `_search_v2` (l. 414) | `member`, `item` | structure only; `_value_patterns` expansion not modelled |
| `certificate._eval_v2` (l. 476), `matcher._eval_tree` (l. 446), `_decide` (l. 312) | `eval3`, `eval3_bind`, `decide`, `of_eval` | n-ary connectives as folds of binary ones (`decide_and/or`); `of` counting proved equal |
| `certificate._three` (l. 596), `_settled_item` (l. 604), `_item_value` (l. 618) | `three`, `settled_item_py`, `item_val_py` | proved equal |
| `certificate._Automata` (l. 502–593) | `PosSet`: `close_aux`, `raw_step`, `tail_of`/`norm`, `Forever`, `cacc`, `csettled`, `explore` | position sets as bit vectors of length len(p)+1 (canonical; the same sets as Python's `frozenset`s); DFS from a list instead of `list.pop()` (same LIFO discipline, different alphabet order); Python's `budget`/state limits ≈ `fuel` |
| fresh character (l. 513) | `fresh`, `fresh_spec` | any fresh character works (`small_model`) |
| `certificate._realizable` SCALAR wildcard branch (l. 725–740) | `ScalarOracle.realizable`, `judge`, `good` | line by line; the patterns are deduplicated with `nodup` like `dict.fromkeys` |
| `certificate._realizable` numeric/cidr branch (l. 716–724), `_representatives` (l. 637), `_member_truth` (l. 686) | `NumRep.v` (value level only) | point and edge sets as in Python; the text layer is assumed |
| `certificate._realizable` INDEXED branch (l. 741–762) | **not modelled** | covered only by the abstract `empty_sound` hypothesis; reviewed by hand (see Findings) |
| `matcher._wild_match` (l. 162) | `Glob.gmatch` / `gm` | **not proved equal**; empirically equal (below) |
| `matcher._fold` (l. 30), `_wild_pattern` (l. 158), `_match_pat` (l. 244) | `g`, `CaseFold.fold_pat`, `fold_str` | `_fold`'s Unicode tables are not modelled; empirically per-code-point, length preserving and idempotent on Unicode 15.1 |
| `analyses._equivalent` (l. 101), `redundant_identifiers` (l. 111) | `equiv_iff_two_unsat`, `redundant_with_iff_two_unsat`, `variant_is_subst` | the solver's UNSAT answers are taken as given |

**Not covered at all:** YAML loading and ambiguity handling (`sigma.load_yaml_docs`),
`matcher._parse_cond` (condition grammar, `them`, patterns), `matcher._tokens_of` (escaping),
modifier expansion (`_value_patterns`: contains/startswith/endswith, `windash`, `base64`,
`base64offset`, `wide`/`utf16*`), the Unicode case tables, JSON parsing and header/digest
checks, budgets and the deadline, the generator `certify`, and the `--claim` CLI binding. The
**Python checker itself is not verified**: only its algorithmic design is, through the
line-by-line models above, and an implementation bug outside those models would not be caught
here.

### Empirical checks backing the unproved links

Run from the repository root with `python3 -I`:

1. `_fold` on all 1,114,112 code points (Unicode 15.1, CPython 3.13): 0 non-length-preserving,
   0 non-idempotent. On 20,000 random mixed strings, whole-text `_fold` equals the per-character
   fold.
2. `_wild_match` against `re.fullmatch` of the translated pattern: 496,860 cases (all patterns
   of length ≤ 5 over `a, b, *, ?` against all strings of length ≤ 5 over `a, b, c`), no
   difference.
3. `_Automata` acceptance and `settled()` facts against `_wild_match`: 1,092,000 state checks
   over 3,000 random pattern sets, including all extensions of length ≤ 3 for settled
   patterns, no difference.

## Findings about the Python checker

No discrepancy was found that could make the checker accept a false claim. In particular:

- The v2 scalar emptiness procedure (missing, null, then position-set search over pattern
  characters plus one fresh character, with FOREVER/dead pruning) matches the design proved
  sound here. The FOREVER replacement and the judge's pruning are sound (`csettled_correct`,
  `judge_sound`), and the search's exhausted set is closed (`explore_closed`).
- The new numeric/cidr branch (commit `d782deb`) is sound at the value level
  (`python_num_reps_complete`, `python_ipv4_reps_complete`). It rejects wildcard and
  numeric/cidr members on one field instead of combining them. A dropped `_decimal_text` point
  would be a completeness issue only, and cannot happen because every point is a finite
  decimal.
- The indexed-values v2 branch was reviewed by hand. The unvalued check runs first; a negated
  item containing `exists: true` refutes every valued set; each positive item gets its own
  element avoiding all negated patterns; `exists: false`/`null` members are false on valued
  sets. This is sound, but it is **not mechanized**.

Fragilities worth knowing (not current bugs):

- v2 atoms are deduplicated by `(field, conj, groups)`, and the groups do **not** carry the
  `cased` flag (`_members`, l. 400–404). This is sound only because mixed casing on one field
  is rejected (`atoms.modes`). If that rejection is relaxed, a cased and a folded item with
  equal token tuples would merge into one atom, and the checker could accept false claims.
- Atom keys compare numeric bounds as `Decimal` (`Decimal("1.0") == Decimal("1")`), so
  `gt: '1.0'` and `gt: '1'` share an atom. This is semantically correct for comparisons. It
  would be wrong if a spelling-sensitive member were ever keyed the same way.
- `verify(..., claim=None)` in the Python API accepts the claim written in the certificate.
  The CLI requires `--claim`, as documented.
- `semantics.md`/`certificates.md` say "a state whose literals are already false for every
  extension is pruned". The code prunes as soon as **one** literal's settled truth differs from
  its required truth. This is the intended meaning (a literal is an atom with a required
  truth) and is sound (`judge_sound`).

## RULEPROOF INFINITY additions (research branch; not part of the submitted artifact)

Build log: `build-infinity.log` (`build.log` and `build-research.log` are left as they were).
All files below are closed under the global context (`Print Assumptions`), and `make check`
finds no `Admitted`/`admit`/`Axiom`/`Parameter`/`Abort`.

- `Pcc.v`: a certificate checker for proof-carrying robustness results over character
  classes. It covers:
  - symbolic NFAs and finite-state transducers, with image and chain-of-image semantics;
  - exact image certificates: a functional bisimulation from live product configurations,
    plus a dead set (`stage_ok`, `chain_ok`);
  - antichain inclusion invariants (`incl_ok`);
  - claims, each with its soundness theorem: robust (`robust_ok`), repair with P1 and P3
    (`repair_ok`), least repair, P5 (`least_ok`), and evadable with a replayed transducer
    run (`evadable_ok`);
  - the repair lattice: `least_repair` (L ∪ τ(L) is least), `rho_idempotent_iff`,
    `cl_least_closed` (τ* is the least closed superset), `one_shot_suffices`,
    `iterated_robust_iff`.

  `AuditPcc.v` prints the assumptions. `PccExtract.v` extracts the checkers to
  `../pcc/extracted/`, which `../pcc/driver.ml` wraps as `pcc-check`.

  What `pcc-check` trusts beyond Coq: the OCaml extraction and compiler, the driver's parser,
  and the class-table validation. The class abstraction (Proposition A,
  docs/infinity/FORMAL_CONTRACT.md §3.5) is proved in `ClassAbs.v`.
- `ClassAbs.v`: Proposition A. If the character transducers satisfy the partition conditions
  (`wf`: guards and set outputs are exact class sets, flips are class-uniform and onto), the
  class-level image reflects the character-level image (`reflects_img`, `reflects_chain`), and
  the checker's robust, repair and least verdicts hold for characters (`robust_chars`,
  `repair_chars`, `least_chars`). Axiom-free. Whether the producer meets `wf` is not checked.
- `NoLeast.v`: Theorem W, the negative result. Take the rule `contains 'xy'` and an attacker
  who inserts any number of carets.
  - The least robust repair is R = Σ*x^*yΣ* (`rho_eq`, `R_least`).
  - Every positive Boolean combination of wildcard patterns that contains R also contains a
    word outside R (`W_overshoots`). So R is not expressible in that fragment (`R_not_W`).
  - No robust repair in the fragment is least (`no_least_W`), or even minimal
    (`no_minimal_W`).
  - The same holds for the one-shot reading of P1/P3 (`no_least_W1`, `no_minimal_W1`), and
    under Sigma's default case-insensitive matching for any per-code-point fold that fixes x,
    y, ^ and z and maps only ^ to ^ (`Rci_not_W`, `no_least_W_ci`, `no_minimal_W_ci`, through
    `CaseFold.ci_iff`). `NoLeastLetters.v` instantiates them for the letter rule
    `contains 'ab'` with ASCII lowercase folding.
  - `BoundedW.v` (Theorem W_N): relative to a length bound N, every wildcard formula that
    agrees with R on words of length at most N has size at least (K′+1)(K′+4)/2 for
    2K′ + 3 ≤ N, also case-insensitively (`bounded_lower_bound`, `bounded_lower_bound_ci`), and
    an explicit formula of size N²/8 + O(N) agrees with R there (`U_agrees`, `size_U`, `W_N`).
