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
    en_el_medio.moveLeft(angosta.area.visor.width() - paleta.ANCHO - 36 - tarjeta.width())    # al lado de la paleta abierta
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


# ------------------------------------------------------------ B-2019: una figura muy chica avisa y no se crea
def _teclear_y_enter(ventana, lz, texto):
    dichos = []
    lz.mensaje.connect(dichos.append)
    rep.base._teclado(ventana, texto)
    rep._enter(lz)
    return dichos


# herramienta y clics puestos antes de escribir la medida (una por cada forma de crear)
@pytest.mark.parametrize(("herramienta", "clics"), [
    ("circulo", 1), ("circulo_2p", 1), ("elipse", 2), ("poligono_inscrito", 1), ("poligono_circunscrito", 1),
    ("estrella", 1), ("ranura_centro", 2), ("ranura_total", 2), ("ranura_punto", 2), ("ranura_arco_3p", 3),
    ("ranura_arco_centro", 3), ("arco", 2), ("arco_centro", 1), ("rectangulo", 1), ("rectangulo_centro", 1),
    ("rectangulo_3p", 2), ("linea", 1)])
def test_b2019_tecleando_una_medida_muy_chica_avisa_y_no_crea(ventana, herramienta, clics):
    lz = rep._dibujando(ventana, herramienta, clics)
    dichos = _teclear_y_enter(ventana, lz, "0.0001")
    assert "Muy chica: mínimo 0,001 mm." in dichos, dichos
    assert not lz.b.curvas and not lz.b.cotas and len(lz.clics) == clics
    assert lz.entrada is not None and lz.entrada.campos[0].text() == "0.0001"     # lo escrito queda para corregirlo


def test_b2019_el_minimo_si_se_crea(ventana):
    lz = rep._dibujando(ventana, "circulo", 1)
    dichos = _teclear_y_enter(ventana, lz, "0.001")
    assert len(lz.b.curvas) == 1 and [k.expresion for k in lz.b.cotas.values()] == ["0.001"], dichos


def test_b2019_el_circulo_de_2_tangentes_tiene_el_mismo_minimo(ventana):
    def dos_lineas(b):
        o = b.agregar_punto(-10, -10)
        b.agregar_linea(o, b.agregar_punto(10, -10))
        b.agregar_linea(o, b.agregar_punto(-10, 10))
    lz = rep._boceto(ventana, "circulo_2t", dos_lineas)
    for p in ((0, -10), (-10, 0)):
        rep._clic(lz, *p)
    dichos = _teclear_y_enter(ventana, lz, "0.0001")
    assert "Muy chica: mínimo 0,001 mm." in dichos, dichos
    assert len(lz.b.curvas) == 2
