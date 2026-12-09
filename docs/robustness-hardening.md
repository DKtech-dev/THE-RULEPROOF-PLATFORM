# Provable obfuscation-robustness and certified hardening of Sigma rules

> **Note (2026-12-09).** The manuscript COSE-D-26-07858 mentioned below has been withdrawn. This
> document records earlier research-branch work and is kept for the record. The current
> article's experiments and results are in [docs/infinity](infinity/EXPERIMENT_REGISTRY.md).

> Research extension on an isolated branch. Not part of the Computers & Security submission
> (COSE-D-26-07858); the submitted manuscript, `main`, release artifacts and their evidence are
> untouched. Earlier figures on this branch were wrong and are corrected in
> [robustness-correction.md](robustness-correction.md).

## 1. Problem

A Sigma rule that matches an attack command line can usually be bypassed by rewriting the command
into an execution-equivalent surface form: inserted characters the program ignores, quotes,
alternative option characters, case changes (MITRE ATT&CK T1027.010). Tools now *generate* such
bypasses at scale (ArgFuscator for argument-level obfuscation; SPECTRA, IEEE S&P 2026, for
substituting equivalent tools), and AMIDES (USENIX Security 2024) *detects* likely evasions with a
learned model. None of them answers the defender's questions with a guarantee:

1. Is this rule robust: for **every** event it matches and **every** obfuscation the generator
   can produce, does it still match?
2. If not, what is a concrete bypass, and can it be checked independently?
3. Can the rule be repaired so that it provably loses no detection and admits no bypass, and what
   does the repair cost?

## 2. Adversary

The adversary is the support of ArgFuscator's generator with all ten of its modifiers
(CharacterInsertion, FilePathTransformer, OptionCharSubstitution, QuoteInsertion, RandomCase,
Regex, ReorderArgs, Sed, Shorthands and UrlTransformer), under each
Windows profile of the executable (ArgFuscator `aeca415`, 68 Windows tools). The semantics is
transliterated from the generator's source, including its tokeniser, its typing, the canonical
modifier order, JavaScript case flips and trimming, with an explicit domain outside which the model
abstains (`src/ruleproof/argfuscator.py`). It is validated by enumerative oracles
(`tests/test_argfuscator.py`, `tests/test_argfuscator_sed.py`, `tests/test_argfuscator_fpt.py`)
and, for every reported bypass, by
an independent re-implementation that replays the generation trace
(`independent/argfuscator-replay/replay.py`). The generator was never executed (§7).
Execution-equivalence of the outputs is ArgFuscator's published per-binary validation.

**Sed** (27 profiles; 634 statements) rewrites tokens with `s/find/r1|r2/i` statements: 592
replace one character by homoglyphs (`a` -> `ᵃ`), the others rename options (`encodedcommand` ->
`ec`, `/i` <-> `/package`, `net` -> `net1`). One-character statements are modelled exactly,
including the generator's resumption of its search at `i + len(r) + 1` UTF-16 units (after a
replacement the next character is never replaced); longer ones by a sound over-approximation;
statements the generator cannot apply to a token (their Find string cannot occur at the start of
the modifier) are dropped. The adversary is the generator's *well-formed* runs, in which every
replacement replaces an occurrence of its Find string. This excludes one defect we found in the
generator: the first, case-insensitive search returns an index into `toUpperCase()` of the token,
which is longer than the token when a preceding character upper-cases to several (`ß` -> `SS`,
reachable because CharacterInsertion inserts such characters), and the replacement then
overwrites an unrelated character. Such outputs are corruptions, not obfuscations the per-binary
validation vouches for; after such a character the model over-approximates, so ROBUST remains
sound for the well-formed runs.

**FilePathTransformer** (46 profiles; all with probability 0.5) rewrites `path` tokens in three
optional passes, in the generator's order: *PathTraversal* inserts one or more `keyword\..\` or
`.\` segments at each non-overlapping window `x\y` of the global expression
`/([^\\/])([\\/])([^\\/])/g` (with *ValidFilePaths*, a Unix prefix instead); *SubstituteSlashes*
swaps the slash kind of each slash run not preceded by `:` and not at position 0; *ExtraSlashes*
repeats the slash of each window. Each pass is an exact transducer; the left-to-right matching of
the global expressions (non-overlapping windows, the look-behind, the run boundaries) is part of
the state. An oracle that transliterates the generator with an explicit matcher, bounded loops
and every random choice validates each pass and their composition, and the replay re-checks each
step without automata.

**Regex** (12 profiles; 11 distinct statements) applies one JavaScript `String.prototype.replace`
with a fixed pattern and replacement (`/?/` -> `//`, `^(.)c$` -> `$1command`, `(\w)\w+` -> `$1`,
`([a-zA-Z])$` -> `$1$1`, ...). Each statement is a hand-built exact transducer for the
leftmost-greedy JavaScript semantics (non-unicode `/i` folds ASCII letters only; `.` excludes the
four line terminators), checked against V8 on random inputs for every statement, both case modes
and forced/optional application (`scripts/js_regex_oracle.js` evaluates only JavaScript
built-ins; no ArgFuscator code runs).

**ReorderArgs** (1 profile) is used only with *SwapLongShortForm*: a token equal to one alias of
an argument becomes another alias. The generator's loop does not test the token type, so the
model applies it to every type.

**Shorthands** (7 profiles) replaces a token whose normalised form (option character stripped,
lower-cased by `toLowerCase`, value suffix kept apart) is a key of the constructor's substitution
table by one of the key's unambiguous prefixes. The table is transliterated from the constructor
(insertion order and Map overwriting included); the output depends only on the option
character, the key and the suffix, so the transducer reads the keys through a deterministic
trie (the guards of distinct key characters are disjoint) and emits the transliteration's
outputs.

**UrlTransformer** (12 profiles) applies, in order, *PathTraversal* (`/` -> `/x/../` segments,
counted in UTF-16 code units as the generator counts them), *LeaveOutDoubleSlashes* (the first
`://` -> `:/`), *SubstituteSlashes* (`/` runs -> backslashes) and *IpToHex* (a dotted quad ->
its 32-bit value in decimal or hexadecimal, with the generator's `NaN` when the separators are
not all `.`). IpToHex is arithmetic, not rational over strings of unbounded numbers, so it is
modelled by an over-approximating transducer together with an exact word image and word
preimage; closures with an active IpToHex are marked inexact, and every counterexample through
them is confirmed by exact membership (the backward preimage chain of §3), never reported from
the superset. *LeaveOutProtocol* is not used by any profile and is refused.

Every new step is accepted by the independent replay only when its own transliteration (written
without automata) reproduces it; tests generate whole commands forwards through the exact
per-stage images and replay each output (`tests/test_argfuscator_mods.py`).

## 3. Method

**Exact per-command decision.** `tau(c)`, the generator's outputs on a command `c`, is a regular
language; a rule restricted to the other fields of a matched event is a regular language `phi`;
`c` is evadable iff `tau(c) & ~phi` is non-empty, decided by RuleProof's product engine with a
witness, a generation trace and an independent replay.

**Universal decision** (`src/ruleproof/universal.py`). The generator is a rational relation over
whole languages (`src/ruleproof/argfuscator_global.py`: tokenising transducer emitting typed
token markers, one dispatching transducer per modifier, an eraser), exact except that token types
are over-approximated by the admissible ones. All-events robustness reduces to one inclusion
`tau+(L_v) <= L_v` per assignment `v` of the non-command-line atoms realised by a matched event
(mechanised: `formal/theories/Robust.v`, `universal_reduction`). The implementation enumerates
the assignments by Shannon expansion over the free atoms (a cube is split only while the
command-line formula still depends on an unassigned atom; at most 4096 cubes, then UNDETERMINED;
this replaced an earlier cap of 14 free atoms), groups them by the command-line formula they
induce, splits it into DNF terms (`image_cover`),
proves a term robust when each literal is closed under the generator (`closed_conj`), otherwise
searches concrete members of the term with the exact per-command decision, and only then images
the whole term. ROBUST is sound for the modelled adversary (§2, §6); every EVADABLE witness is
re-derived exactly and replayed.

Two devices keep the whole-language checks tractable without weakening them. A *local relation*
`tau_loc` applies each modelled modifier's effect anywhere in the command, in the generator's
order, after the re-spelling (`argfuscator_global.LocalModel`); every token-level step is a local
step on that token's substring, so `tau(c) <= tau_loc(c)` (differential tests on synthetic and
real profiles), and `tau_loc(L) <= M` proves `tau+(L) <= M` with one-state transducers on
unmarked strings. The four whole-token modifiers (Regex, ReorderArgs, Shorthands,
UrlTransformer) are applied by their exact token transducer to factors that can be whole tokens:
a factor starts and ends at the command's ends, at a space, or where a token whose original
content ends with a value character (after which the generator writes no space) can end. That
last set is a small DFA computed per profile from the local image of `Sigma* V` (typically
`Sigma* V "*`). Without the boundary condition the local relation lets, e.g., a Shorthands key
rewrite the middle of a word, and most literal checks fall back to the exact relation. When it fails, the exact relation decides. An inclusion `A <= B` complements
the minimal DFA of `B` when it has at most 50,000 states, and otherwise uses an antichain search
(De Wulf et al., CAV 2006) that never determinises `B`.

**Bounded exact closures.** One profile's closure is exponential: `expand` combines
CharacterInsertion (which can place any character after the first occurrence of a letter) with 30
case-insensitive one-character Sed statements, each of which contributes one bit of state
(whether its first, case-insensitive search has matched), and the residual languages for
different bits differ. Each token is therefore composed exactly until its language exceeds a
budget (2000 states after reduction; every other profile stays below 140 on real commands), and
its remaining active statements are over-approximated. Inclusions in this superset prove
robustness; each counterexample word is confirmed by exact membership, decided backwards from
the word (`P_n = {x}`, `P_k = T_k^-1(P_{k+1})`, `sfa.preimage`), so its cost depends on the word,
not on the forward images. Refuted words are excluded and the search repeated (at most 25 times,
then UNDETERMINED). EVADABLE is never reported from the superset alone.

Two domains of original commands are reported: `trimmed` (no surrounding whitespace, as an
operator writes a command) and `all`.

**Certified hardening** (`src/ruleproof/obf_repair.py`). Each positively occurring command-line
atom is rewritten into a regular expression over the same parts that tolerates the generator
(per-character classes closed under case folding and the JavaScript flip, option-character
classes, insertion slots, optional quotes, separator runs, trimmed ends); filters are never
widened. On the emitted Sigma rule, compiled back:

* **P1** (no detection lost) is proved structurally (`hardening_p1`) and re-checked by RuleProof's
  all-events solver;
* **P3** (no ArgFuscator bypass remains, for every profile and every matched event) is proved by
  per-literal inclusions `tau+(L(l)) <= L(l')`, with an exact-confirmation fallback
  (`hardening_p3`); a bypass through an exclusion filter is reported as *filter-entry*;
* **P2** (overshoot) is measured by a certified witness and by benign hits.

The widening covers every modifier: rewrite windows for Sed statements, Shorthands prefixes and
ReorderArgs aliases (whole-token windows, applied once), the Regex statements' rewrites,
doubling and deletion marks, URL slash rewrites and `://` -> `:/`, FilePathTransformer slash
runs (also inside windash character sets), and Sigma `|re` atoms, which are widened through
their syntax tree. The widening is a heuristic; correctness never rests on it, because P1 and P3
are decided on the emitted rule.

## 4. Evaluation

_Numbers below are filled from `experiments/robustness/data/*summary*.json`._

### 4.1 Per-command, on real attack commands (Layer A) and solver-derived seeds (Layer B)

### 4.2 Universal robustness over SigmaHQ process-creation rules

### 4.3 Certified hardening

### 4.4 End-to-end: obfuscated real attacks, original vs hardened

### 4.5 Benign cost

## 5. Related work

| work | question | guarantee | repair |
|---|---|---|---|
| AMIDES (Uetz et al., USENIX Security 2024) | is this event a likely evasion of a rule? (learned misuse classifier) | none (statistical) | no |
| ArgFuscator (Wietze Beukema) | which obfuscations does a binary accept? (per-binary validated models, generator) | validation of the outputs, no rule analysis | no |
| SPECTRA (IEEE S&P 2026) | generate evasions by substituting equivalent tools | none; defences left to future work | no |
| sigma-blindspot-style firability analysis | can a rule fire at all? | decided, no adversary | no |
| RuleProof (submitted) | relations between rule versions over all events | decided, certified | no |
| **this work** | is a rule robust to the generator for **all** matched events? | decided: ROBUST sound, EVADABLE exact and replayed | **certified hardening (P1, P3 proved; P2 measured)** |

The adversaries are complementary: ArgFuscator varies the *arguments* of one tool, SPECTRA the
*tool*. Tool substitution is out of this work's scope (§6).

## 6. Limitations

* **Adversary scope.** All ten of ArgFuscator's modifiers are modelled on all 71 Windows
  profiles (no profile has a skipped modifier). What remains outside: (i) Sed's index-shift
  defect (§2), excluded by definition (the model covers the generator's well-formed runs);
  (ii) UrlTransformer's *LeaveOutProtocol*, which no profile uses and the model refuses;
  (iii) JavaScript `toLowerCase`/`toUpperCase` are taken from the Unicode tables of the
  pinned runtime (V8) and `toLocaleLowerCase` is assumed to behave like `toLowerCase` (the
  default locale); (iv) tool substitution (SPECTRA), environment-variable and shell-level
  obfuscation, and Linux/macOS profiles. ROBUST and P3 hold against this adversary; the
  ablations in §4 report the results with the four new modifiers switched off (`six`) and with
  the four modifiers of the original model alone (`regular`).
* **IpToHex** is arithmetic and is modelled by an over-approximating transducer; closures that
  use it are marked inexact. Inclusions in the superset prove robustness, and every
  counterexample through it is confirmed by exact membership; a counterexample that keeps being
  refuted ends in UNDETERMINED (after 25 refuted words per command, or 4 refinements of a
  whole-language check), never in EVADABLE.
* **Execution-equivalence** is ArgFuscator's validation, not re-verified here.
* **Input alphabet (added during RULEPROOF INFINITY).** The ArgFuscator model treats command
  lines as BMP strings (`argfuscator_global.BMP`; `GlobalModel.image` intersects the rule
  language with BMP\*). Every ROBUST and P3 statement therefore covers matched command lines
  over U+0000–U+D7FF and U+E000–U+FFFF only. Command lines containing astral characters are
  covered by no verdict. This restriction was not stated in earlier versions of this document.
  See `docs/infinity/LIMITATIONS_REGISTER.md` L20.
* **Correction: two soundness defects found and fixed during RULEPROOF INFINITY (2026-12-05).**
  (1) The over-approximation of multi-character case flips (`sfa.image(..., multi_flip="over")`,
  used by the local relation `tau_loc` and by the whole-language images) did not contain the
  exact image: `ß` -> `SS` and the other multi-character flips were missing. The
  statement above that ROBUST and P3 are sound for the modelled adversary was therefore false for
  rules where such a flip can make the rule stop matching. A concrete case: one
  SigmaHQ rule with a negated filter was reported ROBUST, while a multi-character upper-casing
  makes the filter fire and the event escape (finding F1 (rule identity and mechanism withheld from the current tree pending the author's disclosure decision; see `docs/infinity/DISCLOSURE_READINESS.md`)). The INFINITY certificate experiment found it (exact re-check of a τ⁺
  counterexample). (2) The SNFA bridge mishandled `$` before a final newline (3 of 768 pairs
  involve such rules; no verdict changed). Both are fixed with regression tests. No results in
  §4 had been filled in from the affected runs; the universal pipeline was restarted with the
  fixes. See `docs/infinity/ADVERSARIAL_REVIEW.md` R2-1 and R2-3.
* **Independent checking.** EVADABLE witnesses are replayed by an independent re-implementation of
  the generator. ROBUST and P3 have no independent *proof* checker for ArgFuscator profiles (the
  robustness checker in `independent/robustness-checker` covers only the legacy class-based
  profiles). They are cross-checked by sampling instead (`exp_crosscheck.py`, §4): matched
  commands drawn from each ROBUST pair (and from each hardened rule's original) are decided by
  the exact per-command procedure and by forward simulation with the Sigma matcher, which share
  none of the whole-language machinery. A clean cross-check is evidence, not proof; a mutation
  test shows that it does detect a known evasion.
* **Typing over-approximation** in the whole-language relation can produce spurious
  counterexamples; they are refined away or reported UNDETERMINED, never as EVADABLE.
* **Filter entry.** Hardening does not widen exclusions; when an obfuscation can push a matched
  command into an exclusion, P3 fails with a certified counterexample instead of a repair.
* **Regex dialect.** Emitted patterns use `\A`, `\Z`, `\uXXXX` and negated classes; they are
  checked against Python's `re` (the matcher's engine). Backends with other dialects (PCRE `\x{..}`,
  Lucene) need a mechanical translation that is not verified here.
* **Mechanisation.** `Robust.v` proves the reductions for an arbitrary relation and arbitrary
  atom semantics; the automata constructions and the transliteration of ArgFuscator are tested,
  not proved.

## 7. Reproduction and integrity

* The generator was never executed: the environment's safety policy blocked running it on attack
  command lines, and we did not work around that. Its semantics was transliterated from source and
  validated by oracles and independent replay.
* Corpora are pinned (SigmaHQ `9688134`, ArgFuscator `aeca415`, AMIDES `f39c808`) and not
  redistributed; only summaries are committed. Commands: `experiments/robustness/README.md`.
* An earlier model on this branch was unsound as a model of ArgFuscator (220 of 229 reported
  witnesses were not generator outputs); see [robustness-correction.md](robustness-correction.md).
