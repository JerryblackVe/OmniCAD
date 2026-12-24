"""Boceto sobre la cara curva de la pared en S, vista Posterior: dos clics fuera de la pieza que caen en la misma vertical
de la hoja no dejan un rectángulo de ancho cero en silencio."""
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from test_p609_cara_extrusion import _sesion_con_pared, abrir  # noqa: F401  (`abrir` es la fixture)


def test_rectangulo_de_ancho_cero_fuera_de_la_pieza_avisa_y_no_se_crea(abrir):  # noqa: F811
    v = abrir(_sesion_con_pared())
    v.modo_boceto.cancelar()
    v.visor.vista("atras")
    QTest.qWait(30)
    v.crear_boceto()
    QTest.qWait(30)
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, QPoint(298, v.visor.height() // 2))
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
