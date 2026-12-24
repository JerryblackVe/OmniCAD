# -*- coding: utf-8 -*-
"""Reparación de Boceto, paso P6 (tarjetas, paleta y cinta): el conflicto en un renglón, H60 a H64, H69, H81, H82, H91,
H94, H95 y H127. Se prueba como un usuario, sobre la ventana y con eventos simulados."""

import re
from pathlib import Path

import pytest

import test_boceto_rep_pantalla as pantalla
from test_boceto_rep_pantalla import _boceto, _clic, _procesar, _tarjeta_de, _teclear, _triangulo_imposible

app_qt, ventana_del_modulo, ventana = pantalla.app_qt, pantalla.ventana_del_modulo, pantalla.ventana

# las que tienen tarjeta propia; «Más opciones» no cuenta
CON_TARJETA = ("mover", "escala", "patron_rectangular", "patron_circular", "simetria", "proyectar", "perfil_giratorio",
               "isoparametrica", "estrella")


@pytest.fixture
def letra_grande(ventana):
    antes = ventana.prefs["interfaz/tamano_pct"]
    ventana.prefs["interfaz/tamano_pct"] = 150
    ventana.aplicar_tema()
    _procesar()
    yield ventana
    ventana.prefs["interfaz/tamano_pct"] = antes
    ventana.aplicar_tema()
    _procesar()


def _tarjeta(v, herramienta):
    if herramienta == "simetria":
        v.modo_boceto.herramienta(herramienta)
        _procesar()
        return v.modo_boceto._paneles["simetria"]
    return _tarjeta_de(v, herramienta)


def _estado(v):
    return v.modo_boceto.paleta.estado


def _un_renglon(etiqueta):
    return etiqueta.heightForWidth(etiqueta.width()) < 2 * etiqueta.fontMetrics().lineSpacing()


# ------------------------------------------------------------ 1: el conflicto entra entero y dice qué hacer
def test_el_conflicto_entra_en_un_renglon_dice_que_hacer_y_el_globo_trae_el_detalle(ventana):
    lz = _boceto(ventana, "seleccionar", _triangulo_imposible)
    lz.resolver()
    lz.conflictos                                              # espera el diagnóstico
    ventana.modo_boceto._cambio()
    _procesar()
    texto = _estado(ventana).text()
    assert re.fullmatch(r"⚠ (Chocan \d+ (cotas|reglas|cosas): quitá una|Una (cota choca: cambiala|regla choca: quitala))\.",
                        texto), texto
    assert _un_renglon(_estado(ventana)) and "cota distancia = 200" in _estado(ventana).toolTip()


@pytest.mark.parametrize(("chocan", "texto"), [((3, 0), "Chocan 3 cotas: quitá una."),
                                                ((0, 2), "Chocan 2 reglas: quitá una."),
                                                ((2, 2), "Chocan 4 cosas: quitá una."),
                                                ((1, 0), "Una cota choca: cambiala."),
                                                ((0, 0), "Algo choca: quitá lo último.")])
def test_el_resumen_del_conflicto(chocan, texto):
    from omnicad.ui.modo_boceto import resumen_conflicto
    assert resumen_conflicto(*chocan) == texto


def test_h91_un_conflicto_en_3d_no_se_tapa(ventana):
    from omnicad.restricciones.solver import ResultadoSolver
    _boceto(ventana)
    paleta = ventana.modo_boceto.paleta
    paleta.set_estado(ResultadoSolver("inconsistente", 0, 1.0), "Chocan: cota d1 = 3.", solo_3d=True)
    assert paleta.estado.text().startswith("⚠ ")


# ------------------------------------------------------------ H60 y H61
@pytest.mark.parametrize("herramienta", ["mover", "patron_rectangular", "simetria", "proyectar"])
def test_h60_aceptar_va_a_la_derecha_de_cancelar(ventana, herramienta):
    from PySide6.QtWidgets import QPushButton
    _boceto(ventana)
    tarjeta = _tarjeta(ventana, herramienta)
    botones = {b.text(): b for b in tarjeta.findChildren(QPushButton) if b.text() in ("Aceptar", "Cancelar")}
    assert botones["Cancelar"].mapTo(tarjeta, botones["Cancelar"].rect().center()).x() \
        < botones["Aceptar"].mapTo(tarjeta, botones["Aceptar"].rect().center()).x()


@pytest.mark.parametrize("herramienta", CON_TARJETA)
def test_h61_cada_tarjeta_tiene_su_ayuda(ventana, herramienta):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLabel
    _boceto(ventana)
    tarjeta = _tarjeta(ventana, herramienta)
    boton = tarjeta.b_ayuda
    ayuda = [e for e in tarjeta.findChildren(QLabel) if e.objectName() == "pie_comando" and e.text()]
    ya = [e for e in ayuda if e.isVisible()]                   # el resultado provisional de Proyectar usa el mismo estilo
    assert boton.isVisible() and boton.text() == "?"
    antes = tarjeta.height()
    QTest.mouseClick(boton, Qt.LeftButton)
    _procesar()
    abierta = [e for e in ayuda if e.isVisible() and e not in ya]
    assert abierta and tarjeta.height() > antes
    assert not re.search(r"driving|datum|Topology|\bU, V\b", abierta[0].text()), abierta[0].text()
    ventana.modo_boceto.herramienta("seleccionar")
    ventana.modo_boceto.herramienta("cota")                    # otra herramienta: arranca cerrada
    assert not ventana.modo_boceto.tarjeta.b_ayuda.isChecked()


def _encimados(tarjeta):
    """Pares de controles a la vista de la tarjeta que se pisan (con la ayuda abierta no puede haber ninguno). Lo que
    el desplazamiento de la tarjeta deja afuera no cuenta: se recorta por sus padres."""
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit

    def a_la_vista(w):
        caja, p = QRect(w.mapTo(tarjeta, w.rect().topLeft()), w.size()), w.parentWidget()
        while p is not tarjeta:
            caja = caja.intersected(QRect(p.mapTo(tarjeta, p.rect().topLeft()), p.size()))
            p = p.parentWidget()
        return caja
    cajas = [(w.text(), a_la_vista(w)) for tipo in (QLabel, QAbstractButton, QLineEdit)
             for w in tarjeta.findChildren(tipo) if w.isVisible() and w.text()]
    return [(a, b) for i, (a, ra) in enumerate(cajas) for b, rb in cajas[i + 1:] if ra.intersects(rb)]


@pytest.mark.parametrize("herramienta", CON_TARJETA)
def test_h61_con_letra_grande_la_ayuda_abierta_no_encima_nada(letra_grande, herramienta):
    from PySide6.QtWidgets import QLabel
    lz = _boceto(letra_grande, "seleccionar", lambda b: b.agregar_circulo((0, 0), 5))
    lz.seleccion = [c for c in lz.b.curvas if c > 0]
    tarjeta = _tarjeta(letra_grande, herramienta)
    tarjeta.b_ayuda.click()
    _procesar()
    assert not _encimados(tarjeta)
    ayuda = next(e for e in tarjeta.findChildren(QLabel) if e.objectName() == "pie_comando" and e.isVisible())
    assert ayuda.height() >= ayuda.heightForWidth(ayuda.width())
    tarjeta.b_ayuda.click()


# ------------------------------------------------------------ H62: palabras simples
def test_h62_el_estado_no_habla_de_grados_de_libertad(ventana):
    _boceto(ventana, "seleccionar", lambda b: b.agregar_circulo((5, 5), 3)).resolver()
    ventana.modo_boceto._cambio()
    assert _estado(ventana).text() == "Todavía se puede mover de 3 maneras."


def test_h62_las_tarjetas_y_los_globos_no_usan_palabras_dificiles(ventana):
    from PySide6.QtWidgets import QComboBox, QLabel, QCheckBox
    _boceto(ventana)
    textos = [a.toolTip() for k, a in ventana.modo_boceto.acciones.items() if not k.startswith("sk_r_")]
    for h in ("perfil_giratorio", "isoparametrica", "desfase", "curva_fusion"):
        t = _tarjeta_de(ventana, h)
        textos += [w.text() for w in t.findChildren(QLabel) + t.findChildren(QCheckBox)]
        textos += [c.itemText(i) for c in t.findChildren(QComboBox) for i in range(c.count())]
    for h in ("texto",):
        ventana.modo_boceto.herramienta(h)
        textos += [w.toolTip() for w in ventana.modo_boceto.caracter.findChildren(type(ventana.modo_boceto.caracter.valor_parametro_texto))]
    paleta = ventana.modo_boceto.paleta
    textos += [paleta.b_buscar_sub.toolTip(), paleta.b_calcular.toolTip()]
    dificil = r"Tolerancia|topolog|\(G[12]\)|^[UV]$|datum|set_parameter|Under-Constrained|Compute Sketch|driving|driven"
    assert not [t for t in textos if re.search(dificil, t)]


# ------------------------------------------------------------ H63: «Ya no pasa» desde H53
def test_h63_la_isoparametrica_de_una_sola_no_muestra_distancia_ni_cantidad(ventana):
    from PySide6.QtWidgets import QAbstractSpinBox
    lz = _boceto(ventana)
    tarjeta = _tarjeta_de(ventana, "isoparametrica")
    assert lz.opciones.get("iso_tipo", "unica") == "unica" and tarjeta.isVisible()
    cajas = [tarjeta.findChild(QAbstractSpinBox, n) for n in ("iso_distancia", "iso_cantidad")]
    assert all(c is not None and not c.isVisibleTo(tarjeta) for c in cajas)


# ------------------------------------------------------------ H64: letra al 150 %
def test_h64_la_paleta_con_boceto_3d_entra_sin_barra_horizontal_y_el_conflicto_en_un_renglon(letra_grande):
    v = letra_grande
    lz = _boceto(v, "seleccionar", _triangulo_imposible)
    paleta = v.modo_boceto.paleta
    paleta.plegar_por_ventana(False)
    paleta.checks["boceto3d"].setChecked(True)
    paleta.plegar_por_ventana(False)
    lz.conflictos
    v.modo_boceto._cambio()
    _procesar()
    assert paleta.opciones.widget().minimumSizeHint().width() <= paleta.opciones.viewport().width()
    assert _un_renglon(paleta.estado), paleta.estado.text()
    paleta.checks["boceto3d"].setChecked(False)


@pytest.mark.parametrize("herramienta", ["mover", "patron_rectangular", "simetria"])
def test_h64_con_letra_grande_los_botones_de_la_tarjeta_no_se_cortan(letra_grande, herramienta):
    from PySide6.QtWidgets import QPushButton
    lz = _boceto(letra_grande, "seleccionar", lambda b: b.agregar_circulo((0, 0), 5))
    lz.seleccion = [c for c in lz.b.curvas if c > 0]
    tarjeta = _tarjeta(letra_grande, herramienta)
    if getattr(tarjeta, "mas", None) is not None:
        tarjeta.mas.boton.click()                              # «Centro de la selección» vive ahí
    _procesar()
    cortados = [(b.text(), b.width(), b.sizeHint().width()) for b in tarjeta.findChildren(QPushButton)
                if b.isVisible() and b.width() < b.sizeHint().width()]
    assert not cortados


# ------------------------------------------------------------ H69: sin mover no hay paso
@pytest.mark.parametrize(("herramienta", "campo", "valor"), [("mover", "dx", "0"), ("mover", "angulo", "360"),
                                                             ("escala", "factor", "1")])
def test_h69_aceptar_sin_cambiar_nada_no_suma_un_paso_de_deshacer(ventana, herramienta, campo, valor):
    lz = _boceto(ventana, "seleccionar", lambda b: b.agregar_circulo((5, 5), 3))
    lz.seleccion = [c for c in lz.b.curvas if c > 0]
    panel = _tarjeta_de(ventana, herramienta)
    if herramienta == "escala":
        lz.transformar.base = (0.0, 0.0)
    _teclear(panel.campos[campo], valor)
    pasos = len(lz.historial)
    panel.boton_ok.click()
    assert lz.herramienta == "seleccionar" and len(lz.historial) == pasos


def test_h69_una_copia_encima_del_original_si_cuenta(ventana):
    lz = _boceto(ventana, "seleccionar", lambda b: b.agregar_circulo((5, 5), 3))
    lz.seleccion = [c for c in lz.b.curvas if c > 0]
    panel = _tarjeta_de(ventana, "mover")
    panel.casillas["copiar"].setChecked(True)
    panel.boton_ok.click()
    assert len([c for c in lz.b.curvas if c > 0]) == 2


# ------------------------------------------------------------ H81: el aviso de rango habla la unidad del campo
def test_h81_el_interior_de_la_estrella_avisa_en_porcentaje_y_se_borra_al_corregir(ventana):
    from PySide6.QtWidgets import QAbstractSpinBox
    _boceto(ventana)
    tarjeta = _tarjeta_de(ventana, "estrella")
    campo = tarjeta.findChild(QAbstractSpinBox, "interior_estrella")
    _teclear(campo.lineEdit(), "150")
    assert tarjeta.mensaje.isVisible() and tarjeta.mensaje.text() == "⚠ Interior (0 = regular): máximo 99 %."
    _teclear(campo.lineEdit(), "40")
    assert not tarjeta.mensaje.isVisible()


# ------------------------------------------------------------ H82: el ángulo puesto antes de crear el texto
def test_h82_el_angulo_elegido_antes_de_crear_el_texto_vale(ventana):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    lz = _boceto(ventana, "texto")
    panel = ventana.modo_boceto.caracter
    panel.angulo.setValue(30.0)
    _clic(lz, 0, 0)
    _clic(lz, 30, 10)                                          # el marco del texto: dos esquinas
    _procesar()
    assert lz.entrada is not None and panel.angulo.value() == 30.0
    QTest.keyClicks(lz, "AB")
    QTest.keyClick(lz, Qt.Key_Return, Qt.ControlModifier)
    (texto,) = [c for c in lz.b.curvas.values() if type(c).__name__ == "Texto"]
    assert texto.angulo == pytest.approx(30.0, abs=1e-6)


# ------------------------------------------------------------ H91: con puntos sueltos hay dibujo
def test_h91_con_solo_puntos_o_solo_3d_no_pide_elegir_una_herramienta(ventana):
    from omnicad.restricciones.boceto3d import agregar_punto
    _boceto(ventana, "seleccionar", lambda b: agregar_punto(b, (1, 2, 3)))
    ventana.modo_boceto._cambio()
    assert _estado(ventana).text() == "Hay dibujo en 3D."
    _boceto(ventana, "seleccionar", lambda b: b.agregar_punto(4, 4))
    ventana.modo_boceto._cambio()
    assert "Elegí una herramienta" not in _estado(ventana).text()
    _boceto(ventana)
    ventana.modo_boceto._cambio()
    assert _estado(ventana).text() == "Elegí una herramienta para empezar."


# ------------------------------------------------------------ H94, H95 y H127
def test_h94_que_choca_esta_en_el_menu_de_restricciones_y_nombra_lo_que_choca(ventana):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QToolButton
    lz = _boceto(ventana, "seleccionar", _triangulo_imposible)
    lz.resolver()
    lz.conflictos                                              # espera el diagnóstico
    _procesar()
    titulo = next(t for t in ventana.cinta.findChildren(QToolButton)
                  if t.isVisible() and t.menu() is not None and any("choca" in a.text() for a in t.menu().actions()))
    menu = titulo.menu()
    accion = next(a for a in menu.actions() if "choca" in a.text())
    assert accion.isEnabled()
    menu.popup(titulo.mapToGlobal(titulo.rect().bottomLeft()))
    _procesar()
    QTest.mouseClick(menu, Qt.LeftButton, Qt.NoModifier, menu.actionGeometry(accion).center())
    _procesar()
    menu.hide()
    QTest.qWait(400)                                           # el menú cerrándose no se lleva la lista
    aviso = ventana.area.toast                                 # la barra es angosta: los nombres van a la vista, acá
    assert aviso.isVisible() and aviso.texto.isVisible()
    renglones = aviso.texto.text().replace("\xa0", " ").splitlines()      # espacios duros: un nombre por renglón
    assert renglones[0] == "Chocan:" and "cota distancia = 200" in renglones, renglones


def test_h95_los_archivos_del_boceto_no_traen_colores_sueltos():
    ui = Path(__file__).resolve().parents[1] / "omnicad" / "ui"
    sueltos = {}
    for nombre in ("modo_boceto", "asas_boceto", "panel_patron", "panel_transformar", "panel_simetria",
                   "transformar_boceto"):
        hallados = re.findall(r"#[0-9a-fA-F]{6}\b|QColor\(\s*\d+\s*,", (ui / f"{nombre}.py").read_text(encoding="utf-8"))
        if hallados:
            sueltos[nombre] = hallados
    assert not sueltos


def test_h127_todo_lo_de_la_paleta_dice_su_nombre_al_pasar_el_mouse(ventana):
    from PySide6.QtWidgets import QAbstractButton, QAbstractSpinBox, QCheckBox, QComboBox, QLineEdit
    _boceto(ventana)
    paleta = ventana.modo_boceto.paleta
    controles = [w for tipo in (QAbstractButton, QCheckBox, QComboBox, QAbstractSpinBox, QLineEdit)
                 for w in paleta.findChildren(tipo)
                 if not isinstance(w.parent(), (QComboBox, QAbstractSpinBox))]
    mudos = [(type(w).__name__, getattr(w, "text", lambda: "")()) for w in controles if not w.toolTip()]
    assert controles and not mudos
