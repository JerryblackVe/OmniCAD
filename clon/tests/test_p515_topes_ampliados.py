"""P-515 · SDK 1.55: topes más altos (1000 dibujos, 16 controles flotantes, tabla 16×1000, gráfico de 500 valores y 4
tipos, barra de 12 botones). El tope de 5 campos visibles de una tarjeta NO cambia (regla de UX)."""
import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from omnicad import sdk, sdk_interfaz, sdk_vista
from omnicad.ui.panel_plugins import contenido


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def test_la_version_ofrece_los_topes_nuevos():
    assert sdk.ofrece("topes_ampliados")


def test_mil_dibujos_si_y_mil_uno_no():
    uno = sdk.Marcas(((0, 0, 0),))
    assert len(sdk_vista.validar([uno] * 1000)) == 1000
    with pytest.raises(ValueError, match="hasta 1000"):
        sdk_vista.validar([uno] * 1001)


def test_dieciseis_controles_flotantes_si_y_diecisiete_no():
    def campos(n):
        return [("a", "A", "longitud", {"visor": tuple(sdk.EnVista((0, 0, i)) for i in range(n))})]
    sdk_vista.validar_controles("Tarjeta", campos(16), sdk.tipos_seleccion)
    with pytest.raises(ValueError, match="hasta 16"):
        sdk_vista.validar_controles("Tarjeta", campos(17), sdk.tipos_seleccion)


def test_tabla_de_16_columnas_por_1000_filas():
    tabla = sdk.Tabla([f"c{i}" for i in range(16)], [tuple(range(16))] * 1000)
    assert len(tabla.columnas) == 16 and len(tabla.filas) == 1000
    for columnas, filas in ((17, 1), (1, 1001)):
        with pytest.raises(ValueError, match="16 columnas y hasta 1000 filas"):
            sdk.Tabla(["a"] * columnas, [(1,) * columnas] * filas)


def test_grafico_de_500_valores_y_sus_cuatro_tipos():
    etiquetas, valores = [str(i) for i in range(500)], [float(i % 7) for i in range(500)]
    tipos = {}
    for tipo in ("barras", "lineas", "puntos", "area"):
        tipos[tipo] = sdk.Grafico(etiquetas, valores, tipo=tipo).a_dict()["kind"]
    assert tipos == {"barras": "bar", "lineas": "line", "puntos": "scatter", "area": "area"}
    with pytest.raises(ValueError, match="1 a 500"):
        sdk.Grafico(etiquetas + ["x"], valores + [1.0])
    with pytest.raises(ValueError, match="barras o lineas o puntos o area"):
        sdk.Grafico(["x"], [1], tipo="torta")


def test_barra_de_12_botones():
    assert sdk_interfaz.TOPE_BOTONES == 12


def _pintados(qapp, tipo):
    """Cuántos píxeles de la zona del gráfico no son del fondo."""
    w = contenido([sdk.Grafico(["a", "b", "c", "d"], [1, 5, 2, 8], tipo=tipo)])
    w.resize(300, 200)
    w.show()
    imagen = w.grab().toImage()
    fondo = QColor(imagen.pixelColor(1, 1)).rgb()
    n = sum(1 for x in range(imagen.width()) for y in range(imagen.height()) if imagen.pixelColor(x, y).rgb() != fondo)
    w.close()
    return n


def test_el_panel_dibuja_puntos_y_area(qapp):
    lineas, puntos, area = (_pintados(qapp, t) for t in ("lineas", "puntos", "area"))
    assert 0 < puntos < lineas < area        # solo puntos < puntos y rectas < además el relleno
