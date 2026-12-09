(** * Robust.v -- meta-theory of obfuscation-robustness and certified hardening.

    Research extension (not part of the submitted system). This file mechanises the reasoning
    steps that `src/ruleproof/universal.py` and `src/ruleproof/obf_repair.py` rely on, for an
    arbitrary obfuscation relation [tau] on command lines (ArgFuscator's generator in the
    implementation), arbitrary atom semantics, and arbitrary rule formulas:

    - [universal_reduction] (with [universal_reduction_converse], [universal_reduction_iff]):
      all-events robustness of a rule is equivalent to one language
      inclusion [image tau L_v <= L_v] per assignment [v] of the non-command-line atoms that is
      realised by a matched event (the implementation checks one per group of assignments that
      induce the same formula, and skips groups no matched event realises);
    - [image_cover]: a language may be split into terms that cover it (the DNF terms);
    - [closed_conj] / [image_conj]: a conjunction of closed literals is closed, and a
      conjunction of literals each imaged into a target literal is imaged into the conjunction
      of the targets (the compositional check);
    - [widen_mono] / [hardening_p1]: replacing atoms that occur positively by atoms with larger
      languages loses no detection (P1);
    - [hardening_p3]: the P3 checks establish that every obfuscation of every command the
      original rule matches is matched by the hardened rule.

    What is *not* mechanised: that the automata constructions compute these languages and
    images (the Python implementation, tested against enumerative oracles), and that [tau] is
    ArgFuscator's generator (validated by transliteration, oracles and independent replay). *)

From Coq Require Import List Bool.
Import ListNotations.

Section Robust.

  (** Command lines [S], the other fields of an event [O], atoms [A]. *)
  Variables S O A : Type.
  Variable sem : A -> O -> S -> bool.
  Variable target : A -> bool.
  (** A command-line (target) atom reads only the command line; any other atom only the other
      fields. *)
  Hypothesis target_only : forall a o o' s, target a = true -> sem a o s = sem a o' s.
  Hypothesis other_only : forall a o s s', target a = false -> sem a o s = sem a o s'.

  Inductive form : Type :=
  | Atom (a : A) | Tru | Fls | Not (f : form) | And (f g : form) | Or (f g : form).

  Fixpoint eval (f : form) (o : O) (s : S) : bool :=
    match f with
    | Atom a => sem a o s
    | Tru => true
    | Fls => false
    | Not g => negb (eval g o s)
    | And g h => eval g o s && eval h o s
    | Or g h => eval g o s || eval h o s
    end.

  (** Fixing the non-target atoms by an assignment [v]. *)
  Fixpoint subst (v : A -> bool) (f : form) : form :=
    match f with
    | Atom a => if target a then Atom a else if v a then Tru else Fls
    | Tru => Tru
    | Fls => Fls
    | Not g => Not (subst v g)
    | And g h => And (subst v g) (subst v h)
    | Or g h => Or (subst v g) (subst v h)
    end.

  (** The assignment an event realises. *)
  Definition val_of (o : O) (s : S) : A -> bool := fun a => sem a o s.

  Lemma eval_subst : forall f o s s',
      eval (subst (val_of o s) f) o s' = eval f o s'.
  Proof.
    induction f; intros o s s'; simpl.
    - destruct (target a) eqn:T; simpl; [reflexivity|].
      unfold val_of. rewrite (other_only a o s s' T). destruct (sem a o s'); reflexivity.
    - reflexivity.
    - reflexivity.
    - rewrite IHf. reflexivity.
    - rewrite IHf1, IHf2. reflexivity.
    - rewrite IHf1, IHf2. reflexivity.
  Qed.

  (** A formula without non-target atoms denotes the same language whatever the other fields. *)
  Fixpoint target_form (f : form) : bool :=
    match f with
    | Atom a => target a
    | Tru | Fls => true
    | Not g => target_form g
    | And g h | Or g h => target_form g && target_form h
    end.

  Lemma subst_target : forall v f, target_form (subst v f) = true.
  Proof.
    induction f; simpl.
    - destruct (target a) eqn:T; simpl; [exact T|]. destruct (v a); reflexivity.
    - reflexivity.
    - reflexivity.
    - exact IHf.
    - rewrite IHf1, IHf2. reflexivity.
    - rewrite IHf1, IHf2. reflexivity.
  Qed.

  Lemma eval_target_indep : forall f o o' s,
      target_form f = true -> eval f o s = eval f o' s.
  Proof.
    induction f; intros o o' s H; simpl in *.
    - apply target_only; exact H.
    - reflexivity.
    - reflexivity.
    - rewrite (IHf o o' s H). reflexivity.
    - apply andb_true_iff in H as [H1 H2]. rewrite (IHf1 o o' s H1), (IHf2 o o' s H2). reflexivity.
    - apply andb_true_iff in H as [H1 H2]. rewrite (IHf1 o o' s H1), (IHf2 o o' s H2). reflexivity.
  Qed.

  (** Languages, the obfuscation relation and images. *)
  Definition lang := S -> Prop.
  Variable tau : S -> S -> Prop.
  Definition image (L : lang) : lang := fun y => exists x, L x /\ tau x y.
  Definition incl (L M : lang) : Prop := forall x, L x -> M x.
  Definition closed (L : lang) : Prop := incl (image L) L.

  (** The language of a formula under an assignment (other fields irrelevant, see
      [eval_target_indep]); [o] only supplies a value of type [O]. *)
  Definition L_of (f : form) (v : A -> bool) (o : O) : lang :=
    fun s => eval (subst v f) o s = true.

  Definition robust (f : form) : Prop :=
    forall o s s', eval f o s = true -> tau s s' -> eval f o s' = true.

  (** All-events robustness reduces to one inclusion per realised assignment. *)
  Theorem universal_reduction : forall f,
      (forall o s, eval f o s = true ->
         incl (image (L_of f (val_of o s) o)) (L_of f (val_of o s) o)) ->
      robust f.
  Proof.
    intros f H o s s' Hf Ht.
    assert (Hs : L_of f (val_of o s) o s) by (unfold L_of; rewrite eval_subst; exact Hf).
    specialize (H o s Hf s' (ex_intro _ s (conj Hs Ht))).
    unfold L_of in H. rewrite eval_subst in H. exact H.
  Qed.

  (** The converse: a robust rule satisfies the inclusion for every assignment any event
      realises (matched or not), so the reduction is exact. *)
  Theorem universal_reduction_converse : forall f, robust f ->
      forall o s, incl (image (L_of f (val_of o s) o)) (L_of f (val_of o s) o).
  Proof.
    intros f Hr o s y [x [Hx Ht]].
    unfold L_of in *. rewrite eval_subst in Hx |- *.
    exact (Hr o x y Hx Ht).
  Qed.

  Theorem universal_reduction_iff : forall f,
      robust f <->
      (forall o s, eval f o s = true ->
         incl (image (L_of f (val_of o s) o)) (L_of f (val_of o s) o)).
  Proof.
    intros f. split.
    - intros Hr o s _. exact (universal_reduction_converse f Hr o s).
    - apply universal_reduction.
  Qed.

  (** Splitting a language into covering terms (e.g. its DNF terms). *)
  Theorem image_cover : forall (L M : lang) (terms : list lang),
      incl L (fun x => exists t, In t terms /\ t x) ->
      (forall t, In t terms -> incl (image t) M) ->
      incl (image L) M.
  Proof.
    intros L M terms Hcov Ht y [x [Hx Hxy]].
    destruct (Hcov x Hx) as [t [Hin Htx]].
    exact (Ht t Hin y (ex_intro _ x (conj Htx Hxy))).
  Qed.

  Definition conj_lang (ls : list lang) : lang := fun x => forall l, In l ls -> l x.

  (** Each literal imaged into its target: the conjunction is imaged into the conjunction. *)
  Theorem image_conj : forall (ls ks : list (lang * lang)),
      (forall p, In p ks -> incl (image (fst p)) (snd p)) ->
      incl (image (conj_lang (map fst ks))) (conj_lang (map snd ks)).
  Proof.
    intros _ ks H y [x [Hx Hxy]] k Hk.
    apply in_map_iff in Hk as [p [Hp Hin]]. subst k.
    apply (H p Hin y). exists x. split; [|exact Hxy].
    apply Hx. apply in_map_iff. exists p. split; [reflexivity|exact Hin].
  Qed.

  (** A conjunction of closed literals is closed. *)
  Corollary closed_conj : forall ls : list lang,
      (forall l, In l ls -> closed l) -> closed (conj_lang ls).
  Proof.
    intros ls H.
    pose proof (image_conj [] (map (fun l => (l, l)) ls)) as G.
    rewrite map_map, map_map in G. simpl in G. rewrite map_id in G.
    apply G. intros p Hp. apply in_map_iff in Hp as [l [Hl Hin]]. subst p. exact (H l Hin).
  Qed.

  (** Hardening: atoms occurring positively are replaced by atoms with larger languages. *)
  Variable w : A -> A.
  Hypothesis wider : forall a o s, sem a o s = true -> sem (w a) o s = true.

  Fixpoint widen (pos : bool) (f : form) : form :=
    match f with
    | Atom a => if pos && target a then Atom (w a) else Atom a
    | Tru => Tru
    | Fls => Fls
    | Not g => Not (widen (negb pos) g)
    | And g h => And (widen pos g) (widen pos h)
    | Or g h => Or (widen pos g) (widen pos h)
    end.

  Lemma widen_mono : forall f o s,
      (eval f o s = true -> eval (widen true f) o s = true) /\
      (eval (widen false f) o s = true -> eval f o s = true).
  Proof.
    induction f; intros o s; simpl.
    - split; intro H.
      + destruct (target a); simpl; [apply wider|]; exact H.
      + exact H.
    - split; auto.
    - split; auto.
    - destruct (IHf o s) as [H1 H2]. split; intro H.
      + destruct (eval (widen false f) o s) eqn:E; [|reflexivity].
        rewrite (H2 eq_refl) in H. discriminate.
      + destruct (eval f o s) eqn:E; [|reflexivity].
        rewrite (H1 eq_refl) in H. discriminate.
    - destruct (IHf1 o s) as [A1 B1], (IHf2 o s) as [A2 B2]. split; intro H.
      + apply andb_true_iff in H as [X Y]. rewrite (A1 X), (A2 Y). reflexivity.
      + apply andb_true_iff in H as [X Y]. rewrite (B1 X), (B2 Y). reflexivity.
    - destruct (IHf1 o s) as [A1 B1], (IHf2 o s) as [A2 B2]. split; intro H.
      + apply orb_true_iff in H as [X|Y]; [rewrite (A1 X)|rewrite (A2 Y), orb_true_r]; reflexivity.
      + apply orb_true_iff in H as [X|Y]; [rewrite (B1 X)|rewrite (B2 Y), orb_true_r]; reflexivity.
  Qed.

  (** P1: the hardened rule matches every event the original rule matches. *)
  Theorem hardening_p1 : forall f o s, eval f o s = true -> eval (widen true f) o s = true.
  Proof. intros f o s. apply (widen_mono f o s). Qed.

  (** P3: if, for every realised assignment, the image of the original language is included in
      the hardened language, every obfuscation of every matched command is matched by the
      hardened rule (on the same other fields). *)
  Theorem hardening_p3 : forall f,
      (forall o s, eval f o s = true ->
         incl (image (L_of f (val_of o s) o)) (L_of (widen true f) (val_of o s) o)) ->
      forall o s s', eval f o s = true -> tau s s' -> eval (widen true f) o s' = true.
  Proof.
    intros f H o s s' Hf Ht.
    assert (Hs : L_of f (val_of o s) o s) by (unfold L_of; rewrite eval_subst; exact Hf).
    specialize (H o s Hf s' (ex_intro _ s (conj Hs Ht))).
    unfold L_of in H. rewrite eval_subst in H. exact H.
  Qed.

  (** P1 and P3 together: the hardened rule detects the original's matches and all their
      obfuscations. *)
  Corollary hardening_sound : forall f,
      (forall o s, eval f o s = true ->
         incl (image (L_of f (val_of o s) o)) (L_of (widen true f) (val_of o s) o)) ->
      forall o s, eval f o s = true ->
        eval (widen true f) o s = true /\
        (forall s', tau s s' -> eval (widen true f) o s' = true).
  Proof.
    intros f H o s Hf. split.
    - apply hardening_p1. exact Hf.
    - intros s' Ht. exact (hardening_p3 f H o s s' Hf Ht).
  Qed.

End Robust.
