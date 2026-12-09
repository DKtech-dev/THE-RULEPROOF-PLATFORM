(** * Example.v -- the v2 checker model runs: concrete certificates checked by computation.

    Characters and field names are natural numbers (think: code points); [fresh] returns one
    more than the largest character, which never occurs in the list.  The case-normalisation
    [g] stays ABSTRACT: the checker never looks at it, so every theorem below holds for every
    normalisation (cased fields: identity; folded fields: matcher._fold). *)

From Coq Require Import List Bool Arith Lia.
From RuleProof Require Import Kleene Events Glob PosSet CertV2 ScalarOracle.
Import ListNotations.

Definition fresh_nat (l : list nat) : nat := S (list_max l).

Lemma fresh_nat_spec : forall l, ~ In (fresh_nat l) l.
Proof.
  intros l H. unfold fresh_nat in H.
  assert (Hall : Forall (fun k => k <= list_max l) l) by (apply list_max_le; lia).
  rewrite Forall_forall in Hall. specialize (Hall _ H). lia.
Qed.

Notation item := (item nat).
Notation MWild := (MWild nat).
Notation mkItem := (mkItem nat).

(* character codes: 1 = 'a', 2 = 'b', 3 = 'c' *)
Definition contains (s : list nat) : pattern nat := Star :: map Lit s ++ [Star].
Definition startswith (s : list nat) : pattern nat := map Lit s ++ [Star].
Definition exact (s : list nat) : pattern nat := map Lit s.
Definition one_value (p : pattern nat) : item := mkItem false [[MWild p]].

Definition fld : nat := 0.

Definition fuel : nat := 4000.

Definition chk (tbl : list (nat * item)) (cl : claim) (t : cert nat) : bool :=
  check nat (nat * item) Nat.eq_dec fst tbl (scalar_empty nat Nat.eq_dec fresh_nat nat fuel) cl [] t.

Notation rsat_ex g := (rsat nat (list nat) (nat * item) fst (apred nat Nat.eq_dec nat g)).

(** ** Example 1: "f|contains: ab" is subsumed by "f|contains: b". *)
Definition tbl1 : list (nat * item) := [(fld, one_value (contains [1; 2])); (fld, one_value (contains [2]))].
Definition cert1 : cert nat := CSplit 0 CLeaf (CSplit 1 (CEmpty fld) CLeaf).

Lemma cert1_accepted : chk tbl1 (CSubsumes (FAtom 0) (FAtom 1)) cert1 = true.
Proof. vm_compute. reflexivity. Qed.

Theorem example_subsumes : forall (g : nat -> list nat -> list nat) e,
  rsat_ex g tbl1 e (FAtom 0) = true -> rsat_ex g tbl1 e (FAtom 1) = true.
Proof.
  intros g. apply (scalar_v2_subsumes nat Nat.eq_dec fresh_nat fresh_nat_spec nat Nat.eq_dec g fuel
                     tbl1 (FAtom 0) (FAtom 1) cert1 cert1_accepted).
Qed.

(** The converse claim is false ("b" does not contain "ab"); the analogous tree is rejected
    because its emptiness leaf is realizable. *)
Lemma cert1_converse_rejected :
  chk tbl1 (CSubsumes (FAtom 1) (FAtom 0)) (CSplit 1 CLeaf (CSplit 0 (CEmpty fld) CLeaf)) = false.
Proof. vm_compute. reflexivity. Qed.

(** A leaf that does not close is rejected. *)
Lemma open_leaf_rejected : chk tbl1 (CSubsumes (FAtom 0) (FAtom 1)) CLeaf = false.
Proof. vm_compute. reflexivity. Qed.

(** ** Example 2: a dead rule: "f|startswith: ab" and "f: c" (one map, two items). *)
Definition tbl2 : list (nat * item) := [(fld, one_value (startswith [1; 2])); (fld, one_value (exact [3]))].
Definition cert2 : cert nat := CSplit 0 CLeaf (CSplit 1 CLeaf (CEmpty fld)).

Lemma cert2_accepted : chk tbl2 (CUnsat (FAnd (FAtom 0) (FAtom 1))) cert2 = true.
Proof. vm_compute. reflexivity. Qed.

Theorem example_dead : forall (g : nat -> list nat -> list nat) e,
  rsat_ex g tbl2 e (FAnd (FAtom 0) (FAtom 1)) = false.
Proof.
  intros g. apply (scalar_v2_unsat nat Nat.eq_dec fresh_nat fresh_nat_spec nat Nat.eq_dec g fuel
                     tbl2 _ cert2 cert2_accepted).
Qed.

(** ** Example 3: "f|contains|all: [a, b]" and not "f|contains: ab" and not "f|contains: ba"
    is satisfiable ("acb"): every candidate certificate of unsatisfiability is rejected. *)
Definition tbl3 : list (nat * item) :=
  [(fld, mkItem true [[MWild (contains [1])]; [MWild (contains [2])]]);
   (fld, one_value (contains [1; 2])); (fld, one_value (contains [2; 1]))].

Lemma cert3_rejected :
  chk tbl3 (CUnsat (FAnd (FAtom 0) (FAnd (FNot (FAtom 1)) (FNot (FAtom 2)))))
      (CSplit 0 CLeaf (CSplit 1 CLeaf (CSplit 2 (CEmpty fld) CLeaf))) = false.
Proof. vm_compute. reflexivity. Qed.

(** ... while the same rule with "f|contains: ab" positive and "f|contains: a" negated is
    dead. *)
Definition tbl4 : list (nat * item) := [(fld, one_value (contains [1; 2])); (fld, one_value (contains [1]))].
Lemma cert4_accepted :
  chk tbl4 (CUnsat (FAnd (FAtom 0) (FNot (FAtom 1)))) (CSplit 0 CLeaf (CSplit 1 (CEmpty fld) CLeaf)) = true.
Proof. vm_compute. reflexivity. Qed.

(** ** Example 4: null / exists atoms: "f: null" and "f|exists: true" overlap only on an explicit
    null, so "f|exists: false" is subsumed by "f: null". *)
Definition tbl5 : list (nat * item) :=
  [(fld, mkItem false [[MExists nat false]]); (fld, mkItem false [[MNull nat]])].
Lemma cert5_accepted :
  chk tbl5 (CSubsumes (FAtom 0) (FAtom 1)) (CSplit 0 CLeaf (CSplit 1 (CEmpty fld) CLeaf)) = true.
Proof. vm_compute. reflexivity. Qed.
