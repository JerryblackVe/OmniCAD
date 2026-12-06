"""Exactitud de Solevación: oráculo E11 y derivadas sobre la geometría entregada."""
import math

import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepTools import BRepTools
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt, gp_Vec

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import revision
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import superficies as sf
from test_h91_solevacion_condiciones import circulo


def test_seis_perfiles_como_fusion():
    secciones = [circulo(r, 30 * i) for i, r in enumerate((10, 6, 10, 7, 9, 5))]
    forma = sc.solevar(secciones, condicion_exacta=True)
    assert geo.es_valida(forma)
    assert geo.volumen_exacto(forma, 1e-7) == pytest.approx(29978.5, rel=0.00499)
    assert geo.caja_envolvente(forma)[1][2] == pytest.approx(150, abs=1e-5)
    lamina = sf.solevar_superficie(secciones, condicion_exacta=True)
    assert geo.es_valida(lamina)
    assert geo.area(lamina) == pytest.approx(geo.area(forma) - math.pi * (10**2 + 5**2), rel=1e-5)


def test_b1059_codo_abierto_sin_cruce_de_aristas():
    eje = gp_Ax2(gp_Pnt(5, 0, 30), gp_Dir(0, -1, 0), gp_Dir(1, 0, 0))
    lateral = BRepBuilderAPI_MakeEdge(gp_Circ(eje, 10)).Edge()
    forma = sf.solevar_superficie([circulo(10), lateral], condicion_exacta=True)
    assert geo.es_valida(forma)
    assert geo.area(forma) == pytest.approx(2068.77, rel=0.005)
    cantidad, _, completa = revision._autointersecciones_seguras(forma, 1, 10)
    assert completa and cantidad == 0


@pytest.mark.parametrize("solido", [True, False])
@pytest.mark.parametrize("extremo", ["inicio", "fin"])
def test_b1060_el_peso_no_cambia_el_angulo_del_borde(solido, extremo):
    construir = sc.solevar if solido else sf.solevar_superficie
    areas = []
    for peso in (0.2, 1, 5):
        forma = construir([circulo(10), circulo(10, 60)], condicion_exacta=True,
                          **{f"condicion_{extremo}": {"tipo": "direccion", "angulo": 20, "peso": peso}})
        assert geo.es_valida(forma)
        cara = max(geo.caras(forma), key=geo.area)
        areas.append(geo.area(cara))
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        for f in (0.13, 0.37, 0.59, 0.84):
            p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
            BRepAdaptor_Surface(cara).D1(u0 + f * (u1 - u0), v0 if extremo == "inicio" else v1, p, du, dv)
            dr = (dv.X() * p.X() + dv.Y() * p.Y()) / 10
            angulo = math.degrees(math.atan2(dr if extremo == "inicio" else -dr, dv.Z()))
            assert angulo == pytest.approx(20, abs=0.02)
    assert areas[0] < areas[1] < areas[2]


def _llamar(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], r
    return r["result"]


def test_b1059_no_confirma_una_lamina_que_vuelve_sobre_si_misma():
    s = api.Sesion()
    secciones = []
    for i, (r, z) in enumerate(((10, 0), (6, 30), (10, 60))):
        plano = _llamar(s, "create_construction_plane", plane="XY", offset=z)["plane"]["id"] if z else "XY"
        nombre = f"Perfil{i}"
        _llamar(s, "create_sketch", name=nombre, plane=plano)
        _llamar(s, "draw_circle", sketch=nombre, radius=r)
        secciones.append({"sketch": nombre, "profile": 0})
    entrada = len(s.doc.operaciones)
    r = api.llamar(s, "create_surface_loft", {"profiles": secciones, "closed": True})
    assert not r["ok"] and "autointerseca" in r["mensaje"], r
    assert len(s.doc.operaciones) == entrada and not s.doc.estado_final.cuerpos
    _llamar(s, "create_surface_loft", profiles=[secciones[0], secciones[-1]])
    (cuerpo,) = s.doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma)
    assert geo.area(cuerpo.forma) == pytest.approx(1200 * math.pi, rel=1e-5)
