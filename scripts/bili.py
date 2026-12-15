"""bilibili-video-reader entry point.

  python bili.py doctor
  python bili.py estimate --url URL [--fps 12]
  python bili.py summary  --url URL | --source-media FILE  [--fps 4] [--out-dir DIR]
  python bili.py linmo    --url URL | --source-media FILE  --focus art|photo [--fps 12] [--out-dir DIR]
  python bili.py evidence --url URL --mode full|visual|speech|sound|subtitles   (older evidence pipeline)

Every run writes summary.json in its output folder and prints its path."""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


def log(message):
    print(message, flush=True)


def doctor():
    packages = {name: importlib.util.find_spec(name) is not None
                for name in ("yt_dlp", "numpy", "PIL", "cv2", "rapidocr", "faster_whisper", "onnxruntime")}
    tools = {"ffmpeg": common.find_tool("ffmpeg"), "ffprobe": common.find_tool("ffprobe")}
    whisper = common.whisper_dir()
    needs = {
        "summary": all(packages[p] for p in ("yt_dlp", "numpy", "PIL", "rapidocr")) and bool(tools["ffmpeg"]),
        "summary_speech": packages["faster_whisper"] and whisper is not None,
        "linmo": all(packages[p] for p in ("yt_dlp", "numpy", "PIL", "cv2")) and bool(tools["ffmpeg"]),
    }
    report = {"ready": needs["summary"] and needs["linmo"], "modes": needs, "python": sys.executable,
              "platform": sys.platform, "packages": packages, "tools": tools,
              "whisper_model": str(whisper) if whisper else None, "cloud_api_used": False}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ready"] else 1


def estimate(args):
    """Metadata only (no download): how many frames / contact sheets / tokens a 临摹模式 run would take."""
    ratio = 9 / 16
    if args.source_media:
        meta = common.probe(args.source_media)
        duration = meta["duration_seconds"]
        title, uploader = Path(args.source_media).stem, None
        if meta["width"] and meta["height"]:
            ratio = meta["height"] / meta["width"]
    else:
        from read_bilibili_video import ensure_bilibili_url
        ensure_bilibili_url(args.url)
        info = common.ydl_info(args.url)
        duration, title, uploader = info.get("duration"), info.get("title"), info.get("uploader")
        if info.get("width") and info.get("height"):
            ratio = info["height"] / info["width"]
    fps = float(args.fps or 12)
    frames = int(math.ceil((duration or 0) * fps))
    sheets = int(math.ceil(frames / 12))
    cols, rows, cell = common.sheet_layout(ratio, 12)
    per_sheet = common.sheet_tokens(cols * cell, rows * (int(round(cell * ratio)) + common.LABEL_H))
    report = {"title": title, "uploader": uploader, "duration_seconds": duration, "duration_label": common.stamp(duration or 0),
              "fps": fps, "frames_max": frames, "contact_sheets_max": sheets, "frames_per_sheet": 12,
              "tokens_per_sheet_approx": per_sheet, "image_tokens_max_approx": sheets * per_sheet,
              "summary_mode_fps": 4 if (duration or 0) <= 600 else 2,
              "note": "Upper bound before near-duplicate frames are dropped; painting videos usually drop many. "
                      "Token cost differs between models; this follows the common width*height/750 rule."}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def prepare_item(args, run_dir, fmt):
    """Download (or reuse) one video. Returns (item_dir, media, meta, url, subtitle_files, error)."""
    if args.source_media:
        media = Path(args.source_media).expanduser().resolve()
        if not media.is_file():
            raise FileNotFoundError(media)
        meta_file = media.parent / "metadata.json"
        meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else {"title": media.stem}
        item_dir = run_dir / common.safe_filename(meta.get("id") or media.stem, 40)
        item_dir.mkdir(parents=True, exist_ok=True)
        subs = [p for p in media.parent.glob(media.stem + "*") if p.suffix.lower() in (".srt", ".vtt", ".ass")]
        return item_dir, media, meta, args.url, subs, None
    from read_bilibili_video import ensure_bilibili_url, focus_seconds_from_url  # noqa: F401
    ensure_bilibili_url(args.url)
    item_dir = run_dir / "video"
    item_dir.mkdir(parents=True, exist_ok=True)
    log("Downloading the video...")
    try:
        info, media, subs = common.ydl_download(args.url, item_dir, fmt)
    except Exception as error:
        return item_dir, None, {}, args.url, [], str(error)[-1500:]
    meta = {k: info.get(k) for k in ("id", "title", "uploader", "uploader_id", "duration", "upload_date", "webpage_url", "description")}
    common.write_json(item_dir / "metadata.json", meta)
    return item_dir, media, meta, info.get("webpage_url") or args.url, subs, None


def run_mode(args):
    root = Path(args.out_dir).expanduser().resolve()
    run_dir = root / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{args.command}"
    run_dir.mkdir(parents=True, exist_ok=True)
    summary = {"schema_version": 3, "mode": args.command, "created_at_utc": datetime.now(timezone.utc).isoformat(),
               "source_url": args.url, "source_media": args.source_media, "output_dir": str(run_dir),
               "status": "complete", "cloud_api_used": False}
    try:
        if args.command == "summary":
            fmt = "bv*[height<=720]+ba/b[height<=720]/bv*+ba/b"
        else:
            fmt = "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b"
        item_dir, media, meta, url, subs, error = prepare_item(args, run_dir, fmt)
        summary.update(item_dir=str(item_dir), media_path=str(media) if media else None, metadata=meta)
        if error or media is None:
            summary.update(status="failed", error=error or "No media was downloaded.",
                           hint="Bilibili may be blocking this network or the video needs login/region access. "
                                "Ask the user to download the video file and pass it with --source-media.")
        elif args.command == "summary":
            import summary_mode
            summary.update(summary_mode.run(item_dir, media, meta, url, subs, args, log=log))
        else:
            import linmo_mode
            summary.update(linmo_mode.run(item_dir, media, meta, url, args, log=log))
        stages = summary.get("stages", {})
        if summary["status"] == "complete" and any(s.get("status") == "failed" for s in stages.values()):
            summary["status"] = "partial"
    except (Exception, SystemExit) as error:
        summary.update(status="failed", error=f"{type(error).__name__}: {error}"[-2000:])
    path = run_dir / "summary.json"
    common.write_json(path, summary)
    log(f"Summary: {path}")
    log(f"Status: {summary['status']}")
    if summary.get("notes_path"):
        log(f"Notes: {summary['notes_path']}")
    if summary.get("analysis_md"):
        log(f"Analysis: {summary['analysis_md']}")
    return {"complete": 0, "partial": 2, "failed": 1}[summary["status"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    for name in ("estimate", "summary", "linmo"):
        p = sub.add_parser(name)
        p.add_argument("--url")
        p.add_argument("--source-media")
        p.add_argument("--fps", type=float, help="Frames per second to sample")
        p.add_argument("--out-dir", default=os.path.join(os.getcwd(), "bilibili-output"))
        p.add_argument("--width", type=int, default=960, help="Width used for local frame analysis")
        p.add_argument("--speech-language")
        p.add_argument("--no-asr", action="store_true", help="Skip local speech recognition")
        if name == "linmo":
            p.add_argument("--focus", choices=("art", "photo"), required=True)
            p.add_argument("--keep-duplicates", action="store_true", help="Keep frames identical to the previous one")
            p.add_argument("--frame-width", type=int, default=1280, help="Width of saved frames")
    sub.add_parser("evidence", help="Older evidence pipeline; all further options go to analyze_bilibili.py")
    if sys.argv[1:2] == ["evidence"]:
        # argparse.REMAINDER cannot capture options that start with "--", so forward the raw argv.
        import analyze_bilibili
        sys.argv = ["analyze_bilibili.py", "--runtime-dir", str(common.RUNTIME)] + sys.argv[2:]
        return analyze_bilibili.main()
    args = parser.parse_args()
    if args.command == "doctor":
        return doctor()
    if not args.url and not args.source_media:
        parser.error("Provide --url or --source-media")
    if args.fps is not None and not (0.1 <= args.fps <= 60):
        parser.error("--fps must be between 0.1 and 60")
    if args.command == "estimate":
        return estimate(args)
    return run_mode(args)


if __name__ == "__main__":
    raise SystemExit(main())
