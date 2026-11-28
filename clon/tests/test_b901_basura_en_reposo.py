# -*- coding: utf-8 -*-
"""B-901: la recolección completa de basura se hace con la ventana quieta y lo que sobrevive queda congelado, para que
las automáticas no traben la ventana ~80 ms en medio de un cambio con un documento grande."""
import gc
import weakref

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad.timeline.documento import Documento
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    yield v
    v.close()
    v.deleteLater()
    app.processEvents()
    gc.unfreeze()


class _Nodo:
    pass


def test_b901_en_reposo_junta_lo_congelado_y_vuelve_a_congelar(ventana):
    ventana._actualizar()
    assert ventana._t_basura.isActive()                  # cada cambio deja la recolección para cuando quede quieta
    a, b = _Nodo(), _Nodo()
    a.otro, b.otro = b, a                                # un ciclo: solo lo junta el recolector, no el conteo de referencias
    vivo = weakref.ref(a)
    gc.freeze()                                          # quedó congelado en un reposo anterior
    del a, b
    ventana._juntar_basura()
    assert vivo() is None                                # lo congelado que ya es basura se junta: no se acumula
    assert gc.get_freeze_count() > 0
