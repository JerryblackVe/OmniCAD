"""B-2305: la integral por defecto puede errar en un cuerpo analítico (toroide cortado por un cilindro) y el control de
booleanas rechazaba con «cortar da un imposible» un corte bueno. Antes de rechazar se vuelve a medir con Gauss-Kronrod."""
import pytest
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeTorus
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

from omnicad.nucleo import geometria as geo


def _piezas():
    toro = BRepPrimAPI_MakeTorus(20.0, 5.0).Shape()
    cilindro = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(-30, 8, 0), gp_Dir(1, 0, 0)), 6.0, 60.0).Shape()
    return toro, geo.booleano(toro, cilindro, "intersecar")


def test_un_corte_bueno_no_se_rechaza_por_la_integral_por_defecto():
    toro, bocado = _piezas()
    resto = geo.booleano(toro, bocado, "cortar")
    assert geo.es_valida(resto)
    assert geo._volumen_gk(resto) == pytest.approx(geo._volumen_gk(toro) - geo._volumen_gk(bocado), rel=1e-4)
    # la premisa de la prueba: si el kernel deja de errar acá, hay que buscar otro caso
    assert abs(geo._integral(resto, BRepGProp.VolumeProperties_s) - geo._volumen_gk(resto)) > 1.0


def test_un_resultado_de_verdad_imposible_se_sigue_rechazando(monkeypatch):
    toro, bocado = _piezas()
    monkeypatch.setattr(geo, "_booleana", lambda objetivo, *_a, con_historial=False, **_k:
                        (objetivo, ()) if con_historial else objetivo)     # un kernel que no corta nada
    with pytest.raises(geo.ErrorGeometria, match="da un imposible"):
        geo.booleano(toro, bocado, "cortar")
