// HandEye.exe: double-click launcher for the packaged HandEye Tracker.
//
//   HandEye.exe              tracking with the real mouse. Starts PAUSED: Ctrl+Alt+P to begin.
//   HandEye.exe --practice   camera window, mouse never touched
//   HandEye.exe --check      diagnosis in a console window
//
// All three use the adaptive blink model (the engine itself falls back to the
// hybrid detector if that model cannot be loaded). Anything after those options is
// passed to core_engine.exe unchanged, and wins: "--blink-mode hybrid". The packaged
// engine looks for Python and the models relative to the working directory, so
// it must be started from the install folder; this program takes care of that.

#include "launcher_common.hpp"
#include "start_window.hpp"

#include "os_integration/settings.hpp"

#include <shellapi.h>
#include <shlobj.h>

namespace {

using namespace launcher;

constexpr wchar_t kTitle[] = L"HandEye Tracker";
constexpr DWORD kInterrupted = 130;
constexpr DWORD kPollMs = 100;
constexpr ULONGLONG kSlowStartMs = 20000;
constexpr ULONGLONG kControlsShownMs = 45000;

int fail(const std::wstring& message) {
    MessageBoxW(nullptr, message.c_str(), kTitle, MB_ICONERROR | MB_OK | MB_SETFOREGROUND);
    return 1;
}

std::wstring explain(DWORD exit_code) {
    switch (exit_code) {
    case 1: return L"HandEye could not start. Check that a camera is connected and that no other program is using it "
                   L"(the HandEye Tester counts).";
    case 2: return L"The hand and eye tracking could not start. Reinstalling HandEye usually fixes this.";
    case 3: return L"The camera stopped sending pictures. Reconnect it, then start HandEye again.";
    default: return L"HandEye stopped unexpectedly (code " + std::to_wstring(exit_code) + L").";
    }
}

// The engine prints one "cap ..." line per second, the first one second after tracking begins.
bool tracking_started(const fs::path& log) {
    std::ifstream in(log, std::ios::binary);
    for (std::string line; std::getline(in, line);) {
        if (line.rfind("cap ", 0) == 0) {
            return true;
        }
    }
    return false;
}

// What each movement does with the user's own settings (read only).
StartWindow::Rows controls() {
    osi::Settings settings;
    PWSTR roaming = nullptr;
    if (SUCCEEDED(SHGetKnownFolderPath(FOLDERID_RoamingAppData, 0, nullptr, &roaming))) {
        settings = osi::load_settings_file(fs::path(roaming) / L"HandEyeTracker" / L"os_integration.ini").settings;
    }
    CoTaskMemFree(roaming);

    StartWindow::Rows rows{{L"Ctrl + Alt + P", L"Start or pause mouse control"}};
    switch (settings.mapping.cursor_source) {
    case osi::CursorSourceMode::HandOnly: rows.emplace_back(L"Index finger", L"Moves the cursor"); break;
    case osi::CursorSourceMode::GazeOnly: rows.emplace_back(L"Where you look", L"Moves the cursor"); break;
    default: rows.emplace_back(L"Index finger", L"Moves the cursor (no hand: where you look)"); break;
    }
    rows.emplace_back(L"Pinch", L"Left click; hold it to drag");
    switch (settings.gestures.fist_action) {
    case osi::FistAction::RightClick: rows.emplace_back(L"Fist", L"Right click"); break;
    case osi::FistAction::MiddleClick: rows.emplace_back(L"Fist", L"Middle click"); break;
    case osi::FistAction::TogglePause: rows.emplace_back(L"Fist", L"Pauses control"); break;
    default: break;
    }
    rows.emplace_back(L"Wink", L"Left eye: left click.  Right eye: right click");
    if (settings.gestures.closure_toggles_pause) {
        rows.emplace_back(L"Both eyes closed", L"Pauses control");
    }
    if (settings.app.physical_mouse_yield_seconds > 0.0) {
        rows.emplace_back(L"Your real mouse", L"Takes over as soon as you move it");
    }
    rows.emplace_back(L"F9", L"Quits HandEye");
    return rows;
}

} // namespace

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE, PWSTR, int) {
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    const fs::path here = executable_dir();
    const fs::path engine = here / L"core_engine.exe";
    std::error_code ec;
    for (const fs::path& needed : {engine, here / L"runtime" / L"python" / L"Lib" / L"os.py",
                                   here / L"assets" / L"hand_landmarker.task",
                                   here / L"assets" / L"face_landmarker.task"}) {
        if (!fs::exists(needed, ec)) {
            return fail(L"A HandEye file is missing:\n" + needed.wstring() +
                        L"\n\nHandEye.exe must stay in its install folder. Reinstall HandEye to repair it.");
        }
    }
    if (!plain_path(here)) {
        return fail(L"HandEye cannot run from a folder with non-English letters in its path:\n" + here.wstring() +
                    L"\n\nInstall it in the default folder (Program Files) instead.");
    }

    bool check = false;
    bool practice = false;
    std::wstring arguments = L" --control";
    int argc = 0;
    if (LPWSTR* argv = CommandLineToArgvW(GetCommandLineW(), &argc)) {
        int next = 1;
        if (argc > 1 && std::wstring(argv[1]) == L"--practice") {
            arguments = L" --preview";
            practice = true;
            next = 2;
        } else if (argc > 1 && std::wstring(argv[1]) == L"--check") {
            arguments = L" --check";
            check = true;
            next = 2;
        }
        arguments += L" --blink-mode adaptive_ml";
        for (; next < argc; ++next) {
            arguments += L" " + quoted(argv[next]);
        }
        LocalFree(argv);
    }

    // Use only the bundled Python, and never write into the install folder.
    clean_python_environment();
    SetEnvironmentVariableW(L"PYTHONDONTWRITEBYTECODE", L"1");

    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION process{};

    if (check) {
        wchar_t system[MAX_PATH] = {};
        GetSystemDirectoryW(system, MAX_PATH);
        const fs::path shell = fs::path(system) / L"cmd.exe";
        // ".\": with NoDefaultCurrentDirectoryInExePath set, cmd.exe does not search its own folder.
        std::wstring command = L"cmd.exe /d /s /c \".\\core_engine.exe" + arguments + L" & echo. & pause\"";
        if (!CreateProcessW(shell.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_NEW_CONSOLE, nullptr,
                            here.c_str(), &startup, &process)) {
            return fail(L"The check could not be started.");
        }
        CloseHandle(process.hThread);
        CloseHandle(process.hProcess);
        return 0;
    }

    const HANDLE single = CreateMutexW(nullptr, TRUE, L"Local\\HandEyeLauncher");
    if (single != nullptr && GetLastError() == ERROR_ALREADY_EXISTS) {
        CloseHandle(single);
        MessageBoxW(nullptr,
                    L"HandEye is already running, or still loading.\n\n"
                    L"Look for its icon near the clock (click ^ if it is hidden). F9 quits it.",
                    kTitle, MB_ICONINFORMATION | MB_OK | MB_SETFOREGROUND);
        return 0;
    }

    const fs::path log = log_path(L"engine.log");
    fs::create_directories(log.parent_path(), ec);
    SECURITY_ATTRIBUTES inherit{sizeof(inherit), nullptr, TRUE};
    const HANDLE output = CreateFileW(log.c_str(), GENERIC_WRITE, FILE_SHARE_READ, &inherit, CREATE_ALWAYS,
                                      FILE_ATTRIBUTE_NORMAL, nullptr);
    const bool logging = output != INVALID_HANDLE_VALUE;
    if (logging) {
        startup.dwFlags = STARTF_USESTDHANDLES;
        startup.hStdOutput = output;
        startup.hStdError = output;
    }

    std::wstring command = quoted(engine.wstring()) + arguments;
    const BOOL started = CreateProcessW(engine.c_str(), command.data(), nullptr, nullptr, logging ? TRUE : FALSE,
                                        CREATE_NO_WINDOW, nullptr, here.c_str(), &startup, &process);
    if (logging) {
        CloseHandle(output);
    }
    if (!started) {
        return fail(L"The tracking engine could not be started:\n" + engine.wstring());
    }
    CloseHandle(process.hThread);

    StartWindow window;
    if (logging) { // without the log there is no way to tell when loading ends
        window.open(instance, kTitle, practice ? L"Starting practice mode…" : L"Starting HandEye…",
                    practice ? L"Your mouse will not be moved. Look at the screen with both eyes open. F9 quits."
                             : L"Loading the camera and the tracking. Look at the screen with both eyes open.");
    }

    // Stay until the engine ends, so a failure is explained instead of vanishing.
    const ULONGLONG began = GetTickCount64();
    ULONGLONG ready_at = 0;
    for (;;) {
        const DWORD wait = MsgWaitForMultipleObjects(1, &process.hProcess, FALSE, window.visible() ? kPollMs : INFINITE,
                                                     QS_ALLINPUT);
        if (wait == WAIT_OBJECT_0 || wait == WAIT_FAILED) {
            break;
        }
        for (MSG message; PeekMessageW(&message, nullptr, 0, 0, PM_REMOVE);) {
            TranslateMessage(&message);
            DispatchMessageW(&message);
        }
        if (!window.visible()) {
            continue;
        }
        const ULONGLONG now = GetTickCount64();
        if (ready_at == 0) {
            if (tracking_started(log)) {
                ready_at = now;
                if (practice) {
                    window.close(); // the camera window is there now
                } else {
                    window.show_controls(L"HandEye is ready", L"Mouse control is paused. Press Ctrl + Alt + P to start. "
                                                             L"Settings and calibration: the icon near the clock.",
                                         controls());
                }
            } else if (now - began > kSlowStartMs) {
                window.set_detail(L"Still loading. The first start after installing can take a minute.");
            }
        } else {
            const auto down = [](int key) { return (GetAsyncKeyState(key) & 0x8000) != 0; };
            const bool toggled = down(VK_CONTROL) && down(VK_MENU) && (GetAsyncKeyState('P') & 0x8001) != 0;
            if (toggled || now - ready_at > kControlsShownMs) {
                window.close();
            }
        }
    }
    window.close();

    DWORD exit_code = 0;
    WaitForSingleObject(process.hProcess, INFINITE);
    GetExitCodeProcess(process.hProcess, &exit_code);
    CloseHandle(process.hProcess);
    if (exit_code != 0 && exit_code != kInterrupted) {
        return fail(explain(exit_code) + L"\n\n" + last_log_lines(log, 8) + L"\nFull log: " + log.wstring());
    }
    return 0;
}
