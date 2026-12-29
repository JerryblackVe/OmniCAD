# -*- coding: utf-8 -*-
"""B-2458: la holgura de impresión se escribe en la tarjeta de Rosca y Agujero, y se ve cuánto recibe esta pieza."""
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.api.herramientas_modificar import _refs
from omnicad.nucleo import aislado
from omnicad.ui.comando import hits
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=5, height=12, name="eje")
    _ok(s, "create_box", length=30, width=30, height=12, x=60, name="placa")
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.sesion_de_prueba = s
    v.resize(1366, 728)
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    aislado.cerrar_trabajador()


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def _teclear(w, texto):
    w.setFocus()
    w.selectAll()
    QTest.keyClick(w, Qt.Key_Delete)
    QTest.keyClicks(w, texto)
    QTest.qWait(900)


def _abrir(v, clave):
    """La tarjeta abierta como la deja una persona: cara elegida, «Modelado» y la holgura tildados."""
    q = v.ejecutar_comando(CATALOGO[clave]())
    cuerpo, filtro = ("eje", "%CYLINDER") if clave == "rosca" else ("placa", ">Z")
    h = hits(_refs(v.sesion_de_prueba, filtro, "cara", cuerpo)[0], v.doc.estado_final)[0]
    if clave == "rosca":
        q.set_valor("caras", [h])
        assert q.valores["modelada"]          # la tarjeta nueva ya la trae
    else:
        h["punto"] = (60, 0, 12)
        q.set_valor("colocacion", [h])
        q.set_valor("rosca", "cosmetica")
        q.widgets["rosca_modelada"].click()
    q.widgets["impresion"].click()
    QTest.qWait(900)
    return q


def _aceptar(v, q):
    n = len(v.doc.operaciones)
    editando = q.ctx.op is not None
    QTest.mouseClick(q.boton_ok, Qt.LeftButton)
    for _ in range(600):
        if v.panel is None:
            break
        QTest.qWait(20)
    assert v.panel is None and len(v.doc.operaciones) == n + (0 if editando else 1)
    return v.doc.operaciones[-1]


def _editar(v, op):
    v.editar_operacion(op.id)
    QTest.qWait(200)
    return v.panel


@pytest.mark.parametrize("clave", ["rosca", "agujero"])
def test_escribir_la_holgura_guardar_reabrir_y_cambiarla(ventana, tmp_path, clave):
    v = ventana
    q = _abrir(v, clave)
    campo = q.widgets["holgura_mm"]
    assert campo.isVisible() and campo.text() == "0,2 mm"      # arranca en Preferencias
    nota = q.widgets["nota_holgura"]
    assert nota.text() == "0,1 mm en esta pieza y 0,1 en la otra"
    for _ in range(300):                     # la previa de una rosca ocupa el hilo: el desplazamiento llega después
        if nota.visibleRegion().boundingRect().height() > 0:
            break
        QTest.qWait(20)
    assert nota.visibleRegion().boundingRect().height() > 0        # la tarjeta bajó sola hasta lo nuevo
    _teclear(campo, "0,5")
    assert nota.text() == "0,25 mm en esta pieza y 0,25 en la otra"
    q.set_valor("otra_pieza", "metalica")
    QTest.qWait(900)
    assert nota.text() == "0,5 mm en esta pieza"
    op = _aceptar(v, q)
    assert (op.p["holgura_3d"], op.p["otra_pieza"]) == ("0.5 mm", "metalica")

    ruta = str(tmp_path / "p.omnicad")
    _ok(v.sesion_de_prueba, "save_document", path=ruta)
    otra = api.Sesion()
    _ok(otra, "open_document", path=ruta)
    assert otra.doc.operaciones[-1].p["holgura_3d"] == "0.5 mm"

    q = _editar(v, op)
    assert q.widgets["holgura_mm"].text() == "0,5 mm"
    _teclear(q.widgets["holgura_mm"], "0,3")
    assert _aceptar(v, q).p["holgura_3d"] == "0.3 mm"


@pytest.mark.parametrize("clave", ["rosca", "agujero"])
@pytest.mark.parametrize("malo", ["", "0", "-1", "abc", "1000000"])
def test_un_valor_raro_se_dice_en_un_renglon_y_no_deja_aceptar(ventana, clave, malo):
    q = _abrir(ventana, clave)
    campo = q.widgets["holgura_mm"]
    _teclear(campo, malo) if malo else (campo.selectAll(), QTest.keyClick(campo, Qt.Key_Delete))
    QTest.qWait(600)
    assert not q.boton_ok.isEnabled()
    assert q.mensaje.text() and "\n" not in q.mensaje.text() and len(q.mensaje.text()) <= 60, q.mensaje.text()
    assert q.widgets["nota_holgura"].text() == ""
    _teclear(campo, "0,4")
    QTest.qWait(600)
    assert q.boton_ok.isEnabled()
    q.cancelar()


def test_una_expresion_se_conserva_y_el_paso_viejo_no_cambia(ventana):
    v = ventana
    s = v.sesion_de_prueba
    _ok(s, "create_parameter", name="juego", expression="0.4 mm")
    q = _abrir(v, "rosca")
    _teclear(q.widgets["holgura_mm"], "juego")
    op = _aceptar(v, q)
    assert op.p["holgura_3d"] == "(juego) / 2"
    q = _editar(v, op)
    assert q.widgets["holgura_mm"].text() == "juego"
    assert _aceptar(v, q).p["holgura_3d"] == "(juego) / 2"

    # un paso hecho antes (por API, con su expresión propia): abrir y aceptar no le cambia nada
    _ok(s, "edit_feature", feature=op.nombre, params={"holgura_3d": "0.05 + 0.1", "otra_pieza": "impresa"})
    antes, volumen = dict(v.doc.operaciones[-1].p), _volumen(s)
    q = _editar(v, v.doc.operaciones[-1])
    despues = _aceptar(v, q)
    assert despues.p["holgura_3d"] == antes["holgura_3d"] == "0.05 + 0.1"
    assert _volumen(s) == pytest.approx(volumen, rel=1e-9)


def _volumen(s):
    return _ok(s, "get_scene_info")["bodies"][0]["volume"]


def test_la_api_pone_la_holgura_al_crear_y_al_editar():
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=5, height=12)
    _ok(s, "create_thread", faces="%CYLINDER", thread="M10", modeled=True, print_clearance=0.2)
    con_02 = _volumen(s)
    _ok(s, "edit_feature", feature=s.doc.operaciones[-1].nombre, params={"holgura_3d": "0.5 mm"})
    assert s.doc.operaciones[-1].p["holgura_3d"] == "0.5 mm" and _volumen(s) < con_02 - 1
