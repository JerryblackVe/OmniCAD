"""FL-22: `brep_a_texto` y `forma_de_texto` trabajan en memoria (sin archivo temporal) y el texto no cambia."""
import base64
import tempfile
import zlib

import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import intercambio


def _caja():
    return geo.caja(10, 20, 30)


def test_sin_archivo_temporal(monkeypatch):
    def prohibido(*a, **k):
        raise AssertionError("FL-22: brep_a_texto/forma_de_texto no deben abrir un archivo temporal")
    monkeypatch.setattr(tempfile, "mkstemp", prohibido)
    forma = intercambio.forma_de_texto(intercambio.brep_a_texto(_caja(), 1))
    assert geo.es_valida(forma)
    assert geo.volumen(forma) == pytest.approx(6000.0)


def test_texto_igual_al_de_archivo(tmp_path):
    """Las recetas guardadas y las claves de caché dependen del texto: debe ser el mismo que escribe `escribir_brep`."""
    ruta = tmp_path / "caja.brep"
    intercambio.escribir_brep(_caja(), ruta)
    assert zlib.decompress(base64.b64decode(intercambio.brep_a_texto(_caja()))) == ruta.read_bytes()


def test_texto_roto_da_error_claro():
    with pytest.raises(geo.ErrorGeometria):
        intercambio.forma_de_texto(base64.b64encode(zlib.compress(b"basura")).decode("ascii"))
