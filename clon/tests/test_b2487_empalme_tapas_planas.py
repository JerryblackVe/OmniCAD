"""B-2487: empalme de las dos tapas de la pieza del asa (B-2474). El kernel lo termina pero con radios 0,3, 0,5 y 2 deja
una forma inválida; el respaldo pasa las caras planas a B-spline y las repone después."""
import math

import pytest
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm
from test_b2474_chaflan_contorno_con_arco import _asa, _de_las_tapas, _planas


def test_el_camino_normal_deja_una_forma_invalida():
    asa = _asa()
    mf = BRepFilletAPI_MakeFillet(asa)
    for e in _de_las_tapas(asa):
        if not mf.Contour(e):
            mf.Add(0.3, e)
    mf.Build()
    assert mf.IsDone() and not geo.es_valida(mf.Shape()), "el kernel ya lo hace bien: el respaldo de B-2487 puede sobrar"


@pytest.mark.parametrize("r", [0.3, 0.5, 2.0])
def test_empalme_de_las_dos_tapas(r):
    asa = _asa()
    aristas = _de_las_tapas(asa)
    assert len(aristas) == 8
    f = sm.empalme(asa, [{"aristas": aristas, "radio": r}])
    assert geo.es_valida(f) and len(geo.solidos(f)) == 1 and geo._aristas_defectuosas(f)[0] == 0
    seccion = sum(geo.longitud(e) for e in aristas) * r * r * (1 - math.pi / 4)
    assert geo.volumen(asa) - geo.volumen(f) == pytest.approx(seccion, rel=0.03)
    assert _planas(f) == _planas(asa)       # las tapas y la cara de la línea siguen siendo planos


def test_el_radio_que_ya_salia_no_cambia():
    asa = _asa()
    f = sm.empalme(asa, [{"aristas": _de_las_tapas(asa), "radio": 0.8}])
    assert geo.es_valida(f) and geo.volumen(asa) - geo.volumen(f) == pytest.approx(55.72885514783047, rel=1e-9)


def test_radio_que_no_entra_sigue_avisando():
    asa = _asa()
    with pytest.raises(geo.ErrorGeometria):
        sm.empalme(asa, [{"aristas": _de_las_tapas(asa), "radio": 12.0}])
