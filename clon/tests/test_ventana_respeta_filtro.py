# -*- coding: utf-8 -*-
"""El recuadro sin comando elegía el cuerpo entero aunque estuviera elegido «solo aristas»."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.nucleo import referencias as refs  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.timeline.operaciones import OpPrimitiva  # noqa: E402


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", largo="40", ancho="30", alto="20"))
    v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1280, 800)
    v.show()
    QTest.qWait(50)
    v.visor.encuadrar()
    QTest.qWait(300)
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    QTest.qWait(1)
    assert app


def recuadro(v, hacia_la_derecha):
    """Arrastre de esquina a esquina de la vista, empezando en el fondo."""
    w, h = v.visor.width() - 3, v.visor.height() - 3
    a, b = (QPoint(3, 3), QPoint(w, h)) if hacia_la_derecha else (QPoint(w, h), QPoint(3, 3))
    QTest.mousePress(v.visor, Qt.LeftButton, Qt.NoModifier, a)
    for p in (QPoint(v.visor.width() // 2, v.visor.height() // 2), b):
        QApplication.sendEvent(v.visor, QMouseEvent(QEvent.MouseMove, QPointF(p), QPointF(v.visor.mapToGlobal(p)),
                                                    Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    QTest.mouseRelease(v.visor, Qt.LeftButton, Qt.NoModifier, b)
    return [h["tipo"] for h in v.seleccion]


@pytest.mark.parametrize("derecha", [True, False])
@pytest.mark.parametrize("como, esperado", [
    (None, ["cuerpo"]),
    ("prioridad_arista", ["arista"] * 12),
    ("prioridad_cara", ["cara"] * 6),
    ("prioridad_cuerpo", ["cuerpo"]),
])
def test_el_recuadro_elige_lo_que_deja_el_filtro(ventana, derecha, como, esperado):
    if como:
        ventana.acciones[como].trigger()
    assert recuadro(ventana, derecha) == esperado


def test_con_solo_la_casilla_de_aristas(ventana):
    for g in ventana.FILTROS_GRUPO:
        accion = ventana.acciones[f"filtro_{g}"]
        if g != "aristas" and accion.isChecked():
            accion.trigger()
    assert recuadro(ventana, True) == ["arista"] * 12


def test_las_referencias_en_tanda_son_las_de_siempre():
    """`_familia` recuerda las huellas y el recuadro reusa caja y mapa: sale lo mismo, también en una pieza ya cortada."""
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", largo="40", ancho="30", alto="20"))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="cilindro", radio="5", alto="40", operacion="cortar"))
    forma = next(iter(doc.estado_final.cuerpos.values())).forma
    aristas = refs.subformas(forma, "arista")
    caja, mapa = geo.caja_envolvente(forma), refs.mapa_de_subformas(forma, "arista")
    en_tanda = [refs.referencia("c", a, forma, caja, mapa) for a in aristas]
    solas = []
    for a in aristas:
        refs._FAMILIAS.clear()
        solas.append(refs.referencia("c", a, forma))
    assert en_tanda == solas
