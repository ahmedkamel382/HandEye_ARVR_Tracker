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
    [string]$Hand7Dll,         # optional path to hand_gesture_7class_c10.dll; SHA-256 enforced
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

# hand7 C10 DLL acquisition and SHA-256 enforcement (never prints tokens).
$Hand7ExpectedSha = '155FD14D81AB2D539F08E021B0F0744228350ACD4F24EC3E6BF08D9BF9C833D9'
$Hand7DllPath = if ($Hand7Dll) { (Resolve-Path $Hand7Dll).Path } else { "$Repo\assets\hand7\hand_gesture_7class_c10.dll" }
if (-not (Test-Path $Hand7DllPath)) {
    Invoke-Native 'Download hand7 C10 DLL' {
        gh release download hand7-assets-v1 --repo ahmedkamel382/HandEye_ARVR_Tracker `
           --pattern 'hand_gesture_7class_c10.dll' --dir "$Repo\assets\hand7" --clobber
    }
}
if (-not (Test-Path $Hand7DllPath)) { throw "hand7 C10 DLL not found: $Hand7DllPath" }
$Hand7ActualSha = (Get-FileHash -LiteralPath $Hand7DllPath -Algorithm SHA256).Hash
if ($Hand7ActualSha -ne $Hand7ExpectedSha) {
    throw "hand7 C10 DLL SHA-256 mismatch: expected $Hand7ExpectedSha, got $Hand7ActualSha"
}

$venvPython = "$Venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) { throw "No Python environment at $Venv. Run setup.bat first, or pass -Venv." }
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
$python = "$Stage\runtime\python"
Copy-Tree $pyHome $python @("$pyHome\Doc", "$pyHome\include", "$pyHome\libs", "$pyHome\Scripts", "$pyHome\Tools",
    "$pyHome\Lib\site-packages", "$pyHome\Lib\test", "$pyHome\Lib\idlelib", "$pyHome\Lib\ensurepip",
    "$pyHome\Lib\lib2to3", "$pyHome\Lib\turtledemo") @('NEWS.txt', '*_d.dll', '*_d.pyd', '*_d.exe', '*.pdb')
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
    'ai_pipeline\hand_kinematics\hand_preprocess.py', 'ai_pipeline\hand_kinematics\index_tracker.py',
    'core_engine\os_integration\tester\handeye_tester.py', 'core_engine\os_integration\tester\tester_app.py',
    'core_engine\os_integration\tester\tester_engine.py', 'core_engine\os_integration\tester\osi_capi.py',
    'core_engine\os_integration\tester\launcher\handeye_tester.ico')) {
    if (-not (Test-Path "$Repo\$file")) { throw "Missing from the repository: $file" }
    New-Item -ItemType Directory -Force (Split-Path "$Stage\$file") | Out-Null
    Copy-Item "$Repo\$file" "$Stage\$file"
}

# Packaged hand7 profile (v3): the 7-class C10 model is the product default.
# Fist hold-to-drag is ON; open palm freezes movement for 3 s (actions still work);
# PR B (peace right-click and like/dislike scroll) is ON by default.
# Three_class is only a dormant explicit opt-in.
New-Item -ItemType Directory -Force "$Stage\assets\hand7" | Out-Null
Copy-Item $Hand7DllPath "$Stage\assets\hand7\hand_gesture_7class_c10.dll"
@"
# Packaged default settings profile (staged in the install folder; the engine's built-in defaults are identical,
# and a missing %APPDATA% ini is created with these values. Copy it there by hand to pin a user profile).
# 7-class C10 hand model: fist hold-to-drag, palm freezes movement for 3 s (actions still work).
# peace_right_click and like_dislike_scroll are ON by default.
[app]
settings_version = 3
[gestures]
hand_model = seven_class
[hand7]
peace_right_click = true
like_dislike_scroll = true
fist_onset_seconds = 0.10
fist_release_seconds = 0.20
palm_onset_seconds = 0.55
palm_release_seconds = 0.10
max_hold_seconds = 30.0
lookback_fist_seconds = 0.10
lookback_palm_seconds = 0.10
post_hold_seconds = 0.15
palm_freeze_seconds = 3.0
"@ | Set-Content -Path "$Stage\os_integration_hand7.ini" -Encoding utf8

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
$stagedC10 = "$Stage\assets\hand7\hand_gesture_7class_c10.dll"
if (-not (Test-Path $stagedC10)) { throw 'Staged hand7 C10 DLL is missing.' }
if ((Get-FileHash -LiteralPath $stagedC10 -Algorithm SHA256).Hash -ne $Hand7ExpectedSha) {
    throw 'Staged hand7 C10 DLL SHA-256 mismatch.'
}
if (-not (Test-Path "$Stage\os_integration_hand7.ini")) { throw 'Staged hand7 seven_class profile is missing.' }
$stagedProfile = Get-Content -Raw "$Stage\os_integration_hand7.ini"
if ($stagedProfile -notmatch 'hand_model = seven_class') { throw 'Staged profile does not select the 7-class hand model.' }
if ($stagedProfile -notmatch 'peace_right_click = true' -or $stagedProfile -notmatch 'like_dislike_scroll = true') {
    throw 'Staged profile must enable PR B (peace right-click, like/dislike scroll) by default.'
}

# The engine refuses any other adaptive blink model and would quietly use the hybrid detector instead.
$digest = (Get-FileHash "$Stage\ai_pipeline\gaze_intent\models\blink_adaptive_et.dll" -Algorithm SHA256).Hash.ToLower()
if (-not $text.Contains($digest)) { throw 'blink_adaptive_et.dll is not the model that core_engine.exe was built for.' }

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
