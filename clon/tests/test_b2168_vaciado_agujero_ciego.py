"""B-2168 (hacia adentro): con un agujero ciego y quitando la cara de su boca, «Agudo» salía redondeado sin aviso.
El fondo del hueco alrededor del agujero queda vivo, como en Fusion (volúmenes del 24/12). Lo guardado no cambia solo:
avisa."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r


def _pieza(herramienta, **medidas):
    """Caja 40 × 30 × 20 con un agujero ciego de 10 de hondo en la cara de arriba."""
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    _ok(s, herramienta, height=10, z=10, operation="cut", **medidas)
    return s


def _redondo():
    return _pieza("create_cylinder", radius=5, x=20, y=15)


def _cuadrado():
    return _pieza("create_box", length=10, width=10, x=15, y=10, anchor="corner")


def _escariado():
    """Agujero ciego r3 con un escariado r6 de 4 de hondo."""
    s = _pieza("create_cylinder", radius=3, x=20, y=15)
    _ok(s, "create_cylinder", radius=6, height=4, x=20, y=15, z=16, operation="cut")
    return s


def _con_isla():
    """Bolsillo 20 × 14 × 10 con un perno r3 en el medio, a ras de la cara de arriba."""
    s = _pieza("create_box", length=20, width=14, x=10, y=8, anchor="corner")
    _ok(s, "create_cylinder", radius=3, height=10, x=20, y=15, z=10, operation="join")
    return s


def _boca(s):
    """La cara de arriba con el agujero (no la tapa de la isla, que está a la misma altura)."""
    r = api.llamar(s, "find_faces", {"body": "Cuerpo1", "selector": ">Z"})
    assert r["ok"], r
    return [max(r["result"]["faces"], key=lambda c: c["area"])["id"]]


def _volumen(s):
    formas = [c.forma for c in s.doc.estado_final.cuerpos.values()]
    assert all(map(geo.es_valida, formas))
    return sum(map(geo.volumen_exacto, formas))


@pytest.mark.parametrize("pieza,espesor,volumen", [
    (_redondo, 1, 4242.7), (_redondo, 2, 8213.86), (_cuadrado, 2, 8504.0),
    # cuenta propia: el hueco de la caja menos el agujero agrandado (y, en la isla, menos la pared bajo su tapa)
    (_escariado, 1.5, 6250.1), (_con_isla, 1.5, 7427.06)])
def test_b2168_el_fondo_queda_vivo(pieza, espesor, volumen):
    s = pieza()
    _ok(s, "shell", body="Cuerpo1", faces=_boca(s), thickness=espesor)
    assert _volumen(s) == pytest.approx(volumen, rel=1e-4)


@pytest.mark.parametrize("pieza,antes", [(_redondo, 8178.51), (_cuadrado, 8420.08)])
def test_b2168_lo_guardado_sigue_redondeado_y_avisa(pieza, antes):
    s = pieza()
    _ok(s, "shell", body="Cuerpo1", faces=_boca(s), thickness=2)
    s.doc.operaciones[-1].p["version_vaciado"] = 2
    _ok(s, "recompute_all")
    assert _volumen(s) == pytest.approx(antes, rel=1e-4)
    assert "Adentro redondeado: editá el paso." in s.doc.resultados[-1].mensaje
