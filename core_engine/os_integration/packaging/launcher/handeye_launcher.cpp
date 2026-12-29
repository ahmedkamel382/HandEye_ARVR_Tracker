// HandEye.exe: double-click launcher for the packaged HandEye Tracker.
//
//   HandEye.exe              tracking with the real mouse. Starts PAUSED: Ctrl+Alt+P to begin.
//   HandEye.exe --practice   camera window, mouse never touched
//   HandEye.exe --check      diagnosis in a console window
//
// All three use the 7-gesture hand model, after checking that the file is the released one, and the adaptive
// blink model (the engine itself falls back to the hybrid detector if that one cannot be loaded).
// "--legacy-hand" goes back to the older pinch and fist model. Anything else after those options is
// passed to core_engine.exe unchanged, and wins: "--blink-mode hybrid". The packaged
// engine looks for Python and the models relative to the working directory, so
// it must be started from the install folder; this program takes care of that.

#include "file_hash.hpp"
#include "launcher_common.hpp"
#include "start_window.hpp"

#include <shellapi.h>

namespace {

using namespace launcher;

constexpr wchar_t kTitle[] = L"HandEye Tracker";
constexpr DWORD kInterrupted = 130;
constexpr DWORD kPollMs = 100;
constexpr ULONGLONG kSlowStartMs = 20000;

// The 7-gesture hand model (C10). build_package.ps1 checks that this is the digest of the file it packs.
constexpr wchar_t kHandModel[] = L"assets/hand7/hand_gesture_7class_c10.dll";
constexpr char kHandModelSha256[] = "155fd14d81ab2d539f08e021b0f0744228350acd4f24ec3e6bf08d9bf9c833d9";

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

// Then this start only brings the window of the running one to the front.
bool already_running() {
    const HANDLE other = OpenMutexW(SYNCHRONIZE, FALSE, L"Local\\HandEyeLauncher");
    if (other != nullptr) {
        CloseHandle(other);
    }
    return other != nullptr;
}

// Asks the running engine for its main window (app/tray_app.hpp has both names). False: it has none yet.
bool show_main_window() {
    const HWND tray = FindWindowW(L"HandEyeTrayWindow", nullptr);
    if (tray == nullptr) {
        return false;
    }
    DWORD process = 0;
    GetWindowThreadProcessId(tray, &process);
    AllowSetForegroundWindow(process);
    return PostMessageW(tray, RegisterWindowMessageW(L"HandEyeShowWindow"), 0, 0) != FALSE;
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
    bool legacy_hand = false;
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
        std::wstring extra;
        for (; next < argc; ++next) {
            if (std::wstring(argv[next]) == L"--legacy-hand") {
                legacy_hand = true;
            } else {
                extra += L" " + quoted(argv[next]);
            }
        }
        LocalFree(argv);
        arguments += L" --blink-mode adaptive_ml";
        if (!legacy_hand) {
            // Never load a DLL that is not the one we released. Without it the engine still runs: it is given a name
            // that does not exist, so there are no hand gestures instead of gestures that do something else.
            const bool good = sha256_of(here / kHandModel) == kHandModelSha256;
            if (!good && !already_running()) {
                MessageBoxW(nullptr,
                            L"The file for the hand gestures is missing or damaged, so hand gestures are switched off.\n\n"
                            L"Pointing with your finger and the eye controls still work. Reinstall HandEye to repair it.",
                            kTitle, MB_ICONWARNING | MB_OK | MB_SETFOREGROUND);
            }
            arguments += L" --hand7-dll " + quoted(good ? kHandModel : L"assets/hand7/unavailable");
        }
        arguments += extra;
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
        if (!show_main_window()) {
            MessageBoxW(nullptr, L"HandEye is still loading. Its window opens in a moment.", kTitle,
                        MB_ICONINFORMATION | MB_OK | MB_SETFOREGROUND);
        }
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
    bool loading = logging;
    for (;;) {
        const DWORD wait = MsgWaitForMultipleObjects(1, &process.hProcess, FALSE, loading ? kPollMs : INFINITE,
                                                     QS_ALLINPUT);
        if (wait == WAIT_OBJECT_0 || wait == WAIT_FAILED) {
            break;
        }
        for (MSG message; PeekMessageW(&message, nullptr, 0, 0, PM_REMOVE);) {
            TranslateMessage(&message);
            DispatchMessageW(&message);
        }
        if (!loading) {
            continue;
        }
        if (tracking_started(log)) {
            loading = false;
            if (!practice) { // there, the camera window is what the user looks at
                show_main_window();
            }
            window.close();
        } else if (GetTickCount64() - began > kSlowStartMs) {
            window.set_detail(L"Still loading. The first start after installing can take a minute.");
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
