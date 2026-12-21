param(
    [switch] $OpenBrowser,
    [string] $LogDirectory,
    [ValidateRange(0, 65535)][int] $Port = 7860,
    [string] $ReadyFile
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$url = "http://127.0.0.1:$Port/"
if ($OpenBrowser -and $Port -gt 0) {
    try { $running = Invoke-RestMethod -Uri ($url + 'config') -TimeoutSec 2 }
    catch { $running = $null }
    if ($running.title -like 'Retratos 3D*Memorlace') {
        Start-Process $url
        exit 0
    }
}
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'Executa primeiro Setup-Estudio.cmd para preparar o estúdio.'
}
$env:HF_HOME = Join-Path $PSScriptRoot '.cache\huggingface'
$env:U2NET_HOME = Join-Path $PSScriptRoot '.cache\rembg'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:HF_HUB_DISABLE_TELEMETRY = '1'
$env:GRADIO_ANALYTICS_ENABLED = 'False'
$studioArgs = @('gradio_app.py', '--port', $Port)
if ($OpenBrowser) { $studioArgs += '--open-browser' }
if ($ReadyFile) { $env:MEMORLACE_STUDIO_READY_FILE = $ReadyFile }
if ($LogDirectory) {
    $server = Start-Process -FilePath $python -ArgumentList $studioArgs -WindowStyle Hidden -PassThru -Wait `
        -RedirectStandardOutput (Join-Path $LogDirectory 'estudio.log') `
        -RedirectStandardError (Join-Path $LogDirectory 'estudio-erros.log')
    exit $server.ExitCode
}
& $python @studioArgs
exit $LASTEXITCODE
