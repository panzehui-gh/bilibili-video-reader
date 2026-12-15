# 各平台安装、交付文件与降级方案

本 skill 遵循开放的 Agent Skills 格式：文件夹里有一个带 `name`/`description` 的 `SKILL.md`，以及 `scripts/`、`references/`。凡是支持这个格式的宿主都能读取它。能不能**运行脚本**、能不能**访问 B 站**，取决于宿主环境。

## 两类宿主

| 宿主 | 安装位置（常见） | 能否运行脚本 | 能否下载 B 站 |
| --- | --- | --- | --- |
| Claude Code（桌面版 / CLI） | `~/.claude/skills/bilibili-video-reader/` | 能，完整功能 | 能（本机网络） |
| Codex CLI | `~/.codex/skills/bilibili-video-reader/` | 能 | 能 |
| Gemini CLI | `~/.gemini/skills/bilibili-video-reader/` | 能 | 能 |
| DeepSeek 的终端 Agent、Cursor、OpenCode 等 | 各自的 skills 目录，很多工具也读 `~/.agents/skills/` | 通常能 | 能 |
| claude.ai 网页 / 桌面 / 手机的聊天 | 设置 → 自定义 → 技能 → 上传 zip（需开启“代码执行与文件创建”） | 能，在云端沙盒里 | 通常不能（沙盒网络受限），请用户上传视频 |
| ChatGPT（Business/Enterprise/Edu 的 Skills） | Skills → 上传 zip | 视工作区设置 | 通常不能，请用户上传视频 |
| Gemini 网页 / App 的 Skills | Skills → 上传 zip 或文件夹 | 可能不能 | 不能；可让用户直接上传视频，见“无法运行脚本时” |

各家的安装目录和上传入口会更新。不确定时，按宿主自己的文档放置，只要保证文件夹名是 `bilibili-video-reader`，且里面直接就是 `SKILL.md`。

上传用的 zip 可以用 `python scripts/package_skill.py` 生成（输出 `dist/bilibili-video-reader.zip`）。它不包含 `runtime/`。云端沙盒第一次使用时运行 `python scripts/setup_runtime.py --no-venv --skip-models` 安装依赖，跳过语音模型：摘要模式仍可识别画面字幕，临摹模式不受影响。如果沙盒不能访问 PyPI，就只能用下面的降级方案。

## 交付文件给用户

- **Claude Code 桌面版**：有发送文件的工具（例如 `SendUserFile`）时直接发送；否则给出文件的绝对路径，写成可点击的链接。
- **Claude Code CLI、Codex、Gemini CLI 等终端工具**：给出绝对路径。用户在 Windows 上时，可以补一句“在资源管理器打开这个文件夹即可找到”。
- **claude.ai**：把文件复制到 `/mnt/user-data/outputs/`，再给出链接。
- **ChatGPT**：把文件放在 `/mnt/data/`，给出下载链接。
- **其他宿主**：用宿主提供的附件或下载方式。实在不能传文件时，把全文放进一个代码块，让用户自己复制保存为 .txt。

记事本文件是 UTF-8（带 BOM）编码，Windows 记事本、macOS 文本编辑和手机都能直接打开。

## 无法运行脚本时

1. 先说明：这个宿主不能运行本地识别程序，所以无法按每秒 4 帧或 12 帧精确抽帧。
2. 如果宿主能直接看用户上传的视频（例如 Gemini），请用户下载视频后上传，然后仍按 SKILL.md 的流程执行：
   - 摘要模式：按视频顺序整理全文，写总结，生成记事本文件（或代码块），最后附版权提醒。文件头部注明“由 AI 直接观看视频整理，未经本地字幕识别”。
   - 临摹模式：仍先询问侧重点。说明宿主自己决定看视频的采样频率（通常每秒 1 帧左右），所以分析会粗一些，按 linmo-mode.md 的清单尽量完成。
3. 既不能运行脚本、也不能看视频时，说明需要换到支持代码执行的环境，例如 Claude Code 或开启代码执行的 claude.ai。
