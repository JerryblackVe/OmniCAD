"""B-1365: se sospechó que `MallaDeCampo` rechazaba, desde ~170 000 triángulos sin vértices compartidos, una malla que cabe en su tope
de 300 000 triángulos (se creía que el tope de vértices de fantasmas y siluetas, 300 000, contaba los vértices repetidos). No se
reproduce: ese tope es de `Fantasma` y `Silueta`; la malla de campo se cuenta en triángulos. Este test lo deja fijo."""
import numpy as np

from omnicad import sdk_vista


def _malla(n):
    v = np.random.default_rng(0).random((3 * n, 3))         # sin vértices compartidos: 3 por triángulo
    return sdk_vista.MallaDeCampo(v.tolist(), np.arange(3 * n).reshape(n, 3).tolist(), np.zeros(3 * n).tolist())


def test_una_malla_de_campo_sin_vertices_compartidos_cabe_hasta_su_tope_de_triangulos():
    for n in (170_000, sdk_vista.TOPE_TRIANGULOS_CAMPO):
        assert sdk_vista.validar((_malla(n),)), n


def test_un_triangulo_de_mas_se_rechaza_con_el_tope_de_triangulos():
    try:
        sdk_vista.validar((_malla(sdk_vista.TOPE_TRIANGULOS_CAMPO + 1),))
    except ValueError as e:
        assert "triángulos" in str(e)
    else:
        raise AssertionError("debía rechazarla")
