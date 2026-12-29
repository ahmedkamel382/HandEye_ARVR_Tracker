<#
Installs a HandEye setup file into a folder, compares it with the package, and uninstalls it again.

    check_installer.ps1 -Setup <HandEye-Setup-x.y.z.exe> -Package <package folder> -Folder <new folder>

Used by .github/workflows/release.yml. It starts no HandEye program, camera or mouse. It refuses to run where HandEye
is already installed, because it would replace and then remove that copy.
#>
param(
    [Parameter(Mandatory)][string]$Setup,
    [Parameter(Mandatory)][string]$Package,
    [Parameter(Mandatory)][string]$Folder
)
$ErrorActionPreference = 'Stop'
$Setup = (Resolve-Path $Setup).Path; $Package = (Resolve-Path $Package).Path
$uninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6B0F3C52-8E0D-4B0C-9E57-5D3D2C1A7F41}_is1'
foreach ($hive in 'HKLM:', 'HKCU:') {
    if (Test-Path "$hive\$uninstallKey") { throw 'HandEye is already installed on this PC; nothing was changed.' }
}
if (Test-Path $Folder) { throw "$Folder already exists; nothing was changed." }

function Invoke-Setup([string]$What, [string]$Program, [string[]]$Arguments) {
    $process = Start-Process $Program -ArgumentList (@('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART') + $Arguments) -PassThru
    $null = $process.Handle   # without this, Windows PowerShell loses the exit code
    if (-not $process.WaitForExit(600000)) { $process.Kill(); throw "$What did not finish in 10 minutes" }
    if ($process.ExitCode -ne 0) { throw "$What failed (exit code $($process.ExitCode))" }
}

Invoke-Setup 'Setup' $Setup @('/CURRENTUSER', "/DIR=`"$Folder`"")
$files = Get-ChildItem $Package -Recurse -File
foreach ($file in $files) {
    $copy = $Folder + $file.FullName.Substring($Package.Length)
    if (-not (Test-Path -LiteralPath $copy)) { throw "Not installed: $copy" }
    if ((Get-FileHash -LiteralPath $copy).Hash -ne (Get-FileHash -LiteralPath $file.FullName).Hash) { throw "Installed differently: $copy" }
}
"Installed: all $($files.Count) files are identical to the package"

# Clean-PATH installed binary & C-API smoke test
$origPath = $env:PATH
$origPyHome = $env:PYTHONHOME
$origPyPath = $env:PYTHONPATH
$origAiRoot = $env:AI_PIPELINE_ROOT
$tmpAvi = Join-Path $env:TEMP 'handeye_cd_smoke.avi'
Push-Location $Folder
try {
    $env:PATH = 'C:\Windows\System32;C:\Windows'
    $env:PYTHONHOME = $null
    $env:PYTHONPATH = $null
    $env:AI_PIPELINE_ROOT = $null

    & "$Folder\runtime\python\python.exe" -c "import cv2, numpy as np, sys; vw = cv2.VideoWriter(sys.argv[1], cv2.VideoWriter_fourcc(*'MJPG'), 60, (640, 480)); f = np.zeros((480, 640, 3), dtype=np.uint8); [vw.write(f) for _ in range(3)]; vw.release()" "$tmpAvi"
    if ($LASTEXITCODE -ne 0) { throw "Failed to create smoke video (exit code $LASTEXITCODE)" }

    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $checkOut = & "$Folder\core_engine.exe" --check --blink-mode adaptive_ml --hand7-dll assets/hand7/hand_gesture_7class_c10.dll --video "$tmpAvi" 2>&1
    $checkExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    if ($checkExit -ne 0) { throw "Installed core_engine --check failed (exit code $checkExit): $($checkOut -join "`n")" }
    if ((($checkOut | ForEach-Object { $_.ToString() }) -join "`n") -notmatch '\[ OK \] adaptive blink') {
        throw "Installed core_engine --check did not load adaptive blink: $($checkOut -join "`n")"
    }

    & "$Folder\runtime\python\python.exe" -c "import ctypes; d = ctypes.CDLL(r'$Folder\os_integration_capi.dll'); assert d.osi_version() == 5"
    if ($LASTEXITCODE -ne 0) { throw "Installed os_integration_capi.dll smoke test failed (exit code $LASTEXITCODE)" }
    'Smoke test: installed core_engine.exe and os_integration_capi.dll passed under clean PATH'
} finally {
    Pop-Location
    $env:PATH = $origPath
    $env:PYTHONHOME = $origPyHome
    $env:PYTHONPATH = $origPyPath
    $env:AI_PIPELINE_ROOT = $origAiRoot
    Remove-Item -LiteralPath $tmpAvi -Force -ErrorAction SilentlyContinue
}

# Silent in-place upgrade test (preserving user INI)
$iniDir = "$env:APPDATA\HandEyeTracker"
$iniFile = "$iniDir\os_integration.ini"
if (-not (Test-Path -LiteralPath $iniFile)) {
    New-Item -ItemType Directory -Force -Path $iniDir | Out-Null
    $beforeIni = '# cd-upgrade-marker'
    Set-Content -LiteralPath $iniFile -Value $beforeIni -NoNewline -Encoding utf8
    $createdIni = $true
} else {
    $beforeIni = Get-Content -Raw -LiteralPath $iniFile
    $createdIni = $false
}
Invoke-Setup 'Upgrade' $Setup @('/CURRENTUSER', "/DIR=`"$Folder`"")
if (-not (Test-Path -LiteralPath "$Folder\HandEye.exe")) { throw "Upgrade did not preserve HandEye.exe in $Folder" }
if ((Get-Content -Raw -LiteralPath $iniFile) -ne $beforeIni) { throw "Upgrade modified user INI at $iniFile" }
'Upgrade: HandEye.exe present and user INI preserved'

Invoke-Setup 'Uninstall' (Get-ChildItem "$Folder\unins*.exe" | Select-Object -First 1).FullName @()
for ($i = 0; $i -lt 60 -and (Test-Path $Folder); $i++) { Start-Sleep -Milliseconds 500 }   # it deletes itself last
if (Test-Path $Folder) { throw "Uninstall left files in $Folder" }
if (Test-Path "HKCU:\$uninstallKey") { throw 'Uninstall left its entry in Windows' }
if ($createdIni) {
    Remove-Item -LiteralPath $iniFile -Force -ErrorAction SilentlyContinue
    if ((Test-Path -LiteralPath $iniDir) -and -not (Get-ChildItem -LiteralPath $iniDir -Force)) {
        Remove-Item -LiteralPath $iniDir -Force -ErrorAction SilentlyContinue
    }
}
'Uninstalled: nothing left behind'
