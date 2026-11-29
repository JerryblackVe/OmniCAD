"""FL-8c: la lista de fuentes se muestra como lista (no como menú emergente) con una regla de la hoja global, no con un
setStyleSheet por combo (con 185 familias costaba ~900 ms la 1.ª vez que se veía Preferencias › Apariencia)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_combo_de_fuentes_es_lista_por_la_hoja_global_y_sin_hoja_propia(app):
    from omnicad.ui import preferencias as pref, temas
    c = pref._combo_fuentes("Segoe UI", familias=[f"Familia {i}" for i in range(40)])
    assert c.styleSheet() == ""                       # un setStyleSheet por combo pulía los 185 ítems: ~900 ms
    assert c.property("lista_corta") is True
    assert 'QComboBox[lista_corta="true"] { combobox-popup: 0; }' in temas.qss_activo()
