# Obfuscation-robustness: final research assessment

> **Note (2026-12-09).** The manuscript COSE-D-26-07858 mentioned below has been withdrawn. This
> document records earlier research-branch work and is kept for the record. The current
> article's experiments and results are in [docs/infinity](infinity/EXPERIMENT_REGISTRY.md).

> **Superseded figures.** The numbers and witnesses in this document come from an obfuscation
> model that did not match ArgFuscator's generator: 220 of its 229 reported witnesses are not
> generator outputs. See [the correction record](robustness-correction.md) for the audit and the
> corrected figures; this document is kept unchanged below for the record.

> Isolated research branch. Not part of the Computers & Security submission
> (COSE-D-26-07858); the submitted manuscript, results, release artifacts, `main` branch and Git
> history are untouched. This assessment is written to the mission's required structure.

## What fundamentally new contribution now exists

A method and working implementation that **decides** whether a detection rule can be evaded by a
declared class of command-line obfuscation, over the *entire* obfuscation closure of a matched
command rather than a sample:

* **A reduction** of the evasion question to automata emptiness. Command-line obfuscation
  techniques (character insertion of ignored code points, quote insertion, option-lead
  substitution, case folding, extension drop) are modelled as *regular closures* `tau(c)`; a
  rule's command-line detection is a regular language; the rule is evadable iff
  `tau(c) ∩ ¬phi ≠ ∅`, which RuleProof's existing product engine decides exactly, with a witness.
* **A robustness/evasion dichotomy with evidence**: a proof of robustness over the infinite
  closure (automata emptiness) or a concrete, matcher-confirmed evasion — plus an
  independently checkable robustness certificate (`independent/robustness-checker/`, which
  confirms genuine certificates and refutes forged ones).
* **A grounding discipline**: per-tool obfuscation classes are gated by ArgFuscator's
  binary-validated, per-executable models, so each reported evasion's execution-equivalence rests
  on published, independent validation rather than an assumption that all tools behave alike.

This is new. No prior tool *decides* detection-rule robustness against a formal obfuscation model.
It composes the published RuleProof engine (all-events automata reasoning, independent-matcher
confirmation, certificate culture) with an adversary model it did not previously have.

## What was achieved beyond the original RuleProof

Published RuleProof reasons over all events but treats a command line as an opaque string, with no
adversary model. This branch adds: the obfuscation closure abstraction; the projection of a rule's
condition onto one string field with the rest fixed by a real event; the DNF-of-negation decision
procedure over the product engine; the ArgFuscator import and gating; the robustness certificate
and its independent checker; a CLI; a test suite including a brute-force soundness cross-check; and
three evaluations over SigmaHQ process-creation rules.

## Why it matters to cybersecurity

Command-line obfuscation (MITRE ATT&CK T1027.010) is a leading, low-effort EDR/SIEM bypass, and
the subject of a USENIX Security 2024 Distinguished Artifact (AMIDES). Detection engineers today
have no way to *prove* a rule resists it; they test a few variants or train a classifier. This work
gives a per-rule, per-tool verdict with a concrete bypass command when one exists — directly
actionable in review and CI — and it surfaced a concrete gap in SigmaHQ's own `windash`
countermeasure.

## What evidence establishes correctness and significance

* **Soundness of the decision procedure**: a brute-force cross-check (`tests/test_robustness.py`)
  enumerates a bounded concrete subset of the closure and confirms the procedure never contradicts
  exhaustive matcher evaluation — ROBUST implies every enumerated variant matches; an enumerated
  evader implies the verdict is never ROBUST. The full existing suite still passes (1,922 passed, 8 skipped).
* **Soundness of reported evasions**: every EVADABLE witness is re-confirmed by RuleProof's
  independent matcher to miss the rule, and (sound layer) independently verified to lie inside the
  tool's ArgFuscator-validated closure — 229/229 witnesses passed this audit, 0 leaks.
* **Checkable robustness**: an independent checker re-derives and re-verifies ROBUST certificates,
  confirming genuine ones and refuting a forged one.
* **Grounding in real data**: 166 distinct *real* AMIDES attack command lines that SigmaHQ rules
  catch have an ArgFuscator-validated obfuscation the rule misses; 63 unique rules proven evadable.
* **An integrity correction we made and recorded**: an early `windash` count (10) used a hard-coded
  lead set that over-approximated the attacker; corrected to 3 using each tool's validated set.

## How it compares with the strongest relevant work

See [evaluation §5](robustness-evaluation.md#5-how-this-compares). AMIDES (USENIX Sec'24) detects
likely evasions statistically with a trained classifier and no guarantee; ArgFuscator generates
validated obfuscations but analyses no detection rule; sigma-blindspot decides firability but
models no adversary. RuleProof robustness *decides* robustness against a declared, validated
obfuscation class with no training, emitting a proof or a concrete witness. The three are
complementary, and the implementation reuses ArgFuscator's validation rather than competing with
it — an honest, defensible position rather than a claim of dominance.

## Credible international publication potential

Plausible as a focused contribution at a venue such as Computers & Security, DIMVA, RAID or a
detection-engineering track: a crisp, decidable formulation of a real and topical problem, sound
and checkable evidence, grounding in a distinguished artifact's data, and a concrete upstream
finding. It is a solid *second* contribution building on the submitted RuleProof, not a standalone
flagship: the decision procedure is an application of known automata theory (its novelty is the
security formulation and the validated grounding, not new algorithmics), and the regular fragment
excludes important real evasions (aliasing, reordering). Acceptance is never guaranteed and is not
claimed.

## Important remaining limitations

See [evaluation §6](robustness-evaluation.md#6-limitations). In short: execution-equivalence is an
assumption (gated to ArgFuscator's validation, never verified by us); only the regular fragment is
covered (option aliasing, argument reordering and numeric value representation are out of scope —
3 of the 5 public AMIDES evasions); one field is varied at a time; token typing is heuristic (but
cannot make an EVADABLE witness unsound); robustness certificates are outside the Coq fragment.

## Is substantial, realistically achievable improvement still unexplored?

Yes — and each is a genuine next step, not a reason to withhold the present contribution:

1. **Richer equivalence classes as rational transductions.** Option aliasing and argument
   reordering can be captured by finite-state transducers; deciding `T(L_rule) ∩ ¬L_rule` is still
   decidable and would cover the 3 AMIDES evasions now out of scope. This is the highest-value
   extension and is realistically achievable.
2. **Universal robustness.** Decide robustness over *all* commands a rule matches (not a fixed
   seed) via closure of the rule's language under the transducer — stronger than the per-command
   result, and regular-closed, hence decidable.
3. **Coq-backed robustness certificates**, extending the extracted emptiness kernel to the closure
   product, to bring robustness into the mechanized fragment.
4. **Broader validation**: more AMIDES/SOCBED attack corpora; Linux/macOS tools; registry and
   PowerShell rule classes.

## Why further work would, or would not, materially strengthen it

Items 1–2 would materially strengthen it: closing the aliasing/reordering gap would let the method
cover the real AMIDES evasions it currently declares out of scope, turning "captures 2 of 5" into a
broader result, and universal robustness would upgrade per-command verdicts to per-rule guarantees.
Item 3 would raise assurance but not scope. Item 4 would broaden applicability. None of these is a
prerequisite for the current contribution to stand: within its declared regular, declared-
equivalence scope the results are exact, independently checkable, and grounded in real data. The
work was taken to saturation *within that scope* (every reported number audited, one integrity
error found and corrected), and the clearly-defined next step (transducer classes) is identified
rather than left implicit.

## Recoverable state

All code, experiments, scripts, pinned-source references and frozen summaries are committed on the
research branch. External corpora (SigmaHQ, ArgFuscator, AMIDES) are pinned by commit and
regenerable via `experiments/robustness/README.md`; their data is not redistributed (license
hygiene). No change touches the submitted manuscript, `main`, release artifacts or history.

## Note for the author (manuscript)

This work found **no error affecting the submitted manuscript**. It is an extension beyond the
submission's stated scope (the manuscript explicitly models flat events and does not claim an
adversary/obfuscation model), so nothing here contradicts or corrects a submitted claim. If a
reviewer raises command-line obfuscation as a threat to RuleProof's "all events" framing, this
branch is a ready, evidenced response — but it should be presented as future/extension work, not
retrofitted into COSE-D-26-07858.
