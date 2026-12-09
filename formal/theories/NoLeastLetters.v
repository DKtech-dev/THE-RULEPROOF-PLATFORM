(* NoLeastLetters.v -- Theorem W for a rule over LETTERS under case-insensitive matching
   (RULEPROOF INFINITY research extension).

   NoLeast.v proves the case-insensitive variant for any per-code-point fold that fixes x, y,
   the caret and z, and maps only the caret to the caret.  Those hypotheses do not ask x and y
   to be caseless: a lowercase letter is fixed by lowercase folding even though its uppercase
   partner folds onto it.  This file instantiates the theorem with code points (nat), ASCII
   lowercase folding, and the rule  CommandLine|contains 'ab'  against caret insertion:
   no positive Boolean combination of wildcard patterns, matched case-insensitively, is a least
   or even a minimal robust repair.  No axioms. *)

From Coq Require Import List Arith Bool Lia.
From RuleProof Require Import Glob CaseFold NoLeast.
Import ListNotations.

Definition lower (n : nat) : nat := if (65 <=? n) && (n <=? 90) then n + 32 else n.

Definition a_ := 97.   (* 'a' *)
Definition b_ := 98.   (* 'b' *)
Definition caret := 94.
Definition zero := 48. (* '0' *)

Lemma lower_caret_only : forall c, lower c = caret -> c = caret.
Proof.
  intros c H. unfold lower, caret in *.
  destruct ((65 <=? c) && (c <=? 90)) eqn:E; [|exact H].
  apply andb_true_iff in E. destruct E as [E1 E2].
  apply Nat.leb_le in E1. apply Nat.leb_le in E2. lia.
Qed.

(* Uppercase letters fold onto the rule's letters: the instance is genuinely case-insensitive. *)
Example upper_A : lower 65 = a_. Proof. reflexivity. Qed.
Example upper_B : lower 66 = b_. Proof. reflexivity. Qed.

Definition no_least_letters :=
  no_least_W_ci nat a_ b_ caret zero
    ltac:(discriminate) ltac:(discriminate) ltac:(discriminate)
    ltac:(discriminate) ltac:(discriminate) ltac:(discriminate)
    lower eq_refl eq_refl eq_refl eq_refl lower_caret_only.

Definition no_minimal_letters :=
  no_minimal_W_ci nat a_ b_ caret zero
    ltac:(discriminate) ltac:(discriminate) ltac:(discriminate)
    ltac:(discriminate) ltac:(discriminate) ltac:(discriminate)
    lower eq_refl eq_refl eq_refl eq_refl lower_caret_only.

Definition not_W_letters :=
  Rci_not_W nat a_ b_ caret zero
    ltac:(discriminate) ltac:(discriminate) ltac:(discriminate)
    ltac:(discriminate) ltac:(discriminate) ltac:(discriminate)
    lower eq_refl eq_refl eq_refl eq_refl.

Check no_least_letters.
Check no_minimal_letters.
Check not_W_letters.
Print Assumptions no_least_letters.
Print Assumptions no_minimal_letters.
Print Assumptions not_W_letters.
