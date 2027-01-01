"""B-173: la solevación de 3 splines cerrados (antebrazo del brazo robótico, 86 puntos cada uno) salía `ok` plegada
(1,87 L en vez de ~4 L; con el orden invertido, volumen negativo) y `check_geometry` la daba por válida con una
autointersección de severidad error. Los puntos son los de los bocetos del documento original."""
import itertools
import json
from pathlib import Path

import pytest

from omnicad import api
from omnicad.nucleo import revision as rv

PUNTOS = json.loads((Path(__file__).parent / "datos" / "b173_secciones_antebrazo.json").read_text(encoding="utf-8"))


def _llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], (nombre, r)
    return r["result"]


def _secciones():
    s = api.Sesion()
    _llamar(s, "create_construction_plane", plane="XZ", offset=-41, name="Pl_Y_p41")
    _llamar(s, "create_construction_plane", plane="XZ", offset=41, name="Pl_Y_n41")
    for boceto, plano in (("Bc_ant_p", "Pl_Y_p41"), ("Bc_ant_m", "XZ"), ("Bc_ant_n", "Pl_Y_n41")):
        _llamar(s, "sketch_from_spec", name=boceto, plane=plano,
                entities=[{"type": "spline", "points": PUNTOS[boceto], "closed": True, "spline_type": "fit_points"}])
    return s


def _secciones_cubicas():
    """Las de un proyecto de antes de B-463 (spline de ajuste cúbica): con la quíntica la solevación ya no se pliega."""
    s = _secciones()
    for boceto in PUNTOS:
        for c in s.paso(boceto).boceto.curvas.values():
            c.grado = 3
    s.doc.recalcular()
    return s


@pytest.mark.parametrize("orden", list(itertools.permutations(["Bc_ant_n", "Bc_ant_m", "Bc_ant_p"])))
def test_la_solevacion_no_se_pliega_y_no_depende_del_orden(orden):
    """B-416: en los 4 órdenes cruzados va hacia atrás; antes daban `ok` plegado (6 044 386 mm³, o
    −862 235 mm³) y «Propiedades» tardaba 15 s. Ahora se rechazan al instante."""
    s = _secciones()
    if orden[1] != "Bc_ant_m":
        r = api.llamar(s, "loft", {"sketches": list(orden), "operation": "new_body"})
        assert not r["ok"] and "va hacia atrás" in r["mensaje"], r
        assert not s.doc.estado_final.cuerpos             # el paso se deshizo: no queda ningún cuerpo
        return

    r = _llamar(s, "loft", sketches=list(orden), operation="new_body")

    volumen = r["bodies_created"][0]["volume"]
    # B-2622: la malla da 4 051 563, 4 057 872 y 4 059 539 mm³ con 0,5, 0,1 y 0,02 mm; el 3,986e6 de antes era el error
    # de OpenCascade
    assert volumen == pytest.approx(4.060e6, rel=1e-3)          # antes: 1,87e6 en un orden y negativo en el otro
    g = _llamar(s, "check_geometry", body=r["bodies_created"][0]["id"])["bodies"][0]
    assert g["valid"] and g["self_intersections"] == 0


def test_b416_la_solevacion_de_superficie_tambien_rechaza_secciones_que_van_y_vuelven():
    s = _secciones()
    r = api.llamar(s, "create_surface_loft", {"profiles": [{"sketch": b, "profile": 0}
                                                         for b in ("Bc_ant_n", "Bc_ant_p", "Bc_ant_m")]})
    assert not r["ok"] and "va hacia atrás" in r["mensaje"], r


@pytest.mark.parametrize("orden", [("Bc_ant_n", "Bc_ant_m", "Bc_ant_p"), ("Bc_ant_p", "Bc_ant_m", "Bc_ant_n")])
def test_b419_la_solevacion_de_superficie_tampoco_se_pliega(orden):
    """B-419: el ajuste de compatibilidad corría la costura también en la superficie (232 781 mm² y 1
    autointersección). Sin él, la superficie es la pared del sólido sano (~105 000 mm², sin las tapas)."""
    s = _secciones()
    cid = _llamar(s, "create_surface_loft", profiles=[{"sketch": b, "profile": 0} for b in orden])["bodies_created"][0]["id"]
    g = _llamar(s, "check_geometry", body=cid)["bodies"][0]
    assert g["valid"] and g["self_intersections"] == 0
    assert g["area"] == pytest.approx(105375, rel=0.02)


def test_b416_un_arco_sigue_valiendo():
    """La del medio 100 mm más alta: el camino gira más de 90° pero las secciones siguen avanzando."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCP.gp import gp_Pnt

    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import solidos_crear as sc

    def cuadrado(x, z):
        p = BRepBuilderAPI_MakePolygon()
        for y, dz in ((-5, -5), (5, -5), (5, 5), (-5, 5)):
            p.Add(gp_Pnt(x, y, z + dz))
        p.Close()
        return p.Wire()
    forma = sc.solevar([cuadrado(0, 0), cuadrado(50, 100), cuadrado(100, 0)])
    assert geo.volumen(forma) == pytest.approx(10000) and geo.es_valida(forma)


def test_revisar_marca_invalida_una_autointerseccion():
    """La solevación plegada tal como la armaba el kernel con su ajuste de compatibilidad: BRepCheck la da por buena."""
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS

    from omnicad.timeline.operaciones import _resolver_todas
    s = _secciones_cubicas()
    paso = _llamar(s, "loft", sketches=["Bc_ant_n", "Bc_ant_m"], operation="new_body")["feature"]["id"]
    ts = BRepOffsetAPI_ThruSections(True, False)       # con el ajuste de compatibilidad, como antes del arreglo
    for seccion in _resolver_todas(s.paso(paso).p["secciones"], s.doc.estado_final):
        ts.AddWire(BRepTools.OuterWire_s(TopoDS.Face(seccion.forma)))
    ts.Build()

    informe = rv.revisar(ts.Shape())

    assert informe["autointersecciones"] and informe["errores"]
    assert not informe["valido"]


def test_b172_propiedades_de_la_solevacion_sobre_malla_vacia_no_integran_la_malla(monkeypatch):
    """B-172: pedir las propiedades de una solevación de splines cerró la app (violación de acceso en TKernel dentro de
    `geometria._por_malla`, que integra sobre la malla). No se repite con solevaciones variadas (60 en bucle, procesos
    aparte), así que el guardia es la defensa: una cara con malla vacía no se integra y vale la integración exacta."""
    from omnicad.nucleo import geometria as geo
    s = _secciones()
    forma = s.cuerpo(_llamar(s, "loft", sketches=["Bc_ant_n", "Bc_ant_m", "Bc_ant_p"],
                             operation="new_body")["bodies_created"][0]["id"]).forma
    assert geo.es_forma_libre(forma)
    esperado = geo.volumen(forma)
    assert geo._por_malla(forma, geo.BRepGProp.VolumeProperties_s, 1e-3, True).Mass() == pytest.approx(esperado, rel=0.02)

    class _Vacia:
        def NbTriangles(self):
            return 0

        def NbNodes(self):
            return 0
    monkeypatch.setattr(geo.BRep_Tool, "Triangulation_s", staticmethod(lambda *a: _Vacia()))
    assert geo._por_malla(forma, geo.BRepGProp.VolumeProperties_s, 1e-3, True) is None
    assert geo.volumen(forma) == pytest.approx(esperado, rel=1e-9)     # sin malla, queda la integración exacta
