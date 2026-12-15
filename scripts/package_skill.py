"""Build dist/bilibili-video-reader.zip for uploading to claude.ai, ChatGPT or Gemini Skills.

The zip holds one folder named exactly like the skill (required by claude.ai) and leaves out
runtime/, downloads, caches and outputs."""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "bilibili-video-reader"
SKIP_DIRS = {"runtime", ".git", "dist", "__pycache__", "work", "output", "outputs", "results", "bilibili-output"}
SKIP_SUFFIXES = {".pyc", ".mp4", ".m4a", ".wav", ".zip", ".log"}


def main():
    out = ROOT / "dist" / f"{NAME}.zip"
    out.parent.mkdir(exist_ok=True)
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(ROOT.rglob("*")):
            rel = path.relative_to(ROOT)
            if path.is_dir() or rel.parts[0] in SKIP_DIRS or any(p in SKIP_DIRS for p in rel.parts) or path.suffix in SKIP_SUFFIXES:
                continue
            archive.write(path, f"{NAME}/{rel.as_posix()}")
            count += 1
    print(f"{out} ({count} files, {out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
