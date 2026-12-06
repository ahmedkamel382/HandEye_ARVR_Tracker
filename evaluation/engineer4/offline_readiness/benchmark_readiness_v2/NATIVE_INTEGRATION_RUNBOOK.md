# Engineer 4 — Attended Native Integration Runbook (File-Backed, Future Authorized Execution Only)

- **Document ID:** `E4_NATIVE_INTEGRATION_RUNBOOK_01`
- **Status:** `PREPARED OFFLINE — NOT AUTHORIZED FOR NATIVE EXECUTION`
- **Governing Safety Baseline:** Engineer 5 PR #17 Rev 4 & Native Plan Addendum (`152a49e7d9c5e507ff97f1f08e4a8700d25f4fca3f995a7b3176b0b354b9b098`), Disposable Supervisor Candidate 02 (`d2abea9b990502bd4500e10a8ef4ecfd0ef3d5907b83d0e10c347a66b5dbb49b`), and `E4_NATIVE_BINDING_CANDIDATE01_UNBOUND`.
- **Execution Boundary:** Future **file-backed** native integration (`--video <hashed_file>`) is strictly distinct from the subsequent **live-camera** 4-cell preliminary hand benchmarks. Neither is authorized by this document.

> [!CAUTION]
> **NO NATIVE COMMANDS IN THIS RUNBOOK ARE AUTHORIZED FOR EXECUTION TODAY.**
> Every command below is explicitly classified as either **[OFFLINE-SAFE PREPARATION]** or **[AUTHORIZED-ONLY NATIVE INTEGRATION — DO NOT RUN WITHOUT DUAL WRITTEN R6 AUTHORIZATION AND MERGED R1 RELEASE]**.

---

## 1. Required Pre-Execution Approvals & Artifacts (R1, R6, E5 Item 3)

Before any native binary may be bound or launched, ALL of the following MUST exist as authentic, verified, locally archived artifacts:
1. **E1 / Core Engine Lifecycle Disposition (B4B):** Explicit component-owner disposition by Karim (Engineer 1) and acting-implementer concurrence by Ahmed regarding `v1.1-A1-E4-Candidate03` (`E4_B4B_EXTERNAL_CANDIDATE_03.zip`, SHA-256 `d328fbe35f86ab361612a9a74f2bac8d161becf2d0d56f549a14f5d4c806aa4b`).
2. **Original Direct Engineer 5 Rev 5 Approval Artifact:** Direct written artifact from Engineer 5 for PR #17 Rev 5 (or the subsequent final accepted Release commit).
3. **Engineer 4-Accepted and Merged Official Release (R1):** Exact merged commit on `first-full-working-demo`, tree SHA, merge commit SHA, reproducible Release build provenance, and exact `core_engine.exe` SHA-256. Unmerged PR #17 Rev 5 (`0647f5dda5891f98bae7ad6956b234e9568028f1`) is **ineligible**.
4. **Separately Versioned Bound Supervisor Review (E5 Item 3 — Currently PENDING):** Exact-byte independent Engineer 5 review and approval of a future bound supervisor candidate derived from `E4_NATIVE_BINDING_CANDIDATE01_UNBOUND`.
5. **Dual Written Individual Run Authorization (R6):** Separate signed/written authorization from **BOTH** Project Owner (Ahmed) **AND** Engineer 5 specifying:
   - Exact session date (`YYYY-MM-DD`).
   - Exact dedicated standard local Windows test account name.
   - Exact bound `core_engine.exe` SHA-256.
   - Exact input video file SHA-256 (`camera_permitted = false`).
   - Exact authorized operation (`file-backed-integration`).
   - Code-review approval alone **NEVER** authorizes execution.

---

## 2. Dedicated Standard Local Windows Test-Account Preparation (K1)

**[AUTHORIZED-ONLY NATIVE INTEGRATION — DO NOT EXECUTE DURING OFFLINE PREP]**
1. Create a dedicated **standard (non-administrator)** local Windows test account (e.g., `HandEyeTestStd01`) solely for attended native integration and future benchmarks.
2. Sign into that account directly on an interactive Windows console session (never via elevated terminal or RDP-only detached handle).
3. Verify non-elevation: `whoami /groups` must NOT list `BUILTIN\Administrators` with `Enabled group`.
4. Verify base Python interpreter (T2): `py -3.11 -I -S -B -c "import sys; print(sys.executable, sys.prefix == sys.base_prefix)"` must return a real base `python.exe` with `True` and zero adjacent `pyvenv.cfg`.

---

## 3. Actual Known-Folder Verification, Disk Space & Custody Volume (K1, N2)

**[AUTHORIZED-ONLY NATIVE INTEGRATION]**
1. **Known-Folder Resolution (K1):** Resolve `FOLDERID_RoamingAppData` (`{3EB685DB-65F9-4CF6-A03A-E3EF65729F3D}`) and `FOLDERID_LocalAppData` (`{F1B32785-6FBA-4FCF-9D55-7B8E7F157091}`) strictly via Win32 `SHGetKnownFolderPath` inside the future approved bound supervisor (never trust mutable `%APPDATA%` / `%LOCALAPPDATA%`).
2. **Actual Custody-Volume Verification (N2 — Zero `"where applicable"` Exceptions):**
   - Resolve volume mount root and NTFS serial via `GetVolumePathNameW` / `GetVolumeInformationW` for `Roaming` parent, `Local` parent, and the transaction custody root.
   - Expected host volume on this machine is `C:` (subject to live verification during the authorized session).
   - **Any volume mismatch fails closed immediately.**
3. **Disk-Space Checks:**
   - Require `>= 5 GB` free on the custody volume (`C:`) for transaction backups, staging, and attempt evidence.
   - Require `>= 10 GB` free on the permanent archive volume (`D:`) for independently verified post-restoration byte copies.

---

## 4. Environment Hygiene: Administrator Windows, External Writers & Camera Apps (N4, N5, B2)

**[AUTHORIZED-ONLY PRE-SESSION CHECKLIST]**
1. **N4 — Exact Administrator-Window Closure Checklist:**
   - Close all elevated (Administrator) PowerShell windows (`powershell.exe`, `pwsh.exe`).
   - Close all elevated Command Prompt (`cmd.exe`) and Windows Terminal windows.
   - Close all elevated Python processes and IDEs.
   - Close all settings/INI/config editors (`notepad.exe`, `notepad++.exe`, `code.exe`, `wordpad.exe`, `winword.exe`, `regedit.exe`).
   - Close all `HandEyeTracker` tray, tester, and calibration applications.
   - Any unreadable/opaque elevated writer row in `Win32_Process` **fails closed**.
2. **N5 — Camera-Application Closure Checklist:**
   - Close `WindowsCamera.exe`, `Camera.exe`, `obs64.exe`, `ffmpeg.exe`, Zoom, Teams, Discord, and browser tabs with webcam permissions.
3. **Tray Mutex Check (B2):** Verify `Local\HandEyeTrackerTray` mutex is `absent` before `SWAP`.

---

## 5. Individual Pre-SWAP Ctrl+C Rehearsal (B1, S1)

**[AUTHORIZED-ONLY — MANDATORY FOR EVERY INDIVIDUAL SESSION]**
1. Clear any inherited console Ctrl+C ignore state via `SetConsoleCtrlHandler(NULL, FALSE)` (B1).
2. Run the interactive pre-SWAP stop check inside the active console attached to the supervisor (`STOP CHECK: Focus this console and press Ctrl+C once now (30 seconds)`).
3. Record a fresh per-session `pre-swap-stop-check` receipt bound to the current `session_id` (PID, console HWND, attached PIDs, monotonic start/end timestamps, `received == 1`).
4. **NEVER reuse** the archived Candidate 02 `8.672 s` human stop-check receipt (`14235cad1377d5fd5e83a1487312e57c0f15d9d0c19d7041db6574c903647f9d`); it is historical reference only.

---

## 6. Recursive Before-State Manifests & Transactional Profile Swap (N1, N2)

**[AUTHORIZED-ONLY]**
1. Create private-DACL transaction custody directory on the verified AppData parent volume (`C:`).
2. Compute recursive file-by-file SHA-256 `before.json` manifests (refusing reparse points, hard links, and non-`::$DATA` alternate streams) for both `Roaming\HandEyeTracker` and `Local\HandEyeTracker` (if present).
3. Copy original trees into `custody\backup-Roaming` / `custody\backup-Local` using durable `fsync` writes and verify exact manifest equality.
4. Create **empty-defaults** (`N1`) work trees (`work-<txid>`) for both channels.
5. Operator types exact literal `SWAP` after preflight passes -> no-replace `MoveFileExW` parks originals to `park-<txid>` and moves empty work trees to `live`.
6. Operator types exact literal `RECORD` after second preflight passes.

---

## 7. Direct Native Child Launch, Hashed Video & Affirmative Zero-Camera Proof (C1, R2, R3, R4)

**[AUTHORIZED-ONLY NATIVE INTEGRATION — NOT AUTHORIZED FOR EXECUTION]**
- **Direct Child Launch (C1):** Spawn the bound, SHA-256-verified `core_engine.exe` directly via `CreateProcess` / `subprocess.Popen(..., creationflags=CREATE_NEW_PROCESS_GROUP)` with NO shell wrapper (`cmd.exe` / `powershell.exe`). Record EXE path, SHA-256, PID, Win32 creation FILETIME, parent PID, process tree, and owned stdout/stderr pipe ownership. (Win32 Job Object recommended, not mandatory.)
- **Exclusive Witness Destination (R2):** `--timing-witness <attempt_dir>\timing_witness.json` MUST NOT pre-exist and MUST reside inside the exclusive attempt evidence directory.
- **Hashed File-Backed Video + Affirmative Zero-Camera Evidence (R3):**
  - Compute and verify `--video <abs_path>` SHA-256 against both R6 written authorizations immediately before launch.
  - Capture **affirmative zero-camera evidence**: OS/process audit proving zero camera-app handles opened, engine CLI omitting `--camera`, engine stdout reporting video-file source (`Source: ...` from file, zero camera backend opened), and `engine.json` confirming file-backed source. Absence of `--camera` alone or checking a camera LED is **NOT sufficient**.
- **Proposed Command Templates (Verified Against Rev 5 `main.cpp:950-1047` — NOT AUTHORIZED FOR EXECUTION):**

```text
# [NOT AUTHORIZED FOR EXECUTION] Policy 1: latest-only (default), file-backed, timing witness ON
"<BOUND_MERGED_CORE_ENGINE_EXE>" ^
  --video "<HASHED_VIDEO_PATH>" ^
  --seconds 55 ^
  --no-gaze ^
  --filter dsp ^
  --os log ^
  --hand-filter 1.2,4.0,1.0 ^
  --dsp-record-dir "<ATTEMPT_DIR>\trace" ^
  --timing-witness "<ATTEMPT_DIR>\timing_witness.json"

# [NOT AUTHORIZED FOR EXECUTION] Policy 2: process-all, file-backed, timing witness ON
"<BOUND_MERGED_CORE_ENGINE_EXE>" ^
  --video "<HASHED_VIDEO_PATH>" ^
  --seconds 55 ^
  --process-all ^
  --no-gaze ^
  --filter dsp ^
  --os log ^
  --hand-filter 1.2,4.0,1.0 ^
  --dsp-record-dir "<ATTEMPT_DIR>\trace" ^
  --timing-witness "<ATTEMPT_DIR>\timing_witness.json"
```

- **Safe Offline Preparation Commands (`[OFFLINE-SAFE PREPARATION]`):**
```powershell
# [OFFLINE-SAFE PREPARATION] Inspect unbound candidate status (native execution hard-disabled)
<BASE_PYTHON_311_EXE> -B evaluation/engineer4/offline_readiness/native_binding_unbound_candidate02/unbound_supervisor.py status

# [OFFLINE-SAFE PREPARATION] Run 22-case disposable safety regression suite
<BASE_PYTHON_311_EXE> -B evaluation/engineer4/offline_readiness/native_binding_unbound_candidate02/test_unbound_supervisor_02_integrated.py
```

---

## 8. Runtime Monitoring, PAUSED Banner, Tray Log & Stop Chronology (R4, R5, N3)

**[AUTHORIZED-ONLY]**
1. **PAUSED Startup Banner (R4):** Verify stdout contains exactly one line:
   `OS: OS integration (dry run, mouse untouched). Starts PAUSED (Ctrl+Alt+P or the tray menu to pause/resume).`
   and ZERO occurrences of `Starts ACTIVE` or `control enabled`.
2. **Tray-Log Verification (R4):** Poll `Local\HandEyeTracker\handeye_tray.log` (plain file, non-reparse) for readiness (`ready; waiting for frames from the core engine`, `first tracker frame received`), clean stop (`HandEye tray stopped`), and abort immediately on `control enabled`, `settings changed:`, `calibration started`, or `error`.
3. **Stop Chronology & Both Policies (R4/R5):** Record raw receiver QPC timestamps for every `[timing-anchor]` line and `--- summary ---`, correlate with `timing_witness.json` (and external chronology validator once adopted), and execute one attended native Ctrl+C / `CTRL_BREAK_EVENT` emergency-stop test.
4. **Provisional Native Phase Deadlines & Phase-Duration Measurement (N3):**
   > [!IMPORTANT]
   > **The 50 ms native dequeue timeout is an internal queue wait, NOT a hard total shutdown deadline.**
   > All phase budgets below are **PROVISIONAL** proposals until measured during an authorized native integration session:
   - Startup to ready: **45 s** (provisional)
   - Requested recording duration: **55 s**
   - Joins & recorder finalize: **20 s** (`latest-only`) / **45 s** (`process-all`) (provisional)
   - Tray teardown: **10 s** (provisional)
   - Child process exit: **5 s** (provisional)
   - Cancel-to-teardown start: **5 s** (provisional)
   Measure and log actual wall-clock and QPC durations for every phase to calibrate final deadlines.

---

## 9. Native Emergency-Stop, Abort Conditions & `RECOVERY_REQUIRED` (N3, B1, B2)

**[AUTHORIZED-ONLY]**
- **Trigger Conditions for Immediate Controlled Stop:** Operator presses `Ctrl+C`, external conflicting or unreadable writer detected, tray log emits forbidden state, stdout/stderr pipe failure, or provisional deadline expires.
- **Controlled Stop Procedure:** Verify child PID + creation FILETIME identity, deliver `CTRL_BREAK_EVENT` to child's dedicated process group (`CREATE_NEW_PROCESS_GROUP`), record `stop.json` QPC intent, and await graceful child teardown.
- **No Force-Kill Policy:** On grace/phase deadline expiry or live-child ambiguity, **NEVER force-kill** (`TerminateProcess` / `taskkill /F`) an unknown, unowned, or live profile-writing child, and **NEVER restore parked originals beneath a live writer**.
- **Recovery Procedure (`RECOVERY_REQUIRED`):**
  1. Log durable `RECOVERY_REQUIRED` event retaining parked originals (`park-<txid>`) and attempt evidence untouched.
  2. Operator verifies process quiescence independently via PID + creation FILETIME check and closes any remaining child cleanly.
  3. Run explicit attended `recover` workflow after verified quiescence to execute restoration and verification.

---

## 10. Restoration Verification, Permanent `D:` Archival & Final After-State Manifests (N2)

**[AUTHORIZED-ONLY]**
1. Verify preflight quiescence (`tray_mutex == "absent"`, `conflicts == []`).
2. Relocate generated work trees (`live -> archive-<txid>`) and restore parked originals (`park-<txid> -> live`) via no-replace `MoveFileExW`.
3. Run independent recursive file-by-file SHA-256 verification comparing post-restore `live` trees against `before.json`. Any mismatch raises `RESTORATION_MISMATCH` and preserves `backup-*`.
4. **Permanent Archival to `D:` (N2):** Copy the sealed attempt evidence and generated archives from `C:` custody to `D:` using durable byte-for-byte copies and independently re-hash every file (`copy_permanent_evidence_verified`). Any corruption or mismatch fails closed (`PERMANENT_ARCHIVE_CORRUPTED`).
5. Seal and write final after-state manifests (`final-slot-sha256.json` and `MANIFEST_SHA256.json`) retaining all failed, aborted, and completed attempts without omission.
