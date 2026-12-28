#!/usr/bin/env bash
# Windows 11 de prueba dentro del servidor de Oracle (QEMU/KVM). Se corre EN el servidor.
# Uso: winvm.sh instalar | arrancar | apagar | estado | foto [png] | ssh [cmd] | codigo [rev] | preparar | ventana <cmd> | suite [rev]
# Todo vive en ~/winvm (fuera del repo). Puertos solo en 127.0.0.1: SSH 2222 (WINVM_SSH), pantalla VNC 5901
# (WINVM_VNC=1 es 5900+1). Segunda VM: WINVM_DIR=~/winvm-mouse WINVM_SSH=2223 WINVM_VNC=2
# WINVM_NUCLEOS=4 WINVM_MEMORIA=10G (las dos juntas entran justo en los 12 hilos del servidor).
set -euo pipefail
AQUI="$(cd "$(dirname "$0")" && pwd)"
DIR="${WINVM_DIR:-$HOME/winvm}"
NUCLEOS="${WINVM_NUCLEOS:-8}"
MEMORIA="${WINVM_MEMORIA:-16G}"
PUERTO="${WINVM_SSH:-2222}"
VNC="${WINVM_VNC:-1}"

viva() { [ -f "$DIR/qemu.pid" ] && kill -0 "$(cat "$DIR/qemu.pid")" 2>/dev/null; }

monitor() {  # manda un comando al monitor de QEMU
    python3 - "$DIR/mon.sock" "$*" <<'PY'
import socket, sys, time
s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); s.settimeout(5)
def hasta_prompt():
    b = b""
    while b"(qemu) " not in b:
        b += s.recv(4096)
hasta_prompt(); s.sendall((sys.argv[2] + "\n").encode()); hasta_prompt()
PY
}

arrancar() {  # args extra para qemu (CD de instalacion)
    if viva; then echo "ya esta prendida"; return 0; fi
    rm -f "$DIR/mon.sock"
    # setpriv: qemu corre como este usuario, con el grupo kvm solo para este proceso (no toca los grupos).
    sudo setpriv --reuid="$(id -u)" --regid="$(id -g)" --groups="$(getent group kvm | cut -d: -f3)" -- \
        nice -n 19 qemu-system-x86_64 \
        -enable-kvm -machine q35 -cpu host,hv_relaxed,hv_vapic,hv_spinlocks=0x1fff,hv_time \
        -smp "$NUCLEOS" -m "$MEMORIA" -rtc base=localtime \
        -drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd \
        -drive if=pflash,format=raw,file="$DIR/uefi_vars.fd" \
        -drive if=none,id=disco,file="$DIR/disco.qcow2",format=qcow2 -device ide-hd,drive=disco,bus=ide.0,bootindex=0 \
        -netdev user,id=red,hostfwd=tcp:127.0.0.1:"$PUERTO"-:22 -device e1000e,netdev=red \
        -device VGA,edid=on,xres=1920,yres=1080 -device qemu-xhci -device usb-tablet \
        -display none -vnc 127.0.0.1:"$VNC" \
        -monitor unix:"$DIR/mon.sock",server,nowait -pidfile "$DIR/qemu.pid" -daemonize "$@"
}

instalar() {
    [ -e "$DIR/disco.qcow2" ] && { echo "ya hay un disco en $DIR/disco.qcow2: borralo a mano para reinstalar" >&2; exit 1; }
    [ -f "$DIR/win.iso" ] || { echo "falta $DIR/win.iso (Windows de evaluacion)" >&2; exit 1; }
    [ -f "$DIR/id_vm" ] || ssh-keygen -q -t ed25519 -N "" -f "$DIR/id_vm"
    local tmp; tmp="$(mktemp -d)"
    cp "$AQUI/autounattend.xml" "$AQUI/setup.ps1" "$DIR/id_vm.pub" "$tmp/"
    genisoimage -quiet -J -r -V UNATTEND -o "$DIR/unattend.iso" "$tmp"
    rm -rf "$tmp"
    cp /usr/share/OVMF/OVMF_VARS_4M.fd "$DIR/uefi_vars.fd"
    qemu-img create -q -f qcow2 "$DIR/disco.qcow2" 80G
    arrancar -drive if=none,id=cd0,media=cdrom,file="$DIR/win.iso",readonly=on -device ide-cd,drive=cd0,bus=ide.1,bootindex=1 \
             -drive if=none,id=cd1,media=cdrom,file="$DIR/unattend.iso",readonly=on -device ide-cd,drive=cd1,bus=ide.2
    # El CD pide "apreta una tecla para arrancar".
    for _ in $(seq 15); do sleep 1; monitor sendkey ret; done
}

apagar() {
    viva || { echo "ya esta apagada"; return 0; }
    monitor system_powerdown
    for _ in $(seq 90); do viva || return 0; sleep 2; done
    echo "no se apago en 180 s; PID $(cat "$DIR/qemu.pid")" >&2; return 1
}

entrar() {
    ssh -i "$DIR/id_vm" -p "$PUERTO" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
        -o LogLevel=ERROR -o ConnectTimeout=30 -o ServerAliveInterval=60 tester@127.0.0.1 "$@"
}

subir() {  # subir <archivo local> <destino en Windows, con />
    scp -q -i "$DIR/id_vm" -P "$PUERTO" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR \
        "$1" "tester@127.0.0.1:$2"
}

# Copia el codigo de un commit del repo del servidor a C:\omnicad (nunca lo que esta fuera de git).
codigo() {
    local repo="${WINVM_REPO:-$HOME/OmniCAD}" rev="${1:-main}"
    git -C "$repo" archive --format=tar -o "$DIR/codigo.tar" "$rev"
    subir "$DIR/codigo.tar" C:/codigo.tar
    entrar "if (Test-Path C:\\omnicad) { Get-ChildItem C:\\omnicad\\clon -Exclude .venv | Remove-Item -Recurse -Force }
            New-Item -ItemType Directory -Force C:\\omnicad | Out-Null; tar.exe -xf C:\\codigo.tar -C C:\\omnicad"
    # El modulo de Rust no se compila aca: es el .pyd de la PC. rs.arbol guarda de que clon/rust salio.
    [ -f "$DIR/rs.pyd" ] || { echo "⚠ sin modulo de Rust: copia el .pyd de la PC a $DIR/rs.pyd"; return 0; }
    subir "$DIR/rs.pyd" C:/omnicad/clon/omnicad/_rs.cp312-win_amd64.pyd
    [ "$(git -C "$repo" rev-parse "$rev:clon/rust")" = "$(cat "$DIR/rs.arbol" 2>/dev/null)" ] ||
        echo "⚠ clon/rust de $rev no es el del .pyd: recompilalo en la PC y volve a copiarlo (rs.pyd y rs.arbol)"
}

preparar() {
    subir "$AQUI/provisionar.ps1" C:/provisionar.ps1
    entrar "powershell -NoProfile -ExecutionPolicy Bypass -File C:\\provisionar.ps1"
}

# Desde SSH no se ven ventanas: lo que abre la app corre como tarea en el escritorio con sesion iniciada.
ventana() {
    printf '@echo off\r\ncd /d C:\\omnicad\\clon\r\n%s > C:\\tarea.log 2>&1\r\necho %%errorlevel%% > C:\\tarea.fin\r\n' "$*" >"$DIR/tarea.cmd"
    subir "$DIR/tarea.cmd" C:/tarea.cmd
    entrar "Remove-Item C:\\tarea.fin -ErrorAction SilentlyContinue
            schtasks /create /tn omnicad /tr C:\\tarea.cmd /sc once /st 00:00 /it /rl highest /f | Out-Null
            schtasks /run /tn omnicad | Out-Null
            for (\$i = 0; \$i -lt ${WINVM_PLAZO:-900} -and -not (Test-Path C:\\tarea.fin); \$i += 5) { Start-Sleep 5 }
            ${WINVM_VER:-Get-Content C:\\tarea.log -Tail 30}
            if (-not (Test-Path C:\\tarea.fin)) { 'SIN TERMINAR'; exit 124 }; exit [int](Get-Content C:\\tarea.fin)"
}

# Humo y suite completa de un commit, informe en $DIR/ultima.txt. Lanzar con nohup: tarda horas.
suite() {
    local rev="${1:-main}" py='.venv\Scripts\python.exe'
    { echo "commit $(git -C "${WINVM_REPO:-$HOME/OmniCAD}" rev-parse --short "$rev")  $(date)"
      codigo "$rev"
      echo "== humo"; ventana "$py OmniCAD.py --prueba-humo" || echo "humo FALLA ($?)"
      echo "== suite (6 partes, 3 a la vez, cada archivo en su proceso)"
      entrar "Remove-Item C:\\suite_*.log -ErrorAction SilentlyContinue"
      local ci="$py ..\\scripts\\ci_tests.py" ver="-Pattern '^=== (FALLA|Fallas)|^FAILED' | % Line" carriles="" n
      for n in 0 1 2; do carriles+="${carriles:+ | }($ci $n & $ci $((n + 3))) > C:\\suite_$n.log 2>&1"; done
      WINVM_PLAZO=43200 WINVM_VER="Select-String C:\\suite_?.log $ver" ventana "($carriles)" >"$DIR/carriles.txt" ||
          echo "suite salida $?"
      cat "$DIR/carriles.txt"
      n="$(grep -c '^=== Fallas' "$DIR/carriles.txt" || true)"
      [ "$n" = 6 ] || echo "⚠ suite INCOMPLETA: terminaron $n de 6 partes (registros en C:\\suite_*.log)"
      # Lo que fallo en paralelo se repite de a una: solo lo que falle aca queda rojo.
      local rojos; rojos="$(sed -n 's|^=== FALLA \(test_[^:]*\.py\):.*|tests/\1|p' "$DIR/carriles.txt" | tr '\n' ' ')"
      if [ -n "$rojos" ]; then
          echo "== de a una las que fallaron en paralelo"
          WINVM_PLAZO=43200 WINVM_VER="Select-String C:\\tarea.log $ver" ventana "$ci $rojos" || echo "rojas, salida $?"
      fi
      echo "FIN $(date)"
    } >"$DIR/ultima.txt" 2>&1
}

case "${1:-}" in
    suite) suite "${2:-main}" ;;
    ventana) shift; ventana "$@" ;;
    instalar) instalar ;;
    codigo) codigo "${2:-main}" ;;
    preparar) preparar ;;
    arrancar) arrancar ;;
    apagar) apagar ;;
    estado) if viva; then echo "prendida (PID $(cat "$DIR/qemu.pid"))"; else echo apagada; fi ;;
    foto) viva || { echo apagada >&2; exit 1; }; monitor screendump "${2:-$DIR/pantalla.png}" -f png; echo "${2:-$DIR/pantalla.png}" ;;
    ssh) shift; entrar "$@" ;;
    *) sed -n '2,5p' "$0" >&2; exit 2 ;;
esac
