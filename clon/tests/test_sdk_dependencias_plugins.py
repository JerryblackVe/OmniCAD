"""P-446 (SDK 1.34): un plugin usa las herramientas de otro con `plugin.requiere` y `plugin.llamar`. Se comprueba al
cargar (activo, versión, herramientas, ciclos, orden), al llamar (solo lo declarado, un solo deshacer) y en `list_plugins`."""
import sys

import pytest

from omnicad import api, sdk
from omnicad.api import registro
from omnicad.timeline import operaciones

BASE = '''
@plugin.herramienta("doble", "Duplica un número.")
def doble(sesion, n: int = 1):
    """n: el número."""
    return {"n": n * 2}


@plugin.herramienta("poner", "Crea un parámetro.", modifica=True)
def poner(sesion, nombre: str):
    """nombre: nombre del parámetro."""
    sdk.llamar(sesion, "create_parameter", {"name": nombre, "expression": "5 mm"})
    return {"nombre": nombre}


@plugin.herramienta("secreta", "No la declara nadie.")
def secreta(sesion):
    """Sin parámetros."""
    return {"secreto": True}
'''

# El ID empieza con «a»: en la lista autorizada (alfabética) carga ANTES que «zbase», del que depende.
USA = '''
plugin.requiere("zbase", ["doble", "poner"], version_minima="1.2")


@plugin.herramienta("cuadruple", "Cuadruplica con la herramienta de zbase.")
def cuadruple(sesion, n: int = 1):
    """n: el número."""
    primero = plugin.llamar(sesion, "zbase", "doble", {"n": n})["n"]
    return {"n": plugin.llamar(sesion, "zbase", "doble", {"n": primero})["n"]}


@plugin.herramienta("intruso", "Usa algo que no declaró.")
def intruso(sesion):
    """Sin parámetros."""
    return plugin.llamar(sesion, "zbase", "secreta")


@plugin.accion("armar", "Armar", ayuda="Crea un parámetro con la herramienta de zbase.")
def armar(sesion, valores):
    plugin.llamar(sesion, "zbase", "poner", {"nombre": "uno"})
    return {"hecho": True}


@plugin.accion("armar_y_fallar", "Armar y fallar", ayuda="Crea un parámetro y después falla.")
def armar_y_fallar(sesion, valores):
    plugin.llamar(sesion, "zbase", "poner", {"nombre": "dos"})
    plugin.llamar(sesion, "zbase", "doble", {"n": "no es un número"})
'''


def _carpeta(tmp_path, id_, cuerpo, version="1.0.0", sdk_minimo="1.34"):
    carpeta = tmp_path / "fuentes" / id_
    carpeta.mkdir(parents=True)
    (carpeta / "pyproject.toml").write_text(
        f'[project]\nname = "omnicad-plugin-{id_}"\nversion = "{version}"\ndescription = "{id_}"\n'
        f'[project.entry-points."omnicad.plugins"]\n{id_} = "omnicad_plugin_{id_}:plugin"\n', encoding="utf-8")
    (carpeta / f"omnicad_plugin_{id_}.py").write_text(
        f'from omnicad import sdk\nplugin = sdk.Plugin(2, sdk_minimo="{sdk_minimo}", descripcion="{id_}")\n{cuerpo}',
        encoding="utf-8")
    return carpeta


@pytest.fixture
def instalar(monkeypatch, tmp_path):
    """instalar(carpetas, autorizar=None): instala y carga como al arrancar; lo que falle queda en ERRORES_CARGA."""
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    ids = []

    def cargar(carpetas, autorizar=None):
        for carpeta in carpetas:
            armado = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(carpeta), "output": str(tmp_path / "dist")})
            assert armado["ok"], armado
            ids.append(sdk.instalar_plugin(armado["result"]["path"]))
        sdk.guardar_autorizados(ids if autorizar is None else autorizar)
        sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)

    yield cargar
    for nombre in ids:
        for clave in [c for c in registro._CATALOGO if c.startswith(f"plugin_{nombre}__")]:
            del registro._CATALOGO[clave]
        sys.modules.pop(f"omnicad_plugin_{nombre}", None)


def _llamar(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _nombres(sesion):
    return [p["name"] for p in _llamar(sesion, "get_parameters")["parameters"]]


def _par(tmp_path, usa=USA, version_base="1.2.0"):
    return [_carpeta(tmp_path, "ausa", usa), _carpeta(tmp_path, "zbase", BASE, version=version_base)]


def test_carga_primero_lo_que_otro_necesita_aunque_sea_alfabeticamente_posterior(instalar, tmp_path):
    instalar(_par(tmp_path))
    assert sdk.ERRORES_CARGA == {} and list(sdk.CARGADOS) == ["zbase", "ausa"]
    assert sdk.CARGADOS["zbase"].version == "1.2.0"
    assert _llamar(api.Sesion(), "plugin_ausa__cuadruple", n=3) == {"n": 12}


def test_list_plugins_muestra_version_y_lo_que_necesita(instalar, tmp_path):
    instalar(_par(tmp_path))
    plugins = {p["id"]: p for p in _llamar(api.Sesion(), "list_plugins")["plugins"]}
    assert plugins["zbase"]["version"] == "1.2.0" and plugins["zbase"]["requires"] == []
    assert plugins["ausa"]["requires"] == [{"plugin": "zbase", "tools": ["doble", "poner"], "min_version": "1.2"}]


def test_una_accion_que_usa_otro_plugin_es_un_solo_deshacer(instalar, tmp_path):
    instalar(_par(tmp_path))
    sesion = api.Sesion()
    _llamar(sesion, "plugin_ausa__armar")
    assert "uno" in _nombres(sesion) and len(sesion.doc._deshacer) == 1
    _llamar(sesion, "undo")
    assert "uno" not in _nombres(sesion)


def test_si_falla_la_llamada_a_otro_plugin_no_queda_nada(instalar, tmp_path):
    instalar(_par(tmp_path))
    sesion = api.Sesion()
    respuesta = api.llamar(sesion, "plugin_ausa__armar_y_fallar", {})
    assert not respuesta["ok"]
    assert "dos" not in _nombres(sesion) and sesion.doc._deshacer == []


def test_solo_puede_usar_lo_que_declaro(instalar, tmp_path):
    instalar(_par(tmp_path))
    respuesta = api.llamar(api.Sesion(), "plugin_ausa__intruso", {})
    assert not respuesta["ok"] and "no declaró que usa «secreta» de «zbase»" in respuesta["mensaje"]


def test_activar_uno_no_activa_al_otro(instalar, tmp_path):
    instalar(_par(tmp_path), autorizar=["ausa"])
    assert list(sdk.CARGADOS) == []
    assert sdk.ERRORES_CARGA["ausa"] == "Necesita el plugin «zbase»: instalalo y activalo en Archivo › Administrar plugins"
    assert "plugin_ausa__cuadruple" not in registro._CATALOGO and "plugin_ausa__armar" not in registro._CATALOGO


def test_version_vieja_no_carga(instalar, tmp_path):
    instalar(_par(tmp_path, version_base="1.0.0"))
    assert list(sdk.CARGADOS) == ["zbase"]
    assert sdk.ERRORES_CARGA["ausa"] == "Necesita el plugin «zbase» 1.2 o más nuevo; tiene 1.0.0"


def test_la_version_se_compara_por_numeros(instalar, tmp_path):
    instalar(_par(tmp_path, usa=USA.replace('"1.2"', '"1.10"'), version_base="1.9.0"))
    assert "más nuevo; tiene 1.9.0" in sdk.ERRORES_CARGA["ausa"]       # como texto, «1.9» ganaría a «1.10»
    assert sdk._es_mas_vieja("1.2", "1.2.0") is False and sdk._es_mas_vieja("1.2.1", "1.2") is False
    assert sdk._es_mas_vieja("1.2rc1", "1.3") is True and sdk._es_mas_vieja(None, "0.1") is True


def test_una_herramienta_que_no_existe_no_carga(instalar, tmp_path):
    instalar(_par(tmp_path, usa=USA.replace('"poner"]', '"poner", "nada"]')))
    assert sdk.ERRORES_CARGA["ausa"] == "El plugin «zbase» no tiene la herramienta «nada»"
    assert list(sdk.CARGADOS) == ["zbase"]


def test_si_el_otro_no_cargo_dice_por_que(instalar, tmp_path):
    instalar([_carpeta(tmp_path, "ausa", USA), _carpeta(tmp_path, "zbase", BASE, sdk_minimo="9.0")])
    assert sdk.ERRORES_CARGA["ausa"].startswith("Necesita el plugin «zbase», que no cargó: El plugin necesita el SDK 9.0")


def test_un_ciclo_no_carga_a_ninguno(instalar, tmp_path):
    pedido = 'plugin.requiere("{}", ["x"])\n@plugin.herramienta("x", "x")\ndef x(sesion):\n    """Sin parámetros."""\n    return {{}}\n'
    instalar([_carpeta(tmp_path, "pa", pedido.format("pb")), _carpeta(tmp_path, "pb", pedido.format("pa")),
              _carpeta(tmp_path, "pc", BASE)])
    assert list(sdk.CARGADOS) == ["pc"]
    assert sdk.ERRORES_CARGA["pa"] == sdk.ERRORES_CARGA["pb"] == "Dependencia circular: pa → pb → pa"


def test_si_el_otro_se_va_o_cambia_la_llamada_dice_que_hace_falta(instalar, tmp_path):
    instalar(_par(tmp_path))
    sesion = api.Sesion()
    sdk.CARGADOS["zbase"].version = "1.0.0"                      # se recargó con una versión más vieja
    respuesta = api.llamar(sesion, "plugin_ausa__cuadruple", {})
    assert not respuesta["ok"] and respuesta["error_kind"] == "PLUGIN_NOT_LOADED" and "1.2 o más nuevo" in respuesta["mensaje"]
    del sdk.CARGADOS["zbase"]                                    # la persona lo desactivó
    respuesta = api.llamar(sesion, "plugin_ausa__cuadruple", {})
    assert not respuesta["ok"] and "Necesita el plugin «zbase»" in respuesta["mensaje"]


@pytest.mark.parametrize("llamada, mensaje", [
    (("Zbase", ["a"]), "inválido"),
    (("zbase", []), "de 1 a más"),
    (("zbase", ["a__b"]), "de 1 a más"),
    (("zbase", ["a"], "uno"), "versión mínima"),
])
def test_declaracion_invalida(llamada, mensaje):
    plugin = sdk.Plugin(2)
    nombre, herramientas, *minima = llamada
    with pytest.raises(ValueError, match=mensaje):
        plugin.requiere(nombre, herramientas, version_minima=minima[0] if minima else None)


def test_declaracion_repetida_y_tope():
    plugin = sdk.Plugin(2)
    plugin.requiere("uno", "a")
    with pytest.raises(ValueError, match="repetido"):
        plugin.requiere("uno", ["b"])
    for i in range(7):
        plugin.requiere(f"otro{i}", ["a"])
    with pytest.raises(ValueError, match="más de 8"):
        plugin.requiere("noveno", ["a"])


def test_llamar_sin_el_otro_cargado_lanza_error_de_api():
    plugin = sdk.Plugin(2)
    plugin.requiere("zbase", ["doble"])
    with pytest.raises(api.errores.ErrorAPI, match="Necesita el plugin «zbase»"):
        plugin.llamar(api.Sesion(), "zbase", "doble")
