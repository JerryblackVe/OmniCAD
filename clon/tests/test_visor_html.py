# -*- coding: utf-8 -*-
"""export_viewer: la página 3D autocontenida del documento."""
import base64
import re

import numpy as np

from omnicad.api import Sesion, llamar


def _doc_dos_cuerpos():
    s = Sesion()
    assert llamar(s, "create_box", {"length": 20, "width": 30, "height": 10})["ok"]
    assert llamar(s, "create_cylinder", {"diameter": 8, "height": 40, "x": 50,
                                         "operation": "new_body"})["ok"]
    return s


def _buffers(pagina):
    p, f, e = (base64.b64decode(x) for x in re.findall(r'B\("([A-Za-z0-9+/=]*)"\)', pagina))
    return np.frombuffer(p, "<f4").reshape(-1, 3), np.frombuffer(f, "<u4"), np.frombuffer(e, "<u4")


def test_pagina_autocontenida_con_medidas_y_sin_malla_en_la_respuesta(tmp_path):
    s = _doc_dos_cuerpos()
    ruta = tmp_path / "nueva" / "pieza.html"
    r = llamar(s, "export_viewer", {"path": str(ruta)})
    assert r["ok"], r
    res = r["result"]
    caja = llamar(s, "get_physical_properties", {})["result"]["total"]["bounding_box"]
    assert np.allclose(res["size_mm"], caja["size"], atol=1e-2)
    assert len(res["bodies"]) == 2 and res["triangles"] > 12 and len(str(res)) < 600
    pagina = ruta.read_text(encoding="utf-8")
    assert "http" not in pagina and "__" not in re.sub(r'B\("[^"]*"\)', "", pagina)
    puntos, caras, lineas = _buffers(pagina)
    assert len(caras) == res["triangles"] * 3 and len(lineas) and max(caras.max(), lineas.max()) < len(puntos)
    assert np.abs(puntos).max() <= 1.0001      # centrada y a escala de la vista


def test_ocultos_sobrescritura_y_errores(tmp_path):
    s = _doc_dos_cuerpos()
    ruta = tmp_path / "pieza.html"
    cilindro = list(s.doc.estado_final.cuerpos)[1]
    s.doc.set_propiedad(["__navegador__"], "ocultos", [cilindro])
    r = llamar(s, "export_viewer", {"path": str(ruta)})
    assert r["ok"] and r["result"]["size_mm"] == [20, 30, 10], r
    assert llamar(s, "export_viewer", {"path": str(ruta)})["error_kind"] == "FILE_EXISTS"
    r = llamar(s, "export_viewer", {"path": str(ruta), "overwrite": True, "include_hidden": True})
    assert r["ok"] and len(r["result"]["bodies"]) == 2, r
    r = llamar(s, "export_viewer", {"path": str(ruta), "overwrite": True, "bodies": [cilindro]})
    assert r["ok"] and r["result"]["size_mm"] == [8, 8, 40], r
    assert llamar(s, "export_viewer", {"path": str(tmp_path / "x.stl")})["error_kind"] == "INVALID_ARGUMENTS"
    assert llamar(Sesion(), "export_viewer", {"path": str(tmp_path / "vacio.html")})["error_kind"] == "NOTHING_TO_EXPORT"
    assert not (tmp_path / "vacio.html").exists()


def test_cuerpo_de_malla_sin_aristas(tmp_path):
    s = Sesion()
    assert llamar(s, "create_box", {"length": 20, "width": 30, "height": 10})["ok"]
    r = llamar(s, "tessellate", {"bodies": [next(iter(s.doc.estado_final.cuerpos))]})
    assert r["ok"], r
    malla = [c.id for c in s.doc.estado_final.cuerpos.values() if c.tipo == "malla"]
    r = llamar(s, "export_viewer", {"path": str(tmp_path / "malla.html"), "bodies": malla})
    assert r["ok"] and r["result"]["size_mm"] == [20, 30, 10] and r["result"]["triangles"] >= 12, r
    _puntos, caras, lineas = _buffers((tmp_path / "malla.html").read_text(encoding="utf-8"))
    assert len(caras) and not len(lineas)
