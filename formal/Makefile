# Build: `make` (incremental) or `make clean all` / `./build.sh` (from scratch, writes build.log).
COQC  ?= coqc
FLAGS := -R theories RuleProof
T     := theories

VO := $(T)/Kleene.vo $(T)/Events.vo $(T)/CertV2.vo $(T)/Glob.vo $(T)/PosSet.vo \
      $(T)/ScalarOracle.vo $(T)/CertV1.vo $(T)/CaseFold.vo $(T)/NumRep.vo $(T)/Robust.vo $(T)/Example.vo $(T)/Audit.vo \
      $(T)/Pcc.vo $(T)/AuditPcc.vo $(T)/PccExtract.vo $(T)/NoLeast.vo $(T)/ClassAbs.vo $(T)/CharStage.vo $(T)/NoLeastLetters.vo $(T)/BoundedW.vo \
      $(T)/BooleanW.vo $(T)/InclComplete.vo $(T)/StageComplete.vo

all: $(VO)

$(T)/%.vo: $(T)/%.v
	$(COQC) $(FLAGS) $<

$(T)/Events.vo: $(T)/Kleene.vo
$(T)/CertV2.vo: $(T)/Kleene.vo $(T)/Events.vo
$(T)/PosSet.vo: $(T)/Glob.vo
$(T)/ScalarOracle.vo: $(T)/Kleene.vo $(T)/Events.vo $(T)/Glob.vo $(T)/PosSet.vo $(T)/CertV2.vo
$(T)/CertV1.vo: $(T)/Kleene.vo $(T)/Events.vo $(T)/Glob.vo
$(T)/CaseFold.vo: $(T)/Glob.vo
$(T)/Example.vo: $(T)/ScalarOracle.vo
$(T)/Audit.vo: $(T)/Example.vo $(T)/CertV1.vo $(T)/CaseFold.vo $(T)/NumRep.vo $(T)/Robust.vo

# No Admitted / admit / Axiom / Parameter / Abort anywhere in the sources.
check:
	@! grep -nE '\b(Admitted|admit|Axiom|Axioms|Parameter|Parameters|Conjecture|Abort)\b' $(T)/*.v \
	  || (echo "forbidden proof gap found" && false)
	@echo "no Admitted/admit/Axiom/Parameter/Abort in sources"

clean:
	rm -f $(T)/*.vo $(T)/*.vok $(T)/*.vos $(T)/*.glob $(T)/.*.aux .lia.cache

.PHONY: all check clean

$(T)/AuditPcc.vo: $(T)/Pcc.vo
$(T)/PccExtract.vo: $(T)/Pcc.vo $(T)/CharStage.vo
$(T)/NoLeast.vo: $(T)/Glob.vo $(T)/CaseFold.vo
$(T)/ClassAbs.vo: $(T)/Pcc.vo
$(T)/CharStage.vo: $(T)/ClassAbs.vo
$(T)/NoLeastLetters.vo: $(T)/NoLeast.vo
$(T)/BoundedW.vo: $(T)/Glob.vo $(T)/CaseFold.vo $(T)/NoLeast.vo
$(T)/BooleanW.vo: $(T)/Glob.vo $(T)/NoLeast.vo
$(T)/InclComplete.vo: $(T)/Pcc.vo
$(T)/StageComplete.vo: $(T)/Pcc.vo $(T)/InclComplete.vo
