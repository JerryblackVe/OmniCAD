# -*- coding: utf-8 -*-
"""FL-3e: al abrir, las caras pintadas se resuelven y se teselan en el hilo de Abrir, no en el de la ventana (ABANICO
EMILIA la trababa 1,2 s); la ventana dibuja lo mismo que si las armara ella."""
import threading
import time

import numpy as np
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.timeline import entidades as ent
from omnicad.ui import ventana as mod_ventana
from omnicad.ui.preferencias import Preferencias


def _llamar(s, nombre, **argumentos):
    r = api.llamar(s, nombre, argumentos)
    assert r["ok"], r
    return r


def test_fl3e_las_caras_pintadas_se_mallan_en_el_hilo_de_abrir_sobre_cuerpo_ya_unido(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    _llamar(s, "create_box", length=20, width=20, height=10)
    _llamar(s, "create_box", length=6, width=6, height=15, x=7, y=7, operation="join")      # el cuerpo ya modificado
    cid = next(iter(s.doc.estado_final.cuerpos))
    _llamar(s, "set_appearance", body=cid, faces=">Z", color="#ff0000")
    ruta = tmp_path / "pintada.omnicad"
    _llamar(s, "save_document", path=str(ruta))

    principal, en_ventana, resolver = threading.get_ident(), [], ent.resolver
    monkeypatch.setattr(ent, "resolver", lambda *a, **k: (threading.get_ident() == principal and en_ventana.append(a[0]))
                        or resolver(*a, **k))
    v = mod_ventana.VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    try:
        viejo = v.doc
        v.abrir_ruta(str(ruta), preguntar=False, aparte=True)
        limite = time.monotonic() + 60
        while v.doc is viejo and time.monotonic() < limite:
            QTest.qWait(20)
        assert v.doc is not viejo
        estado = v.doc.estado_final
        assert all(geo.es_valida(c.forma) for c in estado.cuerpos.values())
        pintadas = v._caras_pintadas(estado, set())
        assert en_ventana == []                       # antes: la cara pintada se resolvía en el hilo de la ventana
        v._malla_caras.clear()                        # lo mismo, armado por la ventana
        armadas = v._caras_pintadas(estado, set())
        assert len(pintadas) == len(armadas) == 1 and pintadas[0][0] == armadas[0][0] == cid
        assert np.array_equal(pintadas[0][1], armadas[0][1]) and pintadas[0][3] == armadas[0][3]
        assert abs(float(pintadas[0][1][:, 2].min()) - 15.0) < 1e-6      # la cara de arriba del cuerpo unido
    finally:
        for p in v._pestanas:    # P-255: lo de antes sigue en su pestaña; sin cambios no pregunta
            p.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()
        aislado.cerrar_trabajador()
