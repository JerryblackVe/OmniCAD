"""B-2205: una solevación con rieles, sin unir, se vaciaba hacia adentro con pared de 0,9 mm en vez de 1 y decía «ok»."""
import math

import pytest
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from test_b1075_vaciado_cara_lateral import _solevacion
from test_b1965_solevacion_rieles import CUADRADO, Pieza, _circulo, _lados, _polar

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _solevar(n):
    d = Pieza()
    rieles = []
    for x, y, _z in CUADRADO[:n]:
        g, r0 = math.degrees(math.atan2(y, x)), math.hypot(x, y)
        rieles.append(d.riel(_polar(r0, g), _polar((r0 + 8) / 2 + 2, g, 20), _polar(8, g, 40)))
    d.L("loft", sections=[{"sketch": d.boceto(_lados(CUADRADO)), "profile": 0},
                          {"sketch": d.boceto(_circulo(8), 40), "profile": 0}], rails=rieles)
    cid = next(iter(d.s.doc.estado_final.cuerpos))
    maciza = d.s.doc.estado_final.cuerpos[cid].forma
    return d, cid, geo.compuesto([c for c in geo.caras(maciza) if geo.caja_envolvente(c)[1][2] > 1e-3])


def _pared(forma, piel, espesor):
    huecas = [x for c in geo.caras(forma) if (x := BRepExtrema_DistShapeShape(c, piel).Value()) > 0.3 * espesor]
    assert huecas
    return min(huecas)


@pytest.mark.parametrize("corners", ["sharp", "rounded"])
@pytest.mark.parametrize("n", [1, 4])
def test_b2205_la_pared_es_la_pedida(n, corners):
    d, cid, piel = _solevar(n)
    for espesor in (1, 2):
        d.L("shell", body=cid, faces="<Z", thickness=espesor, corners=corners)
        forma = d.s.doc.estado_final.cuerpos[cid].forma
        assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
        assert _pared(forma, piel, espesor) == pytest.approx(espesor, rel=0.01)
        d.L("undo")


def test_b2205_lo_guardado_no_cambia_y_avisa():
    d, cid, piel = _solevar(1)
    abajo = min(geo.caras(d.s.doc.estado_final.cuerpos[cid].forma), key=lambda c: geo.caja_envolvente(c)[1][2])
    avisos = []
    forma = sm.vaciado(d.s.doc.estado_final.cuerpos[cid].forma, [abajo], espesor_interior=1, avisos=avisos,
                       esquina_viva=False)
    assert geo.volumen(forma) == pytest.approx(2605.0, rel=0.0005)
    assert any("pared más fina" in a for a in avisos)


def test_b2205_donde_no_hay_otra_via_avisa_en_vez_de_callar():
    """Gemelo: la solevación círculo → rectángulo sin una cara lateral quedaba con 0,01 mm de pared y «ok»."""
    sesion, cuerpo = _solevacion()
    forma, avisos = sesion.cuerpo(cuerpo).forma, []
    sm.vaciado(forma, [geo.caras(forma)[0]], espesor_interior=1, avisos=avisos)
    assert any("pared más fina" in a for a in avisos)
