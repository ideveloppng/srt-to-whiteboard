#!/usr/bin/env python3
"""
Set up the Python environment the renderer needs.

What it does:
  1. Creates an isolated virtual environment at <skill>/.venv (reuses it if present)
  2. Checks that every required package can be imported
  3. Installs whatever is missing
  4. Prints ENV_PY=<interpreter path> as the last line, for the caller to capture

Usage:
  python prepare_env.py            # create the venv + install packages, print ENV_PY
  python prepare_env.py --check    # only check; exit non-zero if anything is missing
  python prepare_env.py --whisper  # also install yt-dlp + faster-whisper, for YouTube videos
                                   # without captions (needs Python 3.10+)

For --whisper on an older Python, create the venv with a newer one first, e.g. with uv:
  uv venv --python 3.12 <skill>/.venv   (then run this script again)
"""
from __future__ import annotations

import shutil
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
    "PIL": "Pillow",  # region check images, subtitles and the line-art helper
    "youtube_transcript_api": "youtube-transcript-api",  # captions of YouTube videos
    "edge_tts": "edge-tts",  # narration voices
}

# only with --whisper: transcribe YouTube videos that have no captions
WHISPER_DEPS: dict[str, str] = {
    "yt_dlp": "yt-dlp",
    "faster_whisper": "faster-whisper",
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
    has_pip = subprocess.run([str(py), "-m", "pip", "--version"], capture_output=True).returncode == 0
    uv = shutil.which("uv")
    if not has_pip and uv:  # venvs made by `uv venv` have no pip
        cmd = [uv, "pip", "install", "--quiet", "--python", str(py), *packages]
    else:
        cmd = [str(py), "-m", "pip", "install", "--quiet", *packages]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[err] install failed:\n{res.stderr}")
        return False
    print("[ok] packages installed")
    return True


def venv_python_version(py: Path) -> tuple[int, int]:
    out = subprocess.run([str(py), "-c", "import sys; print(sys.version_info[0], sys.version_info[1])"],
                         capture_output=True, text=True).stdout.split()
    return (int(out[0]), int(out[1])) if len(out) == 2 else (0, 0)


def main() -> None:
    check_only = "--check" in sys.argv
    whisper = "--whisper" in sys.argv

    py = ensure_venv(check_only)

    deps = dict(DEPS)
    if whisper:
        ver = venv_python_version(py)
        if ver < (3, 10):
            print(f"[err] --whisper needs Python 3.10+, but {VENV_ROOT} uses {ver[0]}.{ver[1]}.")
            print(f"      Recreate it with a newer Python, e.g.:  rm -rf '{VENV_ROOT}' && uv venv --python 3.12 '{VENV_ROOT}'")
            print("      then run this script again.")
            sys.exit(1)
        deps.update(WHISPER_DEPS)

    missing: list[str] = []
    for import_name, pip_name in deps.items():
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
