(** * Kleene.v -- Boolean formulas, two-valued and strong-Kleene three-valued evaluation.

    Python correspondence:
    - [form]         : the formula trees of src/ruleproof/logic.py and the condition/search trees
                       built by certificate.py (_search_v2, _parse_v2) and matcher._parse_cond.
    - [eval3]        : matcher._decide / matcher._eval_tree / certificate._eval_v2 / _three.
    - [decide]       : a line-by-line model of matcher._decide (n-ary strong Kleene AND/OR).
    - [of_eval]      : a line-by-line model of the "of" branch of matcher._eval_tree.

    Main results:
    - [eval3_sound]  : a definite three-valued value is the value of every total extension.
    - [eval3_mono]   : refining a partial assignment never changes a definite value.
    - [decide_and], [decide_or] : _decide is the n-ary Kleene AND/OR.
    - [of_eval_one], [of_eval_all] : "1 of" / "all of" counting = Kleene OR / AND.
    - [eval3_bind]   : evaluating a condition over identifiers whose values are themselves
                       three-valued search results (matcher._eval_tree with an [ident]
                       callback) equals evaluating the flattened formula. *)

From Coq Require Import List Bool Arith Lia.
Import ListNotations.

Section Kleene.

Variable A : Type.

Inductive form : Type :=
| FTrue
| FFalse
| FAtom (a : A)
| FNot (f : form)
| FAnd (f g : form)
| FOr (f g : form).

(** Two-valued semantics under a total assignment of atom truth values. *)
Fixpoint eval2 (rho : A -> bool) (f : form) : bool :=
  match f with
  | FTrue => true
  | FFalse => false
  | FAtom a => rho a
  | FNot f => negb (eval2 rho f)
  | FAnd f g => eval2 rho f && eval2 rho g
  | FOr f g => eval2 rho f || eval2 rho g
  end.

(** Three truth values: [Some true], [Some false], [None] (Python True / False / None). *)
Definition tv := option bool.

Definition k_not (x : tv) : tv :=
  match x with Some b => Some (negb b) | None => None end.

Definition k_and (x y : tv) : tv :=
  match x, y with
  | Some false, _ => Some false
  | _, Some false => Some false
  | Some true, Some true => Some true
  | _, _ => None
  end.

Definition k_or (x y : tv) : tv :=
  match x, y with
  | Some true, _ => Some true
  | _, Some true => Some true
  | Some false, Some false => Some false
  | _, _ => None
  end.

Fixpoint eval3 (sigma : A -> tv) (f : form) : tv :=
  match f with
  | FTrue => Some true
  | FFalse => Some false
  | FAtom a => sigma a
  | FNot f => k_not (eval3 sigma f)
  | FAnd f g => k_and (eval3 sigma f) (eval3 sigma g)
  | FOr f g => k_or (eval3 sigma f) (eval3 sigma g)
  end.

(** [rho] is a total extension of the partial assignment [sigma]. *)
Definition extends (sigma : A -> tv) (rho : A -> bool) : Prop :=
  forall a b, sigma a = Some b -> rho a = b.

(** [sigma'] refines [sigma]: every definite value of [sigma] is kept. *)
Definition refines (sigma sigma' : A -> tv) : Prop :=
  forall a b, sigma a = Some b -> sigma' a = Some b.

Ltac tv_cases :=
  repeat match goal with
         | |- context [match ?x with Some _ => _ | None => _ end] =>
             let b := fresh "b" in destruct x as [[|]|] eqn:?
         end.

(** Soundness (= monotonicity towards total assignments) of strong Kleene evaluation:
    if the three-valued value is definite, every total extension agrees with it. *)
Theorem eval3_sound :
  forall f sigma rho b, extends sigma rho -> eval3 sigma f = Some b -> eval2 rho f = b.
Proof.
  induction f; intros sigma rho b Hext H; simpl in *.
  - congruence.
  - congruence.
  - apply Hext; exact H.
  - destruct (eval3 sigma f) as [c|] eqn:E; [|discriminate].
    inversion H; subst. rewrite (IHf sigma rho c Hext E). reflexivity.
  - destruct (eval3 sigma f1) as [[|]|] eqn:E1, (eval3 sigma f2) as [[|]|] eqn:E2;
      simpl in H; inversion H; subst;
      repeat match goal with
             | E : eval3 sigma ?g = Some ?c, IH : forall _ _ _, _ -> eval3 _ ?g = _ -> _ |- _ =>
                 rewrite (IH sigma rho c Hext E); clear E
             end; simpl; auto using andb_false_r.
  - destruct (eval3 sigma f1) as [[|]|] eqn:E1, (eval3 sigma f2) as [[|]|] eqn:E2;
      simpl in H; inversion H; subst;
      repeat match goal with
             | E : eval3 sigma ?g = Some ?c, IH : forall _ _ _, _ -> eval3 _ ?g = _ -> _ |- _ =>
                 rewrite (IH sigma rho c Hext E); clear E
             end; simpl; auto using orb_true_r.
Qed.

(** A variant that only needs agreement on the atoms that occur in the formula. *)
Fixpoint atoms (f : form) : list A :=
  match f with
  | FTrue | FFalse => []
  | FAtom a => [a]
  | FNot f => atoms f
  | FAnd f g | FOr f g => atoms f ++ atoms g
  end.

Theorem eval3_sound_on :
  forall f sigma rho b,
    (forall a c, In a (atoms f) -> sigma a = Some c -> rho a = c) ->
    eval3 sigma f = Some b -> eval2 rho f = b.
Proof.
  induction f; intros sigma rho b Hext H; simpl in *.
  - congruence.
  - congruence.
  - apply Hext; auto.
  - destruct (eval3 sigma f) as [c|] eqn:E; [|discriminate].
    inversion H; subst. rewrite (IHf sigma rho c Hext E). reflexivity.
  - assert (H1 : forall a c, In a (atoms f1) -> sigma a = Some c -> rho a = c)
      by (intros; apply Hext; auto using in_or_app).
    assert (H2 : forall a c, In a (atoms f2) -> sigma a = Some c -> rho a = c)
      by (intros; apply Hext; auto using in_or_app).
    destruct (eval3 sigma f1) as [[|]|] eqn:E1, (eval3 sigma f2) as [[|]|] eqn:E2;
      simpl in H; inversion H; subst;
      try rewrite (IHf1 sigma rho _ H1 E1); try rewrite (IHf2 sigma rho _ H2 E2);
      simpl; auto using andb_false_r.
  - assert (H1 : forall a c, In a (atoms f1) -> sigma a = Some c -> rho a = c)
      by (intros; apply Hext; auto using in_or_app).
    assert (H2 : forall a c, In a (atoms f2) -> sigma a = Some c -> rho a = c)
      by (intros; apply Hext; auto using in_or_app).
    destruct (eval3 sigma f1) as [[|]|] eqn:E1, (eval3 sigma f2) as [[|]|] eqn:E2;
      simpl in H; inversion H; subst;
      try rewrite (IHf1 sigma rho _ H1 E1); try rewrite (IHf2 sigma rho _ H2 E2);
      simpl; auto using orb_true_r.
Qed.

(** Monotonicity: refining the partial assignment preserves definite values. *)
Theorem eval3_mono :
  forall f sigma sigma' b, refines sigma sigma' -> eval3 sigma f = Some b -> eval3 sigma' f = Some b.
Proof.
  induction f; intros sigma sigma' b Hr H; simpl in *; auto.
  - destruct (eval3 sigma f) as [c|] eqn:E; [|discriminate].
    rewrite (IHf sigma sigma' c Hr E). exact H.
  - destruct (eval3 sigma f1) as [[|]|] eqn:E1, (eval3 sigma f2) as [[|]|] eqn:E2;
      simpl in H; inversion H; subst;
      try rewrite (IHf1 sigma sigma' _ Hr E1); try rewrite (IHf2 sigma sigma' _ Hr E2);
      simpl; auto; destruct (eval3 sigma' f1) as [[|]|], (eval3 sigma' f2) as [[|]|]; auto.
  - destruct (eval3 sigma f1) as [[|]|] eqn:E1, (eval3 sigma f2) as [[|]|] eqn:E2;
      simpl in H; inversion H; subst;
      try rewrite (IHf1 sigma sigma' _ Hr E1); try rewrite (IHf2 sigma sigma' _ Hr E2);
      simpl; auto; destruct (eval3 sigma' f1) as [[|]|], (eval3 sigma' f2) as [[|]|]; auto.
Qed.

(** On a total assignment, three-valued evaluation is two-valued evaluation. *)
Theorem eval3_total : forall f rho, eval3 (fun a => Some (rho a)) f = Some (eval2 rho f).
Proof.
  induction f; intros rho; simpl; auto.
  - rewrite IHf; reflexivity.
  - rewrite IHf1, IHf2. destruct (eval2 rho f1), (eval2 rho f2); reflexivity.
  - rewrite IHf1, IHf2. destruct (eval2 rho f1), (eval2 rho f2); reflexivity.
Qed.

(** Evaluation is extensional in the assignment (no functional extensionality needed). *)
Lemma eval2_ext : forall f rho rho', (forall a, rho a = rho' a) -> eval2 rho f = eval2 rho' f.
Proof. induction f; intros rho rho' H; simpl; rewrite ?H, ?(IHf rho rho'), ?(IHf1 rho rho'), ?(IHf2 rho rho'); auto. Qed.

Lemma eval3_ext : forall f sigma sigma', (forall a, sigma a = sigma' a) -> eval3 sigma f = eval3 sigma' f.
Proof. induction f; intros s s' H; simpl; rewrite ?H, ?(IHf s s'), ?(IHf1 s s'), ?(IHf2 s s'); auto. Qed.

Lemma eval2_ext_on : forall f rho rho',
  (forall a, In a (atoms f) -> rho a = rho' a) -> eval2 rho f = eval2 rho' f.
Proof.
  induction f; intros rho rho' H; simpl in *; auto.
  - rewrite (IHf rho rho'); auto.
  - rewrite (IHf1 rho rho'), (IHf2 rho rho'); auto using in_or_app.
  - rewrite (IHf1 rho rho'), (IHf2 rho rho'); auto using in_or_app.
Qed.

Lemma atoms_fand_list : forall l a, In a (atoms (fold_right FAnd FTrue l)) -> exists f, In f l /\ In a (atoms f).
Proof.
  induction l as [|f l IH]; simpl; intros a H; [destruct H|].
  apply in_app_or in H. destruct H as [H|H]; [eauto|]. destruct (IH a H) as [g [? ?]]; eauto.
Qed.

Lemma atoms_for_list : forall l a, In a (atoms (fold_right FOr FFalse l)) -> exists f, In f l /\ In a (atoms f).
Proof.
  induction l as [|f l IH]; simpl; intros a H; [destruct H|].
  apply in_app_or in H. destruct H as [H|H]; [eauto|]. destruct (IH a H) as [g [? ?]]; eauto.
Qed.

(** ** n-ary connectives *)

Definition fand_list (l : list form) : form := fold_right FAnd FTrue l.
Definition for_list (l : list form) : form := fold_right FOr FFalse l.

Lemma eval3_fand_list : forall sigma l,
  eval3 sigma (fand_list l) = fold_right k_and (Some true) (map (eval3 sigma) l).
Proof. induction l; simpl; congruence. Qed.

Lemma eval3_for_list : forall sigma l,
  eval3 sigma (for_list l) = fold_right k_or (Some false) (map (eval3 sigma) l).
Proof. induction l; simpl; congruence. Qed.

Lemma eval2_fand_list : forall rho l,
  eval2 rho (fand_list l) = forallb (eval2 rho) l.
Proof. induction l; simpl; congruence. Qed.

Lemma eval2_for_list : forall rho l,
  eval2 rho (for_list l) = existsb (eval2 rho) l.
Proof. induction l; simpl; congruence. Qed.

(** Line-by-line model of matcher._decide:
<<
    def _decide(values, *, target):
        undecided = False
        for val in values:
            if val is target: return target
            undecided |= val is None
        return None if undecided else not target
>> *)
Fixpoint decide_aux (target und : bool) (l : list tv) : tv :=
  match l with
  | [] => if und then None else Some (negb target)
  | Some b :: l' => if Bool.eqb b target then Some target else decide_aux target und l'
  | None :: l' => decide_aux target true l'
  end.

Definition decide (target : bool) (l : list tv) : tv := decide_aux target false l.

Lemma decide_aux_and : forall l und,
  decide_aux false und l = k_and (if und then None else Some true) (fold_right k_and (Some true) l).
Proof.
  induction l as [|x l IH]; intros und; simpl.
  - destruct und; reflexivity.
  - destruct x as [[|]|]; simpl.
    + rewrite IH. destruct und, (fold_right k_and (Some true) l) as [[|]|]; reflexivity.
    + destruct und; reflexivity.
    + rewrite IH. destruct und, (fold_right k_and (Some true) l) as [[|]|]; reflexivity.
Qed.

Lemma decide_aux_or : forall l und,
  decide_aux true und l = k_or (if und then None else Some false) (fold_right k_or (Some false) l).
Proof.
  induction l as [|x l IH]; intros und; simpl.
  - destruct und; reflexivity.
  - destruct x as [[|]|]; simpl.
    + destruct und; reflexivity.
    + rewrite IH. destruct und, (fold_right k_or (Some false) l) as [[|]|]; reflexivity.
    + rewrite IH. destruct und, (fold_right k_or (Some false) l) as [[|]|]; reflexivity.
Qed.

Theorem decide_and : forall l, decide false l = fold_right k_and (Some true) l.
Proof.
  intros l. unfold decide. rewrite decide_aux_and.
  destruct (fold_right k_and (Some true) l) as [[|]|]; reflexivity.
Qed.

Theorem decide_or : forall l, decide true l = fold_right k_or (Some false) l.
Proof.
  intros l. unfold decide. rewrite decide_aux_or.
  destruct (fold_right k_or (Some false) l) as [[|]|]; reflexivity.
Qed.

(** certificate._three(values, conj) -- the same n-ary Kleene operator written differently:
<<  False if False in values else None if None in values else True   (conj)
    True if True in values else None if None in values else False    (not conj) >> *)
Definition is_false (x : tv) : bool := match x with Some false => true | _ => false end.
Definition is_true (x : tv) : bool := match x with Some true => true | _ => false end.
Definition is_none (x : tv) : bool := match x with None => true | _ => false end.

Definition three (conj : bool) (l : list tv) : tv :=
  if conj then
    (if existsb is_false l then Some false else if existsb is_none l then None else Some true)
  else
    (if existsb is_true l then Some true else if existsb is_none l then None else Some false).

Theorem three_and : forall l, three true l = fold_right k_and (Some true) l.
Proof.
  unfold three. induction l as [|x l IH]; simpl; auto.
  rewrite <- IH.
  destruct x as [[|]|]; simpl; destruct (existsb is_false l), (existsb is_none l); reflexivity.
Qed.

Theorem three_or : forall l, three false l = fold_right k_or (Some false) l.
Proof.
  unfold three. induction l as [|x l IH]; simpl; auto.
  rewrite <- IH.
  destruct x as [[|]|]; simpl; destruct (existsb is_true l), (existsb is_none l); reflexivity.
Qed.

(** Line-by-line model of the "of" branch of matcher._eval_tree:
<<
    if count > len(names): return False
    hits, possible = 0, len(names)
    for name in names:
        value = ident(name)
        hits += value is True
        possible -= value is False
        if hits >= count: return True
        if possible < count: return False
    return None
>> *)
Fixpoint of_loop (count hits possible : nat) (l : list tv) : tv :=
  match l with
  | [] => None
  | v :: l' =>
      let hits' := hits + (match v with Some true => 1 | _ => 0 end) in
      let possible' := possible - (match v with Some false => 1 | _ => 0 end) in
      if count <=? hits' then Some true
      else if possible' <? count then Some false
      else of_loop count hits' possible' l'
  end.

Definition of_eval (count : nat) (l : list tv) : tv :=
  if length l <? count then Some false else of_loop count 0 (length l) l.

Lemma of_loop_cons : forall count hits possible v l,
  of_loop count hits possible (v :: l) =
  (let hits' := hits + (match v with Some true => 1 | _ => 0 end) in
   let possible' := possible - (match v with Some false => 1 | _ => 0 end) in
   if count <=? hits' then Some true
   else if possible' <? count then Some false
   else of_loop count hits' possible' l).
Proof. reflexivity. Qed.

Lemma of_loop_one : forall l v k,
  of_loop 1 0 (k + S (length l)) (v :: l) = decide_aux true (0 <? k) (v :: l).
Proof.
  induction l as [|w l IH]; intros v k; rewrite of_loop_cons; cbv zeta.
  - destruct v as [[|]|]; simpl; auto.
    + replace (k + 1 - 1) with k by lia. destruct k; reflexivity.
    + rewrite Nat.sub_0_r.
      destruct (k + 1 <? 1) eqn:E; [apply Nat.ltb_lt in E; lia|reflexivity].
  - destruct v as [[|]|].
    + reflexivity.
    + simpl Nat.add. simpl Nat.leb. simpl length.
      replace (k + S (S (length l)) - 1) with (k + S (length l)) by lia.
      destruct (k + S (length l) <? 1) eqn:E; [apply Nat.ltb_lt in E; lia|].
      rewrite IH. reflexivity.
    + simpl Nat.add. simpl Nat.leb. simpl length. rewrite Nat.sub_0_r.
      destruct (k + S (S (length l)) <? 1) eqn:E; [apply Nat.ltb_lt in E; lia|].
      replace (k + S (S (length l))) with (S k + S (length l)) by lia.
      rewrite IH. reflexivity.
Qed.

(** "1 of names" (and "any of") is the n-ary Kleene OR (the parser rejects empty name lists). *)
Theorem of_eval_one : forall l, l <> [] -> of_eval 1 l = decide true l.
Proof.
  intros [|v l] Hne; [congruence|].
  unfold of_eval. simpl length.
  destruct (S (length l) <? 1) eqn:E; [apply Nat.ltb_lt in E; lia|].
  apply (of_loop_one l v 0).
Qed.

Lemma of_loop_unknown : forall n l h, h + length l < n ->
  of_loop n h n l = (if existsb is_false l then Some false else None).
Proof.
  intros n. induction l as [|v l IH]; intros h Hlt; [reflexivity|].
  rewrite of_loop_cons; cbv zeta. simpl length in Hlt.
  destruct v as [[|]|]; simpl is_false; simpl existsb.
  - destruct (n <=? h + 1) eqn:E; [apply Nat.leb_le in E; lia|].
    rewrite Nat.sub_0_r. destruct (n <? n) eqn:E2; [apply Nat.ltb_lt in E2; lia|].
    apply IH. lia.
  - rewrite Nat.add_0_r.
    destruct (n <=? h) eqn:E; [apply Nat.leb_le in E; lia|].
    destruct (n - 1 <? n) eqn:E2; auto. apply Nat.ltb_ge in E2. lia.
  - rewrite Nat.add_0_r, Nat.sub_0_r.
    destruct (n <=? h) eqn:E; [apply Nat.leb_le in E; lia|].
    destruct (n <? n) eqn:E2; [apply Nat.ltb_lt in E2; lia|].
    apply IH. lia.
Qed.

Lemma of_loop_all : forall l n h, n = h + length l -> h < n -> of_loop n h n l = three true l.
Proof.
  induction l as [|v l IH]; intros n h Hn Hlt; [simpl in Hn; lia|].
  rewrite of_loop_cons; cbv zeta. simpl length in Hn. unfold three. simpl existsb.
  destruct v as [[|]|]; simpl is_false; simpl is_none; simpl orb.
  - destruct (n <=? h + 1) eqn:E.
    + apply Nat.leb_le in E. destruct l; [reflexivity|simpl in Hn; lia].
    + rewrite Nat.sub_0_r. destruct (n <? n) eqn:E2; [apply Nat.ltb_lt in E2; lia|].
      apply Nat.leb_gt in E. rewrite (IH n (h + 1)) by lia. reflexivity.
  - rewrite Nat.add_0_r.
    destruct (n <=? h) eqn:E; [apply Nat.leb_le in E; lia|].
    destruct (n - 1 <? n) eqn:E2; auto. apply Nat.ltb_ge in E2. lia.
  - rewrite Nat.add_0_r, Nat.sub_0_r.
    destruct (n <=? h) eqn:E; [apply Nat.leb_le in E; lia|].
    destruct (n <? n) eqn:E2; [apply Nat.ltb_lt in E2; lia|].
    rewrite of_loop_unknown by lia.
    destruct (existsb is_false l); reflexivity.
Qed.

(** "all of names" is the n-ary Kleene AND. *)
Theorem of_eval_all : forall l, l <> [] -> of_eval (length l) l = decide false l.
Proof.
  intros l Hne. unfold of_eval.
  rewrite Nat.ltb_irrefl.
  rewrite (of_loop_all l (length l) 0) by (destruct l; [congruence|simpl; lia]).
  rewrite decide_and, three_and. reflexivity.
Qed.

End Kleene.

Arguments FTrue {A}.
Arguments FFalse {A}.
Arguments FAtom {A} a.
Arguments FNot {A} f.
Arguments FAnd {A} f g.
Arguments FOr {A} f g.

(** ** Substitution / flattening of identifiers by search formulas (condition trees). *)
Section Bind.
Variables I A : Type.

Fixpoint bind (S : I -> form A) (R : form I) : form A :=
  match R with
  | FTrue => FTrue
  | FFalse => FFalse
  | FAtom x => S x
  | FNot f => FNot (bind S f)
  | FAnd f g => FAnd (bind S f) (bind S g)
  | FOr f g => FOr (bind S f) (bind S g)
  end.

(** matcher._eval_tree(condition, lambda name: predicate(searches[name])) is the three-valued
    value of the flattened formula. *)
Theorem eval3_bind : forall S R sigma,
  eval3 A sigma (bind S R) = eval3 I (fun x => eval3 A sigma (S x)) R.
Proof. induction R; intros; simpl; rewrite ?IHR, ?IHR1, ?IHR2; reflexivity. Qed.

Theorem eval2_bind : forall S R rho,
  eval2 A rho (bind S R) = eval2 I (fun x => eval2 A rho (S x)) R.
Proof. induction R; intros; simpl; rewrite ?IHR, ?IHR1, ?IHR2; reflexivity. Qed.

End Bind.

Arguments eval2 {A} rho f.
Arguments eval3 {A} sigma f.
Arguments atoms {A} f.
Arguments eval2_ext {A} f rho rho'.
Arguments eval2_ext_on {A} f rho rho'.
Arguments atoms_fand_list {A} l a.
Arguments atoms_for_list {A} l a.
Arguments eval3_ext {A} f sigma sigma'.
Arguments extends {A} sigma rho.
Arguments refines {A} sigma sigma'.
Arguments fand_list {A} l.
Arguments for_list {A} l.
Arguments bind {I A} S R.
