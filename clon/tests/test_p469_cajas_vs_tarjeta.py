"""P-469: las cajas de medida no quedan bajo la tarjeta del comando, el cubo ni la barra (ventana completa)."""
import pytest
from PySide6.QtCore import QPoint, QRect, QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad.timeline.documento import Documento
from omnicad.ui.comandos import CATALOGO


@pytest.fixture(scope="module")
def app_qt():
    return QApplication.instance() or QApplication([])


def _tapados(ventana):
    area, visor = ventana.area, ventana.visor
    gestor = ventana.panel.manipuladores
    gestor._ubicar_cajas()
    fuera = []
    for nombre in ("panel", "viewcube", "barra"):
        w = getattr(area, nombre, None)
        if w is not None and w.isVisible():
            fuera.append((nombre, QRect(visor.mapFromGlobal(w.mapToGlobal(QPoint(0, 0))), w.size())))
    return [(c, n) for c, r in gestor.rectangulos_cajas().items() for n, o in fuera if r.intersects(o)], len(gestor.rectangulos_cajas())


@pytest.mark.parametrize("ancho, alto, letra", [(1280, 720, 1.0), (1024, 700, 1.5)])
def test_las_medidas_del_prisma_no_quedan_bajo_la_tarjeta(app_qt, tmp_path, ancho, alto, letra):
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    fuente = app_qt.font()
    if letra != 1.0:
        f = app_qt.font()
        f.setPointSizeF(f.pointSizeF() * letra)
        app_qt.setFont(f)
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.resize(ancho, alto)
        v.show()
        v.set_documento(Documento())
        QTest.qWait(1)
        v.ejecutar_comando(CATALOGO["caja"]())
        QTest.qWait(1)
        assert v.panel is not None
        v.panel.valores.update({"ancho": "100", "largo": "60", "alto": "40"})
        v.panel.manipuladores.redibujar()
        QTest.qWait(1)
        tapados, n = _tapados(v)
        assert n >= 1
        assert not tapados, tapados
    finally:
        if v.panel is not None:
            v.panel.cancelar()
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app_qt.setFont(fuente)
