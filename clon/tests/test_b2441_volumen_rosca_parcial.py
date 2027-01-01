"""B-2441: la rosca parcial tardaba 11 veces más que la completa: medir su volumen partía los filetes en 1600 trozos."""
import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc


def test_el_volumen_de_una_rosca_parcial_no_parte_los_filetes():
    r = sc.rosca(geo.cilindro(10, 40), clase="auto", longitud=15)
    geo._PARTIDAS.clear()
    geo._INTEGRALES.clear()
    volumen = geo.volumen(r)
    assert not geo._PARTIDAS                          # no se partió (era el 80 % del tiempo de la tarjeta y la API)
    assert volumen == pytest.approx(11664.578935, rel=1e-8)     # lo mismo que partiendo
