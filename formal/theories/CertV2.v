(** * CertV2.v -- the v2 decision-tree certificate ("ruleproof-refutation-v2") and its checker.

    Python correspondence (src/ruleproof/certificate.py):
    - [tbl]          : the atom table [_Atoms.atoms] (one entry per detection map item).
    - [rule]         : a rule's condition flattened over atom indices ([_parse_v2] builds the
                       condition tree and the search trees; [eval3_bind] in Kleene.v shows that
                       evaluating the tree with an identifier callback equals evaluating the
                       flattened formula).
    - [closed_py]    : [_closed_v2] (claim "unsat" / "subsumes" / "equivalent").
    - [cert]         : the JSON proof: 0 | ["empty", field] | [atom, false_child, true_child].
    - [check]        : the recursive [check] inside [verify_v2].
    - [field_lits]   : the literal list built by [_empty_check].
    - [empty]        : the emptiness oracle ([_empty_check]/[_realizable]); here a PARAMETER with
                       the explicit soundness hypothesis [empty_sound].  ScalarOracle.v defines
                       a concrete oracle for the scalar profile and DISCHARGES this hypothesis.

    Main theorem: [check_sound]: if [check [] t = true] then the claim formula is true on every
    event; corollaries [v2_unsat_sound], [v2_subsumes_sound], [v2_equiv_sound]. *)

From Coq Require Import List Bool Arith Lia.
From RuleProof Require Import Kleene Events.
Import ListNotations.

Section CertV2.

Variables F V At : Type.
Hypothesis F_eq_dec : forall x y : F, {x = y} + {x <> y}.
Variable afield : At -> F.
Variable apred : At -> fval V -> bool.

(** The atom table. *)
Variable tbl : list At.

Definition atom_truth (e : event F V) (i : nat) : bool :=
  match nth_error tbl i with Some a => holds F V At afield apred e a | None => false end.

(** Rules are formulas over atom indices. *)
Definition rsat (e : event F V) (phi : form nat) : bool := eval2 (atom_truth e) phi.

(** Rule formulas over indices denote formulas over atoms (indices out of range are never
    produced by the parser; we map them to false). *)
Definition deref (i : nat) : form At :=
  match nth_error tbl i with Some a => FAtom a | None => FFalse end.

Lemma rsat_deref : forall e phi, rsat e phi = sat F V At afield apred e (bind deref phi).
Proof.
  intros e phi. unfold rsat, sat. rewrite eval2_bind. apply eval2_ext.
  intros i. unfold atom_truth, deref. destruct (nth_error tbl i); reflexivity.
Qed.

(** ** Claims (_closed_v2) *)
Inductive claim : Type :=
| CUnsat (A : form nat)
| CSubsumes (A B : form nat)
| CEquiv (A B : form nat).

Definition tv_eqb (x y : tv) : bool :=
  match x, y with
  | Some a, Some b => Bool.eqb a b
  | None, None => true
  | _, _ => false
  end.

(** Line-by-line model of [_closed_v2]:
<<
    left = _eval_v2(parsed[0], assignment)
    if claim == "unsat": return left is False
    if claim == "subsumes" and left is False: return True
    right = _eval_v2(parsed[1], assignment)
    if claim == "subsumes": return right is True
    return left is not None and left == right
>> *)
Definition closed_py (c : claim) (sigma : nat -> tv) : bool :=
  match c with
  | CUnsat A => tv_eqb (eval3 sigma A) (Some false)
  | CSubsumes A B =>
      tv_eqb (eval3 sigma A) (Some false) || tv_eqb (eval3 sigma B) (Some true)
  | CEquiv A B =>
      match eval3 sigma A with
      | None => false
      | Some l => tv_eqb (Some l) (eval3 sigma B)
      end
  end.

Definition claim_form (c : claim) : form nat :=
  match c with
  | CUnsat A => FNot A
  | CSubsumes A B => FOr (FNot A) B
  | CEquiv A B => FOr (FAnd A B) (FAnd (FNot A) (FNot B))
  end.

(** [_closed_v2] closes a leaf exactly when the claim formula is three-valued TRUE. *)
Theorem closed_py_iff : forall c sigma,
  closed_py c sigma = true <-> eval3 sigma (claim_form c) = Some true.
Proof.
  intros [A|A B|A B] sigma; simpl;
    destruct (eval3 sigma A) as [[|]|]; try destruct (eval3 sigma B) as [[|]|];
    simpl; split; intros H; try reflexivity; try discriminate.
Qed.

(** ** Certificates *)
Inductive cert : Type :=
| CLeaf                                  (* JSON 0 *)
| CEmpty (f : F)                         (* JSON ["empty", f] *)
| CSplit (i : nat) (t0 t1 : cert).       (* JSON [i, false_child, true_child] *)

Definition asg := list (nat * bool).

Fixpoint lookup (s : asg) (i : nat) : tv :=
  match s with
  | [] => None
  | (j, b) :: s' => if Nat.eqb i j then Some b else lookup s' i
  end.

Definition assigned (s : asg) (i : nat) : bool :=
  match lookup s i with Some _ => true | None => false end.

(** The literals of an emptiness leaf: assigned atoms whose field is [f] (_empty_check). *)
Fixpoint field_lits (s : asg) (f : F) : list (At * bool) :=
  match s with
  | [] => []
  | (i, b) :: s' =>
      match nth_error tbl i with
      | Some a => if F_eq_dec (afield a) f then (a, b) :: field_lits s' f else field_lits s' f
      | None => field_lits s' f
      end
  end.

(** The emptiness oracle and its soundness hypothesis: if it answers [true] for literals that
    all concern field [f], no field value satisfies all of them. *)
Variable empty : F -> list (At * bool) -> bool.
Hypothesis empty_sound :
  forall f lits,
    (forall a b, In (a, b) lits -> afield a = f) ->
    empty f lits = true ->
    forall v : fval V, ~ (forall a b, In (a, b) lits -> apred a v = b).

Variable the_claim : claim.

(** The checker ([check] in [verify_v2]; budgets, deadline and JSON typing are not modelled). *)
Fixpoint check (s : asg) (t : cert) : bool :=
  match t with
  | CLeaf => closed_py the_claim (lookup s)
  | CEmpty f =>
      match field_lits s f with
      | [] => false                       (* bool(literals) and ... *)
      | lits => empty f lits
      end
  | CSplit i t0 t1 =>
      (i <? length tbl) && negb (assigned s i) &&
      check ((i, false) :: s) t0 && check ((i, true) :: s) t1
  end.

(** An event agrees with an assignment. *)
Definition agrees (e : event F V) (s : asg) : Prop :=
  forall i b, In (i, b) s -> atom_truth e i = b.

Lemma lookup_In : forall s i b, lookup s i = Some b -> In (i, b) s.
Proof.
  induction s as [|[j c] s IH]; intros i b H; simpl in *; [discriminate|].
  destruct (Nat.eqb i j) eqn:E.
  - apply Nat.eqb_eq in E; subst. inversion H; subst. left; reflexivity.
  - right. apply IH. exact H.
Qed.

Lemma field_lits_spec : forall s f a b,
  In (a, b) (field_lits s f) ->
  exists i, In (i, b) s /\ nth_error tbl i = Some a /\ afield a = f.
Proof.
  induction s as [|[j c] s IH]; intros f a b H; simpl in *; [destruct H|].
  destruct (nth_error tbl j) as [a'|] eqn:E.
  - destruct (F_eq_dec (afield a') f).
    + destruct H as [H|H].
      * inversion H; subst. exists j. auto.
      * destruct (IH f a b H) as [i [? [? ?]]]. exists i. auto.
    + destruct (IH f a b H) as [i [? [? ?]]]. exists i. auto.
  - destruct (IH f a b H) as [i [? [? ?]]]. exists i. auto.
Qed.

Lemma check_sound_gen : forall t s e,
  check s t = true -> agrees e s -> rsat e (claim_form the_claim) = true.
Proof.
  induction t as [|f|i t0 IH0 t1 IH1]; intros s e Hc Hag; simpl in Hc.
  - (* closed leaf: strong Kleene soundness *)
    apply closed_py_iff in Hc. unfold rsat.
    apply (eval3_sound nat (claim_form the_claim) (lookup s) (atom_truth e) true); auto.
    intros i b Hl. apply Hag. apply lookup_In. exact Hl.
  - (* emptiness leaf: contradiction with the oracle *)
    exfalso.
    destruct (field_lits s f) as [|l ls] eqn:El; [discriminate|].
    rewrite <- El in Hc.
    apply (empty_sound f (field_lits s f)) with (v := e f).
    + intros a b H. destruct (field_lits_spec s f a b H) as [? [? [? ?]]]. auto.
    + exact Hc.
    + intros a b H. destruct (field_lits_spec s f a b H) as [i [Hi [Hn Hf]]].
      specialize (Hag i b Hi). unfold atom_truth in Hag. rewrite Hn in Hag.
      unfold holds in Hag. rewrite Hf in Hag. exact Hag.
  - apply andb_true_iff in Hc. destruct Hc as [Hc H1].
    apply andb_true_iff in Hc. destruct Hc as [Hc H0].
    destruct (atom_truth e i) eqn:Ei.
    + apply (IH1 ((i, true) :: s)); auto.
      intros j b [Hj|Hj]; [inversion Hj; subst; exact Ei|auto].
    + apply (IH0 ((i, false) :: s)); auto.
      intros j b [Hj|Hj]; [inversion Hj; subst; exact Ei|auto].
Qed.

(** Main soundness theorem: an accepted certificate proves the claim formula valid. *)
Theorem check_sound : forall t, check [] t = true -> forall e, rsat e (claim_form the_claim) = true.
Proof.
  intros t H e. apply (check_sound_gen t []); auto.
  intros i b [].
Qed.

End CertV2.

Arguments CLeaf {F}.
Arguments CEmpty {F} f.
Arguments CSplit {F} i t0 t1.

(** ** Corollaries for the three claims, stated over ALL events *)
Section Corollaries.
Variables F V At : Type.
Hypothesis F_eq_dec : forall x y : F, {x = y} + {x <> y}.
Variable afield : At -> F.
Variable apred : At -> fval V -> bool.
Variable tbl : list At.
Variable empty : F -> list (At * bool) -> bool.
Hypothesis empty_sound :
  forall f lits,
    (forall a b, In (a, b) lits -> afield a = f) ->
    empty f lits = true ->
    forall v : fval V, ~ (forall a b, In (a, b) lits -> apred a v = b).

Notation rsat := (rsat F V At afield apred tbl).
Notation check := (check F At F_eq_dec afield tbl empty).

Theorem v2_unsat_sound : forall A t,
  check (CUnsat A) [] t = true -> forall e, rsat e A = false.
Proof.
  intros A t H e.
  pose proof (check_sound F V At F_eq_dec afield apred tbl empty empty_sound (CUnsat A) t H e) as Hs.
  unfold rsat in *. simpl in Hs. destruct (eval2 _ A); simpl in *; congruence.
Qed.

Theorem v2_subsumes_sound : forall A B t,
  check (CSubsumes A B) [] t = true -> forall e, rsat e A = true -> rsat e B = true.
Proof.
  intros A B t H e HA.
  pose proof (check_sound F V At F_eq_dec afield apred tbl empty empty_sound (CSubsumes A B) t H e) as Hs.
  unfold rsat in *. simpl in Hs. rewrite HA in Hs. exact Hs.
Qed.

Theorem v2_equiv_sound : forall A B t,
  check (CEquiv A B) [] t = true -> forall e, rsat e A = rsat e B.
Proof.
  intros A B t H e.
  pose proof (check_sound F V At F_eq_dec afield apred tbl empty empty_sound (CEquiv A B) t H e) as Hs.
  unfold rsat in *. simpl in Hs.
  destruct (eval2 _ A), (eval2 _ B); simpl in *; congruence.
Qed.

(** The same statements phrased with the abstract claims of Events.v (A <= B as sets of
    events; dead rule = empty set), via [deref]. *)
Theorem v2_subsumes_sound_sets : forall A B t,
  check (CSubsumes A B) [] t = true ->
  subsumes F V At afield apred (bind (deref At tbl) A) (bind (deref At tbl) B).
Proof.
  intros A B t H e HA. rewrite <- rsat_deref in *.
  exact (v2_subsumes_sound A B t H e HA).
Qed.

Theorem v2_unsat_sound_sets : forall A t,
  check (CUnsat A) [] t = true -> unsat F V At afield apred (bind (deref At tbl) A).
Proof.
  intros A t H e. rewrite <- rsat_deref. exact (v2_unsat_sound A t H e).
Qed.

End Corollaries.
