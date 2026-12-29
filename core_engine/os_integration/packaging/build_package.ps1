<#
Builds the installable HandEye Tracker package.

    powershell -ExecutionPolicy Bypass -File core_engine\os_integration\packaging\build_package.ps1

Steps: configure -> make the engine's paths relative -> compile -> assemble out\package\HandEye -> verify
-> compile the installer (only when Inno Setup 6 or 7 is installed).

It never starts core_engine.exe, the camera or the mouse, and changes nothing outside out\.
Only the generated header in the build folder is replaced; no source file is edited.
#>
param(
    [string]$Venv,             # project Python environment; default <repo>\.venv
    [string]$VcpkgInstalled,   # reuse an existing vcpkg_installed folder instead of building OpenCV again
    [switch]$SkipBuild,        # assemble again from the last build
    [switch]$SkipInstaller,
    [ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version = '1.0.0'   # release.yml passes the version of the tag
)
$ErrorActionPreference = 'Stop'
$Repo    = (Resolve-Path "$PSScriptRoot\..\..\..").Path
$Build   = "$Repo\out\pkg"
$Stage   = "$Repo\out\package\HandEye"
if (-not $Venv) { $Venv = "$Repo\.venv" }

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Invoke-Native([string]$What, [scriptblock]$Command) {
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit code $LASTEXITCODE)" }
}
function Copy-Tree([string]$From, [string]$To, [string[]]$ExcludeDirs = @(), [string[]]$ExcludeFiles = @()) {
    $arguments = @($From, $To, '/E', '/MT:8', '/R:2', '/W:1', '/NFL', '/NDL', '/NJH', '/NJS', '/NP', '/XD', '__pycache__') + $ExcludeDirs +
                 @('/XF', '*.pyc') + $ExcludeFiles
    & robocopy.exe @arguments | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Copy failed: $From -> $To (robocopy $LASTEXITCODE)" }
}

$venvPython = "$Venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) { throw "No Python environment at $Venv. Run setup.bat first, or pass -Venv." }

# The 7-gesture hand model is too large for the repository. It must be exactly this file.
$handModel    = 'assets\hand7\hand_gesture_7class_c10.dll'
$handModelSha = '155fd14d81ab2d539f08e021b0f0744228350acd4f24ec3e6bf08d9bf9c833d9'
$handModelUrl = 'https://github.com/ahmedkamel382/HandEye_ARVR_Tracker/releases/download/hand7-assets-v1/hand_gesture_7class_c10.dll'
function Test-HandModel([string]$Path) {
    (Test-Path -LiteralPath $Path) -and (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -eq $handModelSha
}
# The repository's copy if there is one, else the one downloaded before, else a download into out\.
function Get-HandModel {
    $cached = "$Repo\out\downloads\hand_gesture_7class_c10.dll"
    foreach ($candidate in "$Repo\$handModel", $cached) { if (Test-HandModel $candidate) { return $candidate } }
    Write-Host "Downloading $handModelUrl"
    New-Item -ItemType Directory -Force (Split-Path $cached) | Out-Null
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = 'SilentlyContinue'      # the progress bar makes Windows PowerShell many times slower
    for ($try = 1; ; $try++) {
        try { Invoke-WebRequest $handModelUrl -OutFile "$cached.part" -UseBasicParsing; break }
        catch { if ($try -ge 3) { throw "The hand model could not be downloaded: $_" }; Start-Sleep -Seconds (5 * $try) }
    }
    if (-not (Test-HandModel "$cached.part")) { throw "The downloaded hand model is not the released file (wrong SHA-256): $cached.part" }
    Move-Item -Force "$cached.part" $cached
    return $cached
}

$pyHome = (& $venvPython -c "import sys; print(sys.base_prefix)").Trim()
$pySite = "$Venv\Lib\site-packages"

# Visual Studio 2022 (17.x) or newer, any edition, with the C++ tools.
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vs = if (Test-Path $vswhere) {
    & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -version '[17.0,)' -property installationPath
}
if (-not $vs) { throw 'Visual Studio 2022 or newer with "Desktop development with C++" was not found.' }

# ---------------------------------------------------------------- build
if (-not $SkipBuild) {
    Step 'Configure'
    & cmd.exe /d /c "`"$vs\VC\Auxiliary\Build\vcvars64.bat`" >nul 2>&1 && set" | ForEach-Object {
        if ($_ -match '^([^=]+)=(.*)$') { Set-Item -Path "env:$($matches[1])" -Value $matches[2] }
    }
    $cmakeDir = "$vs\Common7\IDE\CommonExtensions\Microsoft\CMake"
    $env:PATH = "$cmakeDir\CMake\bin;$cmakeDir\Ninja;$env:PATH"
    $vcpkgToolchain = "$vs\VC\vcpkg\scripts\buildsystems\vcpkg.cmake"
    if (-not (Test-Path $vcpkgToolchain) -and $env:VCPKG_INSTALLATION_ROOT) {
        $vcpkgToolchain = "$env:VCPKG_INSTALLATION_ROOT\scripts\buildsystems\vcpkg.cmake"
    }
    $configure = @('-S', $Repo, '-B', $Build, '-G', 'Ninja', '-DCMAKE_BUILD_TYPE=Release', '-DBUILD_TESTING=ON',
                   "-DPython3_EXECUTABLE=$($venvPython -replace '\\','/')",
                   "-DCMAKE_TOOLCHAIN_FILE=$($vcpkgToolchain -replace '\\','/')",
                   '-DVCPKG_TARGET_TRIPLET=x64-windows', "-DHANDEYE_VERSION=$Version")
    if ($VcpkgInstalled) {
        $configure += @('-DVCPKG_MANIFEST_INSTALL=OFF', "-DVCPKG_INSTALLED_DIR=$($VcpkgInstalled -replace '\\','/')")
    }
    Invoke-Native 'CMake configure' { cmake @configure }

    # The engine bakes this PC's Python path in at configure time. For a package the paths must be relative to the
    # install folder; HandEye.exe starts the engine from there.
    $header = @'
// Written by packaging/build_package.ps1: paths relative to the install folder.
#pragma once
namespace core::paths {
inline constexpr const char* kAiPipelineDir = "ai_pipeline";
inline constexpr const char* kPyHomeDir     = "runtime/python";
inline constexpr const char* kPySiteDir     = "runtime/python/Lib/site-packages";
}
'@
    [IO.File]::WriteAllText("$Build\generated\build_paths.hpp", $header)

    Step 'Compile'
    Invoke-Native 'Build' { cmake --build $Build }
}
if (-not (Test-Path "$Build\core_engine.exe")) { throw "No build in $Build. Run without -SkipBuild." }

# ---------------------------------------------------------------- assemble
Step 'Assemble'
if (Test-Path $Stage) { Remove-Item -Recurse -Force $Stage }
New-Item -ItemType Directory -Force $Stage | Out-Null

$osi = "$Build\core_engine\os_integration"
# Python's debug libraries (python311_d.dll) are there when the build PC has them installed; nothing here uses them.
Copy-Item "$Build\*.dll" $Stage -Exclude '*_d.dll'
Copy-Item "$Build\core_engine.exe", "$osi\HandEye.exe", "$osi\HandEyeTester.exe", "$osi\os_integration_capi.dll" $Stage

$crt = Get-ChildItem "$vs\VC\Redist\MSVC\*\x64\Microsoft.VC14*.CRT" -Directory |
       Sort-Object { [version]$_.Parent.Parent.Name } | Select-Object -Last 1
if (-not $crt) { throw 'The Visual C++ runtime files were not found in Visual Studio.' }
Copy-Item "$($crt.FullName)\*.dll" $Stage

# Python: the standard library, without what an installed app never uses.
# python-*.exe: GitHub's build machines keep Python's own 25 MB setup program in that folder.
$python = "$Stage\runtime\python"
Copy-Tree $pyHome $python @("$pyHome\Doc", "$pyHome\include", "$pyHome\libs", "$pyHome\Scripts", "$pyHome\Tools",
    "$pyHome\Lib\site-packages", "$pyHome\Lib\test", "$pyHome\Lib\idlelib", "$pyHome\Lib\ensurepip",
    "$pyHome\Lib\lib2to3", "$pyHome\Lib\turtledemo") @('NEWS.txt', 'python-*.exe', '*_d.dll', '*_d.pyd', '*_d.exe', '*.pdb')
Copy-Item "$($crt.FullName)\*.dll" $python
# The OpenMP runtime, for tl2cgen (gaze in the tester). Windows itself does not have it.
Copy-Item "$($crt.Parent.FullName)\Microsoft.VC14*.OpenMP\vcomp140.dll" $python
if (-not (Test-Path "$python\vcomp140.dll")) { throw 'vcomp140.dll was not found in Visual Studio.' }

# tl2cgen (used by the tester) insists that this folder exists.
New-Item -ItemType Directory -Force "$python\Library\bin" | Out-Null

# Packages: an allow list. The project environment may also hold notebooks, torch and other training tools.
Invoke-Native 'Copying the Python packages' {
    & $venvPython "$PSScriptRoot\bundle_packages.py" "$PSScriptRoot\requirements-runtime.txt" "$python\Lib\site-packages"
}

# The AI scripts and models the engine and the tester load. No datasets, notebooks or training code.
foreach ($file in @(
    'assets\face_landmarker.task', 'assets\hand_landmarker.task', 'assets\hand_gesture_rf.pkl',
    'ai_pipeline\bridge\landmark_extractors.py',
    'ai_pipeline\gaze_intent\gaze_intent.py', 'ai_pipeline\gaze_intent\blink_adaptive_features.py',
    'ai_pipeline\gaze_intent\hybrid_blink_spec.json',
    'ai_pipeline\gaze_intent\models\gaze_yaw.dll', 'ai_pipeline\gaze_intent\models\gaze_pitch.dll',
    'ai_pipeline\gaze_intent\models\gesture_model.dll', 'ai_pipeline\gaze_intent\models\blink_adaptive_et.dll',
    'ai_pipeline\gaze_intent\models\blink_adaptive_et_spec.json',
    'ai_pipeline\hand_kinematics\hand_tracker.py', 'ai_pipeline\hand_kinematics\hand_features.py',
    'ai_pipeline\hand_kinematics\hand7\hand7_mapping.py',
    'ai_pipeline\hand_kinematics\hand_preprocess.py', 'ai_pipeline\hand_kinematics\index_tracker.py',
    'core_engine\os_integration\tester\handeye_tester.py', 'core_engine\os_integration\tester\tester_app.py',
    'core_engine\os_integration\tester\tester_engine.py', 'core_engine\os_integration\tester\osi_capi.py',
    'core_engine\os_integration\tester\launcher\handeye_tester.ico')) {
    if (-not (Test-Path "$Repo\$file")) { throw "Missing from the repository: $file" }
    New-Item -ItemType Directory -Force (Split-Path "$Stage\$file") | Out-Null
    Copy-Item "$Repo\$file" "$Stage\$file"
}

New-Item -ItemType Directory -Force (Split-Path "$Stage\$handModel") | Out-Null
Copy-Item -LiteralPath (Get-HandModel) "$Stage\$handModel"

# Licences of the bundled C++ libraries (the Python packages carry theirs in *.dist-info).
$share = if ($VcpkgInstalled) { "$VcpkgInstalled\x64-windows\share" } else { "$Build\vcpkg_installed\x64-windows\share" }
New-Item -ItemType Directory -Force "$Stage\licenses" | Out-Null
foreach ($library in 'opencv4', 'libjpeg-turbo', 'libpng', 'libwebp', 'liblzma', 'tiff', 'zlib') {
    if (Test-Path "$share\$library\copyright") { Copy-Item "$share\$library\copyright" "$Stage\licenses\$library.txt" }
}
Copy-Item "$pyHome\LICENSE.txt" "$Stage\licenses\python.txt"

# Compile the scripts now: the install folder is read-only for normal users. Hash-based files ignore timestamps.
$env:PYTHONHOME = $null; $env:PYTHONPATH = $null
Invoke-Native 'Compiling the Python files' {
    & "$python\python.exe" -I -m compileall -q -j 4 --invalidation-mode unchecked-hash "$python\Lib" "$Stage\ai_pipeline" "$Stage\core_engine"
}

# ---------------------------------------------------------------- verify
Step 'Verify'
$text = [Text.Encoding]::GetEncoding(28591).GetString([IO.File]::ReadAllBytes("$Stage\core_engine.exe"))
foreach ($private in @($pyHome, $pySite, $Repo)) {
    if ($text.Contains(($private -replace '\\', '/'))) { throw "core_engine.exe still contains a path of this PC: $private" }
}
if (-not $text.Contains('runtime/python/Lib/site-packages')) { throw 'core_engine.exe was not built with relative paths.' }

# The engine refuses any other adaptive blink model and would quietly use the hybrid detector instead.
$digest = (Get-FileHash "$Stage\ai_pipeline\gaze_intent\models\blink_adaptive_et.dll" -Algorithm SHA256).Hash.ToLower()
if (-not $text.Contains($digest)) { throw 'blink_adaptive_et.dll is not the model that core_engine.exe was built for.' }

# HandEye.exe switches the hand gestures off when this file is not the one it knows.
$launcher = [Text.Encoding]::GetEncoding(28591).GetString([IO.File]::ReadAllBytes("$Stage\HandEye.exe"))
if (-not $launcher.Contains($handModelSha)) { throw 'HandEye.exe was built for another hand model.' }
if (-not (Test-HandModel "$Stage\$handModel")) { throw 'The hand model in the package is damaged.' }

# Loads both MediaPipe models from the package and runs them on a blank picture. No camera, no mouse.
$probe = @'
import os, sys
root = os.getcwd()
sys.path.insert(0, os.path.join("ai_pipeline", "bridge"))
import numpy as np, landmark_extractors as b
frame = np.zeros((480, 640, 3), np.uint8)
for name in ("FaceLandmarkExtractor", "HandLandmarkExtractor"):
    tracker = getattr(b, name)()
    rows = tracker.process_frame(frame, 1)
    tracker.shutdown()
    print(name, "ran, output", rows.shape)
sys.path.insert(0, os.path.join("ai_pipeline", "gaze_intent"))
import gaze_intent
blink = gaze_intent.AdaptiveBlinkDetector()
if not blink.ml_active: sys.exit("The adaptive blink model does not load: " + str(blink.fallback_reason))
print("AdaptiveBlinkDetector loaded")
sys.path.insert(0, os.path.join("ai_pipeline", "hand_kinematics"))
from hand_tracker import HandTracker
x, y, state = HandTracker(use_hand7=True, hand7_wire="encoded").process_frame(frame)
if state != 0: sys.exit(f"The 7-gesture model reports {state} on a blank picture")
print("7-gesture hand model loaded")
import tkinter, cv2, sklearn, joblib, tl2cgen, PIL.ImageTk
outside = sorted({m.__file__ for m in list(sys.modules.values()) if m is not sys.modules["__main__"] and getattr(m, "__file__", None)
                  and os.path.isabs(m.__file__) and not os.path.normcase(m.__file__).startswith(os.path.normcase(root))})
if outside: sys.exit("Loaded from outside the package: " + ", ".join(outside[:5]))
# Same for the Visual C++ runtime: this PC has its own copy in System32, a clean one does not.
import ctypes
from ctypes import wintypes
kernel32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
psapi.EnumProcessModules.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
handles, size, path = (wintypes.HMODULE * 4096)(), wintypes.DWORD(), ctypes.create_unicode_buffer(1024)
if not psapi.EnumProcessModules(kernel32.GetCurrentProcess(), handles, ctypes.sizeof(handles), ctypes.byref(size)):
    sys.exit("The loaded DLLs cannot be listed.")
loaded = []
for handle in handles[:size.value // ctypes.sizeof(wintypes.HMODULE)]:
    kernel32.GetModuleFileNameW(handle, path, 1024)
    loaded.append(os.path.normcase(path.value))
runtime = [p for p in loaded if os.path.basename(p).startswith(("vcomp", "msvcp1", "vcruntime", "concrt"))]
outside = [p for p in runtime if not p.startswith(os.path.normcase(root))]
if outside or not any("vcomp" in p for p in runtime): sys.exit("Visual C++ runtime from outside the package: " + ", ".join(outside))
print("everything was loaded from inside the package")
'@
[IO.File]::WriteAllText("$Repo\out\package\probe.py", $probe)
Push-Location $Stage
try {
    $env:PYTHONNOUSERSITE = '1'; $env:PYTHONDONTWRITEBYTECODE = '1'; $env:AI_PIPELINE_ROOT = 'ai_pipeline'
    $ErrorActionPreference = 'Continue'      # MediaPipe writes its notices to stderr
    & "$python\python.exe" "$Repo\out\package\probe.py"
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($code -ne 0) { throw 'The packaged Python cannot run the trackers.' }
} finally {
    Pop-Location
    $env:AI_PIPELINE_ROOT = $null
    Remove-Item "$Repo\out\package\probe.py"
}
$debug = Get-ChildItem $Stage -Recurse -Include '*.pdb', '*_d.dll', '*_d.pyd', '*_d.exe'
if ($debug) { throw "Debug files in the package: $($debug[0].FullName)" }
$setupFile = Get-ChildItem $python -File -Filter 'python-*.exe'
if ($setupFile) { throw "Python's setup program is in the package: $($setupFile[0].FullName)" }

$files = Get-ChildItem $Stage -Recurse -File
'{0} files, {1:N0} MB' -f $files.Count, (($files | Measure-Object Length -Sum).Sum / 1MB)

# ---------------------------------------------------------------- installer
if ($SkipInstaller) { return }
Step 'Installer'
$iscc = foreach ($release in 7, 6) {
    foreach ($base in $env:ProgramFiles, ${env:ProgramFiles(x86)}, "$env:LOCALAPPDATA\Programs") { "$base\Inno Setup $release\ISCC.exe" }
}
$iscc = $iscc | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    Write-Warning "Inno Setup is not installed, so no installer was made. The package itself is ready: $Stage"
    return
}
Invoke-Native 'Inno Setup' { & $iscc /Q "/DAppVersion=$Version" "/DStage=$Stage" "/O$Repo\out\package" "$PSScriptRoot\handeye.iss" }
$setup = "$Repo\out\package\HandEye-Setup-$Version.exe"
'{0}  {1:N0} MB  SHA-256 {2}' -f $setup, ((Get-Item $setup).Length / 1MB), (Get-FileHash $setup -Algorithm SHA256).Hash.ToLower()
