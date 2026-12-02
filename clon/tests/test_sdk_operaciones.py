"""Contrato de registro de operaciones de plugins, sin geometría ni Qt."""
from types import SimpleNamespace

import pytest

from omnicad import sdk


class _Operacion:
    def ejecutar(self, estado, ctx):
        raise NotImplementedError


class _Caja(_Operacion):
    TIPO = "plugin_prueba__caja_v1"
    ETIQUETA = "Caja"
    PARAMS = {"lado": "10 mm"}
    EXPRESIONES = ("lado",)

    def ejecutar(self, estado, ctx):
        return None


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba")
    registro = SimpleNamespace(Operacion=_Operacion, TIPOS_OPERACION={"nativa": _Operacion})
    catalogo = {"nativa": object()}

    def registrar(nombre, *_args, **_kwargs):
        def agregar(funcion):
            catalogo[nombre] = funcion
            return funcion
        return agregar

    def cargar(plugin):
        monkeypatch.setattr(sdk, "entry_points", lambda **_: [SimpleNamespace(name="prueba", load=lambda: plugin)])
        sdk._cargar_plugins(registrar, catalogo, registro)

    return registro, catalogo, cargar


def test_plugin_solo_operacion(entorno):
    registro, catalogo, cargar = entorno
    plugin = sdk.Plugin(1)
    assert plugin.operacion(_Caja) is _Caja
    cargar(plugin)
    assert registro.TIPOS_OPERACION == {"nativa": _Operacion, _Caja.TIPO: _Caja}
    assert list(catalogo) == ["nativa"]


@pytest.mark.parametrize("tipo", ["nativa", "plugin_otro__caja", "plugin_prueba__", "plugin_prueba__a__b"])
def test_rechaza_tipos_fuera_del_plugin(entorno, tipo):
    registro, _, cargar = entorno
    plugin = sdk.Plugin(1)
    plugin.operacion(type("Otra", (_Caja,), {"TIPO": tipo}))
    cargar(plugin)
    assert registro.TIPOS_OPERACION == {"nativa": _Operacion}


def test_revierte_dos_registros_si_falla_herramienta(entorno):
    registro, catalogo, cargar = entorno
    plugin = sdk.Plugin(1)
    plugin.operacion(_Caja)
    plugin.herramienta("bien", "Bien")(lambda sesion: None)
    plugin.herramienta("mal__nombre", "Mal")(lambda sesion: None)
    cargar(plugin)
    assert registro.TIPOS_OPERACION == {"nativa": _Operacion}
    assert list(catalogo) == ["nativa"]


@pytest.mark.parametrize("atributos", [{"PARAMS": {"lado": float("nan")}}, {"EXPRESIONES": ("otro",)},
                                          {"PARAMS": {"lado": object()}}])
def test_rechaza_parametros_no_serializables(entorno, atributos):
    registro, _, cargar = entorno
    plugin = sdk.Plugin(1)
    plugin.operacion(type("Otra", (_Caja,), atributos))
    cargar(plugin)
    assert registro.TIPOS_OPERACION == {"nativa": _Operacion}


def test_operacion_duplicada_revierte_todo(entorno):
    registro, _, cargar = entorno
    plugin = sdk.Plugin(1)
    plugin.operacion(_Caja)
    plugin.operacion(_Caja)
    cargar(plugin)
    assert registro.TIPOS_OPERACION == {"nativa": _Operacion}
