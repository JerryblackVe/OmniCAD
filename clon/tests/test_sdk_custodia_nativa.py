"""P-281: caída abrupta del dueño, con motor, hijo y nieto reales."""
import json
import os
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

from omnicad import sdk_cola_nativa as cola
from omnicad import sdk_custodia_nativa as custodia

_DORMIR = "import time; time.sleep(120)"
_HIJO = ("import json,os,subprocess,sys,time; from pathlib import Path; "
         f"nieto=subprocess.Popen([sys.executable,'-c',{_DORMIR!r}]); "
         "Path(sys.argv[1]).write_text(json.dumps([int(sys.argv[2]),os.getpid(),nieto.pid])); time.sleep(120)")
_MOTOR = ("import os,subprocess,sys,time; "
          f"subprocess.Popen([sys.executable,'-c',{_HIJO!r},sys.argv[1],str(os.getpid())]); time.sleep(120)")
_LIMITES = {"seconds": 120, "cpu_seconds": 120, "memory_mb": 256, "disk_mb": 32}


def _hasta(condicion, plazo=15):
    fin = time.monotonic() + plazo
    while time.monotonic() < fin:
        if resultado := condicion():
            return resultado
        time.sleep(0.02)
    pytest.fail("No llegó la condición esperada")


def _vivo(pid):
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = k32.OpenProcess(0x1000, False, pid)
        if not handle:
            assert ctypes.get_last_error() == 87  # ERROR_INVALID_PARAMETER: PID inexistente
            return False
        try:
            codigo = wintypes.DWORD()
            assert k32.GetExitCodeProcess(handle, ctypes.byref(codigo))
            return codigo.value == 259
        finally:
            k32.CloseHandle(handle)
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except (FileNotFoundError, ProcessLookupError):
        return False


def _grupo_vivo(grupo):
    for ruta in Path("/proc").iterdir():
        if ruta.name.isdigit():
            try:
                campos = (ruta / "stat").read_text().rsplit(")", 1)[1].split()
                if int(campos[2]) == grupo and campos[0] not in ("Z", "X"):
                    return True
            except (FileNotFoundError, ProcessLookupError, PermissionError):
                continue
    return False


class MotorGrupoPrueba:
    """Solo prueba el protocolo de custodia con un grupo real; no sustituye el backend cgroup."""
    def __init__(self, argv, carpeta, entorno, limites, *, salida=None, sin_motor=None):
        self.carpeta = carpeta
        self.estado, self.mensaje, self.progreso, self.codigo, self.salida_motor = "corriendo", "", None, None, ""
        try:
            self.proceso = subprocess.Popen(argv, cwd=carpeta, env=entorno, start_new_session=True,
                                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL, close_fds=True)
        except OSError:
            sin_motor()
            raise
        self.cancelado = self.cortado = False

    def cancelar(self):
        self.cancelado = True
        (self.carpeta.parent.parent / "cancelacion_detectada").touch()

    def esperar(self, timeout=None):
        # El test controla cuándo se permite terminar, para observar la ventana de la carrera.
        if self.cancelado and (self.carpeta.parent.parent / "permitir_fin").exists():
            if not self.cortado:
                self.cortado = True
                try:
                    os.killpg(self.proceso.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                self.proceso.wait()
            if not _grupo_vivo(self.proceso.pid):
                self.estado, self.mensaje, self.codigo = "cancelado", "Tarea cancelada", self.proceso.returncode
        time.sleep(timeout or 0.01)
        return self.estado


class MotorFallaPrueba:
    def __init__(self, argv, carpeta, entorno, limites, *, salida=None, sin_motor=None):
        if argv == ["seguro"]:
            sin_motor()
        raise OSError("Fallo de arranque de prueba")


def _dueno(base, simulado):
    trabajo = base / "trabajos" / "000000000001"
    trabajo.mkdir(parents=True)
    turno = cola.Turno(cola.raiz(trabajo.parent), trabajo.name, exclusivo=True)
    if simulado:
        custodia._comando = lambda ruta: [sys.executable, str(Path(__file__).absolute()), "custodio", str(ruta)]
    entorno = {"PATH": str(Path(sys.executable).parent), "HOME": str(trabajo), "TMPDIR": str(trabajo),
               "LANG": "C.UTF-8"}
    if sys.platform == "win32":
        entorno.update(SystemRoot=os.environ["SystemRoot"], TEMP=str(trabajo), TMP=str(trabajo))
    # Usar el Python real, no el lanzador del venv que en Windows puede crear un proceso intermedio.
    python = getattr(sys, "_base_executable", sys.executable)
    motor = cola.EjecucionEnCola(trabajo, turno, lambda _: custodia.EjecucionCustodiada(
        turno.ruta, [python, "-c", _MOTOR, str(base / "pids.json")], trabajo, entorno, _LIMITES))
    motor.esperar()


def _prueba_caida(tmp_path, simulado):
    # Matar el intérprete dueño real, no el redirector del venv de Windows.
    python = getattr(sys, "_base_executable", sys.executable)
    entorno = {**os.environ, "PYTHONPATH": os.pathsep.join(str(Path(p).absolute()) for p in sys.path)}
    propietario = subprocess.Popen([python, str(Path(__file__).absolute()), "dueno", str(tmp_path),
                                    "grupo" if simulado else "real"], close_fds=True, env=entorno)
    siguiente = None
    pids = []
    try:
        def leer_pids():
            try:
                return json.loads((tmp_path / "pids.json").read_text())
            except (FileNotFoundError, ValueError):
                return None

        pids = _hasta(leer_pids, 30)
        assert len(pids) == 3 and all(_vivo(pid) for pid in pids)
        base = cola.raiz(tmp_path / "trabajos")
        siguiente = cola.Turno(base, "000000000002", exclusivo=True)
        assert not siguiente.intentar()
        propietario.kill()  # SIGKILL / TerminateProcess: no finally ni liberación voluntaria
        propietario.wait(timeout=10)
        if simulado:
            _hasta(lambda: (tmp_path / "cancelacion_detectada").exists())
            assert all(_vivo(pid) for pid in pids)
            assert not siguiente.intentar(), "Reutilizó el cupo con hijos vivos"
            assert cola.protegidos(base) == {"000000000001", "000000000002"}
            (tmp_path / "permitir_fin").touch()
        _hasta(siguiente.intentar, 30)
        # No hay espera después del turno: la prueba es precisamente la barrera de admisión.
        assert not any(_vivo(pid) for pid in pids)
        assert cola.protegidos(base) == {"000000000002"}
    finally:
        (tmp_path / "permitir_fin").touch()
        if propietario.poll() is None:
            propietario.kill()
        propietario.wait(timeout=10)
        if siguiente is not None:
            siguiente.cerrar()
        if pids:
            _hasta(lambda: not any(_vivo(pid) for pid in pids), 30)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Grupo real de prueba en Linux")
def test_el_custodio_no_carga_el_sdk_ni_numpy():
    """P-440: arrancar el custodio costaba ~300 ms por importar el boceto y su solver, que no usa. Un proceso aparte
    muestra qué carga `Ejecucion` (lo que el custodio importa) en frío."""
    codigo = ("import sys, omnicad.sdk_ejecutor_nativo; "
              "print(sorted(m for m in ('numpy', 'scipy', 'omnicad.sdk', 'omnicad.restricciones') if m in sys.modules))")
    hecho = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, timeout=120, check=True,
                           cwd=Path(custodia.__file__).resolve().parents[1])
    assert hecho.stdout.strip() == "[]"


@pytest.mark.skipif(not sys.platform.startswith("linux"),
                    reason="Grupo real de prueba con /proc y killpg: solo Linux; en Windows cubre la caída el Job Object (backend_produccion)")
def test_caida_dueno_grupo_real_barrera(tmp_path):
    _prueba_caida(tmp_path, True)


def _backend_disponible():
    if sys.platform == "win32":
        return True
    if not sys.platform.startswith("linux"):
        return False
    try:
        r = subprocess.run(["systemd-run", "--user", "--scope", "--quiet", "--collect", "true"],
                           capture_output=True, timeout=10)
        return r.returncode == 0 and stat.S_ISDIR(Path("/sys/fs/cgroup").stat().st_mode)
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.mark.skipif(not _backend_disponible(), reason="Hace falta Job Object o systemd de usuario con cgroup v2")
def test_caida_dueno_backend_produccion(tmp_path):
    _prueba_caida(tmp_path, False)


def test_custodio_sin_confirmacion_retiene_turno(tmp_path):
    primero = cola.Turno(tmp_path, "000000000001", exclusivo=True)
    assert primero.intentar()
    cola.armar_custodia(primero.ruta)
    segundo = cola.Turno(tmp_path, "000000000002")
    try:
        primero.cerrar()
        assert primero.ruta.exists() and not segundo.intentar()
        cola.confirmar_custodia(primero.ruta)
        assert segundo.intentar()
        assert not primero.ruta.exists()
    finally:
        primero.cerrar()
        segundo.cerrar()


def test_custodio_tardio_no_puede_arrancar(tmp_path):
    primero = cola.Turno(tmp_path, "000000000001", exclusivo=True)
    assert primero.intentar()
    primero.cerrar()
    with pytest.raises(ValueError, match="No hay turno"):
        cola.armar_custodia(primero.ruta)


def test_ticket_antiguo_activo_no_se_reclama(tmp_path):
    primero = cola.Turno(tmp_path, "000000000001", exclusivo=True)
    assert primero.intentar()
    (primero.ruta / "protocolo2").unlink()
    primero.cerrar()
    segundo = cola.Turno(tmp_path, "000000000002")
    try:
        assert not segundo.intentar()
        assert primero.ruta.exists()
    finally:
        segundo.cerrar()


@pytest.mark.parametrize("seguro", [True, False])
def test_fallo_arranque_libera_solo_con_prueba(tmp_path, monkeypatch, seguro):
    trabajo = tmp_path / "trabajos" / "000000000001"
    trabajo.mkdir(parents=True)
    base = cola.raiz(trabajo.parent)
    turno = cola.Turno(base, trabajo.name, exclusivo=True)
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(str(Path(p).absolute()) for p in sys.path))
    monkeypatch.setattr(custodia, "_comando", lambda ruta: [
        sys.executable, str(Path(__file__).absolute()), "custodio-fallo", str(ruta)])
    e = cola.EjecucionEnCola(trabajo, turno, lambda _: custodia.EjecucionCustodiada(
        turno.ruta, ["seguro" if seguro else "incierto"], trabajo, {}, _LIMITES))
    siguiente = cola.Turno(base, "000000000002")
    try:
        assert e.esperar(10) == "fallido"
        assert siguiente.intentar() is seguro
        assert trabajo.exists() is not seguro
        if not seguro:
            assert "cupo retenido" in e.mensaje
            # Solo el test sabe que no se creó ningún proceso en esta rama.
            cola.confirmar_custodia(turno.ruta)
            assert siguiente.intentar()
    finally:
        siguiente.cerrar()


def test_cgroup_eventos_recursivos(tmp_path):
    (tmp_path / "cgroup.procs").write_text("")
    eventos = tmp_path / "cgroup.events"
    eventos.write_text("populated 1\nfrozen 0\n")
    assert custodia.cgroup_poblado(tmp_path)  # un descendiente puede seguir poblado
    eventos.write_text("populated 0\nfrozen 0\n")
    assert not custodia.cgroup_poblado(tmp_path)
    eventos.write_text("frozen 0\n")
    with pytest.raises(OSError, match="población"):
        custodia.cgroup_poblado(tmp_path)
    eventos.unlink()
    with pytest.raises(FileNotFoundError):
        custodia.cgroup_poblado(tmp_path)
    assert not custodia.cgroup_poblado(tmp_path / "ya_retirado")


if __name__ == "__main__":
    if sys.argv[1] == "custodio":
        sys.exit(custodia.principal(sys.argv[2:], fabrica=MotorGrupoPrueba))
    if sys.argv[1] == "custodio-fallo":
        sys.exit(custodia.principal(sys.argv[2:], fabrica=MotorFallaPrueba))
    _dueno(Path(sys.argv[2]), sys.argv[3] == "grupo")


@pytest.mark.parametrize("es_python", [True, False])
def test_la_orden_lleva_si_el_motor_es_python_del_manifiesto(tmp_path, monkeypatch, es_python):
    """B-1090: la capacidad `registryRead` se decide por `python_engines`, no por el nombre del ejecutable."""
    ordenes = []
    monkeypatch.setattr(custodia, "_guardar", lambda ruta, datos: ordenes.append(datos))

    def sin_proceso(*a, **k):
        raise OSError("sin proceso")

    monkeypatch.setattr(custodia.subprocess, "Popen", sin_proceso)
    with pytest.raises(OSError, match="sin proceso"):
        custodia.EjecucionCustodiada(tmp_path, ["motor.exe"], tmp_path, {}, _LIMITES, es_python=es_python)
    assert ordenes[0]["es_python"] is es_python
