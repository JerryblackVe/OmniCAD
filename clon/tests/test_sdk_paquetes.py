"""Instalación real de ruedas locales sin importar código hasta autorizarlo."""
import sys
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from omnicad import api, sdk, sdk_paquetes


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    # No contamina otros tests con los módulos cargados desde la rueda temporal.
    monkeypatch.delitem(sys.modules, "omnicad_plugin_prueba", raising=False)
    monkeypatch.delitem(sys.modules, "omnicad_plugin_prueba.calculo", raising=False)
    yield tmp_path
    sys.modules.pop("omnicad_plugin_prueba.calculo", None)
    sys.modules.pop("omnicad_plugin_prueba", None)


def rueda(carpeta, *, extra=None, tag="py3-none-any", entrada="prueba = omnicad_plugin_prueba:plugin",
          codigo_calculo="def doble(x): return x * 2\n", resumen=None):
    ruta = carpeta / "omnicad_plugin_prueba-1.0-py3-none-any.whl"
    info = "omnicad_plugin_prueba-1.0.dist-info"
    with ZipFile(ruta, "w") as zip_:
        zip_.writestr(f"{info}/WHEEL", f"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: {tag}\n")
        zip_.writestr(f"{info}/METADATA", "Name: omnicad-plugin-prueba\nVersion: 1.0\n"
                      + (f"Summary: {resumen}\n" if resumen else ""))
        zip_.writestr(f"{info}/RECORD", "")
        zip_.writestr(f"{info}/entry_points.txt", f"[omnicad.plugins]\n{entrada}\n")
        zip_.writestr("omnicad_plugin_prueba/__init__.py", '''from omnicad.sdk import Plugin
plugin = Plugin(2)
@plugin.herramienta("doblar", "Duplica una longitud")
def doblar(sesion, longitud: float):
    """longitud: medida en milímetros."""
    from .calculo import doble
    return doble(longitud)
''')
        zip_.writestr("omnicad_plugin_prueba/calculo.py", codigo_calculo)
        if extra:
            zip_.writestr(extra, "contenido")
    return ruta


@pytest.mark.parametrize(("codigo", "linea", "modulo"), [
    ("# cálculo\nimport scipy\n", 2, "scipy"),
    ("try:\n    from trimesh.creation import box\nexcept ImportError:\n    pass\n", 2, "trimesh"),
    ("def calcular():\n    import scipy\n", None, None),
    ("from .pandas import tabla\n", None, None),
], ids=["arriba", "en_bloque_global", "en_funcion", "relativa"])
def test_revisar_paquete_avisa_importaciones_pesadas(entorno, codigo, linea, modulo):
    ruta = rueda(entorno, codigo_calculo=codigo)
    revision = api.llamar(api.Sesion(), "check_plugin_package", {"path": str(ruta)})
    assert revision["ok"] and revision["result"]["valid"], revision
    assert "omnicad_plugin_prueba" not in sys.modules
    if linea is None:
        assert revision["avisos"] == []
    else:
        assert len(revision["avisos"]) == 1
        assert f"omnicad_plugin_prueba/calculo.py:{linea}" in revision["avisos"][0]
        assert modulo in revision["avisos"][0]


def test_instala_sin_importar_y_carga_al_reiniciar(entorno):
    origen = rueda(entorno)
    assert sdk.instalar_plugin(origen) == "prueba"
    destino = entorno / "datos/plugins/prueba.whl"
    assert destino.read_bytes() == origen.read_bytes()
    assert sdk.plugins_instalados() == {"prueba": 1}
    assert sdk.autorizados() == ()
    assert "omnicad_plugin_prueba" not in sys.modules
    assert str(destino) not in sys.path
    catalogo = {}

    def registrar(nombre, grupo, descripcion, modifica=False):
        def guardar(funcion):
            catalogo[nombre] = funcion
            return funcion
        return guardar

    sdk._cargar_plugins(registrar, catalogo)
    assert catalogo == {}
    sdk.guardar_autorizados(["prueba"])
    sdk._cargar_plugins(registrar, catalogo)
    assert str(destino) not in sys.path
    assert sdk.plugins_instalados() == {"prueba": 1}
    assert catalogo["plugin_prueba__doblar"](None, 12.5) == 25.0


@pytest.mark.parametrize("opciones", [
    {"extra": "../fuera.py"}, {"extra": "omnicad.py"}, {"extra": "inicio.pth"},
    {"tag": "cp312-cp312-win_amd64"}, {"entrada": "prueba = otro:plugin"},
    {"entrada": "prueba = omnicad_plugin_prueba:plugin\notro = omnicad_plugin_otro:plugin"},
])
def test_rechaza_paquetes_incompatibles(entorno, opciones):
    with pytest.raises(ValueError):
        sdk.instalar_plugin(rueda(entorno, **opciones))
    assert not list((entorno / "datos/plugins").iterdir())
    assert "omnicad_plugin_prueba" not in sys.modules


def test_no_sobrescribe(entorno):
    origen = rueda(entorno)
    sdk.instalar_plugin(origen)
    destino = entorno / "datos/plugins/prueba.whl"
    original = destino.read_bytes()
    rueda(entorno, extra="omnicad_plugin_prueba/nuevo.py")
    with pytest.raises(ValueError, match="Ya existe"):
        sdk.instalar_plugin(origen)
    assert destino.read_bytes() == original
    assert list(destino.parent.iterdir()) == [destino]


def test_rechaza_id_externo_o_autorizacion_antigua(entorno, monkeypatch):
    origen = rueda(entorno)
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [SimpleNamespace(name="prueba")])
    with pytest.raises(ValueError, match="Ya existe"):
        sdk.instalar_plugin(origen)
    sdk.guardar_autorizados(["prueba"])
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [])
    with pytest.raises(ValueError, match="Ya existe"):
        sdk.instalar_plugin(origen)
    assert sdk.plugins_instalados() == {}


def test_variable_explicita_impide_instalar(entorno, monkeypatch):
    monkeypatch.setenv("OMNICAD_PLUGINS", "")
    with pytest.raises(ValueError, match="prioridad"):
        sdk.instalar_plugin(rueda(entorno))
    assert not (entorno / "datos").exists()


def test_tope_archivo_y_contenido(entorno, monkeypatch):
    origen = rueda(entorno)
    monkeypatch.setattr(sdk_paquetes, "TOPE_ARCHIVO", 10)
    with pytest.raises(ValueError, match="grande"):
        sdk.instalar_plugin(origen)
    monkeypatch.setattr(sdk_paquetes, "TOPE_ARCHIVO", 16 * 1024 * 1024)
    monkeypatch.setattr(sdk_paquetes, "TOPE_CONTENIDO", 10)
    with pytest.raises(ValueError, match="grande"):
        sdk.instalar_plugin(origen)
    assert not list((entorno / "datos/plugins").iterdir())


def test_actualiza_mismo_id_sin_importar(entorno):
    origen = rueda(entorno)
    sdk.instalar_plugin(origen)
    destino = entorno / "datos/plugins/prueba.whl"
    original = destino.read_bytes()
    rueda(entorno, extra="omnicad_plugin_prueba/nuevo.py")
    assert sdk.plugins_editables() == {"prueba"}
    assert sdk.actualizar_plugin("prueba", origen) == "prueba"
    assert destino.read_bytes() == origen.read_bytes() != original
    assert sdk.autorizados() == ()
    assert "omnicad_plugin_prueba" not in sys.modules
    assert list(destino.parent.iterdir()) == [destino]


def test_actualizacion_invalida_conserva_original(entorno):
    origen = rueda(entorno)
    sdk.instalar_plugin(origen)
    destino = entorno / "datos/plugins/prueba.whl"
    original = destino.read_bytes()
    rueda(entorno, extra="../fuera.py")
    with pytest.raises(ValueError):
        sdk.actualizar_plugin("prueba", origen)
    assert destino.read_bytes() == original
    assert list(destino.parent.iterdir()) == [destino]


def test_actualizacion_de_otro_id_conserva_original(entorno):
    origen = rueda(entorno)
    sdk.instalar_plugin(origen)
    destino = entorno / "datos/plugins/prueba.whl"
    original = destino.read_bytes()
    otro = entorno / "omnicad_plugin_otro-1.0-py3-none-any.whl"
    with ZipFile(origen) as entrada, ZipFile(otro, "w") as salida:
        for nombre in entrada.namelist():
            datos = entrada.read(nombre)
            if nombre.endswith("entry_points.txt"):
                datos = datos.replace(b"prueba", b"otro")
            salida.writestr(nombre.replace("prueba", "otro"), datos)
    with pytest.raises(ValueError, match="otro plugin"):
        sdk.actualizar_plugin("prueba", otro)
    assert destino.read_bytes() == original
    assert sdk.plugins_instalados() == {"prueba": 1}


def test_elimina_solo_local_desactivado(entorno):
    origen = rueda(entorno)
    sdk.instalar_plugin(origen)
    sdk.eliminar_plugin("prueba")
    assert sdk.plugins_instalados() == {}
    assert sdk.autorizados() == ()
    assert origen.is_file()
    with pytest.raises(ValueError):
        sdk.eliminar_plugin("../prueba")


def test_elimina_plugin_cargado_y_desactivado_soltando_su_rueda(entorno):
    """B-1225: el proceso aparte de un plugin cargado en esta sesión tiene la rueda abierta (en Windows, WinError 32)."""
    sdk.instalar_plugin(rueda(entorno))
    destino = entorno / "datos/plugins/prueba.whl"
    abierto = destino.open("rb")
    cerrados = []
    host = SimpleNamespace(cerrar=lambda: (abierto.close(), cerrados.append(1)))
    sdk.CARGADOS["prueba"] = SimpleNamespace(_anfitrion=host)
    try:
        assert sdk.eliminar_plugin("prueba") is True
    finally:
        sdk.CARGADOS.pop("prueba", None)
        abierto.close()
    assert cerrados == [1] and not destino.exists() and sdk.plugins_instalados() == {}


def test_rueda_bloqueada_se_borra_al_proximo_arranque(entorno, monkeypatch):
    """B-1225: si Windows no la suelta, un solo resultado «pendiente»: oculta ya, borrada al arrancar."""
    sdk.instalar_plugin(rueda(entorno))
    carpeta = entorno / "datos/plugins"
    destino = carpeta / "prueba.whl"
    desbloqueado = Path.unlink

    def unlink(self, *a, **k):
        if self.name == "prueba.whl":
            raise PermissionError(32, "El archivo está siendo utilizado por otro proceso")
        return desbloqueado(self, *a, **k)

    monkeypatch.setattr(Path, "unlink", unlink)
    monkeypatch.setattr(sdk_paquetes.time, "sleep", lambda _s: None)
    assert sdk.eliminar_plugin("prueba") is False
    assert destino.exists() and sdk.plugins_instalados() == {} and sdk.plugins_editables() == set()
    with pytest.raises(ValueError, match="se está eliminando"):
        sdk.instalar_plugin(rueda(entorno))
    sdk_paquetes.purgar_pendientes(carpeta)          # arranque con la rueda todavía en uso: sigue anotada
    assert destino.exists() and (carpeta / sdk_paquetes.POR_BORRAR).exists()
    monkeypatch.setattr(Path, "unlink", desbloqueado)
    sdk_paquetes.purgar_pendientes(carpeta)          # arranque siguiente: ya se soltó
    assert not destino.exists() and not (carpeta / sdk_paquetes.POR_BORRAR).exists()
    assert sdk.instalar_plugin(rueda(entorno)) == "prueba"


@pytest.mark.parametrize("bloqueo", ["autorizado", "importado", "variable", "duplicado", "externo"])
def test_no_modifica_plugin_en_uso_o_externo(entorno, monkeypatch, bloqueo):
    origen = rueda(entorno)
    if bloqueo != "externo":
        sdk.instalar_plugin(origen)
    destino = entorno / "datos/plugins/prueba.whl"
    if bloqueo == "autorizado":
        sdk.guardar_autorizados(["prueba"])
    elif bloqueo == "importado":
        monkeypatch.setitem(sys.modules, "omnicad_plugin_prueba", SimpleNamespace())
    elif bloqueo == "variable":
        monkeypatch.setenv("OMNICAD_PLUGINS", "")
    else:
        monkeypatch.setattr(sdk, "entry_points", lambda **_: [SimpleNamespace(name="prueba")])
    assert sdk.plugins_editables() == set()
    with pytest.raises(ValueError):
        sdk.actualizar_plugin("prueba", origen)
    with pytest.raises(ValueError):
        sdk.eliminar_plugin("prueba")
    assert destino.is_file() == (bloqueo != "externo")


def test_actualizacion_fallida_no_pierde_rueda(entorno, monkeypatch):
    origen = rueda(entorno)
    sdk.instalar_plugin(origen)
    destino = entorno / "datos/plugins/prueba.whl"
    original = destino.read_bytes()
    rueda(entorno, extra="omnicad_plugin_prueba/nuevo.py")

    def falla(*_):
        raise PermissionError("archivo en uso")

    monkeypatch.setattr(sdk_paquetes.os, "replace", falla)
    with pytest.raises(PermissionError):
        sdk.actualizar_plugin("prueba", origen)
    assert destino.read_bytes() == original
    assert list(destino.parent.iterdir()) == [destino]
