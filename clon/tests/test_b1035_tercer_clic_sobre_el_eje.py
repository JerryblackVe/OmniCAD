"""B-1035: Elipse y Rectángulo de 3 puntos: el tercer clic sobre el eje (ancho 0) avisa y se queda en ese paso,
sin tirar los dos clics ya marcados (gemelo de B-1022, las ranuras)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import test_boceto_interaccion as T  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402

app_qt = T.app_qt


@pytest.mark.parametrize("herramienta", ["rectangulo_3p", "elipse"])
def test_b1035_tercer_clic_sobre_el_eje_conserva_los_dos_clics(app_qt, herramienta):
    lz = T._lienzo(app_qt, Boceto())
    mensajes = []
    lz.mensaje.connect(mensajes.append)
    lz.set_herramienta(herramienta)
    T._clic(lz, 0, 0)
    T._clic(lz, 20, 0)
    T._clic(lz, 10, 0)                        # sobre el eje: ancho 0
    QApplication.instance().processEvents()
    assert not lz.b.curvas
    assert [xy for _, xy in lz.clics] == [(0.0, 0.0), (20.0, 0.0)]
    assert mensajes, "tiene que avisar"
    T._clic(lz, 10, 5)                        # un clic bueno completa la figura sin empezar de nuevo
    QApplication.instance().processEvents()
    assert lz.b.curvas and not lz.clics
