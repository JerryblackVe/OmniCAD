# -*- coding: utf-8 -*-
"""F6 y F4 de la auditoría de Mover: sin lugar, la tarjeta pliega el dibujo con la frase y deja a la vista lo principal;
con lugar queda como siempre."""
import pytest
from PySide6.QtCore import QPoint, QRect, QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from omnicad import api
from omnicad.ui import temas
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def abrir(tmp_path):
    app = QApplication.instance() or QApplication([])
    hechas = []

    def _abrir(pct, ancho, alto):
        s = api.Sesion()
        assert api.llamar(s, "create_box", {"length": 20, "width": 30, "height": 10})["ok"]
        prefs = Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat))
        prefs["interfaz/tamano_pct"] = pct
        v = VentanaPrincipal(s.doc, prefs=prefs)
        hechas.append(v)
        v.resize(ancho, alto)
        v.show()
        QTest.qWait(200)
        v.area.posicion_panel = (4, 4)          # la tarjeta movida por la persona no baja sobre los botones de vista
        v.seleccionar_cuerpos([next(iter(s.doc.estado_final.cuerpos))])
        p = v.ejecutar_comando(CATALOGO["mover_copiar"]())
        QTest.qWait(500)
        return p
    yield _abrir
    for v in hechas:
        v.doc.modificado = False
        v.close()
    temas.activar_tipografia()
    app.processEvents()


def _entero(panel, w):
    vista = panel.desplazador.viewport()
    return vista.rect().contains(QRect(w.mapTo(vista, QPoint(0, 0)), w.size()))


def test_letra_al_150_en_ventana_chica_se_ve_lo_principal(abrir):
    p = abrir(150, 1366, 720)
    assert p.banner_simple.isHidden()
    for clave in ("objeto", "cuerpos", "tipo"):
        assert _entero(p, p.widgets[clave]), clave
    et = p.etiquetas["tipo"]
    assert et.width() >= et.fontMetrics().horizontalAdvance("desplazamiento")


def test_con_lugar_la_tarjeta_queda_como_siempre(abrir):
    p = abrir(100, 1920, 1032)
    assert p.banner_simple.isVisible()


def test_al_arrastrar_el_resumen_de_mas_opciones_sale_entero(abrir):
    p = abrir(100, 1366, 640)
    p.set_valor("dx", "19")
    QTest.qWait(500)
    assert p.seccion.resumen.isVisible() and _entero(p, p.seccion.resumen)
    assert p.banner_simple.isHidden()
    v = p.ctx.ventana
    ancho = p.width()
    v.resize(1366, 900)                          # vuelve el lugar: vuelven la frase y el ancho de siempre
    QTest.qWait(500)
    assert p.banner_simple.isVisible() and abs(p.width() - ancho) <= 2
