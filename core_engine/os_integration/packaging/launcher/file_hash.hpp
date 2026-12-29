// SHA-256 of a file, as lower-case hex; empty if it cannot be read.
#pragma once

#include <windows.h>
#include <bcrypt.h>

#include <array>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

#pragma comment(lib, "bcrypt")

namespace launcher {

inline std::string sha256_of(const std::filesystem::path& path) {
    std::ifstream in(path, std::ios::binary);
    BCRYPT_HASH_HANDLE hash = nullptr;
    if (!in || BCryptCreateHash(BCRYPT_SHA256_ALG_HANDLE, &hash, nullptr, 0, nullptr, 0, 0) < 0) {
        return {};
    }
    std::vector<char> block(1 << 20);
    bool good = true;
    while (good && in) {
        in.read(block.data(), static_cast<std::streamsize>(block.size()));
        good = BCryptHashData(hash, reinterpret_cast<PUCHAR>(block.data()), static_cast<ULONG>(in.gcount()), 0) >= 0;
    }
    std::array<UCHAR, 32> digest{};
    good = good && !in.bad() && BCryptFinishHash(hash, digest.data(), static_cast<ULONG>(digest.size()), 0) >= 0;
    BCryptDestroyHash(hash);
    std::string text;
    for (const UCHAR byte : digest) {
        text += "0123456789abcdef"[byte >> 4];
        text += "0123456789abcdef"[byte & 15];
    }
    return good ? text : std::string{};
}

} // namespace launcher
