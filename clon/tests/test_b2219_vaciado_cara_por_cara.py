"""B-2219: cuando el desfase del kernel no sale, el Vaciado hacia adentro y agudo se arma cara por cara (la franja de cada
cara que queda, más los rincones vivos). El caso: la Cadena tangente de la tapa se lleva los costados y queda el fondo por
un lado y el bolsillo por otro; antes salía «Sin Cadena tangente» con otra pieza."""
import math

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _bandeja():
    """Caja 40×30×12 de aristas redondeadas (3 las verticales, 1 las de arriba) con un bolsillo 30×20×3 en la tapa."""
    s = api.Sesion()

    def pedir(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], (nombre, r)
        return r["result"]

    pedir("create_box", length=40, width=30, height=12, anchor="corner")
    pedir("fillet", body="Cuerpo1", edges="|Z", radius=3)
    pedir("fillet", body="Cuerpo1", edges=">Z", radius=1)
    pedir("create_box", length=30, width=20, height=3, x=5, y=5, z=9, anchor="corner", operation="cut")
    return s, pedir


def test_b2219_la_cadena_que_se_lleva_los_costados_deja_fondo_y_bolsillo():
    s, pedir = _bandeja()
    pedir("shell", body="Cuerpo1", faces=">Z", thickness=1)
    (cuerpo,) = s.doc.estado_final.cuerpos.values()
    fondo = 40 * 30 - (4 - math.pi) * 9                   # 1 mm sobre la cara de abajo
    bolsillo = 32 * 22 * 4 - 30 * 20 * 3                  # 1 mm de piso y paredes, con sus rincones vivos
    assert geo.es_valida(cuerpo.forma) and len(geo.solidos(cuerpo.forma)) == 2
    assert geo.volumen_exacto(cuerpo.forma) == pytest.approx(fondo + bolsillo, abs=0.01)
    assert not s.doc.resultados[-1].mensaje


def test_b2219_lo_guardado_sigue_como_estaba():
    s, pedir = _bandeja()
    pedir("shell", body="Cuerpo1", faces=">Z", thickness=1)
    receta = s.doc.a_dict()
    del receta["operaciones"][-1]["params"]["version_vaciado"]
    viejo = type(s.doc).desde_dict(receta)
    (cuerpo,) = viejo.estado_final.cuerpos.values()
    assert geo.volumen_exacto(cuerpo.forma) == pytest.approx(3628.42, abs=0.1)
    assert "Sin Cadena tangente" in viejo.resultados[-1].mensaje
