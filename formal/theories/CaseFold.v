(** * CaseFold.v -- case-insensitive wildcard matching through a per-code-point fold.

    Python correspondence: matcher._fold maps each code point to its single-code-point
    casefold(), else its single-code-point lower(), else itself (length preserving by
    construction); matcher._wild_pattern folds each literal token of a pattern; _match_pat
    compares the folded pattern with the folded text case-sensitively.

    Assumption needed for [ci_iff]: the case-insensitive equivalence of characters is exactly
    "same fold" ([ceq_fold]).  No idempotence is needed for [ci_iff]; idempotence ([f (f c) =
    f c]) is what makes folded patterns canonical ([fold_pat_idem], [ci_folded_pattern]) and
    makes the folded strings exactly the fixed points of the fold ([image_iff_fixed]).  The
    emptiness oracle (ScalarOracle.v) is sound for an ARBITRARY normalisation, so neither
    property is needed for soundness of the checker; they matter for completeness only. *)

From Coq Require Import List.
From RuleProof Require Import Glob.
Import ListNotations.

Section CaseFold.

Variable C : Type.
Variable f : C -> C.                       (* per-code-point fold *)
Variable ceq : C -> C -> Prop.             (* case-insensitive character equivalence *)
Hypothesis ceq_fold : forall c d, ceq c d <-> f c = f d.

(** Case-insensitive matching: a literal matches any character case-equivalent to it. *)
Inductive cimatch : pattern C -> list C -> Prop :=
| ci_nil : cimatch [] []
| ci_lit : forall c d p s, ceq c d -> cimatch p s -> cimatch (Lit c :: p) (d :: s)
| ci_one : forall c p s, cimatch p s -> cimatch (One :: p) (c :: s)
| ci_star_nil : forall p s, cimatch p s -> cimatch (Star :: p) s
| ci_star_cons : forall c p s, cimatch (Star :: p) s -> cimatch (Star :: p) (c :: s).

Definition fold_tok (t : tok C) : tok C := match t with Lit c => Lit (f c) | t => t end.
Definition fold_pat (p : pattern C) : pattern C := map fold_tok p.
Definition fold_str (s : list C) : list C := map f s.

Lemma fold_str_length : forall s, length (fold_str s) = length s.
Proof. intros. apply map_length. Qed.

Lemma ci_to_gm : forall p s, cimatch p s -> gmatch (fold_pat p) (fold_str s).
Proof.
  intros p s H. induction H; simpl.
  - constructor.
  - apply ceq_fold in H. rewrite H. constructor. exact IHcimatch.
  - constructor. exact IHcimatch.
  - apply gm_star_nil. exact IHcimatch.
  - apply gm_star_cons. exact IHcimatch.
Qed.

Lemma gm_to_ci : forall p s, gmatch (fold_pat p) (fold_str s) -> cimatch p s.
Proof.
  intros p s H. remember (fold_pat p) as q eqn:Eq. remember (fold_str s) as w eqn:Ew.
  revert p s Eq Ew. induction H; intros p0 s0 Eq Ew.
  - destruct p0; [|discriminate]. destruct s0; [constructor|discriminate].
  - destruct p0 as [|[| |c'] p0]; try discriminate. destruct s0 as [|d s0]; [discriminate|].
    simpl in Eq, Ew. inversion Eq; subst. inversion Ew; subst.
    constructor; [apply ceq_fold; auto|]. apply IHgmatch; auto.
  - destruct p0 as [|[| |c'] p0]; try discriminate. destruct s0 as [|d s0]; [discriminate|].
    simpl in Eq, Ew. inversion Eq; subst. inversion Ew; subst.
    constructor. apply IHgmatch; auto.
  - destruct p0 as [|[| |c'] p0]; try discriminate. simpl in Eq. inversion Eq; subst.
    apply ci_star_nil. apply IHgmatch; auto.
  - destruct p0 as [|[| |c'] p0]; try discriminate. destruct s0 as [|d s0]; [discriminate|].
    simpl in Eq, Ew. inversion Eq; subst. inversion Ew; subst.
    apply ci_star_cons. apply IHgmatch; auto.
Qed.

(** Case-insensitive matching of [p] against [v] equals case-sensitive matching of the
    per-character folded pattern against the folded text. *)
Theorem ci_iff : forall p s, cimatch p s <-> gmatch (fold_pat p) (fold_str s).
Proof. split; [apply ci_to_gm|apply gm_to_ci]. Qed.

(** ** Consequences of idempotence *)
Hypothesis f_idem : forall c, f (f c) = f c.

Lemma fold_pat_idem : forall p, fold_pat (fold_pat p) = fold_pat p.
Proof. induction p as [|[| |c] p IH]; simpl; f_equal; auto. rewrite f_idem. reflexivity. Qed.

Lemma fold_str_idem : forall s, fold_str (fold_str s) = fold_str s.
Proof. induction s as [|c s IH]; simpl; f_equal; auto. Qed.

(** Python stores patterns already folded; folding them again (as _wild_pattern does for every
    token) changes nothing, and matching such a canonical pattern case-sensitively against the
    folded text is case-insensitive matching. *)
Corollary ci_folded_pattern : forall q s, fold_pat q = q -> (gmatch q (fold_str s) <-> cimatch q s).
Proof. intros q s Hq. rewrite ci_iff, Hq. tauto. Qed.

(** Folded strings are exactly the fixed points of the fold. *)
Theorem image_iff_fixed : forall t, (exists s, t = fold_str s) <-> fold_str t = t.
Proof.
  intros t. split.
  - intros [s ->]. apply fold_str_idem.
  - intros H. exists t. symmetry. exact H.
Qed.

End CaseFold.
