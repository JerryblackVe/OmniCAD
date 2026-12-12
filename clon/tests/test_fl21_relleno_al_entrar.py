# -*- coding: utf-8 -*-
"""FL-21: al entrar a un boceto, el primer relleno azul llega a los ~60 ms, sin la espera larga (3× el costo del
último relleno) que dejó un boceto pesado anterior para no trabar su arrastre."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad.nucleo import geometria as g
from omnicad.restricciones import Boceto

PLANO = g.Plano("XY")


@pytest.fixture(scope="module")
def app_qt():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ventana(app_qt, tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtTest import QTest
    from omnicad.timeline.documento import Documento
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat)))
    v.resize(1200, 800)
    v.show()
    QTest.qWait(1)
    v.set_documento(Documento())
    yield v
    if v.modo_boceto.activo:
        v.modo_boceto.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app_qt.processEvents()


def test_entrar_tras_un_boceto_pesado_rellena_sin_la_espera_larga(ventana):
    t = ventana.modo_boceto._t_perfiles
    t.setInterval(3000)                       # lo que deja un relleno de ~1 s (GRANDE)
    b = Boceto()
    b.agregar_circulo((0, 0), 5)
    ventana.modo_boceto.iniciar(b, PLANO, {"op": None, "plano": "XY", "marco": PLANO.marco()})
    # Qt agranda un temporizador grueso hasta un 5 % (60 → 62 ms en el runner de Linux): lo que importa es que quedó en
    # 60 ms y no en los 3000 que dejó el boceto pesado.
    assert t.isActive() and t.interval() == 60 and t.remainingTime() <= 60 * 1.05 + 1
