# Bilibili Video Reader

[English](README.md) · [日本語](README.ja.md) · [简体中文](README.zh-CN.md)

AI アシスタントに Bilibili（B站）の動画を「見て」もらうための Agent Skill です。B站のリンクを送ると、アシスタントはまず 2 つのモードを説明し、どちらを使うか尋ねます。

| | 要約モード（摘要模式） | 模写モード（临摹模式） |
| --- | --- | --- |
| 向いている用途 | 動画の内容を知りたいとき | 描き方や撮り方を学びたいとき |
| フレーム抽出 | 10 分以内は毎秒 4 フレーム、それより長い動画は毎秒 2 フレーム。すべてローカルで認識 | 標準で毎秒 12 フレーム（変更可） |
| 得られるもの | 全文を書き起こしたテキストファイルと内容の要約 | タイムスタンプ付きのコンタクトシートを 1 枚ずつ分析。絵の動画は画風・比率・影・明暗・配色・描画の細部、撮影の動画はカメラワーク・カット割り・カラーグレーディング・コントラスト・彩度・シャープネス・暗部 |
| トークン消費 | 少ない：アシスタントが読むのは文字と 1〜2 枚のキーフレーム画像だけ | 多い：動画が長いほど、抽出頻度が高いほど増える。開始前に見積もりを示して確認を取る |

要約モードでは、ファイルを渡したあとに「この内容は個人の学習専用で、転送や商用利用はできません。必要な場合は元の投稿者に許可を取ってください」と注意を添えます。

## 仕組み

- **字幕**：B站の CC 字幕を優先します。ない場合は、ローカルの文字認識（RapidOCR）で画面に焼き込まれた字幕を読み取ります。字幕エリア以外のタイトルカードや板書も読み取り、〔画面文字〕と表示します。
- **ナレーション**：ローカルの Whisper モデルで元の音声を文字起こしします。字幕がない動画ではこれを全文として使い、字幕がある動画では字幕のない発話部分を補い、〔语音识别〕（音声認識）と表示します。
- **模写用シート**：指定した頻度でフレームを抽出し、直前とほぼ同じフレームを除いて、12 フレームごとにタイムスタンプ付きの 1 枚にまとめます。
- **画面の計測**（模写モード）：
  - 撮影：カットを自動で検出し、各カットのカメラの動く方向と速さを推定します。あわせて明るさ・コントラスト・彩度・色かぶり、暗部と明部それぞれの色味を測ります。
  - 絵：キャンバスの範囲を検出し、完成度およそ 10/30/50/70/90% の時点と完成画の画像を切り出します。そのうえで明暗の分布、主な色相、カラーコード付きのパレットを計算します。

処理はすべてローカルで行います。クラウドのモデルは使わず、動画をアップロードすることもありません。

## 動作確認の範囲

- **Windows 11 + Claude Code**：両モードを実際の動画で確認済みです。1 分と 12 分の字幕付き動画、厚塗りの描画動画、シネマ風の旅行動画で試しました。
- **macOS / Linux**：クロスプラットフォーム用のセットアップと起動スクリプトは用意しましたが、実機ではまだ動かしていません。
- **claude.ai、ChatGPT、Gemini などのウェブ版**：各社が公開している Skills のアップロード手順に沿って説明を書きましたが、未検証です。これらのクラウド環境は通常 B站から直接ダウンロードできないため、動画を自分でダウンロードしてアップロードしてください。プログラムを実行できないチャット専用の環境では、アップロードされた動画をそのまま見る簡易的な方法に切り替えます。

## インストール

### かんたんな方法：AI にインストールしてもらう

プログラミングの知識は要りません。GitHub、Python、Git のアカウントも不要です。Python が入っていなければ AI がインストールします。途中で何度か「コマンドを実行してよいか」と尋ねられるので、「許可」を押してください。

Agent Skills に対応し、コマンドを実行できるアシスタント（Claude Code、Codex、Gemini CLI など）に、[docs/install-prompts.ja.txt](docs/install-prompts.ja.txt) から自分のプラットフォーム用のプロンプトを送ってください。いちばん短い版は次のとおりです。

> skill をインストールしてください。私はプログラミングがわからないので、すべての手順をあなたが進めてください。https://github.com/panzehui-gh/bilibili-video-reader/releases/latest/download/bilibili-video-reader.zip をダウンロードして個人用の skills フォルダーに解凍し（zip の中にすでに bilibili-video-reader フォルダーがあります）、Python 3.11〜3.14 が入っていなければ Python 3.13 をインストールしてください。そのあと bilibili-video-reader フォルダーでその Python を使って scripts/setup_runtime.py を実行し、scripts/run.py doctor で ready が true か確認して、結果をわかりやすい言葉で教えてください。

### 手動でインストール

Python 3.11〜3.14 が必要です。[Releases](https://github.com/panzehui-gh/bilibili-video-reader/releases) から `bilibili-video-reader.zip` をダウンロードして skills フォルダーに解凍するか、Git を使います。

```text
git clone https://github.com/panzehui-gh/bilibili-video-reader <skillsフォルダー>/bilibili-video-reader
cd <skillsフォルダー>/bilibili-video-reader
python scripts/setup_runtime.py
python scripts/run.py doctor
```

主な skills フォルダー：

| アシスタント | フォルダー |
| --- | --- |
| Claude Code | `~/.claude/skills/` |
| Codex CLI | `~/.codex/skills/` |
| Gemini CLI | `~/.gemini/skills/` |
| そのほかの Agent Skills 対応ツール | 各ツールの skills フォルダー。多くは `~/.agents/skills/` も読み込みます |

`setup_runtime.py` は `runtime/` に専用の Python 環境を作って依存パッケージを入れ、FFmpeg（Windows のみ）と音声モデルをダウンロードします。すべて [assets/downloads.json](assets/downloads.json) で検証します。`--skip-models` を付けると音声モデル（約 460 MB）を省きます。この場合、要約モードは画面の字幕だけを読み取ります。macOS/Linux では先に FFmpeg を入れてください（`brew install ffmpeg` または `apt install ffmpeg`）。入っていなければ `imageio-ffmpeg` を自動で使います。

### ウェブ版（claude.ai、ChatGPT、Gemini）

パソコンには何も入れません。[Releases](https://github.com/panzehui-gh/bilibili-video-reader/releases) から `bilibili-video-reader.zip` をダウンロードし（開発者は `python scripts/package_skill.py` で自分で作ることもできます）、各サービスの Skills ページからアップロードします。動画は毎回自分でダウンロードしてアップロードする必要があります。アップロード先、制限、ファイルの受け取り方は [references/platforms.md](references/platforms.md) にまとめました。claude.ai では、先に設定で「コード実行とファイル作成」をオンにしてください。

## 使い方

B站のリンクをアシスタントに送るだけです（例：「この動画を見て」）。「要約モードで」「模写モードで」と直接指定することもできます。

自分で実行する場合：

```text
python scripts/run.py summary  --url "<B站のリンク>" --out-dir ./results
python scripts/run.py estimate --url "<B站のリンク>" --fps 12
python scripts/run.py linmo    --url "<B站のリンク>" --focus art   --fps 12 --out-dir ./results
python scripts/run.py linmo    --url "<B站のリンク>" --focus photo --fps 12 --out-dir ./results
```

| オプション | 用途 |
| --- | --- |
| `--source-media <ファイル>` | ダウンロード済みの動画を処理する（ネット接続なし） |
| `--fps <数値>` | 抽出頻度。要約モードは標準で 4 または 2、模写モードは 12 |
| `--focus art/photo` | 模写モードで絵と撮影のどちらに重点を置くか |
| `--no-asr` | 音声認識を省いて速くする |
| `--keep-duplicates` | 模写モードで直前と同じフレームも残す |

Windows では `scripts/run_bilibili.ps1 -Mode summary|linmo -Focus art|photo -Fps 12` も使えます。以前の証拠モード（音楽・効果音の分析を含む）も引き続き使えます：`python scripts/run.py evidence --url ... --mode full`。

実行するたびに `summary.json` が作られ、各段階の状態と出力先が記録されます。項目の説明は [references/output-map.md](references/output-map.md)、模写モードの分析チェックリストは [references/linmo-mode.md](references/linmo-mode.md) にあります。

## 処理時間の目安（Windows ノート PC、CPU のみ、ダウンロード込み）

| 動画 | モード | 時間 |
| --- | --- | --- |
| 1 分、焼き込み字幕 | 要約（毎秒 4 フレーム） | 約 25 秒 |
| 12 分、焼き込み字幕 | 要約（毎秒 2 フレーム） | 約 4 分 |
| 2 分 24 秒、イラスト | 模写・絵（毎秒 12 フレーム、1,221 フレームを残し 102 枚のシート） | 約 50 秒 |
| 1 分 51 秒、旅行動画 | 模写・撮影（毎秒 12 フレーム、1,292 フレームを残し 108 枚のシート） | 約 30 秒 |

これはローカルでの処理時間です。模写モードのトークン消費はほとんどがシートの閲覧によるもので、1 枚あたり約 1,500 トークン、100 枚で約 15 万トークンです。

## 制限

- 文字認識も音声認識も機械による結果なので、誤字が含まれることがあります。固有名詞は画面の字幕のほうが確かです。
- カメラワークや描画の進み具合は画素から推定した目安です。最終的にはアシスタントが画像を見て判断します。
- ログイン、会員、地域の制限がある動画は回避しません。ブラウザーの Cookie も読みません。必要なら自分でダウンロードし、`--source-media` で処理してください。
- B站が仕様を変えると、ダウンロードが 403/412 で失敗することがあります。まず yt-dlp を更新してください（[references/local-runtime.md](references/local-runtime.md) 参照）。
- 作者への敬意を忘れずに：要約や全文は個人の学習用です。模写や再現作品を公開するときは参考元を明記することをおすすめします。

## 出典とライセンス

このプロジェクトは [yichen11818/bilibili-video-reader](https://github.com/yichen11818/bilibili-video-reader) を基にしています。要約モード、模写モード、ローカルでの音声・映像処理、クロスプラットフォームのセットアップ、多言語ドキュメントは **PAN ZEHUI** が保守しています。

確認時点では、元のリポジトリに `LICENSE` ファイルはありませんでした。そのため、元のコードを含む全体に独自の MIT ライセンスを付与していません。外部ツールとモデルには、それぞれのライセンスが適用されます（[SOURCE_NOTICES.md](SOURCE_NOTICES.md) 参照）。実行時に取得するファイルは、このリポジトリでは再配布していません。
