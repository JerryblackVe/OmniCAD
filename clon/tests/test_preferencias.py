# -*- coding: utf-8 -*-
"""CF-8: las opciones de Preferencias › General que se fueron haciendo (C11 y C13). Lo que falte sigue abierto en
docs/seguimiento/faltantes.md.

La ayuda de Fusion:
- «Spacebar Repeats Last Command» (fusion-releasenotes: «Spacebar now activates Repeat Command»; y «disabling the
  'Spacebar Repeats Last Command' preference…» deja la barra espaciadora libre para otra asignación).
- «ViewCube Size» (fusion-getstarted/viewcube-reference): en el menú del clic derecho del ViewCube, con las opciones
  Automatic, Large, Normal, Small y Tiny.
- «UI Themes» (fusion-releasenotes/2025: «allows you to switch between Dark Blue, Match Device Theme, Light Gray and
  Fusion Classic»): «Match Device Theme» sigue al claro/oscuro del sistema.
- «Mouse setup (pan, zoom, orbit)» (fusion-getstarted/fusion-preferences-reference): los presets Alias, Inventor,
  PowerMill y SolidWorks con su zoom, encuadre y órbita.
"""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt  # noqa: E402


@pytest.fixture
def prefs(tmp_path):
    from omnicad.ui.preferencias import Preferencias

    return Preferencias(QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat))


def test_lee_ajustes_escritos_desde_otra_instancia_de_qsettings(prefs):
    clave = "unidades/precision"
    assert prefs[clave] == 3
    otros = QSettings(prefs.q.fileName(), QSettings.IniFormat)
    otros.setValue(clave, 5)
    otros.sync()
    assert prefs[clave] == 5


@pytest.fixture(scope="module")
def ventana(tmp_path_factory):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    carpeta = tmp_path_factory.mktemp("preferencias")
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(carpeta / "preferencias.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    QTest.qWait(1)


def test_barra_espaciadora_repite_el_ultimo_comando(ventana):
    """Apagada (de fábrica) la barra espaciadora sigue siendo «Boceto sobre la cara elegida» (PL3); encendida repite
    el último comando, como Fusion, y deja de ser de «Boceto sobre la cara» (es el otro extremo del mismo ajuste)."""
    ventana.prefs["general/espacio_repite"] = False
    ventana.aplicar_teclas()
    assert ventana.acciones["boceto_cara"].shortcut().toString() == "Space"
    assert ventana.acciones["repetir"].shortcut().toString() == "Shift+R"

    ventana.prefs["general/espacio_repite"] = True
    ventana.aplicar_teclas()
    assert ventana.acciones["repetir"].shortcut().toString() == "Space"
    assert ventana.acciones["boceto_cara"].shortcut().isEmpty()
    try:
        # y de verdad repite: con la barra espaciadora vuelve a abrir el último comando
        from PySide6.QtTest import QTest

        from omnicad.ui.comandos import CATALOGO
        hechos, original = [], ventana.ejecutar_comando
        ventana.ejecutar_comando = lambda c: hechos.append(type(c).__name__)
        ventana._ultimo_comando = CATALOGO["caja"]
        try:
            ventana.activateWindow()
            QTest.qWait(20)                     # sin la ventana activa, Qt no reparte los atajos
            QTest.keyClick(ventana.area, Qt.Key_Space)
        finally:
            ventana.ejecutar_comando = original
            ventana._ultimo_comando = None
        assert hechos == [CATALOGO["caja"].__name__]
    finally:
        ventana.prefs["general/espacio_repite"] = False
        ventana.aplicar_teclas()


def test_tamano_del_viewcube_como_fusion(ventana):
    """El tamaño se elige en el menú del clic derecho del ViewCube, con las cinco opciones de Fusion, y queda guardado
    en las preferencias (también está en Preferencias › General y en la API, con los mismos cinco valores)."""
    vc = ventana.area.viewcube
    ventana.prefs["general/tamano_viewcube"] = "automatico"
    vc.set_tamano("automatico")
    automatico = vc.width()
    menu = vc.menu_tamano()
    assert [a.text() for a in menu.actions()] == ["Automático", "Grande", "Normal", "Pequeño", "Diminuto"]
    assert [a.text() for a in menu.actions() if a.isChecked()] == ["Automático"]

    menu.actions()[1].trigger()                     # Grande
    assert vc.width() > automatico
    assert ventana.prefs["general/tamano_viewcube"] == "grande"
    assert [a.text() for a in vc.menu_tamano().actions() if a.isChecked()] == ["Grande"]

    vc.menu_tamano().actions()[4].trigger()         # Diminuto
    assert vc.width() < automatico

    from omnicad.ui import preferencias as pr
    opciones = [clave for _pag, _pad, _tit, _desc, filas in pr.PAGINAS for f in filas
                if f[0] == "general/tamano_viewcube" for clave, _texto in f[3]]
    assert opciones == ["automatico", "grande", "normal", "pequeno", "diminuto"]

    from omnicad.api.herramientas_preferencias import _OPCIONES
    assert _OPCIONES["general/tamano_viewcube"] == ("automatico", opciones)
    assert _OPCIONES["general/espacio_repite"] == (False, [False, True])


def test_tema_del_sistema_sigue_al_claro_oscuro_de_windows(ventana, monkeypatch):
    """«Tema del sistema» (el «Match Device Theme» de Fusion) toma el claro o el oscuro que tiene el sistema, y lo
    sigue sin reiniciar cuando el sistema cambia."""
    from omnicad.ui import preferencias as pr
    from omnicad.ui import temas
    assert "sistema" in [clave for clave, _nombre, _propio in temas.disponibles()[0]]
    try:
        ventana.prefs["general/tema"] = "sistema"
        monkeypatch.setattr(temas, "esquema_sistema", lambda: "claro")
        ventana.aplicar_tema()
        assert temas.clave_activa() == "sistema" and temas.nombre_activo() == "Tema del sistema"
        assert temas.color("fondo") == temas.INCLUIDOS["claro_moderno"]["colores"]["fondo"]
        monkeypatch.setattr(temas, "esquema_sistema", lambda: "oscuro")
        ventana.aplicar_tema()
        assert temas.color("fondo") == temas.INCLUIDOS[temas.DEFECTO]["colores"]["fondo"]
        combo = pr._combo_temas("sistema")             # el combo de Preferencias › General lo ofrece y lo deja elegido
        assert combo.currentData() == "sistema" and combo.itemText(0) == "Tema del sistema"
        from omnicad.api.herramientas_preferencias import _OPCIONES
        assert "general/tema" not in _OPCIONES         # el tema no le sirve a un agente (CLAUDE.md, brechas_mcp.md)
    finally:
        ventana.prefs["general/tema"] = "oscuro_moderno"
        ventana.aplicar_tema()


def test_raton_estilos_alias_inventor_powermill_solidworks(ventana):
    """Los presets de ratón de Fusion, con su zoom, encuadre y órbita (la rueda sigue haciendo zoom en todos: sin eso
    el ratón parecería roto)."""
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from omnicad.ui import preferencias as pr
    v, c = ventana.visor, ventana.visor.config
    original, v.modo = c.esquema_raton, None
    try:
        c.esquema_raton = "alias"                      # Mayús+Alt: izquierdo órbita, medio encuadre, derecho zoom
        assert v.accion_raton(Qt.LeftButton, Qt.ShiftModifier | Qt.AltModifier) == "orbita"
        assert v.accion_raton(Qt.MiddleButton, Qt.ShiftModifier | Qt.AltModifier) == "encuadre"
        assert v.accion_raton(Qt.RightButton, Qt.ShiftModifier | Qt.AltModifier) == "zoom"
        assert v.accion_raton(Qt.LeftButton, Qt.NoModifier) is None     # sin Mayús+Alt, el izquierdo selecciona
        c.esquema_raton = "powermill"                  # medio órbita, Mayús+medio encuadre
        assert v.accion_raton(Qt.MiddleButton, Qt.NoModifier) == "orbita"
        assert v.accion_raton(Qt.MiddleButton, Qt.ShiftModifier) == "encuadre"
        c.esquema_raton = "solidworks"                 # medio órbita, Ctrl+medio encuadre
        assert v.accion_raton(Qt.MiddleButton, Qt.NoModifier) == "orbita"
        assert v.accion_raton(Qt.MiddleButton, Qt.ControlModifier) == "encuadre"
        c.esquema_raton = "inventor"                   # F2 encuadre, F3 zoom, F4 órbita + arrastre izquierdo
        assert v.accion_raton(Qt.MiddleButton, Qt.NoModifier) == "encuadre"
        QTest.keyPress(v, Qt.Key_F3)
        try:
            assert v.accion_raton(Qt.LeftButton, Qt.NoModifier) == "zoom"
        finally:
            QTest.keyRelease(v, Qt.Key_F3)
        assert v.accion_raton(Qt.LeftButton, Qt.NoModifier) is None     # soltar la tecla lo devuelve a seleccionar
        atajo = QKeyEvent(QEvent.ShortcutOverride, Qt.Key_F2, Qt.NoModifier)
        QApplication.sendEvent(v, atajo)
        assert atajo.isAccepted()                      # con Inventor, F2 navega en el visor y no dispara Renombrar
        c.esquema_raton = "fusion"
        atajo = QKeyEvent(QEvent.ShortcutOverride, Qt.Key_F2, Qt.NoModifier)
        atajo.ignore()
        QApplication.sendEvent(v, atajo)
        assert not atajo.isAccepted()                  # con los demás estilos, F2 sigue siendo Renombrar
        QTest.keyPress(v, Qt.Key_F3)
        assert v._tecla_nav is None
        QTest.keyRelease(v, Qt.Key_F3)
    finally:
        c.esquema_raton = original
    opciones = [clave for _pag, _pad, _tit, _desc, filas in pr.PAGINAS for f in filas
                if f[0] == "general/raton" for clave, _texto in f[3]]
    assert opciones == ["omnicad", "fusion", "alias", "inventor", "powermill", "solidworks", "tinkercad"]
    from omnicad.api.herramientas_preferencias import _OPCIONES
    assert _OPCIONES["general/raton"] == ("fusion", opciones)


def test_p157_los_temas_estan_en_apariencia_y_lo_grisado_dice_por_que():
    """P-157: los temas van en «Apariencia» (como Fusion), no en «General»; Idioma y Orientación, grisados, explican su
    motivo en el tooltip (capturas a 1024×700 en evidencias/p157_2026-11-16)."""
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from omnicad.ui.preferencias import PAGINAS
    filas = {p[0]: [f[0] for f in p[4]] for p in PAGINAS}
    assert "general/tema" in filas["mis_temas"] and "general/tema" not in filas["general"]
    assert next(p[1] for p in PAGINAS if p[0] == "mis_temas") == "apariencia"
    from omnicad.ui.preferencias import _MOTIVO_UNICA
    assert {f[1] for p in PAGINAS if p[0] == "general" for f in p[4] if f[2] == "combo" and len(f[3]) == 1} <= set(_MOTIVO_UNICA)


@pytest.fixture
def apariencia(prefs):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.preferencias import DialogoPreferencias

    app = QApplication.instance() or QApplication([])
    dlg = DialogoPreferencias(prefs, inicial="apariencia")
    dlg.show()
    dlg.activateWindow()
    try:
        assert QTest.qWaitForWindowActive(dlg)
        yield app, dlg
    finally:
        dlg.close()


def test_b925_el_combo_oculto_no_responde_a_flechas(apariencia):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QToolButton

    app, dlg = apariencia
    combo = dlg.controles["general/tema"]
    inicial = combo.currentData()
    cambios = []
    dlg.tema_elegido.connect(cambios.append)
    dlg.buscar.setFocus()
    QTest.keyClicks(app.focusWidget(), "tema")
    QTest.keyClick(app.focusWidget(), Qt.Key_Left)
    assert dlg.buscar.cursorPosition() == 3
    assert not combo.hasFocus()
    # Entrega dirigida al combo oculto: aísla el cambio sin foco observado en Windows.
    QTest.keyClick(combo, Qt.Key_Down)
    assert combo.currentData() == inicial
    assert not cambios

    tarjeta = next(b for b in dlg.selector_temas.findChildren(QToolButton) if b.property("clave_tema") != inicial)
    tarjeta.setFocus()
    assert tarjeta.hasFocus()
    QTest.keyClick(app.focusWidget(), Qt.Key_Space)
    assert combo.currentData() == tarjeta.property("clave_tema")


@pytest.mark.parametrize("porcentaje", [80, 121, 150])
def test_b926_se_puede_teclear_el_porcentaje_exacto(apariencia, prefs, porcentaje):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QSpinBox

    app, dlg = apariencia
    dlg.arbol.setCurrentItem(dlg._items["letras"])
    app.processEvents()
    tamano = dlg.controles["interfaz/tamano_pct"]
    entrada = dlg.findChild(QSpinBox, "tamano_texto") or tamano
    entrada.setFocus()
    QTest.keyClick(app.focusWidget(), Qt.Key_A, Qt.ControlModifier)
    QTest.keyClicks(app.focusWidget(), str(porcentaje))
    QTest.keyClick(app.focusWidget(), Qt.Key_Tab)
    assert tamano.value() == porcentaje
    assert prefs["interfaz/tamano_pct"] == porcentaje
    if porcentaje == 121:
        entrada.setFocus()
        QTest.keyClick(app.focusWidget(), Qt.Key_Up)
        assert tamano.value() == entrada.value() == 126
        QTest.keyClick(app.focusWidget(), Qt.Key_Down)
        assert tamano.value() == entrada.value() == 121
        QTest.mouseClick(dlg.b_aceptar, Qt.LeftButton)
        assert not dlg.isVisible()
        assert prefs.q.value("interfaz/tamano_pct", type=int) == 121


def test_loop2_ayuda_por_campo_y_buscador_dentro_de_la_tarjeta(prefs):
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.preferencias import DialogoPreferencias

    QApplication.instance() or QApplication([])
    dlg = DialogoPreferencias(prefs, inicial="general")
    dlg.show()
    try:
        control = dlg.controles["general/puente_codigo"]      # arma la página Avanzado al pedirla
        assert "Python" in control.toolTip()
        assert "100 s" in control.whatsThis()
        assert dlg.controles["general/autoguardado_min"].toolTip()
        assert dlg.buscar.parentWidget().objectName() == "contenedor_arbol_preferencias"
    finally:
        dlg.close()


@pytest.fixture
def qapp_prefs():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_b1172_aceptar_sin_editar_no_borra_atajos_ni_cinta(prefs, qapp_prefs):
    from omnicad.ui.preferencias import DialogoPreferencias
    prefs["atajos/teclas"] = '{"medir": "Ctrl+Alt+M"}'
    prefs["cinta/personal"] = '{"SÓLIDO/FAVORITAS": ["medir"]}'
    prefs["cinta/catalogo"] = '{"agujero": {"visible": false}}'
    claves = ("atajos/teclas", "cinta/personal", "cinta/catalogo")
    antes = {k: prefs[k] for k in claves}
    for pagina in ("atajos", "cinta"):
        dlg = DialogoPreferencias(prefs, inicial=pagina)
        dlg._aceptar()
        assert {k: prefs[k] for k in claves} == antes, pagina
        dlg.deleteLater()


def test_b1187_los_botones_de_espacio_piden_archivo(prefs, qapp_prefs, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    from omnicad.ui.preferencias import DialogoPreferencias
    pedidos = []
    for metodo in ("getSaveFileName", "getOpenFileName"):     # cancelar el selector: ruta vacía
        monkeypatch.setattr(QFileDialog, metodo, lambda *a, m=metodo: pedidos.append(m) or ("", ""))
    dlg = DialogoPreferencias(prefs, inicial="general")
    antes = {k: prefs.q.value(k) for k in prefs.q.allKeys()}
    dlg.b_exportar_espacio.click()
    dlg.b_importar_espacio.click()
    assert pedidos == ["getSaveFileName", "getOpenFileName"]
    assert {k: prefs.q.value(k) for k in prefs.q.allKeys()} == antes
    dlg.deleteLater()


def _atajos(prefs):
    from omnicad.ui.preferencias import DialogoPreferencias
    dlg = DialogoPreferencias(prefs, inicial="atajos")
    return dlg, dlg.controles["atajos/teclas"]


def test_b1176_sin_fila_elegida_los_controles_nacen_apagados_y_fabrica_no_lanza(prefs, qapp_prefs):
    dlg, p = _atajos(prefs)
    assert not (p.editor.isEnabled() or p.b_quitar.isEnabled() or p.b_fabrica.isEnabled())
    p._fabrica()                      # el manejador no consulta el catálogo con None
    p.b_fabrica.click()
    dlg.deleteLater()


def test_b1174_filtrar_deja_sin_efecto_la_fila_oculta(prefs, qapp_prefs):
    dlg, p = _atajos(prefs)
    p.arbol.setCurrentItem(p.items["extruir"])
    p.buscar.setText("medir")
    assert p._clave() is None and not p.editor.isEnabled() and not p.b_quitar.isEnabled()
    p.b_quitar.click()                # apagado: no borra el atajo de Extruir, ya oculto
    assert p.value() == "{}"
    p.buscar.setText("zxyzz")         # cero resultados: sigue apagado
    assert p._clave() is None and not p.editor.isEnabled()
    dlg.deleteLater()


def test_b1177_con_choque_aplicar_y_aceptar_dicen_lo_mismo(prefs, qapp_prefs, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    dlg, p = _atajos(prefs)
    p.arbol.setCurrentItem(p.items["medir"])
    p.editor.setKeySequence("E")      # la de Extruir
    motivo = p.aviso.text()
    assert "Extruir" in motivo
    assert not dlg.b_aplicar.isEnabled() and dlg.b_aplicar.toolTip() == motivo
    avisos = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: avisos.append(a[2]))
    dlg._aceptar()
    assert avisos and motivo in avisos[0] and "rango" not in avisos[0]
    p._poner("medir", "")             # resuelto el choque, Aplicar vuelve
    assert dlg.b_aplicar.isEnabled()
    dlg.deleteLater()
