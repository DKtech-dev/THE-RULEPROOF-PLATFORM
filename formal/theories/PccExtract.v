(* Extraction of the certificate checkers to OCaml (pcc/extracted/pcc_checker.ml).
   nat is extracted to OCaml's int (ExtrOcamlNatInt): state and class numbers in certificates
   are bounded far below max_int, and the driver rejects negative numbers. *)
From RuleProof Require Import Pcc CharStage.
From Coq Require Import Extraction ExtrOcamlBasic ExtrOcamlNatInt ExtrOcamlZInt PeanoNat.
Extraction Language OCaml.
(* Nat.max and Nat.min are structurally recursive on unary nat; extracted naively they recurse
   once per unit of the smaller argument (linear time and stack in state numbers), which made
   large certificates overflow the stack.  Map them to OCaml's max/min on the non-negative ints
   ExtrOcamlNatInt uses (trusted extraction directives, listed in FORMAL_CONTRACT §5). *)
Extract Inlined Constant Init.Nat.max => "Stdlib.max".
Extract Inlined Constant Init.Nat.min => "Stdlib.min".
Extract Inlined Constant PeanoNat.Nat.max => "Stdlib.max".
Extract Inlined Constant PeanoNat.Nat.min => "Stdlib.min".
Extraction "../pcc/extracted/pcc_checker.ml" check_robust check_repair check_least check_evadable
  check_stage check_incl check_chain last_nfa union_nfa
  check_robust_c check_repair_c check_least_c.
