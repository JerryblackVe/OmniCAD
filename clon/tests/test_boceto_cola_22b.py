# -*- coding: utf-8 -*-
"""Cola 22b de Boceto (B-2020 y B-2019), probada como un usuario: ventana real y eventos simulados."""

import pytest

import test_boceto_rep_pantalla as rep

app_qt, ventana_del_modulo, ventana, angosta = rep.app_qt, rep.ventana_del_modulo, rep.ventana, rep.angosta


# ------------------------------------------------------------ B-2020: la tarjeta «Carácter» no tapa el dibujo
def _rectangulo(b):
    p = [b.agregar_punto(x, y) for x, y in ((-30, -20), (30, -20), (30, 20), (-30, 20))]
    for i in range(4):
        b.agregar_linea(p[i], p[(i + 1) % 4])


def _abrir_texto(ventana, lz):
    lz.set_herramienta("texto")
    rep._procesar()
    tarjeta = ventana.modo_boceto._paneles["caracter"]
    assert tarjeta.isVisible()
    return tarjeta


def _tapado(tarjeta_rect, pieza):
    i = tarjeta_rect.intersected(pieza)
    return i.width() * i.height() / (pieza.width() * pieza.height())


@pytest.mark.parametrize(("fraccion", "tope"), [(0.34, 0.1), (0.45, 0.35)])
def test_b2020_la_tarjeta_de_texto_deja_el_dibujo_a_la_vista(angosta, fraccion, tope):
    """Dibujo centrado que ocupa `fraccion` del ancho: a la izquierda (sobre el navegador) casi no lo tapa. Antes se
    quedaba en el medio, tapando más de la mitad, porque a la izquierda no lo dejaba libre del todo."""
    from PySide6.QtCore import QRectF
    lz = rep._boceto(angosta, "seleccionar", _rectangulo)
    ancho = angosta.area.visor.width() * fraccion
    for _ in range(2):
        lz.visor.distancia *= rep._rect_en_area(angosta, lz).width() / ancho
        lz._camara()
    tarjeta = _abrir_texto(angosta, lz)
    pieza, paleta = rep._rect_en_area(angosta, lz), angosta.modo_boceto.paleta
    en_el_medio = QRectF(tarjeta.geometry())
    en_el_medio.moveLeft(paleta.x() - tarjeta.width() - 8)
    assert _tapado(en_el_medio, pieza) > 0.5                  # el caso de la auditoría: ahí tapaba casi todo
    assert _tapado(QRectF(tarjeta.geometry()), pieza) <= tope


def test_b2020_en_un_boceto_vacio_la_tarjeta_no_tapa_el_origen(angosta):
    lz = rep._boceto(angosta)
    tarjeta = _abrir_texto(angosta, lz)
    origen = lz.a_px(0, 0).toPoint() + lz.pos()
    assert not tarjeta.geometry().contains(origen)
    assert not tarjeta.geometry().intersects(angosta.modo_boceto.paleta.geometry())


def test_b2020_si_cubrir_el_navegador_no_libera_el_dibujo_no_lo_cubre(angosta):
    """Dibujo que llena la vista: correr la tarjeta a la izquierda no lo libera, así que el navegador queda a la vista."""
    lz = rep._boceto(angosta, "seleccionar", _rectangulo)
    for _ in range(2):
        lz.visor.distancia *= rep._rect_en_area(angosta, lz).width() / (angosta.area.visor.width() * 0.95)
        lz._camara()
    tarjeta = _abrir_texto(angosta, lz)
    navegador = angosta.area.arriba_izq[0]
    assert navegador.isVisible() and tarjeta.x() >= navegador.geometry().right()
