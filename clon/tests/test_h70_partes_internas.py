# -*- coding: utf-8 -*-
"""H-70: las capas y formas de un SVG/DXF se listan al abrir su fila, se eligen y no se transforman sueltas."""
import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.io_archivos.boceto_archivos import boceto_desde_primitivas
from omnicad.io_archivos.svg import leer_svg
from omnicad.restricciones import ErrorBoceto
from omnicad.restricciones import objetos as ob

SVG = ('<g id="marca"><rect x="10" y="20" width="20" height="10"/><g id="detalle"><circle cx="15" cy="25" r="2"/></g></g>'
       '<path id="aparte" d="M50 50H60V60H50Z"/>')


def _boceto(tmp_path):
    ruta = tmp_path / "logo.svg"
    ruta.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">'
                    + SVG + '</svg>', encoding="utf-8")
    b = boceto_desde_primitivas(leer_svg(ruta))
    return b, ob.raices(b)[0]


def test_partes_de_un_svg_son_un_nivel_por_vez(tmp_path):
    b, raiz = _boceto(tmp_path)
    nivel1 = ob.partes(b, raiz)
    assert {p["name"] for p in nivel1} >= {"marca"} and len(nivel1) >= 2
    marca = next(p for p in nivel1 if p["name"] == "marca")
    assert marca["parts"] >= 1 and marca["curves"] == 5                    # rectángulo (4) + círculo
    assert {p["name"] for p in ob.partes(b, marca["id"])} >= {"detalle"}
    with pytest.raises(ErrorBoceto):
        ob.partes(b, 99999)


def test_mover_una_parte_interna_no_rompe_contorno_ni_relleno(tmp_path):
    """Una parte elegida se mueve con su matriz: sus curvas, sus puntos y los perfiles del objeto siguen iguales."""
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo.perfiles import detectar_boceto
    from omnicad.restricciones import resolver
    b, raiz = _boceto(tmp_path)
    plano = geo.Plano("XY")
    antes = detectar_boceto(b, plano)
    puntos = b.a_dict()["puntos"]
    parte = next(p["id"] for p in ob.partes(b, raiz) if p["name"] == "marca")
    ob.transformar(b, [parte], ob.afin(5, 0))
    despues = detectar_boceto(b, plano)
    assert b.a_dict()["puntos"] == puntos and resolver(b).gdl == 0
    assert len(despues) == len(antes) and sum(p.area for p in despues) == pytest.approx(sum(p.area for p in antes))
    assert all(geo.es_valida(p.cara) for p in despues)


def test_herramienta_list_vector_object_parts(tmp_path):
    ruta = tmp_path / "logo.svg"
    ruta.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">'
                    + SVG + '</svg>', encoding="utf-8")
    s = api.Sesion()
    r = api.llamar(s, "insert_svg", {"path": str(ruta), "plane": "XY"})
    assert r["ok"], r
    oid = r["result"]["object_ids"][0]
    t = api.llamar(s, "list_vector_object_parts", {"object": oid, "limit": 1})
    assert t["ok"] and t["result"]["total"] >= 2 and len(t["result"]["parts"]) == 1 and t["result"]["truncated"]
    assert not api.llamar(s, "list_vector_object_parts", {"object": 99999})["ok"]
    assert not api.llamar(s, "list_vector_object_parts", {"object": oid, "limit": 0})["ok"]


def test_navegador_lista_las_partes_al_abrir_la_fila(tmp_path):
    from omnicad.timeline.documento import Documento
    from omnicad.timeline.operaciones import OpBoceto
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    app = QApplication.instance() or QApplication([])
    b, raiz = _boceto(tmp_path)
    doc = Documento()
    doc.agregar(OpBoceto("sk", "Boceto1", boceto=b, plano="XY"))
    v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1200, 800)
    v.show()
    try:
        v.editar_operacion("sk")
        app.processEvents()
        nav = v.navegador
        fila = nav.item(f"bo:{raiz}")
        assert fila.childCount() == 1 and nav.item(f"bp:{raiz}") is not None        # solo «…» hasta abrirla
        fila.setExpanded(True)
        app.processEvents()
        partes = ob.partes(v.modo_boceto.lienzo.b, raiz)
        assert fila.childCount() == len(partes) and nav.item(f"bp:{raiz}") is None
        marca = next(p for p in partes if p["name"] == "marca")
        assert nav.item(f"bg:{raiz}:{marca['id']}").childCount() == 1                # su propio «…»
        it = nav.item(f"bg:{raiz}:{marca['id']}")                                   # clic de verdad en la capa
        rect = nav.arbol.visualItemRect(it)
        QTest.mouseClick(nav.arbol.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(rect.left() + 60, rect.center().y()))
        app.processEvents()
        assert v.modo_boceto.lienzo.seleccion == [marca["id"]]
        # renombrar la capa rearma la rama y la fila sigue abierta con sus partes
        from omnicad.ui import navegador_boceto
        navegador_boceto.renombrar(v, f"bg:{raiz}:{marca['id']}", "Capa uno")
        app.processEvents()
        assert nav.item(f"bg:{raiz}:{marca['id']}").text(0).startswith("Capa uno")
        assert nav.item(f"bo:{raiz}").isExpanded()
    finally:
        if v.modo_boceto.activo:
            v.modo_boceto.cancelar()
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()
