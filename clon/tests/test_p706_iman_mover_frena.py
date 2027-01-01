# -*- coding: utf-8 -*-
"""P-706: al arrastrar en Mover/copiar las piezas se frenan al tocarse; tirando más, pasan."""
import numpy as np
import pytest
from PySide6.QtCore import QPointF, QSettings
from PySide6.QtWidgets import QApplication
from omnicad import api
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20, "x": 60})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def _arrastrar_x(ventana, dx, incremento=False):
    """El valor que deja la flecha X cuando el mouse pide correr `dx` mm."""
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    ids = list(ventana.doc.estado_en(ventana.doc.marcador).cuerpos)
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": ids[0]}}])
    g = p.manipuladores
    g.actualizar()
    t = next(m for m in g.manips if m.ident == "triada")
    t.imanes = [np.array([50.0, t.centro[1], t.centro[2]])]       # centro de la cara del otro cubo: enterraba la pieza
    est = t.empezar(g, QPointF(*g.pantalla([t.centro + t.ejes[0] * t.largo * 0.6])[0][0]), ("eje", 0))
    s, _ = g.pantalla([t.centro + t.ejes[0] * (est["s0"] + dx)])
    nuevos = t.mover(g, est, QPointF(*s[0]))
    if incremento:
        ventana.visor.config.incremental, ventana.visor.config.incrementos = True, (3.0, 15.0)
        g._a_incrementos(t, nuevos)
    return nuevos["dx"], t, g


@pytest.mark.parametrize("pedido", [39.5, 40.5])
def test_frena_justo_al_tocar(ventana, pedido):
    dx, t, _g = _arrastrar_x(ventana, pedido)
    assert dx == pytest.approx(40.0, abs=1e-6)             # el cubo termina en x = 10, el otro empieza en 50
    assert t._iman_actual is not None


def test_el_iman_de_puntos_no_entierra_la_pieza(ventana):
    dx, t, _g = _arrastrar_x(ventana, 50.0)                # el punto de x = 50 metería 10 mm una en otra
    assert dx == pytest.approx(50.0, abs=0.3)
    assert t._iman_actual is None


def test_los_saltos_no_corren_el_contacto(ventana):
    dx, _t, _g = _arrastrar_x(ventana, 40.5, incremento=True)
    assert dx == pytest.approx(40.0, abs=1e-6)
