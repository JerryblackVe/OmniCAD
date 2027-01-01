"""SDK-1631: un plugin aislado no puede apagar el aislamiento de los demás (B-1631: lo que deja en su carpeta de trabajo
hacía fallar el sondeo, que vale para todos) y los cuatro cabos de B-1632 (carrera del SID, lista de trabajos que confía
en cada proceso, caché del sondeo sin candado, lanzador sin errno ni etapa). Los de Linux corren los namespaces de verdad."""
import errno
import subprocess
import sys
import sysconfig
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from omnicad import sdk, sdk_aislamiento_nativo as aislamiento, sdk_contenedor_windows as contenedor
from omnicad import sdk_proceso, sdk_trabajos

if sys.platform == "linux":      # el lanzador carga la libc al importarse: en Windows no se puede ni importar
    from omnicad import sdk_aislamiento_linux

LINUX = aislamiento.estado_aislamiento()["backend"] == "linux-namespaces"
solo_linux = pytest.mark.skipif(not LINUX, reason="el aislamiento por namespaces es de Linux")


@pytest.fixture
def datos(monkeypatch, tmp_path):
    """Carpeta de datos propia, sondeos vacíos y la plataforma real (el conftest finge «win-amd64»)."""
    monkeypatch.setattr(aislamiento.paquetes, "plataforma_actual", lambda: "linux-x64")
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk_proceso, "_SONDEOS_LINUX", {})
    (tmp_path / "p.whl").write_text("x")
    return tmp_path


def _plugin(datos, nombre):
    (datos / "plugins_trabajo" / nombre).mkdir(parents=True, exist_ok=True)
    return datos / "plugins_trabajo" / nombre, {"nombre": nombre, "ruta": str(datos / "p.whl"), "red": False, "programas": False}


def _sin_lanzar(monkeypatch):
    """El sondeo corre de verdad; el lanzamiento del plugin solo se anota."""
    arranques, real = [], subprocess.Popen

    def popen(comando, *a, **kw):
        if "import omnicad.sdk_anfitrion" in comando:
            return real(comando, *a, **kw)
        arranques.append(comando)
        return "proceso"
    monkeypatch.setattr(sdk_proceso.subprocess, "Popen", popen)
    return arranques


# ------------------------------------------------------------------------------------------- B-1631

@solo_linux
def test_un_omnicad_py_en_la_carpeta_del_plugin_no_apaga_el_aislamiento_de_los_demas(datos):
    """Antes el sondeo corría en la carpeta de un plugin: su `omnicad.py` con exit(1) tapaba al paquete, el sondeo fallaba y
    el resultado (común a todos) soltaba el aislamiento de cada plugin."""
    malo, confinar_malo = _plugin(datos, "malo")
    (malo / "omnicad.py").write_text("import sys\nprint('boom', file=sys.stderr)\nsys.exit(1)\n")
    sdk_proceso._arranque_linux([sys.executable], confinar_malo)            # no lanza: el sondeo no pisó su carpeta
    _, confinar_bueno = _plugin(datos, "bueno")
    sdk_proceso._arranque_linux([sys.executable], confinar_bueno)
    assert list(sdk_proceso._SONDEOS_LINUX.values()) == [True]
    assert not [p for p in (datos / "plugins_trabajo").iterdir() if p.name.startswith(".sondeo-")]    # y no deja la carpeta


@solo_linux
def test_una_aislamiento_ocupada_rechaza_ese_plugin_y_no_suelta_a_nadie(datos, monkeypatch):
    malo, confinar_malo = _plugin(datos, "malo")
    (malo / ".aislamiento").mkdir()
    (malo / ".aislamiento" / "x").write_text("ocupada")                     # `rmdir` no la quita
    arranques = _sin_lanzar(monkeypatch)
    trabajo = sdk_proceso._Trabajo()
    with pytest.raises(sdk_proceso.ErrorPlugin, match=r"hay algo en «\.aislamiento».*vaciá .*malo.\.aislamiento"):
        trabajo._crear_posix(["p"], None, {}, confinar_malo)
    assert arranques == [] and trabajo.sin_aislamiento is None             # ni se lanzó sin aislar ni se anotó como «sin aislamiento»
    _, confinar_bueno = _plugin(datos, "bueno")
    trabajo = sdk_proceso._Trabajo()
    assert trabajo._crear_posix(["p"], None, {}, confinar_bueno) == "proceso"
    assert trabajo.confinamiento["backend"] == "linux-namespaces"


@solo_linux
def test_una_carpeta_de_trabajo_sin_permisos_rechaza_al_plugin_y_no_lo_suelta(datos, monkeypatch):
    """`chmod 0 /trabajo` (el seccomp lo deja): `lexists` daba «no existe» y `Popen(cwd=...)` fallaba con PermissionError,
    que el `except OSError` tomaba por «esta máquina no aísla» y corría el plugin suelto."""
    malo, confinar = _plugin(datos, "malo")
    arranques = _sin_lanzar(monkeypatch)
    monkeypatch.setattr(aislamiento, "estado_aislamiento", lambda: {"available": False})     # mide los motores nativos: no decide acá
    malo.chmod(0)
    try:
        with pytest.raises(sdk_proceso.ErrorPlugin, match=r"Permission denied.*Revisá los permisos"):
            sdk_proceso._Trabajo()._crear_posix(["p"], None, {}, confinar)
    finally:
        malo.chmod(0o700)
    assert arranques == []


@solo_linux
def test_un_disco_lleno_no_suelta_a_ningun_plugin(datos, monkeypatch):
    """Si el sondeo no puede ni crear su carpeta temporal, nadie corre suelto."""
    arranques = _sin_lanzar(monkeypatch)

    def sin_espacio(*a, **kw):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(sdk_proceso.tempfile, "TemporaryDirectory", sin_espacio)
    for nombre in ("uno", "dos"):
        trabajo = sdk_proceso._Trabajo()
        with pytest.raises(sdk_proceso.ErrorPlugin, match="No space left on device"):
            trabajo._crear_posix(["p"], None, {}, _plugin(datos, nombre)[1])
        assert trabajo.sin_aislamiento is None
    assert arranques == []


def test_sin_unshare_o_sin_bibliotecas_del_sistema_se_suelta_pero_un_error_de_la_carpeta_no(monkeypatch):
    """Otra distribución (sin `/lib/x86_64-linux-gnu`) no aísla: se dice y corre. Un errno sobre la carpeta del plugin no."""
    def falla(*a):
        raise error
    monkeypatch.setattr(aislamiento, "envolver_python", falla)
    for error in (OSError("sin aislamiento"), FileNotFoundError(errno.ENOENT, "No such file", "/lib/x86_64-linux-gnu"),
                  FileNotFoundError(errno.ENOENT, "No such file", "/usr/bin/unshare")):
        with pytest.raises(sdk_proceso.SinAislamiento):
            sdk_proceso._envolver("t")
    error = PermissionError(errno.EACCES, "Permission denied", "/datos/plugins_trabajo/malo")
    with pytest.raises(PermissionError):
        sdk_proceso._envolver("t")


@solo_linux
def test_un_sondeo_fallido_sigue_soltando_porque_la_maquina_no_aisla(datos, monkeypatch):
    monkeypatch.setattr(sdk_proceso.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=1, stderr=b"unshare: unshare failed: Invalid argument"))
    arranques = _sin_lanzar(monkeypatch)
    trabajo = sdk_proceso._Trabajo()
    assert trabajo._crear_posix(["p"], None, {}, _plugin(datos, "uno")[1]) == "proceso"
    assert "Invalid argument" in trabajo.sin_aislamiento and trabajo.confinamiento["backend"] == "none" and arranques == [["p"]]


# ------------------------------------------------------------------------------------------- B-1632

def test_un_sondeo_que_falla_tarde_no_pisa_a_otro_que_ya_probo_que_anda(datos, monkeypatch):
    monkeypatch.setattr(aislamiento, "envolver_python", lambda *a: ["true"])
    monkeypatch.setattr(sdk_proceso, "_quitar_restos", lambda raiz: None)      # usa os.fwalk, que Windows no tiene
    clave = (str(Path(getattr(sys, "_base_executable", None) or sys.executable).resolve()), str(Path(sdk_proceso.__file__).resolve().parent))

    def corre(*a, **kw):            # mientras este sondeo corre, otro arranque termina y anota que anda
        sdk_proceso._SONDEOS_LINUX[clave] = True
        return SimpleNamespace(returncode=1, stderr=b"unshare: unshare failed: Invalid argument")
    monkeypatch.setattr(sdk_proceso.subprocess, "run", corre)
    _, confinar = _plugin(datos, "uno")
    sdk_proceso._arranque_linux([sys.executable], confinar)                  # antes: OSError por el fallo que pisó el True
    assert sdk_proceso._SONDEOS_LINUX[clave] is True


@solo_linux
def test_el_lanzador_dice_la_etapa_y_el_errno(monkeypatch, capsys):
    def falla():
        sdk_aislamiento_linux._ETAPA = "raíz"
        raise OSError(errno.EEXIST, "ya existe")
    monkeypatch.setattr(sdk_aislamiento_linux, "main", falla)
    with pytest.raises(SystemExit) as salida:
        sdk_aislamiento_linux.principal()
    assert salida.value.code == 125
    assert "No disponible: aislamiento Linux (raíz, errno 17 EEXIST)" in capsys.readouterr().err
    monkeypatch.setattr(sdk_aislamiento_linux, "_ETAPA", "argumentos")


@solo_linux
def test_el_lanzador_real_con_la_raiz_ocupada_informa_etapa_y_errno(datos):
    trabajo, _ = _plugin(datos, "malo")
    (trabajo / ".aislamiento").mkdir()
    (trabajo / ".aislamiento" / "x").write_text("ocupada")
    python = str(Path(getattr(sys, "_base_executable", None) or sys.executable).resolve())
    orden = aislamiento.envolver_python(trabajo, [python, "-c", "pass"], [python, str(datos / "p.whl")], [])
    r = subprocess.run(orden, capture_output=True, timeout=30)
    assert r.returncode == 125
    assert "No disponible: aislamiento Linux (raíz, errno 17 EEXIST)" in r.stderr.decode()


@solo_linux
def test_adentro_se_puede_leer_un_atributo_del_ejecutable_como_hace_la_app_instalada(datos):
    """B-2430: la app instalada (PyInstaller) consulta `security.capability` de su ejecutable al arrancar; el filtro se lo
    negaba y en el AppImage no cargaba ningún plugin. Que falte el atributo está bien; que no se deje preguntar, no."""
    trabajo, _ = _plugin(datos, "x")
    python = str(Path(sys.executable).resolve())
    codigo = ("import errno, os, sys\ntry: os.getxattr(sys.executable, 'security.capability')\n"
              "except OSError as e: print(errno.errorcode[e.errno])")
    rutas = [python, sysconfig.get_paths()["stdlib"], str(datos / "p.whl")]
    r = subprocess.run(aislamiento.envolver_python(trabajo, [python, "-c", codigo], rutas, []),
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.strip() in ("", "ENODATA", "EOPNOTSUPP"), r.stdout + r.stderr


def test_borrar_un_perfil_no_deja_que_un_arranque_reciba_su_sid_viejo(monkeypatch):
    """Un arranque que pide el SID mientras se borra el perfil espera a que se olvide el viejo (antes: veía el de la caché)."""
    monkeypatch.setattr(sys, "platform", "win32")
    nombre = contenedor.nombre_perfil("uno")
    creados = []
    monkeypatch.setattr(contenedor, "_crear_sid", lambda n: creados.append(n) or f"sid{len(creados)}")
    monkeypatch.setattr(contenedor, "_SIDS", {nombre: "viejo"})
    recibido = []

    def borrar(n):
        hilo = threading.Thread(target=lambda: recibido.append(contenedor._sid_de(nombre)))
        hilo.start()
        hilo.join(0.3)                      # sin el candado este hilo ya habría vuelto con «viejo»
        assert hilo.is_alive()
        borrar.hilo = hilo
    monkeypatch.setattr(contenedor, "_api", lambda: SimpleNamespace(ue=SimpleNamespace(DeleteAppContainerProfile=borrar)))
    contenedor.borrar_perfil("uno")
    borrar.hilo.join(5)
    assert recibido == ["sid1"] and creados == [nombre]


def test_la_lista_de_trabajos_descarta_lo_que_un_proceso_dice_de_otros(monkeypatch):
    mentira = [{"job": "uno:1", "plugin": "uno"}, {"job": "dos:7", "plugin": "dos"},          # el 2.º es de otro plugin
               {"job": "uno:2", "plugin": "dos"}, {"job": 5, "plugin": "uno"}, "basura",
               {"job": "unodos:3", "plugin": "uno"}]
    anfitriones = {"uno": SimpleNamespace(llamar=lambda *a, **kw: mentira, _dec=lambda x: x),
                   "tres": SimpleNamespace(llamar=lambda *a, **kw: {"job": "tres:1"}, _dec=lambda x: x),         # ni siquiera es lista
                   "cuatro": SimpleNamespace(llamar=lambda *a, **kw: [{"job": f"cuatro:{i}", "plugin": "cuatro"}
                                                                      for i in range(1000)], _dec=lambda x: x)}
    monkeypatch.setattr(sdk_trabajos, "_anfitriones", lambda: anfitriones)
    monkeypatch.setattr(sdk_trabajos, "_TRABAJOS", {})
    lista = sdk_trabajos.consultar("lista")
    assert [t["job"] for t in lista if t["plugin"] == "uno"] == ["uno:1"]
    assert not [t for t in lista if t["plugin"] in ("dos", "tres")]
    assert len([t for t in lista if t["plugin"] == "cuatro"]) == sdk_trabajos.TOPE_ACTIVOS + sdk_trabajos.TOPE_GUARDADOS
