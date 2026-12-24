# -*- coding: utf-8 -*-
"""SOLIDO-3: B-1396 (agujero con el punto fuera de la cara), B-1397 (cilindro de alto 1e-9) y B-514 (Superficie: desfase
casi hasta el centro, solevación con el punto en el plano del perfil, Extender natural y cono con punta)."""
import math

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def falla(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert not r["ok"], r
    return r["mensaje"]


def _volumen_total(s):
    return sum(geo.volumen(c.forma) for c in s.doc.estado_final.cuerpos.values())


def _caja_con_dos_aristas():
    s = api.Sesion()
    llamar(s, "create_box", length=20, width=20, height=20)
    ids = [e["id"] for e in llamar(s, "find_edges", selector=">Z")["edges"]]
    return s, [ids[0], ids[2]]


def test_b1396_agujero_por_referencias_con_distancia_fuera_de_la_cara_falla():
    s, aristas = _caja_con_dos_aristas()
    m = falla(s, "create_hole", face=">Z", diameter=5, depth=5, reference_edges=aristas, reference_distances=[500, 5])
    assert "fuera de la cara" in m
    assert _volumen_total(s) == pytest.approx(8000.0)
    llamar(s, "create_hole", face=">Z", diameter=5, depth=5, reference_edges=aristas, reference_distances=[5, 5])
    assert _volumen_total(s) < 8000.0


def test_b1396_receta_con_punto_de_cara_fuera_de_la_cara_avisa():
    """B-2159: al recalcular un paso ya hecho, el punto de afuera se saltea con aviso (crear uno nuevo sigue fallando)."""
    s = api.Sesion()
    llamar(s, "create_box", length=20, width=20, height=20)
    llamar(s, "create_hole", face=">Z", diameter=5, depth=5, points=[[0, 0]])
    op = next(o for o in s.doc.operaciones if o.TIPO == "agujero")
    op.p["puntos_cara"][0]["punto"] = [500.0, 0.0, 20.0]
    s.doc.recalcular()
    paso = s.doc.resultados[s.doc.operaciones.index(op)]
    assert paso.estado == "aviso" and "fuera de la cara" in paso.mensaje
    assert _volumen_total(s) == pytest.approx(8000.0)


def test_b1397_cilindro_de_alto_diminuto_falla_como_la_caja():
    with pytest.raises(geo.ErrorGeometria, match="alto del cilindro"):
        geo.cilindro(5, 1e-9)
    s = api.Sesion()
    assert "alto del cilindro" in falla(s, "create_cylinder", radius=5, height=1e-9)
    assert geo.volumen(geo.cilindro(5, 1e-3)) == pytest.approx(math.pi * 25 * 1e-3)


@pytest.mark.parametrize("primitiva, args", [("create_surface_sphere", {"radius": 10}),
                                             ("create_surface_cylinder", {"radius": 10, "height": 20}),
                                             ("create_surface_torus", {"major_radius": 20, "minor_radius": 10})])
def test_b514_desfase_casi_hasta_el_centro_entra_igual_en_todas(primitiva, args):
    """-9,99 mm sobre una superficie de radio 10 deja radio 0,01: válido en la esfera, el cilindro y el toroide;
    pasado el centro (-10,5) se rechaza en las tres."""
    s = api.Sesion()
    llamar(s, primitiva, **args)
    cid = next(iter(s.doc.estado_final.cuerpos))
    llamar(s, "offset_surface", faces=cid, distance=-9.99)
    assert len(s.doc.estado_final.cuerpos) == 2
    assert "se cruza sola" in falla(s, "offset_surface", faces=cid, distance=-10.5)


def _boceto_circulo_y_punto(z_punto):
    s = api.Sesion()
    llamar(s, "create_sketch", name="A", plane="XY")
    llamar(s, "draw_circle", sketch="A", radius=10)
    llamar(s, "create_sketch", name="B", plane="XY")
    llamar(s, "draw_point", sketch="B", x=0, y=0)
    punto = next(iter(s.doc.estado_final.bocetos[s.paso("B").id].boceto.puntos))
    return s, [{"sketch": "A", "profile": 0}, {"sketch": "B", "point": punto}]


def test_b514_solevacion_de_superficie_con_el_punto_en_el_plano_falla():
    s, perfiles = _boceto_circulo_y_punto(0)
    assert "punto en el plano del perfil" in falla(s, "create_surface_loft", profiles=perfiles)
    assert not s.doc.estado_final.cuerpos


def _revolver_segmento(inicio, fin):
    s = api.Sesion()
    llamar(s, "create_sketch", name="Perfil", plane="XZ")
    llamar(s, "draw_line", sketch="Perfil", start_x=inicio[0], start_y=inicio[1], end_x=fin[0], end_y=fin[1])
    curva = next(iter(s.doc.estado_final.bocetos[s.paso("Perfil").id].boceto.curvas))
    llamar(s, "create_surface_revolve", profiles={"sketch": "Perfil", "curve": curva}, axis="Z", angle=360)
    return s


def test_b514_extender_natural_de_un_borde_circular_da_el_area_de_fusion():
    """Cilindro abierto r 12,5 × 10 extendido 5 mm: 2π·12,5·15 = 1178,097 mm² (el valor de Fusion)."""
    s = _revolver_segmento((12.5, 0), (12.5, 10))
    borde = llamar(s, "find_edges", selector="%CIRCLE")["edges"][0]["id"]
    llamar(s, "extend_surface", edges=borde, distance=5, extension_type="natural")
    area = sum(geo.area(c.forma) for c in s.doc.estado_final.cuerpos.values())
    assert area == pytest.approx(2 * math.pi * 12.5 * 15, rel=1e-6)


@pytest.mark.parametrize("herramienta, extra", [("offset_surface", {"distance": 2}), ("thicken", {"thickness": 2})])
def test_b514_desfase_y_engrosado_de_un_cono_con_punta_dan_error_claro(herramienta, extra):
    s = _revolver_segmento((0, 10), (10, 0))
    m = falla(s, herramienta, faces=next(iter(s.doc.estado_final.cuerpos)), **extra)
    assert "termina en punta" in m and "Geom_" not in m


def test_b1396_fuera_de_la_cara_pero_cortando_no_es_error():
    """Integración: el clic junto a un agujero se engancha a su centro (abocardar encima); solo falla lo que no corta."""
    s = api.Sesion()
    llamar(s, "create_box", length=20, width=20, height=20)
    llamar(s, "create_hole", face=">Z", diameter=5, depth=20, points=[[0, 0]])
    llamar(s, "create_hole", face=">Z", diameter=4, depth=3, points=[[6, 6]])
    op = s.doc.operaciones[-1]
    op.p["puntos_cara"][0]["punto"] = [0.0, 0.0, 20.0]
    antes = _volumen_total(s)
    for diametro, estado in (("10 mm", "ok"), ("5 mm", "aviso")):
        op.p["diametro"] = diametro
        s.doc.recalcular()
        assert s.doc.resultados[s.doc.operaciones.index(op)].estado == estado, diametro
        if estado == "ok":
            assert _volumen_total(s) < antes
