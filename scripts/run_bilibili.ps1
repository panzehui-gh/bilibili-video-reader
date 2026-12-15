[CmdletBinding()]
param(
    [string]$Url,
    [ValidateSet('summary','linmo','estimate','full','visual','speech','sound','subtitles')][string]$Mode = 'summary',
    [ValidateSet('art','photo')][string]$Focus,
    [Nullable[double]]$Fps,
    [string]$OutDir,
    [string]$SourceMedia,
    [Nullable[double]]$FocusSeconds,
    [string]$SpeechLanguage,
    [int]$FrameCount = 12,
    [switch]$NoAsr,
    [switch]$KeepDuplicates,
    [switch]$VerifySpeech,
    [switch]$Doctor
)
# Windows convenience wrapper. The same commands work everywhere through: python scripts/run.py <mode> ...
$ErrorActionPreference = 'Stop'
$skillRoot = Split-Path -Parent $PSScriptRoot
$runtimeRoot = Join-Path $skillRoot 'runtime'
$python = Join-Path $runtimeRoot 'venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw "Missing skill Python runtime: $python. Run: python scripts/setup_runtime.py (see references/local-runtime.md)."
}
$env:PATH = (Join-Path $runtimeRoot 'ffmpeg') + [IO.Path]::PathSeparator + $env:PATH
$bili = Join-Path $PSScriptRoot 'bili.py'
$inv = [Globalization.CultureInfo]::InvariantCulture
if ($Doctor) { & $python -X utf8 $bili doctor; exit $LASTEXITCODE }
if (-not $Url -and -not $SourceMedia) { throw 'Provide -Url or -SourceMedia.' }
if (-not $OutDir) { $OutDir = Join-Path (Get-Location).Path 'bilibili-output' }
if ($Mode -in 'summary','linmo','estimate') {
    $a = @('-X', 'utf8', $bili, $Mode)
    if ($Url) { $a += @('--url', $Url) }
    if ($SourceMedia) { $a += @('--source-media', $SourceMedia) }
    if ($null -ne $Fps) { $a += @('--fps', ([double]$Fps).ToString($inv)) }
    if ($Mode -ne 'estimate') { $a += @('--out-dir', $OutDir) }
    if ($SpeechLanguage) { $a += @('--speech-language', $SpeechLanguage) }
    if ($NoAsr) { $a += '--no-asr' }
    if ($Mode -eq 'linmo') {
        if (-not $Focus) { throw 'linmo needs -Focus art or -Focus photo.' }
        $a += @('--focus', $Focus)
        if ($KeepDuplicates) { $a += '--keep-duplicates' }
    }
    & $python @a
    exit $LASTEXITCODE
}
# Older evidence pipeline (subtitles, sampled frames, ASR, sound events).
$a = @('-X', 'utf8', $bili, 'evidence', '--mode', $Mode, '--out-dir', $OutDir, '--frame-count', [string]$FrameCount)
if ($Url) { $a += @('--url', $Url) }
if ($SourceMedia) { $a += @('--source-media', $SourceMedia) }
if ($null -ne $FocusSeconds) { $a += @('--focus-seconds', ([double]$FocusSeconds).ToString($inv)) }
if ($SpeechLanguage) { $a += @('--speech-language', $SpeechLanguage) }
if ($VerifySpeech) { $a += '--verify-speech' }
& $python @a
exit $LASTEXITCODE
