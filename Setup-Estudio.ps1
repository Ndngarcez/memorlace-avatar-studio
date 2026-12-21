param([switch] $Cpu, [switch] $Offline)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$venv = Join-Path $PSScriptRoot '.venv'
$python = Join-Path $venv 'Scripts/python.exe'
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot '.cache/uv'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $PSScriptRoot '.cache/python'
$env:GRADIO_ANALYTICS_ENABLED = 'False'

$check = 'import sys; assert sys.version_info[:2] == (3, 11); import gradio, rembg, torch, torchvision, scipy, skimage, xatlas, cv2'
if ($Cpu) { $check += '; assert torch.version.cuda is None' }
$installed = $false
if (Test-Path -LiteralPath $python) {
    & $python -c $check
    $installed = $LASTEXITCODE -eq 0
}

if (-not $installed) {
    if ($Offline) { throw 'Faltam dependências locais. Executa o setup uma vez com ligação à Internet.' }
    $uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
    if (-not $uv) { $uv = Join-Path $env:USERPROFILE '.local/bin/uv.exe' }
    if (-not (Test-Path -LiteralPath $uv)) {
        winget install --id astral-sh.uv --exact --source winget
        if ($LASTEXITCODE -ne 0) { throw 'Não foi possível instalar o uv. Confirma que o winget está disponível.' }
        $uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
        if (-not $uv) {
            $uv = Join-Path $env:LOCALAPPDATA 'Microsoft/WinGet/Links/uv.exe'
        }
        if (-not (Test-Path -LiteralPath $uv)) { throw 'Volta a abrir o setup para carregar o uv instalado.' }
    }
    if (-not (Test-Path -LiteralPath $python)) {
        & $uv venv --python 3.11 $venv
        if ($LASTEXITCODE -ne 0) { throw 'Não foi possível preparar o Python 3.11.' }
    }

    $platform = 'cpu'
    $gpu = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if ($gpu -and -not $Cpu) {
        & $gpu --query-gpu=name --format=csv,noheader | Out-Null
        if ($LASTEXITCODE -eq 0) { $platform = 'cu118' }
    }
    & $uv pip install --python $python --index-url "https://download.pytorch.org/whl/$platform" "torch==2.5.1+$platform" "torchvision==0.20.1+$platform"
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível instalar o PyTorch.' }
    & $uv pip install --python $python -r (Join-Path $PSScriptRoot 'requirements-local.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível instalar as dependências do estúdio.' }
}

$verifyModels = @'
from huggingface_hub import hf_hub_download
for repo, filename in [('stabilityai/TripoSR', 'config.yaml'), ('stabilityai/TripoSR', 'model.ckpt'), ('facebook/dino-vitb16', 'config.json')]:
    hf_hub_download(repo, filename, local_files_only=True)
from pathlib import Path
assert Path('.cache/rembg/u2net.onnx').stat().st_size > 100_000_000
'@
$env:HF_HOME = Join-Path $PSScriptRoot '.cache/huggingface'
$env:HF_HUB_DISABLE_TELEMETRY = '1'
$preference = $ErrorActionPreference
try {
    $ErrorActionPreference = 'Continue'
    & $python -c $verifyModels 2>$null
    $modelsReady = $LASTEXITCODE -eq 0
} finally {
    $ErrorActionPreference = $preference
}
if (-not $modelsReady) {
    if ($Offline) { throw 'Faltam modelos locais. Executa o setup uma vez com ligação à Internet.' }
    Remove-Item Env:HF_HUB_OFFLINE,Env:TRANSFORMERS_OFFLINE -ErrorAction SilentlyContinue
    & $python (Join-Path $PSScriptRoot 'prepare-local.py')
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível obter os modelos do estúdio.' }
}
Set-Content -LiteralPath (Join-Path $PSScriptRoot '.cache/estudio-preparado') -Value '1' -Encoding Ascii
Write-Host 'Estúdio instalado. Abre Abrir-TripoSR.cmd para começar.'
