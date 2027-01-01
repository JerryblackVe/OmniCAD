# -*- coding: utf-8 -*-
"""P-456: con el desplazamiento incremental prendido, Mover/copiar muestra «Salto 5 mm · 15°» junto a la tríada."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from omnicad import api
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def test_etiqueta_de_saltos_segun_incremental(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid = next(iter(ventana.doc.estado_en(ventana.doc.marcador).cuerpos))
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    g = p.manipuladores
    cfg = ventana.visor.config
    cfg.incremental, cfg.incrementos = False, (5.0, 15.0)
    g.redibujar()
    assert g._saltos.text() == "Salto 1 mm · 15° · Ctrl: fino"      # P-707: Mover salta aunque el general esté apagado
    cfg.incremental = True
    g.actualizar()
    g.redibujar()
    assert g._saltos is not None and not g._saltos.isHidden()
    assert g._saltos.text() == "Salto 5 mm · 15° · Ctrl: fino"
    assert g._saltos.toolTip()
