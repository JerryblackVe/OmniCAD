"""Boceto sobre la cara curva de la pared en S, vista Posterior: dos clics fuera de la pieza que caen en la misma vertical
de la hoja no dejan un rectángulo de ancho cero en silencio. Y `map_to_face` después de extruir desde ese boceto."""
import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from test_p609_cara_extrusion import _ok, _pared_con_rectangulo, _sesion_con_pared, abrir  # noqa: F401  (`abrir` es la fixture)


def test_rectangulo_de_ancho_cero_fuera_de_la_pieza_avisa_y_no_se_crea(abrir):  # noqa: F811
    v = abrir(_sesion_con_pared())
    v.modo_boceto.cancelar()
    v.visor.vista("atras")
    QTest.qWait(30)
    v.crear_boceto()
    QTest.qWait(30)
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, QPoint(310, v.visor.height() // 2))    # la pared empieza en 294 (Linux) o 300 (Windows)
    lz = v.modo_boceto.lienzo
    assert v.modo_boceto.activo and lz.mapa is not None
    lz.ajustar_grilla = False
    avisos = []
    lz.mensaje.connect(avisos.append)
    lz.set_herramienta("rectangulo")
    for px in (QPoint(1168, lz.height() // 2 - 60), QPoint(1168, lz.height() // 2 + 40)):
        QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, px)
    assert not lz.b.curvas and any("lado cero" in m for m in avisos), avisos
    assert len(lz.clics) == 1                           # queda la primera esquina: se vuelve a probar la opuesta


@pytest.mark.parametrize("cara", [0, 1])
def test_map_to_face_y_get_sketch_andan_tras_unir_40_sobre_la_cara_del_boceto(cara):
    """La unión deja la cara tan cambiada que ya no se reconoce; el boceto sigue teniendo su mapa."""
    s, boceto = _pared_con_rectangulo(cara, "adentro", 20, 10)
    hoja = [[20, 0], [15, 5], [25, -5]]
    antes = _ok(s, "map_to_face", sketch=boceto, points=hoja)["points"]
    envuelto = _ok(s, "get_sketch", sketch=boceto)["wrapped"]
    _ok(s, "extrude", sketch=boceto, distance=40, operation="join")
    assert _ok(s, "map_to_face", sketch=boceto, points=hoja)["points"] == antes
    assert np.allclose(_ok(s, "map_to_face", sketch=boceto, points=antes, direction="to_sheet")["points"], hoja, atol=1e-5)
    assert _ok(s, "get_sketch", sketch=boceto)["wrapped"] == envuelto
