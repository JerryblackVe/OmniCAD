# -*- coding: utf-8 -*-
"""B-1800: Intersecar curvas con un cuerpo de malla da un error claro (UNSUPPORTED_BODY_TYPE), no «AttributeError: NbChildren»."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import api  # noqa: E402


def test_intersect_curves_con_una_malla_se_rechaza_con_mensaje_claro_y_no_cambia_nada():
    s = api.Sesion()
    caja = api.llamar(s, "create_box", {"length": 40, "width": 30, "height": 20})["result"]
    malla = api.llamar(s, "tessellate", {"bodies": ["Cuerpo1"]})
    assert malla["ok"], malla
    api.llamar(s, "create_sketch", {})
    pasos = len(s.doc.operaciones)
    ids = [c.id for c in s.doc.estado_final.cuerpos.values()]
    mallas = [c.id for c in s.doc.estado_final.cuerpos.values() if getattr(c, "tipo", "solido") == "malla"]
    assert mallas, (caja, ids)
    r = api.llamar(s, "intersect_curves", {"bodies": [mallas[0], *[i for i in ids if i != mallas[0]][:1]]})
    assert not r["ok"] and r["error_kind"] == "UNSUPPORTED_BODY_TYPE", r
    assert "malla" in r["mensaje"] and "convert_mesh" in r["mensaje"] and "\n" not in r["mensaje"], r
    assert len(s.doc.operaciones) == pasos
