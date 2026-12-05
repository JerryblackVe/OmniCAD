"""Los 3 ejemplos de docs/plugins/README.md, de punta a punta: empaquetar, instalar, activar y usar (P-240)."""
import logging
import math
import os
import sys
from pathlib import Path

import pytest

from omnicad import api, sdk
from omnicad.api import registro
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.timeline import operaciones
from omnicad.timeline.operaciones import OpPrimitiva

EJEMPLOS = Path(__file__).resolve().parents[2] / "ejemplos" / "plugins"


@pytest.fixture
def activar(monkeypatch, tmp_path):
    """Empaqueta un ejemplo, lo instala en una carpeta de datos temporal, lo autoriza y lo carga como al arrancar."""
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    cargados = []

    def cargar(*carpetas):
        for i, carpeta in enumerate(carpetas):
            respuesta = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(EJEMPLOS / carpeta),
                                                                 "output": str(tmp_path / "dist")})
            assert respuesta["ok"], respuesta
            nombre = sdk.instalar_plugin(respuesta["result"]["path"])
            fecha = 1_700_000_000 + i * 10
            os.utime(tmp_path / "plugins" / f"{nombre}.whl", (fecha, fecha))
            cargados.append(nombre)
        sdk.guardar_autorizados(cargados)
        sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
        assert sdk.ERRORES_CARGA == {} and set(cargados) == set(sdk.CARGADOS)
        return sdk.CARGADOS[cargados[-1]]

    yield cargar
    for nombre in cargados:
        prefijo = f"plugin_{nombre}__"
        for clave in [c for c in registro._CATALOGO if c.startswith(prefijo)]:
            del registro._CATALOGO[clave]
        for clave in [c for c in operaciones.TIPOS_OPERACION if c.startswith(prefijo)]:
            del operaciones.TIPOS_OPERACION[clave]
        sys.modules.pop(f"omnicad_plugin_{nombre}", None)


def _llamar(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _caja():
    sesion = api.Sesion()
    sesion.doc.agregar(OpPrimitiva(sesion.doc.nuevo_id(), forma="caja"))
    return sesion


def test_el_plugin_mas_nuevo_encabeza_los_comandos(activar):
    activar("01_simple", "02_dialogo")
    assert sdk.autorizados() == ("medidas", "placa")
    assert list(sdk.COMANDOS_VISUALES) == ["plugin_placa__placa_v1", "plugin_medidas__resumen"]


def test_simple_herramienta_panel_preferencia_y_evento(activar, tmp_path, caplog):
    activar("01_simple")
    sesion = _caja()
    assert _llamar(sesion, "plugin_medidas__volumen_total") == {"volume_mm3": pytest.approx(8000), "bodies": 1}
    assert _llamar(sesion, "plugin_medidas__resumen")["text"].endswith("8000.00 mm³")
    ajustes = _llamar(sesion, "set_plugin_settings", plugin="medidas", values={"decimales": 0})
    assert ajustes["settings"][0] | {"value": 0} == ajustes["settings"][0]
    assert _llamar(sesion, "plugin_medidas__resumen")["text"].endswith("8000 mm³")
    malo = api.llamar(sesion, "set_plugin_settings", {"plugin": "medidas", "values": {"decimales": "dos"}})
    assert malo["error_kind"] == "INVALID_ARGUMENTS" and "int" in malo["mensaje"]
    with caplog.at_level(logging.INFO):
        _llamar(sesion, "save_document", path=str(tmp_path / "pieza.omnicad"))
    assert "medidas: se guardó" in caplog.text
    lista = {p["id"]: p for p in _llamar(sesion, "list_plugins")["plugins"]}
    assert lista["medidas"] | {"loaded": True, "authorized": True, "error": None} == lista["medidas"]
    assert lista["medidas"]["panels"] == ["plugin_medidas__resumen"]
    assert lista["medidas"]["events"] == ["documento_guardado"]


def test_dialogo_placa_por_api_y_tarjeta(activar):
    from omnicad.ui.comando import ContextoComando, Entero, Opciones
    from omnicad.ui.comandos.plugins import crear_comando

    plugin = activar("02_dialogo")
    tipo = "plugin_placa__placa_v1"
    sesion = api.Sesion()
    _llamar(sesion, "run_operation", type=tipo, params={})
    forma = next(iter(sesion.doc.estado_final.cuerpos.values())).forma
    esperado = sys.modules["omnicad_plugin_placa"].volumen_esperado
    assert geo.es_valida(forma) and geo.volumen(forma) == pytest.approx(esperado(), rel=1e-3)
    _llamar(sesion, "edit_feature", feature=sesion.doc.operaciones[-1].id,
            params={"forma": "cuadrado", "agujeros": 1})
    forma = next(iter(sesion.doc.estado_final.cuerpos.values())).forma
    assert geo.volumen(forma) == pytest.approx(esperado(agujeros=1, forma="cuadrado"))
    error = api.llamar(sesion, "run_operation", {"type": tipo, "params": {"agujeros": 40}})
    assert not error["ok"] and "se tocan" in error["mensaje"]
    assert plugin.descripcion.startswith("Placa")

    comando = crear_comando(tipo, sdk.COMANDOS_VISUALES[tipo])()
    campos = comando.campos(ContextoComando(sesion.doc))
    assert [c.avanzado for c in campos] == [False] * 5 + [True] * 2
    assert isinstance(campos[3], Entero) and (campos[3].minimo, campos[3].maximo) == (1, 50)
    assert isinstance(campos[5], Opciones) and campos[5].opciones == {"redondo": "Redondo", "cuadrado": "Cuadrado"}
    assert campos[4].ayuda.startswith("Lado")


def _cara_superior(sesion):
    cid = next(iter(sesion.doc.estado_final.cuerpos))
    forma = sesion.doc.estado_final.cuerpos[cid].forma
    caras = [c for c in refs.subformas(forma, "cara")
             if geo.centro_masa(c, superficie=True)[2] == pytest.approx(20)]
    return refs.referencia(cid, caras[0], forma)


def test_parametrica_saliente_sigue_al_modelo(activar, caplog):
    from omnicad.ui.comando import ContextoComando, hit_desde_ref
    from omnicad.ui.comandos.plugins import crear_comando

    activar("03_parametrica")
    tipo = "plugin_saliente__saliente_v1"
    sesion = _caja()
    base = sesion.doc.operaciones[0].id
    cara = _cara_superior(sesion)
    with caplog.at_level(logging.INFO):
        _llamar(sesion, "run_operation", type=tipo, params={"cara": cara, "diametro": "10 mm", "alto": "5 mm"})
    assert "saliente: se agregó" in caplog.text
    cilindro = math.pi * 25 * 5
    cuerpos = sesion.doc.estado_final.cuerpos
    assert len(cuerpos) == 1 and geo.volumen(next(iter(cuerpos.values())).forma) == pytest.approx(8000 + cilindro)
    # El saliente sigue a la caja: más alta, sigue arriba; el volumen crece solo lo que creció la caja.
    _llamar(sesion, "edit_feature", feature=base, params={"alto": "30 mm"})
    forma = next(iter(sesion.doc.estado_final.cuerpos.values())).forma
    assert geo.volumen(forma) == pytest.approx(12000 + cilindro)
    saliente = sesion.doc.operaciones[-1].id
    _llamar(sesion, "edit_feature", feature=base, params={"alto": "20 mm"})
    _llamar(sesion, "edit_feature", feature=saliente, params={"operacion": "cortar"})
    forma = next(iter(sesion.doc.estado_final.cuerpos.values())).forma
    assert geo.volumen(forma) == pytest.approx(8000 - cilindro)

    comando = crear_comando(tipo, sdk.COMANDOS_VISUALES[tipo])()
    doc = _caja().doc
    ctx = ContextoComando(doc)
    op = comando.construir({"cara": [hit_desde_ref(_cara_superior(api.Sesion(doc)), doc.estado_final)],
                            "diametro": "4 mm", "alto": "2 mm", "operacion": "unir"}, ctx)
    estado, _ = doc.previsualizar(op)
    assert geo.volumen(next(iter(estado.cuerpos.values())).forma) == pytest.approx(8000 + math.pi * 4 * 2)
