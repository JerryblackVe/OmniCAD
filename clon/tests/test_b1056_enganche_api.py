# -*- coding: utf-8 -*-
"""B-1056 por la API: infer_sketch_snap_3d engancha puntos del MODELO (otros bocetos, cuerpos, construcción) y
draw_line_3d los liga con start_reference / end_reference; la polilínea 3D sirve de línea central de una solevación.
Caso del video de Gerardo (5/12): dos círculos de radio 20 en bocetos y planos distintos y un tercer boceto sobre YZ."""
import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def _yz(p):
    """Mundo → coordenadas de un boceto sobre YZ (x = Y, y = Z, normal +X)."""
    return [float(p[1]), float(p[2]), float(p[0])]


@pytest.fixture
def s():
    """Círculo en XY en el origen, círculo en un plano a Z = alto en (100, 0) y un boceto vacío sobre YZ."""
    s = api.Sesion()
    llamar(s, "create_parameter", name="alto", expression="100 mm")
    llamar(s, "create_sketch", plane="XY", name="Boceto1")
    llamar(s, "draw_circle", radius=20, sketch="Boceto1")
    llamar(s, "create_construction_plane", plane="XY", offset="alto", name="PlanoZ")
    llamar(s, "create_sketch", plane="PlanoZ", name="Boceto2")
    llamar(s, "draw_circle", radius=20, center_x=100, sketch="Boceto2")
    llamar(s, "create_sketch", plane="YZ", name="Boceto3")
    return s


def _snap(s, punto_mundo, **kw):
    return llamar(s, "infer_sketch_snap_3d", cursor=_yz(punto_mundo), sketch="Boceto3", **kw)


def test_los_centros_de_los_circulos_de_otros_bocetos_enganchan(s):
    for c in ((0, 0, 0), (100, 0, 100)):
        r = _snap(s, c)
        sel = r["selected"]
        assert sel["type"] == "center" and sel["label"] == "Centro"
        assert np.allclose(sel["point"], _yz(c), atol=1e-6)
        assert sel["reference"]["tipo"] == "punto_boceto"


def test_solo_la_familia_model_y_sin_ella_no_engancha(s):
    assert _snap(s, (100, 0, 100), types=["model"])["selected"]["type"] == "center"
    assert all(c["type"] != "center" for c in _snap(s, (100, 0, 100), types=["midpoint"])["candidates"])


def test_vertice_y_centro_de_un_agujero_de_un_cuerpo():
    s = api.Sesion()
    llamar(s, "create_box", length=60, width=60, height=20, x=200, anchor="corner")
    llamar(s, "create_cylinder", radius=5, height=20, x=230, y=30, operation="cut")
    llamar(s, "create_sketch", plane="YZ", name="B")
    abajo = [0.0, -1.0, 0.0]                         # mirar hacia −Z del mundo (en el boceto YZ, su −y)
    v = llamar(s, "infer_sketch_snap_3d", cursor=[60, 40, 200], origin=[0, 0, 200], view_direction=abajo)["selected"]
    assert v["type"] == "vertex" and np.allclose(v["point"], _yz((200, 60, 20)), atol=1e-6)
    h = llamar(s, "infer_sketch_snap_3d", cursor=[30, 40, 230], origin=[0, 0, 230], view_direction=abajo)["selected"]
    assert h["type"] == "center" and np.allclose(h["point"], _yz((230, 30, 20)), atol=1e-6)
    assert h["reference"]["modo"] == "centro_arista"
    # la tríada acostada en Z = 0 (plano zx del boceto): la tapa de arriba queda delante y engancha…
    cara = llamar(s, "infer_sketch_snap_3d", cursor=[10, 40, 215], plane="zx", view_direction=abajo)["selected"]
    assert cara["type"] == "on_face" and cara["point"][1] == pytest.approx(20, abs=1e-6)
    # …con la tríada en Z = 60 la tapa queda detrás: se dibuja en el plano de la tríada
    detras = llamar(s, "infer_sketch_snap_3d", cursor=[10, 40, 215], plane="zx", origin=[0, 60, 0], view_direction=abajo)
    assert all(c["type"] != "on_face" for c in detras["candidates"])
    arista = llamar(s, "infer_sketch_snap_3d", cursor=[0.2, 40, 215], origin=[0, 0, 215], view_direction=abajo)
    assert arista["selected"]["type"] == "on_edge"                      # sobre la arista de arriba, gana a la cara
    assert np.allclose(arista["selected"]["point"], _yz((215, 0, 20)), atol=1e-6)


def test_el_origen_y_la_construccion():
    s = api.Sesion()
    llamar(s, "create_construction_plane", plane="XY", offset=50, name="P50", size=200)
    llamar(s, "create_construction_plane", plane="YZ", offset=20, name="P20")
    llamar(s, "create_construction_point", type="tres_planos", references=["P50", "XZ", "P20"], name="Pto")
    llamar(s, "create_construction_axis", type="dos_planos", references=["P50", "XZ"], name="Eje")
    llamar(s, "create_sketch", plane="YZ", name="B")
    o = llamar(s, "infer_sketch_snap_3d", cursor=[0.2, 0.1, 0])["selected"]
    assert o["type"] == "origin" and o["point"] == [0, 0, 0]
    assert o["reference"] == {"tipo": "punto", "id": "O"}
    abajo = {"view_direction": [0.0, -1.0, 0.0]}
    p = llamar(s, "infer_sketch_snap_3d", cursor=[0, 60, 20], origin=[0, 0, 20], **abajo)["selected"]
    assert p["type"] == "construction_point" and np.allclose(p["point"], _yz((20, 0, 50)), atol=1e-6)
    e = llamar(s, "infer_sketch_snap_3d", cursor=[0.1, 60, 70], origin=[0, 0, 70], **abajo)["selected"]
    assert e["type"] == "on_axis" and np.allclose(e["point"], _yz((70, 0, 50)), atol=1e-6)
    linea = llamar(s, "draw_line_3d", start_reference=e["reference"], end=[0, 0, 0], sketch="B")    # en_eje se resuelve
    assert linea["entity"]
    libre = llamar(s, "infer_sketch_snap_3d", cursor=[30, 60, -40], origin=[0, 0, -40], **abajo)
    assert all("reference" not in c for c in libre["candidates"])        # sobre un plano de construcción: libre


def test_medio_y_sobre_la_curva_de_otro_boceto_y_punto_de_un_boceto_3d():
    s = api.Sesion()
    llamar(s, "create_sketch", plane="XY", name="L")
    llamar(s, "draw_line", start_x=0, start_y=-80, end_x=40, end_y=-80, sketch="L")
    llamar(s, "create_sketch", plane="XY", name="S3D")
    llamar(s, "draw_point_3d", x=10, y=20, z=30, sketch="S3D")
    llamar(s, "create_sketch", plane="YZ", name="B")
    abajo = {"view_direction": [0.0, -1.0, 0.0]}
    m = llamar(s, "infer_sketch_snap_3d", cursor=[-80, 10, 20], origin=[0, 0, 20], **abajo)["selected"]
    assert m["type"] == "midpoint" and np.allclose(m["point"], _yz((20, -80, 0)), atol=1e-6)
    sobre = llamar(s, "infer_sketch_snap_3d", cursor=[-80.2, 10, 35], origin=[0, 0, 35], **abajo)["selected"]
    assert sobre["type"] == "on_curve" and np.allclose(sobre["point"], _yz((35, -80, 0)), atol=1e-6)
    p = llamar(s, "infer_sketch_snap_3d", cursor=[20, 30, 0])["selected"]
    assert p["type"] == "point" and np.allclose(p["point"], _yz((10, 20, 30)), atol=1e-6)
    # la referencia del punto del Boceto 3D se resuelve (la línea queda ligada)
    llamar(s, "draw_line_3d", start_reference=p["reference"], end=[0, 0, 0], sketch="B")


def test_la_linea_ligada_a_los_dos_centros_sigue_al_modelo_y_guia_la_solevacion(s):
    r1, r2 = (_snap(s, c)["selected"]["reference"] for c in ((0, 0, 0), (100, 0, 100)))
    medio = _yz((50, 60, 50))                     # fuera del plano de los centros: la guía se nota en la caja
    a = llamar(s, "draw_line_3d", start_reference=r1, end=medio, sketch="Boceto3")
    b = llamar(s, "draw_line_3d", start=medio, end_reference=r2, sketch="Boceto3")
    pts = {p["id"]: p for p in llamar(s, "get_sketch", sketch="Boceto3")["points_3d"]}
    assert pts[a["points"][0]]["source"]["refs"] == [r1] and pts[b["points"][1]]["source"]["refs"] == [r2]
    assert np.allclose([pts[b["points"][1]][k] for k in "xyz"], _yz((100, 0, 100)), atol=1e-6)
    # el círculo de arriba sube: el extremo ligado lo sigue
    llamar(s, "set_parameter", name="alto", expression="150 mm")
    pts = {p["id"]: p for p in llamar(s, "get_sketch", sketch="Boceto3")["points_3d"]}
    assert np.allclose([pts[b["points"][1]][k] for k in "xyz"], _yz((100, 0, 150)), atol=1e-6)
    llamar(s, "set_parameter", name="alto", expression="100 mm")
    sk3 = next(o.id for o in s.doc.operaciones if o.nombre == "Boceto3")
    llamar(s, "loft", sketches=["Boceto1", "Boceto2"],
           center_line=[{"sketch": sk3, "curve": a["entity"]}, {"sketch": sk3, "curve": b["entity"]}])
    cuerpos = list(s.doc.estado_final.cuerpos.values())
    assert len(cuerpos) == 1 and geo.es_valida(cuerpos[0].forma)
    props = llamar(s, "get_physical_properties")
    vol = props["bodies"][0]["volume"] if "bodies" in props else props["volume"]
    largo = 2 * np.linalg.norm([50, 60, 50])        # el tubo sigue la polilínea (~182 mm) con sección π·20²
    assert 0.5 * np.pi * 400 * largo < vol < 1.5 * np.pi * 400 * largo
    (_x0, _y0, z0), (_x1, y1, z1) = geo.caja_envolvente(cuerpos[0].forma)
    assert z0 == pytest.approx(0, abs=1e-3) and z1 == pytest.approx(100, abs=1e-3)
    assert y1 > 50                                  # sin la guía la caja no pasa de y = 20 (los dos círculos)


def test_referencias_malas_dan_error_claro(s):
    r = api.llamar(s, "draw_line_3d", {"start_reference": {"tipo": "nada"}, "end": [1, 2, 3], "sketch": "Boceto3"})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS"
    r = api.llamar(s, "draw_line_3d", {"start_reference": {"tipo": "plano", "id": "XY"}, "end": [1, 2, 3],
                                       "sketch": "Boceto3"})
    assert not r["ok"] and "no es un punto" in r["mensaje"]
    r = api.llamar(s, "draw_line_3d", {"end": [1, 2, 3], "sketch": "Boceto3"})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS"


def test_centro_de_un_arco_de_empalme():
    s = api.Sesion()
    llamar(s, "create_box", length=60, width=60, height=20, x=200, anchor="corner")
    llamar(s, "fillet", edges="|Z", radius=10)
    llamar(s, "create_sketch", plane="YZ", name="B")
    c = llamar(s, "infer_sketch_snap_3d", cursor=[10.2, 40, 210], origin=[0, 0, 210],
               view_direction=[0.0, -1.0, 0.0])["selected"]
    assert c["type"] == "center" and np.allclose(c["point"], _yz((210, 10, 20)), atol=1e-6)
    assert c["reference"]["modo"] == "centro_circulo"
    llamar(s, "draw_line_3d", start_reference=c["reference"], end=[0, 0, 0], sketch="B")       # se resuelve
