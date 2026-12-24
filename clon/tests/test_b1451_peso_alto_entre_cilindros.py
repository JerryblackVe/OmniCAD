"""B-1451: Tangente o Suave entre dos círculos r5 separados 10 mm, con las caras vecinas cilindros r5. La pared es el
cilindro: no se pasa de largo y, con peso 3 o más, el volumen y el área siguen bien (salían −1,7 % y −2,6 %)."""
import math

import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import superficies as sf


def _eje(z):
    return gp_Ax2(gp_Pnt(0, 0, z), gp_Dir(0, 0, 1))


def _cilindro(z):
    return max(geo.caras(BRepPrimAPI_MakeCylinder(_eje(z), 5, 20).Shape()), key=geo.area)


@pytest.mark.parametrize("peso", [1, 2, 3, 4, 5])
@pytest.mark.parametrize("tipo", ["tangente", "suave"])
def test_b1451_entre_dos_cilindros(tipo, peso):
    secciones = [BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(_eje(z), 5)).Edge()).Wire() for z in (0, 10)]
    bordes = {"condicion_inicio": {"tipo": tipo, "cara": _cilindro(-20), "peso": peso},
              "condicion_fin": {"tipo": tipo, "cara": _cilindro(10), "peso": peso}, "condicion_exacta": True}
    solido = sc.solevar(secciones, **bordes)
    assert geo.es_valida(solido) and geo.volumen(solido) == pytest.approx(math.pi * 25 * 10, rel=1e-4)
    lamina = sf.solevar_superficie(secciones, **bordes)
    for forma in (solido, lamina):
        (pared,) = [c for c in geo.caras(forma) if BRepAdaptor_Surface(c).GetType().name != "GeomAbs_Plane"]
        assert geo.area(pared) == pytest.approx(2 * math.pi * 5 * 10, rel=1e-4)
        lo, hi = geo.caja_envolvente(forma)
        assert lo[2] == pytest.approx(0, abs=1e-3) and hi[2] == pytest.approx(10, abs=1e-3)
