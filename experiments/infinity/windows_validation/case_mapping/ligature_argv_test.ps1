<#
E9-A1 (b2): does a real Windows program read a JavaScript multi-character case mapping as the
ASCII letters? (LIMITATIONS L25.) Harmless: net.exe is asked to stop or start a service name
that cannot exist (a fixed random name), so the only outcomes are "service name invalid"
(the sub-command was understood) or a syntax message (it was not). Nothing is changed.

  .\ligature_argv_test.ps1 -IUnderstandIsolated -OutDir out
#>
param([switch]$IUnderstandIsolated, [string]$OutDir = "out")
if (-not $IUnderstandIsolated) { throw "Run only on an isolated host (CI runner or VM)." }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$svc = "RuleProofNoSuchSvc7f3c9a1e"
if (Get-Service -Name $svc -ErrorAction SilentlyContinue) { throw "unexpected: $svc exists" }
$st5 = [string][char]0xFB05   # LATIN SMALL LIGATURE LONG S T; JS toUpperCase -> "ST"
$st6 = [string][char]0xFB06   # LATIN SMALL LIGATURE ST;        JS toUpperCase -> "ST"
$cases = [ordered]@{
  "stop_ascii"      = "stop $svc";
  "stop_upper"      = "STOP $svc";
  "stop_lig_FB05"   = "${st5}op $svc";
  "stop_lig_FB06"   = "${st6}op $svc";
  "start_ascii"     = "start $svc";
  "start_lig_FB05"  = "${st5}art $svc";
  "start_lig_FB06"  = "${st6}art $svc";
  "nonsense_ctrl"   = "zzop $svc"
}
$net = Join-Path $env:SystemRoot "System32\net.exe"
$res = [ordered]@{ net_exe = $net; service = $svc; cases = [ordered]@{} }
foreach ($k in $cases.Keys) {
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = $net; $psi.Arguments = $cases[$k]
  $psi.UseShellExecute = $false; $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
  $p = [System.Diagnostics.Process]::Start($psi)
  $o = $p.StandardOutput.ReadToEnd() + "`n" + $p.StandardError.ReadToEnd()
  $p.WaitForExit(15000) | Out-Null
  $class = if ($o -match "2185" -or $o -match "service name is invalid") { "SUBCOMMAND_UNDERSTOOD" }
           elseif ($o -match "syntax of this command") { "SYNTAX_ERROR" } else { "OTHER" }
  $res.cases[$k] = [ordered]@{ args_codepoints = (($cases[$k].ToCharArray() | ForEach-Object { "U+{0:X4}" -f [int]$_ }) -join " ");
                               exit = $p.ExitCode; class = $class; output_head = ($o.Trim() -split "`r?`n" | Select-Object -First 3) -join " | " }
}
$res | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 (Join-Path $OutDir "ligature_argv.json")
$res.cases.GetEnumerator() | ForEach-Object { "{0,-16} exit={1} {2}" -f $_.Key, $_.Value.exit, $_.Value.class }
