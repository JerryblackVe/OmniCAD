"""B-1151: una unión se renombra en el Navegador (menú «Renombrar…», F2 y doble clic), como los demás elementos."""
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMenu

from omnicad import api
from omnicad.timeline.documento import Documento
from omnicad.ui.navegador import ROL_CLAVE
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _ventana(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    doc = Documento()
    s = api.Sesion(doc)
    a = api.llamar(s, "create_box", {"name": "A", "length": 10, "width": 10, "height": 10})["result"]["bodies_created"][0]["id"]
    b = api.llamar(s, "create_box", {"name": "B", "length": 10, "width": 10, "height": 10})["result"]["bodies_created"][0]["id"]
    api.llamar(s, "create_component", {"name": "Base", "bodies": [a], "grounded": True})
    api.llamar(s, "create_component", {"name": "P", "bodies": [b]})
    r = api.llamar(s, "create_joint", {"name": "J", "origin1": ">Z", "body1": b, "origin2": ">Z", "body2": a,
                                       "joint_type": "slider"})
    assert r["ok"], r
    v = VentanaPrincipal(doc=doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    app.processEvents()
    return v


def _union(v):
    return next(it for it in v.navegador._items.values() if it.data(0, 1) == "union" or it.text(0).startswith("J"))


def test_menu_de_la_union_tiene_renombrar_y_renombra(tmp_path, monkeypatch):
    v = _ventana(tmp_path, monkeypatch)
    try:
        nav = v.navegador
        it = _union(v)
        clave = it.data(0, ROL_CLAVE)
        textos = {}

        class MenuFalso(QMenu):                 # el menú real sin abrirlo (exec bloquearía la prueba)
            def exec(self, *a, **k):
                textos.update({x.text(): x for x in self.actions()})

        monkeypatch.setattr("omnicad.ui.navegador.QMenu", MenuFalso)
        nav.arbol.scrollToItem(it)
        nav._menu(nav.arbol.visualItemRect(it).center())
        assert "Renombrar…" in textos
        textos["Renombrar…"].trigger()
        assert nav._renombrando is not None          # la fila quedó editable en el lugar (como F2 y doble clic)
        it.setText(0, "Guía")
        assert v.doc.operacion(clave.split("_")[0]).nombre == "Guía"
    finally:
        v.doc.modificado = False        # sin diálogo de «guardar cambios» al cerrar
        v.close()
