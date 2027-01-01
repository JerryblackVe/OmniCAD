"""B-2586 (pieza con una curva de cara lejos de su arista), B-2589, B-2591 y B-2592: Combinar y Dividir."""
import math

import pytest
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
from OCP.Geom2d import Geom2d_Line
from OCP.gp import gp_Dir2d, gp_Pnt2d
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.timeline.operaciones import OpOperacionBase

VOLUMEN = math.pi * 10 / 3 * (20**2 + 20 * 10 + 10**2)


def _cono_danado():
    """Cono truncado con la curva del círculo de arriba corrida 3 mm sobre la cara lateral."""
    cono = BRepPrimAPI_MakeCone(20, 10, 10).Shape()
    ex = TopExp_Explorer(cono, TopAbs_FACE)
    while ex.More():
        cara = TopoDS.Face(ex.Current())
        aristas = TopExp_Explorer(cara, TopAbs_EDGE)
        while aristas.More():
            e = TopoDS.Edge(aristas.Current())
            caja = geo.caja_envolvente(e)
            if caja[0][2] > 9 and caja[1][0] - caja[0][0] > 9 and BRep_Tool.Surface_s(cara).DynamicType().Name() == "Geom_ConicalSurface":
                v = math.hypot(10, 10) - 3
                BRep_Builder().UpdateEdge(e, Geom2d_Line(gp_Pnt2d(0, v), gp_Dir2d(1, 0)), cara, 3.0)
                return cono
            aristas.Next()
        ex.Next()
    raise AssertionError("no se encontró el círculo")


class _Cuerpo:
    def __init__(self, forma):
        self.id, self.nombre, self.forma, self.apariencia, self.tipo = "op1.c1", "Pieza", forma, None, "solido"


def X(s, nombre, **a):
    r = api.llamar(s, nombre, a)
    assert r["ok"], r
    return r


def _sesion_danada():
    s = api.Sesion()
    paso = OpOperacionBase.desde_cuerpos(s.doc.nuevo_id(), [_Cuerpo(_cono_danado())])
    s.doc.agregar(paso)
    paso.reparar_curvas = False          # cuerpo que ya viene dañado (si no, el paso nuevo lo repara al nacer)
    s.doc.olvidar_memoria()
    s.doc.recalcular()
    cid = next(iter(s.doc.estado_final.cuerpos))
    X(s, "create_box", length=30, width=50, height=20, x=15, z=-5, name="T")
    return s, cid


def _volumenes(s):
    return sum(geo.volumen(c.forma) for c in s.doc.estado_final.cuerpos.values() if c.nombre != "T")


@pytest.mark.parametrize("herramienta", ["boolean_operation", "split_body"])
def test_b2586_pieza_danada_se_repara(herramienta):
    s, cid = _sesion_danada()
    if herramienta == "split_body":
        X(s, "create_construction_plane", plane="YZ", offset=0, name="P")
        r = X(s, "split_body", body=cid, tool="P")
        assert _volumenes(s) == pytest.approx(VOLUMEN, rel=1e-3)
    else:
        r = X(s, "boolean_operation", target=cid, tools=["T"], operation="cut", keep_tools=True)
        assert _volumenes(s) == pytest.approx(VOLUMEN / 2, rel=1e-3)
    assert not r.get("avisos")
    for c in s.doc.estado_final.cuerpos.values():
        assert geo.es_valida(c.forma)
        assert not any(BRep_Tool.Tolerance_s(TopoDS.Edge(e)) > 1 for e in geo._explorar(c.forma, TopAbs_EDGE))


def test_b2586_paso_guardado_no_repara_pero_avisa():
    s, cid = _sesion_danada()
    X(s, "boolean_operation", target=cid, tools=["T"], operation="cut", keep_tools=True)
    op = s.doc.operaciones[-1]
    op.reparar_curvas = False                # paso de antes de la 0.5.6
    s.doc.recalcular()
    assert any("dañado" in (r.mensaje or "") for r in s.doc.resultados), s.doc.resultados


def test_b2586_receta_vieja_toma_version_1():
    from omnicad.timeline.operaciones import OpCombinar
    from omnicad.timeline.ops_modificar import OpDividirCuerpo
    for clase, clave in ((OpCombinar, "version_combinar"), (OpDividirCuerpo, "version_dividir")):
        assert clase.migrar_receta({"params": {}})["params"][clave] == 1


def _dos_cajas(**b):
    s = api.Sesion()
    X(s, "create_box", length=20, width=20, height=20, name="A")
    X(s, "create_box", **{"length": 20, "width": 20, "height": 20, "name": "B", **b})
    return s


def test_b2589_la_herramienta_se_lleva_todo():
    s = _dos_cajas()
    r = api.llamar(s, "boolean_operation", {"target": "A", "tools": ["B"], "operation": "cut"})
    assert not r["ok"] and "se lleva toda la pieza" in r["mensaje"]


@pytest.mark.parametrize("x, texto", [(20, "solo toca"), (60, "no le cortó nada")])
def test_b2591_si_no_corta_no_consume(x, texto):
    s = _dos_cajas(x=x)
    r = X(s, "boolean_operation", target="A", tools=["B"], operation="cut")
    assert any(texto in a for a in r["avisos"]), r
    cuerpos = {c.nombre: c.forma for c in s.doc.estado_final.cuerpos.values()}
    assert set(cuerpos) == {"A", "B"} and len(geo.caras(cuerpos["A"])) == 6
    op = s.doc.operaciones[-1]
    op.p["version_combinar"] = 1                     # guardado: consume como antes
    s.doc.recalcular()
    assert [c.nombre for c in s.doc.estado_final.cuerpos.values()] == ["A"]


def test_b2591_interseccion_sin_volumen():
    s = _dos_cajas(x=20 - 1e-6)
    r = api.llamar(s, "boolean_operation", {"target": "A", "tools": ["B"], "operation": "intersect"})
    assert not r["ok"] and "no tiene volumen" in r["mensaje"], r
    assert len(s.doc.estado_final.cuerpos) == 2


def test_b2591_holgura_al_unir_avisa():
    s = _dos_cajas(x=10)
    r = X(s, "boolean_operation", target="A", tools=["B"], operation="join", print_clearance=0.2)
    assert any("solo vale al cortar" in a for a in r["avisos"])


@pytest.mark.parametrize("z", [1e-6, 20 - 1e-6])
def test_b2592_lamina_no_divide(z):
    s = api.Sesion()
    X(s, "create_box", length=20, width=20, height=20, name="A")
    X(s, "create_construction_plane", plane="XY", offset=z, name="P")
    r = api.llamar(s, "split_body", {"body": "A", "tool": "P"})
    assert not r["ok"] and "no divide el cuerpo" in r["mensaje"], r
    assert len(s.doc.estado_final.cuerpos) == 1


def test_b2592_si_el_divisor_deja_algo_invalido_usa_la_booleana(monkeypatch):
    """El caso real (engranaje vaciado partido en Z) tarda más de 70 s en armarse: se fuerza el rechazo."""
    from omnicad.nucleo import solidos_modificar as sm
    validar, llamadas = sm._validar, []

    def una_vez_mal(forma, operacion):
        llamadas.append(1)
        if len(llamadas) == 1:
            raise geo.ErrorGeometria("no es un sólido válido")
        return validar(forma, operacion)
    monkeypatch.setattr(sm, "_validar", una_vez_mal)
    partes = sm.dividir_cuerpo(geo.caja(20, 20, 20), geo.Plano("XY", 5))
    assert [round(geo.volumen(p)) for p in partes] == [2000, 6000] and len(llamadas) == 3
