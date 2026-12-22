"""SDK-1580: un plugin aislado no ve los trabajos de otro (B-1580) ni la imagen de la ventana con los dibujos de los demás
(B-1581), y al desinstalar un plugin no queda su carpeta de trabajo ni su perfil de Windows para un id reusado (B-1319).
El cruce real entre procesos y el perfil de Windows se prueban en Windows."""
import sys
from types import SimpleNamespace

import pytest

from omnicad import api, sdk, sdk_contenedor_windows as contenedor, sdk_trabajos
from omnicad.api import permisos_plugin
from omnicad.sdk_proceso import Anfitrion, PermisoDenegado


@pytest.fixture
def trabajos(monkeypatch):
    monkeypatch.setattr(sdk_trabajos, "_TRABAJOS", {})
    ids = {}
    for plugin in ("uno", "dos"):
        ids[plugin] = sdk_trabajos.iniciar(plugin, "contar", "Contar", lambda t, v: {"quien": "dato privado"}, {})
    sdk_trabajos.esperar_todos()
    return ids


def _job(host, sesion, **args):
    return host._dec(host._herramienta({"nombre": "get_plugin_job", "h": host._objeto(sesion), "a": host._enc(args)}))


def test_get_plugin_job_de_un_plugin_trae_solo_sus_trabajos(tmp_path, trabajos):
    sesion = api.Sesion()
    uno, dos = Anfitrion("uno", tmp_path, ("lee",)), Anfitrion("dos", tmp_path, ("lee",))
    assert [j["job"] for j in _job(uno, sesion)["jobs"]] == [trabajos["uno"].id]
    assert [j["job"] for j in _job(dos, sesion)["jobs"]] == [trabajos["dos"].id]
    assert _job(uno, sesion, job=trabajos["uno"].id)["state"] == "done"
    assert len(api.llamar(sesion, "get_plugin_job", {})["result"]["jobs"]) == 2      # la persona y el agente ven todo


def test_un_plugin_no_consulta_el_trabajo_de_otro_y_se_ve_como_uno_que_no_existe(tmp_path, trabajos):
    sesion, uno = api.Sesion(), Anfitrion("uno", tmp_path, ("lee",))
    with pytest.raises(Exception) as ajeno:
        _job(uno, sesion, job=trabajos["dos"].id)
    with pytest.raises(Exception) as inexistente:
        _job(uno, sesion, job="uno:999")
    assert ajeno.value.error_kind == inexistente.value.error_kind == "NOT_FOUND"
    assert ajeno.value.pistas == inexistente.value.pistas and "dato privado" not in str(ajeno.value)
    with pytest.raises(Exception):     # «unico:1» empieza igual que «uno» pero es de otro
        _job(uno, sesion, job="unico:1")


def test_capture_viewport_no_se_abre_a_un_plugin_aislado(tmp_path):
    assert permisos_plugin.nivel("capture_viewport") == "nunca"
    assert permisos_plugin.nivel("get_viewport_image") == "lee"
    host = Anfitrion("uno", tmp_path, ("lee", "cambia"))
    with pytest.raises(PermisoDenegado):
        host._herramienta({"nombre": "capture_viewport", "h": host._objeto(api.Sesion()), "a": host._enc({})})


def test_desinstalar_borra_la_carpeta_de_trabajo_y_el_perfil(tmp_path, monkeypatch):
    trabajo = tmp_path / "plugins_trabajo" / "uno"
    trabajo.mkdir(parents=True)
    (trabajo / "resto.txt").write_text("del plugin anterior")
    otro = tmp_path / "plugins_trabajo" / "dos"
    otro.mkdir()
    borrados = []
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk, "plugins_editables", lambda: {"uno"})
    monkeypatch.setattr(sdk, "_cerrar_anfitrion", lambda nombre: None)
    monkeypatch.setattr(sdk.sdk_paquetes, "borrar_o_diferir", lambda ruta: True)
    monkeypatch.setattr(contenedor, "borrar_perfil", borrados.append)
    assert sdk.eliminar_plugin("uno") is True
    assert not trabajo.exists() and otro.exists()
    assert borrados == ["uno"]


def test_borrar_perfil_quita_el_pedido_y_solo_ese(monkeypatch):
    quitados = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(contenedor, "_api", lambda: SimpleNamespace(ue=SimpleNamespace(DeleteAppContainerProfile=quitados.append)))
    contenedor._CONCEDIDOS.update({("a", 1, "uno"), ("b", 1, "nativo:uno"), ("c", 1, "dos")})
    try:
        contenedor.borrar_perfil("uno")
        contenedor.borrar_perfil(contenedor.de_motor("uno"))
        assert quitados == ["OmniCAD.Plugin.uno", "OmniCAD.Nativo.uno"]
        assert contenedor._CONCEDIDOS >= {("c", 1, "dos")} and not {c for c in contenedor._CONCEDIDOS if c[2] in ("uno", "nativo:uno")}
        contenedor.borrar_perfil("Mal Id")      # un id que no sirve de perfil no lanza
    finally:
        contenedor._CONCEDIDOS.discard(("c", 1, "dos"))


def test_borrar_perfil_fuera_de_windows_no_hace_nada(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")      # en la PC, sin esto, la prueba corría la rama de Windows
    monkeypatch.setattr(contenedor, "_api", lambda: pytest.fail("no es Windows"))
    contenedor.borrar_perfil("uno")


# ---------------------------------------------------------------- B-1585: sin aislamiento en Linux, no en silencio

@pytest.mark.skipif(sys.platform != "linux", reason="el aislamiento por namespaces es de Linux")
def test_un_sondeo_que_falla_dice_el_motivo_y_se_repite(monkeypatch, tmp_path):
    """Un fallo suelto del sondeo no apaga el aislamiento de todos los plugins hasta cerrar la app (antes quedaba en caché)."""
    from omnicad import sdk_aislamiento_nativo as aislamiento, sdk_proceso
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk_proceso, "_SONDEOS_LINUX", {})
    monkeypatch.setattr(aislamiento, "envolver_python", lambda *a: ["true"])
    salidas = [SimpleNamespace(returncode=1, stderr=b"unshare: unshare failed: Operation not permitted\n"),
               SimpleNamespace(returncode=0, stderr=b"")]
    monkeypatch.setattr(sdk_proceso.subprocess, "run", lambda *a, **kw: salidas.pop(0))
    confinar = {"nombre": "x", "ruta": str(tmp_path / "p.whl")}
    with pytest.raises(OSError, match=r"salió con 1: unshare: unshare failed: Operation not permitted"):
        sdk_proceso._arranque_linux([sys.executable], confinar)
    with pytest.raises(OSError, match="salió con 1"):       # dentro del minuto no se vuelve a probar
        sdk_proceso._arranque_linux([sys.executable], confinar)
    assert len(salidas) == 1
    monkeypatch.setattr(sdk_proceso, "_REPETIR_SONDEO_S", -1)
    sdk_proceso._arranque_linux([sys.executable], confinar)       # ahora sí arranca, y queda recordado
    monkeypatch.setattr(sdk_proceso, "_REPETIR_SONDEO_S", 60)
    sdk_proceso._arranque_linux([sys.executable], confinar)
    assert salidas == []


@pytest.mark.skipif(sys.platform != "linux", reason="el aislamiento por namespaces es de Linux")
def test_si_no_se_puede_aislar_el_plugin_corre_y_el_motivo_queda_dicho(monkeypatch):
    from omnicad import sdk_proceso
    monkeypatch.setattr(sdk_proceso, "_arranque_linux", lambda *a: (_ for _ in ()).throw(sdk_proceso.SinAislamiento("sin userns")))
    monkeypatch.setattr(sdk_proceso.subprocess, "Popen", lambda *a, **kw: "proceso")
    trabajo = sdk_proceso._Trabajo()
    assert trabajo._crear_posix(["p"], None, {}, {"nombre": "x", "ruta": "r", "red": False, "programas": False}) == "proceso"
    assert trabajo.confinamiento["backend"] == "none" and trabajo.sin_aislamiento == "sin userns"
