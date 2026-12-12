# -*- coding: utf-8 -*-
"""P-421: «Reorganizar botones» al pie del menú de cada grupo de la cinta (sin entrar a Preferencias)."""
import json
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QSettings, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolButton, QWidget  # noqa: E402

from omnicad.api import cinta_personal as cp  # noqa: E402

SECCION = "SÓLIDO/MODIFICAR"


def _ventana(tmp_path):
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    app = QApplication.instance() or QApplication([])
    prefs = Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat))
    prefs["interfaz/modo"] = "experto"
    ventana = VentanaPrincipal(prefs=prefs)
    app.processEvents()
    return app, ventana


def _zona(cinta):
    """Los botones del grupo que se está reorganizando, en el orden en que se ven."""
    pagina = cinta.pila.widget([n for n, _ in cinta._paginas].index(SECCION.split("/")[0]))
    zona = next(z for z in pagina.findChildren(QWidget, "zona_reorg"))
    botones = sorted(zona.findChildren(QToolButton, "boton_cinta"), key=lambda b: b.x())
    return zona, botones


def _menu_del_grupo(cinta):
    for t in cinta.findChildren(QToolButton, "titulo_grupo"):
        if t.property("seccion_cinta") == SECCION:
            return t.menu()


def test_el_menu_del_grupo_ofrece_reorganizar_al_pie(tmp_path):
    app, ventana = _ventana(tmp_path)
    try:
        ultima = _menu_del_grupo(ventana.cinta).actions()[-1]
        assert ultima.text() == "Reorganizar botones" and ultima.toolTip()
        assert _menu_del_grupo(ventana.cinta).actions()[-2].isSeparator()
        ultima.trigger()
        assert ventana.cinta._reorg == SECCION
    finally:
        ventana.close()
        ventana.deleteLater()


def test_reorganizar_con_teclado_guarda_como_preferencias_y_listo_vuelve_al_menu(tmp_path):
    app, ventana = _ventana(tmp_path)
    cinta = ventana.cinta
    try:
        fabrica = cinta.botones(SECCION)
        cinta.reorganizar(SECCION)
        app.processEvents()
        _, botones = _zona(cinta)
        assert [b.property("clave") for b in botones] == fabrica
        # ← → mueven el botón enfocado un lugar y lo dejan enfocado
        QTest.keyClick(botones[0], Qt.Key_Right)
        esperado = [fabrica[1], fabrica[0], *fabrica[2:]]
        _, botones = _zona(cinta)
        assert [b.property("clave") for b in botones] == esperado
        assert cp.leer(ventana.prefs["cinta/personal"]) == {SECCION: esperado}      # lo mismo que guarda Preferencias › Cinta
        assert ventana.focusWidget() is botones[1]
        QTest.keyClick(botones[1], Qt.Key_Left)         # vuelve a fábrica: ya no difiere
        assert cp.leer(ventana.prefs["cinta/personal"]) == {}
        # un clic no ejecuta el comando mientras se reorganiza
        usado = []
        botones[0].defaultAction().triggered.connect(lambda *_: usado.append(1))
        QTest.mouseClick(_zona(cinta)[1][0], Qt.LeftButton)
        assert usado == []
        # Listo (o Esc) termina: vuelve el título con su menú
        cinta.findChildren(QToolButton, "listo_reorg")[0].click()
        app.sendPostedEvents(None, QEvent.DeferredDelete)       # las páginas viejas mueren después
        assert cinta._reorg is None and not cinta.findChildren(QToolButton, "listo_reorg")
        assert _menu_del_grupo(cinta) is not None
        cinta.reorganizar(SECCION)
        assert cinta._atajo_listo.isEnabled()
        ventana.show()
        ventana.activateWindow()
        QTest.qWaitForWindowActive(ventana)
        QTest.keyClick(ventana, Qt.Key_Escape)
        assert cinta._reorg is None and not cinta._atajo_listo.isEnabled()
    finally:
        ventana.close()
        ventana.deleteLater()


def test_soltar_un_comando_del_menu_entra_en_el_lugar_elegido(tmp_path):
    app, ventana = _ventana(tmp_path)
    cinta = ventana.cinta
    try:
        fabrica = cinta.botones(SECCION)
        libre = next(c for c in cp.SECCIONES["SÓLIDO/CONSTRUIR"] if c not in fabrica)
        cinta.anclar("SÓLIDO", "MODIFICAR", libre, 1)
        assert cinta.botones(SECCION) == [fabrica[0], libre, *fabrica[1:]]
    finally:
        ventana.close()
        ventana.deleteLater()


def _arrastrar_de_verdad():
    """Proceso aparte (plataforma `minimal`, la única que entrega arrastres): press, move y release sobre la zona."""
    import tempfile
    app, ventana = _ventana(Path(tempfile.mkdtemp()))
    cinta, salida = ventana.cinta, []
    ventana.resize(1500, 800)
    ventana.show()
    ventana_nativa = ventana.windowHandle()     # recién existe con la ventana mostrada
    QTest.qWait(300)
    cinta.reorganizar(SECCION)
    QTest.qWait(300)
    fabrica = cinta.botones(SECCION)
    for desde, sobre, dx in ((0, 1, 8), (2, 0, -8), (0, len(fabrica) - 1, 8)):
        cinta.personalizar({}, todas=True)
        QTest.qWait(300)        # que la cinta nueva ya tenga sus botones en su lugar
        zona, botones = _zona(cinta)
        origen = botones[desde].mapTo(ventana, botones[desde].rect().center())
        destino = botones[sobre].mapTo(ventana, botones[sobre].rect().center()) + QPoint(dx, 0)

        def soltar(destino=destino):        # ya dentro de QDrag.exec
            QTest.mouseMove(ventana_nativa, destino - QPoint(3, 0))
            QTest.mouseMove(ventana_nativa, destino)
            QTest.mouseRelease(ventana_nativa, Qt.LeftButton, Qt.NoModifier, destino)

        QTest.mousePress(ventana_nativa, Qt.LeftButton, Qt.NoModifier, origen)
        QTimer.singleShot(200, soltar)
        QTest.mouseMove(ventana_nativa, origen + QPoint(30, 0))
        QTest.qWait(400)
        salida.append([[b.property("clave") for b in _zona(cinta)[1]], cinta.botones(SECCION)])
    print(json.dumps([fabrica, salida]))


def test_arrastrar_un_boton_del_grupo_cambia_el_orden():
    r = subprocess.run([sys.executable, "-c", "from tests.test_p421_reorganizar_botones import _arrastrar_de_verdad as f; f()"],
                       cwd=Path(__file__).parents[1], env={**os.environ, "QT_QPA_PLATFORM": "minimal"},
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-1500:]
    f, salida = json.loads(r.stdout.splitlines()[-1])
    assert all(visto == guardado for visto, guardado in salida)
    assert [g for _, g in salida] == [
        [f[1], f[0], *f[2:]],       # sobre la mitad derecha del vecino: queda después
        [f[2], f[0], f[1], *f[3:]],      # del tercero al principio
        [*f[1:], f[0]]]                  # sobre la mitad derecha del último: al final
