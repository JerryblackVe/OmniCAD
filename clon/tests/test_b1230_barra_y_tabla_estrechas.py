"""B-1230 y B-1231: la barra de botones de un plugin y la tabla de un panel de plugin entran en una ventana angosta.
La barra pasa a más filas (no se corta por los dos lados) y la tabla ancha se recorre con su barra horizontal (no
esconde columnas)."""
import os
import pytest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QAction, QIcon, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QTableWidget  # noqa: E402
from omnicad import sdk_interfaz  # noqa: E402
from omnicad.ui.panel_plugins import BarrasPlugins, contenido  # noqa: E402
TITULOS = ["Tabla enorme", "Gráfico de puntos", "Gráfico de área", "Abrir…", "Análisis de accesibilidad",
           "Uniones de animación", "Acerca de OmniCAD", "Activar patrón plano", "Agujero", "Ajustar", "Alinear",
           "Mostrar/ocultar"]
_CAJAS = []


@pytest.fixture(autouse=True)
def _cerrar_cajas():
    """B-1650: lo que queda visible en (2, 2) recibe el `QTest.mouseMove` de las pruebas que siguen en la corrida junta."""
    yield
    while _CAJAS:
        _CAJAS.pop().close()


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])
@pytest.fixture
def barra(qapp):
    acciones = {}
    for i, titulo in enumerate(TITULOS):
        a = QAction(titulo)
        a.setProperty("titulo", titulo)
        if i not in (3, 6, 11):            # como en la app: unos tienen ícono y otros solo el nombre
            lleno = QPixmap(18, 18)
            lleno.fill()
            a.setIcon(QIcon(lleno))
        acciones[f"c{i}"] = a
    b = BarrasPlugins(acciones)
    b._armar([("docena", "Docena", [(c, a) for c, a in acciones.items()])])
    b.acciones_vivas = acciones              # que el test las mantenga vivas
    b.show()
    yield b
    b.close()
    b.deleteLater()
def _ajustar(b, ancho):
    b.ajustar(ancho)
    b.resize(b.sizeHint())
    QApplication.processEvents()
def _fuera(b):
    """Los botones y el × que quedan fuera del rectángulo de la barra."""
    caja = QRect(0, 0, b.width(), b.height())
    return [w.objectName() for w in b.findChildren(type(b.botones[0])) if w.isVisible() and
            not caja.contains(QRect(w.mapTo(b, w.rect().topLeft()), w.size()))]
@pytest.mark.parametrize("ancho", [640, 800, 1100])
def test_la_barra_de_doce_botones_entra_en_la_ventana_angosta(barra, ancho):
    _ajustar(barra, ancho - 16)
    assert barra.width() <= ancho - 16, f"la barra mide {barra.width()} px en una ventana de {ancho}"
    assert not _fuera(barra)
def test_la_barra_vuelve_a_una_fila_al_agrandar_la_ventana(barra):
    _ajustar(barra, 640 - 16)
    assert barra.height() > 40                      # en varias filas
    _ajustar(barra, 5000)
    assert barra.height() < 50 and not _fuera(barra)    # otra vez una sola fila
def test_cada_boton_sigue_con_su_nombre_al_pasar_el_mouse(barra):
    _ajustar(barra, 640 - 16)
    assert [b.toolTip() for b in barra.botones] == [a.toolTip() for a in barra.acciones_vivas.values()]
    assert len(barra.botones) == sdk_interfaz.TOPE_BOTONES
def _tabla(columnas, filas=30):
    bloque = sdk_interfaz.Tabla([f"col{i}" for i in range(columnas)], [tuple(range(f, f + columnas)) for f in range(filas)])
    caja = contenido([bloque])
    caja.setFixedWidth(300)
    caja.show()
    _CAJAS.append(caja)
    QApplication.processEvents()
    return caja, caja.findChild(QTableWidget, "tabla_plugin")
def test_una_tabla_de_16_columnas_muestra_su_barra_horizontal_y_llega_a_la_ultima(qapp):
    _caja, tabla = _tabla(16)
    barra = tabla.horizontalScrollBar()
    assert barra.isVisibleTo(tabla), "6 columnas quedan escondidas sin forma de verlas"
    barra.setValue(barra.maximum())
    QApplication.processEvents()
    fin = tabla.columnViewportPosition(15) + tabla.columnWidth(15)
    assert fin <= tabla.viewport().width() + 1
    assert tabla.horizontalHeader().sectionSize(15) >= 20      # y se lee, no es una raya
def test_una_tabla_angosta_sigue_llenando_el_ancho_sin_barra(qapp):
    _caja, tabla = _tabla(3)
    assert not tabla.horizontalScrollBar().isVisibleTo(tabla)
    assert tabla.columnViewportPosition(2) + tabla.columnWidth(2) >= tabla.viewport().width() - 2
