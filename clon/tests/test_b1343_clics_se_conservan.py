"""B-1343 (gemelo de B-1022 y B-1035): si el último clic de una figura da error (puntos alineados, tamaño cero), avisa y
conserva los clics ya marcados; con otro clic válido la figura se crea."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.timeline.parametros import TablaParametros  # noqa: E402
from omnicad.ui import editor_boceto  # noqa: E402


@pytest.fixture
def lienzo():
    app = QApplication.instance() or QApplication([])
    lz = editor_boceto.Lienzo(Boceto(), TablaParametros().evaluar, plano=geo.Plano("XZ"))
    lz.resize(800, 600)
    lz.ajustar_grilla = False
    lz.show()
    yield lz
    lz.close()
    lz.deleteLater()
    app.processEvents()


def _clic(lz, x, y):
    p = lz.a_px(x, y)
    QApplication.sendEvent(lz, QMouseEvent(QEvent.MouseMove, p, p, Qt.NoButton, Qt.NoButton, Qt.NoModifier))
    for tipo, botones in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
        QApplication.sendEvent(lz, QMouseEvent(tipo, p, p, Qt.LeftButton, botones, Qt.NoModifier))


# (arco_centro no da error con ningún tercer clic: el fin solo fija el ángulo)
# herramienta, clics buenos hasta el penúltimo, último clic que da error, último clic válido
CASOS = [
    ("arco", [(0, 0), (20, 0)], (10, 0), (10, 8)),                       # tres puntos alineados
    ("circulo_3p", [(0, 0), (20, 0)], (10, 0), (10, 8)),                 # tres puntos alineados
    ("rectangulo", [(0, 0)], (0, 10), (15, 10)),                         # ancho cero
    ("rectangulo_centro", [(0, 0)], (0, 10), (15, 10)),                  # medio ancho cero
    ("poligono_inscrito", [(0, 0)], (0, 0), (12, 0)),                    # radio cero
    ("poligono_circunscrito", [(0, 0)], (0, 0), (12, 0)),                # radio cero
    ("estrella", [(0, 0)], (0, 0), (12, 0)),                             # radio cero
    ("linea_medio", [(0, 0)], (0, 0), (12, 0)),                          # centro y extremo en el mismo punto
    ("poligono_arista", [(0, 0), (0, 0)], (10, 8), None),                # la arista mide cero (no se arregla con otro clic)
]


@pytest.mark.parametrize("herramienta,previos,malo,bueno", CASOS, ids=[c[0] for c in CASOS])
def test_el_ultimo_clic_con_error_no_tira_los_anteriores(lienzo, herramienta, previos, malo, bueno):
    lz = lienzo
    mensajes = []
    lz.mensaje.connect(mensajes.append)
    lz.set_herramienta(herramienta)
    for xy in previos:
        _clic(lz, *xy)
    _clic(lz, *malo)
    assert len(lz.b.curvas) == 0 and mensajes, "el último clic tenía que dar error"
    assert len(lz.clics) == len(previos), (mensajes, lz.clics)
    if bueno is not None:
        _clic(lz, *bueno)
        assert len(lz.b.curvas) >= 1 and lz.clics == []
