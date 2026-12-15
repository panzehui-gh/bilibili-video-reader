"""临摹模式: dense frame extraction (default 12 fps) for studying painting or photography videos.

Produces
  frames/       every sampled frame (near-duplicates dropped unless --keep-duplicates)
  sheets/       contact sheets, 12 frames each, timestamps on every cell; the model views these in order
  stages/       (art) full-size frames at 10/30/50/70/90 % completion and the final piece
  palette.png   (art) colour swatches per stage
  analysis.md   measured facts in Chinese: shots, camera motion, exposure, colour, palette, values
"""
from __future__ import annotations

import math
import re
import time
from pathlib import Path

import numpy as np

import common


# ---------------------------------------------------------------- frame extraction and sheets

def extract_frames(media, out_dir, fps, width, keep_duplicates):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    info = common.probe(media)
    width = min(int(width), int(info["width"] or width)) // 2 * 2
    chain = [f"fps={fps}"]
    if not keep_duplicates:
        chain.append("mpdecimate")
    chain.append(f"scale={width}:-2:flags=lanczos")
    common.run([common.require_tool("ffmpeg"), "-v", "error", "-nostdin", "-y", "-i", media, "-an",
                "-vf", ",".join(chain), "-fps_mode", "passthrough", "-frame_pts", "1", "-q:v", "3",
                str(out_dir / "f-%08d.jpg")])
    frames = []
    for path in sorted(out_dir.glob("f-*.jpg")):
        n = int(re.search(r"(\d+)", path.stem)[1])
        frames.append({"path": str(path), "t": n / fps, "index": n})
    frames.sort(key=lambda f: f["t"])
    return frames, int(math.ceil((info["duration_seconds"] or 0) * fps))


# ---------------------------------------------------------------- per-frame measurements

def tone_color(rgb):
    """Exposure and colour facts for one RGB uint8 frame."""
    import cv2
    f = rgb.astype(np.float32) / 255.0
    y = 0.2126 * f[..., 0] + 0.7152 * f[..., 1] + 0.0722 * f[..., 2]
    p = np.percentile(y, [1, 5, 25, 50, 75, 95, 99])
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    sat = hsv[..., 1].astype(np.float32) / 255.0
    lab = cv2.cvtColor(f, cv2.COLOR_RGB2LAB)
    a, b = lab[..., 1], lab[..., 2]
    shadows, lights = y <= p[2], y >= p[4]
    rg = f[..., 0] - f[..., 1]
    yb = 0.5 * (f[..., 0] + f[..., 1]) - f[..., 2]
    colorfulness = math.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * math.sqrt(rg.mean() ** 2 + yb.mean() ** 2)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    return {
        "luma_mean": float(y.mean()), "black_point": float(p[0]), "p5": float(p[1]), "median": float(p[3]),
        "p95": float(p[5]), "white_point": float(p[6]), "contrast": float(p[5] - p[1]),
        "shadows_share": float((y < 0.15).mean()), "highlights_share": float((y > 0.85).mean()),
        "clipped_black": float((y < 0.02).mean()), "clipped_white": float((y > 0.98).mean()),
        "saturation_mean": float(sat.mean()), "saturation_p90": float(np.percentile(sat, 90)),
        "colorfulness": float(colorfulness),
        "warmth_b": float(b.mean()), "tint_a": float(a.mean()),
        "shadow_ab": [float(a[shadows].mean()), float(b[shadows].mean())] if shadows.any() else [0.0, 0.0],
        "light_ab": [float(a[lights].mean()), float(b[lights].mean())] if lights.any() else [0.0, 0.0],
        "sharpness": float(cv2.Laplacian(gray, cv2.CV_32F).var()),
        "edge_density": float((cv2.Canny(gray, 80, 160) > 0).mean()),
    }


def global_motion(prev_gray, gray):
    """Similarity transform between consecutive frames: (dx, dy) in px, scale, rotation in degrees."""
    import cv2
    pts = cv2.goodFeaturesToTrack(prev_gray, maxCorners=300, qualityLevel=0.01, minDistance=8)
    if pts is None or len(pts) < 12:
        return None
    nxt, status, _ = cv2.calcOpticalFlowPyrLK(prev_gray, gray, pts, None, winSize=(21, 21), maxLevel=3)
    good = status.reshape(-1) == 1
    if good.sum() < 12:
        return None
    m, inliers = cv2.estimateAffinePartial2D(pts[good], nxt[good], method=cv2.RANSAC, ransacReprojThreshold=2.0)
    if m is None or inliers is None or inliers.sum() < 10:
        return None
    scale = math.hypot(m[0, 0], m[1, 0])
    h, w = gray.shape
    # Translation of the frame centre (removes the shift caused by scaling about the origin).
    cx, cy = w / 2, h / 2
    dx = m[0, 0] * cx + m[0, 1] * cy + m[0, 2] - cx
    dy = m[1, 0] * cx + m[1, 1] * cy + m[1, 2] - cy
    return {"dx": float(dx), "dy": float(dy), "scale": float(scale),
            "rot": float(math.degrees(math.atan2(m[1, 0], m[0, 0]))), "inlier_ratio": float(inliers.mean())}


def hist_feature(rgb):
    import cv2
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    h = cv2.calcHist([hsv], [0, 1, 2], None, [12, 4, 4], [0, 180, 0, 256, 0, 256])
    return cv2.normalize(h, h).flatten()


# ---------------------------------------------------------------- photography / cinematography

def analyse_photo(media, duration, log):
    import cv2
    fps = 8.0
    samples, prev_gray, prev_struct = [], None, None
    for t, frame in common.frame_stream(media, fps, 480):
        gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
        tiny = cv2.resize(gray, (64, 36), interpolation=cv2.INTER_AREA).astype(np.float32)
        struct = (tiny - tiny.mean()) / (tiny.std() + 1e-3)
        # 1 - correlation of the normalised thumbnails: high at cuts, low during fades and camera moves.
        change = 0.0 if prev_struct is None else float(1 - (prev_struct * struct).mean())
        motion = global_motion(prev_gray, gray) if prev_gray is not None and change < 0.4 else None
        row = {"t": t, "change": change, "motion": motion}
        if len(samples) % 2 == 0:
            row["tone"] = tone_color(frame)
        samples.append(row)
        prev_gray, prev_struct = gray, struct
    if not samples:
        return None
    cuts = [0]
    change = np.array([s["change"] for s in samples])
    for i in range(1, len(samples)):
        local = np.median(change[max(0, i - 8):i + 8])
        if change[i] > 0.4 and change[i] > 4 * local and samples[i]["t"] - samples[cuts[-1]]["t"] >= 0.4:
            cuts.append(i)
    shots = []
    width = 480.0
    for k, start in enumerate(cuts):
        end = cuts[k + 1] if k + 1 < len(cuts) else len(samples)
        rows = samples[start:end]
        t0, t1 = rows[0]["t"] - 0.5 / fps, rows[-1]["t"] + 0.5 / fps
        moves = [r["motion"] for r in rows if r["motion"]]
        shot = {"index": k + 1, "start": round(max(0, t0), 2), "end": round(t1, 2), "duration": round(t1 - t0, 2)}
        if moves:
            dx = np.array([m["dx"] for m in moves]) / width
            dy = np.array([m["dy"] for m in moves]) / width
            ls = np.log([m["scale"] for m in moves])
            rot = np.array([m["rot"] for m in moves])
            inlier = float(np.mean([m["inlier_ratio"] for m in moves]))
            jitter = 0.0
            if len(dx) >= 5:
                kernel = np.ones(5) / 5
                jitter = float(np.hypot(dx - np.convolve(dx, kernel, "same"), dy - np.convolve(dy, kernel, "same"))[2:-2].std()) if len(dx) > 5 else 0.0
            # Medians resist a subject moving inside the frame; the camera moves every frame by a similar amount.
            shot.update(pan_x=float(np.median(dx) * fps), pan_y=float(np.median(dy) * fps), zoom=float(np.median(ls) * fps),
                        roll=float(np.median(rot) * fps), jitter=jitter, motion_samples=len(moves), inlier_ratio=inlier)
            shot["camera"] = classify_motion(shot) if len(moves) >= 4 else "镜头太短，无法判断"
            if len(moves) >= 4 and inlier < 0.6:
                shot["camera"] += "（画面内主体动作较多，判断不确定）"
        else:
            shot["camera"] = "无法估计（画面纹理太少或变化太大）"
        tones = [r["tone"] for r in rows if "tone" in r]
        if tones:
            shot["tone"] = {k2: float(np.mean([tn[k2] for tn in tones], axis=0)) if not isinstance(tones[0][k2], list)
                            else [float(v) for v in np.mean([tn[k2] for tn in tones], axis=0)] for k2 in tones[0]}
        shots.append(shot)
    all_tone = [r["tone"] for r in samples if "tone" in r]
    overall = {k: float(np.mean([tn[k] for tn in all_tone])) for k in all_tone[0] if not isinstance(all_tone[0][k], list)}
    overall["shadow_ab"] = [float(v) for v in np.mean([tn["shadow_ab"] for tn in all_tone], axis=0)]
    overall["light_ab"] = [float(v) for v in np.mean([tn["light_ab"] for tn in all_tone], axis=0)]
    lengths = [s["duration"] for s in shots]
    return {"analysis_fps": fps, "shots": shots, "overall": overall,
            "shot_count": len(shots), "average_shot_seconds": float(np.mean(lengths)) if lengths else None}


def classify_motion(s):
    """Describe the camera move from per-second rates (fractions of frame width, log-scale, degrees)."""
    def grade(value, slow, normal):
        v = abs(value)
        return None if v < slow else ("缓慢" if v < normal else "")
    parts = []
    g = grade(s["zoom"], 0.012, 0.04)
    if g is not None:
        parts.append(f"{g}{'推近' if s['zoom'] > 0 else '拉远'}（每秒{'放大' if s['zoom'] > 0 else '缩小'} {abs(s['zoom']) * 100:.1f}%）")
    g = grade(s["pan_x"], 0.006, 0.025)
    if g is not None:   # content drifting left means the camera turns or travels right
        parts.append(f"{g}{'向右' if s['pan_x'] < 0 else '向左'}摇/移（每秒 {abs(s['pan_x']) * 100:.1f}% 画宽）")
    g = grade(s["pan_y"], 0.006, 0.025)
    if g is not None:
        parts.append(f"{g}{'向下' if s['pan_y'] < 0 else '向上'}摇/移（每秒 {abs(s['pan_y']) * 100:.1f}% 画宽）")
    if abs(s["roll"]) > 1.5:
        parts.append(f"画面旋转（每秒 {abs(s['roll']):.1f}°，可能是横滚，也可能是环绕拍摄造成的透视变化）")
    if s.get("jitter", 0) > 0.003:
        parts.append("手持晃动感")
    return "、".join(parts) if parts else "固定镜头"


# ---------------------------------------------------------------- painting

def canvas_box(frames_small):
    """Bounding box of pixels that change during the video (the canvas), ignoring static software UI."""
    stack = np.stack([f.mean(axis=2) for f in frames_small]).astype(np.float32)
    std = stack.std(axis=0)
    mask = std > 6
    if mask.mean() < 0.01:
        return None
    rows, cols = np.where(mask.any(axis=1))[0], np.where(mask.any(axis=0))[0]
    # Trim sparse margins (cursor wandering over the UI): keep rows/cols where >=3% of pixels change.
    rows = np.where(mask.mean(axis=1) > 0.03)[0]
    cols = np.where(mask.mean(axis=0) > 0.03)[0]
    if len(rows) < 5 or len(cols) < 5:
        return None
    h, w = mask.shape
    box = (cols[0] / w, rows[0] / h, (cols[-1] + 1) / w, (rows[-1] + 1) / h)
    area = (box[2] - box[0]) * (box[3] - box[1])
    return None if area > 0.9 else box


def palette(rgb, k=8):
    import cv2
    px = rgb.reshape(-1, 3)
    if len(px) > 60000:
        px = px[np.random.default_rng(0).choice(len(px), 60000, replace=False)]
    lab = cv2.cvtColor(px.reshape(-1, 1, 3), cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
    _, labels, centers = cv2.kmeans(lab, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.reshape(-1), minlength=k) / len(labels)
    rgbc = cv2.cvtColor(centers.astype(np.uint8).reshape(-1, 1, 3), cv2.COLOR_LAB2RGB).reshape(-1, 3)
    out = []
    for i in np.argsort(-counts):
        r, g, b = (int(v) for v in rgbc[i])
        h, s, v = cv2.cvtColor(np.uint8([[[r, g, b]]]), cv2.COLOR_RGB2HSV)[0, 0]
        out.append({"hex": f"#{r:02X}{g:02X}{b:02X}", "share": float(counts[i]),
                    "hsb": [int(h) * 2, int(round(s / 2.55)), int(round(v / 2.55))]})
    return out


def art_profile(rgb):
    import cv2
    tone = tone_color(rgb)
    f = rgb.astype(np.float32) / 255.0
    y = 0.2126 * f[..., 0] + 0.7152 * f[..., 1] + 0.0722 * f[..., 2]
    bands = np.histogram(y, bins=[0, .2, .4, .6, .8, 1.0001])[0] / y.size
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    hue = hsv[..., 0].astype(np.float32) * 2
    weight = (hsv[..., 1].astype(np.float32) / 255) * (hsv[..., 2].astype(np.float32) / 255)
    hue_hist = np.histogram(hue, bins=12, range=(0, 360), weights=weight)[0]
    hue_hist = hue_hist / hue_hist.sum() if hue_hist.sum() > 0 else hue_hist
    warm = float(weight[(hue < 75) | (hue >= 330)].sum() / max(weight.sum(), 1e-6))
    return {"tone": tone, "value_bands": [float(v) for v in bands],
            "notan_dark_share": float((y < y.mean()).mean()),
            "hue_hist": [float(v) for v in hue_hist], "warm_share": warm, "palette": palette(rgb)}


def analyse_art(media, duration, item_dir, frame_width, log):
    from PIL import Image
    small = [(t, f) for t, f in common.frame_stream(media, max(0.5, min(4.0, 240 / max(duration or 60, 1))), 320)]
    if not small:
        return None
    box = canvas_box([f for _, f in small])
    def crop(img):
        if not box:
            return img
        h, w = img.shape[:2]
        return img[int(box[1] * h):int(box[3] * h), int(box[0] * w):int(box[2] * w)]
    # Progress towards the final picture, measured against the last fully painted frame.
    final_idx = len(small) - 1
    tail = [i for i, (t, _) in enumerate(small) if t >= 0.85 * (duration or small[-1][0])]
    if len(tail) > 2:
        # Outros/credits differ from the painting; choose the tail frame most similar to its predecessor run.
        final_idx = min(tail, key=lambda i: np.abs(crop(small[i][1]).astype(np.int16) - crop(small[max(0, i - 2)][1]).astype(np.int16)).mean())
    final_small = crop(small[final_idx][1]).astype(np.int16)
    dist = np.array([np.abs(crop(f).astype(np.int16) - final_small).mean() for _, f in small])
    # Normalise by the most different frame before the final one (videos often open with the finished piece).
    start = max(float(dist[:final_idx + 1].max()), 1e-6)
    completion = np.clip(1 - dist / start, 0, 1)
    if len(completion) >= 3:
        padded = np.pad(completion, 1, mode="edge")
        completion = np.median(np.stack([padded[:-2], padded[1:-1], padded[2:]]), axis=0)
    stage_dir = Path(item_dir) / "stages"
    stage_dir.mkdir(exist_ok=True)
    stages = []
    for target in (0.1, 0.3, 0.5, 0.7, 0.9, None):
        if target is None:
            i = final_idx
        else:
            # Last time the picture was still below the target: robust to an intro that shows the result first.
            below = np.where(completion[:final_idx + 1] < target)[0]
            i = min(final_idx, int(below[-1]) + 1) if len(below) else 0
        t = small[i][0]
        if stages and abs(stages[-1]["t"] - t) < 0.5:
            continue
        name = "final" if target is None else f"{int(target * 100):02d}"
        path = stage_dir / f"stage-{name}-{int(t * 1000):09d}ms.jpg"
        common.run([common.require_tool("ffmpeg"), "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", media,
                    "-frames:v", "1", "-vf", f"scale={frame_width}:-2", "-q:v", "2", path])
        with Image.open(path) as im:
            arr = np.array(im.convert("RGB"))
        prof = art_profile(crop(arr))
        stages.append({"label": "完成稿" if target is None else f"约 {int(target * 100)}% 完成", "t": t,
                       "time": common.stamp(t), "path": str(path), **prof})
    swatch = Path(item_dir) / "palette.png"
    draw_palettes(stages, swatch)
    timeline = [{"t": round(t, 2), "completion": round(float(c), 3)} for (t, _), c in zip(small, completion)]
    return {"canvas_box": box, "final_time": common.stamp(small[final_idx][0]), "stages": stages,
            "palette_image": str(swatch), "progress": timeline[::max(1, len(timeline) // 60)]}


def draw_palettes(stages, path):
    from PIL import Image, ImageDraw, ImageFont
    sw, rowh, labelw = 120, 70, 170
    img = Image.new("RGB", (labelw + sw * 8, rowh * len(stages)), (250, 250, 250))
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.load_default(size=15)
    except TypeError:
        font = ImageFont.load_default()
    for r, st in enumerate(stages):
        y = r * rowh
        d.text((8, y + 26), f"{st['time']}  ({'final' if st['label'] == '完成稿' else st['label'].split()[1]})", fill=(30, 30, 30), font=font)
        x = labelw
        for c in st["palette"]:
            w = max(18, int(sw * 8 * c["share"]))
            rgb = tuple(int(c["hex"][i:i + 2], 16) for i in (1, 3, 5))
            d.rectangle([x, y + 4, x + w, y + rowh - 22], fill=rgb)
            if w >= 70:
                d.text((x + 4, y + rowh - 19), c["hex"], fill=(40, 40, 40), font=font)
            x += w
    img.save(path)


# ---------------------------------------------------------------- report

def pct(v):
    return f"{v * 100:.0f}%"


def describe_ab(ab):
    a, b = ab
    parts = []
    if b > 4:
        parts.append("偏暖/黄")
    elif b < -4:
        parts.append("偏冷/蓝")
    if a > 4:
        parts.append("偏品红")
    elif a < -4:
        parts.append("偏绿/青")
    return "、".join(parts) or "接近中性"


def tone_lines(tn):
    return [f"- 平均亮度 {pct(tn['luma_mean'])}，中间调 {pct(tn['median'])}；黑点 {pct(tn['black_point'])}、白点 {pct(tn['white_point'])}"
            f"（黑点高于 5% 通常是“抬黑/哑光”效果）",
            f"- 对比度（亮度 5%–95% 跨度）{pct(tn['contrast'])}；暗部（<15%）占 {pct(tn['shadows_share'])}，"
            f"高光（>85%）占 {pct(tn['highlights_share'])}；死黑 {pct(tn['clipped_black'])}、过曝 {pct(tn['clipped_white'])}",
            f"- 饱和度均值 {pct(tn['saturation_mean'])}（前 10% 像素达 {pct(tn['saturation_p90'])}），色彩丰富度 {tn['colorfulness']:.2f}",
            f"- 整体色偏：{describe_ab((tn['tint_a'], tn['warmth_b']))}（Lab a={tn['tint_a']:+.1f}, b={tn['warmth_b']:+.1f}）；"
            f"暗部 {describe_ab(tn['shadow_ab'])}，亮部 {describe_ab(tn['light_ab'])}",
            f"- 清晰度指标（拉普拉斯方差，只适合同一视频内比较）{tn['sharpness']:.0f}；边缘密度 {pct(tn['edge_density'])}"]


def write_report(path, meta, focus, fps, frames, sheets, photo, art, estimate):
    L = [f"# 临摹模式测量结果：{meta.get('title') or ''}", "",
         f"- 侧重：{'摄影 / 后期（运镜、分镜、调色）' if focus == 'photo' else '美术 / 绘画技法'}",
         f"- 抽帧：每秒 {fps:g} 帧；最多 {estimate} 帧，去掉与前一帧几乎相同的帧后保留 {len(frames)} 帧",
         f"- 拼图：{len(sheets)} 张，每张 12 格，每格左上角是时间戳；看完全部拼图约需 {sum(common.sheet_tokens(sh['width'], sh['height']) for sh in sheets):,} token", "",
         "以下数字由本地程序从画面像素算出，用来佐证肉眼观察；结论仍以实际看图为准。", ""]
    if photo:
        L += ["## 整体曝光与色彩", *tone_lines(photo["overall"]), "",
              f"## 分镜（自动检测到 {photo['shot_count']} 个镜头，平均 {photo['average_shot_seconds']:.1f} 秒）", "",
              "| # | 时间 | 时长 | 运镜（按画面整体位移推断） | 亮度 | 对比 | 饱和 | 色偏 | 暗部/亮部色调 |",
              "|---|---|---|---|---|---|---|---|---|"]
        for s in photo["shots"]:
            tn = s.get("tone")
            if tn:
                cells = [pct(tn["luma_mean"]), pct(tn["contrast"]), pct(tn["saturation_mean"]),
                         describe_ab((tn["tint_a"], tn["warmth_b"])), f"{describe_ab(tn['shadow_ab'])} / {describe_ab(tn['light_ab'])}"]
            else:
                cells = ["-"] * 5
            L.append(f"| {s['index']} | {common.stamp(s['start'])}–{common.stamp(s['end'])} | {s['duration']:.1f}s | {s['camera']} | " + " | ".join(cells) + " |")
        L += ["", "运镜判断依据画面整体位移：摇镜与平移、推镜与变焦在二维画面上很难区分，主体自身运动也会干扰，请结合拼图确认。"]
    if art:
        L += ["## 画布与进度",
              f"- 画布区域（相对整幅画面）：{'整幅画面' if not art['canvas_box'] else ', '.join(f'{v:.2f}' for v in art['canvas_box'])}",
              f"- 判定的完成稿时刻：{art['final_time']}（片尾若是展示或致谢，请看图确认）", "",
              "## 各阶段（stages/ 文件夹里有对应的原尺寸截图，palette.png 是色板）", ""]
        for st in art["stages"]:
            vb = st["value_bands"]
            hues = sorted(range(12), key=lambda i: -st["hue_hist"][i])[:3]
            L += [f"### {st['label']}（{st['time']}）",
                  f"- 明暗分布（暗→亮 5 档）：{' / '.join(pct(v) for v in vb)}；黑白二分时暗面占 {pct(st['notan_dark_share'])}",
                  f"- 主要色相区间：{', '.join(f'{i * 30}°–{i * 30 + 30}°' for i in hues)}；暖色占有色像素 {pct(st['warm_share'])}",
                  "- 色板（按面积）：" + "，".join(f"{c['hex']} {pct(c['share'])} (H{c['hsb'][0]} S{c['hsb'][1]} B{c['hsb'][2]})" for c in st["palette"]),
                  *tone_lines(st["tone"]), ""]
    Path(path).write_text("\n".join(L) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- orchestration

def run(item_dir, media, meta, url, args, log=print):
    item_dir = Path(item_dir)
    fps = float(args.fps or 12)
    info = common.probe(media)
    duration = info["duration_seconds"] or meta.get("duration")
    result = {"mode": "linmo", "focus": args.focus, "fps": fps, "duration_seconds": duration, "media_info": info, "stages": {}}
    stages = result["stages"]
    started = time.time()
    log(f"Extracting frames at {fps:g} per second...")
    frames, estimate = extract_frames(media, item_dir / "frames", fps, args.frame_width, args.keep_duplicates)
    stages["frames"] = {"status": "complete", "kept": len(frames), "max": estimate,
                        "dropped_as_duplicates": max(0, estimate - len(frames)), "seconds": round(time.time() - started, 1)}
    log(f"Kept {len(frames)} of about {estimate} frames; building contact sheets...")
    sheets = common.contact_sheets(frames, item_dir / "sheets", per_sheet=12, prefix="sheet")
    common.write_json(item_dir / "sheets.json", sheets)
    stages["sheets"] = {"status": "complete", "count": len(sheets)}
    tokens = sum(common.sheet_tokens(sh["width"], sh["height"]) for sh in sheets)
    photo = art = None
    log("Measuring the pictures...")
    try:
        if args.focus == "photo":
            photo = analyse_photo(media, duration, log)
        else:
            art = analyse_art(media, duration, item_dir, args.frame_width, log)
        stages["measure"] = {"status": "complete"}
    except Exception as error:
        stages["measure"] = {"status": "failed", "error": f"{type(error).__name__}: {error}"[-1500:]}
    speech = None
    if info.get("has_audio") and not args.no_asr:
        log("Transcribing narration locally (if any)...")
        try:
            status, speech = common.transcribe(media, item_dir, language=args.speech_language)
        except Exception as error:
            status = {"status": "failed", "error": str(error)[-1500:]}
        stages["speech"] = status
    else:
        stages["speech"] = {"status": "not_requested" if args.no_asr else "unavailable"}
    report = item_dir / "analysis.md"
    write_report(report, meta, args.focus, fps, frames, sheets, photo, art, estimate)
    common.write_json(item_dir / "analysis.json", {"photo": photo, "art": art})
    result.update(frame_dir=str(item_dir / "frames"), frame_count=len(frames), sheets=sheets,
                  sheet_count=len(sheets), image_tokens_approx=tokens, analysis_md=str(report),
                  analysis_json=str(item_dir / "analysis.json"),
                  palette_image=art["palette_image"] if art else None,
                  stage_frames=[{"label": s["label"], "time": s["time"], "path": s["path"]} for s in art["stages"]] if art else None,
                  speech_text=(speech or {}).get("text", "")[:4000] or None)
    return result
