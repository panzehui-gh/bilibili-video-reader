"""Local OCR (RapidOCR / PP-OCR, models bundled in the wheel) tuned for video frames."""
from __future__ import annotations

import logging

_ENGINE = None


def available():
    try:
        import rapidocr  # noqa: F401
        return True
    except ImportError:
        return False


def engine():
    global _ENGINE
    if _ENGINE is None:
        logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        from rapidocr import RapidOCR
        # limit_type "max" keeps thin subtitle strips at native size; the default upscales them ~4x and is 10x slower.
        _ENGINE = RapidOCR(params={"Global.log_level": "error", "Det.limit_type": "max", "Det.limit_side_len": 960})
    return _ENGINE


def read(image, min_score=0.5):
    """OCR an RGB array. Returns [{'text','score','x1','y1','x2','y2'}] sorted top-to-bottom, left-to-right."""
    result = engine()(image, use_cls=False)
    rows = []
    if result is None or result.boxes is None or not result.txts:
        return rows
    for box, text, score in zip(result.boxes, result.txts, result.scores):
        text = (text or "").strip()
        if not text or score < min_score:
            continue
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        rows.append({"text": text, "score": float(score), "x1": float(min(xs)), "y1": float(min(ys)),
                     "x2": float(max(xs)), "y2": float(max(ys))})
    rows.sort(key=lambda r: (round(r["y1"] / 12), r["x1"]))
    return rows


def _cjk(ch):
    return "぀" <= ch <= "ヿ" or "㐀" <= ch <= "鿿" or "가" <= ch <= "힯" or ch in "，。！？、：；“”（）"


def join(rows):
    """Join boxes into text: boxes on one visual line are concatenated (no space between CJK), lines get a space."""
    lines = []
    for r in sorted(rows, key=lambda r: (r["y1"] + r["y2"]) / 2):
        cy = (r["y1"] + r["y2"]) / 2
        if lines and abs(cy - lines[-1]["cy"]) < 0.5 * (r["y2"] - r["y1"]):
            lines[-1]["boxes"].append(r)
        else:
            lines.append({"cy": cy, "boxes": [r]})
    out = []
    for line in lines:
        text = ""
        for r in sorted(line["boxes"], key=lambda r: r["x1"]):
            if text and not (_cjk(text[-1]) and _cjk(r["text"][0])):
                text += " "
            text += r["text"]
        out.append(text)
    return " ".join(out)
