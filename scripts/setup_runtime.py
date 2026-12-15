"""One-time setup for Windows, macOS and Linux.

    python scripts/setup_runtime.py                # create runtime/venv, install packages, download models
    python scripts/setup_runtime.py --skip-models  # no Whisper/YAMNet download (summary mode then uses on-screen text only)
    python scripts/setup_runtime.py --no-venv      # install into the current Python (cloud sandboxes)

Downloads: Python packages from PyPI, FFmpeg (Windows only; macOS/Linux use the system FFmpeg or the
imageio-ffmpeg wheel), the Whisper small model and YAMNet from Hugging Face. Every file is checked
against assets/downloads.json."""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RUNTIME = ROOT / "runtime"


def call(args):
    print("+", " ".join(str(a) for a in args), flush=True)
    return subprocess.call([str(a) for a in args])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--python", default=sys.executable, help="Base Python used to create runtime/venv")
    parser.add_argument("--skip-models", action="store_true")
    parser.add_argument("--no-venv", action="store_true", help="Install into the current interpreter instead of runtime/venv")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("Python 3.11 or newer is required.")
    if args.no_venv:
        python = sys.executable
    else:
        venv_python = RUNTIME / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if not venv_python.is_file():
            if call([args.python, "-m", "venv", RUNTIME / "venv"]):
                sys.exit("Could not create runtime/venv. Pass a working interpreter with --python.")
        python = str(venv_python)
    pip = [python, "-m", "pip", "install", "--disable-pip-version-check", "--only-binary=:all:"]
    lock = HERE / "requirements-local.txt"
    loose = HERE / "requirements.txt"
    # The lock file is the environment validated on Windows x64 / Python 3.14; elsewhere use version ranges.
    ok = False
    if os.name == "nt" and not args.no_venv:
        ok = call(pip + ["-r", lock]) == 0
    if not ok and call(pip + ["-r", loose]) != 0:
        sys.exit("Package installation failed. Check network access to PyPI and the Python version (3.11-3.14).")
    fetch = [python, "-X", "utf8", HERE / "fetch_runtime.py", "--runtime-dir", RUNTIME]
    if args.skip_models:
        fetch.append("--skip-models")
    if call(fetch) != 0:
        sys.exit("Downloading FFmpeg or models failed; see the message above.")
    if os.name != "nt" and not shutil.which("ffmpeg"):
        print("No system FFmpeg found; the imageio-ffmpeg wheel will be used (ffprobe is optional).", flush=True)
    sys.exit(call([python, "-X", "utf8", HERE / "bili.py", "doctor"]))


if __name__ == "__main__":
    main()
