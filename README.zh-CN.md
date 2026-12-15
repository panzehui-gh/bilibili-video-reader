# Bilibili Video Reader

[English](README.md) · [日本語](README.ja.md) · [简体中文](README.zh-CN.md)

让 AI 助手“看懂” B 站视频的 Agent Skill。把 B 站链接发给助手，它会先介绍两种模式，让你选一种：

| | 摘要模式 | 临摹模式 |
| --- | --- | --- |
| 适合 | 想知道视频讲了什么 | 想学画法或拍法 |
| 抽帧 | 10 分钟以内每秒 4 帧，更长每秒 2 帧，全部在本机识别 | 默认每秒 12 帧，可以改 |
| 得到 | 一份完整的记事本文件（全文），加一段内容总结 | 带时间戳的拼图逐张分析：绘画看画风、比例、阴影、明暗、调色、绘画细节；摄影看运镜、分镜、调色、对比度、饱和度、锐化、暗部 |
| token 消耗 | 少：助手只读文字和一两张关键帧拼图 | 多：视频越长、频率越高越多。开始前会给出估算并请你确认 |

摘要模式交付文件后会提醒：内容仅可用于个人学习，不可转发或用于商业用途；如有相关需求，请联系原博主获得许可。

## 它是怎么做的

- **字幕**：B 站 CC 字幕优先。没有的话，用本地文字识别（RapidOCR）读出画面里的内嵌字幕；字幕区以外的标题卡、板书也会读出来，标为〔画面文字〕。
- **讲解**：用本地 Whisper 模型转写原声。没有字幕时，用它作为全文；有字幕时，用它补上字幕里缺的段落，标为〔语音识别〕。
- **临摹拼图**：按设定的频率抽帧，去掉和前一帧几乎一样的帧，每 12 帧拼成一张带时间戳的图。
- **画面测量**（临摹模式）：
  - 摄影：自动切分镜头，估算每个镜头的运镜方向和速度，测量亮度、对比度、饱和度、色偏，以及暗部和亮部各自的色调。
  - 绘画：识别画布区域，截取约 10/30/50/70/90% 完成度和完成稿的画面，计算明暗分布、主要色相和色板（带色号）。

全部处理都在本机完成，不调用云端模型，也不会上传你的视频。

## 已验证的范围

- **Windows 11 + Claude Code**：两种模式都用真实视频测过，包括 1 分钟和 12 分钟的字幕视频、厚涂绘画视频和电影感旅拍视频。
- **macOS / Linux**：跨平台的安装和启动脚本已经写好，但还没有在真机上测试。
- **claude.ai、ChatGPT、Gemini 等网页版**：按各家公开的 Skills 上传方式整理了说明，尚未实测。这些云端环境通常不能直接下载 B 站视频，需要你先下载视频再上传。只能聊天、不能运行程序的平台，会退回到“直接看你上传的视频”的简化方式。

## 安装

### 省事的方法：让 AI 帮你装

不需要会编程，也不需要 GitHub、Python 或 Git 的账号。电脑上没有 Python 也没关系，AI 会帮你装好；过程中它会多次询问能否运行命令，点“允许”即可。

在支持 Agent Skills 并能运行命令的助手里（Claude Code、Codex、Gemini CLI 等），把 [docs/install-prompts.zh-CN.txt](docs/install-prompts.zh-CN.txt) 里对应平台的那段提示词发给它。最简单的版本是：

> 请帮我安装一个 skill。我不懂编程，请你自己完成所有步骤：下载 https://github.com/panzehui-gh/bilibili-video-reader/releases/latest/download/bilibili-video-reader.zip ，解压到你的个人 skills 目录（压缩包里已经带着 bilibili-video-reader 文件夹）；如果电脑上没有 Python 3.11–3.14，帮我装好 Python 3.13；然后在 bilibili-video-reader 文件夹里用这个 Python 运行 scripts/setup_runtime.py，再运行 scripts/run.py doctor，确认 ready 为 true，用简单的话告诉我结果。

### 手动安装

需要 Python 3.11–3.14。从 [Releases](https://github.com/panzehui-gh/bilibili-video-reader/releases) 下载 `bilibili-video-reader.zip`，解压到 skills 目录；或者用 Git：

```text
git clone https://github.com/panzehui-gh/bilibili-video-reader <skills目录>/bilibili-video-reader
cd <skills目录>/bilibili-video-reader
python scripts/setup_runtime.py
python scripts/run.py doctor
```

常见的 skills 目录：

| 助手 | 目录 |
| --- | --- |
| Claude Code | `~/.claude/skills/` |
| Codex CLI | `~/.codex/skills/` |
| Gemini CLI | `~/.gemini/skills/` |
| 其他支持 Agent Skills 的工具 | 各自的 skills 目录，很多也读 `~/.agents/skills/` |

`setup_runtime.py` 会在 `runtime/` 里建立独立的 Python 环境、安装依赖，并下载 FFmpeg（仅 Windows）和语音模型，全部按 [assets/downloads.json](assets/downloads.json) 校验。加 `--skip-models` 可以不下载语音模型（约 460 MB），这时摘要模式只识别画面字幕。macOS/Linux 请先安装 FFmpeg（`brew install ffmpeg` 或 `apt install ffmpeg`）；没有的话会自动改用 `imageio-ffmpeg`。

### 网页版（claude.ai、ChatGPT、Gemini）

电脑上不用装任何东西：从 [Releases](https://github.com/panzehui-gh/bilibili-video-reader/releases) 下载 `bilibili-video-reader.zip`（开发者也可以运行 `python scripts/package_skill.py` 自己打包），然后在对应平台的 Skills 页面上传。每次需要先自己下载视频再上传。具体位置、限制和交付文件的方式见 [references/platforms.md](references/platforms.md)。claude.ai 需要先在设置里开启“代码执行与文件创建”。

## 使用

直接把 B 站链接发给助手，例如“帮我看看这个视频”。也可以直接说“用摘要模式”或“用临摹模式”。

也可以手动运行：

```text
python scripts/run.py summary  --url "<B站链接>" --out-dir ./results
python scripts/run.py estimate --url "<B站链接>" --fps 12
python scripts/run.py linmo    --url "<B站链接>" --focus art   --fps 12 --out-dir ./results
python scripts/run.py linmo    --url "<B站链接>" --focus photo --fps 12 --out-dir ./results
```

| 参数 | 作用 |
| --- | --- |
| `--source-media <文件>` | 处理已经下载好的视频，不再联网下载 |
| `--fps <数字>` | 抽帧频率；摘要模式默认 4 或 2，临摹模式默认 12 |
| `--focus art/photo` | 临摹模式侧重美术还是摄影 |
| `--no-asr` | 不做语音识别，速度更快 |
| `--keep-duplicates` | 临摹模式保留和前一帧相同的帧 |

Windows 也可以用 `scripts/run_bilibili.ps1 -Mode summary|linmo -Focus art|photo -Fps 12`。旧版的证据模式（含音乐和音效分析）仍然可用：`python scripts/run.py evidence --url ... --mode full`。

每次运行都会生成 `summary.json`，记录每个阶段的状态和产物位置。字段说明见 [references/output-map.md](references/output-map.md)，临摹模式的分析清单见 [references/linmo-mode.md](references/linmo-mode.md)。

## 参考耗时（Windows 笔记本，仅 CPU，含下载）

| 视频 | 模式 | 耗时 |
| --- | --- | --- |
| 1 分钟，内嵌字幕 | 摘要（每秒 4 帧） | 约 25 秒 |
| 12 分钟，内嵌字幕 | 摘要（每秒 2 帧） | 约 4 分钟 |
| 2 分 24 秒，绘画 | 临摹·美术（每秒 12 帧，保留 1221 帧，102 张拼图） | 约 50 秒 |
| 1 分 51 秒，旅拍 | 临摹·摄影（每秒 12 帧，保留 1292 帧，108 张拼图） | 约 30 秒 |

以上是本地处理时间。临摹模式的 token 消耗主要来自 AI 看拼图：每张约 1,500 token，100 张约 15 万 token。

## 限制

- 文字识别和语音识别都是机器结果，可能有错字。专有名词以画面字幕为准。
- 运镜和完成度是程序根据画面推算的，仅作参考；最终以 AI 看图的判断为准。
- 需要登录、会员、或有地区限制的视频，不会读取浏览器 Cookie，也不会绕过限制。可以自己下载后用 `--source-media` 处理。
- B 站改接口时，下载可能报 403/412。先升级 yt-dlp 再试，方法见 [references/local-runtime.md](references/local-runtime.md)。
- 请尊重原作者：摘要和全文仅供个人学习；发布临摹或仿拍作品时，建议注明参考来源。

## 来源与许可

本项目基于 [yichen11818/bilibili-video-reader](https://github.com/yichen11818/bilibili-video-reader)。摘要模式、临摹模式、本地音画处理、跨平台安装和多语言文档由 **PAN ZEHUI** 维护。

检查时上游仓库没有 `LICENSE` 文件，因此本仓库不对上游内容擅自声明全仓 MIT 许可。第三方工具和模型继续适用各自的许可，详见 [SOURCE_NOTICES.md](SOURCE_NOTICES.md)。运行时下载的文件不在本仓库中再分发。
