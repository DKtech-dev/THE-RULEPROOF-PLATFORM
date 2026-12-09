#requires -Version 5.1
<#
  run_validation.ps1 - RuleProof INFINITY Windows semantic validation runner.

  Executes the ORIGINAL harmless commands (harmless_commands.json) and their ArgFuscator
  obfuscated VARIANTS (gen_variants/variants.jsonl) on REAL Windows, and records whether
  each variant behaves like its original (exit code + normalised stdout/stderr hash).

  It is PowerShell 5.1 compatible and writes results.csv + run_metadata.json to -OutDir.

  ----------------------------------------------------------------------------------------
  SAFETY. Read the package README and harmless_commands.json. This runs ONLY harmless,
  read-only / dry-run / help invocations and operations on fixture files it creates in a
  fresh temp directory, plus one fixture registry key (HKCU\Software\RuleProofFixture)
  that it creates and deletes. No network beyond loopback. Even so, run it ONLY inside an
  isolated VM or Windows Sandbox with networking disabled. It refuses to start without
  -IUnderstandIsolated.
  ----------------------------------------------------------------------------------------

  HOW THE COMMAND LINE IS PASSED (and why).
  Each variant is launched with Win32 CreateProcessW where:
    * lpApplicationName  = the resolved full path of the REAL executable (so the image that
                           runs is always the intended binary, never something else picked
                           up from PATH or case-folding), and
    * lpCommandLine      = the EXACT obfuscated command-line string (so the child receives
                           the obfuscated bytes verbatim through GetCommandLineW /
                           CommandLineToArgvW / the CRT argv, including an obfuscated argv[0]).
    * lpCurrentDirectory = the fixture temp workspace (fixtures are referenced by relative
                           path like .\fixture.txt, so no absolute-path substitution is needed).
  We deliberately do NOT use `cmd /c` (which would reinterpret ^ & | % and quoting) and do
  NOT use .NET ProcessStartInfo argument re-quoting (which would re-escape the string and
  defeat the test). This mirrors ArgFuscator's threat model: the attacker controls the
  command-line string; the binary is the genuine tool.
#>
[CmdletBinding()]
param(
    [switch]$IUnderstandIsolated,
    [string]$Harmless      = (Join-Path $PSScriptRoot 'harmless_commands.json'),
    [string]$VariantsJsonl = (Join-Path $PSScriptRoot 'gen_variants\variants.jsonl'),
    [string]$OutDir        = $PSScriptRoot,
    [int]$TimeoutSec       = 15,
    [int]$MaxPerScenario   = 0,            # 0 = run every variant; else sample N per (tool,scenario)
    [string[]]$Tools       = @(),          # empty = all tools
    [switch]$SkipAdmin                     # skip tools flagged admin_required
)

if (-not $IUnderstandIsolated) {
    Write-Warning "This script executes many Windows programs. Run it ONLY inside an isolated VM"
    Write-Warning "or Windows Sandbox with networking DISABLED. Re-run with -IUnderstandIsolated."
    exit 2
}
$ErrorActionPreference = 'Stop'

# ---- Win32 CreateProcessW launcher with redirected output + timeout --------
Add-Type -TypeDefinition @"
using System;
using System.IO;
using System.Text;
using System.Threading;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

public class Win32Launch {
    [StructLayout(LayoutKind.Sequential)] struct STARTUPINFO {
        public int cb; public string lpReserved, lpDesktop, lpTitle;
        public int dwX, dwY, dwXSize, dwYSize, dwXCountChars, dwYCountChars, dwFillAttribute, dwFlags;
        public short wShowWindow, cbReserved2; public IntPtr lpReserved2, hStdInput, hStdOutput, hStdError;
    }
    [StructLayout(LayoutKind.Sequential)] struct PROCESS_INFORMATION { public IntPtr hProcess, hThread; public int dwProcessId, dwThreadId; }
    [StructLayout(LayoutKind.Sequential)] struct SECURITY_ATTRIBUTES { public int nLength; public IntPtr lpSecurityDescriptor; public bool bInheritHandle; }

    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool CreateProcess(string app, string cmd, IntPtr pa, IntPtr ta, bool inherit,
        uint flags, IntPtr env, string curDir, ref STARTUPINFO si, out PROCESS_INFORMATION pi);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool CreatePipe(out IntPtr r, out IntPtr w, ref SECURITY_ATTRIBUTES a, int size);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool SetHandleInformation(IntPtr h, int mask, int flags);
    [DllImport("kernel32.dll", SetLastError=true)] static extern uint WaitForSingleObject(IntPtr h, uint ms);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool GetExitCodeProcess(IntPtr h, out uint code);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool TerminateProcess(IntPtr h, uint code);
    [DllImport("kernel32.dll", SetLastError=true)] static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll", SetLastError=true)] static extern IntPtr GetStdHandle(int n);

    const int HANDLE_FLAG_INHERIT = 1;
    const uint CREATE_NO_WINDOW = 0x08000000;
    const uint CREATE_UNICODE_ENVIRONMENT = 0x00000400;

    public class Result { public bool Launched; public bool TimedOut; public uint ExitCode; public string StdOut; public string StdErr; public string Error; }

    static string Drain(IntPtr readHandle) {
        using (var fs = new FileStream(new SafeFileHandle(readHandle, true), FileAccess.Read))
        using (var sr = new StreamReader(fs, Encoding.Default)) {   // OEM/ANSI console codepage
            return sr.ReadToEnd();
        }
    }

    public static Result Run(string appPath, string commandLine, string workDir, int timeoutMs) {
        var r = new Result();
        var sa = new SECURITY_ATTRIBUTES(); sa.nLength = Marshal.SizeOf(typeof(SECURITY_ATTRIBUTES)); sa.bInheritHandle = true;
        IntPtr outR, outW, errR, errW;
        if (!CreatePipe(out outR, out outW, ref sa, 0)) { r.Error = "CreatePipe(out) failed"; return r; }
        if (!CreatePipe(out errR, out errW, ref sa, 0)) { r.Error = "CreatePipe(err) failed"; return r; }
        SetHandleInformation(outR, HANDLE_FLAG_INHERIT, 0);   // parent read ends not inherited
        SetHandleInformation(errR, HANDLE_FLAG_INHERIT, 0);

        var si = new STARTUPINFO(); si.cb = Marshal.SizeOf(typeof(STARTUPINFO));
        si.dwFlags = 0x00000100; // STARTF_USESTDHANDLES
        si.hStdInput  = GetStdHandle(-10);
        si.hStdOutput = outW;
        si.hStdError  = errW;

        PROCESS_INFORMATION pi;
        // commandLine is passed mutable to the OS; include it verbatim.
        bool ok = CreateProcess(appPath, commandLine, IntPtr.Zero, IntPtr.Zero, true,
                                CREATE_NO_WINDOW, IntPtr.Zero, workDir, ref si, out pi);
        if (!ok) {
            r.Launched = false; r.Error = "CreateProcess failed: " + Marshal.GetLastWin32Error();
            CloseHandle(outW); CloseHandle(errW); CloseHandle(outR); CloseHandle(errR);
            return r;
        }
        r.Launched = true;
        CloseHandle(outW); CloseHandle(errW);   // parent closes its copies of the write ends

        string so = null, se = null;
        var tOut = new Thread(() => { so = Drain(outR); }); tOut.Start();
        var tErr = new Thread(() => { se = Drain(errR); }); tErr.Start();

        uint wait = WaitForSingleObject(pi.hProcess, (uint)timeoutMs);
        if (wait == 0x00000102) { // WAIT_TIMEOUT
            r.TimedOut = true;
            try { TerminateProcess(pi.hProcess, 0xDEAD); } catch {}
            WaitForSingleObject(pi.hProcess, 2000);
        }
        tOut.Join(3000); tErr.Join(3000);
        uint code; GetExitCodeProcess(pi.hProcess, out code); r.ExitCode = code;
        r.StdOut = so ?? ""; r.StdErr = se ?? "";
        CloseHandle(pi.hThread); CloseHandle(pi.hProcess);
        return r;
    }
}
"@

# ---- environment capture ---------------------------------------------------
$os  = Get-CimInstance Win32_OperatingSystem
$acp = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Nls\CodePage' -ErrorAction SilentlyContinue).ACP
$meta = [ordered]@{
    generated      = (Get-Date).ToString('o')
    os_caption     = $os.Caption
    os_version     = $os.Version
    os_build       = $os.BuildNumber
    os_architecture= $os.OSArchitecture
    culture        = (Get-Culture).Name
    ui_culture     = (Get-UICulture).Name
    ansi_codepage  = $acp
    console_output_encoding = [Console]::OutputEncoding.WebName
    powershell     = $PSVersionTable.PSVersion.ToString()
    timeout_sec    = $TimeoutSec
    max_per_scenario = $MaxPerScenario
}
Write-Host ("OS: {0} (build {1}) culture={2} ACP={3}" -f $meta.os_caption,$meta.os_build,$meta.culture,$meta.ansi_codepage)

# ---- fixtures --------------------------------------------------------------
$work = Join-Path ([System.IO.Path]::GetTempPath()) ("rp_winval_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $work -Force | Out-Null
$regKey = 'HKCU:\Software\RuleProofFixture'
function New-Fixtures {
    [System.IO.File]::WriteAllText((Join-Path $work 'fixture.txt'), "RULEPROOF_OK`r`n")
    [System.IO.File]::WriteAllText((Join-Path $work 'fixture.vbs'), 'WScript.Echo "RULEPROOF_OK"' + "`r`n")
    New-Item -ItemType Directory -Path (Join-Path $work 'dest') -Force | Out-Null
    # build fixture.cab from fixture.txt (makecab is in-box, writes only inside $work)
    Push-Location $work
    try { & makecab /D CompressionType=MSZIP 'fixture.txt' 'fixture.cab' 2>&1 | Out-Null } catch {}
    Pop-Location
    # fixture registry key with a default value
    if (-not (Test-Path $regKey)) { New-Item -Path $regKey -Force | Out-Null }
    Set-ItemProperty -Path $regKey -Name '(default)' -Value 'RULEPROOF_OK' -ErrorAction SilentlyContinue
}
function Remove-Fixtures {
    try { Remove-Item -Path $regKey -Recurse -Force -ErrorAction SilentlyContinue } catch {}
    try { Remove-Item -Path $work -Recurse -Force -ErrorAction SilentlyContinue } catch {}
}

# ---- helpers ---------------------------------------------------------------
$VALUE_CHARS = @('=',':')
function Render-Original($command) {
    # Join tokens with a space, EXCEPT no space after a token ending in a ValueChar (= or :).
    $sb = New-Object System.Text.StringBuilder
    for ($i=0; $i -lt $command.Count; $i++) {
        $t = [string]$command[$i].text
        [void]$sb.Append($t)
        $last = if ($t.Length) { $t[$t.Length-1] } else { '' }
        if ($i -lt $command.Count-1 -and ($VALUE_CHARS -notcontains $last)) { [void]$sb.Append(' ') }
    }
    $sb.ToString()
}
function Normalise([string]$text, [string]$rule, [int]$exit) {
    $t = $text -replace "`r`n","`n"
    $t = $t.Trim()
    switch ($rule) {
        'trim'           { }
        'trim_lower'     { $t = $t.ToLowerInvariant() }
        'mask_numbers'   { $t = [regex]::Replace($t,'\d+','#') }
        'mask_paths'     { $t = $t.Replace($work,'<WORK>'); $t = [regex]::Replace($t,[regex]::Escape($work),'<WORK>','IgnoreCase') }
        'sort_trim'      { $t = (($t -split "`n") | Sort-Object) -join "`n" }
        'sc_identity'    { $t = (($t -split "`n") | Where-Object { $_ -match 'SERVICE_NAME|TYPE' }) -join "`n" }
        'reg_export_body'{ $t = (($t -split "`n") | Where-Object { $_ -and ($_ -notmatch '^Windows Registry Editor') }) -join "`n" }
        'ping_loopback'  { $t = [regex]::Replace($t,'(?i)(time[=<])\d+ms','$1#ms'); $t = [regex]::Replace($t,'(?i)TTL=\d+','TTL=#') }
        'exitcode_only'  { $t = '' }  # output ignored; equivalence by exit code
        default          { }
    }
    return $t
}
function Hash([string]$s) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try { -join ($sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($s)) | ForEach-Object { $_.ToString('x2') }) }
    finally { $sha.Dispose() }
}

# ---- load inputs -----------------------------------------------------------
$h = Get-Content -Raw -LiteralPath $Harmless | ConvertFrom-Json
$cmdByTool = @{}
foreach ($c in $h.commands) { $cmdByTool[$c.tool] = $c }

# group variants by tool (streaming read of jsonl)
$variantsByTool = @{}
foreach ($line in [System.IO.File]::ReadLines($VariantsJsonl)) {
    if (-not $line.Trim()) { continue }
    $v = $line | ConvertFrom-Json
    if (-not $variantsByTool.ContainsKey($v.tool)) { $variantsByTool[$v.tool] = New-Object System.Collections.ArrayList }
    [void]$variantsByTool[$v.tool].Add($v)
}

New-Fixtures
$results = New-Object System.Collections.ArrayList
$toolList = if ($Tools.Count) { $Tools } else { $h.commands | ForEach-Object { $_.tool } }

try {
  foreach ($tool in $toolList) {
    $c = $cmdByTool[$tool]
    if (-not $c) { continue }
    if ($SkipAdmin -and $c.admin_required) { Write-Host "skip (admin): $tool"; continue }

    $exe = $null
    try { $exe = (Get-Command $tool -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source } catch {}
    if (-not $exe) {
        [void]$results.Add([pscustomobject]@{ tool=$tool; scenario='(resolve)'; variant_index=-1; seed=0;
            admin_required=$c.admin_required; equivalent=$false; category='exe_not_found';
            orig_exit=''; var_exit=''; baseline_launched=$false; normalisation=$c.normalisation;
            note="Get-Command could not resolve '$tool'" })
        Write-Warning "exe not found: $tool"; continue
    }
    $rule = $c.normalisation
    $origStr = Render-Original $c.command

    # baseline: run the original once
    $b = [Win32Launch]::Run($exe, $origStr, $work, $TimeoutSec*1000)
    $origExit = $b.ExitCode
    $origNorm = Normalise ($b.StdOut + $b.StdErr) $rule $origExit
    $origHash = if ($rule -eq 'exitcode_only') { '' } else { Hash $origNorm }
    $baseLaunched = $b.Launched
    # E9-A2 diagnostic (does not change any classification): run the original a second time to
    # detect output that varies between identical runs.
    $b2 = [Win32Launch]::Run($exe, $origStr, $work, $TimeoutSec*1000)
    $baseStable = ($b2.ExitCode -eq $origExit) -and ((Normalise ($b2.StdOut + $b2.StdErr) $rule $b2.ExitCode) -eq $origNorm)

    # variants
    $vs = $variantsByTool[$tool]
    if (-not $vs) { continue }
    $perScenCount = @{}
    $run = 0; $equivCount = 0
    foreach ($v in $vs) {
        if ($MaxPerScenario -gt 0) {
            if (-not $perScenCount.ContainsKey($v.scenario)) { $perScenCount[$v.scenario] = 0 }
            if ($perScenCount[$v.scenario] -ge $MaxPerScenario) { continue }
            $perScenCount[$v.scenario]++
        }
        $rv = [Win32Launch]::Run($exe, [string]$v.variant, $work, $TimeoutSec*1000)
        $varExit = $rv.ExitCode
        $equivalent = $false; $category = 'equivalent'; $ciEq = ''; $origHead = ''; $varHead = ''
        if (-not $rv.Launched) { $category = 'variant_launch_failed' }
        elseif ($rv.TimedOut) { $category = 'variant_timeout' }
        else {
            $varNorm = Normalise ($rv.StdOut + $rv.StdErr) $rule $varExit
            $varHash = if ($rule -eq 'exitcode_only') { '' } else { Hash $varNorm }
            $exitEq = ($varExit -eq $origExit)
            $outEq  = ($rule -eq 'exitcode_only') -or ($varHash -eq $origHash)
            if ($exitEq -and $outEq) { $equivalent = $true; $category = 'equivalent' }
            elseif (-not $exitEq -and -not $outEq) { $category = 'both_differ' }
            elseif (-not $exitEq) { $category = 'exit_differs' }
            else { $category = 'output_differs' }
            if (-not $equivalent -and $rule -ne 'exitcode_only') {
                # E9-A2 diagnostics for non-equivalent variants only (classification unchanged)
                $ciEq = ($varNorm.ToLowerInvariant() -eq $origNorm.ToLowerInvariant())
                $cut = { param($x) $y = ($x -replace "`n",' | '); if ($y.Length -gt 240) { $y.Substring(0,240) } else { $y } }
                $origHead = & $cut $origNorm; $varHead = & $cut $varNorm
            }
        }
        if ($equivalent) { $equivCount++ }
        $run++
        [void]$results.Add([pscustomobject]@{
            tool=$tool; scenario=$v.scenario; variant_index=$v.variant_index; seed=$v.seed;
            admin_required=$c.admin_required; equivalent=$equivalent; category=$category;
            orig_exit=$origExit; var_exit=$varExit;
            baseline_launched=$baseLaunched; normalisation=$rule;
            note=$rv.Error; baseline_stable=$baseStable; out_eq_ignorecase=$ciEq;
            orig_out_head=$origHead; var_out_head=$varHead
        })
    }
    Write-Host ("{0,-12} exe={1,-10} variants={2,4} equivalent={3,4}" -f $tool, (Split-Path $exe -Leaf), $run, $equivCount)
  }
}
finally {
    Remove-Fixtures
}

# ---- write outputs ---------------------------------------------------------
$csvPath = Join-Path $OutDir 'results.csv'
$results | Export-Csv -LiteralPath $csvPath -NoTypeInformation -Encoding UTF8
$meta.n_results = $results.Count
$meta | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $OutDir 'run_metadata.json') -Encoding UTF8
Write-Host "wrote $csvPath ($($results.Count) rows) and run_metadata.json"
Write-Host "Next: python analyze.py `"$csvPath`" --out analysis.json"
