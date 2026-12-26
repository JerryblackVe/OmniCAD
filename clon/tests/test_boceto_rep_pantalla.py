# -*- coding: utf-8 -*-
"""Reparación de Boceto, carril Pantalla (H21, H22, H26, H27, H43 y H126): el editor no se traba ni pierde lo escrito.

Todo se prueba como un usuario, con eventos simulados de mouse y teclado sobre el lienzo de la ventana."""

import math
import threading
import time

import pytest

import test_boceto_reparacion as base
from omnicad.restricciones import resolver
from omnicad.ui.cinta_boceto import GRUPOS_BOCETO
from omnicad.ui.modo_boceto import ACCIONES_BOCETO

app_qt, ventana_del_modulo, ventana = base.app_qt, base.ventana_del_modulo, base.ventana      # las mismas fixtures
_dibujando = base._dibujando


def _boceto(v, herramienta="seleccionar", preparar=None):
    """Boceto nuevo en la ventana, con `preparar(b)` ya dibujado y la herramienta puesta."""
    lz = _dibujando(v, "seleccionar", 0)
    if preparar is not None:
        preparar(lz.b)
        resolver(lz.b)
    lz.set_herramienta(herramienta)
    lz.encuadrar()
    return lz


def _px(lz, x, y):
    lz._camara()    # la matriz de ahora: la del último pintado queda vieja si `encuadrar` movió la cámara y aún no repintó
    return lz.a_px(x, y).toPoint()


def _clic(lz, x, y):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, _px(lz, x, y))


def _tecla(widget, tecla, mods=None):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.keyClick(widget, tecla, mods if mods is not None else Qt.NoModifier)


def _escribir(lz, texto, campo=0):
    """Reemplaza lo que hay en una caja, tecleando."""
    from PySide6.QtTest import QTest
    c = lz.entrada.campos[campo]
    c.selectAll()
    QTest.keyClicks(c, texto)


def _enter(lz):
    from PySide6.QtCore import Qt
    _tecla(lz.entrada.campos[0], Qt.Key_Return)


# ------------------------------------------------------------ H21: cerrar la caja del último paso no traba la herramienta
_CAJA_AL_FINAL = {"espiral": ((0, 0), (10, 0)), "conica": ((-20, 0), (20, 0), (0, 15))}


@pytest.mark.parametrize("herramienta", sorted(_CAJA_AL_FINAL))
def test_h21_esc_en_la_caja_vuelve_a_empezar_la_figura(ventana, herramienta):
    from PySide6.QtCore import Qt
    lz = _boceto(ventana, herramienta)
    for p in _CAJA_AL_FINAL[herramienta]:
        _clic(lz, *p)
    _tecla(lz.entrada.campos[0], Qt.Key_Escape)
    assert lz.entrada is None and lz.clics == [] and lz.herramienta == herramienta and not lz.b.curvas
    for p in _CAJA_AL_FINAL[herramienta]:
        _clic(lz, *p)
    assert lz.entrada is not None
    _enter(lz)
    assert lz.b.curvas and lz.clics == []
    lz.deshacer()
    assert not lz.b.curvas                                     # un solo paso


def test_h21_un_clic_afuera_de_la_espiral_sin_escribir_empieza_otra(ventana):
    lz = _boceto(ventana, "espiral")
    _clic(lz, 0, 0)
    _clic(lz, 10, 0)
    _clic(lz, 30, 20)
    assert lz.entrada is None and len(lz.clics) == 1 and not lz.b.curvas
    _clic(lz, 40, 20)
    assert lz.entrada is not None


def test_h21_un_clic_afuera_de_la_espiral_no_pierde_lo_escrito(ventana):
    lz = _boceto(ventana, "espiral")
    _clic(lz, 0, 0)
    _clic(lz, 10, 0)
    _escribir(lz, "2")
    _clic(lz, 30, 20)
    assert lz.b.curvas and len(lz.clics) == 1                  # se creó con 2 vueltas y el clic empieza la siguiente
    lz.deshacer()
    assert not lz.b.curvas


def test_h21_en_cota_esc_suelta_el_circulo_y_se_puede_volver_a_acotar(ventana):
    from PySide6.QtCore import Qt
    lz = _boceto(ventana, "cota", lambda b: b.agregar_circulo((0, 0), 10))
    _clic(lz, 10, 0)
    _tecla(lz.entrada.campos[0], Qt.Key_Escape)
    assert lz.entrada is None and lz.picks == []
    _clic(lz, 10, 0)
    assert lz.entrada is not None and not lz.b.cotas


# ------------------------------------------------------------ H22: el clic en vacío mueve la cota y conserva lo escrito
def _linea(p1, p2):
    return lambda b: b.agregar_linea(p1, p2)


def test_h22_el_clic_en_vacio_mueve_la_cota_y_conserva_lo_escrito(ventana):
    lz = _boceto(ventana, "cota", _linea((-20, 0), (20, 0)))
    _clic(lz, 8, 0)                                            # (0, 0) es el origen: la línea se elige al costado
    _clic(lz, 0, 10)
    antes = lz.entrada.pos()
    _escribir(lz, "50")
    for y in (-15, 18):                                        # dos veces: lo escrito no se pierde a la segunda
        _clic(lz, 5, y)
        assert lz.entrada.campos[0].text() == "50" and not lz.b.cotas
    assert lz.entrada.pos() != antes
    n = len(lz.historial)
    _enter(lz)
    (cota,) = lz.b.cotas.values()
    assert cota.tipo == "distancia" and lz.b.medir(cota) == pytest.approx(50, abs=1e-6)
    assert len(lz.historial) == n + 1


def test_h22_sin_escribir_el_clic_sigue_eligiendo_la_orientacion(ventana):
    lz = _boceto(ventana, "cota", _linea((-20, -10), (20, 10)))
    _clic(lz, 8, 4)
    _clic(lz, -5, 12)                                          # frente a la línea: alineada
    assert lz._cota_previa.tipo == "distancia"
    _clic(lz, 45, 2)                                           # más allá de la punta, al costado: vertical
    assert lz._cota_previa.tipo == "distancia_v"
    assert float(lz.entrada.campos[0].text()) == pytest.approx(20, abs=1e-6)


@pytest.mark.parametrize("escrito", ["", "25"])
def test_h22_la_cota_entre_punto_y_linea_no_cambia_de_elementos(ventana, escrito):
    def preparar(b):
        b.agregar_linea((-20, 0), (20, 0))
        b.agregar_punto(0, 15)
    lz = _boceto(ventana, "cota", preparar)
    _clic(lz, 10, 0)
    _clic(lz, 0, 15)
    original = lz.entrada.campos[0].text()
    if escrito:
        _escribir(lz, escrito)
    _clic(lz, 30, 8)
    assert lz.entrada.campos[0].text() == (escrito or original)
    _enter(lz)
    (cota,) = lz.b.cotas.values()
    assert len(cota.entidades) == 2 and lz.b.medir(cota) == pytest.approx(float(escrito or original), abs=1e-6)


# ------------------------------------------------------------ H126: el clic en otra esquina no descarta el valor
def _rectangulo(b):
    p = [b.agregar_punto(*q) for q in ((-30, -20), (30, -20), (30, 20), (-30, 20))]
    for i in range(4):
        b.agregar_linea(p[i], p[(i + 1) % 4])


def _radios(lz):
    return sorted(lz.b.radio(c.id) for c in lz.b.curvas.values() if type(c).__name__ == "Arco")


_ESQUINA = {"empalme": 0, "chaflan": 0, "chaflan_dist_angulo": 0, "chaflan_dos_dist": 1}     # caja en la que se escribe


@pytest.mark.parametrize("herramienta", sorted(_ESQUINA))
def test_h126_el_clic_en_otra_esquina_no_descarta_el_valor(ventana, herramienta):
    lz = _boceto(ventana, herramienta, _rectangulo)
    _clic(lz, -30, -20)
    campo = _ESQUINA[herramienta]
    _escribir(lz, "7", campo)
    escrito = [c.text() for c in lz.entrada.campos]
    n = len(lz.historial)
    _clic(lz, 30, -20)
    assert len(lz.historial) == n + 1                          # la primera esquina quedó hecha con lo escrito
    assert lz.entrada is not None and [c.text() for c in lz.entrada.campos] == escrito
    _enter(lz)
    assert len(lz.historial) == n + 2
    if herramienta == "empalme":
        assert _radios(lz) == pytest.approx([7, 7], abs=1e-6)
    else:
        assert len(lz.b.curvas) == 6                           # los 4 lados y los 2 chaflanes


@pytest.mark.parametrize("herramienta", sorted(_ESQUINA))
def test_h126_sin_escribir_el_clic_solo_cambia_de_esquina(ventana, herramienta):
    lz = _boceto(ventana, herramienta, _rectangulo)
    _clic(lz, -30, -20)
    _clic(lz, 30, -20)
    assert lz.entrada is not None and len(lz.b.curvas) == 4 and not lz.historial


@pytest.mark.parametrize("donde", [(0, 0), (-30, -20)])
def test_h126_el_clic_en_vacio_o_en_la_misma_esquina_deja_la_caja(ventana, donde):
    lz = _boceto(ventana, "empalme", _rectangulo)
    _clic(lz, -30, -20)
    _escribir(lz, "7")
    _clic(lz, *donde)
    assert lz.entrada is not None and lz.entrada.campos[0].text() == "7" and not lz.historial
    _enter(lz)
    assert _radios(lz) == pytest.approx([7], abs=1e-6)


def test_h126_un_valor_que_no_sirve_no_se_descarta(ventana):
    lz = _boceto(ventana, "empalme", _rectangulo)
    _clic(lz, -30, -20)
    picks = list(lz.picks)
    _escribir(lz, "500")
    _clic(lz, 30, -20)
    assert lz.entrada.campos[0].text() == "500" and lz.picks == picks and _radios(lz) == []


# ------------------------------------------------------------ H26 y H27: teclas en pleno arrastre
def _apretar_y_mover(lz, desde, hasta=None):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mousePress(lz, Qt.LeftButton, Qt.NoModifier, _px(lz, *desde))
    if hasta is not None:
        _mover(lz, hasta)


def _mover(lz, hasta):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    p = QPointF(_px(lz, *hasta))
    QApplication.sendEvent(lz, QMouseEvent(QEvent.MouseMove, p, p, Qt.NoButton, Qt.LeftButton, Qt.NoModifier))


def _soltar(lz, en):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mouseRelease(lz, Qt.LeftButton, Qt.NoModifier, _px(lz, *en))


def _dos_lineas(v):
    """Dos líneas dibujadas con la herramienta: dos pasos en el historial."""
    from PySide6.QtCore import Qt
    lz = _boceto(v, "linea")
    for a, b in (((-20, 10), (20, 10)), ((-20, -10), (20, -10))):
        _clic(lz, *a)
        _clic(lz, *b)
        _tecla(lz, Qt.Key_Escape)
    lz.set_herramienta("seleccionar")
    assert len(lz.b.curvas) == 2 and len(lz.historial) == 2
    return lz


@pytest.mark.parametrize("tecla", ["Key_Delete", "Key_Backspace"])
def test_h26_supr_en_pleno_arrastre_termina_el_arrastre_y_borra(ventana, tecla, monkeypatch):
    from PySide6.QtCore import Qt
    import sys
    errores = []                                               # una excepción en un slot de Qt no falla el test sola
    monkeypatch.setattr(sys, "excepthook", lambda *a: errores.append(a))
    lz = _dos_lineas(ventana)
    _apretar_y_mover(lz, (20, 10), (30, 25))
    lz.seleccion = list(lz.b.curvas)[:1]                       # lo que agarra el arrastre es el punto; se borra la línea
    _tecla(lz, getattr(Qt, tecla))
    _mover(lz, (35, 25))
    _soltar(lz, (35, 25))
    assert not errores and len(lz.b.curvas) == 1 and len(lz.historial) == 4      # arrastre + borrado


def test_h26_supr_del_punto_que_se_arrastra(ventana, monkeypatch):
    from PySide6.QtCore import Qt
    import sys
    errores = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: errores.append(a))
    lz = _dos_lineas(ventana)
    _apretar_y_mover(lz, (20, 10), (30, 25))
    _tecla(lz, Qt.Key_Delete)
    _mover(lz, (35, 25))
    _soltar(lz, (35, 25))
    assert not errores and len(lz.b.curvas) == 1


def test_h26_supr_arrastrando_el_marco(ventana, monkeypatch):
    from PySide6.QtCore import Qt
    import sys
    errores = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: errores.append(a))
    lz = _dos_lineas(ventana)
    lz.seleccion = list(lz.b.curvas)
    x, y = lz._manijas_marco(lz._caja_marco())["mover"].toTuple()
    mm = lz.a_mm(type(lz.a_px(0, 0))(x, y))
    _apretar_y_mover(lz, mm, (mm[0] + 10, mm[1] + 10))
    assert lz._marco is not None
    _tecla(lz, Qt.Key_Delete)
    _mover(lz, (mm[0] + 15, mm[1] + 10))
    _soltar(lz, (mm[0] + 15, mm[1] + 10))
    assert not errores and not lz.b.curvas and len(lz.historial) == 3


def _coords(lz):
    return sorted((round(p.x, 6), round(p.y, 6)) for p in lz.b.puntos.values())


@pytest.mark.parametrize("mover", [False, True])
def test_h27_ctrl_z_en_pleno_arrastre_quita_un_solo_paso(ventana, mover):
    from PySide6.QtCore import Qt
    lz = _dos_lineas(ventana)
    antes = _coords(lz)
    _apretar_y_mover(lz, (20, 10), (30, 25) if mover else None)
    _tecla(lz, Qt.Key_Z, Qt.ControlModifier)
    _mover(lz, (35, 25))
    _soltar(lz, (35, 25))
    if mover:                                                  # el paso que se quita es el arrastre
        assert _coords(lz) == antes and len(lz.b.curvas) == 2 and len(lz.historial) == 2
    else:                                                      # sin mover no hay paso nuevo: se quita la 2.ª línea
        assert len(lz.b.curvas) == 1 and len(lz.historial) == 1
    _tecla(lz, Qt.Key_Y, Qt.ControlModifier)
    assert len(lz.b.curvas) == 2


# ------------------------------------------------------------ H43: F5 «Qué choca» con la herramienta Cota
@pytest.mark.parametrize("herramienta", ["cota", "seleccionar"])
def test_h43_f5_dice_que_choca(ventana, herramienta):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    lz = _boceto(ventana, herramienta, _linea((-20, 0), (20, 0)))
    avisos = []
    lz.mensaje.connect(avisos.append)
    lz.setFocus()
    QTest.keyClick(ventana.windowHandle(), Qt.Key_F5)
    assert any("en conflicto" in a for a in avisos), avisos


# ------------------------------------------------------------ la caja abierta frente a Ctrl+Z y a editar una cota
def test_ctrl_z_con_la_caja_abierta_la_cierra(ventana, monkeypatch):
    from PySide6.QtCore import Qt
    import sys
    errores = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: errores.append(a))
    lz = _boceto(ventana, "linea")
    _clic(lz, -20, 10)
    _clic(lz, 20, 10)
    lz.set_herramienta("cota")
    _clic(lz, 8, 10)
    _clic(lz, 0, 20)
    assert lz.entrada is not None
    lz.setFocus()
    _tecla(lz, Qt.Key_Z, Qt.ControlModifier)
    assert lz.entrada is None and not lz.b.curvas
    _clic(lz, 0, -20)
    assert not errores and lz.entrada is None


def test_con_empalme_editar_una_cota_y_hacer_clic_afuera_la_guarda_y_cierra(ventana):
    def preparar(b):
        linea = b.agregar_linea((-20, 0), (20, 0))
        b.agregar_cota("distancia", [linea], "40")
    lz = _boceto(ventana, "empalme", preparar)
    (cid,) = lz.b.cotas
    lz.editar_cota(cid, lz.a_px(0, 8))
    _escribir(lz, "25")
    _clic(lz, 0, -20)
    assert lz.entrada is None and lz.b.cotas[cid].expresion == "25"      # B-1678: lo escrito queda; la caja no se traba


# ------------------------------------------------------------ H9: con la caja de medida a la vista, toda letra es suya
_LETRAS = "lrcdtopmxV"                                         # los atajos del boceto (V va con Mayús)
_CAJA_VIVA = (
    ("linea", 1), ("linea_medio", 1), ("rectangulo", 1), ("rectangulo_3p", 1), ("rectangulo_3p", 2),
    ("rectangulo_centro", 1), ("circulo", 1), ("circulo_2p", 1), ("arco", 1), ("arco", 2), ("arco_centro", 1),
    ("poligono_inscrito", 1), ("poligono_circunscrito", 1), ("poligono_arista", 1), ("estrella", 1), ("elipse", 1),
    ("elipse", 2), ("ranura_centro", 1), ("ranura_centro", 2), ("ranura_total", 1), ("ranura_punto", 2),
    ("ranura_arco_3p", 3), ("ranura_arco_centro", 3))
_CON_CAJA = ("espiral", "conica", "empalme", "chaflan", "chaflan_dist_angulo", "chaflan_dos_dist", "desfase", "cota",
             "editar_cota")


def _con_caja(v, caso):
    """Boceto con la caja de `caso` abierta y el foco en el lienzo."""
    if caso in _CAJA_AL_FINAL:
        lz = _boceto(v, caso)
        for p in _CAJA_AL_FINAL[caso]:
            _clic(lz, *p)
    elif caso == "editar_cota":
        lz = _boceto(v, "seleccionar", lambda b: b.agregar_cota("distancia", [b.agregar_linea((-20, 0), (20, 0))], "40"))
        (cid,) = lz.b.cotas
        lz.editar_cota(cid, lz.a_px(0, 8))
    else:
        lz = _boceto(v, caso, _rectangulo)
        _clic(lz, -30, -20) if caso.startswith(("empalme", "chaflan")) else _clic(lz, 8, -20)
        if caso == "cota":
            _clic(lz, 0, -30)
    assert lz.entrada is not None
    lz.setFocus()
    return lz


@pytest.mark.parametrize("herramienta,clics", _CAJA_VIVA)
def test_h9_toda_letra_va_a_la_caja_de_la_figura(ventana, herramienta, clics):
    lz = _dibujando(ventana, herramienta, clics)
    base._teclado(ventana, _LETRAS)
    base._sigue_dibujando(ventana, lz, herramienta)
    assert lz.entrada.campos[0].text() == _LETRAS and len(lz.clics) == clics


@pytest.mark.parametrize("caso", _CON_CAJA)
def test_h9_toda_letra_va_a_la_caja_abierta(ventana, caso):
    lz = _con_caja(ventana, caso)
    herramienta = lz.herramienta
    base._teclado(ventana, _LETRAS)
    base._sigue_dibujando(ventana, lz, herramienta)
    assert lz.entrada.campos[0].text() == _LETRAS


@pytest.mark.parametrize("caso", _CON_CAJA)
def test_h9_un_solo_esc_cierra_la_caja_con_algo_escrito_y_vuelven_los_atajos(ventana, caso):
    from PySide6.QtCore import Qt
    lz = _con_caja(ventana, caso)
    _escribir(lz, "7")
    _tecla(lz.entrada.campos[0], Qt.Key_Escape)
    assert lz.entrada is None and lz.clics == []
    base._teclado(ventana, "r")
    # en Cota sin caja ninguna letra es atajo (B-831: admite expresiones), como antes
    assert lz.herramienta == ("cota" if caso == "cota" else "rectangulo")


def test_h9_en_una_cadena_de_lineas_un_solo_esc_y_despues_la_letra(ventana):
    from PySide6.QtCore import Qt
    lz = _boceto(ventana, "linea")
    for p in ((-30, -10), (20, -10), (5, 20)):
        _clic(lz, *p)
    lz.setFocus()
    _tecla(lz, Qt.Key_Escape)
    base._teclado(ventana, "r")
    assert lz.herramienta == "rectangulo" and len(lz.b.curvas) == 2


def test_h9_en_un_paso_sin_caja_los_atajos_siguen(ventana):
    lz = _dibujando(ventana, "circulo_3p", 2)
    base._teclado(ventana, "l")
    base._sigue_dibujando(ventana, lz, "linea")


@pytest.mark.parametrize("herramienta,nombre,mide", [("linea", "largo", 20), ("circulo", "radio", 20),
                                                     ("rectangulo", "ancho", 20)])
def test_h9_un_nombre_que_empieza_como_un_atajo_queda_como_cota(ventana, herramienta, nombre, mide):
    from PySide6.QtCore import Qt
    if nombre not in ventana.doc.parametros.valores():
        ventana.doc.parametros.agregar(nombre, "40 mm")
    lz = _dibujando(ventana, herramienta, 1)
    base._teclado(ventana, f"{nombre}/2")
    _tecla(lz.entrada.campos[0], Qt.Key_Return)
    cota = next(c for c in lz.b.cotas.values() if c.expresion == f"{nombre}/2")
    assert lz.b.medir(cota) == pytest.approx(mide, abs=1e-6)


@pytest.mark.parametrize("herramienta,clics", [("linea", 1), ("circulo", 1), ("espiral", 2)])
def test_h9_un_nombre_que_no_existe_avisa_y_la_figura_sigue(ventana, herramienta, clics):
    from PySide6.QtCore import Qt
    lz = _dibujando(ventana, herramienta, clics)
    avisos = []
    lz.mensaje.connect(avisos.append)
    lz.setFocus()
    base._teclado(ventana, "noexiste")
    caja = lz.entrada.campos[0]
    _tecla(caja, Qt.Key_Return)
    assert lz.entrada is not None and caja is lz.entrada.campos[0] and caja.styleSheet()
    assert avisos and "\n" not in avisos[-1] and len(avisos[-1]) <= 60, avisos
    assert len(lz.clics) == clics and not lz.b.curvas


# ------------------------------------------------------------ H9, cierre: un solo Esc cierra la caja y cancela la figura
def _esc(v):
    """Como el teclado de verdad: a la ventana, y Qt decide qué control recibe la tecla."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.keyClick(v.windowHandle(), Qt.Key_Escape)


@pytest.mark.parametrize("herramienta,clics", _CAJA_VIVA)
def test_h9_con_algo_escrito_un_solo_esc_cancela_la_figura(ventana, herramienta, clics):
    lz = _dibujando(ventana, herramienta, clics)
    base._teclado(ventana, "7")
    assert lz.entrada is not None
    _esc(ventana)
    base._sigue_dibujando(ventana, lz, herramienta)
    assert lz.entrada is None and lz.clics == [] and not lz.b.curvas and not lz._bloqueos


def test_h9_un_solo_esc_en_una_cadena_conserva_lo_dibujado(ventana):
    lz = _boceto(ventana, "linea")
    for p in ((-30, -10), (20, -10), (5, 20)):
        _clic(lz, *p)
    lz.setFocus()
    base._teclado(ventana, "7")
    _esc(ventana)
    assert lz.entrada is None and lz.clics == [] and len(lz.b.curvas) == 2 and lz.herramienta == "linea"


@pytest.mark.parametrize("caso", ("empalme", "chaflan", "chaflan_dist_angulo", "chaflan_dos_dist"))
def test_h9_un_solo_esc_en_empalme_y_chaflan_suelta_las_lineas(ventana, caso):
    lz = _con_caja(ventana, caso)
    _escribir(lz, "7")
    lz.entrada.campos[0].setFocus()
    _esc(ventana)
    assert lz.entrada is None and lz.picks == [] and lz.herramienta == caso and len(lz.b.curvas) == 4


def test_h9_un_solo_esc_en_el_circulo_de_2_tangentes_suelta_las_lineas(ventana):
    lz = _boceto(ventana, "circulo_2t", _rectangulo)
    _clic(lz, 0, -20)
    _clic(lz, -30, 0)
    lz.setFocus()
    base._teclado(ventana, "7")
    assert lz.entrada is not None and len(lz.picks) == 2
    _esc(ventana)
    assert lz.entrada is None and lz.picks == [] and len(lz.b.curvas) == 4


# ------------------------------------------------------------ H28: «Buscar subrestringidos» con el boceto en conflicto
def _textos_sub(v):
    from PySide6.QtWidgets import QLabel
    p = v.modo_boceto.paleta
    return [w.text() for w in (p._filas_sub.itemAt(i).widget() for i in range(p._filas_sub.count()))
            if isinstance(w, QLabel)]


def _triangulo_imposible(b):
    a, m, c = (b.agregar_punto(*q) for q in ((0, 0), (30, 0), (10, 20)))
    for p, q, cota in ((a, m, "30"), (m, c, "28"), (c, a, "200")):
        b.agregar_cota("distancia", [b.agregar_linea(p, q)], cota)


def test_h28_con_un_conflicto_no_dice_totalmente_restringido(ventana):
    lz = _boceto(ventana, "seleccionar", _triangulo_imposible)
    lz.resolver()
    assert not lz.resultado.ok
    ventana.modo_boceto.paleta.b_buscar_sub.click()
    (texto,) = _textos_sub(ventana)
    assert "conflicto" in texto and "Totalmente" not in texto
    assert lz.aplicar_cambio(lambda: lz.b.cotas.pop(max(lz.b.cotas)))          # resuelto, la lista vuelve a decir qué falta
    assert lz.resultado.ok and lz.subrestringidas()

# ------------------------------------------------------------ H29: documento en pulgadas, una sola unidad en toda caja
@pytest.fixture
def pulgadas(ventana):
    ventana.doc.fijar_unidades(longitud="in")
    yield ventana
    ventana.doc.fijar_unidades(longitud="mm")


def _cota_de_40(b):
    b.agregar_cota("distancia", [b.agregar_linea((-20, 0), (20, 0))], "40")


def _abrir_cota(lz):
    (cid,) = lz.b.cotas
    lz.editar_cota(cid, lz.a_px(0, 8))
    return cid, lz.entrada.campos[0]


def test_h29_la_cota_se_edita_en_la_unidad_que_se_lee(pulgadas):
    lz = _boceto(pulgadas, "seleccionar", _cota_de_40)
    cid, caja = _abrir_cota(lz)
    assert caja.displayText() == "1.574803 in"
    _enter(lz)                                                           # sin tocar nada, la cota no cambia
    assert lz.b.cotas[cid].expresion == "40"
    cid, caja = _abrir_cota(lz)
    _escribir(lz, "2")
    _enter(lz)
    cota = lz.b.cotas[cid]
    assert cota.expresion == "2 in" and lz.b.medir(cota) == pytest.approx(50.8, abs=1e-6)
    assert lz._texto_cota(cota, lz.b.medir(cota)).endswith(" in") and not lz._texto_cota(cota, 50.8).startswith("fx")


@pytest.mark.parametrize("escrito,guardado,mm", [
    ("40 mm", "40 mm", 40), ("2,5", "2,5 in", 63.5), ("1+1", "1 in+1 in", 50.8), ("2^2", "4 in", 101.6), ("10 mm + 2", "10 mm + 2 in", 60.8),
    ("ancho + 1", "ancho + 1 in", 35.4), ("ancho/2", "ancho/2", 5), ("2*ancho", "2*ancho", 20)])
def test_h29_lo_escrito_sin_unidad_es_de_la_unidad_del_documento(pulgadas, escrito, guardado, mm):
    if "ancho" not in pulgadas.doc.parametros.valores():
        pulgadas.doc.parametros.agregar("ancho", "10 mm")
    lz = _boceto(pulgadas, "seleccionar", _cota_de_40)
    cid, _caja = _abrir_cota(lz)
    _escribir(lz, escrito)
    _enter(lz)
    cota = lz.b.cotas[cid]
    assert cota.expresion == guardado and lz.b.medir(cota) == pytest.approx(mm, abs=1e-6)


def test_h29_dibujando_lo_escrito_son_pulgadas_y_se_ve(pulgadas):
    lz = _dibujando(pulgadas, "circulo", 1)
    (campo,) = lz._campos_vivos()
    from omnicad.ui.editor_boceto_comun import texto_valor
    assert texto_valor(25.4) == "1.000 in" and campo.clave == "diametro"
    base._teclado(pulgadas, "2")
    _tecla(lz.entrada.campos[0], _enter_qt())
    (cota,) = lz.b.cotas.values()
    assert cota.expresion == "2 in" and lz.b.medir(cota) == pytest.approx(50.8, abs=1e-6)


def _enter_qt():
    from PySide6.QtCore import Qt
    return Qt.Key_Return


@pytest.mark.parametrize("herramienta", ("empalme", "chaflan", "chaflan_dos_dist", "desfase"))
def test_h29_las_cajas_de_modificar_proponen_y_leen_pulgadas(pulgadas, herramienta):
    lz = _con_caja(pulgadas, herramienta)
    assert all(c.displayText().endswith(" in") or c.displayText() == "0" for c in lz.entrada.campos)
    for i in range(len(lz.entrada.campos)):
        _escribir(lz, "0.1", i)
    assert [c.text() for c in lz.entrada.campos] == ["0.1 in"] * len(lz.entrada.campos)
    antes = set(lz.b.curvas)
    _enter(lz)
    assert set(lz.b.curvas) - antes


def test_h29_el_patron_muestra_y_lee_pulgadas(pulgadas):
    lz = _boceto(pulgadas, "seleccionar", lambda b: b.agregar_circulo((0, 0), 2))
    lz.seleccion = list(lz.b.curvas)
    lz.set_herramienta("patron_rectangular")
    panel = pulgadas.modo_boceto.patron
    campo = panel.campos["distancia1"]
    assert campo.displayText() == "1.181102" and campo.text() == "30"
    assert [r.text() for c, r, _a in panel._largos if c is campo] == ["in"]
    campo.selectAll()
    campo.insert("2")
    assert lz.patron.textos["distancia1"] == "2 in"
    assert lz.patron.aceptar()
    xs = sorted(lz.b.puntos[c.centro].x for c in lz.b.curvas.values())
    assert xs[-1] - xs[0] == pytest.approx(50.8, abs=1e-6)


def test_h29_en_milimetros_las_cajas_no_cambian(ventana):
    lz = _boceto(ventana, "seleccionar", _cota_de_40)
    cid, caja = _abrir_cota(lz)
    assert caja.displayText() == "40"
    _escribir(lz, "2")
    assert caja.text() == "2"
    _enter(lz)
    assert lz.b.cotas[cid].expresion == "2"

# ------------------------------------------------------------ H30: arco de punto central con el barrido escrito
def _arco_escrito(ventana, barrido):
    """Centro (0,0), inicio (20,0), el ratón hacia arriba, y el barrido tecleado."""
    lz = _boceto(ventana, "arco_centro")
    _clic(lz, 0, 0)
    _clic(lz, 20, 0)
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    p = _px(lz, 5, 15)
    QApplication.sendEvent(lz, QMouseEvent(QMouseEvent.MouseMove, p, lz.mapToGlobal(QPoint(p)), Qt.NoButton,
                                           Qt.NoButton, Qt.NoModifier))
    lz.setFocus()
    base._teclado(ventana, barrido)
    return lz


def _barrido_del_arco(lz):
    import math
    (a,) = [c for c in lz.b.curvas.values() if c.tipo == "arco"]
    (cx, cy), (x0, y0), (x1, y1) = (lz.b.coords(p) for p in (a.centro, a.inicio, a.fin))
    g = math.degrees(math.atan2(y1 - cy, x1 - cx) - math.atan2(y0 - cy, x0 - cx)) % 360
    return g, ((x0 + x1) / 2, (y0 + y1) / 2)


@pytest.mark.parametrize("escrito,grados,medio", [("90", 90, (10, 10)), ("-90", 90, (10, -10)), ("45", 45, None),
                                                  ("270", 270, (10, -10)), ("-270", 270, (10, 10))])
def test_h30_el_barrido_escrito_va_para_su_lado_y_queda_como_cota(ventana, escrito, grados, medio):
    from PySide6.QtCore import Qt
    lz = _arco_escrito(ventana, escrito)
    (campo,) = lz._campos_vivos()
    assert campo.clave == "barrido" and campo.valor == pytest.approx(grados, abs=1e-6)          # la vista previa
    _tecla(lz.entrada.campos[0], Qt.Key_Return)
    g, m = _barrido_del_arco(lz)
    assert g == pytest.approx(grados, abs=1e-6) and lz.resultado.ok
    if medio:
        assert m == pytest.approx(medio, abs=0.2)          # el radio sale de un clic en píxeles: solo importa el lado
    if grados > 180:          # la cota leería otro número que el escrito: el arco solo, sin cota ni radios
        assert not lz.b.cotas and [r.tipo for r in lz.b.restricciones.values()] == ["fijo"]     # el centro, en el origen
        assert [c.tipo for c in lz.b.curvas.values()] == ["arco"]
        return
    (k,) = [k for k in lz.b.cotas.values() if k.tipo == "angulo"]
    assert lz.b.medir(k) == pytest.approx(grados, abs=1e-6)
    assert lz.evaluar(k.expresion, "angulo") == pytest.approx(grados, abs=1e-6)


def test_h30_media_vuelta_queda_con_los_radios_colineales(ventana):
    from PySide6.QtCore import Qt
    lz = _arco_escrito(ventana, "180")
    _tecla(lz.entrada.campos[0], Qt.Key_Return)
    assert _barrido_del_arco(lz)[0] == pytest.approx(180, abs=1e-6)
    assert "colineal" in [r.tipo for r in lz.b.restricciones.values()] and lz.resultado.ok
    assert not lz.b.cotas


@pytest.mark.parametrize("escrito", ("0", "360", "-360"))
def test_h30_un_barrido_sin_arco_se_rechaza_en_un_renglon(ventana, escrito):
    from PySide6.QtCore import Qt
    lz = _arco_escrito(ventana, escrito)
    avisos = []
    lz.mensaje.connect(avisos.append)
    caja = lz.entrada.campos[0]
    _tecla(caja, Qt.Key_Return)
    assert not lz.b.curvas and caja.styleSheet() and lz.entrada.campos[0] is caja
    assert avisos and "barrido" in avisos[-1] and "\n" not in avisos[-1] and len(avisos[-1]) <= 60, avisos


# ------------------------------------------------------------ H42: Fijar en grupo se suelta de a uno
def _fijadas(b):
    return sorted(e for r in b.restricciones.values() if r.tipo == "fijo" for e in r.entidades)


def test_h42_de_un_grupo_fijado_se_suelta_de_a_una(ventana):
    lz = _boceto(ventana, "seleccionar", _rectangulo)
    a, b, c, _d = lz.b.curvas
    assert lz.aplicar_restriccion("fijo", [a, b, c]) and _fijadas(lz.b) == [a, b, c]
    lz.set_herramienta("r_fijo")
    _clic(lz, 30, 0)                                             # la línea b, con la herramienta, como un usuario
    assert _fijadas(lz.b) == [a, c]
    assert lz.aplicar_restriccion("fijo", [a]) and _fijadas(lz.b) == [c]
    assert lz.aplicar_restriccion("fijo", [a]) and _fijadas(lz.b) == [a, c]          # lo suelto se vuelve a fijar
    assert lz.aplicar_restriccion("fijo", [a, c]) and _fijadas(lz.b) == []           # dos fijos aparte, de una


def test_h42_soltar_una_es_un_solo_paso_de_deshacer(ventana):
    lz = _boceto(ventana, "seleccionar", _rectangulo)
    a, b = list(lz.b.curvas)[:2]
    lz.aplicar_restriccion("fijo", [a, b])
    lz.aplicar_restriccion("fijo", [a])
    lz.deshacer()
    assert _fijadas(lz.b) == [a, b]


# ------------------------------------------------------------ H59: al arrastrar un punto con las ayudas, sigue al mouse
def _raton(lz, tipo, pos, botones):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    boton = Qt.LeftButton if tipo != QMouseEvent.MouseMove else Qt.NoButton
    QApplication.sendEvent(lz, QMouseEvent(tipo, pos, lz.mapToGlobal(QPoint(int(pos.x()), int(pos.y()))), boton,
                                           botones, Qt.NoModifier))


def _arrastrar(lz, pid, destino, pasos=20):
    """Lleva el punto `pid` a `destino` en `pasos` movimientos parejos: [(mouse, punto)] en mm, uno por movimiento."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QMouseEvent
    x0, y0 = lz.b.coords(pid)
    _raton(lz, QMouseEvent.MouseButtonPress, lz.a_px(x0, y0), Qt.LeftButton)
    recorrido = []
    for i in range(1, pasos + 1):
        pos = lz.a_px(x0 + (destino[0] - x0) * i / pasos, y0 + (destino[1] - y0) * i / pasos)
        _raton(lz, QMouseEvent.MouseMove, pos, Qt.LeftButton)
        recorrido.append((lz.a_mm(pos), lz.b.coords(pid)))
    _raton(lz, QMouseEvent.MouseButtonRelease, pos, Qt.NoButton)
    return recorrido


def _rectangulo_dibujado(ventana, empalme=False):
    """Rectángulo suelto hecho con la herramienta (con sus H/V) y, con `empalme`, una esquina redondeada al lado."""
    lz = _boceto(ventana, "rectangulo")
    _clic(lz, 10, 10)
    _clic(lz, 50, 40)
    if empalme:
        abajo, derecha = list(lz.b.curvas)[0], list(lz.b.curvas)[1]
        assert lz.aplicar_cambio(lambda: lz.b.empalme(abajo, derecha, 6.0, (30, 10), (50, 25)))
    lz.set_herramienta("seleccionar")
    esquina = min(lz.b.puntos, key=lambda i: math.dist(lz.b.coords(i), (50, 40)))
    return lz, esquina


def _medidas(recorrido):
    saltos = [math.dist(a[1], b[1]) for a, b in zip(recorrido, recorrido[1:], strict=False)]
    return max(saltos), max(math.dist(m, p) for m, p in recorrido), math.dist(*recorrido[-1])


@pytest.mark.parametrize("empalme", (False, True))
def test_h59_el_punto_arrastrado_sigue_al_mouse(ventana, empalme):
    lz, esquina = _rectangulo_dibujado(ventana, empalme)
    assert lz.ajustes_inf["inferencias"]                                    # con las ayudas prendidas
    paso = math.dist((50, 40), (65, 55)) / 20
    salto, atraso, final = _medidas(_arrastrar(lz, esquina, (65, 55)))
    print(f"H59 empalme={empalme}: salto mayor {salto:.2f} mm (paso del mouse {paso:.2f}), atraso {atraso:.2f}, "
          f"final {final:.2f}")
    assert salto < 1.5 * paso and atraso < 0.5 and final < 0.5


def test_h59_las_ayudas_siguen_enganchando_con_lo_quieto(ventana):
    lz, esquina = _rectangulo_dibujado(ventana)
    quieto = lz.b.agregar_punto(80, 58)                                     # un punto suelto, ajeno al rectángulo
    lz.resolver()
    _arrastrar(lz, esquina, (65, 58.3))
    assert lz.b.coords(esquina)[1] == pytest.approx(58.0, abs=1e-6) and lz.b.coords(quieto) == (80, 58)


# ------------------------------------------------------------ Boceto 3D (H23, H24, H25 y H58)
def _boceto3d(v, herramienta):
    """Boceto nuevo en la ventana (vista de arriba) con «Boceto 3D» marcado y la herramienta puesta."""
    from PySide6.QtWidgets import QApplication
    _boceto(v)
    m = v.modo_boceto
    m.paleta.checks["boceto3d"].setChecked(True)
    _herramienta3d(m, herramienta)
    QApplication.processEvents()
    return m, m.interaccion3d


def _herramienta3d(m, clave):
    m.paleta.h3d.setCurrentIndex(m.paleta.h3d.findData(clave))


def _clic3d(m, it, x, y):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mouseClick(m.lienzo, Qt.LeftButton, Qt.NoModifier, it.a_pantalla((x, y, 0)).toPoint())


def _curvas3d(m):
    return list(m.boceto.geo3d.get("curvas", {}).values())


def _puntos3d(m, curva):
    return [m.boceto.geo3d["puntos"][i] for i in curva["puntos"]]


def test_h23_al_cambiar_de_herramienta_la_figura_nace_donde_se_hizo_clic(ventana):
    m, it = _boceto3d(ventana, "linea")
    _clic3d(m, it, 10, 10)
    _clic3d(m, it, 40, 25)
    _herramienta3d(m, "punto")
    assert it.picks == []
    _clic3d(m, it, -30, -25)
    nuevo = list(m.boceto.geo3d["puntos"].values())[-1]
    assert nuevo == pytest.approx((-30, -25, 0), abs=0.3)


def _linea_elegida_3d(v):
    m, it = _boceto3d(v, "linea")
    _clic3d(m, it, 10, 10)
    _clic3d(m, it, 40, 10)
    _herramienta3d(m, "seleccionar")
    return m, it


def test_h24_supr_borra_la_linea_3d_elegida_y_no_lo_2d_de_antes(ventana):
    from PySide6.QtCore import Qt
    m, it = _linea_elegida_3d(ventana)
    otra = m.boceto.agregar_linea((-40, -30), (-10, -30))
    m.lienzo.seleccion = [otra]                        # algo 2D elegido desde antes: el clic en lo 3D lo suelta
    _clic3d(m, it, 30, 10)
    assert it.seleccion and m.lienzo.seleccion == []
    _tecla(m.lienzo, Qt.Key_Delete)
    assert not _curvas3d(m) and otra in m.boceto.curvas
    m.lienzo.deshacer()                                # un solo paso
    assert len(_curvas3d(m)) == 1


def test_h24_si_se_ven_elegidas_las_dos_se_borran_las_dos(ventana):
    from PySide6.QtCore import Qt
    m, it = _linea_elegida_3d(ventana)
    otra = m.boceto.agregar_linea((-40, -30), (-10, -30))
    _clic3d(m, it, 30, 10)
    _tecla(m.lienzo, Qt.Key_A, Qt.ControlModifier)     # además, todo lo 2D
    _tecla(m.lienzo, Qt.Key_Delete)
    assert not _curvas3d(m) and otra not in m.boceto.curvas
    m.lienzo.deshacer()                                # lo 3D y lo 2D vuelven juntos
    assert len(_curvas3d(m)) == 1 and otra in m.boceto.curvas
    m.lienzo.rehacer()
    assert not _curvas3d(m) and otra not in m.boceto.curvas


@pytest.mark.parametrize("eje", [0, 1])
def test_h58_un_clic_junto_al_asa_dibuja(ventana, eje):
    """Arriba, los planos YZ y ZX se ven de canto: una raya sobre los ejes que se comía el clic de al lado."""
    m, it = _boceto3d(ventana, "circulo")
    _clic3d(m, it, 25, -25)                            # la tríada se muda al centro
    largo = it._largo()                                # 90 px en mm
    lado, al_costado = 0.275 * largo, largo * 12 / 90  # a la altura del asa, 12 px al costado (sin alineado que ayude)
    borde = (25 + lado, -25 - al_costado) if eje == 0 else (25 - al_costado, -25 + lado)
    _clic3d(m, it, *borde)
    (c,) = _curvas3d(m)
    assert c["tipo"] == "circulo" and c["radio"] == pytest.approx(math.hypot(lado, al_costado), abs=0.3)
    assert it.triada.plano == "xy"


def test_h58_sobre_el_cuadrado_del_plano_activo_tambien_se_dibuja(ventana):
    m, it = _boceto3d(ventana, "punto")
    d = 0.27 * it._largo()
    _clic3d(m, it, d, d)                               # en el medio del cuadrado XY, que ya es el activo
    (p,) = m.boceto.geo3d["puntos"].values()
    assert p == pytest.approx((d, d, 0), abs=0.3)


def _agregar(m, puntos, largo="", bloqueo="libre"):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    m.paleta.bloqueo3d.setCurrentIndex(m.paleta.bloqueo3d.findData(bloqueo))
    for campo, texto in ((m.paleta.puntos3d, puntos), (m.paleta.largo3d, largo)):
        campo.clear()
        QTest.keyClicks(campo, texto)
    QTest.mouseClick(m.paleta.b3d, Qt.LeftButton)


@pytest.mark.parametrize("herramienta,puntos,tipos", [
    ("arco", "0,0,0; 10,0,0; 5,5,0", ["arco"]),
    ("circulo", "0,0,0; 10,0,0", ["circulo"]),
    ("rectangulo", "0,0,0; 10,5,0", ["linea"] * 4),
    ("elipse", "0,0,0; 10,0,0; 0,4,0", ["elipse"]),
    ("conica", "0,0,0; 10,0,0; 5,5,0", ["conica"]),
    ("spline", "0,0,0; 10,5,0; 20,0,0", ["spline"]),
])
def test_h25_agregar_hace_la_figura_de_la_herramienta(ventana, herramienta, puntos, tipos):
    m, _it = _boceto3d(ventana, herramienta)
    assert m.paleta.b3d.isEnabled()
    _agregar(m, puntos)
    assert [c["tipo"] for c in _curvas3d(m)] == tipos and not m.paleta.puntos3d.styleSheet()
    if herramienta == "circulo":
        assert _curvas3d(m)[0]["radio"] == pytest.approx(10)


def test_h25_texto_y_puntos_que_faltan(ventana):
    m, _it = _boceto3d(ventana, "texto")
    _agregar(m, "0,0,0")
    assert _curvas3d(m)
    _herramienta3d(m, "circulo")
    antes = len(_curvas3d(m))
    _agregar(m, "0,0,0")
    assert len(_curvas3d(m)) == antes and m.paleta.puntos3d.styleSheet()
    assert ventana.area.toast.texto.text() in ("", "⚠ Boceto 3D: Círculo: 2 puntos: centro y borde.")
    _agregar(m, "0,0,0; 0,0,10", bloqueo="libre")      # el borde fuera del plano activo: no se inventa otro radio
    assert len(_curvas3d(m)) == antes


@pytest.mark.parametrize("herramienta,bloqueo,motivo", [
    ("seleccionar", "libre", "«Seleccionar» no agrega nada."),
    ("circulo", "x", "Con un eje de tríada: solo Línea."),
])
def test_h25_agregar_en_gris_dice_por_que(ventana, herramienta, bloqueo, motivo):
    m, _it = _boceto3d(ventana, herramienta)
    m.paleta.bloqueo3d.setCurrentIndex(m.paleta.bloqueo3d.findData(bloqueo))
    assert not m.paleta.b3d.isEnabled() and m.paleta.ayuda3d.text() == motivo == m.paleta.b3d.toolTip()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    m.paleta.puntos3d.setText("0, 0, 0; 10, 0, 0")          # Intro en el campo con el botón en gris: avisa, no agrega
    QTest.keyClick(m.paleta.puntos3d, Qt.Key_Return)
    assert not _curvas3d(m) and m.paleta.puntos3d.styleSheet()
    _herramienta3d(m, "linea")
    assert m.paleta.b3d.isEnabled() and "Dibujá" in m.paleta.ayuda3d.text()


@pytest.mark.parametrize("unidad,escrito,mm", [
    ("mm", "10,5", 10.5), ("mm", "10 mm", 10), ("mm", "-20", -20), ("mm", "ancho / 2", 20),
    ("in", "2", 50.8), ("in", "10 mm", 10)])
def test_h25_el_largo_acepta_coma_unidades_y_parametros(ventana, unidad, escrito, mm):
    ventana.doc.fijar_unidades(longitud=unidad)
    try:
        ventana.doc.parametros.agregar("ancho", "40 mm")
        m, _it = _boceto3d(ventana, "linea")
        assert m.paleta.largo3d.placeholderText() == f"{unidad}, con signo"
        _agregar(m, "0,0,0", escrito, "x")
        (c,) = _curvas3d(m)
        a, b = _puntos3d(m, c)
        assert b[0] - a[0] == pytest.approx(mm, abs=1e-6)
    finally:
        ventana.doc.fijar_unidades(longitud="mm")


def test_h25_un_largo_que_no_se_entiende_no_habla_del_signo(ventana):
    m, _it = _boceto3d(ventana, "linea")
    _agregar(m, "0,0,0", "nada", "x")
    assert not _curvas3d(m) and m.paleta.largo3d.styleSheet()
    _agregar(m, "0,0,0", "", "x")
    assert not _curvas3d(m) and m.paleta.largo3d.styleSheet()


# ------------------------------------------------------------ H31: el punto base escrito se valida
def _transformando(ventana, herramienta):
    lz = _boceto(ventana, "seleccionar", lambda b: b.agregar_linea((0, 0), (10, 0)))
    lz.seleccion = [c for c in lz.b.curvas if c > 0]
    lz.set_herramienta(herramienta)
    return lz, ventana.modo_boceto._paneles["transformar"]


def _teclear(campo, texto):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    campo.selectAll()
    if texto:
        QTest.keyClicks(campo, texto)
    else:
        QTest.keyClick(campo, Qt.Key_Delete)


@pytest.mark.parametrize("herramienta", ["mover", "escala"])
@pytest.mark.parametrize(("clave", "texto"), [("base_x", "abc"), ("base_y", ""), ("base_y", "1/0")])
def test_h31_un_punto_base_que_no_se_entiende_se_marca_y_no_mueve(ventana, herramienta, clave, texto):
    from PySide6.QtCore import Qt
    lz, panel = _transformando(ventana, herramienta)
    _teclear(panel.campos["base_x"], "5")
    _teclear(panel.campos["base_y"], "5")
    if herramienta == "mover":
        _teclear(panel.campos["dx"], "7")
    assert panel.boton_ok.isEnabled()
    antes = lz.b.a_dict()
    _teclear(panel.campos[clave], texto)
    assert panel.campos[clave].styleSheet() and not panel.boton_ok.isEnabled()
    _tecla(panel.campos[clave], Qt.Key_Return)
    assert lz.b.a_dict() == antes and lz.herramienta == herramienta
    _teclear(panel.campos[clave], "5")
    assert panel.boton_ok.isEnabled() and not panel.campos[clave].styleSheet()


def test_h31_en_mover_los_dos_campos_vacios_son_sin_punto_base(ventana):
    lz, panel = _transformando(ventana, "mover")
    _teclear(panel.campos["base_x"], "5")
    assert not panel.boton_ok.isEnabled()                      # falta Base Y
    _teclear(panel.campos["base_x"], "")
    assert panel.boton_ok.isEnabled() and lz.transformar.base is None


def test_h25_ninguna_figura_dice_raton(ventana):
    m, _it = _boceto3d(ventana, "linea")
    h3d = m.paleta.h3d
    assert not [h3d.itemText(i) for i in range(h3d.count()) if "(ratón)" in h3d.itemText(i)]     # B-1902


# ------------------------------------------------------------ H52 y B-1661: las tarjetas y el aviso no tapan
def _procesar():
    from PySide6.QtTest import QTest
    QTest.qWait(60)


def _esperar(condicion, segundos=5):
    """Atiende los eventos hasta que `condicion` se cumpla: con el servidor cargado un tiempo fijo no alcanza."""
    from PySide6.QtTest import QTest
    limite = time.monotonic() + segundos
    while not condicion() and time.monotonic() < limite:
        QTest.qWait(10)


@pytest.fixture
def angosta(ventana):
    """La ventana de la auditoría (1024×700); después vuelve al tamaño que tenía."""
    antes = ventana.size()
    ventana.resize(1024, 700)
    _procesar()
    yield ventana
    ventana.resize(antes)
    _procesar()


def _rect_en_area(ventana, lz):
    """Lo dibujado, como rectángulo en px del área del visor."""
    from PySide6.QtCore import QRectF
    pts = [p + lz.pos().toPointF() for p in (lz.a_px(*q) for c in lz.b.curvas.values()
                                             for poli in lz._polilineas(c) for q in poli)]
    xs, ys = [p.x() for p in pts], [p.y() for p in pts]
    return QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


@pytest.mark.parametrize(("herramienta", "panel"), [("mover", "transformar"), ("patron_rectangular", "patron")])
def test_h52_en_ventana_angosta_la_tarjeta_no_tapa_el_dibujo(angosta, herramienta, panel):
    from PySide6.QtCore import QRectF
    lz = _boceto(angosta, "seleccionar", lambda b: b.agregar_circulo((0, 0), 4))
    lz.encuadrar([])
    lz.escala, lz.centro = 4.0, [0.0, 0.0]
    if lz.visor is not None:
        lz.visor.distancia *= 4                                  # el dibujo, chico en el medio de la vista
        lz._camara()
    lz.set_herramienta(herramienta)
    _procesar()
    tarjeta = angosta.modo_boceto._paneles[panel]
    assert tarjeta.isVisible() and not QRectF(tarjeta.geometry()).intersects(_rect_en_area(angosta, lz))


def test_b1661_el_aviso_no_tapa_la_tarjeta_ni_la_barra_de_vista(angosta):
    lz = _boceto(angosta, "seleccionar", lambda b: b.agregar_circulo((0, 0), 4))
    lz.set_herramienta("patron_rectangular")
    _procesar()
    angosta.aviso_flotante("Un aviso de prueba que ocupa dos renglones en la tarjeta.")
    _procesar()
    area, tarjeta = angosta.area, angosta.modo_boceto._paneles["patron"]
    aviso = area.toast.geometry()
    assert not aviso.intersects(tarjeta.geometry()) and not aviso.intersects(area.barra.geometry())
    assert not aviso.intersects(angosta.modo_boceto.paleta.geometry())


# ------------------------------------------------------------ H53: 5 campos a la vista y el resto en «Más opciones»
def _a_la_vista(tarjeta):
    """Filas con un control a la vista (sin contar «Más opciones»)."""
    if hasattr(tarjeta, "filas"):
        return [c for c, (_e, w) in tarjeta.filas.items() if w.isVisibleTo(tarjeta)]
    f = tarjeta.form_contexto
    return [f.itemAt(i, f.ItemRole.LabelRole).widget().text() for i in range(f.rowCount())
            if f.itemAt(i, f.ItemRole.LabelRole) is not None and f.itemAt(i, f.ItemRole.FieldRole).widget().isVisibleTo(tarjeta)]


def _tarjeta_de(ventana, herramienta):
    m = ventana.modo_boceto
    m.herramienta(herramienta)
    _procesar()
    nombre = {"patron_rectangular": "patron", "patron_circular": "patron", "mover": "transformar",
              "escala": "transformar"}.get(herramienta)
    return m._paneles[nombre] if nombre else m.tarjeta


@pytest.mark.parametrize(("herramienta", "todas"), [("mover", 10), ("escala", 6), ("patron_rectangular", 10),
                                                    ("patron_circular", 9), ("perfil_giratorio", 8),
                                                    ("isoparametrica", 7), ("estrella", 6)])
def test_h53_cada_tarjeta_abre_con_5_campos_y_no_pierde_ninguno(ventana, herramienta, todas):
    _boceto(ventana)
    tarjeta = _tarjeta_de(ventana, herramienta)
    assert tarjeta.isVisible() and not tarjeta.mas.abierta and 0 < len(_a_la_vista(tarjeta)) <= 5, _a_la_vista(tarjeta)
    tarjeta.mas.boton.click()
    _procesar()
    assert len(_a_la_vista(tarjeta)) == todas, _a_la_vista(tarjeta)
    tarjeta.mas.boton.click()
    _procesar()
    assert len(_a_la_vista(tarjeta)) <= 5


def test_h53_editar_un_patron_con_algo_escondido_cambiado_abre_mas_opciones(ventana):
    lz = _boceto(ventana, "seleccionar", lambda b: b.agregar_circulo((0, 0), 2))
    lz.seleccion = [c for c in lz.b.curvas if c > 0]
    panel = _tarjeta_de(ventana, "patron_rectangular")
    assert not panel.mas.abierta
    panel.mas.boton.click()
    _teclear(panel.campos["angulo1"], "30")
    panel.mas.boton.click()                                        # cerrada, dice lo que tiene puesto
    assert "30" in panel.mas.resumen.text() and not panel.mas.abierta
    panel.aceptado.emit()
    assert lz.herramienta == "seleccionar"
    ident = lz.b.patrones[0]["id"]
    lz.editar_patron(ident)
    _procesar()
    assert panel.isVisible() and panel.mas.abierta and panel.campos["angulo1"].isVisible()
    lz.set_herramienta("seleccionar")
    _procesar()
    assert not _tarjeta_de(ventana, "patron_rectangular").mas.abierta      # uno nuevo, de fábrica: plegada


def test_h53_la_estrella_con_algo_escondido_cambiado_vuelve_abierta(ventana):
    lz = _boceto(ventana)
    tarjeta = _tarjeta_de(ventana, "estrella")
    lz.opciones["circulos_estrella"] = False
    ventana.modo_boceto.herramienta("seleccionar")
    tarjeta = _tarjeta_de(ventana, "estrella")
    assert tarjeta.mas.abierta


def test_h53_la_isoparametrica_pone_a_la_vista_el_campo_que_cuenta(ventana):
    from PySide6.QtWidgets import QComboBox
    _boceto(ventana)
    tarjeta = _tarjeta_de(ventana, "isoparametrica")
    assert "Distancia" not in _a_la_vista(tarjeta)
    combo = next(c for c in tarjeta.contexto.findChildren(QComboBox) if c.findData("distancia") >= 0)
    combo.setCurrentIndex(combo.findData("distancia"))
    _esperar(lambda: "Distancia" in _a_la_vista(tarjeta))     # la tarjeta se rearma diferida (es su combo)
    assert "Distancia" in _a_la_vista(tarjeta) and "Cantidad" not in _a_la_vista(tarjeta)
    assert len(_a_la_vista(tarjeta)) <= 5


def test_h53_suprimir_desmarcada_no_queda_escondida_para_el_siguiente_patron(ventana):
    lz = _boceto(ventana, "seleccionar", lambda b: b.agregar_circulo((0, 0), 2))
    lz.seleccion = [c for c in lz.b.curvas if c > 0]
    panel = _tarjeta_de(ventana, "patron_rectangular")
    panel.mas.boton.click()
    panel.casillas["suprimir"].setChecked(False)
    lz.set_herramienta("seleccionar")
    _procesar()
    assert _tarjeta_de(ventana, "patron_rectangular").casillas["suprimir"].isChecked()


def test_h53_en_experto_la_seccion_queda_como_la_dejo_la_persona(ventana):
    antes = ventana.prefs.q.value("interfaz/modo")
    ventana.prefs.q.setValue("interfaz/modo", "experto")
    try:
        _boceto(ventana)
        panel = _tarjeta_de(ventana, "patron_rectangular")
        panel.mas.boton.click()
        for abierta in (True, False):
            ventana.modo_boceto.herramienta("seleccionar")
            _procesar()
            assert _tarjeta_de(ventana, "patron_rectangular").mas.abierta is abierta
            panel.mas.boton.click()
    finally:
        ventana.prefs.q.setValue("plugins/mas_opciones/boceto_PanelPatron", False)
        ventana.prefs.q.setValue("interfaz/modo", antes)


def _mover_lo_elegido(ventana):
    lz = _boceto(ventana, "seleccionar", lambda b: b.agregar_linea((0, 0), (10, 0)))
    lz.seleccion = [c for c in lz.b.curvas if c > 0]
    panel = _tarjeta_de(ventana, "mover")
    return lz, panel


def test_h53_mover_deja_crear_copia_a_la_vista_y_el_campo_activo_no_se_esconde(ventana):
    lz, panel = _mover_lo_elegido(ventana)
    assert _a_la_vista(panel) == ["seleccion", "dx", "dy", "angulo", "copiar"]
    assert lz.transformar.campo == "seleccion" and "ΔX" in panel.guia.text()
    lz.transformar.enter()                                    # sin nada que mover: no sale ni duplica, pide cuánto
    assert lz.herramienta == "mover" and len([c for c in lz.b.curvas if c > 0]) == 1
    assert panel.window().focusWidget() is panel.campos["dx"]
    panel.mas.boton.click()                                   # con la sección abierta, el punto base se pide como antes
    lz.transformar.enter()
    assert lz.transformar.campo == "base" and "base" in _a_la_vista(panel)


def test_h53_mover_con_el_mouse_sin_abrir_mas_opciones(ventana):
    lz, panel = _mover_lo_elegido(ventana)
    assert lz._asas is not None and not panel.mas.abierta
    _apretar_y_mover(lz, (5, 0), (8, 4))                      # el asa nace en el centro de lo elegido
    _soltar(lz, (8, 4))
    assert float(panel.campos["dx"].text()) == pytest.approx(3, abs=0.6)
    assert float(panel.campos["dy"].text()) == pytest.approx(4, abs=0.6)

# ------------------------------------------------------------ H54: lo que se lee mientras se dibuja entra en un renglón
def _literales_de_aviso():
    """(archivo:línea, texto) de lo que las herramientas del boceto mandan a la barra de abajo (cada «{}» cuenta 6)."""
    import ast
    from pathlib import Path
    ui = Path(__file__).resolve().parent.parent / "omnicad" / "ui"
    nombres = ("editor_boceto*.py", "modo_boceto.py", "patron_boceto.py", "objetos_vectoriales.py")
    for archivo in (a for n in nombres for a in ui.glob(n)):
        for n in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
            if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.args):
                continue
            receptor = getattr(n.func.value, "attr", getattr(n.func.value, "id", ""))
            if not (n.func.attr == "mensaje" or (n.func.attr == "emit" and receptor == "mensaje")):
                continue
            for c in ast.walk(n.args[0]):
                if isinstance(c, ast.JoinedStr):
                    yield f"{archivo.name}:{c.lineno}", "".join(
                        v.value if isinstance(v, ast.Constant) else "{}    " for v in c.values)
                    break
                if isinstance(c, ast.Constant) and isinstance(c.value, str):
                    yield f"{archivo.name}:{c.lineno}", c.value


def test_h54_ningun_aviso_del_boceto_pasa_de_un_renglon():
    from omnicad.ui.editor_boceto import HERRAMIENTAS
    from omnicad.ui.editor_boceto_comun import PISTAS
    largos = [(donde, len(t), t) for donde, t in _literales_de_aviso() if len(t) > 60]
    largos += [(h, len(t), t) for h, t in PISTAS.items() if len(t) > 60]
    assert not largos, largos
    assert set(HERRAMIENTAS) - set(PISTAS) <= {h for h, (n, a) in HERRAMIENTAS.items() if len(f"{n}: {a}") <= 60}


def test_h54_al_elegir_una_herramienta_el_aviso_es_un_renglon(ventana):
    from omnicad.ui.editor_boceto import HERRAMIENTAS
    lz = _boceto(ventana)
    avisos = []
    lz.mensaje.connect(avisos.append)
    for h in HERRAMIENTAS:
        lz.set_herramienta(h)
        lz.set_herramienta("seleccionar")
    assert avisos and max(map(len, avisos)) <= 60, [a for a in avisos if len(a) > 60]


def test_h54_el_conflicto_ocupa_un_renglon_en_la_paleta_y_el_globo_trae_todo(ventana):
    lz = _boceto(ventana, "seleccionar", _triangulo_imposible)
    lz.resolver()
    _procesar()
    estado = ventana.modo_boceto.paleta.estado
    assert estado.text().startswith("⚠ ") and len(estado.toolTip()) > len(estado.text())
    assert estado.heightForWidth(estado.width()) < 2 * estado.fontMetrics().lineSpacing()

# ------------------------------------------------------------ H55: pasar el mouse no vuelve a trazar todo el boceto
def _linea_y_circulo(b):
    b.agregar_linea((-20, 0), (20, 0))
    b.agregar_circulo((0, 15), 6)


def test_h55_el_hover_no_rearma_la_imagen_y_la_curva_se_ve_resaltada_con_sus_puntos(ventana):
    from omnicad.ui.editor_boceto_comun import color_lienzo

    def dibujo(b):
        _linea_y_circulo(b)
        b.agregar_linea((-8, 0), (-8, -12))                 # otra línea apoyada en la primera: su punto queda arriba
    lz = _boceto(ventana, "seleccionar", dibujo)
    linea = next(c.id for c in lz.b.curvas.values() if c.tipo == "linea")
    lz._sobre = None
    antes = lz.grab().toImage()
    imagen = lz._capa_img
    lz._sobre = linea
    despues = lz.grab().toImage()
    assert lz._capa_img is imagen                                     # nada que rearmar
    medio = _px(lz, 8, 0)
    assert antes.pixelColor(medio) != despues.pixelColor(medio)
    assert despues.pixelColor(medio).name() == color_lienzo("hover").name()
    for x in (20, -8):                                                # su punta y la que se apoya: arriba del trazo
        assert despues.pixelColor(_px(lz, x, 0)) == antes.pixelColor(_px(lz, x, 0))
    lz._sobre = None
    assert lz.grab().toImage().pixelColor(medio) == antes.pixelColor(medio)


def test_h55_al_trazar_sobran_los_puntos_pegados_pero_no_en_las_figuras_chicas(ventana):
    lz = _boceto(ventana, "seleccionar", _linea_y_circulo)
    circulo = next(c for c in lz.b.curvas.values() if c.tipo == "circulo")
    (entera,) = lz._polilineas(circulo, 2000)
    px, rala = lz._poli_px(entera), lz._poli_rala(entera)
    assert 3 < len(rala) < len(px) / 2 and rala[0] == px[0] and rala[-1] == px[-1]
    chica = tuple((0.3 / lz.px_por_mm() * math.cos(a / 8), 0.3 / lz.px_por_mm() * math.sin(a / 8)) for a in range(51))
    assert lz._poli_rala(chica) == lz._poli_px(chica)                # entera: rala se vería como nada

# ------------------------------------------------------------ la rejilla habla la unidad del documento
def test_en_pulgadas_los_numeros_de_la_rejilla_y_su_paso_son_pulgadas(pulgadas, monkeypatch):
    from PySide6.QtGui import QPainter
    lz = _boceto(pulgadas)
    paso = lz.paso_grilla() / 25.4                                       # redondo en pulgadas: 1, 2 o 5 × 10^k
    assert round(paso / 10 ** math.floor(math.log10(paso)), 6) in (1.0, 2.0, 5.0)
    escritos = []
    monkeypatch.setattr(QPainter, "drawText", lambda _p, *a: escritos.append(a[-1]))
    lz._numeros_rejilla(QPainter())
    mayor = paso * lz.visor.subdivisiones_rejilla()
    valores = [float(t.replace(",", ".")) for t in escritos]
    assert valores and all(abs(v / mayor - round(v / mayor)) < 1e-6 for v in valores)
    assert min(abs(v) for v in valores) == pytest.approx(mayor, abs=1e-6)

# ------------------------------------------------------------ la cota en conflicto se lee también en tema claro
def test_la_etiqueta_de_una_cota_en_conflicto_sigue_al_lienzo_y_se_lee():
    from omnicad.ui import colores_boceto as cb
    from omnicad.ui import temas
    rojo = cb.hex("conflicto")
    for nombre, tema in temas.INCLUIDOS.items():
        lienzo = tema["colores"]["visor_arriba"]
        claro = temas.luminancia(lienzo) >= 0.179
        pastilla = cb.fondo_cota(cb.fondo_cota(lienzo, cb.hex("cota", not claro)), rojo)
        assert temas.razon_contraste(pastilla, rojo) >= temas.MIN_CONTRASTE, nombre
        assert (temas.luminancia(pastilla) >= 0.179) is claro, (nombre, lienzo, pastilla)   # nada negro sobre lo claro


# ------------------------------------------------------------ B-1745: terminar con cota renombrada o textos, sin trabar
@pytest.fixture
def pesado(ventana, monkeypatch):
    """Documento «grande» (todo cambio va al proceso aparte) con `d1` citada por un parámetro y por otro paso, y el
    boceto abierto. `hilos`: por cada cálculo aparte, True si se hizo en el hilo de la ventana."""
    from omnicad import api
    from omnicad.nucleo import aislado
    from omnicad.timeline import documento
    v = ventana
    *_, d1, _d2 = base._empezar(v)
    lz, op = base._reabrir(v)
    assert v.modo_boceto.terminar() is True
    v.doc.parametros.agregar("alto", "d1 * 2")
    assert api.llamar(api.Sesion(v.doc), "create_construction_plane", {"plane": "XY", "offset": "d1/4"})["ok"]
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)
    hilos, original = [], documento.Documento.calcular_aparte
    monkeypatch.setattr(documento.Documento, "calcular_aparte", lambda self, *a, **k: (
        hilos.append(threading.current_thread() is threading.main_thread()), original(self, *a, **k))[1])
    v.editar_operacion(op)
    yield v, v.modo_boceto.lienzo, op, d1, hilos
    aislado.cerrar_trabajador()


def _terminar_y_esperar(v):
    """Terminar boceto y esperar a que entre (un paso de deshacer más: los intentos diferidos vuelven atrás) o a que
    vuelva el editor."""
    from PySide6.QtTest import QTest
    n, limite = len(v.doc._deshacer), time.monotonic() + 60
    v.modo_boceto.terminar()
    while not (v.modo_boceto.activo or len(v.doc._deshacer) > n) and time.monotonic() < limite:
        QTest.qWait(20)
    QTest.qWait(50)


def _renombrada(v, op):
    return (sorted(k.nombre for k in v.doc.operacion(op).boceto.cotas.values()),
            v.doc.parametros.obtener("alto").expresion, v.doc.operaciones[-1].expresiones().count("ANCHO/4"))


@pytest.mark.parametrize("configuracion", [False, True])
def test_b1745_renombrar_una_cota_calcula_fuera_del_hilo_de_la_ventana(pesado, monkeypatch, configuracion):
    from omnicad import api
    v, lz, op, d1, hilos = pesado
    if configuracion:              # la tabla de configuraciones también cita la cota
        r = api.llamar(api.Sesion(v.doc), "manage_configurations",
                       {"action": "set", "columns": [{"type": "parameter", "name": "d1"}],
                        "rows": [{"name": "A", "values": ["40"]}]})
        assert r["ok"], r.get("mensaje")
    base._renombrar(monkeypatch, lz, d1, "ANCHO")
    hilos.clear()
    antes, deshacer = v.doc.a_dict(), len(v.doc._deshacer)
    _terminar_y_esperar(v)
    assert hilos and not any(hilos) and not v.modo_boceto.activo and not v.cuadros
    assert _renombrada(v, op) == (["ANCHO", "d2"], "ANCHO * 2", 1)
    if configuracion:
        assert v.doc.configuraciones["columnas"][0]["nombre"] == "ANCHO"
    assert len(v.doc._deshacer) == deshacer + 1                    # un solo Ctrl+Z
    v.doc.deshacer()
    despues = v.doc.a_dict()
    assert {**despues, "contador": 0} == {**antes, "contador": 0}


def test_b1745_los_textos_no_se_ligan_dos_veces_al_repetir(pesado, monkeypatch):
    v, lz, op, d1, hilos = pesado
    lz.aplicar_cambio(lambda: lz.b.agregar_texto((5, 30), "AB", 4.0))
    base._renombrar(monkeypatch, lz, d1, "ANCHO")
    _terminar_y_esperar(v)
    assert not any(hilos) and not v.modo_boceto.activo and not v.cuadros
    (texto,) = [c for c in v.doc.operacion(op).boceto.curvas.values() if c.tipo == "texto"]
    assert (texto.texto, texto.parametro_texto, texto.parametro_altura) == ("{Text}", "Text", "Text_height")
    assert v.doc.parametros.obtener("Text").expresion == "AB"
    assert "Text_1" not in v.doc.parametros
    v.editar_operacion(op)                             # la altura escrita a mano llega a «Text height» (también aparte)
    lz = v.modo_boceto.lienzo
    (texto,) = [c for c in lz.b.curvas.values() if c.tipo == "texto"]
    lz.aplicar_cambio(lambda: setattr(texto, "altura_expr", "9 mm"))
    hilos.clear()
    _terminar_y_esperar(v)
    assert hilos and not any(hilos) and not v.modo_boceto.activo and not v.cuadros
    assert v.doc.parametros.evaluar("Text_height") == pytest.approx(9)
    v.editar_operacion(op)                             # borrado, sus parámetros se sueltan con el boceto ya reemplazado
    lz = v.modo_boceto.lienzo
    (texto,) = [c for c in lz.b.curvas.values() if c.tipo == "texto"]
    lz.aplicar_cambio(lambda: lz.b.eliminar(texto.id))
    hilos.clear()
    deshacer = len(v.doc._deshacer)
    _terminar_y_esperar(v)
    assert hilos and not any(hilos) and not v.modo_boceto.activo and not v.cuadros
    assert "Text" not in v.doc.parametros and "Text_height" not in v.doc.parametros
    assert len(v.doc._deshacer) == deshacer + 1


@pytest.mark.parametrize("caso", ["cancelar", "rechazo", "falla_aparte"])
def test_b1745_cancelar_rechazo_y_falla_del_calculo_aparte(pesado, monkeypatch, caso):
    from omnicad.nucleo import aislado
    from omnicad.timeline import documento
    from omnicad.timeline.documento import ErrorDocumento
    v, lz, op, d1, _hilos = pesado
    base._renombrar(monkeypatch, lz, d1, "ANCHO")
    boceto, doc = lz.b.a_dict(), base._foto(v.doc)
    original = documento.Documento.calcular_aparte

    def calcular(self, *a, **k):
        if threading.current_thread() is threading.main_thread():
            return original(self, *a, **k)                 # el camino de siempre
        if caso == "cancelar":
            v._espera.cancelado = True                     # Esc en plena espera
            time.sleep(0.2)
            raise aislado.Cancelado("lo cancelaste")
        if caso == "falla_aparte":
            raise ErrorDocumento("No se pudo calcular.")
        return original(self, *a, **k)
    monkeypatch.setattr(documento.Documento, "calcular_aparte", calcular)
    if caso == "cancelar":
        monkeypatch.setattr(aislado, "cerrar_trabajador", lambda **k: None)
    if caso == "rechazo":
        base._rechazar(monkeypatch, v, que="reemplazar")
    _terminar_y_esperar(v)
    if caso == "falla_aparte":
        assert not v.modo_boceto.activo and not v.cuadros and _renombrada(v, op) == (["ANCHO", "d2"], "ANCHO * 2", 1)
        return
    assert v.modo_boceto.activo and v.modo_boceto.lienzo.b.a_dict() == boceto and base._foto(v.doc) == doc
    assert ("Cálculo cancelado" if caso == "cancelar" else "No entra.") in v.area.toast.texto.text()


# ------------------------------------------------------------ B-1662: la caja de cota rechaza la cita circular
@pytest.mark.parametrize("texto", ["d2", "d1/2", "ANCHO=d2", "d2 + 1"])
def test_b1662_la_caja_de_cota_rechaza_la_cita_circular(ventana, texto):
    lz, *_, d1, d2 = base._empezar(ventana)                  # d1 = 40, d2 = d1/2
    boceto, pasos, dichos = lz.b.a_dict(), len(lz.historial), []
    lz.mensaje.connect(dichos.append)
    base._editar(lz, d1, texto)
    assert lz.entrada is not None and lz.entrada.campos[0].styleSheet()          # la caja sigue, en rojo
    assert dichos[-1].startswith("Referencia circular") and "\n" not in dichos[-1]
    assert lz.b.a_dict() == boceto and len(lz.historial) == pasos
    lz.entrada.aceptado.emit(["50"])                          # se corrige ahí mismo
    assert lz.entrada is None and lz.b.cotas[d1].expresion == "50"
    base._editar(lz, d2, "d1/4")                              # citar a otra cota sigue andando
    assert lz.b.cotas[d2].expresion == "d1/4" and ventana.modo_boceto.terminar() is True


def _reabrir_con_parametros(v, parametros):
    """El boceto de `_empezar` (d1 = 40, d2 = d1/2) terminado, con esos parámetros de usuario, y reabierto."""
    from omnicad import api
    base._empezar(v)
    assert v.modo_boceto.terminar() is True
    for nombre, expresion in parametros:
        r = api.llamar(api.Sesion(v.doc), "create_parameter", {"name": nombre, "expression": expresion})
        assert r["ok"], r
    (op,) = [o for o in v.doc.operaciones if o.TIPO == "boceto"]
    v.editar_operacion(op.id)
    lz = v.modo_boceto.lienzo
    return lz, {k.nombre: i for i, k in lz.b.cotas.items()}


@pytest.mark.parametrize("parametros, texto", [
    ([("P", "d1")], "P/2"),
    ([("P", "d2")], "P"),                                   # por el parámetro y después por otra cota
    ([("P", "d1"), ("Q", "P * 2")], "ANCHO=Q"),             # dos parámetros en el medio
])
def test_b1662_la_cita_circular_a_traves_de_un_parametro(ventana, parametros, texto):
    lz, ids = _reabrir_con_parametros(ventana, parametros)
    boceto, pasos, dichos = lz.b.a_dict(), len(lz.historial), []
    lz.mensaje.connect(dichos.append)
    base._editar(lz, ids["d1"], texto)
    assert lz.entrada is not None and lz.entrada.campos[0].styleSheet()          # la caja sigue, en rojo
    assert dichos[-1] == "Referencia circular: la cota d1 depende de sí misma."
    assert lz.b.a_dict() == boceto and len(lz.historial) == pasos
    lz.entrada.aceptado.emit(["50"])
    assert lz.entrada is None and ventana.modo_boceto.terminar() is True


def test_b1662_citar_un_parametro_sin_circulo_sigue_andando(ventana):
    lz, ids = _reabrir_con_parametros(ventana, [("P", "d1")])
    base._editar(lz, ids["d2"], "P/4")
    assert lz.entrada is None and lz.b.cotas[ids["d2"]].expresion == "P/4"
    assert ventana.modo_boceto.terminar() is True


# ------------------------------------------------------------ B-1663: el rechazo marca en rojo la cota que cita
def _pixeles_rojos(lz, cid):
    """Píxeles del color de conflicto en la caja del texto de la cota, tal como se ve."""
    from omnicad.ui.editor_boceto_comun import color_lienzo
    imagen, rojo = lz.grab().toImage(), color_lienzo("conflicto")
    zona, n = lz._zonas_cotas[cid].toRect(), 0
    for x in range(zona.left(), zona.right() + 1):
        for y in range(zona.top(), zona.bottom() + 1):
            c = imagen.pixelColor(x, y)
            n += abs(c.red() - rojo.red()) + abs(c.green() - rojo.green()) + abs(c.blue() - rojo.blue()) < 60
    return n


@pytest.mark.parametrize("de_d1, de_d2, culpables", [
    ("d2", "d1/2", None),           # ciclo: el motivo nombra una de las dos cotas
    ("40", "nada/2", "d2"),         # el motivo nombra algo que no es una cota: se marca la que lo usa
])
def test_b1663_el_rechazo_al_terminar_marca_la_cota_que_cita(ventana, de_d1, de_d2, culpables):
    lz, *_, d1, d2 = base._empezar(ventana)

    def romper():
        lz.b.cotas[d1].expresion, lz.b.cotas[d2].expresion = de_d1, de_d2
    lz.aplicar_cambio(romper)
    assert ventana.modo_boceto.terminar() is False
    lz, motivo = ventana.modo_boceto.lienzo, ventana.modo_boceto.rechazo
    marcadas = {i for i, k in lz.b.cotas.items() if k.nombre == culpables or f"'{k.nombre}'" in motivo}
    assert len(marcadas) == 1 and lz.cotas_en_rojo() == marcadas, motivo
    (mala,) = marcadas
    assert _pixeles_rojos(lz, mala) > 5 and _pixeles_rojos(lz, ({d1, d2} - marcadas).pop()) == 0
    base._editar(lz, mala, "20")                             # al corregirla se va el rojo
    assert lz.cotas_en_rojo() == set() and _pixeles_rojos(lz, mala) == 0
    assert ventana.modo_boceto.terminar() is True


def test_b1663_un_rechazo_que_no_nombra_cotas_no_marca_ninguna(ventana, monkeypatch):
    base._empezar(ventana)
    base._rechazar(monkeypatch, ventana)
    assert ventana.modo_boceto.terminar() is False
    assert ventana.modo_boceto.lienzo.cotas_en_rojo() == set()


# ------------------------------------------------------------ B-1664: cambiar el contenido de un texto es un paso
def _texto_guardado(v):
    """Un boceto con el texto «AB» terminado (queda ligado a su parámetro), reabierto y con su cuadro abierto."""
    from PySide6.QtCore import Qt
    lz = _boceto(v, "texto")
    _clic(lz, 0, 0)
    _clic(lz, 30, 15)
    _teclear_texto(lz, "AB")
    assert v.modo_boceto.terminar()
    (op,) = [o for o in v.doc.operaciones if o.TIPO == "boceto"]
    v.editar_operacion(op.id)
    lz = v.modo_boceto.lienzo
    (tid,) = [i for i, c in lz.b.curvas.items() if c.tipo == "texto"]
    lz.editar_texto(tid, lz.a_px(2, 2))
    assert lz.focusPolicy() != Qt.NoFocus and lz.entrada is not None
    return lz, tid


def _teclear_texto(lz, texto):
    """Reemplaza todo lo del cuadro de texto del lienzo y acepta con Ctrl+Enter."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    _tecla(lz, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClicks(lz, texto)
    _tecla(lz, Qt.Key_Return, Qt.ControlModifier)


def _dice(v):
    return v.doc.parametros.obtener("Text").expresion


def _por_el_panel(v, lz, texto):
    """Como en «Contenido» del panel Carácter: se escribe, el campo pierde el foco y se acepta con ✓."""
    panel = v.modo_boceto.caracter
    panel.valor_parametro_texto.setText(texto)
    panel.valor_parametro_texto.editingFinished.emit()
    panel.aceptado.emit()
    assert lz.entrada is None


@pytest.mark.parametrize("donde", ["cuadro", "panel"])
def test_b1664_un_solo_deshacer_vuelve_el_texto(ventana, donde):
    lz, _tid = _texto_guardado(ventana)
    pasos = len(ventana.doc._deshacer)
    _teclear_texto(lz, "XY") if donde == "cuadro" else _por_el_panel(ventana, lz, "XY")
    assert _dice(ventana) == "XY" and len(lz.historial) == 1
    for _vuelta in range(2):
        ventana.acciones["deshacer"].trigger()
        assert _dice(ventana) == "AB" and not lz.historial and len(ventana.doc._deshacer) == pasos
        ventana.acciones["rehacer"].trigger()
        assert _dice(ventana) == "XY" and len(lz.historial) == 1 and len(ventana.doc._deshacer) == pasos + 1


def test_b1664_aceptar_el_texto_sin_cambiarlo_no_deja_un_paso_vacio(ventana):
    from PySide6.QtCore import Qt
    lz, _tid = _texto_guardado(ventana)
    pasos = len(ventana.doc._deshacer)
    _tecla(lz, Qt.Key_Return, Qt.ControlModifier)
    assert lz.entrada is None and not lz.historial and len(ventana.doc._deshacer) == pasos


def test_b1664_con_otro_cambio_en_el_medio_deshacer_vuelve_solo_el_texto(ventana):
    from omnicad import api
    lz, _tid = _texto_guardado(ventana)
    _teclear_texto(lz, "XY")
    assert api.llamar(api.Sesion(ventana.doc), "create_parameter", {"name": "ancho", "expression": "7"})["ok"]
    ventana.acciones["deshacer"].trigger()
    assert _dice(ventana) == "AB" and ventana.doc.parametros.obtener("ancho").expresion == "7"


def test_b1664_despues_de_terminar_tambien_alcanza_un_deshacer(ventana):
    lz, _tid = _texto_guardado(ventana)
    assert ventana.modo_boceto.terminar()                          # sin cambios: ningún paso vacío
    pasos = len(ventana.doc._deshacer)
    (op,) = [o for o in ventana.doc.operaciones if o.TIPO == "boceto"]
    ventana.editar_operacion(op.id)
    assert ventana.modo_boceto.terminar() and len(ventana.doc._deshacer) == pasos
    ventana.editar_operacion(op.id)
    lz = ventana.modo_boceto.lienzo
    (tid,) = [i for i, c in lz.b.curvas.items() if c.tipo == "texto"]
    lz.editar_texto(tid, lz.a_px(2, 2))
    _teclear_texto(lz, "XY")
    assert ventana.modo_boceto.terminar() and _dice(ventana) == "XY"
    ventana.acciones["deshacer"].trigger()
    assert _dice(ventana) == "AB"


@pytest.mark.parametrize("con_marco", [False, True])
def test_b1664_un_texto_viejo_sin_parametro_no_pierde_nada_al_terminar(ventana, con_marco):
    from omnicad.restricciones import Boceto
    from omnicad.timeline.operaciones import OpBoceto
    b = Boceto()
    tid = b.agregar_texto((10, 20), "Viejo")                # como en los proyectos viejos: sin parámetro ligado
    if con_marco:
        b.marco_texto_ajustado(tid)
    ventana.doc.agregar(OpBoceto(ventana.doc.nuevo_id(), "Boceto1", plano="XY", boceto=b))
    op_id, antes = ventana.doc.operaciones[-1].id, base._foto(ventana.doc)

    def abrir():
        ventana.editar_operacion(op_id)
        return ventana.modo_boceto.lienzo

    def guardado():
        t = base._guardado(ventana).curvas[tid]
        return t.texto, t.altura, t.parametro_texto

    original = guardado()
    abrir()
    assert ventana.modo_boceto.terminar() and base._foto(ventana.doc) == antes      # sin cambios: ni un paso
    for texto, altura in (("Viejo", 12.0), ("Nuevo", 12.0)):     # primero solo la altura, después solo el contenido
        lz, previo = abrir(), guardado()
        lz.editar_texto(tid, lz.a_px(10, 20))
        lz.entrada.campos[1].setText(f"{altura:g}")
        _teclear_texto(lz, texto)
        assert ventana.modo_boceto.terminar() and guardado() == (texto, altura, None)
        ventana.acciones["deshacer"].trigger()                                     # un solo paso
        assert guardado() == previo
        ventana.acciones["rehacer"].trigger()
        assert guardado() == (texto, altura, None)
    assert original[0] == "Viejo" and original[1] != 12.0


@pytest.mark.parametrize("como", ["en_el_mismo_cuadro", "en_dos_veces", "solo_contenido_dos_veces",
                                  "con_deshacer_y_rehacer_adentro"])
def test_b1664_varios_cambios_de_un_texto_ligado_se_deshacen_de_una_al_terminar(ventana, como):
    lz, tid = _texto_guardado(ventana)
    pasos, altura = len(ventana.doc._deshacer), lz.b.curvas[tid].altura

    def estado():
        return _dice(ventana), base._guardado(ventana).curvas[tid].altura

    def editar(contenido, alto=None):
        if lz.entrada is None:
            lz.editar_texto(tid, lz.a_px(2, 2))
        if alto:
            lz.entrada.campos[1].setText(alto)
        _teclear_texto(lz, contenido)

    if como == "en_el_mismo_cuadro":
        editar("XY", "12")
    elif como == "solo_contenido_dos_veces":
        editar("ZZ")
        editar("XY")
    else:
        editar("XY")
        editar("XY", "12")
    if como == "con_deshacer_y_rehacer_adentro":
        for accion in ("deshacer", "deshacer", "rehacer", "rehacer"):
            ventana.acciones[accion].trigger()
    final = ("XY", altura if como == "solo_contenido_dos_veces" else 12.0)
    assert ventana.modo_boceto.terminar() is True and estado() == final
    assert len(ventana.doc._deshacer) == pasos + 1
    ventana.acciones["deshacer"].trigger()                                          # un solo Ctrl+Z
    assert estado() == ("AB", altura)
    ventana.acciones["rehacer"].trigger()
    assert estado() == final


def test_b1664_texto_y_altura_de_una_tambien_con_el_calculo_aparte(pesado):
    from PySide6.QtTest import QTest
    v, lz, op, _d1, hilos = pesado
    lz.aplicar_cambio(lambda: lz.b.agregar_texto((5, 30), "AB", 4.0))
    _terminar_y_esperar(v)                                  # entra y queda ligado a «Text» y «Text_height»
    v.editar_operacion(op)
    lz = v.modo_boceto.lienzo
    (tid,) = [i for i, c in lz.b.curvas.items() if c.tipo == "texto"]
    deshacer = len(v.doc._deshacer)
    lz.editar_texto(tid, lz.a_px(7, 32))
    lz.entrada.campos[1].setText("9")
    _teclear_texto(lz, "XY")
    hilos.clear()
    v.modo_boceto.terminar()

    def valores():
        return v.doc.parametros.obtener("Text").expresion, v.doc.parametros.evaluar("Text_height")
    limite = time.monotonic() + 60
    while (v.modo_boceto.activo or valores() != ("XY", 9)) and time.monotonic() < limite:
        QTest.qWait(20)
    QTest.qWait(50)
    assert hilos and not any(hilos) and not v.modo_boceto.activo and not v.cuadros
    assert len(v.doc._deshacer) == deshacer + 1
    v.doc.deshacer()
    assert valores() == ("AB", 4)


# ------------------------------------------------------------ B-2002: en Boceto 3D manda la herramienta de la cinta
def _con_3d(v, avisos=None):
    """Boceto nuevo con la casilla «Boceto 3D» marcada, sin tocar la lista de la paleta."""
    from PySide6.QtWidgets import QApplication
    _boceto(v)
    m = v.modo_boceto
    m.paleta.checks["boceto3d"].setChecked(True)
    QApplication.processEvents()
    if avisos is not None:
        v.mensaje = lambda texto, ms=5000: avisos.append(texto)
    return m, m.interaccion3d


@pytest.fixture
def sin_avisos_pegados(ventana):
    yield ventana
    ventana.__dict__.pop("mensaje", None)          # la ventana es la del módulo


@pytest.mark.parametrize("accion,en_3d,clics,tipos", [
    ("sk_circulo", "circulo", [(10, 10), (30, 10)], ["circulo"]),
    ("sk_rectangulo", "rectangulo", [(-30, -20), (10, 15)], ["linea"] * 4),
    ("sk_arco", "arco", [(-20, 0), (20, 0), (0, 15)], ["arco"]),
    ("sk_elipse", "elipse", [(0, 0), (30, 0), (0, 12)], ["elipse"]),
    ("sk_conica", "conica", [(-20, 0), (20, 0), (0, 15)], ["conica"]),
])
def test_b2002_la_cinta_cambia_la_herramienta_del_boceto_3d(ventana, accion, en_3d, clics, tipos):
    m, it = _con_3d(ventana)
    m.acciones["sk_linea"].trigger()
    m.acciones[accion].trigger()
    assert m.paleta.h3d.currentData() == en_3d and it.herramienta == en_3d and m.acciones[accion].isChecked()
    for c in clics:
        _clic3d(m, it, *c)
    assert [c["tipo"] for c in _curvas3d(m)] == tipos and not m.boceto.curvas


def test_b2002_el_atajo_tambien_la_cambia(ventana):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    m, it = _con_3d(ventana)
    m.acciones["sk_linea"].trigger()
    QTest.keyClick(m.lienzo, Qt.Key_C)
    _clic3d(m, it, 10, 10)
    _clic3d(m, it, 30, 10)
    assert m.paleta.h3d.currentData() == "circulo" and [c["tipo"] for c in _curvas3d(m)] == ["circulo"]


def test_b2002_la_lista_de_la_paleta_marca_el_boton_de_la_cinta(ventana):
    m, _it = _con_3d(ventana)
    for clave, boton in (("circulo", "sk_circulo"), ("spline", "sk_spline_ajuste"), ("punto", "sk_punto")):
        _herramienta3d(m, clave)
        assert m.acciones[boton].isChecked() and f"sk_{m.lienzo.herramienta}" == boton
    _herramienta3d(m, "seleccionar")
    assert not any(a.isChecked() for k, a in m.acciones.items() if k in ("sk_circulo", "sk_punto", "sk_spline_ajuste"))
    assert m.lienzo.herramienta == "seleccionar"


@pytest.mark.parametrize("como", ["esc", "cinta"])
def test_b2002_seleccionar_y_esc_dejan_de_dibujar_y_supr_borra(ventana, como):
    from PySide6.QtCore import Qt
    m, it = _con_3d(ventana)
    m.acciones["sk_linea"].trigger()
    _clic3d(m, it, 10, 10)
    _clic3d(m, it, 40, 10)
    if como == "esc":
        _tecla(m.lienzo, Qt.Key_Escape)                 # corta la cadena: sigue en Línea
        assert it.picks == [] and m.paleta.h3d.currentData() == "linea"
        _tecla(m.lienzo, Qt.Key_Escape)                 # sin figura a medias: sale de la herramienta
    else:
        ventana.acciones["seleccionar"].trigger()
    assert m.paleta.h3d.currentData() == "seleccionar" and not m.acciones["sk_linea"].isChecked()
    _clic3d(m, it, 30, 10)                              # elige la línea, no dibuja
    assert len(_curvas3d(m)) == 1 and it.picks == [] and it.seleccion
    _tecla(m.lienzo, Qt.Key_Delete)
    assert not _curvas3d(m)


@pytest.mark.parametrize("accion", ["sk_rectangulo_3p", "sk_linea_medio", "sk_alargar", "sk_recortar",
                                    "sk_r_horizontal_vertical"])
def test_b2002_lo_que_no_esta_en_3d_queda_en_gris_y_no_cambia_lo_que_dibuja(sin_avisos_pegados, accion):
    avisos = []
    m, it = _con_3d(sin_avisos_pegados, avisos)
    m.acciones["sk_linea"].trigger()
    avisos.clear()
    assert not m.acciones[accion].isEnabled()                      # P-588
    m.acciones[accion].trigger()
    assert not avisos and m.lienzo.herramienta == "linea" and m.paleta.h3d.currentData() == "linea"
    _clic3d(m, it, 10, 10)
    _clic3d(m, it, 40, 25)
    assert [c["tipo"] for c in _curvas3d(m)] == ["linea"] and not m.boceto.curvas


def test_b2002_una_restriccion_sobre_lo_2d_elegido_se_aplica_igual(sin_avisos_pegados):
    from PySide6.QtCore import Qt
    avisos = []
    m, it = _con_3d(sin_avisos_pegados, avisos)
    linea = m.boceto.agregar_linea((-40, -30), (-10, -29))
    _tecla(m.lienzo, Qt.Key_A, Qt.ControlModifier)
    m.lienzo.seleccion = [linea]
    m.lienzo._notificar_seleccion()                          # como la app en cada cambio de selección (P-588)
    m.acciones["sk_r_horizontal_vertical"].trigger()
    assert any(r.tipo == "horizontal" for r in m.boceto.restricciones.values())
    assert not any("Boceto 3D" in a for a in avisos), avisos
    assert it.herramienta == "seleccionar"


def test_b2002_prender_y_apagar_no_cambia_la_herramienta_en_la_mano(ventana):
    from PySide6.QtWidgets import QApplication
    lz = _boceto(ventana, "seleccionar")
    m = ventana.modo_boceto
    casilla = m.paleta.checks["boceto3d"]
    m.acciones["sk_circulo"].trigger()
    _clic(lz, 0, 0)                                     # un círculo 2D a medias: se descarta al pasar a 3D
    casilla.setChecked(True)
    QApplication.processEvents()
    assert lz.clics == [] and m.paleta.h3d.currentData() == "circulo" and m.acciones["sk_circulo"].isChecked()
    casilla.setChecked(False)
    assert lz.herramienta == "circulo" and m.acciones["sk_circulo"].isChecked()
    _clic(lz, 0, 0)
    _clic(lz, 15, 0)
    assert len(lz.b.curvas) == 1 and not _curvas3d(m)   # en 2D, como siempre


def test_b2002_marcar_sin_herramienta_dibuja_con_la_de_la_paleta_y_al_apagar_vuelve(ventana):
    m, it = _con_3d(ventana)
    assert m.paleta.h3d.currentData() == "linea" and m.acciones["sk_linea"].isChecked()
    _clic3d(m, it, 10, 10)
    _clic3d(m, it, 40, 10)
    assert len(_curvas3d(m)) == 1
    m.acciones["sk_romper_vinculo"].trigger()           # comandos que no cambian la herramienta: sigue prestada
    m.acciones["sk_proyectar_eje"].trigger()
    m.paleta.checks["boceto3d"].setChecked(False)
    assert m.lienzo.herramienta == "seleccionar" and not m.acciones["sk_linea"].isChecked()


def test_b2002_spline_punto_y_texto_desde_la_cinta(ventana):
    from PySide6.QtCore import Qt
    m, it = _con_3d(ventana)
    m.acciones["sk_spline_ajuste"].trigger()
    for c in ((-30, 0), (0, 20), (30, 0)):
        _clic3d(m, it, *c)
    _tecla(m.lienzo, Qt.Key_Return)
    assert [c["tipo"] for c in _curvas3d(m)] == ["spline"]
    n = len(m.boceto.geo3d["puntos"])
    m.acciones["sk_punto"].trigger()
    _clic3d(m, it, 40, -30)
    assert len(m.boceto.geo3d["puntos"]) == n + 1
    n = len(_curvas3d(m))
    m.acciones["sk_texto"].trigger()
    assert m._paneles["caracter"].isHidden()             # la tarjeta de letras 2D no vale en 3D
    _clic3d(m, it, -60, -40)
    assert len(_curvas3d(m)) > n and not m.boceto.curvas


def test_b2002_desde_la_paleta_el_foco_no_salta_al_lienzo(ventana):
    from PySide6.QtCore import Qt
    m, _it = _con_3d(ventana)
    ventana.activateWindow()
    m.paleta.h3d.setFocus()
    _tecla(m.paleta.h3d, Qt.Key_Down)                   # de Línea a Spline, con el teclado
    _tecla(m.paleta.h3d, Qt.Key_Down)
    assert m.paleta.h3d.currentData() == "punto" and m.paleta.h3d.hasFocus() and m.lienzo.herramienta == "punto"


def test_b2002_reabrir_un_boceto_con_dibujo_3d_arranca_en_seleccionar(ventana):
    from omnicad.restricciones import Boceto
    from omnicad.restricciones import boceto3d as b3
    boceto = Boceto()
    b3.agregar_linea(boceto, (30, 30, 0), (60, 30, 0))
    ventana._iniciar_boceto(boceto, base.PLANO, {"op": None, "plano": "XY", "marco": None})
    m = ventana.modo_boceto
    it = m.interaccion3d
    assert m.paleta.checks["boceto3d"].isChecked() and m.paleta.h3d.currentData() == "seleccionar"
    _clic3d(m, it, 45, 30)
    assert len(_curvas3d(m)) == 1 and it.picks == [] and it.seleccion


# ------------------------------------------------------------ B-2002: TODAS las herramientas, sacadas de la app
def _claves_sk(items):
    """Las claves `sk_*` de un grupo de la cinta, con sus submenús."""
    if isinstance(items, str):
        return [items] if items.startswith("sk_") else []
    if isinstance(items, (list, tuple)):
        return [k for x in items for k in _claves_sk(x)]
    return _claves_sk(list(items.values())) if isinstance(items, dict) else []


_HERRAMIENTAS = [(clave, h) for clave, _t, h, _a, _i in ACCIONES_BOCETO]
_COMANDOS_CREAR = sorted({k for nombre, _f, items in GRUPOS_BOCETO if nombre == "CREAR" for k in _claves_sk(items)}
                         - {clave for clave, _h in _HERRAMIENTAS})
_LEJOS = [(-60, -40), (-20, -20), (-50, 20)]           # lejos entre sí y de la tríada, sin alinearse


@pytest.mark.parametrize("clave,h", _HERRAMIENTAS, ids=[h for _c, h in _HERRAMIENTAS])
def test_b2002_cada_herramienta_dibuja_lo_suyo_o_esta_en_gris(sin_avisos_pegados, clave, h):
    from PySide6.QtCore import Qt
    from omnicad.ui.triada3d import EN_3D, PUNTOS_HERRAMIENTA
    v, avisos = sin_avisos_pegados, []
    m, it = _con_3d(v, avisos)
    m.acciones["sk_linea"].trigger()                    # con algo en la mano: lo peor sería que siga dibujando eso
    avisos.clear()
    antes = m.boceto.a_dict()
    m.acciones[clave].trigger()
    if h == "proyectar_eje":                            # actúa en el acto: no es una herramienta que quede en la mano
        assert m.lienzo.herramienta == "linea"
        return
    if h == "cota":                                     # BOC-86: acota lo que hay, no dibuja
        assert m.paleta.h3d.currentData() == "cota" and m.acciones[clave].isChecked()
        _clic3d(m, it, *_LEJOS[0])
        assert m.boceto.a_dict() == antes and it.picks == []
        return
    if h in EN_3D:
        en_3d = EN_3D[h]
        assert m.paleta.h3d.currentData() == en_3d and m.acciones[clave].isChecked()
        for c in _LEJOS[:3 if en_3d == "spline" else PUNTOS_HERRAMIENTA[en_3d]]:
            _clic3d(m, it, *c)
        if en_3d == "spline":
            _tecla(m.lienzo, Qt.Key_Return)
        tipos = {"punto": set(), "rectangulo": {"linea"}}.get(en_3d, {en_3d})
        assert {c["tipo"] for c in _curvas3d(m)} == tipos and m.boceto.geo3d["puntos"] and not m.boceto.curvas
    else:                                               # P-588: en gris; pulsarla no cambia nada de lo que está en la mano
        assert not m.acciones[clave].isEnabled() and m.lienzo.herramienta == "linea"
        assert m.boceto.a_dict() == antes and it.picks == [] and not avisos, avisos
        return
    for salir in ("esc", "cinta"):
        m.acciones[clave].trigger()
        _clic3d(m, it, 60, 40)                          # una figura a medias (o un punto)
        if salir == "esc":
            _tecla(m.lienzo, Qt.Key_Escape)
            _tecla(m.lienzo, Qt.Key_Escape)
        else:
            v.acciones["seleccionar"].trigger()
        assert m.paleta.h3d.currentData() == "seleccionar", salir
        antes = m.boceto.a_dict()
        for c in ((60, -40), (20, 45), (65, -15)):      # donde no hay nada: ni dibuja ni elige
            _clic3d(m, it, *c)
        assert m.boceto.a_dict() == antes and it.picks == [], salir


@pytest.mark.parametrize("clave", _COMANDOS_CREAR)
def test_b2002_los_comandos_de_crear_no_dejan_dibujando_otra_cosa(sin_avisos_pegados, clave):
    from PySide6.QtCore import Qt
    v, avisos = sin_avisos_pegados, []
    m, it = _con_3d(v, avisos)
    m.acciones["sk_linea"].trigger()
    avisos.clear()
    (m.acciones.get(clave) or v.acciones[clave]).trigger()
    if v.panel is None:                                 # actuó sobre lo elegido (sigue Línea) o avisó
        assert it.herramienta == "linea" or (it.herramienta == "seleccionar" and "Boceto 3D" in avisos[-1]), avisos
        return
    assert m.lienzo.testAttribute(Qt.WA_TransparentForMouseEvents)     # el clic es del panel: no llega al Boceto 3D
    v.panel.cancelar()


@pytest.mark.parametrize("clave", ["sk_proyectar_superficie", "sk_curva_interseccion"])
def test_b2002_con_un_panel_abierto_el_clic_elige_para_el_panel(sin_avisos_pegados, clave):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    v = sin_avisos_pegados
    m, it = _con_3d(v)
    assert m.lienzo.aplicar_cambio(lambda: m.boceto.agregar_linea((-60, -40), (-20, -40)), anclar=False)
    m.acciones["sk_linea"].trigger()
    px = it.a_pantalla((-40, -40, 0)).toPoint()
    v.acciones[clave].trigger()
    # como el mouse de verdad: el lienzo es transparente y el clic cae en la vista 3D de abajo
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, v.visor.mapFromGlobal(m.lienzo.mapToGlobal(px)))
    assert v.panel.valores.get("curvas"), v.panel.valores
    assert not m.boceto.geo3d.get("curvas")
    v.panel.cancelar()


# ------------------------------------------------------------ B-1998: con la vista alejada, dos textos de cota no se pisan
def _dos_cotas_vecinas():
    from omnicad.nucleo import geometria as g
    from omnicad.restricciones import Boceto
    from omnicad.timeline.parametros import TablaParametros
    from omnicad.ui.editor_boceto import Lienzo
    b = Boceto()
    cids = []
    for x0 in (0, 22):                                   # dos tramos seguidos, con su texto donde lo deja el clic
        k = b.agregar_cota("distancia", [b.agregar_linea((x0, 0), (x0 + 20, 0))], "20")
        cid = getattr(k, "id", k)
        b.cotas[cid].datos.update(desfase=-6.0, texto=0.0)
        cids.append(cid)
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    lz.ajustar_grilla = False
    lz.resize(800, 500)
    lz.resolver()
    return lz, cids


def _corrido(lz, cid, x_mm):
    """Cuántos px quedó el texto de `cid` de su lugar propio (el medio de su tramo)."""
    lz.grab()
    return lz._zonas_cotas[cid].center().x() - lz.a_px(x_mm, 0).x()


def test_b1998_con_la_vista_alejada_los_textos_no_se_pisan(app_qt):
    lz, (vieja, nueva) = _dos_cotas_vecinas()
    guardado = {i: dict(c.datos) for i, c in lz.b.cotas.items()}
    lz.escala = 8.0                                       # de cerca cada uno queda donde se lo dejó
    assert abs(_corrido(lz, vieja, 10)) < 0.6 and abs(_corrido(lz, nueva, 32)) < 0.6
    lz.escala = 1.5
    lz.grab()
    assert not lz._fondos_cotas[vieja].intersects(lz._fondos_cotas[nueva])
    assert abs(_corrido(lz, vieja, 10)) < 0.6             # la más vieja no se mueve
    assert _corrido(lz, nueva, 32) > 3                    # la más nueva se aparta hacia su lado
    assert {i: c.datos for i, c in lz.b.cotas.items()} == guardado
    assert lz._zona_en(lz._zonas_cotas[nueva].center()) == nueva     # el clic va al texto donde se ve


@pytest.mark.parametrize("tercera", [None, (10, 4)], ids=["dos", "tres encimados"])
def test_b1998_al_alejar_de_a_poco_el_texto_no_salta(app_qt, tercera):
    lz, (_vieja, nueva) = _dos_cotas_vecinas()
    if tercera is not None:
        x, y = tercera
        k = lz.b.agregar_cota("distancia", [lz.b.agregar_linea((x, y), (x + 20, y))], "20")
        lz.b.cotas[getattr(k, "id", k)].datos.update(desfase=-6.0, texto=0.0)
        lz.resolver()
    escala, corridos = 8.0, []
    while escala > 0.5:
        lz.escala = escala
        corridos.append(_corrido(lz, nueva, 32))
        escala *= 0.99
    assert max(corridos) > 20                             # llegó a apartarse
    assert max(abs(a - b) for a, b in zip(corridos, corridos[1:], strict=False)) < 2


def test_b1998_arrastrando_los_textos_quedan_como_al_soltar(app_qt):
    lz, (vieja, nueva) = _dos_cotas_vecinas()
    otra = lz.b.agregar_linea((0, 30), (10, 30))
    lz.escala = 1.5
    punto = lz.b.curvas[otra].p2
    for arrastrada in (punto, ("cota", vieja, None)):     # con la imagen de las quietas y con la vieja moviéndose
        lz._arrastre = arrastrada
        for i in range(3):
            if arrastrada == punto:
                lz._mover_punto(punto, (10.0 + i, 30.0))
            else:
                lz.b.mover_cota(lz.b.cotas[vieja], (12.0 + i, -6.0))
            lz.grab()
            arrastrando = {k: z.getRect() for k, z in lz._zonas_cotas.items()}
            assert not lz._fondos_cotas[vieja].intersects(lz._fondos_cotas[nueva])
        lz._arrastre = None
        lz.grab()
        assert {k: z.getRect() for k, z in lz._zonas_cotas.items()} == arrastrando


def test_b1998_agarrar_el_texto_apartado_lo_lleva_al_cursor(app_qt):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    lz, (_vieja, nueva) = _dos_cotas_vecinas()
    lz.escala = 1.5
    lz.show()
    lz.grab()
    desde = lz._zonas_cotas[nueva].center().toPoint()
    hasta = desde + QPoint(60, 40)
    QTest.mousePress(lz, Qt.LeftButton, Qt.NoModifier, desde)
    QTest.mouseMove(lz, desde + QPoint(30, 20))
    QTest.mouseMove(lz, hasta)
    QTest.mouseRelease(lz, Qt.LeftButton, Qt.NoModifier, hasta)
    lz.grab()
    centro = lz._zonas_cotas[nueva].center()
    lz.close()
    assert abs(centro.x() - hasta.x()) < 2 and abs(centro.y() - hasta.y()) < 16     # el texto va sobre la línea


def test_b1998_si_la_imagen_de_los_textos_falla_se_pintan_igual(app_qt, monkeypatch):
    lz, (vieja, nueva) = _dos_cotas_vecinas()

    def falla(*_a):
        raise RuntimeError("caché rota")
    monkeypatch.setattr(type(lz), "_textos_quietos", falla)
    lz.escala = 1.5
    lz.grab()
    quieto = lz.grab().toImage()
    lz._arrastre = lz.b.curvas[lz.b.agregar_linea((0, 30), (10, 30))].p2
    lz.grab()
    zonas = lz._zonas_cotas
    assert zonas[vieja].isValid() and zonas[nueva].isValid() and lz.grab().toImage().size() == quieto.size()


def test_b1998_dos_textos_girados_que_no_se_tocan_no_se_mueven(app_qt):
    from omnicad.nucleo import geometria as g
    from omnicad.restricciones import Boceto
    from omnicad.timeline.parametros import TablaParametros
    from omnicad.ui.editor_boceto import Lienzo
    b = Boceto()
    cids = []
    for x0 in (0.0, 8.0):                                # dos cotas paralelas a 45°: sus cajas rectas se cruzan
        k = b.agregar_cota("distancia", [b.agregar_linea((x0, 0), (x0 + 20, 20))], "28.284", referencia=True)
        cid = getattr(k, "id", k)
        b.cotas[cid].datos.update(desfase=4.0, texto=0.0)
        cids.append(cid)
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    lz.resize(800, 500)
    lz.escala = 6.0                                      # 34 px entre una y otra: los rótulos (19 px) no se tocan
    lz.grab()
    a, c = (lz._fondos_cotas[i] for i in cids)
    assert a.intersects(c)
    assert lz._zonas_cotas[cids[1]].center().x() - lz._zonas_cotas[cids[0]].center().x() == pytest.approx(8 * 6.0, abs=0.6)


def test_b1998_apinadas_con_la_vista_muy_lejos_no_se_van_lejos_de_su_cota(app_qt):
    lz, (vieja, nueva) = _dos_cotas_vecinas()
    linea = lz.b.cotas[vieja].entidades[0]
    for _ in range(30):                                   # 30 cotas de referencia en el mismo lugar
        k = lz.b.agregar_cota("distancia", [linea], "20", referencia=True)
        lz.b.cotas[getattr(k, "id", k)].datos.update(desfase=-6.0, texto=0.0)
    lz.escala = 1.5
    lz.grab()
    propio = lz._zonas_cotas[vieja].center()
    iguales = [z.center() for i, z in lz._zonas_cotas.items() if i != nueva]
    lejos = max(math.hypot(q.x() - propio.x(), q.y() - propio.y()) for q in iguales)
    assert 15 < lejos < 160                               # las primeras se separan; ninguna se va lejos


# ------------------------------------------------------------ B-1996: citar una referencia que mide lo que se mueve
def _rectangulo_con_referencia(lado_ref):
    """Rectángulo con d1 = 20 en el primer lado y la cota de referencia d3 en `lado_ref`, más una línea suelta."""
    def preparar(b):
        lados = b.agregar_rectangulo((0, 0), (20, 10))
        suelta = b.agregar_linea((0, 30), (15, 30))
        for nombre, linea, texto, ref in (("d1", lados[0], "20", False), ("d3", lados[lado_ref], "20", True),
                                          ("d4", suelta, "15", True)):
            k = b.agregar_cota("distancia", [linea], texto if not ref else "0", referencia=ref)
            b.cotas[getattr(k, "id", k)].nombre = nombre
    return preparar


def _ids(lz):
    return {k.nombre: i for i, k in lz.b.cotas.items()}


@pytest.mark.parametrize("lado_ref", [0, 2], ids=["la misma línea", "el lado opuesto"])  # el alto: B-2003
def test_b1996_citar_la_referencia_de_su_figura_se_rechaza_en_la_caja(ventana, lado_ref):
    lz = _boceto(ventana, preparar=_rectangulo_con_referencia(lado_ref))
    boceto, dichos = lz.b.a_dict(), []
    lz.mensaje.connect(dichos.append)
    base._editar(lz, _ids(lz)["d1"], "d3")
    assert lz.entrada is not None and lz.entrada.campos[0].styleSheet()
    assert dichos[-1] == "Referencia circular: d3 mide la figura que esta cota mueve."
    assert lz.b.a_dict() == boceto
    lz.entrada.aceptado.emit(["30"])
    assert lz.entrada is None and ventana.modo_boceto.terminar() is True


def test_b1996_citar_la_referencia_de_otra_figura_sigue_andando(ventana):
    lz = _boceto(ventana, preparar=_rectangulo_con_referencia(0))
    d1 = _ids(lz)["d1"]
    base._editar(lz, d1, "d4")
    assert lz.entrada is None and lz.b.cotas[d1].expresion == "d4"
    assert ventana.modo_boceto.terminar() is True
    assert ventana.doc.parametros.evaluar("d1") == pytest.approx(15)


def test_b1996_al_crear_una_cota_tambien(ventana):
    from PySide6.QtCore import QPointF
    lz = _boceto(ventana, preparar=_rectangulo_con_referencia(0))
    opuesto = [i for i, c in lz.b.curvas.items() if c.tipo == "linea"][2]     # el alto ya no es circular: B-2003
    del lz.b.cotas[_ids(lz)["d1"]]                 # sin d1, la cota del lado opuesto manda (no entra «informando»)
    antes, dichos = set(lz.b.cotas), []
    lz.mensaje.connect(dichos.append)
    lz._abrir_cota("distancia", [opuesto], QPointF(500, 200))
    lz.entrada.aceptado.emit(["d3"])
    assert lz.entrada is not None and dichos[-1] == "Referencia circular: d3 mide la figura que esta cota mueve."
    assert set(lz.b.cotas) == antes
    lz.entrada.aceptado.emit(["d4"])
    assert lz.entrada is None and len(lz.b.cotas) == len(antes) + 1 and ventana.modo_boceto.terminar() is True


def test_b1996_la_cota_que_sobra_entra_informando_como_antes(ventana):
    from PySide6.QtCore import QPointF
    lz = _boceto(ventana, preparar=_rectangulo_con_referencia(0))
    abajo = next(i for i, c in lz.b.curvas.items() if c.tipo == "linea")
    antes = set(lz.b.cotas)
    lz._abrir_cota("distancia", [abajo], QPointF(500, 300))
    lz.entrada.aceptado.emit(["d3"])
    assert lz.entrada is None
    (nueva,) = set(lz.b.cotas) - antes
    assert lz.b.cotas[nueva].referencia and ventana.modo_boceto.terminar() is True


def test_b1996_la_medida_tecleada_al_dibujar_tambien(ventana):
    from PySide6.QtTest import QTest
    lz = _boceto(ventana, "linea", preparar=_rectangulo_con_referencia(0))
    antes, dichos = (len(lz.b.curvas), set(lz.b.cotas)), []
    lz.mensaje.connect(dichos.append)
    _clic(lz, 20, 0)                       # arranca en la esquina: la línea nueva queda unida al rectángulo
    lz.cursor = (35.0, -5.0)
    QTest.keyClicks(lz, "d")
    _escribir(lz, "d3")
    _enter(lz)
    # B-2003: el largo de la línea nueva no mueve lo que mide d3: entra, y el documento la acepta
    assert not [d for d in dichos if "circular" in d]
    assert len(lz.b.curvas) == antes[0] + 1 and ventana.modo_boceto.terminar() is True
    b = ventana.doc.operaciones[-1].boceto
    nueva = [c for c in b.curvas.values() if c.tipo == "linea"][-1]
    assert math.dist(*(b.coords(p) for p in nueva.puntos())) == pytest.approx(20, abs=1e-6)


def test_b1996_el_valor_que_choca_entra_informando_como_antes(ventana):
    from PySide6.QtCore import QPointF
    lz = _boceto(ventana, preparar=_rectangulo_con_referencia(0))
    abajo, lado = [c for c in lz.b.curvas.values() if c.tipo == "linea"][:2]
    antes = set(lz.b.cotas)
    lz._abrir_cota("distancia", [abajo.p1, lado.p2], QPointF(500, 200))     # la diagonal no puede medir el ancho
    lz.entrada.aceptado.emit(["d3"])
    assert lz.entrada is None
    (nueva,) = set(lz.b.cotas) - antes
    assert lz.b.cotas[nueva].referencia and ventana.modo_boceto.terminar() is True


# ------------------------------------------------------------ B-1997: un parámetro que usa una cota que se está editando
def test_b1997_la_cota_que_usa_un_parametro_ve_la_cota_como_esta_ahora(ventana):
    lz, ids = _reabrir_con_parametros(ventana, [("P", "d1"), ("Q", "P * 2")])
    d2 = ids["d2"]
    base._editar(lz, d2, "Q/4")                                    # d1 = 40: d2 = 20
    base._editar(lz, ids["d1"], "60")
    assert lz.b.medir(lz.b.cotas[d2]) == pytest.approx(30)         # no los 20 del d1 de antes de abrir
    assert lz.evaluar("Q + 1 mm") == pytest.approx(121)
    assert ventana.modo_boceto.terminar() is True
    assert ventana.doc.parametros.evaluar("d2") == pytest.approx(30)


# ------------------------------------------------------------ B-2000 y B-2021: elegir en un submenú cierra todo el menú
def _elegir_en_submenu(v, seccion, submenu, accion):
    """Título del grupo › fila del submenú › herramienta, a clics sobre la cinta de verdad. Devuelve (panel, submenú)."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QToolButton
    from omnicad.ui.cinta import _FilaMenu, _PanelMenuGrupo
    titulo = next(b for b in v.cinta.pila.currentWidget().findChildren(QToolButton, "titulo_grupo")
                  if b.property("seccion_cinta") == seccion)
    # offscreen deja en la cola la desactivación que quedó del test anterior: si llega después del clic, cierra el emergente
    QApplication.processEvents()
    v.activateWindow()
    assert QTest.qWaitForWindowActive(v)
    QTest.mouseClick(titulo, Qt.LeftButton)
    QApplication.processEvents()
    panel = next(w for w in QApplication.topLevelWidgets() if isinstance(w, _PanelMenuGrupo) and w.isVisible())
    fila = next(f for f in panel.findChildren(_FilaMenu) if f.submenu is not None and f.boton.text() == submenu)
    QTest.mouseClick(fila.boton, Qt.LeftButton)
    QApplication.processEvents()
    sub = fila.submenu
    assert sub.isVisible() and v.acciones[accion] in sub.actions()
    sub.setActiveAction(v.acciones[accion])
    QTest.keyClick(sub, Qt.Key_Return)
    QApplication.processEvents()
    return panel, sub


@pytest.mark.parametrize("submenu,accion", [
    ("Spline", "sk_spline_ajuste"), ("Ranura", "sk_ranura_total"), ("Arco", "sk_arco_centro"), ("Texto", "sk_texto"),
])
def test_b2000_elegir_en_un_submenu_cierra_el_menu_y_el_primer_clic_cuenta(ventana, submenu, accion):
    from PySide6.QtWidgets import QApplication
    lz = _boceto(ventana)
    panel, sub = _elegir_en_submenu(ventana, "BOCETO/CREAR", submenu, accion)
    assert not sub.isVisible() and not panel.isVisible() and QApplication.activePopupWidget() is None
    assert f"sk_{lz.herramienta}" == accion
    _clic(lz, 10, 10)
    assert lz.clics


def test_b2000_lo_mismo_en_un_submenu_de_solido(ventana, monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *a: None)        # sin cuerpos, el comando solo avisa
    panel, sub = _elegir_en_submenu(ventana, "SÓLIDO/MODIFICAR", "Simplificar", "eliminar_caras")
    assert not sub.isVisible() and not panel.isVisible() and QApplication.activePopupWidget() is None


# ------------------------------------------------------------ B-2001: la paleta del boceto no tapa la tarjeta de un comando
def _arrastrar_tarjeta(panel, dx, dy):
    """Arrastra la tarjeta por su cabecera, como con el mouse (eventos al widget: el cursor real no se mueve)."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication, QFrame
    cabecera = panel.findChild(QFrame, "cabecera_comando")
    inicio = QPointF(cabecera.mapToGlobal(cabecera.rect().center()))
    for tipo, destino, boton, apretados in (
            (QEvent.MouseButtonPress, inicio, Qt.LeftButton, Qt.LeftButton),
            (QEvent.MouseMove, inicio + QPointF(dx, dy), Qt.NoButton, Qt.LeftButton),
            (QEvent.MouseButtonRelease, inicio + QPointF(dx, dy), Qt.LeftButton, Qt.NoButton)):
        QApplication.sendEvent(cabecera, QMouseEvent(tipo, cabecera.mapFromGlobal(destino), destino, boton, apretados,
                                                     Qt.NoModifier))
    QApplication.processEvents()


def _botones_tapados(v):
    """Los botones de Aceptar y Cancelar de la tarjeta que no se pueden tocar porque algo quedó encima."""
    from PySide6.QtWidgets import QPushButton
    botones = [b for b in v.panel.findChildren(QPushButton) if b.text() in ("Aceptar", "Cancelar")]
    assert len(botones) == 2
    return [b.text() for b in botones if v.area.childAt(b.mapTo(v.area, b.rect().center())) is not b]


def _insertar_dxf(v, ruta, monkeypatch):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QFileDialog
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(ruta), ""))
    v.acciones["insertar_dxf"].trigger()
    QTest.qWait(50)


def _dxf_de_prueba(tmp_path):
    """Un rectángulo de líneas y un círculo, como el DXF que manda un usuario."""
    def linea(a, c):
        return f"0\nLINE\n8\n0\n10\n{a[0]}\n20\n{a[1]}\n11\n{c[0]}\n21\n{c[1]}\n"
    p = [(-60, -20), (-20, -20), (-20, 20), (-60, 20)]
    ruta = tmp_path / "prueba.dxf"
    ruta.write_text("0\nSECTION\n2\nENTITIES\n" + "".join(linea(p[i], p[(i + 1) % 4]) for i in range(4))
                    + "0\nCIRCLE\n8\n0\n10\n30\n20\n0\n40\n20\n0\nENDSEC\n0\nEOF\n", "ascii")
    return ruta


@pytest.mark.parametrize("ancho,alto", [(1456, 819), (1024, 700)])
def test_b2001_la_paleta_no_tapa_la_tarjeta_de_insertar_dxf(ventana, tmp_path, monkeypatch, ancho, alto):
    from PySide6.QtTest import QTest
    monkeypatch.setattr(ventana.area, "posicion_panel", None)
    antes = ventana.size()
    ventana.resize(ancho, alto)
    try:
        _boceto(ventana)
        QTest.qWait(50)
        ruta = _dxf_de_prueba(tmp_path)
        _insertar_dxf(ventana, ruta, monkeypatch)
        paleta = ventana.modo_boceto.paleta
        assert not _botones_tapados(ventana)                              # donde nace
        _arrastrar_tarjeta(ventana.panel, 2000, 0)                        # la persona la lleva contra el borde derecho
        ventana.area.reubicar()                                           # un aviso o un cambio de tamaño no la corre
        assert ventana.panel.geometry().intersects(paleta.geometry())     # ahí queda, por encima de la paleta
        assert not _botones_tapados(ventana)
        ventana.panel.cancelar()
        _insertar_dxf(ventana, ruta, monkeypatch)                         # la próxima recuerda el lugar, sin meterse abajo
        assert not _botones_tapados(ventana) and not ventana.panel.geometry().intersects(paleta.geometry())
        ventana.panel.cancelar()
    finally:
        ventana.prefs["vista/posicion_panel_comando"] = ""
        ventana.resize(antes)


# ------------------------------------------------------------ B-2004: el modo «perfiles CAD» nunca queda sin casilla
def _perfiles_cad(ventana, tmp_path, monkeypatch):
    """Boceto con un DXF insertado (queda elegido, con su tarjeta) y «Seleccionar perfiles CAD» tildada con el mouse."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton
    monkeypatch.setattr(ventana.area, "posicion_panel", None)
    lz = _boceto(ventana)
    _insertar_dxf(ventana, _dxf_de_prueba(tmp_path), monkeypatch)
    aceptar = next(b for b in ventana.panel.findChildren(QPushButton) if b.text() == "Aceptar")
    QTest.mouseClick(aceptar, Qt.LeftButton)
    QTest.qWait(50)
    lz.encuadrar()
    tarjeta = ventana.modo_boceto.objetos
    QTest.mouseClick(tarjeta.perfiles, Qt.LeftButton)
    QTest.qWait(50)
    assert lz.objetos.modo_perfiles
    return lz, tarjeta


def _arrastra_la_esquina(lz):
    """Arrastra la esquina de arriba a la izquierda del rectángulo del DXF. ¿Se movió algo?"""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    antes = lz.b.a_dict()
    a, c = QPointF(_px(lz, -60, 20)), QPointF(_px(lz, -80, 40))
    for tipo, destino, boton, apretados in (
            (QEvent.MouseButtonPress, a, Qt.LeftButton, Qt.LeftButton),
            (QEvent.MouseMove, c, Qt.NoButton, Qt.LeftButton),
            (QEvent.MouseButtonRelease, c, Qt.LeftButton, Qt.NoButton)):
        QApplication.sendEvent(lz, QMouseEvent(tipo, destino, lz.mapToGlobal(destino), boton, apretados, Qt.NoModifier))
    return antes != lz.b.a_dict()      # un objeto vectorial se mueve con su matriz, no con sus puntos


def test_b2004_la_casilla_de_perfiles_sigue_a_la_vista_y_se_puede_destildar(ventana, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    lz, tarjeta = _perfiles_cad(ventana, tmp_path, monkeypatch)
    assert tarjeta.isVisible() and tarjeta.perfiles.isChecked()
    _clic(lz, 30, 0)                                                      # elige la región del círculo
    assert lz.objetos.modo_perfiles and lz.perfiles_sel and tarjeta.isVisible()
    QTest.mouseClick(tarjeta.perfiles, Qt.LeftButton)
    assert not lz.objetos.modo_perfiles and _arrastra_la_esquina(lz)


@pytest.mark.parametrize("foco", ["casilla", "dibujo"])
def test_b2004_esc_apaga_el_modo_de_perfiles(ventana, tmp_path, monkeypatch, foco):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    lz, tarjeta = _perfiles_cad(ventana, tmp_path, monkeypatch)
    if foco == "dibujo":
        _clic(lz, 30, 0)
        lz.setFocus()
    else:
        tarjeta.perfiles.setFocus()
    _tecla(QApplication.focusWidget() or tarjeta.perfiles, Qt.Key_Escape)
    assert not lz.objetos.modo_perfiles and not tarjeta.perfiles.isChecked()
    assert _arrastra_la_esquina(lz)


def test_b2004_al_tomar_otra_herramienta_se_cierra_la_tarjeta_y_el_modo(ventana, tmp_path, monkeypatch):
    lz, tarjeta = _perfiles_cad(ventana, tmp_path, monkeypatch)
    ventana.acciones["sk_linea"].trigger()
    assert not tarjeta.isVisible() and not lz.objetos.modo_perfiles
    lz.set_herramienta("seleccionar")
    assert _arrastra_la_esquina(lz)


# ------------------------------------------------------------ B-2027: el clic derecho no tira lo armado en una tarjeta
def _derecho(lz, x=30, y=30):
    """Clic derecho de verdad (apretar y soltar, sin arrastrar) sobre el dibujo."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    QTest.mouseClick(lz, Qt.RightButton, Qt.NoModifier, _px(lz, x, y))
    QApplication.processEvents()


def _menu_abierto(v):
    menu = getattr(v, "_menu_radial", None)
    try:
        return menu if menu is not None and menu.isVisible() else None
    except RuntimeError:                                    # se borra al cerrarse
        return None


def _aceptar_en_el_menu(v):
    """Clic izquierdo sobre «Aceptar», a la derecha del menú radial."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    menu = _menu_abierto(v)
    assert menu is not None and menu.items[2].texto == "Aceptar"
    QTest.mouseClick(menu, Qt.LeftButton, Qt.NoModifier, menu._rect(2, menu.items[2]).center().toPoint())
    QApplication.processEvents()


def _circulo_y_linea(b):
    b.agregar_circulo((0, 10), 3)
    b.agregar_linea((0, 0), (20, 0))


def _armar(v, herramienta):
    """La herramienta con su tarjeta y algo armado, todo con clics."""
    lz = _boceto(v, herramienta, _circulo_y_linea)
    lz._camara()                                            # antes de pedir píxeles: la vista ya quedó de frente
    if herramienta.startswith("spline"):
        for p in ((-20, -10), (-10, -20), (0, -10)):
            _clic(lz, *p)
        return lz
    if herramienta == "desfase":
        _clic(lz, 10, 0)
        assert lz.entrada is not None
        return lz
    circulo = next(i for i, curva in lz.b.curvas.items() if curva.tipo == "circulo")
    _clic(lz, 3, 10)                                        # el círculo
    assert lz.seleccion == [circulo]
    if herramienta == "patron_rectangular":
        lz.patron.elegir_campo("dir1")
        _clic(lz, 10, 0)
    elif herramienta == "patron_circular":
        lz.patron.elegir_campo("centro")
        _clic(lz, 20, 0)
        assert lz.patron.estado()["valido"]
    elif herramienta == "simetria":
        lz.elegir_campo_simetria("eje")
        _clic(lz, 10, 0)
    elif herramienta == "mover":
        lz.transformar.textos["dy"] = "15"
    elif herramienta == "escala":
        lz.transformar.elegir_campo("base")
        _clic(lz, 0, 0)
        assert lz.transformar.estado()["valido"]
    return lz


@pytest.mark.parametrize("herramienta", ("patron_rectangular", "patron_circular", "simetria", "mover", "escala",
                                         "desfase", "spline_ajuste", "spline_control"))
def test_b2027_clic_derecho_con_algo_armado_abre_el_menu_y_aceptar_lo_acepta(ventana, herramienta):
    lz = _armar(ventana, herramienta)
    antes, seleccion = lz.b.a_dict(), list(lz.seleccion)
    for _ in range(3):
        _derecho(lz)
        assert _menu_abierto(ventana) is not None and lz.herramienta == herramienta
        assert lz.b.a_dict() == antes and lz.seleccion == seleccion
        _menu_abierto(ventana).close()                      # clic afuera o Esc: lo armado sigue
    _derecho(lz)
    _aceptar_en_el_menu(ventana)
    assert lz.herramienta == "seleccionar" and lz.b.a_dict() != antes and lz.resultado.ok


def test_b2027_clic_derecho_no_suelta_lo_elegido_en_proyectar(ventana):
    ventana.vis["origen"] = True
    ventana._refrescar_visibilidad()
    lz = _boceto(ventana, "proyectar")
    lz._camara()
    _clic(lz, 30, 0)                                        # el eje X del origen
    assert len(lz._elegidos_proy) == 1
    _derecho(lz)
    assert _menu_abierto(ventana) is not None and lz.herramienta == "proyectar" and len(lz._elegidos_proy) == 1
    _menu_abierto(ventana).close()


@pytest.mark.parametrize("herramienta", ("patron_rectangular", "patron_circular", "simetria", "mover", "escala",
                                         "desfase", "proyectar", "spline_ajuste"))
def test_b2027_sin_nada_armado_el_clic_derecho_sale_como_siempre(ventana, herramienta):
    lz = _boceto(ventana, herramienta, _circulo_y_linea)
    _derecho(lz)
    assert lz.herramienta == "seleccionar" and _menu_abierto(ventana) is None


def test_b2027_clic_derecho_con_texto_a_medias_lo_deja_puesto(ventana):
    from PySide6.QtTest import QTest
    lz = _boceto(ventana, "texto")
    lz._camara()
    _clic(lz, -20, -10)                                     # las dos esquinas de la caja del texto
    _clic(lz, 20, 10)
    assert lz.entrada is not None
    QTest.keyClicks(lz.entrada.campos[0], "Hola")
    _derecho(lz)
    assert [c.tipo for c in lz.b.curvas.values()].count("texto") == 1


# ------------------------------------------------------------ B-2028 y B-2010: la tarjeta de objetos vectoriales
def _tarjetas_objetos(v):
    from PySide6.QtWidgets import QApplication
    from omnicad.ui.objetos_vectoriales import PanelObjetos
    QApplication.processEvents()
    return [p for p in v.area.findChildren(PanelObjetos) if p.isVisible()]


def _insertar_dxf_en_la_vista(v, carpeta):
    """Insertar DXF sin boceto abierto: crea el boceto y deja el dibujo elegido, con su tarjeta en la vista."""
    from omnicad.ui.comando import hit_desde_ref
    from omnicad.ui.comandos import CATALOGO
    ruta = carpeta / "d.dxf"
    ruta.write_text("0\nSECTION\n2\nENTITIES\n0\nCIRCLE\n8\n0\n10\n10\n20\n10\n40\n5\n0\nENDSEC\n0\nEOF\n",
                    encoding="utf-8")
    plano = [hit_desde_ref({"tipo": "plano", "id": "XY"}, v.doc.estado_final)]
    v.ejecutar_comando(CATALOGO["insertar_dxf"](), valores={"archivo": str(ruta), "plano": plano}).aceptar()
    assert _tarjetas_objetos(v)


@pytest.mark.parametrize("salida", ("terminar", "cancelar"))
def test_b2028_la_tarjeta_de_objetos_no_vuelve_al_cerrar_el_boceto(ventana, tmp_path, salida):
    ventana.show()
    _insertar_dxf_en_la_vista(ventana, tmp_path)
    lz = _boceto(ventana, "linea")
    lz._camara()
    _clic(lz, -20, -20)
    _clic(lz, 20, -20)
    assert not _tarjetas_objetos(ventana)
    getattr(ventana.modo_boceto, salida)()
    assert not ventana.modo_boceto.activo and not _tarjetas_objetos(ventana)


@pytest.mark.parametrize("pct", (100, 150))
def test_b2010_la_tarjeta_de_objetos_entra_entera_con_la_letra_grande(ventana, tmp_path, pct):
    from PySide6.QtWidgets import QPushButton
    ventana.show()
    antes = ventana.prefs["interfaz/tamano_pct"]
    ventana.prefs["interfaz/tamano_pct"] = pct
    try:
        ventana.aplicar_tema()
        _insertar_dxf_en_la_vista(ventana, tmp_path)
        panel = _tarjetas_objetos(ventana)[0]
        ancho = panel.desplazador.viewport().width()
        for boton in panel.findChildren(QPushButton):
            if boton.isVisible():
                assert boton.mapTo(panel.desplazador.widget(), boton.rect().topRight()).x() < ancho, boton.text()
                assert boton.width() >= boton.sizeHint().width(), boton.text()
    finally:
        ventana.prefs["interfaz/tamano_pct"] = antes
        ventana.aplicar_tema()
