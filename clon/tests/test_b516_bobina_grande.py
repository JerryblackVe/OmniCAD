"""B-516: una Bobina grande con sección chica (Ø1000, sección 3) colgaba la app minutos en el chequeo de volumen."""
import math
import time

import pytest

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc


def test_bobina_grande_con_seccion_chica_responde_rapido():
    t = time.perf_counter()
    forma = sc.bobina((0, 0, 0), (0, 0, 1), diametro=200, revoluciones=5, altura=30, tamano_seccion=3)
    assert time.perf_counter() - t < 2      # antes 3,9 s con Ø200; Ø1000, más de 45 s
    largo = 5 * math.hypot(2 * math.pi * 100, 6)
    assert geo.volumen_exacto(forma) == pytest.approx(math.pi * 1.5 ** 2 * largo, rel=1e-3)


def test_bobina_dada_vuelta_sigue_dando_error():
    # B-391: altura 1e6 con 30° da el sólido dado vuelta (volumen negativo)
    with pytest.raises(geo.ErrorGeometria):
        sc.bobina((0, 0, 0), (0, 0, 1), diametro=20, revoluciones=5, altura=1e6, angulo=30, tamano_seccion=3)
