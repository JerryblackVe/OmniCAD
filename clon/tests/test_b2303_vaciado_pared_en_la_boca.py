"""B-2303: el vaciado cara por cara dejaba la pared fina donde una cara que queda llega en ángulo abierto a una quitada."""
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.gp import gp_Pnt, gp_Vec

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


@pytest.mark.parametrize("bisel", [2.0, 6.0])
def test_b2303_cara_por_cara_como_el_nucleo(bisel):
    """Caja con un bisel abajo, sin la cara de al lado: en esta pieza simple el núcleo acierta solo y sirve de vara."""
    contorno = BRepBuilderAPI_MakePolygon()
    for x, z in ((0, 0), (40 - bisel, 0), (40, bisel), (40, 20), (0, 20)):
        contorno.Add(gp_Pnt(x, 0, z))
    contorno.Close()
    pieza = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(contorno.Wire(), True).Face(), gp_Vec(0, 30, 0)).Shape()
    lado = [c for c in geo.caras(pieza) if geo.caja_envolvente(c)[0][0] > 40 - 1e-6]
    vara = geo.volumen_exacto(sm.vaciado(pieza, lado, espesor_interior=1.5))
    assert geo.volumen_exacto(sm._armar_laminas(pieza, lado, 1.5)) == pytest.approx(vara, rel=1e-6)
