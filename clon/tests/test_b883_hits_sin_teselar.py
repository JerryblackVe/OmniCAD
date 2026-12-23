# -*- coding: utf-8 -*-
"""B-883: elegir cuerpos para un comando (Aspecto, Mover…) teselaba cada cuerpo otra vez solo para resaltarlo (720 ms por
cuerpo de 1200 caras en la ventana); el visor ya tiene esas mallas y `_hits_cuerpos` las reusa."""
import time

import numpy as np
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui import visor3d
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def test_hits_de_cuerpos_reusan_la_malla_del_visor(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    for x in (0, 30, 60):
        assert api.llamar(s, "create_sphere", {"radius": 8, "x": x})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    try:
        app.processEvents()
        ids = [m["id"] for m in v.visor._mallas]
        assert len(ids) == 3
        llamadas = []
        real = visor3d.teselar_cuerpo
        monkeypatch.setattr(visor3d, "teselar_cuerpo", lambda *a, **k: llamadas.append(1) or real(*a, **k))
        inicio = time.perf_counter()
        hits = v._hits_cuerpos(ids)
        assert time.perf_counter() - inicio < 5
        assert not llamadas                                            # antes: una tesela por cuerpo
        malla = {m["id"]: m["v"] for m in v.visor._mallas}
        for h in hits:
            tipo, tris, _, _ = h["dibujo"][0]
            assert tipo == "tris" and np.array_equal(tris, malla[h["ref"]["cuerpo"]])
        # un cuerpo que el visor no tiene se sigue teselando para el resalte
        monkeypatch.setattr(v.visor, "_mallas", [])
        monkeypatch.setattr(v.visor, "_cache", {})                    # VEL-22: las mallas salen de la caché, ocultos incluidos
        assert len(v._hits_cuerpos(ids[:1])[0]["dibujo"][0][1]) and len(llamadas) == 1
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()
