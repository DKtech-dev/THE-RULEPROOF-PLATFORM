# Threat model

## Assets protected
* The **detection logic** of a SOC: Sigma rules and the queries deployed from them.
* The **integrity of assurance results**: a "proven" result that is wrong is worse than no result.
* The analyst's workstation running RuleProof.

## Adversaries considered
| adversary | goal | relevance |
|---|---|---|
| A1 endpoint attacker | execute without alerting by landing in an exclusion (path, parent, name), or by exploiting a rule that can never fire | **the main subject of analysis**: the exclusion audit computes, per branch, the lowest attacker level able to hide a hit |
| A2 careless or malicious rule change | a pull request silently narrows a rule | semantic `diff` reports NARROWED/CHANGED with a concrete lost-detection event; CI fails |
| A3 backend drift | the deployed query differs from the rule's meaning | `xcheck` produces the event where they differ |
| A4 hostile input | a crafted rule file DoSes or exploits the analyser (YAML bombs, catastrophic regexes, giant N-of) | see SECURITY_ANALYSIS |

## Attacker levels (default Windows profile, `profiles/windows.yml`)
* **FREE**: runs only software already on the host, writes only where a standard user can,
  cannot change signatures or hashes, cannot run as SYSTEM or at high integrity, and cannot
  make Sysmon omit fields the event type always carries.
* **UNPRIV**: FREE plus executing and loading its own binaries from user-writable paths.
* **PRIV**: administrator. It can use any path, but still cannot forge signatures or hashes or
  remove emitted fields.
* **FORGE**: can forge anything the sensor reports, including signatures and missing fields.

Each level has two descriptions in the profile. The **catalogue** (`levels`) lists realistic
values such as 51 known-abusable binaries and common user-writable folders. It is used only to
build witnessed evasions. The **capability bound** (`bounds`) over-approximates what the level
can do and is the only basis for refutation. For the default Windows profile it assumes B1–B4,
as stated in the file. B1: the attacker's own processes carry their identity, which below PRIV
is not one of the exact well-known privileged principals. B2: below PRIV they run below High
integrity. B3: Sysmon always emits the listed fields. B4: hash and signature fields stay
undetermined. Paths, command lines and module names are unbounded.

"Resists UNPRIV" means that FREE and UNPRIV are refuted under the bound for every branch, and a
PRIV witness exists. That is a claim relative to B1–B4, not to the catalogue.

An earlier version of this file said a curated catalogue could only make results more
pessimistic. That was false. Refuting against a catalogue certified resistance against
attackers who use a binary or path outside it. The independent review reproduced false
`RESISTS_UNPRIV` verdicts for exclusions on `C:\Windows\System32\` (world-writable
subdirectories such as `spool\drivers\color`), on `E:\` (removable and mapped drives) and on
installed vendor binaries. See [the 1.0.0rc1 audit](../history/audit-1.0.0rc1.md).

A witness, from either the catalogue or the bound, is a synthetic event. It shows that an
exclusion is reachable. It does not show that the excluded binary can carry out the malicious
behaviour the selection describes.

## Out of scope
Kernel/sensor tampering beyond FORGE; detection by correlation or time windows; field mapping
pipelines; log-pipeline loss.
