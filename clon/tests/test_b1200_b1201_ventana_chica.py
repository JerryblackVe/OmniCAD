# -*- coding: utf-8 -*-
"""B-1200: la tarjeta de Mover no nace sobre la pieza si hay un lado sin taparla. B-1201: con la ventana chica, el botón
que queda de un grupo colapsado abre la lista del grupo y no ejecuta su herramienta."""
import pytest
from PySide6.QtCore import QEvent, QPointF, QSettings, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QToolButton
from omnicad import api
from omnicad.ui.cinta import CORTOS, _PanelMenuGrupo
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 40, "width": 40, "height": 40})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1000, 640)
    v.show()
    for _ in range(5):
        app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def _abrir_mover(v):
    ids = list(v.doc.estado_en(v.doc.marcador).cuerpos)
    p = v.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": ids[0]}}])
    for _ in range(5):
        QApplication.processEvents()
    return p


def _tapa(v, p):
    pts = [v.visor.proyectar(q) for q in p.comando.puntos_a_no_tapar(p.ctx, p.valores)]
    xs, ys = [q.x() for q in pts], [q.y() for q in pts]
    return p.geometry().adjusted(0, 0, 0, 0).intersects(
        type(p.geometry())(int(min(xs)), int(min(ys)), int(max(xs) - min(xs)), int(max(ys) - min(ys))))


def test_b1200_la_tarjeta_sale_de_encima_de_la_pieza(ventana):
    v = ventana
    v.visor.desplazar(250, 0)               # la pieza queda del lado de la tarjeta
    p = _abrir_mover(v)
    assert not _tapa(v, p)
    assert p.x() < v.visor.width() // 2      # nació del lado libre, no a la derecha


def test_b1200_sin_pieza_debajo_queda_a_la_derecha(ventana):
    v = ventana
    v.visor.desplazar(-400, 0)                # la pieza queda a la izquierda
    p = _abrir_mover(v)
    assert p.x() + p.width() >= v.visor.width() - 12


def _clic(boton):
    c = QPointF(boton.rect().center())
    for tipo in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
        QApplication.sendEvent(boton, QMouseEvent(tipo, c, boton.mapToGlobal(c), Qt.LeftButton, Qt.LeftButton if tipo == QEvent.MouseButtonPress else Qt.NoButton, Qt.NoModifier))
        QApplication.processEvents()


def test_b1201_el_boton_de_un_grupo_colapsado_abre_su_lista(ventana, monkeypatch):
    v = ventana
    app = QApplication.instance()
    fuente, grande = app.font(), app.font()
    grande.setPointSizeF(fuente.pointSizeF() * 1.5)     # B-2316: solo en ícono (no entra ni un botón con nombre)
    app.setFont(grande)
    v.resize(760, 640)
    for _ in range(5):
        QApplication.processEvents()
    v.cinta.ajustar_textos()
    pagina = v.cinta.pila.currentWidget()
    colapsados = [b for b in pagina.findChildren(QToolButton, "boton_cinta") if b.property("colapsado") and not b.isHidden()]
    assert colapsados, "a 760 px con letra 150 % algún grupo queda en un solo botón"
    abiertos = []
    monkeypatch.setattr(_PanelMenuGrupo, "mostrar", lambda self, boton: abiertos.append(boton))
    ejecutadas = []
    boton = colapsados[0]
    boton.defaultAction().triggered.connect(lambda *_: ejecutadas.append(1))
    _clic(boton)
    assert len(abiertos) == 1 and not ejecutadas
    app.setFont(fuente)


def test_b1201_un_boton_solo_o_con_la_cinta_ancha_ejecuta_su_herramienta(ventana):
    v = ventana
    v.resize(1900, 900)
    for _ in range(5):
        QApplication.processEvents()
    v.cinta.ajustar_textos()
    pagina = v.cinta.pila.currentWidget()
    assert not [b for b in pagina.findChildren(QToolButton, "boton_cinta") if b.property("colapsado")]


def test_b1200_con_la_ventana_chica_la_tarjeta_mide_300_y_mas_opciones_cerrado(ventana):
    p = _abrir_mover(ventana)
    assert ventana.width() < 1100
    assert p.ancho_panel == 300 and p.width() <= 310
    assert not p.seccion.boton.isChecked()
    visibles = [c for c in p.campos if not c.avanzado and (c.visible_si is None or c.visible_si(p.valores))]
    assert len(visibles) <= 5                       # UX-4: máximo 5 campos a la vista


def test_b1200_con_la_ventana_ancha_la_tarjeta_no_cambia(ventana):
    ventana.resize(1500, 800)
    for _ in range(5):
        QApplication.processEvents()
    p = _abrir_mover(ventana)
    assert p.ancho_panel in (320, 360) and not p.tarjeta_chica


def _titulos(v):
    v.cinta.ajustar_textos()
    return [t for t in v.cinta.pila.currentWidget().findChildren(QToolButton, "titulo_grupo") if t.property("titulo_completo")]


def test_b1200b_ningun_titulo_de_grupo_sale_partido_al_medio(ventana):
    """Con cualquier fuente: lo que se muestra entra en su botón (nunca «CONFI…RAR») y solo queda «▾» si ni la palabra
    corta entra. No depende de qué palabra salga: eso cambia con la fuente."""
    for t in _titulos(ventana):
        _titulo_bien(t)


def _titulo_bien(t):
    completo = t.property("titulo_completo")
    aire = 4 if t.property("apretado") else 14      # el relleno del título según el tema (B-2316: aprieta por los botones)
    entra = lambda texto: t.fontMetrics().horizontalAdvance(texto) + aire <= t.width()  # noqa: E731
    assert t.text() in (completo, CORTOS.get(completo), "▾"), t.text()
    if t.text() == "▾":
        assert not entra(completo) and not (completo in CORTOS and entra(CORTOS[completo])), completo
    else:
        assert entra(t.text()), t.text()


def test_b1200c_cada_alias_corto_es_mas_corto_que_su_titulo():
    assert CORTOS and all(len(c) < len(k) for k, c in CORTOS.items())


def test_b1200b_con_letra_150_los_titulos_tampoco_se_parten(ventana):
    app = QApplication.instance()
    fuente = app.font()
    try:
        grande = app.font()
        grande.setPointSizeF(fuente.pointSizeF() * 1.5)
        app.setFont(grande)
        for _ in range(5):
            QApplication.processEvents()
        for t in _titulos(ventana):
            _titulo_bien(t)
    finally:
        app.setFont(fuente)
