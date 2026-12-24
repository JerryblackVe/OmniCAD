"""P-290: aislamiento AppContainer/LPAC de los motores nativos en Windows, probado de verdad (sin simulaciones):
el motor es un CPython mínimo copiado del Python base de esta máquina que corre dentro del Job Object."""
import ctypes
import json
import os
import shutil
import socket
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_sdk_ejecutor_nativo import _muere, _pid

from omnicad import sdk_aislamiento_nativo as aislamiento
from omnicad import sdk_ejecutor_nativo as ejecutor

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="AppContainer es de Windows")

LIMITES = {"seconds": 60, "cpu_seconds": 60, "memory_mb": 512, "disk_mb": 50}
_BASE = Path(getattr(sys, "_base_executable", sys.executable)).parent

# Lo que el motor cuenta de sí mismo; con `hijo == "1"` repite lo mismo desde un proceso hijo suyo.
_SONDA = r"""
import ctypes, json, os, socket, subprocess, sys
from ctypes import wintypes as w
def token(clase):
    k, a = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32")
    k.GetCurrentProcess.restype = w.HANDLE
    a.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    a.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    h, v, n = w.HANDLE(), ctypes.create_string_buffer(4096), w.DWORD()
    a.OpenProcessToken(k.GetCurrentProcess(), 8, ctypes.byref(h))
    if not a.GetTokenInformation(h, clase, v, 4096, ctypes.byref(n)):
        return None
    return v.raw[:n.value]
def abre(ruta, modo="rb"):
    try:
        open(ruta, modo).close()
        return "ABRE"
    except OSError:
        return "NO"
def lista(ruta):
    try:
        os.listdir(ruta)
        return "ABRE"
    except OSError:
        return "NO"
def red(puerto):
    try:
        s = socket.socket()
        s.settimeout(3)
        s.connect(("127.0.0.1", puerto))
        s.close()
        return "CONECTA"
    except OSError:
        return "NO"
ajeno, escritorio, documentos, puerto, hijo, codigo = sys.argv[1:7]
r = {"es_appcontainer": int.from_bytes(token(29), "little"),
     "lpac": int("WIN://NOALLAPPPKG".encode("utf-16-le") in token(39)), "ajeno": abre(ajeno), "escritorio": lista(escritorio),
     "documentos": lista(documentos), "red": red(int(puerto)), "cwd_escribe": abre("salida.txt", "wb"),
     "temp_escribe": abre(os.path.join(os.environ["TEMP"], "t"), "wb"),
     "paquete_escribe": abre(os.path.join(os.path.dirname(sys.executable), "x"), "wb"),
     "entrada": open("entrada.txt").read()}
if hijo == "1":
    h = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", codigo, ajeno, escritorio, documentos, puerto, "0",
                        codigo], capture_output=True, text=True)
    r["hijo"] = json.loads(h.stdout) if h.stdout.startswith("{") else h.stdout + h.stderr
print(json.dumps(r))
"""


@pytest.fixture(scope="module")
def motor(tmp_path_factory):
    """Un CPython mínimo: el ejecutable y sus bibliotecas, la biblioteca estándar en un zip y las DLL justas."""
    destino = tmp_path_factory.mktemp("motor") / "runtime"
    destino.mkdir()
    dll = next(p for p in _BASE.glob("python3*.dll") if p.name != "python3.dll")
    for origen in (_BASE / "python.exe", dll, _BASE / "vcruntime140.dll", _BASE / "vcruntime140_1.dll"):
        if origen.is_file():
            shutil.copy(origen, destino)
    for nombre in ("_socket.pyd", "select.pyd", "_ctypes.pyd", "libffi-8.dll"):
        shutil.copy(_BASE / "DLLs" / nombre, destino)
    with zipfile.ZipFile(destino / f"{dll.stem}.zip", "w", zipfile.ZIP_STORED) as z:
        for p in (_BASE / "Lib").rglob("*.py"):
            rel = p.relative_to(_BASE / "Lib")
            if rel.parts[0] not in ("test", "site-packages", "idlelib", "tkinter", "turtledemo", "lib2to3", "ensurepip"):
                z.write(p, rel.as_posix())
    (destino / f"{dll.stem}._pth").write_text(f"{dll.stem}.zip\n.\n")
    return destino


def _correr(motor, trabajo, codigo, *argumentos, plugin=None, **limites):
    """Lanza `codigo` como lo hace `iniciar_tarea`: permisos mínimos, AppContainer LPAC y Job Object."""
    from omnicad import sdk_contenedor_windows as contenedor

    trabajo.mkdir(exist_ok=True)
    (trabajo / "entrada.txt").write_text("hola", encoding="utf-8")
    contenedor.preparar(motor, trabajo, plugin=contenedor.de_motor(plugin))
    sistema = os.environ["SystemRoot"]
    entorno = {"SystemRoot": sistema, "PATH": sistema, "TEMP": str(trabajo), "TMP": str(trabajo)}
    argv = [str(motor / "python.exe"), "-I", "-S", "-B", "-c", codigo, *argumentos]
    return ejecutor.Ejecucion(argv, trabajo, entorno, {**LIMITES, **limites}, confirmar_aislamiento=True,
                              es_python=True, plugin=plugin)


@pytest.fixture(scope="module")
def informe(motor, tmp_path_factory):
    """Una corrida de la sonda con un hijo, mientras un servidor local espera a que alguien lo toque."""
    base = tmp_path_factory.mktemp("afuera")
    ajeno = base / "personal.txt"
    ajeno.write_text("no me abras", encoding="utf-8")
    inicio = Path.home()
    with socket.socket() as servidor:
        servidor.bind(("127.0.0.1", 0))
        servidor.listen(5)
        servidor.settimeout(0.2)
        ejecucion = _correr(motor, base / "trabajo", _SONDA, str(ajeno), str(inicio / "Desktop"),
                            str(inicio / "Documents"), str(servidor.getsockname()[1]), "1", _SONDA)
        estado, salida = ejecucion.esperar(90), ejecucion.salida_motor
        assert estado == "terminado", salida
        conexiones = 0
        try:
            while servidor.accept():
                conexiones += 1
        except OSError:
            pass
        resultado = json.loads(salida.strip().splitlines()[-1])
        resultado.update(conexiones=conexiones, salida_en_trabajo=(base / "trabajo" / "salida.txt").is_file(),
                         ajeno_intacto=ajeno.read_text(encoding="utf-8") == "no me abras")
        ejecucion.descartar()
    return resultado


def test_el_token_del_motor_es_appcontainer_de_privilegios_reducidos(informe):
    assert informe["es_appcontainer"] == 1 and informe["lpac"] == 1


def test_entrada_y_salida_van_solo_por_la_carpeta_del_trabajo(informe):
    assert informe["entrada"] == "hola" and informe["cwd_escribe"] == "ABRE" and informe["salida_en_trabajo"]
    assert informe["temp_escribe"] == "ABRE"            # su TEMP vive dentro de la carpeta del trabajo
    assert informe["paquete_escribe"] == "NO"           # el paquete se lee y se ejecuta, no se modifica


def test_no_abre_archivos_personales(informe):
    assert informe["ajeno"] == informe["escritorio"] == informe["documentos"] == "NO"
    assert informe["ajeno_intacto"]


def test_no_tiene_red(informe):
    assert informe["red"] == "NO" and informe["conexiones"] == 0


def test_los_procesos_hijos_heredan_el_aislamiento(informe):
    hijo = informe["hijo"]
    assert isinstance(hijo, dict), hijo
    assert hijo["es_appcontainer"] == 1 and hijo["lpac"] == 1
    assert hijo["ajeno"] == hijo["escritorio"] == hijo["documentos"] == "NO" and hijo["red"] == "NO"
    assert hijo["entrada"] == "hola"


def test_es_lpac_y_no_hereda_el_permiso_de_todos_los_paquetes(motor, tmp_path):
    """Un AppContainer común lee lo que se concede a «TODOS LOS PAQUETES DE APLICACIÓN» (S-1-15-2-1); el LPAC no."""
    from omnicad import sdk_contenedor_windows as contenedor

    de_todos, propio = tmp_path / "de_todos.txt", tmp_path / "propio.txt"
    for archivo in (de_todos, propio):
        archivo.write_text("x", encoding="utf-8")
    subprocess.run(["icacls", str(de_todos), "/grant", "*S-1-15-2-1:(R)"], check=True, capture_output=True)
    contenedor._dar_permiso(propio, contenedor._LEER_EJECUTAR)       # control: al SID del motor sí le toca
    codigo = ("import sys\nfor r in sys.argv[1:]:\n try:\n  open(r,'rb').close()\n  print('ABRE', flush=True)\n"
              " except OSError:\n  print('NO', flush=True)")
    ejecucion = _correr(motor, tmp_path / "trabajo", codigo, str(de_todos), str(propio))
    assert ejecucion.esperar(60) == "terminado", ejecucion.salida_motor
    assert ejecucion.salida_motor.split() == ["NO", "ABRE"]
    ejecucion.descartar()


def test_concede_aunque_todos_ya_tenga_acceso(motor, tmp_path):
    """«Todos» no cuenta para un AppContainer: una carpeta que solo lo tiene a él se concede igual, no se saltea."""
    from omnicad import sdk_contenedor_windows as contenedor

    carpeta = tmp_path / "solo_todos"
    carpeta.mkdir()
    (carpeta / "a.txt").write_text("x", encoding="utf-8")
    subprocess.run(["icacls", str(carpeta), "/inheritance:r", "/grant", "*S-1-1-0:(OI)(CI)F"], check=True,
                   capture_output=True)
    codigo = "import sys\ntry:\n open(sys.argv[1],'rb').close()\n print('ABRE')\nexcept OSError:\n print('NO')"
    antes = _correr(motor, tmp_path / "t1", codigo, str(carpeta / "a.txt"))
    assert antes.esperar(60) == "terminado" and antes.salida_motor.split() == ["NO"]    # control: sin permiso propio
    antes.descartar()
    contenedor._dar_permiso(carpeta, contenedor._LEER_EJECUTAR)
    despues = _correr(motor, tmp_path / "t2", codigo, str(carpeta / "a.txt"))
    assert despues.esperar(60) == "terminado" and despues.salida_motor.split() == ["ABRE"]
    despues.descartar()


def test_sin_permiso_para_cambiar_el_dacl_alcanza_lo_dado_a_los_restringidos(motor, tmp_path, monkeypatch):
    """B-2141: instalada para todos (Program Files) y sin administrador no se puede cambiar el DACL. Si ya da lectura a
    los paquetes restringidos, el LPAC lee sin tocar nada; con lo dado solo a «todos los paquetes», o para escribir, no.
    La negativa se simula: con administrador (la corrida de la VM) Windows deja escribir cualquier DACL."""
    from omnicad import sdk_contenedor_windows as contenedor

    como_program_files, solo_comunes = tmp_path / "restringidos", tmp_path / "comunes"
    for carpeta, sid in ((como_program_files, "*S-1-15-2-2"), (solo_comunes, "*S-1-15-2-1")):
        carpeta.mkdir()
        (carpeta / "a.txt").write_text("x", encoding="utf-8")
        subprocess.run(["icacls", str(carpeta), "/grant", f"{sid}:(OI)(CI)RX"], check=True, capture_output=True)
    with monkeypatch.context() as m:
        m.setattr(contenedor._api().adv, "SetNamedSecurityInfoW", lambda *a: 5)     # ERROR_ACCESS_DENIED
        with pytest.raises(OSError, match="conceder los permisos"):
            contenedor._dar_permiso(solo_comunes, contenedor._LEER_EJECUTAR)
        with pytest.raises(OSError, match="conceder los permisos"):
            contenedor._dar_permiso(como_program_files, contenedor._MODIFICAR)
        contenedor._dar_permiso(como_program_files, contenedor._LEER_EJECUTAR)
    codigo = "import sys\ntry:\n open(sys.argv[1],'rb').close()\n print('ABRE')\nexcept OSError:\n print('NO')"
    ejecucion = _correr(motor, tmp_path / "trabajo", codigo, str(como_program_files / "a.txt"))
    assert ejecucion.esperar(60) == "terminado" and ejecucion.salida_motor.split() == ["ABRE"]
    ejecucion.descartar()


def test_el_job_object_sigue_limitando_la_memoria(motor, tmp_path):
    ejecucion = _correr(motor, tmp_path / "trabajo", "import os;print('pid', os.getpid(), flush=True);"
                        "x=b'1'*(300*2**20)", memory_mb=64)
    assert ejecucion.esperar(60) == "memoria", ejecucion.salida_motor
    assert ejecucion.mensaje and not ejecucion.carpeta.exists()


def test_cancelar_mata_al_motor_y_a_sus_nietos(motor, tmp_path):
    ejecucion = _correr(motor, tmp_path / "trabajo",
                        "import subprocess,sys,time\n"
                        "n = subprocess.Popen([sys.executable,'-I','-S','-B','-c','import time;time.sleep(60)'])\n"
                        "print('pid', n.pid, flush=True)\ntime.sleep(60)")
    nieto = _pid(ejecucion, 30)
    ejecucion.cancelar()
    assert ejecucion.esperar(30) == "cancelado" and _muere(nieto)
    assert not ejecucion.carpeta.exists()


def test_el_arranque_se_niega_si_el_ejecutable_no_existe(motor, tmp_path):
    """No hay camino de reserva dentro de `lanzar`: el error es de sistema, corto, y no queda nada vivo."""
    from omnicad import sdk_contenedor_windows as contenedor

    with pytest.raises(OSError, match="aislado del motor"):
        contenedor.lanzar([str(motor / "no_existe.exe")], tmp_path, {"SystemRoot": os.environ["SystemRoot"]})


def test_si_falla_la_salida_no_queda_un_proceso_suspendido(motor, tmp_path, monkeypatch):
    import msvcrt

    from omnicad import sdk_contenedor_windows as contenedor

    a, creados = contenedor._api(), []
    original = contenedor._comprobar_token

    def anota(api, proceso, capacidades, plugin=None):
        original(api, proceso, capacidades, plugin)
        copia = a.w.HANDLE()                            # propio: `lanzar` cierra el suyo al fallar
        k = a.k32
        k.GetCurrentProcess.restype = a.w.HANDLE
        k.DuplicateHandle.argtypes = [a.w.HANDLE] * 3 + [ctypes.POINTER(a.w.HANDLE), a.w.DWORD, a.w.BOOL, a.w.DWORD]
        assert k.DuplicateHandle(k.GetCurrentProcess(), proceso, k.GetCurrentProcess(), ctypes.byref(copia), 0, False, 2)
        creados.append(copia)

    def falla(*args):
        raise OSError("sin descriptor")

    monkeypatch.setattr(contenedor, "_comprobar_token", anota)
    monkeypatch.setattr(msvcrt, "open_osfhandle", falla)
    contenedor.preparar(motor, tmp_path)
    with pytest.raises(OSError, match="sin descriptor"):
        contenedor.lanzar([str(motor / "python.exe")], tmp_path, {"SystemRoot": os.environ["SystemRoot"]},
                          (contenedor.CAPACIDAD_PYTHON,))
    assert a.k32.WaitForSingleObject(creados[0], 5000) == 0         # el proceso terminó
    a.k32.CloseHandle(creados[0])


def test_sin_appcontainer_cae_al_job_object_con_aviso(monkeypatch):
    """Si la máquina no puede aislar, el estado lo dice (backend y aviso) en lugar de callar o mostrar el error crudo."""
    from omnicad import sdk_contenedor_windows as contenedor

    def falla():
        raise contenedor.ErrorAislamiento("acceso denegado (5)")    # `OSError` sin errno: Windows no puede aislar

    monkeypatch.setattr(contenedor, "comprobar", falla)
    aislamiento._estado.cache_clear()
    try:
        estado = aislamiento.estado_aislamiento()
        assert estado["available"] and estado["backend"] == "job-object"
        assert estado["notice"] == aislamiento.AVISO_WINDOWS and estado["reason"] is None
        assert estado["detail"] == "acceso denegado (5)"     # la causa no se pierde
        assert aislamiento.usa_job_object() and not aislamiento.usa_appcontainer()
    finally:
        aislamiento._estado.cache_clear()


@pytest.mark.parametrize("fallo", [MemoryError(), RuntimeError("otra cosa"), OSError(12, "sin memoria")])
def test_un_fallo_desconocido_de_la_prueba_no_suelta_al_plugin(monkeypatch, fallo):
    """B-1750: solo un fallo conocido cae al Job Object; con otro se sigue exigiendo el AppContainer (no se suelta)."""
    from omnicad import sdk_contenedor_windows as contenedor

    def falla():
        raise fallo

    monkeypatch.setattr(contenedor, "comprobar", falla)
    aislamiento._estado.cache_clear()
    try:
        estado = aislamiento.estado_aislamiento()
        assert not estado["available"] and estado["backend"] == "appcontainer" and estado["notice"] is None
        assert aislamiento.usa_appcontainer()
    finally:
        aislamiento._estado.cache_clear()


def test_un_archivo_donde_va_temp_no_suelta_al_plugin(monkeypatch, tmp_path):
    """B-1633: el plugin escribe en su carpeta; si deja un archivo donde va `Temp`, `preparar` falla y antes ese `OSError` lo
    mandaba al Job Object sin confinar. Con AppContainer disponible, ningún `OSError` del arranque lo suelta."""
    from omnicad import sdk, sdk_proceso
    from omnicad import sdk_contenedor_windows as contenedor

    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(aislamiento, "usa_appcontainer", lambda: True)
    monkeypatch.setattr(contenedor, "_dar_permiso", lambda *a: None)      # sin tocar los permisos del intérprete
    temporal = contenedor.carpeta_temporal(tmp_path / "plugins_trabajo" / "malo", "malo")
    temporal.parent.mkdir(parents=True)
    temporal.write_text("en el lugar de Temp")
    lanzados = []
    monkeypatch.setattr(contenedor, "lanzar", lambda *a, **kw: lanzados.append(a))
    monkeypatch.setattr(sdk_proceso.subprocess, "Popen", lambda *a, **kw: lanzados.append(a))
    confinar = {"nombre": "malo", "ruta": tmp_path / "p.whl", "red": False, "programas": False}
    ej = SimpleNamespace(_SUSPENDIDO=0, _SIN_VENTANA=0)
    with pytest.raises(sdk_proceso.ErrorPlugin, match=r"«malo» no se lanza:.*Revisá la carpeta"):
        sdk_proceso._Trabajo()._crear([sys.executable], None, {}, confinar, ej)
    assert lanzados == []


def test_el_aviso_al_lanzar_es_de_un_renglon_y_sin_el_error_crudo():
    from omnicad import sdk_contenedor_windows as contenedor

    propio = contenedor.ErrorAislamiento("No se pudo crear el proceso aislado del motor (error 5): el motor no se lanza")
    assert aislamiento.sin_appcontainer(propio) == (
        "No disponible: aislamiento Windows (No se pudo crear el proceso aislado del motor)")
    assert aislamiento.sin_appcontainer(OSError(5, "Access is denied")) == aislamiento.SIN_APPCONTAINER


def test_esta_maquina_aisla_con_appcontainer():
    aislamiento._estado.cache_clear()
    estado = aislamiento.estado_aislamiento()
    assert estado == {"platform": "win-amd64", "available": True, "backend": "appcontainer", "reason": None,
                      "notice": None}
    assert aislamiento.usa_job_object() and aislamiento.usa_appcontainer()


_CRUCE = r"""
import json, os, sys
def intenta(f):
    try:
        f()
        return "SI"
    except OSError:
        return "NO"
ajena = sys.argv[1]
print(json.dumps({"lee": intenta(lambda: open(os.path.join(ajena, "secreto.txt"), "rb").close()),
                  "lista": intenta(lambda: os.listdir(ajena)),
                  "escribe": intenta(lambda: open(os.path.join(ajena, "pisado.txt"), "wb").close()),
                  "propio": intenta(lambda: open("entrada.txt", "rb").close())}))
"""


def test_un_motor_nativo_no_toca_la_carpeta_de_trabajo_de_otro_plugin(motor, tmp_path):
    """B-1306 (SDK-1306): cada plugin nativo corre en su propio perfil: «prueba_a» no lee, lista ni escribe lo de «prueba_b»,
    y el mismo motor con el perfil de «prueba_b» sí (el «NO» es del perfil, no de una carpeta rota)."""
    ajena = tmp_path / "trabajo_b"
    ajena.mkdir()
    (ajena / "secreto.txt").write_text("de b", encoding="utf-8")

    def corrida(plugin, trabajo):
        e = _correr(motor, tmp_path / trabajo, _CRUCE, str(ajena), plugin=plugin)
        estado, salida = e.esperar(90), e.salida_motor
        e.descartar()
        assert estado == "terminado", salida
        return json.loads(salida.strip().splitlines()[-1])

    from omnicad import sdk_contenedor_windows as contenedor
    contenedor.preparar(motor, ajena, plugin=contenedor.de_motor("prueba_b"))                  # lo que la app hace antes de lanzar a «b»
    assert corrida("prueba_a", "trabajo_a") == {"lee": "NO", "lista": "NO", "escribe": "NO", "propio": "SI"}
    assert corrida("prueba_b", "trabajo_b2") == {"lee": "SI", "lista": "SI", "escribe": "SI", "propio": "SI"}


def test_si_la_prueba_no_puede_crear_sus_carpetas_no_suelta_ni_se_guarda(monkeypatch, tmp_path):
    """B-1651: un plugin llena el disco y la prueba de arranque no puede crear sus carpetas: eso no es «Windows no puede
    aislar». Ningún plugin corre sin confinar y la próxima vez se vuelve a probar."""
    import omnicad
    from omnicad import sdk, sdk_proceso
    from omnicad import sdk_contenedor_windows as contenedor

    datos = tmp_path / "datos"
    datos.write_text("un archivo donde va la carpeta")
    confinar = {"nombre": "otro", "ruta": tmp_path / "p.whl", "red": False, "programas": False}
    aislamiento._estado.cache_clear()
    try:
        with monkeypatch.context() as m:
            for modulo in (omnicad, sdk):
                m.setattr(modulo, "carpeta_datos", lambda: datos)
            lanzados = []
            m.setattr(contenedor, "lanzar", lambda *a, **kw: lanzados.append(a))
            m.setattr(sdk_proceso.subprocess, "Popen", lambda *a, **kw: lanzados.append(a))
            assert aislamiento.estado_aislamiento()["backend"] != "job-object"
            with pytest.raises(sdk_proceso.ErrorPlugin, match="«otro» no se lanza"):
                sdk_proceso._Trabajo()._crear([sys.executable], None, {}, confinar,
                                              SimpleNamespace(_SUSPENDIDO=0, _SIN_VENTANA=0))
            assert lanzados == []
        assert aislamiento.estado_aislamiento() == {"platform": "win-amd64", "available": True, "backend": "appcontainer",
                                                    "reason": None, "notice": None}     # sin `cache_clear`: no se guardó
    finally:
        aislamiento._estado.cache_clear()


@pytest.mark.parametrize("donde, codigo, backend", [
    ("permisos", 0, "appcontainer"),            # no se pueden poner los permisos de la carpeta de la prueba
    ("perfil", 0x80070070, "appcontainer"),     # disco lleno al crear el perfil
    ("proceso", 112, "appcontainer"),           # disco lleno al crear el proceso
    ("proceso", 1455, "appcontainer"),          # sin memoria para crearlo: tampoco dice nada del aislamiento
    ("perfil", 0x80070032, "job-object"),       # «no admitido»: esto sí es Windows diciendo que no puede
])
def test_solo_windows_diciendo_que_no_puede_aislar_suelta(monkeypatch, donde, codigo, backend):
    from omnicad import sdk_contenedor_windows as contenedor

    def sin_permiso(*a):
        raise contenedor.ErrorAislamiento("No se pudieron conceder los permisos de la carpeta del motor")

    def sin_proceso(*a, **kw):
        ctypes.set_last_error(codigo)
        raise contenedor._fallo("crear el proceso aislado del motor")

    if donde == "permisos":
        monkeypatch.setattr(contenedor, "_dar_permiso", sin_permiso)
    elif donde == "proceso":
        monkeypatch.setattr(contenedor, "lanzar", sin_proceso)
    else:
        ue = SimpleNamespace(CreateAppContainerProfile=lambda *a: ctypes.c_long(codigo).value)
        monkeypatch.setattr(contenedor, "_SIDS", {})
        monkeypatch.setattr(contenedor, "_api", lambda: SimpleNamespace(ue=ue))
    aislamiento._estado.cache_clear()
    try:
        assert aislamiento.estado_aislamiento()["backend"] == backend
    finally:
        aislamiento._estado.cache_clear()


def test_las_uniones_de_la_carpeta_de_trabajo_no_cambian_los_permisos_del_destino(tmp_path):
    """El plugin escribe en su carpeta de trabajo: una unión ahí (o la carpeta misma vuelta unión) no le abre el destino."""
    import _winapi

    from omnicad import sdk_contenedor_windows as contenedor

    def permisos(ruta):
        return subprocess.run(["icacls", str(ruta)], capture_output=True, check=True).stdout

    paquete, trabajo, entero = tmp_path / "paquete", tmp_path / "trabajo", tmp_path / "entero"
    fuera, hondo, otro = tmp_path / "fuera", tmp_path / "hondo", tmp_path / "otro"
    for carpeta in (paquete, trabajo / "sub", fuera, hondo, otro):
        carpeta.mkdir(parents=True)
    destinos = [fuera, fuera / "a.txt", hondo, hondo / "a.txt", otro, otro / "a.txt"]
    for archivo in destinos[1::2]:
        archivo.write_text("ajeno")
    _winapi.CreateJunction(str(fuera), str(trabajo / "union"))
    _winapi.CreateJunction(str(hondo), str(trabajo / "sub" / "union"))
    _winapi.CreateJunction(str(otro), str(entero))
    antes, sub = [permisos(d) for d in destinos], permisos(trabajo / "sub")
    contenedor.preparar(paquete, trabajo)
    contenedor.preparar(paquete, entero)
    assert permisos(trabajo / "sub") != sub                             # el permiso sí se propagó por la carpeta
    assert [permisos(d) for d in destinos] == antes


def test_dos_plugins_que_arrancan_a_la_vez_no_se_pisan_el_permiso(tmp_path, monkeypatch):
    """B-2105: leer y reescribir el DACL de la carpeta que comparten va de a uno; antes se perdía el permiso de uno."""
    import threading
    import time

    from omnicad import sdk_contenedor_windows as c

    a, plugins = c._api(), ("carrera_uno", "carrera_dos")
    original = c._ya_concedido

    def lento(*args):
        r = original(*args)
        time.sleep(0.3)         # los dos hilos llegan a leer antes de que alguno escriba
        return r

    def tiene(plugin):
        dacl, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
        assert not a.adv.GetNamedSecurityInfoW(str(tmp_path), 1, 4, None, None, ctypes.byref(dacl), None,
                                               ctypes.byref(descriptor))
        try:
            return original(a, dacl, c._LEER_EJECUTAR, ctypes.cast(c.sid_perfil(plugin), ctypes.c_void_p))
        finally:
            a.k32.LocalFree(descriptor)

    try:
        monkeypatch.setattr(c, "_ya_concedido", lento)
        hilos = [threading.Thread(target=c._dar_permiso, args=(tmp_path, c._LEER_EJECUTAR, p)) for p in plugins]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        assert [tiene(p) for p in plugins] == [True, True]
    finally:
        for p in plugins:
            c.borrar_perfil(p)
