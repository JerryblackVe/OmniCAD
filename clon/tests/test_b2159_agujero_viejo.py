# -*- coding: utf-8 -*-
"""B-2159: un Agujero guardado (0.4.0) con un punto fuera de la cara abre con aviso y conserva los agujeros buenos."""
import os
import shutil
from pathlib import Path

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo

VIEJO = Path(__file__).parent / "datos" / "b2159_agujero_0_4_0.omnicad"     # caja 20×30×20, puntos en x = -5 y 15


def _volumen(s):
    return sum(geo.volumen(c.forma) for c in s.doc.estado_final.cuerpos.values())


def _abrir(tmp_path):
    ruta = shutil.copy(VIEJO, tmp_path / "viejo.omnicad")
    s = api.Sesion()
    assert api.llamar(s, "open_document", {"path": str(ruta)})["ok"]
    assert api.llamar(s, "recompute_all", {})["ok"]
    return s


def test_b2159_archivo_viejo_saltea_el_punto_de_afuera_con_aviso(tmp_path):
    s = _abrir(tmp_path)
    paso = s.doc.resultados[-1]
    assert paso.estado == "aviso" and "fuera de la cara" in paso.mensaje and "\n" not in paso.mensaje
    assert _volumen(s) == pytest.approx(11858.6, abs=0.1)


def test_b2159_ningun_punto_toca_avisa_sin_error(tmp_path):
    s = _abrir(tmp_path)
    s.doc.operaciones[-1].p["puntos_cara"] = s.doc.operaciones[-1].p["puntos_cara"][:1]
    s.doc.operaciones[-1].p["puntos_cara"][0]["punto"] = [500.0, 0.0, 20.0]
    s.doc.recalcular()
    assert s.doc.resultados[-1].estado == "aviso"
    assert _volumen(s) == pytest.approx(12000.0)


def test_b2159_crear_nuevo_con_un_punto_afuera_sigue_fallando_en_la_tarjeta():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from omnicad.ui.comando import ContextoComando, ErrorComando, hit_desde_ref
    from omnicad.ui.comandos.crear import Agujero
    QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 30, "height": 20})["ok"]
    cara = api.llamar(s, "find_faces", {"body": "Cuerpo1", "selector": ">Z"})["result"]["faces"][0]["id"]
    assert api.llamar(s, "create_hole", {"face": cara, "diameter": 6, "depth": 5, "points": [[0, 0, 20]]})["ok"]
    op = s.doc.operaciones[-1]
    cmd, ctx = Agujero(), ContextoComando(s.doc)
    v = {c.clave: (list(c.defecto) if isinstance(c.defecto, list) else c.defecto) for c in cmd.campos(ctx)}
    ref = op.p["puntos_cara"][0]["cara"]
    v["colocacion"] = [dict(hit_desde_ref(ref, ctx.estado), punto=[500.0, 0.0, 20.0])]
    with pytest.raises(ErrorComando, match="fuera de la cara"):
        cmd.construir(v, ctx)
    assert cmd.construir(v, ctx, validar=False)._colocaciones(ctx.estado, ctx)     # las asas siguen


def test_b2159_un_patron_del_agujero_sin_puntos_en_la_cara_sigue_cortando():
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    assert api.llamar(s, "create_hole", {"face": ">Z", "diameter": 5, "depth": 5, "points": [[0, 0]]})["ok"]
    op = s.doc.operaciones[-1]
    op.p["puntos_cara"][0]["punto"] = [15.0, 0.0, 20.0]
    s.doc.recalcular()
    r = api.llamar(s, "rectangular_pattern", {"features": [op.id], "x_count": 2, "x_spacing": -15})
    assert r["ok"], r
    assert _volumen(s) < 8000.0
