# -*- coding: utf-8 -*-
"""B-2340: barra de Boceto abajo al centro, botones de vista abajo a la derecha y una sola franja (Historial + estado)."""
import json

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QRect, QSettings, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.api import cinta_personal  # noqa: E402
from omnicad.api.registro import llamar  # noqa: E402
from omnicad.api.sesion import Sesion  # noqa: E402
from omnicad.nucleo import geometria as g  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.ui.barra_boceto import RESTRICCIONES  # noqa: E402


@pytest.fixture
def ventana(tmp_path):
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat)))
    v.resize(1920, 1080)
    v.show()
    QTest.qWait(1)
    v.set_documento(Documento())
    v.modo_boceto.iniciar(Boceto(), g.Plano("XY"), {"op": None, "plano": "XY"})
    QTest.qWait(1)
    yield v
    if v.modo_boceto.activo:
        v.modo_boceto.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _rotulos(barra):
    return [b.text() for b, _ in barra.botones]


def _en_area(area, w):
    return QRect(w.mapTo(area, QPoint(0, 0)), w.size())


def test_b2340_las_13_y_las_variantes_del_catalogo(ventana):
    m = ventana.modo_boceto
    barra = ventana.area.barra_boceto
    assert _rotulos(barra) == [r for _, r in RESTRICCIONES] and len(barra.botones) == 13
    assert barra.solapa.text() == "Restricciones ▼"
    m.herramienta("rectangulo")
    assert _rotulos(barra) == ["2 puntos", "3 puntos", "Central"] and barra.solapa.text() == "Rectángulo ▼"
    assert [b.isChecked() for b, _ in barra.botones] == [True, False, False]
    QTest.mouseClick(barra.botones[1][0], Qt.LeftButton)
    assert m.lienzo.herramienta == "rectangulo_3p" and barra.botones[1][0].isChecked()
    m.herramienta("circulo")
    assert _rotulos(barra) == ["Centro", "2 puntos", "3 puntos", "2 tangentes", "3 tangentes"]
    m.herramienta("r_paralela")          # una restricción en la mano: las 13, con la suya marcada
    assert len(barra.botones) == 13 and [c for b, c in barra.botones if b.isChecked()] == ["sk_r_paralela"]
    m.herramienta("linea")               # sin variantes
    assert len(barra.botones) == 13


def test_b2340_algo_elegido_muestra_las_13(ventana):
    m = ventana.modo_boceto
    lz = m.lienzo
    linea = lz.b.agregar_linea((0, 0), (10, 5))
    m.herramienta("rectangulo")
    lz.seleccion = [linea]
    lz.seleccion_cambiada.emit()
    assert len(ventana.area.barra_boceto.botones) == 13


def test_b2340_tomar_una_herramienta_con_algo_elegido_muestra_sus_variantes(ventana):
    m = ventana.modo_boceto
    lz = m.lienzo
    lz.seleccion = [lz.b.agregar_linea((0, 0), (10, 5))]
    lz.seleccion_cambiada.emit()
    m.acciones["sk_rectangulo"].trigger()
    lz.seleccion_cambiada.emit()          # el repintado vuelve a avisar lo mismo
    assert ventana.area.barra_boceto.solapa.text() == "Rectángulo ▼"


def test_b2340_esconder_se_recuerda_y_solo_queda_la_solapa(ventana):
    barra = ventana.area.barra_boceto
    QTest.mouseClick(barra.solapa, Qt.LeftButton)
    assert barra.isHidden() and barra.solapa.isVisible() and barra.solapa.text() == "Restricciones ▲"
    assert ventana.prefs["boceto/barra_abierta"] is False
    barra.solapa.setFocus(Qt.TabFocusReason)          # con teclado: Tab hasta la solapa y barra espaciadora
    QTest.keyClick(barra.solapa, Qt.Key_Space)
    assert barra.isVisible() and ventana.prefs["boceto/barra_abierta"] is True


@pytest.mark.parametrize("ancho,alto", [(1366, 768), (1920, 1080), (1024, 700)])
def test_b2340_nada_encimado_y_con_nombres(ventana, ancho, alto):
    ventana.resize(ancho, alto)
    QTest.qWait(5)
    area, barra = ventana.area, ventana.area.barra_boceto
    paleta = ventana.modo_boceto.paleta
    for w in (barra, barra.solapa):
        r = _en_area(area, w)
        assert area.rect().contains(r)
        for otro in (ventana.barra_nav, paleta, ventana.comentarios):
            assert not r.intersects(_en_area(area, otro)), (w.objectName(), otro.objectName())
    assert all(b.isVisible() and b.text() and b.width() >= b.sizeHint().width() for b, _ in barra.botones)
    nav = ventana.barra_nav.geometry()
    assert area.width() - nav.right() <= 4 and area.height() - nav.bottom() <= 4      # abajo a la derecha
    assert not nav.intersects(paleta.geometry())


def test_b2340_letra_grande_en_ventana_chica_no_se_encima(ventana):
    ventana.prefs["interfaz/tamano_pct"] = 150
    ventana.aplicar_preferencias()
    try:
        ventana.resize(1024, 700)
        QTest.qWait(20)
        area, barra = ventana.area, ventana.area.barra_boceto
        for w in (barra, barra.solapa):
            r = _en_area(area, w)
            for otro in (ventana.barra_nav, ventana.modo_boceto.paleta, ventana.comentarios):
                assert not r.intersects(_en_area(area, otro)), (w.objectName(), otro.objectName())
    finally:
        ventana.prefs["interfaz/tamano_pct"] = 100
        ventana.aplicar_preferencias()


def test_b2340_tamano_de_preferencias_y_por_api(ventana):
    barra = ventana.area.barra_boceto
    medio = barra.height()
    ventana.prefs["boceto/barra_tamano"] = "grande"
    ventana.area.reubicar()
    assert barra.height() > medio
    s = Sesion()
    for clave, valor in (("boceto/barra_tamano", "chica"), ("boceto/barra_abierta", False)):
        r = llamar(s, "set_preference", {"key": clave, "value": valor})
        assert r["ok"] and r["result"]["value"] == valor, r
    assert not llamar(s, "set_preference", {"key": "boceto/barra_tamano", "value": "enorme"})["ok"]


def test_b2340_cota_y_simetria_en_la_cinta_a_1366(ventana):
    ventana.resize(1366, 768)
    QTest.qWait(20)
    from PySide6.QtWidgets import QToolButton
    visibles = {b.defaultAction().property("clave") for b in ventana.cinta.findChildren(QToolButton, "boton_cinta")
                if b.isVisible() and b.defaultAction()}
    assert {"sk_cota", "sk_simetria"} <= visibles


def test_b2340_una_sola_franja_y_el_aviso_entero(ventana):
    v = ventana
    assert v.statusBar().isHidden() and v.timeline.height() <= 32
    largo = "Aviso de prueba bastante largo que no entra en el resumen de la derecha: " * 2
    v.statusBar().showMessage(largo)          # lo que mande Qt o un plugin sale en la franja
    QTest.qWait(5)
    f = v.timeline.franja
    assert f.isVisible() and f.toolTip() == largo and v.timeline.rect().contains(f.geometry())
    v.mensaje("Listo.", 50)
    assert f.isHidden() and v.timeline.estado.text() == "Listo."
    v.mensaje(largo, 50)
    QTest.qWait(150)
    assert f.isHidden()                       # después se va


def test_b2340_registro_de_uso_en_la_franja_y_con_el_historial_escondido(ventana, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    v = ventana
    v.registro_uso.configurar(True)
    try:
        r = v.registro_uso
        QTest.qWait(5)
        assert r.boton.parentWidget() is v.timeline and r.boton.isVisible() and r.indicador.isVisible()
        assert v.statusBar().isHidden()
        v.timeline.hide()
        QTest.qWait(5)
        assert r.boton.isVisible() and r.indicador.isVisible()
        v.timeline.show()
        QTest.qWait(5)
        assert r.boton.parentWidget() is v.timeline and v.statusBar().isHidden()
    finally:
        v.registro_uso.configurar(False)


def test_b2340_grupo_restricciones_personalizado_no_rompe_lo_demas(ventana, tmp_path, monkeypatch):
    """Una preferencia guardada antes de B-2340: el grupo que ya no existe se ignora sin error y los otros quedan."""
    viejo = {"BOCETO/RESTRICCIONES": ["sk_r_paralela", "sk_r_tangente"], "BOCETO/CREAR": ["sk_spline_ajuste", "sk_linea"],
             "SÓLIDO/CREAR": ["boceto", "extruir"], "SÓLIDO/FAVORITAS": ["medir"]}
    nuevos = {s: c for s, c in viejo.items() if s != "BOCETO/RESTRICCIONES"}
    assert cinta_personal.leer(json.dumps(viejo)) == nuevos
    avisos = []
    ventana.statusBar().messageChanged.connect(avisos.append)
    ventana.prefs["interfaz/modo"] = "experto"
    ventana.prefs["cinta/personal"] = json.dumps(viejo)
    ventana.aplicar_preferencias()
    QTest.qWait(1)
    assert [a for a in avisos if a.startswith("⚠")] == []
    assert ventana.cinta._personal == nuevos
    ini = str(tmp_path / "a.ini")                        # lo mismo desde un agente (MCP/CLI)
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", ini)
    ajustes = QSettings(ini, QSettings.IniFormat)
    ajustes.setValue("cinta/personal", json.dumps(viejo))
    ajustes.sync()
    r = llamar(Sesion(), "get_ribbon", {})
    assert r["ok"], r
    cambiadas = {f["section"] for f in r["result"]["sections"] if f["changed"]}
    assert cambiadas == set(nuevos)


def test_b2340_una_tarjeta_alta_corre_los_botones_de_vista_sin_quitarle_alto(ventana):
    from omnicad.ui.comandos import CATALOGO
    ventana.modo_boceto.cancelar()
    ventana.resize(1366, 768)
    QTest.qWait(50)
    area = ventana.area
    esquina = area.barra.geometry()
    assert area.width() - esquina.right() <= 3                      # sin tarjeta: en la esquina
    ventana.ejecutar_comando(CATALOGO["eje_escalonado"]())
    QTest.qWait(300)
    tarjeta, barra = ventana.panel.geometry(), area.barra.geometry()
    assert not barra.intersects(tarjeta) and barra.right() < tarjeta.left()
    assert tarjeta.bottom() > barra.top()                           # la tarjeta llega más abajo que el borde de la barra
    ventana.panel.cancelar()
    QTest.qWait(100)
    assert area.barra.geometry() == esquina


@pytest.mark.parametrize("clave", ["claro", "graphite_emerald"])
def test_b2340_la_solapa_y_el_boton_marcado_usan_el_acento_del_tema(clave):
    from omnicad.ui import temas
    tema = temas.resolver(clave)[0]
    acento, qss = tema["colores"]["acento"], temas.generar_qss(tema["colores"])
    for regla in ("#solapa_boceto {", "#barra_boceto QToolButton:checked {"):
        assert acento in qss.split(regla)[1].split("}")[0]
