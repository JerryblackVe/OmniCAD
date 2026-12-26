"""B-2286 / B-2287: Solevación de círculos con línea central, contra Fusion."""
import pytest
from test_b478_linea_central_cintura import GUIA, _circulos
from test_b1965_solevacion_rieles import Pieza
from test_solido35_un_riel import _guardado, _volumen

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import revision as rv


def _solevar(radios, alturas, guia):
    d = Pieza()
    bocetos = [d.boceto(_circulos(r), z) for r, z in zip(radios, alturas, strict=True)]
    nombre = d.boceto([{"type": "spline", "points": [list(p) for p in guia]}], plano="XZ")
    curva = next(iter(d.s.doc.estado_final.bocetos[d.s.paso(nombre).id].boceto.curvas))
    d.L("loft", sketches=bocetos, center_line=[{"sketch": nombre, "curve": curva}])
    (cuerpo,) = d.s.doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma)
    return d, cuerpo.forma


def test_b2286_cintura_con_linea_recta_como_fusion():
    d, forma = _solevar((10, 6, 10), (0, 20, 40), ((0, 0), (0, 20), (0, 40)))
    assert geo.volumen(forma) == pytest.approx(7543.67, rel=0.005)
    paso = d.s.doc.operaciones[-1]
    assert paso.p["version_solevacion"] == 7


def test_b2286_lo_guardado_con_la_version_6_no_cambia():
    d, _forma = _solevar((10, 6, 10), (0, 20, 40), ((0, 0), (0, 20), (0, 40)))
    assert _volumen(_guardado(d.s.doc, 6)) == pytest.approx(6936.64, rel=0.005)


def test_b2287_tres_circulos_iguales_con_linea_curva():
    _d, forma = _solevar((10, 10, 10), (0, 30, 60), GUIA)
    assert rv._autointersecciones_seguras(forma, 0, 60)[0] == 0
    assert geo.volumen(forma) == pytest.approx(15283, rel=0.01)    # sin medir en Fusion: el barrido del kernel
