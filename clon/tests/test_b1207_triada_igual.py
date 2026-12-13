# -*- coding: utf-8 -*-
"""B-1207: Mover/copiar usa la misma tríada (compacta, gris) en Libre, Traslación y Punto a posición."""
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui import manipuladores as mp
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def test_la_triada_es_la_misma_en_libre_traslacion_y_punto_a_posicion(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    try:
        est = v.doc.estado_final
        cid = next(iter(est.cuerpos))
        p = v.ejecutar_comando(CATALOGO["mover_copiar"]())
        p.set_valor("cuerpos", [hit_desde_ref({"tipo": "cuerpo", "cuerpo": cid}, est)])
        app.processEvents()
        compactas = {}
        for tipo in ("libre", "traslacion", "punto_a_posicion"):
            p.set_valor("tipo", tipo)
            asas = p.comando.manipuladores(p.ctx, p.valores)
            triadas = [a for a in asas if isinstance(a, mp.Triada)]
            assert len(triadas) == 1, tipo
            compactas[tipo] = triadas[0].compacta
        assert set(compactas.values()) == {True}, compactas
    finally:
        v.doc.modificado = False
        v.close()
        app.processEvents()
