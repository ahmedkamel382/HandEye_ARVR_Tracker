"""Every runnable hand7/combined script must import and answer --help.

CI-safe: no new dependency; a script is skipped only when one of its optional
imports (mediapipe, cv2, sklearn, ...) is not installed in this environment.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
HAND7 = REPO_ROOT / "ai_pipeline" / "hand_kinematics" / "hand7"
COMBINED = REPO_ROOT / "ai_pipeline" / "hand_kinematics" / "combined"

OPTIONAL = {"mediapipe", "cv2", "sklearn", "pandas", "joblib", "torch", "matplotlib"}
SKIP_MODULES = {"hand7_mapping"}


def _scripts() -> list[Path]:
    found = [p for p in HAND7.glob("*.py") if not p.name.startswith("test_")]
    found += list((COMBINED / "python").glob("*.py"))
    found += [p for p in (COMBINED / "tests").glob("*.py") if not p.name.startswith("test_")]
    return sorted(p for p in found if p.stem not in SKIP_MODULES)


@pytest.mark.parametrize("script", _scripts(), ids=lambda p: p.name)
def test_script_answers_help(script: Path) -> None:
    proc = subprocess.run([sys.executable, str(script), "--help"],
                          capture_output=True, text=True, timeout=180)
    if proc.returncode == 0:
        return
    output = proc.stdout + proc.stderr
    missing = re.search(r"ModuleNotFoundError: No module named '([^']+)'", output)
    if missing and missing.group(1).split(".")[0] in OPTIONAL:
        pytest.skip(f"optional dependency missing: {missing.group(1)}")
    pytest.fail(f"{script.name} --help failed with exit {proc.returncode}:\n{output[-2000:]}")
