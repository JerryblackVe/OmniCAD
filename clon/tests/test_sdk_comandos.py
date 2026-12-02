"""Declaraciones visuales de plugins sin Qt: autorización, validación y catálogos."""
from types import SimpleNamespace

import pytest

from omnicad import sdk


class _Operacion:
    def ejecutar(self, estado, ctx):
        raise NotImplementedError


class _Caja(_Operacion):
    TIPO = "plugin_prueba__caja_v1"
    ETIQUETA = "Caja"
    PARAMS = {"lado": "10 mm", "cuerpo": "", "centrada": True, "nombre_cuerpo": ""}
    EXPRESIONES = ("lado",)

    def ejecutar(self, estado, ctx):
        return None


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk, "COMANDOS_VISUALES", {})
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba")
    operaciones = SimpleNamespace(Operacion=_Operacion, TIPOS_OPERACION={})
    catalogo = {}

    def registrar(nombre, *_args, **_kwargs):
        def agregar(funcion):
            catalogo[nombre] = funcion
            return funcion
        return agregar

    def cargar(plugin):
        monkeypatch.setattr(sdk, "entry_points", lambda **_: [SimpleNamespace(name="prueba", load=lambda: plugin)])
        sdk._cargar_plugins(registrar, catalogo, operaciones)

    return operaciones, catalogo, cargar


def _declarar(campos, **kw):
    plugin = sdk.Plugin(1)
    plugin.operacion(_Caja)
    plugin.comando(_Caja, campos, **{"icono": "caja", "ayuda": "Crea una caja.", **kw})
    return plugin


def test_comando_publicado_sin_qt(entorno):
    operaciones, _, cargar = entorno
    campos = [("cuerpo", "Cuerpo", "cuerpo"), ("lado", "Lado", "longitud"), ("centrada", "Centrada", "casilla"),
              ("nombre_cuerpo", "Nombre", "texto")]
    cargar(_declarar(campos))
    assert operaciones.TIPOS_OPERACION[_Caja.TIPO] is _Caja
    assert sdk.COMANDOS_VISUALES[_Caja.TIPO] == (_Caja, tuple(campos), "caja", "Crea una caja.")
    atajos = {"secuencias": ("Secuencias", "")}
    secciones = {"UTILIDADES/COMPLEMENTOS": ["secuencias"]}
    sdk._publicar_comandos(atajos, secciones)
    sdk._publicar_comandos(atajos, secciones)
    assert atajos[_Caja.TIPO] == ("Caja", "")
    assert secciones["UTILIDADES/COMPLEMENTOS"] == ["secuencias", _Caja.TIPO]


@pytest.mark.parametrize("campos", [[], [("otro", "Otro", "texto")], [("lado", "Lado", "texto")],
    [("lado", "Lado", "longitud")] * 2, [("lado", "Lado", "longitud")] * 6,
    [("cuerpo", "Cuerpo", "longitud")], [("centrada", "Centrada", "inventado")]])
def test_declaracion_invalida_revierte_operaciones(entorno, campos):
    operaciones, _, cargar = entorno
    cargar(_declarar(campos))
    assert operaciones.TIPOS_OPERACION == {}
    assert sdk.COMANDOS_VISUALES == {}


def test_comando_no_publicado_si_falla_herramienta(entorno):
    operaciones, catalogo, cargar = entorno
    plugin = _declarar([("lado", "Lado", "longitud")])
    plugin.herramienta("mal__nombre", "Mal")(lambda sesion: None)
    cargar(plugin)
    assert not operaciones.TIPOS_OPERACION and not catalogo and not sdk.COMANDOS_VISUALES


def test_comando_no_autorizado(entorno, monkeypatch):
    _, _, cargar = entorno
    monkeypatch.setenv("OMNICAD_PLUGINS", "")
    cargar(_declarar([("lado", "Lado", "longitud")]))
    assert not sdk.COMANDOS_VISUALES


def test_comando_necesita_operacion_propia(entorno):
    operaciones, _, cargar = entorno
    plugin = sdk.Plugin(1)
    plugin.herramienta("bien", "Bien")(lambda sesion: None)
    plugin.comando(_Caja, [("lado", "Lado", "longitud")], icono="caja", ayuda="Caja.")
    cargar(plugin)
    assert not operaciones.TIPOS_OPERACION and not sdk.COMANDOS_VISUALES


@pytest.mark.parametrize("tipo", ["cara", "arista", "vertice"])
def test_referencia_visual_persistente(entorno, monkeypatch, tipo):
    operaciones, _, cargar = entorno
    monkeypatch.setattr(_Caja, "PARAMS", dict(_Caja.PARAMS, referencia=None))
    campos = [("referencia", "Referencia", tipo)]
    cargar(_declarar(campos))
    assert operaciones.TIPOS_OPERACION[_Caja.TIPO] is _Caja
    assert sdk.COMANDOS_VISUALES[_Caja.TIPO][1] == tuple(campos)


@pytest.mark.parametrize("defecto", ["", {}, [], 0, True])
def test_referencia_visual_exige_defecto_nulo(entorno, monkeypatch, defecto):
    operaciones, _, cargar = entorno
    monkeypatch.setattr(_Caja, "PARAMS", dict(_Caja.PARAMS, referencia=defecto))
    cargar(_declarar([("referencia", "Cara", "cara")]))
    assert not operaciones.TIPOS_OPERACION and not sdk.COMANDOS_VISUALES


def test_referencia_visual_no_admite_expresion(entorno, monkeypatch):
    operaciones, _, cargar = entorno
    monkeypatch.setattr(_Caja, "PARAMS", dict(_Caja.PARAMS, referencia=None))
    monkeypatch.setattr(_Caja, "EXPRESIONES", (*_Caja.EXPRESIONES, "referencia"))
    cargar(_declarar([("referencia", "Arista", "arista")]))
    assert not operaciones.TIPOS_OPERACION and not sdk.COMANDOS_VISUALES


def _png():
    from base64 import b64decode

    return b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAAAM0lEQVR4nO3OQQEAMAjEsGNWpnMecTRk8EkNNHVf/y"
        "x2NucAAAAAAAAAAAAAAAAAAABJMkzeAq/TM7QKAAAAAElFTkSuQmCC"
    )


def test_icono_png_publicado_sin_qt(entorno):
    _, _, cargar = entorno
    datos = _png()
    cargar(_declarar([("lado", "Lado", "longitud")], icono=datos))
    assert sdk.COMANDOS_VISUALES[_Caja.TIPO][2] == datos


@pytest.mark.parametrize("icono", [b"png", b"x" * 65537, "C:/icono.png", "https://example.org/icono.png",
    _png()[:16] + (129).to_bytes(4, "big") + _png()[20:],
    _png()[:20] + (16).to_bytes(4, "big") + _png()[24:]],
    ids=["basura", "grande", "ruta", "url", "129px", "no_cuadrado"])
def test_icono_invalido_revierte_registro(entorno, icono):
    operaciones, _, cargar = entorno
    cargar(_declarar([("lado", "Lado", "longitud")], icono=icono))
    assert not operaciones.TIPOS_OPERACION and not sdk.COMANDOS_VISUALES
