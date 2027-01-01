# -*- coding: utf-8 -*-
"""P-453: al arrastrar la tríada de Mover/copiar, su centro se engancha a vértices y centros de cara de otros cuerpos."""
import numpy as np
import pytest
from PySide6.QtCore import QPointF, QSettings
from PySide6.QtWidgets import QApplication
from omnicad import api
from omnicad.ui import manipuladores as mp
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


def test_b7_imanes_incluyen_el_modelo_de_enganche(ventana):
    """B7: los imanes suman lo del `Modelo` de enganche (el origen, vértices de aristas), no solo puntos de caras."""
    p, g, t = _triada(ventana)
    assert any(np.allclose(q, 0.0, atol=1e-6) for q in t.imanes)          # el origen: sale del Modelo, no de una cara
    assert len(t.imanes) > 40


def test_b7_la_flecha_se_engancha_solo_en_su_eje(ventana):
    p, g, t = _triada(ventana)
    est = t.empezar(g, QPointF(*g.pantalla([t.centro + t.ejes[0] * t.largo * 0.6])[0][0]), ("eje", 0))
    assert est is not None
    destino = np.array([50.0, t.centro[1], t.centro[2]])                 # el centro de la cara (x = 50) del 2.º cuerpo, sobre el eje X
    assert any(np.allclose(q, destino, atol=1e-6) for q in t.imanes)
    sx, _ = g.pantalla([destino + t.ejes[0] * est["s0"]])               # el cursor lleva el asa: el centro queda en el destino
    t.freno = None                                                      # P-706: ese punto entierra la pieza; acá se prueba el imán de puntos
    nuevos = t.mover(g, est, QPointF(float(sx[0][0]) + 4.0, float(sx[0][1]) + 3.0))
    assert set(nuevos) == {"dx"}                                         # solo se mueve el eje arrastrado
    assert t._iman_actual is not None
    assert nuevos["dx"] == pytest.approx(est["v0"] + 50.0 - t.centro[0], abs=1e-6)
    t.imanes = []
    t.mover(g, est, QPointF(float(sx[0][0]) + 40, float(sx[0][1])))
    assert t._iman_actual is None



def test_p490_el_marcador_azul_sobrevive_al_rearmado_de_las_asas(ventana):
    """P-490: las asas se rearman con cada cuadro del arrastre; el anillo del enganche no se pierde en el rearmado."""
    p, g, t = _triada(ventana)
    est = t.empezar(g, QPointF(*g.pantalla([t.centro])[0][0]), ("esfera", 0))
    destino = min(t.imanes, key=lambda q: np.linalg.norm(q - t.centro))
    s, _ = g.pantalla([destino])
    g._arrastre = {"m": t, "sub": ("esfera", 0), "estado": est, "claves": set(), "antes": dict(p.valores)}
    g.arrastrar(QPointF(float(s[0][0]) + 3.0, float(s[0][1]) + 2.0))
    assert t._iman_actual is not None
    nueva = next(m for m in g.manips if m.ident == "triada")
    assert nueva is not t and nueva._iman_actual is not None
    anillo = [pr for pr in nueva.dibujar(g, ("esfera", 0)) if pr[0] == "lineas" and tuple(pr[2]) == tuple(mp.AZUL_ASA)]
    assert anillo


def test_los_saltos_no_corren_lo_enganchado(ventana):
    """Auditoría de Mover M5: enganchaba a 2,5 y el salto de 1 mm lo dejaba en 2, con la marca puesta."""
    p, g, t = _triada(ventana)
    destino = np.array([52.5, t.centro[1], t.centro[2]])
    asa = t.centro + t.ejes[0] * t.largo * 0.6 * t.esc(g, t.centro)
    for fr in np.arange(0.05, 1.5, 0.05):                          # un punto de la pantalla sobre la flecha X
        asa = t.centro + t.ejes[0] * t.largo * fr * t.esc(g, t.centro)
        q = QPointF(*g.pantalla([asa])[0][0])
        if (tocado := g._tocado(q)) and tocado[1] == ("eje", 0):
            break
    assert g.empezar_arrastre(q)
    t = g._arrastre["m"]
    t.imanes, t.freno = [destino], None
    s0 = g._arrastre["estado"]["s0"]
    g.arrastrar(QPointF(*g.pantalla([destino + t.ejes[0] * s0])[0][0]) + QPointF(3.0, 2.0))
    assert t._iman_actual is not None
    assert g.valor("dx") == pytest.approx(52.5, abs=1e-6)            # el cubo movido tiene su centro en x = 0
