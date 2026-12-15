"""Shared helpers: locating FFmpeg on any OS, probing media, downloading, small utilities."""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
RUNTIME = SKILL_ROOT / "runtime"
EXE = ".exe" if os.name == "nt" else ""


def write_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def stamp(seconds, millis=False):
    seconds = max(0.0, float(seconds))
    whole = int(seconds)
    h, rem = divmod(whole, 3600)
    m, s = divmod(rem, 60)
    text = f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
    if millis:
        text += f".{int(round((seconds - whole) * 1000)) % 1000:03d}"
    return text


def safe_filename(text, limit=60):
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", str(text or "")).strip(" .")
    text = re.sub(r"\s+", " ", text)
    return (text[:limit].rstrip(" .") or "video")


def find_tool(name):
    """Return a path for ffmpeg/ffprobe: skill runtime, then PATH, then imageio-ffmpeg (ffmpeg only)."""
    local = RUNTIME / "ffmpeg" / (name + EXE)
    if local.is_file():
        return str(local)
    found = shutil.which(name)
    if found:
        return found
    if name == "ffmpeg":
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None
    return None


def require_tool(name):
    path = find_tool(name)
    if not path:
        raise RuntimeError(f"{name} not found. Run scripts/setup_runtime.py, install FFmpeg, or pip install imageio-ffmpeg.")
    return path


def run(args, **kw):
    process = subprocess.run([str(a) for a in args], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", **kw)
    if process.returncode:
        raise RuntimeError((process.stderr or "")[-1600:] or f"{args[0]} exited with {process.returncode}")
    return process


def probe(media):
    """Duration, size, fps and stream presence. Uses ffprobe when present, else parses `ffmpeg -i`."""
    media = str(media)
    ffprobe = find_tool("ffprobe")
    info = {"duration_seconds": None, "width": None, "height": None, "fps": None, "has_video": False, "has_audio": False}
    if ffprobe:
        out = run([ffprobe, "-v", "error", "-show_entries",
                   "format=duration:stream=codec_type,width,height,avg_frame_rate", "-of", "json", media]).stdout
        data = json.loads(out)
        raw = data.get("format", {}).get("duration")
        try:
            info["duration_seconds"] = float(raw)
        except (TypeError, ValueError):
            pass
        for s in data.get("streams", []):
            if s.get("codec_type") == "video" and not info["has_video"]:
                info.update(has_video=True, width=s.get("width"), height=s.get("height"))
                num, _, den = str(s.get("avg_frame_rate", "0/1")).partition("/")
                try:
                    info["fps"] = float(num) / float(den or 1) or None
                except (ValueError, ZeroDivisionError):
                    pass
            if s.get("codec_type") == "audio":
                info["has_audio"] = True
    else:
        err = subprocess.run([require_tool("ffmpeg"), "-hide_banner", "-i", media], capture_output=True,
                             text=True, encoding="utf-8", errors="replace").stderr
        m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", err)
        if m:
            info["duration_seconds"] = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
        v = re.search(r"Stream #.*Video:.*?(\d{2,5})x(\d{2,5}).*?(?:([\d.]+) fps)?", err)
        if v:
            info.update(has_video=True, width=int(v[1]), height=int(v[2]))
            f = re.search(r"([\d.]+) fps", err)
            info["fps"] = float(f[1]) if f else None
        info["has_audio"] = bool(re.search(r"Stream #.*Audio:", err))
    d = info["duration_seconds"]
    if d is not None and (not math.isfinite(d) or d <= 0):
        info["duration_seconds"] = None
    return info


def frame_stream(media, fps, width, start=None, duration=None):
    """Yield (timestamp, HxWx3 uint8 RGB array) at a fixed rate, decoded by FFmpeg into a pipe."""
    import numpy as np
    meta = probe(media)
    if not meta["has_video"]:
        return
    w0, h0 = meta["width"], meta["height"]
    width = min(int(width), int(w0)) // 2 * 2
    height = max(2, int(round(h0 * width / w0 / 2)) * 2)
    args = [require_tool("ffmpeg"), "-v", "error", "-nostdin"]
    if start:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", str(media)]
    if duration:
        args += ["-t", f"{duration:.3f}"]
    args += ["-an", "-vf", f"fps={fps},scale={width}:{height}:flags=area", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    proc = subprocess.Popen([str(a) for a in args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size = width * height * 3
    index = 0
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            yield (start or 0) + (index + 0.5) / fps, np.frombuffer(buf, np.uint8).reshape(height, width, 3)
            index += 1
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()


def extract_wav(media, target, rate=16000, mono=True):
    args = [require_tool("ffmpeg"), "-v", "error", "-y", "-i", str(media), "-vn"]
    if mono:
        args += ["-ac", "1"]
    if rate:
        args += ["-ar", str(rate)]
    run(args + ["-c:a", "pcm_s16le", str(target)])
    return Path(target)


def whisper_dir():
    path = RUNTIME / "models" / "whisper-small"
    return path if (path / "model.bin").is_file() else None


def transcribe(media, item_dir, language=None):
    """Local Whisper ASR. Returns (status_dict, speech_dict_or_None)."""
    model = whisper_dir()
    if model is None:
        return {"status": "unavailable", "reason": "Local Whisper model missing (runtime/models/whisper-small). Run setup_runtime.py."}, None
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return {"status": "unavailable", "reason": "faster-whisper is not installed."}, None
    from local_speech import transcribe_local, export_speech
    wav = extract_wav(media, Path(item_dir) / "audio-16khz.wav")
    speech = transcribe_local(wav, model, language=language)
    files = export_speech(speech, item_dir)
    return {"status": "complete", "backend": "local-whisper-small", "language": speech["language"],
            "segment_count": len(speech["segments"]), **files}, speech


def ydl_download(url, item_dir, fmt, subtitles=True):
    """Download one Bilibili item with yt-dlp. Returns (info, media_path_or_None, subtitle_files)."""
    from yt_dlp import YoutubeDL
    ffmpeg = find_tool("ffmpeg")
    options = {"noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True,
               "outtmpl": str(Path(item_dir) / "%(id)s.%(ext)s"), "format": fmt, "merge_output_format": "mp4",
               "socket_timeout": 20, "retries": 3, "fragment_retries": 3,
               "writesubtitles": subtitles, "subtitleslangs": ["all", "-danmaku"], "subtitlesformat": "srt/vtt/ass/json3/best"}
    if ffmpeg:
        options["ffmpeg_location"] = ffmpeg
    with YoutubeDL(options) as ydl:
        info = ydl.sanitize_info(ydl.extract_info(url, download=True))
    media, subs = None, []
    for p in sorted(Path(item_dir).iterdir()):
        if p.suffix.lower() in (".mp4", ".mkv", ".webm", ".flv", ".m4a") and media is None and ".part" not in p.name:
            media = p
        elif p.suffix.lower() in (".srt", ".vtt", ".ass", ".json3") and "danmaku" not in p.name.lower():
            subs.append(p)
    return info, media, subs


def ydl_info(url):
    from yt_dlp import YoutubeDL
    with YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True,
                    "socket_timeout": 20, "retries": 2}) as ydl:
        return ydl.sanitize_info(ydl.extract_info(url, download=False))


def parse_subtitle_file(path):
    """Return [{'start','end','text'}] for SRT/VTT; ASS dialogue lines are also handled."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    rows = []
    if Path(path).suffix.lower() == ".ass":
        for line in text.splitlines():
            if line.startswith("Dialogue:"):
                parts = line.split(",", 9)
                if len(parts) == 10:
                    rows.append({"start": _clock(parts[1]), "end": _clock(parts[2]),
                                 "text": re.sub(r"\{[^}]*\}", "", parts[9]).replace("\\N", " ").strip()})
        return [r for r in rows if r["text"]]
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n"))
    for block in blocks:
        lines = [l for l in block.split("\n") if l.strip()]
        for i, line in enumerate(lines):
            m = re.match(r"\s*([\d:.,]+)\s*-->\s*([\d:.,]+)", line)
            if m:
                body = " ".join(re.sub(r"<[^>]+>", "", l).strip() for l in lines[i + 1:])
                if body:
                    rows.append({"start": _clock(m[1]), "end": _clock(m[2]), "text": body})
                break
    return rows


def _clock(value):
    parts = value.strip().replace(",", ".").split(":")
    total = 0.0
    for p in parts:
        total = total * 60 + float(p or 0)
    return total


SHEET_PIXELS = 1_100_000   # vision models downscale images above ~1.15 MP, so stay just under it
LABEL_H = 22


def sheet_layout(ratio, per_sheet=12):
    """Grid (cols, rows, cell_width) for frames of height/width `ratio`, keeping each sheet under SHEET_PIXELS."""
    import math as _m
    if per_sheet == 16:
        cols, rows = (8, 2) if ratio > 1.25 else (4, 4)
    else:
        cols, rows = (6, 2) if ratio > 1.25 else (4, 3)
    n = cols * rows
    cell = (-LABEL_H + _m.sqrt(LABEL_H ** 2 + 4 * ratio * SHEET_PIXELS / n)) / (2 * ratio)
    return cols, rows, max(120, int(cell) // 2 * 2)


def contact_sheets(frames, out_dir, per_sheet=12, prefix="sheet", quality=86):
    """Tile frames [{'path','t'}] into labelled grids. Returns [{'path','start','end','count', ...}]."""
    from PIL import Image, ImageDraw, ImageFont
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    sheets = []
    if not frames:
        return sheets
    with Image.open(frames[0]["path"]) as first:
        ratio = first.height / first.width
    cols, rows, cell_w = sheet_layout(ratio, per_sheet)
    cell_h = int(round(cell_w * ratio))
    try:
        font = ImageFont.load_default(size=16)
    except TypeError:
        font = ImageFont.load_default()
    per = cols * rows
    for n in range(0, len(frames), per):
        group = frames[n:n + per]
        sheet = Image.new("RGB", (cols * cell_w, rows * (cell_h + LABEL_H)), (24, 24, 24))
        draw = ImageDraw.Draw(sheet)
        for i, f in enumerate(group):
            x, y = (i % cols) * cell_w, (i // cols) * (cell_h + LABEL_H)
            with Image.open(f["path"]) as im:
                im = im.convert("RGB").resize((cell_w, cell_h), Image.Resampling.LANCZOS)
                sheet.paste(im, (x, y + LABEL_H))
            draw.text((x + 5, y + 3), stamp(f["t"], millis=True), fill=(255, 230, 120), font=font)
        used_rows = (len(group) + cols - 1) // cols
        sheet = sheet.crop((0, 0, sheet.width, used_rows * (cell_h + LABEL_H)))
        path = out_dir / f"{prefix}-{len(sheets) + 1:04d}.jpg"
        sheet.save(path, quality=quality)
        sheets.append({"path": str(path), "index": len(sheets) + 1, "start": group[0]["t"], "end": group[-1]["t"], "count": len(group),
                       "start_label": stamp(group[0]["t"], True), "end_label": stamp(group[-1]["t"], True),
                       "width": sheet.width, "height": sheet.height})
    return sheets


def sheet_tokens(width, height):
    # Rough cost of one image for vision models that bill ~width*height/750 after resizing
    # to <=1568 px on the long edge and <=~1.15 MP.
    scale = min(1.0, 1568 / max(width, height), (1_150_000 / (width * height)) ** 0.5)
    return int(width * scale * height * scale / 750) + 1
