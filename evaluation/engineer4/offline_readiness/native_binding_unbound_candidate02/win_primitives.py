"""Windows filesystem, clock, mutex, and volume-identity primitives for E4_NATIVE_BINDING_CANDIDATE02_UNBOUND.

Preserves Candidate 02 fail-closed NTFS protections (no-replace MoveFileExW, reparse-point refusal,
alternate data stream checks, private DACL directories, QPC clock, ProcessTimes FILETIME) and adds
same-volume custody verification (N2). Does NOT probe or touch genuine user AppData directories.
"""
from __future__ import annotations

import contextlib
import csv
import ctypes as C
from ctypes import wintypes as W
import functools
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import uuid

NATIVE_EXECUTION_ENABLED = False
UNBOUND_CANDIDATE_ID = "E4_NATIVE_BINDING_CANDIDATE02_UNBOUND"
TRAY_MUTEX_NAME = r"Local\HandEyeTrackerTray"
SUPERVISOR_LOCK_NAME = r"Local\HandEye_E4_Unbound_Candidate01_Lock"

K = C.WinDLL("kernel32", use_last_error=True)


def api(name: str, result, args):
    fn = getattr(K, name)
    fn.restype = result
    fn.argtypes = args
    return fn


move_file_ex = api("MoveFileExW", W.BOOL, [W.LPCWSTR, W.LPCWSTR, W.DWORD])
create_file = api(
    "CreateFileW",
    W.HANDLE,
    [W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID, W.DWORD, W.DWORD, W.HANDLE],
)
close_handle = api("CloseHandle", W.BOOL, [W.HANDLE])
create_mutex = api("CreateMutexW", W.HANDLE, [W.LPVOID, W.BOOL, W.LPCWSTR])
open_mutex = api("OpenMutexW", W.HANDLE, [W.DWORD, W.BOOL, W.LPCWSTR])
release_mutex = api("ReleaseMutex", W.BOOL, [W.HANDLE])
local_free = api("LocalFree", W.HANDLE, [W.HANDLE])
create_directory = api("CreateDirectoryW", W.BOOL, [W.LPCWSTR, W.LPVOID])
open_process = api("OpenProcess", W.HANDLE, [W.DWORD, W.BOOL, W.DWORD])
get_process_times = api(
    "GetProcessTimes", W.BOOL, [W.HANDLE, C.POINTER(W.FILETIME), C.POINTER(W.FILETIME), C.POINTER(W.FILETIME), C.POINTER(W.FILETIME)]
)
wait_single_object = api("WaitForSingleObject", W.DWORD, [W.HANDLE, W.DWORD])
set_console_ctrl_handler = api("SetConsoleCtrlHandler", W.BOOL, [W.LPVOID, W.BOOL])
get_volume_path_name = api("GetVolumePathNameW", W.BOOL, [W.LPCWSTR, W.LPWSTR, W.DWORD])
get_volume_info = api(
    "GetVolumeInformationW",
    W.BOOL,
    [W.LPCWSTR, W.LPWSTR, W.DWORD, C.POINTER(W.DWORD), C.POINTER(W.DWORD), C.POINTER(W.DWORD), W.LPWSTR, W.DWORD],
)


class _StreamData(C.Structure):
    _fields_ = [("size", C.c_longlong), ("name", W.WCHAR * 296)]


first_stream = api("FindFirstStreamW", W.HANDLE, [W.LPCWSTR, C.c_int, C.POINTER(_StreamData), W.DWORD])
next_stream = api("FindNextStreamW", W.BOOL, [W.HANDLE, C.POINTER(_StreamData)])
find_close = api("FindClose", W.BOOL, [W.HANDLE])
INVALID_HANDLE = C.c_void_p(-1).value


class _SecurityAttributes(C.Structure):
    _fields_ = [("length", W.DWORD), ("descriptor", W.LPVOID), ("inherit", W.BOOL)]


_convert_sd = C.WinDLL("advapi32", use_last_error=True).ConvertStringSecurityDescriptorToSecurityDescriptorW
_convert_sd.argtypes = [W.LPCWSTR, W.DWORD, C.POINTER(W.LPVOID), W.LPVOID]
_convert_sd.restype = W.BOOL


class GateFailure(RuntimeError):
    """Fail-closed safety or governance violation."""

    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.detail_message = message
        self.details = details or {}


def require(condition: bool, message: str, code: str = "REQUIRE_FAILED", details: dict | None = None) -> None:
    if not condition:
        raise GateFailure(code, message, details)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def exists(path: Path) -> bool:
    try:
        Path(path).lstat()
        return True
    except FileNotFoundError:
        return False


def plain_path(path: Path) -> None:
    p = Path(path)
    for anc in [*reversed(p.parents), p]:
        if exists(anc):
            st = anc.lstat()
            require(
                not (st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT),
                f"Reparse point refused: {anc}",
                code="REPARSE_POINT_REFUSED",
            )
    require(p.is_absolute() and p.resolve() == p, f"Path redirection or non-canonical path refused: {p}", code="PATH_REDIRECTION")


def ordinary_streams(path: Path) -> None:
    st = _StreamData()
    h = first_stream(str(path), 0, C.byref(st), 0)
    if h == INVALID_HANDLE:
        if C.get_last_error() == 38:
            return
        raise C.WinError(C.get_last_error())
    try:
        while True:
            require(st.name == "::$DATA", f"Unexpected alternate data stream: {path}{st.name}", code="ADS_REFUSED")
            if not next_stream(h, C.byref(st)):
                if C.get_last_error() == 38:
                    return
                raise C.WinError(C.get_last_error())
    finally:
        find_close(h)


def write_new_bytes(path: Path, data: bytes) -> None:
    with Path(path).open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def durable_json(path: Path, obj: object) -> None:
    p = Path(path)
    plain_path(p)
    tmp = p.with_name(f"{p.name}.{uuid.uuid4().hex}.pending")
    write_new_bytes(tmp, (json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
    if not move_file_ex(str(tmp), str(p), 8):  # MOVEFILE_WRITE_THROUGH, no replace
        raise C.WinError(C.get_last_error())


def read_json(path: Path):
    p = Path(path)
    plain_path(p)
    return json.loads(p.read_bytes().decode("utf-8"))


def durable_copy(src: Path, dst: Path) -> str:
    src_p, dst_p = Path(src), Path(dst)
    with src_p.open("rb") as a, dst_p.open("xb") as b:
        shutil.copyfileobj(a, b)
        b.flush()
        os.fsync(b.fileno())
    return str(dst_p)


def inventory(root: Path) -> dict:
    root_p = Path(root)
    plain_path(root_p)
    require(root_p.is_dir(), f"Missing directory: {root_p}", code="MISSING_DIR")
    result: dict = {}

    def visit(p: Path) -> None:
        st = p.lstat()
        require(not (st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT), f"Reparse point: {p}", code="REPARSE_POINT_REFUSED")
        ordinary_streams(p)
        rel = p.relative_to(root_p).as_posix()
        if stat.S_ISDIR(st.st_mode):
            result[rel] = {"type": "dir"}
            for child in sorted(p.iterdir(), key=lambda x: x.name):
                visit(child)
        else:
            require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, f"Special or hard-linked file refused: {p}", code="SPECIAL_FILE_REFUSED")
            result[rel] = {"type": "file", "size": st.st_size, "sha256": sha256_file(p)}

    visit(root_p)
    return result


def dir_identity(path: Path) -> list[int]:
    p = Path(path)
    plain_path(p)
    st = p.stat()
    require(p.is_dir() and st.st_ino > 0, f"Unavailable directory identity: {p}", code="INVALID_DIR_ID")
    return [int(st.st_dev), int(st.st_ino)]


def volume_identity(path: Path) -> dict:
    """Resolve canonical volume mount root, serial number, and filesystem name for N2 custody checks."""
    p = Path(path)
    probe = p
    while not exists(probe):
        parent = probe.parent
        require(parent != probe, f"Cannot resolve existing ancestor for volume check: {p}", code="VOLUME_UNRESOLVED")
        probe = parent
    plain_path(probe)
    mount_buf = C.create_unicode_buffer(260)
    if not get_volume_path_name(str(probe), mount_buf, len(mount_buf)):
        raise C.WinError(C.get_last_error())
    mount_root = mount_buf.value
    vol_name = C.create_unicode_buffer(260)
    fs_name = C.create_unicode_buffer(260)
    serial = W.DWORD(0)
    max_comp = W.DWORD(0)
    flags = W.DWORD(0)
    if not get_volume_info(mount_root, vol_name, len(vol_name), C.byref(serial), C.byref(max_comp), C.byref(flags), fs_name, len(fs_name)):
        raise C.WinError(C.get_last_error())
    return {
        "mount_root": mount_root,
        "volume_serial_hex": f"0x{serial.value:08X}",
        "filesystem": fs_name.value,
        "st_dev": int(probe.stat().st_dev),
    }


def qpc_now() -> int:
    val = C.c_longlong()
    if not K.QueryPerformanceCounter(C.byref(val)) or val.value <= 0:
        raise GateFailure("CLOCK_INVALID", "QueryPerformanceCounter returned invalid tick")
    return int(val.value)


def qpc_frequency() -> int:
    val = C.c_longlong()
    if not K.QueryPerformanceFrequency(C.byref(val)) or val.value <= 0:
        raise GateFailure("CLOCK_INVALID", "QueryPerformanceFrequency returned invalid frequency")
    return int(val.value)


def process_creation_filetime(handle: int) -> int:
    vals = [W.FILETIME() for _ in range(4)]
    if not get_process_times(handle, *map(C.byref, vals)):
        raise C.WinError(C.get_last_error())
    return (int(vals[0].dwHighDateTime) << 32) | int(vals[0].dwLowDateTime)


def enable_ctrl_c_handler_inheritance() -> None:
    """B1: Clear inherited console ignore state via SetConsoleCtrlHandler(NULL, FALSE)."""
    if not set_console_ctrl_handler(None, False):
        raise C.WinError(C.get_last_error())


@functools.lru_cache(maxsize=1)
def current_user_sid() -> str:
    raw = subprocess.check_output(["whoami.exe", "/user", "/fo", "csv", "/nh"], text=True, timeout=15).strip()
    row = next(csv.reader([raw]))
    require(bool(re.fullmatch(r"S-1(-\d+)+", row[-1])), f"Invalid Windows SID: {row[-1]}", code="INVALID_SID")
    return row[-1]


def private_directory(path: Path) -> None:
    plain_path(path)
    descriptor = W.LPVOID()
    sddl = f"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{current_user_sid()})"
    require(bool(_convert_sd(sddl, 1, C.byref(descriptor), None)), "Private DACL conversion failed", code="DACL_ERROR")
    try:
        attrs = _SecurityAttributes(C.sizeof(_SecurityAttributes), descriptor, False)
        if not create_directory(str(path), C.byref(attrs)):
            raise C.WinError(C.get_last_error())
    finally:
        local_free(descriptor)


@contextlib.contextmanager
def named_mutex(name: str = SUPERVISOR_LOCK_NAME):
    C.set_last_error(0)
    handle = create_mutex(None, True, name)
    err = C.get_last_error()
    if not handle:
        raise C.WinError(err)
    try:
        require(err != 183, f"Supervisor mutex already active: {name}", code="MUTEX_BUSY")
        try:
            yield
        finally:
            require(bool(release_mutex(handle)), "Lost mutex ownership", code="MUTEX_RELEASE_FAILED")
    finally:
        require(bool(close_handle(handle)), "Mutex handle close failed", code="MUTEX_CLOSE_FAILED")


def tray_mutex_state(name: str = TRAY_MUTEX_NAME) -> str:
    handle = open_mutex(0x00100000, False, name)
    err = C.get_last_error()
    try:
        if handle:
            return "present"
        if err == 2:
            return "absent"
        raise GateFailure("MUTEX_UNVERIFIED", f"Cannot verify tray mutex state (winerr={err})")
    finally:
        if handle:
            require(bool(close_handle(handle)), "Tray mutex query handle close failed", code="MUTEX_CLOSE_FAILED")


@contextlib.contextmanager
def guard_directory(path: Path):
    plain_path(path)
    h = create_file(str(path), 0x81, 3, None, 3, 0x02000000 | 0x00200000, None)
    if h == INVALID_HANDLE:
        raise C.WinError(C.get_last_error())
    try:
        yield
    finally:
        require(bool(close_handle(h)), "Guarded directory handle close failed", code="GUARD_CLOSE_FAILED")
