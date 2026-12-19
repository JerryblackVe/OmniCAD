"""P-488: Mover/copiar › Girar con «Eje»: una sola manija (el anillo de Fusion: círculo punteado con marcas cada 90°) y el cartel
con los grados siempre a la vista; arrastrarla cambia el ángulo."""
import pytest
from PySide6.QtCore import QPointF, QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui import manipuladores as mp
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20, "x": 30})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1280, 800)
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def test_girar_con_eje_tiene_una_sola_manija_con_cartel(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    estado = ventana.doc.estado_final
    p.set_valor("cuerpos", [hit_desde_ref({"tipo": "cuerpo", "cuerpo": next(iter(estado.cuerpos))}, estado)])
    p.set_valor("tipo", "rotacion")
    p.set_valor("eje", [hit_desde_ref({"tipo": "eje", "id": "Z"}, estado)])
    g = p.manipuladores
    g.actualizar()
    asas = [m for m in g.manips if not isinstance(m, mp.FantasmaMover)]       # el fantasma de la pieza no es una manija
    assert len(asas) == 1 and isinstance(asas[0], mp.AnilloAngulo)
    anillo = asas[0]
    assert [c[0] for c in anillo.cajas(g, None)] == ["angulo"]          # el cartel con los grados, sin tocar nada
    prims = anillo.dibujar(g, ("asa",))                 # con el ratón encima: círculo y 4 marcas
    assert len(prims) > 3
    est = anillo.empezar(g, QPointF(*g.pantalla([anillo.asa(g)])[0][0]), "asa")
    assert est is not None
    sig = anillo.centro + anillo.u * anillo._r(g)                    # el asa (a 90°) se arrastra hasta el 0°
    nuevos = anillo.mover(g, est, QPointF(*g.pantalla([sig])[0][0]))
    assert nuevos["angulo"] == pytest.approx(0.0, abs=1e-6)


def test_b1302_el_cartel_sigue_a_la_tarjeta_al_arrastrar(ventana):
    """B-1302: el cartel del anillo tiene el foco desde que nace; arrastrando el asa tiene que mostrar el mismo ángulo que la tarjeta."""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QMouseEvent
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    estado = ventana.doc.estado_final
    p.set_valor("cuerpos", [hit_desde_ref({"tipo": "cuerpo", "cuerpo": next(iter(estado.cuerpos))}, estado)])
    p.set_valor("tipo", "rotacion")
    p.set_valor("eje", [hit_desde_ref({"tipo": "eje", "id": "Z"}, estado)])
    g = p.manipuladores
    g.actualizar()
    ventana.activateWindow()
    g.enfocar_caja(forzar=True)
    QApplication.processEvents()
    assert g.cajas["angulo"].hasFocus(), "la caja tiene que tener el foco, como en Windows"
    anillo = next(m for m in g.manips if isinstance(m, mp.AnilloAngulo))
    visor = g.visor

    def raton(tipo, pos, boton, botones):
        q = QPointF(*pos)
        QApplication.sendEvent(visor, QMouseEvent(tipo, q, q, boton, botones, Qt.NoModifier))
    desde = g.pantalla([anillo.asa(g)])[0][0]
    hasta = g.pantalla([anillo.centro + anillo.u * anillo._r(g)])[0][0]
    raton(QEvent.MouseButtonPress, desde, Qt.LeftButton, Qt.LeftButton)
    for k in range(1, 5):
        raton(QEvent.MouseMove, desde + (hasta - desde) * k / 4, Qt.NoButton, Qt.LeftButton)
        assert g.cajas["angulo"].text() == p.valores["angulo"], "el cartel quedó con un valor viejo"
    raton(QEvent.MouseButtonRelease, hasta, Qt.LeftButton, Qt.NoButton)
    assert g.cajas["angulo"].text() == p.valores["angulo"]
    assert p.valores["angulo"] != "90 deg"
