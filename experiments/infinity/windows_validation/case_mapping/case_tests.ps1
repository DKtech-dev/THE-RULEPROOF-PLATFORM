#requires -Version 5.1
<#
    case_tests.ps1 - RuleProof INFINITY, Limitation L25 direct tests (question (b)).

    Tests, on REAL Windows, whether the multi-character expansions produced by
    ArgFuscator's RandomCase (JavaScript toUpperCase/toLowerCase, e.g. 'ß' -> "SS",
    'ﬁ' -> "FI") are treated as case-equivalent to the original by Windows'
    case-insensitive machinery. The hypothesis (L25) is that Windows case-insensitive
    comparison is ONE-TO-ONE per UTF-16 code unit (simple case folding), so these
    expansions are NOT equivalent -- unlike ArgFuscator's assumption.

    Four probes:
      (1) .NET OrdinalIgnoreCase           - [string]::Equals(ch, jsUpper, OrdinalIgnoreCase)
      (2) Win32 CompareStringOrdinal        - kernel32!CompareStringOrdinal(..., bIgnoreCase=TRUE) via P/Invoke
      (3) file-system name lookup           - create a file named with ch; try to open it by its
                                              JS-expanded name and by its .NET simple-uppercase name
      (4) option matching on harmless tools - baseline: ASCII options ARE case-insensitive
                                              (whoami /USER == /user, findstr /I), isolating L25 to non-ASCII.

    SAFETY: read-only except for fixture files created and deleted under a fresh temp dir.
    No network. Run inside an isolated VM / Windows Sandbox with networking off.

    Output: writes case_results.json next to this script (or -OutDir).
#>
[CmdletBinding()]
param(
    [switch]$IUnderstandIsolated,
    [string]$MultiCharJson = (Join-Path $PSScriptRoot 'multichar_case.json'),
    [string]$OutDir = $PSScriptRoot,
    [int]$MaxChars = 40   # cap the per-character probes for a quick run; set 0 for all
)

if (-not $IUnderstandIsolated) {
    Write-Warning "Run this ONLY inside an isolated VM or Windows Sandbox with networking disabled."
    Write-Warning "Re-invoke with -IUnderstandIsolated to proceed."
    exit 2
}

$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class Ordinal {
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    public static extern int CompareStringOrdinal(
        string lpString1, int cchCount1, string lpString2, int cchCount2, bool bIgnoreCase);
    // returns 1=CSTR_LESS_THAN, 2=CSTR_EQUAL, 3=CSTR_GREATER_THAN
}
"@

function Compare-Ordinal([string]$a, [string]$b, [bool]$ignoreCase) {
    return [Ordinal]::CompareStringOrdinal($a, $a.Length, $b, $b.Length, $ignoreCase)
}

$data = Get-Content -Raw -LiteralPath $MultiCharJson | ConvertFrom-Json
$upper = $data.toUpperCase.chars
if ($MaxChars -gt 0 -and $upper.Count -gt $MaxChars) { $upper = $upper[0..($MaxChars-1)] }

$work = Join-Path ([System.IO.Path]::GetTempPath()) ("rp_case_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $work -Force | Out-Null

$charResults = @()
foreach ($e in $upper) {
    $ch = [string]$e.char
    $jsUpper = [string]$e.maps_to
    $netUpper = $ch.ToUpperInvariant()

    # (1) .NET OrdinalIgnoreCase: is the JS-expanded form case-equal to the original?
    $netEqualsJs = [string]::Equals($ch, $jsUpper, [System.StringComparison]::OrdinalIgnoreCase)
    # and is the .NET simple-uppercase form case-equal to the original? (expected: True)
    $netEqualsNet = [string]::Equals($ch, $netUpper, [System.StringComparison]::OrdinalIgnoreCase)

    # (2) Win32 CompareStringOrdinal(ignoreCase=TRUE)
    $cmpJs  = Compare-Ordinal $ch $jsUpper $true     # expected: not 2 (lengths differ / different unit)
    $cmpNet = Compare-Ordinal $ch $netUpper $true    # expected: 2 (equal)

    # (3) file-system name lookup
    $fsJsFound = $false; $fsNetFound = $false; $fsErr = $null
    try {
        $base = "fx_" + $e.cp.Replace("+","")   # ascii-safe stem
        $realName = $base + $ch + ".txt"
        $realPath = Join-Path $work $realName
        Set-Content -LiteralPath $realPath -Value "x" -NoNewline
        $jsPath  = Join-Path $work ($base + $jsUpper  + ".txt")
        $netPath = Join-Path $work ($base + $netUpper + ".txt")
        $fsJsFound  = Test-Path -LiteralPath $jsPath    # expected: False (expansion is a different name)
        $fsNetFound = Test-Path -LiteralPath $netPath   # expected: True  (NTFS case-insensitive, 1:1)
        Remove-Item -LiteralPath $realPath -Force
    } catch { $fsErr = $_.Exception.Message }

    $charResults += [pscustomobject]@{
        cp = $e.cp; char = $ch; js_upper = $jsUpper; js_upper_len = $jsUpper.Length;
        net_upper = $netUpper; net_upper_len = $netUpper.Length;
        net_ordinalIgnoreCase_eq_jsUpper  = $netEqualsJs    # hypothesis L25: expect False
        net_ordinalIgnoreCase_eq_netUpper = $netEqualsNet   # expect True
        win32_CompareStringOrdinal_vs_jsUpper  = $cmpJs      # expect != 2
        win32_CompareStringOrdinal_vs_netUpper = $cmpNet     # expect 2 (CSTR_EQUAL)
        fs_lookup_jsUpper_found  = $fsJsFound                # expect False
        fs_lookup_netUpper_found = $fsNetFound               # expect True
        fs_error = $fsErr
    }
}

# (4) option matching baseline on 2-3 harmless tools (ASCII case-insensitivity holds)
function Get-Out([string]$exe, [string[]]$a) {
    try { $o = & $exe @a 2>&1 | Out-String; return @{ ok=$true; out=$o; code=$LASTEXITCODE } }
    catch { return @{ ok=$false; out=$_.Exception.Message; code=-1 } }
}
$optionTests = @()
# whoami: /USER vs /user should be equivalent
$lo = Get-Out 'whoami' @('/user','/fo','list')
$hi = Get-Out 'whoami' @('/USER','/FO','LIST')
$optionTests += [pscustomobject]@{ tool='whoami'; variantA='/user /fo list'; variantB='/USER /FO LIST';
    equal = ($lo.ok -and $hi.ok -and ($lo.out.Trim() -eq $hi.out.Trim())); note='ASCII option case-insensitivity baseline' }
# findstr: /I makes the literal search case-insensitive (ASCII)
$f = Join-Path $work 'opt.txt'; Set-Content -LiteralPath $f -Value 'RULEPROOF_OK'
$fa = Get-Out 'findstr' @('/I','ruleproof', $f)   # lower query, /I -> should match
$fb = Get-Out 'findstr' @('/I','RULEPROOF', $f)
$optionTests += [pscustomobject]@{ tool='findstr'; variantA='/I ruleproof'; variantB='/I RULEPROOF';
    equal = ($fa.ok -and $fb.ok -and ($fa.out.Trim() -eq $fb.out.Trim()) -and $fa.code -eq 0); note='ASCII case-insensitive match with /I' }
Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue
# reg: value names are case-insensitive (ASCII) - query a fixture key the runner may have made
$optionTests += [pscustomobject]@{ tool='note'; variantA='n/a'; variantB='n/a'; equal=$null;
    note='L25 bites only when a command TOKEN contains a non-ASCII char whose JS toUpperCase expands; harmless ASCII commands are unaffected by RandomCase except via these chars.' }

Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue

$summary = [pscustomobject]@{
    generated      = (Get-Date).ToString('o')
    os_build       = (Get-CimInstance Win32_OperatingSystem).Version
    os_caption     = (Get-CimInstance Win32_OperatingSystem).Caption
    chars_tested   = $charResults.Count
    hypothesis     = 'Windows case-insensitive comparison is 1:1 per UTF-16 unit; JS multi-char toUpperCase expansions are NOT case-equivalent.'
    expectation    = 'net_ordinalIgnoreCase_eq_jsUpper=False, win32_...vs_jsUpper != 2, fs_lookup_jsUpper_found=False for all; the _netUpper probes should hold (True / 2 / True).'
    n_jsUpper_matched_ordinal = ($charResults | Where-Object { $_.net_ordinalIgnoreCase_eq_jsUpper }).Count
    per_char       = $charResults
    option_matching = $optionTests
}
$outPath = Join-Path $OutDir 'case_results.json'
$summary | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $outPath -Encoding UTF8
Write-Host "wrote $outPath ($($charResults.Count) chars; jsUpper ordinal-equal count = $($summary.n_jsUpper_matched_ordinal), expected 0)"
