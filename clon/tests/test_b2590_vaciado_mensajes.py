"""B-2590: cada falla del Vaciado dice su causa en un renglón."""
import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _mensaje(forma, caras, espesor):
    with pytest.raises(geo.ErrorGeometria) as e:
        sm.vaciado(forma, caras, espesor_interior=espesor)
    return str(e.value)


def test_con_la_mitad_de_la_pieza_no_culpa_a_los_cortes():
    caja = geo.caja(20, 20, 20)
    tapa = [c for c in geo.caras(caja) if geo.caja_envolvente(c)[0][2] > 19.9]
    assert _mensaje(caja, tapa, 10) == "Vaciado: 10 no entra. Usá menos de 10 mm."


def test_la_rosca_modelada_dice_que_hay_que_vaciar_antes(monkeypatch):
    monkeypatch.setattr(sm, "_es_filete", lambda _cara: True)
    assert _mensaje(geo.cilindro(5, 20), [], 1) == "Rosca modelada: vaciá antes de roscar."


def test_hueco_cerrado_que_no_sale_no_habla_de_cortar(monkeypatch):
    def cortar(*_a, **_k):
        raise geo.ErrorGeometria("cortar da un imposible (volumen 1 mm³ fuera de lo posible).")
    caja = geo.caja(20, 20, 20)
    monkeypatch.setattr(sm, "_por_niveles", lambda *_a, **_k: None)
    monkeypatch.setattr(sm, "_por_laminas", lambda *_a: None)
    monkeypatch.setattr(sm, "_sin_lo_fino", lambda *_a, **_k: None)
    monkeypatch.setattr(sm.geo, "booleano", cortar)
    assert _mensaje(caja, [], 1) == "No sale: vaciá antes de agregar detalles."
