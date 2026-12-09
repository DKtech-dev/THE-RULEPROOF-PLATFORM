(** * Audit.v -- prints the assumptions of every main theorem.  "Closed under the global
    context" means the theorem depends on no axiom and no admitted lemma; all modelling
    parameters (field and character types, atom semantics, the fold, the emptiness oracle in
    the generic v2 theorem) are universally quantified in the theorem statements. *)
From RuleProof Require Import Kleene Events CertV2 Glob PosSet ScalarOracle CertV1 CaseFold NumRep Example Robust.

(* Part 1/2: formulas and strong Kleene evaluation *)
Local Example audit_eval3_sound : True. Proof. idtac "[eval3_sound]". exact I. Qed.
Print Assumptions eval3_sound.
Local Example audit_eval3_mono : True. Proof. idtac "[eval3_mono]". exact I. Qed.
Print Assumptions eval3_mono.
Local Example audit_decide_and : True. Proof. idtac "[decide_and]". exact I. Qed.
Print Assumptions decide_and.
Local Example audit_decide_or : True. Proof. idtac "[decide_or]". exact I. Qed.
Print Assumptions decide_or.
Local Example audit_three_and : True. Proof. idtac "[three_and]". exact I. Qed.
Print Assumptions three_and.
Local Example audit_of_eval_one : True. Proof. idtac "[of_eval_one]". exact I. Qed.
Print Assumptions of_eval_one.
Local Example audit_of_eval_all : True. Proof. idtac "[of_eval_all]". exact I. Qed.
Print Assumptions of_eval_all.
Local Example audit_eval3_bind : True. Proof. idtac "[eval3_bind]". exact I. Qed.
Print Assumptions eval3_bind.
Local Example audit_finite_witness : True. Proof. idtac "[finite_witness]". exact I. Qed.
Print Assumptions finite_witness.
(* Part 3: v2 decision-tree certificates (abstract oracle) *)
Local Example audit_closed_py_iff : True. Proof. idtac "[closed_py_iff]". exact I. Qed.
Print Assumptions closed_py_iff.
Local Example audit_check_sound : True. Proof. idtac "[check_sound]". exact I. Qed.
Print Assumptions check_sound.
Local Example audit_v2_unsat_sound : True. Proof. idtac "[v2_unsat_sound]". exact I. Qed.
Print Assumptions v2_unsat_sound.
Local Example audit_v2_subsumes_sound : True. Proof. idtac "[v2_subsumes_sound]". exact I. Qed.
Print Assumptions v2_subsumes_sound.
Local Example audit_v2_equiv_sound : True. Proof. idtac "[v2_equiv_sound]". exact I. Qed.
Print Assumptions v2_equiv_sound.
Local Example audit_v2_subsumes_sound_sets : True. Proof. idtac "[v2_subsumes_sound_sets]". exact I. Qed.
Print Assumptions v2_subsumes_sound_sets.
(* Part 3: v2 with the concrete scalar oracle (no oracle hypothesis) *)
Local Example audit_scalar_empty_sound : True. Proof. idtac "[scalar_empty_sound]". exact I. Qed.
Print Assumptions scalar_empty_sound.
Local Example audit_scalar_v2_sound : True. Proof. idtac "[scalar_v2_sound]". exact I. Qed.
Print Assumptions scalar_v2_sound.
Local Example audit_scalar_v2_subsumes : True. Proof. idtac "[scalar_v2_subsumes]". exact I. Qed.
Print Assumptions scalar_v2_subsumes.
Local Example audit_scalar_v2_unsat : True. Proof. idtac "[scalar_v2_unsat]". exact I. Qed.
Print Assumptions scalar_v2_unsat.
Local Example audit_scalar_v2_equiv : True. Proof. idtac "[scalar_v2_equiv]". exact I. Qed.
Print Assumptions scalar_v2_equiv.
Local Example audit_settled_item_py : True. Proof. idtac "[settled_item_py]". exact I. Qed.
Print Assumptions settled_item_py.
Local Example audit_item_val_py : True. Proof. idtac "[item_val_py]". exact I. Qed.
Print Assumptions item_val_py.
(* Part 3: v1 finite-partition certificates *)
Local Example audit_check1_sound : True. Proof. idtac "[check1_sound]". exact I. Qed.
Print Assumptions check1_sound.
Local Example audit_scalar_v1_sound : True. Proof. idtac "[scalar_v1_sound]". exact I. Qed.
Print Assumptions scalar_v1_sound.
Local Example audit_indexed_v1_sound : True. Proof. idtac "[indexed_v1_sound]". exact I. Qed.
Print Assumptions indexed_v1_sound.
(* Part 4: wildcard languages *)
Local Example audit_gm_spec : True. Proof. idtac "[gm_spec]". exact I. Qed.
Print Assumptions gm_spec.
Local Example audit_small_model : True. Proof. idtac "[small_model]". exact I. Qed.
Print Assumptions small_model.
Local Example audit_small_model_pos_neg : True. Proof. idtac "[small_model_pos_neg]". exact I. Qed.
Print Assumptions small_model_pos_neg.
Local Example audit_cacc_correct : True. Proof. idtac "[cacc_correct]". exact I. Qed.
Print Assumptions cacc_correct.
Local Example audit_csettled_correct : True. Proof. idtac "[csettled_correct]". exact I. Qed.
Print Assumptions csettled_correct.
Local Example audit_macc_correct : True. Proof. idtac "[macc_correct]". exact I. Qed.
Print Assumptions macc_correct.
Local Example audit_closed_ok_empty : True. Proof. idtac "[closed_ok_empty]". exact I. Qed.
Print Assumptions closed_ok_empty.
Local Example audit_search_empty_sound : True. Proof. idtac "[search_empty_sound]". exact I. Qed.
Print Assumptions search_empty_sound.
Local Example audit_explore_closed : True. Proof. idtac "[explore_closed]". exact I. Qed.
Print Assumptions explore_closed.
Local Example audit_text_empty_sound_all : True. Proof. idtac "[text_empty_sound_all]". exact I. Qed.
Print Assumptions text_empty_sound_all.
(* Part 5: witnesses and redundancy *)
Local Example audit_witness_refutes_subsumption : True. Proof. idtac "[witness_refutes_subsumption]". exact I. Qed.
Print Assumptions witness_refutes_subsumption.
Local Example audit_subsumes_iff_unsat : True. Proof. idtac "[subsumes_iff_unsat]". exact I. Qed.
Print Assumptions subsumes_iff_unsat.
Local Example audit_equiv_iff_two_unsat : True. Proof. idtac "[equiv_iff_two_unsat]". exact I. Qed.
Print Assumptions equiv_iff_two_unsat.
Local Example audit_redundant_iff_unsat_checks : True. Proof. idtac "[redundant_iff_unsat_checks]". exact I. Qed.
Print Assumptions redundant_iff_unsat_checks.
Local Example audit_redundant_both_irrelevant : True. Proof. idtac "[redundant_both_irrelevant]". exact I. Qed.
Print Assumptions redundant_both_irrelevant.
(* Part 6: case folding *)
Local Example audit_ci_iff : True. Proof. idtac "[ci_iff]". exact I. Qed.
Print Assumptions ci_iff.
Local Example audit_ci_folded_pattern : True. Proof. idtac "[ci_folded_pattern]". exact I. Qed.
Print Assumptions ci_folded_pattern.
Local Example audit_image_iff_fixed : True. Proof. idtac "[image_iff_fixed]". exact I. Qed.
Print Assumptions image_iff_fixed.
(* Numeric and IPv4 representatives (certificate._representatives) *)
Local Example audit_num_reps_complete : True. Proof. idtac "[num_reps_complete]". exact I. Qed.
Print Assumptions num_reps_complete.
Local Example audit_python_num_reps_complete : True. Proof. idtac "[python_num_reps_complete]". exact I. Qed.
Print Assumptions python_num_reps_complete.
Local Example audit_ipv4_reps_complete : True. Proof. idtac "[ipv4_reps_complete]". exact I. Qed.
Print Assumptions ipv4_reps_complete.
Local Example audit_python_ipv4_reps_complete : True. Proof. idtac "[python_ipv4_reps_complete]". exact I. Qed.
Print Assumptions python_ipv4_reps_complete.
(* Computed examples *)
Local Example audit_example_subsumes : True. Proof. idtac "[example_subsumes]". exact I. Qed.
Print Assumptions example_subsumes.
Local Example audit_example_dead : True. Proof. idtac "[example_dead]". exact I. Qed.
Print Assumptions example_dead.

(* Research extension: obfuscation-robustness meta-theory (Robust.v) *)
Local Example audit_eval_subst : True. Proof. idtac "[eval_subst]". exact I. Qed.
Print Assumptions eval_subst.
Local Example audit_universal_reduction : True. Proof. idtac "[universal_reduction]". exact I. Qed.
Print Assumptions universal_reduction.
Local Example audit_universal_reduction_converse : True. Proof. idtac "[universal_reduction_converse]". exact I. Qed.
Print Assumptions universal_reduction_converse.
Local Example audit_universal_reduction_iff : True. Proof. idtac "[universal_reduction_iff]". exact I. Qed.
Print Assumptions universal_reduction_iff.
Local Example audit_image_cover : True. Proof. idtac "[image_cover]". exact I. Qed.
Print Assumptions image_cover.
Local Example audit_image_conj : True. Proof. idtac "[image_conj]". exact I. Qed.
Print Assumptions image_conj.
Local Example audit_closed_conj : True. Proof. idtac "[closed_conj]". exact I. Qed.
Print Assumptions closed_conj.
Local Example audit_widen_mono : True. Proof. idtac "[widen_mono]". exact I. Qed.
Print Assumptions widen_mono.
Local Example audit_hardening_p1 : True. Proof. idtac "[hardening_p1]". exact I. Qed.
Print Assumptions hardening_p1.
Local Example audit_hardening_p3 : True. Proof. idtac "[hardening_p3]". exact I. Qed.
Print Assumptions hardening_p3.
Local Example audit_hardening_sound : True. Proof. idtac "[hardening_sound]". exact I. Qed.
Print Assumptions hardening_sound.
