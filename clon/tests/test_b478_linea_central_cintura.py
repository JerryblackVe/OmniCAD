"""B-478: tres perfiles (el del medio más chico) sobre una línea central curva, contra Fusion (2026-12-24)."""
import math

import pytest
from test_b1965_solevacion_rieles import Pieza
from test_solido35_un_riel import _guardado, _volumen

from omnicad.nucleo import geometria as geo

GUIA = ((0, 0), (10, 20), (-8, 40), (0, 60))
FUSION = 9175.61


def _circulos(*radios):
    return [{"type": "circle", "center": [0, 0], "radius": r} for r in radios]


def _cintura(guia=GUIA, hueco=None, radio_medio=6, pieza=None):
    d, radios = pieza or Pieza(), (10, radio_medio, 10)
    bocetos = [d.boceto(_circulos(*([r, r * hueco] if hueco else [r])), z) for r, z in zip(radios, (0, 30, 60), strict=True)]
    nombre = d.boceto([{"type": "spline", "points": [list(p) for p in guia]}], plano="XZ")
    curva = next(iter(d.s.doc.estado_final.bocetos[d.s.paso(nombre).id].boceto.curvas))
    extra = {}
    if hueco:                                  # de cada boceto, la corona
        areas = [[p["area"] for p in d.L("get_sketch", sketch=b)["profiles"]] for b in bocetos]
        extra["profiles"] = [a.index(min(a, key=lambda v, r=r: abs(v - math.pi * r * r * (1 - hueco ** 2))))
                             for a, r in zip(areas, radios, strict=True)]
    d.L("loft", sketches=bocetos, center_line=[{"sketch": nombre, "curve": curva}], **extra)
    (cuerpo,) = d.s.doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma)
    return cuerpo.forma


@pytest.mark.parametrize("guia", [GUIA, GUIA[::-1]], ids=["de_abajo", "de_arriba"])
def test_b478_tres_perfiles_como_fusion(guia):
    forma = _cintura(guia)
    assert geo.volumen(forma) == pytest.approx(FUSION, rel=0.005)
    assert len(geo.solidos(forma)) == 1 and len(geo.caras(forma)) == 3


@pytest.mark.parametrize("radio_medio", [4, 7, 9])
def test_b478_otras_cinturas_salen_en_orden(radio_medio):
    """Antes unas salían y otras no (7 sí, 8 y 6 no): ahora todas, y más volumen cuanto más ancho el medio."""
    assert (geo.volumen(_cintura(radio_medio=radio_medio - 1)) < geo.volumen(_cintura(radio_medio=radio_medio))
            < geo.volumen(_cintura(radio_medio=radio_medio + 0.5)))


def test_b478_con_agujero():
    assert geo.volumen(_cintura(hueco=0.6)) == pytest.approx(0.64 * FUSION, rel=0.005)


def test_b478_lo_guardado_abre_con_la_forma_de_antes():
    d = Pieza()
    _cintura(radio_medio=7, pieza=d)
    assert _volumen(_guardado(d.s.doc, 5)) == pytest.approx(10797.82, rel=1e-4)
