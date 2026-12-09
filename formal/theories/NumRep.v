(** * NumRep.v -- finite representative sets for numeric comparisons and IPv4 ranges
    (certificate._representatives, added for numeric `lt/lte/gt/gte` and `cidr` items).

    Python (certificate._realizable, scalar profile, numeric/cidr members): a field's literals
    are realizable iff "missing", "null", or one of the texts from _representatives works.
    For numbers the representative VALUES are the bounds, (min bound - 1), (max bound + 1) and
    the midpoint of every pair of consecutive sorted bounds; for IPv4 ranges the representative
    ADDRESSES are 0, 2^32 - 1, every network address and every (broadcast + 1) below 2^32.

    Proved here (value level):
    - [num_reps_complete]  : every rational value has a representative with the same truth for
                             every comparison against every bound, for ANY representative set
                             with the four separation properties;
    - [python_num_reps_complete] : the Python point set (built from a strictly increasing
                             listing of the bounds) has those properties;
    - [ipv4_reps_complete] : every address in [0, 2^32) has a representative edge with the same
                             truth for every range [network, broadcast].
    NOT proved (text level, see README): that matcher._decimal / ipaddress.ip_address split
    texts into "decimal with value q", "IPv4 address n" and "neither" (every numeric and cidr
    member false, realized by the text "x"), and that _decimal_text(q) spells a text whose
    _decimal value is q (the Python code re-checks this and drops the point otherwise). *)

From Coq Require Import List Bool QArith ZArith Lia Sorting.Sorted.
Import ListNotations.

(** ** Numbers *)
Inductive cmp : Type := Lt | Le | Gt | Ge.

Definition cmp_holds (o : cmp) (q b : Q) : Prop :=
  match o with Lt => q < b | Le => q <= b | Gt => b < q | Ge => b <= q end.

Lemma same_side : forall q r b,
  (b < q /\ b < r) \/ (q < b /\ r < b) -> forall o, cmp_holds o q b <-> cmp_holds o r b.
Proof.
  intros q r b [[H1 H2]|[H1 H2]] [| | |]; simpl; split; intros H;
    try apply Qlt_le_weak; auto;
    try (exfalso; apply (Qlt_not_le _ _ H1); auto using Qlt_le_weak; fail);
    try (exfalso; apply (Qlt_not_le _ _ H2); auto using Qlt_le_weak; fail).
Qed.

Lemma same_value : forall q r b, q == r -> forall o, cmp_holds o q b <-> cmp_holds o r b.
Proof. intros q r b H [| | |]; simpl; rewrite H; tauto. Qed.

Lemma max_below : forall (q : Q) (l : list Q), (exists a, In a l /\ a < q) ->
  exists m, In m l /\ m < q /\ forall a, In a l -> a < q -> a <= m.
Proof.
  intros q. induction l as [|x l IH]; intros [a [Ha Hq]]; [destruct Ha|].
  destruct (existsb (fun a => if Qlt_le_dec a q then true else false) l) eqn:E.
  - apply existsb_exists in E. destruct E as [a' [Ha' Ea']].
    destruct (Qlt_le_dec a' q) as [Hlt|]; [|discriminate].
    destruct (IH (ex_intro _ a' (conj Ha' Hlt))) as [m [Hm [Hmq Hmax]]].
    destruct (Qlt_le_dec x q) as [Hx|Hx].
    + destruct (Qlt_le_dec m x) as [Hmx|Hxm].
      * exists x. split; [left; auto|split; auto].
        intros c [<-|Hc] Hcq; [apply Qle_refl|]. apply Qle_trans with m; auto using Qlt_le_weak.
      * exists m. split; [right; auto|split; auto].
        intros c [<-|Hc] Hcq; auto.
    + exists m. split; [right; auto|split; auto].
      intros c [<-|Hc] Hcq; auto. exfalso. apply (Qlt_not_le _ _ Hcq Hx).
  - exists x. destruct Ha as [<-|Ha].
    + split; [left; auto|split; auto].
      intros c [<-|Hc] Hcq; [apply Qle_refl|]. exfalso.
      assert (existsb (fun a => if Qlt_le_dec a q then true else false) l = true); [|congruence].
      apply existsb_exists. exists c. split; auto. destruct (Qlt_le_dec c q); auto.
      exfalso. apply (Qlt_not_le _ _ Hcq); auto.
    + exfalso. assert (existsb (fun a => if Qlt_le_dec a q then true else false) l = true); [|congruence].
      apply existsb_exists. exists a. split; auto. destruct (Qlt_le_dec a q); auto.
      exfalso. apply (Qlt_not_le _ _ Hq); auto.
Qed.

Lemma min_above : forall (q : Q) (l : list Q), (exists a, In a l /\ q < a) ->
  exists m, In m l /\ q < m /\ forall a, In a l -> q < a -> m <= a.
Proof.
  intros q l H.
  destruct (max_below (- q) (map Qopp l)) as [m [Hm [Hmq Hmax]]].
  { destruct H as [a [Ha Hqa]]. exists (- a). split; [apply in_map; auto|].
    apply Qopp_lt_compat. exact Hqa. }
  apply in_map_iff in Hm. destruct Hm as [m' [<- Hm']].
  exists m'. split; auto. split.
  - apply Qopp_lt_compat in Hmq. rewrite !Qopp_involutive in Hmq. exact Hmq.
  - intros a Ha Hqa. assert (Hle : - a <= - m').
    { apply Hmax; [apply in_map; auto|]. apply Qopp_lt_compat. exact Hqa. }
    apply Qopp_le_compat in Hle. rewrite !Qopp_involutive in Hle. exact Hle.
Qed.

Section NumReps.

Variable B : list Q.          (* the bounds of the numeric members of the literals *)
Variable R : list Q.          (* representative values *)

Definition below_all (r : Q) : Prop := forall b, In b B -> r < b.
Definition above_all (r : Q) : Prop := forall b, In b B -> b < r.
Definition consecutive (l : list Q) (a b : Q) : Prop :=
  In a l /\ In b l /\ a < b /\ forall c, In c l -> ~ (a < c /\ c < b).

Hypothesis R_bounds : forall b, In b B -> In b R.
Hypothesis R_below : exists r, In r R /\ below_all r.
Hypothesis R_above : exists r, In r R /\ above_all r.
Hypothesis R_between : forall a b, consecutive B a b -> exists r, In r R /\ a < r /\ r < b.

Theorem num_reps_complete : forall q,
  exists r, In r R /\ forall o b, In b B -> (cmp_holds o q b <-> cmp_holds o r b).
Proof.
  intros q.
  destruct (existsb (fun b => Qeq_bool q b) B) eqn:Eeq.
  { apply existsb_exists in Eeq. destruct Eeq as [b0 [Hb0 Hq]]. apply Qeq_bool_iff in Hq.
    exists b0. split; auto. intros o b _. apply same_value. exact Hq. }
  assert (Hne : forall b, In b B -> ~ q == b).
  { intros b Hb Hq. assert (existsb (fun b => Qeq_bool q b) B = true); [|congruence].
    apply existsb_exists. exists b. split; auto. apply Qeq_bool_iff. exact Hq. }
  assert (Hside : forall b, In b B -> b < q \/ q < b).
  { intros b Hb. destruct (Q_dec b q) as [[H|H]|H]; auto. exfalso. apply (Hne b Hb). symmetry. exact H. }
  destruct (existsb (fun b => if Qlt_le_dec b q then true else false) B) eqn:Elo.
  - destruct (existsb (fun b => if Qlt_le_dec q b then true else false) B) eqn:Ehi.
    + (* strictly between two bounds *)
      apply existsb_exists in Elo. destruct Elo as [a0 [Ha0 Ea0]].
      destruct (Qlt_le_dec a0 q) as [Ha0q|]; [|discriminate].
      apply existsb_exists in Ehi. destruct Ehi as [c0 [Hc0 Ec0]].
      destruct (Qlt_le_dec q c0) as [Hqc0|]; [|discriminate].
      destruct (max_below q B (ex_intro _ a0 (conj Ha0 Ha0q))) as [lo [Hlo [Hloq Hlomax]]].
      destruct (min_above q B (ex_intro _ c0 (conj Hc0 Hqc0))) as [hi [Hhi [Hqhi Hhimin]]].
      destruct (R_between lo hi) as [r [Hr [Hlor Hrhi]]].
      { split; [auto|split; [auto|split]].
        - apply Qlt_trans with q; auto.
        - intros c Hc [H1 H2]. destruct (Hside c Hc) as [Hcq|Hqc].
          + apply (Qlt_not_le _ _ H1). apply Hlomax; auto.
          + apply (Qlt_not_le _ _ H2). apply Hhimin; auto. }
      exists r. split; auto. intros o b Hb. apply same_side.
      destruct (Hside b Hb) as [Hbq|Hqb].
      * left. split; auto. apply Qle_lt_trans with lo; auto.
      * right. split; auto. apply Qlt_le_trans with hi; auto.
    + (* above every bound *)
      destruct R_above as [r [Hr Habove]]. exists r. split; auto.
      intros o b Hb. apply same_side. left. split; [|apply Habove; auto].
      destruct (Hside b Hb) as [H|H]; auto. exfalso.
      assert (existsb (fun b => if Qlt_le_dec q b then true else false) B = true); [|congruence].
      apply existsb_exists. exists b. split; auto. destruct (Qlt_le_dec q b); auto.
      exfalso. apply (Qlt_not_le _ _ H); auto.
  - (* below every bound *)
    destruct R_below as [r [Hr Hbelow]]. exists r. split; auto.
    intros o b Hb. apply same_side. right. split; [|apply Hbelow; auto].
    destruct (Hside b Hb) as [H|H]; auto. exfalso.
    assert (existsb (fun b => if Qlt_le_dec b q then true else false) B = true); [|congruence].
    apply existsb_exists. exists b. split; auto. destruct (Qlt_le_dec b q); auto.
    exfalso. apply (Qlt_not_le _ _ H); auto.
Qed.

End NumReps.

(** *** The Python point set
<<  bounds = sorted({Fraction(m[2]) for m in members if m[0] == "num"})
    points = set(bounds)
    points.update((bounds[0] - 1, bounds[-1] + 1))
    points.update((a + b) / 2 for a, b in zip(bounds, bounds[1:])) >> *)
Definition python_points (S : list Q) : list Q :=
  match S with
  | [] => []
  | x :: _ => S ++ [x - 1; last S x + 1] ++ map (fun ab => (fst ab + snd ab) / 2) (combine S (tl S))
  end.

Lemma consecutive_combine : forall S a b,
  StronglySorted Qlt S -> consecutive S a b -> In (a, b) (combine S (tl S)).
Proof.
  induction S as [|x S IH]; intros a b Hs [Ha [Hb [Hab Hnb]]]; [destruct Ha|].
  inversion Hs as [|x' S' Hs' Hfx]; subst. rewrite Forall_forall in Hfx.
  destruct S as [|y S].
  { destruct Ha as [<-|[]]. destruct Hb as [<-|[]]. exfalso. apply (Qlt_irrefl _ Hab). }
  simpl. destruct Ha as [<-|Ha].
  - destruct Hb as [<-|Hb]; [exfalso; apply (Qlt_irrefl _ Hab)|].
    left. destruct Hb as [<-|Hb]; [reflexivity|].
    exfalso. inversion Hs' as [|y' S'' Hs'' Hfy]; subst. rewrite Forall_forall in Hfy.
    apply (Hnb y); [right; left; auto|]. split; [apply Hfx; left; auto|apply Hfy; auto].
  - right. destruct Hb as [<-|Hb].
    + exfalso. apply (Qlt_irrefl a). apply Qlt_trans with x; auto.
    + apply (IH a b Hs'). split; [auto|split; [auto|split; [auto|]]].
      intros c Hc. apply Hnb. right. auto.
Qed.

Lemma last_in : forall (S : list Q) d, S <> [] -> In (last S d) S.
Proof.
  induction S as [|x S IH]; intros d H; [congruence|].
  destruct S as [|y S]; [left; reflexivity|]. right. apply IH. discriminate.
Qed.

Lemma sorted_last_max : forall S x d, StronglySorted Qlt (x :: S) ->
  forall b, In b (x :: S) -> b <= last (x :: S) d.
Proof.
  induction S as [|y S IH]; intros x d Hs b Hb.
  - destruct Hb as [<-|[]]. apply Qle_refl.
  - inversion Hs as [|x' S' Hs' Hfx]; subst. rewrite Forall_forall in Hfx.
    change (last (x :: y :: S) d) with (last (y :: S) d).
    destruct Hb as [<-|Hb].
    + apply Qle_trans with y; [apply Qlt_le_weak; apply Hfx; left; auto|].
      apply IH; auto. left; auto.
    + apply IH; auto.
Qed.

Theorem python_num_reps_complete : forall (B S : list Q),
  StronglySorted Qlt S -> (forall b, In b B <-> In b S) -> B <> [] ->
  forall q, exists r, In r (python_points S) /\
    forall o b, In b B -> (cmp_holds o q b <-> cmp_holds o r b).
Proof.
  intros B S Hs HBS HB q.
  destruct S as [|x S'] eqn:ES.
  { exfalso. destruct B as [|b B']; [congruence|]. apply (proj1 (HBS b)). left; auto. }
  rewrite <- ES in *.
  apply (num_reps_complete B (python_points S)).
  - intros b Hb. rewrite ES. unfold python_points. apply in_or_app. left. apply HBS in Hb. rewrite ES in Hb. exact Hb.
  - exists (x - 1). split.
    + rewrite ES. unfold python_points. apply in_or_app. right. left. reflexivity.
    + intros b Hb. apply HBS in Hb. rewrite ES in Hb.
      apply Qlt_le_trans with x.
      * rewrite <- (Qplus_0_r x) at 2. unfold Qminus. apply Qplus_lt_r. reflexivity.
      * destruct Hb as [<-|Hb]; [apply Qle_refl|]. rewrite ES in Hs.
        inversion Hs as [|x' S'' _ Hfx]; subst. rewrite Forall_forall in Hfx.
        apply Qlt_le_weak. apply Hfx. exact Hb.
  - exists (last S x + 1). split.
    + rewrite ES. unfold python_points. apply in_or_app. right. right. left. rewrite <- ES. reflexivity.
    + intros b Hb. apply HBS in Hb. rewrite ES in Hb, Hs |- *.
      apply Qle_lt_trans with (last (x :: S') x).
      * apply sorted_last_max; auto.
      * rewrite <- (Qplus_0_r (last (x :: S') x)) at 1. apply Qplus_lt_r. reflexivity.
  - intros a b [Ha [Hb [Hab Hnb]]].
    exists ((a + b) / 2). split.
    + rewrite ES. unfold python_points. apply in_or_app. right. right. right. rewrite <- ES.
      apply (in_map (fun ab => (fst ab + snd ab) / 2) _ (a, b)).
      apply consecutive_combine; auto.
      split; [apply HBS; auto|split; [apply HBS; auto|split; auto]].
      intros c Hc. apply Hnb. apply HBS. exact Hc.
    + split.
      * apply Qlt_shift_div_l; [reflexivity|]. setoid_replace (a * 2) with (a + a) by ring.
        apply Qplus_lt_r. exact Hab.
      * apply Qlt_shift_div_r; [reflexivity|]. setoid_replace (b * 2) with (b + b) by ring.
        apply Qplus_lt_l. exact Hab.
Qed.

(** ** IPv4 ranges *)
Section IPv4.
Open Scope Z_scope.

Definition N32 : Z := 2 ^ 32.

Variable M : list (Z * Z).     (* (network address, broadcast address) of each cidr member *)
Variable E : list Z.           (* representative edges *)
Hypothesis E0 : In 0 E.
Hypothesis E_lo : forall lo hi, In (lo, hi) M -> In lo E.
Hypothesis E_hi : forall lo hi, In (lo, hi) M -> hi + 1 < N32 -> In (hi + 1) E.

Lemma zmax_below : forall (x : Z) (l : list Z), (exists a, In a l /\ a <= x) ->
  exists m, In m l /\ m <= x /\ forall a, In a l -> a <= x -> a <= m.
Proof.
  intros x. induction l as [|y l IH]; intros [a [Ha Hax]]; [destruct Ha|].
  destruct (existsb (fun a => Z.leb a x) l) eqn:E1.
  - apply existsb_exists in E1. destruct E1 as [a' [Ha' Ea']]. apply Z.leb_le in Ea'.
    destruct (IH (ex_intro _ a' (conj Ha' Ea'))) as [m [Hm [Hmx Hmax]]].
    destruct (Z.le_gt_cases y x) as [Hy|Hy].
    + exists (Z.max y m). split; [destruct (Z.max_spec y m) as [[_ ->]|[_ ->]]; [right|left]; auto|].
      split; [lia|]. intros c [<-|Hc] Hcx; [lia|]. specialize (Hmax c Hc Hcx). lia.
    + exists m. split; [right; auto|split; auto]. intros c [<-|Hc] Hcx; [lia|auto].
  - exists y. destruct Ha as [<-|Ha].
    + split; [left; auto|split; auto]. intros c [<-|Hc] Hcx; [lia|]. exfalso.
      assert (existsb (fun a => Z.leb a x) l = true); [|congruence].
      apply existsb_exists. exists c. split; auto. apply Z.leb_le. exact Hcx.
    + exfalso. assert (existsb (fun a => Z.leb a x) l = true); [|congruence].
      apply existsb_exists. exists a. split; auto. apply Z.leb_le. exact Hax.
Qed.

Theorem ipv4_reps_complete : forall x, 0 <= x < N32 ->
  exists e, In e E /\ forall lo hi, In (lo, hi) M -> (lo <= x <= hi <-> lo <= e <= hi).
Proof.
  intros x Hx.
  destruct (zmax_below x E (ex_intro _ 0 (conj E0 (proj1 Hx)))) as [e [He [Hex Hmax]]].
  exists e. split; auto. intros lo hi Hm. split.
  - intros [H1 H2]. split; [apply Hmax; auto; apply (E_lo lo hi Hm)|lia].
  - intros [H1 H2]. split; [lia|].
    destruct (Z.le_gt_cases x hi) as [H|H]; auto. exfalso.
    assert (Hin : In (hi + 1) E) by (apply (E_hi lo hi Hm); lia).
    specialize (Hmax (hi + 1) Hin ltac:(lia)). lia.
Qed.

End IPv4.

(** The Python edge set:
<<  edges = {0, 2 ** 32 - 1}
    for m in members: edges.update(x for x in (m[1], m[2] + 1) if 0 <= x < 2 ** 32) >> *)
Definition python_edges (M : list (Z * Z)) : list Z :=
  (0 :: (N32 - 1) :: flat_map (fun m => filter (fun x => (0 <=? x) && (x <? N32)) [fst m; snd m + 1]) M)%Z.

Theorem python_ipv4_reps_complete : forall (M : list (Z * Z)),
  (forall lo hi, In (lo, hi) M -> 0 <= lo <= hi /\ hi < N32)%Z ->
  forall x, (0 <= x < N32)%Z ->
  exists e, In e (python_edges M) /\ forall lo hi, In (lo, hi) M -> (lo <= x <= hi <-> lo <= e <= hi)%Z.
Proof.
  intros M Hrange x Hx.
  assert (Hcand : forall lo hi y, In (lo, hi) M -> y = lo \/ y = (hi + 1)%Z -> (0 <= y < N32)%Z ->
                  In y (python_edges M)).
  { intros lo hi y Hm Hy Hr. right. right. apply in_flat_map. exists (lo, hi). split; auto.
    apply filter_In. split.
    - simpl. destruct Hy as [->| ->]; auto.
    - apply andb_true_iff. split; [apply Z.leb_le|apply Z.ltb_lt]; lia. }
  apply (ipv4_reps_complete M (python_edges M)); auto.
  - left. reflexivity.
  - intros lo hi Hm. specialize (Hrange lo hi Hm). apply (Hcand lo hi lo); auto. unfold N32 in *. lia.
  - intros lo hi Hm Hlt. specialize (Hrange lo hi Hm). apply (Hcand lo hi (hi + 1)%Z); auto. lia.
Qed.
