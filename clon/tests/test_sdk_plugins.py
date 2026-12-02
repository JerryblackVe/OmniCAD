"""Contrato de carga, activación y recuperación de plugins de confianza."""
from types import SimpleNamespace

import pytest

from omnicad import sdk


def _plugin(version=1):
    plugin = sdk.Plugin(version)

    @plugin.herramienta("medir", "Mide una longitud")
    def medir(sesion, longitud: float):
        """longitud: medida en milímetros."""
        return longitud

    return plugin


def _entrada(nombre, plugin):
    return SimpleNamespace(name=nombre, load=lambda: plugin)


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    catalogo = {"nativa": object()}
    original = catalogo.copy()

    def registrar(nombre, grupo, descripcion, modifica=False):
        def agregar(funcion):
            if nombre in catalogo:
                raise ValueError("Duplicada")
            catalogo[nombre] = (grupo, descripcion, modifica, funcion)
            return funcion
        return agregar

    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    return catalogo, original, registrar


def test_no_descubre_si_no_hay_autorizacion(monkeypatch, entorno):
    catalogo, original, registrar = entorno

    def prohibido(**_):
        pytest.fail("Descubrió plugins sin autorización")

    monkeypatch.setattr(sdk, "entry_points", prohibido)
    sdk._cargar_plugins(registrar, catalogo)
    assert catalogo == original


def test_solo_carga_autorizados(monkeypatch, entorno):
    catalogo, original, registrar = entorno

    def prohibido():
        pytest.fail("Importó un plugin no autorizado")

    entradas = [_entrada("prueba", _plugin()), SimpleNamespace(name="otro", load=prohibido)]
    monkeypatch.setattr(sdk, "entry_points", lambda **_: entradas)
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba, prueba")
    sdk._cargar_plugins(registrar, catalogo)
    assert catalogo["nativa"] is original["nativa"]
    grupo, _, modifica, funcion = catalogo["plugin_prueba__medir"]
    assert grupo == "avanzado"
    assert modifica is False
    assert funcion(None, 12.5) == 12.5
    assert len(catalogo) == 2


@pytest.mark.parametrize("entradas", [[], [_entrada("prueba", _plugin(2))],
    [_entrada("prueba", _plugin()), _entrada("prueba", _plugin())]])
def test_rechaza_ausente_incompatible_o_duplicado(monkeypatch, entorno, entradas):
    catalogo, original, registrar = entorno
    monkeypatch.setattr(sdk, "entry_points", lambda **_: entradas)
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba")
    sdk._cargar_plugins(registrar, catalogo)
    assert catalogo == original


def test_revierte_registro_parcial_y_carga_siguiente(monkeypatch, entorno):
    catalogo, original, registrar = entorno
    plugin = _plugin()

    @plugin.herramienta("fallo", "Herramienta defectuosa")
    def fallo(sesion):
        return None

    def registrar_con_fallo(nombre, *args, **kwargs):
        if nombre == "plugin_malo__fallo":
            raise TypeError("Firma inválida")
        return registrar(nombre, *args, **kwargs)

    entradas = [_entrada("malo", plugin), _entrada("bueno", _plugin())]
    monkeypatch.setattr(sdk, "entry_points", lambda **_: entradas)
    monkeypatch.setenv("OMNICAD_PLUGINS", "malo,bueno")
    sdk._cargar_plugins(registrar_con_fallo, catalogo)
    assert set(catalogo) == set(original) | {"plugin_bueno__medir"}


def test_rechaza_herramienta_duplicada():
    plugin = _plugin()
    with pytest.raises(ValueError, match="repetida"):
        plugin.herramienta("medir", "Duplicada")(lambda sesion: None)


def test_descubre_paquete_real(monkeypatch, tmp_path, entorno):
    catalogo, _, registrar = entorno
    (tmp_path / "plugin_omnicad_prueba_sdk.py").write_text(
        'from omnicad.sdk import Plugin\n'
        'plugin = Plugin(1)\n'
        '@plugin.herramienta("medir", "Mide una longitud")\n'
        'def medir(sesion, longitud: float):\n'
        '    return longitud\n', encoding="utf-8")
    metadatos = tmp_path / "omnicad_prueba_sdk-1.0.dist-info"
    metadatos.mkdir()
    (metadatos / "METADATA").write_text(
        "Name: omnicad-prueba-sdk\nVersion: 1.0\n", encoding="utf-8")
    (metadatos / "entry_points.txt").write_text(
        "[omnicad.plugins]\nprueba_sdk_real = plugin_omnicad_prueba_sdk:plugin\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba_sdk_real")
    sdk._cargar_plugins(registrar, catalogo)
    assert catalogo["plugin_prueba_sdk_real__medir"][3](None, 12.5) == 12.5


def test_integracion_registro_real(monkeypatch):
    from omnicad.api import registro

    monkeypatch.setattr(registro, "_CATALOGO", {})
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [_entrada("prueba", _plugin())])
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba")
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO)
    herramientas = registro.catalogo()
    assert [h["nombre"] for h in herramientas] == ["plugin_prueba__medir"]
    assert herramientas[0]["esquema"]["properties"]["longitud"]["type"] == "number"


def test_guarda_y_carga_solo_tras_reinicio(monkeypatch, entorno, tmp_path):
    catalogo, original, registrar = entorno
    importados = []

    def cargar():
        importados.append(True)
        return _plugin()

    monkeypatch.setattr(sdk, "entry_points", lambda **_: [SimpleNamespace(name="prueba", load=cargar)])
    assert sdk.plugins_instalados() == {"prueba": 1}
    assert sdk.autorizados() == ()
    sdk.guardar_autorizados(["prueba"])
    assert importados == []
    assert catalogo == original
    assert sdk.autorizados() == ("prueba",)
    sdk._cargar_plugins(registrar, catalogo)
    assert importados == [True]
    assert "plugin_prueba__medir" in catalogo
    sdk.guardar_autorizados([])
    assert sdk.autorizados() == ()
    assert (tmp_path / "plugins.json").read_text(encoding="utf-8") == "[]"


def test_variable_explicita_prevalece_incluso_vacia(monkeypatch, entorno):
    catalogo, original, registrar = entorno
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [_entrada("prueba", _plugin())])
    sdk.guardar_autorizados(["prueba"])
    monkeypatch.setenv("OMNICAD_PLUGINS", "")
    assert sdk.autorizados() == ()
    sdk._cargar_plugins(registrar, catalogo)
    assert catalogo == original
    with pytest.raises(ValueError, match="prioridad"):
        sdk.guardar_autorizados([])
    monkeypatch.delenv("OMNICAD_PLUGINS")
    assert sdk.autorizados() == ("prueba",)


@pytest.mark.parametrize("contenido", ["{", "{}", '["../otro"]', '["a__b"]', '["a_"]'])
def test_configuracion_invalida_no_autoriza(entorno, tmp_path, contenido):
    (tmp_path / "plugins.json").write_text(contenido, encoding="utf-8")
    assert sdk.autorizados() == ()


def test_rechaza_guardar_duplicado_o_ausente(monkeypatch, entorno):
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [_entrada("prueba", _plugin())])
    sdk.guardar_autorizados(["prueba"])
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [_entrada("otro", _plugin())] * 2)
    for nombre in ("otro", "ausente", "a__b"):
        with pytest.raises(ValueError):
            sdk.guardar_autorizados([nombre])
    assert sdk.autorizados() == ("prueba",)


def test_fallo_de_escritura_conserva_lista(monkeypatch, entorno, tmp_path):
    monkeypatch.setattr(sdk, "entry_points", lambda **_: [_entrada("prueba", _plugin())])
    sdk.guardar_autorizados(["prueba"])

    def fallar(*args):
        raise OSError("sin permiso")

    monkeypatch.setattr(sdk.os, "replace", fallar)
    with pytest.raises(OSError):
        sdk.guardar_autorizados([])
    assert sdk.autorizados() == ("prueba",)
    assert list(tmp_path.iterdir()) == [tmp_path / "plugins.json"]
