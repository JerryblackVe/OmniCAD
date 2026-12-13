# -*- coding: utf-8 -*-
"""B-1196: Mover/copiar › Giro con eje: un ángulo 0 no crea un paso «Mover» vacío (Enter en la caja del visor tampoco)."""
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _esperar(app, segundos):
    import time
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        app.processEvents()
        time.sleep(0.02)


def test_giro_con_cero_no_crea_paso(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    try:
        est = v.doc.estado_final
        cid = next(iter(est.cuerpos))
        pasos = len(v.doc.operaciones)
        p = v.ejecutar_comando(CATALOGO["mover_copiar"]())
        p.set_valor("cuerpos", [hit_desde_ref({"tipo": "cuerpo", "cuerpo": cid}, est)])
        p.set_valor("tipo", "rotacion")
        p.set_valor("eje", [hit_desde_ref({"tipo": "eje", "id": "Z"}, est)])
        p.set_valor("angulo", "0 deg")
        _esperar(app, 0.8)
        assert "cero" in p.mensaje.text() + p.mensaje.toolTip()
        assert not p.boton_ok.isEnabled()
        p.aceptar()                                             # aunque se llame directo, no crea nada
        _esperar(app, 0.3)
        assert len(v.doc.operaciones) == pasos
        p.set_valor("angulo", "30 deg")
        _esperar(app, 0.8)
        assert p.boton_ok.isEnabled()
    finally:
        v.doc.modificado = False
        v.close()
        app.processEvents()
