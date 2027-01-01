"""B-2481: en el empalme de reglas, una sola arista donde el radio no entra hacía fallar todo sin decir cuál. Ahora se
saltea esa arista y el aviso dice dónde está."""
import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _escalon():
    """Bloque de 20×20×10 con un rebaje de 0,5 mm de alto: el borde de arriba contra el rebaje no admite 2 mm."""
    f = geo.booleano(geo.caja(20, 20, 10), geo.caja(5, 20, 0.5, origen=(15, 0, 9.5)), "cortar")
    tapa = [c for c in geo.caras(f)
            if abs(sm._punto_normal(c)[0][2] - 10) < 1e-6 and abs(sm._punto_normal(c)[1][2] - 1) < 1e-6]
    return f, tapa


def test_la_arista_que_no_entra_se_saltea_y_se_nombra():
    f, tapa = _escalon()
    avisos = []
    r = sm.empalme_reglas(f, tapa, radio=2.0, avisos=avisos)
    assert geo.es_valida(r) and len(geo.solidos(r)) == 1
    # quedan los dos lados de 15 mm y el de 20 mm del fondo: r²(1 − π/4) por mm, menos las esquinas
    assert geo.volumen(f) - geo.volumen(r) == pytest.approx(50 * 4 * (1 - 3.14159265 / 4), rel=0.06)
    assert len(avisos) == 1 and "1 arista" in avisos[0] and "x 15, y 10, z 10" in avisos[0]


def test_sin_lista_de_avisos_o_si_no_entra_ninguna_sigue_fallando():
    f, tapa = _escalon()
    with pytest.raises(geo.ErrorGeometria):
        sm.empalme_reglas(f, tapa, radio=2.0)                   # nadie podría enterarse del salteo
    with pytest.raises(geo.ErrorGeometria):
        sm.empalme_reglas(f, tapa, radio=40.0, avisos=[])
