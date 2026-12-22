// HandEyeTester.exe: double-click launcher for the HandEye tester.
//
// Works in two places:
//   * the project: started from out\build\... or out\pkg\..., it walks up to the repository and uses .venv
//     (created by setup.bat);
//   * the installed package: it uses the Python that came with it (runtime\python).
//
// It starts the tester without a console window and shows a card while it loads. If something is missing or the
// tester fails to start, it says what to do in plain words. A second start brings the open tester to the front.

#include "../../packaging/launcher/launcher_common.hpp"
#include "../../packaging/launcher/start_window.hpp"

namespace {

using namespace launcher;

constexpr wchar_t kTitle[] = L"HandEye Tester";
constexpr ULONGLONG kLongestStartMs = 120000;
constexpr DWORD kReasonShown = 10; // handeye_tester.py has already told the user why it cannot start
const fs::path kScript = fs::path(L"core_engine") / L"os_integration" / L"tester" / L"handeye_tester.py";

int fail(const std::wstring& message) {
    MessageBoxW(nullptr, message.c_str(), kTitle, MB_ICONERROR | MB_OK | MB_SETFOREGROUND);
    return 1;
}

// The project or install folder: the first ancestor that contains the tester script.
fs::path find_root(const fs::path& start) {
    std::error_code ec;
    for (fs::path dir = start; !dir.empty(); dir = dir.parent_path()) {
        if (fs::exists(dir / kScript, ec)) {
            return dir;
        }
        if (dir == dir.root_path()) {
            break;
        }
    }
    return {};
}

HWND tester_window() {
    const HWND window = FindWindowW(L"TkTopLevel", kTitle);
    return window != nullptr && IsWindowVisible(window) ? window : nullptr;
}

void bring_to_front(HWND window) {
    if (IsIconic(window)) {
        ShowWindow(window, SW_RESTORE);
    }
    SetForegroundWindow(window);
}

} // namespace

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE, PWSTR, int) {
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    const fs::path here = executable_dir();
    const fs::path root = find_root(here);
    if (root.empty()) {
        return fail(L"The HandEye files were not found around this program:\n" + here.wstring() +
                    L"\n\nHandEyeTester.exe must stay in the HandEye install folder or inside the project folder.");
    }
    if (!plain_path(root)) {
        return fail(L"HandEye cannot run from a folder with non-English letters in its path:\n" + root.wstring() +
                    L"\n\nMove or install it to a folder with an English path.");
    }

    std::error_code ec;
    const bool installed = fs::is_directory(root / L"runtime" / L"python", ec);
    const fs::path python = installed ? root / L"runtime" / L"python" / L"pythonw.exe"
                                      : root / L".venv" / L"Scripts" / L"pythonw.exe";
    const std::wstring remedy = installed ? L"Reinstall HandEye to repair it."
                                          : L"Run setup.bat in the project folder once, then start the tester again.";
    if (!fs::exists(python, ec)) {
        return fail(L"The tester's Python was not found:\n" + python.wstring() + L"\n\n" + remedy);
    }

    if (const HWND open = tester_window()) {
        bring_to_front(open);
        return 0;
    }
    // Held only while the tester loads; after that its window is found above.
    const HANDLE loading = CreateMutexW(nullptr, TRUE, L"Local\\HandEyeTesterLauncher");
    if (loading != nullptr && GetLastError() == ERROR_ALREADY_EXISTS) {
        CloseHandle(loading);
        return 0;
    }

    clean_python_environment();
    if (installed) {
        SetEnvironmentVariableW(L"PYTHONDONTWRITEBYTECODE", L"1"); // the install folder is read-only
    }
    // Tell the tester where things are; it also works without these.
    SetEnvironmentVariableW(L"AI_PIPELINE_ROOT", (root / L"ai_pipeline").c_str());
    const fs::path dll = here / L"os_integration_capi.dll";
    SetEnvironmentVariableW(L"OSI_CAPI_DLL", fs::exists(dll, ec) ? dll.c_str() : nullptr);

    const fs::path log = log_path(L"tester.log");
    const auto log_before = fs::last_write_time(log, ec); // an error gives the same value both times
    std::wstring command = quoted(python.wstring()) + L" " + quoted((root / kScript).wstring());
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION process{};
    if (!CreateProcessW(python.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr,
                        root.c_str(), &startup, &process)) {
        return fail(L"Python could not be started:\n" + python.wstring() + L"\n\n" + remedy);
    }
    CloseHandle(process.hThread);
    AllowSetForegroundWindow(process.dwProcessId);

    // Wait for the tester's window, or for the reason why there is none.
    StartWindow card;
    card.open(instance, kTitle, L"Starting HandEye Tester…", L"The test bench opens in a moment.");
    const ULONGLONG began = GetTickCount64();
    bool ended = false;
    HWND window = nullptr;
    while (!ended && window == nullptr && GetTickCount64() - began < kLongestStartMs) {
        ended = MsgWaitForMultipleObjects(1, &process.hProcess, FALSE, 100, QS_ALLINPUT) == WAIT_OBJECT_0;
        for (MSG message; PeekMessageW(&message, nullptr, 0, 0, PM_REMOVE);) {
            TranslateMessage(&message);
            DispatchMessageW(&message);
        }
        window = tester_window();
    }
    if (window != nullptr) {
        bring_to_front(window); // while the card still has the focus to hand over
    }
    card.close();

    DWORD exit_code = 0;
    if (ended) {
        GetExitCodeProcess(process.hProcess, &exit_code);
    }
    CloseHandle(process.hProcess);
    if (exit_code == 0 || exit_code == kReasonShown) {
        return static_cast<int>(exit_code);
    }
    const bool logged = fs::last_write_time(log, ec) != log_before; // otherwise its last lines are an older run's
    return fail(L"The tester stopped while starting (code " + std::to_wstring(exit_code) + L").\n\n" +
                (logged ? last_log_lines(log, 10) + L"\nFull log: " + log.wstring() + L"\n\n" : L"") + remedy);
}
