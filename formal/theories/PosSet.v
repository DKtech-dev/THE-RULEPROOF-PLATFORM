(** * PosSet.v -- position-set (NFA-subset) automata for wildcard patterns, and soundness of
    the reachable-set emptiness check.

    Python correspondence (certificate._Automata):
    - a component of a state is the position set of ONE pattern, represented here canonically as
      a bit vector of length [length p + 1] (bit i <-> position i, i.e. "before token i");
    - [close_aux]          : _Automata._close (epsilon closure over '*': i -> i+1);
    - [raw_step]           : the loop body of _Automata.step ('*' keeps i, '?'/equal literal
                             moves to i+1);
    - [tail_of], [norm]    : _Automata.tails and the _FOREVER replacement in _close;
    - [Forever]            : the _FOREVER marker (frozenset({-1}));
    - [dead]               : "not positions" (empty position set);
    - [cacc]               : membership of the pattern in _Automata.accepted;
    - [csettled]           : _Automata.settled;
    - [explore]            : _Automata.search (DFS over the alphabet, judge-based pruning);
    - [closed_ok]          : the property that the explored set has when the search returns
                             False; [explore_closed] proves that [explore] only ever returns
                             such a set, and [closed_ok_empty] that such a set proves emptiness.

    Semantic invariant: a component reached after reading [w] denotes exactly the left quotient
    {u | p matches w ++ u} ([cinv]).  Everything is stated for an arbitrary alphabet type with
    decidable equality. *)

From Coq Require Import List Bool Arith Lia.
From RuleProof Require Import Glob.
Import ListNotations.

Section PosSet.

Variable C : Type.
Hypothesis C_eq_dec : forall x y : C, {x = y} + {x <> y}.

Local Notation tok := (tok C).
Local Notation pattern := (pattern C).
Local Notation is_star := (is_star C).

Definition eats (t : tok) (c : C) : bool :=
  match t with Star => false | One => true | Lit d => lit_eqb C C_eq_dec d c end.

(** Future language of a position set: the strings [u] accepted from some set position. *)
Fixpoint fut (p : pattern) (bits : list bool) (u : list C) : Prop :=
  match p, bits with
  | t :: p', b :: bits' => (b = true /\ gmatch (t :: p') u) \/ fut p' bits' u
  | [], b :: _ => b = true /\ u = []
  | _, [] => False
  end.

(** Closure over stars ([_close]): position i set and token i = '*' => position i+1 set. *)
Fixpoint close_aux (p : pattern) (carry : bool) (bits : list bool) : list bool :=
  match p, bits with
  | t :: p', b :: bits' => let b' := b || carry in b' :: close_aux p' (b' && is_star t) bits'
  | [], b :: bits' => (b || carry) :: bits'
  | _, [] => []
  end.

Definition close (p : pattern) (bits : list bool) : list bool := close_aux p false bits.

Fixpoint closed (p : pattern) (bits : list bool) : Prop :=
  match p, bits with
  | t :: p', b :: bits' => (b && is_star t = true -> hd false bits' = true) /\ closed p' bits'
  | _, _ => True
  end.

(** One character step before closure ([step]'s loop). *)
Fixpoint raw_step (p : pattern) (c : C) (carry : bool) (bits : list bool) : list bool :=
  match p, bits with
  | t :: p', b :: bits' => (carry || (b && is_star t)) :: raw_step p' c (b && eats t c) bits'
  | [], _ :: _ => [carry]
  | _, [] => []
  end.

Definition pstart (p : pattern) : list bool := close p (true :: repeat false (length p)).
Definition pstep (p : pattern) (c : C) (bits : list bool) : list bool := close p (raw_step p c false bits).

(** *** Pattern inversion lemmas on nonempty strings *)
Lemma gm_star_cons_iff : forall (p : pattern) (c : C) (s : list C),
  gmatch (Star :: p) (c :: s) <-> gmatch p (c :: s) \/ gmatch (Star :: p) s.
Proof.
  intros. rewrite gmatch_star_inv. split.
  - intros [H|[c' [s' [E H]]]]; auto. inversion E; subst; auto.
  - intros [H|H]; eauto.
Qed.

Lemma gm_one_cons_iff : forall (p : pattern) (c : C) (s : list C), gmatch (One :: p) (c :: s) <-> gmatch p s.
Proof.
  intros. rewrite gmatch_one_inv. split.
  - intros [c' [s' [E H]]]. inversion E; subst; auto.
  - intros H; eauto.
Qed.

Lemma gm_lit_cons_iff : forall (d : C) (p : pattern) (c : C) (s : list C), gmatch (Lit d :: p) (c :: s) <-> d = c /\ gmatch p s.
Proof.
  intros. rewrite gmatch_lit_inv. split.
  - intros [s' [E H]]. inversion E; subst; auto.
  - intros [-> H]; eauto.
Qed.

Lemma gm_cons_nil : forall (t : tok) (p : pattern), gmatch (t :: p) [] -> t = Star /\ gmatch p [].
Proof. intros t p H. inversion H; subst; auto. Qed.

(** *** Closure *)
Lemma close_len : forall p carry bits, length (close_aux p carry bits) = length bits.
Proof.
  induction p as [|t p IH]; intros carry [|b bits]; simpl; auto.
Qed.

Lemma close_hd : forall p carry b bits, hd false (close_aux p carry (b :: bits)) = b || carry.
Proof. intros [|t p] carry b bits; reflexivity. Qed.

Lemma close_fut : forall p carry bits u,
  length bits = S (length p) ->
  (fut p (close_aux p carry bits) u <-> (carry = true /\ gmatch p u) \/ fut p bits u).
Proof.
  induction p as [|t p IH]; intros carry [|b bits] u Hlen; simpl in Hlen; try discriminate.
  - simpl. rewrite gmatch_nil_inv. destruct b, carry; simpl; intuition congruence.
  - simpl. rewrite IH by lia.
    destruct t; simpl; destruct b, carry; simpl;
      intuition (try discriminate; auto using gm_star_nil).
Qed.

Lemma close_closed : forall p carry bits,
  length bits = S (length p) -> closed p (close_aux p carry bits).
Proof.
  induction p as [|t p IH]; intros carry [|b bits] Hlen; simpl in *; try discriminate; auto.
  split; [|apply IH; lia].
  intros H. destruct bits as [|b2 bits]; [simpl in Hlen; lia|].
  rewrite close_hd, H. apply orb_true_r.
Qed.

Lemma fut_head : forall p bits u, hd false bits = true -> gmatch p u -> fut p bits u.
Proof.
  intros [|t p] [|b bits] u Hh Hg; simpl in *; try discriminate.
  - split; auto. apply gmatch_nil_inv. exact Hg.
  - left; auto.
Qed.

Lemma fut_all_false : forall p bits u, (forall b, In b bits -> b = false) -> ~ fut p bits u.
Proof.
  induction p as [|t p IH]; intros [|b bits] u Hf H; simpl in *; auto.
  - destruct H as [Hb _]. rewrite (Hf b) in Hb; auto. discriminate.
  - destruct H as [[Hb _]|H].
    + rewrite (Hf b) in Hb; auto. discriminate.
    + apply (IH bits u); auto.
Qed.

(** *** Steps *)
Lemma raw_step_len : forall p c carry bits,
  length bits = S (length p) -> length (raw_step p c carry bits) = S (length p).
Proof.
  induction p as [|t p IH]; intros c carry [|b bits] Hlen; simpl in *; try discriminate; auto.
Qed.

Lemma raw_step_fut : forall p c carry bits u,
  length bits = S (length p) -> closed p bits ->
  (fut p (raw_step p c carry bits) u <-> (carry = true /\ gmatch p u) \/ fut p bits (c :: u)).
Proof.
  induction p as [|t p IH]; intros c carry [|b bits] u Hlen Hcl; simpl in Hlen; try discriminate.
  - destruct bits; [|simpl in Hlen; discriminate].
    simpl. rewrite gmatch_nil_inv. intuition congruence.
  - simpl in Hcl. destruct Hcl as [Hcl Hcl'].
    simpl. rewrite IH by (auto; lia).
    destruct t as [| |d]; simpl in *.
    + (* '*' *)
      rewrite gm_star_cons_iff.
      assert (Hh : b = true -> gmatch p (c :: u) -> fut p bits (c :: u))
        by (intros -> Hg; apply fut_head; auto; apply Hcl; reflexivity).
      destruct b, carry; simpl; intuition (try discriminate; auto using gm_star_cons).
    + (* '?' *)
      rewrite gm_one_cons_iff.
      destruct b, carry; simpl; intuition (try discriminate; auto).
    + (* literal *)
      rewrite gm_lit_cons_iff. unfold lit_eqb.
      destruct (C_eq_dec d c) as [->|Hne];
        destruct b, carry; simpl; intuition (try discriminate; try congruence; auto).
Qed.

(** *** Start and acceptance *)
Lemma start_fut : forall p u, fut p (pstart p) u <-> gmatch p u.
Proof.
  intros p u. unfold pstart, close. rewrite close_fut by (simpl; rewrite repeat_length; reflexivity).
  destruct p as [|t p]; simpl.
  - rewrite gmatch_nil_inv. intuition congruence.
  - split.
    + intros [[H _]|[[_ H]|H]]; [discriminate|exact H|].
      exfalso. revert H. apply fut_all_false.
      intros b [<-|Hb]; [reflexivity|apply repeat_spec in Hb; exact Hb].
    + intros H. right. left. auto.
Qed.

Lemma pstart_len : forall p, length (pstart p) = S (length p).
Proof. intros. unfold pstart, close. rewrite close_len. simpl. rewrite repeat_length. reflexivity. Qed.

Lemma pstart_closed : forall p, closed p (pstart p).
Proof. intros. apply close_closed. simpl. rewrite repeat_length. reflexivity. Qed.

Lemma acc_fut : forall p bits,
  length bits = S (length p) -> closed p bits ->
  (nth (length p) bits false = true <-> fut p bits []).
Proof.
  induction p as [|t p IH]; intros [|b bits] Hlen Hcl; simpl in Hlen; try discriminate.
  - simpl. intuition.
  - simpl in Hcl. destruct Hcl as [Hcl Hcl']. simpl.
    rewrite IH by (auto; lia). split.
    + intros H. right. exact H.
    + intros [[Hb Hg]|H]; auto.
      apply gm_cons_nil in Hg. destruct Hg as [-> Hg].
      apply fut_head; auto. apply Hcl. rewrite Hb. reflexivity.
Qed.

(** *** The all-star tail (the _FOREVER optimisation) *)
Fixpoint tail_aux (p : pattern) (i : nat) : nat :=
  match p with
  | [] => i
  | _ :: p' => if forallb is_star p then i else tail_aux p' (S i)
  end.

(** Python: [tail = len(p); while tail and p[tail-1] is None: tail -= 1;
    tails.append(tail if tail < len(p) else None)] -- the start of the maximal all-star
    suffix, when that suffix is nonempty. *)
Definition tail_of (p : pattern) : option nat :=
  let t := tail_aux p 0 in if t <? length p then Some t else None.

Lemma tail_aux_spec : forall p i,
  exists k, tail_aux p i = i + k /\ k <= length p /\ forallb is_star (skipn k p) = true.
Proof.
  induction p as [|t p IH]; intros i.
  - exists 0. simpl. split; [lia|auto].
  - simpl tail_aux. destruct (is_star t && forallb is_star p) eqn:E.
    + exists 0. simpl. split; [lia|]. split; [lia|]. exact E.
    + destruct (IH (S i)) as [k [Hk [Hle Hall]]]. exists (S k). simpl. split; [lia|]. split; [lia|].
      exact Hall.
Qed.

Lemma tail_of_spec : forall p t,
  tail_of p = Some t -> t < length p /\ forallb is_star (skipn t p) = true.
Proof.
  intros p t H. unfold tail_of in H.
  destruct (tail_aux_spec p 0) as [k [Hk [_ Hall]]].
  destruct (tail_aux p 0 <? length p) eqn:E; [|discriminate].
  inversion H; subst. apply Nat.ltb_lt in E. rewrite Hk in *. simpl in *. auto.
Qed.

Lemma fut_nth : forall p bits i u,
  nth i bits false = true -> i <= length p -> gmatch (skipn i p) u -> fut p bits u.
Proof.
  induction p as [|t p IH]; intros bits i u Hn Hle Hg.
  - assert (i = 0) by (simpl in Hle; lia). subst.
    destruct bits as [|b bits]; simpl in *; [discriminate|]. split; auto.
    apply gmatch_nil_inv. exact Hg.
  - destruct bits as [|b bits]; [destruct i; simpl in Hn; discriminate|].
    destruct i as [|i]; simpl in *.
    + left. auto.
    + right. apply (IH bits i); auto. lia.
Qed.

(** If the tail position is set, the pattern accepts every extension. *)
Lemma tail_forever : forall p bits t u,
  tail_of p = Some t -> nth t bits false = true -> fut p bits u.
Proof.
  intros p bits t u Ht Hn. destruct (tail_of_spec p t Ht) as [Hlt Hall].
  apply (fut_nth p bits t u Hn); [lia|].
  apply all_star_match; auto.
  intros E. assert (Hl : length (skipn t p) = 0) by (rewrite E; reflexivity).
  rewrite skipn_length in Hl. lia.
Qed.

(** *** Components with the _FOREVER marker *)
Inductive comp : Type := Forever | Bits (bs : list bool).

Definition comp_eq_dec : forall x y : comp, {x = y} + {x <> y}.
Proof. decide equality. apply list_eq_dec. apply bool_dec. Defined.

Definition norm (p : pattern) (bs : list bool) : comp :=
  match tail_of p with
  | Some t => if nth t bs false then Forever else Bits bs
  | None => Bits bs
  end.

Definition dead (bs : list bool) : bool := forallb negb bs.

Definition cstart (p : pattern) : comp := norm p (pstart p).

Definition cstep (p : pattern) (c : C) (x : comp) : comp :=
  match x with
  | Forever => Forever
  | Bits bs => if dead bs then Bits bs else norm p (pstep p c bs)
  end.

Definition cacc (p : pattern) (x : comp) : bool :=
  match x with Forever => true | Bits bs => nth (length p) bs false end.

Definition csettled (x : comp) : option bool :=
  match x with Forever => Some true | Bits bs => if dead bs then Some false else None end.

(** The semantic invariant: the component reached after reading [w] denotes the left quotient
    of the pattern's language by [w]. *)
Definition cinv (p : pattern) (w : list C) (x : comp) : Prop :=
  match x with
  | Forever => forall u, gmatch p (w ++ u)
  | Bits bs => length bs = S (length p) /\ closed p bs /\ forall u, fut p bs u <-> gmatch p (w ++ u)
  end.

Lemma cinv_norm : forall p w bs, cinv p w (Bits bs) -> cinv p w (norm p bs).
Proof.
  intros p w bs H. unfold norm.
  destruct (tail_of p) as [t|] eqn:Et; auto.
  destruct (nth t bs false) eqn:En; auto.
  simpl in *. destruct H as [_ [_ H]]. intros u. apply H. apply (tail_forever p bs t u Et En).
Qed.

Lemma cinv_start : forall p, cinv p [] (cstart p).
Proof.
  intros p. apply cinv_norm. simpl. split; [apply pstart_len|]. split; [apply pstart_closed|].
  apply start_fut.
Qed.

Lemma dead_false : forall bs, dead bs = true -> forall b, In b bs -> b = false.
Proof.
  intros bs H b Hb. unfold dead in H. rewrite forallb_forall in H.
  specialize (H b Hb). destruct b; simpl in *; congruence.
Qed.

Lemma cinv_step : forall p w x c, cinv p w x -> cinv p (w ++ [c]) (cstep p c x).
Proof.
  intros p w [|bs] c H; simpl in *.
  - intros u. rewrite <- app_assoc. apply H.
  - destruct H as [Hlen [Hcl H]].
    destruct (dead bs) eqn:Ed.
    + split; [auto|split; [auto|]]. intros u. rewrite <- app_assoc. simpl. rewrite <- H.
      split; intros Hf; exfalso; eapply fut_all_false; eauto using dead_false.
    + apply cinv_norm. simpl. unfold pstep, close.
      assert (Hl : length (raw_step p c false bs) = S (length p)) by (apply raw_step_len; auto).
      split; [rewrite close_len; exact Hl|]. split; [apply close_closed; exact Hl|].
      intros u. rewrite close_fut by exact Hl. rewrite raw_step_fut by auto.
      rewrite <- app_assoc. simpl. rewrite <- H. intuition discriminate.
Qed.

Theorem cacc_correct : forall p w x, cinv p w x -> (cacc p x = true <-> gmatch p w).
Proof.
  intros p w [|bs] H; simpl in *.
  - split; auto. intros _. rewrite <- (app_nil_r w). apply H.
  - destruct H as [Hlen [Hcl H]]. rewrite acc_fut by auto. rewrite H, app_nil_r. tauto.
Qed.

(** The two monotone facts of the documentation ("settled" patterns). *)
Theorem csettled_correct : forall p w x b,
  cinv p w x -> csettled x = Some b -> forall u, (gmatch p (w ++ u) <-> b = true).
Proof.
  intros p w [|bs] b H Hs u; simpl in *.
  - inversion Hs; subst. split; auto.
  - destruct (dead bs) eqn:Ed; [|discriminate]. inversion Hs; subst.
    destruct H as [_ [_ H]]. rewrite <- H. split; [|discriminate].
    intros Hf. exfalso. eapply fut_all_false; eauto using dead_false.
Qed.

(** *** Product states for a list of patterns *)
Fixpoint mstep (ps : list pattern) (c : C) (st : list comp) : list comp :=
  match ps, st with
  | p :: ps', x :: st' => cstep p c x :: mstep ps' c st'
  | _, _ => []
  end.

Definition mstart (ps : list pattern) : list comp := map cstart ps.

Definition mrun (ps : list pattern) (w : list C) : list comp :=
  fold_left (fun st c => mstep ps c st) w (mstart ps).

Definition minv (ps : list pattern) (w : list C) (st : list comp) : Prop :=
  Forall2 (fun p x => cinv p w x) ps st.

Lemma minv_start : forall ps, minv ps [] (mstart ps).
Proof. induction ps; simpl; constructor; auto using cinv_start. Qed.

Lemma minv_step : forall ps w st c, minv ps w st -> minv ps (w ++ [c]) (mstep ps c st).
Proof. intros ps w st c H. induction H; simpl; constructor; auto using cinv_step. Qed.

Lemma minv_run : forall ps w, minv ps w (mrun ps w).
Proof.
  intros ps w. induction w as [|c w IH] using rev_ind.
  - apply minv_start.
  - unfold mrun in *. rewrite fold_left_app. simpl. apply minv_step. exact IH.
Qed.

Fixpoint mfind (ps : list pattern) (st : list comp) (p : pattern) : option comp :=
  match ps, st with
  | q :: ps', x :: st' => if pattern_eq_dec C C_eq_dec q p then Some x else mfind ps' st' p
  | _, _ => None
  end.

Definition macc (ps : list pattern) (st : list comp) (p : pattern) : bool :=
  match mfind ps st p with Some x => cacc p x | None => false end.

Definition msettled (ps : list pattern) (st : list comp) (p : pattern) : option bool :=
  match mfind ps st p with Some x => csettled x | None => None end.

Lemma mfind_inv : forall ps w st p x, minv ps w st -> mfind ps st p = Some x -> cinv p w x.
Proof.
  intros ps w st p x H. induction H; simpl; intros Hf; [discriminate|].
  destruct (pattern_eq_dec C C_eq_dec x0 p) as [->|]; [inversion Hf; subst; auto|auto].
Qed.

Lemma mfind_some : forall ps w st p, minv ps w st -> In p ps -> exists x, mfind ps st p = Some x.
Proof.
  intros ps w st p H. induction H; simpl; intros Hin; [destruct Hin|].
  destruct (pattern_eq_dec C C_eq_dec x p) as [->|Hne]; eauto.
  destruct Hin as [->|Hin]; [congruence|auto].
Qed.

Theorem macc_correct : forall ps w p, In p ps -> (macc ps (mrun ps w) p = true <-> gmatch p w).
Proof.
  intros ps w p Hin. unfold macc.
  destruct (mfind_some ps w (mrun ps w) p (minv_run ps w) Hin) as [x Hx]. rewrite Hx.
  apply cacc_correct. apply (mfind_inv ps w (mrun ps w)); auto using minv_run.
Qed.

Theorem msettled_correct : forall ps w p b,
  msettled ps (mrun ps w) p = Some b -> forall u, (gmatch p (w ++ u) <-> b = true).
Proof.
  intros ps w p b H u. unfold msettled in H.
  destruct (mfind ps (mrun ps w) p) as [x|] eqn:Hx; [|discriminate].
  apply (csettled_correct p w x); auto. apply (mfind_inv ps w (mrun ps w)); auto using minv_run.
Qed.

Definition mstate_eq_dec : forall x y : list comp, {x = y} + {x <> y} :=
  list_eq_dec comp_eq_dec.

End PosSet.

(** ** Generic reachable-set emptiness check for a deterministic automaton *)
Section ClosedSet.

Variables (St C : Type).
Hypothesis St_eq_dec : forall x y : St, {x = y} + {x <> y}.
Variable sigma : list C.              (* the alphabet explored *)
Variable start : St.
Variable step : St -> C -> St.
Variable judge : St -> option bool.   (* Some false: prune; Some true: goal for all extensions *)
Variable good : St -> bool.           (* goal on the current text *)

Definition run (w : list C) : St := fold_left step w start.

Definition memb (x : St) (X : list St) : bool :=
  existsb (fun y => if St_eq_dec x y then true else false) X.

Lemma memb_In : forall x X, memb x X = true <-> In x X.
Proof.
  intros x X. unfold memb. rewrite existsb_exists. split.
  - intros [y [Hy Hxy]]. destruct (St_eq_dec x y); [subst; auto|discriminate].
  - intros H. exists x. split; auto. destruct (St_eq_dec x x); auto.
Qed.

(** A processed state: pruned, or not a goal and closed under every letter. *)
Definition processed (X : list St) (s : St) : bool :=
  match judge s with
  | Some false => true
  | Some true => false
  | None => negb (good s) && forallb (fun c => memb (step s c) X) sigma
  end.

Definition closed_ok (X : list St) : bool := memb start X && forallb (processed X) X.

Lemma closed_ok_reach : forall X, closed_ok X = true ->
  forall w, (forall c, In c w -> In c sigma) ->
  In (run w) X \/ exists w1 w2, w = w1 ++ w2 /\ judge (run w1) = Some false.
Proof.
  intros X Hok. unfold closed_ok in Hok. apply andb_true_iff in Hok. destruct Hok as [Hs Hall].
  rewrite forallb_forall in Hall.
  intros w. induction w as [|c w IH] using rev_ind; intros Hw.
  - left. apply memb_In. exact Hs.
  - assert (Hw' : forall c, In c w -> In c sigma) by (intros; apply Hw; auto using in_or_app).
    destruct (IH Hw') as [Hin|[w1 [w2 [-> Hj]]]].
    + specialize (Hall _ Hin). unfold processed in Hall.
      destruct (judge (run w)) as [[|]|] eqn:Ej; try discriminate.
      * right. exists w, [c]. auto.
      * left. apply andb_true_iff in Hall. destruct Hall as [_ Hall].
        rewrite forallb_forall in Hall. unfold run. rewrite fold_left_app. simpl.
        apply memb_In. apply Hall. apply Hw. apply in_or_app. right. left. reflexivity.
    + right. exists w1, (w2 ++ [c]). rewrite app_assoc. auto.
Qed.

(** Soundness of the emptiness check: if [X] passes [closed_ok], the goal is unreachable over
    the alphabet, provided [good] is complete for the goal and pruning is sound. *)
Theorem closed_ok_empty : forall (G : list C -> Prop) X,
  closed_ok X = true ->
  (forall w, G w -> good (run w) = true) ->
  (forall w, judge (run w) = Some false -> forall u, ~ G (w ++ u)) ->
  forall w, (forall c, In c w -> In c sigma) -> ~ G w.
Proof.
  intros G X Hok Hgood Hjudge w Hw HG.
  destruct (closed_ok_reach X Hok w Hw) as [Hin|[w1 [w2 [-> Hj]]]].
  - unfold closed_ok in Hok. apply andb_true_iff in Hok. destruct Hok as [_ Hall].
    rewrite forallb_forall in Hall. specialize (Hall _ Hin). unfold processed in Hall.
    destruct (judge (run w)) as [[|]|] eqn:Ej; try discriminate.
    + apply (Hjudge w Ej [] ). rewrite app_nil_r. exact HG.
    + apply andb_true_iff in Hall. destruct Hall as [Hg _].
      rewrite (Hgood w HG) in Hg. discriminate.
  - exact (Hjudge w1 Hj w2 HG).
Qed.

(** *** The search ([_Automata.search]) *)
Fixpoint add_new (s : St) (cs : list C) (seen frontier : list St) : list St * list St :=
  match cs with
  | [] => (seen, frontier)
  | c :: cs' =>
      let n := step s c in
      if memb n seen then add_new s cs' seen frontier
      else add_new s cs' (n :: seen) (n :: frontier)
  end.

(** [None] = a goal state was found, or the budget ([fuel]) ran out (Python: True, or a
    CertificateError for an exhausted budget); [Some seen] = exhausted without finding one. *)
Fixpoint explore (fuel : nat) (seen frontier : list St) : option (list St) :=
  match fuel with
  | 0 => None
  | S fuel' =>
      match frontier with
      | [] => Some seen
      | s :: fr =>
          match judge s with
          | Some false => explore fuel' seen fr
          | Some true => None
          | None =>
              if good s then None
              else let (seen', fr') := add_new s sigma seen fr in explore fuel' seen' fr'
          end
      end
  end.

(** The explored set returned by the search is always closed ([explore_closed]); the checker
    nevertheless re-validates it ([search_empty]), so its soundness does not depend on
    [explore] at all. *)
Definition search_empty (fuel : nat) : bool :=
  match explore fuel [start] [start] with Some X => closed_ok X | None => false end.

Theorem search_empty_sound : forall fuel (G : list C -> Prop),
  search_empty fuel = true ->
  (forall w, G w -> good (run w) = true) ->
  (forall w, judge (run w) = Some false -> forall u, ~ G (w ++ u)) ->
  forall w, (forall c, In c w -> In c sigma) -> ~ G w.
Proof.
  intros fuel G H. unfold search_empty in H.
  destruct (explore fuel [start] [start]) as [X|]; [|discriminate].
  apply (closed_ok_empty G X H).
Qed.

(** Design check of the Python loop: when the search ends without finding a goal, the seen set
    is closed.  Invariant: start is seen, the frontier is seen, and every seen state not on the
    frontier is processed. *)
Definition inv_explore (seen frontier : list St) : Prop :=
  In start seen /\ incl frontier seen /\
  forall s, In s seen -> In s frontier \/ processed seen s = true.

Lemma processed_mono : forall X X' s, incl X X' -> processed X s = true -> processed X' s = true.
Proof.
  intros X X' s Hi H. unfold processed in *.
  destruct (judge s) as [[|]|]; auto.
  apply andb_true_iff in H. destruct H as [Hg H]. rewrite Hg. simpl.
  rewrite forallb_forall in *. intros c Hc. apply memb_In. apply Hi. apply memb_In. auto.
Qed.

Lemma add_new_props : forall s cs seen fr,
  incl fr seen ->
  let r := add_new s cs seen fr in
  incl seen (fst r) /\ incl fr (snd r) /\ incl (snd r) (fst r) /\
  (forall x, In x (fst r) -> In x seen \/ In x (snd r)) /\
  (forall c, In c cs -> In (step s c) (fst r)).
Proof.
  intros s cs. induction cs as [|c cs IH]; intros seen fr Hfr; simpl.
  - repeat split; auto using incl_refl. intros c [].
  - destruct (memb (step s c) seen) eqn:Em.
    + destruct (IH seen fr Hfr) as [H1 [H2 [H3 [H4 H5]]]].
      repeat split; auto.
      intros c' [<-|Hc']; auto. apply H1. apply memb_In. exact Em.
    + assert (Hfr' : incl (step s c :: fr) (step s c :: seen)).
      { intros y [<-|Hy]; [left; auto|right; auto]. }
      destruct (IH (step s c :: seen) (step s c :: fr) Hfr') as [H1 [H2 [H3 [H4 H5]]]].
      repeat split; auto.
      * intros y Hy. apply H1. right. exact Hy.
      * intros y Hy. apply H2. right. exact Hy.
      * intros x Hx. destruct (H4 x Hx) as [[<-|Hx']|Hx']; auto.
        right. apply H2. left. reflexivity.
      * intros c' [<-|Hc']; auto. apply H1. left. reflexivity.
Qed.

Lemma explore_closed : forall fuel seen fr X,
  inv_explore seen fr -> explore fuel seen fr = Some X -> closed_ok X = true.
Proof.
  induction fuel as [|fuel IH]; intros seen fr X Hinv H; simpl in H; [discriminate|].
  destruct fr as [|s fr].
  - inversion H; subst. destruct Hinv as [Hs [_ Hp]].
    unfold closed_ok. apply andb_true_iff. split; [apply memb_In; auto|].
    apply forallb_forall. intros x Hx. destruct (Hp x Hx) as [[]|Hx']; auto.
  - destruct Hinv as [Hs [Hfr Hp]].
    destruct (judge s) as [[|]|] eqn:Ej; [discriminate| |].
    + apply (IH seen fr X); auto. split; [auto|split].
      * intros y Hy. apply Hfr. right. auto.
      * intros x Hx. destruct (Hp x Hx) as [[<-|Hx']|Hx']; auto.
        right. unfold processed. rewrite Ej. reflexivity.
    + destruct (good s) eqn:Eg; [discriminate|].
      assert (Hfr' : incl fr seen) by (intros y Hy; apply Hfr; right; auto).
      destruct (add_new_props s sigma seen fr Hfr') as [H1 [H2 [H3 [H4 H5]]]].
      destruct (add_new s sigma seen fr) as [seen' fr'] eqn:Ea. simpl in *.
      apply (IH seen' fr' X); auto. split; [auto|split; [auto|]].
      intros x Hx. destruct (H4 x Hx) as [Hx'|Hx']; auto.
      destruct (Hp x Hx') as [[<-|Hxf]|Hpx].
      * right. unfold processed. rewrite Ej, Eg. simpl.
        apply forallb_forall. intros c Hc. apply memb_In. auto.
      * left. auto.
      * right. apply (processed_mono seen); auto.
Qed.

(** Hence, with enough fuel, [search_empty] agrees with [explore] returning a set: the
    re-validation never rejects a set produced by the search. *)
Corollary explore_validates : forall fuel X,
  explore fuel [start] [start] = Some X -> search_empty fuel = true.
Proof.
  intros fuel X H. unfold search_empty. rewrite H.
  apply (explore_closed fuel [start] [start]); auto.
  split; [left; auto|split; [intros y Hy; exact Hy|]].
  intros s Hs. left. exact Hs.
Qed.

End ClosedSet.
