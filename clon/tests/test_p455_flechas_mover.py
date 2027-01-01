# -*- coding: utf-8 -*-
"""P-455: flechas del teclado mueven en la tarjeta Mover/copiar (Mayús ×10, Alt ÷10, Ctrl gira)."""
import pytest
from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication
from omnicad import api
from omnicad.ui.comandos import CATALOGO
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


def _tecla(p, tecla, mod=Qt.NoModifier):
    return p.eventFilter(p.visor, QKeyEvent(QEvent.KeyPress, tecla, mod))


def test_flechas_mueven_con_modificadores(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.valores["tipo"] = "libre"
    p._actualizar_visibles()
    assert _tecla(p, Qt.Key_Right)
    assert p.valores["dx"] == "1 mm"
    _tecla(p, Qt.Key_Right, Qt.ShiftModifier)
    assert p.valores["dx"] == "11 mm"
    _tecla(p, Qt.Key_Left, Qt.AltModifier)
    assert p.valores["dx"] == "10.9 mm"
    _tecla(p, Qt.Key_Up)
    _tecla(p, Qt.Key_PageDown)
    assert (p.valores["dy"], p.valores["dz"]) == ("1 mm", "-1 mm")
    _tecla(p, Qt.Key_Right, Qt.ControlModifier)
    assert p.valores["rx"] == "1 deg"
    p.valores["tipo"] = "rotacion"
    assert not _tecla(p, Qt.Key_Right)          # solo libre/traslación


def test_flecha_no_pierde_decimales_en_valores_grandes(ventana):
    """Torturas de Mover: «1000.125» + 1 salía «1001.12 mm» (el formato %g corta a 6 cifras); y -0 no queda como «-0»."""
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.valores["tipo"] = "libre"
    p._actualizar_visibles()
    p.valores["dx"] = "1000.125 mm"
    _tecla(p, Qt.Key_Right)
    assert p.valores["dx"] == "1001.125 mm"
    p.valores["dy"] = "-1 mm"
    _tecla(p, Qt.Key_Up)
    assert p.valores["dy"] == "0 mm"


def test_p478_las_teclas_se_cambian_en_atajos(ventana, monkeypatch, tmp_path):
    """P-478: las 6 teclas están en Atajos (lista y API); con otra combinación la flecha vieja ya no mueve."""
    from omnicad.api import atajos as at
    assert at.CATALOGO["mover_x_mas"][1] == "Right" and "mover_z_menos" in at.efectivos({})
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "a.ini"))
    r = api.llamar(api.Sesion(), "set_shortcut", {"command": "mover_x_mas", "keys": "D"})
    assert r["ok"], r
    ventana.prefs["atajos/teclas"] = '{"mover_x_mas": "D", "mover_x_menos": "Ctrl+A"}'
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.valores["tipo"] = "libre"
    p._actualizar_visibles()
    assert not _tecla(p, Qt.Key_Right) and "dx" not in p.valores or p.valores.get("dx") in (None, "0 mm", "")
    assert _tecla(p, Qt.Key_D) and p.valores["dx"] == "1 mm"
    assert _tecla(p, Qt.Key_A, Qt.ControlModifier) and p.valores["dx"] == "0 mm"      # Ctrl es parte de la combinación: no gira
    assert p.valores["rx"] in (None, "", "0 deg", "0")


def test_las_flechas_siguen_moviendo_con_el_foco_en_la_caja(ventana):
    """Auditoría de Mover M1: tras el primer toque el foco salta a la caja de valor y → ← solo movían el cursor."""
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid = next(iter(ventana.doc.estado_en(ventana.doc.marcador).cuerpos))
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    assert _tecla(p, Qt.Key_Right)
    p._t_previa.stop()
    p._calcular_previa(en_ventana=True)
    g = p.manipuladores
    g.enfocar_caja(forzar=True)
    caja = g.cajas["dx"]
    caja.selectAll()
    for tecla, mod, esperado in ((Qt.Key_Right, Qt.NoModifier, "2 mm"), (Qt.Key_Right, Qt.ShiftModifier, "12 mm"),
                                 (Qt.Key_Left, Qt.NoModifier, "11 mm")):
        QApplication.sendEvent(g.cajas["dx"], QKeyEvent(QEvent.KeyPress, tecla, mod))
        assert p.valores["dx"] == esperado
    caja = g.cajas["dx"]
    caja.deselect()                            # la persona puso el cursor en el texto: las flechas lo mueven a él
    caja.setCursorPosition(1)
    QApplication.sendEvent(caja, QKeyEvent(QEvent.KeyPress, Qt.Key_Right, Qt.NoModifier))
    assert p.valores["dx"] == "11 mm" and caja.cursorPosition() == 2
