# -*- coding: utf-8 -*-
# ruff: noqa: F811  (el fixture `abrir` llega importado)
"""«Mover fácil»: de frente y de costado arrastrar sube y baja; la cama sostiene y deja pasar; la flecha que apunta a la
cámara no se ofrece y la otra no se esconde bajo el punto. Con mouse simulado sobre el visor."""
import numpy as np
import pytest
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication

from test_mover_facil import PIEZA, _arrastrar, _iso, _toque, abrir  # noqa: F401


def _mirar(v, vista):
    v.visor.vista(vista, encuadrar=False)
    v.visor.set_ortografica(False)            # como viene la app
    v.visor.objetivo = np.array([60.0, 0.0, 20.0])
    v.visor.update()
    QApplication.processEvents()


def _pieza_en_el_aire(abrir, vista):
    v, p, c = abrir(z=10)
    c.elegir(PIEZA)
    _mirar(v, vista)
    return v, p, c


def _tirar(v, c, dx_mm, dz_mm):
    """Agarra la pieza por su centro y la lleva (a lo ancho, hacia arriba) milímetros de pantalla."""
    centro = np.array([80.0, 0.0, 17.5]) + c.pos[:3]
    a = v.visor.proyectar(centro)
    ppm = abs((v.visor.proyectar(centro + (0, 0, 10)) - a).y()) / 10
    _arrastrar(v, a, a + QPointF(dx_mm * ppm, -dz_mm * ppm))


@pytest.mark.parametrize("vista, eje", [("frente", 0), ("derecha", 1)])
def test_de_frente_y_de_costado_la_sube_y_la_baja(abrir, vista, eje):
    v, p, c = _pieza_en_el_aire(abrir, vista)
    _tirar(v, c, 0, 20)
    assert c.pos[2] == pytest.approx(20, abs=2) and np.allclose(c.pos[:2], 0, atol=1e-6), c.pos
    assert p.valores["altura"] != "10 mm" and c.modo == "altura"
    arriba = c.pos[2]
    _tirar(v, c, 0, -15)
    assert c.pos[2] == pytest.approx(arriba - 15, abs=2) and np.allclose(c.pos[:2], 0, atol=1e-6), c.pos
    _tirar(v, c, 25, 0)                       # a los costados sigue andando, sin cambiar la altura
    assert abs(c.pos[eje]) > 15 and c.pos[1 - eje] == pytest.approx(0, abs=1e-6)


def test_la_cama_la_sostiene_y_tirando_mas_pasa(abrir):
    v, _p, c = _pieza_en_el_aire(abrir, "frente")
    _tirar(v, c, 0, -12)                      # apenas pasada: queda apoyada
    assert c.altura(c.pos) == pytest.approx(0, abs=1e-6) and "Pasa la cama" not in c.cartel
    _tirar(v, c, 0, -25)
    assert c.altura(c.pos) == pytest.approx(-25, abs=2), c.pos
    assert c._aviso_de_la_cama() == "Pasa la cama" and c.boton_apoyar_aviso.isVisible()
    _tirar(v, c, 10, 0)                       # correrla después no la hace saltar
    assert c.altura(c.pos) == pytest.approx(-25, abs=2)


@pytest.mark.parametrize("vista", ["arriba", "iso"])
def test_desde_arriba_y_en_diagonal_el_arrastre_sigue_sobre_la_cama(abrir, vista):
    v, _p, c = _pieza_en_el_aire(abrir, vista)
    a = v.visor.proyectar((80, 0, 25))
    _arrastrar(v, a, a + QPointF(0, -60))
    assert c.pos[2] == 0 and np.linalg.norm(c.pos[:2]) > 5, c.pos


def test_la_flecha_que_apunta_a_la_camara_no_se_ofrece(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    _mirar(v, "frente")
    _toque(v, v.visor.proyectar((80, -10, 7)))          # el lado que mira a la cámara
    assert c.parte["tipo"] == "lado" and c.asas["flecha"] is None and c.asas["arco"]
    assert c.que_hay(c.asas["punto"] - QPointF(0, 45))[0] != "flecha"


def test_las_dos_puntas_de_la_flecha_quedan_fuera_del_punto(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    _iso(v)
    _toque(v, v.visor.proyectar((85, 3, 15)))
    base, punta = c.asas["flecha"]
    u = punta - base
    u /= np.hypot(u.x(), u.y())
    cola = base - u * 13                                 # hasta donde llega la punta de atrás
    d = cola - c.asas["punto"]
    assert np.hypot(d.x(), d.y()) > 12


def test_con_algo_pendiente_el_menu_dice_por_que_esta_gris(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    c.escribir(np.array([5.0, 0, 0, 0, 0, 0]))
    c.armar_menu_que()
    primera = c.menu_que.actions()[0]
    assert primera.text().startswith("No disponible: aceptá") and not primera.isEnabled()
