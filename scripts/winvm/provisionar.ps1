# Deja el Windows de prueba listo para correr OmniCAD: Python, runtime de Visual C++, OpenGL por software y el venv.
# Se corre DENTRO del Windows (winvm.sh preparar), despues de winvm.sh codigo. Se puede repetir.
$ErrorActionPreference = 'Stop'
$tmp = 'C:\instalar'
$py = 'C:\Python312'
New-Item -ItemType Directory -Force $tmp | Out-Null

function Bajar($url, $nombre) {
    if (-not (Test-Path "$tmp\$nombre")) {
        curl.exe -fsSL --retry 3 -o "$tmp\$nombre.parte" $url
        if ($LASTEXITCODE) { throw "no se pudo bajar $nombre" }
        Move-Item "$tmp\$nombre.parte" "$tmp\$nombre"
    }
    "$tmp\$nombre"
}

if (-not (Test-Path "$py\python.exe")) {
    $i = Bajar 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' 'python.exe'
    Start-Process $i "/quiet InstallAllUsers=1 TargetDir=$py PrependPath=1 Include_test=0" -Wait
}
Start-Process (Bajar 'https://aka.ms/vs/17/release/vc_redist.x64.exe' 'vc_redist.exe') '/install /quiet /norestart' -Wait

# Sin placa de video Windows solo trae OpenGL 1.1: Mesa (llvmpipe) lo dibuja con el procesador.
# Va al lado del python.exe base: es el que ejecuta el venv.
if (-not (Test-Path "$py\libgallium_wgl.dll")) {
    $m = Bajar 'https://github.com/pal1000/mesa-dist-win/releases/download/26.3.2/mesa3d-26.3.2-release-msvc.7z' 'mesa.7z'
    New-Item -ItemType Directory -Force "$tmp\mesa" | Out-Null
    tar.exe -xf $m -C "$tmp\mesa" x64/opengl32.dll x64/libgallium_wgl.dll
    if ($LASTEXITCODE) { throw 'no se pudo abrir mesa.7z' }
    Copy-Item "$tmp\mesa\x64\*.dll" $py
}
[Environment]::SetEnvironmentVariable('GALLIUM_DRIVER', 'llvmpipe', 'Machine')

Set-Location C:\omnicad\clon
if (-not (Test-Path .venv\Scripts\python.exe)) { & "$py\python.exe" -m venv .venv }
.venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r requirements.txt -r requirements-dev.txt
if ($LASTEXITCODE) { throw 'fallo pip' }
'LISTO'
