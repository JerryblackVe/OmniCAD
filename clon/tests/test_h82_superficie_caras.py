"""H-82 (superficie): Extruir superficie › A objeto › Extender caras / Encadenar caras, como Fusion."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _llamar(sesion, nombre, **args):
    respuesta = api.llamar(sesion, nombre, args)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _pieza():
    """Caja con un chaflán en el borde inferior +X; una línea de x=7 a 9,5 sube hacia la tapa de abajo."""
    sesion = api.Sesion()
    _llamar(sesion, "create_box", length=20, width=20, height=5, z=10, name="Tope")
    _llamar(sesion, "chamfer", edges="|Y and >X and <Z", distance=2)
    _llamar(sesion, "create_sketch", plane="XY", name="P")
    linea = _llamar(sesion, "draw_line", start_x=7, start_y=0, end_x=9.5, end_y=0)["entities"][0]["id"]
    return sesion, linea


def _extruir(sesion, linea, **extra):
    return api.llamar(sesion, "create_surface_extrude", dict(
        profiles={"sketch": "P", "curve": [linea]}, extent="to_object", to="<Z", body="Tope", **extra))


def _ultima(sesion):
    return list(sesion.doc.estado_final.cuerpos.values())[-1].forma


def test_solo_la_cara_no_llega_donde_la_cara_no_cubre():
    sesion, linea = _pieza()
    assert not _extruir(sesion, linea)["ok"]


def test_extender_usa_el_plano_de_la_cara():
    sesion, linea = _pieza()
    assert _extruir(sesion, linea, to_mode="extend")["ok"]
    forma = _ultima(sesion)
    assert geo.area(forma) == pytest.approx(2.5 * 10)   # 2,5 mm de línea × 10 mm de altura
    assert geo.caja_envolvente(forma)[1][2] == pytest.approx(10)
    assert sesion.doc.operaciones[-1].p["hasta_modo"] == "extender"


def test_encadenar_sigue_el_chaflan():
    sesion, linea = _pieza()
    assert _extruir(sesion, linea, to_mode="chain")["ok"]
    forma = _ultima(sesion)
    # De x=7 a 8 llega a z=10; de 8 a 9,5 sube por el chaflán (z = 10 + x - 8).
    assert geo.es_valida(forma)
    assert geo.caja_envolvente(forma)[1][2] == pytest.approx(11.5)
    assert geo.area(forma) == pytest.approx(10 + 15 + 0.5 * 1.5 ** 2)


def test_encadenar_rechaza_un_plano():
    sesion, linea = _pieza()
    assert not api.llamar(sesion, "create_surface_extrude", dict(
        profiles={"sketch": "P", "curve": [linea]}, extent="to_object", to="XY", to_mode="chain"))["ok"]
