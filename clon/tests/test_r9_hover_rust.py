"""R9 (P-10b-f): la curva bajo el cursor con Rust (`omnicad._rs.segmentos_cercanos`) y los segmentos en píxeles
guardados por vista. Las dos vías (Rust y numpy) eligen lo mismo, y la caché sigue al zoom y al paneo."""
import random

import numpy as np
import pytest
from PySide6.QtCore import QPointF

from omnicad import nativo
from omnicad.ui.editor_boceto_base import _segmentos_cercanos
from tests.test_rsx3_hover_boceto import _a_mano, _lienzo


@pytest.mark.parametrize("rust", [True, False], ids=["rust", "numpy"])
def test_segmentos_cercanos_iguales_en_las_dos_vias(rust, monkeypatch):
    if rust and not hasattr(nativo.disponible(), "segmentos_cercanos"):
        pytest.skip("omnicad._rs sin segmentos_cercanos (módulo sin compilar o viejo)")
    rnd = np.random.default_rng(4)
    s = np.ascontiguousarray(rnd.uniform(0, 300, size=(5000, 4)))
    s[::50, 2:] = s[::50, :2]                       # segmentos de largo 0
    monkeypatch.setenv("OMNICAD_SIN_RUST", "0" if rust else "1")
    for x, y in rnd.uniform(0, 300, size=(40, 2)):
        i, d = _segmentos_cercanos(s, x, y, 6.0)
        ax, ay, bx, by = s.T
        L2 = np.maximum((bx - ax) ** 2 + (by - ay) ** 2, 1e-18)
        t = np.clip(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / L2, 0.0, 1.0)
        todos = np.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay))
        esperado = sorted((v, k) for k, v in enumerate(todos) if v < 6.0)
        assert list(i) == [k for _, k in esperado] and list(d) == [v for v, _ in esperado]


@pytest.mark.parametrize("rust", ["0", "1"], ids=["rust", "numpy"])
def test_el_hover_sigue_al_zoom_y_al_paneo(rust, monkeypatch):
    """Con los segmentos en píxeles guardados, cambiar la vista no deja la curva vieja bajo el cursor."""
    monkeypatch.setenv("OMNICAD_SIN_RUST", rust)
    lz = _lienzo(300)
    rnd = random.Random(8)
    for _ in range(3):
        for _ in range(40):
            pos = QPointF(rnd.uniform(0, 1200), rnd.uniform(0, 800))
            assert lz._curva_cercana(pos) == _a_mano(lz, pos)
        lz.escala *= 1.7
        lz.centro = (lz.centro[0] + 13.0, lz.centro[1] - 7.0)
