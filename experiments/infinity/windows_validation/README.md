# RuleProof INFINITY — Windows semantic validation package

A reproducible package to answer, on **real Windows**, one question about ArgFuscator
(the defender-oriented command-line obfuscation tool RuleProof INFINITY models):

> **Do obfuscated variants of a command behave like the original command?**

It is split into three sub-questions:

- **(a) Generator variants.** For each `(tool, modifier)`, do ArgFuscator's own
  obfuscations of a *harmless* instantiation of that tool still produce the same
  observable behaviour (exit code + normalised output) as the un-obfuscated original?
- **(b) Limitation L25 (RandomCase case expansion).** ArgFuscator's `RandomCase` uses
  JavaScript `toUpperCase`/`toLowerCase`, which are *full* Unicode case mappings: a single
  code point can expand to 2–3 units (e.g. `ß`→`SS`, `ﬁ`→`FI`). Windows case-insensitive
  comparison is believed to be **one-to-one per UTF-16 code unit** (simple case folding),
  so those expansions should *not* be treated as case-equivalent. We test this directly
  with `OrdinalIgnoreCase`, Win32 `CompareStringOrdinal(ignoreCase)` via P/Invoke,
  file-system name lookup, and ASCII option-matching on harmless tools.
- **(c) Tokenisation.** A tiny C fixture (`argv_echo`) prints `GetCommandLineW`, the
  `CommandLineToArgvW` split and the CRT `argv`, so an obfuscated command line can be
  checked to tokenise to the same argument vector as the original.

**Nothing in this repository runs Windows.** The testable parts that *can* run on Linux
(the Node variant harness, `analyze.py`, and the expected `argv` splits) are built and run
here; the Windows parts (`run_validation.ps1`, `case_tests.ps1`, compiling `argv_echo.c`)
are written to run inside a disposable Windows VM / Sandbox and are **untested in this
environment** (no `pwsh`, no Windows, no cross-compiler present).

---

## Safety design (read before running anything)

The runner executes many real Windows programs. Every invocation is constrained to be
**harmless**:

- Only **read-only queries, `/?`/`--version`/help output, dry-runs (`xcopy /L`), display
  modes (`expand -D`), a non-existent process image (`taskkill /im RuleProofNonexistent.exe`),
  and operations on fixture files** the runner creates in a **fresh temp directory**.
- **Loopback only** (`ping -n 1 127.0.0.1`, `nslookup … 127.0.0.1`). No other network,
  no downloads, no URLs except (not used here) `file://` to a fixture.
- **No persistence.** The only registry touch is a fixture key
  `HKCU\Software\RuleProofFixture` the runner **creates and deletes**. No service, task,
  or other registry change.
- **No credential access** (`cmdkey` is filtered to a non-existent target), **no process
  killing** (except the non-existent image name), **no GUI dialogs**.
- ArgFuscator's generator is run **only** on the harmless commands in
  `harmless_commands.json` — **never** on the models' example commands, many of which are
  attack commands. Generated variants are not printed to the console.

`run_validation.ps1` and `case_tests.ps1` **refuse to start without
`-IUnderstandIsolated`** and warn you to use an isolated VM or Windows Sandbox with
networking disabled.

Three tools are **skipped** as not harmlessly/non-interactively invocable (see
`harmless_commands.json → skipped`): `regsvr32`, `wscript`, `msiexec` — each only offers a
GUI message box (even `/?`) or executes. The console script host `cscript` covers the
script-host case. **41 of 44** listed tools are covered.

---

## Third-party code and licensing

ArgFuscator is **GPL-3** third-party code. This package contains **none** of its source or
model JSON. `gen_variants/build_bundle.sh` compiles ArgFuscator's TypeScript into
`gen_variants/argfuscator_bundle.js` **from a local ArgFuscator checkout you supply**; that
bundle is **git-ignored** and must never be committed. `harmless_commands.json` records only
the tested OS build string per tool (metadata), not ArgFuscator content.

---

## Layout

```
harmless_commands.json      (1) harmless invocations as ArgFuscator token lists + metadata
gen_variants/
  build_bundle.sh           compiles ArgFuscator TS -> argfuscator_bundle.js (git-ignored)
  run_harness.js            (2) headless harness: runs the REAL modifier code, seeded PRNG
  variants.jsonl            generated variants (all-modifiers + single-modifier), committed
  counts.json               per-tool / per-scenario counts
case_mapping/
  compute_multichar.js      (3) BMP chars whose JS toUpperCase/toLowerCase is multi-char
  multichar_case.json       the computed list (102 toUpperCase, 1 toLowerCase on this Node)
  case_tests.ps1            (b) Windows tests: OrdinalIgnoreCase, CompareStringOrdinal, FS, options
argv_echo/
  argv_echo.c               (4) prints GetCommandLineW / CommandLineToArgvW / CRT argv
  build.cmd                 builds with cl.exe or mingw-w64
  expected_splits.py        reference CommandLineToArgvW/CRT-2008+ splitter + test command lines
  argv_echo.expected.json   expected splits (computed here; self-tested vs MS examples)
run_validation.ps1          (5) PS 5.1 runner: fixtures, launch, normalise, results.csv + metadata
analyze.py                  (6) per-(tool,modifier) equivalence + exact Clopper–Pearson 95% CIs
synthetic_results.csv       labelled-synthetic results to exercise analyze.py
github-actions-workflow.yml.txt  (7) INACTIVE CI workflow (needs author approval to activate)
```

---

## How to run

### Build and generate variants (Linux/macOS/Windows, needs Node + local TypeScript)

```bash
# 1. compile ArgFuscator's TS into the git-ignored bundle (point at your ArgFuscator src dir)
TSC=/path/to/typescript/bin/tsc \
  gen_variants/build_bundle.sh /path/to/argfuscator/src "$PWD/gen_variants/argfuscator_bundle.js"
# 2. generate variants (reads each model's modifier settings; NOT the example commands)
node gen_variants/run_harness.js \
  --bundle "$PWD/gen_variants/argfuscator_bundle.js" \
  --models /path/to/argfuscator/models \
  --harmless harmless_commands.json --out gen_variants --n 20
```

The harness replaces `Math.random` with a seeded **mulberry32** PRNG; each variant uses
`seed = fnv1a32("salt|tool|scenario|index")`, so `variants.jsonl` is reproducible
(verified identical across runs). Unlike the ArgFuscator UI it does **not** retry until the
output differs: each seed is one deterministic pass (no-op passes are kept and flagged).

### Compute the case-mapping list and expected argv splits (Linux-ok)

```bash
node case_mapping/compute_multichar.js          # -> multichar_case.json
python3 -I argv_echo/expected_splits.py         # -> argv_echo.expected.json (self-tests vs MS docs)
```

`CommandLineToArgvW` / CRT-2008+ rules are from:
<https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-commandlinetoargvw>
and <https://learn.microsoft.com/en-us/cpp/c-language/parsing-c-command-line-arguments>.

### Run the actual validation — pick one free, isolated Windows environment

**(i) Windows 11 Enterprise Evaluation VM under virt-manager/KVM on Fedora (free, 90 days).**
Download the evaluation ISO from the Microsoft Evaluation Center
(<https://www.microsoft.com/en-us/evalcenter/evaluate-windows-11-enterprise>), create a VM
in virt-manager, **remove/disable the virtual NIC** (Edit → disconnect, or delete the
network device) so the VM has no network, snapshot it clean, then copy this folder in via a
shared folder or a one-time ISO. This is the reference environment.

**(ii) Windows Sandbox (Windows 10/11 Pro/Enterprise).** Enable the *Windows Sandbox*
optional feature. Use a `.wsb` config with `<Networking>Disable</Networking>` and a mapped
read-only folder pointing at this package; the sandbox is discarded on close.

**(iii) The inactive GitHub Actions workflow** (`github-actions-workflow.yml.txt`). It is
*not* under `.github/` and does nothing until the author reviews it and moves it to
`.github/workflows/`. A hosted Windows runner is shared, not isolated, so it runs the
harmless set only and must never be widened.

Inside the Windows environment:

```powershell
# build the argv fixture
argv_echo\build.cmd
# run the main validation (harmless; refuses without the flag)
.\run_validation.ps1 -IUnderstandIsolated            # add -SkipAdmin to skip bcdedit/fltmc
# L25 case tests
.\case_mapping\case_tests.ps1 -IUnderstandIsolated
# argv tokenisation: run argv_echo.exe on each line in argv_echo.expected.json and diff argv_w/argv_crt
```

`run_validation.ps1` passes each command line to **`CreateProcessW`** with
`lpApplicationName` = the resolved real executable and `lpCommandLine` = the exact
obfuscated string, child CWD = the fixture temp dir. This delivers the obfuscated bytes
verbatim to `GetCommandLineW`/`CommandLineToArgvW`/CRT `argv` (the ArgFuscator threat model)
while guaranteeing the intended binary is the image launched; it deliberately avoids
`cmd /c` (which reinterprets `^ & | % "`), and .NET argument re-quoting. It captures exit
code and a **normalised** stdout+stderr hash (per-command rules: `trim`, `exitcode_only`,
`mask_numbers`, `mask_paths`, `sort_trim`, `sc_identity`, `reg_export_body`,
`ping_loopback`, …; see `harmless_commands.json → normalisation_rules`). Output console
bytes are decoded with the ANSI code page — the OS build, culture and code page are recorded
in `run_metadata.json`.

### Runtime

Variant generation: seconds. `run_validation.ps1` launches one process per baseline plus one
per variant (`variants.jsonl` has 4320 variants for n=20); at a ~15 s timeout and typical
sub-second runs this is roughly 5–20 minutes. Use `-MaxPerScenario 5` and/or
`-Tools whoami,findstr,ping` to sample a fast subset first.

### Bring results back and analyse

Copy `results.csv` and `run_metadata.json` out of the VM/Sandbox (shared folder, or the CI
artifact), then on any machine with Python 3:

```bash
python3 analyze.py results.csv --out analysis.json
```

`analyze.py` reports, per `(tool, modifier)`, the equivalence rate with **exact
Clopper–Pearson 95%** intervals (pure-Python, no scipy) and the non-equivalent cases by
category (`exit_differs`, `output_differs`, `both_differ`, `variant_launch_failed`,
`variant_timeout`). It was validated on `synthetic_results.csv` (labelled synthetic) and its
CP bounds match reference values (e.g. 8/10 → [0.444, 0.975]).

---

## Scope and honesty

- These are **harmless instantiations** of the modelled tools, **not** the attack commands
  the ArgFuscator models carry. Equivalence of a harmless `whoami`/`findstr`/`ping` variant
  does not prove equivalence of an attacker's command, and vice-versa; this measures whether
  the *modifier transformations themselves* preserve behaviour on representative inputs.
- Results reflect **one Windows build** (whichever the VM/Sandbox is; the models were tested
  mostly on Windows 11 23H2 / 25H2 — recorded per tool in `harmless_commands.json` and for
  the run in `run_metadata.json`). Case-folding and tokenisation are stable across builds,
  but tool *output* and option handling can differ; re-run on other builds to generalise.
- The multi-character case set reflects the **ICU/Unicode version built into the Node**
  used to compute it (102 `toUpperCase` BMP code points here); recompute with the Node you
  ship. (ArgFuscator's own "L25 ≈ 76 characters" figure is a narrower/older count.)
- `run_validation.ps1`, `case_tests.ps1` and `argv_echo.c` are **untested here** — no
  Windows and no `pwsh`/cross-compiler in the build environment. They are written for
  PowerShell 5.1 / MSVC or mingw-w64 and should be reviewed before first use.
