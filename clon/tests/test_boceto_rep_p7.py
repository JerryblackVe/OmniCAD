# -*- coding: utf-8 -*-
"""Reparación de Boceto, paso P7 (lo último de la pantalla): H64 (nombres de los grupos de la cinta con letra grande),
H62 (palabras difíciles a la vista) y H61 (el «?» de las tarjetas en los dos modos). Sobre la ventana, como un usuario."""

import pytest
from PySide6.QtWidgets import QToolButton

import test_boceto_rep_pantalla as pantalla
from omnicad.ui.cinta import CORTOS
from omnicad.ui.cinta_datos import ANCHO_SOLO_ICONO, ESPACIO_GRUPOS
from test_boceto_rep_pantalla import _procesar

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
    pagina = None
    for pct in (100, 150, 100):
        _letra(chica, pct)
        pagina = _pagina(chica, "BOCETO")
        apretada = any(t.property("apretado") for t in _titulos(pagina))
        assert apretada == (pct == 150), pct
        assert pagina.layout().spacing() == (2 if pct == 150 else ESPACIO_GRUPOS), pct
