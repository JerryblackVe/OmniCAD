"""B-1014: Vaciado de 1 mm de una solevación círculo r 28,7 (Z 0) → rectángulo 245 × 65 (Z 100) con el rectángulo
fuera de centro. El kernel no puede y el plan B (`_cascara_por_desfase`) cortaba con la unión de la cavidad y el prisma
de la abertura: el booleano dejaba el cuerpo casi entero (844 737 de 844 910 mm³), válido y sin aviso."""
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
                                BRepBuilderAPI_MakeWire)
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt
from OCP.TopoDS import TopoDS_Face

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm
from omnicad.nucleo.solidos_crear_solevacion import solevar


def _solevacion_ancha():
    circulo = BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(
        gp_Circ(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 28.7)).Edge()).Wire()).Face()
    poligono = BRepBuilderAPI_MakePolygon()
    for x, y in ((0, 0), (245, 0), (245, 65), (0, 65)):        # dibujado desde la esquina, como con el mouse
        poligono.Add(gp_Pnt(x, y, 100))
    poligono.Close()
    return solevar([circulo, BRepBuilderAPI_MakeFace(poligono.Wire()).Face()])


def test_el_plan_b_vacia_la_solevacion_ancha_entera():
    forma = _solevacion_ancha()
    base = min(geo.caras(forma), key=lambda c: abs(geo.centro_masa(c, True)[2]))
    resultado = sm._cascara_por_desfase(forma, [base], 1.0)
    assert resultado is not None and geo.es_valida(resultado)
    # pared de 1 mm: el cuerpo (844 910) menos la cavidad (780 827) y la abertura del círculo (2 429 × 1 mm)
    assert abs(geo.volumen_exacto(resultado) - 61654) < 100


def test_el_respaldo_en_el_origen_le_pasa_caras_al_kernel():
    """B-969 movía el cuerpo al origen pero pasaba `TopoDS_Shape`: `BRep_Tool.Surface_s` las rechazaba y el respaldo
    no servía nunca con caras."""
    forma = geo.caja(10, 10, 10)
    recibidas = []

    def kernel(f, caras):
        if not recibidas:
            recibidas.append(None)
            raise geo.ErrorGeometria("falla donde está")
        recibidas.extend(caras)
        return f
    sm._en_el_origen(forma, kernel, geo.caras(forma)[:1])
    assert len(recibidas) == 2 and isinstance(recibidas[1], TopoDS_Face)
