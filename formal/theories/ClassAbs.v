(* ClassAbs.v -- Proposition A, mechanised (RULEPROOF INFINITY research extension).

   The certificate checker (Pcc.v) proves statements about class-level automata and
   transducers.  This file proves that, under the producer's partition conditions, those
   statements hold for the characters the classes stand for.

   Character level.  Characters form an arbitrary type C; [cls : C -> nat] gives each its class.
   A character transducer has the shape of Pcc.sft (each transition reads at most one character
   and writes at most one), with outputs: nothing, a character set, a copy of the character
   read, or a one-character case flip [f].  Strings and multi-character flips are chains of
   singleton-set outputs (pcert.csft_of builds them that way); the condition on set outputs
   below then says exactly that every character they write is a whole class -- the condition
   whose absence was internal-review finding R1-1 (ß -> "SS" with the class {I, S}).

   Each character transition carries the class-level guard and output the producer writes into
   the certificate; [alpha] keeps only those, giving a Pcc.sft.

   Conditions (wf_tr), per transition:
   - a guard g on characters is exactly the class set G: g c = memi (cls c) G;
   - every class in a guard is a real class (< ncls), and every real class has a character;
   - a set output S is exactly the class set Y: S d = memi (cls d) Y;
   - a flip f under guard G with class output Y: f maps every guarded character into Y, and
     for every class k in G and every character d of a class in Y, some character of class k
     flips to d (class-uniform and onto);
   - a flip f with a class *copy* output (pcert writes one when the flip maps each class onto
     itself): f keeps every guarded character in its class and is onto within it.

   Main result (reflects_img): if a character language L is the class preimage of a class
   language M (L w <-> M (map cls w)), then the character image of L is the class preimage of
   the class image of M.  By induction this holds for chains (reflects_chain), and the
   checker's robust, repair and least verdicts transfer to characters (robust_chars,
   repair_chars, least_chars).

   No axioms. *)

From Coq Require Import List Bool Arith Lia.
From RuleProof Require Import Pcc.
Import ListNotations.

Section ClassAbs.

Variable C : Type.
Variable cls : C -> nat.
Variable ncls : nat.
Hypothesis cls_lt : forall c, cls c < ncls.
Hypothesis cls_onto : forall k, k < ncls -> exists c, cls c = k.

Inductive coutspec :=
| CNone
| CSet (Sx : C -> bool)
| CCopy
| CFlip (f : C -> C).

Record ctr := mkctr {
  c_src : nat;
  c_guard : option (C -> bool);
  k_guard : option iv;
  c_out : coutspec;
  k_out : outspec;
  c_dst : nat
}.

Record csft := mkcsft { cinit : list nat; cfin : list nat; ctes : list ctr }.

Inductive cemits : option C -> coutspec -> option C -> Prop :=
| ce_none : forall i, cemits i CNone None
| ce_set : forall i Sx d, Sx d = true -> cemits i (CSet Sx) (Some d)
| ce_copy : forall c, cemits (Some c) CCopy (Some c)
| ce_copy0 : cemits None CCopy None
| ce_flip : forall c f, cemits (Some c) (CFlip f) (Some (f c)).

Definition copt (e : option C) (u : list C) : list C :=
  match e with None => u | Some x => x :: u end.

Inductive ctrun (T : csft) : nat -> list C -> list C -> nat -> Prop :=
| ct_nil : forall t, ctrun T t [] [] t
| ct_eps : forall tr e w u t'', In tr (ctes T) -> c_guard tr = None ->
    cemits None (c_out tr) e -> ctrun T (c_dst tr) w u t'' ->
    ctrun T (c_src tr) w (copt e u) t''
| ct_sym : forall tr g c e w u t'', In tr (ctes T) -> c_guard tr = Some g -> g c = true ->
    cemits (Some c) (c_out tr) e -> ctrun T (c_dst tr) w u t'' ->
    ctrun T (c_src tr) (c :: w) (copt e u) t''.

Definition cimg (T : csft) (L : list C -> Prop) (u : list C) : Prop :=
  exists w t0 tf, L w /\ In t0 (cinit T) /\ In tf (cfin T) /\ ctrun T t0 w u tf.

Fixpoint cchain (Ts : list csft) (L : list C -> Prop) : list C -> Prop :=
  match Ts with [] => L | T :: Ts' => cchain Ts' (cimg T L) end.

(* the class-level transducer the certificate contains *)
Definition alpha (T : csft) : sft :=
  mksft (cinit T) (cfin T) (map (fun tr => (c_src tr, (k_guard tr, k_out tr, c_dst tr))) (ctes T)).

Definition wf_tr (tr : ctr) : Prop :=
  match c_guard tr, k_guard tr with
  | None, None => True
  | Some g, Some G => (forall c, g c = memi (cls c) G) /\
                      (forall k, memi k G = true -> k < ncls)
  | _, _ => False
  end /\
  match c_out tr, k_out tr with
  | CNone, ONone => True
  | CSet Sx, OSet Y => forall d, Sx d = memi (cls d) Y
  | CCopy, OCopy => True
  | CFlip f, OSet Y =>
      match c_guard tr, k_guard tr with
      | Some g, Some G =>
          (forall c, g c = true -> memi (cls (f c)) Y = true) /\
          (forall k d, memi k G = true -> memi (cls d) Y = true ->
             exists c, cls c = k /\ f c = d)
      | _, _ => False
      end
  | CFlip f, OCopy =>
      (* the producer writes a class copy when the flip maps each class onto itself *)
      match c_guard tr with
      | Some g =>
          (forall c, g c = true -> cls (f c) = cls c) /\
          (forall c d, g c = true -> cls d = cls c -> exists c', cls c' = cls c /\ f c' = d)
      | None => False
      end
  | _, _ => False
  end.

Definition wf (T : csft) : Prop := forall tr, In tr (ctes T) -> wf_tr tr.

Definition reflects (L : list C -> Prop) (M : word -> Prop) : Prop :=
  forall w, L w <-> M (map cls w).

Lemma map_cls_copt : forall e u,
  map cls (copt e u) = cons_opt (option_map cls e) (map cls u).
Proof. destruct e; reflexivity. Qed.

Lemma alpha_in : forall T tr, In tr (ctes T) ->
  In (c_src tr, (k_guard tr, k_out tr, c_dst tr)) (tes (alpha T)).
Proof. intros T tr H. unfold alpha; simpl. apply in_map_iff. exists tr. auto. Qed.

Lemma emits_eps_sound : forall tr e, wf_tr tr -> c_guard tr = None ->
  cemits None (c_out tr) e -> k_guard tr = None /\ emits None (k_out tr) (option_map cls e).
Proof.
  intros [s cg kg co ko d] e [W1 W2] Hg He; simpl in *; subst.
  destruct kg; [contradiction|]. split; auto.
  destruct co as [|Sx| |f]; destruct ko as [|Y|]; try contradiction; inversion He; subst;
    simpl; try constructor.
  rewrite <- W2. auto.
Qed.

Lemma emits_sym_sound : forall tr g c e, wf_tr tr -> c_guard tr = Some g -> g c = true ->
  cemits (Some c) (c_out tr) e ->
  exists G, k_guard tr = Some G /\ memi (cls c) G = true /\
            emits (Some (cls c)) (k_out tr) (option_map cls e).
Proof.
  intros [s cg kg co ko d] g c e [W1 W2] Hg Hc He; simpl in *; subst.
  destruct kg as [G|]; [|contradiction]. destruct W1 as [Wg Wb].
  exists G. split; auto. split; [rewrite <- Wg; auto|].
  destruct co as [|Sx| |f]; destruct ko as [|Y|]; try contradiction; inversion He; subst;
    simpl; try constructor.
  - rewrite <- W2. auto.
  - destruct W2 as [Wf _]. apply Wf. auto.
  - destruct W2 as [Wf _]. rewrite (Wf c Hc). constructor.
Qed.

(* soundness: a character run abstracts to a class run *)
Lemma ctrun_sound : forall T, wf T -> forall t w u t', ctrun T t w u t' ->
  trun (alpha T) t (map cls w) (map cls u) t'.
Proof.
  intros T HT t w u t' H. induction H as [t|tr e w u t'' Hin Hg He Hr IH|
                                          tr g c e w u t'' Hin Hg Hgc He Hr IH].
  - constructor.
  - destruct (emits_eps_sound tr e (HT _ Hin) Hg He) as [Hk Hem].
    rewrite map_cls_copt. eapply t_eps; [|exact Hem|exact IH].
    pose proof (alpha_in _ _ Hin) as A. rewrite Hk in A. exact A.
  - destruct (emits_sym_sound tr g c e (HT _ Hin) Hg Hgc He) as [G [Hk [HG Hem]]].
    rewrite map_cls_copt. simpl. eapply t_sym; [|exact HG|exact Hem|exact IH].
    pose proof (alpha_in _ _ Hin) as A. rewrite Hk in A. exact A.
Qed.

Lemma alpha_inv : forall T t og o t', In (t, (og, o, t')) (tes (alpha T)) ->
  exists tr, In tr (ctes T) /\ c_src tr = t /\ k_guard tr = og /\ k_out tr = o /\ c_dst tr = t'.
Proof.
  intros T t og o t' H. unfold alpha in H; simpl in H. apply in_map_iff in H.
  destruct H as [tr [Eq Hin]]. inversion Eq; subst. exists tr. auto 6.
Qed.

Lemma wf_guard : forall tr G, wf_tr tr -> k_guard tr = Some G ->
  exists g, c_guard tr = Some g /\ (forall c, g c = memi (cls c) G) /\
            (forall k, memi k G = true -> k < ncls).
Proof.
  intros [s cg kg co ko d] G [W1 _] Hk; simpl in *; subst.
  destruct cg as [g|]; [|contradiction]. destruct W1. exists g. auto.
Qed.

(* every class read by a class run of [alpha T] is a real class *)
Lemma trun_bounded : forall T, wf T -> forall t wk uk t', trun (alpha T) t wk uk t' ->
  Forall (fun k => k < ncls) wk.
Proof.
  intros T HT t wk uk t' H.
  induction H as [t|t o t' e w u t'' Hin He Hr IH|t G o t' k e w u t'' Hin Hk He Hr IH]; auto.
  constructor; auto. destruct (alpha_inv _ _ _ _ _ Hin) as [tr [Htr [_ [Hg _]]]].
  destruct (wf_guard tr G (HT _ Htr) Hg) as [g [_ [_ Wb]]]. auto.
Qed.

Lemma out_eps_complete : forall tr e u0 uk', wf_tr tr -> k_guard tr = None ->
  emits None (k_out tr) e -> map cls u0 = cons_opt e uk' ->
  exists ec u', c_guard tr = None /\ u0 = copt ec u' /\ map cls u' = uk' /\
                cemits None (c_out tr) ec.
Proof.
  intros [s cg kg co ko d] e u0 uk' [W1 W2] Hk He Hu; simpl in *; subst.
  destruct cg; [contradiction|].
  inversion He as [i Ho Hi| i Y y Hy Ho Hi| |Ho Hi]; subst.
  - destruct co; try contradiction. exists None, u0. repeat split; auto. constructor.
  - destruct u0 as [|d0 u1]; [discriminate|]. simpl in Hu. inversion Hu; subst.
    destruct co as [|Sx| |f]; try contradiction.
    exists (Some d0), u1. repeat split; auto. constructor. rewrite W2. auto.
  - destruct co; try contradiction. exists None, u0. repeat split; auto. constructor.
Qed.

Lemma out_sym_complete : forall tr G k e c0 u0 uk', wf_tr tr -> k_guard tr = Some G ->
  memi k G = true -> emits (Some k) (k_out tr) e -> cls c0 = k ->
  map cls u0 = cons_opt e uk' ->
  exists g c ec u', c_guard tr = Some g /\ g c = true /\ cls c = k /\ u0 = copt ec u' /\
                    map cls u' = uk' /\ cemits (Some c) (c_out tr) ec.
Proof.
  intros [s cg kg co ko d] G k e c0 u0 uk' [W1 W2] Hk HG He Hc Hu; simpl in *; subst.
  destruct cg as [g|]; [|contradiction]. destruct W1 as [Wg Wb].
  inversion He as [i Ho Hi| i Y y Hy Ho Hi|k' Ho Hi Hk'|]; subst.
  - destruct co; try contradiction. exists g, c0, None, u0.
    repeat split; auto; [rewrite Wg; auto|constructor].
  - destruct u0 as [|d0 u1]; [discriminate|]. simpl in Hu. inversion Hu; subst.
    destruct co as [|Sx| |f]; try contradiction.
    + exists g, c0, (Some d0), u1. repeat split; auto; [rewrite Wg; auto|].
      constructor. rewrite W2. auto.
    + destruct W2 as [_ Wonto]. destruct (Wonto (cls c0) d0 HG Hy) as [c [Hc Hf]].
      exists g, c, (Some d0), u1. repeat split; auto; [rewrite Wg, Hc; auto|].
      rewrite <- Hf. constructor.
  - destruct u0 as [|d0 u1]; [discriminate|]. simpl in Hu. inversion Hu; subst.
    destruct co as [|Sx| |f]; try contradiction.
    + exists g, d0, (Some d0), u1. repeat split; auto; [rewrite Wg; congruence|constructor].
    + (* a class copy written by a class-preserving flip: read a preimage of d0 *)
      assert (Hg0 : g c0 = true) by (rewrite Wg; auto).
      destruct W2 as [_ Wonto]. destruct (Wonto c0 d0 Hg0 H0) as [c [Hc Hf]].
      exists g, c, (Some d0), u1.
      split; [reflexivity|]. split; [rewrite Wg, Hc; rewrite <- Wg; exact Hg0|].
      split; [congruence|]. split; [reflexivity|]. split; [reflexivity|].
      rewrite <- Hf. constructor.
Qed.

(* completeness: every concretisation of a class run's input and output is a character run *)
Lemma ctrun_complete : forall T, wf T -> forall t wk uk t', trun (alpha T) t wk uk t' ->
  forall w0 u, map cls w0 = wk -> map cls u = uk ->
  exists w, map cls w = wk /\ ctrun T t w u t'.
Proof.
  intros T HT t wk uk t' H.
  induction H as [t|t o t' e w u t'' Hin He Hr IH|t G o t' k e w u t'' Hin Hk He Hr IH];
    intros w0 u0 Hw0 Hu0.
  - destruct w0; [|discriminate]. destruct u0; [|discriminate]. exists []. split; auto.
    constructor.
  - destruct (alpha_inv _ _ _ _ _ Hin) as [tr [Htr [Hs [Hg [Ho Hd]]]]]. subst t o t'.
    destruct (out_eps_complete tr e u0 u (HT _ Htr) Hg He Hu0)
      as [ec [u' [Hcg [Hu [Hu' Hce]]]]]. subst u0.
    destruct (IH w0 u' Hw0 Hu') as [w1 [Hw1 Hr1]]. exists w1. split; auto.
    eapply ct_eps; eauto.
  - destruct (alpha_inv _ _ _ _ _ Hin) as [tr [Htr [Hs [Hg [Ho Hd]]]]]. subst t o t'.
    destruct w0 as [|c0 w0']; [discriminate|]. simpl in Hw0. injection Hw0 as Hc0 Hw0'.
    subst k w.
    destruct (out_sym_complete tr G (cls c0) e c0 u0 u (HT _ Htr) Hg Hk He eq_refl Hu0)
      as [g [c [ec [u' [Hcg [Hgc [Hc [Hu [Hu' Hce]]]]]]]]]. subst u0.
    destruct (IH w0' u' eq_refl Hu') as [w1 [Hw1 Hr1]]. exists (c :: w1).
    split; [simpl; congruence|]. eapply ct_sym; eauto.
Qed.

Lemma realise : forall wk, Forall (fun k => k < ncls) wk -> exists w, map cls w = wk.
Proof.
  induction wk as [|k wk IH]; intros H; [exists []; auto|].
  inversion H; subst. destruct (cls_onto k H2) as [c Hc]. destruct (IH H3) as [w Hw].
  exists (c :: w). simpl. congruence.
Qed.

Theorem reflects_img : forall T L M, wf T -> reflects L M ->
  reflects (cimg T L) (img (alpha T) M).
Proof.
  intros T L M HT HL u. split.
  - intros [w [t0 [tf [Hw [H0 [Hf Hr]]]]]]. exists (map cls w), t0, tf.
    split; [apply HL; auto|]. split; auto. split; auto. apply ctrun_sound; auto.
  - intros [wk [t0 [tf [Hm [H0 [Hf Hr]]]]]].
    destruct (realise wk (trun_bounded _ HT _ _ _ _ Hr)) as [w0 Hw0].
    destruct (ctrun_complete _ HT _ _ _ _ Hr w0 u Hw0 eq_refl) as [w [Hw Hrun]].
    exists w, t0, tf. split; [apply HL; rewrite Hw; auto|]. auto.
Qed.

Theorem reflects_chain : forall Ts L M, Forall wf Ts -> reflects L M ->
  reflects (cchain Ts L) (chain_img (map alpha Ts) M).
Proof.
  induction Ts as [|T Ts IH]; simpl; intros L M HT HL; auto.
  inversion HT; subst. apply IH; auto. apply reflects_img; auto.
Qed.

(* the character language of a class NFA *)
Definition clang (A : nfa) (w : list C) : Prop := lang A (map cls w).

Lemma reflects_clang : forall A, reflects (clang A) (lang A).
Proof. intros A w. unfold clang. tauto. Qed.

(* --- the checker's verdicts, read at character level --------------------------------- *)

Theorem robust_chars : forall A sts inv Ts,
  map st_t sts = map alpha Ts -> Forall wf Ts -> check_robust A sts inv = true ->
  forall u, cchain Ts (clang A) u -> clang A u.
Proof.
  intros A sts inv Ts Heq HT Hc u Hu.
  apply (reflects_chain Ts _ _ HT (reflects_clang A)) in Hu. rewrite <- Heq in Hu.
  exact (robust_ok _ _ _ Hc _ Hu).
Qed.

Theorem repair_chars : forall A H sts inv1 inv3 Ts,
  map st_t sts = map alpha Ts -> Forall wf Ts -> check_repair A H sts inv1 inv3 = true ->
  (forall w, clang A w -> clang H w) /\ (forall u, cchain Ts (clang A) u -> clang H u).
Proof.
  intros A H sts inv1 inv3 Ts Heq HT Hc. destruct (repair_ok _ _ _ _ _ Hc) as [P1 P3].
  split.
  - intros w Hw. apply P1. auto.
  - intros u Hu. apply (reflects_chain Ts _ _ HT (reflects_clang A)) in Hu.
    rewrite <- Heq in Hu. apply P3. auto.
Qed.

Theorem least_chars : forall A H sts inv1 inv3 inv5 Ts,
  map st_t sts = map alpha Ts -> Forall wf Ts ->
  check_least A H sts inv1 inv3 inv5 = true ->
  (forall u, clang H u <-> clang A u \/ cchain Ts (clang A) u) /\
  (forall H' : list C -> Prop,
     (forall w, clang A w -> H' w) -> (forall u, cchain Ts (clang A) u -> H' u) ->
     forall u, clang H u -> H' u).
Proof.
  intros A H sts inv1 inv3 inv5 Ts Heq HT Hc.
  destruct (least_ok _ _ _ _ _ _ Hc) as [Eq _].
  pose proof (reflects_chain Ts _ _ HT (reflects_clang A)) as R. rewrite <- Heq in R.
  assert (E : forall u, clang H u <-> clang A u \/ cchain Ts (clang A) u).
  { intros u. unfold clang at 1 2. rewrite Eq. rewrite (R u). tauto. }
  split; auto. intros H' H1 H3 u Hu. apply E in Hu. destruct Hu; auto.
Qed.

End ClassAbs.

(* The conditions are satisfiable by a transducer with a genuine flip (non-vacuity): characters
   are booleans, class 0 = false, class 1 = true, and the flip negb maps class 0 onto class 1. *)
Example wf_nonvacuous :
  let cls := fun b : bool => if b then 1 else 0 in
  wf bool cls 2 (mkcsft bool [0] [1]
    [mkctr bool 0 (Some (fun c => negb c)) (Some [(0, 0)]) (CFlip bool negb) (OSet [(1, 1)]) 1]).
Proof.
  intros cls tr Hin. destruct Hin as [Hin|[]]. subst tr. unfold wf_tr; simpl. split.
  - split.
    + intros [|]; reflexivity.
    + intros k Hk. unfold memi in Hk. simpl in Hk.
      destruct k as [|k]; [lia|]. simpl in Hk. discriminate.
  - split.
    + intros [|] H; [discriminate|reflexivity].
    + intros k d Hk Hd. destruct k as [|k]; [|unfold memi in Hk; simpl in Hk; discriminate].
      destruct d; [exists false; auto|unfold memi in Hd; simpl in Hd; discriminate].
Qed.

Print Assumptions reflects_img.
Print Assumptions reflects_chain.
Print Assumptions robust_chars.
Print Assumptions repair_chars.
Print Assumptions least_chars.
