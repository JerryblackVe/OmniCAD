"""B-2459: «Holgura de impresión» sobre un agujero ya hecho al Ø menor dejaba la cresta de la tuerca sin holgura."""
import math

import pytest
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.timeline.documento import Documento

H = 0.2
PASO = {"M6": 1.0, "M10": 1.5, "M20": 2.5, "M36": 4.0}
VOLUMEN_ANTES = 7314.7312     # medido con el código anterior a B-2459


def _ll(s, nombre, args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r


def _rosca(m, tipo, holgura, clase="auto"):
    """Eje de Ø nominal, o bloque con un agujero al Ø menor básico, roscado con «Holgura de impresión»."""
    d, paso, s = float(m[1:]), PASO[m], api.Sesion()
    alto, d1 = 3 * paso, d - 1.0825 * paso
    _ll(s, "create_cylinder", {"radius": d / 2 if tipo == "eje" else d, "height": alto, "name": "p"})
    if tipo == "tuerca":
        _ll(s, "create_hole", {"face": "%PLANE and >Z", "diameter": d1, "body": "p", "through_all": True,
                               "points": [[0, 0, alto]]})
    r = d / 2 if tipo == "eje" else d1 / 2
    _ll(s, "create_thread", {"faces": f"nearest:[{r},0,{alto / 2}]", "thread": m, "body": "p", "modeled": True,
                             "print_clearance": holgura, "thread_class": clase})
    return s


def _radios(forma, paso):
    """(menor, mayor) del perfil: primer corte (tuerca) o último (eje) de rayos radiales a lo largo de un paso."""
    cortes = []
    for k in range(101):
        it = IntCurvesFace_ShapeIntersector()
        it.Load(forma, 1e-7)
        it.Perform(gp_Lin(gp_Pnt(0, 0, paso + paso * k / 100), gp_Dir(math.cos(0.3), math.sin(0.3), 0)), 0, 200)
        cortes.append(sorted(it.WParameter(i) for i in range(1, it.NbPnt() + 1)))
    return cortes


def _cresta_tuerca(s, m):
    forma = s.cuerpo("p").forma
    assert geo.es_valida(forma)
    return min(c[0] for c in _radios(forma, PASO[m]))


@pytest.mark.parametrize("clase", ["auto", "basica"])
@pytest.mark.parametrize("m", PASO)
def test_la_cresta_de_la_tuerca_recibe_la_holgura(m, clase):
    clase = "" if clase == "basica" else clase
    sin, con = (_cresta_tuerca(_rosca(m, "tuerca", h, clase), m) for h in (0, H))
    assert con - sin == pytest.approx(H, abs=0.02)


@pytest.mark.parametrize("m", PASO)
def test_eje_basico_recibe_la_holgura_en_la_cresta(m):
    for h in (0, H):
        forma = _rosca(m, "eje", h, "").cuerpo("p").forma
        assert max(c[-1] for c in _radios(forma, PASO[m])) == pytest.approx(float(m[1:]) / 2 - h, abs=0.02)


def test_receta_vieja_no_cambia_de_forma():
    s = _rosca("M20", "tuerca", H)
    receta = s.doc.a_dict()
    receta["operaciones"][-1]["params"]["version_rosca"] = 2
    viejo = Documento.desde_dict(receta)
    forma = next(iter(viejo.estado_final.cuerpos.values())).forma
    assert viejo.operaciones[-1].p["version_rosca"] == 2
    assert min(c[0] for c in _radios(forma, 2.5)) == pytest.approx((20 - 1.0825 * 2.5) / 2, abs=0.002)
    assert geo.volumen(forma) == pytest.approx(VOLUMEN_ANTES, abs=0.05)
