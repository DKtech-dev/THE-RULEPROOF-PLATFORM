## RuleProof Platform: the complete project

RuleProof answers questions about Sigma detection rules that hold for **every possible event**, and backs each answer with evidence you can check yourself.

### Semantic review of rules and edits
- `check`, `diff`, `review`, `overlap`, `exclusions`, `repair` and `assure`. They answer whether a rule can fire, what an edit did to detection, which rules duplicate others, and whether an attacker can hide in an exclusion.
- Every answer carries a replayed example event or an exported certificate, checked without the solver.
- 10,415 SigmaHQ edits analysed, and 80.6% of detection-changing edits given a verdict. No answer was contradicted by Z3, a separately written oracle, a second certificate checker or RSigma.

### Certified robustness against command-line obfuscation
- Decides whether a rule detects every obfuscation of every matched command line, against a symbolic-transducer model of ArgFuscator (10 modifiers, 71 profiles).
- Computes the least repair. ROBUST verdicts and least repairs are accepted only with a certificate verified by a checker extracted from Coq.
- 457 of 581 SigmaHQ command-line units are evadable, and 5 stay certified robust under renaming. Theorem W shows that Sigma's wildcard fragment can admit no least repair at all.

### Also included
- A Coq development with no axioms, and two extracted or separately written checkers.
- The browser playground, CI integration (SARIF, a GitHub Action, pre-commit hooks) and an offline HTML assurance report.
- Experiment drivers, registries and aggregate results.

### Install
```bash
git clone https://github.com/DKtech-dev/THE-RULEPROOF-PLATFORM.git
cd THE-RULEPROOF-PLATFORM
python -m pip install -e '.[test]'
python -m pytest -q
```
