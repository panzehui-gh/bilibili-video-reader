"""Cross-platform launcher: runs scripts/bili.py with the skill's own Python environment when it exists.

    python scripts/run.py doctor
    python scripts/run.py summary --url "https://www.bilibili.com/video/BV..."
    python scripts/run.py linmo --focus art --url "..."

Works with any Python 3.9+ as the launcher (the environment itself needs 3.11+) on Windows, macOS and Linux. Without runtime/venv it uses the current
interpreter (for example in a cloud sandbox after `pip install -r scripts/requirements.txt`)."""
import os
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parent
candidates = [root / "runtime" / "venv" / "Scripts" / "python.exe", root / "runtime" / "venv" / "bin" / "python"]
python = next((str(p) for p in candidates if p.is_file()), sys.executable)
env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
sys.exit(subprocess.call([python, "-X", "utf8", str(here / "bili.py"), *sys.argv[1:]], env=env))
