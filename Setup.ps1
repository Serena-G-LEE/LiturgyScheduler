param(
    [switch]$Launch,
    [switch]$CheckOnly,
    [switch]$NoInstall,
    [switch]$RuntimeOnly,
    [string]$ProjectRoot = $PSScriptRoot,
    [string[]]$PythonCandidates = @(),
    [switch]$OnlyCandidates
)

$ErrorActionPreference = 'Stop'
$script:CodeRoot = $PSScriptRoot
$script:Root = [System.IO.Path]::GetFullPath($ProjectRoot)
$script:Runtime = Join-Path $script:Root 'runtime'
$script:SetupLog = Join-Path $script:Root 'logs\setup.log'
$script:InstallerVersion = '3.14.10'
$script:CompletedStages = 0
$script:SetupWatch = $null

function Update-DownloadProgress([string]$Line, [hashtable]$State) {
    if ($Line -match '^\s*Progress\s+(\d+)\s+of\s+(\d+)\s*$') {
        $State.Current = [long]$Matches[1]
        $State.Total = [long]$Matches[2]
    } elseif ($Line -match '^\s*Downloading\s+(\S+)') {
        $State.File = [System.IO.Path]::GetFileName(($Matches[1] -split '\?')[0])
        $State.Current = 0L
        $State.Total = 0L
    }
}

function Format-SetupProgress([string]$Label, [System.Diagnostics.Stopwatch]$Watch, [hashtable]$Download) {
    $percent = [Math]::Max(0, [Math]::Min(100, $script:CompletedStages * 25))
    $elapsed = if ($Watch) { [int][Math]::Floor($Watch.Elapsed.TotalSeconds) } else { 0 }
    $time = '{0}분 {1:00}초' -f [Math]::Floor($elapsed / 60), ($elapsed % 60)
    $status = '전체 준비 {0}% ({1}/4단계 완료) · {2} · 경과 {3}' -f $percent, $script:CompletedStages, $Label, $time
    if ($Download -and $Download.Total -gt 0) {
        $filePercent = [Math]::Min(100, [Math]::Floor(100.0 * $Download.Current / $Download.Total))
        $status += ' | 현재 파일 {0}% ({1:N1}/{2:N1} MB)' -f $filePercent, ($Download.Current / 1MB), ($Download.Total / 1MB)
    } elseif ($Download -and $Download.Current -gt 0) {
        $status += ' | {0:N1} MB 내려받음 (전체 용량 확인 중)' -f ($Download.Current / 1MB)
    }
    if ($Download -and $Download.File) { $status += ' · ' + $Download.File }
    return $status
}

function Show-SetupProgress([string]$Label, [System.Diagnostics.Stopwatch]$Watch, [hashtable]$Download) {
    if (-not $script:SetupWatch) { return }
    $status = Format-SetupProgress $Label $Watch $Download
    Write-Progress -Id 17 -Activity '프로그램 설치 준비 (완료 단계 기준)' -Status $status -PercentComplete ($script:CompletedStages * 25)
}

function Set-SetupStage([int]$Completed, [string]$Label) {
    $script:CompletedStages = $Completed
    Write-Host (Format-SetupProgress $Label $script:SetupWatch $null)
    Show-SetupProgress $Label $script:SetupWatch $null
}

function Receive-ProcessLines([ref]$Pending, [System.IO.StreamReader]$Reader,
        [System.Text.StringBuilder]$Buffer, [hashtable]$Download) {
    while ($null -ne $Pending.Value -and $Pending.Value.IsCompleted) {
        $line = $Pending.Value.GetAwaiter().GetResult()
        if ($null -eq $line) { $Pending.Value = $null; break }
        [void]$Buffer.AppendLine($line)
        if ($Download) { Update-DownloadProgress $line $Download }
        $Pending.Value = $Reader.ReadLineAsync()
    }
}

function Write-Step([string]$Message) {
    Write-Host $Message
    if (Test-Path -LiteralPath (Split-Path $script:SetupLog)) {
        Add-Content -LiteralPath $script:SetupLog -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $Message) -Encoding UTF8
    }
}

function Invoke-HiddenProcess([string]$Executable, [string]$Arguments, [int]$TimeoutSeconds = 60,
        [string]$ProgressLabel = '작업 진행 중', [switch]$DownloadProgress) {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $Executable
    $info.Arguments = $Arguments
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $info.StandardErrorEncoding = [System.Text.Encoding]::UTF8
    $info.EnvironmentVariables['PYTHONUTF8'] = '1'
    $info.EnvironmentVariables['PIP_CACHE_DIR'] = Join-Path $script:Runtime 'pip-cache'
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $info
    $watch = [System.Diagnostics.Stopwatch]::StartNew()
    $started = $false
    try {
        if (-not $process.Start()) { throw '프로세스를 시작하지 못했습니다.' }
        $started = $true
        $stdout = New-Object System.Text.StringBuilder
        $stderr = New-Object System.Text.StringBuilder
        $outLine = $process.StandardOutput.ReadLineAsync()
        $errLine = $process.StandardError.ReadLineAsync()
        $transfer = if ($DownloadProgress) { @{ Current = 0L; Total = 0L; File = '' } } else { $null }
        while ($true) {
            Receive-ProcessLines ([ref]$outLine) $process.StandardOutput $stdout $transfer
            Receive-ProcessLines ([ref]$errLine) $process.StandardError $stderr $transfer
            Show-SetupProgress $ProgressLabel $script:SetupWatch $transfer
            if ($process.HasExited -and $null -eq $outLine -and $null -eq $errLine) { break }
            if ($watch.Elapsed.TotalSeconds -ge $TimeoutSeconds) {
                if (-not $process.HasExited) { $process.Kill() }
                throw '환경 확인 또는 준비 시간이 초과되었습니다.'
            }
            Start-Sleep -Milliseconds 200
        }
        $process.WaitForExit()
        return [PSCustomObject]@{ Code = $process.ExitCode; Output = $stdout.ToString(); Error = $stderr.ToString() }
    } finally {
        if ($started -and -not $process.HasExited) { $process.Kill() }
        $watch.Stop()
        $process.Dispose()
    }
}

function Test-PythonRuntime([string]$Executable, [switch]$Gui) {
    if (-not (Test-Path -LiteralPath $Executable -PathType Leaf)) { return $null }
    # WindowsApps aliases may open the Store or auto-install. Do not execute them during discovery.
    if ($Executable -like '*\Microsoft\WindowsApps\*') { return $null }
    $probe = Join-Path $script:CodeRoot 'src\environment_check.py'
    # Ignore Python environment overrides and user site packages during startup checks.
    $arguments = '-E -s "' + $probe + '"'
    if ($Gui) { $arguments += ' --gui' }
    try {
        $result = Invoke-HiddenProcess $Executable $arguments 30 'Python 실행 기능 확인 중'
        $details = $result.Output | ConvertFrom-Json
        if ($result.Code -eq 0 -and $details.ok) { return $details }
        Write-Step ('  사용 불가: ' + $Executable + ' · ' + ($details.errors -join '; '))
    } catch { Write-Step ('  실행 불가: ' + $Executable + ' · ' + $_.Exception.Message) }
    return $null
}

function Get-PythonCandidates {
    $paths = New-Object 'System.Collections.Generic.List[string]'
    foreach ($path in $PythonCandidates) { if ($path) { $paths.Add($path) } }
    if (-not $OnlyCandidates) {
        $paths.Add((Join-Path $script:Runtime 'venv\Scripts\python.exe'))
        $paths.Add((Join-Path $script:Runtime 'python\python.exe'))
        foreach ($command in @('python.exe', 'python3.exe')) {
            foreach ($found in @(Get-Command $command -All -ErrorAction SilentlyContinue)) {
                if ($found.Source) { $paths.Add($found.Source) }
            }
        }
        foreach ($base in @('HKCU:\Software\Python\PythonCore', 'HKLM:\Software\Python\PythonCore', 'HKLM:\Software\WOW6432Node\Python\PythonCore')) {
            foreach ($version in @(Get-ChildItem -LiteralPath $base -ErrorAction SilentlyContinue)) {
                $key = Get-Item -LiteralPath ($version.PSPath + '\InstallPath') -ErrorAction SilentlyContinue
                if ($key) {
                    $exe = $key.GetValue('ExecutablePath')
                    if ($exe) { $paths.Add([string]$exe) }
                    $directory = $key.GetValue('')
                    if ($directory) { $paths.Add((Join-Path ([string]$directory) 'python.exe')) }
                }
            }
        }
        $bases = @((Join-Path $env:LOCALAPPDATA 'Programs\Python'), (Join-Path $env:LOCALAPPDATA 'Python'), $env:ProgramFiles)
        foreach ($base in $bases) {
            if ($base -and (Test-Path -LiteralPath $base)) {
                foreach ($directory in @(Get-ChildItem -LiteralPath $base -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'Python*' -or $_.Name -like 'pythoncore-*' } | Sort-Object Name -Descending)) {
                    $paths.Add((Join-Path $directory.FullName 'python.exe'))
                }
            }
        }
    }
    return @($paths | Select-Object -Unique)
}

function Assert-RuntimePath([string]$Path) {
    $resolved = [System.IO.Path]::GetFullPath($Path)
    $prefix = [System.IO.Path]::GetFullPath($script:Runtime).TrimEnd('\') + '\'
    if (-not $resolved.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw ('프로젝트 runtime 밖의 경로는 이동하거나 변경하지 않습니다: ' + $resolved)
    }
    return $resolved
}

function Install-LocalPython {
    if ($NoInstall -or $CheckOnly) { throw '사용 가능한 Python이 없습니다. Setup.cmd를 실행하면 필요한 Python을 설치합니다.' }
    $architecture = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    switch ($architecture) {
        'AMD64' { $suffix = '-amd64' }
        'ARM64' { $suffix = '-arm64' }
        'x86' { $suffix = '' }
        default { throw ('지원하지 않는 Windows 아키텍처: ' + $architecture) }
    }
    $file = 'python-' + $script:InstallerVersion + $suffix + '.exe'
    $installer = Join-Path $script:Root ('downloads\' + $file)
    $url = 'https://www.python.org/ftp/python/' + $script:InstallerVersion + '/' + $file
    Write-Step ('[설치] Python이 없거나 필수 기능이 부족합니다. 공식 설치 파일: ' + $url)
    if (-not (Test-Path -LiteralPath $installer)) {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $temporary = $installer + '.download'
        try {
            Show-SetupProgress 'Python 설치 파일 다운로드 중 (아래 전송 진행률 참고)' $script:SetupWatch $null
            Invoke-WebRequest -Uri $url -OutFile $temporary -UseBasicParsing -TimeoutSec 180
            Move-Item -LiteralPath $temporary -Destination $installer
        } catch {
            throw ('설치 파일을 다운로드하지 못했습니다. 인터넷을 확인하거나 공식 파일을 downloads 폴더에 넣고 다시 실행하세요. ' + $_.Exception.Message)
        }
    }
    $signature = Get-AuthenticodeSignature -LiteralPath $installer
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
        throw 'Python 설치 파일의 공식 서명을 검증하지 못했습니다. downloads 파일을 확인하세요. 실행하지 않았습니다.'
    }
    $destination = Assert-RuntimePath (Join-Path $script:Runtime 'python')
    $arguments = '/quiet InstallAllUsers=0 TargetDir="' + $destination + '" Include_tcltk=1 Include_pip=0 Include_launcher=0 InstallLauncherAllUsers=0 PrependPath=0 AppendPath=0 Include_test=0 Include_doc=0 AssociateFiles=0 Shortcuts=0 /log "' + (Join-Path $script:Root 'logs\python-install.log') + '"'
    Write-Step ('[설치] 현재 사용자용 Python을 준비합니다: ' + $destination)
    $result = Invoke-HiddenProcess $installer $arguments 600 'Python 설치 중'
    if ($result.Code -notin @(0, 3010)) { throw ('Python 설치 실패: 종료 코드 ' + $result.Code + '. logs\python-install.log를 확인하세요.') }
    if ($result.Code -eq 3010) { Write-Step 'Windows가 재시작을 요청했습니다. 검사가 실패하면 재시작 후 다시 실행하세요.' }
    $executable = Join-Path $destination 'python.exe'
    $details = Test-PythonRuntime $executable
    if (-not $details) { throw '설치 후 Python 검증 실패. 기존 Python 설치 상태와 설치 로그를 확인하세요.' }
    return $details
}

function Ensure-UiPackages([string]$Python) {
    $ready = Test-PythonRuntime $Python -Gui
    if ($ready) { return $ready }
    if ($NoInstall -or $CheckOnly) {
        throw '화면 패키지가 없거나 실행되지 않습니다. Setup.cmd를 실행해 PySide6를 준비하세요.'
    }
    Write-Step '  Windows 11 화면 패키지를 준비합니다. 최초 다운로드에는 인터넷이 필요합니다.'
    $pip = Invoke-HiddenProcess $Python '-m pip --version' 30 '패키지 설치 도구 확인 중'
    if ($pip.Code -ne 0) {
        $bootstrap = Invoke-HiddenProcess $Python '-m ensurepip --upgrade' 120 '패키지 설치 도구 준비 중'
        if ($bootstrap.Code -ne 0) { throw '패키지 설치 도구를 준비하지 못했습니다. Python 설치를 복구한 뒤 다시 실행하세요.' }
    }
    $wheels = Join-Path $script:Root 'downloads\wheels'
    New-Item -ItemType Directory -Path $wheels -Force | Out-Null
    $requirements = Join-Path $script:CodeRoot 'requirements.txt'
    $common = '-m pip --isolated --disable-pip-version-check --cache-dir "' + (Join-Path $script:Runtime 'pip-cache') + '" '
    # Try an offline installation first when pre-downloaded wheels are available.
    $installed = $false
    if (@(Get-ChildItem -LiteralPath $wheels -Filter '*.whl' -ErrorAction SilentlyContinue).Count -gt 0) {
        $local = Invoke-HiddenProcess $Python ($common + 'install --no-index --find-links "' + $wheels + '" --only-binary=:all: -r "' + $requirements + '"') 300 '보관된 화면 패키지 설치 중'
        $installed = $local.Code -eq 0
    }
    if (-not $installed) {
        # pip's raw format reports actual bytes as "Progress <received> of <total>".
        # Older pip versions without raw support still show an elapsed-time heartbeat.
        $help = Invoke-HiddenProcess $Python ($common + 'download --help') 30 '다운로드 준비 중'
        $progressOption = if ($help.Output -match '\boff,\s*raw\b|\braw\]') { 'raw' } else { 'on' }
        $download = Invoke-HiddenProcess $Python ($common + 'download --progress-bar ' + $progressOption + ' --index-url https://pypi.org/simple --timeout 20 --retries 1 --only-binary=:all: --dest "' + $wheels + '" -r "' + $requirements + '"') 600 '화면 패키지 다운로드 중' -DownloadProgress
        if ($download.Code -ne 0) {
            Add-Content -LiteralPath $script:SetupLog -Value $download.Error -Encoding UTF8
            throw '화면 패키지를 다운로드하지 못했습니다. 인터넷을 확인하거나 같은 Windows 아키텍처용 wheel 파일을 downloads\wheels에 넣고 Setup.cmd를 다시 실행하세요. 기존 데이터는 보존했습니다.'
        }
        $install = Invoke-HiddenProcess $Python ($common + 'install --no-index --find-links "' + $wheels + '" --only-binary=:all: -r "' + $requirements + '"') 300 '화면 패키지 설치 중'
        if ($install.Code -ne 0) {
            Add-Content -LiteralPath $script:SetupLog -Value $install.Error -Encoding UTF8
            throw '화면 패키지 설치에 실패했습니다. logs\setup.log와 설치 안내서를 확인하세요.'
        }
    }
    $ready = Test-PythonRuntime $Python -Gui
    if (-not $ready) { throw 'Qt Quick 화면 검사에 실패했습니다. 로그를 확인하고 Setup.cmd로 복구하세요.' }
    return $ready
}

function Initialize-Environment {
    $script:SetupWatch = [System.Diagnostics.Stopwatch]::StartNew()
    $script:CompletedStages = 0
    foreach ($directory in @('runtime', 'logs', 'downloads', 'data')) {
        New-Item -ItemType Directory -Path (Join-Path $script:Root $directory) -Force | Out-Null
    }
    $setupLock = $null
    try {
        $setupLock = [System.IO.File]::Open((Join-Path $script:Runtime 'setup.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    } catch { throw '다른 실행 창에서 환경을 준비 중입니다. 완료 후 다시 실행하세요.' }
    try {
        # Opening exclusively prevents rebuilding the environment while the app holds its lock.
        $applicationLock = Join-Path $script:Root 'data\application.lock'
        if (Test-Path -LiteralPath $applicationLock) {
            try { $handle = [System.IO.File]::Open($applicationLock, 'Open', 'ReadWrite', 'None'); $handle.Dispose() }
            catch { throw '프로그램이 이미 실행 중입니다. 열린 창을 사용하거나 종료 후 다시 실행하세요.' }
        }
        Write-Step '[1/4] 사용 가능한 Python과 필수 기능을 확인합니다.'
        Set-SetupStage 0 'Python 확인 중'
        $selected = $null
        foreach ($candidate in @(Get-PythonCandidates)) {
            $details = Test-PythonRuntime $candidate
            if ($details) { $selected = $details; break }
        }
        if (-not $selected) { $selected = Install-LocalPython }
        Write-Step ('  확인: Python ' + $selected.version + ' · ' + $selected.executable)
        Write-Step '[2/4] 앱 전용 실행 환경을 확인합니다.'
        Set-SetupStage 1 '앱 실행 환경 확인 중'
        $venv = Join-Path $script:Runtime 'venv'
        $venvPython = Join-Path $venv 'Scripts\python.exe'
        $ready = Test-PythonRuntime $venvPython
        if (-not $ready -and -not $CheckOnly) {
            if (Test-Path -LiteralPath $venv) {
                $oldPath = Assert-RuntimePath $venv
                $backupPath = Assert-RuntimePath ($venv + '.old-' + (Get-Date -Format 'yyyyMMddHHmmssfff'))
                Move-Item -LiteralPath $oldPath -Destination $backupPath
                Write-Step '  사용할 수 없는 기존 실행 환경은 삭제하지 않고 runtime 안에 보관했습니다.'
            }
            $basePython = Join-Path $selected.base_prefix 'python.exe'
            $created = Invoke-HiddenProcess $basePython ('-m venv --without-pip "' + $venv + '"') 120 '앱 전용 실행 환경 만드는 중'
            if ($created.Code -ne 0) { throw ('앱 전용 실행 환경 생성 실패: ' + $created.Error) }
            $ready = Test-PythonRuntime $venvPython
        }
        if (-not $ready) { throw '앱 전용 환경이 없습니다. 점검만 실행한 경우 Setup.cmd로 환경을 준비하세요.' }
        Write-Step '[3/4] 화면 패키지와 Qt Quick 창 생성을 확인합니다.'
        Set-SetupStage 2 '화면 패키지 준비 중'
        $packages = @()
        if (-not $RuntimeOnly) {
            $ready = Ensure-UiPackages $venvPython
            $packages = @('PySide6==6.10.2')
        }
        Write-Step '  VS Code, Excel, 별도 DB 서버는 실행 필수 항목이 아닙니다.'
        Set-SetupStage 3 '최종 점검 결과 저장 중'
        $report = [ordered]@{ checked_at = (Get-Date -Format 'o'); python = $ready; external_packages = $packages; google_account_configured = (Test-Path -LiteralPath (Join-Path $script:Root 'credentials\client_secret.json')) }
        $report | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $script:Root 'logs\environment.json') -Encoding UTF8
        Write-Step '[4/4] 실행 준비가 완료되었습니다. Google 계정 연결은 앱에서 별도로 진행합니다.'
        Set-SetupStage 4 '준비 완료'
        if ($Launch) {
            $pythonw = Join-Path $venv 'Scripts\pythonw.exe'
            if (-not (Test-Path -LiteralPath $pythonw)) { throw 'pythonw.exe가 없습니다. 실행 환경 복구가 필요합니다.' }
            $entryPoint = Join-Path $script:CodeRoot 'run.pyw'
            Start-Process -FilePath $pythonw -ArgumentList ('"' + $entryPoint + '"') -WorkingDirectory $script:Root -WindowStyle Normal
        }
    } finally {
        Write-Progress -Id 17 -Activity '프로그램 설치 준비 (완료 단계 기준)' -Completed
        if ($script:SetupWatch) { $script:SetupWatch.Stop() }
        if ($setupLock) { $setupLock.Dispose() }
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    try { Initialize-Environment; exit 0 }
    catch { Write-Step ('오류: ' + $_.Exception.Message); exit 1 }
}
