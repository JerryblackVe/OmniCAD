"""B-1325 (resto de B-1314): lo que manda el hijo mal armado (`$brep`, `$t`, `pistas` numérico) sale como `ErrorPlugin`, no como
una excepción cruda que las vistas no atrapan."""
import pytest

from omnicad.sdk_proceso import Anfitrion, ErrorPlugin, _error_de


def _host(tmp_path):
    return Anfitrion("x", tmp_path, ())


@pytest.mark.parametrize("valor", [{"$brep": "no-es-base64-ni-forma"}, {"$t": 5}, {"$t": [{"$t": 1}]}, {"$n": ["float64", [2], 7]}])
def test_un_valor_mal_armado_del_hijo_es_error_del_plugin(tmp_path, valor):
    with pytest.raises(ErrorPlugin, match="mal formados"):
        _host(tmp_path)._dec(valor)


@pytest.mark.parametrize("pistas", [5, "texto", {"a": 1}, [1, 2]])
def test_un_error_con_pistas_raras_no_revienta(pistas):
    e = _error_de({"k": "ErrorAPI", "m": "falló", "error_kind": 7, "pistas": pistas})
    assert e.a_dict()["ok"] is False and all(isinstance(p, str) for p in e.pistas)
