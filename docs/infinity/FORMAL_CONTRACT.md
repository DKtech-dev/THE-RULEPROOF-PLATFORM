# Formal contract of RULEPROOF INFINITY

This document defines what RuleProof INFINITY decides, certifies and repairs, and states the
theorems behind those claims and their status. "Coq" means machine-checked in
`formal/theories/Pcc.v`, `ClassAbs.v`, `CharStage.v`, `NoLeast.v`, `NoLeastLetters.v` or
`Robust.v`, with no
axioms (`AuditPcc.v`, `Audit.v`, and the `Print Assumptions` in `ClassAbs.v`, `CharStage.v`,
`NoLeast.v` and `NoLeastLetters.v`). "Paper" means
a proof written here and not mechanised. "Empirical" means tested, not proved.

## 1. Objects

**Alphabet and words.**

- Σ is the set of Unicode code points [0, 0x10FFFF].
- A command line is a word over Σ.

**Events and rules.**

- An event assigns values to fields. *CommandLine* is the target field.
- A rule R is a Boolean formula over field atoms, using RuleProof's Sigma semantics (the
  submitted system; its kernel is in `Kleene.v` and `Events.v`).
- Atoms on CommandLine denote regular languages:
  - wildcard patterns, contains, startswith and endswith;
  - regular expressions in the supported fragment;
  - case-insensitive matching via per-code-point folding.
- Other atoms are arbitrary predicates, decided by RuleProof's solver.

**Assignment languages.**

- For an assignment v of the non-CommandLine atoms, L_v ⊆ Σ* is the language of command lines
  for which R holds under v. It is regular.
- v is *realisable* if some event satisfies R and agrees with v.

**Attacker.**

- The attacker is a relation τ ⊆ Σ* × Σ* on command lines. An event e becomes
  e[CommandLine := x] for some x ∈ τ(e.CommandLine); other fields are unchanged.
- For ArgFuscator profile p:
  - τ_p is the generator (a token-level, probabilistic program);
  - τ⁺_p ⊇ τ_p is its symbolic over-approximation: a composition of symbolic finite
    transducers (`argfuscator_global.GlobalModel`, exact case flips);
  - the inclusion τ_p ⊆ τ⁺_p is a modelling claim. It is validated by differential testing
    and by independent replay of every counterexample (§5); it is not proved.

**Domain.**

- "all" means every command line over the Basic Multilingual Plane (BMP): code points
  U+0000–U+D7FF and U+E000–U+FFFF, with no surrogates and no astral characters.
- "trimmed" additionally requires a non-empty line with no leading or trailing whitespace
  (`universal.trimmed_commands`).

The BMP restriction comes from the ArgFuscator model, which treats input command lines as
BMP strings (`argfuscator_global.BMP`; `GlobalModel.image` intersects with BMP*). OMEGA's
verdicts carry the same restriction. Command lines containing astral characters are covered
by **no** verdict (LIMITATIONS_REGISTER L20). An internal review found this; it had
not been documented before.

## 2. Properties

All properties are relative to τ and the domain D.

| Name | Definition |
|---|---|
| Evasion | ∃ e: R(e) ∧ e.CL ∈ D ∧ ∃ x ∈ τ(e.CL): ¬R(e[CL := x]) |
| Robust | no evasion |
| P1 (detection preservation) | R ⊆ R′ (as event sets) |
| P3 (robustness of the repair) | ∀ e. R(e) ∧ e.CL ∈ D → ∀ x ∈ τ(e.CL). R′(e[CL := x]) |
| P5 (least repair) | R′ satisfies P1 and P3, and R′ ⊆ R″ for every R″ satisfying P1 and P3 |
| P6 (idempotence) | ρ(ρ(R)) = ρ(R), where ρ(R) = R ∪ τ(R) |
| P2 (controlled expansion) | the expansion R′ ∖ ρ(R) beyond the least repair is empty (P5), or it is exhibited by a witness (§6) |

P4 (syntactic and semantic validity of the emitted rule) is established by re-compiling the
emitted rule with RuleProof and re-checking P1 and P3 on the compiled form. It is empirical as
far as backends are concerned (§7).

## 3. Theorems

### 3.1 Reduction to languages (Coq, `Robust.v`; earlier campaign)

- `universal_reduction` ("if"), `universal_reduction_converse` ("only if"; every event's
  assignment) and `universal_reduction_iff`: R is robust iff τ(L_v ∩ D) ⊆ L_v for every
  assignment v realised by a matched event. D enters by instantiating τ with τ ∩ (D × Σ*). Until
  2026-12-05 only the "if" direction was mechanised, although this line already said "iff".
  The manuscript-expansion review found this and the converse was then proved.
- `image_cover`, `image_conj`, `closed_conj`: compositional splitting.
- `hardening_p1`, `hardening_p3`: polarity-aware widening is monotone, and hardening is sound.

### 3.2 The repair lattice (Coq, `Pcc.v`, section `Lattice`, for an arbitrary relation τ)

- **`least_repair`.** ρ(L) = L ∪ τ(L) satisfies P1 and P3, and is contained in every language
  that does. Least repairs therefore always exist semantically. For a rational τ and a regular
  L, ρ(L) is regular (Elgot–Mezei; standard, not a contribution).
- **`rho_idempotent_iff`.** ρ is idempotent on L iff ρ(L) is τ-closed (P6 ⇔ robustness of the
  least repair).
- **`cl_least_closed`.** cl(L) = τ*(L) is the least τ-closed superset of L. This is the least
  repair against an attacker who may re-apply the generator.
- **`iterated_robust_iff`.** L is robust against the iterated attacker iff L is τ-closed.
- **`one_shot_suffices`** (with **`one_shot_iff`** for the equivalence). If ρ(L) is τ-closed,
  then cl(L) = ρ(L); conversely, cl(L) = ρ(L) implies that ρ(L) is closed. This gives a *decidable*
  per-rule criterion: for rational τ, ρ(L) is regular and the closure check is a regular
  inclusion. Under it, the least one-shot repair is also the least repair against the iterated
  attacker.

**Boundary (paper, known).** For general rational τ, cl(L) need not be regular. Example: the
length-increasing rewriting ab → aabb gives cl({ab}) ∩ a*b* = {aⁿbⁿ}. Robustness against
τ* is then undecidable in general; this is regular model checking (Bouajjani et al. 2000,
and the surrounding literature). Insertion-only relations give upward closures, which are
regular (Haines 1969). So non-regularity needs rewriting.

### 3.3 Non-existence of least repairs in Sigma's wildcard fragment (Coq, `NoLeast.v`; new)

*Mechanization note.* `formal/theories/NoLeast.v` proves (a)–(d) with no axioms. Two further
results were added after the internal review:

- the one-shot reading of P1/P3 (S ⊇ L and τ(L) ⊆ S): `R_least1`, `no_least_W1`,
  `no_minimal_W1`;
- Sigma's default **case-insensitive** matching through RuleProof's per-code-point fold
  (`CaseFold.ci_iff`): `Rci_not_W`, `no_least_W_ci`, `no_minimal_W_ci`. These assume that x,
  y, ^ and z are fixed by the fold and that only ^ folds to ^. That does **not** require x and
  y to be caseless. A lowercase letter is fixed by lowercase folding even though its uppercase
  partner folds onto it. `NoLeastLetters.v` instantiates the theorems with code points, ASCII
  lowercase folding and the rule `contains 'ab'` (`no_least_letters`, `no_minimal_letters`,
  `not_W_letters`, axiom-free). An earlier version of this contract said letters were only
  argued; that under-stated what had been proved.

The core proof follows
the paper proof with one simplification: it uses no disjunctive normal form. It proves a
"free positions" lemma by induction on the formula, `pb_free`: a word satisfying a positive
combination φ has at most size(φ) positions that cannot be changed freely. The key lemma
`W_overshoots` is stronger than (b): every W⁺ language that contains ρ(L) also contains a word
outside ρ(L). In the Coq statement, a robust repair is a superset of L that is closed under
caret insertion.

**Fragment.** W⁺ is the class of languages given by positive Boolean combinations (finite ∪
and ∩) of wildcard-pattern languages. A pattern is a word over Σ ∪ {*, ?}. This is what a
Sigma rule can express on one field without regular expressions and without negating
CommandLine atoms. W⁺ is closed under finite ∪ and ∩ by definition.

**Theorem W.** Let x, y, ^, z be distinct characters. Let R be the rule
`CommandLine|contains: 'xy'`, so L = Σ*xyΣ*. Let τ insert any number of '^' at any positions:
the CharacterInsertion modifier with character set {^}, as ArgFuscator does with carets for
cmd.exe. Then:

- (a) the least robust repair is ρ(L) = Σ*x^*yΣ*. It is regular, and is expressible with
  Sigma's `|re` modifier;
- (b) ρ(L) ∉ W⁺;
- (c) no robust repair in W⁺ is least;
- (d) no robust repair in W⁺ is even minimal.

**Proof.**

(a) *ρ(L) ⊆ Σ*x^*yΣ*.* If w ∈ L contains xy, then any insertion of ^'s turns that occurrence
into x^ᵏy, so the output contains a factor x^ᵏy.

*Σ*x^*yΣ* ⊆ ρ(L).* Let u contain a factor x^ᵏy. Deleting those k carets gives a word of L
that τ maps to u.

(b) Suppose ρ(L) = ⋃ᵢ Cᵢ with Cᵢ = ⋂ⱼ L(pᵢⱼ) (disjunctive normal form).

1. The words x^ⁿy (x, then n carets, then y), for n ≥ 0, all lie in ρ(L). There are
   infinitely many of them, so one Cᵢ contains x^ⁿy for infinitely many n.
2. Choose such an n with n > K = Σⱼ |pᵢⱼ|, and fix one match of x^ⁿy against each pᵢⱼ.
3. In a match, at most |pᵢⱼ| positions are matched by literal or `?` symbols. So at most K
   positions are fixed by some pattern.
4. Hence some caret position is matched by a `*` in every one of the chosen matches.
5. Replace that caret by z. Every pᵢⱼ still matches, because `*` matches any character, so
   the new word is in Cᵢ ⊆ ρ(L).
6. But the new word x^ᵃz^ᵇy contains no factor of the form x^ᵏy. So it is not in ρ(L).
   Contradiction.

(c) For a word w ∉ ρ(L), let m = |w| + 1 and

    M_w = ⋃_{k<m} L("*x" ^ᵏ "y*") ∪ L("*x" ^ᵐ "*y*").

1. M_w ∈ W⁺, and M_w ⊇ ρ(L): a factor x^ᵏy with k ≥ m matches the last pattern.
2. w ∉ M_w. The first patterns describe words of ρ(L). A match of the last pattern needs
   length ≥ m + 2 > |w|.
3. If S ∈ W⁺ were a least robust repair, then S ⊆ ⋂_w M_w = ρ(L) ⊆ S. So S = ρ(L) ∈ W⁺,
   contradicting (b).

(d) Let M ∈ W⁺ be a minimal robust repair.

1. For each w, M ∩ M_w ∈ W⁺ (closure under ∩).
2. M ∩ M_w ⊇ ρ(L), and M ∩ M_w ⊆ M. By minimality, M ∩ M_w = M, so M ⊆ M_w.
3. Hence M ⊆ ⋂_w M_w = ρ(L) ⊆ M, so M = ρ(L) ∈ W⁺, contradicting (b). ∎

**Relation to known theory (internal review finding 8; citations checked, see THEOREM_LEDGER, T18).**
Over a finite alphabet, whole-string wildcard patterns denote finite unions of languages
u₀Σ*u₁⋯Σ*u_k ('?' is a finite union of letters). Positive Boolean combinations of these are
the polynomial-closure level often called dot-depth (or Straubing–Thérien) level 1/2. That
class has an equational characterisation (Pin and Weil, polynomial closure), and its
separation and covering problems are decidable (Place and Zeitoun). Part (b) is therefore an
instance of a known decidable property, proved here directly. The repair-theoretic content is
the consequence for repair: (c) and (d) follow from (b), from M_w ∈ W⁺, and from the failure
of W⁺ to be closed under *infinite* intersections. Present Theorem W as an application of
this theory to rule repair, not as a new kind of language-theoretic result.

**Remark.** The argument needs only one insertion modifier. Rules restricted to W⁺ therefore
cannot be repaired optimally against even the simplest obfuscation. Least repairs exist once
`|re` is admitted: every regular language has a regular expression, though possibly a large
one (§4).

### 3.4 Certificates (Coq, `Pcc.v`)

All of these are over a finite class alphabet; §3.5 relates them to characters.

| Theorem | Statement |
|---|---|
| `stage_ok` | `check_stage A T B μ D = true` ⇒ L(B) = T(L(A)). μ is a functional bisimulation from the live product configurations of (A, T) to B; D is a set of dead configurations, closed under moves and containing no accepting configuration. |
| `incl_ok` | `check_incl S T inv = true` ⇒ L(S) ⊆ L(T). inv is an antichain-style inductive invariant over (source state, set of target states); target ε-closures are computed by a fuel-bounded iteration that is sound by construction. |
| `chain_ok` | composition of stage certificates |
| `robust_ok` | `check_robust A stages inv = true` ⇒ T_k ∘ ⋯ ∘ T_1 (L(A)) ⊆ L(A) |
| `repair_ok` | `check_repair` ⇒ P1 and P3 |
| `least_ok` | `check_least` ⇒ L(H) = L(A) ∪ chain(L(A)), and L(H) ⊆ H′ for every H′ with P1 and P3 (P5) |
| `evadable_ok` | `check_evadable` ⇒ c ∈ L(A), x ∈ chain({c}), x ∉ L(A), hence not robust |
| `accepts_ok`, `reject_ok`, `tr_ok_sound`, `wchain_sound` | membership, rejection-certificate and transducer-run soundness |
| `union_lang` | the union construction used by `least` |

**Completeness of the certificate formats (paper).**

- `incl`: when L(S) ⊆ L(T), the set of reachable pairs (q, ε-closed subset reached) is an
  invariant. The producer computes its antichain of minimal sets. The checker's fuel,
  |edges| + 1, bounds the length of shortest ε-paths, so the checker's closure is exact.
- `stage`: the forward-bisimulation quotient of the live product is a valid (B, μ, D).

So for these chains, every true robustness or least-repair statement has a certificate.
- *Alphabet.* This is a statement over the class alphabet. A PCC 2 (`*_c`) certificate exists
  for a true claim only when the character-level stages satisfy Proposition A's conditions
  (`kind_wf`, `cstage_wf`).
- *Size.* Completeness says nothing about size. Certificates can be exponentially large, and
  must be superpolynomial in the worst case unless NP = PSPACE.
- *Driver bound.* The driver rejects numbers of 2⁴⁰ or more.

**Certificate size (paper).** Robustness for regex rules against a single insertion transducer
is PSPACE-hard (§4). If every robust instance had a certificate of polynomial size, checkable
in polynomial time, the problem would be in NP, and PSPACE ⊆ NP would follow. Certificates
must therefore be superpolynomial in the worst case unless NP = PSPACE. This concerns the
instance class of the hardness proof (regular-expression rules, arbitrary insertion); it says
nothing about W⁺ rules or the ArgFuscator transducer.

### 3.5 Class abstraction (Proposition A; Coq, `ClassAbs.v`)

The producer partitions Σ into classes such that:

- every guard, label and set output is a union of classes;
- characters written by strings form singleton classes;
- the JavaScript case flip maps every class either onto a single class (onto suffices; when
  the target is the class itself, onto a finite set of the same size is a bijection and the
  producer writes a copy) or, for a singleton class, to a fixed **character** word: every character written by a
  multi-character flip, such as the 'S' of ß → "SS", is itself a singleton class.

**Proposition A.** Let L be a union of class-word languages (class-saturated), and let T be a
transducer with copy, set, string and flip outputs satisfying the conditions above. The
character-level image T(L) is class-saturated, and its class abstraction is the class-level
image of the class abstraction of L.

*Proof sketch.* Every output position depends on one input character:

- copy writes the same character;
- flip writes flip(c), and maps each class onto its target class;
- string and set outputs do not depend on the input character. A multi-character flip writes
  a fixed character word, and each of its characters is a singleton class.

Given a class-level run, choose input characters as follows: for a copy, the output character
itself; for a flip, its flip preimage; otherwise any character of the class. The resulting
input word is in L by saturation.

**Mechanisation (2026-12-05).** `formal/theories/ClassAbs.v` proves Proposition A in Coq, without
axioms. Characters are an arbitrary type C with a class map `cls : C → nat` onto `0..ncls-1`. A
character transducer has the shape of `Pcc.sft` (each transition reads at most one character and
writes at most one); each transition carries the class guard and class output that the producer
writes into the certificate, and `alpha` keeps only those. `wf_tr` states the conditions above
per transition: guards and set outputs are exactly class sets; a one-character flip maps every
guarded character into the output classes and is onto each of them from every guarded class; a
flip written as a class copy keeps each class and is onto within it. Strings and multi-character
flips are chains of singleton-set outputs, so "every character they write is a singleton class"
is the set-output condition. Theorems: `reflects_img` (if L is the class preimage of M, then T(L)
is the class preimage of alpha(T)(M)), `reflects_chain` (the same for chains), and
`robust_chars`, `repair_chars`, `least_chars` (a passing `robust_ok`, `repair_ok` or `least_ok`
on the abstracted chain gives robustness, P1+P3, and P1+P3+P5 for the character languages).
`Example wf_nonvacuous` shows the conditions are satisfiable with a non-trivial flip.

What is *not* mechanised: that RuleProof's `sfa.SFT` stages, whose transitions may write strings,
are faithfully expanded into one-output transitions, and that the producer's partition actually
satisfies `wf` (`pcert.Partition`, `_flip_refine`, `_flip_word`, `csft_of`). The checker sees only
the class-level objects and cannot check `wf`, which mentions characters.

**Runtime check of the conditions.** `pcert.check_wf(P, stages)` re-derives the conditions for
the actual character-level stages from the raw JavaScript case-flip table and the partition,
without using `_flip_refine` or `_flip_word`: a partition of the code space into nonempty
classes; exact class unions for guards, labels and set outputs; singleton classes for string
characters; and, for every flip class, a uniform multi-character word over singleton classes or
an image equal to exactly one class. The producers (`certify.certify_group`,
`exp_certify.task_least`) call it before building a certificate, and records carry
`wf_checked`. It passes on the 48 (tool, profile) stage sets of the v2 sample
(`experiments/infinity/data/wf_corpus.json`). Its tests include the R1-1 partition and a
non-onto flip, both rejected. It replaces trust in the refinement code by trust in a shorter,
independent check.

**Runtime check of the emitted class transducers.** `pcert.check_csft(P, kind, stage, C)`
re-derives, from the character stage, the partition and the raw flip table, the class
abstraction (`alpha`) of the stage's one-output expansion. It then requires the emitted `C` to
have exactly those paths: same initial and final states, fresh states only as chain
interiors, and the path multiset equal. `certify.convert` runs it on every stage of every
certificate. With `check_wf` and `ClassAbs.reflects_chain`, the producer-side obligation of
Proposition A is checked on every certificate. It passes on the 48 corpus stage sets
(85,899 paths, `experiments/infinity/data/wf_csft_corpus.json`). It rejects a wrong set
output, a dropped chain step, and the stale-cache transducer of R3-2, which `check_wf` alone
accepted.

**Second implementation of `check_wf`.** `experiments/infinity/scripts/wf_bruteforce.py`
checks the same conditions pointwise over all 1,114,112 code points: a class array, guard masks
and the case flip as an array of targets. It shares no code with `check_wf`. On one pair per
tool profile of the v3 records, 45 of 45 pass both checks and the two agree everywhere. In the
mutation check, 45 corrupted partitions (one code point moved to another class) are each
rejected by both (`experiments/infinity/data/wf_bruteforce.json`).

The checks are unverified Python. They replace trust in the producer by trust in about 200
lines written separately from it. For `check_wf` there is also a second, independent
implementation that agrees with it on the corpus.

**What remains trusted on the class-transducer path.** This depends on the certificate format.

*PCC 1 certificates* (every E1, E2 and E3 result so far). Everything below is outside Coq.
1. The character-level transducers model ArgFuscator faithfully (item 4 of §5; tested by
   differential tests and by independent replay of witnesses).
2. The `wf` conditions hold on the actual partition. This is checked at run time by two
   independent Python implementations.
3. The emitted class transducers are `alpha` of the one-output expansion. This is checked at
   run time by `check_csft`.
4. The one-output expansion preserves the relation of an `sfa.SFT` whose transitions write
   strings. It replaces a transition that writes w = a1…an by a chain of n transitions through
   fresh states, the first reading the input symbol (or ε) and writing a1, the others reading
   ε and writing ai. The argument is a short paper proof (a run of the original corresponds
   one-to-one to a run of the chain that enters it at the source and leaves at the target,
   because the fresh states have no other transitions). `check_csft` verifies that the fresh
   states are chain interiors, which is the structural premise of that argument.

*PCC 2 certificates* (`formal/theories/CharStage.v`, added 2026-12-05). Items 2 and 3 are
inside the Coq-extracted checker.
- The certificate carries the character-level one-output expansion of every stage: tables of
  guards (character intervals with their class intervals), outputs (none, copy, character set
  with its class set, one-character flip into a class set, one-character flip written as a
  class copy) and kinds, plus a one-character case-flip table.
- The checker computes each class transducer itself, as `alpha` of the character transducer
  (`stage_of`). Item 3 therefore holds by construction.
- It decides `wf` for every kind (`check_cctx`). The class function is given by segments
  (start, class). Two characters are equivalent when every segment start is ≤ both or ≤ neither.
  Every quantity in `wf` agrees on equivalent characters: class, membership in intervals whose
  bounds are starts, flip-table lookups whose keys and values are starts, and the classes of a
  character's flip preimages. Every character is equivalent to a start. So `wf` holds for all
  characters iff it holds on the starts, a finite check. Item 2 is therefore machine-checked.
- `robust_c_ok`, `repair_c_ok` and `least_c_ok` state the checker's verdicts for characters,
  with every premise of `ClassAbs` discharged. All three are axiom-free.
- What stays trusted for PCC 2:
  - items 1 and 4: that the character stages in the certificate are ArgFuscator's generator.
    `pcert.ccsft_of` writes them; `pcert.char_projection_matches` checks that they project onto
    the class stages the chain was computed with;
  - that the flip table, completed by the identity, is JavaScript's case flip on every
    character that an F or FC kind guards. In particular, no such guard may contain a character
    whose JavaScript flip has several characters (such as U+00DF → "SS"): the table omits these
    characters, so the checker models their flip as the identity (R5-2; a hand-written
    certificate with an FC kind on {U+00DF} is VERIFIED for L = {ß} although JavaScript flips ß
    out of L). The table is written from `sfa.js_tables`. `pcert.ccsft_of` never puts such a
    character under an F or FC kind: it writes multi-character flips as chains of set edges.
    Moving this check into the checker (with the multi-character keys listed in the certificate)
    is open;
  - the driver's class function: the class table split at the flip points, plus one class
    for code points above 0x10FFFF;
  - the binding of the class automaton A to the rule (§5, item 3).
- Format rules enforced by the driver (MALFORMED, exit 2), added after R5:
  - output 0 is `N`. The checker also checks the default kind (None, 0), and an unguarded flip
    there would reject a true claim (R5-1);
  - every kind names an existing guard and output, and every csft edge names an existing kind;
    otherwise `nth` defaults would silently certify a different transducer from the one the file
    appears to state (R5-3);
  - flip keys are not repeated (R5-5);
  - `_c` claims need a `PCC 2` header (R5-6).
- Tests (`tests/test_pcc2.py`): producer certificates are VERIFIED. A guard widened by one code
  point, a changed flip entry, a deleted entry whose partner is still listed, or a changed set
  output is REJECTED. Dangling indices, repeated flip keys and a non-N output 0 are MALFORMED.
  On the test's random instances, the PCC 2 verdict agrees with the PCC 1 verdict. R5 found 6 of
  60 disagreements on a wider random distribution (all with a flip as output 0, now excluded by
  the format) and none in 200 instances once output 0 was N. Deleting both entries of a pair is
  not necessarily REJECTED: the identity is then used for both characters, which can leave the
  claim true.
- On a real chain (arcsoc / wmic, 317 classes, 1.25 MB) the check takes 6 s of CPU. The class
  check of the same chain takes about 5 s.
- E1c re-certifies the E1 pairs in PCC 2 (EXPERIMENT_REGISTRY).

Consequently, class-level inclusions and equalities transfer to characters. The checker
verifies the class-level statements. The conditions are enforced by the producer, which raises an error unless every mask is exact
and every flip uniform, refines the partition until each flip maps its class *onto* its target
class, and makes every character
written by a multi-character flip a singleton (`pcert._multi_flip_chars`). For PCC 1
certificates they are **not** re-verified by the checker: that the producer meets them is part
of the trusted computing base (§5). For PCC 2 certificates the checker decides them. In both
cases, that they suffice is machine-checked.

*Correction (internal review finding 1).* The first version allowed a fixed *class* word.
Multi-character flip outputs could then share a class with other characters: 'S' shared one
with 'I'. The class-level image over-approximated the character-level image. A VERIFIED
`least` claim could therefore be false at character level: the least repair of {ß} under
optional flipping accepted "II". Robustness claims were not affected, because
over-approximation keeps them sound.

The defect was found before any least-repair experiment was run. Two regression tests now
fail if it is reintroduced:

- `test_multi_character_flip_least_is_exact`;
- `test_class_abstraction_differential`, which compares class-level and character-level
  images on random instances.

The differential test also exposed a second producer defect. A flip-word cache keyed by
`id(partition)` returned stale entries after a partition was freed. It is now stored on the
partition. The `id()`-keyed caches in OMEGA's code were audited. Each either checks object
identity or keeps its key object alive, so none is affected.

## 4. Complexity (paper)

- **Robustness.** Deciding τ(L ∩ D) ⊆ L is in PSPACE when:
  - L and D are given by NFAs or regexes;
  - τ is a composition of SFTs whose label predicates are evaluable in polynomial space, such as
    the code-point interval sets used here.

  The method is a nondeterministic on-the-fly product with a subset construction for the right-hand
  side (Savitch). Over a merely decidable label algebra the problem can lie outside PSPACE
  (internal review CH-B-2: a predicate whose emptiness encodes a decidable set outside PSPACE).
  Rules reduce to this case through T1, by enumerating the realisable assignments in
  polynomial space.
- **Hardness.** Robustness is PSPACE-hard already for a regex rule and one insertion
  transducer that inserts arbitrary characters. Reduction from regex universality (Meyer and
  Stockmeyer, 1972):
  - if ε ∉ L(r), output a fixed non-robust instance;
  - otherwise output L = L(r). Insertion maps {ε} onto Σ*, so τ(L) ⊆ L iff L = Σ*.
- **Least-repair size.** The least repair has an NFA of size O(|A|·|T_1|⋯|T_k|) before
  reduction, which is polynomial for a fixed chain length. Regular expressions for NFA
  languages can be exponentially larger in general (Ehrenfeucht and Zeiger 1976; Gruber and
  Holzer 2008). Whether the images arising here attain that bound is open. Sizes are reported
  empirically.
- **Certificate checking.** `check_stage` is polynomial in |μ| + |D| times the edge degrees
  and class-set sizes. `check_incl` is O(|inv| · edges · |class set| · |target state set|) up
  to the costs of map lookups.

## 5. Trusted computing base

To *accept* a certified statement about classes and automata, one trusts:

1. the Coq 8.18 kernel, the extraction (with `nat` mapped to OCaml `int`, and the directives
   `Nat.max`/`Nat.min` ↦ `Stdlib.max`/`Stdlib.min` in `PccExtract.v`), and the OCaml compiler
   and runtime;
2. `pcc/driver.ml`, the parser. For PCC 1, the class-table validation (partition of
   [0, 0x10FFFF], labels within range) does not matter for the class-level statement, because
   the Coq checker never reads the table. It matters only for item 5. For PCC 2 the table *is*
   the class function (`char_ctx` builds the segments from it), so the character-level
   statement is about the documented table only because `validate_classes` checks it. Soundness
   relative to the segments does not depend on it (R5-4).

To *interpret* the statement as being about a Sigma rule and ArgFuscator, one further trusts
the **binding**:

3. RuleProof's Sigma compiler, and the translation of atoms to automata (`universal.language`,
   `solver.atom_nfa`), including case folding;
4. the ArgFuscator model: the stage transducers of `argfuscator_global`, and the claim
   τ_p ⊆ τ⁺_p (differential tests in `tests/test_argfuscator_global.py`; independent replay of
   counterexamples, `independent/argfuscator-replay`);
5. for PCC 1 certificates: that the producer meets the class abstraction conditions of
   Proposition A (their sufficiency is proved in `ClassAbs.v`). For PCC 2 certificates the
   checker decides them (`CharStage.v`); what remains is that the character stages in the
   certificate and its flip table are the model's (§3.5). In both formats: the producer code
   that builds the certified objects. A certificate is **not** bound to a rule or a profile by the checker:
   `pcc-check` verifies whatever automata and transducers the file contains, and `meta` lines
   are unchecked text. The binding code is trusted:
   - `certify.stage_sfts`: the stage composition Domain, BMP, Tokenise, TypeOK, the modifier
     stages, then Erase;
   - `certify.charsets` and `certify.convert`;
   - `pcert.check_wf` (it re-checks the partition conditions on every certificate the experiments
     produce; with it, a defect in `pcert.Partition`, `_flip_refine` or `_flip_word` is detected
     rather than trusted), `cnfa_of`, `csft_of` and
     `csft_restrict`.

   Their checks raise exceptions rather than using `assert`, so they still run under
   `python -O`;
6. the group cover: assignments skipped as unrealisable are decided by RuleProof's solver. The
   number of such claims is reported per certificate set. The reduction itself is Coq
   (`universal_reduction`);
7. the definition of the trimmed domain (when used), and the BMP restriction (§1);
8. for the labels NOT_CERTIFIED / UNSOUND? only: a τ⁺ counterexample is re-checked against the
   exact generator on one concretisation, the least character of each class.
   - EXACT is conclusive.
   - SPURIOUS_FOR_REPRESENTATIVE is not: another concretisation might be an exact output.

   These labels never produce a CERTIFIED verdict.

The certificate's `meta` lines record the rule file, tool and profile. Hashes of the inputs
are recorded by the experiment scripts.

## 6. Outcome vocabulary

| Outcome | Meaning | Evidence |
|---|---|---|
| ROBUST (certified) | every realisable group has a verified `robust` certificate | certificate + `pcc-check` VERIFIED |
| ROBUST (engine) | engine verdict without certificate (budget) | engine only |
| EVADABLE | exact counterexample (c, x, trace), independently replayed | replay + optional `evadable` certificate (τ⁺ level) |
| CERTIFIED_REPAIR | P1 + P3 verified for every group | `repair` certificates |
| OPTIMAL_REPAIR | P5: least repair, verified for every group | `least` certificates |
| AVOIDABLE_EXPANSION | a repair contains words outside the least repair | witness word in L(H) ∖ ρ(L) |
| NO_LEAST_IN_FRAGMENT | the fragment admits no least repair | Theorem W (instance class) |
| UNDETERMINED / TIMEOUT / UNSUPPORTED | no decision within budget, or outside the fragment | reason recorded |

## 7. Out of scope

- Executable semantics: whether an ArgFuscator output behaves like the original command
  (Beukema checks this empirically; not re-established here).
- Procedure-level re-realisation (SPECTRA, IEEE S&P 2026): not modelled. Robustness here never
  means robustness to that attacker.
- Backend query semantics (KQL, SPL, Elastic) after pySigma conversion: not verified.
