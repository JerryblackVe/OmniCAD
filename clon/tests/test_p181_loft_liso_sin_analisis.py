"""P-181: la Solevación lisa de 2 perfiles en planos que se cruzan (B-618) orienta la sección auxiliar del final con la
normal de la tapa, sin correr el análisis de autointersecciones (antes, hasta 2 análisis y un loft de más en la previa).
Solo si esa normal es perpendicular a la cuerda los dos sentidos son posibles y decide el análisis, como antes."""
from unittest.mock import patch

from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear_solevacion as sc


def _circulo(centro, normal, radio=10.0):
    arista = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp_Pnt(*centro), gp_Dir(*normal)), radio)).Edge()
    return BRepBuilderAPI_MakeWire(arista).Wire()


def _contar_analisis():
    """Espía el análisis que elige el sentido (`_cruces_de_caras`, solo lo usa la orientación de `_loft_liso`); la
    revisión de costura de B-173 es otra y sigue igual."""
    llamadas = []
    real = sc._cruces_de_caras

    def espia(*a, **k):
        llamadas.append(1)
        return real(*a, **k)
    return llamadas, patch.object(sc, "_cruces_de_caras", side_effect=espia)


def test_p181_codo_sin_analisis_de_autointersecciones():
    """Codo: círculo en XY y otro a 90° corrido; la normal del final fija el sentido. Sale el mismo codo que con el
    camino viejo (análisis de los dos sentidos), sin cruces, y no corre el análisis de autointersecciones para elegir el sentido."""
    perfiles = [_circulo((0, 0, 0), (0, 0, 1)), _circulo((30, 0, 20), (1, 0, 0))]
    llamadas, espia = _contar_analisis()
    with espia:
        codo = sc.solevar(perfiles)
    assert not llamadas
    assert geo.es_valida(codo)
    with patch.object(sc, "_normal_fija_el_final", return_value=False):
        viejo = sc.solevar(perfiles)
    assert abs(geo.volumen_exacto(codo) - geo.volumen_exacto(viejo)) < 1e-6 * geo.volumen_exacto(viejo)
    assert sc._cruces_de_caras(codo) == 0


def test_p181_normal_perpendicular_a_la_cuerda_decide_el_analisis():
    """Si la cuerda está en el plano del final, la normal no fija el sentido: se prueban los dos, como antes."""
    perfiles = [_circulo((0, 0, 0), (0, 0, 1)), _circulo((5, 0, 30), (0, 1, 0))]
    exteriores = [("alambre", w) for w in perfiles]
    assert not sc._normal_fija_el_final(exteriores)
    llamadas, espia = _contar_analisis()
    with espia:
        forma = sc.solevar(perfiles)
    assert llamadas
    assert geo.es_valida(forma) and geo.volumen_exacto(forma) > 0
