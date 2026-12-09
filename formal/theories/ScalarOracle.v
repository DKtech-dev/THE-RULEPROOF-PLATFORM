(** * ScalarOracle.v -- the scalar-v1 emptiness oracle of the v2 checker, proved sound, and the
    resulting end-to-end soundness theorem of the v2 checker WITHOUT an oracle hypothesis.

    Python correspondence (src/ruleproof/certificate.py):
    - [member]       : the members built by [_members]: ("exists", b) | ("null",) | ("wild", p).
    - [item]         : an atom (field, conj, groups) of [_search_v2]; [conj] is the "all"
                       modifier, [groups] has one group of members per listed value.
    - [item_val]     : the truth of an item on a field value (matcher._match_item restricted to
                       the fragment; certificate._item_value is [item_val_py]).
    - [g f]          : the text normalisation of field [f]: identity for `cased` fields,
                       matcher._fold otherwise ([_match_pat]: [text if pat[2] else _fold(text)]).
                       It is an ARBITRARY function here: soundness needs no property of the fold.
    - [realizable]   : [_realizable] for profile SCALAR ("missing", "null", then the automaton
                       search over the pattern characters plus one fresh character).
    - [scalar_empty] : [_empty_check] minus the "bool(literals)" test (done in CertV2.check).
    - [fresh]        : [next(chr(c) for c in range(0x10FFFF) if chr(c) not in chars)]; modelled
                       as any function returning a character outside its argument.
    - [fuel]         : the state budget (MAX_CHECK_STATES etc.); exhausting it rejects. *)

From Coq Require Import List Bool Arith Lia.
From RuleProof Require Import Kleene Events Glob PosSet CertV2.
Import ListNotations.

Section Scalar.

Variable C : Type.
Hypothesis C_eq_dec : forall x y : C, {x = y} + {x <> y}.
Variable fresh : list C -> C.
Hypothesis fresh_spec : forall l, ~ In (fresh l) l.

Variable F : Type.
Hypothesis F_eq_dec : forall x y : F, {x = y} + {x <> y}.
Variable g : F -> list C -> list C.

Local Notation pattern := (pattern C).
Local Notation gm := (gm C C_eq_dec).
Local Notation fv := (fval (list C)).

Lemma gm_iff : forall (p : pattern) (s : list C), gm p s = true <-> gmatch p s.
Proof. exact (gm_spec C C_eq_dec). Qed.

Inductive member : Type := MExists (b : bool) | MNull | MWild (p : pattern).

Record item : Type := mkItem { conj : bool; groups : list (list member) }.

(** Truth of a member on a field value, with text normalisation [h]. *)
Definition mtruth (h : list C -> list C) (v : fv) (m : member) : bool :=
  match m with
  | MExists b => Bool.eqb (match v with Absent => false | _ => true end) b
  | MNull => match v with Str _ => false | _ => true end
  | MWild p => match v with Str s => gm p (h s) | _ => false end
  end.

Definition item_form (it : item) : form member :=
  if conj it then fand_list (map (fun grp => for_list (map FAtom grp)) (groups it))
  else for_list (map (fun grp => for_list (map FAtom grp)) (groups it)).

Definition item_val (h : list C -> list C) (v : fv) (it : item) : bool :=
  eval2 (mtruth h v) (item_form it).

(** [_item_value]: [truths = [any(member(m) for m in group) ...]; all(truths) if conj else any]. *)
Lemma item_val_py : forall h v it,
  item_val h v it =
  if conj it then forallb (fun grp => existsb (mtruth h v) grp) (groups it)
  else existsb (fun grp => existsb (mtruth h v) grp) (groups it).
Proof.
  intros h v [cj grps]. unfold item_val, item_form. simpl.
  assert (Hg : forall grp, eval2 (mtruth h v) (for_list (map FAtom grp)) = existsb (mtruth h v) grp).
  { intros grp. rewrite eval2_for_list. induction grp; simpl; congruence. }
  destruct cj.
  - rewrite eval2_fand_list. induction grps; simpl; [reflexivity|]. rewrite Hg, IHgrps. reflexivity.
  - rewrite eval2_for_list. induction grps; simpl; [reflexivity|]. rewrite Hg, IHgrps. reflexivity.
Qed.

(** Atoms of the v2 checker: (field, item). *)
Definition At : Type := (F * item)%type.
Definition apred (a : At) (v : fv) : bool := item_val (g (fst a)) v (snd a).

(** *** Members of an item on an already normalised text *)
Definition ttruth (w : list C) (m : member) : bool :=
  match m with MExists b => b | MNull => false | MWild p => gm p w end.

Lemma mtruth_str : forall h s m, mtruth h (Str s) m = ttruth (h s) m.
Proof. intros h s [b| |p]; simpl; auto. destruct b; reflexivity. Qed.

Lemma item_val_nonstr : forall h h' v it,
  (forall s, v <> Str s) -> item_val h v it = item_val h' v it.
Proof.
  intros h h' v it Hv. unfold item_val. apply eval2_ext. intros [b| |p]; simpl; auto.
  destruct v; auto. exfalso. eapply Hv; eauto.
Qed.

Definition wild_of (m : member) : list pattern := match m with MWild p => [p] | _ => [] end.

Definition item_wilds (it : item) : list pattern := flat_map (flat_map wild_of) (groups it).

Lemma item_form_atoms : forall it m, In m (atoms (item_form it)) -> exists grp, In grp (groups it) /\ In m grp.
Proof.
  intros [cj grps] m H. unfold item_form in H. simpl in H.
  assert (Hin : exists f, In f (map (fun grp => for_list (map FAtom grp)) grps) /\ In m (atoms f)).
  { destruct cj; [apply atoms_fand_list in H|apply atoms_for_list in H]; exact H. }
  destruct Hin as [f [Hf Hm]]. apply in_map_iff in Hf. destruct Hf as [grp [<- Hgrp]].
  apply atoms_for_list in Hm. destruct Hm as [f' [Hf' Hm]].
  apply in_map_iff in Hf'. destruct Hf' as [m' [<- Hm']]. simpl in Hm. destruct Hm as [<-|[]].
  exists grp. auto.
Qed.

Lemma item_wild_in : forall it p, In (MWild p) (atoms (item_form it)) -> In p (item_wilds it).
Proof.
  intros it p H. apply item_form_atoms in H. destruct H as [grp [Hg Hm]].
  unfold item_wilds. apply in_flat_map. exists grp. split; auto.
  apply in_flat_map. exists (MWild p). simpl. auto.
Qed.

(** ** The automaton search for one field (scalar profile) *)
Section Search.

Variable lits : list (item * bool).

Definition pats : list pattern :=
  nodup (pattern_eq_dec C C_eq_dec) (flat_map (fun l => item_wilds (fst l)) lits).

Definition alphabet : list C := chars_of C pats ++ [fresh (chars_of C pats)].

Definition st_member (st : list comp) (m : member) : bool :=
  match m with MExists b => b | MNull => false | MWild p => macc C C_eq_dec pats st p end.

Definition st_settled (st : list comp) (m : member) : tv :=
  match m with
  | MExists b => Some b
  | MNull => Some false
  | MWild p => msettled C C_eq_dec pats st p
  end.

(** goal: every literal has its required truth on the current text. *)
Definition good (st : list comp) : bool :=
  forallb (fun l => Bool.eqb (eval2 (st_member st) (item_form (fst l))) (snd l)) lits.

(** judge (the closure in [_realizable]):
<<  truths = [_settled_item(atoms[a], forever, dead) for a, _ in literals]
    if any(v is not None and v != t for v, (_, t) in zip(truths, literals)): return False
    return True if None not in truths else None >> *)
Definition mismatch (l : item * bool) (st : list comp) : bool :=
  match eval3 (st_settled st) (item_form (fst l)) with
  | Some b => negb (Bool.eqb b (snd l))
  | None => false
  end.

Definition judge (st : list comp) : option bool :=
  if existsb (fun l => mismatch l st) lits then Some false
  else if forallb (fun l => match eval3 (st_settled st) (item_form (fst l)) with Some _ => true | None => false end) lits
       then Some true else None.

Definition text_empty (fuel : nat) : bool :=
  search_empty (list comp) C mstate_eq_dec alphabet (mstart C pats)
               (fun st c => mstep C C_eq_dec pats c st) judge good fuel.

(** The semantic goal on a (normalised) text. *)
Definition G (w : list C) : Prop :=
  forall it t, In (it, t) lits -> eval2 (ttruth w) (item_form it) = t.

Lemma pats_in : forall it t p, In (it, t) lits -> In (MWild p) (atoms (item_form it)) -> In p pats.
Proof.
  intros it t p Hl Hm. unfold pats. apply nodup_In. apply in_flat_map.
  exists (it, t). split; auto. apply item_wild_in. exact Hm.
Qed.

Lemma run_is_mrun : forall w,
  run (list comp) C (mstart C pats) (fun st c => mstep C C_eq_dec pats c st) w = mrun C C_eq_dec pats w.
Proof. reflexivity. Qed.

Lemma good_complete : forall w, G w ->
  good (run (list comp) C (mstart C pats) (fun st c => mstep C C_eq_dec pats c st) w) = true.
Proof.
  intros w HG. rewrite run_is_mrun. unfold good. apply forallb_forall. intros [it t] Hl. simpl.
  rewrite <- (HG it t Hl). rewrite eqb_true_iff.
  apply eval2_ext_on. intros [b| |p] Hm; simpl; auto.
  destruct (gm p w) eqn:E.
  - apply (macc_correct C C_eq_dec pats w p (pats_in it t p Hl Hm)). apply gm_iff. exact E.
  - destruct (macc C C_eq_dec pats (mrun C C_eq_dec pats w) p) eqn:E'; auto.
    apply (macc_correct C C_eq_dec pats w p (pats_in it t p Hl Hm)) in E'.
    apply gm_iff in E'. congruence.
Qed.

Lemma judge_sound : forall w,
  judge (run (list comp) C (mstart C pats) (fun st c => mstep C C_eq_dec pats c st) w) = Some false ->
  forall u, ~ G (w ++ u).
Proof.
  intros w Hj u HG. rewrite run_is_mrun in Hj. unfold judge in Hj.
  destruct (existsb _ lits) eqn:Ex.
  - apply existsb_exists in Ex. destruct Ex as [[it t] [Hl Hm]]. unfold mismatch in Hm. simpl in Hm.
    destruct (eval3 (st_settled (mrun C C_eq_dec pats w)) (item_form it)) as [b|] eqn:E3; [|discriminate].
    assert (Hev : eval2 (ttruth (w ++ u)) (item_form it) = b).
    { apply (eval3_sound member (item_form it) (st_settled (mrun C C_eq_dec pats w))); auto.
      intros [b'| |p] c Hs; simpl in *; try congruence.
      apply (fun H => msettled_correct C C_eq_dec pats w p c H u) in Hs.
      destruct (gm p (w ++ u)) eqn:Eg.
      - apply gm_iff in Eg. apply Hs in Eg. auto.
      - destruct c; auto. exfalso. assert (Hc : gmatch p (w ++ u)) by (apply Hs; reflexivity).
        apply gm_iff in Hc. congruence. }
    rewrite (HG it t Hl) in Hev. subst b. rewrite eqb_reflx in Hm. discriminate.
  - destruct (forallb _ lits); discriminate.
Qed.

Theorem text_empty_sound : forall fuel, text_empty fuel = true ->
  forall w, (forall c, In c w -> In c alphabet) -> ~ G w.
Proof.
  intros fuel H. unfold text_empty in H.
  apply (search_empty_sound (list comp) C mstate_eq_dec alphabet (mstart C pats)
           (fun st c => mstep C C_eq_dec pats c st) judge good fuel G H good_complete judge_sound).
Qed.

(** With the small-model lemma: no text at all satisfies the literals. *)
Theorem text_empty_sound_all : forall fuel, text_empty fuel = true -> forall w, ~ G w.
Proof.
  intros fuel H w HG.
  destruct (small_model C C_eq_dec pats (fresh (chars_of C pats)) w (fresh_spec _)) as [w' [Hal [_ Hm]]].
  apply (text_empty_sound fuel H w' Hal).
  intros it t Hl. rewrite <- (HG it t Hl). apply eval2_ext_on. intros [b| |p] Hin; simpl; auto.
  specialize (Hm p (pats_in it t p Hl Hin)).
  destruct (gm p w) eqn:E1, (gm p w') eqn:E2; auto; exfalso.
  - apply gm_iff in E1. apply Hm in E1. apply gm_iff in E1. congruence.
  - apply gm_iff in E2. apply Hm in E2. apply gm_iff in E2. congruence.
Qed.

End Search.

(** [_realizable] for SCALAR:
<<  for value in ("missing", "null"):
        if all(_item_value(atoms[a], value, set()) == t for a, t in literals): return True
    ... return machine.search(goal, judge) >> *)
Definition lit_ok (v : fv) (l : item * bool) : bool := Bool.eqb (item_val (fun s => s) v (fst l)) (snd l).

Definition realizable (fuel : nat) (lits : list (item * bool)) : bool :=
  forallb (lit_ok Absent) lits || forallb (lit_ok Null) lits || negb (text_empty lits fuel).

Definition scalar_empty (fuel : nat) (f : F) (lits : list (At * bool)) : bool :=
  negb (realizable fuel (map (fun l => (snd (fst l), snd l)) lits)).

(** The emptiness oracle is sound: this is exactly the hypothesis [empty_sound] of CertV2. *)
Theorem scalar_empty_sound : forall fuel f (lits : list (At * bool)),
  (forall a b, In (a, b) lits -> fst a = f) ->
  scalar_empty fuel f lits = true ->
  forall v : fv, ~ (forall a b, In (a, b) lits -> apred a v = b).
Proof.
  intros fuel f lits Hf He v Hall.
  unfold scalar_empty, realizable in He.
  apply negb_true_iff in He. apply orb_false_iff in He. destruct He as [He Ht].
  apply orb_false_iff in He. destruct He as [Ha Hn].
  remember (map (fun l : F * item * bool => (snd (fst l), snd l)) lits) as L eqn:EL.
  assert (HL : forall it t, In (it, t) L -> exists a, In (a, t) lits /\ snd a = it).
  { intros it t H. rewrite EL in H. apply in_map_iff in H. destruct H as [[a t'] [E H]].
    simpl in E. inversion E; subst. eauto. }
  destruct v as [| |s].
  - assert (forallb (lit_ok Absent) L = true); [|congruence].
    apply forallb_forall. intros [it t] Hin. destruct (HL it t Hin) as [a [Hin' <-]].
    unfold lit_ok. simpl. rewrite (item_val_nonstr _ (g (fst a))) by discriminate.
    specialize (Hall a t Hin'). unfold apred in Hall. rewrite Hall. apply eqb_reflx.
  - assert (forallb (lit_ok Null) L = true); [|congruence].
    apply forallb_forall. intros [it t] Hin. destruct (HL it t Hin) as [a [Hin' <-]].
    unfold lit_ok. simpl. rewrite (item_val_nonstr _ (g (fst a))) by discriminate.
    specialize (Hall a t Hin'). unfold apred in Hall. rewrite Hall. apply eqb_reflx.
  - apply negb_false_iff in Ht.
    apply (text_empty_sound_all L fuel Ht (g f s)).
    intros it t Hin. destruct (HL it t Hin) as [a [Hin' <-]].
    specialize (Hall a t Hin'). unfold apred, item_val in Hall.
    rewrite (Hf a t Hin') in Hall. rewrite <- Hall. apply eval2_ext.
    intros m. rewrite mtruth_str. reflexivity.
Qed.

(** [_settled_item] is the strong Kleene value of the item formula:
<<  return _three((_three(map(member, group), False) for group in groups), conj) >> *)
Lemma settled_item_py : forall (sigma : member -> tv) it,
  eval3 sigma (item_form it) = three (conj it) (map (fun grp => three false (map sigma grp)) (groups it)).
Proof.
  intros sigma [cj grps]. unfold item_form. simpl.
  assert (Hg : forall grp, eval3 sigma (for_list (map FAtom grp)) = three false (map sigma grp)).
  { intros grp. rewrite eval3_for_list, three_or, map_map. reflexivity. }
  destruct cj.
  - rewrite eval3_fand_list, three_and, map_map. f_equal. apply map_ext. exact Hg.
  - rewrite eval3_for_list, three_or, map_map. f_equal. apply map_ext. exact Hg.
Qed.

(** ** End-to-end soundness of the v2 checker for the scalar-v1 profile.
    No hypothesis about the emptiness oracle remains. *)
Theorem scalar_v2_sound : forall fuel tbl cl t,
  check F At F_eq_dec fst tbl (scalar_empty fuel) cl [] t = true ->
  forall e : event F (list C), rsat F (list C) At fst apred tbl e (claim_form cl) = true.
Proof.
  intros fuel tbl cl t H e.
  apply (check_sound F (list C) At F_eq_dec fst apred tbl (scalar_empty fuel)
           (scalar_empty_sound fuel) cl t H e).
Qed.

Corollary scalar_v2_subsumes : forall fuel tbl A B t,
  check F At F_eq_dec fst tbl (scalar_empty fuel) (CSubsumes A B) [] t = true ->
  forall e, rsat F (list C) At fst apred tbl e A = true -> rsat F (list C) At fst apred tbl e B = true.
Proof.
  intros fuel tbl A B t H.
  apply (v2_subsumes_sound F (list C) At F_eq_dec fst apred tbl (scalar_empty fuel)
           (scalar_empty_sound fuel) A B t H).
Qed.

Corollary scalar_v2_unsat : forall fuel tbl A t,
  check F At F_eq_dec fst tbl (scalar_empty fuel) (CUnsat A) [] t = true ->
  forall e, rsat F (list C) At fst apred tbl e A = false.
Proof.
  intros fuel tbl A t H.
  apply (v2_unsat_sound F (list C) At F_eq_dec fst apred tbl (scalar_empty fuel)
           (scalar_empty_sound fuel) A t H).
Qed.

Corollary scalar_v2_equiv : forall fuel tbl A B t,
  check F At F_eq_dec fst tbl (scalar_empty fuel) (CEquiv A B) [] t = true ->
  forall e, rsat F (list C) At fst apred tbl e A = rsat F (list C) At fst apred tbl e B.
Proof.
  intros fuel tbl A B t H.
  apply (v2_equiv_sound F (list C) At F_eq_dec fst apred tbl (scalar_empty fuel)
           (scalar_empty_sound fuel) A B t H).
Qed.

End Scalar.
