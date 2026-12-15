"""摘要模式: read burned-in subtitles by sampling 4 fps (<=10 min) or 2 fps (>10 min) locally,
combine with platform captions and local ASR, and write a full-text notepad file plus a few key frames.

The sampled frames are processed locally (OCR, change detection). The model only reads the text file
and one or two contact sheets, which keeps token use low."""
from __future__ import annotations

import difflib
import re
import time
from datetime import datetime
from pathlib import Path

import numpy as np

import common
import ocr_text

PUNCT = re.compile(r"[\s\W_]+", re.UNICODE)
SUMMARY_PLACEHOLDER = "（待填写：AI 读完全文后，在这里写下视频主要内容的总结。）"


def default_fps(duration):
    return 4.0 if (duration or 0) <= 600 else 2.0


def norm(text):
    return PUNCT.sub("", text or "").lower()


def similar(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    if a == b or ((a in b or b in a) and min(len(a), len(b)) >= 4):
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


# ---------------------------------------------------------------- subtitle band detection

def detect_band(media, duration, width, samples=30):
    """OCR ~30 evenly spaced full frames; the subtitle band is the y-range where centred lines
    with *changing* text keep appearing."""
    fps = max(0.02, samples / max(duration or 60, 1))
    found = []
    frame_h = None
    for t, frame in common.frame_stream(media, fps, width):
        frame_h, frame_w = frame.shape[:2]
        for r in ocr_text.read(frame, min_score=0.75):
            cx, bw = (r["x1"] + r["x2"]) / 2, r["x2"] - r["x1"]
            if len(norm(r["text"])) >= 2 and abs(cx - frame_w / 2) < frame_w * 0.22 and bw > frame_w * 0.05:
                found.append({**r, "t": t, "cy": (r["y1"] + r["y2"]) / 2, "h": r["y2"] - r["y1"]})
        if len(found) > 400:
            break
    if not found or frame_h is None:
        return None
    buckets = {}
    for r in found:
        buckets.setdefault(round(r["cy"] / (frame_h * 0.04)), []).append(r)
    best, best_score = None, 0
    for key, rows in buckets.items():
        texts = {norm(r["text"]) for r in rows}
        times = {round(r["t"], 1) for r in rows}
        score = len(texts) * min(len(times), len(texts))
        if len(texts) >= 3 and score > best_score:
            best, best_score = key, score
    if best is None:
        return None
    # Merge neighbouring buckets (two-line subtitles, slight jitter).
    rows = [r for k, rs in buckets.items() if abs(k - best) <= 2 for r in rs]
    line_h = float(np.median([r["h"] for r in rows]))
    y1 = max(0, min(r["y1"] for r in rows) - line_h * 0.9)
    y2 = min(frame_h, max(r["y2"] for r in rows) + line_h * 0.6)
    return {"y1": y1 / frame_h, "y2": y2 / frame_h, "line_height": line_h / frame_h, "samples_with_text": len(rows),
            "distinct_lines": len({norm(r["text"]) for r in rows})}


# ---------------------------------------------------------------- main OCR pass

def keep_box(r, band_px_h, line_h_px, frame_w):
    cx = (r["x1"] + r["x2"]) / 2
    h = r["y2"] - r["y1"]
    if h < line_h_px * 0.55:                      # small stray glyphs (drawing strokes read as 七/A)
        return False
    if abs(cx - frame_w / 2) > frame_w * 0.3:     # subtitles are centred
        return False
    return len(norm(r["text"])) >= 2 or r["score"] >= 0.95


CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")


def meaningful(text):
    """Screen text worth keeping: >=2 CJK characters or >=4 letters/digits, and not the site watermark."""
    n = norm(text)
    if "bilibil" in n or "哔哩" in n:
        return False
    return len(CJK.findall(text)) >= 2 or len(n) >= 4


def ocr_pass(media, fps, width, band, duration, progress=None):
    y1f, y2f = (band["y1"], band["y2"]) if band else (0.70, 1.0)
    line_hf = band["line_height"] if band else 0.045
    rows, keyframes, uniform, screen = [], [], [], []
    last_small, last_text, last_score = None, "", 0.0
    last_thumb, last_key_t, last_scene_t, last_screen = None, -999.0, -999.0, ""
    uniform_step = max(2.0, (duration or 60) / 12)
    box_counts, scene_reads = {}, 0
    calls = frames = 0
    started = time.time()
    for t, frame in common.frame_stream(media, fps, width):
        frames += 1
        h, w = frame.shape[:2]
        top, bottom = int(h * y1f), int(h * y2f)
        crop = frame[top:bottom]
        small = crop[::4, ::4].mean(axis=2).astype(np.int16)
        changed = last_small is None or small.shape != last_small.shape or (np.abs(small - last_small) > 35).mean() > 0.004
        if changed:
            calls += 1
            boxes = [r for r in ocr_text.read(crop, min_score=0.6) if keep_box(r, crop.shape[0], line_hf * h, w)]
            last_text = ocr_text.join(boxes)
            last_score = float(np.mean([r["score"] for r in boxes])) if boxes else 0.0
            last_small = small
        rows.append((t, last_text, last_score))
        # Scene changes: keep a key frame and read text elsewhere on screen (title cards, slides).
        thumb = frame[::max(1, h // 36), ::max(1, w // 64)].mean(axis=2)
        diff = 999.0 if last_thumb is None else float(np.abs(thumb - last_thumb).mean())
        if diff > 8 and t - last_scene_t >= 0.9:
            last_scene_t = t
            calls += 1
            masked = frame.copy()
            masked[top:bottom] = 0
            boxes = [r for r in ocr_text.read(masked, min_score=0.85) if meaningful(r["text"])]
            scene_reads += 1
            for key in {norm(r["text"]) for r in boxes}:
                box_counts[key] = box_counts.get(key, 0) + 1
            text = ocr_text.join(boxes)
            if text and not similar(text, last_screen):
                screen.append({"t": t, "text": text, "boxes": boxes})
            last_screen = text or last_screen
            if diff > 14 and t - last_key_t >= 2.0:
                keyframes.append((t, frame.copy()))
                last_key_t = t
            last_thumb = thumb
        if not uniform or t - uniform[-1][0] >= uniform_step:
            uniform.append((t, frame.copy()))
        if len(keyframes) > 400:
            keyframes = keyframes[::2]
        if progress and frames % int(fps * 30) == 0:
            progress(t, duration)
    if len(keyframes) < 8:     # static videos: add evenly spaced frames so the model still sees the whole video
        keyframes = sorted(keyframes + [u for u in uniform if all(abs(u[0] - k[0]) > uniform_step / 2 for k in keyframes)],
                           key=lambda k: k[0])
    # Words that keep reappearing across scenes (logos, channel names) are overlays, not content.
    overlay = {k for k, c in box_counts.items() if c >= 3 and c >= 0.15 * scene_reads}
    cleaned = []
    for s in screen:
        boxes = [r for r in s.pop("boxes") if norm(r["text"]) not in overlay]
        text = ocr_text.join(boxes)
        if text and meaningful(text) and not (cleaned and similar(text, cleaned[-1]["text"])):
            cleaned.append({"t": s["t"], "text": text})
    screen = cleaned
    stats = {"frames_sampled": frames, "ocr_calls": calls, "seconds": round(time.time() - started, 1)}
    return rows, keyframes, screen, stats


def build_segments(rows, fps, duration):
    step = 1.0 / fps
    segments, cur = [], None
    for t, text, score in rows:
        if text and cur and similar(text, cur["variants"][-1][0]):
            cur["end"] = t + step / 2
            cur["variants"].append((text, score))
            continue
        if cur:
            segments.append(cur)
            cur = None
        if text:
            cur = {"start": t - step / 2, "end": t + step / 2, "variants": [(text, score)]}
    if cur:
        segments.append(cur)
    out = []
    for s in segments:
        counts = {}
        for text, score in s["variants"]:
            c = counts.setdefault(text, [0, 0.0])
            c[0] += 1
            c[1] = max(c[1], score)
        text, (count, score) = max(counts.items(), key=lambda kv: (kv[1][0], kv[1][1], len(kv[0])))
        if len(s["variants"]) == 1 and score < 0.85:
            continue
        if not meaningful(text) and not (CJK.search(text) and len(s["variants"]) >= 2):
            continue
        out.append({"start": round(max(0, s["start"]), 2), "end": round(s["end"], 2), "text": text,
                    "score": round(score, 3), "frames": len(s["variants"])})
    # Remove persistent overlays (channel name, fixed captions) that sit on screen most of the video.
    total = {}
    for s in out:
        total[norm(s["text"])] = total.get(norm(s["text"]), 0) + s["end"] - s["start"]
    limit = max(30.0, 0.35 * (duration or 0))
    out = [s for s in out if total[norm(s["text"])] < limit]
    # Merge an identical line split by a one-frame flicker.
    merged = []
    for s in out:
        if merged and similar(s["text"], merged[-1]["text"]) and s["start"] - merged[-1]["end"] <= 2 * step:
            merged[-1]["end"] = s["end"]
            if len(s["text"]) > len(merged[-1]["text"]) and s["score"] >= merged[-1]["score"] - 0.05:
                merged[-1]["text"] = s["text"]
            continue
        merged.append(s)
    return merged


# ---------------------------------------------------------------- key frames and on-screen text

def pick_keyframes(keyframes, item_dir, limit=16):
    if not keyframes:
        return []
    if len(keyframes) > limit:
        idx = sorted({round(i * (len(keyframes) - 1) / (limit - 1)) for i in range(limit)})
        keyframes = [keyframes[i] for i in idx]
    from PIL import Image
    folder = Path(item_dir) / "keyframes"
    folder.mkdir(exist_ok=True)
    saved = []
    for t, frame in keyframes:
        path = folder / f"key-{int(t * 1000):09d}ms.jpg"
        Image.fromarray(frame).save(path, quality=88)
        saved.append({"path": str(path), "t": t, "label": common.stamp(t)})
    return saved


def close_text(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 3 and short in long_:
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.6


def covered(start, end, segments):
    span = max(0.3, end - start)
    hit = sum(max(0.0, min(end, s["end"]) - max(start, s["start"])) for s in segments)
    return hit / span


# ---------------------------------------------------------------- notepad file

def notice_text(uploader):
    who = f"原博主（{uploader}）" if uploader else "原博主"
    return (f"本文件内容摘录自上述视频，仅可用于个人学习，不可转发或用于商业用途。"
            f"如有相关需求，请联系{who}获得许可。")


SOURCE_LABEL = {"platform": "B站平台字幕（CC 字幕）",
                "ocr": "视频画面内嵌字幕（本地文字识别，每秒 {fps:g} 帧）",
                "asr": "原声语音识别（本地 Whisper 模型，机器转写）",
                "none": "未取得可用文字"}


def write_notes(path, meta, url, duration, source, fps, lines, extra_notes):
    upload = meta.get("upload_date") or ""
    if re.fullmatch(r"\d{8}", upload):
        upload = f"{upload[:4]}-{upload[4:6]}-{upload[6:]}"
    head = [
        f"标题：{meta.get('title') or ''}",
        f"UP主：{meta.get('uploader') or '未知'}",
        f"链接：{url or meta.get('webpage_url') or '（本地视频）'}",
        f"时长：{common.stamp(duration) if duration else '未知'}" + (f"    发布日期：{upload}" if upload else ""),
        f"全文来源：{SOURCE_LABEL[source].format(fps=fps)}",
        f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "【版权提示】",
        notice_text(meta.get("uploader")),
        "",
        "【内容总结】",
        SUMMARY_PLACEHOLDER,
        "",
        "【全文】",
    ]
    body = [f"[{common.stamp(l['start'])}] {l['text']}" for l in lines] or ["（没有取得可用的字幕或语音文字。）"]
    tail = ["", "【说明】"] + [f"· {n}" for n in extra_notes] if extra_notes else []
    Path(path).write_text("\n".join(head + body + tail) + "\n", encoding="utf-8-sig")


# ---------------------------------------------------------------- orchestration

def run(item_dir, media, meta, url, platform_subs, args, log=print):
    item_dir = Path(item_dir)
    result = {"mode": "summary", "stages": {}}
    stages = result["stages"]
    info = common.probe(media) if media else {"duration_seconds": meta.get("duration"), "has_video": False, "has_audio": False}
    duration = info.get("duration_seconds") or meta.get("duration")
    fps = float(args.fps) if args.fps else default_fps(duration)
    result.update(duration_seconds=duration, sample_fps=fps, media_info=info)

    cc = []
    for f in platform_subs or []:
        cc = common.parse_subtitle_file(f)
        if cc:
            result["platform_subtitle_file"] = str(f)
            break
    stages["platform_subtitles"] = {"status": "complete" if cc else "unavailable", "lines": len(cc)}

    segments, keyframes, screen, band = [], [], [], None
    if media and info.get("has_video"):
        if not ocr_text.available():
            stages["ocr"] = {"status": "unavailable", "reason": "rapidocr is not installed (pip install rapidocr)."}
        else:
            log(f"Detecting the subtitle area ({common.stamp(duration or 0)} video)...")
            band = detect_band(media, duration, args.width)
            log(f"Reading on-screen subtitles at {fps:g} frames per second...")
            rows, raw_keys, screen, stats = ocr_pass(media, fps, args.width, band, duration,
                                                     progress=lambda t, d: log(f"  {common.stamp(t)} / {common.stamp(d or 0)}"))
            segments = build_segments(rows, fps, duration)
            common.write_json(item_dir / "ocr-subtitles.json", {"band": band, "fps": fps, "segments": segments,
                                                                "screen_text": screen, **stats})
            stages["ocr"] = {"status": "complete", "band": band, "segments": len(segments), "screen_text": len(screen),
                             **stats, "path": str(item_dir / "ocr-subtitles.json")}
            keyframes = pick_keyframes(raw_keys, item_dir)
    else:
        stages["ocr"] = {"status": "unavailable", "reason": "No video stream."}

    speech = None
    if media and info.get("has_audio") and not args.no_asr:
        log("Transcribing the original audio locally...")
        try:
            status, speech = common.transcribe(media, item_dir, language=args.speech_language)
        except Exception as error:  # keep going with what we have
            status = {"status": "failed", "error": str(error)[-1500:]}
        stages["speech"] = status
    else:
        stages["speech"] = {"status": "not_requested" if args.no_asr else "unavailable"}
    asr = [{"start": s["start"], "end": s["end"], "text": s["text"]} for s in (speech or {}).get("segments", [])]

    ocr_total = sum(s["end"] - s["start"] for s in segments)
    speech_total = sum(s["end"] - s["start"] for s in asr)
    notes = []
    if cc:
        source, primary = "platform", cc
    elif len(segments) >= 3 and (speech_total == 0 or ocr_total >= 0.45 * speech_total):
        source, primary = "ocr", segments
    elif asr:
        source, primary = "asr", asr
    elif segments:
        source, primary = "ocr", segments
    else:
        source, primary = "none", []
    lines = [{"start": r["start"], "text": r["text"]} for r in primary]

    def near(text, t, pool, window=6.0):
        return any(abs(p["start"] - t) <= window and close_text(text, p["text"]) for p in pool)

    added_screen = [s for s in screen if not near(s["text"], s["t"], lines)]
    lines += [{"start": s["t"], "text": f"〔画面文字〕{s['text']}"} for s in added_screen]
    added_asr = []
    if source in ("platform", "ocr"):
        for s in asr:   # spoken passages with no subtitle on screen
            if len(norm(s["text"])) >= 4 and covered(s["start"], s["end"], primary) < 0.4 and not near(s["text"], s["start"], lines):
                added_asr.append(s)
        lines += [{"start": s["start"], "text": f"〔语音识别〕{s['text']}"} for s in added_asr]
    lines.sort(key=lambda l: l["start"])
    if source == "ocr":
        notes.append("字幕由本地文字识别从画面中读出，个别字可能识别错误；时间戳为字幕出现的大致时刻。")
    if source == "asr":
        notes.append("视频没有检测到稳定的内嵌字幕，全文主要来自原声的机器转写，可能有同音字或专有名词错误。")
    if added_screen:
        notes.append(f"标注〔画面文字〕的 {len(added_screen)} 处是字幕区以外的画面文字（标题卡、板书、幻灯片等）。")
    if added_asr:
        notes.append(f"标注〔语音识别〕的 {len(added_asr)} 段原声没有对应字幕，由本地语音识别补入，可能有错字。")
    if band is None and stages.get("ocr", {}).get("status") == "complete":
        notes.append("没有找到固定的字幕区域，字幕识别只检查了画面下方 30%。")

    title = common.safe_filename(meta.get("title") or Path(str(media)).stem)
    notes_path = item_dir / f"{title}-全文.txt"
    write_notes(notes_path, meta, url, duration, source, fps, lines, notes)
    sheets = common.contact_sheets(keyframes, item_dir / "sheets", per_sheet=16, prefix="keyframes")
    result.update(text_source=source, notes_path=str(notes_path), line_count=len(lines),
                  screen_text_added=len(added_screen), speech_lines_added=len(added_asr),
                  summary_placeholder=SUMMARY_PLACEHOLDER, copyright_notice=notice_text(meta.get("uploader")),
                  keyframes=keyframes, keyframe_sheets=sheets,
                  ocr_seconds=round(ocr_total, 1), speech_seconds=round(speech_total, 1))
    return result
