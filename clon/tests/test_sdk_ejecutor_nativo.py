"""P-268 etapa 2: motores nativos dentro de un objeto de trabajo de Windows. Cada prueba deja 0 procesos y 0
carpetas temporales. Los hijos son el Python base (`sys._base_executable`): el del venv es un lanzador."""
import importlib.util
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

import pytest
from _omplugin import escribir, manifiesto

from omnicad import sdk
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_gestor_nativo as gestor

WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Los objetos de trabajo son de Windows")
PY = getattr(sys, "_base_executable", sys.executable)
LIMITES = {"seconds": 30, "cpu_seconds": 30, "memory_mb": 256, "disk_mb": 50}


def _vivo(pid):
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    handle = k32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    codigo = ctypes.c_ulong()
    k32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(codigo))
    k32.CloseHandle(ctypes.c_void_p(handle))
    return codigo.value == 259                             # STILL_ACTIVE


def _muere(pid, segundos=10):
    fin = time.monotonic() + segundos
    while _vivo(pid) and time.monotonic() < fin:
        time.sleep(0.05)
    return not _vivo(pid)


def _correr(tmp_path, codigo, entrada_mb=0, **limites):
    carpeta = tmp_path / "trabajo"
    carpeta.mkdir()
    (carpeta / "entrada.stl").write_bytes(b"0" * entrada_mb * 2**20)
    entorno = {"SystemRoot": os.environ["SystemRoot"], "PATH": os.path.dirname(PY),
               "TEMP": str(carpeta), "TMP": str(carpeta)}
    return ejecutor.Ejecucion([PY, "-c", codigo], carpeta, entorno, {**LIMITES, **limites})


def _pid(ejecucion, segundos=10):
    fin = time.monotonic() + segundos
    while "pid " not in ejecucion.salida_motor and time.monotonic() < fin:
        time.sleep(0.05)
    return int(ejecucion.salida_motor.split("pid ")[1].split()[0])


_DORMIR = "import os,time;print('pid', os.getpid(), flush=True);time.sleep(60)"


@WINDOWS
def test_la_entrada_no_cuenta_para_el_tope_de_disco(tmp_path):
    ejecucion = _correr(tmp_path, "open('salida.stl','wb').write(b'1'*2**20)", entrada_mb=3, disk_mb=2)
    assert ejecucion.esperar(30) == "terminado"
    ejecucion.descartar()


@WINDOWS
def test_termina_lee_progreso_y_guarda_el_final(tmp_path):
    ejecucion = _correr(tmp_path, "print('x'*100000);print('PROGRESO 40', flush=True);print('fin')")
    assert ejecucion.esperar(30) == "terminado" and ejecucion.codigo == 0
    assert ejecucion.progreso == 0.4 and ejecucion.salida_motor.endswith("fin\r\n")
    assert len(ejecucion.salida_motor) <= ejecutor.TOPE_SALIDA
    assert ejecucion.carpeta.is_dir()            # el resultado queda para quien lo lea
    ejecucion.descartar()
    assert not ejecucion.carpeta.exists()


@WINDOWS
@pytest.mark.parametrize("como, limites, codigo, estado", [
    ("cancelar", {}, _DORMIR, "cancelado"),
    ("tiempo", {"seconds": 1}, _DORMIR, "tiempo"),
    ("memoria", {"memory_mb": 64}, "import os;print('pid', os.getpid(), flush=True);x=bytearray(300*2**20)", "memoria"),
    ("disco", {"disk_mb": 2}, "import os,time;print('pid', os.getpid(), flush=True)\n"
                              "with open('grande.bin','wb') as f:\n for _ in range(200): f.write(b'0'*2**20); f.flush();"
                              " time.sleep(0.01)\ntime.sleep(60)", "disco"),
])
def test_topes_cortan_y_no_dejan_nada(tmp_path, como, limites, codigo, estado):
    ejecucion = _correr(tmp_path, codigo, **limites)
    pid = _pid(ejecucion)
    if como == "cancelar":
        ejecucion.cancelar()
    assert ejecucion.esperar(30) == estado, ejecucion.salida_motor
    assert ejecucion.mensaje and _muere(pid)
    assert not ejecucion.carpeta.exists()       # sin resultados parciales ni temporales


@WINDOWS
def test_el_nieto_no_escapa_del_trabajo(tmp_path):
    codigo = ("import subprocess,sys,time\n"
              "n = subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\n"
              "print('pid', n.pid, flush=True)\n"
              "try:\n subprocess.Popen([sys.executable,'-c','0'], creationflags=0x01000000)\n print('escapo')\n"
              "except OSError:\n print('bloqueado')\n")
    ejecucion = _correr(tmp_path, codigo)
    nieto = _pid(ejecucion)
    assert ejecucion.esperar(30) == "terminado"
    assert "bloqueado" in ejecucion.salida_motor and "escapo" not in ejecucion.salida_motor
    assert _muere(nieto)                        # el motor terminó: el Job se lleva a sus hijos
    ejecucion.descartar()


@WINDOWS
def test_si_omnicad_se_cierra_el_motor_muere(tmp_path):
    carpeta = tmp_path / "trabajo"
    carpeta.mkdir()
    padre = (f"import os,sys,time\nsys.path[:0]={sys.path!r}\n"
             "from omnicad import sdk_ejecutor_nativo as e\n"
             f"x = e.Ejecucion([{PY!r}, '-c', {_DORMIR!r}], {str(carpeta)!r}, "
             "{'SystemRoot': os.environ['SystemRoot']}, " f"{LIMITES!r})\n"
             "while 'pid ' not in x.salida_motor: time.sleep(0.05)\n"
             "print(x.salida_motor, flush=True)\ntime.sleep(60)\n")
    proceso = subprocess.Popen([PY, "-c", padre], stdout=subprocess.PIPE, text=True)
    try:
        hijo = int(proceso.stdout.readline().split("pid ")[1].split()[0])
        assert _vivo(hijo)
        proceso.kill()                          # una caída: nadie llama a cancelar
        proceso.wait()
        assert _muere(hijo)
    finally:
        proceso.kill()
        proceso.stdout.close()


@WINDOWS
def test_sin_su_objeto_de_trabajo_el_motor_no_arranca(tmp_path, monkeypatch):
    lanzados = []
    original = subprocess.Popen

    def espiar(*args, **kwargs):
        lanzados.append(original(*args, **kwargs))
        return lanzados[-1]

    monkeypatch.setattr(ejecutor.subprocess, "Popen", espiar)
    monkeypatch.setattr(ejecutor._winapi()[2], "AssignProcessToJobObject", lambda *_: 0)
    marca = tmp_path / "corrio.txt"
    with pytest.raises(OSError, match="no se lanza sin sus controles"):
        _correr(tmp_path, f"open({str(marca)!r},'w').write('si')")
    assert lanzados and lanzados[0].poll() is not None
    assert not marca.exists()                   # estaba suspendido: no corrió ni una instrucción


def test_valor_argumento():
    real = {"type": "float", "label": "Escala", "default": 1.0, "min": 0.1, "max": 10}
    assert ejecutor.valor_argumento("escala", real, 2) == "2.0"
    for malo in (0.0, 11, float("nan"), "2", True):
        with pytest.raises(ValueError, match="entre 0.1 y 10"):
            ejecutor.valor_argumento("escala", real, malo)
    entero = {"type": "int", "label": "Pasos", "default": 3}
    assert ejecutor.valor_argumento("pasos", entero, 7) == "7"
    with pytest.raises(ValueError):
        ejecutor.valor_argumento("pasos", entero, 2.5)
    assert ejecutor.valor_argumento("b", {"type": "bool", "label": "B", "default": False}, True) == "true"
    opciones = {"type": "choice", "label": "Modo", "default": "a", "options": ["a", "b"]}
    assert ejecutor.valor_argumento("modo", opciones, "b") == "b"
    with pytest.raises(ValueError):
        ejecutor.valor_argumento("modo", opciones, "c; del *")


def test_limpiar_borra_solo_trabajos_viejos(monkeypatch, tmp_path):
    monkeypatch.setattr(ejecutor, "carpeta_datos", lambda: tmp_path)
    viejo, nuevo = tmp_path / "trabajos" / "viejo", tmp_path / "trabajos" / "nuevo"
    viejo.mkdir(parents=True)
    nuevo.mkdir()
    hace_mucho = time.time() - 3 * 3600
    os.utime(viejo, (hace_mucho, hace_mucho))
    ejecutor.limpiar()
    assert not viejo.exists() and nuevo.exists()


# --- la tarea de un plugin instalado ---

@pytest.fixture
def datos(monkeypatch, tmp_path):
    carpeta = tmp_path / "datos"
    for modulo in (sdk, gestor, ejecutor):
        monkeypatch.setattr(modulo, "carpeta_datos", lambda: carpeta)
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    return carpeta


def _instalar(tmp_path, motor=b"motor", **tarea):
    archivos = {"engines/motor.exe": motor}
    base = {"engine": "motor", "title": "Nombre", "input": None, "output": None, "command": [],
            "args": {"veces": {"type": "int", "label": "Veces", "default": 1, "min": 1, "max": 5}}}
    datos = manifiesto(archivos, permissions=["motores", "mallas", "aplicar_resultados"],
                       tasks={"nombre": {**base, **tarea}}, config={"precision": 3})
    gestor.instalar(escribir(tmp_path / "motor.omplugin", archivos, datos))


def test_fuera_de_windows_no_se_lanza(datos, monkeypatch):
    monkeypatch.setattr(gestor, "disponible", lambda: False)
    with pytest.raises(ValueError, match="Windows"):
        ejecutor.iniciar_tarea("motor", "nombre")


@WINDOWS
def test_deniega_por_defecto(datos, tmp_path):
    with pytest.raises(ValueError, match="no está instalado"):
        ejecutor.iniciar_tarea("motor", "nombre")
    _instalar(tmp_path, input="stl", command=["{entrada}"])
    with pytest.raises(PermissionError, match="no está autorizado"):
        ejecutor.iniciar_tarea("motor", "nombre")
    gestor.conceder("motor")
    for valores, entrada, mensaje in (({}, None, "pide un archivo"), ({"otro": 1}, __file__, "desconocidos"),
                                      ({"veces": 9}, __file__, "entre 1 y 5")):
        with pytest.raises(ValueError, match=mensaje):
            ejecutor.iniciar_tarea("motor", "nombre", valores, entrada)
    with pytest.raises(ValueError, match="no tiene la tarea"):
        ejecutor.iniciar_tarea("motor", "otra")
    assert not (datos / "trabajos").exists() or not any((datos / "trabajos").iterdir())


@WINDOWS
def test_lanza_el_motor_desde_su_carpeta_instalada(datos, tmp_path):
    hostname = os.path.join(os.environ["SystemRoot"], "System32", "hostname.exe")
    with open(hostname, "rb") as archivo:
        _instalar(tmp_path, motor=archivo.read())
    gestor.conceder("motor")
    ejecucion = ejecutor.iniciar_tarea("motor", "nombre")
    assert ejecucion.esperar(30) == "terminado", ejecucion.salida_motor
    assert ejecucion.salida_motor.strip() and ejecucion.codigo == 0
    assert (ejecucion.carpeta / "config.json").read_text(encoding="utf-8") == '{"precision": 3}'
    ejecucion.descartar()
    assert not any((datos / "trabajos").iterdir())


_EJEMPLO = Path(__file__).resolve().parents[2] / "ejemplos" / "plugins" / "motor_nativo"


def _stl(ruta, triangulos):
    with open(ruta, "wb") as archivo:
        archivo.write(b"\0" * 80 + struct.pack("<I", len(triangulos)))
        for triangulo in triangulos:
            archivo.write(struct.pack("<12fH", 0, 0, 0, *(c for v in triangulo for c in v), 0))


def _vertices(ruta):
    datos = Path(ruta).read_bytes()
    cantidad = struct.unpack_from("<I", datos, 80)[0]
    return [struct.unpack_from("<9f", datos, 84 + 50 * t + 12) for t in range(cantidad)]


@WINDOWS
@pytest.mark.skipif(not (_EJEMPLO / "target" / "release" / "motor.exe").is_file(),
                    reason="Falta compilar el ejemplo: cargo build --release --offline en ejemplos/plugins/motor_nativo")
def test_ejemplo_rust_exe_dll_recursos_y_config(datos, tmp_path):
    especificacion = importlib.util.spec_from_file_location("empaquetar", _EJEMPLO / "empaquetar.py")
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)
    gestor.instalar(modulo.empaquetar(tmp_path / "motor_nativo.omplugin"))
    gestor.conceder("motor_nativo")
    entrada = tmp_path / "pieza.stl"
    _stl(entrada, [((0, 0, 0), (10, 0, 0), (0, 10, 0)), ((0, 0, 0), (0, 10, 0), (0, 0, 10))])
    ejecucion = ejecutor.iniciar_tarea("motor_nativo", "escalar", {"escala": 2.0}, entrada)
    assert ejecucion.esperar(60) == "terminado", ejecucion.salida_motor
    assert "Motor de ejemplo de OmniCAD" in ejecucion.salida_motor       # leyó su recurso
    assert ejecucion.progreso == 1.0
    # config.json trae "centrar": true: escala alrededor del centro de la caja (5, 5, 5)
    assert _vertices(ejecucion.salida)[0] == pytest.approx((-5, -5, -5, 15, -5, -5, -5, 15, -5))
    ejecucion.descartar()
