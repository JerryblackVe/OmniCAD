"""B-1755: con las aristas de arriba empalmadas, «Cadena tangente» (prendida por defecto) lleva el vaciado de la tapa a
9 de las 10 caras y el kernel fallaba culpando al espesor. Ahora se quita solo la tapa y se avisa."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _caja(aristas):
    sesion = api.Sesion()
    for nombre, args in (("create_box", {"length": 40, "width": 30, "height": 20}),
                         ("fillet", {"body": "Cuerpo1", "edges": aristas, "radius": 3})):
        assert api.llamar(sesion, nombre, args)["ok"], nombre
    return sesion


def _volumen(sesion):
    forma = next(iter(sesion.doc.estado_final.cuerpos.values())).forma
    assert geo.es_valida(forma)
    return geo.volumen(forma)


@pytest.mark.parametrize("aristas", [">Z", "all"])
def test_b1755_la_cadena_que_se_lleva_el_cuerpo_no_se_aplica(aristas):
    sesion = _caja(aristas)
    antes = _volumen(sesion)
    pedido = {"body": "Cuerpo1", "faces": ">Z", "thickness": 2}
    r = api.llamar(sesion, "shell", pedido)
    assert r["ok"] and "Sin Cadena tangente" in str(r), r
    con_cadena = _volumen(sesion)
    assert 0 < con_cadena < antes
    assert api.llamar(sesion, "undo", {})["ok"]
    r = api.llamar(sesion, "shell", pedido | {"tangent_chain": False})
    assert r["ok"] and "Sin Cadena tangente" not in str(r), r
    assert _volumen(sesion) == pytest.approx(con_cadena)


def test_b1755_si_tampoco_sale_sin_cadena_queda_como_estaba():
    sesion = _caja(">Z")
    antes = _volumen(sesion)
    r = api.llamar(sesion, "shell", {"body": "Cuerpo1", "faces": ">Z", "thickness": 100})
    assert not r["ok"] and "Sin Cadena tangente" not in str(r), r
    assert _volumen(sesion) == antes
