# -*- coding: utf-8 -*-
"""P-454: Mover/copiar dibuja el fantasma del original y una regla en vivo («5,0 mm · 45,0°») sin tocar el kernel."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from omnicad import api
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.manipuladores import FantasmaMover
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def test_fantasma_y_regla_siguen_los_valores_del_panel(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid = next(iter(ventana.doc.estado_en(ventana.doc.marcador).cuerpos))
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    g = p.manipuladores
    fan = next(m for m in g.manips if isinstance(m, FantasmaMover))
    assert fan.regla(g) is None and fan.dibujar(g, False) == []   # sin movimiento no se ve nada
    p.set_valor("dx", "3 mm")
    p.set_valor("dy", "4 mm")
    p.set_valor("rz", "45 deg")
    g.redibujar()
    texto, punto = fan.regla(g)
    assert texto == "5,0 mm · X 3,0 · Y 4,0 · 45,0°"      # P-435: medida por eje
    prims = fan.dibujar(g, False)
    assert len(prims) == 4                      # caja + recta (hay 2 ejes) + guías punteadas de X e Y (P-435)
    assert len(prims[2][1]) == 24 and len(prims[3][1]) == 24      # 12 tramos punteados por guía
    assert g._regla is not None and g._regla.text() == texto
    p.set_valor("dx", "0 mm")
    p.set_valor("dy", "0 mm")
    p.set_valor("rz", "0 deg")
    g.redibujar()
    assert g._regla.isHidden()


def test_p435_guias_punteadas_sin_crear_pasos(ventana):
    """P-435: guías punteadas por eje y medida de cada eje al arrastrar; no se crea ningún paso ni se ensucia el documento."""
    from omnicad.ui.manipuladores import _punteada
    import numpy as np
    seg = _punteada([0, 0, 0], [10, 0, 0], 4)
    assert seg.shape == (8, 3) and np.allclose(seg[0], [0, 0, 0]) and np.allclose(seg[1], [1.25, 0, 0])   # tramo sí…
    assert np.allclose(seg[2], [2.5, 0, 0])                                                              # …tramo no
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid = next(iter(ventana.doc.estado_en(ventana.doc.marcador).cuerpos))
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    g = p.manipuladores
    fan = next(m for m in g.manips if isinstance(m, FantasmaMover))
    pasos, sucio = len(ventana.doc.operaciones), ventana.doc.modificado
    p.set_valor("dz", "7 mm")
    g.redibujar()
    assert fan.regla(g)[0] == "7,0 mm" and len(fan.dibujar(g, False)) == 2     # un solo eje: sin desglose, 1 guía y sin recta repetida (B-1194)
    p.set_valor("dx", "2 mm")
    p.set_valor("dy", "3 mm")
    g.redibujar()
    assert fan.regla(g)[0].startswith("7,9 mm · X 2,0 · Y 3,0 · Z 7,0") and len(fan.dibujar(g, False)) == 5
    assert len(ventana.doc.operaciones) == pasos and ventana.doc.modificado == sucio
