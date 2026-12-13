# -*- coding: utf-8 -*-
"""B-1195: un valor enorme en Mover/copiar da un error de 1 renglón, sin jerga, y la tarjeta no crece."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.timeline.parametros import ErrorExpresion, LONGITUD, acotar
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def test_el_tope_dice_demasiado_grande_sin_jerga():
    with pytest.raises(ErrorExpresion) as e:
        acotar(1e12, LONGITUD)
    assert str(e.value) == "Valor demasiado grande (máx. 1.000.000 mm)."


def _esperar(app, cond, segundos=8.0):
    import time
    fin = time.monotonic() + segundos
    while time.monotonic() < fin and not cond():
        app.processEvents()
        time.sleep(0.02)
    app.processEvents()


def test_la_tarjeta_muestra_el_error_en_un_renglon(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    try:
        p = v.ejecutar_comando(CATALOGO["mover_copiar"]())
        cid = next(iter(v.doc.estado_en(v.doc.marcador).cuerpos))
        p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
        p.set_valor("tipo", "traslacion")
        p.set_valor("dx", "5")
        _esperar(app, lambda: False, 0.6)                       # que la tarjeta arme sus campos
        p.set_valor("dx", "abc")                                # el primer cambio ya agranda la tarjeta (no es el error)
        _esperar(app, lambda: False, 0.6)
        p.set_valor("dx", "5")
        _esperar(app, lambda: False, 0.6)
        alto_antes = p.height()
        p.set_valor("dx", "1e12")
        _esperar(app, lambda: "demasiado grande" in p.mensaje.text() + p.mensaje.toolTip())
        assert "demasiado grande" in p.mensaje.text() + p.mensaje.toolTip()
        assert "núcleo" not in p.mensaje.text() + p.mensaje.toolTip()
        assert "\n" not in p.mensaje.text()
        assert p.height() <= alto_antes + 30                    # cabe en un renglón: la tarjeta no se estira
        p.set_valor("dx", "5")
        _esperar(app, lambda: "demasiado grande" not in p.mensaje.text() + p.mensaje.toolTip())
        assert "demasiado grande" not in p.mensaje.text() + p.mensaje.toolTip()
        assert p.height() <= alto_antes + 30                    # y al corregirlo no queda un hueco
    finally:
        v.doc.modificado = False
        v.close()
        app.processEvents()
