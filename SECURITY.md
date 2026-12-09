# Security policy

RuleProof reads untrusted input: rule files, telemetry, certificates and repository contents.
Please report privately, before public disclosure, through GitHub's private vulnerability
reporting (the repository's **Security** tab, then **Report a vulnerability**):

- a crash, hang or memory blow-up on crafted input;
- an `UNSAT` result, inert-exclusion result or verified certificate that a real event
  contradicts;
- a witness that the matcher accepts but that does not actually match the rule;
- output that lets input escape into a terminal, SARIF viewer or file outside the target
  directory.

A wrong proof is treated as the most serious class of bug. Please attach the rule, the event and
the command you ran. See [docs/concepts/security.md](docs/concepts/security.md) for the controls
in place.
