"""UX-TARJETAS: las tarjetas de comando y los paneles flotantes tienen las esquinas redondeadas (radio mediano)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from omnicad.ui import temas  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def tema_de_fabrica(tmp_path, monkeypatch):
    monkeypatch.setenv(temas.VAR_CARPETA, str(tmp_path / "temas"))
    temas.activar(temas.DEFECTO)
    temas.activar_tipografia()
    yield
    temas.activar(temas.DEFECTO)
    temas.activar_tipografia()


def test_el_qss_de_las_tarjetas_lleva_el_radio_mediano():
    qss = temas.generar_qss(temas.INCLUIDOS[temas.DEFECTO]["colores"])
    assert f"border-radius: {temas.RADIO_MEDIANO}px" in qss
    for selector in ("#panel_comando", "#panel_flotante"):
        regla = next(l for l in qss.splitlines() if l.startswith(selector + " {"))
        assert "border-radius:" in regla, regla


@pytest.mark.parametrize("objeto", ["panel_comando", "panel_flotante", "cinta", "navegador",
                                      "contenido_preferencias", "arbol_preferencias", "menu_grupo_flotante"])
def test_la_mascara_recorta_las_esquinas(qapp, objeto):
    # grab() ignora la máscara en offscreen: se verifica la región, que es lo que recorta en pantalla.
    from PySide6.QtCore import QPoint

    temas.aplicar_a_app(qapp)
    w = QWidget(objectName=objeto)
    w.setAttribute(Qt.WA_StyledBackground, True)
    w.resize(200, 120)
    w.show()
    qapp.processEvents()
    mascara = w.mask()
    assert not mascara.isEmpty()
    assert mascara.contains(QPoint(100, 60))                      # el centro queda
    assert not mascara.contains(QPoint(0, 0))                     # las esquinas quedan recortadas
    assert not mascara.contains(QPoint(199, 0))
    assert not mascara.contains(QPoint(0, 119))
    assert not mascara.contains(QPoint(199, 119))
    # el arco es redondo, no un chaflán: un punto bajo el arco liso (fuera de la recta del chaflán) queda adentro
    radio = {"panel_comando": 8, "panel_flotante": 8, "cinta": 12, "navegador": 12,
             "contenido_preferencias": 12, "arbol_preferencias": 10, "menu_grupo_flotante": 10}[objeto]
    cx = 1 + radio
    px = round(cx - 0.85 * radio * 0.7071)
    assert mascara.contains(QPoint(px, px)), (objeto, px)
    w.resize(220, 140)                                            # redimensionar no debe recursar (setMask redispara Resize)
    qapp.processEvents()
    assert w.mask().contains(QPoint(110, 70)) and not w.mask().contains(QPoint(0, 0))
    w.close()
    w.deleteLater()
