# Correction record: obfuscation-robustness figures on the research branch

> **Note (2026-12-09).** The manuscript COSE-D-26-07858 mentioned below has been withdrawn. This
> document records earlier research-branch work and is kept for the record. The current
> article's experiments and results are in [docs/infinity](infinity/EXPERIMENT_REGISTRY.md).

> Research branch only. Nothing here concerns the submitted manuscript (COSE-D-26-07858): the
> obfuscation-robustness work is an extension beyond the submission's scope, and the submitted
> manuscript, `main`, the release artifacts and their evidence are untouched. This record exists
> because earlier figures **on this branch** were wrong, and they are corrected here rather than
> silently replaced.

## 1. What was wrong

The first robustness evaluation on this branch (`exp_robustness_sound.py`,
`exp_windash_gap.py`, `docs/robustness-evaluation.md`, `docs/robustness-assessment.md`) used a
hand-written obfuscation model (`src/ruleproof/obfuscation.py`) that was described as
"grounded in ArgFuscator's validated per-tool models". It was not a faithful model of
ArgFuscator's generator:

| aspect | superseded model | ArgFuscator's generator (exact model) |
|---|---|---|
| QuoteInsertion | one `"` anywhere in a token | quotes inserted so the token keeps an even number of `"` (a parity fix may delete one); never a lone quote |
| RandomCase | applied to every token kind | only to the token types the profile's `AppliesTo` lists; a JavaScript `toUpperCase`/`toLowerCase` flip (multi-character outputs such as `ß`→`SS`) |
| OptionCharSubstitution | any lead character from a hard-coded set | only the profile's `OutputOptionChars`, only on a token whose first character is an option character of the token's type |
| CharacterInsertion | any inserted character anywhere | the profile's characters, after the profile's `Offset`, with a forced insertion when the probability is 1, and an artefact rule (a short leading token duplicates its last character) |
| order, tokenisation, typing | per-class, token types from a heuristic | modifiers in the GUI's canonical order; ArgFuscator's own tokeniser and typing (which disagree with the declared types for 7 tools); a command the tokeniser would re-spell is outside the model's domain |

The integrity audit [`experiments/robustness/audit_old_witnesses.py`](../experiments/robustness/audit_old_witnesses.py)
re-checks every witness the superseded model reported against the **exact** per-command closure
of the generator under every Windows profile of the executable
(`experiments/robustness/data/old_witness_audit.json`):

| superseded EVADABLE (rule, AMIDES command) pairs | 229 |
|---|---|
| witness **is** a generator output under some profile | 8 |
| witness is **not** a generator output under any profile | **220** |
| command outside the exact model's domain | 1 |
| rules (of 63) whose every witness was not a generator output | 58 |

The typical superseded witness inserts one unpaired quote (`at.exe 12:00 /interactiv"e
notepad.exe`), which ArgFuscator never emits. The superseded claim that "229/229 witnesses were
independently verified to lie inside the tool's ArgFuscator-validated closure" was therefore
**false**: that audit checked membership in the superseded model's own closure, i.e. it was
circular. We record this as our error.

## 2. What replaces it

* `src/ruleproof/argfuscator.py`: an exact per-command model of ArgFuscator's regular modifiers,
  transliterated from the GUI's source (pinned commit), validated against enumerative oracles in
  `tests/test_argfuscator.py` and, for every reported evasion, by an independent re-implementation
  that replays the generation trace (`independent/argfuscator-replay/replay.py`). The generator
  itself was not executed (see §4).
* `src/ruleproof/argfuscator_global.py`: the generator as a rational relation over whole
  languages, sound for ROBUST (it over-approximates only the token typing); every EVADABLE
  witness is re-derived exactly.

Corrected per-command figures (`experiments/robustness/exp_exact.py`, SigmaHQ 9688134,
ArgFuscator aeca415, AMIDES f39c808):

| | superseded | corrected |
|---|---|---|
| Layer A (real AMIDES attack commands): unique rules evadable | 63 | **60** |
| Layer A: unique real attack commands with an evasion | 166 | **151** |
| Layer A: EVADABLE (rule, command, profile) records, witnesses replayed | 229 (circular audit) | **204, 204/204 replay CONFIRMED** |
| `windash` rules with a model and a seed | 39 | **38** |
| ... evadable (exact generator, one seed per rule) | 12 by an inner quote; 3 by a lead outside `windash`'s set | **29 evadable; 15 by OptionCharSubstitution alone; 2 with a lead outside `windash`'s set in the witness** |
| ... Layer A (real attack commands) | — | **3 rules (6 rule-command pairs); 1 with a lead outside `windash`'s set** |

The direction of the original conclusions survives (real SigmaHQ rules catching real attack
commands are evadable by validated obfuscations; `windash` does not cover the generator's quote
and Unicode-lead behaviour), but every number quoted from the superseded run must be replaced by
the corrected one, and no superseded witness may be presented as an ArgFuscator output.

## 3. A second correction: normalisation-only "evasions"

44 Layer-B records in the first exact run were evasions only because the seed command ended in
whitespace that the generator trims (`String.prototype.trim`); the rule required a trailing
space. They are reported separately (`evadable_records_normalisation_only`), the seeds now carry a
trailing argument as a real command does, and the universal analysis distinguishes a `trimmed`
domain (commands without surrounding whitespace) from the unrestricted one.

## 4. Scope note

The auto-mode safety policy of the environment blocked executing ArgFuscator's generator on
attack command lines. We did not work around this: the generator's semantics was transliterated
from source and validated by enumerative oracles and independent replay, never by running it.
Execution-equivalence of the obfuscated commands is ArgFuscator's published per-binary
validation, not something we re-verified.
