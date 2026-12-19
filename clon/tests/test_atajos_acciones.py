# -*- coding: utf-8 -*-
"""Atajos de las acciones de la ventana (B-104): la ayuda no puede quedar en el lugar del atajo."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402


@pytest.fixture(scope="module")
def ventana(tmp_path_factory):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    carpeta = tmp_path_factory.mktemp("atajos")
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(carpeta / "preferencias.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    QTest.qWait(1)


def test_recuperar_documentos_sin_atajo_y_con_su_ayuda(ventana):
    a = ventana.acciones["recuperados"]
    assert a.shortcut().isEmpty()
    assert "Documentos recuperados" in a.property("ayuda")
    assert "Abre «Documentos recuperados»" in a.toolTip()


def test_ninguna_accion_tiene_un_texto_de_ayuda_como_atajo(ventana):
    raros = {c: a.shortcut().toString() for c, a in ventana.acciones.items()
             if len(a.shortcut().toString()) > 25}
    assert raros == {}


def test_los_ocultos_de_fabrica_no_se_ofrecen_ni_chocan_con_nadie():
    """B-1332 (N2): `efectivos` aceptaba los 4 atajos de lo oculto y la página decía «ya la usa» sin fila para cambiarlo."""
    from omnicad.api import atajos as at
    from omnicad.api.cinta_personal import OCULTOS_DE_FABRICA
    efectivo = at.efectivos({"patron_ruta": "Ctrl+Alt+Q", "extruir": "Ctrl+Alt+Q"})
    assert not set(efectivo) & OCULTOS_DE_FABRICA and efectivo["extruir"] == "Ctrl+Alt+Q"
    assert not at.choques(efectivo)
