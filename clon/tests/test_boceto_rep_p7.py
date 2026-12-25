# -*- coding: utf-8 -*-
"""Reparación de Boceto, paso P7 (lo último de la pantalla): H64 (nombres de los grupos de la cinta con letra grande),
H62 (palabras difíciles a la vista) y H61 (el «?» de las tarjetas en los dos modos). Sobre la ventana, como un usuario."""

import re

import pytest
from PySide6.QtWidgets import QToolButton

import test_boceto_rep_pantalla as pantalla
from omnicad.ui.cinta import CORTOS
from omnicad.ui.cinta_datos import ANCHO_SOLO_ICONO, ESPACIO_GRUPOS
from test_boceto_rep_p6 import CON_TARJETA, _tarjeta
from test_boceto_rep_pantalla import _boceto, _procesar

app_qt, ventana_del_modulo, ventana = pantalla.app_qt, pantalla.ventana_del_modulo, pantalla.ventana
angosta = pantalla.angosta


def _letra(v, pct):
    v.prefs["interfaz/tamano_pct"] = pct
    v.aplicar_tema()
    _procesar()


@pytest.fixture
def chica(angosta):
    antes = angosta.prefs["interfaz/tamano_pct"], angosta.prefs["interfaz/modo"]
    yield angosta
    angosta.prefs["interfaz/modo"] = antes[1]
    angosta.cinta.personalizar(angosta.cinta._personal, simple=antes[1] == "simple")
    angosta.cinta.ocultar_contextual("BOCETO")
    _letra(angosta, antes[0])


def _pagina(v, pestana):
    if pestana == "BOCETO":
        v.cinta.mostrar_contextual("BOCETO")
    else:
        v.cinta.ocultar_contextual("BOCETO")
        next(b for b in v.cinta.pestanas if b.toolTip() == pestana).click()
    _procesar()
    return v.cinta.pila.currentWidget()


def _titulos(pagina):
    return [t for t in pagina.findChildren(QToolButton, "titulo_grupo") if t.property("titulo_completo") and t.isVisible()]


# ------------------------------------------------------------ H64
@pytest.mark.parametrize(("pestana", "pct"), [("BOCETO", 120), ("BOCETO", 150), ("PLÁSTICO", 150), ("MALLA", 120)])
@pytest.mark.parametrize("modo", ["simple", "experto"])
def test_h64_en_ventana_chica_cada_grupo_de_la_cinta_dice_su_nombre_entero(chica, modo, pestana, pct):
    chica.prefs["interfaz/modo"] = modo
    chica.cinta.personalizar(chica.cinta._personal, simple=modo == "simple")
    _letra(chica, pct)
    pagina = _pagina(chica, pestana)
    titulos = _titulos(pagina)
    assert titulos
    for t in titulos:
        completo = t.property("titulo_completo")
        assert t.text() in (completo, CORTOS.get(completo)), (t.text(), completo)
        assert t.width() >= t.fontMetrics().horizontalAdvance(t.text()), (t.text(), t.width())     # sin partir
    tarjetas = sorted((t.parentWidget().geometry() for t in titulos), key=lambda g: g.left())
    assert all(a.right() < b.left() for a, b in zip(tarjetas, tarjetas[1:], strict=False))                       # sin encimarse
    assert tarjetas[-1].right() <= chica.cinta.pila.width()                                        # sin salirse
    visibles = [b for b in pagina.findChildren(QToolButton, "boton_cinta") if b.isVisible()]
    assert visibles and all(b.width() >= ANCHO_SOLO_ICONO for b in visibles)                       # sin achicar botones


def test_h64_a_100_por_ciento_la_cinta_no_se_aprieta_ni_despues_de_volver_de_150(chica):
    """B-2316: a 1024 los botones llevan nombre aunque para eso haga falta quitar aire; con la ventana ancha no, y al
    volver de 150 % queda igual que antes."""
    def estado():
        pagina = _pagina(chica, "BOCETO")
        return any(t.property("apretado") for t in _titulos(pagina)), pagina.layout().spacing()

    _letra(chica, 100)
    antes = estado()
    _letra(chica, 150)
    assert estado() == (True, 2)
    _letra(chica, 100)
    assert estado() == antes
    chica.resize(1900, 900)
    _procesar()
    assert estado() == (False, ESPACIO_GRUPOS)


# ------------------------------------------------------------ H62
DIFICIL = (r"driving|driven|[Ss]ubrestringid|sub-restringid|grados? de libertad|\bGDL\b|[Dd]atum|\(G[12]\)|\(G1 o G2|"
           r"Tolerancia|\bentidades\b|\bU, V\b")


def test_h62_los_globos_la_paleta_el_navegador_y_el_dialogo_hablan_claro(ventana):
    from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton
    from omnicad.ui import editor_boceto_comun as comun
    from omnicad.ui.dialogo_autorestringir import DialogoAutoRestringir
    from omnicad.ui.navegador import estado_boceto

    lz = _boceto(ventana, "seleccionar", lambda b: b.agregar_circulo((5, 5), 3))
    lz.resolver()
    ventana.modo_boceto._cambio()
    _procesar()
    paleta = ventana.modo_boceto.paleta
    assert paleta.b_buscar_sub.text() == "Ver qué falta fijar"
    textos = [t for par in comun.HERRAMIENTAS.values() for t in par] + list(comun.AYUDA_RESTRICCION.values())
    textos += [a.toolTip() for a in ventana.modo_boceto.acciones.values()]
    textos += [paleta.b_buscar_sub.toolTip(), estado_boceto(lz.resultado)[1]]
    d = DialogoAutoRestringir(lz.b, lz.valores_cotas(), None, ventana)
    textos += [w.text() for tipo in (QLabel, QPushButton, QLineEdit) for w in d.findChildren(tipo)]
    textos += [w.toolTip() for w in d.findChildren(QPushButton)]
    textos += [d.lista.item(i).toolTip() for i in range(d.lista.count())]
    d.deleteLater()
    assert not [t for t in textos if re.search(DIFICIL, t)]
    paleta.b_buscar_sub.click()
    _procesar()
    lista = [w.text() for w in paleta.lista_sub.findChildren(QPushButton)]
    assert lista and not [t for t in lista if re.search(DIFICIL, t)]


def test_h62_con_todo_fijo_lo_dice_en_palabras_simples(ventana):
    from PySide6.QtWidgets import QLabel
    lz = _boceto(ventana, "seleccionar", lambda b: b.agregar_circulo((5, 5), 3))
    for c in list(lz.b.curvas):
        if c > 0:
            lz.b.agregar_restriccion("fijo", [c])
    lz.resolver()
    ventana.modo_boceto._cambio()
    paleta = ventana.modo_boceto.paleta
    paleta.b_buscar_sub.click()
    _procesar()
    assert paleta.estado.text() == "Todo está fijo."
    assert [e.text() for e in paleta.lista_sub.findChildren(QLabel)] == ["Todo está fijo: no falta nada."]


# ------------------------------------------------------------ H61: el «?» en los dos modos
@pytest.mark.parametrize("modo", ["simple", "experto"])
@pytest.mark.parametrize("herramienta", [*CON_TARJETA, "texto"])
def test_h61_el_signo_de_pregunta_esta_en_modo_simple_y_en_experto(ventana, herramienta, modo):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    antes = ventana.prefs["interfaz/modo"]
    ventana.prefs["interfaz/modo"] = modo
    try:
        _boceto(ventana)
        if herramienta == "texto":                         # su tarjeta es el panel Carácter, que abre con la herramienta
            ventana.modo_boceto.herramienta("texto")
            _procesar()
            tarjeta = ventana.modo_boceto.caracter
        else:
            tarjeta = _tarjeta(ventana, herramienta)
        boton = tarjeta.b_ayuda
        assert tarjeta.isVisible() and boton.isVisible() and boton.text() == "?"
        assert tarjeta.rect().contains(boton.mapTo(tarjeta, boton.rect().center()))      # a la vista, no recortado
        QTest.mouseClick(boton, Qt.LeftButton)
        _procesar()
    finally:
        ventana.prefs["interfaz/modo"] = antes
