"""P-231: con varios elegidos en el navegador, renombrar uno (F2 o doble clic) los renombra a todos."""
import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from omnicad import api
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva


@pytest.fixture(scope="module")
def ventana(tmp_path_factory):
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    app = QApplication.instance() or QApplication([])
    prefs = QSettings(str(tmp_path_factory.mktemp("p231") / "prefs.ini"), QSettings.IniFormat)
    v = VentanaPrincipal(prefs=Preferencias(prefs))
    v.resize(1280, 800)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


@pytest.fixture
def v(ventana):
    doc = Documento()
    for i, nombre in enumerate(("Mango", "Placa", "anillo")):
        doc.agregar(OpPrimitiva(doc.nuevo_id(), f"Caja{i + 1}", forma="caja", x=i * 40, ancho=20, largo=20, alto=20))
        doc.set_propiedad([f"op{i + 1}.c1"], "nombre", nombre)
    ventana.set_documento(doc)
    QApplication.processEvents()
    ventana.navegador.item("__cuerpos__").setExpanded(True)
    QApplication.processEvents()
    return ventana


def nombres(v):
    return [v.nombre_cuerpo(c) for c in v.doc.estado_final.cuerpos.values()]


def clic(v, clave, mod=Qt.NoModifier):
    arbol = v.navegador.arbol
    punto = arbol.visualItemRect(v.navegador.item(clave)).center()
    QTest.mouseClick(arbol.viewport(), Qt.LeftButton, mod, punto)
    QApplication.processEvents()
    return punto


def escribir(v, texto):
    editor = v.navegador.arbol.viewport().findChild(QLineEdit)
    assert editor is not None and editor.isVisible()
    editor.selectAll()
    QTest.keyClicks(editor, texto)
    QTest.keyClick(editor, Qt.Key_Return)
    QApplication.processEvents()


def elegir_dos(v):
    a, b, _c = v.doc.estado_final.cuerpos
    clic(v, a)
    QTest.qWait(QApplication.doubleClickInterval() + 50)     # que no cuente como doble clic ni clic lento
    clic(v, b, Qt.ControlModifier)
    return a, b


def test_f2_renombra_todos_en_un_paso(v):
    elegir_dos(v)
    pasos = len(v.doc._deshacer)
    v.acciones["renombrar"].trigger()
    escribir(v, "anillos")
    assert nombres(v) == ["anillos", "anillos", "anillo"]
    assert len(v.doc._deshacer) == pasos + 1
    otro = Documento.desde_dict(v.doc.a_dict())
    assert [c.nombre for c in otro.estado_final.cuerpos.values()] == ["anillos", "anillos", "anillo"]
    v.doc.deshacer()
    assert nombres(v) == ["Mango", "Placa", "anillo"]


def test_doble_clic_conserva_la_seleccion_y_renombra_todos(v):
    a, b = elegir_dos(v)
    QTest.qWait(QApplication.doubleClickInterval() + 50)
    arbol = v.navegador.arbol
    punto = QPoint(arbol.visualItemRect(v.navegador.item(a)).center())
    QTest.mouseClick(arbol.viewport(), Qt.LeftButton, Qt.NoModifier, punto)    # como el mouse: clic y doble clic
    QTest.mouseDClick(arbol.viewport(), Qt.LeftButton, Qt.NoModifier, punto)
    QApplication.processEvents()
    escribir(v, "tapa")
    assert nombres(v) == ["tapa", "tapa", "anillo"]


def test_con_uno_solo_sigue_igual(v):
    a, _b, _c = v.doc.estado_final.cuerpos
    clic(v, a)
    v.acciones["renombrar"].trigger()
    escribir(v, "Tirador")
    assert nombres(v) == ["Tirador", "Placa", "anillo"]


def test_nombre_invalido_no_deja_texto_falso(v, monkeypatch):
    avisos = []
    monkeypatch.setattr(v, "mensaje", lambda texto, *_: avisos.append(texto))
    a, _b = elegir_dos(v)
    v.acciones["renombrar"].trigger()
    escribir(v, "op9")                       # con forma de id: se rechaza entero
    assert nombres(v) == ["Mango", "Placa", "anillo"]
    assert v.navegador.item(a).text(0) == "Mango"
    assert avisos[-1] == "✖ No se pudo renombrar: probá otro nombre" and len(avisos[-1]) <= 60      # UX-9


@pytest.mark.parametrize("otro", ["boceto", "plano"])
def test_cuerpo_con_boceto_o_plano_toman_el_mismo_nombre(v, otro):
    s = api.Sesion(v.doc)
    assert api.llamar(s, "create_sketch", {"plane": "xy"})["ok"] if otro == "boceto" else \
        api.llamar(s, "create_construction_plane", {"plane": "XY", "offset": 50})["ok"]
    paso = v.doc.operaciones[-1].id
    QApplication.processEvents()
    v.navegador.revelar(paso)
    QApplication.processEvents()
    a = next(iter(v.doc.estado_final.cuerpos))
    clic(v, a)
    QTest.qWait(QApplication.doubleClickInterval() + 50)
    clic(v, paso, Qt.ControlModifier)
    v.acciones["renombrar"].trigger()
    escribir(v, "base")
    assert nombres(v)[0] == "base" and v.doc.operacion(paso).nombre == "base"


def test_api_rename_con_lista_es_un_paso(v):
    s = api.Sesion(v.doc)
    pasos = len(v.doc._deshacer)
    r = api.llamar(s, "rename", {"target": ["Mango", "Placa", "op3"], "new_name": "Mango"})
    assert r["ok"], r
    assert [h["kind"] for h in r["result"]["renamed"]] == ["body", "body", "feature"] and not r["avisos"]
    assert nombres(v)[:2] == ["Mango", "Mango"] and v.doc.operacion("op3").nombre == "Mango"
    assert len(v.doc._deshacer) == pasos + 1
    assert not api.llamar(s, "rename", {"target": [], "new_name": "x"})["ok"]
    antes = v.doc.a_dict()
    assert not api.llamar(s, "rename", {"target": ["op1.c1", "no existe"], "new_name": "x"})["ok"]
    assert v.doc.a_dict() == antes
