"""P-406: lo que un plugin guarda dentro del archivo (del documento y de cada cuerpo) sigue al guardar, reabrir y
deshacer, también sin el plugin. Usa el ejemplo `12_datos`."""
import pytest
from PySide6.QtWidgets import QApplication
from test_sdk_acciones import _abrir, ventana  # noqa: F401 (ventana es el fixture)
from test_sdk_ejemplos import _caja, _llamar, activar  # noqa: F401 (activar es el fixture)

from omnicad import api, sdk
from omnicad.api import registro
from omnicad.cli import main
from omnicad.io_archivos import proyecto
from omnicad.timeline import documento, operaciones
from omnicad.timeline.operaciones import OpPrimitiva
from omnicad.ui.comando import hits_cuerpos

ANOTAR, PANEL = "plugin_fichas__anotar", "plugin_fichas__resumen"


def _datos(sesion, **donde):
    return _llamar(sesion, "get_plugin_data", plugin="fichas", **donde)["data"]


def _cuerpo(sesion):
    return next(iter(sesion.doc.estado_final.cuerpos))


def _caja_en(v):
    v.doc.agregar(OpPrimitiva(v.doc.nuevo_id(), forma="caja"))
    QApplication.processEvents()
    return next(iter(v.doc.estado_final.cuerpos))


def test_la_accion_anota_y_un_solo_deshacer_quita_las_dos_cosas(activar):  # noqa: F811
    plugin = activar("12_datos")
    sesion = _caja()
    pieza, pasos = _cuerpo(sesion), len(sesion.doc._deshacer)
    _llamar(sesion, ANOTAR, values={"pieza": pieza, "nota": "Pintar de azul", "obra": "Casa Pérez"})
    assert _datos(sesion, body=pieza) == {"nota": "Pintar de azul"} and _datos(sesion) == {"obra": "Casa Pérez"}
    texto = _llamar(sesion, PANEL)["text"]
    assert "Casa Pérez" in texto and "Pintar de azul" in texto
    assert len(sesion.doc._deshacer) == pasos + 1
    _llamar(sesion, "undo")
    assert _datos(sesion, body=pieza) == {} and _datos(sesion) == {} and "datos_plugins" not in sesion.doc.a_dict()
    _llamar(sesion, "redo")
    assert _datos(sesion, body=pieza) == {"nota": "Pintar de azul"}
    # un evento recibe el documento, no la sesión
    assert plugin.datos(sesion.doc, pieza) == {"nota": "Pintar de azul"}
    plugin.datos(sesion)["obra"] = "cambiada"                                       # es una copia
    assert _datos(sesion) == {"obra": "Casa Pérez"}
    _llamar(sesion, ANOTAR, values={"pieza": pieza, "nota": ""})                    # una nota vacía la borra
    assert _datos(sesion, body=pieza) == {} and _datos(sesion) == {"obra": "Casa Pérez"}


def test_sigue_al_guardar_y_reabrir_sin_el_plugin(activar, tmp_path):  # noqa: F811
    activar("02_dialogo", "12_datos")
    sesion = api.Sesion()
    _llamar(sesion, "run_operation", type="plugin_placa__placa_v1", params={})
    pieza = _cuerpo(sesion)
    _llamar(sesion, ANOTAR, values={"pieza": pieza, "nota": "Revisar", "obra": "Taller"})
    ruta = tmp_path / "a.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))
    guardado = sesion.doc.a_dict()["datos_plugins"]
    # sin ninguno de los dos plugins: ni la operación (queda congelada, P-404) ni las herramientas
    operaciones.TIPOS_OPERACION.pop("plugin_placa__placa_v1")
    del registro._CATALOGO[ANOTAR], registro._CATALOGO[PANEL]
    sdk.CARGADOS.clear()

    for destino in (tmp_path / "b.omnicad", tmp_path / "c.omnicad"):                # dos vueltas sin el plugin
        doc = proyecto.abrir(ruta)
        assert isinstance(doc.operaciones[0], operaciones.OpCongelada) and doc.a_dict()["datos_plugins"] == guardado
        proyecto.guardar(doc, destino)
        ruta = destino

    sesion = api.Sesion()
    _llamar(sesion, "open_document", path=str(ruta))
    assert _llamar(sesion, "get_plugin_data") == {"plugins": ["fichas"]}
    assert _datos(sesion, body=pieza) == {"nota": "Revisar"}
    assert _llamar(sesion, "get_plugin_data", body=pieza) == {"plugins": ["fichas"]}
    otro = _llamar(sesion, "get_plugin_data", plugin="fichas")
    assert otro["data"] == {"obra": "Taller"} and otro["bodies_with_data"] == [pieza]
    _llamar(sesion, "set_plugin_data", plugin="fichas", data={"nota": "Lista"}, body=pieza)     # un agente, sin plugin
    _llamar(sesion, "undo")
    assert _datos(sesion, body=pieza) == {"nota": "Revisar"}


def test_deshacer_otra_cosa_no_pierde_datos_ni_recalcula(monkeypatch):
    sesion = _caja()
    pieza = _cuerpo(sesion)
    _llamar(sesion, "set_plugin_data", plugin="fichas", data={"n": 1}, body=pieza)
    veces = []
    original = type(sesion.doc.operaciones[0]).ejecutar
    monkeypatch.setattr(type(sesion.doc.operaciones[0]), "ejecutar",
                        lambda *a: veces.append(1) or original(*a))
    _llamar(sesion, "set_plugin_data", plugin="fichas", data={"n": 2}, body=pieza)
    _llamar(sesion, "undo")
    assert _datos(sesion, body=pieza) == {"n": 1} and not veces
    _llamar(sesion, "create_parameter", name="largo", expression="3 mm")
    _llamar(sesion, "undo")
    assert _datos(sesion, body=pieza) == {"n": 1}


def test_si_la_llamada_falla_no_queda_nada(tmp_path):
    sesion = _caja()
    antes = sesion.doc.a_dict()
    codigo = "llamar('set_plugin_data', {'plugin': 'fichas', 'data': {'a': 1}})\nraise ValueError('corte')"
    assert not api.llamar(sesion, "execute_code", {"code": codigo})["ok"]
    assert sesion.doc.a_dict() == antes and sesion.doc.datos_plugins == {}


def test_lo_que_no_sirve_se_rechaza_y_el_mismo_valor_no_gasta_un_deshacer():
    sesion = _caja()
    pasos = len(sesion.doc._deshacer)
    for argumentos, clase in (({"plugin": "Mal Id", "data": {}}, "INVALID_ARGUMENTS"),
                              ({"plugin": "fichas", "data": [1]}, "INVALID_ARGUMENTS"),
                              ({"plugin": "fichas", "data": {}, "body": "nadie"}, "BODY_NOT_FOUND"),
                              ({"plugin": "fichas", "data": {"x": float("nan")}}, "DOCUMENT_ERROR"),
                              ({"plugin": "fichas", "data": {"x": "a" * documento.TOPE_DATOS_PLUGIN}},
                               "DOCUMENT_ERROR")):
        respuesta = api.llamar(sesion, "set_plugin_data", argumentos)
        assert not respuesta["ok"] and respuesta["error_kind"] == clase, (argumentos.keys(), respuesta)
    assert len(sesion.doc._deshacer) == pasos
    _llamar(sesion, "set_plugin_data", plugin="fichas", data={"x": 1})
    _llamar(sesion, "set_plugin_data", plugin="fichas", data={"x": 1})
    assert len(sesion.doc._deshacer) == pasos + 1
    _llamar(sesion, "set_plugin_data", plugin="fichas", data={"x": True})          # 1 y True no son lo mismo
    assert _datos(sesion)["x"] is True
    _llamar(sesion, "set_plugin_data", plugin="fichas", data={})
    assert sesion.doc.datos_plugins == {}


def test_un_archivo_ajeno_con_cualquier_cosa_abre_y_se_ignora_lo_roto():
    receta = _caja().doc.a_dict()
    for basura in (7, [], "x", {"a": 3}, {"a": {"documento": [1], "cuerpos": "no"}},
                   {"a": {"cuerpos": {"op1.c1": 5}}}):
        assert documento.Documento.desde_dict({**receta, "datos_plugins": basura}).datos_plugins == {}
    bueno = {"a": {"documento": {"k": 1}}}
    assert documento.Documento.desde_dict({**receta, "datos_plugins": bueno}).datos_plugins == bueno


def test_apply_recipe_append_renumera_los_datos_de_los_cuerpos():
    sesion = _caja()
    pieza = _cuerpo(sesion)
    _llamar(sesion, "set_plugin_data", plugin="fichas", data={"nota": "original"}, body=pieza)
    _llamar(sesion, "set_plugin_data", plugin="fichas", data={"obra": "propia"})
    receta = _llamar(sesion, "get_recipe")["recipe"]
    receta["datos_plugins"]["fichas"]["documento"] = {"obra": "ajena"}
    receta["datos_plugins"]["fichas"]["cuerpos"][pieza] = {"nota": "copia"}
    _llamar(sesion, "apply_recipe", recipe=receta, mode="append")
    primero, segundo = sesion.doc.estado_final.cuerpos
    assert _datos(sesion, body=primero) == {"nota": "original"} and _datos(sesion, body=segundo) == {"nota": "copia"}
    assert _datos(sesion) == {"obra": "propia"}                                     # lo propio manda
    _llamar(sesion, "undo")
    assert list(sesion.doc.datos_plugins["fichas"]["cuerpos"]) == [pieza]


def test_por_la_cli(tmp_path, capsys):
    ruta = str(tmp_path / "cli.omnicad")
    assert main(["new", ruta]) == 0
    assert main(["call", "set_plugin_data", "--doc", ruta, "--args",
                 '{"plugin": "fichas", "data": {"obra": "CLI"}}']) == 0
    capsys.readouterr()
    assert main(["call", "get_plugin_data", "--doc", ruta, "plugin=fichas"]) == 0
    assert "CLI" in capsys.readouterr().out


@pytest.mark.parametrize("metodo", ["datos", "guardar_datos"])
def test_un_plugin_sin_cargar_no_tiene_datos(metodo):
    argumentos = (_caja(), {}) if metodo == "guardar_datos" else (_caja(),)
    with pytest.raises(ValueError, match="no está cargado"):
        getattr(sdk.Plugin(1), metodo)(*argumentos)


# ---------------------------------------------------------------- la tarjeta, en la ventana


def test_la_tarjeta_anota_la_pieza_y_ctrl_z_la_borra(activar, ventana, monkeypatch):  # noqa: F811
    activar("12_datos")
    pieza = _caja_en(ventana)
    panel = _abrir(ventana, monkeypatch, ANOTAR)
    panel.set_valor("pieza", hits_cuerpos([pieza], ventana.doc.estado_final))
    panel.set_valor("nota", "Pintar de azul")
    panel.aceptar()
    QApplication.processEvents()
    assert ventana.panel is None and ventana.doc.datos_de_plugin("fichas", pieza) == {"nota": "Pintar de azul"}
    ventana._deshacer()          # Ctrl+Z
    QApplication.processEvents()
    assert ventana.doc.datos_plugins == {}
