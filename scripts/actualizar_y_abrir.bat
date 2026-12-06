@echo off
rem Deja OmniCAD en la version mas nueva entre GitHub, la PC y la VPS y abre la app.
rem Si cambio la parte en Rust la recompila; si cambiaron las dependencias las instala.
rem Si no hay conexion o hay cambios locales, abre la version que ya esta en la PC.
chcp 65001 >nul
title OmniCAD - actualizar y abrir
cd /d D:\PROGRAMA || goto :fin

for /f %%b in ('git branch --show-current') do set "RAMA=%%b"
if /i not "%RAMA%"=="main" (
    echo [!] La PC esta en la rama "%RAMA%", no en main: no actualizo.
    goto :aviso
)

:revisar_abierta
rem La app se lanza con pythonw.exe: tasklist responde al instante (Get-CimInstance se colgaba con la PC cargada).
"%SystemRoot%\System32\tasklist.exe" /FI "IMAGENAME eq pythonw.exe" 2>nul | "%SystemRoot%\System32\find.exe" /i "pythonw.exe" >nul
if not errorlevel 1 (
    echo [!] OmniCAD esta abierto. Guarda, cerralo y apreta una tecla para seguir.
    pause >nul
    goto :revisar_abierta
)

echo Buscando la version mas nueva (GitHub, PC y VPS)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0ultima_version.ps1"
for /f "delims=" %%v in ('git log -1 --format^="%%h %%cd %%s" --date^=format:"%%d/%%m %%H:%%M"') do echo Version: %%v

rem --- Dependencias de Python: solo si cambio requirements.txt ---
set "REQ=" & set "REQ_HECHO="
for /f %%h in ('git log -1 --format^=%%H -- clon/requirements.txt') do set "REQ=%%h"
if exist clon\.venv\.requisitos_instalados set /p REQ_HECHO=<clon\.venv\.requisitos_instalados
if not "%REQ%"=="%REQ_HECHO%" (
    echo Instalando dependencias nuevas...
    clon\.venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r clon\requirements.txt && (>clon\.venv\.requisitos_instalados echo %REQ%)
)

rem --- Modulo en Rust: solo si cambio clon/rust ---
set "RUST=" & set "RUST_HECHO="
for /f %%h in ('git log -1 --format^=%%H -- clon/rust') do set "RUST=%%h"
if exist clon\rust\target\.compilado set /p RUST_HECHO=<clon\rust\target\.compilado
if not "%RUST%"=="%RUST_HECHO%" (
    echo Compilando la parte en Rust, puede tardar unos minutos...
    pushd clon\rust
    if not exist target mkdir target
    del /q target\_rs_viejo_*.pyd 2>nul
    rem Windows no deja pisar un .pyd en uso (el MCP de OmniCAD lo tiene cargado), pero si renombrarlo.
    if exist ..\omnicad\_rs.cp312-win_amd64.pyd move /y ..\omnicad\_rs.cp312-win_amd64.pyd target\_rs_viejo_%RANDOM%.pyd >nul
    ..\.venv\Scripts\python.exe -m maturin develop --release -q && (>target\.compilado echo %RUST%)
    if errorlevel 1 echo [!] No pude compilar Rust: la app usa la version en Python, mas lenta.
    popd
)
goto :abrir

:aviso
echo     Abro la version que ya esta en la PC.
timeout /t 6 >nul

:abrir
if defined OMNICAD_NO_ABRIR goto :fin
start "" /d D:\PROGRAMA\clon D:\PROGRAMA\clon\.venv\Scripts\pythonw.exe OmniCAD.py

:fin
