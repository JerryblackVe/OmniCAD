"""P-280: el contrato de referencia no depende de un motor ni de Qt."""
import pytest

from omnicad import sdk_enlaces_nativos as enlaces


REF = {"job": "abcdef012345", "output": "informe"}


@pytest.mark.parametrize("puerto", [{"format": "step"}, {"format": "json", "source": "file"},
                                     {"format": "stl", "multiple": True}])
def test_enlace_valido(puerto):
    copia = enlaces.validar(REF, puerto)
    assert copia == REF and copia is not REF
    assert enlaces.es_enlace(REF)


@pytest.mark.parametrize("referencia", [
    {}, {"job": "../afuera", "output": "informe"}, {"job": "ABCDEF012345", "output": "informe"},
    {"job": "abcdef0123456", "output": "informe"}, {"job": True, "output": "informe"},
    {"job": "abcdef012345", "output": "../salida"}, {"job": "abcdef012345", "output": "a/b"},
    {"job": "abcdef012345", "output": "Informe"}, {"job": "abcdef012345", "output": None},
    {"job": "abcdef012345", "output": "a" * 33}, {"job": "abcdef012345"}, {"output": "informe"},
    {**REF, "file": "/otra/ruta"}, [REF],
])
def test_referencia_invalida(referencia):
    with pytest.raises(ValueError, match="Enlace inválido"):
        enlaces.validar(referencia, {})


def test_no_enlaza_parametros():
    with pytest.raises(ValueError, match="parámetros"):
        enlaces.validar(REF, {"source": "parameters"})
    assert not enlaces.es_enlace({"parameters": True})
    assert not enlaces.es_enlace({"file": "tabla.csv"})


def test_cli_y_formato_uno():
    assert enlaces.desde_cli("@job:abcdef012345:informe") == REF
    assert enlaces.desde_cli("@job:abcdef012345:salida")["output"] == "salida"


@pytest.mark.parametrize("texto", ["@job:", "@job:abcdef012345", "@job:abcdef012345:informe:x",
                                  "@job:../afuera:informe", "@job:abcdef012345:", "@file:abcdef012345:informe"])
def test_cli_invalida(texto):
    with pytest.raises(ValueError):
        enlaces.desde_cli(texto)
