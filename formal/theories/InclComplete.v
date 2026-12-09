(* Account B, D7 item X6: completeness of the inclusion-certificate format of Pcc.v.

   FORMAL_CONTRACT §3.4 ("Completeness of the certificate formats (paper)") argues on paper:
     "incl: when L(S) ⊆ L(T), the set of reachable pairs (q, ε-closed subset reached) is an
      invariant. ... The checker's fuel, |edges| + 1, bounds the length of shortest ε-paths, so
      the checker's closure is exact."
   This file mechanises both sentences against the unmodified Pcc.v:
   - [eclose_closed], [eclose_exact]: with fuel S (length (nes B)), [eclose] returns a list that
     contains its input and is closed under ε-edges; with [eclose_sound] (Pcc.v) it is exactly the
     ε-closure of its input, as a set.
   - [incl_complete]: if every word of Sa is a word of Tb, some invariant [inv] makes
     [check_incl Sa Tb inv = true]. The invariant is built constructively: a fixpoint iteration
     over pairs (state of Sa, bit vector over the states of Tb), stopped by a pigeonhole bound.
   - [check_incl_iff]: with [incl_ok] (Pcc.v), inclusion holds iff some certificate is accepted.
   Nothing is said about certificate size (the contract's own caveat), and nothing about PCC 2
   (character-level) certificates.

   Compile (single file, against an unmodified copy of formal/theories/Pcc.v):
     coqc -R theories RuleProof theories/Pcc.v
     coqc -R theories RuleProof InclComplete.v *)

From Coq Require Import List Bool Arith Lia.
From RuleProof Require Import Pcc.
Import ListNotations.

(* ------------------------------------------------------------------ generic list lemmas *)

Lemma filter_length_le' : forall A (p : A -> bool) l, length (filter p l) <= length l.
Proof. intros A p l. induction l as [|a l IH]; simpl; [lia|]. destruct (p a); simpl; lia. Qed.

Lemma filter_length_mono : forall A (p1 p2 : A -> bool) l,
  (forall x, In x l -> p2 x = true -> p1 x = true) ->
  length (filter p2 l) <= length (filter p1 l).
Proof.
  intros A p1 p2 l. induction l as [|a l IH]; intros H; simpl; [lia|].
  assert (IH' : length (filter p2 l) <= length (filter p1 l))
    by (apply IH; intros x Hx; apply H; simpl; auto).
  destruct (p2 a) eqn:E2.
  - rewrite (H a (or_introl eq_refl) E2). simpl. lia.
  - destruct (p1 a); simpl; lia.
Qed.

Lemma filter_length_lt : forall A (p1 p2 : A -> bool) l,
  (forall x, In x l -> p2 x = true -> p1 x = true) ->
  (exists x, In x l /\ p1 x = true /\ p2 x = false) ->
  length (filter p2 l) < length (filter p1 l).
Proof.
  intros A p1 p2 l. induction l as [|a l IH]; intros H [x [Hx [H1 H2]]]; [destruct Hx|].
  assert (Hle : length (filter p2 l) <= length (filter p1 l))
    by (apply filter_length_mono; intros y Hy; apply H; simpl; auto).
  destruct Hx as [Hx|Hx].
  - subst. simpl. rewrite H1, H2. simpl. lia.
  - assert (Hlt : length (filter p2 l) < length (filter p1 l))
      by (apply IH; [intros y Hy; apply H; simpl; auto | exists x; auto]).
    simpl. destruct (p2 a) eqn:E2.
    + rewrite (H a (or_introl eq_refl) E2). simpl. lia.
    + destruct (p1 a); simpl; lia.
Qed.

Lemma forallb_false : forall A (f : A -> bool) l, forallb f l = false -> exists x, In x l /\ f x = false.
Proof.
  intros A f l. induction l as [|a l IH]; simpl; intros H; [discriminate|].
  destruct (f a) eqn:E; simpl in H.
  - destruct (IH H) as [x [Hx Hf]]. exists x. auto.
  - exists a. auto.
Qed.

Lemma subset_complete : forall a b, (forall x, In x a -> In x b) -> subset a b = true.
Proof. intros a b H. unfold subset. apply forallb_forall. intros x Hx. apply mem_spec. auto. Qed.

Lemma expand_memi : forall x I, In x (expand I) -> memi x I = true.
Proof.
  intros x I H. unfold expand in H. apply in_flat_map in H. destruct H as [[lo hi] [Hin Hx]].
  cbn [fst snd] in Hx. apply in_seq in Hx. apply memi_true. exists lo, hi. split; auto. lia.
Qed.

(* ------------------------------------------------------------------ automata facts *)

Definition targets (A : nfa) : list nat := map (fun e => snd (snd e)) (nes A).
Definition states (A : nfa) : list nat := ninit A ++ targets A.

Lemma target_in : forall A q l q', In (q, (l, q')) (nes A) -> In q' (targets A).
Proof. intros A q l q' H. unfold targets. apply in_map_iff. exists (q, (l, q')). split; auto. Qed.

Lemma run_end : forall A q w q', run A q w q' -> q' = q \/ In q' (targets A).
Proof.
  intros A q w q' H. induction H.
  - auto.
  - right. destruct IHrun as [E|E]; [subst; eapply target_in; eauto | auto].
  - right. destruct IHrun as [E|E]; [subst; eapply target_in; eauto | auto].
Qed.

(* ------------------------------------------------------------------ the fuel bound (closure) *)

Section Closure.
Variable B : nfa.

Definition eps_closed (D : list nat) : Prop :=
  forall s s', In s D -> In (s, (None, s')) (nes B) -> In s' D.

Lemma eclose_incl : forall n Q s, In s Q -> In s (eclose (group (nes B)) n Q).
Proof.
  induction n as [|n IH]; intros Q s H; cbn [eclose]; auto.
  destruct (filter _ _); auto. apply IH. apply in_or_app. auto.
Qed.

Lemma epsucc_complete : forall Q s s', In s Q -> In (s, (None, s')) (nes B) ->
  In s' (epsucc (group (nes B)) Q).
Proof.
  intros Q s s' Hs He. unfold epsucc. apply in_flat_map. exists s. split; auto.
  apply in_flat_map. exists (None, s'). split; [apply (group_spec _ (nes B)); auto | simpl; auto].
Qed.

Lemma epsucc_edge : forall Q y, In y (epsucc (group (nes B)) Q) ->
  exists s, In s Q /\ In (s, (None, y)) (nes B).
Proof.
  intros Q y H. unfold epsucc in H. apply in_flat_map in H. destruct H as [s [Hs H]].
  apply in_flat_map in H. destruct H as [[[L|] s'] [Hg H]]; [contradiction|].
  destruct H as [H|[]]. subst. apply (group_spec _ (nes B)) in Hg. eauto.
Qed.

(* ε-edges whose target is not yet in Q *)
Definition pending (Q : list nat) : nat :=
  length (filter (fun e => match e with (_, (None, t)) => negb (mem t Q) | _ => false end) (nes B)).

Lemma pending_le : forall Q, pending Q <= length (nes B).
Proof. intros Q. apply filter_length_le'. Qed.

Lemma pending_drop : forall Q N, N <> [] ->
  (forall y, In y N -> In y (epsucc (group (nes B)) Q) /\ ~ In y Q) ->
  pending (Q ++ nodup Nat.eq_dec N) < pending Q.
Proof.
  intros Q N HN HNs. unfold pending. apply filter_length_lt.
  - intros [s [[L|] t]] _ H; [discriminate|]. apply negb_true_iff in H. apply negb_true_iff.
    destruct (mem t Q) eqn:E; auto. apply mem_spec in E.
    assert (mem t (Q ++ nodup Nat.eq_dec N) = true) by (apply mem_spec; apply in_or_app; auto).
    congruence.
  - destruct N as [|y N]; [congruence|]. destruct (HNs y (or_introl eq_refl)) as [Hy Hny].
    destruct (epsucc_edge _ _ Hy) as [s [Hs He]]. exists (s, (None, y)). split; auto. split.
    + apply negb_true_iff. destruct (mem y Q) eqn:E; auto. apply mem_spec in E. contradiction.
    + apply negb_false_iff. apply mem_spec. apply in_or_app. right.
      apply nodup_In. simpl. auto.
Qed.

Lemma eclose_closed_gen : forall n Q, pending Q < n -> eps_closed (eclose (group (nes B)) n Q).
Proof.
  induction n as [|n IH]; intros Q Hp; [lia|]. cbn [eclose].
  destruct (filter (fun s => negb (mem s Q)) (epsucc (group (nes B)) Q)) as [|y l] eqn:E.
  - intros s s' Hs He. destruct (mem s' Q) eqn:Em; [apply mem_spec; auto|].
    assert (Hin : In s' (filter (fun s => negb (mem s Q)) (epsucc (group (nes B)) Q))).
    { apply filter_In. split; [eapply epsucc_complete; eauto | rewrite Em; auto]. }
    rewrite E in Hin. destruct Hin.
  - apply IH.
    assert (Hd : pending (Q ++ nodup Nat.eq_dec (y :: l)) < pending Q).
    { apply pending_drop; [discriminate|]. intros z Hz. rewrite <- E in Hz.
      apply filter_In in Hz. destruct Hz as [Hz Hn]. split; auto.
      intros Hq. apply mem_spec in Hq. rewrite Hq in Hn. discriminate. }
    lia.
Qed.

(* The contract's fuel claim: fuel |edges| + 1 suffices for an ε-closed result. *)
Theorem eclose_closed : forall Q, eps_closed (eclose (group (nes B)) (S (length (nes B))) Q).
Proof. intros Q. apply eclose_closed_gen. pose proof (pending_le Q). lia. Qed.

Lemma closed_run_nil : forall D s s', eps_closed D -> In s D -> run B s [] s' -> In s' D.
Proof.
  intros D s s' HD Hs H. remember ([] : word) as w. revert Hs.
  induction H; intros Hs; auto; [| discriminate].
  apply IHrun; auto. eapply HD; eauto.
Qed.

(* Exactness: with that fuel, eclose is the ε-closure of its input (as a set). *)
Theorem eclose_exact : forall Q s,
  In s (eclose (group (nes B)) (S (length (nes B))) Q) <-> exists s0, In s0 Q /\ run B s0 [] s.
Proof.
  intros Q s. split.
  - apply eclose_sound.
  - intros [s0 [Hs0 Hr]]. eapply closed_run_nil; [apply eclose_closed | apply eclose_incl; eauto | eauto].
Qed.

Lemma step_complete : forall Q s X x s', In s Q -> In (s, (Some X, s')) (nes B) -> memi x X = true ->
  In s' (step (group (nes B)) x Q).
Proof.
  intros Q s X x s' Hs He Hx. unfold step. apply in_flat_map. exists s. split; auto.
  apply in_flat_map. exists (Some X, s'). split; [apply (group_spec _ (nes B)); auto|].
  rewrite Hx. simpl. auto.
Qed.

End Closure.

(* ------------------------------------------------------------------ completeness of check_incl *)

Section Complete.
Variables Sa Tb : nfa.
Hypothesis Hincl : forall w, lang Sa w -> lang Tb w.

Definition bmT := group (nes Tb).
Definition smS := group (nes Sa).
Definition fuel := S (length (nes Tb)).
Definition stT := states Tb.

(* sets of Tb-states as bit vectors over stT *)
Definition enc (Q : list nat) : list bool := map (fun s => mem s Q) stT.
Definition dec (bv : list bool) : list nat := map fst (filter snd (combine stT bv)).

Lemma combine_map : forall (f : nat -> bool) l, combine l (map f l) = map (fun x => (x, f x)) l.
Proof. intros f l. induction l as [|a l IH]; simpl; auto. rewrite IH. auto. Qed.

Lemma dec_enc : forall Q s, In s (dec (enc Q)) <-> In s stT /\ In s Q.
Proof.
  intros Q s. unfold dec, enc. rewrite combine_map. rewrite in_map_iff. split.
  - intros [[x b] [Hx Hin]]. simpl in Hx. subst. apply filter_In in Hin. destruct Hin as [Hin Hb].
    apply in_map_iff in Hin. destruct Hin as [y [Hy Hiny]]. inversion Hy. subst.
    simpl in Hb. apply mem_spec in Hb. auto.
  - intros [Hs HQ]. exists (s, mem s Q). split; auto. apply filter_In. split.
    + apply in_map_iff. exists s. auto.
    + simpl. apply mem_spec. auto.
Qed.

Lemma enc_length : forall Q, length (enc Q) = length stT.
Proof. intros Q. unfold enc. apply map_length. Qed.

Lemma stT_eclose : forall k Q s, (forall s, In s Q -> In s stT) -> In s (eclose bmT k Q) -> In s stT.
Proof.
  intros k Q s HQ Hs. unfold bmT in Hs. destruct (eclose_sound Tb k Q s Hs) as [s0 [Hs0 Hr]].
  destruct (run_end _ _ _ _ Hr) as [E|E]; [subst; auto|]. unfold stT, states. apply in_or_app. auto.
Qed.

Definition P := (nat * list bool)%type.

Definition eqP : forall p1 p2 : P, {p1 = p2} + {p1 <> p2}.
Proof. repeat decide equality. Defined.

Definition succ (p : P) : list P :=
  let D := dec (snd p) in
  flat_map (fun ed => match ed with
                      | (None, q') => [(q', snd p)]
                      | (Some X, q') => map (fun x => (q', enc (post bmT fuel x D))) (expand X)
                      end) (get smS (fst p)).

Definition init_pairs : list P := map (fun q0 => (q0, enc (eclose bmT fuel (ninit Tb)))) (ninit Sa).

Fixpoint it (k : nat) : list P :=
  match k with
  | 0 => nodup eqP init_pairs
  | S k' => nodup eqP (it k' ++ flat_map succ (it k'))
  end.

(* the semantic invariant: residual inclusion, ε-closed, and well-formed *)
Definition Good (p : P) : Prop := In (fst p) (states Sa) /\ length (snd p) = length stT.
Definition Sem (p : P) : Prop :=
  (forall w qf, run Sa (fst p) w qf -> In qf (nfin Sa) ->
     exists s f, In s (dec (snd p)) /\ In f (nfin Tb) /\ run Tb s w f) /\
  eps_closed Tb (dec (snd p)).

Lemma closed_dec_enc : forall Q, eps_closed Tb Q -> eps_closed Tb (dec (enc Q)).
Proof.
  intros Q HQ s s' Hs He. apply dec_enc in Hs. destruct Hs as [_ Hs]. apply dec_enc. split.
  - unfold stT, states. apply in_or_app. right. eapply target_in; eauto.
  - eapply HQ; eauto.
Qed.

Lemma init_inv : forall p, In p init_pairs -> Good p /\ Sem p.
Proof.
  intros p Hp. unfold init_pairs in Hp. apply in_map_iff in Hp. destruct Hp as [q0 [E Hq0]]. subst.
  split; [split; [unfold states; simpl; apply in_or_app; auto | apply enc_length]|]. split.
  - cbn [fst snd]. intros w qf Hr Hf. destruct (Hincl w) as [s0 [f [Hs0 [Hf' Hrun]]]]; [exists q0, qf; auto|].
    exists s0, f. repeat split; auto. apply dec_enc. split.
    + unfold stT, states. apply in_or_app. auto.
    + unfold bmT, fuel. apply eclose_incl. auto.
  - cbn [fst snd]. apply closed_dec_enc. unfold bmT, fuel. apply eclose_closed.
Qed.

Lemma succ_inv : forall p p', Good p -> Sem p -> In p' (succ p) -> Good p' /\ Sem p'.
Proof.
  intros [q bv] p' [Hq Hl] [HP HC] Hp'. unfold succ in Hp'. cbn [fst snd] in *.
  apply in_flat_map in Hp'. destruct Hp' as [[[X|] q'] [Hg Hin]]; unfold smS in Hg;
    apply (group_spec _ (nes Sa)) in Hg.
  - apply in_map_iff in Hin. destruct Hin as [x [E Hx]]. subst. apply expand_memi in Hx.
    split; [split; [simpl; unfold states; apply in_or_app; right; eapply target_in; eauto
                   | apply enc_length]|]. split.
    + cbn [fst snd]. intros w qf Hr Hf.
      destruct (HP (x :: w) qf (r_sym _ _ _ _ _ _ _ Hg Hx Hr) Hf) as [s [f [Hs [Hfin Hrun]]]].
      destruct (run_cons_inv Tb s x w f Hrun) as [a1 [X' [a2 [H1 [H2 [H3 H4]]]]]].
      exists a2, f. repeat split; auto. apply dec_enc. split.
      * unfold stT, states. apply in_or_app. right. eapply target_in; eauto.
      * unfold post, bmT, fuel. apply eclose_incl. apply (step_complete Tb (dec bv) a1 X' x a2); auto.
        exact (closed_run_nil Tb (dec bv) s a1 HC Hs H1).
    + cbn [fst snd]. apply closed_dec_enc. unfold post, bmT, fuel. apply eclose_closed.
  - destruct Hin as [E|[]]. subst.
    split; [split; [simpl; unfold states; apply in_or_app; right; eapply target_in; eauto | auto]|].
    split; [| auto]. cbn [fst snd]. intros w qf Hr Hf. apply (HP w qf); auto. eapply r_eps; eauto.
Qed.

Lemma it_inv : forall k p, In p (it k) -> Good p /\ Sem p.
Proof.
  induction k as [|k IH]; intros p Hp; simpl in Hp; apply nodup_In in Hp.
  - apply init_inv. auto.
  - apply in_app_or in Hp. destruct Hp as [Hp|Hp]; [apply IH; auto|].
    apply in_flat_map in Hp. destruct Hp as [p0 [Hp0 Hp]]. destruct (IH p0 Hp0) as [HG HS].
    eapply succ_inv; eauto.
Qed.

Lemma it_mono : forall k p, In p (it k) -> In p (it (S k)).
Proof. intros k p H. simpl. apply nodup_In. apply in_or_app. auto. Qed.

Lemma it_succ : forall k p p', In p (it k) -> In p' (succ p) -> In p' (it (S k)).
Proof. intros k p p' H H'. simpl. apply nodup_In. apply in_or_app. right. apply in_flat_map. eauto. Qed.

Lemma it_init : forall k p, In p init_pairs -> In p (it k).
Proof.
  induction k as [|k IH]; intros p H; [simpl; apply nodup_In; auto | apply it_mono; auto].
Qed.

Lemma it_nodup : forall k, NoDup (it k).
Proof. destruct k; simpl; apply NoDup_nodup. Qed.

(* the finite universe of well-formed pairs *)
Fixpoint all_bv (m : nat) : list (list bool) :=
  match m with
  | 0 => [[]]
  | S m' => map (cons true) (all_bv m') ++ map (cons false) (all_bv m')
  end.

Lemma all_bv_spec : forall bv, In bv (all_bv (length bv)).
Proof.
  induction bv as [|b bv IH]; simpl; auto. apply in_or_app.
  destruct b; [left | right]; apply in_map; auto.
Qed.

Definition U : list P := list_prod (states Sa) (all_bv (length stT)).

Lemma it_bound : forall k, length (it k) <= length U.
Proof.
  intros k. apply NoDup_incl_length; [apply it_nodup|]. intros [q bv] Hp.
  destruct (it_inv k _ Hp) as [[Hq Hl] _]. unfold U. apply in_prod; auto.
  simpl in Hl. rewrite <- Hl. apply all_bv_spec.
Qed.

Definition closedS (S0 : list P) : Prop := forall p p', In p S0 -> In p' (succ p) -> In p' S0.

Lemma grow_or_closed : forall k, (exists j, closedS (it j)) \/ k <= length (it k).
Proof.
  induction k as [|k IH]; [right; lia|]. destruct IH as [IH|IH]; [left; auto|].
  destruct (forallb (fun p => if in_dec eqP p (it k) then true else false) (it (S k))) eqn:E.
  - left. exists k. intros p p' Hp Hp'. pose proof (it_succ _ _ _ Hp Hp') as H.
    rewrite forallb_forall in E. specialize (E _ H). destruct (in_dec eqP p' (it k)); auto. discriminate.
  - right. apply forallb_false in E. destruct E as [p [Hp Hn]].
    destruct (in_dec eqP p (it k)) as [_|Hni]; [discriminate|].
    assert (Hlt : length (p :: it k) <= length (it (S k))).
    { apply NoDup_incl_length.
      - constructor; auto. apply it_nodup.
      - intros x [Hx|Hx]; [subst; auto | apply it_mono; auto]. }
    change (length (p :: it k)) with (S (length (it k))) in Hlt. lia.
Qed.

Lemma exists_closed : exists j, closedS (it j).
Proof.
  destruct (grow_or_closed (S (length U))) as [H|H]; auto.
  pose proof (it_bound (S (length U))). lia.
Qed.

Definition to_inv (S0 : list P) : list (nat * list nat) := map (fun p => (fst p, dec (snd p))) S0.

Lemma covered_of : forall S0 q Q bv, In (q, bv) S0 -> (forall s, In s (dec bv) -> In s Q) ->
  covered (group (to_inv S0)) q Q = true.
Proof.
  intros S0 q Q bv Hin Hs. unfold covered. apply existsb_exists. exists (dec bv). split.
  - apply (group_spec _ (to_inv S0)). unfold to_inv. apply in_map_iff. exists (q, bv). auto.
  - apply subset_complete. auto.
Qed.

Theorem check_closed : forall j, closedS (it j) -> check_incl Sa Tb (to_inv (it j)) = true.
Proof.
  intros j Hcl. unfold check_incl. cbv zeta. apply andb_true_iff. split.
  - apply forallb_forall. intros q0 Hq0.
    apply (covered_of _ _ _ (enc (eclose bmT fuel (ninit Tb)))).
    + apply it_init. unfold init_pairs. apply in_map_iff. exists q0. auto.
    + intros s Hs. apply dec_enc in Hs. destruct Hs as [_ Hs]. exact Hs.
  - apply forallb_forall. intros [q D] He. unfold to_inv in He. apply in_map_iff in He.
    destruct He as [[q1 bv] [E Hp]]. simpl in E. inversion E. subst q1 D. clear E.
    destruct (it_inv _ _ Hp) as [_ [HP HC]]. simpl in HP, HC. cbn [fst snd].
    apply andb_true_iff. split.
    + destruct (inset (mkset (nfin Sa)) q) eqn:Ef; simpl; auto.
      apply inset_spec in Ef. destruct (HP [] q (r_nil _ _) Ef) as [s [f [Hs [Hf Hr]]]].
      apply existsb_exists. exists f. split; [eapply closed_run_nil; eauto | apply inset_spec; auto].
    + apply forallb_forall. intros [[X|] q'] Hg.
      * apply forallb_forall. intros x Hx. apply (covered_of _ _ _ (enc (post bmT fuel x (dec bv)))).
        -- apply (Hcl (q, bv)); auto. unfold succ. apply in_flat_map. exists (Some X, q'). split.
           ++ exact Hg.
           ++ apply in_map_iff. exists x. auto.
        -- intros s Hs. apply dec_enc in Hs. destruct Hs as [_ Hs]. exact Hs.
      * apply (covered_of _ _ _ bv); auto. apply (Hcl (q, bv)); auto. unfold succ.
        apply in_flat_map. exists (None, q'). split; [exact Hg | simpl; auto].
Qed.

Theorem incl_complete_sec : exists inv, check_incl Sa Tb inv = true.
Proof. destruct exists_closed as [j Hj]. exists (to_inv (it j)). apply check_closed. auto. Qed.

End Complete.

(* Completeness of the inclusion-certificate format: every true inclusion has a certificate. *)
Theorem incl_complete : forall Sa Tb, (forall w, lang Sa w -> lang Tb w) ->
  exists inv, check_incl Sa Tb inv = true.
Proof. intros Sa Tb H. apply incl_complete_sec. auto. Qed.

(* With incl_ok (Pcc.v): the format is sound and complete for NFA language inclusion. *)
Theorem check_incl_iff : forall Sa Tb,
  (forall w, lang Sa w -> lang Tb w) <-> exists inv, check_incl Sa Tb inv = true.
Proof.
  intros Sa Tb. split; [apply incl_complete|]. intros [inv H]. apply (incl_ok _ _ inv H).
Qed.
