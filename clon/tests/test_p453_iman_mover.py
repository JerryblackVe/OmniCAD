# -*- coding: utf-8 -*-
"""P-453: al arrastrar la tríada de Mover/copiar, su centro se engancha a vértices y centros de cara de otros cuerpos."""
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


def _triada(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    ids = list(ventana.doc.estado_en(ventana.doc.marcador).cuerpos)
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": ids[0]}}])
    g = p.manipuladores
    g.actualizar()
    return p, g, next(m for m in g.manips if m.ident == "triada")


def test_la_esfera_se_engancha_a_otro_cuerpo_y_no_al_propio(ventana):
    p, g, t = _triada(ventana)
    assert len(t.imanes) >= 8                                           # esquinas, medios y centros del 2.º cuerpo
    destino = min(t.imanes, key=lambda q: np.linalg.norm(q - t.centro))
    s, _ = g.pantalla([destino])
    cerca = np.asarray(destino) + 0.0
    est = t.empezar(g, QPointF(*g.pantalla([t.centro])[0][0]), ("esfera", 0))
    assert est is not None
    nuevos = t.mover(g, est, QPointF(float(s[0][0]) + 3.0, float(s[0][1]) + 2.0))
    base = est["c"]
    esperado = cerca - base
    assert np.allclose([nuevos["dx"], nuevos["dy"], nuevos["dz"]], est["v0"] + esperado, atol=1e-6)
    assert t._iman_actual is not None


def test_lejos_de_todo_no_engancha(ventana):
    p, g, t = _triada(ventana)
    est = t.empezar(g, QPointF(*g.pantalla([t.centro])[0][0]), ("esfera", 0))
    t.imanes = [np.array([1e4, 1e4, 1e4])]                              # fuera de pantalla: nada cerca
    t.mover(g, est, QPointF(*g.pantalla([t.centro])[0][0]) + QPointF(5, 5))
    assert t._iman_actual is None
