param([Parameter(Mandatory)][string] $Nsis, [Parameter(Mandatory)][string] $UvFiles)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$compiler = (Resolve-Path -LiteralPath $Nsis).Path
$uvSource = (Resolve-Path -LiteralPath $UvFiles).Path
$work = Join-Path $repo ('.cache/installer-build/' + [Guid]::NewGuid().ToString('N'))
$stage = Join-Path $work 'programa'
$output = Join-Path $repo 'output/instalador'
New-Item -ItemType Directory -Force -Path $stage, $output | Out-Null

$sources = @('gradio_app.py','requirements-local.txt','prepare-local.py','Start-TripoSR.ps1',
    'Setup-Estudio.ps1','Setup-Estudio.cmd','Abrir-TripoSR.cmd','README.md','LICENSE')
foreach ($file in $sources) {
    Copy-Item -LiteralPath (Join-Path $repo $file) -Destination $stage
}
foreach ($pattern in @('tsr','examples')) {
    $tree = Join-Path $repo $pattern
    foreach ($file in Get-ChildItem -LiteralPath $tree -File -Recurse) {
        if ($pattern -eq 'tsr' -and $file.Extension -ne '.py') { continue }
        if ($pattern -eq 'examples' -and $file.Extension -notin @('.png','.jpeg')) { continue }
        $relative = $file.FullName.Substring($repo.Length + 1)
        $target = Join-Path $stage $relative
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
        Copy-Item -LiteralPath $file.FullName -Destination $target
    }
}
$dependencies = Join-Path $stage 'dependencias'
New-Item -ItemType Directory -Force -Path $dependencies | Out-Null
foreach ($file in @('uv.exe','LICENSE-MIT','LICENSE-APACHE')) {
    Copy-Item -LiteralPath (Join-Path $uvSource $file) -Destination $dependencies
}

Add-Type -AssemblyName System.Drawing
$bitmap = [Drawing.Bitmap]::new(64,64)
$drawing = [Drawing.Graphics]::FromImage($bitmap)
$drawing.Clear([Drawing.Color]::FromArgb(57,57,164))
$drawing.SmoothingMode = [Drawing.Drawing2D.SmoothingMode]::AntiAlias
$pen = [Drawing.Pen]::new([Drawing.Color]::White, 5)
$pen.StartCap = $pen.EndCap = [Drawing.Drawing2D.LineCap]::Round
$pen.LineJoin = [Drawing.Drawing2D.LineJoin]::Round
$drawing.DrawLines($pen, [Drawing.Point[]]@([Drawing.Point]::new(15,46),[Drawing.Point]::new(15,18),
    [Drawing.Point]::new(32,36),[Drawing.Point]::new(49,18),[Drawing.Point]::new(49,46)))
$icon = [Drawing.Icon]::FromHandle($bitmap.GetHicon())
$iconPath = Join-Path $stage 'estudio.ico'
$stream = [IO.File]::Create($iconPath)
try { $icon.Save($stream) }
finally { $stream.Dispose(); $icon.Dispose(); $pen.Dispose(); $drawing.Dispose(); $bitmap.Dispose() }

$csc = Join-Path $env:SystemRoot 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
$launcher = Join-Path $stage 'Estudio de Avatares.exe'
& $csc /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 /reference:System.Drawing.dll /reference:System.Windows.Forms.dll `
    "/win32icon:$iconPath" "/out:$launcher" (Join-Path $PSScriptRoot 'EstudioLauncher.cs')
if ($LASTEXITCODE -ne 0) { throw 'Launcher compilation failed.' }

$removeList = Join-Path $work 'remove-files.nsh'
$lines = foreach ($file in Get-ChildItem -LiteralPath $stage -File -Recurse) {
    'Delete "$INSTDIR\{0}"' -f $file.FullName.Substring($stage.Length + 1)
}
$lines += foreach ($dir in Get-ChildItem -LiteralPath $stage -Directory -Recurse | Sort-Object { $_.FullName.Length } -Descending) {
    'RMDir "$INSTDIR\{0}"' -f $dir.FullName.Substring($stage.Length + 1)
}
[IO.File]::WriteAllLines($removeList, [string[]]$lines, [Text.UTF8Encoding]::new($true))

$setup = Join-Path $output 'Memorlace-Avatar-Studio-Setup-x64.exe'
& $compiler /V2 /INPUTCHARSET UTF8 "/DOUTPUT=$setup" "/DSTAGE=$stage" "/DREMOVE_LIST=$removeList" (Join-Path $PSScriptRoot 'EstudioSetup.nsi')
if ($LASTEXITCODE -ne 0) { throw 'Setup compilation failed.' }
Get-Item -LiteralPath $setup | Select-Object FullName, Length
