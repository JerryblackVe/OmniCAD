# -*- coding: utf-8 -*-
"""P-462 / UX-13: el «?» de Mover/copiar muestra un dibujito por tipo de movimiento y lo cambia con el tipo."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from omnicad import api
from omnicad.ui.ayuda_dibujos import dibujo_movimiento
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.comandos.modificar import TIPOS_DESPLAZAMIENTO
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


def test_hay_un_dibujo_distinto_por_tipo(ventana):
    imgs = {t: dibujo_movimiento(t).toImage() for t in TIPOS_DESPLAZAMIENTO}
    assert all(not i.isNull() for i in imgs.values())
    assert len({bytes(i.constBits()) for i in imgs.values()}) == len(imgs)


def test_el_dibujo_sigue_al_tipo_y_solo_con_la_ayuda_abierta(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    assert p.dibujo_ayuda.isHidden()
    p.boton_ayuda.setChecked(True)
    assert not p.dibujo_ayuda.isHidden()
    antes = p.dibujo_ayuda.pixmap().toImage()
    p.set_valor("tipo", "rotacion")
    assert p.dibujo_ayuda.pixmap().toImage() != antes
    p.boton_ayuda.setChecked(False)
    assert p.dibujo_ayuda.isHidden()
