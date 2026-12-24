"""B-2163: con la pared igual al radio de un empalme el Vaciado daba error. La cara del empalme desaparece al desfasar:
la esquina interior queda viva, como en Fusion (volúmenes medidos el 24/12)."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def _forma(s):
    return next(iter(s.doc.estado_final.cuerpos.values())).forma


def _caja(radio, *empalmes):
    s = api.Sesion()
    _ok(s, "create_box", length=40, width=30, height=20, anchor="corner")
    for aristas in empalmes:
        _ok(s, "fillet", body="Cuerpo1", edges=aristas, radius=radio)
    return s


def _vaciar(s, caras, espesor, **mas):
    r = api.llamar(s, "shell", {"body": "Cuerpo1", "faces": caras, "thickness": espesor, "tangent_chain": False, **mas})
    assert r["ok"], r
    forma = _forma(s)
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    return geo.volumen_exacto(forma)


@pytest.mark.parametrize("radio,caras,volumen", [
    (2, ">Z", 7083.33), (2, [], 8955.33), (1, ">Z", 3766.83), (1, [], 4830.83), (4, ">Z", 12461.31), (4, [], 15277.31)])
def test_b2163_pared_igual_al_radio(radio, caras, volumen):
    assert _vaciar(_caja(radio, "|Z"), caras, radio) == pytest.approx(volumen, rel=1e-4)


def test_b2163_sobre_un_cuerpo_ya_cortado():
    """Caja con un agujero y las verticales empalmadas: el hueco rodea el agujero (cilindro de radio 5 + 2)."""
    s = _caja(2)
    _ok(s, "create_cylinder", radius=5, height=20, x=20, y=15, operation="cut")
    _ok(s, "fillet", body="Cuerpo1", edges="|Z and not (%CIRCLE)", radius=2)
    antes = geo.volumen_exacto(_forma(s))
    assert _vaciar(s, ">Z", 2) == pytest.approx(antes - (36 * 26 - 3.14159265 * 49) * 18, rel=1e-4)


def test_b2163_si_el_respaldo_falla_queda_como_estaba_y_nombra_el_empalme(monkeypatch):
    def romper(*_a, **_k):
        raise RuntimeError("respaldo roto")
    monkeypatch.setattr(sm, "_suprimir", romper)
    monkeypatch.setattr(sm, "_por_niveles", lambda *_a, **_k: None)     # B-2219: el otro respaldo, que acá sí podría
    s = _caja(2, "|Z")
    antes = geo.volumen_exacto(_forma(s))
    r = api.llamar(s, "shell", {"body": "Cuerpo1", "faces": ">Z", "thickness": 2})
    assert not r["ok"] and "empalme de 2 mm" in r["mensaje"] and "respaldo roto" not in r["mensaje"], r
    assert geo.volumen_exacto(_forma(s)) == pytest.approx(antes, rel=1e-9)


@pytest.mark.parametrize("espesor,caras,volumen", [(1.9, ">Z", 6764.72), (1.9, [], 8566.74), (2.1, ">Z", 7398.17),
                                                   (2.1, [], 9337.82)])
def test_b2163_apenas_por_debajo_y_por_encima_del_radio(espesor, caras, volumen):
    """Los vecinos del caso que fallaba (verticales r2): ya salían y siguen en la medida de Fusion."""
    assert _vaciar(_caja(2, "|Z"), caras, espesor) == pytest.approx(volumen, rel=1e-4)
