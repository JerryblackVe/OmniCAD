"""B-2510: las aristas curvas que hacen caer el kernel, elegidas a mano (no por regla), también se prueban antes en un
proceso aparte. La caída se simula (ver test_b2596)."""
import pytest

from omnicad.nucleo import aislado, geometria as geo
from omnicad.nucleo import solidos_modificar as sm
from test_b2596_empalme_reglas_caida import _prisma_con_spline, _tapa


def _aristas_tapa(forma):
    return geo._aristas_unicas(_tapa(forma)[0])


@pytest.mark.parametrize("grupo", [
    {"tipo": "constante", "radio": 1}, {"tipo": "variable", "radios": [(0, 1), (1, 1.5)]}], ids=["constante", "variable"])
def test_si_el_kernel_cae_es_un_error_normal(monkeypatch, grupo):
    def cae(*a, **k):
        raise aislado.CaidaNativa("el kernel cayó")
    monkeypatch.setattr(aislado, "correr", cae)
    forma = _prisma_con_spline()
    with pytest.raises(geo.ErrorGeometria, match="El radio no entra: achicalo."):
        sm.empalme(forma, [dict(grupo, aristas=_aristas_tapa(forma))])


def test_a_mano_y_por_regla_pasan_por_la_prueba_y_sale_bien(monkeypatch):
    pedidos, correr = [], aislado.correr
    monkeypatch.setattr(aislado, "correr", lambda t, *a, **k: pedidos.append(t) or correr(t, *a, **k))
    forma = _prisma_con_spline()
    resultado = sm.empalme(forma, [{"aristas": _aristas_tapa(forma), "radio": 1}])
    assert "probar_empalme" in pedidos
    assert geo.es_valida(resultado) and 0 < geo.volumen(resultado) < geo.volumen(forma)
    pedidos.clear()
    sm.empalme_reglas(forma, _tapa(forma), radio=1)
    assert "probar_empalme" in pedidos


def test_rectas_y_circulos_a_mano_no_pagan_la_prueba(monkeypatch):
    def no(*a, **k):
        raise AssertionError("no hacía falta probar")
    monkeypatch.setattr(aislado, "correr", no)
    forma = geo.caja(30, 20, 10)
    assert geo.es_valida(sm.empalme(forma, [{"aristas": _aristas_tapa(forma), "radio": 1}]))
