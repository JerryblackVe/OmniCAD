"""B-2164: con la pared más gruesa que el empalme y empalmes en las verticales y en la base o la tapa, o en la base de un
cilindro, el Vaciado daba error. Volúmenes de Fusion (24/12), ±0,01 %."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r


def _forma(s):
    return next(iter(s.doc.estado_final.cuerpos.values())).forma


def _vaciar(s, caras, espesor, cadena=False):
    r = api.llamar(s, "shell", {"body": "Cuerpo1", "faces": caras, "thickness": espesor, "tangent_chain": cadena})
    assert r["ok"], r
    forma = _forma(s)
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    return geo.volumen_exacto(forma)


def _caja(*empalmes, radio=1):
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    for aristas in empalmes:
        _ok(s, "fillet", body="Cuerpo1", edges=aristas, radius=radio)
    return s


@pytest.mark.parametrize("empalmes,espesor,abierta,cerrada", [
    (("|Z", "<Z"), 2, 7105.46, 8977.46), (("|Z", ">Z"), 2, 7105.46, 8977.46), (("all",), 2, 7076.08, 8948.08),
    (("|Z", "<Z"), 3, 10081.46, 12529.46), (("|Z", ">Z"), 3, 10081.46, 12529.46), (("all",), 3, 10052.08, 12500.08)])
def test_b2164_caja(empalmes, espesor, abierta, cerrada):
    assert _vaciar(_caja(*empalmes), ">Z", espesor) == pytest.approx(abierta, rel=1e-4)
    assert _vaciar(_caja(*empalmes), [], espesor) == pytest.approx(cerrada, rel=1e-4)


@pytest.mark.parametrize("radio,espesor,volumen", [(1, 1.2, 4231.22), (1, 2, 6784.31), (3, 4, 12030.20)])
def test_b2164_cilindro_con_la_base_empalmada(radio, espesor, volumen):
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=20, height=20)
    _ok(s, "fillet", body="Cuerpo1", edges="<Z", radius=radio)
    assert _vaciar(s, ">Z", espesor) == pytest.approx(volumen, rel=1e-4)


@pytest.mark.parametrize("aristas", [">Z", "all"])
def test_b2164_con_cadena_tangente_y_pared_igual_al_radio(aristas):
    """El caso de B-1755 con la pared igual al radio (antes, error): se quita la tapa y avisa que no siguió la cadena."""
    s = _caja(aristas, radio=3)
    antes = geo.volumen_exacto(_forma(s))
    r = api.llamar(s, "shell", {"body": "Cuerpo1", "faces": ">Z", "thickness": 3})
    assert r["ok"], r
    assert "Sin Cadena tangente" in s.doc.resultados[-1].mensaje
    assert antes - geo.volumen_exacto(_forma(s)) == pytest.approx(34 * 24 * 17, rel=1e-4)
