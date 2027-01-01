# -*- coding: utf-8 -*-
"""P-460: al soltar un asa de Mover/copiar, un renglón avisa si lo movido choca con otro cuerpo (nunca durante el arrastre)."""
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
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10, "x": 30})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def _soltar(p, dx):
    g = p.manipuladores
    g._arrastre = {"m": g.manips[0], "sub": None, "estado": None, "claves": {"dx"}, "antes": dict(p.valores)}
    g.escribir({"dx": dx})
    p._t_previa.stop()
    p._calcular_previa_ahora(en_ventana=True)       # como si venciera el reloj antes de soltar
    assert "Choca" not in p.mensaje.text()          # con el asa agarrada no se avisa
    g.soltar()
    p._t_previa.stop()
    p._calcular_previa(en_ventana=True)             # al soltar va la forma exacta, y con ella el aviso


def test_aviso_de_choque_solo_al_soltar(ventana):
    ids = list(ventana.doc.estado_en(ventana.doc.marcador).cuerpos)
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": ids[0]}}])
    _soltar(p, 5.0)                                   # 5 mm: los cubos siguen separados
    assert "Choca" not in p.mensaje.text()
    _soltar(p, 25.0)                                  # 25 mm: pisa al otro cubo
    assert p.mensaje.text().startswith("Choca con ")
    assert not p._choque_pendiente


def test_aviso_en_la_primera_soltada_con_la_previa_en_camino(ventana):
    """B-2582: al soltar la previa de lo soltado todavía no se calculó; el aviso sale con ella, no se pierde."""
    ids = list(ventana.doc.estado_en(ventana.doc.marcador).cuerpos)
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": ids[0]}}])
    p._t_previa.stop()
    p._calcular_previa_ahora(en_ventana=True)          # la previa de antes de arrastrar: sin choque
    g = p.manipuladores
    g._arrastre = {"m": g.manips[0], "sub": None, "estado": None, "claves": {"dx"}, "antes": dict(p.valores)}
    g.escribir({"dx": 25.0})
    assert p._t_previa.isActive()
    g.soltar()
    p._t_previa.stop()
    p._calcular_previa(en_ventana=True)
    assert p.mensaje.text().startswith("Choca con ")
