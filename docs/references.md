# References

"Read" means the page or paper landing page/HTML was fetched and read during this project
(2026-11-29). Items marked *prior knowledge* were not re-verified.

## Research
1. R. Uetz, M. Herzog, L. Hackländer, S. Schwarz, M. Henze. *You Cannot Escape Me: Detecting Evasions of SIEM Rules in Enterprise Networks.* USENIX Security 2024. arXiv:2311.10197. Read. Manual study: 129 of 292 Windows process-creation rules evadable via command-line manipulation of the selection.
2. *The Exclusion Ratchet* (2026). arXiv:2608.31062. Read. Corpus study of exclusion accumulation in SigmaHQ; 64.1 % of path-valued exclusion literals satisfiable by an unprivileged process, by directory-anchor class.
3. Virkud et al. *Credible Threat Detection?* USENIX Security 2026. Read (landing page). Contribution dynamics and rule duplication in public rule sets.
4. *RuleGenie* (2025). arXiv:2505.06701. Read. LLM + embedding approach to redundant SIEM rules; no formal guarantees.
5. lolcads, *Evading Sigma* (2025, blog). Read. Manual evasion walkthrough.
6. Long & Evans, rule-evolution study. Read (abstract). Structure of rule changes over time.

## Specifications and software
7. Sigma specification and SigmaHQ rule repository, https://github.com/SigmaHQ/sigma — commit ddf1d4f87fd283513ac1dbf7e178c8a4064047df. Read (source).
8. pySigma 2.1.2 (`sigma/types.py`, `sigma/modifiers.py`) — reference implementation used for the wildcard/escape and modifier semantics. Read (source).
9. pySigma-backend-sqlite 2.3.0 — translation target for E6; its README documents the COLLATE NOCASE table contract. Read (source and README).
10. Nextron Systems evtx-baseline v0.8.5 (win11-client) — benign Windows 11 baseline used for E4. Read (release assets).
11. RSigma (rsigma.io) — Rust Sigma engine with lint/tune/backtest/diff. Read (site pages).
12. sigma-blindspot (https://github.com/AbrASM1/sigma-blindspot, commit 6405134, 2026-10-27) — telemetry-coverage checker with a Z3 prover for self-contradictory rules (`RULE_UNSAT`) and dead top-level branches (`PARTIAL`). Read (source). detection-coverage-audit — telemetry-coverage checker. Read (README).
13. Z3 theorem prover (z3-solver 5.4.1.0) — differential oracle in tests. Used.
14. SARIF 2.1.0, OASIS — output format of `--sarif`. *Prior knowledge.*
15. K. Thompson, *Regular expression search algorithm*, CACM 1968 — NFA construction. *Prior knowledge.*
