# Documentation

**Start here:** the [project README](../README.md), then the [release scope](release.md).

## Reference
- [Command reference](reference/cli.md): every command and option, generated from the parser, with exit codes.

## Guides
- [Getting started](guides/getting-started.md): install, then check, diff, overlap, exclusions and a verified proof in ten minutes.
- [Repair review](guides/repair.md): fixing noisy exclusions without opening holes or paging analysts.
- [Certificates](guides/certificates.md): exporting proofs and checking them independently.
- [CI integration](guides/ci.md): pull-request review, policy file, GitHub Action, pre-commit.
- [Rule-set assurance](guides/assurance.md): duplicate and redundant rules, and the offline assurance report.

## Concepts
- [Semantics](concepts/semantics.md): exactly what a result means.
- [Support matrix](concepts/support-matrix.md): every construct by parse, replay, decision, certificate and backend.
- [Formal model and proofs](concepts/theorems.md): definitions, theorems and their assumptions.
- [Threat model](concepts/threat-model.md): attacker levels, catalogues and capability bounds.
- [Architecture](concepts/architecture.md) and [algorithms](concepts/algorithms.md).
- [Security controls](concepts/security.md) and [limitations](concepts/limitations.md).

## Evidence
- [Confirmatory validation results](validation-confirmatory.md) (1.0.0rc3): every number of the
  runs at the frozen commit, generated from the result files, with the deviations disclosed.
- [Benchmarks](benchmarks.md): every measurement with its method; the generated
  [validation results](validation-results.md) of 1.0.0rc2; the [protocol](benchmark-protocol.md)
  written before the 1.0.0rc2 and 1.0.0rc3 confirmatory runs; the [technical report](report.md).
- [Evidence index](evidence/claims.yml): every public figure with its source, checked by
  `scripts/check_claims.py`.
- [Competitive analysis](competitive-analysis.md): what existing tools and research cover, from primary sources.
- [Reports](reports/): maintainer-ready drafts of defects found in other projects (not submitted).
- [Reproducing the results](reproduce.md) and [data provenance](data-provenance.md).
- [References](references.md).

## History
- Audit records for [1.0.0rc1](history/audit-1.0.0rc1.md) and [1.0.0rc2](history/audit-1.0.0rc2.md):
  every defect found by adversarial review, with its correction and regression test.
- The [changelog](../CHANGELOG.md).
