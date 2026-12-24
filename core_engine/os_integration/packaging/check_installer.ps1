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

Invoke-Setup 'Uninstall' (Get-ChildItem "$Folder\unins*.exe" | Select-Object -First 1).FullName @()
for ($i = 0; $i -lt 60 -and (Test-Path $Folder); $i++) { Start-Sleep -Milliseconds 500 }   # it deletes itself last
if (Test-Path $Folder) { throw "Uninstall left files in $Folder" }
if (Test-Path "HKCU:\$uninstallKey") { throw 'Uninstall left its entry in Windows' }
'Uninstalled: nothing left behind'
