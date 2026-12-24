"""SOLIDO-34: la solevación cerrada que fallaba al azar y la pared que se afinaba sin aviso (B-1993)."""
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeWire
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt
from test_solido23_solevacion_receta_vieja import Sesion, _ok
from test_solido33_solevacion import _circulos, _curva, _perfil

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear_solevacion as sl
from omnicad.nucleo.solidos_crear_solevacion import ANGOSTADA_POR_LINEA


def _circulo(x):
    eje = gp_Ax2(gp_Pnt(x, 0, 0), gp_Dir(0, -1, 0), gp_Dir(1, 0, 0))
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(eje, 3)).Edge()).Wire()


def test_la_cerrada_circulo_cuadrado_circulo_sale_siempre():
    """El ajuste de ThruSections falla al azar según el proceso: 20 seguidos no salían."""
    cuadrado = BRepBuilderAPI_MakePolygon()
    for x, z in ((-3, -3), (3, -3), (3, 3), (-3, 3)):
        cuadrado.Add(gp_Pnt(0, 30 + x, z))
    cuadrado.Close()
    alambres = [("alambre", _circulo(30)), ("alambre", cuadrado.Wire()), ("alambre", _circulo(-30))]
    volumenes = [geo.volumen_exacto(sl._loft_directo(alambres, True, False, True)) for _ in range(20)]
    assert volumenes == pytest.approx([volumenes[0]] * 20) and volumenes[0] > 1000


def test_b1993_la_linea_central_en_s_que_afina_la_pared_avisa():
    """Tubo 10/6: con 3 mm de desvío la pared baja de 4 a 0,29 mm y antes no decía nada."""
    for desvio, avisa in ((1, False), (3, True)):
        sesion = Sesion()
        secciones = [_circulos(sesion, 0, 10, 6), _circulos(sesion, 40, 10, 6)]
        linea = _ok(sesion, "sketch_from_spec", plane="XZ", entities=[
            {"type": "spline", "points": [[0, 0], [desvio, 13], [-desvio, 26], [0, 40]]}])["sketch"]["id"]
        paso = _ok(sesion, "run_operation", type="solevacion", params={
            "secciones": [_perfil(sesion, b) for b in secciones], "linea_central": [_curva(sesion, linea)]})
        assert (ANGOSTADA_POR_LINEA in str(paso)) is avisa, paso
