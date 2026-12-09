(** * Glob.v -- wildcard patterns over an arbitrary alphabet, their language, and the
    small-model (character substitution) lemma.

    Python correspondence:
    - [tok]          : the token tuples used by certificate._Automata: None = '*', 1 = '?',
                       a one-character str = literal (built by matcher._tokens_of /
                       _value_patterns / _wild_pattern, converted in certificate._members).
    - [gmatch]       : the reference language of a pattern, i.e. what matcher._wild_match
                       decides ('*' = any string of code points, '?' = one code point, a literal
                       = itself, whole-value match).  The agreement of matcher._wild_match with
                       this language is NOT proved here (it was checked by exhaustive testing,
                       see README).
    - [small_model]  : justifies the alphabet "pattern characters + ONE fresh character" of
                       certificate._Automata.__init__. *)

From Coq Require Import List Bool.
Import ListNotations.

Section Glob.

Variable C : Type.
Hypothesis C_eq_dec : forall x y : C, {x = y} + {x <> y}.

Inductive tok : Type := Star | One | Lit (c : C).
Definition pattern := list tok.

Definition tok_eq_dec : forall x y : tok, {x = y} + {x <> y}.
Proof. decide equality. Defined.

Definition pattern_eq_dec : forall x y : pattern, {x = y} + {x <> y} :=
  list_eq_dec tok_eq_dec.

(** The language of a pattern (whole-string match). *)
Inductive gmatch : pattern -> list C -> Prop :=
| gm_nil : gmatch [] []
| gm_lit : forall c p s, gmatch p s -> gmatch (Lit c :: p) (c :: s)
| gm_one : forall c p s, gmatch p s -> gmatch (One :: p) (c :: s)
| gm_star_nil : forall p s, gmatch p s -> gmatch (Star :: p) s
| gm_star_cons : forall c p s, gmatch (Star :: p) s -> gmatch (Star :: p) (c :: s).

#[local] Hint Constructors gmatch : core.

Lemma gmatch_nil_inv : forall s, gmatch [] s <-> s = [].
Proof. split; intros H; [inversion H; auto|subst; auto]. Qed.

Lemma gmatch_lit_inv : forall c p s,
  gmatch (Lit c :: p) s <-> exists s', s = c :: s' /\ gmatch p s'.
Proof.
  split; intros H.
  - inversion H; subst. eauto.
  - destruct H as [s' [-> H]]. auto.
Qed.

Lemma gmatch_one_inv : forall p s,
  gmatch (One :: p) s <-> exists c s', s = c :: s' /\ gmatch p s'.
Proof.
  split; intros H.
  - inversion H; subst. eauto.
  - destruct H as [c [s' [-> H]]]. auto.
Qed.

Lemma gmatch_star_inv : forall p s,
  gmatch (Star :: p) s <-> gmatch p s \/ exists c s', s = c :: s' /\ gmatch (Star :: p) s'.
Proof.
  split; intros H.
  - inversion H; subst; eauto.
  - destruct H as [H|[c [s' [-> H]]]]; auto.
Qed.

Definition is_star (t : tok) : bool := match t with Star => true | _ => false end.

Lemma all_star_nil : forall p, forallb is_star p = true -> gmatch p [].
Proof.
  induction p as [|t p IH]; intros H; simpl in *; auto.
  destruct t; simpl in H; try discriminate. apply gm_star_nil. auto.
Qed.

(** A nonempty pattern made only of stars matches every string. *)
Lemma all_star_match : forall p s, p <> [] -> forallb is_star p = true -> gmatch p s.
Proof.
  intros [|t p] s Hne H; [congruence|].
  destruct t; simpl in H; try discriminate.
  induction s as [|c s IHs].
  - apply gm_star_nil. apply all_star_nil. exact H.
  - apply gm_star_cons. exact IHs.
Qed.

(** Every string is matched by a nonempty all-star pattern. *)
Lemma stars_match_all : forall n s, gmatch (Star :: repeat Star n) s.
Proof.
  intros n s. induction s as [|c s IH].
  - apply gm_star_nil. induction n; simpl; auto.
  - apply gm_star_cons. exact IH.
Qed.

(** A boolean decision procedure for the language (structural recursion). *)
Definition lit_eqb (c d : C) : bool := if C_eq_dec c d then true else false.

Fixpoint gm (p : pattern) (s : list C) {struct p} : bool :=
  match p with
  | [] => match s with [] => true | _ => false end
  | Lit c :: p' => match s with [] => false | d :: s' => lit_eqb c d && gm p' s' end
  | One :: p' => match s with [] => false | _ :: s' => gm p' s' end
  | Star :: p' =>
      (fix star (s : list C) : bool :=
         gm p' s || match s with [] => false | _ :: s' => star s' end) s
  end.

Theorem gm_spec : forall p s, gm p s = true <-> gmatch p s.
Proof.
  induction p as [|t p IH]; intros s.
  - destruct s; simpl; split; intros H; auto; try discriminate; inversion H.
  - destruct t as [| |c].
    + simpl. induction s as [|d s IHs].
      * rewrite orb_false_r, IH. split; intros H; auto.
        inversion H; subst; auto.
      * rewrite orb_true_iff, IH, IHs. split.
        -- intros [H|H]; auto.
        -- intros H. inversion H; subst; auto.
    + destruct s as [|d s]; simpl.
      * split; intros H; [discriminate|inversion H].
      * rewrite IH. split; intros H; auto. inversion H; auto.
    + destruct s as [|d s]; simpl.
      * split; intros H; [discriminate|inversion H].
      * unfold lit_eqb. destruct (C_eq_dec c d) as [->|Hne]; simpl.
        -- rewrite IH. split; intros H; auto. inversion H; auto.
        -- split; intros H; [discriminate|inversion H; subst; congruence].
Qed.

(** The language is decidable. *)
Definition gmatch_dec (p : pattern) (s : list C) : {gmatch p s} + {~ gmatch p s}.
Proof.
  destruct (gm p s) eqn:E; [left; apply gm_spec; exact E|right; intros H; apply gm_spec in H; congruence].
Defined.

(** A pattern of literals denotes exactly one string (the v1 literal atoms). *)
Lemma gmatch_lits : forall l s, gmatch (map Lit l) s <-> s = l.
Proof.
  induction l as [|c l IH]; intros s; simpl.
  - apply gmatch_nil_inv.
  - rewrite gmatch_lit_inv. split.
    + intros [s' [-> H]]. apply IH in H. subst. reflexivity.
    + intros ->. exists l. split; auto. apply IH. reflexivity.
Qed.

(** ** Characters occurring in patterns *)
Definition lits_of (p : pattern) : list C :=
  flat_map (fun t => match t with Lit c => [c] | _ => [] end) p.

Definition chars_of (ps : list pattern) : list C := flat_map lits_of ps.

(** Map every character outside [S] to the fresh character [x]. *)
Definition proj (S : list C) (x : C) (c : C) : C :=
  if in_dec C_eq_dec c S then c else x.

Lemma proj_in : forall S x c, In c S -> proj S x c = c.
Proof. intros. unfold proj. destruct (in_dec C_eq_dec c S); tauto. Qed.

Lemma proj_range : forall S x c, In (proj S x c) S \/ proj S x c = x.
Proof. intros. unfold proj. destruct (in_dec C_eq_dec c S); auto. Qed.

Lemma gmatch_proj_fwd : forall S x p s,
  incl (lits_of p) S -> gmatch p s -> gmatch p (map (proj S x) s).
Proof.
  intros S x p s Hincl H. induction H; simpl in *; auto.
  - rewrite proj_in by (apply Hincl; left; reflexivity).
    apply gm_lit. apply IHgmatch. intros d Hd. apply Hincl. right. exact Hd.
Qed.

Lemma gmatch_proj_bwd : forall S x p s,
  incl (lits_of p) S -> ~ In x S -> gmatch p (map (proj S x) s) -> gmatch p s.
Proof.
  intros S x p s Hincl Hx H.
  remember (map (proj S x) s) as s' eqn:Es. revert s Es.
  induction H; intros s0 Es; simpl in *.
  - destruct s0; [auto|discriminate].
  - destruct s0 as [|d s0]; [discriminate|]. simpl in Es. inversion Es; subst.
    assert (Hc : In (proj S x d) S) by (apply Hincl; left; reflexivity).
    unfold proj in *. destruct (in_dec C_eq_dec d S); [|contradiction].
    apply gm_lit. apply IHgmatch; auto. intros e He. apply Hincl. right. exact He.
  - destruct s0 as [|d s0]; [discriminate|]. simpl in Es. inversion Es; subst.
    apply gm_one. apply IHgmatch; auto.
  - apply gm_star_nil. apply IHgmatch; auto.
  - destruct s0 as [|d s0]; [discriminate|]. simpl in Es. inversion Es; subst.
    apply gm_star_cons. apply IHgmatch; auto.
Qed.

(** Substitution invariance: replacing every character that does not occur in the pattern by a
    character [x] that also does not occur in it preserves membership. *)
Theorem gmatch_proj : forall S x p s,
  incl (lits_of p) S -> ~ In x S -> (gmatch p s <-> gmatch p (map (proj S x) s)).
Proof.
  split; [apply gmatch_proj_fwd; auto|apply gmatch_proj_bwd; auto].
Qed.

(** ** Small-model lemma (part 4).

    For any finite set of patterns and any fresh character [x] not occurring in them, every
    string [s] has a counterpart [s'] whose characters are pattern characters or [x], with the
    SAME membership in every pattern.  Hence any Boolean condition on the memberships (in
    particular "all positives and no negatives") that is satisfiable is satisfiable over the
    alphabet [chars_of ps ++ [x]]. *)
Theorem small_model : forall (ps : list pattern) (x : C) (s : list C),
  ~ In x (chars_of ps) ->
  exists s',
    (forall c, In c s' -> In c (chars_of ps ++ [x])) /\
    length s' = length s /\
    (forall p, In p ps -> (gmatch p s <-> gmatch p s')).
Proof.
  intros ps x s Hx. exists (map (proj (chars_of ps) x) s). split; [|split].
  - intros c Hc. apply in_map_iff in Hc. destruct Hc as [d [<- _]].
    apply in_or_app. destruct (proj_range (chars_of ps) x d) as [H|H]; [left; exact H|right; left; auto].
  - apply map_length.
  - intros p Hp. apply gmatch_proj; auto.
    intros c Hc. unfold chars_of. apply in_flat_map. exists p. auto.
Qed.

Corollary small_model_pos_neg : forall (P N : list pattern) (x : C),
  ~ In x (chars_of (P ++ N)) ->
  (exists s, (forall p, In p P -> gmatch p s) /\ (forall n, In n N -> ~ gmatch n s)) ->
  exists s', (forall c, In c s' -> In c (chars_of (P ++ N) ++ [x])) /\
             (forall p, In p P -> gmatch p s') /\ (forall n, In n N -> ~ gmatch n s').
Proof.
  intros P N x Hx [s [HP HN]].
  destruct (small_model (P ++ N) x s Hx) as [s' [Hal [_ Hm]]].
  exists s'. split; [exact Hal|split].
  - intros p Hp. apply Hm; auto using in_or_app.
  - intros n Hn H. apply (HN n Hn). apply Hm; auto using in_or_app.
Qed.

End Glob.

Arguments Star {C}.
Arguments One {C}.
Arguments Lit {C} c.
Arguments gmatch {C} p s.
