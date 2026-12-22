"""B-1782: `solidos_crear.engrosar` (un lado) daba «el kernel dio un sólido inválido» en la solevación círculo → rectángulo
245 × 65 de B-1014, donde `engrosar_superficie` sí da el sólido (banda reglada). Ahora es la misma función.
(La cara suelta que se saltaba la vía exacta de B-846 está en `test_solevacion_lisa.py`.)"""
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
                                BRepBuilderAPI_MakeWire)
from OCP.GeomAbs import GeomAbs_Plane
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import superficies as sf
from omnicad.nucleo.solidos_crear_solevacion import solevar


def _laterales(cuerpo):
    return [c for c in geo.caras(cuerpo) if BRepAdaptor_Surface(c).GetType() != GeomAbs_Plane]


def _solevacion_ancha():
    circulo = BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(
        gp_Circ(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 28.7)).Edge()).Wire()).Face()
    poligono = BRepBuilderAPI_MakePolygon()
    for x, y in ((0, 0), (245, 0), (245, 65), (0, 65)):
        poligono.Add(gp_Pnt(x, y, 100))
    poligono.Close()
    return solevar([circulo, BRepBuilderAPI_MakeFace(poligono.Wire()).Face()])


def test_engrosar_un_lado_da_el_solido_de_la_solevacion_ancha():
    caras = _laterales(_solevacion_ancha())
    resultado = sc.engrosar(caras, 1.0)
    assert geo.es_valida(resultado) and len(geo.solidos(resultado)) == 1
    assert abs(geo.volumen_exacto(resultado) - 47738) < 50       # área de la lámina × 1 mm
    igual = sf.engrosar_superficie(sf._coser_caras(caras), 1.0)
    assert abs(geo.volumen_exacto(resultado) - geo.volumen_exacto(igual)) < 1e-3
