"""TARJETAS-1: B-1415 (rueda sobre un combo), B-1416 (títulos de la cinta a 1000 px), B-1372 (preferencia H-68 en el
proceso aparte) y B-1376 («Más opciones» en modo Experto es la memoria de UX-16, no un error)."""
import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QToolButton

from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.timeline.documento import Documento
from omnicad.ui.cinta import PESTANAS
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _ventana(tmp_path, modo="simple", parametros=True, ancho=1000, alto=640):
    app = QApplication.instance() or QApplication([])
    prefs = Preferencias(QSettings(str(tmp_path / "preferencias.ini"), QSettings.IniFormat))
    prefs["interfaz/modo"] = modo
    prefs["modelo/parametros_pasos"] = parametros
    v = VentanaPrincipal(crear_documento_ejemplo(), prefs=prefs)
    v.resize(ancho, alto)
    v.show()
    QTest.qWaitForWindowExposed(v)
    for _ in range(5):
        app.processEvents()
    return v


@pytest.fixture
def ventana(tmp_path):
    v = _ventana(tmp_path)
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    QApplication.processEvents()
    Documento.parametros_de_pasos = True


def test_b1415_la_rueda_sobre_un_combo_de_la_tarjeta_no_cambia_el_valor(ventana):
    p = ventana.ejecutar_comando(CATALOGO["empalme_3d"]())
    QApplication.processEvents()
    combo = next(c for c in p.findChildren(QComboBox) if c.count() > 1)
    antes = combo.currentIndex()
    e = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.NoModifier,
                    Qt.NoScrollPhase, False)
    QApplication.sendEvent(combo, e)
    assert combo.currentIndex() == antes and not e.isAccepted()      # sin aceptar: sube al desplazador del panel


@pytest.mark.parametrize("modo", ["simple", "experto"])
@pytest.mark.parametrize("letra", [100, 120, 150])
def test_b1416_a_1000_px_ningun_grupo_de_la_cinta_queda_en_flecha_sola(tmp_path, modo, letra):
    """TARJETAS-2: también con letra 120 y 150 %. A 150 % Malla y Plástico (11 grupos) no caben en 830 px ni con la palabra
    más corta: ahí solo se exige lo que entra (los demás quedan en «▾» con su nombre en el tooltip)."""
    app = QApplication.instance() or QApplication([])
    prefs = Preferencias(QSettings(str(tmp_path / "preferencias.ini"), QSettings.IniFormat))
    prefs["interfaz/modo"] = modo
    prefs["interfaz/tamano_pct"] = letra
    ventana = VentanaPrincipal(crear_documento_ejemplo(), prefs=prefs)
    try:
        ventana.resize(1000, 640)
        ventana.show()
        QTest.qWaitForWindowExposed(ventana)
        for nombre in [n for n, _ in PESTANAS] + ["BOCETO"]:
            if letra == 150 and nombre in ("MALLA", "PLÁSTICO"):
                continue
            if nombre == "BOCETO":
                ventana.cinta.mostrar_contextual("BOCETO")
            else:
                next(b for b in ventana.cinta.pestanas if b.toolTip() == nombre).click()
            app.processEvents()
            QTest.qWait(30)
            pagina = ventana.cinta.pila.currentWidget()
            titulos = [t for t in pagina.findChildren(QToolButton, "titulo_grupo") if t.isVisible() and t.property("titulo_completo")]
            assert titulos and all(t.text() != "▾" for t in titulos), (nombre, [t.text() for t in titulos])
    finally:
        ventana.doc.modificado = False
        ventana.close()
        ventana.deleteLater()
        app.processEvents()


def test_b1422_los_desplegables_que_quedaban_no_cambian_con_la_rueda():
    """TARJETAS-2: la condición de la Solevación, la fila «repetible» de plugins y el tipo de la biblioteca de roscas."""
    from pathlib import Path
    base = Path(__file__).resolve().parents[1] / "omnicad" / "ui" / "comandos"
    for archivo in ("crear.py", "plugins.py"):
        assert "QComboBox()" not in (base / archivo).read_text(encoding="utf-8"), archivo


def test_b1372_con_la_preferencia_apagada_el_paso_nuevo_no_crea_parametros(tmp_path):
    v = _ventana(tmp_path, parametros=False, ancho=1400, alto=900)
    try:
        assert Documento.parametros_de_pasos is False
        antes = {p.nombre for p in v.doc.parametros}
        p = v.ejecutar_comando(CATALOGO["cilindro"]())
        QTest.qWait(500)
        p.aceptar()
        QTest.qWait(1500)
        assert len(v.doc.operaciones) > 0 and [o.TIPO for o in v.doc.operaciones][-1] == "primitiva"
        assert {x.nombre for x in v.doc.parametros} == antes
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        QApplication.processEvents()
        Documento.parametros_de_pasos = True


def test_b1376_mas_opciones_en_experto_recuerda_lo_que_dejo_la_persona(tmp_path):
    v = _ventana(tmp_path, modo="experto", ancho=1400, alto=900)
    try:
        p = v.ejecutar_comando(CATALOGO["repujado"]())
        QApplication.processEvents()
        assert not p.seccion.abierta                       # primera vez: cerrada
        p.seccion.boton.setChecked(True)                   # la persona la abre…
        p.cancelar()
        QApplication.processEvents()
        p2 = v.ejecutar_comando(CATALOGO["repujado"]())
        QApplication.processEvents()
        assert p2.seccion.abierta                          # …y UX-16 la deja abierta la vez siguiente
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        QApplication.processEvents()


def test_b1372_la_preferencia_viaja_al_proceso_aparte(monkeypatch):
    """Cada pedido al proceso aparte lleva la preferencia y el trabajador la aplica antes de calcular."""
    from omnicad.nucleo import aislado
    visto = {}
    monkeypatch.setattr(aislado, "TRABAJADOR", False)
    monkeypatch.setattr(aislado, "_correr", lambda tarea, tope, datos, esperar=None: visto.update(datos) or {})
    try:
        Documento.parametros_de_pasos = False
        aislado._correr_json("prevuelo_parametros", {"receta": {}}, 1, None)
        assert visto["_parametros_de_pasos"] is False
        Documento.parametros_de_pasos = True
        aislado._fijar_parametros_de_pasos(visto)
        assert Documento.parametros_de_pasos is False and "_parametros_de_pasos" not in visto
    finally:
        Documento.parametros_de_pasos = True
