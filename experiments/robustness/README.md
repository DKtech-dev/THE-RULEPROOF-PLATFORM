# Obfuscation-robustness of detection rules

This directory holds a research extension of RuleProof (developed on an isolated branch; not part
of the Computers & Security submission). It asks a question the published RuleProof does not: a
rule reasons over *every* event in the reference semantics, but treats a command line as an
opaque string — can an adversary rewrite a command the rule matches into an **execution-equivalent
surface form the rule misses**, and can that be *decided* (proved robust, or witnessed evadable)
rather than sampled?

The method and its soundness are documented in `src/ruleproof/obfuscation.py`,
`src/ruleproof/robustness.py`, `src/ruleproof/robustness_cert.py`, and
`docs/concepts/obfuscation-robustness.md`.

## External corpora (pinned, not redistributed)

The experiments read three external projects at the commits below. None of their data is
committed here (AMIDES is GPL-3.0, ArgFuscator GPL-3.0, SigmaHQ uses the Detection Rule License);
regenerate the inputs with the scripts.

| Project | Commit | Role |
|---|---|---|
| SigmaHQ/sigma | `9688134317a26242bf6e3a1a047e2a4451fcd648` (2026-12-02) | rules under test (`rules/windows/process_creation`) |
| wietze/ArgFuscator.net | `aeca415b04f40246232bb3c37798f54664c5c940` | per-executable, binary-validated obfuscation models |
| fkie-cad/amides | HEAD at time of run | real attack command lines (USENIX Security 2024 artifact) |

## Reproduce

```bash
# clone the pinned corpora somewhere (EXT), then:
python extract_amides.py --amides $EXT/amides/data/sigma/events/windows/process_creation --out data/
python exp_robustness_sound.py   --rules $EXT/sigma/rules/windows/process_creation \
    --attacks data/amides_matches.json --models $EXT/argfuscator/models --out data/
python exp_windash_gap.py        --rules $EXT/sigma/rules/windows/process_creation \
    --models $EXT/argfuscator/models --out data/
python exp_robustness_corpus.py  --rules $EXT/sigma/rules/windows/process_creation \
    --attacks data/amides_matches.json --out data/   # tool-agnostic declared-class coverage
python amides_fidelity.py        --amides $EXT/amides --models $EXT/argfuscator/models
```

### Exact-generator experiments (current)

These supersede `exp_robustness_sound.py` and `exp_windash_gap.py` (see
`docs/robustness-correction.md`). They model all ten of ArgFuscator's modifiers (the default,
`--modifiers all`); `--modifiers six` drops Regex, ReorderArgs, Shorthands and UrlTransformer
(the previous model) and `--modifiers regular` keeps the original four (CharacterInsertion,
OptionCharSubstitution, QuoteInsertion, RandomCase), for the ablations.

```bash
# per-command decision on real AMIDES attacks (layer A) and solver-derived seeds (layer B)
python exp_exact.py     --rules $EXT/sigma/rules/windows/process_creation \
    --attacks data/amides_matches.json --models $EXT/argfuscator/models --out $OUT/exact
# universal (all matched events) decision, certified hardening, benign cost
python exp_universal.py --rules $EXT/sigma/rules/windows/process_creation \
    --models $EXT/argfuscator/models --benign $EXT/amides/data/socbed/process_creation/all \
    --out $OUT/universal --jobs 4 --timeout 300
# end-to-end: sampled, independently replayed obfuscations of real attacks, original vs hardened
python exp_recall.py    --records $OUT/universal/universal_records.jsonl \
    --attacks data/amides_matches.json --models $EXT/argfuscator/models \
    --rules $EXT/sigma/rules/windows/process_creation --out $OUT/recall
# independent cross-check of every ROBUST verdict and every hardened rule's P1/P3, by sampled
# matched commands, the exact per-command decision and forward simulation with the matcher
python exp_crosscheck.py --records $OUT/universal/universal_records.jsonl \
    --rules $EXT/sigma/rules/windows/process_creation --models $EXT/argfuscator/models \
    --out $OUT/crosscheck --jobs 4 --timeout 300
# ablations: append --modifiers six or --modifiers regular (and a different --out) to each command
```

`exp_universal.py` runs each (rule, tool) pair in its own process with a wall-clock limit
(`--timeout`, seconds, per profile and domain; hardening gets twice that per profile; a pair still
running 60 s past its total is killed and recorded as a timeout). Timeouts are reported, never
counted as ROBUST. The committed summaries are `data/universal_summary*.json`,
`data/exact_summary*.json`, `data/recall_summary*.json` and `data/crosscheck_summary*.json`.

## What each script decides

- `exp_robustness_sound.py` — **the sound result.** Every evasion is produced only under the
  obfuscation classes ArgFuscator validated against the command's actual executable, so the
  witness's execution-equivalence rests on that published validation. Two layers: real AMIDES
  attack commands (layer A) and corpus coverage gated by each rule's named target tool (layer B).
- `exp_windash_gap.py` — RuleProof proves that SigmaHQ's own `windash` countermeasure (pySigma
  expands a lead `-`/`/` to exactly `- / U+2013 U+2014 U+2015`) does not stop option-lead
  obfuscation: tools accept further Unicode leads (U+2212, U+2010), and an inner quote defeats a
  `windash` `contains` regardless.
- `exp_robustness_corpus.py` — a tool-agnostic pass over the whole rule set under each declared
  class. Useful for coverage, but its evasions assume the class holds for the tool; treat the
  ArgFuscator-gated `sound` result as the defensible one.
- `amides_fidelity.py` — checks the obfuscation model against the five public AMIDES evasions:
  which are members of the regular closure, and which use richer argument-structure equivalences
  outside it (reported honestly).

Results are written to `data/`; only summary counts and a small curated set of illustrative
witnesses are committed (`data/*summary*.json`, `data/windash_gap.json`,
`data/curated_examples.json`). The full per-pair outputs regenerate from the pinned sources.
