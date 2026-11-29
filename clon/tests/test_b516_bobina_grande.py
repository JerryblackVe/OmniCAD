"""B-516: una Bobina grande con sección chica (Ø1000, sección 3) colgaba la app minutos en el chequeo de volumen."""
import math
import time

import numpy as np
import pytest

from omnicad import api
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


@pytest.mark.parametrize("herramienta", ["create_coil", "create_surface_coil"])
def test_bobina_1000_api_y_visor_sin_costuras_nuevas(herramienta):
    from omnicad.ui.visor3d import teselar_cuerpo

    sesion = api.Sesion()
    t = time.perf_counter()
    respuesta = api.llamar(sesion, herramienta, {"diameter": 1000})
    assert time.perf_counter() - t < 15
    assert respuesta["ok"], respuesta
    cuerpo, = respuesta["result"]["bodies_created"]
    forma = sesion.cuerpo(cuerpo["id"]).forma
    assert geo.es_valida(forma)
    if herramienta == "create_coil":
        # Valor medido antes de dividir la copia, no el volumen aproximado de sus triángulos.
        assert cuerpo["volume"] == pytest.approx(111033.0475, rel=1e-7)
        assert geo.volumen_exacto(forma, 1e-6) == pytest.approx(cuerpo["volume"], rel=1e-7)
    else:
        assert cuerpo["volume"] is None

    t = time.perf_counter()
    vertices, normales = teselar_cuerpo(forma, 0.05)
    assert time.perf_counter() - t < 20
    assert len(vertices) > 0
    assert vertices.shape == normales.shape
    assert np.isfinite(normales).all()
    caras = geo.caras(forma)
    assert len(caras) == 3
    assert len(geo._aristas_unicas(forma)) == 3
    malladas = geo.teselar_por_cara(forma, 0.05)
    assert [c.IsSame(m) for c, (m, _) in zip(caras, malladas, strict=True)] == [True] * 3
    assert sum(tris.size for _, tris in malladas) == vertices.size
