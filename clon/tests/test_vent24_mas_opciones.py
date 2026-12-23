"""VENT-24: al abrir cualquier tarjeta, el botón «Más opciones» se ve sin bajar (1366×900, letra 100 %)."""
import importlib.util
from pathlib import Path

from PySide6.QtCore import QPoint
from PySide6.QtTest import QTest
from test_manipuladores import app_qt  # noqa: F401  (fixture)

from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.ventana import VentanaPrincipal

RUTA = Path(__file__).resolve().parents[2] / "scripts" / "auditoria_tarjetas.py"
# Las resuelve VENT-22 (B-1386), que pliega campos en esas tarjetas; al integrarlo se borran de acá.
EXCEPCIONES = {"multitransformar": "12 campos a la vista", "patron_rectangular_3d": "11 campos a la vista"}


def _medir(panel):
    QTest.qWait(50)
    seccion = panel.seccion
    if seccion is None or not seccion.isVisible():
        return None
    vista = panel.desplazador.viewport()
    return seccion.boton.mapTo(vista, QPoint(0, seccion.boton.height())).y(), vista.height()


def test_vent24_mas_opciones_a_la_vista_al_abrir():
    spec = importlib.util.spec_from_file_location("auditoria_tarjetas", RUTA)
    auditoria = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(auditoria)
    auditoria.TAMANO = (1366, 900)
    auditoria.medir = _medir
    auditoria.violaciones = lambda m: [("v", m)] if m and m[0] > m[1] else []
    tapados = {k: r["violaciones"][0][1] for k, r in auditoria.auditar().items() if r["violaciones"] and k not in EXCEPCIONES}
    assert not tapados, f"(borde de abajo del botón, alto visible): {tapados}"


def test_vent24_medir_crece_con_resultados_y_no_saltan(app_qt):  # noqa: F811
    v = VentanaPrincipal(crear_documento_ejemplo())
    v.resize(1366, 900)
    v.show()
    v.ejecutar_comando(CATALOGO["medir"]())
    QTest.qWait(300)
    panel = v.panel
    alto = panel.height()
    filas = [("Distancia", "10.000 mm", "10", [])] * 4
    panel.comando._secciones = lambda *_: [("Resultados", filas)]
    panel.comando.mostrar(panel.valores, panel.ctx)
    QTest.qWait(300)
    tabla = panel.widgets["resultados"]
    assert panel.height() > alto and tabla.height() >= tabla.sizeHint().height()
    y = tabla.mapTo(panel, QPoint(0, 0)).y()
    for abierta in (True, False):
        panel.seccion.boton.setChecked(abierta)
        QTest.qWait(200)
        assert tabla.mapTo(panel, QPoint(0, 0)).y() == y, abierta
    panel.cancelar()
    v.doc.modificado = False
    v.close()
