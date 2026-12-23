# -*- coding: utf-8 -*-
"""Panel ASPECTO (MODIFICAR › Aspecto): lo que se elige se ve en el modelo al instante, Cancelar lo descarta y Aceptar lo
escribe en UN paso de deshacer; cuerpos y caras; «En este diseño» con su menú; selector rápido y Editor de materiales."""
from copy import deepcopy
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import api
from omnicad.api import selectores as sl
from omnicad.nucleo import aspectos as asp
from omnicad.timeline import aspectos_doc as ad

from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication


@pytest.fixture(autouse=True)
def usuario(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_ASPECTOS", str(tmp_path / "aspectos.json"))


@pytest.fixture(scope="module")
def app_qt():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def ventana(app_qt, tmp_path_factory):
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    ruta = tmp_path_factory.mktemp("aspecto") / "preferencias.ini"
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(ruta), QSettings.IniFormat)))
    v.resize(1500, 900)
    v.show()
    QTest.qWait(1)
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    QTest.qWait(1)


@pytest.fixture
def v(ventana):
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 100, "width": 60, "height": 20})["ok"]
    assert api.llamar(s, "create_cylinder", {"height": 30, "radius": 10, "x": 90})["ok"]
    ventana.set_documento(s.doc)
    s.doc.modificado = False
    QTest.qWait(20)
    ventana.sesion_aspecto = s
    yield ventana
    if ventana.panel is not None:
        ventana.panel.cancelar()
    ventana._previa_aspecto = {}
    ventana.doc.modificado = False


def _abrir(v):
    from omnicad.ui.comandos import CATALOGO
    v.ejecutar_comando(CATALOGO["aspecto"]())
    assert v.panel is not None and v.panel.comando.CLAVE == "aspecto"
    return v.panel, v.panel.widgets["aspecto"]


def _hit_cuerpo(v, cid):
    from omnicad.ui.comando import hit_desde_ref
    return hit_desde_ref({"tipo": "cuerpo", "cuerpo": cid}, v.doc.estado_final)


def _hit_cara(v, selector, cuerpo):
    from omnicad.ui.comando import hit_desde_ref
    (c, e), = sl.elegir(v.sesion_aspecto, selector, "cara", cuerpo)
    return hit_desde_ref(sl.referencia(c, e), v.doc.estado_final)


def _color_en_el_visor(v, cid):
    return v._apariencias(v.doc.estado_final).get(cid)


def _previsualizar(p):
    p._t_previa.stop()
    p._calcular_previa()


# ---------------------------------------------------------------- el panel
def test_b921_acabados_leen_el_numero_completo_y_avisan_sin_cambiarlo(v):
    from PySide6.QtCore import Qt
    _p, w = _abrir(v)
    w.avanzadas.boton.click()
    v.activateWindow()
    QTest.qWait(10)
    for control, clave in ((w.rugosidad, "aspereza"), (w.metalicidad, "metalico")):
        campo = control.numero.lineEdit()
        for texto, esperado in (("1", 1), ("0,25", 0.25), ("1,0", 1), ("0.6", 0.6),
                                ("-5", None), ("abc", None), ("1,5", None), ("nan", None)):
            antes = control.valor()
            control.numero.setFocus()
            QTest.keyClick(campo, Qt.Key_A, Qt.ControlModifier)
            QTest.keyClicks(campo, texto)
            assert campo.text() == texto
            QTest.keyClick(campo, Qt.Key_Tab)
            assert control.valor() == pytest.approx(antes if esperado is None else esperado)
            assert w.elegido[clave] == pytest.approx(control.valor())
            assert control.error.isVisible() == (esperado is None)
            assert campo.property("error_aspecto") == (esperado is None)


def test_b923_clic_en_el_tono_salta_hasta_el_punto(v):
    from PySide6.QtCore import QPoint, Qt
    _p, w = _abrir(v)
    w.hex.selectAll()
    QTest.keyClicks(w.hex, "#FF0000")
    barra = w.colores.tono
    assert barra.value() == 0
    QTest.mouseClick(barra, Qt.LeftButton, pos=QPoint(3 * barra.width() // 4, barra.height() // 2))
    assert 700 < barra.value() < 800
    r, g, b = w.elegido["color"]
    assert g < 0.05 and b > 0.95 and 0.2 < r < 0.8


def test_el_panel_trae_grilla_chips_buscador_y_en_este_diseno(v):
    p, w = _abrir(v)
    assert set(p.filas_sel) == {"objetos"} and "aplicar_a" not in p.widgets
    assert [w.pestanas.tabText(i) for i in range(w.pestanas.count())] == [
        "Todos", "Metal", "Plástico", "Madera", "Vidrio", "Goma"]
    w.buscador.setText("granito")
    assert w.grilla.count() == 1 and w.grilla.item(0).toolTip() == "Granito - Gris"
    w.buscador.setText("sin resultados")
    assert w.grilla.count() == 0
    w.buscador.setText("")
    assert w.mis.count() == 0 and w.opciones.isAncestorOf(w.mis)
    w.favorito(asp.BIBLIOTECA["Cromo - Pulido"], True)
    assert w.favoritas.count() == 1 and not w.favoritas.item(0).icon().isNull()
    assert w.favoritas.item(0).toolTip() == "Cromo - Pulido"
    assert w.lista.count() == 0 and w.lista.isHidden()


def test_p214_recientes_vacio_guia_hasta_elegir_un_aspecto(v, monkeypatch):
    from PySide6.QtWidgets import QLabel
    from omnicad.ui.aspectos_ui import PanelAspectos

    monkeypatch.setattr(PanelAspectos, "recientes", [])
    _p, w = _abrir(v)
    w.recientes_seccion.boton.click()
    ayuda, = w.recientes_seccion.cuerpo.findChildren(QLabel)
    assert ayuda.isVisible() and not ayuda.wordWrap()
    assert ayuda.fontMetrics().horizontalAdvance(ayuda.text()) <= ayuda.width()
    assert ayuda.text() == "Acá verás tus aspectos."
    assert not w.recientes_grilla.isVisible()
    w.grilla.itemActivated.emit(w.grilla.item(0))
    assert not ayuda.isVisible() and w.recientes_grilla.isVisible() and w.recientes_grilla.count() == 1


def test_p214_colores_sueltos_se_eligen_en_la_biblioteca(v, monkeypatch):
    from omnicad.ui.aspectos_ui import Colores

    rgb = [0.6, 0.2, 0.8]
    monkeypatch.setattr(Colores, "recientes", [rgb])
    _p, w = _abrir(v)
    w.recientes_seccion.boton.click()
    assert not w.recientes_seccion.isAncestorOf(w.colores.recientes_widget)
    w.filtro_colores.click()
    assert not w.grilla.isVisible() and w.colores.recientes_widget.isVisible()
    w.colores._recientes[0].click()
    assert w.elegido["color"] == pytest.approx(rgb, abs=2e-5)
    w.filtro_colores.click()
    assert w.grilla.isVisible() and not w.colores.recientes_widget.isVisible()
    w.pestanas.setCurrentIndex(1)
    assert w.grilla.count() and w.grilla.obtener(w.grilla.item(0))["categoria"] == "Metal"


def test_p214c_esfera_grande_y_muestra_encima_del_cuadro_de_tono(v):
    from itertools import combinations

    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QStyle, QStyleOptionButton
    from omnicad.ui import temas

    p, w = _abrir(v)
    p.set_valor("objetos", [_hit_cuerpo(v, "op1.c1")])
    QTest.qWait(100)
    esfera = w.previa.pixmap().deviceIndependentSize()
    assert esfera.width() == esfera.height() == temas.LADO_PREVIA_ASPECTO
    assert min(w.previa.width(), w.previa.height()) >= temas.LADO_PREVIA_ASPECTO

    boton = w.quitar_color
    assert boton.text() == "Quitar color propio"
    opcion = QStyleOptionButton()
    boton.initStyleOption(opcion)
    contenido = boton.style().subElementRect(QStyle.SE_PushButtonContents, opcion, boton)
    assert boton.fontMetrics().horizontalAdvance(boton.text()) <= contenido.width()

    controles = (w.previa, boton, w.nombre_muestra, w.muestra, w.hex, w.gotero, w.colores.espectro, w.colores.tono)
    assert all(control.isVisible() for control in controles)
    cajas = [QRect(control.mapTo(w, QPoint()), control.size()) for control in controles]
    assert all(w.rect().contains(caja) for caja in cajas)
    assert not any(a.intersects(b) for a, b in combinations(cajas, 2))
    previa, quitar, nombre, muestra, _hex, _gotero, cuadro, barra = cajas
    assert previa.bottom() < quitar.top() and previa.center().x() == quitar.center().x()
    assert quitar.width() >= temas.ANCHO_COLUMNA_PREVIA_ASPECTO
    assert quitar.right() < nombre.left() == cuadro.left() == barra.left()
    assert cuadro.height() >= temas.ALTO_TONO_ASPECTO
    assert cuadro.left() <= muestra.left() and muestra.bottom() < cuadro.top()


def test_p214c_secciones_cerradas_sin_scroll_y_botones_visibles_a_1400_por_900(v, monkeypatch):
    from omnicad.ui.aspectos_ui import PanelAspectos
    from omnicad.ui.render import VentanaRender

    nombre = "Vidrio - Transparente"
    monkeypatch.setattr(PanelAspectos, "recientes", [asp.buscar(nombre)])
    assert api.llamar(v.sesion_aspecto, "set_appearance", {"bodies": ["op1.c1"], "appearance": nombre})["ok"]
    tam = v.size()
    render = VentanaRender(v.doc)
    try:
        for ventana in (v, render):
            ventana.resize(1400, 900)
            ventana.show()
            if ventana is v:
                p, w = _abrir(v)
            else:
                render.mostrar_aspecto()
                p = render.panel_aspecto
                w = p.widgets["aspecto"]
            secciones = (w.avanzadas, w.recientes_seccion, w.modelo)
            assert not any(seccion.abierta for seccion in secciones)
            QTest.qWait(100)
            assert ventana.width() == 1400 and ventana.height() == 900
            assert p.desplazador.horizontalScrollBar().maximum() == 0
            assert p.desplazador.verticalScrollBar().maximum() == 0
            for seccion in secciones:
                seccion.boton.setChecked(True)
            QTest.qWait(100)
            assert w.recientes_grilla.isVisible() and w.lista.isVisible()
            assert w.rugosidad.isVisible() and w.metalicidad.isVisible()
            assert w.rugosidad.mapTo(w, w.rugosidad.rect().topLeft()).y() == (
                w.metalicidad.mapTo(w, w.metalicidad.rect().topLeft()).y())
            assert not w.opciones.abierta and not w.colores.brillo.isVisible() and not w.opacidad.isVisible()
            for boton in (p.boton_cancelar, p.boton_ok):
                assert boton.isVisible() and not p.desplazador.isAncestorOf(boton)
                assert p.rect().contains(boton.geometry())
            p.cancelar()
    finally:
        render.close()
        v.resize(tam)


def test_lo_elegido_se_ve_al_instante_y_cancelar_lo_descarta(v):
    p, w = _abrir(v)
    p.set_valor("objetos", [_hit_cuerpo(v, "op1.c1")])
    antes = _color_en_el_visor(v, "op1.c1")
    w.elegir(asp.buscar("Hormigón - Liso"), desde_biblioteca=True)
    _previsualizar(p)
    assert _color_en_el_visor(v, "op1.c1") == pytest.approx(asp.BIBLIOTECA["Hormigón - Liso"]["color"])
    assert "apariencia" not in v.doc.propiedades.get("op1.c1", {}) and not v.doc.modificado   # el documento no se tocó
    w.elegir(asp.buscar("Granito - Gris"), desde_biblioteca=True)                           # otro: cambia sin Aceptar
    _previsualizar(p)
    assert _color_en_el_visor(v, "op1.c1") == pytest.approx(asp.BIBLIOTECA["Granito - Gris"]["color"])
    p.cancelar()
    assert _color_en_el_visor(v, "op1.c1") == antes and v._previa_aspecto == {}
    assert ad.lista(v.doc) == [] and not v.doc.modificado and v.panel is None


def test_aceptar_aplica_a_los_cuerpos_en_un_solo_paso_de_deshacer(v):
    p, w = _abrir(v)
    p.set_valor("objetos", [_hit_cuerpo(v, "op1.c1"), _hit_cuerpo(v, "op2.c1")])
    w.elegir(asp.buscar("Mármol - Blanco"), desde_biblioteca=True)
    p.aceptar()
    assert v.panel is None and v._previa_aspecto == {}
    cuerpos, caras = ad.usos(v.doc, "asp1")
    assert sorted(cuerpos) == ["op1.c1", "op2.c1"] and ad.buscar(v.doc, "asp1")["nombre"] == "Mármol - Blanco"
    assert _color_en_el_visor(v, "op2.c1") == pytest.approx(asp.BIBLIOTECA["Mármol - Blanco"]["color"])
    v.doc.deshacer()                                                   # todo lo que hizo Aceptar, de una
    assert ad.lista(v.doc) == [] and "apariencia" not in v.doc.propiedades.get("op1.c1", {})


def test_aplicar_a_caras_pinta_solo_la_cara_en_vivo_y_al_aceptar(v):
    p, w = _abrir(v)
    p.set_valor("objetos", [_hit_cara(v, ">Z", "op1.c1")])
    w.elegir(asp.buscar("Pintura - Brillante (Rojo)"), desde_biblioteca=True)
    _previsualizar(p)
    rojo = tuple(asp.BIBLIOTECA["Pintura - Brillante (Rojo)"]["color"])
    assert [(c, color) for c, _v, _n, color in v.visor.caras_pintadas] == [("op1.c1", pytest.approx(rojo))]
    assert len(v.visor.caras_pintadas[0][1]) > 0 and _color_en_el_visor(v, "op1.c1") is None        # el cuerpo no cambió
    p.aceptar()
    caras = v.doc.propiedades["op1.c1"]["caras"]
    assert len(caras) == 1 and "apariencia" not in {k for k in v.doc.propiedades["op1.c1"] if k != "caras"}
    assert len(v.visor.caras_pintadas) == 1                              # la cara sigue pintada ya sin el panel
    v.doc.deshacer()
    assert v.visor.caras_pintadas == []


def test_caras_elegidas_antes_de_abrir_se_pintan(v):
    """B-198: la cara preseleccionada se recibe en el campo visible."""
    v._seleccionar([_hit_cara(v, ">Z", "op1.c1")])
    p, w = _abrir(v)
    assert [h["tipo"] for h in p.valores["objetos"]] == ["cara"]
    assert p._a_la_vista(p._por_clave["objetos"])
    w.elegir(asp.buscar("Pintura - Brillante (Rojo)"), desde_biblioteca=True)
    p.aceptar()
    assert v.panel is None and len(v.doc.propiedades["op1.c1"]["caras"]) == 1


def _ventana_en_el_visor(visor, desde, hasta):
    """Arrastre con el botón izquierdo como una persona: apretar, varios movimientos, soltar (eventos al widget)."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    def ev(tipo, p, boton, botones):
        p = QPointF(*p)
        QApplication.sendEvent(visor, QMouseEvent(tipo, p, visor.mapToGlobal(p), boton, botones, Qt.NoModifier))
    ev(QEvent.MouseButtonPress, desde, Qt.LeftButton, Qt.LeftButton)
    for k in range(1, 6):
        ev(QEvent.MouseMove, [a + (b - a) * k / 5 for a, b in zip(desde, hasta, strict=True)], Qt.NoButton, Qt.LeftButton)
    ev(QEvent.MouseButtonRelease, hasta, Qt.LeftButton, Qt.NoButton)


def test_ventana_dentro_de_aspecto_suma_caras_a_un_cuerpo(v):
    """H-72: en Fusion, arrastrar una ventana dentro del comando elige de una lo que encierra (no hace falta un clic
    por cara: en el video del 2026-11-05 hicieron ~30 para pintar cinco letras)."""
    v.visor.encuadrar()
    QTest.qWait(10)
    esquinas = ((3, 3), (v.visor.width() - 3, v.visor.height() - 3))
    p, w = _abrir(v)
    assert v.visor.ventana_en_comando
    assert v._elegido_en_navegador("op1.c1")
    _ventana_en_el_visor(v.visor, *esquinas)
    assert [h["tipo"] for h in p.valores["objetos"]] == ["cuerpo"] + ["cara"] * 9
    _ventana_en_el_visor(v.visor, *esquinas)                                  # otra vez: no duplica ni quita
    assert len(p.valores["objetos"]) == 10
    w.elegir(asp.buscar("Pintura - Brillante (Rojo)"), desde_biblioteca=True)
    p.aceptar()
    assert len(v.doc.propiedades["op1.c1"]["caras"]) == 6 and not v.visor.ventana_en_comando


def test_seleccion_de_pintura_dentro_de_aspecto_suma_lo_que_toca(v):
    """H-72: SELECCIONAR › Selección de pintura (tecla 3) también anda con el comando abierto: elige para su campo."""
    import numpy as np
    v.visor.encuadrar()
    QTest.qWait(10)
    p, _w = _abrir(v)
    v.acciones["sel_pintura"].trigger()
    assert v.visor.modo == "sel_pintura"
    (a, b), _ok = v.visor.puntos_pantalla(np.array([[0, 0, 20.0], [90, 0, 30.0]]))   # arriba de la caja y del cilindro
    _ventana_en_el_visor(v.visor, tuple(map(float, a)), tuple(map(float, b)))
    assert {h["tipo"] for h in p.valores["objetos"]} == {"cara"}
    assert {h["ref"]["cuerpo"] for h in p.valores["objetos"]} == {"op1.c1", "op2.c1"}
    v.acciones["sel_pintura"].trigger()                                       # otra vez: vuelve a la selección común
    assert v.visor.modo is None


def _clic_en_el_visor(visor, pos, doble=False, mods=None, boton=None):
    """Clic izquierdo como una persona. Doble: Qt manda press, release, press, doble clic y release (registro del
    2026-11-05: cada doble clic de Gerardo dejó dos «clic»)."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    def ev(tipo, boton, botones):
        q = QPointF(*pos)
        QApplication.sendEvent(visor, QMouseEvent(tipo, q, visor.mapToGlobal(q), boton, botones, mods or Qt.NoModifier))
    boton = boton or Qt.LeftButton
    ev(QEvent.MouseMove, Qt.NoButton, Qt.NoButton)
    ev(QEvent.MouseButtonPress, boton, boton)
    ev(QEvent.MouseButtonRelease, boton, Qt.NoButton)
    if doble:
        ev(QEvent.MouseButtonPress, Qt.LeftButton, Qt.LeftButton)
        ev(QEvent.MouseButtonDblClick, Qt.LeftButton, Qt.LeftButton)
        ev(QEvent.MouseButtonRelease, Qt.LeftButton, Qt.NoButton)


def test_placa_con_letras_pinta_enteras_solo_las_unidas_al_cuerpo(v):
    """B-200: doble clic no suelta la cara. B-916: solo las letras unidas pasan a negro."""
    import numpy as np
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 120, "width": 40, "height": 2, "name": "Placa"})["ok"]
    for i, x in enumerate((-40, -20, 0, 20, 40)):                # unidas las pares, sueltas las impares
        extra = {"operation": "join", "target": "Placa"} if i % 2 == 0 else {}
        assert api.llamar(s, "create_box", {"length": 10, "width": 16, "height": 4, "z": 2, "x": x, **extra})["ok"]
    v.set_documento(s.doc)
    QTest.qWait(20)
    v.visor.encuadrar()
    QTest.qWait(10)
    arriba = v.visor.puntos_pantalla(np.array([[x, 0, 6.0] for x in (-40, -20, 0, 20, 40)]))[0]
    p, w = _abrir(v)
    for k, pos in enumerate(arriba):                              # la cara de arriba de cada letra
        _clic_en_el_visor(v.visor, tuple(map(float, pos)), doble=k % 2 == 1)
    assert len(p.valores["objetos"]) == 5
    w.elegir(asp.buscar("Plástico - Brillante (Blanco)"), desde_biblioteca=True)
    p.aceptar()
    pintadas = ad.caras_con_aspecto(v.doc, v.doc.estado_final)
    blanco = pytest.approx(asp.BIBLIOTECA["Plástico - Brillante (Blanco)"]["color"])
    assert len(pintadas) == 5 and all(rgb == blanco for _c, _r, rgb in pintadas)
    assert len(v.visor.caras_pintadas) == 5
    p, w = _abrir(v)
    assert v._elegido_en_navegador("op1.c1")
    assert [h["ref"]["cuerpo"] for h in p.valores["objetos"]] == ["op1.c1"]
    w.elegir(asp.buscar("Plástico - Brillante (Negro)"), desde_biblioteca=True)
    _previsualizar(p)
    assert len(v.visor.caras_pintadas) == 2
    p.aceptar()
    assert not v.doc.propiedad("op1.c1", "caras")
    assert v.doc.propiedad("op1.c1", "apariencia") == asp.buscar("Plástico - Brillante (Negro)")["color"]
    v.doc.deshacer()
    assert v.doc.propiedad("op1.c1", "apariencia") is None


def test_b916_pintar_caja_reemplaza_dos_colores_de_cara_en_previa_y_al_aceptar(v):
    cid = "op1.c1"
    s = v.sesion_aspecto
    for cara, color in ((">Z", "#ff0000"), ("<Z", "#0000ff")):
        assert api.llamar(s, "set_appearance", {"body": cid, "faces": cara, "color": color})["ok"]
    assert len(v.visor.caras_pintadas) == 2
    antes = deepcopy(v.doc.a_dict())
    v.seleccionar_cuerpos([cid])
    p, w = _abrir(v)
    assert [h["ref"] for h in p.valores["objetos"]] == [{"tipo": "cuerpo", "cuerpo": cid}]
    w.colores.cambiado.emit([0.0, 1.0, 0.0])
    _previsualizar(p)
    assert _color_en_el_visor(v, cid) == pytest.approx((0, 1, 0))
    assert not v.visor.caras_pintadas
    assert v.doc.a_dict() == antes
    p.aceptar()
    muestras = api.llamar(s, "pick_appearance", {"body": cid, "faces": "%PLANE"})["result"]["samples"]
    assert [(m["source"], m["appearance"]["color"]) for m in muestras] == [("body", "#00ff00")] * 6
    v.doc.deshacer()
    assert v.doc.a_dict() == antes


def test_b916_quitar_color_de_cuerpo_se_habilita_con_color_propio_de_cara(v):
    cid = "op1.c1"
    p, w = _abrir(v)
    p.set_valor("objetos", [_hit_cuerpo(v, cid)])
    assert not w.quitar_color.isEnabled()
    p.cancelar()

    s = v.sesion_aspecto
    assert api.llamar(s, "set_appearance", {"body": cid, "faces": ">Z", "color": "#ff0000"})["ok"]
    antes = deepcopy(v.doc.a_dict())
    p, w = _abrir(v)
    p.set_valor("objetos", [_hit_cuerpo(v, cid)])
    assert w.quitar_color.isEnabled()
    w.quitar_color.click()
    _previsualizar(p)
    assert not w.quitar_color.isEnabled() and not v.visor.caras_pintadas
    assert v.doc.a_dict() == antes
    p.aceptar()
    assert not v.doc.propiedad(cid, "caras")
    v.doc.deshacer()
    assert v.doc.a_dict() == antes


def test_ventana_y_pintura_no_pasan_el_maximo_del_campo(v):
    """Revisión de H-72: un campo de 2 no recibe 9 caras de una ventana."""
    v.visor.encuadrar()
    QTest.qWait(10)
    p, _w = _abrir(v)
    p._por_clave["objetos"].maximo = 2
    try:
        _ventana_en_el_visor(v.visor, (3, 3), (v.visor.width() - 3, v.visor.height() - 3))
        assert len(p.valores["objetos"]) == 2
    finally:
        p._por_clave["objetos"].maximo = None


def test_material_fisico_desde_la_ventana_da_masa_y_color(v):
    """MODIFICAR › Material físico como una persona: elegir el cuerpo, el material en la lista y Aceptar. La masa sale de
    la densidad y, sin aspecto propio, el cuerpo se ve del color del material."""
    from PySide6.QtCore import Qt
    from omnicad.nucleo.analisis import TABLA_MATERIALES
    from omnicad.ui.comandos import CATALOGO
    v._seleccionar([_hit_cuerpo(v, "op1.c1")])
    v.ejecutar_comando(CATALOGO["material_fisico"]())
    p = v.panel
    lista = p.widgets["material"]
    lista.setCurrentIndex(lista.findData("ABS"))                      # lo que hace elegir en la lista desplegable
    QTest.mouseClick(p.boton_ok, Qt.LeftButton)
    assert v.panel is None and v.doc.propiedad("op1.c1", "material") == "ABS"
    r = api.llamar(api.Sesion(v.doc), "get_physical_properties", {"bodies": ["op1.c1"]})["result"]["bodies"][0]
    assert r["mass_g"] == pytest.approx(100 * 60 * 20 * 1.06e-3, rel=1e-6)
    assert _color_en_el_visor(v, "op1.c1") == pytest.approx(TABLA_MATERIALES["ABS"]["color"])
    v.doc.deshacer()
    assert v.doc.propiedad("op1.c1", "material") is None


def test_ocultar_el_cuerpo_oculta_su_cara_pintada(v):
    _ = api.llamar(v.sesion_aspecto, "set_appearance", {"faces": ">Z", "body": "op1.c1", "color": "#ff0000"})
    v._refrescar_visibilidad()
    assert [c for c, *_r in v.visor.caras_pintadas] == ["op1.c1"]
    v._ojo("op1.c1")
    assert v.visor.caras_pintadas == []
    v._ojo("op1.c1")
    assert len(v.visor.caras_pintadas) == 1


def test_editar_en_este_diseno_cambia_el_color_en_vivo_y_aceptar_lo_guarda(v):
    aspecto = "Plástico - Mate (Gris)"
    assert api.llamar(v.sesion_aspecto, "set_appearance", {"bodies": ["op1.c1"], "appearance": aspecto})["ok"]
    assert api.llamar(v.sesion_aspecto, "set_appearance", {"body": "op2.c1", "faces": ">Z", "appearance": aspecto})["ok"]
    original = _color_en_el_visor(v, "op1.c1")
    p, w = _abrir(v)
    assert w.lista.count() == 1 and w.usados == {"asp1"}
    selector = w.editar("asp1")
    selector.cambiado.emit({"color": [0.0, 0.5, 1.0]})                   # lo que hace el espectro o los RGB
    _previsualizar(p)
    assert _color_en_el_visor(v, "op1.c1") == pytest.approx([0.0, 0.5, 1.0])          # lo ven los cuerpos que lo usan
    assert v.visor.caras_pintadas[0][-1] == pytest.approx([0.0, 0.5, 1.0])
    assert ad.buscar(v.doc, "asp1")["color"] == list(original)                      # el diseño todavía no cambió
    p.aceptar()
    assert ad.buscar(v.doc, "asp1")["color"] == [0.0, 0.5, 1.0] and v.doc.propiedad("op1.c1", "apariencia") == [0.0, 0.5, 1.0]
    assert v.doc.propiedades["op2.c1"]["caras"][0]["apariencia"] == [0.0, 0.5, 1.0]
    v.doc.deshacer()
    assert v.doc.propiedad("op1.c1", "apariencia") == pytest.approx(original)


def test_editar_cancelar_vuelve_atras(v):
    api.llamar(v.sesion_aspecto, "set_appearance", {"bodies": ["op1.c1"], "appearance": "Goma - Negra"})
    original = _color_en_el_visor(v, "op1.c1")
    p, w = _abrir(v)
    w.editar("asp1").cambiado.emit({"color": [1.0, 1.0, 0.0]})
    _previsualizar(p)
    assert _color_en_el_visor(v, "op1.c1") == pytest.approx([1.0, 1.0, 0.0])
    p.cancelar()
    assert _color_en_el_visor(v, "op1.c1") == pytest.approx(original)
    assert v.doc.propiedad("op1.c1", "apariencia") == list(original)


def test_menu_de_en_este_diseno_duplicar_suprimir_copiar_y_favoritos(v):
    api.llamar(v.sesion_aspecto, "set_appearance", {"bodies": ["op1.c1"], "appearance": "Hormigón - Liso"})
    p, w = _abrir(v)
    copia = w.duplicar("asp1")
    assert copia["nombre"] == "Hormigón - Liso (1)" and copia["id"].startswith("nuevo") and w.lista.count() == 2
    assert w.suprimir("asp1") is False                                   # lo usa op1.c1: no se puede sacar
    assert w.suprimir(copia["id"]) is True and w.lista.count() == 1
    assert w.copiar_en_mis(w.entrada("asp1")) == "Hormigón - Liso (1)"     # el nombre de la biblioteca ya está tomado
    assert "Hormigón - Liso (1)" in asp.cargar_usuario()["mis"]
    assert w.copiar_en_mis(w.entrada("asp1")) == "Hormigón - Liso (2)"     # y una copia nunca pisa a otra
    w.favorito(w.entrada("asp1"), True)
    assert asp.cargar_usuario()["favoritos"] == ["Hormigón - Liso"]
    copia = w.duplicar("asp1")
    p.set_valor("objetos", [_hit_cuerpo(v, "op2.c1")])
    w.elegir(copia["id"])
    p.aceptar()                                                          # el duplicado entra al diseño y se asigna
    assert [a["nombre"] for a in ad.lista(v.doc)] == ["Hormigón - Liso", "Hormigón - Liso (1)"]
    assert v.doc.propiedad("op2.c1", "aspecto") == "asp2"


def test_quitar_y_suprimir_saca_el_aspecto_de_todos_y_lo_borra_en_un_paso(v):
    """H-74: «Unassign and Delete» de Fusion (clic derecho › Quitar y suprimir): el aspecto se saca de todos los cuerpos
    y caras que lo usan y se borra del diseño, en UN paso de deshacer."""
    api.llamar(v.sesion_aspecto, "set_appearance", {"bodies": ["op1.c1"], "appearance": "Hormigón - Liso"})
    antes = list(v.doc.propiedad("op1.c1", "apariencia"))
    p, w = _abrir(v)
    assert w.usados == {"asp1"} and w.suprimir("asp1") is False          # Suprimir sigue gris: lo usa op1.c1
    assert w.quitar_y_suprimir("asp1") is True and w.lista.count() == 0
    _previsualizar(p)
    assert _color_en_el_visor(v, "op1.c1") is None                        # la vista ya lo saca
    assert ad.buscar(v.doc, "asp1") is not None and v.doc.propiedad("op1.c1", "apariencia") == pytest.approx(antes)
    p.aceptar()
    assert ad.lista(v.doc) == [] and not v.doc.propiedades.get("op1.c1", {}).get("apariencia")
    assert _color_en_el_visor(v, "op1.c1") is None
    v.doc.deshacer()                                                      # un solo paso de deshacer para las dos cosas
    assert ad.buscar(v.doc, "asp1") is not None and ad.usos(v.doc, "asp1")[0] == ["op1.c1"]
    assert v.doc.propiedad("op1.c1", "apariencia") == pytest.approx(antes)


def test_el_menu_de_en_este_diseno_ofrece_quitar_y_suprimir(v):
    api.llamar(v.sesion_aspecto, "set_appearance", {"bodies": ["op1.c1"], "appearance": "Hormigón - Liso"})
    _p, w = _abrir(v)
    acciones = {a.text(): a for a in w._menu_de_diseno("asp1").actions()}
    assert acciones["Suprimir"].isEnabled() is False and acciones["Quitar y suprimir"].isEnabled() is True


def test_editar_uno_de_la_biblioteca_deja_una_copia_en_el_diseno(v):
    p, w = _abrir(v)
    selector = w.editar_de_biblioteca(asp.buscar("Acero - Pulido"))
    assert selector is not None and w.elegido["id"].startswith("nuevo") and w.lista.count() == 1
    selector.cambiado.emit({"color": [0.2, 0.2, 0.9], "nombre": "Acero azul"})
    assert w.elegido["nombre"] == "Acero azul" and w.elegido["color"] == [0.2, 0.2, 0.9]
    assert asp.BIBLIOTECA["Acero - Pulido"]["color"] != [0.2, 0.2, 0.9]
    p.set_valor("objetos", [_hit_cuerpo(v, "op1.c1")])
    p.aceptar()
    assert ad.buscar(v.doc, "Acero azul")["origen"] == "biblioteca" and v.doc.propiedad("op1.c1", "aspecto") == "asp1"


def test_aceptar_sin_nada_elegido_avisa_y_no_cierra(v):
    p, w = _abrir(v)
    p.aceptar()
    assert v.panel is p and "Elegí un aspecto" in p.mensaje.text()
    w.elegir(asp.buscar("Goma - Gris"), desde_biblioteca=True)
    p.aceptar()
    assert v.panel is p and "Elegí los cuerpos o caras" in p.mensaje.text()


def test_el_color_hex_de_siempre_sigue_funcionando(v):
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos import CATALOGO
    cmd = CATALOGO["aspecto"]()
    ctx = ContextoComando(v.doc)
    valores = {c.clave: c.defecto for c in cmd.campos(ctx)} | {"objetos": [_hit_cuerpo(v, "op1.c1")], "hex": "#ff0000"}
    cmd.aplicar(valores, ctx)
    assert v.doc.propiedad("op1.c1", "apariencia") == [1.0, 0.0, 0.0] and ad.lista(v.doc) == []
    with pytest.raises(Exception, match="#rrggbb"):
        cmd.aplicar(valores | {"hex": "rojo"}, ctx)


def test_p213_hex_numeros_avanzados_y_esfera(v):
    p, w = _abrir(v)
    p.set_valor("objetos", [_hit_cuerpo(v, "op1.c1")])
    w.elegir(asp.buscar("Plástico - Brillante (Azul)"), desde_biblioteca=True)
    assert w.nombre_muestra.text() == "Plástico - Brillante (Azul)"
    assert w.hex.text() == "#124DC7" and not w.previa.pixmap().isNull()
    assert not hasattr(w, "renderizar") and not hasattr(w, "tiempo_real")
    assert w.gotero.text() == "" and not w.gotero.icon().isNull()
    assert w.gotero.toolTip() == "Gotero (Espacio): copiar un aspecto o un color de pantalla. Esc cancela."

    w.hex.textEdited.emit("rojo")
    assert w.error_hex.isVisible() and w.hex.property("error_aspecto")
    w.hex.textEdited.emit("#2C5CFF")
    assert not w.error_hex.isVisible() and w.elegido["color"] == pytest.approx([44 / 255, 92 / 255, 1])
    assert w.colores.color() == pytest.approx(w.elegido["color"], abs=2e-5)
    assert w.colores.brillo_numero.value() == 1.0
    w.colores.brillo_numero.setValue(0.76)
    assert w.colores.brillo.value() == 760
    w.colores.opacidad_numero.setValue(0.35)
    assert w.opacidad.value() == 35 and w.elegido["transparencia"] == pytest.approx(0.65)
    w.rugosidad.numero.setValue(0.30)
    w.metalicidad.numero.setValue(1.0)
    assert w.elegido["aspereza"] == pytest.approx(0.30) and w.elegido["metalico"] == 1.0
    _previsualizar(p)
    assert v.visor.opacidad["op1.c1"] == pytest.approx(0.35)

    anterior = w.previa.pixmap().cacheKey()
    w._personalizar(color=[1, 0, 0])
    assert w.previa.pixmap().cacheKey() != anterior
    anterior = w.previa.pixmap().cacheKey()
    w._personalizar(color=[0, 1, 0])
    assert w.previa.pixmap().cacheKey() != anterior

    assert w.recientes_grilla.item(0).toolTip() == "Plástico - Brillante (Azul)"
    assert w.modelo.titulo == "En este modelo (0)"
    p.aceptar()
    _p, w = _abrir(v)
    assert w.modelo.titulo == "En este modelo (1)"


def test_p213_cuadro_de_saturacion_y_brillo_con_tono_aparte(v):
    from PySide6.QtCore import QPoint, Qt

    _p, w = _abrir(v)
    w.elegir(asp.buscar("Plástico - Brillante (Azul)"), desde_biblioteca=True)
    e = w.colores.espectro
    assert e.tono_aparte and e.accessibleName() == "Saturación y brillo"
    tono = e.h
    QTest.mouseClick(e, Qt.LeftButton, pos=QPoint(round(e.width() * 0.75), round(e.height() * 0.25)))
    assert e.h == tono and e.s == pytest.approx(0.75, abs=0.02) and e.v == pytest.approx(0.75, abs=0.02)
    assert w.colores.brillo_numero.value() == pytest.approx(round(e.v, 2))
    imagen = e.grab().toImage()
    assert min(imagen.pixelColor(2, 2).getRgb()[:3]) > 220             # blanco: saturación cero, brillo uno
    assert max(imagen.pixelColor(e.width() - 3, e.height() - 3).getRgb()[:3]) < 35  # negro: brillo cero
    w.colores.tono.setValue(0)
    assert e.h == 0 and e.s == pytest.approx(0.75, abs=0.02) and e.v == pytest.approx(0.75, abs=0.02)
    rojo = e.grab().toImage().pixelColor(e.width() - 3, 2)
    assert rojo.red() > 180 and rojo.green() < 80 and rojo.blue() < 80


def test_b920_deslizantes_cambian_acabados_de_cuerpo_y_cara_en_previa(v):
    from PySide6.QtCore import Qt

    p, w = _abrir(v)
    cara = _hit_cara(v, ">Z", "op1.c1")
    p.set_valor("objetos", [cara, _hit_cuerpo(v, "op2.c1")])
    w.elegir(asp.buscar("Plástico - Brillante (Azul)"), desde_biblioteca=True)
    _previsualizar(p)
    antes = deepcopy(v._previa_aspecto["acabados"]["op2.c1"])
    guardado = deepcopy(v.doc.propiedades)
    w.avanzadas.boton.click()
    QTest.keyClick(w.rugosidad.barra, Qt.Key_End)
    QTest.keyClick(w.metalicidad.barra, Qt.Key_End)
    _previsualizar(p)
    acabados = v._previa_aspecto
    assert antes["rugosidad"] < 1 and antes["metalico"] < 1
    cuerpo = acabados["acabados"]["op2.c1"]
    assert cuerpo["rugosidad"] == cuerpo["metalico"] == 1
    assert list(acabados["acabados_caras"].values()) == [cuerpo]
    assert v.doc.propiedades == guardado
    p.cancelar()
    assert not v._previa_aspecto


# ---------------------------------------------------------------- selector rápido y Editor de materiales
def test_selector_rapido_espectro_muestras_y_deslizadores_emiten_cambios(v):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from omnicad.ui.aspectos_ui import SelectorRapido
    sel = SelectorRapido()
    sel.cargar(asp.BIBLIOTECA["Plástico - Brillante (Azul)"])
    vistos = []
    sel.cambiado.connect(vistos.append)
    sel.colores.brillo.setValue(200)
    assert max(vistos[-1]["color"]) == pytest.approx(0.2, abs=0.001)
    sel.aspereza.numero.setValue(0.8)
    sel.reflectancia.barra.setValue(500)
    assert vistos[-2] == {"aspereza": 0.8} and vistos[-1]["reflectancia"] == pytest.approx(0.5)
    sel.profundidad.numero.setValue(1.5)
    assert vistos[-1] == {"profundidad": 1.5, "translucidez": True}
    sel.menu_colores.actions()[0].trigger()                                 # «Bibliotecas de color» › Blanco
    assert vistos[-1]["color"] == [1.0, 1.0, 1.0] and sel.colores.recientes[0] == [1.0, 1.0, 1.0]
    sel.show()
    sel.resize(sel.sizeHint())
    evento = QMouseEvent(QMouseEvent.MouseButtonPress, QPointF(40, 30), QPointF(40, 30), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    sel.colores.espectro.mousePressEvent(evento)
    sel.colores.espectro.mouseReleaseEvent(evento)
    assert vistos[-1]["color"] != [1.0, 1.0, 1.0] and len(vistos[-1]["color"]) == 3
    assert sel.colores.recientes[0] == vistos[-1]["color"]
    sel.colores._recientes[1].click()
    assert vistos[-1]["color"] == [1.0, 1.0, 1.0]
    avanzada = []
    sel.avanzada.connect(lambda: avanzada.append(1))
    sel.b_avanzada.click()
    assert avanzada == [1]
    sel.close()


@pytest.mark.parametrize("escrito,esperado", [("0.25", 0.25), ("0,25", 0.25), ("1", 1.0)])
def test_los_numeros_del_aspecto_aceptan_punto_y_coma_tecleando(v, escrito, esperado):
    """B-202: con la PC en español, «0.25» tecleado en Aspereza quedaba en 0 (solo entraba la coma)."""
    from PySide6.QtCore import Qt
    from omnicad.ui.aspectos_ui import EditorMateriales, SelectorRapido
    sel = SelectorRapido()
    sel.cargar(asp.BIBLIOTECA["Plástico - Brillante (Azul)"])
    ed = EditorMateriales(asp.BIBLIOTECA["Plástico - Mate (Gris)"])
    ed.g_transl.setChecked(True)                            # la profundidad se escribe con la translucidez prendida
    sel.show()
    ed.show()
    for campo in (sel.aspereza.numero, ed.reflectancia.numero, ed.profundidad):
        campo.setFocus()
        campo.selectAll()                                   # el número (sin el sufijo): lo tipeado lo reemplaza
        QTest.keyClicks(campo, escrito)
        QTest.keyClick(campo, Qt.Key_Tab)
        assert campo.value() == pytest.approx(esperado)
    sel.close()
    ed.close()


def test_editor_de_materiales_en_vivo_aplicar_y_cancelar(v, tmp_path):
    from PIL import Image
    from omnicad.ui.aspectos_ui import EditorMateriales
    ed = EditorMateriales(asp.BIBLIOTECA["Plástico - Mate (Gris)"])
    vistos = []
    ed.cambiado.connect(vistos.append)
    ed.reflectancia.numero.setValue(0.25)
    ed.g_transl.setChecked(True)
    ed.profundidad.setValue(0.4)
    ed.g_emi.setChecked(True)
    ed.luminancia.setValue(300)
    ed.forma.setCurrentText("Nítida")
    ed.anisotropia.numero.setValue(0.5)
    assert {k for d in vistos for k in d} >= {"reflectancia", "translucidez", "profundidad", "emisividad", "luminancia",
                                            "resalte"}
    assert ed.a["resalte"]["forma"] == "Nítida" and ed.a["resalte"]["anisotropia"] == 0.5 and ed.a["luminancia"] == 300
    png = tmp_path / "relieve.png"
    Image.new("L", (8, 8), 90).save(png)
    ed.elegir_imagen("relieve", str(png))
    assert ed.a["relieve"]["archivo"] == "relieve.png" and ed.imagenes["relieve"][0].isChecked()
    ed.aplicar()                                                             # «Aplicar»: este es el punto de vuelta
    ed.reflectancia.numero.setValue(0.9)
    revertidos = []
    ed.revertido.connect(revertidos.append)
    ed.cancelar()                                                            # «Cancelar»: vuelve al último «Aplicar»
    assert revertidos[0]["reflectancia"] == 0.25 and ed.reflectancia.valor() == 0.25 and ed.a["relieve"] is not None
    ed.poner_imagen("relieve", None)
    assert ed.a["relieve"] is None and ed.imagenes["relieve"][1].text() == "(ninguna imagen seleccionada)"


def test_el_editor_abierto_desde_el_selector_cambia_el_modelo_al_instante(v):
    api.llamar(v.sesion_aspecto, "set_appearance", {"bodies": ["op1.c1"], "appearance": "Plástico - Mate (Gris)"})
    p, w = _abrir(v)
    w.editar("asp1").avanzada.emit()
    assert w.editor is not None
    w.editor.color.set_color([0.9, 0.1, 0.1])
    w.editor.cambiado.emit({"color": [0.9, 0.1, 0.1]})
    _previsualizar(p)
    assert _color_en_el_visor(v, "op1.c1") == pytest.approx([0.9, 0.1, 0.1])
    w.editor.cancelar()
    p.cancelar()
    assert v.doc.propiedad("op1.c1", "apariencia") != [0.9, 0.1, 0.1]


def test_el_editor_no_lee_una_imagen_gigante_ni_una_que_no_es_imagen(v, tmp_path, monkeypatch):
    from omnicad.ui.aspectos_ui import EditorMateriales
    ed = EditorMateriales(asp.BIBLIOTECA["Goma - Gris"])
    grande = tmp_path / "enorme.png"
    with open(grande, "wb") as f:
        f.truncate(7 * 1024 * 1024)                                        # 7 MB: pasa el tope sin llenar el disco
    ed.elegir_imagen("relieve", str(grande))
    falsa = tmp_path / "falsa.png"
    falsa.write_bytes(b"esto no es una imagen")
    ed.elegir_imagen("corte", str(falsa))
    assert ed.a["relieve"] is None and ed.a["corte"] is None


def test_p211_gotero_copia_cara_o_cuerpo_sin_cambiar_la_seleccion(v):
    import numpy as np
    from PySide6.QtCore import Qt
    assert api.llamar(v.sesion_aspecto, "set_appearance", {
        "bodies": ["op1.c1"], "appearance": "Goma - Negra"})["ok"]
    assert api.llamar(v.sesion_aspecto, "set_appearance", {
        "body": "op1.c1", "faces": ">Z", "appearance": "Vidrio - Transparente"})["ok"]
    p, w = _abrir(v)
    v.visor.encuadrar()
    pos = tuple(v.visor.puntos_pantalla(np.array([[0, 0, 20.0]]))[0][0])
    p.set_valor("objetos", [_hit_cuerpo(v, "op2.c1")])
    w.gotero.click()
    _clic_en_el_visor(v.visor, pos, mods=Qt.ShiftModifier)
    assert not w.gotero.isChecked()
    assert w.elegido["nombre"] == "Goma - Negra"
    assert [h["ref"]["cuerpo"] for h in p.valores["objetos"]] == ["op2.c1"]
    w.gotero.click()
    _clic_en_el_visor(v.visor, pos)
    assert w.elegido["nombre"] == "Vidrio - Transparente"
    assert w.elegido == next(a for a in ad.lista(v.doc) if a["nombre"] == "Vidrio - Transparente")
    assert w.opacidad.value() < 100 and [h["tipo"] for h in p.valores["objetos"]] == ["cuerpo"]


def test_b912_cursor_y_escape_cancelan_solo_el_gotero(v, app_qt):
    from PySide6.QtCore import QEvent, QPoint, Qt
    from PySide6.QtGui import QKeyEvent

    p, w = _abrir(v)
    w.elegir(asp.buscar("Goma - Negra"))
    antes = deepcopy(w.elegido)
    cursor_anterior = app_qt.overrideCursor()
    w.gotero.click()
    cursor = app_qt.overrideCursor()
    assert cursor is not None and cursor.shape() == Qt.BitmapCursor
    assert cursor.hotSpot() == QPoint(3, 20)
    QApplication.sendEvent(w.buscador, QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
    assert not w.gotero.isChecked() and v.panel is p
    assert w.elegido == antes and app_qt.overrideCursor() == cursor_anterior
    w.gotero.click()
    p.cancelar()
    assert app_qt.overrideCursor() == cursor_anterior


@pytest.mark.parametrize("zona", ["fondo", "tarjeta", "exterior"])
def test_b912_gotero_copia_el_pixel_de_la_pantalla(v, monkeypatch, zona):
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QColor, QPixmap

    p, w = _abrir(v)
    w.elegir(asp.buscar("Vidrio - Transparente"))
    p.set_valor("objetos", [_hit_cuerpo(v, "op2.c1")])
    destino = {"fondo": v.visor, "tarjeta": w.gotero, "exterior": p}[zona]
    global_ = (v.frameGeometry().topLeft() - QPoint(40, 30) if zona == "exterior"
               else destino.mapToGlobal(QPoint(4, 4)))
    if zona == "fondo":
        monkeypatch.setattr(v.visor, "elegir_entidad", lambda *args: None)

    origen = global_ - QPoint(13, 29)
    capturas = []

    class Pantalla:
        def geometry(self):
            return QRect(origen.x(), origen.y(), 500, 300)

        def grabWindow(self, *args):
            capturas.append(args)
            pix = QPixmap(2, 2)
            pix.setDevicePixelRatio(2)
            pix.fill(QColor(17, 85, 221))
            return pix

    def pantalla_en(pos):
        assert pos == global_
        return Pantalla()

    monkeypatch.setattr(QApplication, "screenAt", pantalla_en)
    monkeypatch.setattr(QApplication, "platformName", lambda: "windows")
    w.gotero.click()
    assert p.comando._gestos.cubiertas
    local = destino.mapFromGlobal(global_)
    _clic_en_el_visor(destino, (local.x(), local.y()))
    assert capturas == [(0, 13, 29, 1, 1)]
    assert not w.gotero.isChecked() and not p.comando._gestos.cubiertas
    assert w.elegido["color"] == pytest.approx([17 / 255, 85 / 255, 221 / 255])
    assert w.elegido["transparencia"] == 0 and "id" not in w.elegido
    assert [h["ref"]["cuerpo"] for h in p.valores["objetos"]] == ["op2.c1"]


def test_p211_hover_y_opacidad_sin_rearmar_el_visor(v, monkeypatch):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    p, w = _abrir(v)
    _previsualizar(p)
    assert not p.boton_ok.isEnabled() and "Elegí un aspecto" in p.boton_ok.toolTip()
    assert p.boton_cancelar.geometry().x() < p.boton_ok.geometry().x()
    p.set_valor("objetos", [_hit_cuerpo(v, "op1.c1")])
    w.elegir(asp.buscar("Goma - Negra"))
    w.buscador.setText("Granito")
    item = w.grilla.item(0)
    pos = QPointF(w.grilla.visualItemRect(item).center())
    vp = w.grilla.viewport()
    cambio = QMouseEvent(QEvent.MouseMove, pos, vp.mapToGlobal(pos), Qt.NoButton, Qt.NoButton, Qt.NoModifier)
    with monkeypatch.context() as m:
        reconstrucciones = []
        m.setattr(v.visor, "set_modelo", lambda *args: reconstrucciones.append(args))
        QApplication.sendEvent(vp, cambio)
        _previsualizar(p)
        assert _color_en_el_visor(v, "op1.c1") == pytest.approx(asp.buscar("Granito - Gris")["color"])
        assert w.elegido["nombre"] == "Goma - Negra"
        QApplication.sendEvent(vp, QEvent(QEvent.Leave))
        _previsualizar(p)
        assert _color_en_el_visor(v, "op1.c1") == pytest.approx(w.elegido["color"])
        w.opacidad.setValue(35)
        _previsualizar(p)
        assert v.visor.opacidad["op1.c1"] == pytest.approx(0.35)
        assert not reconstrucciones and not v.doc.modificado
    p.aceptar()
    assert v.doc.propiedad("op1.c1", "acabado")["transparencia"] == pytest.approx(0.65)
    v.doc.deshacer()
    assert "op1.c1" not in v.visor.opacidad


def test_p211_estrella_y_filtro_de_material(v):
    _p, w = _abrir(v)
    w.pestanas.setCurrentIndex(1)
    assert w.grilla.count() and all(w.grilla.obtener(w.grilla.item(i))["categoria"] == "Metal"
                                    for i in range(w.grilla.count()))
    item = w.grilla.item(0)
    nombre = item.toolTip()
    a = w.grilla.obtener(item)
    menu = w._menu_de_biblioteca(a, w.grilla)
    next(b for b in menu.actions() if b.text() == "Añadir a Favoritos").trigger()
    assert w.elegido is None and asp.cargar_usuario()["favoritos"] == [nombre]
    assert w.grilla.item(0).text() == "★" and w.favoritas.item(0).toolTip() == nombre
    w.favorito(a, False)
    assert w.favoritas.count() == 0
    for chip, prefijo in ((4, "Vidrio"), (5, "Goma")):
        w.pestanas.setCurrentIndex(chip)
        assert any(w.grilla.item(i).toolTip().startswith(prefijo) for i in range(w.grilla.count()))


@pytest.mark.parametrize("modo", ["cuerpos", "caras"])
def test_p211_muestra_varios_y_recolorea_solo_la_seleccion(v, modo):
    from PySide6.QtCore import Qt

    cuerpos = ("op1.c1", "op2.c1")
    s = v.sesion_aspecto
    for cid, color in zip(cuerpos, ("#ff0000", "#0000ff"), strict=True):
        destino = {"body": cid, "faces": ">Z"} if modo == "caras" else {"bodies": [cid]}
        assert api.llamar(s, "set_appearance", dict(destino, color=color))["ok"]
    p, w = _abrir(v)
    hits = [_hit_cara(v, ">Z", c) if modo == "caras" else _hit_cuerpo(v, c) for c in cuerpos]
    p.set_valor("objetos", hits)
    img = w.muestra.pixmap().toImage()
    assert img.width() == img.height() == 44 and w.nombre_muestra.text() == "Varios"
    assert img.pixelColor(11, 22).name() == "#ff0000" and img.pixelColor(33, 22).name() == "#0000ff"
    assert not w.copiar.isEnabled() and not w.estrella.isEnabled()
    _previsualizar(p)
    assert not p.boton_ok.isEnabled()                # leer la selección no escribe ni prepara una asignación
    QTest.keyClick(w.colores.tono, Qt.Key_Right)
    elegido = w.elegido["color"]
    assert elegido not in ([1.0, 0, 0], [0, 0, 1.0])
    p.aceptar()
    for cid in cuerpos:
        args = {"body": cid} | ({"face": ">Z"} if modo == "caras" else {})
        assert api.llamar(s, "pick_appearance", args)["result"]["appearance"]["color"] == "#ff0200"
    p, w = _abrir(v)
    p.set_valor("objetos", hits[:1])
    w.elegir(asp.buscar("Goma - Negra"))
    p.aceptar()
    for i, cid in enumerate(cuerpos):
        args = {"body": cid} | ({"face": ">Z"} if modo == "caras" else {})
        a = api.llamar(s, "pick_appearance", args)["result"]["appearance"]
        if i == 0:
            assert a["name"] == "Goma - Negra"
        else:
            assert a["color"] == "#ff0200"


def test_p211_menu_elige_cuerpos_y_caras_que_usan_un_aspecto(v):
    aspecto = "Goma - Negra"
    s = v.sesion_aspecto
    assert api.llamar(s, "set_appearance", {"bodies": ["op1.c1"], "appearance": aspecto})["ok"]
    assert api.llamar(s, "set_appearance", {"body": "op2.c1", "faces": ">Z", "appearance": aspecto})["ok"]
    p, w = _abrir(v)
    menu = w._menu_de_diseno("asp1")
    accion = next(a for a in menu.actions() if a.text() == "Elegir los que lo usan")
    assert accion.isEnabled()
    accion.trigger()
    assert [h["ref"] for h in p.valores["objetos"]] == [
        _hit_cuerpo(v, "op1.c1")["ref"], _hit_cara(v, ">Z", "op2.c1")["ref"]]
    assert w.elegido is None and w.nombre_muestra.text() == aspecto


def test_p211_copiar_favorito_y_exportar_no_reasignan_el_color(v, tmp_path, monkeypatch):
    import json
    from PySide6.QtWidgets import QFileDialog

    s = v.sesion_aspecto
    assert api.llamar(s, "set_appearance", {"bodies": ["op1.c1"], "color": "#a04060"})["ok"]
    antes = s.doc.a_dict()
    p, w = _abrir(v)
    p.set_valor("objetos", [_hit_cuerpo(v, "op1.c1")])
    w.copiar.click()
    w.estrella.click()
    assert w.elegido is None and w.favoritas.count() == 1 and w.mis.count() == 1
    ruta = tmp_path / "exportada.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(ruta), "JSON (*.json)"))
    w._exportar()
    guardada = json.loads(ruta.read_text(encoding="utf-8"))
    assert guardada == asp.cargar_usuario()
    assert guardada["mis"][guardada["favoritos"][0]]["color"] == pytest.approx([160 / 255, 64 / 255, 96 / 255])
    assert s.doc.a_dict() == antes
    w.estrella.click()
    assert w.favoritas.count() == 0 and w.mis.count() == 1


def test_p211_soltar_varias_muestras_usa_el_objetivo_bajo_el_cursor_y_un_deshacer(v):
    import numpy as np
    from PySide6.QtCore import QMimeData, QPointF, Qt
    from PySide6.QtGui import QDragEnterEvent, QDropEvent
    from omnicad.ui.aspectos_ui import MIME_ASPECTO

    v.visor.encuadrar()
    recibia = v.visor.acceptDrops()
    p, w = _abrir(v)
    arriba = v.visor.puntos_pantalla(np.array([[0, 0, 20.0], [90, 0, 30.0]]))[0]
    mime = QMimeData()
    mime.setData(MIME_ASPECTO, b"")

    def soltar(a, pos, mods=Qt.NoModifier):
        w.arrastrado = a
        q = QPointF(*pos)
        entrada = QDragEnterEvent(q, Qt.CopyAction, mime, Qt.LeftButton, mods)
        QApplication.sendEvent(v.visor, entrada)
        evento = QDropEvent(q, Qt.CopyAction, mime, Qt.LeftButton, mods)
        QApplication.sendEvent(v.visor, evento)
        w.arrastrado = None
        return evento.isAccepted()

    assert not soltar(asp.buscar("Goma - Negra"), (-10, -10))
    assert not p.valores.get("pintadas")
    assert p.mensaje.text() == "Soltá sobre una cara o un cuerpo." and p.icono_mensaje.text()
    assert p.filas_sel["objetos"].boton.property("error_aspecto")
    assert soltar(asp.buscar("Vidrio - Transparente"), arriba[0])
    assert soltar(asp.buscar("Goma - Negra"), arriba[0], Qt.ShiftModifier)
    assert not p.filas_sel["objetos"].boton.property("error_aspecto")
    assert soltar(asp.buscar("Vidrio - Transparente"), arriba[1])
    _previsualizar(p)
    assert not v.doc.modificado and p.boton_ok.isEnabled()
    assert _color_en_el_visor(v, "op1.c1") == pytest.approx(asp.buscar("Goma - Negra")["color"])
    (cid, vertices, _, _), = v.visor.caras_pintadas
    assert cid == "op2.c1"
    assert 0 < v.visor._alfa_caras_aspecto[id(vertices)] < 1
    malla = next(m for m in v.visor._mallas if m["id"] == "op2.c1")
    assert len(v.visor._mallas_partidas_aspecto["op2.c1"][1][0]) < len(malla["v"])
    p.aceptar()
    assert v.doc.propiedad("op1.c1", "aspecto") and len(v.doc.propiedad("op2.c1", "caras")) == 1
    assert not v.doc.propiedad("op1.c1", "caras")
    assert v.visor.acceptDrops() == recibia
    v.doc.deshacer()
    assert not ad.lista(v.doc) and not v.visor.caras_pintadas


def _cinco_colores(v):
    cid = "op1.c1"
    selectores = (">Z", "<Z", ">X", "<X")
    colores = ("#bc414a", "#3188cb", "#42a657", "#e6ab41", "#ac63c3")
    s = v.sesion_aspecto
    assert api.llamar(s, "set_appearance", {"bodies": [cid], "color": colores[0]})["ok"]
    for selector, color in zip(selectores, colores[1:], strict=True):
        assert api.llamar(s, "set_appearance", {"body": cid, "faces": selector, "color": color})["ok"]
    return [_hit_cuerpo(v, cid), *(_hit_cara(v, sel, cid) for sel in selectores)], colores


def test_p212_cinco_colores_mezclados_recolorea_y_deshace(v):
    hits, colores = _cinco_colores(v)
    v._seleccionar(hits)
    p, w = _abrir(v)
    assert [h["tipo"] for h in p.valores["objetos"]] == ["cuerpo"] + ["cara"] * 4
    img = w.muestra.pixmap().toImage()
    assert w.nombre_muestra.text() == "Varios"
    assert tuple(img.pixelColor(x, 22).name() for x in (4, 13, 22, 31, 39)) == colores
    anterior = deepcopy(v.doc.a_dict())
    w.elegir(asp.buscar("Goma - Negra"))
    _previsualizar(p)
    negro = pytest.approx(asp.buscar("Goma - Negra")["color"])
    assert _color_en_el_visor(v, "op1.c1") == negro
    assert len(v.visor.caras_pintadas) == 4 and all(rgb == negro for *_, rgb in v.visor.caras_pintadas)
    assert v.doc.a_dict() == anterior
    p.aceptar()
    assert len(ad.usos(v.doc, "asp1")[1]) == 4 and ad.usos(v.doc, "asp1")[0] == ["op1.c1"]
    v.doc.deshacer()
    assert v.doc.a_dict() == anterior


def test_p212_quitar_con_boton_y_clic_derecho_sin_borrar_las_otras_caras(v):
    import numpy as np
    from PySide6.QtCore import Qt
    from omnicad.ui.menu_radial import _Fila

    hits, colores = _cinco_colores(v)
    antes = deepcopy(v.doc.a_dict())
    p, w = _abrir(v)
    p.set_valor("objetos", hits[1:2])
    w.quitar_color.click()
    _previsualizar(p)
    assert w.muestra.pixmap().toImage().pixelColor(22, 22).name() == colores[0]
    assert len(v.visor.caras_pintadas) == 3 and v.doc.a_dict() == antes
    p.cancelar()
    assert v.doc.a_dict() == antes and len(v.visor.caras_pintadas) == 4

    v.visor.encuadrar()
    p, _w = _abrir(v)
    p.set_valor("objetos", hits[:2])
    pos = tuple(v.visor.puntos_pantalla(np.array([[0, 0, 20.0]]))[0][0])
    _clic_en_el_visor(v.visor, pos, boton=Qt.RightButton)
    menu = v._menu_radial
    fila = next(f for f in menu.findChildren(_Fila) if f.texto == "Quitar color propio")
    QTest.mouseClick(fila, Qt.LeftButton)
    QTest.qWait(1)  # el menú cierra antes de ejecutar, en el siguiente turno de Qt
    _previsualizar(p)
    assert _color_en_el_visor(v, "op1.c1") is None and not v.visor.caras_pintadas
    p.aceptar()
    assert v.doc.propiedad("op1.c1", "apariencia") is None and not v.visor.caras_pintadas
    v.doc.deshacer()
    assert v.doc.a_dict() == antes

    p, _w = _abrir(v)  # fuera de la selección, el clic derecho quita solo lo tocado
    p.set_valor("objetos", hits[1:2])
    p.comando.quitar_color(p, hits[2])
    p.aceptar()
    assert [c["ref"] for c in v.doc.propiedades["op1.c1"]["caras"]] == [hits[i]["ref"] for i in (1, 3, 4)]


def test_p212_quitar_color_de_una_copia_recupera_el_original_en_previa(v):
    s = v.sesion_aspecto
    assert api.llamar(s, "set_appearance", {"bodies": ["op1.c1"], "appearance": "Vidrio - Transparente"})["ok"]
    assert api.llamar(s, "move_body", {"body": "op1.c1", "translate": [0, 150, 0], "copy": True})["ok"]
    copia = next(c for c in s.doc.estado_final.cuerpos if c not in ("op1.c1", "op2.c1"))
    assert api.llamar(s, "set_appearance", {"bodies": [copia], "appearance": "Goma - Negra"})["ok"]
    p, w = _abrir(v)
    p.set_valor("objetos", [_hit_cuerpo(v, copia)])
    w.quitar_color.click()
    _previsualizar(p)
    assert _color_en_el_visor(v, copia) == _color_en_el_visor(v, "op1.c1")
    assert v.visor.opacidad[copia] == v.visor.opacidad["op1.c1"]
    assert w.muestra.toolTip() == "Vidrio - Transparente"
    p.aceptar()
    assert _color_en_el_visor(v, copia) == _color_en_el_visor(v, "op1.c1")
    assert v.visor.opacidad[copia] == v.visor.opacidad["op1.c1"]


def test_p213_tarjeta_adaptable_en_simple_y_experto(v):
    from pathlib import Path
    from PySide6.QtWidgets import QDoubleSpinBox
    from omnicad.ui.aspectos_ui import Colores

    tam = v.size()
    fuente = v.prefs["interfaz/tamano_pct"]
    capturas = os.environ.get("OMNICAD_CAPTURAS_P213")
    recientes = Colores.recientes[:]
    try:
        Colores.recientes[:] = [[0.74, 0.25, 0.29], [0.19, 0.53, 0.80]]
        hits, _ = _cinco_colores(v)
        for nombre in ("Cromo - Pulido", "Vidrio - Transparente"):
            asp.marcar_favorito(nombre)
        v.resize(1024, 700)
        for tema, pct, modo in (("claro_moderno", 100, "simple"), ("oscuro_moderno", 100, "experto"),
                                ("claro_moderno", 150, "simple")):
            v.resize(1024, 1000 if pct == 100 else 700)
            v.prefs["interfaz/tamano_pct"] = pct
            v.prefs.q.setValue("interfaz/modo", modo)
            assert not v.aplicar_tema(tema)
            p, w = _abrir(v)
            p.set_valor("objetos", hits)
            for _ in range(1000):  # espera el ajuste diferido, con el tope de 10 s de B-877
                if (p.desplazador.horizontalScrollBar().maximum() == 0
                        and p.desplazador.widget().layout().minimumSize().width() <= p.desplazador.viewport().width()):
                    break
                QTest.qWait(10)
            assert w.opciones.abierta == w.avanzadas.abierta == (modo == "experto")
            assert w.nombre_muestra.text() == "Varios" and w.quitar_color.isVisible()
            assert w.gotero.toolTip() and w.estrella.toolTip() and w.copiar.toolTip() and p.boton_ayuda.toolTip()
            assert not w.gotero.icon().isNull()
            for control in (w.previa, w.gotero, w.hex, w.colores.espectro, w.colores.tono,
                            w.buscador, w.pestanas, w.grilla, w.recientes_seccion, w.modelo):
                assert control.isVisible() and not w.opciones.isAncestorOf(control)
            for control in (w.colores.brillo, w.colores.brillo_numero, w.opacidad, w.colores.opacidad_numero):
                assert w.opciones.isAncestorOf(control) and control.isVisible() == (modo == "experto")
            assert w.opciones.isAncestorOf(w.favoritas) and w.opciones.isAncestorOf(w.mis)
            assert w.rugosidad.isVisible() == w.metalicidad.isVisible() == (modo == "experto")
            assert not w.recientes_seccion.abierta and not w.modelo.abierta
            assert w.modelo.boton.text().startswith("En este modelo (")
            assert all(w.pestanas.rect().contains(w.pestanas.tabRect(i)) for i in range(w.pestanas.count()))
            if pct == 150:
                w.elegir(dict(asp.PREDETERMINADO, nombre="Metal azul anodizado de la biblioteca"))
                QTest.qWait(20)
            assert p.desplazador.horizontalScrollBar().maximum() == 0, (tema, pct)
            assert p.desplazador.widget().layout().minimumSize().width() <= p.desplazador.viewport().width()
            if pct == 100:
                vista = p.desplazador.viewport()
                posiciones = [(s.titulo, s.mapTo(vista, s.rect().bottomLeft()).y(), vista.height())
                              for s in (w.recientes_seccion, w.modelo)]
                assert all(y <= alto for _titulo, y, alto in posiciones), posiciones
            assert not w.recientes_grilla.isVisible()
            assert len(w.colores.ajustes.findChildren(QDoubleSpinBox)) == 2
            assert not p.desplazador.isAncestorOf(p.boton_ok)
            assert p.boton_ok.isVisible() and p.boton_cancelar.isVisible()
            assert p.rect().contains(p.boton_ok.geometry())
            assert p.boton_ok.geometry().x() > p.boton_cancelar.geometry().x()
            if capturas:
                assert QApplication.platformName() == "windows"
                ruta = Path(capturas)
                ruta.mkdir(parents=True, exist_ok=True)
                p.desplazador.verticalScrollBar().setValue(0)
                assert v.grab().save(str(ruta / f"aspecto-concepto-{tema}-{pct}.png"))
                if pct == 150:
                    barra = p.desplazador.verticalScrollBar()
                    barra.setValue(barra.maximum())
                    QTest.qWait(10)
                    assert v.grab().save(str(ruta / "aspecto-concepto-biblioteca-150.png"))
                if modo == "experto":
                    w.elegir(asp.buscar("Aluminio - Anodizado (azul)"), desde_biblioteca=True)
                    w._personalizar(nombre="Metal azul anodizado", color=[44 / 255, 92 / 255, 1],
                                    aspereza=0.3, metalico=1.0)
                    w.opciones.boton.setChecked(False)
                    v.resize(1024, 1000)
                    QTest.qWait(20)
                    p.desplazador.verticalScrollBar().setValue(0)
                    assert v.grab().save(str(ruta / "aspecto-concepto-completo.png"))
                    p._t_reubicar.stop()
                    p.ajustar_alto(2000)             # foto entera; la ventana real sigue usando el alto disponible
                    assert p.grab().save(str(ruta / "aspecto-concepto-tarjeta.png"))
                    v.resize(1024, 700)
                    QTest.qWait(10)
            p.cancelar()
    finally:
        Colores.recientes[:] = recientes
        v.prefs.q.remove("interfaz/modo")
        v.prefs.q.remove("aspecto/mas_opciones")
        v.prefs["interfaz/tamano_pct"] = fuente
        v.aplicar_tema()
        v.resize(tam)


def test_b1183_relieve_y_corte_en_gris_con_su_motivo(v):
    from PySide6.QtWidgets import QLabel
    from omnicad.ui.aspectos_ui import EditorMateriales
    ed = EditorMateriales(asp.BIBLIOTECA["Goma - Gris"])
    assert not ed.imagenes["relieve"][0].isEnabled() and not ed.imagenes["corte"][0].isEnabled()
    textos = [w.text() for w in ed.findChildren(QLabel)]
    assert "No disponible: el relieve aún no se dibuja" in textos and "No disponible: el corte aún no se dibuja" in textos
    assert ed.g_emi.isEnabled()                              # lo demás sigue andando
