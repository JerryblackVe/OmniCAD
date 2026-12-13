"""P-395: los eventos del SDK 1.10, cada uno por el camino real de OmniCAD (herramientas, documento y ventana)."""
import logging

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api, sdk
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.puente import PuenteAgentes
from omnicad.ui.ventana import VentanaPrincipal

from test_sdk_ejemplos import _llamar, activar  # noqa: F401

NUEVOS = ("paso_borrado", "paso_suprimido", "cambio_deshecho", "cambio_rehecho", "parametro_cambiado",
          "seleccion_cambiada", "documento_cerrado")


@pytest.fixture
def vistos(monkeypatch):
    """(evento, doc, detalle) de cada aviso, en orden."""
    lista = []
    monkeypatch.setattr(sdk, "_MANEJADORES", {e: [("prueba", lambda doc, detalle, e=e: lista.append((e, doc, detalle)))]
                                              for e in sdk.EVENTOS})
    return lista


def _de(vistos, evento):
    return [detalle for e, _doc, detalle in vistos if e == evento]


def test_la_version_se_compara_como_numeros():
    assert sdk._version(sdk.VERSION_SDK) >= sdk._version("1.10") > sdk._version("1.9")
    assert set(NUEVOS) < set(sdk.EVENTOS)


def test_paso_suprimido_y_borrado(vistos):
    sesion = api.Sesion()
    _llamar(sesion, "create_sketch", plane="XY")
    _llamar(sesion, "draw_rectangle", x1=0, y1=0, x2=20, y2=10)
    _llamar(sesion, "extrude", sketch="Boceto1", distance="5 mm")
    boceto, extrusion = sesion.doc.operaciones

    _llamar(sesion, "suppress_feature", feature=extrusion.id)
    _llamar(sesion, "suppress_feature", feature=extrusion.id)                     # ya estaba: no avisa
    _llamar(sesion, "suppress_feature", feature=extrusion.id, suppressed=False)
    assert _de(vistos, "paso_suprimido") == [extrusion, extrusion]
    assert not extrusion.suprimida

    assert not api.llamar(sesion, "delete_feature", {"feature": boceto.id})["ok"]    # la extrusión lo usa
    assert not _de(vistos, "paso_borrado")
    _llamar(sesion, "delete_feature", feature=[boceto.id, extrusion.id])
    assert _de(vistos, "paso_borrado") == [boceto, extrusion]


def test_deshacer_y_rehacer(vistos):
    sesion = api.Sesion()
    sesion.doc.deshacer()                                                          # nada que deshacer: no avisa
    sesion.doc.rehacer()
    assert not vistos
    _llamar(sesion, "create_box", length=10, width=10, height=10)
    _llamar(sesion, "undo")
    _llamar(sesion, "redo")
    assert [(e, d) for e, _doc, d in vistos if e.startswith("cambio_")] == [("cambio_deshecho", None),
                                                                          ("cambio_rehecho", None)]


def test_una_llamada_que_se_deshace_sola_avisa_cambio_deshecho(vistos):
    sesion = api.Sesion()
    with pytest.raises(RuntimeError), sesion.transaccion():
        _llamar(sesion, "create_box", length=10, width=10, height=10)
        raise RuntimeError("falla después de agregar")
    nombres = [e for e, _d, _x in vistos]
    assert "paso_agregado" in nombres
    assert nombres.index("cambio_deshecho") > nombres.index("paso_agregado")
    assert not sesion.doc.operaciones


def test_parametro_cambiado(vistos):
    sesion = api.Sesion()
    _llamar(sesion, "create_parameter", name="ancho", expression="10 mm")
    _llamar(sesion, "create_parameter", name="largo", expression="ancho * 2")
    assert _de(vistos, "parametro_cambiado") == ["ancho", "largo"]

    vistos.clear()
    _llamar(sesion, "set_parameter", name="ancho", expression="12 mm")
    assert _de(vistos, "parametro_cambiado") == ["ancho"]             # «largo» cambia de valor, no de fila

    vistos.clear()
    sesion.doc.aplicar_parametros(sesion.doc.parametros)                          # aceptar la tabla sin tocar nada
    assert [e for e, _d, _x in vistos] == ["recalculo_terminado"]      # solo recalcula: ningún parámetro cambió
    _llamar(sesion, "set_parameter", name="ancho", new_name="base")
    assert _de(vistos, "parametro_cambiado") == ["ancho", "largo", "base"]

    vistos.clear()
    _llamar(sesion, "delete_parameter", name="largo")
    assert _de(vistos, "parametro_cambiado") == ["largo"]


def test_las_cotas_de_un_boceto_tambien_avisan(vistos):
    sesion = api.Sesion()
    _llamar(sesion, "create_sketch", plane="XY")
    linea = _llamar(sesion, "draw_rectangle", x1=0, y1=0, x2=20, y2=10)["entities"][0]["id"]
    assert not _de(vistos, "parametro_cambiado")
    _llamar(sesion, "add_dimension", sketch="Boceto1", type="distance", entities=[linea], value=20)
    cota = _de(vistos, "parametro_cambiado")
    assert len(cota) == 1 and cota[0] in sesion.doc.parametros
    vistos.clear()
    _llamar(sesion, "delete_feature", feature="Boceto1")
    assert _de(vistos, "parametro_cambiado") == cota and cota[0] not in sesion.doc.parametros


def test_configuracion_avisa_parametro_y_supresion(vistos):
    sesion = api.Sesion()
    _llamar(sesion, "create_parameter", name="ancho", expression="10 mm")
    _llamar(sesion, "create_box", length="ancho", width=10, height=10)
    caja = sesion.doc.operaciones[0]
    vistos.clear()
    sesion.doc.aplicar_configuracion({"columnas": [{"tipo": "parametro", "nombre": "ancho"},
                                                   {"tipo": "suprimir", "op": caja.id}],
                                      "filas": [{"nombre": "chica", "valores": ["4 mm", "sí"]}]}, "chica")
    assert _de(vistos, "paso_suprimido") == [sesion.doc.operaciones[0]]
    assert _de(vistos, "parametro_cambiado") == ["ancho"]


def test_documento_cerrado_una_vez(vistos, tmp_path):
    sesion = api.Sesion()
    primero = sesion.doc
    _llamar(sesion, "create_box", length=10, width=10, height=10)
    ruta = str(tmp_path / "pieza.omnicad")
    _llamar(sesion, "save_document", path=ruta)
    _llamar(sesion, "new_document")
    primero.cerrar()                                                              # una sola vez por documento
    assert [(doc, d) for e, doc, d in vistos if e == "documento_cerrado"] == [(primero, ruta)]

    vacio = sesion.doc
    _llamar(sesion, "open_example", example="placa")
    ejemplo = sesion.doc
    _llamar(sesion, "open_document", path=ruta, discard=True)
    assert [doc for e, doc, _d in vistos if e == "documento_cerrado"] == [primero, vacio, ejemplo]


def test_un_manejador_roto_no_corta(monkeypatch, caplog):
    manejadores = {e: [] for e in sdk.EVENTOS}
    manejadores["paso_borrado"] = [("roto", lambda doc, paso: 1 / 0)]
    monkeypatch.setattr(sdk, "_MANEJADORES", manejadores)
    sesion = api.Sesion()
    _llamar(sesion, "create_box", length=10, width=10, height=10)
    with caplog.at_level(logging.ERROR):
        _llamar(sesion, "delete_feature", feature=sesion.doc.operaciones[0].id)
    assert not sesion.doc.operaciones and "falló en el evento paso_borrado" in caplog.text


def test_ejemplo_historial(activar):  # noqa: F811
    activar("07_eventos")
    sesion = api.Sesion()
    primero = sesion.doc
    _llamar(sesion, "create_parameter", name="lado", expression="10 mm")
    _llamar(sesion, "create_box", length="lado", width=10, height=10)
    caja = sesion.doc.operaciones[0]
    _llamar(sesion, "suppress_feature", feature=caja.id)
    _llamar(sesion, "undo")
    _llamar(sesion, "redo")
    _llamar(sesion, "delete_feature", feature=caja.id)
    _llamar(sesion, "new_document", discard=True)
    sdk.emitir("seleccion_cambiada", primero, [])                                 # el aviso real es de la ventana
    eventos = _llamar(sesion, "plugin_historial__ultimos")["events"]
    assert {e["event"] for e in eventos} == set(NUEVOS)
    assert "Parámetro «lado» = 10 mm" in _llamar(sesion, "plugin_historial__resumen")["text"]


@pytest.fixture
def ventana(vistos, tmp_path):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1280, 800)
    v.show()
    app.processEvents()
    vistos.clear()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def test_ventana_seleccion_cambiada(ventana, vistos):
    v, app = ventana, QApplication.instance()
    api.llamar(api.Sesion(v.doc), "create_box", {"length": 10, "width": 10, "height": 10})
    cuerpo = next(iter(v.doc.estado_final.cuerpos))
    v.seleccionar_cuerpos([cuerpo])
    app.processEvents()
    v.seleccionar_cuerpos([cuerpo])                                               # lo mismo otra vez: no avisa
    app.processEvents()
    assert _de(vistos, "seleccion_cambiada") == [v.leer_seleccion()]
    v.seleccionar_cuerpos([])
    app.processEvents()
    assert _de(vistos, "seleccion_cambiada")[-1] == [] and len(_de(vistos, "seleccion_cambiada")) == 2

    v.seleccionar_cuerpos([cuerpo])
    app.processEvents()
    vistos.clear()
    v.suprimir_seleccion()                                                        # Supr: lo elegido deja de estarlo
    app.processEvents()
    assert _de(vistos, "seleccion_cambiada") == [[]]


def test_ventana_documento_cerrado(ventana, vistos):
    v = ventana

    def cerrados():
        return [doc for e, doc, _d in vistos if e == "documento_cerrado"]

    primero = v.doc
    v.abrir_pestana()                                                             # el vacío sigue en su pestaña
    segundo = v.doc
    v.cambiar_pestana(0)
    v.cambiar_pestana(1)
    assert segundo is not primero and not cerrados()
    v.cerrar_pestana(1, descartar=True)
    assert cerrados() == [segundo]

    puente = PuenteAgentes(v, archivo=None)                                       # un agente en vivo: new_document
    assert puente.ejecutar("new_document", {"discard": True})["ok"]
    assert cerrados() == [segundo, primero]

    tercero = v.doc
    v.cerrar_pestana(descartar=True)                                              # la última deja un diseño nuevo
    assert cerrados() == [segundo, primero, tercero]
    cuarto = v.doc
    v.close()
    assert cerrados() == [segundo, primero, tercero, cuarto]
