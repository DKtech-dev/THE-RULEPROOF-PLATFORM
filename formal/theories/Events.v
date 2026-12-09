(** * Events.v -- events, field atoms, rule semantics, claims, witnesses, redundancy.

    Event model (docs/concepts/semantics.md, "Events and inputs for scalar-v1"): an event is a
    finite flat map from exact field names to "null" or a string; a field not in the map is
    absent.  We model an event as a total function [F -> fval V] where [fval] is
    Absent | Null | Str v.  Every finite map is such a function ([of_alist]); conversely a
    formula only looks at finitely many fields, so any satisfying function can be cut down to a
    finite map ([finite_witness]).  Unsatisfiability/subsumption results proved for ALL
    functions therefore hold for all finite-map events.

    An atom is an abstract decidable predicate on the value of ONE field ([afield], [apred]):
    the sole property of atoms that the certificate checker relies on is this field locality.
    Concrete atoms (wildcard items, literals, null, exists) are instantiated in
    ScalarOracle.v and CertV1.v. *)

From Coq Require Import List Bool.
From RuleProof Require Import Kleene.
Import ListNotations.

Section Events.

Variable F : Type.                     (* field names *)
Hypothesis F_eq_dec : forall x y : F, {x = y} + {x <> y}.
Variable V : Type.                     (* string values (abstract; strings of code points later) *)

Inductive fval : Type := Absent | Null | Str (v : V).

Definition event : Type := F -> fval.

(** Finite maps (association lists, first binding wins) are events. *)
Definition of_alist (l : list (F * option V)) : event :=
  fun f =>
    match find (fun p => if F_eq_dec (fst p) f then true else false) l with
    | Some (_, Some v) => Str v
    | Some (_, None) => Null
    | None => Absent
    end.

(** Abstract atoms: a field and a decidable predicate on that field's value. *)
Variable At : Type.
Variable afield : At -> F.
Variable apred : At -> fval -> bool.

Definition holds (e : event) (a : At) : bool := apred a (e (afield a)).

(** A rule (or any detection formula) denotes the set of events on which it evaluates to true. *)
Definition sat (e : event) (phi : form At) : bool := eval2 (holds e) phi.
Definition denotes (phi : form At) : event -> Prop := fun e => sat e phi = true.

Definition unsat (phi : form At) : Prop := forall e, sat e phi = false.
Definition subsumes (A B : form At) : Prop := forall e, sat e A = true -> sat e B = true.
Definition equiv (A B : form At) : Prop := forall e, sat e A = sat e B.

(** ** Claim formulas used by the certificate checker *)
Definition claim_unsat (A : form At) : form At := FNot A.
Definition claim_subsumes (A B : form At) : form At := FOr (FNot A) B.
Definition claim_equiv (A B : form At) : form At :=
  FOr (FAnd A B) (FAnd (FNot A) (FNot B)).

Definition valid (psi : form At) : Prop := forall e, sat e psi = true.

Lemma valid_unsat : forall A, valid (claim_unsat A) <-> unsat A.
Proof.
  unfold valid, unsat, sat, claim_unsat; simpl; split; intros H e; specialize (H e).
  - destruct (eval2 (holds e) A); simpl in *; congruence.
  - rewrite H; reflexivity.
Qed.

Lemma valid_subsumes : forall A B, valid (claim_subsumes A B) <-> subsumes A B.
Proof.
  unfold valid, subsumes, sat, claim_subsumes; simpl; split.
  - intros H e HA. specialize (H e). rewrite HA in H. exact H.
  - intros H e. destruct (eval2 (holds e) A) eqn:E; simpl; auto.
Qed.

Lemma valid_equiv : forall A B, valid (claim_equiv A B) <-> equiv A B.
Proof.
  unfold valid, equiv, sat, claim_equiv; simpl; split.
  - intros H e. specialize (H e).
    destruct (eval2 (holds e) A), (eval2 (holds e) B); simpl in *; congruence.
  - intros H e. rewrite H. destruct (eval2 (holds e) B); reflexivity.
Qed.

(** Subsumption A <= B is unsatisfiability of A /\ ~B; a dead rule is an unsatisfiable rule. *)
Lemma subsumes_iff_unsat : forall A B, subsumes A B <-> unsat (FAnd A (FNot B)).
Proof.
  unfold subsumes, unsat, sat; simpl; split.
  - intros H e. destruct (eval2 (holds e) A) eqn:E; simpl; auto.
    rewrite (H e E). reflexivity.
  - intros H e HA. specialize (H e). rewrite HA in H. simpl in H.
    destruct (eval2 (holds e) B); simpl in *; congruence.
Qed.

Lemma equiv_iff_two_unsat :
  forall A B, equiv A B <-> unsat (FAnd A (FNot B)) /\ unsat (FAnd B (FNot A)).
Proof.
  unfold equiv, unsat, sat; simpl; split.
  - intros H; split; intros e; rewrite (H e); destruct (eval2 (holds e) B); reflexivity.
  - intros [H1 H2] e. specialize (H1 e). specialize (H2 e).
    destruct (eval2 (holds e) A), (eval2 (holds e) B); simpl in *; congruence.
Qed.

(** ** Part 5a: witness-based refutation *)
Theorem witness_refutes_subsumption :
  forall A B e, sat e A = true -> sat e B = false -> ~ subsumes A B.
Proof. intros A B e HA HB H. rewrite (H e HA) in HB. discriminate. Qed.

Theorem witness_refutes_unsat : forall A e, sat e A = true -> ~ unsat A.
Proof. intros A e HA H. rewrite (H e) in HA. discriminate. Qed.

Theorem witness_refutes_equiv : forall A B e, sat e A <> sat e B -> ~ equiv A B.
Proof. intros A B e Hne H. apply Hne, H. Qed.

(** ** Field locality and finite witnesses *)
Lemma sat_local : forall phi e e',
  (forall a, In a (atoms phi) -> e (afield a) = e' (afield a)) -> sat e phi = sat e' phi.
Proof.
  unfold sat. induction phi; intros e e' H; simpl in *; auto.
  - unfold holds. rewrite H; auto.
  - rewrite (IHphi e e' H). reflexivity.
  - rewrite (IHphi1 e e'), (IHphi2 e e'); auto using in_or_app.
  - rewrite (IHphi1 e e'), (IHphi2 e e'); auto using in_or_app.
Qed.

Definition to_entry (e : event) (f : F) : list (F * option V) :=
  match e f with Absent => [] | Null => [(f, None)] | Str v => [(f, Some v)] end.

Lemma of_alist_agree : forall (e : event) (fs : list F) f,
  In f fs -> of_alist (flat_map (to_entry e) fs) f = e f.
Proof.
  intros e fs f Hin. unfold of_alist.
  induction fs as [|g fs IH]; [destruct Hin|].
  simpl. unfold to_entry at 1.
  destruct (F_eq_dec g f) as [->|Hne].
  - destruct (e f) eqn:E; simpl.
    + destruct (find _ (flat_map (to_entry e) fs)) as [[h [v|]]|] eqn:Ef; auto.
      * apply find_some in Ef. destruct Ef as [Hin' Heq].
        destruct (F_eq_dec (fst (h, Some v)) f) as [Hh|]; [|discriminate]. simpl in Hh; subst h.
        apply in_flat_map in Hin'. destruct Hin' as [g [_ Hg]]. unfold to_entry in Hg.
        destruct (e g) eqn:Eg; simpl in Hg; [destruct Hg| |];
          destruct Hg as [Hg|[]]; inversion Hg; subst; congruence.
      * apply find_some in Ef. destruct Ef as [Hin' Heq].
        destruct (F_eq_dec (fst (h, None)) f) as [Hh|]; [|discriminate]. simpl in Hh; subst h.
        apply in_flat_map in Hin'. destruct Hin' as [g [_ Hg]]. unfold to_entry in Hg.
        destruct (e g) eqn:Eg; simpl in Hg; [destruct Hg| |];
          destruct Hg as [Hg|[]]; inversion Hg; subst; congruence.
    + destruct (F_eq_dec f f); [reflexivity|congruence].
    + destruct (F_eq_dec f f); [reflexivity|congruence].
  - destruct Hin as [->|Hin]; [congruence|].
    destruct (e g); simpl; auto.
    + destruct (F_eq_dec g f); [congruence|]. auto.
    + destruct (F_eq_dec g f); [congruence|]. auto.
Qed.

(** Any satisfying event can be replaced by a finite map with the same truth value. *)
Theorem finite_witness : forall phi e,
  exists l, sat (of_alist l) phi = sat e phi.
Proof.
  intros phi e. exists (flat_map (to_entry e) (map afield (atoms phi))).
  apply sat_local. intros a Ha. apply of_alist_agree. apply in_map. exact Ha.
Qed.

End Events.

Arguments Absent {V}.
Arguments Null {V}.
Arguments Str {V} v.

(** ** Part 5b: redundant search identifiers (analyses.redundant_identifiers)

    A rule is a condition [R : form I] over search identifiers, each identifier [x] denoting a
    search formula [S x : form At] (matcher._eval_tree with an [ident] callback; the solver path
    flattens it with sigma.cond_to_formula, modelled by [bind]).  Python computes the variant
    rule with [cond_to_formula(rule.cond_ast, dict(rule.ids, **{name: constant}))], i.e. it
    replaces the identifier's search by the constant TRUE/FALSE, and declares equivalence when
    both [solve(And(f, Not(g)))] and [solve(And(g, Not(f)))] are UNSAT ([_equivalent]). *)
Section Redundancy.
Variables (F V At I : Type).
Variable afield : At -> F.
Variable apred : At -> fval V -> bool.
Hypothesis I_eq_dec : forall x y : I, {x = y} + {x <> y}.

Notation sat := (sat F V At afield apred).
Notation unsat := (unsat F V At afield apred).
Notation equiv := (equiv F V At afield apred).

Fixpoint subst_id (x : I) (b : bool) (R : form I) : form I :=
  match R with
  | FTrue => FTrue
  | FFalse => FFalse
  | FAtom y => if I_eq_dec x y then (if b then FTrue else FFalse) else FAtom y
  | FNot f => FNot (subst_id x b f)
  | FAnd f g => FAnd (subst_id x b f) (subst_id x b g)
  | FOr f g => FOr (subst_id x b f) (subst_id x b g)
  end.

Definition upd (rho : I -> bool) (x : I) (b : bool) : I -> bool :=
  fun y => if I_eq_dec x y then b else rho y.

Lemma eval2_subst_id : forall R rho x b, eval2 rho (subst_id x b R) = eval2 (upd rho x b) R.
Proof.
  induction R; intros rho x b; simpl; auto.
  - unfold upd. destruct (I_eq_dec x a); destruct b; reflexivity.
  - rewrite IHR; reflexivity.
  - rewrite IHR1, IHR2; reflexivity.
  - rewrite IHR1, IHR2; reflexivity.
Qed.

Definition const (b : bool) : form At := if b then FTrue else FFalse.
Definition upd_search (S : I -> form At) (x : I) (b : bool) : I -> form At :=
  fun y => if I_eq_dec x y then const b else S y.

(** Python's variant (replace the identifier's search by a constant) is the substituted
    condition. *)
Lemma variant_is_subst : forall S R x b,
  bind (upd_search S x b) R = bind S (subst_id x b R).
Proof.
  induction R; intros x b; simpl; auto.
  - unfold upd_search. destruct (I_eq_dec x a); destruct b; reflexivity.
  - rewrite IHR; reflexivity.
  - rewrite IHR1, IHR2; reflexivity.
  - rewrite IHR1, IHR2; reflexivity.
Qed.

Definition rule_of (S : I -> form At) (R : form I) : form At := bind S R.

(** X is redundant iff R == R[X:=true] or R == R[X:=false]. *)
Definition redundant_with (S : I -> form At) (R : form I) (x : I) (b : bool) : Prop :=
  equiv (rule_of S R) (rule_of S (subst_id x b R)).
Definition redundant (S : I -> form At) (R : form I) (x : I) : Prop :=
  redundant_with S R x true \/ redundant_with S R x false.

(** Each disjunct is exactly the pair of UNSAT checks of [analyses._equivalent]
    ([solve(And(f, Not(g)))] and [solve(And(g, Not(f)))] with g the variant rule). *)
Theorem redundant_with_iff_two_unsat : forall S R x b,
  redundant_with S R x b <->
  unsat (FAnd (bind S R) (FNot (bind (upd_search S x b) R))) /\
  unsat (FAnd (bind (upd_search S x b) R) (FNot (bind S R))).
Proof.
  intros S R x b. unfold redundant_with, rule_of.
  rewrite <- variant_is_subst.
  apply equiv_iff_two_unsat.
Qed.

Theorem redundant_iff_unsat_checks : forall S R x,
  redundant S R x <->
  (unsat (FAnd (bind S R) (FNot (bind (upd_search S x true) R))) /\
   unsat (FAnd (bind (upd_search S x true) R) (FNot (bind S R)))) \/
  (unsat (FAnd (bind S R) (FNot (bind (upd_search S x false) R))) /\
   unsat (FAnd (bind (upd_search S x false) R) (FNot (bind S R)))).
Proof.
  intros S R x. unfold redundant.
  rewrite !redundant_with_iff_two_unsat. tauto.
Qed.

(** Meaning of a one-sided verdict ("true"): on every event, forcing X to [b] does not change
    the rule's value. *)
Theorem redundant_with_pointwise : forall S R x b,
  redundant_with S R x b <->
  forall e, eval2 (upd (fun y => sat e (S y)) x b) R = eval2 (fun y => sat e (S y)) R.
Proof.
  intros S R x b. unfold redundant_with, equiv, rule_of, sat.
  split; intros H e; specialize (H e).
  - rewrite !eval2_bind, eval2_subst_id in H. symmetry. exact H.
  - rewrite !eval2_bind, eval2_subst_id. symmetry. exact H.
Qed.

(** Meaning of the "both" verdict: on every event the rule's value is the same whatever value
    X is given, i.e. X never affects whether the rule matches. *)
Theorem redundant_both_irrelevant : forall S R x,
  redundant_with S R x true -> redundant_with S R x false ->
  forall e b, eval2 (upd (fun y => sat e (S y)) x b) R = sat e (rule_of S R).
Proof.
  intros S R x Ht Hf e b.
  unfold rule_of, sat at 2. rewrite eval2_bind.
  destruct b; [apply (proj1 (redundant_with_pointwise S R x true) Ht)
              |apply (proj1 (redundant_with_pointwise S R x false) Hf)].
Qed.

End Redundancy.
