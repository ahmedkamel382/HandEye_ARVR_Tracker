"""Copies the runtime packages, and everything they depend on, from this Python environment to a folder.

    <venv>\\Scripts\\python.exe bundle_packages.py requirements-runtime.txt <destination>

Only files that belong to those packages are copied, so notebooks, training libraries and test tools installed in the
same environment never reach the installer. Used by build_package.ps1; nothing is downloaded.
"""

from __future__ import annotations

import importlib.metadata as metadata
import re
import shutil
import sys
from pathlib import Path, PurePosixPath

from packaging.requirements import Requirement

# Test suites of the scientific packages, by their folder in site-packages.
WITHOUT_TESTS = {"scipy", "sklearn", "numpy", "matplotlib", "joblib", "mediapipe"}


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def closure(names: list[str], installed: dict[str, metadata.Distribution]) -> dict[str, metadata.Distribution]:
    """The named packages plus everything they need on this platform."""
    found: dict[str, metadata.Distribution] = {}
    waiting = [(canonical(name), "requirements-runtime.txt") for name in names]
    while waiting:
        name, wanted_by = waiting.pop()
        if name in found:
            continue
        if name not in installed:
            raise SystemExit(f"{name} (needed by {wanted_by}) is not installed. Run setup.bat first.")
        found[name] = installed[name]
        for text in installed[name].requires or []:
            requirement = Requirement(text)
            if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
                waiting.append((canonical(requirement.name), name))
    return found


def wanted(path: PurePosixPath) -> bool:
    if ".." in path.parts or path.is_absolute():            # command-line programs in Scripts
        return False
    if "__pycache__" in path.parts or path.suffix == ".pyc":
        return False
    return not (path.parts[0] in WITHOUT_TESTS and {"test", "tests"} & set(path.parts[1:-1]))


def main(requirements: Path, destination: Path) -> None:
    lines = [line.split("#")[0].strip() for line in requirements.read_text(encoding="utf-8").splitlines()]
    installed = {canonical(d.metadata["Name"]): d for d in metadata.distributions()}
    packages = closure([line for line in lines if line], installed)
    copied, total = set(), 0
    for name, package in sorted(packages.items()):
        if not package.files:
            raise SystemExit(f"{name} has no file list (RECORD); reinstall it with pip.")
        size = 0
        for file in package.files:
            path = PurePosixPath(file)
            if not wanted(path) or path in copied:
                continue
            source, target = Path(package.locate_file(file)), destination / path
            if not source.is_file():
                if path.name in ("INSTALLER", "REQUESTED", "direct_url.json"):
                    continue
                raise SystemExit(f"{name} is damaged, a file is missing: {source}")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            copied.add(path)
            size += source.stat().st_size
        total += size
        print(f"  {name} {package.version}  {size / 1e6:.0f} MB")
    print(f"{len(packages)} packages, {len(copied)} files, {total / 1e6:.0f} MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
