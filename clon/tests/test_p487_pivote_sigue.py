# -*- coding: utf-8 -*-
"""P-487 / B-1199: el punto de giro de Mover/copiar sigue al mouse, engancha a cualquier cuerpo y el clic lo fija."""
import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, QSettings, Qt
from PySide6.QtGui import QMouseEvent, QPointingDevice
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
    assert api.llamar(s, "create_cylinder", {"radius": 4, "height": 50})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def _giro(ventana):
    """Mover/copiar con «Definir punto de giro»: (gestor, asa, id del primer cuerpo, id del segundo)."""
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    ids = list(ventana.doc.estado_en(ventana.doc.marcador).cuerpos)
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": ids[0]}}])
    p.set_valor("definir_pivote", True)
    g = p.manipuladores
    g.actualizar()
    return p, g, next(m for m in g.manips if m.ident == "posicion:pivote"), ids


def _evento(tipo, q, botones=Qt.NoButton):
    p = QPointF(*q)
    return QMouseEvent(tipo, p, p, Qt.LeftButton if tipo != QEvent.MouseMove else Qt.NoButton, botones,
                       Qt.NoModifier, QPointingDevice.primaryPointingDevice())


def test_el_punto_sigue_y_engancha_a_otro_cuerpo(ventana):
    p, g, asa, ids = _giro(ventana)
    assert asa.sigue_mouse
    # un cuadrante del cilindro (cuerpo que NO está elegido) es candidato aunque el cuerpo elegido sea la caja
    visibles = [pt for pt, t in asa._ofrecidos(g) if t == "cuadrante"]
    assert visibles
    destino = max(visibles, key=lambda q: q[2])
    s, ok = g.pantalla([destino])
    asa.seguir(g, QPointF(float(s[0][0]) + 1.0, float(s[0][1]) + 1.0))
    assert np.allclose(asa.punto, destino, atol=1e-6)
    assert np.allclose(p.valores["pivote_xyz"], destino, atol=1e-6)


def test_el_punto_sigue_a_la_arista_y_la_resalta(ventana):
    p, g, asa, ids = _giro(ventana)
    ventana.visor.vista("frente")
    g.redibujar()
    # arista vertical de la caja a 1/4 de su altura: lejos de las esquinas y del punto medio
    cajas = np.array(__import__("omnicad.nucleo.geometria", fromlist=["x"]).caja_envolvente(
        ventana.doc.estado_en(ventana.doc.marcador).cuerpos[ids[0]].forma))
    a, b = np.array([cajas[0][0], cajas[0][1], cajas[0][2]]), np.array([cajas[0][0], cajas[0][1], cajas[1][2]])
    q = a + (b - a) * 0.25
    s, ok = g.pantalla([q])
    asa.seguir(g, QPointF(float(s[0][0]), float(s[0][1])))
    assert float(np.linalg.norm(np.asarray(asa.punto)[:2] - q[:2])) < 1.0          # quedó sobre esa arista
    assert g._resalte_pivote                                                      # y la arista se resalta


def test_el_clic_fija_el_punto_y_no_toca_la_seleccion(ventana):
    p, g, asa, ids = _giro(ventana)
    centro = g.pantalla([asa.punto])[0][0]
    q = (float(centro[0]) + 40.0, float(centro[1]) + 25.0)
    antes = list(p.valores["cuerpos"])
    asa.seguir(g, QPointF(*q))
    fijado = np.array(asa.punto)
    assert g.eventFilter(ventana.visor, _evento(QEvent.MouseButtonPress, q, Qt.LeftButton))     # consumido: no deselecciona
    assert g.eventFilter(ventana.visor, _evento(QEvent.MouseButtonRelease, q))
    assert p.valores["cuerpos"] == antes
    assert p.valores["pivote_fijo"] is True
    g.actualizar()
    asa2 = next(m for m in g.manips if m.ident == "posicion:pivote")
    assert not asa2.sigue_mouse
    g.eventFilter(ventana.visor, _evento(QEvent.MouseMove, (q[0] + 30.0, q[1] + 30.0)))
    assert np.allclose(p.valores["pivote_xyz"], fijado, atol=1e-6)               # fijo: ya no sigue al mouse
    p.set_valor("definir_pivote", False)
    g.actualizar()
    assert "pivote_fijo" not in p.valores                                         # al salir del modo, vuelve a seguir
