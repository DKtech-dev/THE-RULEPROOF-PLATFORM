# E17: running the Windows validation on your own machine

E17 is registered in `docs/infinity/EXPERIMENT_REGISTRY.md` (section "E17"). It repeats E9 on a
Windows 10/11 client build and extends it to the tools E9 did not cover. Everything it runs is
harmless: no witness, no attack command, no network. Read the "Safety design" section of
`README.md` in this folder first.

## What you need

- A Windows 10 or 11 PC.
- Git, Node.js 22, and Python 3. TypeScript 6.0.2 is installed below with `npm`.
- An isolated, disposable Windows environment for the runs themselves:
  - **Windows 10/11 Pro, Enterprise or Education:** Windows Sandbox. Turn it on under
    "Turn Windows features on or off" → *Windows Sandbox*, then restart.
  - **Windows Home:** a virtual machine. Use VirtualBox (free) with the Windows 11 Enterprise
    Evaluation ISO (free for 90 days, from the Microsoft Evaluation Center). Remove the VM's
    network adapter before you copy the package in.

Check your edition in PowerShell with `(Get-ComputerInfo).WindowsEditionId`.

## Ground rules

Read `docs/infinity/EXPERIMENT_REGISTRY.md` sections E9, E16 and E17 and this folder's `README.md`
first, then run E17 exactly as registered, following "Steps" below.

- Run variants only inside Windows Sandbox with networking disabled, or inside a VM with no
  network adapter. Never run a variant on the host.
- Run only harmless invocations. Never run a rule's witness or any attack command.
- Commit the new harmless commands and their generated variants before running any of them.
- Report every failure and timeout. Do not drop or reclassify a result.
- Push results only to the branch `results/winval`. Never force-push.

## Steps

### 0. Branch for the results

```powershell
git fetch origin results/winval
git switch -c e17 origin/results/winval
git merge --no-edit origin/work/a   # brings the E17 registration and this file
```

Push with `git push origin e17:results/winval`.

### 1. Build the generator bundle on the host (no Windows program is run)

```powershell
npm install -g typescript@6.0.2
git clone https://github.com/wietze/ArgFuscator.net C:\work\ArgFuscator.net
git -C C:\work\ArgFuscator.net checkout aeca415b04f40246232bb3c37798f54664c5c940
```

Then run `gen_variants/build_bundle.sh` from Git Bash with `NODE` and `TSC` pointing at your
Node and `tsc`, or run the `tsc` command inside it directly. Regenerate the E9 variants with
`run_harness.js` (README, "Build and generate variants") into a scratch folder and check that
their SHA-256 in LF form is `8564f35d…`, the value in the registry. Stop and report if it differs.

### 2. Part 1: replicate E9 on the client build

1. Build `argv_echo\argv_echo.exe` with any C compiler (`argv_echo\build.cmd` expects MSVC or
   MinGW). If none is available, skip the (c) and (c+) tests and record that they were not run.
2. Copy this folder into the sandbox or VM. A Windows Sandbox config that maps it with
   networking off:

   ```xml
   <Configuration>
     <Networking>Disable</Networking>
     <MappedFolders>
       <MappedFolder>
         <HostFolder>C:\work\RuleProof\experiments\infinity\windows_validation</HostFolder>
         <SandboxFolder>C:\winval</SandboxFolder>
         <ReadOnly>false</ReadOnly>
       </MappedFolder>
     </MappedFolders>
   </Configuration>
   ```

3. Inside the sandbox or VM, in Windows PowerShell 5.1:

   ```powershell
   Set-ExecutionPolicy -Scope Process Bypass
   cd C:\winval
   .\run_validation.ps1 -IUnderstandIsolated -MaxPerScenario 0 -TimeoutSec 15 -OutDir out
   .\case_mapping\case_tests.ps1 -IUnderstandIsolated -OutDir out
   .\case_mapping\ligature_argv_test.ps1 -IUnderstandIsolated -OutDir out
   # (c+), only if argv_echo.exe was built; needs Python in the sandbox or VM:
   python argv_echo\argv_check.py --exe argv_echo\argv_echo.exe --variants gen_variants\variants.jsonl --out out\argv_results.json
   ```

   These are the commands of the registered E9 workflow (`.github/workflows/windows-validation.yml`).

   If `wmic` is missing, record that. On Windows 11 it is an optional feature that can be added
   ("WMIC" under Settings → System → Optional features); adding it needs the network, so do it
   in the VM before you remove the network adapter, or record wmic as not run.
4. Copy everything in `out\` to
   `winval/e17-<date>/part1/`. Run `python analyze.py out\results.csv --out analysis.json` and
   list the cells whose strict-equivalence status differs from E9 run 1
   (`winval/run-47665991878-1/analysis.json`).

### 3. Part 2: the uncovered tools

1. For each candidate tool in the E17 registration, find a console-only, non-interactive,
   offline, harmless invocation. Try the baseline only (not variants) inside the sandbox.
   Write it to `harmless_commands_e17.json` in the same format as `harmless_commands.json`:
   the token list, setup, `admin_required`, normalisation and `harmless_rationale`. Tools that
   are not on `PATH` (csc, msbuild, aspnet_compiler, addinutil live under
   `C:\Windows\Microsoft.NET\Framework64\v4.0.30319`) need their folder added to `PATH` in
   the setup. List every excluded tool, with the reason, under `skipped`.
2. Generate the variants on the host with `run_harness.js --harmless harmless_commands_e17.json
   --n 20 --out gen_variants_e17`. Record their SHA-256.
3. **Commit and push the JSON file and the variants now, before running any of them.**
4. Run them in a fresh sandbox:
   `.\run_validation.ps1 -IUnderstandIsolated -MaxPerScenario 0 -TimeoutSec 15 -Harmless .\harmless_commands_e17.json -VariantsJsonl .\gen_variants_e17\variants.jsonl -OutDir .\e17part2`.
5. Analyse as in Part 1 and save everything under `winval/e17-<date>/part2/`.

### 4. Hand back

Push the results branch, then tell the coordinator session (A, or C after the handover): "E17
results are on `results/winval` under `winval/e17-<date>/`." The
coordinator recomputes E16 as E16-R and updates the paper. The private unit records are
needed for that step, and they never leave the coordinator's side.
