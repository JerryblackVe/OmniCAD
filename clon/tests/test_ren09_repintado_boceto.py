# -*- coding: utf-8 -*-
"""REN-09: arrastrar un punto del boceto repinta solo lo que cambió, sin tocar el navegador ni el cubo."""
import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QMouseEvent, QRegion
from PySide6.QtWidgets import QApplication

from omnicad.restricciones import Boceto


@pytest.fixture
def lienzo(tmp_path):
    from omnicad.timeline.documento import Documento
    from omnicad.timeline.operaciones import OpBoceto
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    app = QApplication.instance() or QApplication([])
    b = Boceto()
    for i in range(30):
        b.agregar_linea((i % 6 * 6, i // 6 * 6), (i % 6 * 6 + 4, i // 6 * 6 + 2))
    doc = Documento()
    doc.agregar(OpBoceto("sk", "Boceto1", boceto=b, plano="XY"))
    v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1200, 800)
    v.show()
    app.processEvents()
    v.editar_operacion("sk")
    app.processEvents()
    v.visor.encuadrar()
    app.processEvents()
    yield v.modo_boceto.lienzo
    if v.modo_boceto.activo:
        v.modo_boceto.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _mouse(w, tipo, punto, boton, botones):
    p = QPointF(punto)
    QApplication.sendEvent(w, QMouseEvent(tipo, p, w.mapToGlobal(p), boton, botones, Qt.NoModifier))


def _arrastrar(lienzo, desde, hasta, pasos, por_cuadro):
    """Como el bucle de eventos: tras cada movimiento se repinta lo que el lienzo pidió (o todo)."""
    _mouse(lienzo, QEvent.MouseButtonPress, desde, Qt.LeftButton, Qt.LeftButton)
    for i in range(1, pasos + 1):
        _mouse(lienzo, QEvent.MouseMove, desde + (hasta - desde) * (i / pasos), Qt.NoButton, Qt.LeftButton)
        region = lienzo._region_pendiente
        lienzo.repaint() if region is None else lienzo.repaint(region)
        por_cuadro(region)
    _mouse(lienzo, QEvent.MouseButtonRelease, hasta, Qt.LeftButton, Qt.NoButton)


def _punto_central(lienzo):
    curva = list(lienzo.b.curvas.values())[14]
    return lienzo.a_px(*lienzo.b.coords(curva.p1))


def _encima(lienzo):
    return {type(w).__name__: w for w in lienzo._hermanos_encima()}


class _Cuenta:
    def __init__(self, widgets):
        self.n = dict.fromkeys(widgets, 0)
        self.widgets = widgets

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Paint:
            for k, w in self.widgets.items():
                if obj is w:
                    self.n[k] += 1
        return False


def test_arrastrar_no_repinta_el_navegador_ni_el_cubo(lienzo):
    from PySide6.QtCore import QObject
    hermanos = _encima(lienzo)
    assert "Navegador" in hermanos and "ViewCube" in hermanos, f"no están encima del lienzo: {list(hermanos)}"
    cuenta = _Cuenta({k: hermanos[k] for k in ("Navegador", "ViewCube")})

    class Filtro(QObject):
        def eventFilter(self, obj, ev):
            return cuenta.eventFilter(obj, ev)
    filtro = Filtro()
    for w in cuenta.widgets.values():
        w.installEventFilter(filtro)
    desde = _punto_central(lienzo)
    antes = np.array(lienzo.b.coords(list(lienzo.b.curvas.values())[14].p1))
    _arrastrar(lienzo, desde, desde + QPointF(30, -18), 12, lambda r: None)
    despues = np.array(lienzo.b.coords(list(lienzo.b.curvas.values())[14].p1))
    assert np.linalg.norm(despues - antes) > 0.1, "el punto no se movió"
    # el 1.er cuadro repinta todo (nada previo con qué comparar); los otros 11 dejan el navegador y el cubo quietos
    assert max(cuenta.n.values()) <= 1, f"se repintaron durante el arrastre: {cuenta.n}"


def _sin_restos(lienzo, destino):
    """Lo que cambia de un cuadro al siguiente no cae fuera de lo que se pidió repintar (imagen incremental = completa)."""
    desde = _punto_central(lienzo)
    previa = [lienzo.grab().toImage()]
    revisados = []

    def revisar(region):
        actual = lienzo.grab().toImage()
        a = np.frombuffer(previa[0].constBits(), np.uint8).reshape(previa[0].height(), previa[0].width(), -1)
        b = np.frombuffer(actual.constBits(), np.uint8).reshape(actual.height(), actual.width(), -1)
        cambio = (a != b).any(axis=2)
        previa[0] = actual
        if region is None:
            return
        for r in QRegion(lienzo.rect()).subtracted(region):
            assert not cambio[r.top():r.bottom() + 1, r.left():r.right() + 1].any(),                 f"cambió algo bajo lo que no se repintó: {r}"
        revisados.append(region)

    _arrastrar(lienzo, desde, desde + destino, 12, revisar)
    assert revisados, "ningún cuadro pidió repintar solo una parte"


def test_el_cuadro_parcial_no_deja_cambios_bajo_lo_excluido(lienzo):
    _sin_restos(lienzo, QPointF(40, 25))


def test_con_cotas_y_perfiles_tampoco_deja_restos(lienzo):
    """Una cota larga pegada a lo que se arrastra se estira lejos del punto: no puede quedar a medio borrar."""
    from PySide6.QtWidgets import QApplication
    b = lienzo.b
    for curva in list(b.curvas.values())[12:17]:
        b.agregar_cota("distancia", [curva.id], "4.4")
    lienzo.resolver()
    QApplication.processEvents()
    _sin_restos(lienzo, QPointF(30, -20))


def test_si_lo_movido_pasa_bajo_el_navegador_se_repinta_ahi(lienzo):
    nav = _encima(lienzo)["Navegador"]
    centro = lienzo.mapFromParent(nav.geometry().center())
    desde = _punto_central(lienzo)
    regiones = []
    _arrastrar(lienzo, desde, QPointF(centro), 12, regiones.append)
    assert regiones[-1] is not None and regiones[-1].contains(QPoint(centro)), \
        "el punto llegó bajo el navegador y esa zona no se pidió repintar"
