# Obfuscation-robustness: evaluation

> **Superseded figures.** The numbers and witnesses in this document come from an obfuscation
> model that did not match ArgFuscator's generator: 220 of its 229 reported witnesses are not
> generator outputs. See [the correction record](robustness-correction.md) for the audit and the
> corrected figures; this document is kept unchanged below for the record.

> Research extension on an isolated branch; not part of the Computers & Security submission.
> Method: [`docs/concepts/obfuscation-robustness.md`](concepts/obfuscation-robustness.md).
> Reproduce: [`experiments/robustness/README.md`](../experiments/robustness/README.md).

All runs are over SigmaHQ `rules/windows/process_creation` at commit `9688134` (1,193 rules),
with per-executable obfuscation models from ArgFuscator (`aeca415`) and real attack command lines
from the AMIDES artifact (USENIX Security 2024). External corpora are pinned, not redistributed.

## 1. Sound, ArgFuscator-gated results

Every evasion below is produced only under obfuscation classes that ArgFuscator validated against
the command's actual executable, so each witness's execution-equivalence rests on that published,
independently produced validation. The decision is exact; the equivalence is the sole external
assumption.

**Layer A — real attack commands (AMIDES).** For every AMIDES attack command whose executable has
an ArgFuscator model, each SigmaHQ rule the command matches is tested under that executable's
validated classes.

| | count |
|---|---|
| (rule, attack) pairs with a modelled executable | 405 |
| **EVADABLE** (proven, witness confirmed) | **229** |
| ROBUST (proven over the whole closure) | 151 |
| UNDETERMINED (non-regular command-line atom) | 25 |
| unique rules proven evadable | 63 |
| unique real attack commands with a validated evasion | 166 |

So 166 distinct real malicious command lines that these SigmaHQ rules catch have an
execution-equivalent obfuscation — validated by ArgFuscator against the real binary — that the
rule misses, each with a concrete witness.

**Layer B — corpus coverage, gated by each rule's named target tool.** For a rule that depends on
the command line and names a target executable (via `Image`/`OriginalFileName`) with an
ArgFuscator model, seeded with a satisfying event:

| | count |
|---|---|
| rules (command-line-dependent, named a modelled tool) | 319 |
| **EVADABLE** | **126** |
| ROBUST | 191 |
| UNDETERMINED | 2 |
| command-line-dependent rules whose named tool has no model | 510 |

## 2. A gap in SigmaHQ's own countermeasure: `windash`

SigmaHQ defends against option-lead swapping with pySigma's `windash` modifier, which (verified in
`SigmaWindowsDashModifier`) expands a lead `-`/`/` into exactly five characters:
`- / U+2013 U+2014 U+2015`. ArgFuscator's validated models record that tools accept **further**
Unicode option leads, e.g. **U+2212** (minus sign) and **U+2010** (hyphen), which `windash` does
not normalise. RuleProof proves this leaves `windash`-protected rules evadable:

| of 81 `windash` process-creation rules | count |
|---|---|
| with a modelled target tool and a command-line seed | 39 |
| evadable by a quotation mark inserted **inside** the option (`-s` → `-"s`) | 12 |
| evadable by an option lead **outside** `windash`'s set | 3 |

Each count uses only the transformations ArgFuscator validated *for that rule's target tool*: the
inner-quote figure counts a rule only if the tool validates `QuoteInsertion`, and the lead figure
only for a lead the tool actually accepts. The three lead-gap rules are two `findstr` rules
(evaded by U+2010, HYPHEN) and one `reg` rule (evaded by U+FE63, SMALL HYPHEN-MINUS) — both
characters outside `windash`'s five-character set but in the tools' validated option-lead sets.

The inner-quote row is the dominant and more general gap: `windash` only rewrites the single lead
*character*, so a quotation mark inserted inside the option (`/create` → `/"create"`) defeats a
`windash` `contains` regardless of the lead. Both findings are concrete, reproducible, and backed
by ArgFuscator's per-tool validation. The actionable conclusion for SigmaHQ/pySigma: `windash`
addresses only lead-character substitution over a fixed five-character set, so it neither covers
every option lead tools accept nor the intra-option insertion that evades it most broadly.

> An earlier version of this analysis counted 10 lead-gap rules using a hard-coded set of
> non-`windash` leads applied to every tool. That over-approximated the attacker: several of those
> leads (e.g. U+2212) are not in the affected tools' ArgFuscator models, so those witnesses were
> not validated. The figure above uses each tool's own validated lead set; the correction is
> recorded here deliberately.

## 3. Fidelity against the public AMIDES evasions

AMIDES released five SIEM-rule evasions (the rest withheld for ethics). Each is a *same-goal*
rewrite that bundles obfuscation with benign content changes (a different file-name nonce,
payload, or equivalent flags), so exact closure membership is the wrong test. Decomposing each
into its transformation components:

| AMIDES case | surface mechanism | in the regular model? | reproduced by RuleProof |
|---|---|---|---|
| `win_susp_schtask_creation` | quote insertion (`/create` → `/"create"`) | yes | yes |
| `win_mal_adwind` | extension drop (`cscript.exe` → `cscript`) | yes | yes¹ |
| `win_susp_curl_download` | option alias (`-O` → `--remote-name`) | no (aliasing) | — |
| `win_susp_procdump` | argument reorder + dummy token | no (reordering) | — |
| `win_vul_java_remote_debugging` | numeric value representation (`127.0.0.1` → `2130706433`) | no (representation) | — |

¹ The extension-drop mechanism is in the model, but it evades only a rule that reads the invoked
image from the **command-line token**. A rule keyed on the `Image` field is robust: the OS resolves
`cscript` to `cscript.exe` and the sensor logs the resolved path, so `Image` always carries the
extension. RuleProof's analysis makes this distinction explicitly.

The regular model captures the surface mechanism of **2 of the 5** public evasions (both
reproduced end-to-end). The other **3** rely on richer equivalences — option aliasing, argument
reordering, numeric value representation — that are not regular string closures and are declared
out of scope. This is an honest delimitation of the model against independently produced ground
truth, not a success rate: the five are illustrative, and the quantitative results above come from
the corpus, not these five.

## 4. Tool-agnostic corpus view (declared-class, with caveat)

Applying each declared class to every rule's command-line detection, without gating by a tool
model (so an evasion assumes the class holds for whatever tool runs the command — the gated results
above are the defensible ones):

| class (over 1,190 seeded rules) | EVADABLE | ROBUST | UNDETERMINED |
|---|---|---|---|
| char_insertion | 284 | 878 | 28 |
| quote_insertion | 284 | 878 | 28 |
| option_char_substitution | 133 | 1,029 | 28 |
| exe_drop | 21 | 1,141 | 28 |
| random_case | 16 | 1,146 | 28 |
| arg_surface (char+quote+option) | **285** | 877 | 28 |

The large ROBUST counts are informative: most process-creation rules that are *not* evadable this
way are robust because they anchor on the image path or other non-command-line fields, which these
command-line argument transformations cannot touch. The 28 UNDETERMINED are rules whose
command-line atoms are outside the regular fragment (keyword/`base64`/numeric/unsupported regex) or
whose negated condition exceeds the DNF bound. `random_case` is almost always ROBUST because
RuleProof's reference `contains`/wildcard semantics is already case-insensitive; it evades only
`|cased` atoms (16 rules).

## 5. How this compares

| | reasons over all events | models the adversary's obfuscation | output |
|---|---|---|---|
| pySigma / RSigma / SigmaHQ CI | no (lint/runtime) | no | pass/fail, matches on supplied logs |
| sigma-blindspot | yes (Sysmon satisfiability) | no | can a rule/branch fire |
| AMIDES (USENIX Sec'24) | no (ML over events) | yes, statistically (needs training; no guarantee) | likelihood an event evades, which rule |
| ArgFuscator | — | yes (generates obfuscations) | an obfuscated command; nothing on the detection side |
| **RuleProof robustness** | **yes** | **yes, as a decided closure** | **proof of robustness, or a concrete witnessed evasion, over the whole closure; checkable certificate** |

AMIDES detects likely evasions with a trained classifier; RuleProof *decides* robustness against a
declared obfuscation class with no training and emits a concrete evasion or a checkable proof.
ArgFuscator generates obfuscations but says nothing about whether a given rule is evaded;
RuleProof analyses the rule against the whole class at once and reuses ArgFuscator's validation to
ground the equivalence. The three are complementary: ArgFuscator supplies validated equivalences,
RuleProof turns them into per-rule proofs and witnesses, AMIDES catches what neither models.

## 6. Limitations

* **Execution-equivalence is assumed, not verified** (RuleProof runs no binaries). Gated results
  inherit ArgFuscator's validation for the named executable; un-gated results assume the class
  holds for the tool. ROBUST stays sound under over-approximation; EVADABLE witnesses are genuine
  members of the declared class and matcher-confirmed to miss the rule, but their equivalence is
  the stated assumption.
* **Regular fragment only.** Option aliasing, argument reordering and value representation are out
  of scope; 28 corpus rules and 25 layer-A pairs are UNDETERMINED for non-regular command-line
  atoms.
* **One field at a time.** The analysis holds the rest of the event fixed and varies one string
  field; it does not model joint transformations across fields, correlation rules, pipelines or
  field mappings (the published RuleProof limitations carry over).
* **Token typing is heuristic** (first token = command; `-`/`/`-led = argument; else value), which
  decides where a class may act. A mistyped token can only make the closure larger or smaller, not
  change a rule's semantics; EVADABLE witnesses remain matcher-confirmed and class-valid.
* **Robustness certificates are not in the Coq fragment**; the independent checker is a separate
  re-derivation, not the extracted kernel.

These are honest boundaries, not unresolved defects: within the regular, declared-equivalence
scope the results are exact and independently checkable.
