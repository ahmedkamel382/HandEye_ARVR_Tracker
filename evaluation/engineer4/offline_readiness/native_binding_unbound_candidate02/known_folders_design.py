"""K1 Windows known-folder resolution design specification (OFFLINE DESIGN ONLY).

In a future separately versioned, E5-approved native-binding candidate executing inside a dedicated
standard local Windows test account, Roaming and Local AppData parent directories MUST be resolved
via Win32 SHGetKnownFolderPath(FOLDERID_RoamingAppData / FOLDERID_LocalAppData) rather than trusting
mutable environment variables (%APPDATA% / %LOCALAPPDATA%).

In this unbound offline candidate, live known-folder probing is HARD-DISABLED so genuine user profile
directories are never discovered, inspected, or relocated.
"""
from __future__ import annotations

from pathlib import Path
from win_primitives import GateFailure, require

KNOWN_FOLDER_PROBING_ENABLED = False
FOLDERID_ROAMING_APPDATA_GUID = "{3EB685DB-65F9-4CF6-A03A-E3EF65729F3D}"
FOLDERID_LOCAL_APPDATA_GUID = "{F1B32785-6FBA-4FCF-9D55-7B8E7F157091}"


def resolve_genuine_known_folders(*_args, **_kwargs):
    """Unconditionally disabled in E4_NATIVE_BINDING_CANDIDATE01_UNBOUND."""
    raise GateFailure(
        "KNOWN_FOLDER_PROBING_DISABLED",
        "Genuine Windows known-folder probing is hard-disabled in E4_NATIVE_BINDING_CANDIDATE01_UNBOUND. "
        "Offline tests must operate strictly on disposable directories.",
    )


def validate_known_folder_resolution_design(record: dict) -> dict:
    """Validate a future known-folder resolution receipt schema without touching genuine AppData."""
    require(isinstance(record, dict), "Known-folder record must be a dict", code="K1_SCHEMA")
    require(
        record.get("api") == "SHGetKnownFolderPath",
        "Known-folder resolution must use Win32 SHGetKnownFolderPath (not env vars)",
        code="K1_API_REQUIRED",
    )
    require(
        record.get("roaming_guid") == FOLDERID_ROAMING_APPDATA_GUID
        and record.get("local_guid") == FOLDERID_LOCAL_APPDATA_GUID,
        "Exact FOLDERID_RoamingAppData and FOLDERID_LocalAppData GUIDs required",
        code="K1_GUID_MISMATCH",
    )
    require(
        record.get("account_privilege") == "standard_local_test_account",
        "Future authorized runs require a dedicated standard local Windows test account",
        code="K1_ACCOUNT_PRIVILEGE",
    )
    require(
        record.get("same_volume_custody_verified") is True,
        "Custody volume must match resolved known-folder parent volume (N2)",
        code="K1_N2_REQUIRED",
    )
    roaming = Path(str(record.get("roaming_parent", "")))
    local = Path(str(record.get("local_parent", "")))
    require(roaming.is_absolute() and local.is_absolute(), "Resolved paths must be absolute", code="K1_ABSOLUTE")
    return {
        "k1_schema_valid": True,
        "probing_enabled_in_unbound": KNOWN_FOLDER_PROBING_ENABLED,
        "api": record["api"],
    }
