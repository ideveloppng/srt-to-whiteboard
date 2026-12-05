#!/usr/bin/env python3
"""
Set up the Python environment the renderer needs.

What it does:
  1. Creates an isolated virtual environment at <skill>/.venv (reuses it if present)
  2. Checks that every required package can be imported
  3. Installs whatever is missing
  4. Prints ENV_PY=<interpreter path> as the last line, for the caller to capture

Usage:
  python prepare_env.py          # create the venv + install packages, print ENV_PY
  python prepare_env.py --check  # only check; exit non-zero if anything is missing
"""
from __future__ import annotations

import subprocess
import sys
import venv
from pathlib import Path

# skill root = two levels above this script
SKILL_ROOT = Path(__file__).resolve().parent.parent
VENV_ROOT = SKILL_ROOT / ".venv"

# import name -> pip package name
DEPS: dict[str, str] = {
    "cv2": "opencv-python",
    "numpy": "numpy",
    "av": "av",       # PyAV: H.264 encoding from pip alone, no system ffmpeg needed
    "PIL": "Pillow",  # region check images and the line-art helper
}


def interpreter_path() -> Path:
    """Path of the venv's python executable (cross-platform)."""
    if sys.platform.startswith("win"):
        return VENV_ROOT / "Scripts" / "python.exe"
    return VENV_ROOT / "bin" / "python"


def ensure_venv(check_only: bool) -> Path:
    py = interpreter_path()
    if VENV_ROOT.exists() and py.exists():
        print(f"[ok] reusing virtual environment: {VENV_ROOT}")
        return py

    if check_only:
        print(f"[err] virtual environment not created yet: {VENV_ROOT}")
        sys.exit(1)

    print(f"[..] creating virtual environment: {VENV_ROOT}")
    venv.create(str(VENV_ROOT), with_pip=True)
    print("[ok] virtual environment ready")
    return py


def can_import(py: Path, import_name: str) -> bool:
    probe = subprocess.run(
        [str(py), "-c", f"import {import_name}"],
        capture_output=True,
    )
    return probe.returncode == 0


def install(py: Path, packages: list[str]) -> bool:
    if not packages:
        return True
    print(f"[..] installing: {', '.join(packages)}")
    res = subprocess.run(
        [str(py), "-m", "pip", "install", "--quiet", *packages],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        print(f"[err] install failed:\n{res.stderr}")
        return False
    print("[ok] packages installed")
    return True


def main() -> None:
    check_only = "--check" in sys.argv

    py = ensure_venv(check_only)

    missing: list[str] = []
    for import_name, pip_name in DEPS.items():
        if can_import(py, import_name):
            print(f"[ok] {pip_name}")
        else:
            print(f"[miss] {pip_name}")
            missing.append(pip_name)

    if missing:
        if check_only:
            print(f"\nmissing {len(missing)} package(s): {', '.join(missing)}")
            sys.exit(1)
        if not install(py, missing):
            sys.exit(1)

    # last line: the contract the caller captures
    print(f"\nENV_PY={py}")


if __name__ == "__main__":
    main()
