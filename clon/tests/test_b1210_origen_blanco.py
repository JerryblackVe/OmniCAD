"""B-1210: el punto del origen del boceto no cambia de color. Un clic lo crea como punto «proyectado» (referencia) y
antes quedaba violeta para siempre (el violeta es de la geometría proyectada); Fusion no lo cambia."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.timeline.parametros import TablaParametros  # noqa: E402
from omnicad.ui import editor_boceto  # noqa: E402


def _clic(lz, pos):
    for tipo, metodo in ((QEvent.MouseButtonPress, lz.mousePressEvent), (QEvent.MouseButtonRelease, lz.mouseReleaseEvent)):
        botones = Qt.LeftButton if tipo == QEvent.MouseButtonPress else Qt.NoButton
        metodo(QMouseEvent(tipo, pos, lz.mapToGlobal(pos), Qt.LeftButton, botones, Qt.NoModifier))


def _color_origen(lz):
    o = lz.a_px(0, 0)
    return lz.grab().toImage().pixelColor(round(o.x()), round(o.y())).rgb() & 0xFFFFFF


def test_el_origen_no_se_pone_violeta_al_tocarlo():
    QApplication.instance() or QApplication([])
    lz = editor_boceto.Lienzo(Boceto(), TablaParametros().evaluar)
    lz.resize(500, 400)
    lz.set_herramienta("seleccionar")
    o = lz.a_px(0, 0)
    violeta = editor_boceto.VIOLETA.rgb() & 0xFFFFFF
    for _ in range(2):                                        # clic, Esc, otro clic, Esc
        _clic(lz, o)
        assert Boceto.ORIGEN in lz.b.puntos
        lz.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        assert not lz.seleccion
        assert _color_origen(lz) != violeta                   # antes: #aa5ae6
    lz.set_herramienta("linea")                               # y al cambiar de herramienta
    assert _color_origen(lz) != violeta
    quieto = 0xF5F5F5 if lz._oscuro() else 0x141414           # el color de lo ya determinado
    assert _color_origen(lz) == quieto
    lz.mostrar["proyectadas"] = False                         # con las proyectadas apagadas el origen sigue a la vista
    assert _color_origen(lz) == quieto
