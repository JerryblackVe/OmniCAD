"""P-607: Extruir un dibujo de una cara curva en forma «Recto»: frente plano y lados paralelos desde el ancla."""
import math

import numpy as np
import pytest
from test_b2161_extruir_cara_curva import CILINDRO, _abrir, _previa, ventana  # noqa: F401 - `ventana` es la prueba fija

from omnicad import api
from omnicad.nucleo import geometria as geo

ANCHO, ALTO, D = 47.876, 28.308, 10.68


def _debajo(radio, medio):
    """Área bajo el arco entre −medio y +medio, medida desde el eje."""
    return medio * math.sqrt(radio ** 2 - medio ** 2) + radio ** 2 * math.asin(medio / radio)


def _sale(radio, d=D, ancho=ANCHO, alto=ALTO):      # del plano del frente hasta la cara
    return alto * (ancho * (radio + d) - _debajo(radio, ancho / 2))


def _entra(radio, d=D, ancho=ANCHO, alto=ALTO):     # entre la cara y el piso plano
    return alto * (_debajo(radio, ancho / 2) - ancho * (radio - d))


def _extruir(radio, forma, operacion="join", ancho=ANCHO, alto=ALTO, pared=None, d=D, corrido=0.0):
    s = api.Sesion()

    def pedir(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], (nombre, r)
        return r["result"]

    def cuerpo():
        (c,) = s.doc.estado_final.cuerpos.values()
        return c.forma

    pedir("create_cylinder", height=60, radius=radio)
    if pared:
        pedir("shell", body="Cuerpo1", faces=[">Z", "<Z"], thickness=pared)
    cara = max(pedir("find_faces", selector="%CYLINDER")["faces"], key=lambda f: f["area"])["id"]
    boceto = pedir("create_sketch", plane=cara, face_point=[0, -radio, 30])["sketch"]["id"]
    pedir("draw_rectangle", sketch=boceto, center_x=corrido, center_y=0, width=ancho, height=alto)
    antes = geo.volumen(cuerpo())
    r = api.llamar(s, "extrude", {"sketch": boceto, "distance": d, "operation": operacion, "face_shape": forma})
    if not r["ok"]:
        return r["mensaje"]
    assert geo.es_valida(cuerpo()) and len(geo.solidos(cuerpo())) == 1
    return abs(geo.volumen(cuerpo()) - antes)


@pytest.mark.parametrize(("radio", "recto", "curvo"), [(40, 17911.2, 16406.6), (28, 19821.9, 17234.8)])
def test_p607_recto_y_curvo(radio, recto, curvo):
    assert recto == pytest.approx(_sale(radio), rel=3e-4)          # la cuenta a mano del frente plano
    assert _extruir(radio, "flat") == pytest.approx(recto, abs=0.1)
    assert _extruir(radio, "curved") == pytest.approx(curvo, abs=0.1)


def test_p607_recto_cortar_deja_el_piso_plano():
    assert _extruir(40, "flat", "cut") == pytest.approx(_entra(40), rel=1e-4)


@pytest.mark.parametrize(("operacion", "d", "cuenta"), [("join", 5, _sale), ("cut", 3, _entra)])
def test_p607_recto_corrido_se_mide_desde_la_cara_bajo_el_dibujo(operacion, d, cuenta):
    """A 25 mm del ancla la cara queda 8,8 mm atrás del plano del boceto: medido desde ahí, «unir 5» y «cortar 3» valen
    lo mismo que centrado (antes salían 2.944 y 0,1 mm³ en vez de 1.084 y 516)."""
    assert _extruir(40, "flat", operacion, ancho=20, alto=10, d=d, corrido=25.0) == pytest.approx(
        cuenta(40, d=d, ancho=20, alto=10), rel=1e-4)


def test_p607_recto_en_una_pared_fina_no_llena_el_otro_lado():
    assert _extruir(28, "flat", pared=2) == pytest.approx(_sale(28), rel=1e-4)


def test_p607_un_dibujo_mas_ancho_que_la_pieza_lo_dice():
    assert "El perfil recto se sale de la cara." in _extruir(10, "flat")


def test_p607_flat_sin_cara_curva_da_error():
    s = api.Sesion()
    api.llamar(s, "sketch_from_spec", {"plane": "XY", "name": "B", "entities": [{"type": "circle", "center": [0, 0], "radius": 5}]})
    r = api.llamar(s, "extrude", {"sketch": "B", "face_shape": "flat"})
    assert not r["ok"] and "face_shape=flat necesita un boceto sobre una cara curva." in r["mensaje"], r


def test_p607_la_tarjeta_ofrece_forma_solo_sobre_una_cara_curva(ventana):  # noqa: F811
    panel = _abrir(ventana)
    forma = panel.widgets["forma_cara"]
    assert forma.isVisible() and panel.valores["forma_cara"] == "curvo"
    assert not panel.widgets["conicidad"].isVisible()          # su lugar: no pasan de 5 campos a la vista (UX-5)
    pared = 20 * 10
    assert _previa(panel, distancia="1 mm") == pytest.approx(CILINDRO + pared * 1.05, abs=0.05)
    recto = 10 * (20 * 11 - math.pi * 100 / 2)
    assert _previa(panel, forma_cara="recto") == pytest.approx(CILINDRO + recto, abs=0.05)
    assert panel.valores["operacion"] == "unir"
    panel.set_valor("perfiles", [])
    assert not forma.isVisible() and panel.widgets["conicidad"].isVisible()


def test_p607_con_el_dibujo_corrido_la_flecha_sale_de_la_cara_de_abajo(ventana):  # noqa: F811
    """La flecha y la geometría usan la misma normal: la de la cara bajo el centro del dibujo (a 8 mm = 0,8 rad en R10)."""
    s = api.Sesion(ventana.doc)
    cara = api.llamar(s, "find_faces", {"selector": "%CYLINDER"})["result"]["faces"][0]["id"]
    sk = api.llamar(s, "create_sketch", {"plane": cara, "face_point": [0, -10, 30]})["result"]["sketch"]["id"]
    r = api.llamar(s, "draw_rectangle", {"sketch": sk, "center_x": 8, "center_y": 0, "width": 4, "height": 10})
    assert r["ok"], r
    ventana.boceto_curvo = sk
    panel = _abrir(ventana)
    panel.set_valor("forma_cara", "recto")
    (flecha,) = panel.manipuladores.manips
    normal = [math.copysign(math.sin(0.8), flecha.origen[0]), -math.cos(0.8), 0.0]
    assert np.allclose(flecha.origen, [10 * normal[0], 10 * normal[1], 30], atol=0.05)
    assert np.allclose(flecha.direccion, normal, atol=1e-4)


def test_p607_recto_en_un_agujero_llega_hasta_la_cara():
    """Hacia el eje la cara se acerca al frente: se agrega lo que hay entre la pared del agujero y el plano."""
    s = api.Sesion()

    def pedir(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], (nombre, r)
        return r["result"]

    def volumen():
        (c,) = s.doc.estado_final.cuerpos.values()
        assert geo.es_valida(c.forma) and len(geo.solidos(c.forma)) == 1
        return geo.volumen(c.forma)

    pedir("create_cylinder", height=60, radius=28)
    pedir("shell", body="Cuerpo1", faces=[">Z", "<Z"], thickness=5)
    cara = min(pedir("find_faces", selector="%CYLINDER")["faces"], key=lambda f: f["area"])["id"]
    boceto = pedir("create_sketch", plane=cara, face_point=[0, -23, 30])["sketch"]["id"]
    pedir("draw_rectangle", sketch=boceto, center_x=0, center_y=0, width=20, height=ALTO)
    antes = volumen()
    pedir("extrude", sketch=boceto, distance=3, operation="join", face_shape="flat")
    hueco = 20 * 23 - _debajo(23, 10)                  # entre el plano tangente y la pared del agujero
    assert volumen() - antes == pytest.approx(ALTO * (20 * 3 - hueco), rel=2e-3)
