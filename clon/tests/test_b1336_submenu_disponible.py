"""B-1336: el tooltip de un submenú con comandos (el «Patrón» de Superficie) decía «No disponible» y andaba."""
from PySide6.QtWidgets import QApplication

from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.ui.cinta import _FilaMenu, _PanelMenuGrupo
from omnicad.ui.ventana import VentanaPrincipal


def test_b1336_un_submenu_con_comandos_no_dice_no_disponible():
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(crear_documento_ejemplo())
    items = [("sub", "Patrón", [("item", "Extruir", "extruir", "", "extruir")], None),
             ("sub", "Vacío", [], None)]
    panel = _PanelMenuGrupo(v.cinta, v.cinta.espacio, items, "SÓLIDO/CREAR")
    filas = {f.boton.text(): f for f in panel.findChildren(_FilaMenu)}
    assert filas["Patrón"].boton.isEnabled() and "No disponible" not in filas["Patrón"].boton.toolTip()
    assert not filas["Vacío"].boton.isEnabled()      # sin nada adentro sigue gris
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
