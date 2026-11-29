# -*- coding: utf-8 -*-
"""FL-29: abrir el llavero trababa la ventana ~250 ms: la capa vectorial de cada boceto resolvía su copia al crearse y
`cargar` tiraba ese resultado por el del documento. Ahora la capa nace con la solución del documento, sin resolver."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import api  # noqa: E402
from omnicad.nucleo import fuentes  # noqa: E402
from omnicad.ui import editor_boceto_base  # noqa: E402

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

FUENTE = next((n for n in ("DejaVu Sans", "Arial") if fuentes.resolver_fuente(n)), fuentes.familias()[0])


def test_la_capa_vectorial_no_resuelve_al_abrir_y_muestra_lo_mismo(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    s = api.Sesion()
    assert api.llamar(s, "sketch_from_spec", {"name": "Letras", "entities": [
        {"type": "text", "text": "HOLA", "x": 0, "y": 0, "height": 10, "font": FUENTE},
        {"type": "rectangle", "corner1": [-5, -5], "corner2": [60, 20]}]})["ok"]
    op = s.paso("Letras")
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    resueltos, resolver = [], editor_boceto_base.resolver
    monkeypatch.setattr(editor_boceto_base, "resolver", lambda *a, **k: resueltos.append(1) or resolver(*a, **k))
    try:
        v.set_documento(s.doc)
        QTest.qWait(20)
        capa, br = v.vectores.capas[op.id], s.doc.estado_final.bocetos[op.id]
        assert not resueltos                               # antes: 1 por capa, y su resultado se tiraba
        assert capa.resultado is br.solver and capa._conflictos == ([] if br.solver.ok else None)
        assert {i: (p.x, p.y) for i, p in capa.b.puntos.items() if i in br.boceto.puntos} == \
            {i: br.boceto.coords(i) for i in br.boceto.puntos if i in capa.b.puntos}
        assert capa.b.objetos                              # el texto está en la capa
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
