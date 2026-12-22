# Instalador do NexoPlus para Windows (so para o usuario atual).
#   .\instalar.ps1            instala
#   .\instalar.ps1 -Remover   desinstala (o visual aplicado continua; reverta antes pelo app)
param([switch]$Remover)
$ErrorActionPreference = 'Stop'

$dest = Join-Path $env:LOCALAPPDATA 'NexoPlus'
$atalho = Join-Path ([Environment]::GetFolderPath('Programs')) 'NexoPlus.lnk'

if ($Remover) {
    Remove-Item -LiteralPath $atalho -Force -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $dest) { Remove-Item -LiteralPath $dest -Recurse -Force }
    Write-Host 'NexoPlus removido.'
    exit 0
}

function Find-Python {
    foreach ($c in @(@('py', '-3'), @('python'))) {
        if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
        $extra = @($c | Select-Object -Skip 1)
        $exe = & $c[0] @extra -c "import sys; print(sys.executable if sys.version_info >= (3, 10) else '')" 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) { return $exe }
    }
    $local = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
    if (Test-Path $local) { return $local }
}

$python = Find-Python
if (-not $python) {
    Write-Host 'Instalando o Python...'
    winget install --id Python.Python.3.12 -e --silent --accept-package-agreements --accept-source-agreements
    $python = Find-Python
    if (-not $python) { throw 'Nao consegui instalar o Python. Instale em https://python.org e rode de novo.' }
}

Write-Host 'Copiando o NexoPlus...'
New-Item -ItemType Directory -Force $dest | Out-Null
foreach ($pasta in 'nexoplus', 'perfil') {
    $alvo = Join-Path $dest $pasta
    if (Test-Path -LiteralPath $alvo) { Remove-Item -LiteralPath $alvo -Recurse -Force }
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $pasta) -Destination $dest -Recurse
}
Get-ChildItem -LiteralPath $dest -Directory -Recurse -Filter '__pycache__' | Remove-Item -Recurse -Force

Write-Host 'Instalando dependencias (PySide6 e psutil)...'
$venv = Join-Path $dest 'venv'
if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) { & $python -m venv $venv }
& (Join-Path $venv 'Scripts\python.exe') -m pip install --quiet --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar as dependencias (verifique a internet).' }

Add-Type -AssemblyName System.Drawing
$ico = Join-Path $dest 'nexoplus.ico'
$img = [System.Drawing.Bitmap]::new((Join-Path $dest 'nexoplus\icone.png'))
$mini = [System.Drawing.Bitmap]::new($img, 256, 256)
$handle = $mini.GetHicon()
$stream = [IO.File]::Create($ico)
[System.Drawing.Icon]::FromHandle($handle).Save($stream)
$stream.Close(); $mini.Dispose(); $img.Dispose()

$lnk = (New-Object -ComObject WScript.Shell).CreateShortcut($atalho)
$lnk.TargetPath = Join-Path $venv 'Scripts\pythonw.exe'
$lnk.Arguments = '-m nexoplus'
$lnk.WorkingDirectory = $dest
$lnk.IconLocation = $ico
$lnk.Description = 'Painel de configuracoes e aprimoramento grafico'
$lnk.Save()

Write-Host 'NexoPlus instalado. Abra pelo menu Iniciar.'
Start-Process $atalho
