# Packaging: the installable HandEye Tracker

`build_package.ps1` turns the repository into a Windows installer. The PC that installs it needs no Python,
Visual Studio or repository.

```powershell
powershell -ExecutionPolicy Bypass -File core_engine\os_integration\packaging\build_package.ps1
```

* Needs the normal project setup (`setup.bat`, Visual Studio 2022 or newer with C++) and [Inno Setup 6 or 7](https://jrsoftware.org/isinfo.php).
* `-VcpkgInstalled <folder>` reuses an existing `vcpkg_installed`; `-SkipBuild` only assembles again.
* Output: `out\package\HandEye` (the program folder) and `out\package\HandEye-Setup-<version>.exe`.
* `-Version 1.2.3` sets the version of the installer and the launchers.

## Making a release

`.github/workflows/release.yml` builds the installer on GitHub from a tag:

1. Merge everything into the branch and wait for the green CI check.
2. Tag that commit and push the tag:

   ```powershell
   git tag v1.0.1 origin/first-full-working-demo
   git push origin v1.0.1
   ```

3. GitHub builds the installer, runs the tests on that build (`core_e2e` runs in `ci.yml`), installs and uninstalls it,
   and prepares a **draft** release with the installer and its SHA-256.
4. Download the installer from the draft, try it with a camera, and press *Publish release*. GitHub has no camera, so
   this step stays with a person.

A pull request that changes `packaging/` or the workflow gets the same build and tests; its installer is under
*Artifacts* on the workflow's page. The workflow never changes a release that already exists. `requirements-build.txt`
lists the exact Python packages; update it when `requirements.txt` changes a package that is shipped.

## What the user gets

| Start menu | Runs |
| --- | --- |
| HandEye Tracker | `core_engine --control`. Real mouse, **starts paused**: Ctrl+Alt+P to begin, F9 or the tray icon to quit. |
| HandEye Practice | `core_engine --preview`. Camera window; the mouse is not touched. |
| HandEye Tester | `HandEyeTester.exe`, the test bench: hand, gestures, gaze and winks one at a time. The mouse is simulated unless the user chooses otherwise. |
| Check HandEye | `core_engine --check` in a console window. |

`HandEye.exe` shows a card while the engine loads, then opens the main window: Start and Pause, how to use it, a live
preview and all settings. Closing the window leaves HandEye running; its icon near the clock, or starting HandEye again,
brings the window back. In practice mode the window opens from the icon only. If the engine stops with an error, a message says what to do. The Setup
program can also add desktop shortcuts for HandEye Tracker and HandEye Tester.

Setup asks for administrator approval. `HandEye-Setup-<version>.exe /CURRENTUSER` installs without it, for one user.

The engine's messages go to
`%LOCALAPPDATA%\HandEyeTracker\engine.log`. Settings stay in `%APPDATA%\HandEyeTracker` after an uninstall.

## The two launchers

`launcher/launcher_common.hpp` and `launcher/start_window.hpp` are shared by `HandEye.exe` and `HandEyeTester.exe`
(source: `../tester/launcher/`). Both ignore the PC's own Python settings, refuse folders MediaPipe cannot use, start only
once, and explain a failed start. `HandEyeTester.exe` also works from a build folder of the repository, where it uses
`.venv` instead of the bundled Python.

## How it works

* **Relative paths.** CMake bakes this PC's Python path into `core_engine.exe` (`build_paths.hpp`). The script replaces
  that *generated* header in its own build folder with paths relative to the install folder. No source file changes.
  `HandEye.exe` starts the engine from the install folder, which is what makes the paths resolve, so
  `core_engine.exe` must not be started from another folder.
* **Bundled Python.** `runtime\python` is the build PC's Python 3.11 standard library plus the packages in
  `requirements-runtime.txt` and what those need (`bundle_packages.py`). Anything else in `.venv`, such as torch or
  Jupyter, stays out, so the package has the same content on every build PC. matplotlib is in because MediaPipe imports it.
  A new import in the engine or the tester must be added to that file.
* **Hand gestures.** `HandEye.exe` starts the engine with `--hand7-dll assets/hand7/hand_gesture_7class_c10.dll`, the
  7-gesture model. The file (69 MB) is not in the repository: the script takes it from `assets\hand7` or
  `out\downloads`, or downloads it from the `hand7-assets-v1` release, and accepts only the released SHA-256.
  `HandEye.exe` checks the SHA-256 again at every start. If the file is missing or changed, it says so and starts
  without hand gestures; pointing and the eyes still work. `HandEye.exe --legacy-hand` goes back to the older pinch and
  fist model.
* **Blink detection.** `HandEye.exe` starts the engine with `--blink-mode adaptive_ml` (`blink_adaptive_et.dll`, the
  adaptive model). The engine checks the file's SHA-256 and uses the hybrid detector if it is missing or changed;
  `engine.log` then has a `[warning]` line. To compare or go back: `HandEye.exe --blink-mode hybrid`. The engine's own
  default, without `HandEye.exe`, is still `hybrid`.
* **Install folder.** MediaPipe crashes if its path contains non-English letters (tested with Arabic), so the installer
  and `HandEye.exe` both refuse such a folder. The default is Program Files, which also needs administrator approval.

The script checks that no path of the build PC is left in the engine, and that both MediaPipe trackers and
the 7-gesture model run using only files inside the package. It never starts the engine, the camera or the mouse. The installer is not code-signed, so
Windows SmartScreen warns the first time it runs.
