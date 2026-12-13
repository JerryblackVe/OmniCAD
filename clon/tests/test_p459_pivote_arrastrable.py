# -*- coding: utf-8 -*-
"""P-459: el punto de giro de Mover/copiar se arrastra con imán a esquinas y centros de cara."""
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
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def test_pivote_arrastrado_se_guarda_y_engancha(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid = next(iter(ventana.doc.estado_en(ventana.doc.marcador).cuerpos))
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    p.set_valor("definir_pivote", True)
    g = p.manipuladores
    g.actualizar()
    asa = next(m for m in g.manips if m.ident == "posicion:pivote")
    assert len(asa.candidatos) > 4                                      # esquinas, medios y centros de cara
    destino = max(asa.candidatos, key=lambda c: c[0][0] + c[0][1] + c[0][2])[0]
    s, ok = g.pantalla([destino])
    pos = QPointF(float(s[0][0]) + 2.0, float(s[0][1]) + 1.0)           # cerca de la esquina: imán
    est = asa.empezar(g, QPointF(*g.pantalla([asa.punto])[0][0]), "mover")
    assert est is not None
    asa.mover(g, est, pos)
    assert np.allclose(p.valores["pivote_xyz"], destino, atol=1e-6)
    assert np.allclose(asa.punto, destino, atol=1e-6)


def test_agarrar_el_pivote_gana_a_la_esfera(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid = next(iter(ventana.doc.estado_en(ventana.doc.marcador).cuerpos))
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    p.set_valor("definir_pivote", True)
    g = p.manipuladores
    g.actualizar()
    asa = next(m for m in g.manips if m.ident == "posicion:pivote")
    q = g.pantalla([asa.punto])[0][0]
    hits = [(m.tocar(g, q)[0], i) for i, m in enumerate(g.manips)]
    assert min(hits)[1] == g.manips.index(asa)


def test_b1193_definiendo_el_giro_la_triada_no_mueve_nada(ventana):
    """B-1193: con «Definir punto de giro» activo, la tríada y los anillos no se agarran: solo el punto de giro."""
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid = next(iter(ventana.doc.estado_en(ventana.doc.marcador).cuerpos))
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    g = p.manipuladores
    g.actualizar()
    triada = next(m for m in g.manips if m.ident == "triada")
    punta = triada.centro + triada._dir(g, 0) * triada.largo * triada.esc(g, triada.centro) * 0.9
    q = g.pantalla([punta])[0][0]
    assert g._tocado(QPointF(float(q[0]), float(q[1])))[0] is triada       # sin definir el giro, la flecha se agarra
    p.set_valor("definir_pivote", True)
    g.actualizar()
    assert all(m.ident in ("posicion:pivote", "fantasma_mover") or getattr(m, "inerte", False) for m in g.manips)
    t = g._tocado(QPointF(float(q[0]), float(q[1])))
    assert t is None or t[0].ident == "posicion:pivote"
