param([string]$Python)
$ErrorActionPreference = 'Stop'
. (Join-Path (Split-Path $PSScriptRoot) 'Setup.ps1')
$script:CompletedStages = 2
$script:SetupWatch = [System.Diagnostics.Stopwatch]::StartNew()
$transfer = @{ Current = 0L; Total = 0L; File = '' }
Update-DownloadProgress 'Downloading sample.whl (1 MB)' $transfer
Update-DownloadProgress 'Progress 524288 of 1048576' $transfer
$known = Format-SetupProgress 'Downloading' $script:SetupWatch $transfer
if ($known -notmatch '50%' -or $known -notmatch '0.5/1.0 MB') { throw 'Incorrect byte-based percentage' }
Update-DownloadProgress 'Progress 524288 of 0' $transfer
$unknown = Format-SetupProgress 'Downloading' $script:SetupWatch $transfer
if ($unknown -match '현재 파일') { throw 'Unknown total must not invent a percentage' }
Update-DownloadProgress 'Downloading next.whl (2 MB)' $transfer
if ($transfer.Current -ne 0 -or $transfer.Total -ne 0) { throw 'A new file must reset file progress' }
$script:Observed = New-Object 'System.Collections.Generic.List[string]'
function Show-SetupProgress([string]$Label, [System.Diagnostics.Stopwatch]$Watch, [hashtable]$Download) {
    if ($Download -and $Download.Current -gt 0) {
        $script:Observed.Add((Format-SetupProgress $Label $Watch $Download))
    }
}
$arguments = '-u -c "import sys,time; print(''Downloading streamed.whl'',flush=True); print(''Progress 50 of 100'',flush=True); print(''diagnostic'',file=sys.stderr,flush=True); time.sleep(0.8); print(''Progress 100 of 100'',flush=True); print(''done'',flush=True)"'
$result = Invoke-HiddenProcess $Python $arguments 10 'Download test' -DownloadProgress
if ($result.Code -ne 0 -or $result.Output -notmatch 'done' -or $result.Error -notmatch 'diagnostic') { throw 'Process capture was damaged' }
if (-not @($script:Observed | Where-Object { $_ -match '현재 파일 50%' }).Count) { throw 'Intermediate progress was not observed before completion' }
if (-not @($script:Observed | Where-Object { $_ -match '현재 파일 100%' }).Count) { throw 'Final file progress was not observed' }
$timedOut = $false
try { Invoke-HiddenProcess $Python '-c "import time; time.sleep(3)"' 1 | Out-Null }
catch { $timedOut = $true }
if (-not $timedOut) { throw 'Existing timeout behavior was not preserved' }
Set-SetupStage 4 'Completed'
Write-Output 'PROGRESS_TESTS_OK'
