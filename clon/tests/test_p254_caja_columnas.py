"""P-254: la caja de una malla se saca por columna (`malla.caja_columnas`), ~15 veces más rápido que `v.min(0)` sobre
(N, 3), y da lo mismo."""
import numpy as np
import pytest

from omnicad.nucleo.malla import Malla, caja_columnas


@pytest.mark.parametrize("dtype, k", [(np.float32, 3), (np.float64, 3), (np.float64, 2)])
def test_p254_caja_columnas_igual_que_min0(dtype, k):
    v = (np.random.default_rng(0).random((5000, k)) * 200 - 100).astype(dtype)
    mn, mx = caja_columnas(v)
    assert np.array_equal(mn, v.min(0)) and np.array_equal(mx, v.max(0))
    assert mn.dtype == dtype and mn.shape == (k,)


def test_p254_caja_de_malla_solo_vertices_usados():
    m = Malla(np.array([[0, 0, 0], [1, 2, 3], [-1, 5, 0], [99, 99, 99]], float), np.array([[0, 1, 2]]))
    assert m.caja() == ((-1.0, 0.0, 0.0), (1.0, 5.0, 3.0))
