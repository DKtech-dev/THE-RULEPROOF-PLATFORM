(** * BooleanW.v -- account B (WS-B5): Theorem W(b'), negated atoms.

    Statement (THEOREM_W_BOUNDED.md, section 3).  Let BW be the closure of the wildcard-pattern
    languages under union, intersection and complement ([bw], [bsem]).  For the rule language
    L = Sigma* x y Sigma* and caret insertion, R = rho(L) = Sigma* x ^* y Sigma* ([NoLeast.R]):

      - [R_not_BW]: no BW formula denotes R;
      - [no_least_BW], [no_minimal_BW] (closure reading) and [no_least_BW1], [no_minimal_BW1]
        (one-shot reading): no robust repair in BW is least, and none is minimal.

    Proof.  Spread a word c = c1..cr as P_m(c) = ^m c1 ^m c2 ... ^m cr ^m ([P]).  For a
    pattern p with |p| < m and c over {x, y, z}, p matches P_m(c) iff [Psi p] holds
    ([sound]); [Psi] does not mention c.  Conversely [Psi p] implies the match whenever c
    contains (xzy)^|p| as a factor ([complete]).  Both witnesses
    alpha_n = (xzy)^n x y and beta_n = (xzy)^n contain (xzy)^n, so every pattern of size <= n
    agrees on u_n = P_{n+1}(alpha_n) and v_n = P_{n+1}(beta_n) ([pattern_witness]), and so
    does every BW formula whose atoms have size <= n ([bw_witness]).  But u_n is in R and
    v_n is not.

    This replaces the paper's general subword lemma (same scattered subwords of length <= n)
    by the special case the proof needs: both words contain every word of length <= n over
    {x, y, z} because both contain (xzy)^n.

    Compiled as a single file against the theories of FROZEN_START with
    [coqc -R theories RuleProof]; no axioms are used (Print Assumptions output kept next to
    this file). *)

From Coq Require Import List Arith Lia.
From RuleProof Require Import Glob NoLeast.
Import ListNotations.

Section BooleanW.

Variable C : Type.
Variables x y car z : C.
Hypothesis xy : x <> y.
Hypothesis xc : x <> car.
Hypothesis xz : x <> z.
Hypothesis yc : y <> car.
Hypothesis yz : y <> z.
Hypothesis zc : z <> car.

Notation pat := (pattern C).

(** ** Pattern plumbing (as in BoundedW.v) *)

Lemma star_split : forall (p : pat) (w : list C),
  gmatch (Star :: p) w <-> exists a b, w = a ++ b /\ gmatch p b.
Proof.
  intros p w. split.
  - induction w as [|c w IH]; intros H.
    + exists [], []. split; [reflexivity|]. apply gmatch_star_inv in H.
      destruct H as [H|[c [s [E _]]]]; [exact H|discriminate].
    + apply gmatch_star_inv in H. destruct H as [H|[c' [s [E H]]]].
      * exists [], (c :: w). split; [reflexivity|exact H].
      * injection E as -> ->. destruct (IH H) as [a [b [-> Hb]]].
        exists (c' :: a), b. split; [reflexivity|exact Hb].
  - intros [a [b [-> Hb]]]. induction a as [|c a IH]; simpl.
    + apply gm_star_nil. exact Hb.
    + apply gm_star_cons. exact IH.
Qed.

Lemma app_intro : forall (p q : pat) w1 w2,
  gmatch p w1 -> gmatch q w2 -> gmatch (p ++ q) (w1 ++ w2).
Proof.
  intros p q w1 w2 H1 H2. induction H1; simpl.
  - exact H2.
  - apply gm_lit. exact IHgmatch.
  - apply gm_one. exact IHgmatch.
  - apply gm_star_nil. exact IHgmatch.
  - apply gm_star_cons. exact IHgmatch.
Qed.

Lemma app_elim : forall (p q : pat) w,
  gmatch (p ++ q) w -> exists w1 w2, w = w1 ++ w2 /\ gmatch p w1 /\ gmatch q w2.
Proof.
  induction p as [|t p IH]; intros q w H; simpl in H.
  - exists [], w. split; [reflexivity|]. split; [constructor|exact H].
  - destruct t as [| |c].
    + apply star_split in H. destruct H as [a [b [-> Hb]]].
      destruct (IH q b Hb) as [b1 [b2 [-> [H1 H2]]]].
      exists (a ++ b1), b2. split; [rewrite app_assoc; reflexivity|]. split; [|exact H2].
      apply star_split. exists a, b1. split; [reflexivity|exact H1].
    + apply gmatch_one_inv in H. destruct H as [c [s [-> Hs]]].
      destruct (IH q s Hs) as [w1 [w2 [-> [H1 H2]]]].
      exists (c :: w1), w2. split; [reflexivity|]. split; [apply gm_one; exact H1|exact H2].
    + apply gmatch_lit_inv in H. destruct H as [s [-> Hs]].
      destruct (IH q s Hs) as [w1 [w2 [-> [H1 H2]]]].
      exists (c :: w1), w2. split; [reflexivity|]. split; [apply gm_lit; exact H1|exact H2].
Qed.

Definition nstar (t : tok C) : bool := match t with Star => false | _ => true end.

Lemma starfree_len : forall (s : pat) w, forallb nstar s = true -> gmatch s w ->
  length w = length s.
Proof.
  induction s as [|t s IH]; intros w Hs H.
  - apply gmatch_nil_inv in H. subst. reflexivity.
  - simpl in Hs. apply andb_prop in Hs. destruct Hs as [Ht Hs].
    destruct t as [| |c]; [discriminate| |].
    + apply gmatch_one_inv in H. destruct H as [c [w' [-> H]]]. simpl. f_equal. auto.
    + apply gmatch_lit_inv in H. destruct H as [w' [-> H]]. simpl. f_equal. auto.
Qed.

Lemma decomp : forall p : pat, exists s0 rest, p = s0 ++ rest /\ forallb nstar s0 = true /\
  (rest = [] \/ exists p', rest = Star :: p').
Proof.
  induction p as [|t p IH].
  - exists [], []. auto.
  - destruct t as [| |c].
    + exists [], (Star :: p). split; [reflexivity|]. split; [reflexivity|]. right. eauto.
    + destruct IH as [s0 [rest [-> [Hs Hr]]]]. exists (One :: s0), rest. auto.
    + destruct IH as [s0 [rest [-> [Hs Hr]]]]. exists (Lit c :: s0), rest. auto.
Qed.

(** A star-free pattern matching u ++ v splits accordingly. *)
Lemma sf_split : forall (s : pat) u v, forallb nstar s = true -> gmatch s (u ++ v) ->
  exists s1 s2, s = s1 ++ s2 /\ gmatch s1 u /\ gmatch s2 v.
Proof.
  intros s u. revert s. induction u as [|a u IH]; intros s v Hs H.
  - exists [], s. split; [reflexivity|]. split; [constructor|exact H].
  - destruct s as [|t s]; [apply gmatch_nil_inv in H; discriminate|].
    simpl in Hs. apply andb_prop in Hs. destruct Hs as [Ht Hs].
    destruct t as [| |c]; [discriminate| |].
    + apply gmatch_one_inv in H. destruct H as [c [w' [E H]]]. injection E as <- <-.
      destruct (IH s v Hs H) as [s1 [s2 [-> [H1 H2]]]].
      exists (One :: s1), s2. split; [reflexivity|]. split; [apply gm_one; exact H1|exact H2].
    + apply gmatch_lit_inv in H. destruct H as [w' [E H]]. injection E as <- <-.
      destruct (IH s v Hs H) as [s1 [s2 [-> [H1 H2]]]].
      exists (Lit a :: s1), s2. split; [reflexivity|]. split; [apply gm_lit; exact H1|exact H2].
Qed.

Lemma sf_app : forall s1 s2 : pat, forallb nstar (s1 ++ s2) = true ->
  forallb nstar s1 = true /\ forallb nstar s2 = true.
Proof. intros s1 s2 H. rewrite forallb_app in H. apply andb_prop in H. exact H. Qed.

(** ** Caret-like tokens *)

Definition cr (t : tok C) : Prop := t = One \/ t = Lit car.
Definition crs (s : pat) : Prop := Forall cr s.

Lemma crs_sf : forall s, crs s -> forallb nstar s = true.
Proof.
  induction 1 as [|t s Ht _ IH]; [reflexivity|].
  simpl. destruct Ht as [->| ->]; exact IH.
Qed.

Lemma crs_match : forall s, crs s -> gmatch s (repeat car (length s)).
Proof.
  induction 1 as [|t s Ht _ IH]; [constructor|].
  simpl. destruct Ht as [->| ->]; [apply gm_one|apply gm_lit]; exact IH.
Qed.

Lemma match_crs : forall (s : pat) k, forallb nstar s = true ->
  gmatch s (repeat car k) -> crs s.
Proof.
  induction s as [|t s IH]; intros k Hs H; [constructor|].
  simpl in Hs. apply andb_prop in Hs. destruct Hs as [Ht Hs].
  destruct k as [|k].
  - destruct t as [| |c]; [discriminate| |].
    + apply gmatch_one_inv in H. destruct H as [c [w' [E _]]]. discriminate.
    + apply gmatch_lit_inv in H. destruct H as [w' [E _]]. discriminate.
  - destruct t as [| |c]; [discriminate| |].
    + apply gmatch_one_inv in H. destruct H as [c [w' [E H]]]. injection E as <- <-.
      constructor; [left; reflexivity|exact (IH k Hs H)].
    + apply gmatch_lit_inv in H. destruct H as [w' [E H]]. injection E as <- <-.
      constructor; [right; reflexivity|exact (IH k Hs H)].
Qed.

Lemma crs_app : forall s1 s2, crs s1 -> crs s2 -> crs (s1 ++ s2).
Proof. intros s1 s2 H1 H2. apply Forall_app. split; assumption. Qed.

(** ** Spread words *)

Fixpoint Q (m : nat) (c : list C) : list C :=
  match c with
  | [] => []
  | a :: c' => a :: repeat car m ++ Q m c'
  end.

Definition F (m j : nat) (c : list C) : list C := repeat car j ++ Q m c.
Definition P (m : nat) (c : list C) : list C := F m m c.

Definition A (a : C) : Prop := a = x \/ a = y \/ a = z.

Lemma A_car : forall a, A a -> a <> car.
Proof. intros a [->|[->| ->]]; assumption. Qed.

Lemma F_cons : forall m j a c, F m j (a :: c) = repeat car j ++ a :: F m m c.
Proof. reflexivity. Qed.

Lemma Q_app : forall m c d, Q m (c ++ d) = Q m c ++ Q m d.
Proof.
  intros m c d. induction c as [|a c IH]; [reflexivity|].
  simpl. rewrite IH, app_assoc. reflexivity.
Qed.

Lemma len_F : forall m j a c, m < length (F m j (a :: c)).
Proof.
  intros m j a c. rewrite F_cons. unfold F. rewrite !app_length, repeat_length. simpl.
  rewrite app_length, repeat_length. lia.
Qed.

Lemma all_repeat : forall (l : list C), (forall b, In b l -> b = car) ->
  l = repeat car (length l).
Proof.
  induction l as [|b l IH]; intros H; [reflexivity|].
  simpl. rewrite (H b (or_introl eq_refl)). f_equal. apply IH. intros c Hc. apply H. right. exact Hc.
Qed.

Lemma app_repeat : forall j (u v : list C), repeat car j = u ++ v ->
  u = repeat car (length u) /\ v = repeat car (length v) /\ length u + length v = j.
Proof.
  intros j u v E. split; [|split].
  - apply all_repeat. intros b Hb. apply (repeat_spec j car b). rewrite E.
    apply in_or_app. left. exact Hb.
  - apply all_repeat. intros b Hb. apply (repeat_spec j car b). rewrite E.
    apply in_or_app. right. exact Hb.
  - apply (f_equal (@length C)) in E. rewrite repeat_length, app_length in E. lia.
Qed.

(** Every suffix of F m j c is some F m j' c' with c' a suffix of c and j' <= max j m. *)
Lemma suffix_form : forall m c j w1 w2, j <= m -> F m j c = w1 ++ w2 ->
  exists j' c0 c', w2 = F m j' c' /\ c = c0 ++ c' /\ j' <= m.
Proof.
  intros m c. induction c as [|a c IH]; intros j w1 w2 Hj E.
  - unfold F in E. simpl in E. rewrite app_nil_r in E.
    destruct (app_repeat _ _ _ E) as [_ [Hv Hl]].
    exists (length w2), [], []. split; [|split; [reflexivity|lia]].
    unfold F. simpl. rewrite app_nil_r. exact Hv.
  - rewrite F_cons in E. apply app_eq_app in E. destruct E as [l [[E1 E2]|[E1 E2]]].
    + destruct (app_repeat _ _ _ E1) as [_ [Hl Hlen]].
      exists (length l), [], (a :: c). split; [|split; [reflexivity|lia]].
      rewrite E2, F_cons, <- Hl. reflexivity.
    + destruct l as [|b l].
      * simpl in E2. exists 0, [], (a :: c). split; [|split; [reflexivity|lia]].
        rewrite <- E2. reflexivity.
      * injection E2 as <- E2.
        destruct (IH m l w2 (le_n m) E2) as [j' [c0 [c' [H1 [H2 H3]]]]].
        exists j', (a :: c0), c'. split; [exact H1|]. split; [rewrite H2; reflexivity|exact H3].
Qed.

(** A prefix of F m j c of length at most m covers at most one letter. *)
Lemma prefix_form : forall m c j w1 w2, j <= m -> length w1 <= m -> F m j c = w1 ++ w2 ->
  (w1 = repeat car (length w1) /\ exists j', w2 = F m j' c /\ j' <= m) \/
  (exists a c' k j', c = a :: c' /\ w1 = repeat car j ++ a :: repeat car k /\
     w2 = F m j' c' /\ j' <= m).
Proof.
  intros m c j w1 w2 Hj Hw E. unfold F in E. apply app_eq_app in E.
  destruct E as [l [[E1 E2]|[E1 E2]]].
  - destruct (app_repeat _ _ _ E1) as [Hu [Hl Hlen]]. left. split; [exact Hu|].
    exists (length l). split; [|lia]. rewrite E2. unfold F. rewrite <- Hl. reflexivity.
  - destruct l as [|b l].
    + left. rewrite app_nil_r in E1. subst w1. split; [rewrite repeat_length; reflexivity|].
      exists 0. split; [unfold F; simpl; rewrite E2; reflexivity|lia].
    + destruct c as [|a c]; [discriminate|]. simpl in E2. injection E2 as <- E2.
      apply app_eq_app in E2. destruct E2 as [l' [[E3 E4]|[E3 E4]]].
      * destruct (app_repeat _ _ _ E3) as [Hu [Hl Hlen]]. right.
        exists a, c, (length l), (length l'). split; [reflexivity|].
        split; [rewrite E1, <- Hu; reflexivity|].
        split; [|lia]. unfold F. rewrite E4, <- Hl. reflexivity.
      * exfalso. apply (f_equal (@length C)) in E3. rewrite E1 in Hw.
        rewrite app_length in E3, Hw. simpl in Hw. rewrite repeat_length in E3, Hw. lia.
Qed.

(** ** The characterisation Psi *)

Definition mid_ok (s : pat) : Prop :=
  crs s \/ exists s1 a s2, s = s1 ++ Lit a :: s2 /\ crs s1 /\ crs s2 /\ A a.

Inductive tailok : pat -> Prop :=
| tl_last : forall s, crs s -> tailok s
| tl_mid : forall s r, mid_ok s -> tailok r -> tailok (s ++ Star :: r).

Definition Psi (p : pat) : Prop := exists s0 r, p = s0 ++ Star :: r /\ crs s0 /\ tailok r.

(** ** Soundness: a match on a spread word over {x, y, z} satisfies Psi *)

Lemma one_letter : forall (s : pat) a, forallb nstar s = true -> gmatch s [a] ->
  s = [One] \/ s = [Lit a].
Proof.
  intros s a Hs H. destruct s as [|t s]; [apply gmatch_nil_inv in H; discriminate|].
  simpl in Hs. apply andb_prop in Hs. destruct Hs as [Ht Hs].
  destruct t as [| |c]; [discriminate| |].
  - apply gmatch_one_inv in H. destruct H as [c [w' [E H]]]. injection E as _ <-.
    apply starfree_len in H; [|exact Hs].
    destruct s as [|t s]; [left; reflexivity|simpl in H; discriminate].
  - apply gmatch_lit_inv in H. destruct H as [w' [E H]]. injection E as <- <-.
    destruct s as [|t s]; [right; reflexivity|].
    exfalso. apply starfree_len in H; [simpl in H; discriminate|exact Hs].
Qed.

Lemma seg_shape : forall (s : pat) j a k, forallb nstar s = true -> A a ->
  gmatch s (repeat car j ++ a :: repeat car k) -> mid_ok s.
Proof.
  intros s j a k Hs Ha H.
  destruct (sf_split s _ _ Hs H) as [s1 [s2 [-> [H1 H2]]]].
  apply sf_app in Hs. destruct Hs as [Hs1 Hs2].
  change (a :: repeat car k) with ([a] ++ repeat car k) in H2.
  destruct (sf_split s2 _ _ Hs2 H2) as [t [s3 [-> [Ht H3]]]].
  apply sf_app in Hs2. destruct Hs2 as [Hst Hs3].
  pose proof (match_crs s1 j Hs1 H1) as C1. pose proof (match_crs s3 k Hs3 H3) as C3.
  destruct (one_letter t a Hst Ht) as [->| ->].
  - left. apply crs_app; [exact C1|]. constructor; [left; reflexivity|exact C3].
  - right. exists s1, a, s3. auto.
Qed.

Lemma sound_tail : forall n (r : pat) m j c, length r <= n -> length r < m -> j <= m ->
  Forall A c -> gmatch (Star :: r) (F m j c) -> tailok r.
Proof.
  induction n as [|n IH]; intros r m j c Hn Hm Hj Hc H;
  destruct (decomp r) as [s [rest [Er [Hs Hrest]]]];
  apply star_split in H; destruct H as [w1 [w2 [E H]]];
  destruct (suffix_form m c j w1 w2 Hj E) as [j' [c0 [c' [Ew2 [Ec Hj']]]]];
  subst w2; rewrite Ec in Hc; apply Forall_app in Hc; destruct Hc as [_ Hc'];
  destruct Hrest as [->|[r' ->]].
  - (* n = 0, last segment *)
    rewrite app_nil_r in Er. subst r. apply tl_last.
    destruct c' as [|a c'].
    + unfold F in H. simpl in H. rewrite app_nil_r in H. exact (match_crs s j' Hs H).
    + exfalso. pose proof (starfree_len s _ Hs H). pose proof (len_F m j' a c'). lia.
  - exfalso. subst r. rewrite app_length in Hn. simpl in Hn. lia.
  - (* last segment *)
    rewrite app_nil_r in Er. subst r. apply tl_last.
    destruct c' as [|a c'].
    + unfold F in H. simpl in H. rewrite app_nil_r in H. exact (match_crs s j' Hs H).
    + exfalso. pose proof (starfree_len s _ Hs H). pose proof (len_F m j' a c'). lia.
  - (* middle segment s, then the rest r' *)
    subst r. apply app_elim in H. destruct H as [u1 [u2 [Eu [Hu1 Hu2]]]].
    pose proof (starfree_len s _ Hs Hu1) as Hlen.
    rewrite app_length in Hm, Hn. simpl in Hm, Hn.
    destruct (prefix_form m c' j' u1 u2 Hj' ltac:(lia) Eu)
      as [[Eu1 [j'' [Eu2 Hj'']]]|[a [c'' [k [j'' [Ec' [Eu1 [Eu2 Hj'']]]]]]]].
    + apply tl_mid.
      * left. rewrite Eu1 in Hu1. exact (match_crs s _ Hs Hu1).
      * subst u2. apply (IH r' m j'' c'); try lia; assumption.
    + subst c' u1 u2. apply Forall_cons_iff in Hc'. destruct Hc' as [Ha Hc''].
      apply tl_mid.
      * exact (seg_shape s j' a k Hs Ha Hu1).
      * apply (IH r' m j'' c''); try lia; assumption.
Qed.

Theorem sound : forall (p : pat) m c, length p < m -> Forall A c ->
  gmatch p (P m c) -> Psi p.
Proof.
  intros p m c Hm Hc H. destruct (decomp p) as [s0 [rest [Ep [Hs Hrest]]]].
  destruct Hrest as [->|[r ->]].
  - exfalso. rewrite app_nil_r in Ep. subst p. apply starfree_len in H; [|exact Hs].
    unfold P, F in H. rewrite app_length, repeat_length in H. lia.
  - subst p. apply app_elim in H. destruct H as [u1 [u2 [Eu [Hu1 Hu2]]]].
    pose proof (starfree_len s0 _ Hs Hu1) as Hlen.
    rewrite app_length in Hm. simpl in Hm.
    exists s0, r. split; [reflexivity|].
    unfold P in Eu.
    destruct (prefix_form m c m u1 u2 (le_n m) ltac:(lia) Eu)
      as [[Eu1 [j'' [Eu2 Hj'']]]|[a [c'' [k [j'' [Ec' [Eu1 [Eu2 Hj'']]]]]]]].
    + split.
      * rewrite Eu1 in Hu1. exact (match_crs s0 _ Hs Hu1).
      * subst u2. apply (sound_tail (length r) r m j'' c); try lia; assumption.
    + exfalso. rewrite Eu1 in Hlen. rewrite app_length, repeat_length in Hlen.
      simpl in Hlen. lia.
Qed.

(** ** Completeness: Psi gives a match when c contains (xzy)^|p| *)

Definition rep3 (n : nat) : list C := concat (repeat [x; z; y] n).

Lemma rep3_S : forall n, rep3 (S n) = x :: z :: y :: rep3 n.
Proof. reflexivity. Qed.

Lemma rep3_add : forall a b, rep3 (a + b) = rep3 a ++ rep3 b.
Proof. intros a b. unfold rep3. rewrite repeat_app, concat_app. reflexivity. Qed.

Definition D (d : nat) (c : list C) : Prop := exists c0 c1, c = c0 ++ rep3 d ++ c1.

Lemma D_mono : forall d d' c, D d c -> d' <= d -> D d' c.
Proof.
  intros d d' c [c0 [c1 ->]] Hd. replace d with (d' + (d - d')) by lia.
  rewrite rep3_add. exists c0, (rep3 (d - d') ++ c1). rewrite <- app_assoc. reflexivity.
Qed.

Lemma D_split : forall d c a, D (S d) c -> A a -> exists c1 c2, c = c1 ++ a :: c2 /\ D d c2.
Proof.
  intros d c a [c0 [c1 ->]] Ha. rewrite rep3_S.
  destruct Ha as [->|[->| ->]].
  - exists c0, (z :: y :: rep3 d ++ c1). split; [reflexivity|]. exists [z; y], c1. reflexivity.
  - exists (c0 ++ [x; z]), (rep3 d ++ c1). split; [rewrite <- app_assoc; reflexivity|].
    exists [], c1. reflexivity.
  - exists (c0 ++ [x]), (y :: rep3 d ++ c1). split; [rewrite <- app_assoc; reflexivity|].
    exists [y], c1. reflexivity.
Qed.

Lemma F_carets : forall m j k c, k <= j -> F m j c = repeat car k ++ F m (j - k) c.
Proof.
  intros m j k c Hk. unfold F. rewrite app_assoc, <- repeat_app.
  replace (k + (j - k)) with j by lia. reflexivity.
Qed.

Lemma suf_end : forall m c j k, k <= j -> k <= m -> exists w1, F m j c = w1 ++ repeat car k.
Proof.
  intros m c. induction c as [|a c IH]; intros j k Hj Hm.
  - exists (repeat car (j - k)). unfold F. simpl. rewrite app_nil_r, <- repeat_app.
    f_equal. lia.
  - destruct (IH m k Hm Hm) as [w1 E]. exists (repeat car j ++ a :: w1).
    rewrite F_cons, E, <- app_assoc. reflexivity.
Qed.

Lemma suf_letter : forall m c1 a c2 j k, k <= j -> k <= m ->
  exists w1, F m j (c1 ++ a :: c2) = w1 ++ repeat car k ++ a :: F m m c2.
Proof.
  intros m c1. induction c1 as [|b c1 IH]; intros a c2 j k Hj Hm.
  - exists (repeat car (j - k)). simpl. rewrite F_cons, app_assoc, <- repeat_app.
    replace (j - k + k) with j by lia. reflexivity.
  - destruct (IH a c2 m k Hm Hm) as [w1 E]. exists (repeat car j ++ b :: w1).
    simpl. rewrite F_cons, E, <- app_assoc. reflexivity.
Qed.

Lemma comp_tail : forall r, tailok r -> forall m j c, length r < j -> j <= m ->
  D (length r) c -> gmatch (Star :: r) (F m j c).
Proof.
  induction 1 as [s Hs|s r Hmid Hr IH]; intros m j c Hj Hm HD.
  - destruct (suf_end m c j (length s)) as [w1 E]; [lia|lia|].
    rewrite E. apply star_split. exists w1, (repeat car (length s)).
    split; [reflexivity|]. apply crs_match. exact Hs.
  - rewrite app_length in Hj, HD. simpl in Hj, HD.
    destruct Hmid as [Hs|[s1 [a [s2 [-> [H1 [H2 Ha]]]]]]].
    + rewrite (F_carets m j (length s) c) by lia. apply gm_star_nil.
      apply app_intro; [apply crs_match; exact Hs|].
      apply IH; [lia|lia|]. apply (D_mono _ _ c HD). lia.
    + rewrite app_length in Hj, HD. simpl in Hj, HD.
      destruct (D_split (length r) c a) as [c1 [c2 [-> HD2]]];
        [apply (D_mono _ _ _ HD); lia|exact Ha|].
      destruct (suf_letter m c1 a c2 j (length s1)) as [w1 E]; [lia|lia|].
      rewrite E. apply star_split. exists w1, (repeat car (length s1) ++ a :: F m m c2).
      split; [reflexivity|].
      rewrite (F_carets m m (length s2) c2) by lia.
      rewrite <- app_assoc. simpl. apply app_intro; [apply crs_match; exact H1|].
      apply gm_lit. apply app_intro; [apply crs_match; exact H2|].
      apply IH; [lia|lia|exact HD2].
Qed.

Theorem complete : forall (p : pat) m c, Psi p -> length p < m -> D (length p) c ->
  gmatch p (P m c).
Proof.
  intros p m c [s0 [r [-> [Hs Hr]]]] Hm HD. rewrite app_length in Hm, HD. simpl in Hm, HD.
  unfold P. rewrite (F_carets m m (length s0) c) by lia.
  apply app_intro; [apply crs_match; exact Hs|].
  apply comp_tail; [exact Hr|lia|lia|]. apply (D_mono _ _ _ HD). lia.
Qed.

(** ** The witnesses *)

Definition alpha (n : nat) : list C := rep3 n ++ [x; y].
Definition beta (n : nat) : list C := rep3 n.
Definition un (n : nat) : list C := P (S n) (alpha n).
Definition vn (n : nat) : list C := P (S n) (beta n).

Lemma A_rep3 : forall n, Forall A (rep3 n).
Proof.
  induction n as [|n IH]; [constructor|]. rewrite rep3_S.
  constructor; [left; reflexivity|]. constructor; [right; right; reflexivity|].
  constructor; [right; left; reflexivity|exact IH].
Qed.

Lemma A_alpha : forall n, Forall A (alpha n).
Proof.
  intros n. apply Forall_app. split; [apply A_rep3|].
  constructor; [left; reflexivity|]. constructor; [right; left; reflexivity|constructor].
Qed.

Lemma D_alpha : forall n, D n (alpha n).
Proof. intros n. exists [], [x; y]. reflexivity. Qed.

Lemma D_beta : forall n, D n (beta n).
Proof. intros n. exists [], []. unfold beta. rewrite app_nil_r. reflexivity. Qed.

(** Every pattern of size at most n takes the same value on u_n and v_n. *)
Theorem pattern_witness : forall n (p : pat), length p <= n ->
  (gmatch p (un n) <-> gmatch p (vn n)).
Proof.
  intros n p Hp. unfold un, vn. split; intros H.
  - apply complete; [|lia|apply (D_mono n); [apply D_beta|exact Hp]].
    apply (sound p (S n) (alpha n)); [lia|apply A_alpha|exact H].
  - apply complete; [|lia|apply (D_mono n); [apply D_alpha|exact Hp]].
    apply (sound p (S n) (beta n)); [lia|apply A_rep3|exact H].
Qed.

Lemma R_un : forall n, R C x y car (un n).
Proof.
  intros n. exists (repeat car (S n) ++ Q (S n) (rep3 n)), (repeat car (S n)), (S n).
  unfold un, P, F, alpha. rewrite Q_app. simpl. rewrite app_nil_r, <- app_assoc. reflexivity.
Qed.

Lemma repeat_head : forall a a' b c (l l' : list C), b <> car -> c <> car ->
  repeat car a ++ b :: l = repeat car a' ++ c :: l' -> b = c.
Proof.
  induction a as [|a IH]; intros a' b c l l' Hb Hc E; destruct a' as [|a']; simpl in E.
  - injection E as E _. exact E.
  - injection E as E _. exfalso. apply Hb. exact E.
  - injection E as E _. exfalso. apply Hc. symmetry. exact E.
  - injection E as E. exact (IH a' b c l l' Hb Hc E).
Qed.

Lemma rep3_no_xy : forall n c0 c1, rep3 n <> c0 ++ x :: y :: c1.
Proof.
  induction n as [|n IH]; intros c0 c1 E.
  - destruct c0; discriminate.
  - rewrite rep3_S in E. destruct c0 as [|a0 [|a1 [|a2 c0]]]; simpl in E.
    + congruence.
    + congruence.
    + congruence.
    + injection E as _ _ _ E. exact (IH c0 c1 E).
Qed.

Lemma not_R_vn : forall n, ~ R C x y car (vn n).
Proof.
  intros n [u [v [k E]]]. unfold vn, P in E.
  destruct (suffix_form (S n) (beta n) (S n) u _ (le_n _) E)
    as [j' [c0 [c' [Ew [Ec _]]]]].
  destruct j' as [|j']; [|unfold F in Ew; simpl in Ew; injection Ew as Ex _; exact (xc Ex)].
  destruct c' as [|b c']; [discriminate|].
  unfold F in Ew. simpl in Ew. injection Ew as <- Ew.
  destruct c' as [|b' c''].
  - assert (Hy : In y (repeat car k ++ y :: v)) by (apply in_or_app; right; left; reflexivity).
    rewrite Ew in Hy. simpl in Hy. rewrite ?app_nil_r in Hy.
    destruct Hy as [Hy|Hy]; [apply yc; symmetry; exact Hy|apply yc; exact (repeat_spec n car y Hy)].
  - simpl in Ew.
    assert (Hb' : A b').
    { pose proof (A_rep3 n) as HA. unfold beta in Ec. rewrite Ec in HA.
      apply Forall_app in HA. destruct HA as [_ HA].
      apply Forall_cons_iff in HA. destruct HA as [_ HA].
      apply Forall_cons_iff in HA. exact (proj1 HA). }
    pose proof (repeat_head k (S n) y b' v _ yc (A_car b' Hb') Ew) as <-.
    exact (rep3_no_xy n c0 c'' Ec).
Qed.

(** ** Boolean combinations of patterns (negated atoms allowed) *)

Inductive bw : Type :=
| BTrue
| BAt (p : pat)
| BNot (f : bw)
| BAnd (f g : bw)
| BOr (f g : bw).

Fixpoint bsem (f : bw) (w : list C) : Prop :=
  match f with
  | BTrue => True
  | BAt p => gmatch p w
  | BNot f => ~ bsem f w
  | BAnd f g => bsem f w /\ bsem g w
  | BOr f g => bsem f w \/ bsem g w
  end.

(** The size of the largest atom. *)
Fixpoint bmax (f : bw) : nat :=
  match f with
  | BTrue => 0
  | BAt p => length p
  | BNot f => bmax f
  | BAnd f g | BOr f g => Nat.max (bmax f) (bmax g)
  end.

Theorem bw_witness : forall f n, bmax f <= n -> (bsem f (un n) <-> bsem f (vn n)).
Proof.
  induction f as [|p|f IH|f IHf g IHg|f IHf g IHg]; intros n Hn; simpl in *.
  - tauto.
  - apply pattern_witness. exact Hn.
  - rewrite (IH n Hn). tauto.
  - apply Nat.max_lub_iff in Hn. rewrite (IHf n (proj1 Hn)), (IHg n (proj2 Hn)). tauto.
  - apply Nat.max_lub_iff in Hn. rewrite (IHf n (proj1 Hn)), (IHg n (proj2 Hn)). tauto.
Qed.

(** Theorem W(b'): rho(L) is not in BW. *)
Theorem R_not_BW : ~ exists f, forall w, bsem f w <-> R C x y car w.
Proof.
  intros [f Hf]. apply (not_R_vn (bmax f)). apply Hf.
  apply (bw_witness f (bmax f) (le_n _)). apply Hf. apply R_un.
Qed.

Lemma BW_overshoots : forall f, (forall w, R C x y car w -> bsem f w) ->
  exists w, bsem f w /\ ~ R C x y car w.
Proof.
  intros f Hf. exists (vn (bmax f)). split; [|apply not_R_vn].
  apply (bw_witness f (bmax f) (le_n _)). apply Hf. apply R_un.
Qed.

(** W+ embeds in BW. *)
Fixpoint of_pb (g : pb C) : bw :=
  match g with
  | PTrue _ => BTrue
  | PFalse _ => BNot BTrue
  | PAt _ p => BAt p
  | PAnd _ a b => BAnd (of_pb a) (of_pb b)
  | POr _ a b => BOr (of_pb a) (of_pb b)
  end.

Lemma of_pb_sem : forall g w, bsem (of_pb g) w <-> psem C g w.
Proof.
  induction g as [| |p|a IHa b IHb|a IHa b IHb]; intros w; simpl; try tauto.
  - rewrite IHa, IHb. tauto.
  - rewrite IHa, IHb. tauto.
Qed.

Definition Mb (m : nat) : bw := of_pb (M C x y car m).

Lemma Mb_repair : forall m, repair C x y car (bsem (Mb m)).
Proof.
  intros m. destruct (M_repair C x y car m) as [HL HR]. split.
  - intros w Hw. apply of_pb_sem. apply HL. exact Hw.
  - intros u v Hu Hi. apply of_pb_sem. apply (HR u v); [apply of_pb_sem; exact Hu|exact Hi].
Qed.

Lemma Mb_excludes : forall w, ~ R C x y car w -> ~ bsem (Mb (S (length w))) w.
Proof. intros w HR H. apply of_pb_sem in H. exact (M_excludes C x y car w HR H). Qed.

(** Parts (c) and (d) of Theorem W for BW, closure reading. *)
Theorem no_least_BW : ~ exists f, repair C x y car (bsem f) /\
  forall g, repair C x y car (bsem g) -> forall w, bsem f w -> bsem g w.
Proof.
  intros [f [Hf Hleast]].
  destruct (BW_overshoots f) as [w [H1 H2]]; [apply (proj2 (R_least C x y car)); exact Hf|].
  apply (Mb_excludes w H2). apply (Hleast _ (Mb_repair _)). exact H1.
Qed.

Theorem no_minimal_BW : ~ exists f, repair C x y car (bsem f) /\
  forall g, repair C x y car (bsem g) -> (forall w, bsem g w -> bsem f w) ->
  forall w, bsem f w -> bsem g w.
Proof.
  intros [f [[HfL HfR] Hmin]].
  destruct (BW_overshoots f) as [w [H1 H2]];
    [apply (proj2 (R_least C x y car)); split; assumption|].
  assert (Hrep : repair C x y car (bsem (BAnd f (Mb (S (length w)))))).
  { destruct (Mb_repair (S (length w))) as [HML HMR]. split.
    - intros u Hu. split; [apply HfL, Hu|apply HML, Hu].
    - intros u v [Hu1 Hu2] Hi. split; [apply (HfR u); assumption|apply (HMR u); assumption]. }
  apply (Mb_excludes w H2).
  apply (Hmin _ Hrep (fun u Hu => proj1 Hu) w H1).
Qed.

(** The same under the one-shot reading. *)
Theorem no_least_BW1 : ~ exists f, repair1 C x y car (bsem f) /\
  forall g, repair1 C x y car (bsem g) -> forall w, bsem f w -> bsem g w.
Proof.
  intros [f [Hf Hleast]].
  destruct (BW_overshoots f) as [w [H1 H2]]; [apply (proj2 (R_least1 C x y car)); exact Hf|].
  apply (Mb_excludes w H2).
  apply (Hleast _ (repair_repair1 C x y car _ (Mb_repair _))). exact H1.
Qed.

Theorem no_minimal_BW1 : ~ exists f, repair1 C x y car (bsem f) /\
  forall g, repair1 C x y car (bsem g) -> (forall w, bsem g w -> bsem f w) ->
  forall w, bsem f w -> bsem g w.
Proof.
  intros [f [[HfL HfT] Hmin]].
  destruct (BW_overshoots f) as [w [H1 H2]];
    [apply (proj2 (R_least1 C x y car)); split; assumption|].
  assert (Hrep : repair1 C x y car (bsem (BAnd f (Mb (S (length w)))))).
  { destruct (Mb_repair (S (length w))) as [HML HMR]. split.
    - intros u Hu. split; [apply HfL, Hu|apply HML, Hu].
    - intros u v Hu Hi. split; [apply (HfT u); assumption|].
      apply (HMR u); [apply HML, Hu|exact Hi]. }
  apply (Mb_excludes w H2).
  apply (Hmin _ Hrep (fun u Hu => proj1 Hu) w H1).
Qed.

End BooleanW.
