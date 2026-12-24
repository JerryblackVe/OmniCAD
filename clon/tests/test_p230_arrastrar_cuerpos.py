"""P-230: arrastrar cuerpos del navegador a un grupo, entre grupos y de vuelta a «Cuerpos»."""
import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTreeWidget

from omnicad import api
from omnicad.api.herramientas_navegador import datos_navegador
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva


@pytest.fixture(scope="module")
def ventana(tmp_path_factory):
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    app = QApplication.instance() or QApplication([])
    prefs = QSettings(str(tmp_path_factory.mktemp("p230") / "prefs.ini"), QSettings.IniFormat)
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
    s = api.Sesion(doc)
    for nombre in ("diseño", "FECHA"):
        assert api.llamar(s, "manage_browser", {"action": "create_group", "name": nombre})["ok"]
    QApplication.processEvents()
    ventana.navegador.item("__cuerpos__").setExpanded(True)
    QApplication.processEvents()
    return ventana


def cuerpos(v):
    return list(v.doc.estado_final.cuerpos)


def miembros(v, grupo):
    return datos_navegador(v.doc)["grupos"][grupo]["miembros"]


def punto(v, clave):
    arbol = v.navegador.arbol
    it = v.navegador.item(clave)
    assert it is not None
    arbol.scrollToItem(it)
    return arbol.visualItemRect(it).center()


def elegir(v, clave, mod=Qt.NoModifier):
    QTest.mouseClick(v.navegador.arbol.viewport(), Qt.LeftButton, mod, punto(v, clave))


def arrastrar(v, desde, hasta, soltar=True):
    """Eventos al widget (no el cursor): presionar sobre `desde`, pasar por `hasta` y soltar. True si ahí se acepta."""
    arbol, vp = v.navegador.arbol, v.navegador.arbol.viewport()
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, punto(v, desde))
    destino = QPointF(punto(v, hasta) if isinstance(hasta, str) else hasta)     # el constructor con QPoint está obsoleto
    datos = QMimeData()
    args = (Qt.CopyAction, datos, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(vp, QDragEnterEvent(destino, *args))
    mover = QDragMoveEvent(destino, *args)
    mover.ignore()
    QApplication.sendEvent(vp, mover)
    acepta = mover.isAccepted()
    assert (arbol.destino is not None) == acepta       # se resalta solo lo que acepta
    if soltar and acepta:
        QApplication.sendEvent(vp, QDropEvent(destino, *args))
    else:
        QApplication.sendEvent(vp, QDragLeaveEvent())
    assert arbol.destino is None
    arbol._arrastre = None
    QApplication.processEvents()
    return acepta


def test_arrastrar_uno_a_un_grupo_es_un_paso_de_deshacer(v):
    a, _b, _c = cuerpos(v)
    elegir(v, a)
    pasos = len(v.doc._deshacer)
    assert arrastrar(v, a, "grupo:1")
    assert miembros(v, "grupo:1") == [a]
    assert v.navegador.item(a).parent() == v.navegador.item("grupo:1")
    assert len(v.doc._deshacer) == pasos + 1
    assert miembros_de(Documento.desde_dict(v.doc.a_dict()), "grupo:1") == [a]    # queda en el proyecto
    v.doc.deshacer()
    assert miembros(v, "grupo:1") == []


def miembros_de(doc, grupo):
    return datos_navegador(doc)["grupos"][grupo]["miembros"]


def test_varios_con_ctrl_van_juntos_pasan_de_grupo_y_salen(v):
    a, b, c = cuerpos(v)
    elegir(v, a)
    elegir(v, b, Qt.ControlModifier)
    pasos = len(v.doc._deshacer)
    assert arrastrar(v, b, "grupo:1")
    assert sorted(miembros(v, "grupo:1")) == sorted([a, b]) and len(v.doc._deshacer) == pasos + 1
    elegir(v, a)
    elegir(v, b, Qt.ShiftModifier)
    assert arrastrar(v, a, "grupo:2")                    # de un grupo a otro
    assert miembros(v, "grupo:1") == [] and sorted(miembros(v, "grupo:2")) == sorted([a, b])
    # el grupo vaciado sigue dentro de «Cuerpos»
    assert v.navegador.item("grupo:1").parent() == v.navegador.item("__cuerpos__")
    elegir(v, a)
    assert arrastrar(v, a, "__cuerpos__")                # sacar
    assert miembros(v, "grupo:2") == [b]
    assert v.navegador.item(a).parent() == v.navegador.item("__cuerpos__")
    elegir(v, c)
    assert arrastrar(v, c, b)                            # soltar sobre un cuerpo del grupo = al grupo
    assert sorted(miembros(v, "grupo:2")) == sorted([b, c])


def test_destinos_invalidos_no_aceptan(v):
    a, b, _c = cuerpos(v)
    antes = v.doc.a_dict()
    elegir(v, a)
    for destino in (a, b, "__cuerpos__", "__origen__", "__raiz__", QPoint(5, v.navegador.arbol.viewport().height() - 1)):
        assert not arrastrar(v, a, destino), destino
    assert v.doc.a_dict() == antes


def test_por_api_lo_mismo_mover_entre_grupos_y_sacar(v):
    """MCP/CLI: manage_browser move hace lo que el arrastre."""
    a, b, _c = cuerpos(v)
    s = api.Sesion(v.doc)
    assert api.llamar(s, "manage_browser", {"action": "move", "items": [a, "Placa"], "group": "grupo:1"})["ok"]
    assert miembros(v, "grupo:1") == [a, b]
    assert api.llamar(s, "manage_browser", {"action": "move", "items": [a], "group": "grupo:2"})["ok"]
    assert api.llamar(s, "manage_browser", {"action": "move", "items": [b]})["ok"]
    assert miembros(v, "grupo:1") == [] and miembros(v, "grupo:2") == [a]


def test_un_cuerpo_de_componente_no_entra_en_un_grupo_de_la_raiz(v):
    a, b, _c = cuerpos(v)
    s = api.Sesion(v.doc)
    assert api.llamar(s, "manage_browser", {"action": "move", "items": [b], "group": "grupo:1"})["ok"]
    r = api.llamar(s, "create_component", {"bodies": [a]})
    assert r["ok"], r
    QApplication.processEvents()
    comp = v.doc.estado_final.cuerpos[a].componente
    v.navegador.revelar(a)
    v.navegador.revelar("grupo:1")
    QApplication.processEvents()
    antes = v.doc.a_dict()
    elegir(v, a)
    assert not arrastrar(v, a, "grupo:1")
    assert not arrastrar(v, a, "__cuerpos__")
    assert comp and v.doc.a_dict() == antes


def test_un_arrastre_cancelado_no_deja_nada_pendiente(v, monkeypatch):
    """Con Esc no llega el soltar del mouse: algo arrastrado después desde afuera no puede mover los cuerpos."""
    a = cuerpos(v)[0]
    arbol = v.navegador.arbol
    monkeypatch.setattr(QTreeWidget, "startDrag", lambda *_: None)
    QTest.mousePress(arbol.viewport(), Qt.LeftButton, Qt.NoModifier, punto(v, a))
    arbol.startDrag(Qt.CopyAction)
    destino, datos = QPointF(punto(v, "grupo:1")), QMimeData()
    mover = QDragMoveEvent(destino, Qt.CopyAction, datos, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(arbol.viewport(), mover)
    assert not mover.isAccepted() and arbol.destino is None
