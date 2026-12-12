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
    assert texto == "5,0 mm · 45,0°"
    assert len(fan.dibujar(g, False)) == 2                        # caja original + línea del movimiento
    assert g._regla is not None and g._regla.text() == texto
    p.set_valor("dx", "0 mm")
    p.set_valor("dy", "0 mm")
    p.set_valor("rz", "0 deg")
    g.redibujar()
    assert g._regla.isHidden()
