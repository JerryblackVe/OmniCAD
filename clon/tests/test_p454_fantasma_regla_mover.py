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


def _preparar(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid = next(iter(ventana.doc.estado_en(ventana.doc.marcador).cuerpos))
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    g = p.manipuladores
    return p, g, next(m for m in g.manips if isinstance(m, FantasmaMover))


def test_p489_solo_la_sombra_del_original(ventana):
    """P-489/B-1194/B-1206: con movimiento se dibuja solo el original translúcido (sin caja, líneas ni guías); sin él, nada."""
    p, g, fan = _preparar(ventana)
    pasos, sucio = len(ventana.doc.operaciones), ventana.doc.modificado
    assert fan.dibujar(g, False) == []                # sin movimiento no se ve nada
    p.set_valor("dx", "3 mm")
    p.set_valor("dy", "4 mm")
    p.set_valor("rz", "45 deg")
    g.redibujar()
    prims = fan.dibujar(g, False)
    assert len(prims) == 1 and prims[0][0] == "tris" and prims[0][3] < 0.5     # una sola primitiva: triángulos translúcidos
    assert len(prims[0][1]) == 36                     # los 12 triángulos de la caja de 10 mm
    assert not hasattr(g, "_regla")                   # el valor va en los campos del visor, no en un cartel aparte
    assert len(ventana.doc.operaciones) == pasos and ventana.doc.modificado == sucio


def test_p489_tres_campos_y_tab_x_y_z(ventana):
    """P-489/B-1198: con movimiento hay 3 campos (X, Y, Z) con el mismo texto que la tarjeta; Tab aplica y pasa al siguiente."""
    p, g, _fan = _preparar(ventana)
    p.set_valor("dx", "19.98 mm")
    g.redibujar()
    g.sincronizar_cajas()
    assert list(g.cajas) == ["dx", "dy", "dz"]
    assert g.cajas["dx"].text() == str(p.valores["dx"])           # B-1198: sin redondeo propio
    g.cajas["dy"].setText("5")
    assert g.cajas["dy"].focusNextPrevChild(True)
    assert p.valores["dy"] == "5 mm"
    assert g.cajas["dz"].hasFocus() or g.cajas["dz"].selectedText() == g.cajas["dz"].text()
