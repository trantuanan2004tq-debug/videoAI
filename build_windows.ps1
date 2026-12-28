# Build a standalone Windows x64 installer. Run from any working directory.
[CmdletBinding()]
param([string]$Python = '', [switch]$SkipInstaller)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$Root = $PSScriptRoot
Set-Location $Root
function Run([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe failed (exit $LASTEXITCODE)" }
}
if (-not $Python) {
    $Python = (& py -3.11 -c 'import sys; print(sys.executable)').Trim()
    if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.11 x64 or pass -Python path.' }
}
$Python = (Resolve-Path $Python).Path
$Stage = Join-Path $Root 'dist\DoRaStudio'
$Builder = Join-Path $Root '.buildvenv'
$Cache = Join-Path $Root '.buildcache'
$Out = Join-Path $Root 'release'
New-Item -ItemType Directory -Force -Path $Cache,$Out | Out-Null
if (Test-Path $Stage) { Remove-Item -Recurse -Force $Stage }
New-Item -ItemType Directory -Force -Path "$Stage\app","$Stage\tools\bin" | Out-Null
Write-Host '[1/5] Preparing isolated CPython runtime'
Run $Python @('build/prepare_runtime.py', "$Stage\runtime")
$Runtime = "$Stage\runtime\python.exe"
$env:PYTHONNOUSERSITE = '1'
$env:PYTHONUTF8 = '1'
Remove-Item Env:PYTHONHOME,Env:PYTHONPATH -ErrorAction SilentlyContinue
Run $Runtime @('-m','ensurepip','--upgrade')
Run $Runtime @('-m','pip','install','--upgrade','pip','setuptools','wheel')
Write-Host '[2/5] Installing CPU AI libraries'
Run $Runtime @('-m','pip','install','torch==2.6.0','torchaudio==2.6.0','--index-url','https://download.pytorch.org/whl/cpu')
Run $Runtime @('-m','pip','install','-r',"$Root\requirements.txt")
Run $Runtime @('-m','pip','check')
# Install vieneu SDK without optional Gradio/Librosa web-UI bloat (~620 MB saved); all ONNX CPU cloning deps are in requirements.txt.
Run $Runtime @('-m','pip','install','--no-deps','vieneu>=3.9,<4')
Run $Runtime @('-c','import importlib.metadata,torch,torchaudio,tkinter,webview,faster_whisper,transformers,demucs,yt_dlp,edge_tts,onnxruntime,sea_g2p,soxr,kaldi_native_fbank; from vieneu import Vieneu; print(torch.__version__, importlib.metadata.version("pywebview"), Vieneu)')
# Record resolved dependencies for debugging/attribution.
& $Runtime -m pip freeze | Set-Content -Encoding UTF8 "$Stage\dependencies.lock.txt"
if ($LASTEXITCODE -ne 0) { throw 'pip freeze failed' }
Copy-Item "$Root\app.py","$Root\pipeline.py","$Root\supervisor.py","$Root\t2v.py","$Root\updater.py","$Root\version.py","$Root\webui.py","$Root\webui_html.py" -Destination "$Stage\app"
& $Runtime -c "import sys; sys.path.insert(0, r'$Root'); import version; print(version.RUNTIME_VERSION)" | Set-Content -Encoding ASCII "$Stage\runtime_version.txt"
if ($LASTEXITCODE -ne 0) { throw 'Failed to write runtime_version.txt' }
Run $Runtime @('-c',"import sys; sys.path.insert(0, r'$Stage\app'); import app, pipeline, t2v, webui, webui_html; print(pipeline._piper().PiperVoice)")
Copy-Item "$Root\README.md","$Root\THIRD_PARTY.md","$Root\HUONG_DAN_TEXT_TO_VIDEO.md" -Destination $Stage
Write-Host '[3/5] Bundling FFmpeg (with libass)'
# Both addresses must serve the same Gyan Essentials archive. Check the cache too.
$FFVersion = '9.1'
$FFName = "ffmpeg-$FFVersion-essentials_build.zip"
$FFHash = 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'
$FFZip = Join-Path $Cache $FFName
$FFSources = @(
    "https://github.com/GyanD/codexffmpeg/releases/download/$FFVersion/$FFName",
    'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip'
)
if (!(Test-Path -LiteralPath $FFZip -PathType Leaf) -or
    (Get-FileHash -Algorithm SHA256 -LiteralPath $FFZip).Hash -ne $FFHash) {
    foreach ($Url in $FFSources) {
        try {
            Invoke-WebRequest -Uri $Url -OutFile "$FFZip.part" -TimeoutSec 240 -UseBasicParsing
            if ((Get-FileHash -Algorithm SHA256 -LiteralPath "$FFZip.part").Hash -ne $FFHash) {
                throw 'Unexpected SHA-256 for FFmpeg Essentials.'
            }
            Move-Item -LiteralPath "$FFZip.part" -Destination $FFZip -Force
            Write-Host "Verified FFmpeg $FFVersion Essentials using SHA-256."
            break
        } catch {
            if ($Url -eq $FFSources[-1]) { throw }
            Write-Warning "FFmpeg download failed from $Url. Trying Gyan's mirror."
        }
    }
}
$FFExtract = Join-Path $Cache 'ffmpeg'
if (Test-Path $FFExtract) { Remove-Item -Recurse -Force $FFExtract }
Expand-Archive -Path $FFZip -DestinationPath $FFExtract
$FF = Get-ChildItem $FFExtract -Recurse -Filter ffmpeg.exe | Select-Object -First 1
if (-not $FF) { throw 'FFmpeg missing in downloaded archive' }
Copy-Item $FF.FullName,(Join-Path $FF.DirectoryName 'ffprobe.exe') -Destination "$Stage\tools\bin"
Get-ChildItem $FF.Directory.Parent.FullName -File | Where-Object { $_.Name -match 'license|readme|copying' } | Copy-Item -Destination "$Stage\tools\bin"
Run "$Stage\tools\bin\ffmpeg.exe" @('-version')
$filters = & "$Stage\tools\bin\ffmpeg.exe" -hide_banner -filters 2>&1 | Out-String
if ($filters -notmatch '\bsubtitles\b') { throw 'FFmpeg build lacks subtitles filter (libass)' }
Write-Host '[3/5] Bundling Deno JS runtime for yt-dlp'
$DenoZip = Join-Path $Cache 'deno-x86_64-pc-windows-msvc.zip'
if (-not (Test-Path $DenoZip)) {
    Invoke-WebRequest -Uri 'https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip' -OutFile "$DenoZip.part"
    Move-Item "$DenoZip.part" $DenoZip -Force
}
$DenoExtract = Join-Path $Cache 'deno'
if (Test-Path $DenoExtract) { Remove-Item -Recurse -Force $DenoExtract }
Expand-Archive -Path $DenoZip -DestinationPath $DenoExtract
$Deno = Get-ChildItem $DenoExtract -Recurse -Filter deno.exe | Select-Object -First 1
if (-not $Deno) { throw 'deno.exe missing in downloaded archive' }
Copy-Item $Deno.FullName -Destination "$Stage\tools\bin\deno.exe"
Run "$Stage\tools\bin\deno.exe" @('--version')
Write-Host '[4/5] Building EXE launcher'
if (-not (Test-Path "$Builder\Scripts\python.exe")) { Run $Python @('-m','venv',$Builder) }
$BuildPython="$Builder\Scripts\python.exe"
Run $BuildPython @('-m','pip','install','pyinstaller>=6.11,<7')
Run $BuildPython @('-m','PyInstaller','--noconfirm','--clean','--onefile','--windowed','--name','DoRaStudio','--distpath',$Stage,'--workpath',"$Cache\pyinstaller",'--specpath',$Cache,"$Root\launcher.py")
# Real media smoke tests use bundled ffmpeg, no model downloads.
$env:PATH="$Stage\tools\bin;$env:PATH"
Run $Runtime @('-m','unittest','discover','-s','tests','-v')
if ($SkipInstaller) { Write-Host "Portable folder: $Stage"; exit 0 }
Write-Host '[5/5] Building installer with Inno Setup'
$Candidates = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe")
$ISCC = $Candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $ISCC) { $cmd=Get-Command ISCC.exe -ErrorAction SilentlyContinue; if ($cmd) { $ISCC=$cmd.Source } }
if (-not $ISCC) { throw 'Inno Setup 6 not found. Install from jrsoftware.org or winget install JRSoftware.InnoSetup; then rebuild.' }
$AppVersion = (& $Runtime -c "import sys; sys.path.insert(0, r'$Stage\app'); import version; print(version.APP_VERSION)").Trim()
if ($LASTEXITCODE -ne 0 -or $AppVersion -notmatch '^\d+(\.\d+)+$') { throw 'Invalid APP_VERSION' }
Run $ISCC @("/DMyAppVersion=$AppVersion", "$Root\installer.iss")
$Setup=Join-Path $Out 'DoRaStudio_Setup_2.0_x64.exe'
if (-not (Test-Path $Setup)) { throw 'Installer not found after compilation' }
(Get-FileHash -Algorithm SHA256 $Setup).Hash + '  DoRaStudio_Setup_2.0_x64.exe' | Set-Content -Encoding ASCII "$Out\SHA256.txt"
Write-Host "Installer: $Setup"
