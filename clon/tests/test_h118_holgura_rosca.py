"""H-118: la holgura de impresión 3D de una rosca modelada pasa de 0,406 mm (M30×1,5), como el ±0,55 de Fusion."""
import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cylinder

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear_roscas as sc


def _radios(cuerpo):
    """Radios de las caras cilíndricas (fondo y cresta torneada del filete)."""
    return sorted({round(BRepAdaptor_Surface(c).Cylinder().Radius(), 4) for c in geo.caras(cuerpo)
                   if BRepAdaptor_Surface(c).GetType() == GeomAbs_Cylinder})


def _roscada(interna, holgura, designacion="M30x1.5", agujero=28.376, radio=15.0):
    if interna:
        cuerpo = geo.booleano(geo.caja(50, 50, 10, origen=(-25, -25, 0)), geo.cilindro(agujero / 2, 10), "cortar")
    else:
        cuerpo = geo.cilindro(radio, 10)
    return sc.rosca(cuerpo, designacion=designacion, clase="6H" if interna else "6g", holgura=holgura)


@pytest.mark.parametrize("interna", [False, True])
def test_h118_holgura_055_corre_el_filete_entero(interna):
    base, holgada = _roscada(interna, 0.0), _roscada(interna, 0.55)
    assert geo.es_valida(holgada)
    signo = 1 if interna else -1          # la tuerca crece, el tornillo se achica: el filete sigue con su altura
    assert _radios(holgada) == pytest.approx([r + signo * 0.55 for r in _radios(base)], abs=1e-3)


def test_h118_holgura_que_pasa_el_eje_da_error_claro():
    with pytest.raises(geo.ErrorGeometria, match="holgura de la rosca es demasiado grande"):
        _roscada(False, 1.3, "M3", radio=1.5)
