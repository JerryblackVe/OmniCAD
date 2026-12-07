"""B-1075: Vaciado lateral de una solevación sólida de círculo a rectángulo."""

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from test_sol09_solevacion import llamar


def _solevacion(base_plana=False):
    sesion = api.Sesion()
    llamar(sesion, "create_sketch", plane="XY", name="Base")
    rectangulo = dict(x1=-122.5, y1=-32.5, x2=122.5, y2=32.5)
    if base_plana:
        llamar(sesion, "draw_rectangle", **rectangulo)
    else:
        llamar(sesion, "draw_circle", radius=28.7)
    plano = llamar(sesion, "create_construction_plane", plane="XY", offset=100)["plane"]["id"]
    llamar(sesion, "create_sketch", plane=plano, name="Tapa")
    llamar(sesion, "draw_rectangle", **rectangulo)
    cuerpo = llamar(sesion, "loft", sketches=["Base", "Tapa"], ruled=False)["bodies_created"][0]["id"]
    return sesion, cuerpo


@pytest.mark.parametrize(("selector", "volumen"), [("Cuerpo1/F1", 54_992), ("Cuerpo1/F2", 44_426),
                                                   ("Cuerpo1/F3", 54_490), ("Cuerpo1/F4", 44_165),
                                                   ("-Z", 57_199), ("+Z", 44_585)])
def test_vacia_una_cara_de_solevacion_curva(selector, volumen):
    sesion, cuerpo = _solevacion()
    resultado = api.llamar(sesion, "shell", dict(body=cuerpo, faces=[selector], thickness=1, tangent_chain=False))
    assert resultado["ok"], resultado["mensaje"]
    forma = sesion.cuerpo(cuerpo).forma
    assert len(geo.solidos(forma)) == 1 and geo.es_valida(forma)
    assert geo.volumen_exacto(forma) == pytest.approx(volumen, abs=30)


def test_vacia_una_cara_lateral_plana():
    sesion, cuerpo = _solevacion(base_plana=True)
    llamar(sesion, "shell", body=cuerpo, faces="+Y", thickness=1, tangent_chain=False)
    forma = sesion.cuerpo(cuerpo).forma
    assert len(geo.solidos(forma)) == 1 and geo.es_valida(forma)
    assert geo.volumen_exacto(forma) == pytest.approx(245 * 65 * 100 - 243 * 64 * 98)
