# -*- coding: utf-8 -*-
# ruff: noqa: F811  (el fixture `abrir` llega importado)
"""«Mover fácil» sin la flecha de la cara: se arrastra la pieza, la medida sale de donde se la agarró, al soltar queda
abierto el número y en diagonal hay una flecha para subir y bajar. Con mouse y teclado simulados."""
import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QPolygonF
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad.ui import temas

from test_mover_facil import PIEZA, _arrastrar, _iso, _mouse, _toque, abrir  # noqa: F401


def _tirar(v, desde, corr, mods=Qt.NoModifier):
    """Agarra en el punto `desde` del mundo y lo lleva `corr` milímetros."""
    desde = np.asarray(desde, float)
    _arrastrar(v, v.visor.proyectar(desde), v.visor.proyectar(desde + corr), mods)


def _elegida(abrir, **pieza):
    v, p, c = abrir(**pieza)
    c.elegir(PIEZA)
    return v, p, c


def _teclear(texto, tecla=Qt.Key_Return):
    """Como una persona: a lo que tenga el foco."""
    if texto:
        QTest.keyClicks(QApplication.focusWidget(), texto)
    if tecla is not None:
        QTest.keyClick(QApplication.focusWidget(), tecla)
    QApplication.processEvents()


def _abiertas(c):
    return [(k.nombre.text(), k.text()) for k in c.cajas if k.isVisible()]


def test_1_tocar_un_lado_no_saca_ninguna_flecha_y_la_pieza_se_arrastra(abrir):
    v, _p, c = _elegida(abrir)
    _iso(v)
    _toque(v, v.visor.proyectar((90, 0, 7)))                       # el costado derecho
    assert c.parte["tipo"] == "lado" and c.asas["arco"] and "flecha" not in c.asas
    afuera = v.visor.proyectar((97, 0, 7.5))                       # donde estaba la flecha, ya fuera de la pieza
    assert c.que_hay(afuera)[0] != "flecha"


@pytest.mark.parametrize("y", [-8.0, 0.0, 8.0], ids=["adelante", "medio", "atras"])
def test_2_la_medida_sale_de_donde_se_toco(abrir, y):
    v, _p, c = _elegida(abrir)
    donde = np.array([83.0, y, 15.0])
    _tirar(v, donde, (0, 25, 0))
    assert np.allclose(c.pos[:3], (0, 25, 0))
    for punta, mundo in ((c.linea[0], donde), (c.linea[-1], donde + (0, 25, 0))):
        d = punta - v.visor.proyectar(mundo)
        assert np.hypot(d.x(), d.y()) < 2
    assert _abiertas(c) == [("↔", "25 mm")] and c.fantasma is not None        # las rayitas: donde estaba


def test_2_mientras_se_arrastra_ya_dice_los_milimetros(abrir):
    v, _p, c = _elegida(abrir)
    a = v.visor.proyectar((83, 3, 15))
    _mouse(v, QEvent.MouseButtonPress, a)
    _mouse(v, QEvent.MouseMove, v.visor.proyectar((95, 3, 15)))
    assert _abiertas(c) == [("↔", "12 mm")] and c.linea
    _mouse(v, QEvent.MouseButtonRelease, v.visor.proyectar((95, 3, 15)))


def test_3_al_soltar_se_escribe_el_total_y_enter_lo_aplica(abrir):
    v, p, c = _elegida(abrir)
    _tirar(v, (83, 3, 15), (0, 25, 0))
    caja = c.caja_medida
    assert caja.hasFocus() and caja.selectedText() == "25"
    _teclear("30")
    assert np.allclose(c.pos[:3], (0, 30, 0)) and v.panel is p and _abiertas(c) == [("↔", "30 mm")]
    assert v.visor.hasFocus()
    _tirar(v, (83, 33, 15), (0, 10, 0))                            # otro gesto: el total es desde antes de ESTE
    _teclear("4")
    assert np.allclose(c.pos[:3], (0, 34, 0))
    _teclear("", Qt.Key_Return)                                    # el segundo Enter (ya sobre el dibujo) acepta
    assert v.panel is None


def test_3_la_unidad_escrita_manda_y_un_numero_malo_avisa_sin_mover(abrir):
    v, _p, c = _elegida(abrir)
    _tirar(v, (83, 3, 15), (25, 0, 0))
    _teclear("1 cm")
    assert np.allclose(c.pos[:3], (10, 0, 0)), c.cartel
    for malo, motivo in (("hola", "Escribí un número"), ("1e9", "muy grande"), ("", "Escribí un número")):
        c.caja_medida.setFocus()
        QApplication.processEvents()
        _teclear(malo, None) if malo else _teclear("", Qt.Key_Backspace)      # "": borra el número marcado
        _teclear("")
        assert np.allclose(c.pos[:3], (10, 0, 0)) and motivo in c.cartel, (malo, c.cartel)
        _teclear("", Qt.Key_Escape)
        _tirar(v, (93, 3, 15), (1, 0, 0))                                      # abre de nuevo la ventanita
        _tirar(v, (94, 3, 15), (-1, 0, 0))
        assert np.allclose(c.pos[:3], (10, 0, 0))


@pytest.mark.parametrize("tecla", [Qt.Key_Delete, Qt.Key_Backspace], ids=["Supr", "Retroceso"])
def test_3_supr_y_retroceso_sobre_el_numero_borran_el_numero_no_la_pieza(abrir, tecla):
    v, p, c = _elegida(abrir)
    _tirar(v, (83, 3, 15), (25, 0, 0))
    v.activateWindow()
    _teclear("", tecla)
    assert v.panel is p and len(v.doc.operaciones) == 2 and c.caja_medida.text().strip() == "mm"
    _teclear("")                                                   # Enter sobre lo borrado: avisa, no acepta
    assert v.panel is p and "Escribí un número" in c.cartel and np.allclose(c.pos[:3], (25, 0, 0))
    _teclear("30")
    assert np.allclose(c.pos[:3], (30, 0, 0))


def test_3_suprimir_sin_un_numero_en_edicion_sigue_abriendo_suprimir(abrir):
    v, p, _c = _elegida(abrir)
    _tirar(v, (83, 3, 15), (25, 0, 0))
    v.activateWindow()
    _teclear("", Qt.Key_Escape)                                    # la ventanita cerrada: Supr es de la app
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Delete)
    QApplication.processEvents()
    assert v.panel is not p and len(v.doc.operaciones) == 3                    # lo movido quedó y abre «Suprimir»


def test_3_escape_cierra_la_ventanita_y_no_pierde_lo_movido(abrir):
    v, p, c = _elegida(abrir)
    _tirar(v, (83, 3, 15), (25, 0, 0))
    _teclear("99", Qt.Key_Escape)
    assert v.panel is p and np.allclose(c.pos[:3], (25, 0, 0)) and not _abiertas(c) and not c.linea


def test_3_con_la_ventanita_abierta_siguen_andando_ctrl_z_y_ctrl_flechas(abrir):
    v, p, c = _elegida(abrir)
    _tirar(v, (83, 3, 15), (25, 0, 0))
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Up, Qt.ControlModifier)
    assert c.pos[2] == pytest.approx(1)
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Z, Qt.ControlModifier)
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Z, Qt.ControlModifier)
    assert v.panel is p and np.allclose(c.pos, 0) and not c.linea


def test_4_casi_derecho_se_endereza_y_queda_una_sola_medida(abrir):
    v, _p, c = _elegida(abrir)
    _tirar(v, (83, 3, 15), (25, 2, 0))
    assert np.allclose(c.pos[:3], (25, 0, 0)) and _abiertas(c) == [("↔", "25 mm")]
    _tirar(v, (108, 3, 15), (1, 20, 0))
    assert np.allclose(c.pos[:3], (25, 20, 0)) and _abiertas(c) == [("↔", "20 mm")]


def test_4_en_diagonal_hay_dos_ventanitas_y_tab_pasa_a_la_otra(abrir):
    v, _p, c = _elegida(abrir)
    _tirar(v, (83, 3, 15), (25, 15, 0))
    assert _abiertas(c) == [("→ Derecha", "25 mm"), ("↗ Atrás", "15 mm")]
    una, otra = c.cajas[:2]
    assert una.hasFocus() and not una.geometry().intersects(otra.geometry())
    _teclear("40", Qt.Key_Tab)
    assert otra.hasFocus() and otra.selectedText() == "15" and np.allclose(c.pos[:2], (25, 15))
    _teclear("5")
    assert np.allclose(c.pos[:3], (40, 5, 0))
    assert _abiertas(c) == [("→ Derecha", "40 mm"), ("↗ Atrás", "5 mm")]


def test_5_al_tocar_se_ve_el_cero_grados(abrir):
    v, _p, c = _elegida(abrir)
    for donde in ((85, 3, 15), (90, 4, 15), (90, 10, 15)):         # lado, borde y esquina
        _toque(v, v.visor.proyectar(donde))
        assert _abiertas(c) == [("↻", "0°")], donde


def _mirar(v, c, vista):
    v.visor.vista(vista, encuadrar=False)
    v.visor.objetivo = np.array([60.0, 0.0, 20.0])
    v.visor.update()
    c.refrescar()
    QApplication.processEvents()


def test_6_solo_en_diagonal_hay_flecha_para_subir_y_bajar(abrir):
    v, _p, c = _elegida(abrir, z=20)
    for vista in ("arriba", "frente", "derecha"):
        _mirar(v, c, vista)
        assert c.flecha is None, vista
    _mirar(v, c, "iso")
    base, punta = c.flecha
    assert punta.y() < base.y() and punta.x() == pytest.approx(base.x(), abs=1)        # vertical
    assert max(base.y(), punta.y()) < v.visor.proyectar((80, 0, 35)).y()               # arriba de la pieza
    _toque(v, v.visor.proyectar((90, 10, 35)))                                         # una esquina de arriba
    base, punta = c.flecha
    hueco = QRectF(punta, base).normalized().adjusted(-13, -13, 13, 13)
    assert not QPolygonF(c.asas["arco"]).boundingRect().intersects(hueco)
    medio = (base + punta) / 2
    _arrastrar(v, medio, medio + QPointF(0, -c._z_en_pantalla().y() * 6))             # para abajo
    assert np.allclose(c.pos[:3], (0, 0, -6)), c.pos
    assert _abiertas(c) == [("↕", "6 mm")] and c.linea
    _teclear("15")
    assert np.allclose(c.pos[:3], (0, 0, -15))


def _rect(puntos):
    return QPolygonF(list(puntos)).boundingRect()


@pytest.mark.parametrize("letra", [100, 150])
def test_5_el_numero_del_giro_va_pegado_al_disco(abrir, letra):
    v, _p, c = _elegida(abrir, z=20)
    v.prefs["interfaz/tamano_pct"] = letra
    v.aplicar_preferencias()
    for vista, donde in (("iso", (83, 3, 35)), ("frente", (83, -10, 27)), ("arriba", (83, 3, 35))):
        _mirar(v, c, vista)
        _toque(v, v.visor.proyectar(donde))
        assert _abiertas(c) == [("↻", "0°")], vista
        disco, caja = _rect(c.asas["arco"]), QRectF(c.caja_medida.geometry())
        dx = max(disco.left() - caja.right(), caja.left() - disco.right(), 0)
        dy = max(disco.top() - caja.bottom(), caja.top() - disco.bottom(), 0)
        assert not disco.intersects(caja) and 8 <= np.hypot(dx, dy) <= 30, (vista, dx, dy)
        assert v.visor.rect().contains(c.caja_medida.geometry()), vista
        assert not any(c.caja_medida.geometry().intersects(r) for r in c._cubierto()), vista
        if c.flecha:
            assert not QRectF(c.flecha[1], c.flecha[0]).normalized().adjusted(-13, -13, 13, 13).intersects(caja), vista
        _toque(v, QPointF(30, v.visor.height() - 30))                  # afuera: se va el asa


def _soltada_y_escrita(abrir, texto="30"):
    """Arrastrada 21 mm y con `texto` escrito en el número, sin Enter."""
    v, p, c = _elegida(abrir)
    v.activateWindow()
    _tirar(v, (83, 3, 15), (0, 21, 0))
    _teclear(texto, None)
    assert c.caja_medida.isModified() and np.allclose(c.pos[:3], (0, 21, 0))
    return v, p, c


def _apretar_boton(boton):
    QTest.mouseClick(boton, Qt.LeftButton)
    QApplication.processEvents()


def test_7_aceptar_con_el_mouse_guarda_lo_escrito_sin_enter(abrir):
    v, p, _c = _soltada_y_escrita(abrir)
    _apretar_boton(p.boton_ok)
    assert v.panel is None and v.doc.operaciones[-1].p["dy"] == "30 mm"


def test_7_aceptar_con_un_numero_malo_avisa_y_no_cierra(abrir):
    v, p, c = _soltada_y_escrita(abrir, "hola")
    _apretar_boton(p.boton_ok)
    assert v.panel is p and "Escribí un número" in p.mensaje.text() and len(v.doc.operaciones) == 2
    assert np.allclose(c.pos[:3], (0, 21, 0))


@pytest.mark.parametrize("como", ["tocar afuera", "otro arrastre", "Girar 90"])
def test_7_lo_escrito_vale_antes_de_otro_gesto(abrir, como):
    v, _p, c = _soltada_y_escrita(abrir)
    if como == "Girar 90":
        _apretar_boton(c.boton_girar)
        assert np.allclose(c.pos[1], 30) and c.pos[5] == pytest.approx(90)
    elif como == "tocar afuera":
        _toque(v, QPointF(30, v.visor.height() - 30))
        assert np.allclose(c.pos[:3], (0, 30, 0))
    else:
        _tirar(v, (83, 33, 15), (10, 0, 0))
        assert np.allclose(c.pos[:3], (10, 30, 0), atol=0.6), c.pos


def test_7_con_un_numero_malo_otro_gesto_no_lo_pisa(abrir):
    v, _p, c = _soltada_y_escrita(abrir, "hola")
    _apretar_boton(c.boton_girar)
    _toque(v, QPointF(30, v.visor.height() - 30))
    assert "Escribí un número" in c.cartel and c.caja_medida.text().startswith("hola") and c.pos[5] == 0


def test_7_pasar_a_la_tarjeta_aplica_lo_escrito(abrir):
    v, p, c = _soltada_y_escrita(abrir)
    p.widgets["dx"].setFocus(Qt.MouseFocusReason)
    QApplication.processEvents()
    assert np.allclose(c.pos[:3], (0, 30, 0)) and p.widgets["dy"].text() == "30 mm"


def test_7_el_numero_marcado_se_ve_marcado(abrir):
    v, _p, c = _elegida(abrir)
    v.activateWindow()
    _tirar(v, (83, 3, 15), (25, 0, 0))
    assert c.caja_medida.selectedText() == "25"
    foto = c.caja_medida.grab().toImage()
    marca = QColor(temas.color("boton_primario")).rgb()
    assert sum(foto.pixel(x, y) == marca for x in range(foto.width()) for y in range(foto.height())) > 40


@pytest.mark.parametrize("corrida", [25, 50])
def test_8_en_ventana_chica_la_tarjeta_que_se_corre_no_tapa_la_otra_pieza(abrir, corrida):
    v, p, c = _elegida(abrir)
    v.visor.objetivo = np.array([20.0, 0.0, 0.0])
    v.visor.update()
    c.refrescar()
    QApplication.processEvents()
    _tirar(v, (83, 3, 15), (corrida, 0, 0))                     # queda debajo de donde estaba la tarjeta
    base = _rect(v.visor.proyectar((x, y, z)) for x in (-20, 20) for y in (-15, 15) for z in (0, 10))
    tarjeta = QRectF(v.visor.mapFromGlobal(p.mapToGlobal(QPoint(0, 0))).toPointF(), QSizeF(p.size()))
    assert not tarjeta.intersects(base), (tarjeta, base)


def test_9_otra_herramienta_no_descarta_lo_movido(abrir):
    v, p, _c = _elegida(abrir)
    v.activateWindow()
    _tirar(v, (83, 3, 15), (25, 0, 0))
    _teclear("", Qt.Key_Escape)
    v.acciones["mover_copiar"].trigger()                       # su atajo es M
    QApplication.processEvents()
    assert v.panel is not p and v.panel.comando.CLAVE == "mover_copiar"
    assert len(v.doc.operaciones) == 3 and v.doc.operaciones[-1].p["dx"] == "25 mm"


def test_9_sin_nada_movido_no_deja_ningun_paso(abrir):
    v, p, _c = _elegida(abrir)
    v.acciones["mover_copiar"].trigger()
    QApplication.processEvents()
    assert v.panel is not p and len(v.doc.operaciones) == 2


def test_9_con_un_numero_malo_avisa_y_no_cambia_de_herramienta(abrir):
    v, p, _c = _soltada_y_escrita(abrir, "hola")
    v.acciones["mover_copiar"].trigger()
    QApplication.processEvents()
    assert v.panel is p and "Escribí un número" in p.mensaje.text() and len(v.doc.operaciones) == 2


def test_10_con_la_letra_al_150_la_barra_entra_entera(abrir, monkeypatch):
    v, _p, c = _elegida(abrir)
    v.resize(1366, 768)
    QApplication.processEvents()
    # como en 1366×768 al 150 %: Navegador, la tarjeta corrida a su lado, «Explorar» y los botones de vista
    flotantes = [QRect(8, 8, 372, 286), QRect(390, 140, 320, 306), QRect(861, 16, 364, 110),
                 QRect(740, v.visor.height() - 110, 624, 110)]
    monkeypatch.setattr(c, "_cubierto", lambda: flotantes)
    c.lugar_barra = None
    c.barra.setStyleSheet("QToolButton { min-width: 100px; }")        # el ancho que toma con la letra al 150 %
    c.refrescar()
    barra = c.barra.geometry()
    assert v.visor.rect().contains(barra), (barra, v.visor.rect())
    assert not any(barra.intersects(r) for r in flotantes), barra
    assert c.boton_mas.y() > c.boton_que.y()                          # en dos renglones
    monkeypatch.undo()
    c.barra.setStyleSheet("")
    c.lugar_barra = None
    c.refrescar()
    assert c.boton_mas.y() == c.boton_que.y()                         # con lugar, en uno


def test_11_una_division_escrita_sobre_el_numero_se_entiende(abrir):
    v, _p, c = _elegida(abrir)
    _tirar(v, (83, 3, 15), (25, 0, 0))
    _teclear("10/4")
    assert np.allclose(c.pos[:3], (2.5, 0, 0)), c.cartel


@pytest.mark.parametrize("como", ["↶", "Como estaba"])
def test_7_volver_atras_descarta_lo_a_medio_escribir(abrir, como):
    v, _p, c = _soltada_y_escrita(abrir, "hola" if como == "Como estaba" else "40")
    _apretar_boton(c.boton_deshacer) if como == "↶" else c.boton_inicio.trigger()
    QApplication.processEvents()
    assert np.allclose(c.pos, 0) and not any(k.isModified() for k in c.cajas), (c.pos, c.cartel)
    _toque(v, QPointF(30, v.visor.height() - 30))                 # el número descartado no vuelve en el gesto que sigue
    assert np.allclose(c.pos, 0)


def test_9_volver_a_editar_el_mismo_paso_no_pisa_lo_recien_aceptado(abrir):
    v, p, _c = _elegida(abrir)
    _tirar(v, (83, 3, 15), (25, 0, 0))
    _apretar_boton(p.boton_ok)
    v.editar_operacion(v.doc.operaciones[-1].id)
    QApplication.processEvents()
    viejo = v.doc.operaciones[-1]
    _tirar(v, (108, 3, 15), (10, 0, 0))
    v.ejecutar_comando(type(v.panel.comando)(), op=viejo)
    QApplication.processEvents()
    assert v.panel.comando.control.pos[0] == pytest.approx(35), v.panel.comando.control.pos


def _apretar(tecla, mods=Qt.NoModifier):
    """Una tecla por el camino de los atajos de la ventana, a lo que tenga el foco."""
    QTest.keyClick(QApplication.activeWindow().windowHandle(), tecla, mods)
    QApplication.processEvents()


def test_12_con_el_numero_a_la_vista_las_letras_se_escriben_y_no_abren_atajos(abrir):
    def parametro(s):
        assert s.doc.parametros is not None
        from omnicad import api
        assert api.llamar(s, "create_parameter", {"name": "ancho", "expression": "30 deg"})["ok"]

    v, p, c = abrir(extra=parametro)
    c.elegir(PIEZA)
    v.activateWindow()
    _iso(v)
    _toque(v, v.visor.proyectar((90, 0, 7)))              # un toque: el número queda a la vista, sin el cursor adentro
    assert not c.caja_medida.isHidden() and not c.caja_medida.hasFocus()
    _apretar(Qt.Key_A)                                    # «a» es el atajo de Aspecto
    assert v.panel is p and c.caja_medida.hasFocus() and c.caja_medida.text() == "a"
    for tecla in (Qt.Key_N, Qt.Key_C, Qt.Key_H, Qt.Key_O):
        _apretar(tecla)
    _apretar(Qt.Key_Return)
    assert c.girado == pytest.approx(30), c.cartel
    _toque(v, v.visor.proyectar((90, 0, 7)))
    for tecla in (Qt.Key_Q, Qt.Key_Q, Qt.Key_Return):
        _apretar(tecla)
    assert "no conozco «qq»" in c.cartel and c.girado == 0


def test_12_con_el_numero_cerrado_las_letras_son_atajos(abrir):
    v, p, c = _elegida(abrir)
    v.activateWindow()
    assert c.caja_medida.isHidden()
    _apretar(Qt.Key_A)
    assert v.panel is not p
