"""P-268 etapa 2 y P-272: motores nativos dentro de un objeto de trabajo de Windows o de un grupo de control (cgroup
v2 de systemd) en Linux, con las mismas pruebas. Cada prueba deja 0 procesos y 0 carpetas temporales. Los hijos son
el Python base (`sys._base_executable`): el del venv es un lanzador."""
import importlib.util
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

import pytest
from _omplugin import escribir, id_valido, manifiesto

from omnicad import sdk
from omnicad import sdk_aislamiento_nativo as aislamiento
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_gestor_nativo as gestor
from omnicad import sdk_paquetes_nativos as paquetes

WIN = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")


def _hay_controles():
    """Windows siempre; Linux si systemd del usuario crea un «scope» (hace falta `systemctl --user` andando)."""
    if WIN:
        return True
    if not LINUX or not shutil.which("systemd-run"):
        return False
    try:
        return subprocess.run(["systemd-run", "--user", "--scope", "--quiet", "--collect", "true"],
                              capture_output=True, timeout=15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


_CONTROLES = _hay_controles()
LIMITES_SO = pytest.mark.skipif(not _CONTROLES, reason="Hace falta Windows, o Linux con systemd del usuario")
NATIVO = pytest.mark.skipif(not _CONTROLES, reason="Hace falta Windows, o Linux con aislamiento y systemd")
WINDOWS = pytest.mark.skipif(not WIN, reason="Los objetos de trabajo son de Windows")
# B-1095: donde AppArmor o sysctl niegan los espacios de usuario el motor Linux no arranca (no se baja la protección)
AISLADO = pytest.mark.skipif(LINUX and not aislamiento._corre(aislamiento.PRUEBA_USERNS),
                             reason="No disponible: el equipo no permite espacios de usuario (unshare)")
SOLO_LINUX = pytest.mark.skipif(not (LINUX and _CONTROLES), reason="Hace falta Linux con systemd del usuario")
PY = getattr(sys, "_base_executable", sys.executable)
LIMITES = {"seconds": 30, "cpu_seconds": 30, "memory_mb": 256, "disk_mb": 50}
# Cabecera ELF de 64 bits, little-endian, x86-64 (e_machine 0x3E en el byte 18).
_ELF = b"\x7fELF\x02\x01\x01" + bytes(11) + b"\x3e\x00" + bytes(44)


def _entorno(carpeta):
    if WIN:
        return {"SystemRoot": os.environ["SystemRoot"], "PATH": os.path.dirname(PY),
                "TEMP": str(carpeta), "TMP": str(carpeta)}
    return {"PATH": os.path.dirname(PY), "HOME": str(carpeta), "TMPDIR": str(carpeta)}


def _vivo(pid):
    if not WIN:
        try:                                                # el estado va después del nombre entre paréntesis
            estado = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except (OSError, IndexError):
            return False
        return estado != "Z"                               # un zombi ya no corre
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
    return ejecutor.Ejecucion([PY, "-c", codigo], carpeta, _entorno(carpeta), {**LIMITES, **limites})


def _pid(ejecucion, segundos=10):
    fin = time.monotonic() + segundos
    while "pid " not in ejecucion.salida_motor and time.monotonic() < fin:
        time.sleep(0.05)
    return int(ejecucion.salida_motor.split("pid ")[1].split()[0])


_DORMIR = "import os,time;print('pid', os.getpid(), flush=True);time.sleep(60)"


@LIMITES_SO
def test_la_entrada_no_cuenta_para_el_tope_de_disco(tmp_path):
    ejecucion = _correr(tmp_path, "open('salida.stl','wb').write(b'1'*2**20)", entrada_mb=3, disk_mb=2)
    assert ejecucion.esperar(30) == "terminado"
    ejecucion.descartar()


@LIMITES_SO
def test_termina_lee_progreso_y_guarda_el_final(tmp_path):
    ejecucion = _correr(tmp_path, "print('x'*100000);print('PROGRESO 40', flush=True);print('fin')")
    assert ejecucion.esperar(30) == "terminado" and ejecucion.codigo == 0
    assert ejecucion.progreso == 0.4 and ejecucion.salida_motor.endswith("fin" + os.linesep)
    assert len(ejecucion.salida_motor) <= ejecutor.TOPE_SALIDA
    assert ejecucion.carpeta.is_dir()            # el resultado queda para quien lo lea
    ejecucion.descartar()
    assert not ejecucion.carpeta.exists()


@LIMITES_SO
@pytest.mark.parametrize("como, limites, codigo, estado", [
    ("cancelar", {}, _DORMIR, "cancelado"),
    ("tiempo", {"seconds": 1}, _DORMIR, "tiempo"),
    ("cpu", {"cpu_seconds": 1}, "import os;print('pid', os.getpid(), flush=True)\nwhile True: pass", "cpu"),
    # bytes escritos, no `bytearray(n)`: en Linux las páginas en cero no ocupan memoria hasta que se tocan
    ("memoria", {"memory_mb": 64}, "import os;print('pid', os.getpid(), flush=True);x=b'1'*(300*2**20)", "memoria"),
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


@SOLO_LINUX
def test_el_nieto_en_otra_sesion_no_escapa_del_grupo(tmp_path):
    codigo = ("import subprocess,sys\n"
              "n = subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'], start_new_session=True)\n"
              "print('pid', n.pid, flush=True)\n")      # setsid + el padre se va: la vía común para quedar suelto
    ejecucion = _correr(tmp_path, codigo)
    nieto = _pid(ejecucion)
    assert ejecucion.esperar(30) == "terminado"
    assert _muere(nieto)                        # sigue en el cgroup: cgroup.kill se lo lleva
    ejecucion.descartar()


@LIMITES_SO
def test_si_omnicad_se_cierra_el_motor_muere(tmp_path):
    carpeta = tmp_path / "trabajo"
    carpeta.mkdir()
    padre = (f"import os,sys,time\nsys.path[:0]={sys.path!r}\n"
             "from omnicad import sdk_ejecutor_nativo as e\n"
             f"x = e.Ejecucion([{PY!r}, '-c', {_DORMIR!r}], {str(carpeta)!r}, "
             f"{_entorno(carpeta)!r}, {LIMITES!r})\n"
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


@LIMITES_SO
def test_sin_su_objeto_de_trabajo_el_motor_no_arranca(tmp_path, monkeypatch):
    lanzados = []
    original = subprocess.Popen

    def espiar(*args, **kwargs):
        lanzados.append(original(*args, **kwargs))
        return lanzados[-1]

    monkeypatch.setattr(ejecutor.subprocess, "Popen", espiar)
    if WIN:
        monkeypatch.setattr(ejecutor._winapi()[2], "AssignProcessToJobObject", lambda *_: 0)
    else:                                       # systemd acepta el tope pero el controlador no está delegado
        monkeypatch.setattr(ejecutor, "controles_cgroup", lambda *_: ["el tope de memoria"])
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


# --- piezas de Linux que se prueban en cualquier sistema ---

def _cgroup(tmp_path, **archivos):
    base = {"memory.max": "67108864", "pids.max": str(ejecutor.MAXIMO_PROCESOS), "memory.swap.max": "0",
            "cgroup.kill": "", "cpu.stat": "usage_usec 0", "cgroup.events": "populated 1"}
    for nombre, texto in {**base, **archivos}.items():
        if texto is not None:
            (tmp_path / nombre).write_text(texto + "\n", encoding="ascii")
    return tmp_path


@pytest.mark.parametrize("archivos, falta", [
    ({}, None),
    ({"memory.swap.max": None}, None),                     # sin intercambio en el sistema: no hace falta
    ({"memory.max": "max"}, "el tope de memoria"),         # systemd lo aceptó pero el controlador no está delegado
    ({"memory.max": None}, "el tope de memoria"),
    ({"pids.max": "max"}, "el tope de procesos"),
    ({"memory.swap.max": "max"}, "intercambio"),
    ({"cgroup.kill": None}, "matar el grupo"),
    ({"cpu.stat": None}, "la cuenta de CPU"),
    ({"cgroup.events": None}, "la cuenta de procesos"),
    ({"cgroup.events": "populated 0"}, "la cuenta de procesos"),
])
def test_controles_del_cgroup(tmp_path, archivos, falta):
    faltan = ejecutor.controles_cgroup(_cgroup(tmp_path, **archivos), 64 * 2**20)
    assert faltan == [] if falta is None else len(faltan) == 1 and falta in faltan[0]


def test_campo_de_un_archivo_del_cgroup():
    texto = "low 0\nhigh 0\nmax 3\noom 1\noom_kill 2\n"
    assert ejecutor._campo(texto, "oom_kill") == 2 and ejecutor._campo(texto, "oom") == 1
    assert ejecutor._campo(None, "oom_kill") == 0 and ejecutor._campo("", "usage_usec") == 0


def test_linux_sin_systemd_el_motor_no_arranca(tmp_path, monkeypatch):
    def falta(_):
        raise OSError("systemd ausente")

    monkeypatch.setattr(aislamiento, "_ruta_sistema", falta)
    with pytest.raises(OSError, match="no se lanza sin sus controles"):
        ejecutor._EjecucionLinux([PY, "-c", "0"], tmp_path, {}, LIMITES)


# --- la tarea de un plugin instalado ---

@pytest.fixture
def datos(monkeypatch, tmp_path):
    carpeta = tmp_path / "datos"
    for modulo in (sdk, gestor, ejecutor):
        monkeypatch.setattr(modulo, "carpeta_datos", lambda: carpeta)
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    if LINUX:                                   # el conftest deja los paquetes en win-amd64
        monkeypatch.setattr(paquetes, "plataforma_actual", lambda: "linux-x64")
    return carpeta


def _instalar(tmp_path, motor=_ELF, **tarea):
    ruta = "engines/motor.exe" if WIN else "engines/motor"
    archivos = {ruta: motor}
    base = {"engine": "motor", "title": "Nombre", "input": None, "output": None, "command": [],
            "args": {"veces": {"type": "int", "label": "Veces", "default": 1, "min": 1, "max": 5}}}
    datos = manifiesto(archivos, platform="win-amd64" if WIN else "linux-x64", engines={"motor": ruta},
                       permissions=["motores", "mallas", "aplicar_resultados"],
                       tasks={"nombre": {**base, **tarea}}, config={"precision": 3})
    gestor.instalar(escribir(tmp_path / "motor.omplugin", archivos, datos))


def test_fuera_de_windows_no_se_lanza(datos, monkeypatch):
    monkeypatch.setattr(gestor, "disponible", lambda: False)
    with pytest.raises(ValueError, match="No disponible"):
        ejecutor.iniciar_tarea("motor", "nombre")


@NATIVO
@AISLADO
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


@NATIVO
@AISLADO
def test_lanza_el_motor_desde_su_carpeta_instalada(datos, tmp_path):
    # En Windows el motor corre en el AppContainer LPAC (P-290): `hostname.exe` necesita el registro y ahí no corre.
    motor = os.path.join(os.environ["SystemRoot"], "System32", "cmd.exe") if WIN else shutil.which("uname")
    with open(motor, "rb") as archivo:
        _instalar(tmp_path, motor=archivo.read())
    gestor.conceder("motor")
    aislamiento._estado.cache_clear()
    assert not WIN or aislamiento.estado_aislamiento()["backend"] == "appcontainer"
    ejecucion = ejecutor.iniciar_tarea("motor", "nombre")
    assert ejecucion.esperar(30) == "terminado", ejecucion.salida_motor
    assert ejecucion.salida_motor.strip() and ejecucion.codigo == 0
    assert (ejecucion.carpeta / "config.json").read_text(encoding="utf-8") == '{"precision": 3}'
    ejecucion.descartar()
    assert not any((datos / "trabajos").iterdir())


def test_sin_appcontainer_corre_con_el_job_y_linux_sin_aislamiento_sigue_cerrado(datos, tmp_path, monkeypatch):
    """P-290: en Windows, si la máquina no puede aislar, la tarea corre con el Job Object y se avisa que no hay
    aislamiento de red ni de archivos; en Linux sin aislamiento sigue «No disponible: aislamiento Linux»."""
    aislamiento._estado.cache_clear()
    try:
        if WIN:
            from omnicad import sdk_contenedor_windows as contenedor

            def sin_contenedor():
                raise OSError("sin AppContainer")

            monkeypatch.setattr(contenedor, "comprobar", sin_contenedor)
            estado = aislamiento.estado_aislamiento()
            assert estado["available"] and estado["backend"] == "job-object"
            assert estado["reason"] is None and estado["notice"] == aislamiento.AVISO_WINDOWS
            hostname = os.path.join(os.environ["SystemRoot"], "System32", "hostname.exe")
            with open(hostname, "rb") as archivo:
                _instalar(tmp_path, motor=archivo.read())
            gestor.conceder("motor")
            ejecucion = ejecutor.iniciar_tarea("motor", "nombre")
            try:
                assert ejecucion.esperar(30) == "terminado", ejecucion.salida_motor
                assert ejecucion.salida_motor.strip() and ejecucion.codigo == 0
                resumen = gestor.resumen(gestor.instalados()["motor"])
                assert resumen["available"] and resumen["isolation_notice"] == aislamiento.AVISO_WINDOWS
            finally:
                ejecucion.descartar()
        # Linux sin aislamiento: se niega, también cuando esta prueba corre en Windows.
        monkeypatch.setattr(aislamiento.paquetes, "plataforma_actual", lambda: "linux-x64")
        monkeypatch.setattr(aislamiento, "_probar_linux", lambda: False)
        aislamiento._estado.cache_clear()
        estado = aislamiento.estado_aislamiento()
        assert not estado["available"] and estado["reason"] == aislamiento.SIN_LINUX
        assert estado["notice"] is None
        with pytest.raises(ValueError, match="aislamiento Linux"):
            ejecutor.iniciar_tarea("motor", "nombre")
    finally:
        aislamiento._estado.cache_clear()


_EJEMPLO = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "motor_nativo"


def _stl(ruta, triangulos):
    with open(ruta, "wb") as archivo:
        archivo.write(b"\0" * 80 + struct.pack("<I", len(triangulos)))
        for triangulo in triangulos:
            archivo.write(struct.pack("<12fH", 0, 0, 0, *(c for v in triangulo for c in v), 0))


def _vertices(ruta):
    datos = Path(ruta).read_bytes()
    cantidad = struct.unpack_from("<I", datos, 80)[0]
    return [struct.unpack_from("<9f", datos, 84 + 50 * t + 12) for t in range(cantidad)]


def _empaquetar():
    especificacion = importlib.util.spec_from_file_location("empaquetar", _EJEMPLO / "empaquetar.py")
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)
    return modulo


def test_ejemplo_empaqueta_para_linux(tmp_path):
    modulo = _empaquetar()
    datos = {ruta: _ELF if ruta == "engines/motor" else b"x" for ruta in modulo.archivos(linux=True)}
    ruta = escribir(tmp_path / "motor_nativo.omplugin", datos, modulo.manifiesto(datos, linux=True))
    leido = paquetes.inspeccionar(ruta, id_valido, plataforma="linux-x64")
    assert leido["platform"] == "linux-x64" and leido["engines"] == {"motor": "engines/motor"}
    assert "engines/libcalculo.so" in leido["files"]


@NATIVO
@AISLADO
@pytest.mark.skipif(not (_EJEMPLO / "target" / "release" / ("motor.exe" if WIN else "motor")).is_file(),
                    reason="Falta compilar el ejemplo: cargo build --release --offline en clon/tests/plugins_prueba/motor_nativo")
def test_ejemplo_rust_motor_biblioteca_recursos_y_config(datos, tmp_path):
    gestor.instalar(_empaquetar().empaquetar(tmp_path / "motor_nativo.omplugin", formato=1))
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



def test_p273_cancelar_preparacion_limpia(tmp_path, monkeypatch):
    import threading

    tarea = {"engine": "motor", "title": "Unir",
             "inputs": {n: {"format": "stl", "label": n} for n in ("a", "b")},
             "outputs": {"union": {"format": "stl", "label": "Unión"}}, "command": ["{a}", "{b}", "{union}"]}
    manifiesto = {"engines": {"motor": "engines/motor.exe" if WIN else "engines/motor"}, "tasks": {"unir": tarea}}
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"manifest": manifiesto, "sha256": "a" * 64}})
    monkeypatch.setattr(gestor, "concedido", lambda _: True)
    monkeypatch.setattr(gestor, "extraccion", lambda _: tmp_path / "paquete")
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: tmp_path / "trabajos")
    monkeypatch.setattr(ejecutor, "Ejecucion", lambda *a, **k: pytest.fail("No debe lanzar el motor"))
    cancelacion = threading.Event()

    def copiar_b(ruta):
        ruta.write_bytes(b"b")
        cancelacion.set()

    with pytest.raises(InterruptedError, match="Tarea cancelada"):
        ejecutor.iniciar_tarea("motor", "unir", entradas={"a": lambda p: p.write_bytes(b"a"), "b": copiar_b},
                               cancelacion=cancelacion)
    assert not any((tmp_path / "trabajos").iterdir())


def test_linux_con_systemd_viejo_se_pide_sin_oompolicy(monkeypatch):
    """B-1125: el systemd de Ubuntu 22.04 rechaza `OOMPolicy` en un scope; se reintenta sin ella. Otro error no."""
    pedidos, falla = [], ["Unknown assignment: OOMPolicy=continue"]

    def lanzar(self, argv, entorno):
        pedidos.append(self._politica_oom)
        if falla:
            raise ejecutor.ControlesNoDisponibles(f"No se pudo crear el grupo de control ({falla.pop()})")

    clase = ejecutor._EjecucionLinux
    monkeypatch.setattr(clase, "_politica_oom", ("-p", "OOMPolicy=continue"))   # en 22.04 otra prueba ya la vació
    monkeypatch.setattr(clase, "_lanzar_en_grupo", lanzar)
    clase.__new__(clase)._lanzar([], {})
    assert pedidos == [("-p", "OOMPolicy=continue"), ()]
    falla.append("systemd no respondió")
    with pytest.raises(ejecutor.ControlesNoDisponibles, match="no respondió"):
        clase.__new__(clase)._lanzar([], {})
    assert len(pedidos) == 3
