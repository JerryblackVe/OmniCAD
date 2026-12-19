"""B-1097: con el tema claro, el árbol del Navegador se pinta con texto oscuro sobre fondo claro (contraste ≥ 4,5)."""
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QTreeWidget

from omnicad import api
from omnicad.ui import temas
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _luz(c):
    def canal(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * canal(c.red()) + 0.7152 * canal(c.green()) + 0.0722 * canal(c.blue())


def test_arbol_del_navegador_en_claro_se_lee(tmp_path):
    app = QApplication.instance() or QApplication([])
    previo = temas.clave_activa()
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 10})["ok"]
    temas.activar("claro_moderno")
    temas.aplicar_a_app(app)
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.resize(1280, 800)
        v.show()
        app.processEvents()
        arbol = next(t for t in v.findChildren(QTreeWidget) if t.objectName() == "arbol_navegador")
        img = arbol.viewport().grab().toImage()
        pixeles = [img.pixelColor(x, y) for y in range(0, img.height(), 2) for x in range(0, img.width(), 2)]
        fondo = max(set(c.name() for c in pixeles), key=lambda n: sum(c.name() == n for c in pixeles))
        fondo_c = next(c for c in pixeles if c.name() == fondo)
        texto = min(pixeles, key=_luz)
        claro, oscuro = sorted((_luz(fondo_c), _luz(texto)), reverse=True)
        assert (claro + 0.05) / (oscuro + 0.05) >= 4.5
    finally:
        v.doc.modificado = False
        v.close()
        temas.activar(previo)
        temas.aplicar_a_app(app)
        app.processEvents()
