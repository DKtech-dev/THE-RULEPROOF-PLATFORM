(** * CertV1.v -- the v1 finite-partition certificate ("ruleproof-literal-refutation-v1").

    Python correspondence (src/ruleproof/certificate.py):
    - [part f]       : [_query]'s [partitions[field]]: (_MISSING, None, *sorted(literals), _OTHER)
                       for scalar-v1, all subsets of (literals + _OTHER) for indexed-values-v1;
    - [cpred]        : [_matches.predicate] on a partition cell;
    - [closed1]      : [_closed] (identical to [_closed_v2] with cells instead of atoms);
    - [tree1]        : the JSON proof: 0 | [field, [child per cell]];
    - [check1]       : [check] inside [verify] (v1 branch).

    The generic theorem [check1_sound] needs two properties of the derived partition, stated as
    hypotheses: every field value is represented by a cell of the partition ([part_cover]) and a
    predicate has the same truth on a value and on any cell representing it ([cell_faithful]).
    Both are PROVED for the scalar-v1 partition ([scalar_v1_sound]) and for the indexed-values-v1
    partition ([indexed_v1_sound]) below, so neither instance has remaining hypotheses. *)

From Coq Require Import List Bool Arith Lia.
From RuleProof Require Import Kleene Events Glob.
Import ListNotations.

(** Pairwise "forall" over two lists of equal length, recursing on the second list (so that a
    checker can recurse through it on the children of a node). *)
Fixpoint all2 {A B : Type} (P : A -> B -> bool) (la : list A) (lb : list B) {struct lb} : bool :=
  match lb with
  | [] => match la with [] => true | _ => false end
  | b :: lb' => match la with a :: la' => P a b && all2 P la' lb' | [] => false end
  end.

Lemma all2_In : forall A B (P : A -> B -> bool) la lb a,
  all2 P la lb = true -> In a la -> exists b, In b lb /\ P a b = true.
Proof.
  intros A B P la lb. revert la. induction lb as [|b lb IH]; intros [|a' la] a H Hin; simpl in *;
    try discriminate.
  - destruct Hin.
  - apply andb_true_iff in H. destruct H as [H1 H2].
    destruct Hin as [<-|Hin]; [exists b; auto|].
    destruct (IH la a H2 Hin) as [b' [? ?]]. exists b'. auto.
Qed.

Section V1.

Variables F V At Cell : Type.
Hypothesis F_eq_dec : forall x y : F, {x = y} + {x <> y}.
Variable afield : At -> F.
Variable apred : At -> fval V -> bool.

Variable fields : list F.                 (* fields that have a partition *)
Variable part : F -> list Cell.           (* the derived finite partition of a field *)
Variable cpred : At -> Cell -> bool.      (* predicate evaluated on a cell *)
Variable rep : F -> fval V -> Cell -> Prop.  (* "cell c represents value v of field f" *)

(** The claim: two rules over predicate atoms, as in _closed. *)
Inductive claim1 : Type :=
| C1Unsat (A : form At)
| C1Subsumes (A B : form At)
| C1Equiv (A B : form At).

Definition claim1_form (c : claim1) : form At :=
  match c with
  | C1Unsat A => FNot A
  | C1Subsumes A B => FOr (FNot A) B
  | C1Equiv A B => FOr (FAnd A B) (FAnd (FNot A) (FNot B))
  end.

Definition tv_is (x : tv) (b : bool) : bool :=
  match x with Some c => Bool.eqb c b | None => false end.

(** [_closed]. *)
Definition closed1 (c : claim1) (sigma : At -> tv) : bool :=
  match c with
  | C1Unsat A => tv_is (eval3 sigma A) false
  | C1Subsumes A B => tv_is (eval3 sigma A) false || tv_is (eval3 sigma B) true
  | C1Equiv A B =>
      match eval3 sigma A, eval3 sigma B with
      | Some l, Some r => Bool.eqb l r
      | _, _ => false
      end
  end.

Lemma closed1_iff : forall c sigma, closed1 c sigma = true <-> eval3 sigma (claim1_form c) = Some true.
Proof.
  intros [A|A B|A B] sigma; simpl;
    destruct (eval3 sigma A) as [[|]|]; try destruct (eval3 sigma B) as [[|]|];
    simpl; split; intros H; try reflexivity; try discriminate.
Qed.

Variable the_claim : claim1.

Hypothesis part_cover : forall f v, In f fields -> exists c, In c (part f) /\ rep f v c.
Hypothesis cell_faithful : forall a v c,
  In a (atoms (claim1_form the_claim)) -> rep (afield a) v c -> cpred a c = apred a v.

Inductive tree1 : Type :=
| T1Leaf                                 (* JSON 0 *)
| T1Split (f : F) (cs : list tree1).     (* JSON [field, children] *)

Fixpoint tree1_ind' (P : tree1 -> Prop) (HL : P T1Leaf)
         (HS : forall f cs, Forall P cs -> P (T1Split f cs)) (t : tree1) {struct t} : P t :=
  match t with
  | T1Leaf => HL
  | T1Split f cs =>
      HS f cs ((fix go (cs : list tree1) : Forall P cs :=
                  match cs with
                  | [] => Forall_nil P
                  | t :: cs' => Forall_cons t (tree1_ind' P HL HS t) (go cs')
                  end) cs)
  end.

Definition asg1 := list (F * Cell).

Fixpoint lookup1 (s : asg1) (f : F) : option Cell :=
  match s with
  | [] => None
  | (g, c) :: s' => if F_eq_dec g f then Some c else lookup1 s' f
  end.

Definition sigma1 (s : asg1) (a : At) : tv :=
  match lookup1 s (afield a) with Some c => Some (cpred a c) | None => None end.

Definition memF (f : F) (l : list F) : bool := existsb (fun g => if F_eq_dec g f then true else false) l.

Fixpoint check1 (s : asg1) (t : tree1) {struct t} : bool :=
  match t with
  | T1Leaf => closed1 the_claim (sigma1 s)
  | T1Split f cs =>
      memF f fields &&
      negb (match lookup1 s f with Some _ => true | None => false end) &&
      (fix go (cells : list Cell) (cs : list tree1) {struct cs} : bool :=
         match cs with
         | [] => match cells with [] => true | _ => false end
         | t :: cs' =>
             match cells with
             | c :: cells' => check1 ((f, c) :: s) t && go cells' cs'
             | [] => false
             end
         end) (part f) cs
  end.

Lemma check1_split : forall s f cs,
  check1 s (T1Split f cs) =
  memF f fields && negb (match lookup1 s f with Some _ => true | None => false end) &&
  all2 (fun c t => check1 ((f, c) :: s) t) (part f) cs.
Proof.
  intros s f cs. simpl. f_equal. generalize (part f). induction cs as [|t cs IH]; intros cells; simpl.
  - reflexivity.
  - destruct cells as [|c cells]; [reflexivity|]. rewrite IH. reflexivity.
Qed.

Definition agrees1 (e : event F V) (s : asg1) : Prop := forall f c, In (f, c) s -> rep f (e f) c.

Lemma lookup1_In : forall s f c, lookup1 s f = Some c -> In (f, c) s.
Proof.
  induction s as [|[g d] s IH]; intros f c H; simpl in *; [discriminate|].
  destruct (F_eq_dec g f) as [->|]; [inversion H; subst; left; auto|right; auto].
Qed.

Lemma memF_In : forall f l, memF f l = true -> In f l.
Proof.
  intros f l H. unfold memF in H. apply existsb_exists in H. destruct H as [g [Hg H]].
  destruct (F_eq_dec g f); [subst; auto|discriminate].
Qed.

Lemma check1_sound_gen : forall t s e,
  check1 s t = true -> agrees1 e s -> sat F V At afield apred e (claim1_form the_claim) = true.
Proof.
  induction t as [|f cs IH] using tree1_ind'; intros s e Hc Hag;
    [simpl in Hc|rewrite check1_split in Hc].
  - apply closed1_iff in Hc. unfold sat.
    apply (eval3_sound_on At (claim1_form the_claim) (sigma1 s) (holds F V At afield apred e) true); auto.
    intros a b Ha Hs. unfold sigma1 in Hs.
    destruct (lookup1 s (afield a)) as [c|] eqn:El; [|discriminate]. inversion Hs; subst.
    unfold holds. symmetry. apply cell_faithful; auto. apply Hag. apply lookup1_In. exact El.
  - apply andb_true_iff in Hc. destruct Hc as [Hc Hall].
    apply andb_true_iff in Hc. destruct Hc as [Hmem _].
    destruct (part_cover f (e f) (memF_In f fields Hmem)) as [c [Hc Hrep]].
    destruct (all2_In _ _ _ (part f) cs c Hall Hc) as [t [Ht Hchk]].
    rewrite Forall_forall in IH.
    apply (IH t Ht ((f, c) :: s) e Hchk).
    intros g d [Hgd|Hgd]; [inversion Hgd; subst; exact Hrep|auto].
Qed.

(** Main theorem: an accepted v1 certificate proves the claim formula on every event. *)
Theorem check1_sound : forall t, check1 [] t = true ->
  forall e, sat F V At afield apred e (claim1_form the_claim) = true.
Proof. intros t H e. apply (check1_sound_gen t [] e H). intros f c []. Qed.

End V1.

Arguments T1Leaf {F}.
Arguments T1Split {F} f cs.

(** ** Instance 1: scalar-v1 partitions (missing, null, each literal class, other). *)
Section V1Scalar.

Variable C : Type.
Hypothesis C_eq_dec : forall x y : C, {x = y} + {x <> y}.
Variable F : Type.
Hypothesis F_eq_dec : forall x y : F, {x = y} + {x <> y}.
Variable g : F -> list C -> list C.        (* identity for cased fields, matcher._fold otherwise *)

Local Notation str := (list C).
Definition str_eq_dec : forall x y : str, {x = y} + {x <> y} := list_eq_dec C_eq_dec.

(** _search: ("exists", f, b) | ("null", f, None) | ("literal", f, folded text). *)
Inductive pred1 : Type := PExists (b : bool) | PNull | PLit (L : str).
Definition At1 : Type := (F * pred1)%type.

(** Reference semantics (matcher._match_pat): a literal value is a wildcard pattern without
    wildcards, compared with the normalised text. *)
Definition apred1 (a : At1) (v : fval str) : bool :=
  match snd a with
  | PExists b => Bool.eqb (match v with Absent => false | _ => true end) b
  | PNull => match v with Str _ => false | _ => true end
  | PLit L => match v with Str s => gm C C_eq_dec (map Lit L) (g (fst a) s) | _ => false end
  end.

Inductive cell : Type := CMissing | CNull | CLit (L : str) | COther.

Variable psi : form At1.   (* the claim formula; the partition is derived from its atoms *)

Definition lits (f : F) : list str :=
  nodup str_eq_dec
        (flat_map (fun a => match snd a with
                            | PLit L => if F_eq_dec (fst a) f then [L] else []
                            | _ => []
                            end) (atoms psi)).

Definition part1 (f : F) : list cell := CMissing :: CNull :: map CLit (lits f) ++ [COther].

Definition fields1 : list F := nodup F_eq_dec (map fst (atoms psi)).

Definition classify (f : F) (v : fval str) : cell :=
  match v with
  | Absent => CMissing
  | Null => CNull
  | Str s => if in_dec str_eq_dec (g f s) (lits f) then CLit (g f s) else COther
  end.

(** [_matches.predicate]: exists: (value is not _MISSING) == expected;
    null: value is _MISSING or value is None;  literal: value == expected. *)
Definition cpred1 (a : At1) (c : cell) : bool :=
  match snd a with
  | PExists b => Bool.eqb (match c with CMissing => false | _ => true end) b
  | PNull => match c with CMissing | CNull => true | _ => false end
  | PLit L => match c with CLit L' => if str_eq_dec L' L then true else false | _ => false end
  end.

Definition rep1 (f : F) (v : fval str) (c : cell) : Prop := c = classify f v.

Lemma part1_cover : forall f v, In f fields1 -> exists c, In c (part1 f) /\ rep1 f v c.
Proof.
  intros f v _. exists (classify f v). split; [|reflexivity].
  unfold part1, classify. destruct v as [| |s]; simpl; auto.
  destruct (in_dec str_eq_dec (g f s) (lits f)) as [Hin|Hin]; right; right; apply in_or_app.
  - left. apply in_map. exact Hin.
  - right. left. reflexivity.
Qed.

Lemma lits_complete : forall f L, In (f, PLit L) (atoms psi) -> In L (lits f).
Proof.
  intros f L H. unfold lits. apply nodup_In. apply in_flat_map. exists (f, PLit L). split; auto.
  simpl. destruct (F_eq_dec f f); [left; auto|congruence].
Qed.

Lemma gm_lits_iff : forall L s, gm C C_eq_dec (map Lit L) s = true <-> s = L.
Proof. intros L s. rewrite gm_spec. apply gmatch_lits. Qed.

Lemma cell1_faithful : forall a v c,
  In a (atoms psi) -> rep1 (fst a) v c -> cpred1 a c = apred1 a v.
Proof.
  intros [f p] v c Ha Hrep. unfold rep1 in Hrep. subst c. simpl.
  unfold cpred1, apred1, classify. simpl.
  destruct v as [| |s]; [destruct p; reflexivity|destruct p; reflexivity|].
  destruct (in_dec str_eq_dec (g f s) (lits f)) as [Hin|Hin];
    destruct p as [b| |L]; try (destruct b; reflexivity); try reflexivity.
  - destruct (str_eq_dec (g f s) L) as [->|Hne].
    + symmetry. apply gm_lits_iff. reflexivity.
    + symmetry. destruct (gm C C_eq_dec (map Lit L) (g f s)) eqn:E; auto.
      apply gm_lits_iff in E. congruence.
  - symmetry. destruct (gm C C_eq_dec (map Lit L) (g f s)) eqn:E; auto.
    apply gm_lits_iff in E. exfalso. apply Hin. rewrite E. apply lits_complete. exact Ha.
Qed.

Variable cl : claim1 At1.
Hypothesis cl_psi : claim1_form At1 cl = psi.

Theorem scalar_v1_sound : forall t,
  check1 F At1 cell F_eq_dec fst fields1 part1 cpred1 cl [] t = true ->
  forall e, sat F str At1 fst apred1 e psi = true.
Proof.
  intros t H e. rewrite <- cl_psi.
  assert (HF : forall a v c, In a (atoms (claim1_form At1 cl)) -> rep1 (fst a) v c ->
                             cpred1 a c = apred1 a v).
  { intros a v c Ha Hrep. rewrite cl_psi in Ha. apply cell1_faithful; auto. }
  exact (check1_sound F str At1 cell F_eq_dec fst apred1 fields1 part1 cpred1 rep1 cl
           part1_cover HF t H e).
Qed.

End V1Scalar.

(** ** Instance 2: indexed-values-v1 partitions (cells = subsets of the element classes).

    Field value: a finite list of non-null element strings ([_values] drops nulls); a missing
    key, an explicit null and an empty list are all unvalued.  Predicates are existential over
    the elements ([_matches_value]); [exists] tests for a value, [null] for no value.  A cell
    is the set of element classes hit by the elements; [part] enumerates every subset
    (Python: [combinations] over all sizes; here: all subsequences, the same set of subsets). *)
Section V1Indexed.

Variable C : Type.
Hypothesis C_eq_dec : forall x y : C, {x = y} + {x <> y}.
Variable F : Type.
Hypothesis F_eq_dec : forall x y : F, {x = y} + {x <> y}.
Variable g : F -> list C -> list C.

Local Notation str := (list C).
Local Notation At1 := (At1 C F).
Local Notation lits := (lits C C_eq_dec F F_eq_dec).
Local Notation str_eq_dec := (str_eq_dec C C_eq_dec).

Definition ivals (v : fval (list str)) : list str :=
  match v with Str es => es | _ => [] end.

Definition apredI (a : At1) (v : fval (list str)) : bool :=
  match snd a with
  | PExists _ b => Bool.eqb (match ivals v with [] => false | _ => true end) b
  | PNull _ => match ivals v with [] => true | _ => false end
  | PLit _ L => existsb (fun e => gm C C_eq_dec (map Lit L) (g (fst a) e)) (ivals v)
  end.

Inductive klass : Type := KLit (L : str) | KOther.

Definition klass_eq_dec : forall x y : klass, {x = y} + {x <> y}.
Proof. decide equality. apply str_eq_dec. Defined.

Fixpoint subseqs {A : Type} (l : list A) : list (list A) :=
  match l with
  | [] => [[]]
  | x :: l' => map (cons x) (subseqs l') ++ subseqs l'
  end.

Lemma filter_in_subseqs : forall A (p : A -> bool) l, In (filter p l) (subseqs l).
Proof.
  intros A p. induction l as [|x l IH]; simpl; auto.
  apply in_or_app. destruct (p x); [left; apply in_map; exact IH|right; exact IH].
Qed.

Variable psi : form At1.

Definition classes (f : F) : list klass := map KLit (lits psi f) ++ [KOther].
Definition partI (f : F) : list (list klass) := subseqs (classes f).

Definition memS (s : str) (l : list str) : bool := if in_dec str_eq_dec s l then true else false.

Definition hit (f : F) (v : fval (list str)) (k : klass) : bool :=
  match k with
  | KLit L => existsb (fun e => if str_eq_dec (g f e) L then true else false) (ivals v)
  | KOther => existsb (fun e => negb (memS (g f e) (lits psi f))) (ivals v)
  end.

Definition repI (f : F) (v : fval (list str)) (c : list klass) : Prop := c = filter (hit f v) (classes f).

(** [_matches.predicate] on a tuple cell: [bool(value) == expected], [not value],
    [expected in value]. *)
Definition cpredI (a : At1) (c : list klass) : bool :=
  match snd a with
  | PExists _ b => Bool.eqb (match c with [] => false | _ => true end) b
  | PNull _ => match c with [] => true | _ => false end
  | PLit _ L => if in_dec klass_eq_dec (KLit L) c then true else false
  end.

Lemma partI_cover : forall f v, exists c, In c (partI f) /\ repI f v c.
Proof. intros f v. exists (filter (hit f v) (classes f)). split; [apply filter_in_subseqs|reflexivity]. Qed.

Lemma cells_nonempty : forall f v, (filter (hit f v) (classes f) = []) <-> ivals v = [].
Proof.
  intros f v. split.
  - intros H. destruct (ivals v) as [|e es] eqn:Ev; auto. exfalso.
    destruct (in_dec str_eq_dec (g f e) (lits psi f)) as [Hin|Hin].
    + assert (Hk : In (KLit (g f e)) (filter (hit f v) (classes f))).
      { apply filter_In. split.
        - unfold classes. apply in_or_app. left. apply in_map. exact Hin.
        - simpl. rewrite Ev. simpl. destruct (str_eq_dec (g f e) (g f e)); [reflexivity|congruence]. }
      rewrite H in Hk. destruct Hk.
    + assert (Hk : In KOther (filter (hit f v) (classes f))).
      { apply filter_In. split.
        - unfold classes. apply in_or_app. right. left. reflexivity.
        - simpl. rewrite Ev. simpl. unfold memS.
          destruct (in_dec str_eq_dec (g f e) (lits psi f)); [contradiction|reflexivity]. }
      rewrite H in Hk. destruct Hk.
  - intros H.
    destruct (filter (hit f v) (classes f)) as [|k ks] eqn:E; [reflexivity|exfalso].
    assert (Hk : In k (filter (hit f v) (classes f))) by (rewrite E; left; reflexivity).
    apply filter_In in Hk. destruct Hk as [_ Hk].
    destruct k; simpl in Hk; rewrite H in Hk; discriminate.
Qed.

Lemma cellI_faithful : forall a v c,
  In a (atoms psi) -> repI (fst a) v c -> cpredI a c = apredI a v.
Proof.
  intros [f p] v c Ha Hrep. unfold repI in Hrep. subst c. simpl in *.
  unfold cpredI, apredI. simpl.
  pose proof (cells_nonempty f v) as Hne.
  destruct p as [b| |L].
  - destruct (filter (hit f v) (classes f)), (ivals v); simpl; auto;
      destruct Hne as [H1 H2]; try (specialize (H1 eq_refl); discriminate);
      try (specialize (H2 eq_refl); discriminate).
  - destruct (filter (hit f v) (classes f)), (ivals v); simpl; auto;
      destruct Hne as [H1 H2]; try (specialize (H1 eq_refl); discriminate);
      try (specialize (H2 eq_refl); discriminate).
  - assert (HL : In L (lits psi f)) by (apply lits_complete; exact Ha).
    destruct (in_dec klass_eq_dec (KLit L) (filter (hit f v) (classes f))) as [Hin|Hin].
    + apply filter_In in Hin. destruct Hin as [_ Hin]. simpl in Hin.
      symmetry. apply existsb_exists in Hin. apply existsb_exists.
      destruct Hin as [e [He Heq]]. exists e. split; auto.
      destruct (str_eq_dec (g f e) L) as [E|]; [|discriminate]. apply gm_lits_iff. exact E.
    + symmetry. apply not_true_iff_false. intros Hex. apply Hin.
      apply existsb_exists in Hex. destruct Hex as [e [He Hm]]. apply gm_lits_iff in Hm.
      apply filter_In. split.
      * unfold classes. apply in_or_app. left. apply in_map. exact HL.
      * simpl. apply existsb_exists. exists e. split; auto.
        destruct (str_eq_dec (g f e) L); [reflexivity|congruence].
Qed.

Variable cl : claim1 At1.
Hypothesis cl_psi : claim1_form At1 cl = psi.

Theorem indexed_v1_sound : forall t,
  check1 F At1 (list klass) F_eq_dec fst (fields1 C F F_eq_dec psi) partI cpredI cl [] t = true ->
  forall e, sat F (list str) At1 fst apredI e psi = true.
Proof.
  intros t H e. rewrite <- cl_psi.
  assert (HF : forall a v c, In a (atoms (claim1_form At1 cl)) -> repI (fst a) v c ->
                             cpredI a c = apredI a v).
  { intros a v c Ha Hrep. rewrite cl_psi in Ha. apply cellI_faithful; auto. }
  exact (check1_sound F (list str) At1 (list klass) F_eq_dec fst apredI
           (fields1 C F F_eq_dec psi) partI cpredI repI cl
           (fun f v _ => partI_cover f v) HF t H e).
Qed.

End V1Indexed.
