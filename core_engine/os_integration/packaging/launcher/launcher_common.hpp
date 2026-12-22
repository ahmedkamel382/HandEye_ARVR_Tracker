// Shared by HandEye.exe and HandEyeTester.exe.
#pragma once

#include <windows.h>

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

// Themed buttons in the message boxes.
#pragma comment(linker, "\"/manifestdependency:type='win32' name='Microsoft.Windows.Common-Controls' version='6.0.0.0' processorArchitecture='*' publicKeyToken='6595b64144ccf1df' language='*'\"")

namespace launcher {

namespace fs = std::filesystem;

inline fs::path executable_dir() {
    std::wstring buffer(MAX_PATH, L'\0');
    for (;;) {
        const DWORD length = GetModuleFileNameW(nullptr, buffer.data(), static_cast<DWORD>(buffer.size()));
        if (length < buffer.size()) {
            buffer.resize(length);
            return fs::path(buffer).parent_path();
        }
        buffer.resize(buffer.size() * 2);
    }
}

// %LOCALAPPDATA%\HandEyeTracker\<name>
inline fs::path log_path(const wchar_t* name) {
    std::wstring buffer(32768, L'\0');
    const DWORD length = GetEnvironmentVariableW(L"LOCALAPPDATA", buffer.data(), static_cast<DWORD>(buffer.size()));
    buffer.resize(length < buffer.size() ? length : 0);
    std::error_code ec;
    const fs::path base = buffer.empty() ? fs::temp_directory_path(ec) : fs::path(buffer);
    return base / L"HandEyeTracker" / name;
}

inline std::wstring from_utf8(const std::string& text) {
    const int size = MultiByteToWideChar(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), nullptr, 0);
    std::wstring wide(static_cast<std::size_t>(size), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), wide.data(), size);
    return wide;
}

// The last non-empty lines of a log, each cut to a length a message box can show.
inline std::wstring last_log_lines(const fs::path& path, std::size_t count) {
    std::ifstream in(path, std::ios::binary);
    std::vector<std::string> lines;
    for (std::string line; std::getline(in, line);) {
        if (!line.empty() && line.back() == '\r') {
            line.pop_back();
        }
        if (!line.empty()) {
            lines.push_back(line);
        }
    }
    std::wstring text;
    for (std::size_t i = lines.size() > count ? lines.size() - count : 0; i < lines.size(); ++i) {
        const std::wstring line = from_utf8(lines[i]);
        text += line.substr(0, 220) + (line.size() > 220 ? L"…\n" : L"\n");
    }
    return text;
}

// Quotes one argument the way CommandLineToArgvW and the C runtime read it back.
inline std::wstring quoted(const std::wstring& argument) {
    std::wstring out = L"\"";
    std::size_t backslashes = 0;
    for (const wchar_t c : argument) {
        if (c == L'\\') {
            ++backslashes;
            continue;
        }
        out.append(c == L'"' ? backslashes * 2 + 1 : backslashes, L'\\');
        backslashes = 0;
        out += c;
    }
    out.append(backslashes * 2, L'\\');
    return out + L"\"";
}

// MediaPipe crashes when its files are under a path with non-English letters.
inline bool plain_path(const fs::path& path) {
    const std::wstring text = path.wstring();
    return std::none_of(text.begin(), text.end(), [](wchar_t c) { return c > 127; });
}

// Another Python installation's settings must not reach the Python we start.
inline void clean_python_environment() {
    for (const wchar_t* name : {L"PYTHONHOME", L"PYTHONPATH", L"PYTHONSTARTUP", L"PYTHONSAFEPATH", L"AI_PIPELINE_ROOT"}) {
        SetEnvironmentVariableW(name, nullptr);
    }
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");
    SetEnvironmentVariableW(L"PYTHONUTF8", L"1");
}

} // namespace launcher
