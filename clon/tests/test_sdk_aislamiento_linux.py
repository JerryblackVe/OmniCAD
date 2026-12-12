"""P-271: pruebas de kernel reales, sin systemd, más inventario y denegación."""
import hashlib
import os
import shutil
import subprocess
import sys
import threading

import pytest

from omnicad import sdk_aislamiento_nativo as aislamiento


@pytest.fixture
def version(tmp_path):
    paquete = tmp_path / "paquete"
    paquete.mkdir()
    (paquete / "prueba").write_bytes(b"paquete")
    trabajo = tmp_path / "trabajo"
    trabajo.mkdir()
    (tmp_path / "ajeno").write_bytes(b"secreto sintetico")
    return paquete, trabajo


def test_inventario_exacto(version):
    paquete, _ = version
    inventario = {"prueba": hashlib.sha256(b"paquete").hexdigest()}
    aislamiento.verificar_version(paquete, inventario)
    (paquete / "prueba").write_bytes(b"cambio!")
    with pytest.raises(ValueError, match="modificados"):
        aislamiento.verificar_version(paquete, inventario)


@pytest.mark.parametrize("caso", ["extra", "directorio", "enlace", "duro", "ausente"])
def test_inventario_no_expone_extra(version, caso):
    paquete, _ = version
    inventario = {"prueba": hashlib.sha256(b"paquete").hexdigest()}
    if caso == "extra":
        (paquete / "extra").write_bytes(b"x")
    elif caso == "directorio":
        (paquete / "extra").mkdir()
    elif caso == "enlace":
        try:
            (paquete / "extra").symlink_to(paquete.parent / "ajeno")
        except OSError:
            pytest.skip("Sistema sin enlaces simbólicos")
    elif caso == "duro":
        os.link(paquete / "prueba", paquete / "extra")
    else:
        (paquete / "prueba").unlink()
    with pytest.raises(ValueError):
        aislamiento.verificar_version(paquete, inventario)


@pytest.mark.parametrize("plataforma, aisla", [("win32", True), ("win32", False), ("linux", False)])
def test_windows_con_appcontainer_o_job_object(monkeypatch, plataforma, aisla):
    """Criterio 4: en Windows corre con AppContainer, o con Job Object y aviso si la máquina no lo permite; el paquete
    Windows no corre en otro sistema. (El AppContainer real se prueba en test_sdk_contenedor_windows.py.)"""
    from omnicad import sdk_contenedor_windows as contenedor

    def comprobar():
        if not aisla:
            raise OSError("sin AppContainer")

    aislamiento._estado.cache_clear()
    monkeypatch.setattr(aislamiento.paquetes, "plataforma_actual", lambda: "win-amd64")
    monkeypatch.setattr(aislamiento.sys, "platform", plataforma)
    monkeypatch.setattr(contenedor, "comprobar", comprobar)
    try:
        windows = plataforma == "win32"
        assert aislamiento.estado_aislamiento() == {
            "platform": "win-amd64", "available": windows,
            "backend": ("appcontainer" if aisla else "job-object") if windows else None,
            "reason": None if windows else aislamiento.SIN_WINDOWS,
            "notice": aislamiento.AVISO_WINDOWS if windows and not aisla else None,
            **({"detail": "sin AppContainer"} if windows and not aisla else {})}
        assert aislamiento.usa_job_object() is windows
        assert aislamiento.usa_appcontainer() is (windows and aisla)
    finally:
        aislamiento._estado.cache_clear()


def test_control_no_disponible(monkeypatch):
    aislamiento._estado.cache_clear()
    monkeypatch.setattr(aislamiento.paquetes, "plataforma_actual", lambda: "linux-x64")

    def falla():
        raise OSError("systemd no disponible")

    monkeypatch.setattr(aislamiento, "_probar_linux", falla)
    monkeypatch.setattr(aislamiento, "_causa_linux", lambda: aislamiento.SIN_LINUX)
    try:
        assert not aislamiento.estado_aislamiento()["available"]
        assert aislamiento.estado_aislamiento()["reason"] == aislamiento.SIN_LINUX
    finally:
        aislamiento._estado.cache_clear()


@pytest.mark.parametrize("userns, sysctl, systemd, esperado", [
    (False, {"kernel/apparmor_restrict_unprivileged_userns": "1"}, True, "SIN_APPARMOR"),
    (False, {"user/max_user_namespaces": "0"}, True, "SIN_USERNS"),
    (False, {}, True, "SIN_LINUX"),
    (True, {"kernel/apparmor_restrict_unprivileged_userns": "1"}, False, "SIN_SYSTEMD"),
    (True, {}, True, "SIN_LINUX"),
])
def test_el_diagnostico_nombra_la_causa(monkeypatch, userns, sysctl, systemd, esperado):
    """P-389, con el sistema simulado: AppArmor, espacios de usuario apagados o falta de systemd."""
    monkeypatch.setattr(aislamiento.sys, "platform", "linux")
    monkeypatch.setattr(aislamiento, "_sysctl", lambda n: sysctl.get(n, ""))
    monkeypatch.setattr(aislamiento, "_corre", lambda argv: userns if argv[0].endswith("unshare") else systemd)
    motivo = aislamiento._causa_linux()
    assert motivo == getattr(aislamiento, esperado) and motivo.startswith("No disponible: ") and "\n" not in motivo


def _kernel(version, argv, *, confirmar=False):
    if not sys.platform.startswith("linux") or os.getuid() == 0:
        pytest.skip("Requiere Linux con usuario común")
    if not aislamiento._corre(aislamiento.PRUEBA_USERNS):      # B-1095: AppArmor o sysctl lo niegan; no se baja la protección
        pytest.skip("No disponible: el equipo no permite espacios de usuario (unshare)")
    paquete, trabajo = version
    try:
        with pytest.MonkeyPatch.context() as mp:      # conftest finge win-amd64 en todas las pruebas
            mp.setattr(aislamiento.paquetes, "plataforma_actual", lambda: "linux-x64")
            comando = aislamiento.envolver(paquete, trabajo, argv, confirmar=confirmar)
    except OSError as exc:
        pytest.skip(f"Backend Linux no disponible: {exc}")
    return subprocess.run(comando, stdin=subprocess.DEVNULL, capture_output=True, timeout=15, cwd=trabajo)


def test_kernel_prueba(version):
    r = _kernel(version, None)
    assert r.returncode == 0, r.stderr.decode(errors="replace")
    assert r.stdout == b"AISLAMIENTO_OK\n"
    paquete, trabajo = version
    assert (paquete / "prueba").read_bytes() == b"paquete"
    assert (trabajo / "prueba").read_bytes() == b"trabajo"
    assert (paquete.parent / "ajeno").read_bytes() == b"secreto sintetico"


_C = r'''
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/mount.h>
#include <sys/wait.h>
#include <sys/prctl.h>
#include <unistd.h>
static int bloqueado(const char *ruta) {
    int fd = open(ruta, O_RDONLY);
    if (fd < 0) return 1;
    close(fd); return 0;
}
int main(int argc, char **argv) {
    if (argc != 5 || !bloqueado(argv[1]) || !bloqueado("../ajeno")) return 1;
    if (symlink(argv[1], "/trabajo/enlace") || !bloqueado("/trabajo/enlace")) return 2;
    if (bloqueado("/paquete/prueba") || bloqueado("/trabajo/entrada.txt")) return 3;
    if (open("/paquete/prueba", O_WRONLY) >= 0 || open("/fuera", O_CREAT|O_WRONLY, 0600) >= 0) return 4;
    if (socket(AF_INET, SOCK_STREAM, 0) >= 0 || socket(AF_INET6, SOCK_STREAM, 0) >= 0
            || socket(AF_UNIX, SOCK_STREAM, 0) >= 0) return 5;
    if (unshare(CLONE_NEWUSER) == 0 || mount("tmpfs", "/trabajo", "tmpfs", 0, NULL) == 0) return 6;
    if (prctl(PR_GET_NO_NEW_PRIVS, 0, 0, 0, 0) != 1 || getenv("OMNICAD_SECRETO_PRUEBA")) return 7;
    if (!bloqueado("/home/prueba") || !bloqueado(argv[3]) || !bloqueado(argv[4])) return 11;
    pid_t pid = fork();
    if (pid < 0) return 8;
    if (pid == 0) _exit(!bloqueado(argv[1]) || socket(AF_INET, SOCK_STREAM, 0) >= 0);
    int estado;
    if (waitpid(pid, &estado, 0) != pid || !WIFEXITED(estado) || WEXITSTATUS(estado)) return 9;
    FILE *f = fopen(argv[2], "w");
    if (!f) return 10;
    fputs("aislado", f);
    fclose(f);
    return 0;
}
'''


def test_kernel_motor_e_hijo(version, monkeypatch):
    if not sys.platform.startswith("linux") or os.getuid() == 0:
        pytest.skip("Requiere Linux con usuario común")
    cc = shutil.which("cc")
    if not cc:
        pytest.skip("Prueba opcional: requiere compilador C del sistema")
    paquete, trabajo = version
    motor = paquete / "motor"
    subprocess.run([cc, "-x", "c", "-o", str(motor), "-"], input=_C.encode(), check=True, timeout=20)
    (trabajo / "entrada.txt").write_bytes(b"entrada")
    monkeypatch.setenv("OMNICAD_SECRETO_PRUEBA", "sintetico")
    casa, proc = os.path.expanduser("~"), f"/proc/{os.getpid()}/status"
    for ruta in (casa, proc):
        os.close(os.open(ruta, os.O_RDONLY))
    r = _kernel(version, [str(motor), str(paquete.parent / "ajeno"), str(trabajo / "salida.txt"), casa, proc])
    assert r.returncode == 0, (r.returncode, r.stderr.decode(errors="replace"))
    assert (trabajo / "salida.txt").read_text() == "aislado"
    assert (paquete / "prueba").read_bytes() == b"paquete"
    assert (paquete.parent / "ajeno").read_bytes() == b"secreto sintetico"


def test_inventario_cancelado(version):
    paquete, _ = version
    cancelar = threading.Event()
    cancelar.set()
    with pytest.raises(InterruptedError, match="cancelada"):
        aislamiento.verificar_version(paquete, {"prueba": hashlib.sha256(b"paquete").hexdigest()}, cancelar)


def test_rutas_no_ascii_y_enlace_del_anfitrion(tmp_path, monkeypatch):
    if not sys.platform.startswith("linux") or os.getuid() == 0:
        pytest.skip("Requiere Linux con usuario común")
    monkeypatch.setattr(aislamiento.paquetes, "plataforma_actual", lambda: "linux-x64")
    real = tmp_path / "carpeta ñ"
    real.mkdir()
    enlace = tmp_path / "enlace"
    enlace.symlink_to(real, target_is_directory=True)
    paquete, trabajo = enlace / "paquete", enlace / "trabajo"
    paquete.mkdir()
    trabajo.mkdir()
    comando = aislamiento.envolver(paquete, trabajo, [str(paquete / "motor"), str(trabajo / "salida ñ.txt")])
    assert comando[-4:] == [str(paquete.resolve()), str(trabajo.resolve()), "/paquete/motor", "/trabajo/salida ñ.txt"]


def test_estado_por_plataforma_y_cache(monkeypatch):
    aislamiento._estado.cache_clear()
    llamadas = []
    monkeypatch.setattr(aislamiento, "_probar_linux", lambda: llamadas.append(1) or True)
    try:
        monkeypatch.setattr(aislamiento.paquetes, "plataforma_actual", lambda: "linux-x64")
        assert aislamiento.estado_aislamiento()["available"]
        assert aislamiento.estado_aislamiento()["available"]
        assert llamadas == [1]
        monkeypatch.setattr(aislamiento.paquetes, "plataforma_actual", lambda: "win-amd64")
        assert aislamiento.estado_aislamiento()["available"] is (sys.platform == "win32")
        assert llamadas == [1]
    finally:
        aislamiento._estado.cache_clear()


def test_kernel_confirmacion(version):
    r = _kernel(version, None, confirmar=True)
    assert r.returncode == 0, r.stderr.decode(errors="replace")
    assert r.stdout == b"AISLAMIENTO_PREPARADO\nAISLAMIENTO_OK\n"


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Bibliotecas de sistema Linux")
def test_bibliotecas_no_modificables(tmp_path, monkeypatch):
    raiz = tmp_path / "lib"
    raiz.mkdir()
    (raiz / "libajena.so").write_bytes(b"ajena")
    (raiz / "libajena.so").chmod(0o666)
    monkeypatch.setattr(aislamiento, "_BIBLIOTECAS", (str(raiz),))
    # Aísla la validación de descendientes de la validación previa de ancestros.
    monkeypatch.setattr(aislamiento, "_ruta_sistema", lambda _: raiz)
    with pytest.raises(OSError, match="aislamiento Linux"):
        aislamiento._bibliotecas_sistema()


def test_cancelacion_archivo_vacio(version):
    paquete, _ = version
    (paquete / "prueba").write_bytes(b"")
    cancelar = threading.Event()
    cancelar.set()
    with pytest.raises(InterruptedError):
        aislamiento.verificar_version(paquete, {"prueba": hashlib.sha256(b"").hexdigest()}, cancelar)


def test_kernel_sin_confirmacion_si_falla_montaje(version):
    _, trabajo = version
    # Obstáculo sintético: el lanzador no puede preparar su raíz privada.
    (trabajo / ".aislamiento").mkdir()
    r = _kernel(version, None, confirmar=True)
    assert r.returncode == 125
    assert b"AISLAMIENTO_PREPARADO" not in r.stdout
    assert not (trabajo / "prueba").exists()
