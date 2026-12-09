(* Account B, D7 item X6 (second part): completeness of stage certificates, and with
   InclComplete.v the full certificate completeness T20 for chain, robust, repair and least claims.

   FORMAL_CONTRACT §3.4 (paper): "stage: the forward-bisimulation quotient of the live product is
   a valid (B, μ, D)." Here a simpler witness is used: the full product of A and T over a finite
   universe of configurations, with an injective state code, μ total on the universe and D empty.
   No quotient and no liveness computation are needed. The proof also mechanises the completeness
   of [incl_iv]: its fuel S (S hi - lo) suffices for the interval walk of [cov].

   Compile (single files, against an unmodified copy of formal/theories/Pcc.v):
     coqc -R theories RuleProof theories/Pcc.v
     coqc -R theories RuleProof theories/InclComplete.v
     coqc -R theories RuleProof theories/StageComplete.v *)

From Coq Require Import List Bool Arith Lia.
From RuleProof Require Import Pcc InclComplete.
Import ListNotations.

(* ------------------------------------------------------------------ class sets: completeness *)

Lemma find_iv_complete : forall x U, memi x U = true -> exists h, find_iv x U = Some h /\ x <= h.
Proof.
  intros x U. induction U as [|[l h] U IH]; intros H; [discriminate|]. simpl.
  unfold memi in H. simpl in H. destruct ((l <=? x) && (x <=? h)) eqn:E.
  - exists h. split; auto. apply andb_true_iff in E. destruct E as [_ E]. apply Nat.leb_le. auto.
  - simpl in H. apply IH. exact H.
Qed.

Lemma cov_complete : forall fuel lo hi U, S hi - lo < fuel ->
  (forall x, lo <= x <= hi -> memi x U = true) -> cov fuel lo hi U = true.
Proof.
  induction fuel as [|f IH]; intros lo hi U Hf Hc; [lia|]. simpl.
  destruct (hi <? lo) eqn:E; auto. apply Nat.ltb_ge in E.
  destruct (find_iv_complete lo U (Hc lo (conj (le_n lo) E))) as [h [Hh Hle]]. rewrite Hh.
  apply IH; [lia|]. intros x Hx. apply Hc. lia.
Qed.

Lemma incl_iv_complete : forall I U, (forall x, memi x I = true -> memi x U = true) ->
  incl_iv I U = true.
Proof.
  intros I U H. unfold incl_iv. apply forallb_forall. intros [lo hi] Hin. cbn [fst snd].
  apply cov_complete; [lia|]. intros x Hx. apply H. apply memi_true. exists lo, hi. auto.
Qed.

Lemma memi_flat_map_in : forall A (f : A -> iv) l e x, In e l -> memi x (f e) = true ->
  memi x (flat_map f l) = true.
Proof.
  intros A f l. induction l as [|a l IH]; intros e x Hin Hx; [destruct Hin|]. simpl.
  rewrite memi_app. apply orb_true_iff. destruct Hin as [E|Hin]; [subst; auto | right; eauto].
Qed.

(* ------------------------------------------------------------------ the universe *)

Definition ttargets (T : sft) : list nat := map (fun e => snd (snd e)) (tes T).
Definition tstates (T : sft) : list nat := tinit T ++ ttargets T.

Lemma ttarget_in : forall T t g t', In (t, (g, t')) (tes T) -> In t' (ttargets T).
Proof. intros T t g t' H. unfold ttargets. apply in_map_iff. exists (t, (g, t')). split; auto. Qed.

Lemma in_list_max : forall x l, In x l -> x <= list_max l.
Proof.
  intros x l H. assert (Hf : Forall (fun k => k <= list_max l) l) by (apply list_max_le; lia).
  rewrite Forall_forall in Hf. auto.
Qed.

Section Product.
Variable A : nfa.
Variable T : sft.

Definition am := group (nes A).
Definition tm := group (tes T).
Definition UC : list (nat * nat) := list_prod (states A) (tstates T).
Definition M := S (list_max (tstates T)).
Definition code (c : nat * nat) : nat := fst c * M + snd c.

Lemma snd_lt : forall c, In c UC -> snd c < M.
Proof.
  intros [a t] H. unfold UC in H. apply in_prod_iff in H. destruct H as [_ H].
  unfold M. simpl. pose proof (in_list_max _ _ H). lia.
Qed.

Lemma code_inj : forall c1 c2, In c1 UC -> In c2 UC -> code c1 = code c2 -> c1 = c2.
Proof.
  intros [a1 t1] [a2 t2] H1 H2 E. pose proof (snd_lt _ H1) as L1. pose proof (snd_lt _ H2) as L2.
  simpl in L1, L2. unfold code in E. simpl in E.
  assert (HM : M <> 0) by (unfold M; lia).
  assert (Ea : a1 = a2).
  { assert (D1 : (a1 * M + t1) / M = a1)
      by (rewrite Nat.div_add_l by auto; rewrite Nat.div_small by auto; lia).
    assert (D2 : (a2 * M + t2) / M = a2)
      by (rewrite Nat.div_add_l by auto; rewrite Nat.div_small by auto; lia).
    rewrite <- D1, <- D2, E. reflexivity. }
  subst. f_equal. lia.
Qed.

Lemma moves_targets : forall c d c', In (d, c') (moves am tm c) ->
  (fst c' = fst c \/ In (fst c') (targets A)) /\ (snd c' = snd c \/ In (snd c') (ttargets T)).
Proof.
  intros [a t] d c' Hin. unfold moves in Hin. cbn [fst snd] in Hin.
  apply in_app_or in Hin. destruct Hin as [Hin|Hin].
  - apply in_flat_map in Hin. destruct Hin as [[[X|] a'] [Hg Hin]]; [contradiction|].
    destruct Hin as [Hin|[]]. inversion Hin; subst. unfold am in Hg.
    apply (group_spec _ (nes A)) in Hg. simpl. split; [right; eapply target_in; eauto | auto].
  - apply in_flat_map in Hin. destruct Hin as [[[[G|] o] t'] [Hg Hin]]; unfold tm in Hg;
      apply (group_spec _ (tes T)) in Hg.
    + apply in_flat_map in Hin. destruct Hin as [[[X|] a'] [Ha Hin]]; [|contradiction].
      unfold am in Ha. apply (group_spec _ (nes A)) in Ha.
      destruct (nonempty (inter G X)); [|contradiction].
      destruct o; destruct Hin as [Hin|[]]; inversion Hin; subst; simpl;
        (split; [right; eapply target_in; eauto | right; eapply ttarget_in; eauto]).
    + destruct o; destruct Hin as [Hin|[]]; inversion Hin; subst; simpl;
        (split; [auto | right; eapply ttarget_in; eauto]).
Qed.

Lemma moves_UC : forall c d c', In c UC -> In (d, c') (moves am tm c) -> In c' UC.
Proof.
  intros [a t] d [a' t'] Hc Hm. destruct (moves_targets _ _ _ Hm) as [H1 H2]. simpl in H1, H2.
  unfold UC in *. apply in_prod_iff in Hc. destruct Hc as [Ha Ht]. apply in_prod_iff. split.
  - destruct H1 as [E|E]; [subst; auto | unfold states; apply in_or_app; auto].
  - destruct H2 as [E|E]; [subst; auto | unfold tstates; apply in_or_app; auto].
Qed.

Definition finpairs := filter (fun c => inset (mkset (nfin A)) (fst c) && inset (mkset (tfin T)) (snd c)) UC.
Definition bedges : list (nat * (option iv * nat)) :=
  flat_map (fun c => map (fun dc => (code c, (fst dc, code (snd dc)))) (moves am tm c)) UC.
Definition Bp : nfa := mknfa (map code (list_prod (ninit A) (tinit T))) (map code finpairs) bedges.
Definition mul : list (nat * (nat * nat)) := map (fun c => (fst c, (snd c, code c))) UC.

Lemma assoc_some : forall t l r, In (t, r) l -> exists r', assoc t l = Some r'.
Proof.
  intros t l. induction l as [|[t' r'] l IH]; intros r H; [destruct H|]. simpl.
  destruct (t =? t') eqn:E; [eauto|]. destruct H as [H|H].
  - inversion H. subst. rewrite Nat.eqb_refl in E. discriminate.
  - eauto.
Qed.

Lemma mu_UC : forall c, In c UC -> mu (group mul) c = Some (code c).
Proof.
  intros [a t] Hc. unfold mu. cbn [fst snd].
  assert (Hin : In (t, code (a, t)) (get (group mul) a)).
  { apply (group_spec _ mul). unfold mul. apply in_map_iff. exists (a, t). auto. }
  destruct (assoc_some _ _ _ Hin) as [r Hr]. rewrite Hr. pose proof (assoc_in _ _ _ Hr) as H.
  apply (group_spec _ mul) in H. unfold mul in H. apply in_map_iff in H.
  destruct H as [[a' t'] [E Hc']]. simpl in E. inversion E. subst. auto.
Qed.

Lemma mueq_UC : forall c, In c UC -> mueq (group mul) c (code c) = true.
Proof. intros c Hc. unfold mueq. rewrite (mu_UC c Hc). apply Nat.eqb_refl. Qed.

Lemma init_UC : forall a0 t0, In a0 (ninit A) -> In t0 (tinit T) -> In (a0, t0) UC.
Proof.
  intros a0 t0 Ha Ht. unfold UC. apply in_prod; [unfold states | unfold tstates]; apply in_or_app; auto.
Qed.

Lemma bedge_inv : forall c l r2, In c UC -> In (code c, (l, r2)) bedges ->
  exists c2, In (l, c2) (moves am tm c) /\ r2 = code c2.
Proof.
  intros c l r2 Hc H. unfold bedges in H. apply in_flat_map in H. destruct H as [c' [Hc' H]].
  apply in_map_iff in H. destruct H as [[d c2] [E Hm]]. simpl in E. inversion E.
  apply code_inj in H0; auto. subst. eauto.
Qed.

Lemma bedge_of : forall c d c2, In c UC -> In (d, c2) (moves am tm c) ->
  In (d, code c2) (get (group (nes Bp)) (code c)).
Proof.
  intros c d c2 Hc Hm. apply (group_spec _ (nes Bp)). simpl. unfold bedges. apply in_flat_map.
  exists c. split; auto. apply in_map_iff. exists (d, c2). auto.
Qed.

Theorem product_stage_ok : check_stage A T Bp mul [] = true.
Proof.
  unfold check_stage. cbv zeta. fold am tm.
  repeat (apply andb_true_iff; split).
  - reflexivity.
  - apply forallb_forall. intros a0 Ha0. apply forallb_forall. intros t0 Ht0.
    rewrite (mu_UC _ (init_UC _ _ Ha0 Ht0)). apply inset_spec. simpl. apply in_map. apply in_prod; auto.
  - apply forallb_forall. intros r0 Hr0. simpl in Hr0. apply in_map_iff in Hr0.
    destruct Hr0 as [[a0 t0] [E Hp]]. subst. apply in_prod_iff in Hp. destruct Hp as [Ha0 Ht0].
    apply existsb_exists. exists a0. split; auto. apply existsb_exists. exists t0. split; auto.
    apply mueq_UC. apply init_UC; auto.
  - apply forallb_forall. intros e He. unfold mul in He. apply in_map_iff in He.
    destruct He as [c [E Hc]]. subst e. cbn [fst snd]. replace (fst c, snd c) with c by (destruct c; auto).
    rewrite (mu_UC c Hc). unfold check_conf. repeat (apply andb_true_iff; split).
    + (* acceptance agrees *)
      apply Bool.eqb_true_iff.
      destruct (inset (mkset (nfin A)) (fst c) && inset (mkset (tfin T)) (snd c)) eqn:F.
      * symmetry. apply inset_spec. simpl. apply in_map. unfold finpairs. apply filter_In. auto.
      * destruct (inset (mkset (nfin Bp)) (code c)) eqn:G; auto. apply inset_spec in G. simpl in G.
        apply in_map_iff in G. destruct G as [c' [Ec Hc']]. unfold finpairs in Hc'.
        apply filter_In in Hc'. destruct Hc' as [Hc' Fc']. apply code_inj in Ec; auto. subst.
        rewrite Fc' in F. discriminate.
    + (* every move is matched by a B-edge *)
      apply forallb_forall. intros [d c2] Hm. pose proof (moves_UC _ _ _ Hc Hm) as Hc2.
      rewrite (mu_UC c2 Hc2). destruct d as [J|].
      * apply incl_iv_complete. intros x Hx. unfold bunion.
        apply (memi_flat_map_in _ _ _ (Some J, code c2)); [apply bedge_of; auto|].
        simpl. rewrite Nat.eqb_refl. auto.
      * unfold beps. apply existsb_exists. exists (None, code c2). split; [apply bedge_of; auto|].
        apply Nat.eqb_refl.
    + (* every B-edge is matched by moves *)
      apply forallb_forall. intros [l r2] Hg. apply (group_spec _ (nes Bp)) in Hg. simpl in Hg.
      destruct (bedge_inv _ _ _ Hc Hg) as [c2 [Hm E]]. subst r2.
      pose proof (moves_UC _ _ _ Hc Hm) as Hc2. destruct l as [L|].
      * apply incl_iv_complete. intros x Hx. unfold munion.
        apply (memi_flat_map_in _ _ _ (Some L, c2)); auto. simpl. rewrite (mueq_UC c2 Hc2). auto.
      * unfold meps. apply existsb_exists. exists (None, c2). split; auto. apply mueq_UC. auto.
Qed.

End Product.

(* ------------------------------------------------------------------ T20, mechanised *)

Theorem stage_complete : forall A T, exists B mul dead, check_stage A T B mul dead = true.
Proof. intros A T. exists (Bp A T), (mul A T), []. apply product_stage_ok. Qed.

Theorem chain_complete : forall Ts A, exists sts, map st_t sts = Ts /\ check_chain A sts = true.
Proof.
  induction Ts as [|T Ts IH]; intros A; [exists []; auto|].
  destruct (stage_complete A T) as [B [mu0 [dead H]]]. destruct (IH B) as [sts [E Hc]].
  exists (mkstage T B mu0 dead :: sts). simpl. rewrite E, H, Hc. auto.
Qed.

Lemma last_lang : forall A sts, check_chain A sts = true ->
  forall u, lang (last_nfa A sts) u <-> chain_img (map st_t sts) (lang A) u.
Proof. intros. apply chain_ok. auto. Qed.

Theorem robust_complete : forall A Ts, (forall u, chain_img Ts (lang A) u -> lang A u) ->
  exists sts inv, map st_t sts = Ts /\ check_robust A sts inv = true.
Proof.
  intros A Ts H. destruct (chain_complete Ts A) as [sts [E Hc]].
  destruct (incl_complete (last_nfa A sts) A) as [inv Hi].
  { intros u Hu. apply H. rewrite <- E. apply (last_lang _ _ Hc). auto. }
  exists sts, inv. split; auto. unfold check_robust. rewrite Hc, Hi. auto.
Qed.

Theorem repair_complete : forall A H Ts,
  (forall w, lang A w -> lang H w) -> (forall u, chain_img Ts (lang A) u -> lang H u) ->
  exists sts inv1 inv3, map st_t sts = Ts /\ check_repair A H sts inv1 inv3 = true.
Proof.
  intros A H Ts H1 H3. destruct (chain_complete Ts A) as [sts [E Hc]].
  destruct (incl_complete A H H1) as [inv1 Hi1].
  destruct (incl_complete (last_nfa A sts) H) as [inv3 Hi3].
  { intros u Hu. apply H3. rewrite <- E. apply (last_lang _ _ Hc). auto. }
  exists sts, inv1, inv3. split; auto. unfold check_repair. rewrite Hc, Hi1, Hi3. auto.
Qed.

Theorem least_complete : forall A H Ts,
  (forall u, lang H u <-> lang A u \/ chain_img Ts (lang A) u) ->
  exists sts inv1 inv3 inv5, map st_t sts = Ts /\ check_least A H sts inv1 inv3 inv5 = true.
Proof.
  intros A H Ts Heq.
  destruct (repair_complete A H Ts) as [sts [inv1 [inv3 [E Hr]]]];
    [intros w Hw; apply Heq; auto | intros u Hu; apply Heq; auto|].
  assert (Hc : check_chain A sts = true).
  { unfold check_repair in Hr. apply andb_true_iff in Hr. destruct Hr as [Hr _].
    apply andb_true_iff in Hr. destruct Hr. auto. }
  destruct (incl_complete H (union_nfa A (last_nfa A sts))) as [inv5 Hi5].
  { intros u Hu. apply union_lang. apply Heq in Hu. destruct Hu as [Hu|Hu]; [left; auto|].
    right. apply (last_lang _ _ Hc). rewrite E. auto. }
  exists sts, inv1, inv3, inv5. split; auto. unfold check_least. rewrite Hr, Hi5. auto.
Qed.
