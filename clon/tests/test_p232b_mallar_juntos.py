"""P-232b: al abrir, `_mallar_juntos` malla también los cuerpos B-spline de pocas caras que no son tubos largos, y la
deflexión automática va en escalones para que piezas de tamaño parecido se mallen en la misma llamada (con hilos). La
malla queda igual que de a uno, también en un cuerpo ya modificado; si la vía rápida falla, se malla como siempre."""
import numpy as np
import pytest
from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert, BRepBuilderAPI_Transform
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Trsf, gp_Vec
from OCP.TopLoc import TopLoc_Location

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import motor
from omnicad.nucleo import render_cpu as rc
from omnicad.timeline import calculo_aislado


@pytest.fixture(autouse=True)
def opencascade():
    with motor.fijar_motor("opencascade"):
        yield


def _formas():
    """Dos cilindros de radio parecido, movidos (paso anterior) y pasados a B-spline: 3 caras B-spline, no tubos."""
    salida = []
    for k, radio in enumerate((10.0, 10.3)):
        t = gp_Trsf()
        t.SetTranslation(gp_Vec(40.0 * k, 5, 0))
        movido = BRepBuilderAPI_Transform(BRepPrimAPI_MakeCylinder(radio, 30.0).Shape(), t, True).Shape()
        salida.append(BRepBuilderAPI_NurbsConvert(movido, True).Shape())
    return salida


def _malladas(formas):
    return [BRep_Tool.Triangulation_s(c, TopLoc_Location()) is not None for f in formas for c in geo.caras(f)]


def _mallas(formas):
    return [calculo_aislado._malla(f, None, 0.3) for f in formas]


def _iguales(a, b):
    for (va, na, _), (vb, nb, _) in zip(a, b, strict=True):
        assert va.shape == vb.shape and len(va)
        np.testing.assert_allclose(va, vb, atol=1e-6)
        np.testing.assert_allclose(na, nb, atol=1e-6)


def test_bspline_de_pocas_caras_se_malla_junto_y_igual():
    formas = _formas()
    assert all(len(geo.caras(f)) == 3 and geo.es_valida(f) and geo._tubo_largo(f) is None for f in formas)
    assert rc.deflexion_automatica(formas[0]) == rc.deflexion_automatica(formas[1])     # el mismo escalón
    solo = _mallas(_formas())
    calculo_aislado._mallar_juntos(formas, None, 0.3)
    assert all(_malladas(formas))           # antes quedaban para `_malla`, de a uno
    _iguales(_mallas(formas), solo)


def test_si_mallar_juntos_falla_se_malla_como_siempre(monkeypatch):
    solo = _mallas(_formas())
    formas = _formas()
    monkeypatch.setattr(calculo_aislado.geo, "compuesto", lambda *_: (_ for _ in ()).throw(RuntimeError("simulada")))
    calculo_aislado._mallar_juntos(formas, None, 0.3)
    monkeypatch.undo()
    assert not any(_malladas(formas))
    _iguales(_mallas(formas), solo)
