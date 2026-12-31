# -*- coding: utf-8 -*-
"""export_viewer: la página 3D autocontenida del documento."""
import base64
import json
import re

import numpy as np

from omnicad.api import Sesion, llamar


def _doc_dos_cuerpos():
    s = Sesion()
    assert llamar(s, "create_box", {"length": 20, "width": 30, "height": 10})["ok"]
    assert llamar(s, "create_cylinder", {"diameter": 8, "height": 40, "x": 50,
                                         "operation": "new_body"})["ok"]
    return s


def _datos(pagina):
    return json.loads(re.search(r"const DATOS=(.*?),PIEZAS=DATOS\.piezas;", pagina, re.S)[1])


def _buffers(pieza):
    p, f, e = (base64.b64decode(pieza[k]) for k in "pfe")
    return np.frombuffer(p, "<f4").reshape(-1, 3), np.frombuffer(f, "<u4"), np.frombuffer(e, "<u4")


def test_pagina_autocontenida_con_medidas_y_sin_malla_en_la_respuesta(tmp_path):
    s = _doc_dos_cuerpos()
    ruta = tmp_path / "nueva" / "pieza.html"
    r = llamar(s, "export_viewer", {"path": str(ruta)})
    assert r["ok"], r
    res = r["result"]
    caja = llamar(s, "get_physical_properties", {})["result"]["total"]["bounding_box"]
    assert np.allclose(res["size_mm"], caja["size"], atol=1e-2)
    assert len(res["bodies"]) == 2 and res["triangles"] > 12 and len(str(res)) < 700
    pagina = ruta.read_text(encoding="utf-8")
    assert "http" not in pagina and not re.search(r"__[A-Z]+__", pagina)
    piezas = _datos(pagina)["piezas"]
    assert sum(len(_buffers(q)[1]) for q in piezas) == res["triangles"] * 3
    for q in piezas:
        puntos, caras, lineas = _buffers(q)
        assert len(lineas) and max(caras.max(), lineas.max()) < len(puntos)
        assert set(q["imp"]) == set(q["giros"]) and {"parada", "canto", "vuelta"} <= set(q["giros"])
    assert np.allclose(np.ptp(_buffers(piezas[1])[0], axis=0), [8, 8, 40], atol=0.05)      # en mm del modelo
    assert res["assembly_order"] == [piezas[i]["n"] for i in _datos(pagina)["orden"]]


def test_color_de_cada_cuerpo_y_caras_pintadas(tmp_path):
    s = _doc_dos_cuerpos()
    caja, cilindro = s.doc.estado_final.cuerpos
    s.doc.set_propiedad([caja], "apariencia", [1.0, 0.0, 0.0])
    r = llamar(s, "set_appearance", {"bodies": [cilindro], "color": "#0000ff"})
    assert r["ok"], r
    assert llamar(s, "set_appearance", {"faces": ">Z", "body": caja, "color": "#00ff00"})["ok"]
    assert llamar(s, "export_viewer", {"path": str(tmp_path / "c.html"), "print_check": False})["ok"]
    piezas = _datos((tmp_path / "c.html").read_text(encoding="utf-8"))["piezas"]
    assert np.allclose([q["col"] for q in piezas], [[1, 0, 0], [0, 0, 1]], atol=0.01)
    tapa = np.frombuffer(base64.b64decode(piezas[0]["caras"][0]["t"]), "<f4").reshape(-1, 3)
    assert np.allclose(piezas[0]["caras"][0]["col"], [0, 1, 0], atol=0.01) and np.allclose(tapa[:, 2], 10)


def test_nombres_maliciosos_no_inyectan(tmp_path):
    s = _doc_dos_cuerpos()
    malo = "</script><img src=x onerror=alert(1)> __DATOS__"
    s.doc.set_propiedad(list(s.doc.estado_final.cuerpos)[:1], "nombre", malo)
    s.doc.nombre = malo
    assert llamar(s, "export_viewer", {"path": str(tmp_path / "m.html"), "print_check": False})["ok"]
    pagina = (tmp_path / "m.html").read_text(encoding="utf-8")
    assert "<img" not in pagina and pagina.count("</script>") == 1
    assert _datos(pagina)["piezas"][0]["n"] == malo


def test_sin_tiempo_lo_dice_y_no_calcula(tmp_path):
    s = _doc_dos_cuerpos()
    r = llamar(s, "export_viewer", {"path": str(tmp_path / "t.html"), "time_limit": 0})
    assert r["ok"] and any("incompleta" in a for a in r["avisos"]), r
    piezas = _datos((tmp_path / "t.html").read_text(encoding="utf-8"))["piezas"]
    assert {o["estado"] for q in piezas for o in q["imp"].values()} == {"sin"}
    assert llamar(s, "export_viewer", {"path": str(tmp_path / "x.html"), "bed_size": 0})["error_kind"] \
        == "INVALID_ARGUMENTS"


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
    _puntos, caras, lineas = _buffers(_datos((tmp_path / "malla.html").read_text(encoding="utf-8"))["piezas"][0])
    assert len(caras) and not len(lineas)
