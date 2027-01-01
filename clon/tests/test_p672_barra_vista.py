# -*- coding: utf-8 -*-
"""P-672: la barra de vista de 7 botones (muestra aprobada), sus tres tarjetas, el cartel, y B-2531 y B-2532."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect, QSettings, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QToolButton


@pytest.fixture
def ventana(tmp_path):
    QApplication.instance() or QApplication([])
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1600, 950)
    v.show()
    QTest.qWait(60)
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    QTest.qWait(10)


def _boton(barra, texto):
    return next(b for b in barra._botones if b.text() == texto)


def _clic(widget):
    QTest.mouseClick(widget, Qt.LeftButton)
    QApplication.processEvents()


def _abrir(barra, clave):
    menu = barra.menus[clave]
    menu.aboutToShow.emit()
    menu.popup(barra.mapToGlobal(QPoint(0, -400)))
    QTest.qWait(10)
    return menu


def _marcar(menu, texto):
    casilla = next(c for c in menu.findChildren(QCheckBox) if c.text() == texto)
    QTest.mouseClick(casilla, Qt.LeftButton, pos=QPoint(8, casilla.height() // 2))
    QApplication.processEvents()


def _opcion(menu, texto):
    _clic(next(b for b in menu.findChildren(QToolButton) if b.text() == texto))


def test_siete_botones_con_nombre(ventana):
    barra = ventana.barra_nav
    assert [b.text() for b in barra._botones] == ["Girar", "Mover", "Zoom", "Ver todo", "Aspecto", "Rejilla", "Más"]
    for b in barra._botones:
        assert b.isVisible() and b.toolButtonStyle() == Qt.ToolButtonTextUnderIcon and not b.icon().isNull()
        assert b.toolTip().startswith("<b>")


def test_cada_modo_muestra_el_cartel_y_esc_sale(ventana):
    barra, visor = ventana.barra_nav, ventana.visor
    for texto, modo, cartel in (("Girar", "orbita", "girar"), ("Mover", "encuadre", "mover"), ("Zoom", "zoom", "acercar")):
        _clic(_boton(barra, texto))
        assert visor.modo == modo and _boton(barra, texto).isChecked()
        assert barra.cartel.isVisible() and cartel in barra.cartel.texto.text()
        area = ventana.area
        assert area.rect().contains(barra.cartel.geometry()) and not barra.cartel.geometry().intersects(barra.geometry())
        QTest.keyClick(visor, Qt.Key_Escape)
        assert visor.modo is None and not _boton(barra, texto).isChecked() and not barra.cartel.isVisible()


def test_ver_todo_encuadra_y_f6_sigue(ventana):
    visor = ventana.visor
    visor.distancia *= 7
    lejos = visor.distancia
    _clic(_boton(ventana.barra_nav, "Ver todo"))
    assert visor.distancia < lejos
    assert "F6" in ventana.barra_nav.ver_todo.toolTip()


def test_tarjeta_aspecto(ventana):
    barra, c = ventana.barra_nav, ventana.visor.config
    menu = _abrir(barra, "visualizacion")
    for texto, estilo in (("Sólida", "sombreado"), ("Transparente", "alambrico_ocultas"), ("Con bordes", "sombreado_aristas")):
        _opcion(menu, texto)
        _opcion(menu, texto)                                  # un segundo clic no la desmarca
        assert c.estilo_visual == ventana.prefs["vista/estilo_visual"] == estilo
        assert barra.estilos[estilo].isChecked()
    for texto, entorno in (("Suave", "luz_suave"), ("Cálida", "luz_calida"), ("Fría", "luz_fria"),
                           ("Brillos", "brillos_marcados"), ("Normal", "tema")):
        _opcion(menu, texto)
        assert c.entorno == ventana.prefs["vista/entorno"] == entorno
    _marcar(menu, "Suelo con sombra")
    assert c.efectos["suelo"] and c.efectos["sombra_suelo"]
    _marcar(menu, "Suelo con sombra")
    assert not c.efectos["suelo"] and not c.efectos["sombra_suelo"]
    _marcar(menu, "Reflejo en el suelo")
    assert c.efectos["reflejo"]
    _opcion(menu, "Plana")
    assert c.camara == "ortografica"
    _opcion(menu, "Con profundidad")
    assert c.camara == "perspectiva"
    QTest.keyClick(menu, Qt.Key_Escape)
    assert not menu.isVisible()


def test_teclas_de_siempre(ventana):
    barra, c = ventana.barra_nav, ventana.visor.config
    ventana.activateWindow()
    assert QTest.qWaitForWindowActive(ventana)
    ventana.visor.setFocus()
    for i, estilo in enumerate(barra_estilos()):
        QTest.keyClick(ventana.visor, Qt.Key_4 + i, Qt.ControlModifier)
        assert c.estilo_visual == estilo, i
    QTest.keyClick(ventana.visor, Qt.Key_1, Qt.ShiftModifier)
    assert ventana.area.multiples
    QTest.keyClick(ventana.visor, Qt.Key_1, Qt.ShiftModifier)          # P-673: la misma tecla vuelve a una vista
    assert not ventana.area.multiples
    assert barra.pantalla.shortcut().toString() == "Ctrl+Shift+F"


def barra_estilos():
    from omnicad.ui.visor3d import ESTILOS
    return list(ESTILOS)


def test_tarjeta_rejilla(ventana, monkeypatch):
    from omnicad.ui import ventana as modulo
    from omnicad.ui.dialogos import DialogoRejilla
    barra, c = ventana.barra_nav, ventana.visor.config
    menu = _abrir(barra, "rejilla")
    _marcar(menu, "Mostrar la rejilla")
    assert c.rejilla is False and ventana.prefs["vista/rejilla"] is False
    _marcar(menu, "Imán: los clics se pegan a la rejilla")
    assert ventana.prefs["vista/forzar_rejilla"] is True
    assert c.incremental is True                       # P-707: viene prendido
    assert barra.b_saltos.text() == "1 mm · 15°"
    assert barra.b_tamano.text().startswith("Automático")
    barra.rejilla["bloqueada"].trigger()
    assert c.rejilla_bloqueada and barra.b_tamano.text().startswith("Fijo")

    class Falso(DialogoRejilla):
        def exec(self):
            self.fija.setChecked(True)
            self.espaciado.setValue(25)
            return True
    monkeypatch.setattr(modulo, "DialogoRejilla", Falso)
    barra.rejilla["elegir"].trigger()
    assert c.rejilla_fija[0] == 25 and ventana.prefs["vista/rejilla_fija"].startswith("25")
    barra.rejilla["auto"].trigger()
    assert c.rejilla_fija is None and not c.rejilla_bloqueada and ventana.prefs["vista/rejilla_fija"] == ""
    assert barra.b_tamano.text().startswith("Automático")


def test_tarjeta_mas(ventana):
    barra, visor = ventana.barra_nav, ventana.visor
    for clave, modo in (("mirar", "mirar"), ("zona", "ventana")):
        menu = _abrir(barra, "mas")
        _clic(barra.filas[clave])
        assert visor.modo == modo and not menu.isVisible() and barra.cartel.isVisible()
        QTest.keyClick(visor, Qt.Key_Escape)
        assert visor.modo is None
    _abrir(barra, "mas")
    _clic(barra.filas["cuatro"])
    assert ventana.area.multiples
    _abrir(barra, "mas")
    assert barra.filas["cuatro"].isChecked()
    _clic(barra.filas["cuatro"])
    assert not ventana.area.multiples
    _abrir(barra, "mas")
    _clic(barra.filas["pieza"])
    assert ventana.acciones["inspeccion_limpia"].isChecked() and not ventana.cinta.isVisible()
    ventana.inspeccion_limpia(False)
    _abrir(barra, "mas")
    _clic(barra.filas["visibilidad"])
    sub = barra.visibilidad["bocetos"].parent()
    assert sub is not None
    barra.visibilidad["bocetos"].trigger()
    assert visor.config.visibilidad["bocetos"] is ventana.prefs["vista/vis_bocetos"] is False
    barra.visibilidad["todas"].trigger()
    assert set(barra.visibilidad) == {"todas", "planos_origen", "ejes_origen", "punto_origen", "planos_usuario",
                                      "nombres_planos_construccion", "nombres_planos_origen", "bocetos"}
    barra._sub_estilos.aboutToShow.emit()
    assert [a.text() for a in barra._sub_estilos.actions()][:3] == [
        barra.estilos[k].text() for k in ("sombreado_ocultas", "alambrico", "alambrico_visibles")]


def test_b2531_clic_derecho_mirar_a(ventana):
    filas = ventana._contexto_radial(fondo=True)
    next(f for f in filas if f and f[0] == "Mirar a")[1]()
    assert ventana.visor.modo == "mirar"


def test_b2532_las_cuatro_vistas_toman_y_sueltan_la_herramienta(ventana):
    barra = ventana.barra_nav
    _clic(_boton(barra, "Girar"))
    ventana.cambiar_vista("vistas_multiples", True)         # las vistas nuevas nacen con la herramienta puesta
    QTest.qWait(30)
    assert [v.modo for v in ventana.area.visores] == ["orbita"] * 4
    _clic(_boton(barra, "Mover"))
    assert [v.modo for v in ventana.area.visores] == ["encuadre"] * 4
    otra = ventana.area.extras[0]
    objetivo = otra.objetivo.copy()
    centro = otra.rect().center()
    QTest.mousePress(otra, Qt.LeftButton, pos=centro)
    from omnicad.prueba_humo import _mover
    _mover(otra, centro + QPoint(40, 10), Qt.LeftButton)
    QTest.mouseRelease(otra, Qt.LeftButton, pos=centro + QPoint(40, 10))
    assert (otra.objetivo != objetivo).any()
    QTest.keyClick(otra, Qt.Key_Escape)                    # salir desde cualquiera las suelta a todas
    assert [v.modo for v in ventana.area.visores] == [None] * 4
    assert not _boton(barra, "Mover").isChecked() and not barra.cartel.isVisible()


@pytest.mark.parametrize("ancho,alto,letra", [(1024, 700, 100), (1366, 768, 100), (1024, 700, 150), (1366, 768, 150)])
def test_entra_sin_perder_botones_ni_encimarse(ventana, ancho, alto, letra):
    ventana.prefs["interfaz/tamano_pct"] = letra
    ventana.aplicar_preferencias()
    try:
        ventana.resize(ancho, alto)
        QTest.qWait(30)
        area, barra = ventana.area, ventana.barra_nav
        for multiples in (False, True):
            ventana.cambiar_vista("vistas_multiples", multiples)
            QTest.qWait(30)
            g = barra.geometry()
            assert area.rect().contains(g) and g.width() <= area.visor.width()
            assert not g.intersects(ventana.comentarios.geometry())
            assert len(barra._botones) == 7 and all(b.isVisible() and g.width() >= b.x() + b.width() for b in barra._botones)
        ventana.cambiar_vista("vistas_multiples", False)
        from omnicad.nucleo import geometria as g_
        from omnicad.restricciones import Boceto
        ventana.modo_boceto.iniciar(Boceto(), g_.Plano("XY"), {"op": None, "plano": "XY"})
        QTest.qWait(60)
        nav = barra.geometry()
        for otro in (ventana.modo_boceto.paleta, ventana.comentarios, area.barra_boceto, area.barra_boceto.solapa):
            assert not nav.intersects(_rect(area, otro)), otro.objectName()
        assert area.rect().contains(nav)
        barra.modos["orbita"].trigger()
        QTest.qWait(30)
        cartel = barra.cartel.geometry()
        for otro in (ventana.modo_boceto.paleta, area.barra_boceto, area.barra_boceto.solapa):
            assert not cartel.intersects(_rect(area, otro)), otro.objectName()
        barra.modos["orbita"].trigger()
        ventana.modo_boceto.cancelar()
    finally:
        ventana.prefs["interfaz/tamano_pct"] = 100
        ventana.aplicar_preferencias()


def _rect(area, w):
    return QRect(area.mapFromGlobal(w.mapToGlobal(QPoint(0, 0))), w.size())


def test_preferencias_conserva_las_luces_que_salieron(ventana):
    from omnicad.ui.preferencias import DialogoPreferencias
    for clave in ("estudio_neutro", "campo", "plaza", "cielo_oscuro"):
        ventana.prefs["vista/entorno"] = clave
        ventana.aplicar_preferencias()
        assert ventana.visor.config.entorno == clave
    ventana.visor.config.entorno = "luz_fria"           # la luz de un estilo del documento
    ventana.aplicar_preferencias()                      # aceptar Preferencias sin tocar la luz no la pisa
    assert ventana.visor.config.entorno == "luz_fria"
    ventana.prefs["vista/desfase_suelo"] = True
    ventana.aplicar_preferencias()
    assert ventana.visor.config.desfase_suelo is True
    ventana.prefs["vista/entorno"] = "rubicon"          # una luz guardada de antes sigue valiendo
    dlg = DialogoPreferencias(ventana.prefs, ventana)
    dlg.ir_a_ajuste("graficos", "vista/entorno")
    assert dlg.controles["vista/entorno"].currentText() == "Rubicon River"
    dlg.accept()
    assert ventana.prefs["vista/entorno"] == "rubicon"
    dlg.deleteLater()


def test_ocultar_la_barra_se_lleva_el_cartel(ventana):
    barra = ventana.barra_nav
    _clic(_boton(barra, "Girar"))
    ventana.acciones["ver_barra_nav"].trigger()
    assert not barra.isVisible() and not barra.cartel.isVisible()
    ventana.acciones["ver_barra_nav"].trigger()
    assert barra.isVisible() and barra.cartel.isVisible()


def test_p673_mirar_en_el_vacio_avisa(ventana):
    barra, visor = ventana.barra_nav, ventana.visor
    barra.modos["mirar"].trigger()
    QTest.mouseClick(visor, Qt.LeftButton, pos=QPoint(visor.width() // 2, 40))       # el cielo: no hay nada
    assert visor.modo == "mirar" and barra.cartel.isVisible()
    assert barra.cartel.texto.text().startswith("⚠") and len(barra.cartel.texto.text()) <= 60
    barra.modos["mirar"].trigger()
    barra.modos["mirar"].trigger()                                     # al volver a entrar, la pista de siempre
    assert not barra.cartel.texto.text().startswith("⚠")


def test_p674_los_botones_figuran_en_atajos_y_su_tecla_se_puede_cambiar(ventana):
    from omnicad.api.catalogo_atajos import CATALOGO
    claves = ("girar_vista", "mover_vista", "zoom_vista", "mirar_cara", "zoom_zona", "barra_aspecto", "barra_rejilla",
              "barra_mas", "cuatro_vistas", "pantalla_completa", "ajustar")
    assert all(c in CATALOGO and c in ventana.acciones for c in claves)
    import json
    teclas = {"girar_vista": "Ctrl+Alt+G", "barra_aspecto": "Ctrl+Alt+P", "cuatro_vistas": "Ctrl+Alt+4",
              "ajustar": "Ctrl+Alt+T"}
    ventana.prefs["atajos/teclas"] = json.dumps(teclas)
    ventana.aplicar_teclas()
    barra = ventana.barra_nav
    assert "Control+Alt+G" in _boton(barra, "Girar").toolTip()
    assert "Control+Alt+P" in _boton(barra, "Aspecto").toolTip()
    assert "Ctrl+Alt+T" in barra.ver_todo.toolTip()
    assert _boton(barra, "Girar").text() == "Girar"                     # la tecla no ensucia el nombre del botón
    ventana.activateWindow()
    assert QTest.qWaitForWindowActive(ventana)
    ventana.visor.setFocus()
    combinacion = Qt.ControlModifier | Qt.AltModifier
    QTest.keyClick(ventana.visor, Qt.Key_G, combinacion)
    assert ventana.visor.modo == "orbita"
    QTest.keyClick(ventana.visor, Qt.Key_G, combinacion)
    assert ventana.visor.modo is None
    QTest.keyClick(ventana.visor, Qt.Key_P, combinacion)
    QTest.qWait(20)
    assert barra.menus["visualizacion"].isVisible()
    barra.menus["visualizacion"].hide()
    QTest.keyClick(ventana.visor, Qt.Key_4, combinacion)
    assert ventana.area.multiples
    menu = _abrir(barra, "mas")
    assert barra.filas["cuatro"].pista.text() == "Ctrl+Alt+4" and barra.filas["pantalla"].pista.text() == "Ctrl+Mayús+F"
    menu.hide()


def test_b2533_las_luces_de_preferencias_se_ven_distintas(ventana):
    import numpy as np
    from itertools import combinations

    from omnicad.api import llamar
    from omnicad.ui.preferencias import DialogoPreferencias
    from omnicad.ui.puente import PuenteAgentes
    visor = ventana.visor
    if not visor.isValid():
        pytest.skip("sin OpenGL")
    llamar(PuenteAgentes(ventana).sesion, "create_sphere", {"radius": 20})
    QTest.qWait(100)
    visor.vista("iso")
    visor.encuadrar()
    dlg = DialogoPreferencias(ventana.prefs, ventana)
    dlg.ir_a_ajuste("graficos", "vista/entorno")
    combo = dlg.controles["vista/entorno"]
    claves = [combo.itemData(i) for i in range(combo.count())]
    dlg.deleteLater()
    fotos = {}
    for clave in claves:
        ventana.cambiar_vista("entorno", clave)
        QApplication.processEvents()
        img = visor.grabFramebuffer().convertToFormat(QImage.Format_RGB32)
        px = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.width(), 4)
        cy, cx = img.height() // 2, img.width() // 2
        fotos[clave] = px[cy - 40:cy + 40, cx - 40:cx + 40, :3].astype(int)          # solo la pieza
    iguales = [(a, b) for a, b in combinations(fotos, 2) if np.abs(fotos[a] - fotos[b]).mean() <= 4]          # 4 niveles no se notan (informe)
    assert not iguales


# ---------------------------------------------------------------- P-648: replegar
def test_p648_la_solapa_repliega_y_despliega_la_barra_y_se_recuerda(ventana):
    b, area = ventana.barra_nav, ventana.area
    antes = b.height()
    try:
        QTest.mouseClick(b.solapa, Qt.LeftButton)
        assert ventana.prefs["vista/barra_abierta"] is False
        assert b.isVisible() and b.solapa.isVisible() and not b.botonera.isVisible()
        assert b.height() < antes / 2 and "▲" in b.solapa.text()
        assert b.geometry().right() >= area.width() - 4 and b.geometry().bottom() >= area.height() - 4
        ventana.acciones["girar_vista"].setChecked(True)            # replegada, la tecla y su cartel siguen andando
        assert ventana.visor.modo == "orbita" and b.cartel.isVisible() and not b.cartel.geometry().intersects(b.geometry())
        ventana.visor.set_modo(None)
        QTest.mouseClick(b.solapa, Qt.LeftButton)
        assert ventana.prefs["vista/barra_abierta"] is True and b.botonera.isVisible() and b.height() == antes
    finally:
        ventana.prefs["vista/barra_abierta"] = True
        area.reubicar()


def test_p648_a_los_costados_de_la_solapa_el_clic_llega_al_dibujo(ventana):
    b = ventana.barra_nav
    costado = b.mapTo(ventana.area, b.rect().topLeft()) + QPoint(6, 4)
    assert ventana.area.childAt(costado) is not b and not b.isAncestorOf(ventana.area.childAt(costado))
