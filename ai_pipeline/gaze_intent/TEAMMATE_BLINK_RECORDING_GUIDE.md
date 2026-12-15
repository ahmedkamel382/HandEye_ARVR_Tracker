# Teammate Blink & Wink Recording Guide (`blink_collector_v2`)

This guide walks each team member (**Ahmed, Karim, Omar (`@AmoryCR`), Bassel, Haitham**) through recording two calm **~6 minute** voice-guided blink/wink sessions so we can benchmark and improve blink/wink click accuracy across real people, glasses, and lighting using strict **Leave-One-Subject-Out (LOSO)** validation.

> **Safety & Isolation:** This script is a standalone offline Python recorder. It does **not** run `core_engine.exe`, does **not** touch OS mouse control, does **not** modify `%APPDATA%\HandEyeTracker\`, and saves a fresh per-session CSV + `*_meta.json` under `ai_pipeline/gaze_intent/datasets/`.
>
> **One-Time Recording Only (NOT daily):** You only need **2 sessions total** (~6 minutes each, ~12 minutes total), which can be recorded back-to-back today or split across two days whenever convenient.
> **Conditions Summary:** Session 1 = normal desk lighting + your usual eyewear (`clear` for Karim & Bassel; `none` for Ahmed, Omar & Haitham). Session 2 = one realistic variation (`dim` lighting, or for glasses wearers either `dim` with glasses or `none` without glasses if comfortable).

---

## 1. Quick Setup Check

1. Open a terminal at the repository root (`HandEye_ARVR_Tracker`) on branch `feat/e3-blink-v2-collector-and-loso` with the project `.venv` activated (or call `.venv\Scripts\python.exe` directly).
2. Turn your speakers or headphones on — **Windows Text-to-Speech (TTS)** announces every cue in advance so you can keep your eyes relaxed on the **center dot** without reading corner text.
3. Sit at your normal laptop/monitor distance (`~50–70 cm`) with your face centered and well-lit (avoid strong window glare behind you).
4. Close any other app using your webcam (Zoom/Discord/OBS/Camera).

---

## 2. Copy-Paste Command Per Teammate

Change `--glasses` (`none`, `clear`, `thick`; aliases `off`→`none`, `on`→`clear`) or `--lighting` (`bright`, `normal`, `dim`, `backlit`) if your actual setup differs.

### Session 1 (Normal Desk Lighting — Required)

- **Ahmed (`@ahmedkamel382`):**
  ```powershell
  .\.venv\Scripts\python.exe ai_pipeline\gaze_intent\wink_data_collector.py --guided --subject-id ahmed --session-tag s1_normal --glasses none --lighting normal
  ```
- **Karim (`@Karim-killer14` — glasses):**
  ```powershell
  .\.venv\Scripts\python.exe ai_pipeline\gaze_intent\wink_data_collector.py --guided --subject-id karim --session-tag s1_normal --glasses clear --lighting normal
  ```
- **Omar (`@AmoryCR`):**
  ```powershell
  .\.venv\Scripts\python.exe ai_pipeline\gaze_intent\wink_data_collector.py --guided --subject-id omar --session-tag s1_normal --glasses none --lighting normal
  ```
- **Bassel (`@Basselad` — glasses):**
  ```powershell
  .\.venv\Scripts\python.exe ai_pipeline\gaze_intent\wink_data_collector.py --guided --subject-id bassel --session-tag s1_normal --glasses clear --lighting normal
  ```
- **Haitham (`@Heithamreal`):**
  ```powershell
  .\.venv\Scripts\python.exe ai_pipeline\gaze_intent\wink_data_collector.py --guided --subject-id haitham --session-tag s1_normal --glasses none --lighting normal
  ```

### Session 2 (Variation — Recommended)

Record a second ~6 minute session with a realistic condition change using `--seed 99` for a different mini-block order:

- **Karim & Bassel (glasses):** e.g., dimmer lighting (`--glasses clear --lighting dim --session-tag s2_dim --seed 99`) or without glasses if comfortable (`--glasses none --lighting normal --session-tag s2_no_glasses --seed 99`):
  ```powershell
  .\.venv\Scripts\python.exe ai_pipeline\gaze_intent\wink_data_collector.py --guided --subject-id <karim_or_bassel> --session-tag s2_dim --glasses clear --lighting dim --seed 99
  ```
- **Ahmed, Omar, Haitham:** e.g., dimmer lighting (`--glasses none --lighting dim --session-tag s2_dim --seed 99`):
  ```powershell
  .\.venv\Scripts\python.exe ai_pipeline\gaze_intent\wink_data_collector.py --guided --subject-id <your_name> --session-tag s2_dim --glasses none --lighting dim --seed 99
  ```

### Helpful Optional Flags

- **`--self-paced`** — After the voice announces each cue, the recorder waits calmly in neutral until you press **`Space`** (or **`Enter`**) to trigger `"Hold now"`. Great if you want zero time pressure!
- **`--no-voice`** — Disables spoken Windows TTS prompts (keeps visual HUD and soft chimes).
- **`--no-beep`** — Disables soft background chimes (keeps spoken TTS and visual HUD).
- **`--no-audio`** — Silent visual-only mode (disables both TTS and chimes).
- **`--camera 1`** — Selects webcam index `1` if your webcam is not index `0`.

---

## 3. How the Voice-Guided Session Works (~6 Minutes, 56 Cues in Mini-Blocks of 3)

Keep your eyes comfortably focused on the **white center dot** inside the status ring — you do not need to scan text at the top of the screen:

1. **Startup Calibration (~1 second / 30 frames, Orange Ring):**
   Voice says *"Look at the center dot with eyes open to calibrate."* Look straight at the center dot until calibration finishes. Press **`R`** at any time if you blinked or shifted your seat (it rewinds any interrupted cue cleanly).
2. **Relaxed Neutral Warmup (15 seconds, Gray Ring):**
   Keep looking calmly at the center dot and blink naturally.
3. **Voice-Guided Mini-Blocks (`56` cues total in `21` shuffled mini-blocks of up to `3` identical cues):**
   - **Heads-Up (`3.0 s` before a new block, `1.5 s` before a repeat — Gray Ring):** The voice tells you what is coming next (*"Next: 3 left winks. Hold each wink briefly until I say relax."* or *"Left wink again"*). Stay relaxed on the center dot.
   - **Get Ready (`1.0 s` — Yellow Ring):** Voice says *"Hold now"* (or *"Blink now"* / *"Look down now"* / *"Squint now"* / *"Tilt now"*). Begin the action smoothly.
   - **Active Hold (Bright Green Shrinking Ring):** Hold the action cleanly while the green ring shrinks around the center dot.
   - **Relax (`1.8 s` guard, `1.2 s` for natural blink — Soft Blue Ring):** Voice immediately says *"Relax"* — return your eyes/head comfortably to the center dot while the generous release buffer absorbs normal human reaction time.

> **Wink vs. Natural Blink Tip:** **Hold each deliberate left/right wink comfortably for ~1 second until you hear "Relax"; for Natural Fast Blink, do 1–2 quick normal blinks without holding shut.**

| Cue | Reps | Hold Window | How to Perform It Naturally |
|---|---:|---:|---|
| **LEFT WINK** | 10 | ~1.0 s | Deliberately close **only your physical left eye** (left side of the mirrored preview) on *"Hold now"* and hold until *"Relax"*. |
| **RIGHT WINK** | 10 | ~1.0 s | Deliberately close **only your physical right eye** (right side of the mirrored preview) on *"Hold now"* and hold until *"Relax"*. |
| **CLOSE BOTH EYES** | 8 | ~1.6 s | Close **both eyes firmly** on *"Hold now"* and keep closed until *"Relax"*. |
| **NATURAL FAST BLINK** *(hard negative)* | 10 | ~1.5 s | On *"Blink now"*, do 1–2 quick, completely normal everyday blinks (do NOT hold shut). |
| **LOOK DOWN AT KEYBOARD** *(hard negative)* | 6 | ~1.8 s | On *"Look down now"*, look down toward the taskbar/keyboard with both eyes open until *"Relax"*. |
| **SQUINT / SMILE** *(hard negative)* | 6 | ~1.8 s | On *"Squint now"*, smile broadly or squint slightly at the screen with eyes open until *"Relax"*. |
| **TILT / TURN HEAD ±20°** *(hard negative)* | 6 | ~1.8 s | On *"Tilt now"*, pitch/turn your head gently down, up, left, or right with eyes open until *"Relax"*. |

4. **Finish:** Voice says *"Session complete. Press Q to save and exit."* Press **`Q`**.

### Useful Hotkeys

- **`P`** — Pause / resume the guided schedule (rewinds any in-flight rep cleanly)
- **`R`** — Recalibrate open-eye baseline (rewinds any in-flight rep cleanly)
- **`Space`** (or **`Enter`**) — Start the next cue in `--self-paced` mode (or abort/rewind an in-flight cue in auto-timed mode)
- **`D`** — Toggle optional `nEAR` / `Score` / landmark debug overlay (OFF by default in guided mode)
- **`Q`** — Save CSV + `*_meta.json` and quit cleanly

---

## 4. Mandatory 5-Second QA Check (Run Immediately After Recording)

Run the QA validator on the CSV printed at the end of your session:

```powershell
.\.venv\Scripts\python.exe ai_pipeline\gaze_intent\validate_blink_dataset.py ai_pipeline\gaze_intent\datasets\blink_v2_<your_name>_*.csv
```

- **Look for:** **`Overall QA Result: PASS`**!
- It automatically verifies all 29 columns, your `subject_id`, zero `NaN`/out-of-range values, monotonic timestamps, effective FPS `>= 15 Hz`, physiological baseline EAR, cue counts (`>= 150` active frames per class), and **Left/Right eye wink polarity** (catching mirrored/swapped eyes immediately).
- If it prints `FAIL`, follow the `[HINT]` printed under the error (e.g., better lighting or re-recording if FPS dropped or eyes were swapped).

---

## 5. What to Send Back to Ahmed

Send BOTH files for each `PASS` session (do **not** commit CSVs to Git):
1. `ai_pipeline/gaze_intent/datasets/blink_v2_<your_name>_<tag>_<timestamp>.csv`
2. `ai_pipeline/gaze_intent/datasets/blink_v2_<your_name>_<tag>_<timestamp>_meta.json`
