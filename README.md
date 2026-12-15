# Bilibili Video Reader

[English](README.md) · [日本語](README.ja.md) · [简体中文](README.zh-CN.md)

An Agent Skill that lets an AI assistant "watch" Bilibili videos. Send the assistant a Bilibili link and it first explains two modes and asks which one you want:

| | Summary mode (摘要模式) | Study mode (临摹模式) |
| --- | --- | --- |
| For | Finding out what a video says | Learning how something was painted or filmed |
| Frame sampling | 4 fps for videos up to 10 minutes, 2 fps for longer ones; all read locally | 12 fps by default, adjustable |
| You get | A complete plain-text transcript file plus a written summary | Timestamped contact sheets reviewed one by one: for paintings, style, proportion, shading, values, colour and details; for photography, camera movement, shot breakdown, grading, contrast, saturation, sharpening and shadows |
| Token use | Low: the assistant reads text and one or two key-frame sheets | High: grows with video length and frame rate. You get an estimate and are asked to confirm before it starts |

After delivering the file, summary mode reminds you that the content is for personal study only and may not be redistributed or used commercially; for anything else, ask the original creator for permission.

## How it works

- **Subtitles**: Bilibili CC subtitles come first. Otherwise local OCR (RapidOCR) reads the subtitles burned into the picture. Title cards and on-screen text outside the subtitle area are read too and marked 〔画面文字〕 (on-screen text).
- **Narration**: a local Whisper model transcribes the original audio. With no subtitles it becomes the transcript. With subtitles it fills in spoken passages that have none, marked 〔语音识别〕 (speech recognition).
- **Study sheets**: frames are sampled at the chosen rate, near-duplicates of the previous frame are dropped, and every 12 frames become one timestamped contact sheet.
- **Picture measurements** (study mode):
  - Photography: automatic shot detection, an estimate of each shot's camera movement and speed, and brightness, contrast, saturation, colour cast, and the separate tint of shadows and highlights.
  - Painting: canvas detection, frames at roughly 10/30/50/70/90% completion plus the finished piece, value distribution, main hues and a palette with hex codes.

Everything runs locally. No cloud model is called and your video is never uploaded.

## What has been verified

- **Windows 11 + Claude Code**: both modes were tested on real videos, including 1-minute and 12-minute subtitled videos, a painting tutorial and a cinematic travel film.
- **macOS / Linux**: the cross-platform setup and launcher are written but have not been run on a real machine yet.
- **Web apps such as claude.ai, ChatGPT and Gemini**: instructions follow each vendor's published Skills upload process but have not been tested. These cloud sandboxes usually cannot download from Bilibili, so download the video yourself and upload it. On chat-only platforms that cannot run programs, the skill falls back to watching a video you upload directly.

## Installation

### The easy way: let your assistant install it

No programming knowledge is needed, and no GitHub, Python or Git account. If Python is missing, the assistant installs it; it will ask several times whether it may run a command, so click "Allow".

In an assistant that supports Agent Skills and can run commands (Claude Code, Codex, Gemini CLI and others), send the prompt for your platform from [docs/install-prompts.en.txt](docs/install-prompts.en.txt). The shortest version:

> Please install a skill for me. I don't know programming, so do every step yourself: download https://github.com/panzehui-gh/bilibili-video-reader/releases/latest/download/bilibili-video-reader.zip and unzip it into your personal skills directory (the zip already contains the bilibili-video-reader folder); if Python 3.11–3.14 is not installed, install Python 3.13 for me; then, in the bilibili-video-reader folder, run scripts/setup_runtime.py with that Python, run scripts/run.py doctor, check that ready is true, and tell me the result in simple words.

### By hand

Requires Python 3.11–3.14. Download `bilibili-video-reader.zip` from [Releases](https://github.com/panzehui-gh/bilibili-video-reader/releases) and unzip it into your skills directory, or use Git:

```text
git clone https://github.com/panzehui-gh/bilibili-video-reader <skills-dir>/bilibili-video-reader
cd <skills-dir>/bilibili-video-reader
python scripts/setup_runtime.py
python scripts/run.py doctor
```

Common skills directories:

| Assistant | Directory |
| --- | --- |
| Claude Code | `~/.claude/skills/` |
| Codex CLI | `~/.codex/skills/` |
| Gemini CLI | `~/.gemini/skills/` |
| Other Agent Skills tools | their own skills directory; many also read `~/.agents/skills/` |

`setup_runtime.py` creates a private Python environment in `runtime/`, installs the packages, and downloads FFmpeg (Windows only) and the speech model, verifying everything against [assets/downloads.json](assets/downloads.json). With `--skip-models` it skips the speech model (about 460 MB); summary mode then reads on-screen subtitles only. On macOS/Linux install FFmpeg first (`brew install ffmpeg` or `apt install ffmpeg`); otherwise `imageio-ffmpeg` is used automatically.

### Web apps (claude.ai, ChatGPT, Gemini)

Nothing to install on your computer: download `bilibili-video-reader.zip` from [Releases](https://github.com/panzehui-gh/bilibili-video-reader/releases) (developers can also build it with `python scripts/package_skill.py`), then upload it on the platform's Skills page. You need to download each video yourself and upload it. Where to upload, the limits and how files are handed back are described in [references/platforms.md](references/platforms.md). On claude.ai, first turn on "Code execution and file creation" in Settings.

## Usage

Just send the assistant a Bilibili link, for example "take a look at this video". You can also name the mode directly ("use summary mode", "use study mode").

To run it yourself:

```text
python scripts/run.py summary  --url "<Bilibili link>" --out-dir ./results
python scripts/run.py estimate --url "<Bilibili link>" --fps 12
python scripts/run.py linmo    --url "<Bilibili link>" --focus art   --fps 12 --out-dir ./results
python scripts/run.py linmo    --url "<Bilibili link>" --focus photo --fps 12 --out-dir ./results
```

| Option | Purpose |
| --- | --- |
| `--source-media <file>` | Process a video you already downloaded, without going online |
| `--fps <number>` | Sampling rate; summary mode defaults to 4 or 2, study mode to 12 |
| `--focus art/photo` | Study mode: painting or photography |
| `--no-asr` | Skip speech recognition for speed |
| `--keep-duplicates` | Study mode: keep frames identical to the previous one |

On Windows you can also use `scripts/run_bilibili.ps1 -Mode summary|linmo -Focus art|photo -Fps 12`. The older evidence mode (including music and sound-effect analysis) is still available: `python scripts/run.py evidence --url ... --mode full`.

Every run writes `summary.json` with the status of each stage and where the outputs are. Fields are described in [references/output-map.md](references/output-map.md); the study-mode checklist is in [references/linmo-mode.md](references/linmo-mode.md).

## Reference timings (Windows laptop, CPU only, including download)

| Video | Mode | Time |
| --- | --- | --- |
| 1 min, burned-in subtitles | Summary (4 fps) | about 25 s |
| 12 min, burned-in subtitles | Summary (2 fps) | about 4 min |
| 2 min 24 s, painting | Study · art (12 fps, 1,221 frames kept, 102 sheets) | about 50 s |
| 1 min 51 s, travel film | Study · photo (12 fps, 1,292 frames kept, 108 sheets) | about 30 s |

These are local processing times. In study mode most of the token cost comes from the assistant viewing the sheets: about 1,500 tokens each, so 100 sheets cost about 150,000 tokens.

## Limits

- OCR and speech recognition are machine output and can contain wrong characters. On-screen subtitles are the better source for names and terms.
- Camera movement and painting progress are estimated from pixels and are only a guide; the assistant's own reading of the images comes first.
- Videos that need login, membership or a particular region are not bypassed, and browser cookies are never read. Download such a video yourself and use `--source-media`.
- When Bilibili changes its API, downloads can fail with 403/412. Update yt-dlp first; see [references/local-runtime.md](references/local-runtime.md).
- Respect the creators: summaries and transcripts are for personal study; credit the reference when you publish a study or a recreation.

## Attribution and licensing

This project builds on [yichen11818/bilibili-video-reader](https://github.com/yichen11818/bilibili-video-reader). Summary mode, study mode, the local audiovisual pipeline, cross-platform setup and multilingual documentation are maintained by **PAN ZEHUI**.

The upstream repository did not provide a `LICENSE` file when reviewed, so this repository does not assign a blanket MIT license to that upstream material. Third-party tools and model weights retain their respective licenses; see [SOURCE_NOTICES.md](SOURCE_NOTICES.md). Runtime downloads are not redistributed here.
