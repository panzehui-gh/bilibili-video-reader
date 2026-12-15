# 运行环境

## 安装（Windows / macOS / Linux）

需要 Python 3.11–3.14，且能访问 PyPI 和 Hugging Face。在 skill 目录下运行：

```text
python scripts/setup_runtime.py            # 创建 runtime/venv，安装依赖，下载模型
python scripts/run.py doctor               # 检查是否就绪
```

- `--skip-models`：不下载 Whisper 语音模型（约 460 MB）和 YAMNet。这样摘要模式只识别画面字幕和画面文字，临摹模式不受影响。
- `--no-venv`：直接装进当前 Python，适合 claude.ai、ChatGPT 等云端沙盒。
- `--python <解释器>`：指定用哪个 Python 创建 venv。不要用 Windows 应用商店的 `python` 占位入口。

Windows 会下载并校验固定版本的 FFmpeg（Gyan 构建）。macOS/Linux 优先用系统 FFmpeg（例如 `brew install ffmpeg`、`apt install ffmpeg`）；没有的话，用 `imageio-ffmpeg` 自带的 ffmpeg，这时没有 ffprobe，程序会改为解析 ffmpeg 的输出。

所有下载地址和 SHA-256 记录在 `assets/downloads.json`。如果校验失败，先核对上游文件再更新清单，不能跳过校验。

## 目录

| 路径 | 内容 |
| --- | --- |
| `runtime/venv/` | 专用 Python 环境（Windows：`Scripts/python.exe`，其他：`bin/python`） |
| `runtime/ffmpeg/` | Windows 的 ffmpeg/ffprobe |
| `runtime/models/whisper-small/` | 本地多语言语音识别模型 |
| `runtime/yamnet/` | 声音事件分类（只有旧的证据模式用到） |
| `runtime-info.json` | 安装时间、平台、各组件版本和来源 |

文字识别用 RapidOCR（PP-OCR 模型已打包在 wheel 里，不需要另外下载）。画面测量用 OpenCV 和 NumPy，拼图用 Pillow。

## 依赖文件

- `scripts/requirements.txt`：各平台通用的版本范围。
- `scripts/requirements-local.txt`：在 Windows x64 / Python 3.14 上验证过的精确版本。Windows 安装时优先使用；失败时退回 `requirements.txt`。

## 常见问题

- **下载报 403、412 或 567**：B 站改了接口或在限流。先升级 yt-dlp（`runtime/venv` 里 `python -m pip install -U yt-dlp`），过几分钟再试。仍然失败时，请用户提供视频文件，改用 `--source-media`。
- **需要登录或会员才能看的视频**：不读取浏览器 Cookie。请用户自己下载后提供文件。
- **`doctor` 显示 `summary_speech: false`**：缺少语音模型，摘要模式会跳过语音识别。运行 `setup_runtime.py`（不加 `--skip-models`）即可补上。
- **基础 Python 被卸载**：venv 会失效。删除 `runtime/venv` 后重新运行 `setup_runtime.py`。

## 来源

- yt-dlp、RapidOCR、OpenCV、Pillow、NumPy、ONNX Runtime、faster-whisper：PyPI。
- FFmpeg（Windows）：[FFmpeg 官网推荐的 Gyan 构建](https://ffmpeg.org/download.html)。
- 语音模型：[Systran/faster-whisper-small](https://huggingface.co/Systran/faster-whisper-small)。
- 声音模型：[audiomagic/yamnet-onnx](https://huggingface.co/audiomagic/yamnet-onnx)（Google YAMNet 的 ONNX 导出）。
