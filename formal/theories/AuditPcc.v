(* Assumptions of the INFINITY theorems (Pcc.v). Each must print
   "Closed under the global context". *)
From RuleProof Require Import Pcc.
Local Example audit_group_spec : True. Proof. idtac "[group_spec]". exact I. Qed.
Print Assumptions group_spec.
Local Example audit_inset_spec : True. Proof. idtac "[inset_spec]". exact I. Qed.
Print Assumptions inset_spec.
Local Example audit_incl_iv_spec : True. Proof. idtac "[incl_iv_spec]". exact I. Qed.
Print Assumptions incl_iv_spec.
Local Example audit_expand_spec : True. Proof. idtac "[expand_spec]". exact I. Qed.
Print Assumptions expand_spec.
Local Example audit_img_ipath : True. Proof. idtac "[img_ipath]". exact I. Qed.
Print Assumptions img_ipath.
Local Example audit_moves_sound : True. Proof. idtac "[moves_sound]". exact I. Qed.
Print Assumptions moves_sound.
Local Example audit_moves_complete : True. Proof. idtac "[moves_complete]". exact I. Qed.
Print Assumptions moves_complete.
Local Example audit_stage_ok : True. Proof. idtac "[stage_ok]". exact I. Qed.
Print Assumptions stage_ok.
Local Example audit_eclose_sound : True. Proof. idtac "[eclose_sound]". exact I. Qed.
Print Assumptions eclose_sound.
Local Example audit_post_sound : True. Proof. idtac "[post_sound]". exact I. Qed.
Print Assumptions post_sound.
Local Example audit_incl_ok : True. Proof. idtac "[incl_ok]". exact I. Qed.
Print Assumptions incl_ok.
Local Example audit_union_lang : True. Proof. idtac "[union_lang]". exact I. Qed.
Print Assumptions union_lang.
Local Example audit_chain_ok : True. Proof. idtac "[chain_ok]". exact I. Qed.
Print Assumptions chain_ok.
Local Example audit_robust_ok : True. Proof. idtac "[robust_ok]". exact I. Qed.
Print Assumptions robust_ok.
Local Example audit_repair_ok : True. Proof. idtac "[repair_ok]". exact I. Qed.
Print Assumptions repair_ok.
Local Example audit_least_ok : True. Proof. idtac "[least_ok]". exact I. Qed.
Print Assumptions least_ok.
Local Example audit_accepts_ok : True. Proof. idtac "[accepts_ok]". exact I. Qed.
Print Assumptions accepts_ok.
Local Example audit_reject_ok : True. Proof. idtac "[reject_ok]". exact I. Qed.
Print Assumptions reject_ok.
Local Example audit_tr_ok_sound : True. Proof. idtac "[tr_ok_sound]". exact I. Qed.
Print Assumptions tr_ok_sound.
Local Example audit_wchain_sound : True. Proof. idtac "[wchain_sound]". exact I. Qed.
Print Assumptions wchain_sound.
Local Example audit_evadable_ok : True. Proof. idtac "[evadable_ok]". exact I. Qed.
Print Assumptions evadable_ok.
Local Example audit_least_repair : True. Proof. idtac "[least_repair]". exact I. Qed.
Print Assumptions least_repair.
Local Example audit_rho_idempotent_iff : True. Proof. idtac "[rho_idempotent_iff]". exact I. Qed.
Print Assumptions rho_idempotent_iff.
Local Example audit_cl_least_closed : True. Proof. idtac "[cl_least_closed]". exact I. Qed.
Print Assumptions cl_least_closed.
Local Example audit_one_shot_suffices : True. Proof. idtac "[one_shot_suffices]". exact I. Qed.
Print Assumptions one_shot_suffices.
Local Example audit_one_shot_iff : True. Proof. idtac "[one_shot_iff]". exact I. Qed.
Print Assumptions one_shot_iff.
Local Example audit_iterated_robust_iff : True. Proof. idtac "[iterated_robust_iff]". exact I. Qed.
Print Assumptions iterated_robust_iff.
