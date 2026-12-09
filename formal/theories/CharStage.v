(* CharStage.v -- character-level stages in the certificate, with a verified check of the
   conditions of Proposition A (RULEPROOF INFINITY research extension).

   ClassAbs.v proves that the checker's class-level verdicts hold for characters when every
   character transducer of the chain satisfies [wf] (the conditions of Proposition A) and the
   class transducers the checker reads are [alpha] of them.  Until now both premises were
   established outside Coq, by the certificate producer and by two Python re-checks.  This file
   moves them into the checker.

   Characters are natural numbers (code points; anything above 0x10FFFF is simply a character
   no guard contains).  A certificate now carries
   - [segs]: a list of (start, class) pairs.  The class of c is the class of the last pair, in
     list order, whose start is <= c ([seg_cls]).  No order or disjointness is assumed: the
     theorems hold for whatever function [seg_cls segs] is;
   - [tbl]: a finite one-character case-flip table; [flip tbl c] is the value of the first
     entry for c, and c itself when there is none;
   - [gt]: guard table, pairs (character intervals, class intervals);
   - [ot]: output table ([odat]);
   - [kt]: kinds, pairs (optional guard index, output index);
   - character stages ([cstage]): transitions (source, kind index, target), plus the stage
     certificate data of Pcc.stage.
   The class transducer of a stage is computed by the checker as [alpha] of the character
   transducer ([stage_of]), so the second premise holds by construction, and [check_cctx]
   decides [wf] for every kind.

   Deciding wf.  The conditions quantify over all characters.  Let B be the segment starts.
   Two characters are equivalent when every element of B is <= both or <= neither.  Class
   membership, interval membership for intervals whose bounds lo and hi+1 are in B, flip-table
   lookups for tables whose keys and values (and their successors) are in B, and the preimage
   classes of a character all agree on equivalent characters, and every character is
   equivalent to an element of B (the largest start not above it; 0 must be a start).  So each
   condition holds for all characters iff it holds on B, which is a finite check.

   Main results: [robust_c_ok], [repair_c_ok], [least_c_ok]: the character-level statements of
   ClassAbs, with all premises discharged by the boolean checks.  No axioms. *)

From Coq Require Import List Bool Arith Lia.
From RuleProof Require Import Pcc ClassAbs.
Import ListNotations.

(* ------------------------------------------------------------------ classes from segments *)
Fixpoint scls (d : nat) (s : list (nat * nat)) (c : nat) : nat :=
  match s with [] => d | (b, k) :: r => scls (if b <=? c then k else d) r c end.

Definition seg_cls (segs : list (nat * nat)) (c : nat) : nat := scls 0 segs c.

Definition equiv (B : list nat) (c c' : nat) : Prop :=
  forall b, In b B -> (b <= c <-> b <= c').

Lemma equiv_sym : forall B c c', equiv B c c' -> equiv B c' c.
Proof. intros B c c' H b Hb. specialize (H b Hb). tauto. Qed.

Lemma leb_equiv : forall b c c', (b <= c <-> b <= c') -> (b <=? c) = (b <=? c').
Proof.
  intros b c c' [H1 H2].
  destruct (Nat.leb_spec b c) as [E1|E1]; destruct (Nat.leb_spec b c') as [E2|E2]; auto.
  - exfalso. apply H1 in E1. lia.
  - exfalso. apply H2 in E2. lia.
Qed.

Lemma scls_equiv : forall s d c c', equiv (map fst s) c c' -> scls d s c = scls d s c'.
Proof.
  induction s as [|[b k] r IH]; intros d c c' H; simpl; auto.
  rewrite (leb_equiv b c c' (H b (or_introl eq_refl))).
  apply IH. intros b' Hb'. apply H. right. auto.
Qed.

Lemma scls_bound : forall s d c n, d < n -> (forall p, In p s -> snd p < n) -> scls d s c < n.
Proof.
  induction s as [|[b k] r IH]; intros d c n Hd Hs; simpl; auto.
  apply IH; [|intros p Hp; apply Hs; right; auto].
  destruct (b <=? c); auto. apply (Hs (b, k)). left. auto.
Qed.

(* ------------------------------------------------------------------ bounds in B *)
Definition inB (B : list nat) (x : nat) : bool := existsb (Nat.eqb x) B.

Lemma inB_spec : forall B x, inB B x = true <-> In x B.
Proof.
  intros B x. unfold inB. rewrite existsb_exists. split.
  - intros [y [Hy E]]. apply Nat.eqb_eq in E. subst. auto.
  - intros H. exists x. split; auto. apply Nat.eqb_refl.
Qed.

Definition bnd (B : list nat) (I : iv) : bool :=
  forallb (fun p => inB B (fst p) && inB B (S (snd p))) I.

Lemma memi_equiv : forall B I c c', bnd B I = true -> equiv B c c' -> memi c I = memi c' I.
Proof.
  intros B I c c' Hb He. unfold memi. induction I as [|[lo hi] I IH]; simpl; auto.
  simpl in Hb. apply andb_true_iff in Hb as [H1 Hr]. apply andb_true_iff in H1 as [Hlo Hhi].
  apply inB_spec in Hlo. apply inB_spec in Hhi. rewrite (IH Hr).
  rewrite (leb_equiv lo c c' (He lo Hlo)).
  destruct (He (S hi) Hhi) as [E1 E2].
  replace (c <=? hi) with (c' <=? hi); auto.
  destruct (Nat.leb_spec c hi) as [F1|F1]; destruct (Nat.leb_spec c' hi) as [F2|F2]; auto.
  - exfalso. assert (S hi <= c') by lia. apply E2 in H. lia.
  - exfalso. assert (S hi <= c) by lia. apply E1 in H. lia.
Qed.

Lemma eq_equiv : forall B x c c', In x B -> In (S x) B -> equiv B c c' ->
  (x =? c) = (x =? c').
Proof.
  intros B x c c' H1 H2 He.
  destruct (He x H1) as [A1 A2]. destruct (He (S x) H2) as [S1 S2].
  destruct (Nat.eqb_spec x c) as [E1|E1]; destruct (Nat.eqb_spec x c') as [E2|E2]; auto.
  - exfalso. subst x. assert (c <= c') by (apply A1; lia).
    assert (~ S c <= c') by (intro Hx; apply S2 in Hx; lia). lia.
  - exfalso. subst x. assert (c' <= c) by (apply A2; lia).
    assert (~ S c' <= c) by (intro Hx; apply S1 in Hx; lia). lia.
Qed.

(* ------------------------------------------------------------------ representatives *)
Definition rep (B : list nat) (c : nat) : nat :=
  fold_left (fun m b => if b <=? c then Nat.max m b else m) B 0.

Lemma rep_le : forall c l m, m <= c ->
  fold_left (fun m b => if b <=? c then Nat.max m b else m) l m <= c.
Proof.
  intros c. induction l as [|b l IH]; intros m Hm; simpl; auto.
  apply IH. destruct (Nat.leb_spec b c); lia.
Qed.

Lemma rep_ge : forall c l m,
  m <= fold_left (fun m b => if b <=? c then Nat.max m b else m) l m /\
  (forall b, In b l -> b <= c -> b <= fold_left (fun m b => if b <=? c then Nat.max m b else m) l m).
Proof.
  intros c. induction l as [|b l IH]; intros m; simpl; [split; [lia|tauto]|].
  set (m' := if b <=? c then Nat.max m b else m).
  assert (Hm : m <= m' /\ (b <= c -> b <= m')) by (unfold m'; destruct (Nat.leb_spec b c); lia).
  destruct (IH m') as [I1 I2]. split.
  - lia.
  - intros b' [E|Hb'] Hc; [subst b'|auto]. destruct Hm as [_ Hm]. specialize (Hm Hc). lia.
Qed.

Lemma rep_in : forall c l m,
  fold_left (fun m b => if b <=? c then Nat.max m b else m) l m = m \/
  In (fold_left (fun m b => if b <=? c then Nat.max m b else m) l m) l.
Proof.
  intros c. induction l as [|b l IH]; intros m; simpl; auto.
  destruct (IH (if b <=? c then Nat.max m b else m)) as [E|E].
  - rewrite E. destruct (b <=? c); auto.
    destruct (Nat.max_spec m b) as [[_ M]|[_ M]]; rewrite M; auto.
  - auto.
Qed.

Lemma rep_spec : forall B c, In 0 B -> In (rep B c) B /\ equiv B c (rep B c).
Proof.
  intros B c H0. split.
  - unfold rep. destruct (rep_in c B 0) as [E|E]; [rewrite E|]; auto.
  - intros b Hb. pose proof (rep_le c B 0 (Nat.le_0_l c)). destruct (rep_ge c B 0) as [_ G].
    unfold rep in *. split; [apply G; auto|lia].
Qed.

Lemma forall_B : forall B (P : nat -> Prop), In 0 B ->
  (forall c c', equiv B c c' -> P c' -> P c) -> (forall b, In b B -> P b) -> forall c, P c.
Proof.
  intros B P H0 Hinv HB c. destruct (rep_spec B c H0) as [Hin He]. eapply Hinv; eauto.
Qed.

(* ------------------------------------------------------------------ the flip table *)
Definition look (tbl : list (nat * nat)) (c : nat) := find (fun p => fst p =? c) tbl.

Definition flip (tbl : list (nat * nat)) (c : nat) : nat :=
  match look tbl c with Some p => snd p | None => c end.

Definition tbl_ok (B : list nat) (tbl : list (nat * nat)) : bool :=
  forallb (fun p => inB B (fst p) && inB B (S (fst p)) && inB B (snd p) && inB B (S (snd p))) tbl.

Lemma tbl_ok_in : forall B tbl p, tbl_ok B tbl = true -> In p tbl ->
  In (fst p) B /\ In (S (fst p)) B /\ In (snd p) B /\ In (S (snd p)) B.
Proof.
  intros B tbl p H Hp. unfold tbl_ok in H. rewrite forallb_forall in H.
  specialize (H p Hp). repeat rewrite andb_true_iff in H. repeat rewrite inB_spec in H. tauto.
Qed.

Lemma look_equiv : forall B tbl c c', tbl_ok B tbl = true -> equiv B c c' ->
  look tbl c = look tbl c'.
Proof.
  intros B tbl c c' Ht He. unfold look. induction tbl as [|p r IH]; simpl; auto.
  destruct (tbl_ok_in B (p :: r) p Ht (or_introl eq_refl)) as [H1 [H2 _]].
  rewrite (eq_equiv B (fst p) c c' H1 H2 He). destruct (fst p =? c'); auto.
  apply IH. unfold tbl_ok in *. simpl in Ht. apply andb_true_iff in Ht. tauto.
Qed.

Lemma look_some : forall tbl c p, look tbl c = Some p -> In p tbl /\ fst p = c.
Proof.
  intros tbl c p H. apply find_some in H. destruct H as [H E]. apply Nat.eqb_eq in E. auto.
Qed.

(* flip c is in B (with its successor) whenever c is *)
Lemma flip_inB : forall B tbl x, tbl_ok B tbl = true -> In x B -> In (S x) B ->
  In (flip tbl x) B /\ In (S (flip tbl x)) B.
Proof.
  intros B tbl x Ht H1 H2. unfold flip. destruct (look tbl x) as [p|] eqn:E; auto.
  destruct (look_some _ _ _ E) as [Hp _]. destruct (tbl_ok_in B tbl p Ht Hp) as [_ [_ [A C]]].
  auto.
Qed.

(* ------------------------------------------------------------------ the concrete context *)
Section Ctx.

Variable segs : list (nat * nat).
Variable ncls : nat.
Variable tbl : list (nat * nat).

Definition B : list nat := map fst segs.
Definition cls (c : nat) : nat := seg_cls segs c.

Lemma cls_equiv : forall c c', equiv B c c' -> cls c = cls c'.
Proof. intros c c' H. unfold cls, seg_cls. apply scls_equiv. auto. Qed.

Lemma clsflip_equiv : forall c c', tbl_ok B tbl = true -> equiv B c c' ->
  cls (flip tbl c) = cls (flip tbl c').
Proof.
  intros c c' Ht He. unfold flip. rewrite (look_equiv B tbl c c' Ht He).
  destruct (look tbl c'); auto. apply cls_equiv; auto.
Qed.

(* (flip key, class of key) for every table entry, computed once *)
Definition keyinfo : list (nat * nat) := map (fun p => (flip tbl (fst p), cls (fst p))) tbl.

(* the classes of the characters that flip to d *)
Definition pre (ki : list (nat * nat)) (d : nat) : list nat :=
  map snd (filter (fun q => fst q =? d) ki) ++
  match look tbl d with None => [cls d] | Some _ => [] end.

Lemma pre_sound : forall k d, In k (pre keyinfo d) -> exists c, cls c = k /\ flip tbl c = d.
Proof.
  intros k d H. unfold pre in H. apply in_app_or in H. destruct H as [H|H].
  - apply in_map_iff in H. destruct H as [q [Hk Hq]]. apply filter_In in Hq.
    destruct Hq as [Hq E]. apply Nat.eqb_eq in E. unfold keyinfo in Hq.
    apply in_map_iff in Hq. destruct Hq as [p [Eq _]]. subst q. simpl in *.
    exists (fst p). auto.
  - destruct (look tbl d) eqn:E; [contradiction|]. destruct H as [H|[]].
    exists d. split; auto. unfold flip. rewrite E. auto.
Qed.

Lemma pre_equiv : forall d d', tbl_ok B tbl = true -> equiv B d d' ->
  pre keyinfo d = pre keyinfo d'.
Proof.
  intros d d' Ht He. unfold pre. f_equal.
  - f_equal. unfold keyinfo. induction tbl as [|p r IH] eqn:Etbl; simpl; auto.
    (* the entry's flipped key and its successor are in B *)
    clear IH.
    assert (Hall : forall q, In q (p :: r) ->
              (flip (p :: r) (fst q) =? d) = (flip (p :: r) (fst q) =? d')).
    { intros q Hq. destruct (tbl_ok_in B (p :: r) q Ht Hq) as [Q1 [Q2 _]].
      destruct (flip_inB B (p :: r) (fst q) Ht Q1 Q2) as [F1 F2].
      apply (eq_equiv B); auto. }
    rewrite (Hall p (or_introl eq_refl)).
    assert (R : forall l, incl l (p :: r) ->
              filter (fun q => fst q =? d) (map (fun q => (flip (p :: r) (fst q), cls (fst q))) l) =
              filter (fun q => fst q =? d') (map (fun q => (flip (p :: r) (fst q), cls (fst q))) l)).
    { induction l as [|q l IHl]; intros Hl; simpl; auto.
      rewrite (Hall q (Hl q (or_introl eq_refl))).
      rewrite IHl; auto. intros x Hx. apply Hl. right. auto. }
    rewrite (R r); auto. intros x Hx. right. auto.
  - rewrite (look_equiv B tbl d d' Ht He). destruct (look tbl d'); auto.
    rewrite (cls_equiv d d' He). auto.
Qed.

(* atoms: (b, (cls b, (cls (flip b), pre b))) for every b in B *)
Definition atoms : list (nat * (nat * (nat * list nat))) :=
  let ki := keyinfo in map (fun b => (b, (cls b, (cls (flip tbl b), pre ki b)))) B.

Lemma atoms_forall : forall (f : nat * (nat * (nat * list nat)) -> bool),
  forallb f atoms = true -> forall b, In b B -> f (b, (cls b, (cls (flip tbl b), pre keyinfo b))) = true.
Proof.
  intros f H b Hb. unfold atoms in H. rewrite forallb_forall in H. apply H.
  apply in_map_iff. exists b. auto.
Qed.

Definition mem (k : nat) (l : list nat) : bool := existsb (Nat.eqb k) l.

Lemma mem_in : forall k l, mem k l = true -> In k l.
Proof.
  intros k l H. unfold mem in H. apply existsb_exists in H. destruct H as [x [Hx E]].
  apply Nat.eqb_eq in E. subst. auto.
Qed.

(* ------------------------------------------------------------------ kinds *)
Inductive odat := DNone | DSet (Sc Y : iv) | DCopy | DFlipSet (Y : iv) | DFlipCopy.

Variable gt : list (iv * iv).
Variable ot : list odat.
Variable kt : list (option nat * nat).

Definition gget (i : nat) : iv * iv := nth i gt ([], []).
Definition oget (i : nat) : odat := nth i ot DNone.
Definition kget (i : nat) : option nat * nat := nth i kt (None, 0).

Definition c_outd (o : odat) : coutspec nat :=
  match o with
  | DNone => CNone nat
  | DSet Sc _ => CSet nat (fun d => memi d Sc)
  | DCopy => CCopy nat
  | DFlipSet _ | DFlipCopy => CFlip nat (flip tbl)
  end.

Definition k_outd (o : odat) : outspec :=
  match o with
  | DNone => ONone | DSet _ Y => OSet Y | DCopy => OCopy | DFlipSet Y => OSet Y | DFlipCopy => OCopy
  end.

Definition ctr_of_kind (s : nat) (k : option nat * nat) (d : nat) : ctr nat :=
  mkctr nat s (option_map (fun i => fun c => memi c (fst (gget i))) (fst k))
        (option_map (fun i => snd (gget i)) (fst k)) (c_outd (oget (snd k))) (k_outd (oget (snd k))) d.

Definition to_ctr (e : nat * (nat * nat)) : ctr nat :=
  ctr_of_kind (fst e) (kget (fst (snd e))) (snd (snd e)).

Record cstage := mkcstage {
  cs_init : list nat; cs_fin : list nat; cs_tes : list (nat * (nat * nat));
  cs_b : nfa; cs_mu : list (nat * (nat * nat)); cs_dead : list (nat * nat)
}.

Definition to_csft (cs : cstage) : csft nat :=
  mkcsft nat (cs_init cs) (cs_fin cs) (map to_ctr (cs_tes cs)).

Definition stage_of (cs : cstage) : stage :=
  mkstage (alpha nat (to_csft cs)) (cs_b cs) (cs_mu cs) (cs_dead cs).

(* [ats] is always [atoms]; it is a parameter so that the extracted checker computes the atom
   table once (a section definition is extracted as a function and re-evaluated per use) *)
Definition set_ok (ats : list (nat * (nat * (nat * list nat)))) (Sc Y : iv) : bool :=
  bnd B Sc && forallb (fun a => Bool.eqb (memi (fst a) Sc) (memi (fst (snd a)) Y)) ats.

Definition guard_ok (ats : list (nat * (nat * (nat * list nat)))) (Gc G : iv) : bool :=
  bnd B Gc && forallb (fun a => Bool.eqb (memi (fst a) Gc) (memi (fst (snd a)) G)) ats &&
  forallb (fun p => (snd p <? ncls) || (snd p <? fst p)) G.

Definition kind_ok (ats : list (nat * (nat * (nat * list nat)))) (k : option nat * nat) : bool :=
  match fst k with
  | None =>
      match oget (snd k) with
      | DNone | DCopy => true
      | DSet Sc Y => set_ok ats Sc Y
      | _ => false
      end
  | Some i =>
      let Gc := fst (gget i) in let G := snd (gget i) in
      guard_ok ats Gc G &&
      match oget (snd k) with
      | DNone | DCopy => true
      | DSet Sc Y => set_ok ats Sc Y
      | DFlipSet Y =>
          forallb (fun a => negb (memi (fst a) Gc) || memi (fst (snd (snd a))) Y) ats &&
          forallb (fun k => negb (memi k G) ||
                     forallb (fun a => negb (memi (fst (snd a)) Y) || mem k (snd (snd (snd a)))) ats)
                  (seq 0 ncls)
      | DFlipCopy =>
          forallb (fun a => negb (memi (fst a) Gc) || (fst (snd (snd a)) =? fst (snd a))) ats &&
          forallb (fun a => negb (memi (fst (snd a)) G) || mem (fst (snd a)) (snd (snd (snd a)))) ats
      end
  end.

Definition check_cctx_with (ats : list (nat * (nat * (nat * list nat)))) : bool :=
  inB B 0 && (0 <? ncls) && forallb (fun p => snd p <? ncls) segs &&
  forallb (fun k => existsb (fun a => fst (snd a) =? k) ats) (seq 0 ncls) &&
  tbl_ok B tbl && forallb (kind_ok ats) kt && kind_ok ats (None, 0).

Definition check_cctx : bool := check_cctx_with atoms.

(* ------------------------------------------------------------------ soundness of the checks *)
Lemma cls_lt : check_cctx = true -> forall c, cls c < ncls.
Proof.
  intros H c. unfold check_cctx, check_cctx_with in H. repeat rewrite andb_true_iff in H.
  destruct H as [[[[[[_ H1] H2] _] _] _] _]. apply Nat.ltb_lt in H1.
  unfold cls, seg_cls. apply scls_bound; auto. intros p Hp. rewrite forallb_forall in H2.
  apply Nat.ltb_lt. auto.
Qed.

Lemma cls_onto : check_cctx = true -> forall k, k < ncls -> exists c, cls c = k.
Proof.
  intros H k Hk. unfold check_cctx, check_cctx_with in H. repeat rewrite andb_true_iff in H.
  destruct H as [[[[[[_ _] _] H3] _] _] _]. rewrite forallb_forall in H3.
  assert (Hin : In k (seq 0 ncls)) by (apply in_seq; lia).
  specialize (H3 k Hin). apply existsb_exists in H3. destruct H3 as [a [Ha E]].
  apply Nat.eqb_eq in E. unfold atoms in Ha. apply in_map_iff in Ha.
  destruct Ha as [b [Eq _]]. subst a. simpl in E. exists b. auto.
Qed.

Lemma ctx_facts : check_cctx = true -> In 0 B /\ tbl_ok B tbl = true.
Proof.
  intros H. unfold check_cctx, check_cctx_with in H. repeat rewrite andb_true_iff in H.
  destruct H as [[[[[[H0 _] _] _] H4] _] _]. apply inB_spec in H0. auto.
Qed.

(* a property of one character, decided on B *)
Lemma decide_on_B : forall (P : nat -> Prop), check_cctx = true ->
  (forall c c', equiv B c c' -> P c' -> P c) -> (forall b, In b B -> P b) -> forall c, P c.
Proof. intros P H. destruct (ctx_facts H) as [H0 _]. apply forall_B; auto. Qed.

Lemma set_ok_sound : check_cctx = true -> forall Sc Y, set_ok atoms Sc Y = true ->
  forall d, memi d Sc = memi (cls d) Y.
Proof.
  intros H Sc Y Hs. unfold set_ok in Hs. apply andb_true_iff in Hs as [Hb Ha].
  apply (decide_on_B (fun d => memi d Sc = memi (cls d) Y) H).
  - intros c c' He E. rewrite (memi_equiv B Sc c c' Hb He), (cls_equiv c c' He). auto.
  - intros b Hin. pose proof (atoms_forall _ Ha b Hin) as E. simpl in E.
    apply Bool.eqb_prop in E. auto.
Qed.

Lemma guard_ok_sound : check_cctx = true -> forall Gc G, guard_ok atoms Gc G = true ->
  (forall c, memi c Gc = memi (cls c) G) /\ (forall k, memi k G = true -> k < ncls).
Proof.
  intros H Gc G Hg. unfold guard_ok in Hg. apply andb_true_iff in Hg as [Hg Hn].
  split.
  - apply (set_ok_sound H). unfold set_ok. exact Hg.
  - intros k Hk. apply memi_true in Hk. destruct Hk as [lo [hi [Hin [L1 L2]]]].
    rewrite forallb_forall in Hn. specialize (Hn (lo, hi) Hin). simpl in Hn.
    apply orb_true_iff in Hn. destruct Hn as [Hn|Hn]; apply Nat.ltb_lt in Hn; lia.
Qed.

Lemma kind_wf : check_cctx = true -> forall k, kind_ok atoms k = true ->
  forall s d, wf_tr nat cls ncls (ctr_of_kind s k d).
Proof.
  intros H [gk oi] Hk s d. destruct (ctx_facts H) as [H0 Ht].
  unfold kind_ok in Hk; simpl in Hk. unfold wf_tr, ctr_of_kind; simpl.
  destruct gk as [i|].
  - (* guarded *)
    simpl. destruct (gget i) as [Gc G] eqn:Eg. simpl in *.
    apply andb_true_iff in Hk as [Hg Ho].
    destruct (guard_ok_sound H Gc G Hg) as [Wg Wb].
    split; [split; auto|].
    destruct (oget oi) as [|Sc Y| |Y|] eqn:Eo; simpl; auto.
    + apply (set_ok_sound H); auto.
    + (* flip into the class set Y *)
      apply andb_true_iff in Ho as [F1 F2]. split.
      * apply (decide_on_B (fun c => memi c Gc = true -> memi (cls (flip tbl c)) Y = true) H).
        -- intros c c' He E Hc. rewrite (clsflip_equiv c c' Ht He). apply E.
           rewrite (Wg c') . rewrite <- (cls_equiv c c' He). rewrite <- Wg. auto.
        -- intros b Hin Hc. pose proof (atoms_forall _ F1 b Hin) as E. simpl in E.
           rewrite Hc in E. simpl in E. auto.
      * intros k dd Hk Hd. rewrite forallb_forall in F2.
        assert (Hkn : k < ncls) by (apply Wb; auto).
        specialize (F2 k (proj2 (in_seq ncls 0 k) (conj (Nat.le_0_l k) Hkn))).
        rewrite Hk in F2. simpl in F2.
        assert (P : forall e, memi (cls e) Y = true -> In k (pre keyinfo e)).
        { apply (decide_on_B (fun e => memi (cls e) Y = true -> In k (pre keyinfo e)) H).
          - intros c c' He E Hc. rewrite (pre_equiv c c' Ht He). apply E.
            rewrite <- (cls_equiv c c' He). auto.
          - intros b Hin Hc. pose proof (atoms_forall _ F2 b Hin) as E. simpl in E.
            rewrite Hc in E. simpl in E. apply mem_in. auto. }
        apply pre_sound. auto.
    + (* flip with a class copy *)
      apply andb_true_iff in Ho as [F1 F2]. split.
      * apply (decide_on_B (fun c => memi c Gc = true -> cls (flip tbl c) = cls c) H).
        -- intros c c' He E Hc. rewrite (clsflip_equiv c c' Ht He), (cls_equiv c c' He).
           apply E. rewrite Wg. rewrite <- (cls_equiv c c' He). rewrite <- Wg. auto.
        -- intros b Hin Hc. pose proof (atoms_forall _ F1 b Hin) as E. simpl in E.
           rewrite Hc in E. simpl in E. apply Nat.eqb_eq. auto.
      * intros c dd Hc Hd.
        assert (P : forall e, memi (cls e) G = true -> In (cls e) (pre keyinfo e)).
        { apply (decide_on_B (fun e => memi (cls e) G = true -> In (cls e) (pre keyinfo e)) H).
          - intros e e' He E Hc'. rewrite (pre_equiv e e' Ht He), (cls_equiv e e' He).
            apply E. rewrite <- (cls_equiv e e' He). auto.
          - intros b Hin Hb. pose proof (atoms_forall _ F2 b Hin) as E. simpl in E.
            rewrite Hb in E. simpl in E. apply mem_in. auto. }
        assert (HG : memi (cls dd) G = true) by (rewrite Hd, <- Wg; auto).
        destruct (pre_sound _ _ (P dd HG)) as [c' [Hc' Hf]]. exists c'. split; congruence.
  - (* unguarded *)
    simpl. split; [exact I|].
    destruct (oget oi) as [|Sc Y| |Y|] eqn:Eo; simpl; auto; try discriminate.
    apply (set_ok_sound H); auto.
Qed.

Lemma cstage_wf : check_cctx = true -> forall cs, wf nat cls ncls (to_csft cs).
Proof.
  intros H cs tr Hin. unfold to_csft in Hin; simpl in Hin. apply in_map_iff in Hin.
  destruct Hin as [e [<- _]]. unfold to_ctr. apply kind_wf; auto.
  unfold check_cctx, check_cctx_with in H. repeat rewrite andb_true_iff in H.
  destruct H as [[_ H5] H6]. unfold kget.
  destruct (nth_in_or_default (fst (snd e)) kt (None, 0)) as [Hn|Hn].
  - rewrite forallb_forall in H5. auto.
  - rewrite Hn. auto.
Qed.

Lemma stages_eq : forall css, map st_t (map stage_of css) = map (alpha nat) (map to_csft css).
Proof. intros css. rewrite !map_map. reflexivity. Qed.

(* ------------------------------------------------------------------ the checkers *)
Definition check_robust_c (A : nfa) (css : list cstage) (inv : list (nat * list nat)) : bool :=
  check_cctx && check_robust A (map stage_of css) inv.

Definition check_repair_c (A H : nfa) (css : list cstage) (inv1 inv3 : list (nat * list nat)) :=
  check_cctx && check_repair A H (map stage_of css) inv1 inv3.

Definition check_least_c (A H : nfa) (css : list cstage) (inv1 inv3 inv5 : list (nat * list nat)) :=
  check_cctx && check_least A H (map stage_of css) inv1 inv3 inv5.

Lemma all_wf : check_cctx = true -> forall css, Forall (wf nat cls ncls) (map to_csft css).
Proof.
  intros H css. apply Forall_forall. intros T HT. apply in_map_iff in HT.
  destruct HT as [cs [<- _]]. apply cstage_wf; auto.
Qed.

Theorem robust_c_ok : forall A css inv, check_robust_c A css inv = true ->
  forall u, cchain nat (map to_csft css) (clang nat cls A) u -> clang nat cls A u.
Proof.
  intros A css inv Hc. unfold check_robust_c in Hc. apply andb_true_iff in Hc as [H1 H2].
  apply (robust_chars nat cls ncls (cls_onto H1) A (map stage_of css) inv (map to_csft css));
    auto using stages_eq, all_wf.
Qed.

Theorem repair_c_ok : forall A H css inv1 inv3, check_repair_c A H css inv1 inv3 = true ->
  (forall w, clang nat cls A w -> clang nat cls H w) /\
  (forall u, cchain nat (map to_csft css) (clang nat cls A) u -> clang nat cls H u).
Proof.
  intros A H css inv1 inv3 Hc. unfold check_repair_c in Hc. apply andb_true_iff in Hc as [H1 H2].
  apply (repair_chars nat cls ncls (cls_onto H1) A H (map stage_of css) inv1 inv3
           (map to_csft css)); auto using stages_eq, all_wf.
Qed.

Theorem least_c_ok : forall A H css inv1 inv3 inv5, check_least_c A H css inv1 inv3 inv5 = true ->
  (forall u, clang nat cls H u <-> clang nat cls A u \/ cchain nat (map to_csft css) (clang nat cls A) u) /\
  (forall H' : list nat -> Prop,
     (forall w, clang nat cls A w -> H' w) ->
     (forall u, cchain nat (map to_csft css) (clang nat cls A) u -> H' u) ->
     forall u, clang nat cls H u -> H' u).
Proof.
  intros A H css inv1 inv3 inv5 Hc. unfold check_least_c in Hc. apply andb_true_iff in Hc as [H1 H2].
  apply (least_chars nat cls ncls (cls_onto H1) A H (map stage_of css) inv1 inv3 inv5
           (map to_csft css)); auto using stages_eq, all_wf.
Qed.

End Ctx.

Print Assumptions robust_c_ok.
Print Assumptions repair_c_ok.
Print Assumptions least_c_ok.
