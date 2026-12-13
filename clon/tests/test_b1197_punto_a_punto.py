# -*- coding: utf-8 -*-
"""B-1197 (parte verificada): Mover/copiar › Punto a punto con solo el Origen elegido pide el Destino: aviso en pantalla y Aceptar gris."""
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import referencias as refs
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


def test_punto_a_punto_con_solo_origen_pide_destino_y_aceptar_gris(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    try:
        est = v.doc.estado_final
        cid = next(iter(est.cuerpos))
        forma = est.cuerpos[cid].forma
        pasos = len(v.doc.operaciones)
        p = v.ejecutar_comando(CATALOGO["mover_copiar"]())
        p.set_valor("cuerpos", [hit_desde_ref({"tipo": "cuerpo", "cuerpo": cid}, est)])
        p.set_valor("tipo", "punto_a_punto")
        _esperar(app, 0.6)
        assert "origen" in p.mensaje.text() and not p.boton_ok.isEnabled()
        cara = next(c for c in refs.subformas(forma, "cara") if abs(refs.firma(c)["centro"][2] - 20) < 1e-6)
        p._activar(p._por_clave["origen"])
        p._elegida(hit_desde_ref(refs.referencia(cid, cara, forma), est))      # como el clic en la cara de arriba
        _esperar(app, 0.6)
        assert p.activa.clave == "destino"
        assert "destino" in p.mensaje.text() and not p.boton_ok.isEnabled()
        p.aceptar()
        assert len(v.doc.operaciones) == pasos
    finally:
        v.doc.modificado = False
        v.close()
        app.processEvents()
