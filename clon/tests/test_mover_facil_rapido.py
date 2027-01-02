# -*- coding: utf-8 -*-
# ruff: noqa: F811  (el fixture `abrir` llega importado)
"""«Mover fácil» con piezas de muchas caras: mirar lo que hay bajo el mouse no congela la ventana y da lo mismo que la
cuenta de a uno."""
import time

import numpy as np
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPolygonF

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import mover_facil_juntar as mj
from omnicad.nucleo import referencias as refs

from test_mover_facil import BASE, _iso, abrir  # noqa: F401


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r


def _perforada(n, tocada=False):
    """Una placa de n×n agujeros de 3 mm cada 6 mm, lejos de la Base; `tocada`: además girada y con los bordes matados
    por pasos posteriores."""
    def hacer(s):
        lado = 6 * n
        _ok(s, "create_box", length=lado, width=lado, height=5, x=-200, name="placa")
        _ok(s, "create_cylinder", diameter=3, height=9, name="broca")
        _ok(s, "move_body", body="broca", translate=[-200 - lado / 2 + 3, -lado / 2 + 3, -2])
        _ok(s, "rectangular_pattern", bodies=["broca"], x_count=n, x_spacing=6, y_count=n, y_spacing=6)
        brocas = [c.nombre for c in s.doc.estado_final.cuerpos.values() if c.nombre.startswith("broca")]
        assert len(brocas) == n * n
        _ok(s, "boolean_operation", target="placa", tools=brocas, operation="cut")
        if tocada:
            _ok(s, "chamfer", body="placa", distance=0.4, edges="|Z")
            _ok(s, "move_body", body="placa", rotate=[20, 0, 35])
    return hacer


def _placa(c):
    return next(i for i, cuerpo in c.estado.cuerpos.items() if cuerpo.nombre == "placa")


def test_la_primera_mirada_a_200_agujeros_no_congela(abrir):
    v, _p, c = abrir(extra=_perforada(14))
    ident = _placa(c)
    v.visor._datos_pick(ident), v.visor._datos_aristas(ident)      # esto ya lo calcula el visor al pasar el mouse
    t = time.perf_counter()
    puntos, _lineas, _caras = c.rasgos_de(ident)
    assert time.perf_counter() - t < 0.6          # antes: 1,2 a 3 s
    assert sum(r["texto"] == "El centro del agujero" for r in puntos) == 2 * 196


@pytest.mark.parametrize("tocada", [False, True], ids=["derecha", "achaflanada y girada"])
def test_da_lo_mismo_que_la_cuenta_de_a_uno(abrir, tocada):
    v, _p, c = abrir(extra=_perforada(3, tocada))
    ident = _placa(c)
    puntos, lineas, caras = c.rasgos_de(ident)
    forma_caras, tris, indice = v.visor._datos_pick(ident)

    huecos = [r for r in puntos if r["texto"] == "El centro del agujero"]
    assert len(huecos) == 18
    for r in huecos:
        eje = next((x["d"] for x in lineas if x["redondo"] and np.allclose(x["p"], r["p"])), r["d"])
        assert np.array_equal(r["eje"], eje)

    assert len(caras) == len(forma_caras)
    for i, (cara, hecha) in enumerate(zip(forma_caras, caras, strict=True)):
        una = mj.de_cara(cara, tris[indice == i])
        assert hecha["cara_de"] == (ident, i) and hecha["texto"] == una["texto"]
        assert np.array_equal(hecha["p"], una["p"]) and np.array_equal(hecha["dibujo"], una["dibujo"])

    for arista in refs.subformas(c.estado.cuerpos[ident].forma, "arista"):
        f = refs.firma_arista(arista)
        pts, _linea = mj.de_arista(arista, geo.polilinea_arista(arista))
        assert np.array_equal(pts[0]["p"], np.asarray(f["centro" if f["geom"] == "circulo" else "medio"], float))


def test_bajo_el_mouse_hay_el_mismo_agujero_y_el_mismo_rectangulo(abrir):
    v, _p, c = abrir(extra=_perforada(4, True))
    ident = _placa(c)
    _iso(v)
    v.visor.objetivo = np.array([-200.0, 0.0, 0.0])
    v.visor.distancia = 90.0
    v.visor.update()
    mvp = v.visor.matriz_mvp()
    hallados = 0
    for x in range(0, v.visor.width(), 23):
        for y in range(0, v.visor.height(), 23):
            pos = QPointF(x, y)
            esperado = None
            for r in c.rasgos_de(ident)[1]:
                if r.get("agujero"):
                    borde = [v.visor.proyectar(p) for p in r["dibujo"]]
                    if all(borde) and QPolygonF(borde).containsPoint(pos, Qt.OddEvenFill):
                        esperado = r
                        break
            hay = c._agujero_bajo(pos, (ident, None))
            assert (hay is None) == (esperado is None), (x, y)
            if hay is not None:
                hallados += 1
                assert np.array_equal(hay["p"], esperado["p"]) and np.array_equal(hay["eje"], esperado["d"])
    assert hallados > 10
    for r in c.rasgos_de(BASE)[2]:
        q = [v.visor.proyectar(p, mvp) for p in r["dibujo"]]
        hecho = c._en_pantalla(r["dibujo"], mvp)
        assert (hecho.left(), hecho.top()) == (int(min(p.x() for p in q)), int(min(p.y() for p in q)))


def _mirar(v, c):
    """El mouse sobre la placa de agujeros, sin apretar."""
    _iso(v)
    v.visor.objetivo = np.array([-200.0, 0.0, 0.0])
    v.visor.distancia = 260.0
    v.visor.update()
    c.pasar(v.visor.proyectar((-200.0, 0.0, 5.0)))


def test_las_piezas_de_muchas_caras_se_preparan_de_a_ratos(abrir):
    v, _p, c = abrir(extra=_perforada(14, True))
    ident = _placa(c)
    c.cargar()                          # de cero, como recién abierta
    assert c._por_preparar == [ident]
    v.visor._pick, v.visor._pick_aristas = {}, {}      # si la vista ya la tenía calculada, terminaba en un solo rato (33 ms)
    c.preparador.stop()                 # el reloj lo damos nosotros: en una máquina rápida terminaba solo mientras se mira
    t = time.perf_counter()
    _mirar(v, c)
    assert time.perf_counter() - t < 0.1 and c.resalte is None and ident not in c._rasgos      # no frena: queda anotada
    pasos = []
    while c._por_preparar:
        t = time.perf_counter()
        c._preparar_un_rato()
        pasos.append(time.perf_counter() - t)
    assert len(pasos) > 1 and max(pasos) < 0.6, pasos
    assert ident in c._rasgos and c.resalte is not None                # la mirada pendiente se resuelve sola
    de_a_ratos = c._rasgos[ident]
    v.visor._pick, v.visor._pick_aristas, c._rasgos = {}, {}, {}
    de_una = c.rasgos_de(ident)                                        # el camino normal da lo mismo
    for a, b in zip(de_a_ratos[:2], de_una[:2], strict=True):
        assert [r["texto"] for r in a] == [r["texto"] for r in b]
        assert all(np.array_equal(x["p"], y["p"]) and np.array_equal(x["dibujo"], y["dibujo"]) for x, y in zip(a, b, strict=True))


def test_si_preparar_de_a_ratos_falla_se_arma_al_mirar(abrir, monkeypatch):
    v, _p, c = abrir(extra=_perforada(11, True))
    ident = _placa(c)

    def roto(_cid):
        raise RuntimeError("no anda")
        yield

    c.cargar()
    monkeypatch.setattr(c, "_pasos_de_preparar", roto)
    c._preparar_un_rato()
    assert not c._por_preparar
    _mirar(v, c)
    assert c.resalte is not None and ident in c._rasgos


def test_los_triangulos_leidos_todos_juntos_son_los_de_a_uno(abrir, monkeypatch):
    _v, _p, c = abrir(extra=_perforada(3, True))
    forma = c.estado.cuerpos[_placa(c)].forma
    juntos = geo.teselar_por_cara(forma, 0.05, 0.3)
    monkeypatch.setattr(geo, "_leer_en_bloque", lambda _t: None)
    de_a_uno = geo.teselar_por_cara(forma, 0.05, 0.3)
    assert len(juntos) == len(de_a_uno)
    for (ca, a), (cb, b) in zip(juntos, de_a_uno, strict=True):
        assert ca.IsEqual(cb) and np.array_equal(a, b)
