"""B-2447: sobre una rosca las aristas se veían cortadas: sus cuerdas pasaban por debajo de las caras dibujadas."""
import numpy as np

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo.render_cpu import deflexion_automatica


def _desvio(forma, finas):
    """Lo más que se aparta una cuerda dibujada de su arista, en las curvas libres."""
    peor = 0.0
    for poli in geo.polilineas_aristas(forma, finas=finas):
        radio = np.hypot(poli[:, 0], poli[:, 1])
        medio = (poli[:-1] + poli[1:]) / 2
        # en una hélice (radio constante) la cuerda se hunde hacia el eje
        hundido = (radio[:-1] - np.hypot(medio[:, 0], medio[:, 1]))[np.abs(np.diff(radio)) < 1e-4]
        peor = max(peor, float(hundido.max(initial=0)))
    return peor


def test_las_cuerdas_de_la_rosca_quedan_mas_pegadas_que_la_malla():
    rosca = sc.rosca(geo.cilindro(30, 50), designacion="Tr60x9")
    assert _desvio(rosca, False) > deflexion_automatica(rosca)              # así se cortaban
    assert _desvio(rosca, True) < deflexion_automatica(rosca) / 2


def test_una_caja_y_un_cilindro_se_dibujan_igual_que_antes():
    for forma in (geo.caja(10, 10, 10), geo.cilindro(30, 50)):
        assert [len(p) for p in geo.polilineas_aristas(forma)] == [len(p) for p in geo.polilineas_aristas(forma, finas=True)]
