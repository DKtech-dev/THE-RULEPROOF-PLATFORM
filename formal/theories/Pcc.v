(* Pcc.v -- proof-carrying robustness and repair certificates (RULEPROOF INFINITY research
   extension; not part of the submitted kernel).

   Everything is stated over a finite alphabet of character *classes* (natural numbers): the
   certificate producer partitions the character set so that every label of every automaton is
   a union of classes.  The class/character correspondence (Proposition A) is mechanised in
   ClassAbs.v under the producer's partition conditions (wf); that the producer's partition
   meets them is checked at run time (pcert.check_wf, pcert.check_csft), not here, and
   pcc/driver.ml only checks that the class table partitions the code points.  See
   docs/infinity/FORMAL_CONTRACT.md §3.5 and §5.

   Objects:
   * nfa: an NFA with epsilon edges, edge labels are class sets (lists of closed intervals);
   * sft: a transducer whose edges read at most one class (from a guard set) and write at most
     one class (from a set, or a copy of the class read);
   * img T L: the image of a language under T.

   Certificates and checkers (all executable, extracted to OCaml):
   * check_stage A T B mu: B accepts exactly img T (lang A); mu is a functional bisimulation
     from the product configurations of (A, T) to the states of B;
   * check_incl S T inv: lang S is included in lang T; inv is an antichain-style inductive
     invariant (source state, set of target states);
   * check_robust / check_repair / check_least / check_evadable: robustness, certified repair (P1, P3) and
     least repair (P5), and counterexamples.

   No axioms; Audit.v prints the assumptions of the main theorems. *)

From Coq Require Import List Bool Arith Lia.
From Coq Require Import FMapAVL FMapFacts OrderedTypeEx.
Import ListNotations.

(* ===================================================================== finite maps by key *)

Module NM := FMapAVL.Make(Nat_as_OT).
Module NMF := FMapFacts.WFacts_fun Nat_as_OT NM.

Definition get {A : Type} (m : NM.t (list A)) (k : nat) : list A :=
  match NM.find k m with Some l => l | None => [] end.

Definition group {A : Type} (l : list (nat * A)) : NM.t (list A) :=
  fold_left (fun m kv => NM.add (fst kv) (snd kv :: get m (fst kv)) m) l (NM.empty _).

Lemma get_add : forall A (m : NM.t (list A)) k k' l,
  get (NM.add k l m) k' = if Nat.eq_dec k k' then l else get m k'.
Proof.
  intros. unfold get. rewrite NMF.add_o.
  destruct (Nat_as_OT.eq_dec k k'); destruct (Nat.eq_dec k k'); congruence.
Qed.

Lemma group_fold : forall A (l : list (nat * A)) m k v,
  In v (get (fold_left (fun m kv => NM.add (fst kv) (snd kv :: get m (fst kv)) m) l m) k)
  <-> In v (get m k) \/ In (k, v) l.
Proof.
  induction l as [|[k0 v0] l IH]; intros m k v; simpl.
  - tauto.
  - rewrite IH. rewrite get_add. destruct (Nat.eq_dec k0 k).
    + subst. simpl. split; intros H; intuition congruence.
    + split; intros H; intuition congruence.
Qed.

Lemma group_spec : forall A (l : list (nat * A)) k v, In v (get (group l) k) <-> In (k, v) l.
Proof.
  intros. unfold group. rewrite group_fold. unfold get at 1. rewrite NMF.empty_o. simpl. tauto.
Qed.

(* membership in a set of naturals, by a map *)
Definition natset := NM.t (list unit).
Definition mkset (l : list nat) : natset := group (map (fun q => (q, tt)) l).
Definition inset (s : natset) (q : nat) : bool := match get s q with [] => false | _ => true end.

Lemma inset_spec : forall l q, inset (mkset l) q = true <-> In q l.
Proof.
  intros. unfold inset, mkset. split.
  - destruct (get _ q) as [|u r] eqn:E; [discriminate|]. intros _.
    assert (H : In u (get (group (map (fun q => (q, tt)) l)) q)) by (rewrite E; left; auto).
    apply group_spec in H. apply in_map_iff in H. destruct H as [x [Hx Hin]].
    inversion Hx; subst; auto.
  - intros H. assert (H' : In tt (get (group (map (fun q => (q, tt)) l)) q)).
    { apply group_spec. apply in_map_iff. exists q; auto. }
    destruct (get _ q); [contradiction|auto].
Qed.

Definition mem (x : nat) (l : list nat) : bool := existsb (Nat.eqb x) l.
Lemma mem_spec : forall x l, mem x l = true <-> In x l.
Proof.
  intros. unfold mem. rewrite existsb_exists. split.
  - intros [y [H1 H2]]. apply Nat.eqb_eq in H2. subst; auto.
  - intros H. exists x. split; auto. apply Nat.eqb_refl.
Qed.

Definition subset (a b : list nat) : bool := forallb (fun x => mem x b) a.
Lemma subset_spec : forall a b, subset a b = true -> forall x, In x a -> In x b.
Proof.
  intros a b H x Hx. unfold subset in H. rewrite forallb_forall in H.
  apply mem_spec. auto.
Qed.

(* ===================================================================== class sets *)

(* A class set is a list of closed intervals of class numbers. *)
Definition iv := list (nat * nat).
Definition memi (x : nat) (I : iv) : bool :=
  existsb (fun p => (fst p <=? x) && (x <=? snd p)) I.

Lemma memi_app : forall x I J, memi x (I ++ J) = memi x I || memi x J.
Proof. intros. unfold memi. apply existsb_app. Qed.

Lemma memi_true : forall x I, memi x I = true <-> exists lo hi, In (lo, hi) I /\ lo <= x <= hi.
Proof.
  intros. unfold memi. rewrite existsb_exists. split.
  - intros [[lo hi] [Hin H]]. simpl in H. apply andb_true_iff in H. destruct H as [H1 H2].
    apply Nat.leb_le in H1. apply Nat.leb_le in H2. exists lo, hi; auto.
  - intros [lo [hi [Hin H]]]. exists (lo, hi). split; auto. simpl.
    apply andb_true_iff. split; apply Nat.leb_le; lia.
Qed.

Definition inter (I J : iv) : iv :=
  flat_map (fun p => map (fun q => (Nat.max (fst p) (fst q), Nat.min (snd p) (snd q))) J) I.

Lemma memi_inter : forall x I J, memi x (inter I J) = true <-> memi x I = true /\ memi x J = true.
Proof.
  intros. rewrite !memi_true. unfold inter. split.
  - intros [lo [hi [Hin H]]]. apply in_flat_map in Hin. destruct Hin as [[a b] [Ha Hin]].
    apply in_map_iff in Hin. destruct Hin as [[c d] [Heq Hc]]. simpl in Heq. inversion Heq; subst.
    split; [exists a, b | exists c, d]; split; auto; lia.
  - intros [[a [b [Ha H1]]] [c [d [Hc H2]]]]. exists (Nat.max a c), (Nat.min b d). split.
    + apply in_flat_map. exists (a, b). split; auto. apply in_map_iff. exists (c, d). auto.
    + lia.
Qed.

Definition nonempty (I : iv) : bool := existsb (fun p => fst p <=? snd p) I.
Lemma nonempty_spec : forall I, nonempty I = true <-> exists x, memi x I = true.
Proof.
  intros. unfold nonempty. rewrite existsb_exists. split.
  - intros [[lo hi] [Hin H]]. apply Nat.leb_le in H. exists lo. apply memi_true.
    exists lo, hi. simpl in *. split; [auto | lia].
  - intros [x Hx]. apply memi_true in Hx. destruct Hx as [lo [hi [Hin H]]].
    exists (lo, hi). split; auto. apply Nat.leb_le. simpl. lia.
Qed.

(* the first interval of U containing x: its upper end *)
Fixpoint find_iv (x : nat) (U : iv) : option nat :=
  match U with
  | [] => None
  | (l, h) :: U' => if (l <=? x) && (x <=? h) then Some h else find_iv x U'
  end.

Lemma find_iv_spec : forall x U h, find_iv x U = Some h ->
  exists l, In (l, h) U /\ l <= x <= h.
Proof.
  induction U as [|[l h'] U IH]; simpl; intros h H; [discriminate|].
  destruct ((l <=? x) && (x <=? h')) eqn:E.
  - inversion H; subst. apply andb_true_iff in E. destruct E as [E1 E2].
    apply Nat.leb_le in E1. apply Nat.leb_le in E2. exists l. auto.
  - destruct (IH h H) as [l' [Hin Hb]]. exists l'. auto.
Qed.

(* [lo, hi] is covered by U *)
Fixpoint cov (fuel lo hi : nat) (U : iv) : bool :=
  match fuel with
  | 0 => false
  | S f => if hi <? lo then true else
           match find_iv lo U with None => false | Some h => cov f (S h) hi U end
  end.

Lemma cov_spec : forall fuel lo hi U, cov fuel lo hi U = true ->
  forall x, lo <= x <= hi -> memi x U = true.
Proof.
  induction fuel as [|f IH]; simpl; intros lo hi U H x Hx; [discriminate|].
  destruct (hi <? lo) eqn:E; [apply Nat.ltb_lt in E; lia|].
  destruct (find_iv lo U) as [h|] eqn:F; [|discriminate].
  destruct (le_lt_dec x h).
  - apply find_iv_spec in F. destruct F as [l0 [Hin Hb]]. apply memi_true.
    exists l0, h. split; [auto | lia].
  - apply (IH (S h) hi U H). lia.
Qed.

Definition incl_iv (I U : iv) : bool :=
  forallb (fun p => cov (S (S (snd p) - fst p)) (fst p) (snd p) U) I.

Lemma incl_iv_spec : forall I U, incl_iv I U = true -> forall x, memi x I = true -> memi x U = true.
Proof.
  intros I U H x Hx. apply memi_true in Hx. destruct Hx as [lo [hi [Hin Hb]]].
  unfold incl_iv in H. rewrite forallb_forall in H. specialize (H _ Hin). cbn [fst snd] in H.
  exact (cov_spec _ _ _ _ H x Hb).
Qed.

(* every class of a set, for checks that must be made class by class *)
Definition expand (I : iv) : list nat :=
  flat_map (fun p => seq (fst p) (S (snd p) - fst p)) I.

Lemma expand_spec : forall x I, memi x I = true -> In x (expand I).
Proof.
  intros x I H. apply memi_true in H. destruct H as [lo [hi [Hin Hb]]].
  apply in_flat_map. exists (lo, hi). split; auto. cbn [fst snd]. apply in_seq. lia.
Qed.

(* ===================================================================== automata *)

Definition word := list nat.

Record nfa := mknfa {
  ninit : list nat;
  nfin : list nat;
  nes : list (nat * (option iv * nat))     (* (q, (None, q')) epsilon, (q, (Some X, q')) *)
}.

Inductive run (A : nfa) : nat -> word -> nat -> Prop :=
| r_nil : forall q, run A q [] q
| r_eps : forall q q' w q'', In (q, (None, q')) (nes A) -> run A q' w q'' -> run A q w q''
| r_sym : forall q X x q' w q'', In (q, (Some X, q')) (nes A) -> memi x X = true ->
    run A q' w q'' -> run A q (x :: w) q''.

Definition lang (A : nfa) (w : word) : Prop :=
  exists q0 qf, In q0 (ninit A) /\ In qf (nfin A) /\ run A q0 w qf.

Lemma run_app : forall A q v q1 w q2, run A q v q1 -> run A q1 w q2 -> run A q (v ++ w) q2.
Proof.
  intros A q v q1 w q2 H1. induction H1; intros H2; simpl; auto.
  - eapply r_eps; eauto.
  - eapply r_sym; eauto.
Qed.

Inductive outspec := ONone | OSet (Y : iv) | OCopy.

Record sft := mksft {
  tinit : list nat;
  tfin : list nat;
  tes : list (nat * (option iv * outspec * nat))
}.

(* emits inp o e: the class written (e) by output spec o when inp was read *)
Inductive emits : option nat -> outspec -> option nat -> Prop :=
| em_none : forall i, emits i ONone None
| em_set : forall i Y y, memi y Y = true -> emits i (OSet Y) (Some y)
| em_copy : forall k, emits (Some k) OCopy (Some k)
| em_copy0 : emits None OCopy None.

Definition cons_opt (e : option nat) (u : word) : word :=
  match e with None => u | Some x => x :: u end.

Lemma cons_opt_app : forall e u v, cons_opt e u ++ v = cons_opt e (u ++ v).
Proof. destruct e; reflexivity. Qed.

Inductive trun (T : sft) : nat -> word -> word -> nat -> Prop :=
| t_nil : forall t, trun T t [] [] t
| t_eps : forall t o t' e w u t'', In (t, (None, o, t')) (tes T) -> emits None o e ->
    trun T t' w u t'' -> trun T t w (cons_opt e u) t''
| t_sym : forall t G o t' k e w u t'', In (t, (Some G, o, t')) (tes T) -> memi k G = true ->
    emits (Some k) o e -> trun T t' w u t'' -> trun T t (k :: w) (cons_opt e u) t''.

Definition img (T : sft) (L : word -> Prop) (u : word) : Prop :=
  exists w t0 tf, L w /\ In t0 (tinit T) /\ In tf (tfin T) /\ trun T t0 w u tf.

Fixpoint chain_img (Ts : list sft) (L : word -> Prop) : word -> Prop :=
  match Ts with [] => L | T :: Ts' => chain_img Ts' (img T L) end.

Lemma img_ext : forall T (L L' : word -> Prop), (forall w, L w <-> L' w) ->
  forall u, img T L u <-> img T L' u.
Proof.
  intros T L L' H u. unfold img. split; intros [w [t0 [tf [H1 H2]]]]; exists w, t0, tf;
  split; auto; apply H; auto.
Qed.

Lemma img_mono : forall T (L L' : word -> Prop), (forall w, L w -> L' w) ->
  forall u, img T L u -> img T L' u.
Proof. intros T L L' H u [w [t0 [tf [H1 H2]]]]. exists w, t0, tf. auto. Qed.

Lemma chain_ext : forall Ts (L L' : word -> Prop), (forall w, L w <-> L' w) ->
  forall u, chain_img Ts L u <-> chain_img Ts L' u.
Proof.
  induction Ts as [|T Ts IH]; simpl; intros L L' H u; auto.
  apply IH. apply img_ext. auto.
Qed.

Lemma chain_mono : forall Ts (L L' : word -> Prop), (forall w, L w -> L' w) ->
  forall u, chain_img Ts L u -> chain_img Ts L' u.
Proof.
  induction Ts as [|T Ts IH]; simpl; intros L L' H u; auto.
  apply IH. apply img_mono. auto.
Qed.

(* ===================================================================== product moves *)

Section Product.
Variable A : nfa.
Variable T : sft.

Inductive imove : nat * nat -> option nat -> nat * nat -> Prop :=
| im_aeps : forall a a' t, In (a, (None, a')) (nes A) -> imove (a, t) None (a', t)
| im_teps : forall a t o t' e, In (t, (None, o, t')) (tes T) -> emits None o e ->
    imove (a, t) e (a, t')
| im_both : forall a a' t G X o t' k e, In (t, (Some G, o, t')) (tes T) ->
    In (a, (Some X, a')) (nes A) -> memi k G = true -> memi k X = true -> emits (Some k) o e ->
    imove (a, t) e (a', t').

Inductive ipath : nat * nat -> word -> nat * nat -> Prop :=
| ip_nil : forall c, ipath c [] c
| ip_step : forall c e c' u c'', imove c e c' -> ipath c' u c'' -> ipath c (cons_opt e u) c''.

Lemma ipath_app : forall c u c1 v c2, ipath c u c1 -> ipath c1 v c2 -> ipath c (u ++ v) c2.
Proof.
  intros c u c1 v c2 H. induction H; intros H2; simpl; auto.
  rewrite cons_opt_app. econstructor; eauto.
Qed.

Lemma run_nil_ipath : forall a a', run A a [] a' -> forall t, ipath (a, t) [] (a', t).
Proof.
  intros a a' H. remember [] as w. induction H; intros t; try discriminate.
  - constructor.
  - subst. change ([] : word) with (cons_opt None []). econstructor.
    + apply im_aeps. eauto.
    + apply IHrun. auto.
Qed.

Lemma run_cons_inv : forall a k w a', run A a (k :: w) a' ->
  exists a1 X a2, run A a [] a1 /\ In (a1, (Some X, a2)) (nes A) /\ memi k X = true /\
                  run A a2 w a'.
Proof.
  intros a k w a' H. remember (k :: w) as w0. revert k w Heqw0.
  induction H; intros k0 w0 E; try discriminate.
  - destruct (IHrun k0 w0 E) as [a1 [X [a2 [H1 [H2 [H3 H4]]]]]].
    exists a1, X, a2. repeat split; auto. eapply r_eps; eauto.
  - inversion E; subst. exists q, X, q'. repeat split; auto. constructor.
Qed.

Lemma trun_ipath : forall t w u t', trun T t w u t' ->
  forall a a', run A a w a' -> ipath (a, t) u (a', t').
Proof.
  intros t w u t' H. induction H; intros a a' HA.
  - apply run_nil_ipath. auto.
  - econstructor; [eapply im_teps; eauto | auto].
  - destruct (run_cons_inv _ _ _ _ HA) as [a1 [X [a2 [J1 [J2 [J3 J4]]]]]].
    change (cons_opt e u) with ([] ++ cons_opt e u).
    eapply ipath_app; [apply run_nil_ipath; eauto|].
    econstructor; [eapply im_both; eauto | auto].
Qed.

Lemma ipath_trun : forall c u c', ipath c u c' ->
  exists w, run A (fst c) w (fst c') /\ trun T (snd c) w u (snd c').
Proof.
  intros c u c' H. induction H.
  - exists []. split; constructor.
  - destruct IHipath as [w [HA HT]]. inversion H; subst; simpl in *.
    + exists w. split; [eapply r_eps; eauto|]. inversion H0; subst; simpl.
      (* epsilon move of A: e = None *)
      exact HT. exact HT.
    + exists w. split; auto. eapply t_eps; eauto.
    + exists (k :: w). split; [eapply r_sym; eauto | eapply t_sym; eauto].
Qed.

Theorem img_ipath : forall u, img T (lang A) u <->
  exists a0 t0 af tf, In a0 (ninit A) /\ In t0 (tinit T) /\ In af (nfin A) /\ In tf (tfin T) /\
                      ipath (a0, t0) u (af, tf).
Proof.
  intros u. split.
  - intros [w [t0 [tf [[a0 [af [Ha0 [Haf HA]]]] [Ht0 [Htf HT]]]]]].
    exists a0, t0, af, tf. repeat split; auto. eapply trun_ipath; eauto.
  - intros [a0 [t0 [af [tf [Ha0 [Ht0 [Haf [Htf HP]]]]]]]].
    destruct (ipath_trun _ _ _ HP) as [w [HA HT]]. simpl in *.
    exists w, t0, tf. repeat split; auto. exists a0, af. auto.
Qed.

End Product.

(* ===================================================================== generic lemmas *)

Lemma memi_flat_map : forall A (f : A -> iv) l x, memi x (flat_map f l) = true ->
  exists y, In y l /\ memi x (f y) = true.
Proof.
  induction l as [|y l IH]; simpl; intros x H; [discriminate|].
  rewrite memi_app in H. apply orb_true_iff in H. destruct H as [H|H].
  - exists y. auto.
  - destruct (IH x H) as [z [Hz Hx]]. exists z. auto.
Qed.

Fixpoint assoc (t : nat) (l : list (nat * nat)) : option nat :=
  match l with
  | [] => None
  | (t', r) :: l' => if t =? t' then Some r else assoc t l'
  end.

Lemma assoc_in : forall t l r, assoc t l = Some r -> In (t, r) l.
Proof.
  induction l as [|[t' r'] l IH]; simpl; intros r H; [discriminate|].
  destruct (t =? t') eqn:E.
  - apply Nat.eqb_eq in E. inversion H; subst. left; auto.
  - right. auto.
Qed.

(* ===================================================================== stage certificates *)

Definition amap_t := NM.t (list (option iv * nat)).
Definition tmap_t := NM.t (list (option iv * outspec * nat)).

(* the moves of a product configuration: (None, c') writes nothing, (Some J, c') writes one
   class of J *)
Definition moves (am : amap_t) (tm : tmap_t) (c : nat * nat) : list (option iv * (nat * nat)) :=
  let a := fst c in
  let t := snd c in
  flat_map (fun e => match e with (None, a') => [(None, (a', t))] | _ => [] end) (get am a) ++
  flat_map (fun e =>
    match e with
    | ((None, o), t') =>
        match o with OSet Y => [(Some Y, (a, t'))] | _ => [(None, (a, t'))] end
    | ((Some G, o), t') =>
        flat_map (fun e2 =>
          match e2 with
          | (Some X, a') =>
              let J := inter G X in
              if nonempty J then
                match o with
                | ONone => [(None, (a', t'))]
                | OSet Y => [(Some Y, (a', t'))]
                | OCopy => [(Some J, (a', t'))]
                end
              else []
          | _ => []
          end) (get am a)
    end) (get tm t).

Definition demits (d : option iv) (e : option nat) : Prop :=
  match d with None => e = None | Some J => exists x, e = Some x /\ memi x J = true end.

Section StageProofs.
Variable A : nfa.
Variable T : sft.
Let am := group (nes A).
Let tm := group (tes T).

Lemma moves_sound : forall c d c' e, In (d, c') (moves am tm c) -> demits d e ->
  imove A T c e c'.
Proof.
  intros [a t] d c' e Hin Hd. unfold moves in Hin. simpl in Hin.
  apply in_app_or in Hin. destruct Hin as [Hin|Hin].
  - apply in_flat_map in Hin. destruct Hin as [[[X|] a'] [Hg Hin]]; simpl in Hin;
      [contradiction|]. destruct Hin as [Hin|[]]. inversion Hin; subst. simpl in Hd. subst.
    apply im_aeps. apply (group_spec _ (nes A)). exact Hg.
  - apply in_flat_map in Hin. destruct Hin as [[[[G|] o] t'] [Hg Hin]];
      apply (group_spec _ (tes T)) in Hg.
    + apply in_flat_map in Hin. destruct Hin as [[[X|] a'] [Ha Hin]]; [|contradiction].
      apply (group_spec _ (nes A)) in Ha.
      destruct (nonempty (inter G X)) eqn:NE; [|contradiction].
      destruct o; destruct Hin as [Hin|[]]; inversion Hin; subst; simpl in Hd.
      * apply nonempty_spec in NE. destruct NE as [k Hk]. apply memi_inter in Hk.
        destruct Hk. subst. eapply im_both; eauto. constructor.
      * apply nonempty_spec in NE. destruct NE as [k Hk]. apply memi_inter in Hk.
        destruct Hk. destruct Hd as [y [Hy1 Hy2]]. subst. eapply im_both; eauto. constructor; auto.
      * destruct Hd as [y [Hy1 Hy2]]. subst. apply memi_inter in Hy2. destruct Hy2.
        eapply im_both; eauto. constructor.
    + destruct o; destruct Hin as [Hin|[]]; inversion Hin; subst; simpl in Hd.
      * subst. eapply im_teps; eauto. constructor.
      * destruct Hd as [y [Hy1 Hy2]]. subst. eapply im_teps; eauto. constructor; auto.
      * subst. eapply im_teps; eauto. constructor.
Qed.

Lemma moves_complete : forall c e c', imove A T c e c' ->
  exists d, In (d, c') (moves am tm c) /\ demits d e.
Proof.
  intros c e c' H. destruct H; unfold moves; simpl.
  - exists None. split; [|reflexivity]. apply in_or_app. left. apply in_flat_map.
    exists (None, a'). split; [apply (group_spec _ (nes A)); auto | left; auto].
  - inversion H0; subst.
    + exists None. split; [|reflexivity]. apply in_or_app. right. apply in_flat_map.
      exists (None, ONone, t'). split; [apply (group_spec _ (tes T)); auto | left; auto].
    + exists (Some Y). split; [|exists y; auto]. apply in_or_app. right. apply in_flat_map.
      exists (None, OSet Y, t'). split; [apply (group_spec _ (tes T)); auto | left; auto].
    + exists None. split; [|reflexivity]. apply in_or_app. right. apply in_flat_map.
      exists (None, OCopy, t'). split; [apply (group_spec _ (tes T)); auto | left; auto].
  - assert (NE : nonempty (inter G X) = true).
    { apply nonempty_spec. exists k. apply memi_inter. auto. }
    assert (Hm : forall d, In (d, (a', t')) (match o with
                                      | ONone => [(None, (a', t'))]
                                      | OSet Y => [(Some Y, (a', t'))]
                                      | OCopy => [(Some (inter G X), (a', t'))] end) ->
                 In (d, (a', t')) (moves am tm (a, t))).
    { intros d Hd. unfold moves. simpl. apply in_or_app. right. apply in_flat_map.
      exists (Some G, o, t'). split; [apply (group_spec _ (tes T)); auto|].
      apply in_flat_map. exists (Some X, a'). split; [apply (group_spec _ (nes A)); auto|].
      rewrite NE. auto. }
    inversion H3; subst.
    + exists None. split; [apply Hm; left; auto | reflexivity].
    + exists (Some Y). split; [apply Hm; left; auto | exists y; auto].
    + exists (Some (inter G X)). split; [apply Hm; left; auto|].
      exists k. split; auto. apply memi_inter. auto.
Qed.

End StageProofs.

Definition bmap_t := NM.t (list (option iv * nat)).

Definition beps (bm : bmap_t) (r r' : nat) : bool :=
  existsb (fun e => match e with (None, r2) => r2 =? r' | _ => false end) (get bm r).

Definition bunion (bm : bmap_t) (r r' : nat) : iv :=
  flat_map (fun e => match e with (Some L, r2) => if r2 =? r' then L else [] | _ => [] end)
           (get bm r).

Definition mu (mm : NM.t (list (nat * nat))) (c : nat * nat) : option nat :=
  assoc (snd c) (get mm (fst c)).

Definition isdead (dm : NM.t (list nat)) (c : nat * nat) : bool := mem (snd c) (get dm (fst c)).

Definition mueq mm c r : bool := match mu mm c with Some r2 => r2 =? r | None => false end.

Definition munion am tm mm c r' : iv :=
  flat_map (fun dc => match dc with (Some J, c2) => if mueq mm c2 r' then J else [] | _ => [] end)
           (moves am tm c).

Definition meps am tm mm c r' : bool :=
  existsb (fun dc => match dc with (None, c2) => mueq mm c2 r' | _ => false end) (moves am tm c).

Definition check_conf am tm bm mm dm (afin tfn bfin : natset) (c : nat * nat) (r : nat) : bool :=
  Bool.eqb (inset afin (fst c) && inset tfn (snd c)) (inset bfin r) &&
  forallb (fun dc => match dc with
                     | (d, c2) => match mu mm c2 with
                                  | None => isdead dm c2
                                  | Some r2 => match d with
                                               | None => beps bm r r2
                                               | Some J => incl_iv J (bunion bm r r2)
                                               end
                                  end
                     end) (moves am tm c) &&
  forallb (fun e => match e with
                    | (None, r2) => meps am tm mm c r2
                    | (Some L, r2) => incl_iv L (munion am tm mm c r2)
                    end) (get bm r).

(* B accepts exactly img T (lang A); mul lists (a, (t, r)): configuration (a, t) maps to r *)
Definition check_stage (A : nfa) (T : sft) (B : nfa) (mul : list (nat * (nat * nat)))
           (dead : list (nat * nat)) : bool :=
  let am := group (nes A) in
  let tm := group (tes T) in
  let bm := group (nes B) in
  let mm := group mul in
  let dm := group dead in
  let afin := mkset (nfin A) in
  let tfn := mkset (tfin T) in
  let bfin := mkset (nfin B) in
  let binit := mkset (ninit B) in
  forallb (fun c => negb (inset afin (fst c) && inset tfn (snd c)) &&
                    forallb (fun dc => isdead dm (snd dc)) (moves am tm c)) dead &&
  forallb (fun a0 => forallb (fun t0 => match mu mm (a0, t0) with
                                         | Some r => inset binit r
                                         | None => isdead dm (a0, t0) end) (tinit T)) (ninit A) &&
  forallb (fun r0 => existsb (fun a0 => existsb (fun t0 => mueq mm (a0, t0) r0) (tinit T))
                             (ninit A)) (ninit B) &&
  forallb (fun e => match mu mm (fst e, fst (snd e)) with
                    | Some r => check_conf am tm bm mm dm afin tfn bfin (fst e, fst (snd e)) r
                    | None => false end) mul.

Lemma mu_in : forall mul c r, mu (group mul) c = Some r -> In (fst c, (snd c, r)) mul.
Proof.
  intros mul [a t] r H. unfold mu in H. simpl in *. apply assoc_in in H.
  apply (group_spec _ mul) in H. auto.
Qed.

Lemma mueq_spec : forall mm c r, mueq mm c r = true -> mu mm c = Some r.
Proof.
  intros mm c r H. unfold mueq in H. destruct (mu mm c); [|discriminate].
  apply Nat.eqb_eq in H. subst; auto.
Qed.

Theorem stage_ok : forall A T B mul dead, check_stage A T B mul dead = true ->
  forall u, lang B u <-> img T (lang A) u.
Proof.
  intros A T B mul dead H. unfold check_stage in H. cbv zeta in H.
  apply andb_true_iff in H. destruct H as [H Hconf]. apply andb_true_iff in H.
  destruct H as [H Hinit2]. apply andb_true_iff in H. destruct H as [Hdead Hinit1].
  set (am := group (nes A)) in *. set (tm := group (tes T)) in *.
  set (bm := group (nes B)) in *. set (mm := group mul) in *. set (dm := group dead) in *.
  assert (HD : forall c, isdead dm c = true ->
     negb (inset (mkset (nfin A)) (fst c) && inset (mkset (tfin T)) (snd c)) = true /\
     forall d c', In (d, c') (moves am tm c) -> isdead dm c' = true).
  { intros [a t] Hd. unfold isdead in Hd. apply mem_spec in Hd. simpl in Hd.
    apply (group_spec _ dead) in Hd. rewrite forallb_forall in Hdead. specialize (Hdead _ Hd).
    apply andb_true_iff in Hdead. destruct Hdead as [H1 H2]. split; auto.
    intros d c' Hin. rewrite forallb_forall in H2. apply (H2 _ Hin). }
  assert (Hdpath : forall c u c', ipath A T c u c' -> isdead dm c = true ->
     ~ (In (fst c') (nfin A) /\ In (snd c') (tfin T))).
  { intros c u c' Hp. induction Hp; intros Hd.
    - destruct (HD c Hd) as [Hn _]. intros [Ha Ht]. apply inset_spec in Ha. apply inset_spec in Ht.
      rewrite Ha, Ht in Hn. discriminate.
    - apply IHHp. destruct (moves_complete A T _ _ _ H) as [d [Hin _]].
      destruct (HD c Hd) as [_ Hm]. apply (Hm d). exact Hin. }
  assert (HC : forall c r, mu mm c = Some r ->
     check_conf am tm bm mm dm (mkset (nfin A)) (mkset (tfin T)) (mkset (nfin B)) c r = true).
  { intros [a t] r Hm. pose proof (mu_in _ _ _ Hm) as Hin. rewrite forallb_forall in Hconf.
    specialize (Hconf _ Hin). simpl in Hconf. rewrite Hm in Hconf. exact Hconf. }
  assert (Hfin : forall c r, mu mm c = Some r ->
     (In (fst c) (nfin A) /\ In (snd c) (tfin T) <-> In r (nfin B))).
  { intros c r Hm. specialize (HC c r Hm). unfold check_conf in HC.
    apply andb_true_iff in HC. destruct HC as [HC _]. apply andb_true_iff in HC.
    destruct HC as [HC _]. apply Bool.eqb_prop in HC.
    rewrite <- !inset_spec. rewrite <- andb_true_iff. rewrite HC. tauto. }
  (* forward: product paths are runs of B *)
  assert (Hfw : forall c u c', ipath A T c u c' -> In (fst c') (nfin A) /\ In (snd c') (tfin T) ->
                forall r, mu mm c = Some r -> exists r', mu mm c' = Some r' /\ run B r u r').
  { intros c u c' Hp. induction Hp; intros Hcf r Hm.
    - exists r. split; auto. constructor.
    - destruct (moves_complete A T _ _ _ H) as [d [Hd Hde]].
      pose proof (HC _ _ Hm) as HCc. unfold check_conf in HCc.
      apply andb_true_iff in HCc. destruct HCc as [HCc _]. apply andb_true_iff in HCc.
      destruct HCc as [_ HCc]. rewrite forallb_forall in HCc. specialize (HCc _ Hd).
      simpl in HCc. destruct (mu mm c') as [r1|] eqn:E1;
        [| exfalso; exact (Hdpath _ _ _ Hp HCc Hcf)].
      destruct (IHHp Hcf r1 eq_refl) as [r' [Hr' Hrun]]. exists r'. split; auto.
      destruct d as [J|]; simpl in Hde.
      + destruct Hde as [x [Hx1 Hx2]]. subst. simpl.
        pose proof (incl_iv_spec _ _ HCc x Hx2) as Hu. unfold bunion in Hu.
        apply memi_flat_map in Hu. destruct Hu as [[[L|] r2] [Hin Hx]]; [|discriminate].
        destruct (r2 =? r1) eqn:Er; [|discriminate]. apply Nat.eqb_eq in Er. subst.
        apply (group_spec _ (nes B)) in Hin. eapply r_sym; eauto.
      + subst. simpl. unfold beps in HCc. apply existsb_exists in HCc.
        destruct HCc as [[[L|] r2] [Hin Hx]]; [discriminate|]. apply Nat.eqb_eq in Hx. subst.
        apply (group_spec _ (nes B)) in Hin. eapply r_eps; eauto. }
  (* backward: runs of B are product paths *)
  assert (Hbw : forall r u r', run B r u r' -> forall c, mu mm c = Some r ->
                exists c', mu mm c' = Some r' /\ ipath A T c u c').
  { intros r u r' Hr. induction Hr; intros c Hm.
    - exists c. split; auto. constructor.
    - pose proof (HC _ _ Hm) as HCc. unfold check_conf in HCc.
      apply andb_true_iff in HCc. destruct HCc as [_ HCc]. rewrite forallb_forall in HCc.
      assert (Hg : In (None, q') (get bm q)) by (apply (group_spec _ (nes B)); auto).
      specialize (HCc _ Hg). simpl in HCc. unfold meps in HCc. apply existsb_exists in HCc.
      destruct HCc as [[[J|] c2] [Hin Hx]]; [discriminate|]. apply mueq_spec in Hx.
      destruct (IHHr c2 Hx) as [c' [Hc' Hp]]. exists c'. split; auto.
      change w with (cons_opt None w). econstructor; [|exact Hp].
      eapply moves_sound; [exact Hin | reflexivity].
    - pose proof (HC _ _ Hm) as HCc. unfold check_conf in HCc.
      apply andb_true_iff in HCc. destruct HCc as [_ HCc]. rewrite forallb_forall in HCc.
      assert (Hg : In (Some X, q') (get bm q)) by (apply (group_spec _ (nes B)); auto).
      specialize (HCc _ Hg). simpl in HCc.
      pose proof (incl_iv_spec _ _ HCc x H0) as Hu. unfold munion in Hu.
      apply memi_flat_map in Hu. destruct Hu as [[[J|] c2] [Hin Hx]]; [|discriminate].
      destruct (mueq mm c2 q') eqn:Eq; [|discriminate]. apply mueq_spec in Eq.
      destruct (IHHr c2 Eq) as [c' [Hc' Hp]]. exists c'. split; auto.
      change (x :: w) with (cons_opt (Some x) w). econstructor; [|exact Hp].
      eapply moves_sound; [exact Hin | exists x; auto]. }
  intros u. rewrite img_ipath. split.
  - intros [r0 [rf [Hr0 [Hrf Hrun]]]].
    rewrite forallb_forall in Hinit2. specialize (Hinit2 _ Hr0).
    apply existsb_exists in Hinit2. destruct Hinit2 as [a0 [Ha0 Hx]].
    apply existsb_exists in Hx. destruct Hx as [t0 [Ht0 Hx]]. apply mueq_spec in Hx.
    destruct (Hbw _ _ _ Hrun _ Hx) as [[af tf] [Hcf Hp]].
    apply Hfin in Hcf. apply Hcf in Hrf. destruct Hrf as [Haf Htf].
    exists a0, t0, af, tf. auto.
  - intros [a0 [t0 [af [tf [Ha0 [Ht0 [Haf [Htf Hp]]]]]]]].
    rewrite forallb_forall in Hinit1. specialize (Hinit1 _ Ha0). rewrite forallb_forall in Hinit1.
    specialize (Hinit1 _ Ht0). destruct (mu mm (a0, t0)) as [r0|] eqn:E0;
      [| exfalso; exact (Hdpath _ _ _ Hp Hinit1 (conj Haf Htf))].
    apply inset_spec in Hinit1.
    destruct (Hfw _ _ _ Hp (conj Haf Htf) _ E0) as [rf [Hrf Hrun]].
    exists r0, rf. repeat split; auto. apply (Hfin _ _ Hrf). simpl. auto.
Qed.

(* ===================================================================== inclusion certificates *)

Definition epsucc (bm : bmap_t) (Q : list nat) : list nat :=
  flat_map (fun s => flat_map (fun e => match e with (None, s') => [s'] | _ => [] end) (get bm s)) Q.

Fixpoint eclose (bm : bmap_t) (n : nat) (Q : list nat) : list nat :=
  match n with
  | 0 => Q
  | S n' => match filter (fun s => negb (mem s Q)) (epsucc bm Q) with
            | [] => Q
            | N => eclose bm n' (Q ++ nodup Nat.eq_dec N)
            end
  end.

Definition step (bm : bmap_t) (x : nat) (Q : list nat) : list nat :=
  flat_map (fun s => flat_map (fun e => match e with
                                        | (Some L, s') => if memi x L then [s'] else []
                                        | _ => [] end) (get bm s)) Q.

Definition post bm n x Q := eclose bm n (step bm x Q).

Section InclProofs.
Variable B : nfa.
Let bm := group (nes B).

Lemma epsucc_sound : forall Q s, In s (epsucc bm Q) -> exists s0, In s0 Q /\ run B s0 [] s.
Proof.
  intros Q s H. apply in_flat_map in H. destruct H as [s0 [Hs0 H]].
  apply in_flat_map in H. destruct H as [[[L|] s'] [Hg H]]; [contradiction|].
  destruct H as [H|[]]. subst. apply (group_spec _ (nes B)) in Hg.
  exists s0. split; auto. eapply r_eps; eauto. constructor.
Qed.

Lemma eclose_sound : forall n Q s, In s (eclose bm n Q) -> exists s0, In s0 Q /\ run B s0 [] s.
Proof.
  induction n as [|n IH]; intros Q s H; cbn [eclose] in H.
  - exists s. split; auto. constructor.
  - destruct (filter _ (epsucc bm Q)) as [|y l] eqn:E.
    + exists s. split; auto. constructor.
    + destruct (IH _ _ H) as [s1 [Hs1 Hr1]]. apply in_app_or in Hs1. destruct Hs1 as [Hs1|Hs1].
      * exists s1. auto.
      * apply nodup_In in Hs1. rewrite <- E in Hs1. apply filter_In in Hs1. destruct Hs1 as [Hs1 _].
        destruct (epsucc_sound _ _ Hs1) as [s0 [Hs0 Hr0]]. exists s0. split; auto.
        change ([] : word) with ([] ++ [] : word). eapply run_app; eauto.
Qed.

Lemma step_sound : forall x Q s, In s (step bm x Q) -> exists s0, In s0 Q /\ run B s0 [x] s.
Proof.
  intros x Q s H. apply in_flat_map in H. destruct H as [s0 [Hs0 H]].
  apply in_flat_map in H. destruct H as [[[L|] s'] [Hg H]]; [|contradiction].
  destruct (memi x L) eqn:Ex; [|contradiction]. destruct H as [H|[]]. subst.
  apply (group_spec _ (nes B)) in Hg. exists s0. split; auto. eapply r_sym; eauto. constructor.
Qed.

Lemma post_sound : forall n x Q s, In s (post bm n x Q) -> exists s0, In s0 Q /\ run B s0 [x] s.
Proof.
  intros n x Q s H. unfold post in H. destruct (eclose_sound _ _ _ H) as [s1 [Hs1 Hr1]].
  destruct (step_sound _ _ _ Hs1) as [s0 [Hs0 Hr0]]. exists s0. split; auto.
  change [x] with ([x] ++ []). eapply run_app; eauto.
Qed.

End InclProofs.

Definition covered (im : NM.t (list (list nat))) (q : nat) (Q : list nat) : bool :=
  existsb (fun Q2 => subset Q2 Q) (get im q).

(* lang S is included in lang Tb; inv lists (source state, set of target states) *)
Definition check_incl (Sa Tb : nfa) (inv : list (nat * list nat)) : bool :=
  let sm := group (nes Sa) in
  let bm := group (nes Tb) in
  let im := group inv in
  let sfin := mkset (nfin Sa) in
  let bfin := mkset (nfin Tb) in
  let n := S (length (nes Tb)) in
  forallb (fun q0 => covered im q0 (eclose bm n (ninit Tb))) (ninit Sa) &&
  forallb (fun e =>
    (negb (inset sfin (fst e)) || existsb (inset bfin) (snd e)) &&
    forallb (fun ed => match ed with
                       | (None, q') => covered im q' (snd e)
                       | (Some X, q') => forallb (fun x => covered im q' (post bm n x (snd e)))
                                                 (expand X)
                       end) (get sm (fst e))) inv.

Theorem incl_ok : forall Sa Tb inv, check_incl Sa Tb inv = true ->
  forall w, lang Sa w -> lang Tb w.
Proof.
  intros Sa Tb inv H. unfold check_incl in H. cbv zeta in H.
  apply andb_true_iff in H. destruct H as [Hinit Hinv].
  set (bm := group (nes Tb)) in *. set (im := group inv) in *.
  set (n := S (length (nes Tb))) in *.
  assert (Hcov : forall q Q, covered im q Q = true ->
            exists Q2, In (q, Q2) inv /\ forall s, In s Q2 -> In s Q).
  { intros q Q Hc. unfold covered in Hc. apply existsb_exists in Hc.
    destruct Hc as [Q2 [Hin Hs]]. exists Q2. split.
    - apply (group_spec _ inv). exact Hin.
    - apply subset_spec. auto. }
  assert (Key : forall q w qf, run Sa q w qf -> In qf (nfin Sa) ->
     forall Q, In (q, Q) inv -> forall v,
     (forall s, In s Q -> exists s0, In s0 (ninit Tb) /\ run Tb s0 v s) ->
     lang Tb (v ++ w)).
  { intros q w qf Hr. induction Hr; intros Hf Q HQ v Hreach;
      rewrite forallb_forall in Hinv; pose proof (Hinv _ HQ) as He; simpl in He;
      apply andb_true_iff in He; destruct He as [Hfin He]; rewrite forallb_forall in He.
    - apply orb_true_iff in Hfin. destruct Hfin as [Hfin|Hfin].
      + apply negb_true_iff in Hfin. assert (inset (mkset (nfin Sa)) q = true)
          by (apply inset_spec; auto). congruence.
      + apply existsb_exists in Hfin. destruct Hfin as [s [Hs Hsf]]. apply inset_spec in Hsf.
        destruct (Hreach s Hs) as [s0 [Hs0 Hr0]]. exists s0, s. rewrite app_nil_r. auto.
    - assert (Hg : In (None, q') (get (group (nes Sa)) q)) by (apply (group_spec _ (nes Sa)); auto).
      specialize (He _ Hg). simpl in He. destruct (Hcov _ _ He) as [Q2 [HQ2 Hsub]].
      apply (IHHr Hf Q2 HQ2 v). intros s Hs. apply Hreach. auto.
    - assert (Hg : In (Some X, q') (get (group (nes Sa)) q)) by (apply (group_spec _ (nes Sa)); auto).
      specialize (He _ Hg). simpl in He. rewrite forallb_forall in He.
      specialize (He x (expand_spec _ _ H0)). destruct (Hcov _ _ He) as [Q2 [HQ2 Hsub]].
      replace (v ++ x :: w) with ((v ++ [x]) ++ w) by (rewrite <- app_assoc; reflexivity).
      apply (IHHr Hf Q2 HQ2 (v ++ [x])). intros s Hs.
      destruct (post_sound Tb n x Q s (Hsub s Hs)) as [s1 [Hs1 Hr1]].
      destruct (Hreach s1 Hs1) as [s0 [Hs0 Hr0]]. exists s0. split; auto. eapply run_app; eauto. }
  intros w [q0 [qf [Hq0 [Hqf Hr]]]].
  rewrite forallb_forall in Hinit. specialize (Hinit _ Hq0).
  destruct (Hcov _ _ Hinit) as [Q2 [HQ2 Hsub]].
  apply (Key _ _ _ Hr Hqf Q2 HQ2 []). intros s Hs.
  destruct (eclose_sound Tb n _ _ (Hsub s Hs)) as [s0 [Hs0 Hr0]]. exists s0. auto.
Qed.

(* ===================================================================== union *)

Definition union_nfa (A B : nfa) : nfa :=
  mknfa (map (fun q => 2 * q) (ninit A) ++ map (fun q => 2 * q + 1) (ninit B))
        (map (fun q => 2 * q) (nfin A) ++ map (fun q => 2 * q + 1) (nfin B))
        (map (fun e => (2 * fst e, (fst (snd e), 2 * snd (snd e)))) (nes A) ++
         map (fun e => (2 * fst e + 1, (fst (snd e), 2 * snd (snd e) + 1))) (nes B)).

Lemma union_run_l : forall A B q w q', run A q w q' -> run (union_nfa A B) (2 * q) w (2 * q').
Proof.
  intros A B q w q' H. induction H.
  - constructor.
  - eapply r_eps; [|eauto]. simpl. apply in_or_app. left.
    apply in_map_iff. exists (q, (None, q')). auto.
  - eapply r_sym; [|eauto|eauto]. simpl. apply in_or_app. left.
    apply in_map_iff. exists (q, (Some X, q')). auto.
Qed.

Lemma union_run_r : forall A B q w q', run B q w q' -> run (union_nfa A B) (2 * q + 1) w (2 * q' + 1).
Proof.
  intros A B q w q' H. induction H.
  - constructor.
  - eapply r_eps; [|eauto]. simpl. apply in_or_app. right.
    apply in_map_iff. exists (q, (None, q')). auto.
  - eapply r_sym; [|eauto|eauto]. simpl. apply in_or_app. right.
    apply in_map_iff. exists (q, (Some X, q')). auto.
Qed.

Lemma union_edge : forall A B p l p', In (p, (l, p')) (nes (union_nfa A B)) ->
  (exists q q', p = 2 * q /\ p' = 2 * q' /\ In (q, (l, q')) (nes A)) \/
  (exists q q', p = 2 * q + 1 /\ p' = 2 * q' + 1 /\ In (q, (l, q')) (nes B)).
Proof.
  intros A B p l p' H. simpl in H. apply in_app_or in H. destruct H as [H|H];
    apply in_map_iff in H; destruct H as [[q [l' q']] [He Hin]]; simpl in He; inversion He; subst.
  - left. exists q, q'. auto.
  - right. exists q, q'. auto.
Qed.

Lemma union_run_inv : forall A B p w p', run (union_nfa A B) p w p' ->
  (forall q, p = 2 * q -> exists q', p' = 2 * q' /\ run A q w q') /\
  (forall q, p = 2 * q + 1 -> exists q', p' = 2 * q' + 1 /\ run B q w q').
Proof.
  intros A B p w p' H. induction H.
  - split; intros q0 E; exists q0; split; auto; constructor.
  - destruct IHrun as [IHl IHr]. apply union_edge in H. split; intros q0 E.
    + destruct H as [[q1 [q1' [E1 [E2 Hin]]]]|[q1 [q1' [E1 [E2 Hin]]]]]; [|lia].
      assert (q1 = q0) by lia. subst. destruct (IHl q1' eq_refl) as [qf [Hf Hr]].
      exists qf. split; auto. eapply r_eps; eauto.
    + destruct H as [[q1 [q1' [E1 [E2 Hin]]]]|[q1 [q1' [E1 [E2 Hin]]]]]; [lia|].
      assert (q1 = q0) by lia. subst. destruct (IHr q1' eq_refl) as [qf [Hf Hr]].
      exists qf. split; auto. eapply r_eps; eauto.
  - destruct IHrun as [IHl IHr]. apply union_edge in H. split; intros q0 E.
    + destruct H as [[q1 [q1' [E1 [E2 Hin]]]]|[q1 [q1' [E1 [E2 Hin]]]]]; [|lia].
      assert (q1 = q0) by lia. subst. destruct (IHl q1' eq_refl) as [qf [Hf Hr]].
      exists qf. split; auto. eapply r_sym; eauto.
    + destruct H as [[q1 [q1' [E1 [E2 Hin]]]]|[q1 [q1' [E1 [E2 Hin]]]]]; [lia|].
      assert (q1 = q0) by lia. subst. destruct (IHr q1' eq_refl) as [qf [Hf Hr]].
      exists qf. split; auto. eapply r_sym; eauto.
Qed.

Theorem union_lang : forall A B w, lang (union_nfa A B) w <-> lang A w \/ lang B w.
Proof.
  intros A B w. split.
  - intros [p0 [pf [H0 [Hf Hr]]]]. simpl in H0, Hf. apply union_run_inv in Hr.
    destruct Hr as [Hl Hr]. apply in_app_or in H0. destruct H0 as [H0|H0];
      apply in_map_iff in H0; destruct H0 as [q0 [E0 Hq0]]; subst.
    + destruct (Hl q0 eq_refl) as [qf [Ef Hrun]]. subst. left. exists q0, qf.
      repeat split; auto. apply in_app_or in Hf. destruct Hf as [Hf|Hf];
        apply in_map_iff in Hf; destruct Hf as [y [Ey Hy]]; [|lia].
      assert (y = qf) by lia. subst. auto.
    + destruct (Hr q0 eq_refl) as [qf [Ef Hrun]]. subst. right. exists q0, qf.
      repeat split; auto. apply in_app_or in Hf. destruct Hf as [Hf|Hf];
        apply in_map_iff in Hf; destruct Hf as [y [Ey Hy]]; [lia|].
      assert (y = qf) by lia. subst. auto.
  - intros [[q0 [qf [H0 [Hf Hr]]]]|[q0 [qf [H0 [Hf Hr]]]]].
    + exists (2 * q0), (2 * qf). simpl. repeat split.
      * apply in_or_app. left. apply in_map_iff. exists q0. auto.
      * apply in_or_app. left. apply in_map_iff. exists qf. auto.
      * apply union_run_l. auto.
    + exists (2 * q0 + 1), (2 * qf + 1). simpl. repeat split.
      * apply in_or_app. right. apply in_map_iff. exists q0. auto.
      * apply in_or_app. right. apply in_map_iff. exists qf. auto.
      * apply union_run_r. auto.
Qed.

(* ===================================================================== chains of stages *)

Record stage := mkstage { st_t : sft; st_b : nfa; st_mu : list (nat * (nat * nat));
                          st_dead : list (nat * nat) }.

Fixpoint check_chain (A : nfa) (sts : list stage) : bool :=
  match sts with
  | [] => true
  | s :: r => check_stage A (st_t s) (st_b s) (st_mu s) (st_dead s) && check_chain (st_b s) r
  end.

Fixpoint last_nfa (A : nfa) (sts : list stage) : nfa :=
  match sts with [] => A | s :: r => last_nfa (st_b s) r end.

Theorem chain_ok : forall sts A, check_chain A sts = true ->
  forall u, lang (last_nfa A sts) u <-> chain_img (map st_t sts) (lang A) u.
Proof.
  induction sts as [|s r IH]; simpl; intros A H u; [tauto|].
  apply andb_true_iff in H. destruct H as [H1 H2]. rewrite (IH _ H2).
  apply chain_ext. intros w. apply (stage_ok _ _ _ _ _ H1).
Qed.

(* ROBUST: every output of the stage chain applied to lang A is in lang A *)
Definition check_robust (A : nfa) (sts : list stage) (inv : list (nat * list nat)) : bool :=
  check_chain A sts && check_incl (last_nfa A sts) A inv.

Theorem robust_ok : forall A sts inv, check_robust A sts inv = true ->
  forall u, chain_img (map st_t sts) (lang A) u -> lang A u.
Proof.
  intros A sts inv H u Hu. unfold check_robust in H. apply andb_true_iff in H.
  destruct H as [H1 H2]. apply (incl_ok _ _ _ H2). apply (chain_ok _ _ H1). auto.
Qed.

(* CERTIFIED_REPAIR: H preserves detection (P1) and catches every output (P3) *)
Definition check_repair (A H : nfa) (sts : list stage) (inv1 inv3 : list (nat * list nat)) : bool :=
  check_chain A sts && check_incl A H inv1 && check_incl (last_nfa A sts) H inv3.

Theorem repair_ok : forall A H sts inv1 inv3, check_repair A H sts inv1 inv3 = true ->
  (forall w, lang A w -> lang H w) /\
  (forall u, chain_img (map st_t sts) (lang A) u -> lang H u).
Proof.
  intros A H sts inv1 inv3 Hc. unfold check_repair in Hc.
  apply andb_true_iff in Hc. destruct Hc as [Hc H3]. apply andb_true_iff in Hc.
  destruct Hc as [Hch H1]. split.
  - apply (incl_ok _ _ _ H1).
  - intros u Hu. apply (incl_ok _ _ _ H3). apply (chain_ok _ _ Hch). auto.
Qed.

(* OPTIMAL_REPAIR: in addition (P5), H accepts nothing beyond lang A and its outputs; H is then
   the least language with P1 and P3, so it is included in every other repair. *)
Definition check_least (A H : nfa) (sts : list stage) (inv1 inv3 inv5 : list (nat * list nat)) :=
  check_repair A H sts inv1 inv3 && check_incl H (union_nfa A (last_nfa A sts)) inv5.

Theorem least_ok : forall A H sts inv1 inv3 inv5, check_least A H sts inv1 inv3 inv5 = true ->
  (forall u, lang H u <-> lang A u \/ chain_img (map st_t sts) (lang A) u) /\
  (forall H' : word -> Prop,
     (forall w, lang A w -> H' w) -> (forall u, chain_img (map st_t sts) (lang A) u -> H' u) ->
     forall u, lang H u -> H' u).
Proof.
  intros A H sts inv1 inv3 inv5 Hc. unfold check_least in Hc. apply andb_true_iff in Hc.
  destruct Hc as [Hr H5]. pose proof (repair_ok _ _ _ _ _ Hr) as [P1 P3].
  unfold check_repair in Hr. apply andb_true_iff in Hr. destruct Hr as [Hr _].
  apply andb_true_iff in Hr. destruct Hr as [Hch _].
  assert (Eq : forall u, lang H u <-> lang A u \/ chain_img (map st_t sts) (lang A) u).
  { intros u. split.
    - intros Hu. apply (incl_ok _ _ _ H5) in Hu. apply union_lang in Hu.
      destruct Hu as [Hu|Hu]; [left; auto | right; apply (chain_ok _ _ Hch); auto].
    - intros [Hu|Hu]; auto. }
  split; auto. intros H' H1' H3' u Hu. apply Eq in Hu. destruct Hu; auto.
Qed.

(* ===================================================================== counterexamples *)

(* membership: forward simulation with the (sound) closure *)
Fixpoint simulate (bm : bmap_t) (n : nat) (Q : list nat) (w : word) : list nat :=
  match w with [] => Q | x :: w' => simulate bm n (post bm n x Q) w' end.

Definition accepts (A : nfa) (w : word) : bool :=
  let bm := group (nes A) in
  let n := S (length (nes A)) in
  existsb (inset (mkset (nfin A))) (simulate bm n (eclose bm n (ninit A)) w).

Theorem accepts_ok : forall A w, accepts A w = true -> lang A w.
Proof.
  intros A w H. unfold accepts in H. cbv zeta in H.
  set (bm := group (nes A)) in *. set (n := S (length (nes A))) in *.
  assert (Hsim : forall w Q s, In s (simulate bm n Q w) -> exists s0, In s0 Q /\ run A s0 w s).
  { induction w0 as [|x w0 IH]; simpl; intros Q s Hs.
    - exists s. split; auto. constructor.
    - destruct (IH _ _ Hs) as [s1 [Hs1 Hr1]]. destruct (post_sound A n x Q s1 Hs1) as [s0 [Hs0 Hr0]].
      exists s0. split; auto. change (x :: w0) with ([x] ++ w0). eapply run_app; eauto. }
  apply existsb_exists in H. destruct H as [s [Hs Hf]]. apply inset_spec in Hf.
  destruct (Hsim _ _ _ Hs) as [s1 [Hs1 Hr1]]. destruct (eclose_sound A n _ _ Hs1) as [s0 [Hs0 Hr0]].
  exists s0, s. repeat split; auto. change w with ([] ++ w). eapply run_app; eauto.
Qed.

(* non-membership: a sequence of epsilon-closed state sets that contains every run *)
Definition eclosed (bm : bmap_t) (Q : list nat) : bool :=
  forallb (fun s => forallb (fun e => match e with (None, s') => mem s' Q | _ => true end) (get bm s)) Q.

Fixpoint rej_ok (bm : bmap_t) (fin : natset) (Q : list nat) (x : word) (Qs : list (list nat)) : bool :=
  eclosed bm Q &&
  match x, Qs with
  | [], [] => forallb (fun s => negb (inset fin s)) Q
  | k :: x', Q' :: Qs' =>
      forallb (fun s => forallb (fun e => match e with
                                          | (Some L, s') => negb (memi k L) || mem s' Q'
                                          | _ => true end) (get bm s)) Q &&
      rej_ok bm fin Q' x' Qs'
  | _, _ => false
  end.

Lemma rej_ok_eq : forall bm fin Q x Qs, rej_ok bm fin Q x Qs =
  eclosed bm Q &&
  match x, Qs with
  | [], [] => forallb (fun s => negb (inset fin s)) Q
  | k :: x', Q' :: Qs' =>
      forallb (fun s => forallb (fun e => match e with
                                          | (Some L, s') => negb (memi k L) || mem s' Q'
                                          | _ => true end) (get bm s)) Q &&
      rej_ok bm fin Q' x' Qs'
  | _, _ => false
  end.
Proof. intros. destruct x; destruct Qs; reflexivity. Qed.

Definition check_reject (A : nfa) (x : word) (Qs : list (list nat)) : bool :=
  match Qs with
  | Q0 :: Qs' => subset (ninit A) Q0 && rej_ok (group (nes A)) (mkset (nfin A)) Q0 x Qs'
  | [] => false
  end.

Theorem reject_ok : forall A x Qs, check_reject A x Qs = true -> ~ lang A x.
Proof.
  intros A x Qs H [q0 [qf [H0 [Hf Hr]]]]. unfold check_reject in H.
  destruct Qs as [|Q0 Qs]; [discriminate|]. apply andb_true_iff in H. destruct H as [Hi H].
  set (bm := group (nes A)) in *.
  assert (Key : forall q w q', run A q w q' -> forall Q Qs, In q Q ->
                rej_ok bm (mkset (nfin A)) Q w Qs = true -> ~ In q' (nfin A)).
  { intros q w q' Hrun. induction Hrun; intros Q Qs' Hq Hok; pose proof Hok as Hfull;
      rewrite rej_ok_eq in Hok; apply andb_true_iff in Hok; destruct Hok as [Hcl Hok].
    - destruct Qs'; [|discriminate]. rewrite forallb_forall in Hok. specialize (Hok _ Hq).
      apply negb_true_iff in Hok. intros Hfq. apply inset_spec in Hfq. congruence.
    - unfold eclosed in Hcl. rewrite forallb_forall in Hcl. specialize (Hcl _ Hq).
      rewrite forallb_forall in Hcl.
      assert (Hg : In (None, q') (get bm q)) by (apply (group_spec _ (nes A)); auto).
      specialize (Hcl _ Hg). simpl in Hcl. apply mem_spec in Hcl.
      apply (IHHrun Q Qs' Hcl Hfull).
    - destruct Qs' as [|Q' Qs']; [discriminate|]. apply andb_true_iff in Hok.
      destruct Hok as [Hst Hok]. rewrite forallb_forall in Hst. specialize (Hst _ Hq).
      rewrite forallb_forall in Hst.
      assert (Hg : In (Some X, q') (get bm q)) by (apply (group_spec _ (nes A)); auto).
      specialize (Hst _ Hg). simpl in Hst.
      rewrite H2 in Hst. simpl in Hst.
      apply mem_spec in Hst. apply (IHHrun Q' Qs' Hst Hok). }
  apply (Key _ _ _ Hr Q0 Qs (subset_spec _ _ Hi _ H0) H Hf).
Qed.

(* a run of a transducer, step by step: (edge index, class read, class written) *)
Fixpoint tr_ok (es : list (nat * (option iv * outspec * nat))) (fin : natset) (t : nat)
         (w u : word) (steps : list (nat * option nat * option nat)) : bool :=
  match steps with
  | [] => match w, u with [], [] => inset fin t | _, _ => false end
  | (idx, k, e) :: rest =>
      match nth_error es idx with
      | None => false
      | Some (src, (inp, o, dst)) =>
          (src =? t) &&
          match inp, k, w with
          | None, None, _ =>
              (match o, e with
               | ONone, None => true
               | OSet Y, Some y => memi y Y
               | OCopy, None => true
               | _, _ => false end) &&
              (match e, u with
               | None, _ => tr_ok es fin dst w u rest
               | Some y, y' :: u' => (y =? y') && tr_ok es fin dst w u' rest
               | Some _, [] => false end)
          | Some G, Some k', x :: w' =>
              (k' =? x) && memi k' G &&
              (match o, e with
               | ONone, None => true
               | OSet Y, Some y => memi y Y
               | OCopy, Some y => y =? k'
               | _, _ => false end) &&
              (match e, u with
               | None, _ => tr_ok es fin dst w' u rest
               | Some y, y' :: u' => (y =? y') && tr_ok es fin dst w' u' rest
               | Some _, [] => false end)
          | _, _, _ => false
          end
      end
  end.

Lemma tr_ok_sound : forall T steps t w u, tr_ok (tes T) (mkset (tfin T)) t w u steps = true ->
  exists tf, In tf (tfin T) /\ trun T t w u tf.
Proof.
  intros T. induction steps as [|[[idx k] e] rest IH]; simpl; intros t w u H.
  - destruct w; [|discriminate]. destruct u; [|discriminate]. apply inset_spec in H.
    exists t. split; auto. constructor.
  - destruct (nth_error (tes T) idx) as [[src [[inp o] dst]]|] eqn:En; [|discriminate].
    apply nth_error_In in En. apply andb_true_iff in H. destruct H as [Hs H].
    apply Nat.eqb_eq in Hs. subst src.
    destruct inp as [G|]; destruct k as [k'|]; try discriminate.
    + destruct w as [|x w']; [discriminate|].
      apply andb_true_iff in H. destruct H as [H Hr]. apply andb_true_iff in H.
      destruct H as [H He]. apply andb_true_iff in H. destruct H as [Hk Hg].
      apply Nat.eqb_eq in Hk. subst x.
      assert (Hem : emits (Some k') o e).
      { destruct o; destruct e; try discriminate; try constructor; auto.
        apply Nat.eqb_eq in He. subst. constructor. }
      destruct e as [y|].
      * destruct u as [|y' u']; [discriminate|]. apply andb_true_iff in Hr.
        destruct Hr as [Hy Hr]. apply Nat.eqb_eq in Hy. subst y'.
        destruct (IH _ _ _ Hr) as [tf [Htf Hrun]]. exists tf. split; auto.
        change (y :: u') with (cons_opt (Some y) u'). eapply t_sym; eauto.
      * destruct (IH _ _ _ Hr) as [tf [Htf Hrun]]. exists tf. split; auto.
        change u with (cons_opt None u). eapply t_sym; eauto.
    + apply andb_true_iff in H. destruct H as [He Hr].
      assert (Hem : emits None o e).
      { destruct o; destruct e; try discriminate; constructor; auto. }
      destruct e as [y|].
      * destruct u as [|y' u']; [discriminate|]. apply andb_true_iff in Hr.
        destruct Hr as [Hy Hr]. apply Nat.eqb_eq in Hy. subst y'.
        destruct (IH _ _ _ Hr) as [tf [Htf Hrun]]. exists tf. split; auto.
        change (y :: u') with (cons_opt (Some y) u'). eapply t_eps; eauto.
      * destruct (IH _ _ _ Hr) as [tf [Htf Hrun]]. exists tf. split; auto.
        change u with (cons_opt None u). eapply t_eps; eauto.
Qed.

Definition word_eqb (a b : word) : bool := if list_eq_dec Nat.eq_dec a b then true else false.

(* per stage: transducer, word written, initial state, run *)
Definition wstage := (sft * word * nat * list (nat * option nat * option nat))%type.

Fixpoint wchain_ok (w : word) (l : list wstage) (x : word) : bool :=
  match l with
  | [] => word_eqb w x
  | (T, u, t0, steps) :: r =>
      inset (mkset (tinit T)) t0 && tr_ok (tes T) (mkset (tfin T)) t0 w u steps && wchain_ok u r x
  end.

Definition wts (l : list wstage) : list sft := map (fun s => fst (fst (fst s))) l.

Lemma wchain_sound : forall l w x, wchain_ok w l x = true ->
  chain_img (wts l) (fun v => v = w) x.
Proof.
  induction l as [|[[[T u] t0] steps] r IH]; simpl; intros w x H.
  - unfold word_eqb in H. destruct (list_eq_dec Nat.eq_dec w x); [subst; auto | discriminate].
  - apply andb_true_iff in H. destruct H as [H Hr]. apply andb_true_iff in H.
    destruct H as [Hi Ht]. apply inset_spec in Hi.
    destruct (tr_ok_sound _ _ _ _ _ Ht) as [tf [Htf Hrun]].
    specialize (IH _ _ Hr). eapply chain_mono; [|exact IH].
    intros v Hv. hnf in Hv. subst v. exists w, t0, tf. repeat split; auto.
Qed.

(* EVADABLE: c is matched, x is an output of c through the chain, x is not matched *)
Definition check_evadable (A : nfa) (c x : word) (l : list wstage) (Qs : list (list nat)) : bool :=
  accepts A c && wchain_ok c l x && check_reject A x Qs.

Theorem evadable_ok : forall A c x l Qs, check_evadable A c x l Qs = true ->
  lang A c /\ chain_img (wts l) (lang A) x /\ ~ lang A x /\
  ~ (forall u, chain_img (wts l) (lang A) u -> lang A u).
Proof.
  intros A c x l Qs H. unfold check_evadable in H. apply andb_true_iff in H.
  destruct H as [H Hr]. apply andb_true_iff in H. destruct H as [Ha Hw].
  apply accepts_ok in Ha. apply reject_ok in Hr. apply wchain_sound in Hw.
  assert (Hx : chain_img (wts l) (lang A) x).
  { eapply chain_mono; [|exact Hw]. intros v Hv. hnf in Hv. subst. auto. }
  split; [auto|]. split; [auto|]. split; [auto|]. intros Hall. apply Hr. apply Hall. auto.
Qed.

(* ===================================================================== the repair lattice *)

(* For an arbitrary attacker relation tau on words (no automata involved). *)
Section Lattice.
Variable tau : word -> word -> Prop.

Definition rimg (L : word -> Prop) (u : word) : Prop := exists w, L w /\ tau w u.
Definition closed (M : word -> Prop) : Prop := forall u, rimg M u -> M u.
Definition rho (L : word -> Prop) (u : word) : Prop := L u \/ rimg L u.

(* the least repair: rho L has P1 and P3, and is included in every language that has both *)
Theorem least_repair : forall L,
  (forall w, L w -> rho L w) /\ (forall u, rimg L u -> rho L u) /\
  (forall H, (forall w, L w -> H w) -> (forall u, rimg L u -> H u) -> forall u, rho L u -> H u).
Proof.
  intros L. unfold rho. repeat split; auto. intros H H1 H3 u [Hu|Hu]; auto.
Qed.

(* idempotence of the repair operator holds exactly when the least repair is itself robust *)
Theorem rho_idempotent_iff : forall L,
  (forall u, rho (rho L) u <-> rho L u) <-> closed (rho L).
Proof.
  intros L. split.
  - intros H u Hu. apply H. right. auto.
  - intros H u. split.
    + intros [Hu|Hu]; auto.
    + intros Hu. left. auto.
Qed.

(* attackers that may apply tau any number of times *)
Inductive tstar : word -> word -> Prop :=
| ts_refl : forall w, tstar w w
| ts_step : forall w v u, tau w v -> tstar v u -> tstar w u.

Definition cl (L : word -> Prop) (u : word) : Prop := exists w, L w /\ tstar w u.

Theorem cl_least_closed : forall L,
  (forall w, L w -> cl L w) /\ closed (cl L) /\
  (forall M, (forall w, L w -> M w) -> closed M -> forall u, cl L u -> M u).
Proof.
  intros L. split; [|split].
  - intros w Hw. exists w. split; auto. constructor.
  - intros u [v [[w [Hw Hs]] Hv]]. exists w. split; auto.
    clear Hw. induction Hs.
    + econstructor; eauto. constructor.
    + econstructor; eauto.
  - intros M HL HM u [w [Hw Hs]]. apply HL in Hw. clear HL. induction Hs; auto.
    apply IHHs. apply HM. exists w. auto.
Qed.

(* a decidable certificate for the iterated attacker: when the one-shot least repair is
   closed, it coincides with the least closed superset *)
Theorem one_shot_suffices : forall L, closed (rho L) -> forall u, cl L u <-> rho L u.
Proof.
  intros L H u. split.
  - intros Hu. destruct (cl_least_closed L) as [_ [_ Hmin]].
    apply (Hmin (rho L)); auto. intros w Hw. left. auto.
  - intros [Hu|[w [Hw Ht]]].
    + exists u. split; auto. constructor.
    + exists w. split; auto. econstructor; eauto. constructor.
Qed.

(* the converse: if the one-shot least repair coincides with the least closed superset, it is
   closed; so the decidable criterion is exact *)
Theorem one_shot_iff : forall L, (forall u, cl L u <-> rho L u) <-> closed (rho L).
Proof.
  intros L. split.
  - intros H u Hu. apply H. destruct (cl_least_closed L) as [_ [Hc _]]. apply Hc.
    destruct Hu as [w [Hw Ht]]. exists w. split; auto. apply H; auto.
  - apply one_shot_suffices.
Qed.

(* robustness against the iterated attacker is closure *)
Theorem iterated_robust_iff : forall L, (forall u, cl L u -> L u) <-> closed L.
Proof.
  intros L. split.
  - intros H u [w [Hw Ht]]. apply H. exists w. split; auto. econstructor; eauto. constructor.
  - intros H. destruct (cl_least_closed L) as [_ [_ Hmin]]. apply Hmin; auto.
Qed.

End Lattice.
