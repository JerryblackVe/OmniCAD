# -*- coding: utf-8 -*-
# ruff: noqa: F811  (el arnés `abrir` se importa de test_mover_facil y pytest lo pide por nombre)
"""«El clavo y el disco»: lo tocado es el clavo, se ve antes de arrastrar, no se mueve mientras se gira y la pieza no
sube ni baja sola («que el modelo quede en el lugar»). Todo con mouse y teclado simulados."""
import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, QRect, QSize, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.nucleo import mover_facil as mf
from test_mover_facil import PIEZA, _boton, _escribir_en_tarjeta, _mouse, _toque, _ultimo, abrir  # noqa: F401
from test_mover_facil_eje import _cuna, _ele

ARRIBA, ABAJO = (90, 0, 15), (90, 0, 0)          # el medio de los bordes derechos de la Pieza (20×20×15 en x = 80)


def _vista(v, nombre):
    v.visor.vista(nombre)
    v.visor.set_ortografica(True)
    v.visor.camara_cambiada.emit()
    QApplication.processEvents()


def _tocar(v, punto):
    _toque(v, v.visor.proyectar(punto))


def _clavo(c):
    """El clavo y, en coordenadas de la pieza, el punto suyo que tiene que seguir ahí."""
    punto = np.array(c.eje_de_la_parte()[0])
    return punto, np.linalg.inv(mf.matriz(c.pieza, c.pos)) @ (*punto, 1)


def _sigue(c, clavo):
    punto, local = clavo
    assert np.linalg.norm((mf.matriz(c.pieza, c.pos) @ local)[:3] - punto) < 1e-3, (punto, c.pos)
    assert np.linalg.norm(c.eje_de_la_parte()[0] - punto) < 1e-3
    assert np.linalg.norm([c.asas["punto"].x() - c.visor.proyectar(punto).x(),
                           c.asas["punto"].y() - c.visor.proyectar(punto).y()]) < 1.5


def _teclear(v, c, texto):
    QTest.keyClick(v.visor, Qt.Key(ord(texto[0])))
    QTest.keyClicks(c.caja_medida, texto[1:])
    QTest.keyClick(c.caja_medida, Qt.Key_Return)
    QApplication.processEvents()


def _arrastrar_disco(v, c, i, j, antes_de_soltar=None):
    anillo = list(c.asas["arco"])
    _mouse(v, QEvent.MouseButtonPress, anillo[i])
    paso = 1 if j > i else -1
    for k in range(i + paso, j + paso, paso):
        _mouse(v, QEvent.MouseMove, anillo[k])
        if antes_de_soltar:
            antes_de_soltar()
    _mouse(v, QEvent.MouseButtonRelease, anillo[j])
    QApplication.processEvents()


def _por_todos_los_caminos(v, c):
    """Número, disco y botón sobre lo ya tocado: el clavo no se mueve y 0° deja la pieza exacta."""
    antes, clavo = c.pos.copy(), _clavo(c)
    assert c.asas["arco"] and c.asas["eje_linea"], "antes de arrastrar se ven el disco y el eje"
    _sigue(c, clavo)
    _arrastrar_disco(v, c, 2, 20, lambda: _sigue(c, clavo))       # de paso, el número pasa a contar grados
    assert c.girado > 1
    for grados in ("45", "180", "300", "0"):
        _teclear(v, c, grados)
        assert c.caja_medida.text() == f"{grados}°"
        _sigue(c, clavo)
    assert np.array_equal(c.pos, antes), (antes, c.pos)
    for _ in range(3):
        _boton(c, c.boton_girar)
        _sigue(c, clavo)
    _teclear(v, c, "0")
    assert np.array_equal(c.pos, antes), (antes, c.pos)


@pytest.mark.parametrize("borde", [ARRIBA, ABAJO], ids=["arriba", "abajo"])
def test_cubo_apoyado_girado_desde_un_borde_se_queda_en_su_lugar(abrir, borde):
    v, _p, c = abrir()
    _vista(v, "iso")
    c.elegir(PIEZA)
    c.boton_frenar.setChecked(False)
    _tocar(v, borde)
    assert c.parte["tipo"] == "borde", c.parte
    punto, u = c.eje_de_la_parte()
    assert np.allclose(punto, borde) and np.allclose(np.abs(u), (0, 1, 0))
    _por_todos_los_caminos(v, c)


def test_un_lado_gira_sobre_el_medio_de_ese_lado(abrir):
    v, _p, c = abrir()
    _vista(v, "iso")
    c.elegir(PIEZA)
    c.boton_frenar.setChecked(False)
    _tocar(v, (90, 2, 7))                                  # el lado derecho
    assert c.parte["tipo"] == "lado" and np.allclose(c.eje_de_la_parte()[0], (90, 0, 7.5)), c.eje_de_la_parte()
    assert c.asas["flecha"]
    _por_todos_los_caminos(v, c)


@pytest.mark.parametrize("vista, eje", [("frente", 1), ("derecha", 0), ("arriba", 2), ("iso", 2)])
def test_la_esquina_gira_en_lo_que_se_ve_y_no_cambia_con_la_camara(abrir, vista, eje):
    v, _p, c = abrir()
    _vista(v, vista)
    c.elegir(PIEZA)
    esquina = (90, -10, 15)
    _tocar(v, esquina)
    assert c.parte["tipo"] == "punto", c.parte
    punto, u = c.eje_de_la_parte()
    assert np.allclose(u, np.identity(3)[eje]) and np.allclose(punto[[i for i in range(3) if i != eje]],
                                                               np.array(esquina)[[i for i in range(3) if i != eje]])
    _vista(v, "iso" if vista != "iso" else "frente")
    assert np.allclose(c.eje_de_la_parte()[1], np.identity(3)[eje]), "el eje se decidió al tocar"


def test_otro_eje_pasa_al_siguiente_por_el_mismo_punto(abrir):
    v, _p, c = abrir()
    _vista(v, "iso")
    c.elegir(PIEZA)
    c.boton_frenar.setChecked(False)
    assert c.boton_otro.isHidden()
    _tocar(v, (90, -10, 15))
    punto = c.eje_de_la_parte()[0]
    for eje in (0, 1, 2):                                  # de la vertical sigue X, Y y vuelve
        _boton(c, c.boton_otro)
        assert np.allclose(c.eje_de_la_parte()[1], np.identity(3)[eje]) and np.allclose(c.eje_de_la_parte()[0], punto)
        _por_todos_los_caminos(v, c)
    c.tocar_parte(None)
    _tocar(v, ARRIBA)
    assert c.parte["tipo"] == "borde" and c.boton_otro.isHidden()


def _con_agujero(s):
    """Una placa parada con un agujero que la atraviesa de adelante hacia atrás."""
    for nombre, args in (("create_box", {"length": 30, "width": 10, "height": 30, "x": 80, "y": 60, "name": "placa"}),
                         ("create_sketch", {"plane": "XZ", "name": "boca"}),
                         ("draw_circle", {"center_x": 80, "center_y": 15, "radius": 6}),
                         ("extrude", {"sketch": "boca", "distance": 200, "operation": "cut", "direction": "symmetric"})):
        r = api.llamar(s, nombre, args)
        assert r["ok"], (nombre, r)


def test_el_agujero_gira_sobre_su_propio_eje(abrir):
    v, _p, c = abrir(extra=_con_agujero)
    _vista(v, "frente")
    v.visor.objetivo = np.array([60.0, 0, 10])
    v.visor.camara_cambiada.emit()
    placa = _ultimo(v)
    c.elegir(placa)
    c.boton_frenar.setChecked(False)
    _tocar(v, (80, 55, 15))
    assert c.parte["tipo"] == "punto" and np.allclose(np.abs(c.eje_de_la_parte()[1]), (0, 1, 0)), c.parte
    assert c.boton_otro.isHidden(), "el agujero tiene un eje solo"
    _vista(v, "iso")
    _por_todos_los_caminos(v, c)


@pytest.mark.parametrize("forma", [_ele, _cuna], ids=["ele", "cuna"])
def test_una_pieza_despareja_girada_desde_un_borde(abrir, forma):
    v, _p, c = abrir(extra=forma)
    _vista(v, "iso")
    c.elegir(_ultimo(v))
    c.boton_frenar.setChecked(False)
    borde = next(r for r in c.rasgos_de(c.pieza.id)[1] if r["texto"] == "Este borde" and abs(r["d"][0]) > 0.9)
    c.tocar_parte(borde)
    _por_todos_los_caminos(v, c)


@pytest.mark.parametrize("copia", [False, True])
def test_componente_y_copia_giran_en_su_lugar(abrir, copia):
    v, p, c = abrir(lambda s: api.llamar(s, "create_component", {"bodies": [PIEZA], "name": "Palanca"}))
    _vista(v, "iso")
    c.elegir(PIEZA)
    c.boton_frenar.setChecked(False)
    if copia:
        c.poner_copia(True)
    mn, mx = mf.caja(c.pieza, c.pos)
    _tocar(v, (mx[0], (mn[1] + mx[1]) / 2, mx[2]))
    assert c.parte is not None and c.parte["tipo"] == "borde", c.parte
    _por_todos_los_caminos(v, c)
    _teclear(v, c, "45")
    p.aceptar()                                            # se acepta con el aviso puesto, y queda donde está
    assert v.panel is None and v.doc.operaciones[-1].TIPO == "mover"


def test_pasa_la_cama_o_queda_en_el_aire_y_apoyar_solo_si_se_toca(abrir):
    v, p, c = abrir()
    _vista(v, "iso")
    c.elegir(PIEZA)
    _tocar(v, ARRIBA)
    assert c.boton_apoyar_aviso.isHidden()
    _teclear(v, c, "315")
    assert c.altura(c.pos) < -1 and c.aviso_cama == "Pasa la cama"
    assert c.aviso_cama in [t for t, _d in c.carteles] and c.boton_apoyar_aviso.isVisible() and p.boton_ok.isEnabled()
    abajo = c.altura(c.pos)
    QTest.qWait(50)
    assert c.altura(c.pos) == abajo, "no la sube sola"
    _teclear(v, c, "180")
    assert c.aviso_cama == "Quedó en el aire" and c.altura(c.pos) == pytest.approx(15)
    QTest.mouseClick(c.boton_apoyar_aviso, Qt.LeftButton)
    QApplication.processEvents()
    assert c.altura(c.pos) == pytest.approx(0, abs=1e-6) and c.boton_apoyar_aviso.isHidden()


def test_girar_90_y_la_tarjeta_no_la_suben(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)
    c.escribir(np.array([0, 0, 0, 90.0, 0, 0]))            # acostada: el medio queda a 7,5 y la base, bajo la cama si gira
    antes = c.pos[:3].copy()
    _escribir_en_tarjeta(p, "rx", "45")
    assert np.allclose(c.pos[:3], antes) and c.aviso_cama == "Pasa la cama", (c.pos, c.aviso_cama)
    _boton(c, c.boton_girar)
    assert np.allclose(c.pos[:3], antes)


def test_la_tarjeta_se_aplica_al_salir_del_campo_o_con_enter(abrir):
    v, p, c = abrir()
    c.elegir(PIEZA)
    campo = p.widgets["dx"]
    campo.setFocus()
    campo.selectAll()
    for letra in "999999999":
        QTest.keyClicks(campo, letra)
        p._calcular_previa()
        assert np.allclose(c.pos, 0), "con cada tecla la pieza no se mueve"
    campo.selectAll()
    QTest.keyClicks(campo, "12")
    v.visor.setFocus()
    QApplication.processEvents()
    assert np.allclose(c.pos[:2], (12, 0))


def test_el_numero_queda_en_su_lugar_junto_al_clavo(abrir):
    v, _p, c = abrir()
    _vista(v, "iso")
    c.elegir(PIEZA)
    c.boton_frenar.setChecked(False)
    _tocar(v, ARRIBA)
    donde = c.caja_medida.pos()
    for grados in ("45", "90", "135", "180", "270", "0"):
        _teclear(v, c, grados)
        assert c.caja_medida.isVisible() and c.caja_medida.pos() == donde, grados
        mn, mx = mf.caja(c.pieza, c.pos)
        medio = v.visor.proyectar((mn + mx) / 2).toPoint()
        assert v.visor.rect().contains(c.caja_medida.geometry()) and not c.caja_medida.geometry().contains(medio), grados
    clavo = c.asas["punto"]
    assert (QPointF(c.caja_medida.geometry().center()) - clavo).manhattanLength() < 320
    assert not any(c.caja_medida.geometry().intersects(r) for r in c._cubierto())


def test_el_disco_de_canto_es_una_raya_y_se_arrastra_a_lo_largo(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    c.boton_frenar.setChecked(False)
    _vista(v, "iso")
    _tocar(v, (90, -10, 15))                               # esquina en diagonal: gira sobre la cama
    _vista(v, "frente")                                    # y de frente ese disco se ve de canto
    anillo = c.asas["arco"]
    alto = max(q.y() for q in anillo) - min(q.y() for q in anillo)
    ancho = max(q.x() for q in anillo) - min(q.x() for q in anillo)
    assert alto < 1 and ancho > 80, (ancho, alto)
    clavo, radio = _clavo(c), c.asas["radio"]
    donde = QPointF(c.asas["punto"].x() + radio * 0.5, c.asas["punto"].y())
    _mouse(v, QEvent.MouseButtonPress, donde)
    _mouse(v, QEvent.MouseMove, donde + QPointF(radio, 0))             # un radio a lo largo: 57°, de a 15
    _sigue(c, clavo)
    assert c.girado == pytest.approx(60), c.girado
    _mouse(v, QEvent.MouseMove, donde + QPointF(radio, 80))            # lo que se corre atravesado no cuenta
    assert c.girado == pytest.approx(60)
    _mouse(v, QEvent.MouseButtonRelease, donde + QPointF(radio, 80))


def test_mientras_se_arrastra_la_flecha_el_disco_queda_con_la_pieza(abrir):
    v, _p, c = abrir()
    _vista(v, "arriba")
    c.elegir(PIEZA)
    _tocar(v, (83, 2, 15))                                 # el lado de arriba
    c.escribir(np.zeros(6))
    _vista(v, "iso")
    a, b = c.asas["flecha"]
    medio, punto = (a + b) / 2, QPointF(c.asas["punto"])
    _mouse(v, QEvent.MouseButtonPress, medio)
    _mouse(v, QEvent.MouseMove, medio + c.asas["direccion"] * (20 * c.asas["ppm"]))
    assert c.pos[2] > 10 and (QPointF(c.asas["punto"]) - punto).manhattanLength() < 1     # la pieza se ve donde empezó
    _mouse(v, QEvent.MouseButtonRelease, medio + c.asas["direccion"] * (20 * c.asas["ppm"]))
    assert (QPointF(c.asas["punto"]) - punto).manhattanLength() > 20
    assert v.visor.rect().contains(QRect(c.asas["punto"].toPoint(), c.asas["punto"].toPoint()))


def test_deshacer_devuelve_tambien_la_cuenta_del_giro(abrir):
    v, _p, c = abrir()
    _vista(v, "iso")
    c.elegir(PIEZA)
    c.boton_frenar.setChecked(False)
    _tocar(v, ARRIBA)
    quieta = c.pos.copy()
    _teclear(v, c, "90")
    a_90 = c.pos.copy()
    c.olvidar.timeout.emit()
    _teclear(v, c, "180")
    assert c.deshacer()
    c.refrescar()
    assert np.allclose(c.pos, a_90, atol=1e-6) and c.caja_medida.text() == "90°", c.caja_medida.text()
    _teclear(v, c, "0")
    assert np.allclose(c.pos, quieta, atol=1e-6), c.pos


def test_apoyar_no_queda_debajo_de_una_barra(abrir):
    v, _p, c = abrir()
    for ancho, alto in ((1366, 768), (1024, 700)):
        v.resize(ancho, alto)
        QApplication.processEvents()
        for vista in ("frente", "iso"):
            c.tocar_parte(None)
            _vista(v, vista)
            c.elegir(PIEZA)
            c.boton_frenar.setChecked(False)
            _tocar(v, ARRIBA)
            for grados in ("45", "180", "0"):
                _teclear(v, c, grados)
                puestos = [w.geometry() for w in (c.caja_medida, c.boton_apoyar_aviso) if w.isVisible()]
                for r in (*c._cubierto(), c.barra.geometry()):
                    assert not any(r.intersects(q) for q in puestos), (ancho, vista, grados, r, puestos)
                assert all(v.visor.rect().contains(q) for q in puestos), (ancho, vista, grados, puestos)


def test_ni_el_numero_ni_apoyar_quedan_debajo_de_la_barra_mover(abrir, monkeypatch):
    v, _p, c = abrir()
    _vista(v, "iso")
    c.elegir(PIEZA)
    c.boton_frenar.setChecked(False)
    _tocar(v, ARRIBA)
    _teclear(v, c, "45")
    for tapado in (c.caja_medida, c.boton_apoyar_aviso):      # la barra cae justo donde estaba cada uno
        donde = tapado.geometry().topLeft()
        monkeypatch.setattr(c, "_lugar_de_la_barra", lambda w, h, _d, donde=donde: QRect(donde, QSize(w, h)))
        c.refrescar()
        for w in (c.caja_medida, c.boton_apoyar_aviso):
            assert not c.barra.geometry().intersects(w.geometry()), (c.barra.geometry(), w.geometry())
