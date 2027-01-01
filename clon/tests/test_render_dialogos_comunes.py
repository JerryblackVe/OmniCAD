# -*- coding: utf-8 -*-
"""UI-1: los diálogos de render (Renderizar/Capturar, Lienzo y los paneles flotantes Escena y Aspecto) usan el sistema común de
`ui/formulario.py`: ancho de la tabla `ANCHOS`, secciones con jerarquía, avisos tipados (símbolo y color) y la cabecera movible."""
import os

import pytest


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_renderizar_tiene_ancho_fijo_secciones_y_no_se_ensancha_con_el_texto_largo(qapp, tmp_path):
    from PySide6.QtWidgets import QLabel
    from omnicad.ui import render as ur
    from omnicad.ui.formulario import ANCHOS
    d = ur.DialogoRenderizar(None, (640, 480), tmp_path / "a.png")
    d.show()
    assert d.width() == d.minimumWidth() == d.maximumWidth() == ANCHOS["ancho"]
    assert d.minimumSizeHint().width() <= d.width()                    # nada obliga a ensanchar: el combo largo se corta con «…»
    secciones = [lb.text() for lb in d.findChildren(QLabel) if lb.property("rol") == "seccion"]
    assert secciones == ["Tamaño de la imagen", "Calidad", "Salida"]
    d.close()


def test_renderizar_avisa_de_carpeta_inexistente_y_de_imagen_enorme_sin_impedir_renderizar(qapp, tmp_path):
    from omnicad.ui import render as ur
    d = ur.DialogoRenderizar(None, (640, 480), tmp_path / "a.png")
    d.show()
    assert d.mensaje.text() == "" and d.mensaje.isHidden() and d.icono_mensaje.isHidden()
    d.ruta.setText(str(tmp_path / "no_existe" / "a.png"))
    d._mirar_carpeta()                                                  # (sin esperar la pausa de 300 ms)
    assert "no existe" in d.mensaje.text() and d.icono_mensaje.text() == "⚠" and d.mensaje.property("tipo") == "aviso"
    assert d.mensaje.isVisible()
    d.ruta.setText(str(tmp_path / "a.png"))
    d._mirar_carpeta()
    assert d.mensaje.text() == ""
    d.preset.setCurrentIndex(len(ur.PRESETS) - 1)
    d.bloquear.setChecked(False)
    d.ancho.setValue(6000)
    d.alto.setValue(4000)
    assert "24 megapíxeles" in d.mensaje.text() and d.mensaje.isVisible()
    d.ruta.setText("")                                                  # sin ruta no se guarda: nada que avisar de la carpeta
    d._mirar_carpeta()
    assert "megapíxeles" in d.mensaje.text()
    assert d.valores()["ancho"] == 6000 and d.valores()["ruta"] == ""   # el aviso no cambia lo que se renderiza
    d.close()


def test_lienzo_tiene_ancho_fijo_y_la_nota_en_tenue(qapp):
    from PySide6.QtWidgets import QLabel
    from omnicad.ui import render as ur
    from omnicad.ui.formulario import ANCHOS
    d = ur.DialogoLienzo(None, 2, True)
    d.show()
    assert d.width() == ANCHOS["normal"] + 40 and d.minimumSizeHint().width() <= d.width()
    nota = next(lb for lb in d.findChildren(QLabel) if lb.text().startswith("Más calidad"))
    assert nota.property("rol") == "tenue"
    assert d.calidad.currentData() == 2 and d.oclusion.isChecked()
    d.close()


def test_los_paneles_flotantes_de_render_usan_la_cabecera_movible_y_el_ancho_comun(qapp):
    from PySide6.QtWidgets import QLabel, QToolButton
    from omnicad.ejemplo import crear_documento_ejemplo
    from omnicad.ui import render as ur
    from omnicad.ui.formulario import ANCHOS
    from omnicad.ui.superposiciones import CabeceraMovible
    v = ur.VentanaRender(crear_documento_ejemplo())
    v.mostrar_aspecto()
    for panel, ancho, cerrado in ((v.panel_escena, "normal", v.panel_escena.cerrado),
                                  (v.panel_aspecto, "ancho", v.panel_aspecto.cancelado)):
        cab = panel.findChild(CabeceraMovible)
        assert cab is not None and panel.desplazador.width() == ANCHOS[ancho] and panel.posicion_usuario is None
        titulo = cab.findChild(QLabel, "titulo_comando")
        assert titulo.text() == titulo.text().upper() and titulo.text()
        cruz = next(b for b in cab.findChildren(QToolButton) if b.text() == "✕")
        cerrados = []
        cerrado.connect(lambda c=cerrados: c.append(1))
        cruz.click()
        assert cerrados == [1] and cruz.toolTip() == ("Cerrar" if ancho == "normal" else "Cancelar (Esc)")
    v.close()


def test_el_panel_de_escena_se_mueve_por_la_cabecera_dentro_de_la_ventana_de_render(qapp):
    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    from omnicad.ejemplo import crear_documento_ejemplo
    from omnicad.ui import render as ur
    from omnicad.ui.superposiciones import CabeceraMovible
    v = ur.VentanaRender(crear_documento_ejemplo())
    v.resize(1100, 900)
    v.show()
    v.mostrar_escena()
    qapp.processEvents()
    p = v.panel_escena
    base, cab = p.pos(), p.findChild(CabeceraMovible)

    def evento(tipo, global_):
        QApplication.sendEvent(cab, QMouseEvent(tipo, QPointF(cab.mapFromGlobal(global_)), QPointF(global_), Qt.LeftButton,
                                                Qt.LeftButton, Qt.NoModifier))
    ini = cab.mapToGlobal(QPoint(30, 8))
    evento(QEvent.MouseButtonPress, ini)
    for i in (1, 2, 3):
        evento(QEvent.MouseMove, ini + QPoint(-50 * i, 40 * i))
    evento(QEvent.MouseButtonRelease, ini + QPoint(-150, 120))
    assert p.pos() != base and v.area.rect().contains(p.geometry())
    evento(QEvent.MouseButtonDblClick, cab.mapToGlobal(QPoint(30, 8)))
    assert p.pos() == base                                                  # el doble clic lo devuelve a su lugar
    v.close()


def _ventana_render(qapp, alto):
    from omnicad.ejemplo import crear_documento_ejemplo
    from omnicad.ui import render as ur
    v = ur.VentanaRender(crear_documento_ejemplo())
    v.resize(1100, alto)
    v.show()
    qapp.processEvents()
    return v


def _pie_a_la_vista(widget, desplazador):
    """El borde de abajo del widget cae dentro de lo visible (un widget más alto que la vista se recorre con la barra)."""
    from PySide6.QtCore import QPoint
    vista = desplazador.viewport()
    return widget.mapTo(vista, QPoint(0, widget.height())).y() <= vista.height()


@pytest.mark.parametrize("alto", [900, 500, 400])
def test_los_paneles_escena_y_aspecto_entran_en_el_lienzo_y_se_desplazan_si_no_caben(qapp, alto):
    """UI-1: el cuerpo tiene barra; la cabecera (con ✕) y el pie siempre se alcanzan, en cualquier alto de la ventana."""
    v = _ventana_render(qapp, alto)
    for mostrar, panel in (("mostrar_escena", "panel_escena"), ("mostrar_aspecto", "panel_aspecto")):
        getattr(v, mostrar)()
        qapp.processEvents()
        p = getattr(v, panel)
        if panel == "panel_escena":              # P-661: con todo desplegado es cuando puede no entrar
            p.mas.boton.setChecked(True)
            qapp.processEvents()
        assert v.area.rect().contains(p.geometry()), (panel, p.geometry(), v.area.rect())
        barra = p.desplazador.verticalScrollBar()
        if panel == "panel_aspecto":
            for boton in (p.boton_ok, p.boton_cancelar):
                assert not p.desplazador.isAncestorOf(boton) and p.rect().contains(boton.geometry())
            if alto < 900:
                assert barra.maximum() > 0
        else:
            # a 500 depende de la letra del sistema (en Windows ya entra entero): lo que vale es que el pie se alcance
            assert alto == 500 or ((barra.maximum() <= 16) if alto == 900 else barra.maximum() > 0), (panel, barra.maximum())
            barra.setValue(barra.maximum())
            assert _pie_a_la_vista(p.oclusion, p.desplazador)
    v.close()


def test_aspecto_muestra_plegables_y_aceptar_sin_scroll_a_100(qapp):
    v = _ventana_render(qapp, 1000)
    v.mostrar_aspecto()
    qapp.processEvents()
    p = v.panel_aspecto
    w = p.widgets["aspecto"]
    assert p.desplazador.verticalScrollBar().maximum() == 0
    for control in (w.recientes_seccion, w.modelo):
        assert _pie_a_la_vista(control, p.desplazador)
    v.close()


def test_el_panel_de_escena_conserva_su_alto_al_cambiar_de_pestana_y_la_biblioteca_se_alcanza(qapp):
    """UI-1: las pestañas Configuración y Biblioteca de entornos no cambian el alto del panel ni dejan nada cortado."""
    from PySide6.QtWidgets import QTabWidget
    v = _ventana_render(qapp, 400)
    v.mostrar_escena()
    qapp.processEvents()
    p = v.panel_escena
    pestanas = p.findChild(QTabWidget)
    alto = p.height()
    pestanas.setCurrentIndex(1)
    qapp.processEvents()
    assert p.height() == alto and v.area.rect().contains(p.geometry())
    barra = p.desplazador.verticalScrollBar()
    barra.setValue(barra.maximum())
    assert _pie_a_la_vista(p.lista_entornos, p.desplazador)
    pestanas.setCurrentIndex(0)
    qapp.processEvents()
    assert p.height() == alto
    v.close()


def test_la_carpeta_del_render_se_mira_al_dejar_de_teclear_y_no_en_cada_tecla(qapp, tmp_path, monkeypatch):
    """Cada tecla de la ruta mandaba un `is_dir` al disco: ahora uno por pausa de 300 ms."""
    from pathlib import Path
    from PySide6.QtTest import QTest
    from omnicad.ui import render as ur
    d = ur.DialogoRenderizar(None, (640, 480), tmp_path / "a.png")
    d.show()
    llamadas = []
    original = Path.is_dir
    monkeypatch.setattr(Path, "is_dir", lambda self: (llamadas.append(self), original(self))[1])
    for texto in ("x", "xy", "xyz", str(tmp_path / "no_existe" / "a.png")):
        d.ruta.setText(texto)
    assert llamadas == [] and d._t_ruta.isActive() and d.mensaje.text() == ""
    esperar = lambda n: [QTest.qWait(50) for _ in range(100) if len(llamadas) < n]     # noqa: E731
    esperar(1)                    # B-327: con la máquina cargada 450 ms no alcanzaban para la pausa de 300 ms
    QTest.qWait(100)
    assert len(llamadas) == 1 and "no existe" in d.mensaje.text() and d.mensaje.isVisible()
    d.ruta.setText(str(tmp_path / "a.png"))
    esperar(2)
    QTest.qWait(100)
    assert len(llamadas) == 2 and d.mensaje.text() == ""
    d.close()


def test_una_ruta_larga_no_ensancha_el_dialogo_con_la_letra_grande(qapp, tmp_path):
    """El aviso de carpeta inexistente acorta la ruta en el medio: sin lugar donde cortar la línea, con letra al 150 % forzaba
    un ancho mayor que el fijo del diálogo y se cortaba."""
    from PySide6.QtGui import QFont
    from omnicad.ui import render as ur
    d = ur.DialogoRenderizar(None, (640, 480), tmp_path / "a.png")
    fuente = QFont(d.font())
    fuente.setPointSizeF(fuente.pointSizeF() * 1.5)
    d.setFont(fuente)
    d.ruta.setText("Z:/" + "una_carpeta_con_un_nombre_larguisimo/" * 3 + "render.png")
    d._mirar_carpeta()
    d.show()
    assert "…" in d.mensaje.text() and d.minimumSizeHint().width() <= d.width()
    d.close()
