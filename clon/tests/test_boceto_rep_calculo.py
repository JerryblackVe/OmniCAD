# -*- coding: utf-8 -*-
"""Reparación de Boceto, carril Cálculo (auditoría de diciembre de 2026).

Los números H son los de `docs/auditorias/reparacion_boceto_2026-12.md`."""
import math
import random
import time
from unittest.mock import patch

import numpy as np
import pytest
import test_b1530_spline_larga_rapida as cadena
import test_boceto_rep_pantalla as rep

from omnicad import api, nativo
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import perfiles
from omnicad.restricciones import Boceto, auto_restringir, boceto3d, objetos, resolver, solver
from omnicad.restricciones.boceto_geometria import dominio, evaluar_primitiva, mas_cercano, puntos_primitiva
from omnicad.restricciones.solver import grados_de_libertad, restricciones_redundantes
from omnicad.restricciones.boceto import ErrorBoceto, Linea, Texto, intersecciones
from omnicad.restricciones.boceto_crear import agregar_poligono, agregar_rectangulo_3p, agregar_rectangulo_centro
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpBoceto
from omnicad.timeline.parametros import ErrorExpresion, Parametro

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures


def _segmento(q, a, b):
    """Distancia de q al segmento a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.dist(q, (a[0] + t * dx, a[1] + t * dy))


# ------------------------------------------------------------ H20: Limpiar geometría no se aparta del original
@pytest.mark.parametrize("tramos", [400, 1600])
def test_h20_limpiar_no_acumula_el_desvio(tramos):
    b = Boceto()
    original = [(100 * math.cos(math.pi / 2 * i / tramos), 100 * math.sin(math.pi / 2 * i / tramos))
                for i in range(tramos + 1)]
    ids = [b.agregar_punto(*q) for q in original]
    for i in range(tramos):
        b.agregar_linea(ids[i], ids[i + 1])
    informe = b.limpiar(0.01)
    lineas = [b._extremos_linea(k) for k in b.curvas]
    assert informe["colineales"] > 0 and len(lineas) < tramos / 4
    assert max(min(_segmento(q, a, e) for a, e in lineas) for q in original) <= 0.01 + 1e-9


def test_h20_limpiar_cuenta_el_hueco_que_cerro():
    """El extremo que se movió al cerrar el hueco también se mide: la recta unida pasaría a 0,016 de él."""
    b = Boceto()
    original = [(0, 0), (10, 0), (10, 0.008), (20, -0.016)]
    b.agregar_linea(original[0], original[1])
    b.agregar_linea(original[2], original[3])
    assert b.limpiar(0.01) == {"duplicadas": 0, "huecos": 1, "colineales": 0}
    lineas = [b._extremos_linea(k) for k in b.curvas]
    assert max(min(_segmento(q, a, e) for a, e in lineas) for q in original) <= 0.01 + 1e-9


def test_h20_limpiar_por_la_api():
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"name": "S", "plane": "XY"})
    puntos = [[100 * math.cos(math.pi / 2 * i / 400), 100 * math.sin(math.pi / 2 * i / 400)] for i in range(401)]
    for a, e in zip(puntos, puntos[1:], strict=False):
        r = api.llamar(s, "draw_line", {"sketch": "S", "start_x": a[0], "start_y": a[1], "end_x": e[0], "end_y": e[1]})
        assert r["ok"], r
    r = api.llamar(s, "clean_sketch", {"sketch": "S", "tolerance": 0.01})
    assert r["ok"], r
    b = next(op for op in s.doc.operaciones if op.nombre == "S").boceto
    lineas = [b._extremos_linea(k) for k in b.curvas]
    assert max(min(_segmento(q, a, e) for a, e in lineas) for q in puntos) <= 0.01 + 1e-9


# ------------------------------------------------------------ H32: un desfase que no entra avisa y no deja restos
def _media_luna(b):
    i, f = b.agregar_punto(-10, 0), b.agregar_punto(10, 0)
    linea = b.agregar_linea(i, f)
    b.agregar_arco_centro((0, -91 / 6), f, i)          # flecha 3
    return linea


def _canal(b):
    """Canal de 10 de ancho: dos lados rectos y dos tapas en arco."""
    p = [b.agregar_punto(*q) for q in ((5, 0), (5, 20), (-5, 20), (-5, 0))]
    lado = b.agregar_linea(p[0], p[1])
    b.agregar_arco_centro((0, -80), p[1], p[2])
    b.agregar_linea(p[2], p[3])
    b.agregar_arco_centro((0, 100), p[3], p[0])
    return lado


@pytest.mark.parametrize("armar, distancia", [(_media_luna, 2.0), (_media_luna, 1.6), (_canal, 5.0), (_canal, 6.0)])
def test_h32_desfase_que_no_entra_avisa_y_no_deja_restos(armar, distancia):
    b = Boceto()
    linea = armar(b)
    antes = b.a_dict()
    with pytest.raises(ErrorBoceto, match="El desfase no entra|queda en cero"):
        b.desfase(linea, distancia, invertir=True)
    assert b.a_dict() == antes


@pytest.mark.parametrize("armar, distancia", [(_media_luna, 1.0), (_media_luna, 1.4), (_canal, 4.0)])
def test_h32_lo_que_entra_sigue_entrando(armar, distancia):
    b = Boceto()
    linea = armar(b)
    nuevos = b.desfase(linea, distancia, invertir=True)
    lineas = [k for k in nuevos if b.curvas[k].tipo == "linea"]
    arcos = [b.primitivas(k)[0] for k in nuevos if b.curvas[k].tipo == "arco"]
    assert lineas and all(math.dist(*b._extremos_linea(k)) > 1 for k in lineas)
    assert all((fin - ini) % math.tau < math.pi for _n, _id, _c, _r, ini, fin in arcos)
    assert resolver(b, {max(b.cotas): distancia}).ok


def test_h32_por_la_api():
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"name": "S", "plane": "XY"})
    boceto = lambda: next(op for op in s.doc.operaciones if op.nombre == "S").boceto
    linea = _media_luna(boceto())          # la API no tiene cómo dibujar un arco que comparta las dos puntas
    antes = boceto().a_dict()
    r = api.llamar(s, "offset_sketch_curves", {"sketch": "S", "entity": linea, "distance": -2})
    assert not r["ok"] and "no entra" in r["mensaje"], r
    assert boceto().a_dict() == antes
    r = api.llamar(s, "offset_sketch_curves", {"sketch": "S", "entity": linea, "distance": -1})
    assert r["ok"] and len(boceto().curvas) == 4, r


# ------------------------------------------------------------ H33: empalme y chaflán entre líneas que no se tocan
@pytest.mark.parametrize("operacion", ["empalme", "chaflan"])
def test_h33_la_cota_de_largo_sigue_midiendo_lo_mismo(operacion):
    b = Boceto()
    l1 = b.agregar_linea((0, 0), (8, 0))          # no llega a la esquina (10, 0)
    l2 = b.agregar_linea((10, 2), (10, 10))
    cota = b.agregar_cota("distancia", [l1], "8")
    getattr(b, operacion)(l1, l2, 1, pick1=(2, 0), pick2=(10, 8))
    assert b.medir_cota("distancia", b.cotas[cota].entidades) == pytest.approx(8, abs=1e-9)
    valores = {k: float(c.expresion) for k, c in b.cotas.items() if c.expresion.replace(".", "").isdigit()}
    antes = {p: b.coords(p) for p in b.puntos}
    assert resolver(b, valores).ok
    assert all(math.dist(antes[p], b.coords(p)) < 1e-6 for p in b.puntos)      # nada se tuerce al resolver


@pytest.mark.parametrize("operacion", ["empalme", "chaflan"])
def test_h33_si_la_linea_pasaba_la_esquina_la_cota_se_va_con_el_cabo(operacion):
    b = Boceto()
    l1 = b.agregar_linea((0, 0), (12, 0))
    l2 = b.agregar_linea((10, -2), (10, 10))
    cota = b.agregar_cota("distancia", [l1], "12")
    getattr(b, operacion)(l1, l2, 1, pick1=(2, 0), pick2=(10, 8))
    assert cota not in b.cotas
    assert all(b.coords(p) != (12, 0) for p in b.puntos)


def test_h33_con_las_lineas_tocandose_la_cota_va_a_la_esquina():
    b = Boceto()
    p = b.agregar_punto(10, 0)
    l1, l2 = b.agregar_linea((0, 0), p), b.agregar_linea(p, (10, 10))
    cota = b.agregar_cota("distancia", [l1], "10")
    b.empalme(l1, l2, 1)
    assert b.medir_cota("distancia", b.cotas[cota].entidades) == pytest.approx(10, abs=1e-9)
    assert len(b.puntos) == 6           # extremo lejano ×2, tangencias ×2, vértice virtual y centro


def test_h33_por_la_api():
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"name": "S", "plane": "XY"})
    boceto = lambda: next(op for op in s.doc.operaciones if op.nombre == "S").boceto
    for x0, y0, x1, y1 in ((0, 0, 8, 0), (10, 2, 10, 10)):
        r = api.llamar(s, "draw_line", {"sketch": "S", "start_x": x0, "start_y": y0, "end_x": x1, "end_y": y1})
        assert r["ok"], r
    l1, l2 = [k for k, c in boceto().curvas.items() if c.tipo == "linea"]
    r = api.llamar(s, "add_dimension", {"sketch": "S", "type": "distance", "entities": [l1], "value": 8})
    assert r["ok"], r
    r = api.llamar(s, "sketch_fillet", {"sketch": "S", "radius": 1, "entity1": l1, "entity2": l2})
    assert r["ok"], r
    b = boceto()
    cota = next(c for c in b.cotas.values() if c.tipo == "distancia")
    assert b.medir_cota("distancia", cota.entidades) == pytest.approx(8, abs=1e-6)
    (x0, y0), (x1, y1) = b._extremos_linea(l1)
    assert abs(y0) < 1e-6 and abs(y1) < 1e-6 and x1 == pytest.approx(9, abs=1e-6)     # sigue horizontal


# ------------------------------------------------------------ H34: un empalme línea-arco que no entra no toca nada
@pytest.mark.parametrize("con_vertice", [True, False])
def test_h34_un_radio_grande_no_da_vuelta_la_linea(con_vertice):
    b = Boceto()
    v = b.agregar_punto(10, 0)
    linea = b.agregar_linea((0, 0), v)
    arco = b.agregar_arco_centro((20, 0), (20, 10), v)
    antes = b.a_dict()
    with pytest.raises(ErrorBoceto, match="radio es muy grande"):
        b.empalme(linea, arco, 20, vertice=v if con_vertice else None)
    assert b.a_dict() == antes
    b.empalme(linea, arco, 2, vertice=v if con_vertice else None)          # lo que entra, entra
    (x0, y0), (x1, y1) = b._extremos_linea(linea)
    assert (x0, y0) == (0, 0) and 0 < x1 < 10 and y1 == pytest.approx(0, abs=1e-9)


def test_h34_por_la_api():
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"name": "S", "plane": "XY"})
    boceto = lambda: next(op for op in s.doc.operaciones if op.nombre == "S").boceto
    b = boceto()
    v = b.agregar_punto(10, 0)
    linea = b.agregar_linea((0, 0), v)
    arco = b.agregar_arco_centro((20, 0), (20, 10), v)
    antes = boceto().a_dict()
    r = api.llamar(s, "sketch_fillet", {"sketch": "S", "radius": 20, "entity1": linea, "entity2": arco})
    assert not r["ok"] and "muy grande" in r["mensaje"], r
    assert boceto().a_dict() == antes


# ------------------------------------------------------------ H35: la copia desfasada se espeja del lado que corresponde
@pytest.mark.parametrize("puntos, cerrada", [([(0, 0), (30, 20), (60, 0)], False),
                                             ([(20, 0), (0, 10), (-20, 0), (0, -10)], True)])
@pytest.mark.parametrize("ambas", [True, False])          # espejar las dos curvas, o solo la original
@pytest.mark.parametrize("horizontal", [True, False])
def test_h35_el_desfase_espejado_queda_del_lado_espejado(puntos, cerrada, ambas, horizontal):
    b = Boceto()
    madre = b.agregar_spline(puntos, cerrada=cerrada)
    copia = b.desfase(madre, 3)[0]
    assert resolver(b, {max(b.cotas): 3}).ok
    ids = b.curvas[copia].puntos()
    j, eje = (0, 7) if horizontal else (1, -4)
    esperado = [list(b.coords(p)) for p in ids]
    for q in esperado:
        q[j] = 2 * eje - q[j]
    b.reflejar([madre, copia] if ambas else [madre], (7, -4), horizontal)
    assert resolver(b, {max(b.cotas): 3}).ok
    assert all(math.dist(b.coords(p), q) < 1e-3 for p, q in zip(b.curvas[copia].puntos(), esperado, strict=True))


def test_h35_por_la_api():
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"name": "S", "plane": "XY"})
    boceto = lambda: next(op for op in s.doc.operaciones if op.nombre == "S").boceto
    r = api.llamar(s, "draw_spline", {"sketch": "S", "points": [[0, 40], [30, 60], [60, 40]]})
    assert r["ok"], r
    madre = next(k for k, c in boceto().curvas.items() if c.tipo == "spline")
    r = api.llamar(s, "offset_sketch_curves", {"sketch": "S", "entity": madre, "distance": 3})
    assert r["ok"], r
    copia = max(k for k, c in boceto().curvas.items() if c.tipo == "spline")
    antes = [boceto().coords(p) for p in boceto().curvas[copia].puntos()]
    r = api.llamar(s, "transform_sketch", {"sketch": "S", "entities": [madre, copia], "mirror": "vertical"})
    assert r["ok"], r
    b = boceto()
    despues = [b.coords(p) for p in b.curvas[copia].puntos()]
    eje = (antes[0][1] + despues[0][1]) / 2
    assert all(math.dist(d, (a[0], 2 * eje - a[1])) < 1e-3 for a, d in zip(antes, despues, strict=True))


def test_h34_con_las_puntas_unidas_por_coincidente_tampoco():
    b = Boceto()
    linea = b.agregar_linea((0, 0), (10, 0))
    w = b.agregar_punto(10, 0)
    arco = b.agregar_arco_centro((20, 0), (20, 10), w)
    b.agregar_restriccion("coincidente", [w, b.curvas[linea].p2])
    antes = b.a_dict()
    with pytest.raises(ErrorBoceto, match="radio es muy grande"):
        b.empalme(linea, arco, 20)
    assert b.a_dict() == antes


# ------------------------------------------------------------ H36: el texto copiado sigue a su curva copiada
def _texto_en_circulo():
    b = Boceto()
    circulo = b.agregar_circulo((0, 0), 20)
    texto = b.agregar_texto((0, 20), "OmniCAD", camino=circulo)
    return b, circulo, texto


@pytest.mark.parametrize("como", ["pegar", "mover_copiar", "patron"])
def test_h36_la_copia_del_texto_sigue_a_la_copia_de_su_curva(como):
    b, circulo, texto = _texto_en_circulo()
    if como == "pegar":
        b.pegar_de(b.copia(), [circulo, texto], 100, 0)
    elif como == "mover_copiar":
        b.transformar([circulo, texto], dx=100, copiar=True)
    else:
        b.patron_rectangular([circulo, texto], 2, 100, 1, 0)
    nuevo = max(k for k, c in b.curvas.items() if isinstance(c, Texto))
    camino = b.curvas[nuevo].camino
    assert camino not in (None, circulo)
    assert b.coords(b.curvas[camino].centro) == pytest.approx((100, 0), abs=1e-6)
    assert b.curvas[texto].camino == circulo


@pytest.mark.parametrize("como", ["pegar", "mover_copiar"])
def test_h36_el_texto_copiado_sin_su_curva_queda_recto(como):
    b, circulo, texto = _texto_en_circulo()
    if como == "pegar":
        b.pegar_de(b.copia(), [texto], 100, 0)
    else:
        b.transformar([texto], dx=100, copiar=True)
    nuevo = max(k for k, c in b.curvas.items() if isinstance(c, Texto))
    assert b.curvas[nuevo].camino is None
    assert b.coords(b.curvas[nuevo].punto) == pytest.approx((100, 20), abs=1e-6)


# ------------------------------------------------------------ H19: Simetría entre splines y manijas
def _splines_simetricas(invertida=False, con_restriccion=True):
    """Dos splines espejadas respecto del eje Y; con `invertida`, la segunda recorrida al revés."""
    b = Boceto()
    eje = b.agregar_linea((0, -10), (0, 30), construccion=True)
    puntos = [(5, 0), (10, 8), (18, 10), (25, 4)]
    espejo = [(-x, y) for x, y in puntos]
    a = b.agregar_spline(puntos)
    c = b.agregar_spline(espejo[::-1] if invertida else espejo)
    if con_restriccion:
        b.agregar_restriccion("simetrica", [a, c, eje])
    return b, eje, a, c


def _es_espejo(b, a, c):
    """La spline `c` es el reflejo de `a` respecto del eje Y (en cualquiera de los dos sentidos)."""
    from omnicad.restricciones.boceto_geometria import dominio, evaluar_primitiva, mas_cercano
    prim, otra = b.primitivas(a)[0], b.primitivas(c)[0]
    t0, t1, _ = dominio(prim)
    for i in range(21):
        x, y = evaluar_primitiva(prim, t0 + (t1 - t0) * i / 20)[0]
        assert mas_cercano(otra, (-x, y))[1] < 1e-3


@pytest.mark.parametrize("invertida", [False, True])
def test_h19_la_manija_se_activa_en_las_dos(invertida):
    b, _eje, a, c = _splines_simetricas(invertida)
    punto = b.curvas[a].pts[1]
    b.activar_manija(a, punto)
    assert len(b.curvas[a].manijas) == len(b.curvas[c].manijas) == 1
    assert resolver(b, {}).estado != "conflicto"
    _es_espejo(b, a, c)
    b.editar_manija(a, punto, angulo=80, largo=6, curvatura=0.05)
    assert resolver(b, {}).estado != "conflicto"
    fx, fy = b.coords(punto)
    px, py = b.coords(b.curvas[a].manijas[0][1])
    assert math.hypot(px - fx, py - fy) == pytest.approx(6, abs=1e-4)     # lo escrito no se promedia con la otra
    _es_espejo(b, a, c)
    b.desactivar_manija(a, punto)
    assert not b.curvas[a].manijas and not b.curvas[c].manijas


@pytest.mark.parametrize("invertida", [False, True])
def test_h19_simetria_sobre_una_spline_que_ya_tiene_manija(invertida):
    b, eje, a, c = _splines_simetricas(invertida, con_restriccion=False)
    b.activar_manija(a, b.curvas[a].pts[1], angulo=80, largo=6, curvatura=0.05)
    b.agregar_restriccion("simetrica", [a, c, eje])
    assert len(b.curvas[c].manijas) == 1
    assert resolver(b, {}).estado != "conflicto"
    _es_espejo(b, a, c)


def test_h19_una_manija_suelta_no_da_error_interno():
    """Un boceto ya guardado con una manija de un solo lado se resuelve: esa punta queda libre."""
    b, _eje, a, c = _splines_simetricas()
    b.activar_manija(a, b.curvas[a].pts[1])
    b.curvas[c].manijas.clear()
    assert resolver(b, {}).estado != "conflicto"


@pytest.mark.parametrize("primero_la_manija", [False, True])
def test_h19_si_la_otra_no_admite_manija_lo_dice_y_no_toca_nada(primero_la_manija):
    b, eje, a, c = _splines_simetricas(con_restriccion=False)
    b.curvas[c].modo = "control"
    if primero_la_manija:
        b.activar_manija(a, b.curvas[a].pts[1])
    else:
        b.agregar_restriccion("simetrica", [a, c, eje])
    antes = b.a_dict()
    with pytest.raises(ErrorBoceto, match="de ajuste abiertas"):
        if primero_la_manija:
            b.agregar_restriccion("simetrica", [a, c, eje])
        else:
            b.activar_manija(a, b.curvas[a].pts[1])
    assert b.a_dict() == antes


def test_h19_por_la_api():
    s = api.Sesion()

    def pedir(nombre, **argumentos):
        r = api.llamar(s, nombre, argumentos)
        assert r["ok"], r
        return r["result"]
    pedir("create_sketch", plane="XY")
    eje = pedir("draw_line", start_x=0, start_y=-10, end_x=0, end_y=30, construction=True)["entities"][0]["id"]
    a = pedir("draw_spline", points=[[5, 0], [10, 8], [18, 10]])
    c = pedir("draw_spline", points=[[-5, 0], [-10, 8], [-18, 10]])
    pedir("add_constraint", sketch="Boceto1", type="symmetry", entities=[a["entities"][0]["id"], c["entities"][0]["id"], eje])
    pedir("edit_sketch_spline", sketch="Boceto1", entity=a["entities"][0]["id"], action="activate_handle", point=a["points"][1])


# ------------------------------------------------------------ H39: Alargar llega a las curvas grandes o lejanas
@pytest.mark.parametrize("lejos", ["circulo", "arco", "elipse", "spline"])
def test_h39_alargar_llega_a_una_curva_grande(lejos):
    b = Boceto()
    linea = b.agregar_linea((0, 0), (10, 0))
    if lejos == "circulo":
        b.agregar_circulo((0, 0), 5000)
    elif lejos == "arco":
        b.agregar_arco_centro((0, 0), (0, -5000), (0, 5000))
    elif lejos == "elipse":
        b.agregar_elipse((0, 0), (5000, 0), 100)
    else:       # sus puntos de control quedan lejos de los puntos del resto
        b.agregar_spline([(5000, -100), (5000, 0), (5000, 100)])
    b.alargar(linea, (10, 0))
    assert b.coords(b.curvas[linea].p2) == pytest.approx((5000, 0), abs=1e-6)


# ------------------------------------------------------------ H40: cruces rasantes con un círculo
def _rasante(h, r=1000.0, grados=88.125, medio=100.0):
    """Segmento a distancia `h` del centro, con el pie de la perpendicular en un ángulo entre dos muestras."""
    a = math.radians(grados)
    n = (math.cos(a), math.sin(a))
    extremos = [(h * n[0] - s * medio * n[1], h * n[1] + s * medio * n[0]) for s in (-1, 1)]
    return ("linea", 1, *extremos), ("circulo", 2, (0.0, 0.0), r)


def test_h40_la_secante_rasante_cruza_dos_veces():
    linea, circulo = _rasante(999.7)
    for pa, pb in ((linea, circulo), (circulo, linea)):
        cruces = intersecciones(pa, pb)
        assert len(cruces) == 2
        assert math.dist(cruces[0][2], cruces[1][2]) == pytest.approx(2 * math.sqrt(1000 ** 2 - 999.7 ** 2), abs=1e-6)
    a = math.radians(88.125)
    arco = ("arco", 2, (0.0, 0.0), 1000.0, a - 0.2, a + 0.2)
    assert len(intersecciones(linea, arco)) == 2
    assert len(intersecciones(arco, circulo[:3] + (1000.0,))) == 0      # sobre el mismo círculo no hay «cruces»


@pytest.mark.parametrize("error", [0.0, 1e-9, -1e-9])
def test_h40_la_tangente_toca_en_un_solo_punto(error):
    cruces = intersecciones(*_rasante(1000.0 + error))
    assert len(cruces) == 1
    a = math.radians(88.125)
    assert cruces[0][2] == pytest.approx((1000 * math.cos(a), 1000 * math.sin(a)), abs=1e-6)


def test_h40_lo_que_no_llega_no_cruza():
    assert intersecciones(*_rasante(1000.001)) == []
    c = ("circulo", 1, (0.0, 0.0), 1000.0)
    assert intersecciones(c, ("circulo", 2, (2000.001, 0.0), 1000.0)) == []
    assert intersecciones(c, ("circulo", 2, (1e-9, 0.0), 1000.0)) == []      # casi el mismo círculo
    assert intersecciones(c, c) == []
    assert intersecciones(*_rasante(1000.005), tol=0.01) == []
    assert len(intersecciones(c, ("circulo", 2, (2000.0, 0.0), 1000.0))) == 1
    rozan = ("circulo", 2, (1999.999 * math.cos(1.0), 1999.999 * math.sin(1.0)), 1000.0)
    assert len(intersecciones(c, rozan)) == 2


def test_h40_recortar_un_rasante():
    linea, _ = _rasante(999.7)
    b = Boceto()
    lid = b.agregar_linea(linea[2], linea[3])
    b.agregar_circulo((0, 0), 1000)
    b.recortar(lid, ((linea[2][0] + linea[3][0]) / 2, (linea[2][1] + linea[3][1]) / 2))
    largos = sorted(math.dist(*b._extremos_linea(k)) for k, c in b.curvas.items() if isinstance(c, Linea))
    assert len(largos) == 2
    assert sum(largos) == pytest.approx(200 - 2 * math.sqrt(1000 ** 2 - 999.7 ** 2), abs=1e-6)


# ------------------------------------------------------------ C3: importar un mapa no es cuadrático
def test_c3_puntos_de_conserva_el_orden_y_no_repite():
    b = Boceto()
    a, c, d, suelto = (b.agregar_punto(*q) for q in [(0, 0), (1, 0), (1, 1), (5, 5)])
    l1, l2 = b.agregar_linea(c, d), b.agregar_linea(a, c)
    assert b.puntos_de([l1, suelto, 999, l2, d]) == [c, d, suelto, a]


def test_c3_puntos_de_con_muchos_puntos():
    b = Boceto()
    ids = [b.agregar_punto(i, 0) for i in range(60000)]
    t = time.process_time()
    assert b.puntos_de(ids) == ids
    assert time.process_time() - t < 2.0          # con la lista eran más de 10 s


def test_c3_agrupar_muchos_trazos():
    """Cada `crear` volvía a juntar todo lo ya agrupado: 200 objetos sobre 60.000 trazos tardaban lo que 200 pasadas."""
    b = Boceto()
    lineas = [b.agregar_linea((i, 0), (i, 1)) for i in range(60200)]
    objetos.crear(b, lineas[:60000])
    t = time.process_time()
    for _ in range(20):
        {i for o in b.objetos.values() for i in o["entidades"]}
    pasada = (time.process_time() - t) / 20      # se mide contra la máquina en la que corre, cargada o no
    t = time.process_time()
    nuevos = [objetos.crear(b, [i]) for i in lineas[60000:]]
    assert time.process_time() - t < 40 * pasada
    for ocupada in (lineas[5], lineas[-1]):
        with pytest.raises(ErrorBoceto, match="ya pertenecen"):
            objetos.crear(b, [ocupada])
    grupo = objetos.crear(b, nuevos[-2:])
    with pytest.raises(ErrorBoceto, match="ya pertenecen"):
        objetos.crear(b, nuevos[-1:])
    objetos.desagrupar(b, grupo)                 # lo que se suelta se puede volver a agrupar
    objetos.crear(b, nuevos[-2:])


# ------------------------------------------------------------ C3: gemelo de H19, cambiar los puntos de una spline con Simetría
@pytest.mark.parametrize("modo, cerrada, operacion", [
    ("ajuste", False, lambda b, s: b.insertar_punto_spline(s, (7, 3))),
    ("control", False, lambda b, s: b.insertar_punto_spline(s, (7, 3))),
    ("ajuste", False, lambda b, s: b.cerrar_spline(s, True)),
    ("ajuste", True, lambda b, s: b.cerrar_spline(s, False)),           # antes borraba la Simetría sin avisar
    ("control", False, lambda b, s: b.cambiar_grado_spline(s, 5)),
])
def test_c3_spline_con_simetria_avisa_sin_tocar_nada(modo, cerrada, operacion):
    b = Boceto()
    eje = b.agregar_linea((0, -20), (0, 20), construccion=True)
    pts = [(2, 0), (5, 4), (9, 1), (12, 5), (8, 9), (5, 10)]
    a, gemela = (b.agregar_spline([b.agregar_punto(signo * x, y) for x, y in pts], modo=modo, grado=3, cerrada=cerrada)
                 for signo in (1, -1))
    b.agregar_restriccion("simetrica", [a, gemela, eje])
    antes = b.a_dict()
    for sid in (a, gemela):
        with pytest.raises(ErrorBoceto, match="Quitá la Simetría"):
            operacion(b, sid)
    assert b.a_dict() == antes


# ------------------------------------------------------------ H41: Restringir automáticamente no iguala medidas distintas
@pytest.mark.parametrize("otra, iguala", [(100.05, False), (100.002, False), (100.0004, True), (100.0, True)])
def test_h41_igual_usa_la_tolerancia_en_mm(otra, iguala):
    b = Boceto()
    largos = [b.agregar_linea((0, 0), (100, 0)), b.agregar_linea((0, 50), (otra, 50))]
    radios = [b.agregar_circulo((0, 200), 100), b.agregar_circulo((500, 200), otra)]
    hechas = [(s.tipo, set(s.entidades)) for s in auto_restringir(b, tipos=["igual"])]
    assert (("igual", set(largos)) in hechas) == iguala
    assert (("igual", set(radios)) in hechas) == iguala
    resolver(b, {})
    assert math.dist(*b._extremos_linea(largos[1])) == pytest.approx(100.0 if iguala else otra, abs=1e-3)


# ------------------------------------------------------------ H37 y H38: grados de libertad en tamaños grandes y chicos
@pytest.mark.parametrize("largo, lineas", [(1, 3), (1000, 3), (3000, 3), (100000, 3), (3000, 50)])
def test_h37_una_paralela_repetida_no_quita_libertad(largo, lineas):
    b = Boceto()
    u = (math.cos(.3), math.sin(.3))
    ls = [b.agregar_linea((0, i * 1.07 * largo), ((1 + i % 3 / 4) * largo * u[0], (i * 1.07 + (1 + i % 3 / 4) * u[1]) * largo))
          for i in range(lineas)]
    for a, c in [*zip(ls, ls[1:], strict=False), (ls[0], ls[-1])]:
        b.agregar_restriccion("paralela", [a, c])
    assert grados_de_libertad(b) == resolver(b, {}).gdl == 4 * lineas - (lineas - 1)      # la última sobra
    assert len(restricciones_redundantes(b)) == 1


@pytest.mark.parametrize("lado", [0.05, 100, 5000])
def test_h37_un_rectangulo_chico_o_grande_tiene_cinco(lado):
    b = Boceto()
    c, s = math.cos(.4), math.sin(.4)
    p = [b.agregar_punto(x * c - y * s, x * s + y * c)
         for x, y in ((0, 0), (lado, 0), (lado, lado / 2), (0, lado / 2))]
    ls = [b.agregar_linea(p[i], p[(i + 1) % 4]) for i in range(4)]
    for tipo, a, o in (("paralela", 0, 2), ("paralela", 1, 3), ("perpendicular", 0, 1), ("perpendicular", 2, 3)):
        b.agregar_restriccion(tipo, [ls[a], ls[o]])
    assert grados_de_libertad(b) == resolver(b, {}).gdl == 5      # posición (2), giro y los dos lados


@pytest.mark.parametrize("largo", [1, 100, 3000, 100000])
def test_h38_punto_sobre_linea_3d(largo):
    r = random.Random(1)
    for _ in range(12):
        b = Boceto()
        u = [r.uniform(-1, 1) * largo for _ in range(3)]
        linea = boceto3d.agregar_linea(b, (0, 0, 0), u)
        punto = boceto3d.agregar_punto(b, tuple(.3 * x + r.uniform(-1, 1) * largo / 100 for x in u), unir=False)
        boceto3d.agregar_restriccion(b, "coincidente", [punto, linea])
        assert boceto3d.resolver(b, {}).gdl == 7


# ------------------------------------------------------------ H56: el jacobiano no evalúa dos veces los términos en x
def test_h56_el_jacobiano_no_repite_los_residuos():
    b = Boceto()
    linea = b.agregar_linea((0, 0), (10, 1))
    b.agregar_restriccion("horizontal", [linea])
    b.agregar_cota("distancia", [linea], "10")
    sis = solver._Sistema(b, {k: 10.0 for k in b.cotas})
    sis._cinta = None                                     # la cinta de Rust va por otro camino
    with patch.object(sis, "residuos", wraps=sis.residuos) as residuos:
        solver._jacobiano(sis, sis.x0)
    assert residuos.call_count == 0


# ------------------------------------------------------------ H37 (resto): cotas de ángulo de 0° y de 180°
@pytest.mark.parametrize("sin_rust", ["0", "1"])
@pytest.mark.parametrize("largos", [(30, 30), (3000, 10)])
@pytest.mark.parametrize("angulo", [0, 180])
def test_h37_una_paralela_repite_la_cota_de_0_o_180(angulo, largos, sin_rust, monkeypatch):
    """La app no deja crear estas cotas (entre 0 y 180); el núcleo las resuelve y tiene que contarlas bien."""
    monkeypatch.setenv("OMNICAD_SIN_RUST", sin_rust)
    d = math.radians(45)
    b = Boceto()
    l1, l2 = (b.agregar_linea(p, (p[0] + L * math.cos(a), p[1] + L * math.sin(a)))
              for p, L, a in (((3, 7), largos[0], d), ((20, -11), largos[1], d + math.radians(angulo + 3))))
    cota = b.agregar_cota("angulo", [l1, l2], "90")
    b.cotas[cota].expresion = str(angulo)
    b.agregar_restriccion("paralela", [l1, l2])
    valores = {cota: float(angulo)}
    r = resolver(b, valores)
    assert r.ok, r.mensaje
    assert r.gdl == grados_de_libertad(b, valores) == 7
    assert len(restricciones_redundantes(b, valores)) == 1


# ------------------------------------------------------------ H56: las copias de patrón van por la cinta de Rust
def _con_patrones():
    """Rectángulo con una esquina ya redondeada (paso anterior), patrón circular de un círculo, patrón rectangular de una
    de sus copias (copia de copia), tangencia y cotas."""
    b = Boceto()
    lados = [b.agregar_linea(p, q) for p, q in (((0, 0), (40, 0)), ((40, 0), (40, 30)), ((40, 30), (0, 30)),
                                                ((0, 30), (0, 0)))]
    b.agregar_restriccion("horizontal", [lados[0]])
    b.empalme(lados[0], lados[1], 4)
    circulo = b.agregar_circulo((60, 10), 5)
    copias = b.patron_circular([circulo], (55, 40), 6)
    b.patron_circular([circulo], b.agregar_punto(80, 10), 3)          # con punto de centro
    otras = b.patron_rectangular([copias[1]], 3, 40)
    linea = b.agregar_linea((50, 4.5), (75, 5.5))
    b.agregar_restriccion("tangente", [linea, copias[0]])            # términos que leen copias
    b.agregar_cota("distancia", [b.curvas[copias[2]].centro, b.curvas[otras[0]].centro], "70")
    cota = b.agregar_cota("radio", [circulo], "5")
    b.agregar_cota("distancia", [lados[2]], "40")
    _resolver_cotas(b)
    b.cotas[cota].expresion = "6.5"
    return b


def _sistema(b):
    return solver._Sistema(b, {k: float(c.expresion) for k, c in b.cotas.items()}, fusionar=True, derivar=True)


def _con_cinta():
    try:                                        # un `_rs` viejo no acepta la lista de copias
        nativo.disponible().CintaBoceto([], [], [], [], 0, [])
    except (AttributeError, TypeError):
        pytest.skip("omnicad._rs sin compilar o viejo: hay que recompilar")
    sis = _sistema(_con_patrones())
    assert sis._cinta is not None
    return sis


def test_h56_la_cinta_con_copias_da_lo_mismo_bit_a_bit_que_python(monkeypatch):
    monkeypatch.delenv("OMNICAD_SIN_RUST", raising=False)
    sis = _con_cinta()
    assert any(r.entidades[0] in sis.deriva for r in sis.deriva.values()) and sis._copias   # copias de copias, leídas
    x = sis.x0 + np.random.default_rng(56).normal(0, 0.3, len(sis.x0))
    reg = solver._QuietasCopias(sis, sis.x0)
    assert reg._cinta is not None
    rust = [sis.residuos(x), solver._jacobiano(sis, x), reg.residuos(x), solver._jacobiano(reg, x)]
    sis._cinta = reg._cinta = None
    python = [sis.residuos(x), solver._jacobiano(sis, x), reg.residuos(x), solver._jacobiano(reg, x)]
    for r, p in zip(rust, python, strict=True):
        np.testing.assert_array_equal(r, p)


def _puntos(b):
    return [(p.x, p.y) for _, p in sorted(b.puntos.items())]


def test_h56_resolver_da_lo_mismo_con_y_sin_rust(monkeypatch):
    monkeypatch.delenv("OMNICAD_SIN_RUST", raising=False)
    _con_cinta()
    con = _con_patrones()
    _resolver_cotas(con)
    monkeypatch.setenv("OMNICAD_SIN_RUST", "1")
    sin = _con_patrones()
    assert _sistema(sin)._cinta is None
    _resolver_cotas(sin)
    assert np.array(_puntos(con)) == pytest.approx(np.array(_puntos(sin)), abs=1e-9)


def test_h56_un_rs_viejo_cae_a_python_sin_error(monkeypatch):
    """El `_rs` de antes no acepta las copias (5 argumentos): el boceto se resuelve igual, en Python."""
    real = getattr(nativo.disponible(), "CintaBoceto", None)

    class Viejo:
        def __getattr__(self, nombre):
            return getattr(nativo._rs, nombre)

        def CintaBoceto(self, tipos, ops, ks, fijos, n):
            return real(tipos, ops, ks, fijos, n)

    monkeypatch.delenv("OMNICAD_SIN_RUST", raising=False)
    if real is None:
        pytest.skip("omnicad._rs sin compilar")
    monkeypatch.setattr(nativo, "disponible", lambda: Viejo())
    b = _con_patrones()
    sis = _sistema(b)
    assert sis._cinta is None and solver._QuietasCopias(sis, sis.x0)._cinta is None
    _resolver_cotas(b)


# ------------------------------------------------------------ B-1674: cambiar el ancho de una ranura de arco
_RANURAS = {"arco_centro": [(3, 3), (20, 5), (5, 20)], "arco_3p": [(10, 5), (40, 12), (22, 30)],
            "grande": [(100, -50), (600, -50), (100, 450)]}


def _ranura(caso, construccion=False):
    b = Boceto()
    ids = b.agregar_ranura("arco_centro" if caso == "grande" else caso, _RANURAS[caso], 20, construccion=construccion)
    return b, ids


def _recorrido(b, ids):
    eje = b.curvas[ids[-1]]
    return b.radio(eje.id), b.coords(eje.centro), b.coords(eje.inicio), b.coords(eje.fin)


@pytest.mark.parametrize("construccion", [False, True])
@pytest.mark.parametrize("caso", sorted(_RANURAS))
def test_b1674_el_ancho_no_mueve_el_recorrido(caso, construccion):
    b, ids = _ranura(caso, construccion)
    cota = b.agregar_cota("diametro", [ids[3]], "20")
    _resolver_cotas(b)
    radio, *puntos = _recorrido(b, ids)
    for ancho in (12, 24, 8, 30, 20):
        b.cotas[cota].expresion = str(ancho)
        _resolver_cotas(b)
        r, *ahora = _recorrido(b, ids)
        assert r == pytest.approx(radio, abs=1e-3)
        assert [math.dist(a, c) for a, c in zip(ahora, puntos, strict=True)] == pytest.approx([0, 0, 0], abs=1e-3)
        assert 2 * b.radio(ids[3]) == pytest.approx(ancho, abs=1e-6)


@pytest.mark.parametrize("caso", sorted(_RANURAS))
def test_b1674_acotar_el_recorrido_no_estira_el_ancho_libre(caso):
    """Sin cota de ancho (ranura hecha por la API), al acotar el recorrido el ancho queda cerca del dibujado."""
    b, ids = _ranura(caso)
    b.agregar_cota("radio", [ids[-1]], str(1.3 * b.radio(ids[-1])))
    _resolver_cotas(b)
    assert 2 * b.radio(ids[3]) == pytest.approx(20, abs=1)


# ------------------------------------------------------------ B-1686: copiar una elipse con desfase como elipse
def _c5_boceto():
    s = api.Sesion()
    _c5(s, "create_sketch", name="S", plane="XY")
    return s


def _c5(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], r
    return r


def _c5_resuelto(s):
    from omnicad.api.herramientas_boceto import boceto_resuelto, op_boceto
    return boceto_resuelto(s, op_boceto(s, "S")).boceto


def _c5_semiejes(b):
    return {k: (math.dist(b.coords(c.centro), b.coords(c.mayor)), c.radio_menor)
            for k, c in b.curvas.items() if c.tipo == "elipse"}


@pytest.mark.parametrize("espejo", ["vertical", "horizontal", "none"])
def test_b1686_copiar_una_elipse_con_desfase_elipse(espejo):
    s = _c5_boceto()
    _c5(s, "draw_ellipse", major_radius=20, minor_radius=10, center_x=30, center_y=5, angle=30)
    madre = next(iter(_c5_semiejes(_c5_resuelto(s))))
    _c5(s, "offset_sketch_curves", entity=madre, distance=3, ellipse_result="ellipse")
    originales = set(_c5_resuelto(s).cotas)
    _c5(s, "transform_sketch", mirror=espejo, copy=True, center_x=0, center_y=0, dx=100 if espejo == "none" else 0)
    b = _c5_resuelto(s)
    cota, = set(b.cotas) - originales
    _c5(s, "edit_dimension", dimension=cota, value=7)
    b = _c5_resuelto(s)
    copia = b.cotas[cota].entidades
    madre_c, hija_c = (b.curvas[i] for i in copia)
    centro = {"vertical": (30, -5), "horizontal": (-30, 5), "none": (130, 5)}[espejo]
    for c, (a, menor) in ((madre_c, (20, 10)), (hija_c, (27, 17))):
        assert b.coords(c.centro) == pytest.approx(centro, abs=1e-6)
        assert _c5_semiejes(b)[c.id] == pytest.approx((a, menor), abs=1e-6)
    assert sorted(_c5_semiejes(b).values())[1:3] == [pytest.approx((20, 10), abs=1e-6), pytest.approx((23, 13), abs=1e-6)]


# ------------------------------------------------------------ B-1680: espejar un objeto vectorial con un desfase adentro
@pytest.mark.parametrize("copia", [False, True])
@pytest.mark.parametrize("espejo", ["horizontal", "vertical"])
def test_b1680_espejar_un_objeto_con_desfase_no_descoloca_la_copia(espejo, copia):
    s = _c5_boceto()
    _c5(s, "draw_spline", points=[[10, 0], [30, 15], [50, -5], [70, 5]])
    madre, = _c5_resuelto(s).curvas
    _c5(s, "offset_sketch_curves", entity=madre, distance=4.5)
    ids = list(_c5_resuelto(s).curvas)
    _c5(s, "create_vector_object", entities=ids)
    cajas = [objetos.caja(_c5_resuelto(s), [i]) for i in ids]
    x0, y0, x1, y1 = objetos.caja(_c5_resuelto(s), ids)
    _c5(s, "transform_sketch", entities=ids, mirror=espejo, copy=copia)
    b = _c5_resuelto(s)
    nuevas = [i for i in b.curvas if i not in ids] if copia else ids
    for curva, (a0, c0, a1, c1) in zip(nuevas, cajas, strict=True):
        esperada = ((x0 + x1 - a1, c0, x0 + x1 - a0, c1) if espejo == "horizontal"
                    else (a0, y0 + y1 - c1, a1, y0 + y1 - c0))
        assert objetos.caja(b, [curva]) == pytest.approx(esperada, abs=0.05)
    for cota in b.cotas.values():
        assert b.medir(cota) == pytest.approx(4.5, abs=0.05)
        (a, c) = b.segmento_cota(cota)
        assert math.dist(a, c) == pytest.approx(4.5, abs=0.05)


# ------------------------------------------------------------ H67: el chaflán no admite la segunda distancia sin largo
@pytest.mark.parametrize("segunda", [0, -5])
def test_h67_el_chaflan_no_admite_la_segunda_distancia_sin_largo(segunda):
    b = Boceto()
    lineas = b.agregar_rectangulo((0, 0), (40, 30))
    with pytest.raises(ErrorBoceto, match="debe ser positiva"):
        b.chaflan(lineas[0], lineas[1], 8, segunda)


# ------------------------------------------------------------ H70: el mensaje de la ranura total
def test_h70_la_ranura_total_corta_lo_dice():
    with pytest.raises(ErrorBoceto, match="más corta que su ancho"):
        Boceto().agregar_ranura("total", [(0, 0), (5, 0)], 8)


# ------------------------------------------------------------ H73: patrón con las dos direcciones iguales
def test_h73_patron_con_direcciones_iguales_por_linea_se_rechaza():
    b = Boceto()
    linea = b.agregar_linea((0, 0), (30, 0))
    circulo = b.agregar_circulo((0, 20), 3)
    with pytest.raises(ErrorBoceto, match="Direcciones paralelas"):
        b.patron_rectangular([circulo], 2, 10, 2, 10, dir2=(1.0, 0.0), modo="espaciado", linea1=linea)
    assert len(b.curvas) == 2
    b.patron_rectangular([circulo], 2, 10, 1, 0, dir2=(1.0, 0.0), modo="espaciado", linea1=linea)   # una sola fila vale


# ------------------------------------------------------------ H74: borrar un punto como se borra su curva
def test_h74_borrar_un_extremo_no_deja_el_otro_suelto():
    b = Boceto()
    linea = b.agregar_linea((0, 0), (10, 0))
    b.eliminar(b.curvas[linea].p1)
    assert not b.curvas and not b.puntos


def test_h74_borrar_la_punta_de_una_manija_la_desactiva():
    b = Boceto()
    spline = b.agregar_spline([(0, 0), (20, 10), (40, 0)])
    b.activar_manija(spline, b.curvas[spline].pts[1])
    b.eliminar(b.curvas[spline].manijas[0][1])
    assert list(b.curvas) == [spline] and not b.curvas[spline].manijas
    assert set(b.puntos) == set(b.curvas[spline].pts)


# ------------------------------------------------------------ H75: línea sin largo
def test_h75_no_se_crea_una_linea_sin_largo():
    with pytest.raises(ErrorBoceto, match="dos puntos distintos"):
        Boceto().agregar_linea((1, 1), (1, 1))


def test_h75_una_linea_3d_vista_de_punta_no_rompe_la_inferencia():
    from omnicad.restricciones import inferencia3d
    b = Boceto()
    boceto3d.agregar_linea(b, (5, 5, 0), (5, 5, 20))
    proyeccion = inferencia3d.proyectar(b, geo.Plano("XY"), (0, 0, 0), (1, 0, 0), (0, 1, 0))
    assert not proyeccion.lineas3d


# ------------------------------------------------------------ H76: archivo con una curva sin su punto
def test_h76_archivo_con_una_curva_sin_su_punto():
    b = Boceto()
    b.agregar_linea((0, 0), (10, 0))
    otra = b.agregar_linea((10, 0), (10, 10))
    datos = b.a_dict()
    datos["puntos"].pop(0)
    leido = Boceto.desde_dict(datos)
    assert list(leido.curvas) == [otra]
    assert leido.tomar_avisos() == ["Archivo dañado, curvas quitadas: 1. Redibujalas."]
    assert resolver(leido, {}).ok and len(leido.geometria()) == 1


# ------------------------------------------------------------ H96: manijas al cortar o alargar
@pytest.mark.parametrize("punto", [1, 3])
@pytest.mark.parametrize("comando", ["recortar", "partir", "alargar"])
def test_h96_cortar_o_alargar_una_spline_se_lleva_sus_manijas(comando, punto):
    b = Boceto()
    spline = b.agregar_spline([(0, 0), (20, 10), (40, 0), (60, 10)])
    b.activar_manija(spline, b.curvas[spline].pts[punto])
    bordes = {b.agregar_linea((30, -30), (30, 30)), b.agregar_linea((80, -30), (80, 40))}
    getattr(b, comando)(spline, (60, 10) if comando == "alargar" else (50, 5))
    assert {k for k, c in b.curvas.items() if c.tipo == "linea"} == bordes
    assert set(b.puntos) == {p for c in b.curvas.values() for p in c.puntos()}
    assert resolver(b, {}).ok


# ------------------------------------------------------------ H78: tope de isoparamétricas
@pytest.mark.parametrize("pedido", [{"cantidad": 5_000_000}, {"distancia": 1e-7}])
def test_h78_demasiadas_isoparametricas_se_rechazan_enseguida(pedido):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    from omnicad.nucleo import curvas3d
    cara = TopoDS.Face(TopExp_Explorer(BRepPrimAPI_MakeBox(10, 10, 10).Shape(), TopAbs_FACE).Current())
    inicio = time.perf_counter()
    with pytest.raises(geo.ErrorGeometria, match="tope"):
        curvas3d.isoparametricas(cara, (0, 5, 5), "u", "distributed", **pedido)
    assert time.perf_counter() - inicio < 0.5


# ------------------------------------------------------------ H98: paralelas con el error de redondeo del solver
@pytest.mark.parametrize("subida", [1e-10, 1e-7])
def test_h98_paralelas_casi_exactas_admiten_el_empalme(subida):
    b = Boceto()
    a = b.agregar_linea((0, 0), (40, 0))
    c = b.agregar_linea((0, 10), (40, 10 + subida))
    assert b.radio(b.empalme(a, c, 3)) == pytest.approx(5, abs=1e-6)


# ------------------------------------------------------------ H99: Limpiar no iguala splines de distinta forma
_H99_PUNTOS = [(0, 0), (10, 20), (20, 20), (30, 0)]


@pytest.mark.parametrize("otra", [dict(modo="control", pesos=[1, 8, 8, 1]), dict(modo="ajuste", cerrada=True),
                                  dict(modo="control", pesos=[1, 1, 1, 1], nudos=[0, 0, 0, 0, 1, 1, 1, 1])])
def test_h99_limpiar_conserva_splines_de_distinta_forma(otra):
    b = Boceto()
    b.agregar_spline(_H99_PUNTOS, modo=otra["modo"], pesos=[1, 2, 2, 1] if "pesos" in otra else None)
    b.agregar_spline(_H99_PUNTOS, **otra)
    assert b.limpiar(0.01, huecos=False)["duplicadas"] == 0 and len(b.curvas) == 2


@pytest.mark.parametrize("pesos, al_reves", [(None, False), (None, True), ([2, 4, 6, 8], False), ([2, 4, 6, 8], True)])
def test_h99_limpiar_sigue_borrando_la_spline_repetida(pesos, al_reves):
    b = Boceto()
    modo, puntos = "control" if pesos else "ajuste", _H99_PUNTOS
    b.agregar_spline(puntos, modo=modo, pesos=pesos)
    if al_reves:
        puntos, pesos = puntos[::-1], pesos and pesos[::-1]
    b.agregar_spline(puntos, modo=modo, pesos=pesos and [w / 2 for w in pesos])     # escalar los pesos no la cambia
    assert b.limpiar(0.01, huecos=False)["duplicadas"] == 1


# ------------------------------------------------------------ H100: la cuerda de un arco no puede ser tangente
@pytest.mark.parametrize("union", ["mismos puntos", "coincidente con la punta", "coincidente con el arco"])
def test_h100_la_cuerda_de_un_arco_no_admite_tangente(union):
    b = Boceto()
    centro, ini, fin = (b.agregar_punto(*q) for q in ((0, 0), (10, 0), (0, 10)))
    arco = b.agregar_arco_centro(centro, ini, fin)
    otro = fin
    if union != "mismos puntos":
        otro = b.agregar_punto(0, 10)
        b.agregar_restriccion("coincidente", [otro, fin if union == "coincidente con la punta" else arco])
    linea = b.agregar_linea(ini, otro)
    with pytest.raises(ErrorBoceto, match="soltá un extremo"):
        b.agregar_restriccion("tangente", [linea, arco])
    libre = b.agregar_linea(ini, b.agregar_punto(10, 10))       # con un solo extremo en el arco sí
    assert b.agregar_restriccion("tangente", [libre, arco])


# ------------------------------------------------------------ H102: partir un arco no agrega un Igual de más
@pytest.mark.parametrize("cortes, piezas", [([0], 2), ([-5, 5], 3)])
def test_h102_partir_un_arco_no_agrega_restricciones_que_sobran(cortes, piezas):
    b = Boceto()
    centro, ini, fin = (b.agregar_punto(*q) for q in ((0, 0), (10, 0), (-10, 0)))
    arco = b.agregar_arco_centro(centro, ini, fin)
    for x in cortes:
        b.agregar_linea((x, -2), (x, 20))
    ids = b.partir(arco, (0.1, 10))
    assert len(ids) == piezas and not restricciones_redundantes(b, {})
    cota = b.agregar_cota("radio", [ids[0]], "12")
    assert resolver(b, {cota: 12.0}).ok
    assert [b.radio(k) for k in ids] == pytest.approx([12] * piezas, abs=1e-6)


# ------------------------------------------------------------ H118: una elipse fija sigue por la vía Rust
def test_h118_una_elipse_fija_no_pierde_la_via_rust():
    if not hasattr(nativo.disponible(), "CintaBoceto"):
        pytest.skip("sin el módulo de Rust")
    b = Boceto()
    elipse = b.agregar_elipse(b.agregar_punto(0, 0), b.agregar_punto(20, 0), 8)
    b.agregar_restriccion("coincidente", [b.agregar_punto(0, 9), elipse])
    b.agregar_restriccion("fijo", [elipse])
    assert solver._Sistema(b, {})._cinta is not None


# ------------------------------------------------------------ H125: un desfase casi 0 no crea una curva encima
@pytest.mark.parametrize("distancia", [1e-5, -1e-5])
@pytest.mark.parametrize("figura", ["circulo", "rectangulo", "elipse"])
def test_h125_un_desfase_casi_cero_se_rechaza(figura, distancia):
    b = Boceto()
    if figura == "circulo":
        curva = b.agregar_circulo(b.agregar_punto(0, 0), 10)
    elif figura == "elipse":
        curva = b.agregar_elipse(b.agregar_punto(0, 0), b.agregar_punto(20, 0), 8)
    else:
        curva = b.agregar_rectangulo((0, 0), (40, 20))[0]
    antes = len(b.curvas)
    with pytest.raises(ErrorBoceto, match="muy chico"):
        b.desfasar(curva, distancia)
    assert len(b.curvas) == antes
    assert b.desfasar(curva, 0.01)[0]        # uno chico pero real sigue saliendo


def test_h76_el_boceto_del_proyecto_avisa_la_curva_descartada():
    s = _c5_boceto()
    _c5(s, "draw_line", start_x=0, start_y=0, end_x=10, end_y=0)
    _c5(s, "draw_line", start_x=20, start_y=5, end_x=30, end_y=5)
    from omnicad.api.herramientas_boceto import op_boceto
    op = op_boceto(s, "S")
    datos = op.boceto.a_dict()
    datos["puntos"].pop(0)
    op.boceto = Boceto.desde_dict(datos)          # como al abrir el archivo
    s.doc.recalcular()
    assert any(str(r.mensaje) == f"{op.nombre}: Archivo dañado, curvas quitadas: 1. Redibujalas." for r in s.doc.resultados)


# ------------------------------------------------------------ Desfase de un objeto vectorial movido (familia de B-1680)
_MADRES = {"spline": ("draw_spline", {"points": [[10, 0], [30, 15], [50, -5], [70, 5]]}),
           "rectangulo": ("draw_rectangle", {"x1": 10, "y1": 5, "x2": 50, "y2": 25}),
           "circulo": ("draw_circle", {"radius": 8, "center_x": 5, "center_y": 5}),
           "linea": ("draw_line", {"start_x": 10, "start_y": 5, "end_x": 40, "end_y": 5})}


def _objeto_movido(madre, transformacion):
    s = _c5_boceto()
    nombre, args = _MADRES[madre]
    _c5(s, nombre, **args)
    ids = list(_c5_resuelto(s).curvas)
    _c5(s, "create_vector_object", entities=ids)
    _c5(s, "transform_sketch", entities=ids, **transformacion)
    return s, ids


def _al_medio(b, cid):
    prim = b.primitivas(cid)[0]
    t0, t1, _ = dominio(prim)
    return evaluar_primitiva(prim, (t0 + t1) / 2)[0]


@pytest.mark.parametrize("transformacion", [{"dy": 40}, {"angle": 90}, {"scale": 2}, {"mirror": "horizontal"}])
@pytest.mark.parametrize("madre", list(_MADRES))
def test_desfasar_un_objeto_movido_deja_la_copia_junto_a_la_madre(madre, transformacion):
    s, ids = _objeto_movido(madre, transformacion)
    _c5(s, "offset_sketch_curves", entity=ids[0], distance=4.5)
    b = _c5_resuelto(s)
    nuevas = [i for i in b.curvas if i not in ids]
    assert nuevas
    for n in nuevas:
        q = _al_medio(b, n)
        assert min(mas_cercano(b.primitivas(i)[0], q)[1] for i in ids) == pytest.approx(4.5, abs=0.05)
    if madre == "linea":          # sin punto de lado, una abierta va a la izquierda de su recorrido, también espejada
        (a, c), q = b.primitivas(ids[0])[0][2:4], _al_medio(b, nuevas[0])
        assert (c[0] - a[0]) * (q[1] - a[1]) - (c[1] - a[1]) * (q[0] - a[0]) > 0


def test_desfasar_un_objeto_movido_usa_el_lado_elegido_y_la_copia_lo_sigue():
    s, ids = _objeto_movido("circulo", {"dy": 40})
    _c5(s, "offset_sketch_curves", entity=ids[0], distance=3, side_x=5, side_y=45)       # adentro, donde se ve
    b = _c5_resuelto(s)
    copia, = [i for i in b.curvas if i not in ids]
    assert b.radio(copia) == pytest.approx(5)
    _c5(s, "transform_sketch", entities=ids + [copia], dy=10)          # la copia es parte del objeto
    b = _c5_resuelto(s)
    assert objetos.caja(b, [copia]) == pytest.approx((0, 50, 10, 60), abs=1e-6)


def test_desfasar_un_objeto_estirado_distinto_en_x_e_y_se_rechaza():
    b = Boceto()
    circulo = b.agregar_circulo(b.agregar_punto(0, 0), 10)
    oid = objetos.crear(b, [circulo])
    b.objetos[oid]["matriz"] = [[2, 0, 0], [0, 1, 0], [0, 0, 1]]
    objetos.invalidar(b)
    with pytest.raises(ErrorBoceto, match="Escala"):
        b.desfasar(circulo, 3)
    assert list(b.curvas) == [circulo]


# ------------------------------------------------------------ H129 y H130: quitar al empalmar o cortar no es en silencio
@pytest.mark.parametrize("comando", ["sketch_fillet", "trim_sketch_curve", "split_sketch_curve"])
def test_h129_la_api_informa_lo_que_se_quita_al_empalmar_o_cortar(comando):
    s = _c5_boceto()
    if comando == "sketch_fillet":
        linea, = _c5(s, "draw_line", start_x=10, start_y=5, end_x=50, end_y=5)["result"]["entities"]
        antes = set(_c5_resuelto(s).curvas)
        _c5(s, "draw_arc", center_x=10, center_y=25, start_x=10, start_y=5, sweep_angle=-180)
        b = _c5_resuelto(s)
        arco, = set(b.curvas) - antes
        _c5(s, "add_constraint", sketch="S", type="coincident",
            entities=[b.curvas[linea["id"]].p1, min(b.curvas[arco].extremos(), key=lambda p: b.coords(p)[1])])
        _c5(s, "add_dimension", sketch="S", type="horizontal", entities=[linea["id"]], value=40)
        r = _c5(s, comando, entity1=linea["id"], entity2=arco, radius=3)["result"]
        # P-582: el empalme con un arco ya no borra la cota de largo (como entre dos lineas)
        assert not r.get("dimensions_deleted")
        despues = _c5_resuelto(s)
        (cota,) = [c for c in despues.cotas.values() if c.tipo == "distancia_h"]
        assert despues.medir_cota(cota.tipo, cota.entidades) == pytest.approx(40, abs=1e-6)
    else:
        ids = [_c5(s, "draw_line", start_x=x0, start_y=y0, end_x=x1, end_y=y1)["result"]["entities"][0]["id"]
               for x0, y0, x1, y1 in ((1, 1, 41, 1), (1, 11, 41, 11), (21, -4, 21, 6))]
        _c5(s, "add_constraint", sketch="S", type="equal", entities=ids[:2])
        args = ({"entity": ids[0], "x": 31, "y": 1} if comando == "trim_sketch_curve"
                else {"curve": ids[0], "point": [31, 1]})
        r = _c5(s, comando, **args)["result"]
    assert r["constraints_deleted"]


@pytest.mark.parametrize("tipo", ["linea", "circulo", "arco", "elipse", "arco_elipse", "spline", "conica"])
def test_h130_toda_curva_admite_la_union_del_punto_de_corte(tipo):
    b = Boceto()
    if tipo == "linea":
        k = b.agregar_linea((0, 0), (10, 0))
    elif tipo == "circulo":
        k = b.agregar_circulo(b.agregar_punto(0, 0), 5)
    elif tipo == "arco":
        k = b.agregar_arco_centro((0, 0), (5, 0), (0, 5))
    elif tipo in ("elipse", "arco_elipse"):
        k = b.agregar_elipse(b.agregar_punto(0, 0), b.agregar_punto(9, 0), 4)
        if tipo == "arco_elipse":
            b.agregar_linea((0, -9), (0, 9))
            k = b.partir(k, (9, 0))[0]
    elif tipo == "spline":
        k = b.agregar_spline([(0, 0), (5, 5), (10, 0)])
    else:
        k = b.agregar_conica((0, 0), (10, 0), (5, 8))
    assert b.tipo_de(k) == tipo and b.agregar_restriccion("coincidente", [b.agregar_punto(1, 1), k])


def test_desfasar_un_objeto_sin_mover_y_moverlo_despues_se_lleva_la_copia():
    s = _c5_boceto()
    _c5(s, "draw_circle", radius=8, center_x=5, center_y=5)
    ids = list(_c5_resuelto(s).curvas)
    _c5(s, "create_vector_object", entities=ids)
    _c5(s, "offset_sketch_curves", entity=ids[0], distance=3)
    todas = list(_c5_resuelto(s).curvas)
    _c5(s, "transform_sketch", entities=todas, dy=40)
    b = _c5_resuelto(s)
    assert objetos.caja(b, todas[1:]) == pytest.approx((-6, 34, 16, 56), abs=1e-6)


@pytest.mark.parametrize("clave, valor", [("bloqueado", True), ("clase", "texto")])
def test_la_copia_no_entra_a_un_objeto_bloqueado_ni_de_texto(clave, valor):
    b = Boceto()
    circulo = b.agregar_circulo(b.agregar_punto(0, 0), 10)
    oid = objetos.crear(b, [circulo])
    b.objetos[oid][clave] = valor
    assert b.desfasar(circulo, 3)[0] and b.objetos[oid]["entidades"] == [circulo]
    b.objetos[oid]["matriz"] = [[1, 0, 0], [0, 1, 40], [0, 0, 1]]        # movido: suelta quedaría en otro lugar
    objetos.invalidar(b)
    with pytest.raises(ErrorBoceto, match="Desbloqueá el objeto"):
        b.desfasar(circulo, 3)


# ------------------------------------------------------------ B-1667: el contacto interior sigue con su pedazo
_B1667 = [(0, 0), (10, 10), (20, 0), (30, -10), (40, 0)]


def _quieta(b, linea, antes):
    assert resolver(b, {}).ok
    return max(math.dist(a, b.coords(p)) for a, p in zip(antes, b.curvas[linea].puntos(), strict=True))


@pytest.mark.parametrize("modo", ["ajuste", "control"])
@pytest.mark.parametrize("comando, cortes, clic", [("partir", [3], (20, 0)), ("partir", [3, 30], (20, 0)),
                                                  ("partir", [30], (10, 10)), ("recortar", [3], (0, 0))])
def test_b1667_cortar_una_spline_no_mueve_su_tangente(modo, comando, cortes, clic):
    b = Boceto()
    s = b.agregar_spline(_B1667, modo=modo)
    linea = b.agregar_linea((5, 12), (15, 12))
    b.agregar_restriccion("tangente", [linea, s])
    assert resolver(b, {}).ok
    antes = [b.coords(p) for p in b.curvas[linea].puntos()]
    for x in cortes:
        b.agregar_linea((x, -15), (x, 15))
    getattr(b, comando)(s, clic)
    assert any(r.tipo == "tangente" for r in b.restricciones.values())
    assert _quieta(b, linea, antes) < 1e-6


def test_b1667_recortar_el_tramo_del_contacto_borra_la_tangencia():
    b = Boceto()
    s = b.agregar_spline(_B1667)
    linea = b.agregar_linea((5, 12), (15, 12))
    b.agregar_restriccion("tangente", [linea, s])
    assert resolver(b, {}).ok
    antes = [b.coords(p) for p in b.curvas[linea].puntos()]
    for x in (3, 30):
        b.agregar_linea((x, -15), (x, 15))
    b.recortar(s, (10, 10))
    assert not any(r.tipo == "tangente" for r in b.restricciones.values())
    assert _quieta(b, linea, antes) < 1e-6


@pytest.mark.parametrize("comando", ["partir", "recortar"])
def test_b1667_cortar_la_linea_no_mueve_la_spline_tangente(comando):
    b = Boceto()
    s = b.agregar_spline(_B1667)
    linea = b.agregar_linea((-5, 12), (25, 12))
    b.agregar_restriccion("tangente", [linea, s])
    assert resolver(b, {}).ok
    antes = [b.coords(p) for p in b.curvas[s].puntos()]
    b.agregar_linea((0, -15), (0, 25))
    getattr(b, comando)(linea, (20, 12) if comando == "partir" else (-4, 12))
    assert any(r.tipo == "tangente" for r in b.restricciones.values())
    assert resolver(b, {}).ok
    assert max(math.dist(a, b.coords(p)) for a, p in zip(antes, b.curvas[s].puntos(), strict=True)) < 1e-6


def test_b1667_recortar_el_tramo_de_linea_del_contacto_borra_la_tangencia():
    b = Boceto()
    s = b.agregar_spline(_B1667)
    linea = b.agregar_linea((-5, 12), (25, 12))
    b.agregar_restriccion("tangente", [linea, s])
    assert resolver(b, {}).ok
    antes = [b.coords(p) for p in b.curvas[s].puntos()]
    for x in (0, 20):
        b.agregar_linea((x, -15), (x, 25))
    b.recortar(linea, (10, 12))
    assert not any(r.tipo == "tangente" for r in b.restricciones.values())
    assert resolver(b, {}).ok
    assert max(math.dist(a, b.coords(p)) for a, p in zip(antes, b.curvas[s].puntos(), strict=True)) < 1e-6


def test_b1667_partir_una_spline_pasa_la_perpendicular_al_pedazo_del_pie():
    b = Boceto()
    s = b.agregar_spline(_B1667)
    linea = b.agregar_linea((11.5, 12), (13, 17))       # normal a la spline cerca de x = 10,6, sin llegar a tocarla
    b.agregar_restriccion("perpendicular", [linea, s])
    assert resolver(b, {}).ok
    antes = [b.coords(p) for p in b.curvas[linea].puntos()]
    b.agregar_linea((3, -15), (3, 15))
    ids = b.partir(s, (30, -10))
    assert [r.entidades for r in b.restricciones.values() if r.tipo == "perpendicular"] == [[linea, ids[1]]]
    assert _quieta(b, linea, antes) < 1e-6


@pytest.mark.parametrize("comando", ["partir", "recortar"])
def test_b1667_la_curvatura_sigue_con_el_tramo_de_la_union(comando):
    b = Boceto()
    s = b.agregar_spline(_B1667)
    b.agregar_arco_centro((40, 10), b.curvas[s].puntos()[-1], (50, 10))
    arco = list(b.curvas)[-1]
    b.agregar_restriccion("curvatura", [s, arco])
    assert resolver(b, {}).ok
    for x in (10, 20):
        b.agregar_linea((x, -15), (x, 15))
    getattr(b, comando)(s, (15, 5))
    otra = next(e for r in b.restricciones.values() if r.tipo == "curvatura" for e in r.entidades if e != arco)
    assert b.extremo_comun(otra, arco) is not None


# ------------------------------------------------------------ B-1668: la spline de control con cerrada=True, cerrada
@pytest.mark.parametrize("repite", [False, True], ids=["sin repetir", "repite el primero"])
@pytest.mark.parametrize("pesos", [None, [1, 2, 1, 2]], ids=["sin pesos", "con pesos"])
def test_b1668_la_spline_de_control_cerrada_vuelve_al_primer_punto(repite, pesos):
    puntos = [(0, 0), (10, 0), (10, 10), (0, 10)]
    b = Boceto()
    s = b.agregar_spline(puntos + puntos[:repite], modo="control", cerrada=True, pesos=pesos)
    pts = b.curvas[s].pts
    assert len(pts) == 5 and (repite or pts[0] == pts[-1])     # repetido: el último polo ya está sobre el primero
    prim = b.primitivas(s)[0]
    assert math.dist(evaluar_primitiva(prim, 0)[0], evaluar_primitiva(prim, 1)[0]) < 1e-9
    assert pesos is None or prim[5] == (1, 2, 1, 2, 1)
    assert len(perfiles.detectar(b.geometria(), geo.Plano("XY"))) == 1


# ------------------------------------------------------------ B-1690: una cota de ángulo gira una línea, no las dos
def _direccion(b, linea):
    (x1, y1), (x2, y2) = (b.coords(p) for p in b.curvas[linea].puntos())
    return math.degrees(math.atan2(y2 - y1, x2 - x1))


@pytest.mark.parametrize("orden", [(0, 1), (1, 0)], ids=["vieja primero", "nueva primero"])
@pytest.mark.parametrize("vieja, nueva, esquina", [
    (((0, 0), (30, 0)), ((5, 10), (31, 25.3)), False),
    (((0, 0), (30, 0)), ((0, 0), (26, 15.3)), True),
    (((0, 0), (3, 0)), ((5, 10), (400, 250)), False),        # corta contra larga
], ids=["sueltas", "en esquina", "corta y larga"])
def test_b1690_la_cota_de_angulo_gira_solo_la_linea_nueva(vieja, nueva, esquina, orden):
    b = Boceto()
    a = b.agregar_linea(*vieja)
    n = b.agregar_linea(b.curvas[a].puntos()[0] if esquina else nueva[0], nueva[1])
    antes = [b.coords(p) for p in b.curvas[a].puntos()]
    largo = math.dist(*(b.coords(p) for p in b.curvas[n].puntos()))
    lineas = [(a, n)[i] for i in orden]
    cota = b.agregar_cota("angulo", lineas, str(b.medir_cota("angulo", lineas)))
    for grados in (45, 75, 150, 5):
        assert resolver(b, {cota: grados}).ok
        assert max(math.dist(q, b.coords(p)) for q, p in zip(antes, b.curvas[a].puntos(), strict=True)) < 1e-6
        assert b.medir_cota("angulo", lineas) == pytest.approx(grados, abs=1e-6)
        assert math.dist(*(b.coords(p) for p in b.curvas[n].puntos())) == pytest.approx(largo, abs=1e-6)


def test_b1690_con_la_nueva_atada_gira_la_vieja():
    b = Boceto()
    a = b.agregar_linea((0, 0), (30, 15))
    n = b.agregar_linea((5, 10), (35, 10))
    b.agregar_restriccion("horizontal", [n])
    cota = b.agregar_cota("angulo", [a, n], str(b.medir_cota("angulo", [a, n])))
    assert resolver(b, {cota: 45}).ok
    assert _direccion(b, n) == pytest.approx(0, abs=1e-6) and abs(_direccion(b, a)) == pytest.approx(45, abs=1e-6)


# ------------------------------------------------------------ B-1981: lo que ya cumple no se vuelve a mover
def test_b1981_resolver_no_mueve_una_parte_que_ya_cumple():
    """Un punto a 5 mm de A y de B, con AB = 10: a 2 µm de la recta las cotas ya cumplen (error 4e-7 mm). Cada
    resolución lo corría otro poco, así que Deshacer (que resuelve de nuevo lo guardado) no mostraba lo que se vio."""
    b = Boceto()
    a, c, p = b.agregar_punto(0, 0), b.agregar_punto(10, 0), b.agregar_punto(5, 2e-3)
    for fijo in (a, c):
        b.agregar_restriccion("fijo", [fijo])
    b.agregar_cota("distancia", [a, p], "5")
    b.agregar_cota("distancia", [c, p], "5")
    assert resolver(b, {k.id: 5.0 for k in b.cotas.values()}).ok
    assert b.coords(p) == (5, 2e-3)


def test_b1981_lo_que_una_coincidencia_junta_se_sigue_moviendo():
    """Las horizontales llevan los dos centros a y=1 y ahí el error ya da 0 (el arco es simétrico): igual hay que
    escribirlo y correr el arco entero, no dejar sus extremos y achicarle el radio."""
    b = Boceto()
    arco = b.curvas[b.agregar_arco_centro((0, 0), (4, 3), (-4, 3))]
    circulo = b.agregar_circulo((0, 0), 10)
    p = b.agregar_punto(20, 3)
    b.agregar_restriccion("concentrica", [arco.id, circulo])
    b.agregar_restriccion("horizontal", [arco.centro, p])
    b.agregar_restriccion("horizontal", [b.curvas[circulo].centro, p])
    assert resolver(b, {}).ok
    assert b.coords(arco.centro) == pytest.approx((0, 1), abs=1e-6)
    assert [math.dist(b.coords(arco.centro), b.coords(q)) for q in arco.extremos()] == pytest.approx([5, 5], abs=1e-6)


# ------------------------------------------------------------ B-2005: la manija también en la copia punto a punto
_COPIAS = {"simetria": lambda b, s, eje: b.simetria([s], eje),
           "rectangular": lambda b, s, eje: b.patron_rectangular([s], 3, 90.0),
           "circular": lambda b, s, eje: b.patron_circular([s], (0, -40), 3, 180.0)}


def _spline_y_copia(comando, manija_antes=False, puntos=((0, 10), (10, 20), (20, 12))):
    b = Boceto()
    s = b.agregar_spline(list(puntos))
    eje = b.agregar_linea((-5, 0), (30, 0))
    if manija_antes:
        b.activar_manija(s, b.curvas[s].pts[1], angulo=30, largo=5)
    copias = [k for k in _COPIAS[comando](b, s, eje) if b.curvas[k].tipo == "spline"]
    return b, s, copias, eje


def _misma_forma(b, comando, s, copias, eje):
    """Cada copia sigue siendo el espejo, la traslación o el giro de `s`, medido sobre la curva. Con otro giro (o un eje
    inclinado) la curva difiere aunque las manijas sean espejo: `escala_manija` usa la caja alineada a X e Y (B-463)."""
    from omnicad.restricciones.boceto_geometria import dominio, evaluar_primitiva
    for n, c in enumerate(copias, 1):
        prim, otra = b.primitivas(s)[0], b.primitivas(c)[0]
        t0, t1, _ = dominio(prim)
        u0, u1, _ = dominio(otra)
        for i in range(11):
            x, y = evaluar_primitiva(prim, t0 + (t1 - t0) * i / 10)[0]
            if comando == "simetria":
                ya = b.coords(b.curvas[eje].p1)[1]
                esperado = (x, 2 * ya - y)
            elif comando == "rectangular":
                esperado = (x + 45 * n, y)
            else:
                a = math.radians(90 * n)     # paso de 90°: ver la nota de `_misma_forma`
                esperado = (x * math.cos(a) - (y + 40) * math.sin(a), x * math.sin(a) + (y + 40) * math.cos(a) - 40)
            assert evaluar_primitiva(otra, u0 + (u1 - u0) * i / 10)[0] == pytest.approx(esperado, abs=1e-3)


def _arrastrar_punta(b, s, dx=3.0, dy=4.0):
    """El mismo camino que el editor: eventos de arrastre con `previo` y al soltar se resuelve todo."""
    r, ref = resolver(b, {}), solver.foto(b)
    punta = b.curvas[s].manijas[0][1]
    x, y = b.coords(punta)
    for i in range(1, 6):
        b.puntos[punta].x, b.puntos[punta].y = x + dx * i / 5, y + dy * i / 5
        r = resolver(b, {}, arrastrado=punta, previo=r, referencia=ref)
    assert r.ok and resolver(b, {}).ok
    assert b.coords(punta) == pytest.approx((x + dx, y + dy), abs=0.05)


@pytest.mark.parametrize("comando", _COPIAS)
@pytest.mark.parametrize("en_la_copia", [False, True], ids=["en el original", "en la copia"])
def test_b2005_la_manija_hace_lo_mismo_en_todas(comando, en_la_copia):
    b, s, copias, eje = _spline_y_copia(comando)
    donde = copias[-1] if en_la_copia else s
    todas = [s, *copias]
    punto = b.curvas[donde].pts[1]
    b.activar_manija(donde, punto)
    assert [len(b.curvas[k].manijas) for k in todas] == [1] * len(todas)
    assert all(b._lineas_auxiliares(b.curvas[k]) for k in todas)
    assert resolver(b, {}).ok
    _misma_forma(b, comando, s, copias, eje)
    b.editar_manija(donde, punto, angulo=70, largo=6)
    assert resolver(b, {}).ok
    _misma_forma(b, comando, s, copias, eje)
    ajuste = {p: b.coords(p) for k in todas for p in b.curvas[k].pts}
    _arrastrar_punta(b, donde)
    assert all(b.coords(p) == pytest.approx(q, abs=1e-6) for p, q in ajuste.items())   # las curvas y el eje, quietos
    _misma_forma(b, comando, s, copias, eje)
    b.desactivar_manija(donde, punto)
    assert not any(b.curvas[k].manijas for k in todas)
    assert set(b.puntos) == {p for c in b.curvas.values() for p in c.puntos()}
    assert all(set(r.entidades) <= set(b.puntos) | set(b.curvas) for r in b.restricciones.values())


@pytest.mark.parametrize("comando", _COPIAS)
def test_b2005_copiar_una_spline_con_manija_copia_la_linea_y_borrarla_quita_todas(comando):
    b, s, copias, eje = _spline_y_copia(comando, manija_antes=True)
    lineas = [b._lineas_auxiliares(b.curvas[k]) for k in (s, *copias)]
    assert [len(x) for x in lineas] == [1] * (1 + len(copias))
    _arrastrar_punta(b, copias[0])
    _misma_forma(b, comando, s, copias, eje)
    b.eliminar(lineas[-1][0])                               # Supr sobre la línea de la manija de la copia
    assert not any(b.curvas[k].manijas for k in (s, *copias))
    assert set(b.puntos) == {p for c in b.curvas.values() for p in c.puntos()}


@pytest.mark.parametrize("comando", ["rectangular", "circular"])
def test_b2005_editar_el_patron_conserva_la_manija_puesta_despues(comando):
    b, s, copias, eje = _spline_y_copia(comando)
    b.activar_manija(s, b.curvas[s].pts[1], angulo=80, largo=6)
    linea = b._lineas_auxiliares(b.curvas[copias[0]])
    assert linea
    b.editar_patron(b.patrones[0]["id"], **({"distancia1": 120.0} if comando == "rectangular" else {"angulo_total": 60.0}))
    assert resolver(b, {}).ok
    assert [len(b.curvas[k].manijas) for k in (s, *copias)] == [1, 1, 1]
    assert b._lineas_auxiliares(b.curvas[copias[0]]) == linea
    _arrastrar_punta(b, s)
    tangentes = [math.atan2(*(np.subtract(b.coords(m[1]), b.coords(m[0]))[::-1])) for k in (s, *copias)
                 for m in b.curvas[k].manijas]
    paso = math.radians(30) if comando == "circular" else 0.0
    assert [t - tangentes[0] for t in tangentes] == pytest.approx([0, paso, 2 * paso], abs=1e-6)


def test_b2005_extremo_compartido_sobre_el_eje():
    b, s, copias, eje = _spline_y_copia("simetria", puntos=((0, 0), (10, 20), (20, 12)))
    punto = b.curvas[s].pts[0]
    assert b.curvas[copias[0]].pts[0] == punto
    b.activar_manija(s, punto, angulo=60, largo=5)
    assert len(b.curvas[s].manijas) == 2 - 1 and len(b.curvas[copias[0]].manijas) == 1
    assert resolver(b, {}).ok
    _misma_forma(b, "simetria", s, copias, eje)


def test_b2005_con_simetria_entre_splines_el_arrastre_no_corre_el_eje():
    b, eje, a, c = _splines_simetricas()
    b.activar_manija(a, b.curvas[a].pts[1])
    antes = [b.coords(p) for k in (a, c) for p in b.curvas[k].pts] + [b.coords(p) for p in b.curvas[eje].puntos()]
    _arrastrar_punta(b, a)
    assert [b.coords(p) for k in (a, c) for p in b.curvas[k].pts] + [b.coords(p) for p in b.curvas[eje].puntos()] \
        == [pytest.approx(q, abs=1e-6) for q in antes]
    _es_espejo(b, a, c)


def test_b2005_cortar_la_copia_no_le_quita_la_manija_al_original():
    b, s, copias, _eje = _spline_y_copia("rectangular")
    b.activar_manija(s, b.curvas[s].pts[1])
    b.agregar_linea((105, -30), (105, 40))
    b.recortar(copias[-1], (108, 19))
    assert len(b.curvas[s].manijas) == len(b.curvas[copias[0]].manijas) == 1


def test_b2005_si_una_copia_no_admite_manija_lo_dice_y_no_toca_nada():
    b, s, copias, _eje = _spline_y_copia("rectangular")
    b.curvas[copias[-1]].modo = "control"
    antes = b.a_dict()
    with pytest.raises(ErrorBoceto, match="de ajuste abiertas"):
        b.activar_manija(s, b.curvas[s].pts[1])
    assert b.a_dict() == antes


def test_b2005_puntos_atados_al_reves_lo_dice_y_no_toca_nada():
    b, eje, a, c = _splines_simetricas(invertida=True, con_restriccion=False)
    for p, q in zip(b.curvas[a].pts, b.curvas[c].pts[::-1], strict=True):
        b.agregar_restriccion("simetrica", [p, q, eje])
    antes = b.a_dict()
    with pytest.raises(ErrorBoceto, match="sentidos opuestos"):
        b.activar_manija(a, b.curvas[a].pts[1])
    assert b.a_dict() == antes


def test_b2005_punta_compartida_de_un_archivo_anterior_se_separa_al_editar():
    """Antes, Simetría compartía la punta que caía sobre el eje: editar movía las dos sin espejar."""
    b, s, copias, eje = _spline_y_copia("simetria", puntos=((0, 0), (10, 20), (20, 12)))
    punto = b.curvas[s].pts[0]
    b.activar_manija(s, punto, angulo=0, largo=5)
    copia = b.curvas[copias[0]]
    sobra = copia.manijas[0][1]
    copia.manijas[0][1] = b.curvas[s].manijas[0][1]
    for k in [k for k, r in b.restricciones.items() if sobra in r.entidades]:
        del b.restricciones[k]
    b.eliminar(sobra)
    b.editar_manija(s, punto, angulo=60, largo=5)
    assert resolver(b, {}).ok
    assert b.coords(b.curvas[s].manijas[0][1]) == pytest.approx((2.5, 5 * math.sin(math.radians(60))), abs=1e-6)
    _misma_forma(b, "simetria", s, copias, eje)


# ------------------------------------------------------------ B-2003: citar la referencia de otra medida de la misma parte
def _rectangulo_que_se_cita(expresion, otro=None, unir=None):
    """Rectángulo de 40 × 20 con el alto en referencia (`d2`) y el ancho `d1 = expresion`; `otro` suma un segundo
    rectángulo de 30 × 15 y entonces `d2` es SU alto."""
    b = Boceto()
    lados = medido = b.agregar_rectangulo((0, 0), (40, 20))
    if otro:
        medido = b.agregar_rectangulo((60, 0), (90, 15))
    if unir:
        b.agregar_restriccion(unir, [lados[0], medido[0]])
    d2 = b.agregar_cota("distancia", [medido[1]], "0", referencia=True)
    d1 = b.agregar_cota("distancia", [lados[0]], expresion)
    b.cotas[d2].nombre, b.cotas[d1].nombre = "d2", "d1"
    valor = b.medir(b.cotas[d2])
    assert resolver(b, {d1: eval(expresion, {"d2": valor})}).ok
    return b, lados[0], medido


def _terminar(b):
    doc = Documento()
    op = OpBoceto(doc.nuevo_id(), "Boceto1", boceto=b)
    resultado = doc.agregar(op)
    assert resultado.estado == "ok", resultado.mensaje
    return doc, op


@pytest.mark.parametrize("expresion, otro, unir, ancho", [
    ("d2", False, None, 20.0),
    ("d2 / 2", False, None, 10.0),
    ("d2 * 3", False, None, 60.0),
    ("d2", True, None, 15.0),
    ("d2", True, "colineal", 15.0),          # la restricción junta las dos figuras sin atar las medidas
    ("d2", True, "igual", 15.0),             # los dos anchos iguales: el alto del otro sigue libre
])
def test_b2003_el_ancho_puede_citar_la_referencia_del_alto(expresion, otro, unir, ancho):
    b, base, _ = _rectangulo_que_se_cita(expresion, otro, unir)
    doc, op = _terminar(b)
    k = {c.nombre: c for c in op.boceto.cotas.values()}
    assert op.boceto.medir(k["d1"]) == pytest.approx(ancho, abs=1e-6)
    assert k["d1"].expresion == expresion and k["d2"].referencia
    assert doc.parametros.valores()["d2"] == pytest.approx(op.boceto.medir(k["d2"]), abs=1e-6)


@pytest.mark.parametrize("al_reves", [False, True])
def test_b2003_dos_referencias_cruzadas_no_dependen_del_orden(al_reves):
    """Ancho A = alto B (ref d2) y ancho B = ancho A medido arriba (ref d3): no hay ciclo, en cualquier orden."""
    b = Boceto()
    a, o = b.agregar_rectangulo((0, 0), (40, 20)), b.agregar_rectangulo((60, 0), (90, 15))
    b.agregar_restriccion("colineal", [a[0], o[0]])
    refs = [("d2", o[1]), ("d3", a[2])]
    for nombre, linea in refs[::-1] if al_reves else refs:
        b.cotas[b.agregar_cota("distancia", [linea], "0", referencia=True)].nombre = nombre
    for nombre, linea, expresion in (("d1", a[0], "d2"), ("d4", o[0], "d3")):
        b.cotas[b.agregar_cota("distancia", [linea], expresion)].nombre = nombre
    assert resolver(b, {i: 15.0 for i, c in b.cotas.items() if not c.referencia}).ok   # como lo deja el editor
    doc, op = _terminar(b)
    k = {c.nombre: c for c in op.boceto.cotas.values()}
    assert [op.boceto.medir(k[n]) for n in ("d1", "d2", "d3", "d4")] == pytest.approx([15.0] * 4, abs=1e-6)


@pytest.mark.parametrize("caso", ["su propio ancho", "lados iguales", "ancho igual al alto del otro"])
def test_b2003_lo_circular_se_sigue_rechazando(caso):
    b = Boceto()
    lados = b.agregar_rectangulo((0, 0), (40, 20))
    medida, citante = lados[1], lados[0]
    if caso == "su propio ancho":
        medida, citante = lados[0], lados[2]
    elif caso == "lados iguales":
        b.agregar_restriccion("igual", [lados[0], lados[1]])
    else:
        otro = b.agregar_rectangulo((60, 0), (90, 15))
        medida = otro[1]
        b.agregar_restriccion("igual", [lados[0], otro[1]])
    d2 = b.agregar_cota("distancia", [medida], "0", referencia=True)
    d1 = b.agregar_cota("distancia", [citante], "d2")
    b.cotas[d2].nombre, b.cotas[d1].nombre = "d2", "d1"
    with pytest.raises(ErrorExpresion, match="Referencia circular en el parámetro 'd2'"):
        Documento().agregar(OpBoceto("o1", "Boceto1", boceto=b))


def test_b2003_dos_parametros_que_se_citan_avisan_y_no_revientan():
    """Un archivo dañado con a = b y b = a: la tabla lo rechaza antes de mirar qué cota cita una referencia."""
    doc = Documento()
    for nombre, expresion in (("a", "b"), ("b", "a")):
        doc.parametros._params[nombre] = Parametro(nombre, expresion)
    b = Boceto()
    lados = b.agregar_rectangulo((0, 0), (40, 20))
    b.cotas[b.agregar_cota("distancia", [lados[1]], "0", referencia=True)].nombre = "d2"
    b.cotas[b.agregar_cota("distancia", [lados[0]], "a")].nombre = "d1"
    with pytest.raises(ErrorExpresion, match="Referencia circular en el parámetro"):
        doc.agregar(OpBoceto("o1", "Boceto1", boceto=b))


# ------------------------------------------------------------ B-1979: el ángulo en Boceto 3D gira la línea nueva
def _puntos3d(b, linea):
    g = boceto3d.datos(b)
    return np.array([g["puntos"][p] for p in g["curvas"][linea]["puntos"]], float)


def _largo3d(b, linea):
    return float(np.linalg.norm(np.diff(_puntos3d(b, linea), axis=0)))


def _angulo3d(b, a, c):
    u, w = (np.diff(_puntos3d(b, k), axis=0)[0] for k in (a, c))
    return math.degrees(math.atan2(np.linalg.norm(np.cross(u, w)), u @ w))


@pytest.mark.parametrize("orden", [(0, 1), (1, 0)])
@pytest.mark.parametrize("vieja, nueva", [
    (((0, 0, 0), (30, 0, 0)), ((5, 10, 0), (30.857, 25.213, 0))),     # sueltas, a 30,47°
    (((0, 0, 0), (30, 0, 0)), ((0, 0, 0), (20, 12, 0))),              # en esquina (el mismo punto)
    (((0, 0, 0), (3, 0, 0)), ((5, 10, 7), (400, 250, -30))),          # corta contra larga, fuera del plano
], ids=["sueltas", "en esquina", "corta y larga"])
def test_b1979_la_cota_de_angulo_3d_gira_solo_la_linea_nueva(vieja, nueva, orden):
    b = Boceto()
    a, n = boceto3d.agregar_linea(b, *vieja), boceto3d.agregar_linea(b, *nueva)
    antes, largo = _puntos3d(b, a), _largo3d(b, n)
    cota = boceto3d.agregar_cota(b, [(a, n)[i] for i in orden], "45", tipo="angulo")
    for grados in (45, 75, 150, 5):
        assert boceto3d.resolver(b, {cota: grados}).ok
        assert np.abs(_puntos3d(b, a) - antes).max() < 1e-6
        assert _angulo3d(b, a, n) == pytest.approx(grados, abs=1e-4)
        assert _largo3d(b, n) == pytest.approx(largo, abs=1e-6)


def test_b1979_dos_lineas_unidas_por_una_coincidencia_giran_sin_estirarse():
    b = Boceto()
    a, n = boceto3d.agregar_linea(b, (0, 0, 0), (30, 0, 0)), boceto3d.agregar_linea(b, (1, 1, 0), (20, 15, 0))
    g = boceto3d.datos(b)
    boceto3d.agregar_restriccion(b, "coincidente", [g["curvas"][n]["puntos"][0], g["curvas"][a]["puntos"][1]])
    cota = boceto3d.agregar_cota(b, [a, n], "90", tipo="angulo")
    antes, largo = _puntos3d(b, a), _largo3d(b, n)
    assert boceto3d.resolver(b, {cota: 90}).ok
    assert np.abs(_puntos3d(b, a) - antes).max() < 1e-6 and _largo3d(b, n) == pytest.approx(largo, abs=1e-6)


@pytest.mark.parametrize("grados", [30, 90, 150])
def test_b1979_una_cadena_conserva_los_largos(grados):
    b = Boceto()
    lineas = [boceto3d.agregar_linea(b, p, q) for p, q in
              (((0, 0, 0), (30, 0, 0)), ((30, 0, 0), (45, 20, 0)), ((45, 20, 0), (80, 20, 0)))]
    cota = boceto3d.agregar_cota(b, lineas[:2], "60", tipo="angulo")
    antes = [_largo3d(b, k) for k in lineas]
    assert boceto3d.resolver(b, {cota: grados}).ok
    assert [_largo3d(b, k) for k in lineas] == pytest.approx(antes, abs=1e-5)
    # B-2380: seguidas, la cota mide la esquina; `_angulo3d` mide entre los sentidos de dibujo, que es su suplemento
    assert _angulo3d(b, *lineas[:2]) == pytest.approx(180 - grados, abs=1e-4)


def test_b1979_con_la_nueva_atada_gira_la_vieja_sin_estirarse():
    b = Boceto()
    a, n = boceto3d.agregar_linea(b, (0, 0, 0), (30, 15, 0)), boceto3d.agregar_linea(b, (5, 10, 0), (35, 10, 0))
    boceto3d.agregar_restriccion(b, "eje", [n], eje="x")
    cota = boceto3d.agregar_cota(b, [a, n], "45", tipo="angulo")
    largo = _largo3d(b, a)
    assert boceto3d.resolver(b, {cota: 45}).ok
    assert np.abs(np.diff(_puntos3d(b, n), axis=0)[0][1:]).max() < 1e-6
    assert _largo3d(b, a) == pytest.approx(largo, abs=1e-5) and _angulo3d(b, a, n) == pytest.approx(45, abs=1e-4)


def test_b1979_el_largo_que_pide_una_cota_manda():
    b = Boceto()
    a, n = boceto3d.agregar_linea(b, (0, 0, 0), (30, 0, 0)), boceto3d.agregar_linea(b, (5, 10, 0), (25, 22, 0))
    cota = boceto3d.agregar_cota(b, [a, n], "90", tipo="angulo")
    largo = boceto3d.agregar_cota(b, [n], "50")
    assert boceto3d.resolver(b, {cota: 90, largo: 50.0}).ok
    assert _largo3d(b, n) == pytest.approx(50, abs=1e-6) and _largo3d(b, a) == pytest.approx(30, abs=1e-5)


def test_b1979_dos_lineas_encimadas_dan_conflicto_sin_reventar():
    b = Boceto()
    a, n = boceto3d.agregar_linea(b, (0, 0, 0), (30, 0, 0)), boceto3d.agregar_linea(b, (30, 0, 0), (0, 0, 0))
    cota = boceto3d.agregar_cota(b, [a, n], "45", tipo="angulo")
    assert not boceto3d.resolver(b, {cota: 45}).ok


# ------------------------------------------------------------ B-2033: el círculo con una referencia se rechaza al cerrarlo
def _ancho_citado(v, guardado):
    """Dos rectángulos de ancho 30: `d4` mide el del segundo y el ancho del primero es `d1 = d4`. Con `guardado`, el
    boceto ya está en el documento y se vuelve a abrir."""
    def dos(b):
        b.agregar_rectangulo((0, 0), (30, 20))
        b.agregar_rectangulo((60, 0), (90, 15))
    lz = rep._boceto(v, preparar=dos)
    a, o = [list(lz.b.curvas)[i:i + 4] for i in (0, 4)]
    lz.b.cotas[lz.b.agregar_cota("distancia", [o[0]], "0", referencia=True)].nombre = "d4"
    lz.b.cotas[lz.b.agregar_cota("distancia", [a[0]], "d4")].nombre = "d1"
    lz.resolver()
    if guardado:
        assert v.modo_boceto.terminar()
        v.editar_operacion(next(op.id for op in v.doc.operaciones if isinstance(op, OpBoceto)))
        lz = v.modo_boceto.lienzo
        lz.encuadrar()
    return lz, a, o


def _igualar(v, lz, una, otra):
    v.modo_boceto.acciones["sk_r_igual"].trigger()
    for linea in (una, otra):
        p, q = lz.b._extremos_linea(linea)
        rep._clic(lz, (p[0] + q[0]) / 2, (p[1] + q[1]) / 2)


@pytest.mark.parametrize("guardado", [False, True], ids=["boceto nuevo", "boceto guardado"])
def test_b2033_la_restriccion_que_cierra_un_circulo_se_rechaza_al_agregarla(ventana, guardado):
    lz, a, o = _ancho_citado(ventana, guardado)
    antes, pasos, mensajes = lz.b.a_dict(), len(lz.historial), []
    lz.mensaje.connect(mensajes.append)
    _igualar(ventana, lz, a[0], o[0])
    assert lz.b.a_dict() == antes and len(lz.historial) == pasos
    assert "Referencia circular: no se cambió nada." in mensajes
    assert ventana.modo_boceto.terminar()


@pytest.mark.parametrize("guardado", [False, True], ids=["boceto nuevo", "boceto guardado"])
def test_b2033_la_que_no_cierra_un_circulo_se_agrega(ventana, guardado):
    lz, a, o = _ancho_citado(ventana, guardado)
    restricciones = len(lz.b.restricciones)
    _igualar(ventana, lz, a[1], o[1])                  # los altos: `d4` mide un ancho
    assert len(lz.b.restricciones) == restricciones + 1
    assert ventana.modo_boceto.terminar()


def test_b2033_la_cota_tecleada_que_cierra_un_circulo_tampoco_entra(ventana):
    lz, a, o = _ancho_citado(ventana, False)
    d1 = next(i for i, c in lz.b.cotas.items() if c.nombre == "d1")
    rep.base._editar(lz, d1, "30")
    _igualar(ventana, lz, a[0], o[0])                  # ahora `d4` lo manda `d1`
    antes = lz.b.a_dict()
    rep.base._editar(lz, d1, "d4")
    assert lz.b.a_dict() == antes
    assert ventana.modo_boceto.terminar()


# ------------------------------------------------------------ B-2049: el ancho de un rectángulo de 3 puntos no mueve el alto
def _rect3p(grados, derecha=None):
    """Rectángulo de 3 puntos de 40×20 girado `grados`; `derecha` es la H/V que el editor pone en el primer lado."""
    t = math.radians(grados)
    u, n = (math.cos(t), math.sin(t)), (-math.sin(t), math.cos(t))
    b = Boceto()
    ls = agregar_rectangulo_3p(b, (3, 7), (3 + 40 * u[0], 7 + 40 * u[1]), (3 + 20 * n[0], 7 + 20 * n[1]))
    if derecha:
        b.agregar_restriccion(derecha, [ls[0]])
    return b, ls


def _resolver_cotas(b):
    r = resolver(b, {i: float(c.expresion) for i, c in b.cotas.items() if not c.referencia})
    assert r.ok, r.mensaje


def _vector(b, linea):
    (x1, y1), (x2, y2) = (b.coords(p) for p in b.curvas[linea].puntos())
    return x2 - x1, y2 - y1


def _comprobar(b, ls, grados, ancho, alto):
    """Los cuatro lados con su largo y la dirección de antes (ni un corrimiento en el alto ni un giro)."""
    for i, linea in enumerate(ls):
        t = math.radians(grados + 90 * i)
        largo = ancho if i % 2 == 0 else alto
        assert _vector(b, linea) == pytest.approx((largo * math.cos(t), largo * math.sin(t)), abs=1e-6)


@pytest.mark.parametrize("grados,derecha", [(0, None), (30, None), (137, None), (0, "horizontal"), (90, "vertical")])
@pytest.mark.parametrize("lado", range(4))
def test_b2049_cada_cota_cambia_solo_su_medida(grados, derecha, lado):
    b, ls = _rect3p(grados, derecha)
    cota = b.agregar_cota("distancia", [ls[lado]], "40" if lado % 2 == 0 else "20")
    _resolver_cotas(b)
    viejo = min(b.curvas[ls[lado]].puntos())
    donde = b.coords(viejo)
    b.cotas[cota].expresion = "30"
    _resolver_cotas(b)
    _comprobar(b, ls, grados, *((30, 20) if lado % 2 == 0 else (40, 30)))
    assert b.coords(viejo) == pytest.approx(donde, abs=1e-3)       # B-413: el punto más viejo de la cota se queda


@pytest.mark.parametrize("esquina", range(4))
@pytest.mark.parametrize("lado,ancho,alto", [(0, 30, 20), (1, 40, 10)])
def test_b2049_con_una_esquina_fija(esquina, lado, ancho, alto):
    b, ls = _rect3p(0)
    b.agregar_restriccion("fijo", [b.curvas[ls[esquina]].p1])
    cota = b.agregar_cota("distancia", [ls[lado]], "40" if lado == 0 else "20")
    _resolver_cotas(b)
    b.cotas[cota].expresion = str(ancho if lado == 0 else alto)
    _resolver_cotas(b)
    _comprobar(b, ls, 0, ancho, alto)


@pytest.mark.parametrize("nuevo_ancho,nuevo_alto", [(400, 2), (0.5, 300), (30, 10)])
def test_b2049_ancho_y_alto_a_la_vez_no_giran(nuevo_ancho, nuevo_alto):
    b, ls = _rect3p(20)
    ancho, alto = b.agregar_cota("distancia", [ls[0]], "40"), b.agregar_cota("distancia", [ls[1]], "20")
    _resolver_cotas(b)
    b.cotas[ancho].expresion, b.cotas[alto].expresion = str(nuevo_ancho), str(nuevo_alto)
    _resolver_cotas(b)
    _comprobar(b, ls, 20, nuevo_ancho, nuevo_alto)


@pytest.mark.parametrize("tipo,lado,ancho,alto", [("distancia", 0, 30, 20), ("distancia_h", 0, 30, 20),
                                                   ("distancia_v", 1, 40, 15)])
def test_b2049_cota_entre_dos_puntos(tipo, lado, ancho, alto):
    b, ls = _rect3p(0)
    cota = b.agregar_cota(tipo, b.curvas[ls[lado]].puntos(), "40" if lado == 0 else "20")
    _resolver_cotas(b)
    b.cotas[cota].expresion = str(ancho if lado == 0 else alto)
    _resolver_cotas(b)
    _comprobar(b, ls, 0, ancho, alto)


@pytest.mark.parametrize("que", ["agujero", "punto_sobre_el_lado", "punto_medio", "linea_interna"])
def test_b2049_lo_apoyado_en_el_rectangulo_no_cambia_el_alto(que):
    b, ls = _rect3p(0)
    if que == "agujero":                    # acotado contra el borde que se mueve y el de abajo
        centro = b.curvas[b.agregar_circulo((33, 13), 3)].centro
        for linea in (ls[1], ls[0]):
            b.agregar_cota("distancia", [centro, linea], repr(b.medir_cota("distancia", [centro, linea])))
    elif que == "punto_sobre_el_lado":
        b.agregar_restriccion("coincidente", [b.agregar_punto(43, 15), ls[1]])
    elif que == "punto_medio":              # del lado de arriba: se corre la mitad
        b.agregar_restriccion("punto_medio", [b.agregar_punto(23, 27), ls[2]])
    else:
        abajo, arriba = b.agregar_punto(18, 7), b.agregar_punto(18, 27)
        interna = b.agregar_linea(abajo, arriba)
        for r, e in (("coincidente", [abajo, ls[0]]), ("coincidente", [arriba, ls[2]]), ("paralela", [interna, ls[1]])):
            b.agregar_restriccion(r, e)
    cota = b.agregar_cota("distancia", [ls[0]], "40")
    _resolver_cotas(b)
    b.cotas[cota].expresion = "30"
    _resolver_cotas(b)
    _comprobar(b, ls, 0, 30, 20)


@pytest.mark.parametrize("operacion", ["empalme", "chaflan"])
@pytest.mark.parametrize("lado", range(4))
def test_b2049_con_la_esquina_redondeada_o_achaflanada(operacion, lado):
    b, ls = _rect3p(15)
    getattr(b, operacion)(ls[0], ls[1], 4)

    def medidas():
        return [math.hypot(*_vector(b, linea)) for linea in ls]
    antes = medidas()
    cota = b.agregar_cota("distancia", [ls[lado]], repr(antes[lado]))
    _resolver_cotas(b)
    b.cotas[cota].expresion = repr(antes[lado] - 6)
    _resolver_cotas(b)
    esperadas = [largo - 6 if i % 2 == lado % 2 else largo for i, largo in enumerate(antes)]
    assert medidas() == pytest.approx(esperadas, abs=1e-6)


def test_b2049_en_un_boceto_guardado():
    b, ls = _rect3p(30)
    cota = b.agregar_cota("distancia", [ls[0]], "40")
    _resolver_cotas(b)
    b = Boceto.desde_dict(b.a_dict())
    b.cotas[cota].expresion = "30"
    _resolver_cotas(b)
    _comprobar(b, ls, 30, 30, 20)


def test_b2049_no_cambia_el_tamano_del_chaflan():
    """La cota del chaflán corre el corte, no un lado: queda como antes de B-2049 (ver la fila del informe)."""
    b, ls = _rect3p(0)
    b.chaflan(ls[0], ls[1], 3)
    sis = solver._Sistema(b, {i: 5.0 for i in b.cotas})
    solver._acomodar_cotas(sis, sis.x0.copy())
    assert b.cotas and not sis.medidas


def test_b2049_el_cuadrado_con_igual_sigue_cuadrado():
    b, ls = _rect3p(20)
    b.agregar_restriccion("igual", [ls[0], ls[1]])
    cota = b.agregar_cota("distancia", [ls[0]], "20")
    _resolver_cotas(b)
    b.cotas[cota].expresion = "30"
    _resolver_cotas(b)
    assert [math.hypot(*_vector(b, linea)) for linea in ls] == pytest.approx([30] * 4, abs=1e-6)


@pytest.mark.parametrize("angulo_nuevo", [None, 55])
def test_b2049_con_una_cota_de_angulo(angulo_nuevo):
    """Sin cambiar el ángulo, el alto caía a 0,50 mm; cambiando los dos, sigue mandando el giro de H6."""
    b, ls = _rect3p(20)
    base = b.agregar_linea((0, -10), (50, -10))
    b.agregar_restriccion("fijo", [base])
    angulo = b.agregar_cota("angulo", [base, ls[0]], repr(b.medir_cota("angulo", [base, ls[0]])))
    ancho = b.agregar_cota("distancia", [ls[0]], "40")
    _resolver_cotas(b)
    b.cotas[ancho].expresion = "30"
    if angulo_nuevo:
        b.cotas[angulo].expresion = str(angulo_nuevo)
    _resolver_cotas(b)
    _comprobar(b, ls, angulo_nuevo or 20, 30, 20)


@pytest.mark.parametrize("lado,ancho,alto", [(0, 30, 20), (1, 40, 10)])
def test_b2049_con_un_desfase(lado, ancho, alto):
    b, ls = _rect3p(20)
    b.desfase(ls[0], 3)
    cota = b.agregar_cota("distancia", [ls[lado]], "40" if lado == 0 else "20")
    _resolver_cotas(b)
    b.cotas[cota].expresion = str(ancho if lado == 0 else alto)
    _resolver_cotas(b)
    _comprobar(b, ls, 20, ancho, alto)
    copias = [i for i, c in b.curvas.items() if isinstance(c, Linea) and i not in ls]
    assert sorted(math.hypot(*_vector(b, i)) for i in copias) == pytest.approx(sorted([ancho + 6, alto + 6] * 2), abs=1e-6)


@pytest.mark.parametrize("grados", [0, 30])
def test_b2049_el_ancho_cita_la_referencia_del_alto(grados):
    """Con el alto quieto ya no es circular (antes: «Referencia circular en el parámetro 'd2'»)."""
    b, ls = _rect3p(grados)
    d2 = b.agregar_cota("distancia", [ls[1]], "0", referencia=True)
    d1 = b.agregar_cota("distancia", [ls[0]], "d2 * 1.5")
    b.cotas[d2].nombre, b.cotas[d1].nombre = "d2", "d1"
    assert resolver(b, {d1: 30.0}).ok            # como lo deja el editor antes de Terminar
    doc, op = _terminar(b)
    k = {c.nombre: c for c in op.boceto.cotas.values()}
    assert [op.boceto.medir(k[n]) for n in ("d1", "d2")] == pytest.approx([30, 20], abs=1e-6)


# ------------------------------------------------------------ B-2097: el tamaño de un chaflán o empalme corre solo el corte
def _corte_en_rect(forma, grados, acotado, operacion, esquinas, **opciones):
    """Rectángulo de 40×20 con chaflán o empalme de 3 en `esquinas`: (boceto, lados, último corte, sus cotas)."""
    t = math.radians(grados)
    u, n = (math.cos(t), math.sin(t)), (-math.sin(t), math.cos(t))
    o = (0, 0) if forma.endswith("origen") else (3, 7)
    b = Boceto()
    if forma.startswith("comun"):
        ls = b.agregar_rectangulo(o, (o[0] + 40, o[1] + 20))
    else:
        ls = agregar_rectangulo_3p(b, o, (o[0] + 40 * u[0], o[1] + 40 * u[1]), (o[0] + 20 * n[0], o[1] + 20 * n[1]))
    if forma.endswith("origen"):
        b.agregar_restriccion("fijo", [b.curvas[ls[0]].p1])
    if acotado == "antes":              # al cortar, pasan a medirse desde el vértice virtual
        for i, medida in ((0, "40"), (1, "20")):
            b.agregar_cota("distancia", [ls[i]], medida)
    corte, cotas = None, []
    for e in esquinas:
        antes = set(b.cotas)
        corte = getattr(b, operacion)(ls[e], ls[(e + 1) % 4], 3, **opciones)
        cotas = [c for c in b.cotas if c not in antes]
    if acotado == "despues":
        for par in ([ls[1], ls[3]], [ls[0], ls[2]]):
            b.agregar_cota("distancia", par, repr(b.medir_cota("distancia", par)))
    _resolver_cotas(b)
    return b, ls, corte, cotas


def _solo_se_corre_el_corte(b, ls, corte, cambios, idas=(5, 3)):
    """Cambia `cambios` a cada valor de `idas`: fuera de las puntas del corte (y su centro) nada se mueve, y las puntas
    quedan sobre la recta de su lado; al volver a 3 todo queda como al principio."""
    antes = {p: b.coords(p) for p in b.puntos}
    moviles = set(b.curvas[corte].puntos())
    rectas = [(linea, *(antes[p] for p in b.curvas[linea].puntos())) for linea in ls
              if moviles & set(b.curvas[linea].puntos())]
    for valor in idas:
        for c in cambios:
            b.cotas[c].expresion = str(valor)
        _resolver_cotas(b)
        for p, donde in antes.items():
            if p not in moviles:
                assert math.dist(donde, b.coords(p)) < 1e-6, (valor, p)
        for linea, a, z in rectas:
            for p in b.curvas[linea].puntos():
                x, y = b.coords(p)
                assert abs((x - a[0]) * (z[1] - a[1]) - (y - a[1]) * (z[0] - a[0])) / math.dist(a, z) < 1e-6
        for c in cambios:
            assert b.medir_cota(b.cotas[c].tipo, b.cotas[c].entidades) == pytest.approx(valor, abs=1e-6)
    assert all(math.dist(donde, b.coords(p)) < 1e-6 for p, donde in antes.items())


@pytest.mark.parametrize("esquinas", [(0,), (1,), (2,), (3,), (0, 2), (0, 1)])
@pytest.mark.parametrize("acotado", ["", "antes", "despues"])
@pytest.mark.parametrize("forma,grados", [("comun", 0), ("comun_origen", 0), ("3p", 30), ("3p_origen", 30)])
@pytest.mark.parametrize("operacion", ["chaflan", "empalme"])
def test_b2097_cambiar_el_corte_no_mueve_el_rectangulo(operacion, forma, grados, acotado, esquinas):
    b, ls, corte, cotas = _corte_en_rect(forma, grados, acotado, operacion, esquinas)
    _solo_se_corre_el_corte(b, ls, corte, cotas)


@pytest.mark.parametrize("acotado", ["", "antes", "despues"])
@pytest.mark.parametrize("opciones,cual", [({"distancia2": 4}, 0), ({"distancia2": 4}, 1), ({"angulo": 30}, 0)])
def test_b2097_chaflan_de_dos_distancias_o_con_angulo(opciones, cual, acotado):
    b, ls, corte, cotas = _corte_en_rect("comun", 0, acotado, "chaflan", (1,), **opciones)
    if cual:                        # la segunda distancia vale 4
        _solo_se_corre_el_corte(b, ls, corte, cotas[cual:cual + 1], idas=(6, 4))
    else:
        _solo_se_corre_el_corte(b, ls, corte, cotas[:1])


def test_b2097_cambiar_el_angulo_del_chaflan():
    b, ls, corte, cotas = _corte_en_rect("comun", 0, "", "chaflan", (0,), angulo=30)
    antes = {p: b.coords(p) for p in b.puntos}
    nuevo = 150 if float(b.cotas[cotas[1]].expresion) > 90 else 60
    b.cotas[cotas[1]].expresion = str(nuevo)
    _resolver_cotas(b)
    assert b.medir_cota("angulo", b.cotas[cotas[1]].entidades) == pytest.approx(nuevo, abs=1e-6)
    assert sum(math.dist(donde, b.coords(p)) > 1e-6 for p, donde in antes.items()) == 1     # la segunda punta


@pytest.mark.parametrize("que", ["agujero_acotado", "punto_medio_del_chaflan", "cota_de_largo_del_chaflan"])
def test_b2097_con_algo_mas_en_el_boceto(que):
    b, ls, corte, cotas = _corte_en_rect("comun", 0, "", "chaflan", (0,))
    esquinas = [b.coords(b.curvas[linea].p1) for linea in (ls[0], ls[2], ls[3])]
    if que == "agujero_acotado":
        centro = b.curvas[b.agregar_circulo((23, 17), 3)].centro
        for linea in (ls[1], ls[0]):
            b.agregar_cota("distancia", [centro, linea], repr(b.medir_cota("distancia", [centro, linea])))
    elif que == "punto_medio_del_chaflan":
        b.agregar_restriccion("punto_medio", [b.agregar_punto(41.5, 8.5), corte])
    else:
        for c in cotas:
            del b.cotas[c]
        cotas = [b.agregar_cota("distancia", [corte], repr(b.medir_cota("distancia", [corte])))]
    _resolver_cotas(b)
    for c in cotas:
        b.cotas[c].expresion = "8"
    _resolver_cotas(b)
    assert [b.coords(b.curvas[linea].p1) for linea in (ls[0], ls[2], ls[3])] == [pytest.approx(p, abs=1e-6) for p in esquinas]


def test_b2097_dos_empalmes_igualados():
    b, ls, segundo, cotas = _corte_en_rect("comun", 0, "", "empalme", (0, 2))
    primero = next(k for k, c in b.curvas.items() if c.tipo == "arco" and k != segundo)
    del b.cotas[cotas[0]]
    b.agregar_restriccion("igual", [primero, segundo])
    esquinas = [b.coords(b.curvas[ls[0]].p1), b.coords(b.curvas[ls[2]].p1)]
    b.cotas[next(iter(b.cotas))].expresion = "5"
    _resolver_cotas(b)
    assert [b.radio(k) for k in (primero, segundo)] == pytest.approx([5, 5], abs=1e-6)
    assert [b.coords(b.curvas[ls[0]].p1), b.coords(b.curvas[ls[2]].p1)] == [pytest.approx(p, abs=1e-6) for p in esquinas]


@pytest.mark.parametrize("operacion", ["empalme", "chaflan"])
@pytest.mark.parametrize("vertice", range(3))
def test_b2097_en_un_triangulo_con_un_cambio_grande(operacion, vertice):
    b = Boceto()
    ids = [b.agregar_punto(*p) for p in ((0, 0), (60, 0), (10, 25))]
    ls = [b.agregar_linea(ids[i], ids[(i + 1) % 3]) for i in range(3)]
    corte = getattr(b, operacion)(ls[vertice], ls[(vertice + 1) % 3], 1)
    _solo_se_corre_el_corte(b, ls, corte, list(b.cotas), idas=(6, 1))


@pytest.mark.parametrize("herramienta,argumentos", [("sketch_chamfer", {"distance": 3}), ("sketch_fillet", {"radius": 3})])
def test_b2097_por_la_api(herramienta, argumentos):
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"name": "S", "plane": "XY"})
    op = lambda: next(o for o in s.doc.operaciones if o.nombre == "S")
    boceto = lambda: s.doc.estado_final.bocetos[op().id].boceto     # la geometría resuelta, no la guardada en el paso
    assert api.llamar(s, "draw_rectangle", {"sketch": "S", "x1": 0, "y1": 0, "x2": 40, "y2": 20})["ok"]
    ls = sorted(k for k, c in boceto().curvas.items() if c.tipo == "linea")
    lados = dict(zip(("line1", "line2") if herramienta == "sketch_chamfer" else ("entity1", "entity2"), ls[:2], strict=True))
    r = api.llamar(s, herramienta, {"sketch": "S", **lados, **argumentos})
    assert r["ok"], r
    antes = {p: boceto().coords(p) for p in boceto().puntos}
    moviles = set(boceto().curvas[max(boceto().curvas)].puntos())
    for valor in (5, 3):
        r = api.llamar(s, "edit_dimension", {"sketch": "S", "dimension": min(boceto().cotas), "value": valor})
        assert r["ok"], r
        for p, donde in antes.items():
            if p not in moviles:
                assert math.dist(donde, boceto().coords(p)) < 1e-6, (valor, p)
    assert all(math.dist(donde, boceto().coords(p)) < 1e-6 for p, donde in antes.items())


@pytest.mark.parametrize("como", ["antes", "lado", "lado_de_arriba", "puntos"])
@pytest.mark.parametrize("esquina", range(4))
@pytest.mark.parametrize("operacion", ["empalme", "chaflan"])
def test_b2098_el_ancho_del_rectangulo_cortado_deja_quieto_un_lado(operacion, esquina, como):
    b = Boceto()
    ls = b.agregar_rectangulo((0, 0), (40, 20))
    if como == "antes":
        cota = b.agregar_cota("distancia", [ls[0]], "40")
    getattr(b, operacion)(ls[esquina], ls[(esquina + 1) % 4], 3)
    if como in ("lado", "lado_de_arriba"):
        linea = ls[0] if como == "lado" else ls[2]
        cota = b.agregar_cota("distancia", [linea], repr(b.medir_cota("distancia", [linea])))
    elif como == "puntos":
        puntas = b.curvas[ls[0]].puntos()
        cota = b.agregar_cota("distancia_h", puntas, repr(b.medir_cota("distancia_h", puntas)))
    _resolver_cotas(b)

    def lados():        # x de los dos lados verticales
        return [b.coords(b.curvas[ls[i]].p1)[0] for i in (3, 1)]
    for nuevo in (-10, 0):
        antes = lados()
        valor = float(b.cotas[cota].expresion)
        b.cotas[cota].expresion = repr(valor - 10 if nuevo else valor + 10)
        _resolver_cotas(b)
        corridos = sorted(abs(x - a) for x, a in zip(lados(), antes, strict=True))
        assert corridos == pytest.approx([0, 10], abs=1e-6)
    assert lados() == pytest.approx([0, 40], abs=1e-6)


@pytest.mark.parametrize("operacion", ["empalme", "chaflan"])
@pytest.mark.parametrize("linea,largo", [(0, 40), (1, 20)])
def test_b2098_con_las_cuatro_esquinas_cortadas_queda_quieto_un_lado(operacion, linea, largo):
    b = Boceto()
    ls = b.agregar_rectangulo((0, 0), (40, 20))
    for e in range(4):
        getattr(b, operacion)(ls[e], ls[(e + 1) % 4], 3)
    cota = b.agregar_cota("distancia", [ls[linea]], str(largo - 6))     # ancho (0) o alto (1)
    _resolver_cotas(b)
    lados = [ls[3], ls[1]] if linea == 0 else [ls[0], ls[2]]

    def donde():
        return [b.coords(b.curvas[lado].p1)[linea] for lado in lados]
    antes = donde()
    b.cotas[cota].expresion = str(largo - 11)
    _resolver_cotas(b)
    assert sorted(abs(x - a) for x, a in zip(donde(), antes, strict=True)) == pytest.approx([0, 5], abs=1e-6)


def test_b2098_con_lados_inclinados_el_corte_no_se_arrastra():
    b = Boceto()
    ids = [b.agregar_punto(*p) for p in ((0, 0), (40, 0), (30, 20), (8, 20))]
    ls = [b.agregar_linea(ids[i], ids[(i + 1) % 4]) for i in range(4)]
    b.empalme(ls[0], ls[1], 3)
    sis = solver._Sistema(b, {})
    ancla = sis.x0.copy()
    ancla[sis.idx_p[ids[0]][0]] += 6           # como si una cota hubiera corrido esta punta...
    ancla[sis.idx_p[b.curvas[ls[0]].p2][0]] += 6      # ...y la del corte
    movida = ancla.copy()
    solver._correr_con_los_cortes(sis, ancla, sis.x0, solver._cortes(b))
    assert list(ancla) == list(movida)


# ------------------------------------------------------------ B-2120: un chaflán o empalme que no entra lo dice
@pytest.mark.parametrize("esquinas,valor", [((0,), 20), ((0,), 25), ((1,), 1000), ((2,), 40), ((0, 1), 12)])
@pytest.mark.parametrize("operacion", ["empalme", "chaflan"])
def test_b2120_un_corte_que_no_entra_lo_dice_y_no_mueve_nada(operacion, esquinas, valor):
    b, _, _, _ = _corte_en_rect("comun", 0, "", operacion, esquinas)      # con (0, 1) los dos usan el lado de 20
    antes = b.a_dict()
    for c in b.cotas.values():
        c.expresion = str(valor)
    r = resolver(b, {i: float(valor) for i in b.cotas})
    assert not r.ok and r.mensaje == r.aviso == solver.NO_ENTRA and len(r.aviso) <= 45
    assert {k: v for k, v in b.a_dict().items() if k != "cotas"} == {k: v for k, v in antes.items() if k != "cotas"}


@pytest.mark.parametrize("operacion", ["empalme", "chaflan"])
def test_b2120_apenas_menor_que_el_lado_entra(operacion):
    b, _, corte, cotas = _corte_en_rect("comun", 0, "", operacion, (0,))
    _solo_se_corre_el_corte(b, [k for k, c in b.curvas.items() if isinstance(c, Linea) and k != corte], corte, cotas,
                            idas=(19.99, 3))


@pytest.mark.parametrize("operacion,valor", [("empalme", "25"), ("chaflan", "45")])   # 45: ni con una sola de sus dos cotas
def test_b2120_la_ventana_lo_dice_y_deja_todo_como_estaba(ventana, operacion, valor):
    lz = rep._boceto(ventana, "seleccionar",
                     lambda b: getattr(b, operacion)(*b.agregar_rectangulo((0, 0), (40, 20))[:2], 3))
    cid, mensajes = min(lz.b.cotas), []
    antes, expresion, pasos = {p: lz.b.coords(p) for p in lz.b.puntos}, lz.b.cotas[cid].expresion, len(lz.historial)
    lz.mensaje.connect(mensajes.append)
    rep.base._editar(lz, cid, valor)
    assert mensajes[-1] == solver.NO_ENTRA
    assert lz.b.cotas[cid].expresion == expresion and len(lz.historial) == pasos and lz.resultado.ok
    assert {p: lz.b.coords(p) for p in lz.b.puntos} == {p: pytest.approx(q, abs=1e-9) for p, q in antes.items()}
    assert ventana.modo_boceto.terminar()


@pytest.mark.parametrize("herramienta,argumentos", [("sketch_chamfer", {"distance": 3}), ("sketch_fillet", {"radius": 3})])
def test_b2120_por_la_api_falla_y_no_cambia_nada(herramienta, argumentos):
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"name": "S", "plane": "XY"})
    op = lambda: next(o for o in s.doc.operaciones if o.nombre == "S")
    boceto = lambda: s.doc.estado_final.bocetos[op().id].boceto
    assert api.llamar(s, "draw_rectangle", {"sketch": "S", "x1": 0, "y1": 0, "x2": 40, "y2": 20})["ok"]
    ls = sorted(k for k, c in boceto().curvas.items() if c.tipo == "linea")
    lados = dict(zip(("line1", "line2") if herramienta == "sketch_chamfer" else ("entity1", "entity2"), ls[:2], strict=True))
    assert api.llamar(s, herramienta, {"sketch": "S", **lados, **argumentos})["ok"]
    antes = boceto().a_dict()
    r = api.llamar(s, "edit_dimension", {"sketch": "S", "dimension": min(boceto().cotas), "value": 25})
    assert not r["ok"] and solver.NO_ENTRA in r["mensaje"]
    assert boceto().a_dict() == antes


def _dos_figuras(chaflan_primero):
    """Dos rectángulos sueltos y el parámetro «a»: es el chaflán del segundo y además alarga el primero (30 + a - 3)."""
    s = api.Sesion()

    def pedir(herramienta, **argumentos):
        r = api.llamar(s, herramienta, argumentos)
        assert r["ok"], r
        return r

    pedir("create_sketch", name="S", plane="XY")
    op = lambda: next(o for o in s.doc.operaciones if o.nombre == "S")
    boceto = lambda: s.doc.estado_final.bocetos[op().id].boceto

    def rectangulo(x, ancho, alto):
        antes = set(boceto().curvas)
        pedir("draw_rectangle", sketch="S", x1=x, y1=0, x2=x + ancho, y2=alto)
        return sorted(set(boceto().curvas) - antes)

    pedir("create_parameter", name="a", expression=3)
    medidas = [(100, 40, 20), (0, 30, 10)] if chaflan_primero else [(0, 30, 10), (100, 40, 20)]
    lados = [rectangulo(*m) for m in medidas]
    cortado, otro = lados if chaflan_primero else lados[::-1]
    pedir("sketch_chamfer", sketch="S", line1=cortado[0], line2=cortado[1], distance="a")
    pedir("add_dimension", sketch="S", type="distance", entities=[otro[0]], value="30 + a - 3")
    return s, pedir, boceto


def _dibujo(b):
    return {p: b.coords(p) for p in b.puntos}


@pytest.mark.parametrize("chaflan_primero", [False, True])
def test_b2120_un_parametro_que_no_entra_no_corre_la_otra_figura(chaflan_primero):
    s, pedir, boceto = _dos_figuras(chaflan_primero)
    antes = _dibujo(boceto())
    r = pedir("set_parameter", name="a", expression=25)
    assert solver.NO_ENTRA in r["avisos"][0]
    assert _dibujo(boceto()) == {p: pytest.approx(q, abs=1e-9) for p, q in antes.items()}
    pedir("set_parameter", name="a", expression=5)     # uno que entra corre las dos
    assert _dibujo(boceto()) != antes


def test_b2120_con_el_boceto_abierto_un_parametro_que_no_entra_no_mueve_nada(ventana):
    s, _, boceto = _dos_figuras(False)
    lz = rep._boceto(ventana, "seleccionar", lambda b: b.__dict__.update(boceto().copia().__dict__))
    antes = _dibujo(lz.b)
    tabla = s.doc.parametros
    tabla.modificar("a", "25")
    ventana.doc.aplicar_parametros(tabla)
    ventana._parametros_aplicados()
    assert lz.resultado.mensaje == solver.NO_ENTRA
    assert _dibujo(lz.b) == {p: pytest.approx(q, abs=1e-9) for p, q in antes.items()}


# ------------------------------------------------------------ B-2121: la cota entre dos lados opuestos deja quieto uno
def _entre_lados(b, l1, l2, delta):
    """Agrega la cota entre las dos líneas, la cambia en `delta` y resuelve: (puntos de antes, resultado)."""
    cota = b.agregar_cota("distancia", [l1, l2], repr(b.medir_cota("distancia", [l1, l2])))
    antes = {p: b.coords(p) for p in b.puntos}
    valores = {i: b.medir(c) for i, c in b.cotas.items()}
    valores[cota] += delta
    return antes, resolver(b, valores)


@pytest.mark.parametrize("delta", [10, -10])
@pytest.mark.parametrize("par", [(1, 3), (3, 1), (0, 2), (2, 0)])
@pytest.mark.parametrize("corte", [None] + [(o, e) for o in ("chaflan", "empalme") for e in range(4)])
@pytest.mark.parametrize("forma,grados", [("comun", 0), ("tres", 0), ("tres", 30)])
def test_b2121_entre_lados_opuestos_queda_quieto_el_mas_viejo(forma, grados, corte, par, delta):
    b, ls, _, _ = _corte_en_rect(forma, grados, "", corte[0] if corte else "chaflan", (corte[1],) if corte else ())
    t = math.radians(grados)
    ancho = par[0] % 2                     # 1: entre el derecho y el izquierdo (queda el izquierdo); 0: entre abajo y arriba
    n = (math.cos(t), math.sin(t)) if ancho else (-math.sin(t), math.cos(t))
    medida = 40 if ancho else 20
    antes, r = _entre_lados(b, ls[par[0]], ls[par[1]], delta)
    assert r.ok, r.mensaje
    lejos = {p: (x - 3) * n[0] + (y - 7) * n[1] > medida / 2 for p, (x, y) in antes.items()}   # la mitad de arriba o derecha

    def va(lado):       # ¿se movió entero ese lado (con sus cortes) y el otro quedó quieto?
        paso = delta if lado else -delta
        return all(math.dist(b.coords(p), (x + (lejos[p] == lado) * paso * n[0], y + (lejos[p] == lado) * paso * n[1])) < 1e-6
                   for p, (x, y) in antes.items())

    assert va(True) or va(False), {p: (b.coords(p), q) for p, q in antes.items()}
    if corte is None:
        assert va(True)     # el primer punto dibujado (abajo a la izquierda) no se mueve


def test_b2121_dos_paralelas_sueltas_queda_la_mas_vieja():
    b = Boceto()
    l1, l2 = (b.agregar_linea(b.agregar_punto(0, y), b.agregar_punto(30, y)) for y in (0, 10))
    for linea in (l1, l2):
        b.agregar_restriccion("horizontal", [linea])
    antes, r = _entre_lados(b, l2, l1, 5)
    assert r.ok
    assert [b.coords(p) for p in b.curvas[l1].puntos()] == [antes[p] for p in b.curvas[l1].puntos()]
    assert [b.coords(p)[1] for p in b.curvas[l2].puntos()] == [pytest.approx(15, abs=1e-6)] * 2


@pytest.mark.parametrize("figura", ["inscrito", "circunscrito", "ranura", "centro"])
def test_b2121_lo_que_va_alrededor_de_un_centro_crece_parejo(figura):
    b = Boceto()
    if figura == "ranura":
        b.agregar_ranura("centro", [(0, 0), (30, 0)], 10)
    elif figura == "centro":
        agregar_rectangulo_centro(b, (10, 10), (30, 20))
    else:
        agregar_poligono(b, (7, 3), 20, 6, 0, circunscrito=figura == "circunscrito")
    ls = [k for k, c in b.curvas.items() if isinstance(c, Linea) and not c.construccion]
    otra = ls[{"ranura": 1, "centro": 2}.get(figura, 3)]
    medio = lambda: np.mean([b.coords(p) for k in (ls[0], otra) for p in b.curvas[k].puntos()], axis=0)   # noqa: E731
    centro = medio()
    antes, r = _entre_lados(b, ls[0], otra, 4)
    assert r.ok, r.mensaje
    assert medio() == pytest.approx(centro, abs=1e-2)


def test_b2121_en_la_ventana_escribir_la_medida_corre_un_solo_lado(ventana):
    def preparar(b):
        ls = b.agregar_rectangulo((0, 0), (40, 20))
        b.agregar_cota("distancia", [ls[1], ls[3]], "40")

    lz = rep._boceto(ventana, "seleccionar", preparar)
    antes = {p: lz.b.coords(p) for p in lz.b.puntos}
    rep.base._editar(lz, min(lz.b.cotas), "55")
    despues = {p: lz.b.coords(p) for p in lz.b.puntos}
    assert despues == {p: pytest.approx((x + 15 * (x > 20), y), abs=1e-6) for p, (x, y) in antes.items()}
    assert ventana.modo_boceto.terminar()


def test_b2121_por_la_api_queda_el_lado_izquierdo():
    s = api.Sesion()
    assert api.llamar(s, "create_sketch", {"name": "S", "plane": "XY"})["ok"]
    op = lambda: next(o for o in s.doc.operaciones if o.nombre == "S")     # noqa: E731
    boceto = lambda: s.doc.estado_final.bocetos[op().id].boceto           # noqa: E731
    assert api.llamar(s, "draw_rectangle", {"sketch": "S", "x1": 5, "y1": 5, "x2": 45, "y2": 25})["ok"]
    ls = sorted(k for k, c in boceto().curvas.items() if c.tipo == "linea")
    assert api.llamar(s, "add_dimension", {"sketch": "S", "type": "distance", "entities": [ls[1], ls[3]], "value": 40})["ok"]
    for valor in (55, 30):
        assert api.llamar(s, "edit_dimension", {"sketch": "S", "dimension": min(boceto().cotas), "value": valor})["ok"]
        assert sorted({round(boceto().coords(p)[0], 6) for p in boceto().puntos}) == [5, 5 + valor]


@pytest.mark.parametrize("esquina", range(4))
@pytest.mark.parametrize("operacion", ["empalme", "chaflan"])
def test_b2121_el_rectangulo_de_centro_con_corte_corre_los_dos_lados(operacion, esquina):
    b = Boceto()
    ls = agregar_rectangulo_centro(b, (10, 10), (30, 20))
    getattr(b, operacion)(ls[esquina], ls[(esquina + 1) % 4], 3)
    for par in ((1, 3), (0, 2)):
        antes, r = _entre_lados(b, ls[par[0]], ls[par[1]], 4)
        assert r.ok, r.mensaje
        assert all(math.dist(b.coords(p), antes[p]) > 1 for k in par for p in b.curvas[ls[k]].puntos())   # 4 mm entre los dos


# ------------------------------------------------------------ B-2047: espejada y copia girada con manijas, curvas iguales
def _muestras(b, cid, n=40):
    p = b.primitivas(cid)[0]
    t0, t1, _ = dominio(p)
    return [evaluar_primitiva(p, t0 + (t1 - t0) * i / n)[0] for i in range(n + 1)]


def _separacion(a, b):
    """La mayor distancia entre dos muestreos de curvas, en el sentido que mejor las empareja."""
    return min(max(map(math.dist, a, otra)) for otra in (b, b[::-1]))


def _reflejada(b, eje, puntos):
    (ax, ay), (bx, by) = (b.coords(p) for p in (b.curvas[eje].p1, b.curvas[eje].p2))
    dx, dy = bx - ax, by - ay

    def f(q):
        t = ((q[0] - ax) * dx + (q[1] - ay) * dy) / (dx * dx + dy * dy)
        return 2 * (ax + t * dx) - q[0], 2 * (ay + t * dy) - q[1]
    return [f(q) for q in puntos]


def _espejada_inclinada(manija_antes=True):
    """(boceto, spline, su espejada, eje): eje a unos 14°, manija en el 2.º punto."""
    b = Boceto()
    s = b.agregar_spline([(10, 10), (20, 28), (34, 16), (50, 30)])
    eje = b.agregar_linea((-10, -5), (60, 12))
    if manija_antes:
        b.activar_manija(s, b.curvas[s].pts[1], angulo=40, largo=9)
    b.simetria([s], eje)
    o = next(k for k, c in b.curvas.items() if c.tipo == "spline" and k != s)
    if not manija_antes:
        b.activar_manija(s, b.curvas[s].pts[1], angulo=40, largo=9)
    assert resolver(b).ok
    return b, s, o, eje


@pytest.mark.parametrize("manija_antes", [True, False])
def test_b2047_la_espejada_es_la_misma_curva(manija_antes):
    b, s, o, eje = _espejada_inclinada(manija_antes)
    assert _separacion(_reflejada(b, eje, _muestras(b, s)), _muestras(b, o)) < 1e-6
    p = b.puntos[b.curvas[eje].p2]
    p.x, p.y = 40.0, 45.0                                                  # girar el eje
    assert resolver(b, arrastrado=b.curvas[eje].p2).ok
    assert _separacion(_reflejada(b, eje, _muestras(b, s)), _muestras(b, o)) < 1e-6
    otro = Boceto.desde_dict(b.a_dict())                                   # guardar y abrir
    assert otro.curvas[o].caja_de == b.curvas[s].pts and _muestras(otro, o) == _muestras(b, o)


def test_b2047_la_manija_puesta_en_la_espejada_no_deforma_ninguna():
    b = Boceto()
    s = b.agregar_spline([(10, 10), (20, 28), (34, 16), (50, 30)])
    eje = b.agregar_linea((-10, -5), (60, 12))
    b.simetria([s], eje)
    o = next(k for k, c in b.curvas.items() if c.tipo == "spline" and k != s)
    b.curvas[o].caja_de = []                                               # como la trae un archivo viejo
    antes = _muestras(b, s), _muestras(b, o)
    b.activar_manija(o, b.curvas[o].pts[1])
    assert resolver(b).ok
    assert max(map(math.dist, antes[0], _muestras(b, s))) < 1e-6 and max(map(math.dist, antes[1], _muestras(b, o))) < 1e-6


def test_b2047_patron_circular_y_borrar_la_original():
    b = Boceto()
    s = b.agregar_spline([(10, 10), (20, 28), (34, 16), (50, 30)])
    b.activar_manija(s, b.curvas[s].pts[1], angulo=40, largo=9)
    b.patron_circular([s], (70, -10), 6)
    assert resolver(b).ok
    copias = [k for k, c in b.curvas.items() if c.tipo == "spline" and k != s]
    antes = [_muestras(b, k) for k in copias]
    for k, curva in zip(copias, antes, strict=True):       # cada una, la original girada: mismas distancias entre muestras
        assert [math.dist(curva[0], q) for q in curva] == pytest.approx(
            [math.dist(_muestras(b, s)[0], q) for q in _muestras(b, s)], abs=1e-6), k
    b.eliminar(s)
    assert resolver(b).ok
    for k, curva in zip(copias, antes, strict=True):
        assert max(map(math.dist, curva, _muestras(b, k))) < 1e-6, k


@pytest.mark.parametrize("que", ["recortar", "borrar", "copia suelta", "pegar"])
def test_b2047_la_espejada_no_cambia_de_forma(que):
    b, s, o, _eje = _espejada_inclinada()
    antes = _muestras(b, o)
    if que == "recortar":
        b.agregar_linea((14, 0), (14, 40))
        b.recortar(s, _muestras(b, s)[1])
        ahora = _muestras(b, o)
    elif que == "borrar":
        b.eliminar(s)
        ahora = _muestras(b, o)
    else:
        if que == "copia suelta":
            destino, ids = b, b.transformar([o], 40, 5, copiar=True)
        else:
            destino = Boceto()
            ids = destino.pegar_de(b, [o], 40, 5)
        k = next(k for k in ids if k in destino.curvas and destino.curvas[k].tipo == "spline")
        ahora = [(x - 40, y - 5) for x, y in _muestras(destino, k)]
    assert max(map(math.dist, antes, ahora)) < 1e-6


@pytest.mark.parametrize("que", ["insertar un punto en la copia", "renombrar un punto", "borrar una vecina"])
def test_b2047_cambiar_la_original_no_deforma_la_copia(que):
    b = Boceto()
    s = b.agregar_spline([(10, 10), (20, 28), (34, 16), (50, 30)])
    b.activar_manija(s, b.curvas[s].pts[1], angulo=40, largo=9)
    otra = b.agregar_spline([(50, 30), (70, 50), (90, 40)])
    b._fusionar_punto(b.curvas[s].pts[-1], b.curvas[otra].pts[0])         # comparten la punta
    b.patron_circular([s], (70, -10), 2, angulo_total=60.0)
    o = max(k for k, c in b.curvas.items() if c.tipo == "spline")
    antes, ligada = _muestras(b, o), list(b.curvas[o].caja_de)
    assert ligada
    if que == "insertar un punto en la copia":                             # queda como una copia suelta igual a ella
        suelta = next(k for k in b.transformar([o], 0, 0, copiar=True) if k in b.curvas and b.curvas[k].tipo == "spline")
        q = _muestras(b, o)[10]
        for k in (suelta, o):
            b.insertar_punto_spline(k, q)
        antes = _muestras(b, suelta)
    elif que == "renombrar un punto":                                      # lo que hace Limpiar geometría
        viejo = b.curvas[s].pts[0]
        b._fusionar_punto(b.agregar_punto(*b.coords(viejo)), viejo)
        assert b.curvas[o].caja_de == b.curvas[s].pts
    else:
        b.eliminar(otra)
        assert b.curvas[o].caja_de == ligada                               # la original sigue: el enlace queda
    assert max(map(math.dist, antes, _muestras(b, o))) < 1e-6


def test_b2047_simetria_entre_dos_splines_que_ya_tenian_manija():
    b = Boceto()
    pts = [(10, 10), (20, 28), (34, 16), (50, 30)]
    s = b.agregar_spline(pts)
    eje = b.agregar_linea((-10, -5), (60, 12))
    o = b.agregar_spline(_reflejada(b, eje, pts))
    for k in (s, o):
        b.activar_manija(k, b.curvas[k].pts[1])
    b.editar_manija(s, b.curvas[s].pts[1], angulo=40, largo=9)
    b.agregar_restriccion("simetrica", [s, o, eje])
    assert resolver(b).ok
    assert _separacion(_reflejada(b, eje, _muestras(b, s)), _muestras(b, o)) < 1e-6


@pytest.mark.parametrize("angulo", [179.999, 0.001, 0.0])
def test_b1919_una_paralela_sobre_un_angulo_casi_plano_no_quita_otro_grado(angulo):
    b = Boceto()
    l1, l2 = b.agregar_linea((0, 0), (30, 7)), b.agregar_linea((5, 20), (-12, 31))
    cota = b.agregar_cota("angulo", [l1, l2], "90")
    antes = resolver(b, {cota: angulo})
    b.agregar_restriccion("paralela", [l1, l2])
    r = resolver(b, {cota: angulo})
    assert antes.ok and r.ok and (antes.gdl, r.gdl) == (7, 7)


def test_b2149_soltar_un_desfase_de_un_desfase_no_revienta_con_la_matriz_mal_condicionada(monkeypatch):
    """En una cúspide de la copia Dq se dispara y H dejaba de ser definida positiva por redondeo (LinAlgError)."""
    monkeypatch.setattr(solver, "_copias_sueltas", lambda *a: [])     # como una copia sujeta: la que tira de su madre
    b, madre, _copias, valores = cadena._cadena()     # la madre ya modificada por un paso anterior
    r = resolver(b, valores)
    referencia, pid = solver.foto(b), b.curvas[madre].pts[8]
    x, y = b.coords(pid)
    for i in (1, 2):
        b.puntos[pid].x, b.puntos[pid].y = x + 3.6 * i, y + 4.8 * i
        r = resolver(b, valores, arrastrado=pid, previo=r, referencia=referencia)
    while not r.hess_desfase["sigue"](math.inf):
        pass
    assert all(math.isfinite(v) for p in b.puntos for v in b.coords(p))


@pytest.mark.parametrize("tipo, direccion", [("horizontal", (0, 20)), ("horizontal", (0, -20)),
                                             ("vertical", (20, 0)), ("vertical", (-20, 0))])
def test_b1918_horizontal_o_vertical_con_cota_de_angulo_gira_la_linea_en_vez_de_colapsarla(tipo, direccion):
    for semilla, angulo in [(s, a) for s in range(20) for a in (0.0, 180.0)]:
        azar = random.Random(semilla)
        b = Boceto()
        v = b.agregar_linea((3, 7), (3 + direccion[0], 7 + direccion[1]))
        o = b.agregar_linea(*[(azar.uniform(-50, 50), azar.uniform(-50, 50)) for _ in range(2)])
        cota = b.agregar_cota("angulo", [v, o], "90")
        assert resolver(b, {cota: angulo}).ok
        b.agregar_restriccion(tipo, [v])
        r = resolver(b, {cota: angulo})
        assert r.ok, (semilla, angulo, r.mensaje)
        assert math.dist(*b._extremos_linea(v)) == pytest.approx(20, abs=1), (semilla, angulo)


@pytest.mark.parametrize("fija", [(30, 7), (-30, 7), (30, -7)])
def test_b1671_contra_una_fija_la_horizontal_se_recorre_al_reves_si_el_angulo_lo_pide(fija):
    b = Boceto()
    f, h = b.agregar_linea((0, 0), fija), b.agregar_linea((5, 20), (25, 20))
    b.agregar_restriccion("fijo", [f])
    b.agregar_restriccion("horizontal", [h])
    cota = b.agregar_cota("angulo", [f, h], "90")
    angulo = math.degrees(math.atan2(abs(fija[1]), fija[0]))
    valores = {cota: 180 - angulo}      # el suplemento del que se ve con la línea dibujada hacia +x
    r = resolver(b, valores)
    (p, q) = b._extremos_linea(h)
    assert r.ok, r.mensaje
    assert q[0] - p[0] == pytest.approx(-20, abs=1e-4) and q[1] == pytest.approx(p[1], abs=1e-6)


@pytest.mark.parametrize("orden", [("concentrica", "tangente"), ("tangente", "concentrica")])
def test_b1670_concentrica_y_tangente_con_radios_distintos_avisa_sin_cambiar_los_radios(orden):
    b = Boceto()
    a, c = b.agregar_circulo((0, 0), 12), b.agregar_circulo((30, 0), 5)
    for tipo in orden:
        b.agregar_restriccion(tipo, [a, c])
        r = resolver(b)
    assert not r.ok and r.mensaje == "Concéntricas y tangentes: radios distintos."
    assert (b.radio(a), b.radio(c)) == (pytest.approx(12, abs=1e-4), pytest.approx(5, abs=1e-4))
    assert math.dist(b.coords(b.curvas[a].centro), b.coords(b.curvas[c].centro)) < 1e-4      # lo demás sí se cumple


@pytest.mark.parametrize("centro", [(30, 0), (3, 1)])
@pytest.mark.parametrize("primera, segunda", [("tangente", "concentrica"), ("concentrica", "tangente")])
def test_b1670_tampoco_por_el_paso_previo_de_la_ventana(primera, segunda, centro):
    b = Boceto()
    a, c = b.agregar_circulo((0, 0), 12), b.agregar_circulo(centro, 5)
    b.agregar_restriccion(primera, [a, c])
    resolver(b)
    b.agregar_restriccion(segunda, [a, c])
    r = resolver(b, quieta=a)        # como al agregarla desde la ventana (B-657)
    assert not r.ok
    assert [b.radio(a), b.radio(c)] == pytest.approx([12, 5], abs=1e-4)


def test_b1670_con_radios_iguales_no_se_saca_la_tangencia():
    b = Boceto()
    a, c = b.agregar_circulo((0, 0), 12), b.agregar_circulo((30, 0), 5)
    tangente = b.agregar_restriccion("tangente", [a, c])
    b.agregar_restriccion("concentrica", [a, c])
    cotas = [b.agregar_cota("radio", [i], "8") for i in (a, c)]
    parte = {"restricciones": list(b.restricciones.values()), "cotas": list(b.cotas.values())}
    assert solver._tangencias_imposibles(b, {}, parte) == {tangente}
    assert solver._tangencias_imposibles(b, dict.fromkeys(cotas, 8.0), parte) == set()


@pytest.mark.parametrize("tipo, angulo, bien", [("paralela", 0.1, False), ("paralela", 179.9, False),
                                                ("perpendicular", 89.0, False), ("colineal", 30.0, False),
                                                ("paralela", 0.001, True), ("paralela", 179.999, True),
                                                ("perpendicular", 89.999, True)])
def test_un_angulo_y_una_restriccion_sobre_el_mismo_par_no_encogen_las_lineas(tipo, angulo, bien):
    b = Boceto()
    l1, l2 = b.agregar_linea((0, 0), (60, 20)), b.agregar_linea((5, 30), (-20, 45))
    cota = b.agregar_cota("angulo", [l1, l2], "90")
    valores = {cota: angulo}
    assert resolver(b, valores).ok
    largos = [math.dist(*b._extremos_linea(i)) for i in (l1, l2)]
    b.agregar_restriccion(tipo, [l1, l2])
    r = resolver(b, valores)
    assert r.ok is bien, r.mensaje
    assert bien or r.mensaje == "El ángulo contradice a la restricción."
    assert [math.dist(*b._extremos_linea(i)) for i in (l1, l2)] == pytest.approx(largos, rel=0.05)


def test_b1920_con_un_conflicto_get_sketch_no_marca_las_entidades_como_libres():
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"name": "S"})
    b = Boceto()
    linea = b.agregar_linea((1, 1), (11, 1))
    b.agregar_restriccion("horizontal", [linea])
    b.agregar_cota("distancia", [linea], "10")
    b.agregar_cota("distancia", [linea], "20")
    s.doc.agregar(OpBoceto(s.doc.nuevo_id(), "En conflicto", boceto=b))
    info = api.llamar(s, "get_sketch", {"sketch": "En conflicto"})["result"]
    assert info["status"] == "over_constrained"
    assert {e["state"] for e in [*info["entities"], *info["points"]]} == {"conflict"}


@pytest.mark.parametrize("vieja, nueva", [(((0, 0, 0), (10, 0, 0)), ((0, 5, 0), (10, 5, 0))),
                                          (((0, 0, 0), (10, 0, 0)), ((10, 5, 0), (0, 5, 0))),
                                          (((0, 0, 0), (0, 0, 10)), ((5, 0, 0), (5, 0, 8)))],
                         ids=["paralelas", "antiparalelas", "paralelas al eje z"])
def test_b2051_la_cota_de_angulo_3d_entre_paralelas_se_puede_cambiar(vieja, nueva):
    for grados in (30, 90, 170):
        b = Boceto()
        a, n = boceto3d.agregar_linea(b, *vieja), boceto3d.agregar_linea(b, *nueva)
        antes, largo = _puntos3d(b, a), _largo3d(b, n)
        cota = boceto3d.agregar_cota(b, [a, n], "90", tipo="angulo")
        assert boceto3d.resolver(b, {cota: grados}).ok
        assert np.abs(_puntos3d(b, a) - antes).max() < 1e-6 and _largo3d(b, n) == pytest.approx(largo, abs=1e-6)
        assert _angulo3d(b, a, n) == pytest.approx(grados, abs=1e-4)


@pytest.mark.parametrize("cerrada, copias", [(False, 2), (True, 4)])
def test_b1679_el_desfase_sigue_las_uniones_por_coincidente(cerrada, copias):
    b = Boceto()
    vertices = [(0, 0), (40, 0), (40, 30), (0, 30)]
    lados = list(zip(vertices, vertices[1:] + vertices[:1], strict=True))[:4 if cerrada else 2]
    ids = [b.agregar_linea(p, q) for p, q in lados]         # puntos separados, unidos solo por la restricción
    for i, j in zip(ids, ids[1:] + (ids[:1] if cerrada else []), strict=False):
        b.agregar_restriccion("coincidente", [b.curvas[i].p2, b.curvas[j].p1])
    nuevas = b.desfase(ids[0], 3)
    assert len(nuevas) == copias and resolver(b, {k: 3.0 for k in b.cotas}).ok
    assert b._extremos_linea(nuevas[0])[1] == pytest.approx(b._extremos_linea(nuevas[1])[0])     # la esquina cierra


@pytest.mark.parametrize("caso", ["radios", "angulo"])
def test_b1670_con_el_boceto_ya_en_conflicto_arrastrar_tampoco_deforma(caso):
    """Soltar dos veces con `previo` sigue avisando (la caché no guarda la parte sin las restricciones sacadas) y el
    arrastre no lleva radios ni largos a cero para «cumplir»."""
    b, valores = Boceto(), {}
    if caso == "radios":
        a, c = b.agregar_circulo((0, 0), 12), b.agregar_circulo((30, 0), 5)
        for tipo in ("tangente", "concentrica"):
            b.agregar_restriccion(tipo, [a, c])
        arrastrado, medir = b.curvas[a].centro, lambda: [b.radio(a), b.radio(c)]
        aviso = solver.RADIOS_DISTINTOS
    else:
        l1, l2 = b.agregar_linea((0, 0), (60, 20)), b.agregar_linea((5, 30), (-20, 45))
        cota = b.agregar_cota("angulo", [l1, l2], "90")
        valores = {cota: 30.0}
        resolver(b, valores)
        b.agregar_restriccion("paralela", [l1, l2])
        arrastrado, medir = b.curvas[l1].p2, lambda: [math.dist(*b._extremos_linea(l2))]
        aviso = solver.ANGULO_CONTRADICE
    r = resolver(b, valores)
    r = resolver(b, valores, previo=r)
    assert (r.ok, r.mensaje) == (False, aviso)
    antes = medir()
    for _ in range(3):
        b.puntos[arrastrado].x += 2
        r = resolver(b, valores, arrastrado, r)
        assert (r.ok, r.mensaje) == (False, aviso)
        assert medir() == pytest.approx(antes, abs=0.01)


def test_b2149_arrastrar_en_la_ventana_una_copia_que_suma_puntos_no_revienta():
    """La ventana prueba el arrastre en una copia del boceto: ahí la copia del desfase se rehace con puntos que el boceto
    todavía no tiene (KeyError). Y los que suma en el arrastre tampoco enganchan el cursor (H59)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtWidgets import QApplication

    from omnicad.timeline.parametros import TablaParametros
    from omnicad.ui.editor_boceto import Lienzo

    QApplication.instance() or QApplication([])
    b, madre, _copias, _valores = cadena._cadena()
    lz = Lienzo(b, TablaParametros().evaluar, plano=geo.Plano("XY"))
    assert lz.resolver().ok
    pid = b.curvas[madre].pts[8]
    x, y = b.coords(pid)
    inicio = set(b.puntos)
    lz._empezar_arrastre(pid, QPointF(0, 0))
    for i in range(1, 9):
        lz._acompanan_a(pid)
        lz._mover_punto(pid, (x + 0.9 * i, y + 1.2 * i))
        lz._movio = True
    nuevos = set(b.puntos) - inicio
    assert nuevos and nuevos <= set(lz._acompanan_a(pid))
    lz._terminar_arrastre()
    assert lz.resultado.ok


@pytest.mark.parametrize("centro", [(30, 0), (0, 0), (3, 1)])
@pytest.mark.parametrize("primera, segunda", [("tangente", "concentrica"), ("concentrica", "tangente")])
def test_concentrica_y_tangente_con_radios_iguales_no_los_lleva_a_cero(primera, segunda, centro):
    b = Boceto()
    a, c = b.agregar_circulo((0, 0), 8), b.agregar_circulo(centro, 8)
    for tipo in (primera, segunda):
        b.agregar_restriccion(tipo, [a, c])
        r = resolver(b)
    assert r.ok, r.mensaje
    assert [b.radio(a), b.radio(c)] == pytest.approx([8, 8], abs=1e-4)
    b.curvas[a].radio = 11                                   # arrastrar el radio: el otro lo sigue
    r = resolver(b, {}, a, r)
    assert r.ok and b.radio(c) == pytest.approx(b.radio(a), abs=0.01) and b.radio(a) > 8
    o = b.curvas[a].centro
    b.puntos[o].x += 5
    assert resolver(b, {}, o, r).ok
    assert math.dist(b.coords(o), b.coords(b.curvas[c].centro)) < 1e-3 and b.radio(a) == pytest.approx(b.radio(c), abs=0.01)


@pytest.mark.parametrize("punto", [(-20, -10), (55, -6)])
def test_una_cota_de_punto_a_spline_pasada_la_punta_mide_hasta_la_punta(punto):
    """La cota se cumplía contra la prolongación de la curva: decía «ok» y medía hasta 1,5 mm distinto."""
    b = Boceto()
    s = b.agregar_spline([(0, 0), (10, 8), (20, 4), (30, 9), (40, 0)])
    p = b.agregar_punto(*punto)
    d = b.medir_cota("distancia", [p, s])
    cota = b.agregar_cota("distancia", [p, s], str(d))
    assert resolver(b, {cota: d + 3}).ok
    assert b.medir(b.cotas[cota]) == pytest.approx(d + 3, abs=1e-4)


def test_b2149_un_ctrl_z_deshace_el_arrastre_entero_y_rehacer_lo_devuelve(ventana):
    """La copia suma puntos en pleno arrastre: un solo Ctrl+Z devuelve el dibujo exacto de antes y Ctrl+Y el de después."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    lz = rep._boceto(ventana, preparar=lambda b: b.__dict__.update(cadena._cadena()[0].copia().__dict__))
    lz.resolver()
    madre = min(lz.b.curvas)
    pid = lz.b.curvas[madre].pts[8]
    x, y = lz.b.coords(pid)
    antes, puntos = lz.b.a_dict(), len(lz.b.puntos)
    QTest.mousePress(lz, Qt.LeftButton, Qt.NoModifier, rep._px(lz, x, y))
    for i in range(1, 9):
        rep._mover(lz, (x + 0.9 * i, y + 1.2 * i))
    rep._soltar(lz, (x + 7.2, y + 9.6))
    while lz._soltando is not None:
        QApplication.processEvents()
    despues = lz.b.a_dict()
    assert math.dist(lz.b.coords(pid), (x, y)) > 5 and len(lz.b.puntos) > puntos
    rep._tecla(lz, Qt.Key_Z, Qt.ControlModifier)
    assert lz.b.a_dict() == antes
    rep._tecla(lz, Qt.Key_Y, Qt.ControlModifier)
    assert lz.b.a_dict() == despues


@pytest.mark.parametrize("orden", [1, -1])
def test_b1530_volver_a_resolver_una_tangente_a_mitad_de_la_linea_no_mueve_nada(orden):
    """El contacto se buscaba desde las puntas de la línea: sobre un dibujo ya tangente la curva se deformaba 0,06 mm
    (y soltar el arrastre tardaba 12 s con su desfase)."""
    b = Boceto()
    m = b.agregar_spline([(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(100)])
    cima = max(b.coords(p)[1] for p in b.curvas[m].pts[:20])
    linea = b.agregar_linea((12.0, cima + 0.3), (30.0, cima + 0.2))
    b.agregar_restriccion("tangente", [linea, m][::orden])
    assert resolver(b, {}).ok
    antes = np.array([b.coords(p) for p in sorted(b.puntos)])
    assert resolver(b, {}).ok
    assert np.abs(np.array([b.coords(p) for p in sorted(b.puntos)]) - antes).max() < 1e-6


def test_b1530_soltar_con_la_tangente_en_la_copia_no_resuelve_el_sistema_entero(monkeypatch):
    """La línea tangente a la copia del desfase mandaba a `solver_desfase` al sistema entero: 7 a 40 s con 100 puntos."""
    b = Boceto()
    m = b.agregar_spline([(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(20)])
    b.desfase(m, 3)
    copia = next(i for i in b.curvas if i != m)
    valores = {max(b.cotas): 3.0}
    cima = max(b.coords(p)[1] for p in b.curvas[copia].pts)
    linea = b.agregar_linea((12.0, cima + 0.3), (30.0, cima + 0.2))
    b.agregar_restriccion("tangente", [linea, copia])
    r, ref = resolver(b, valores), solver.foto(b)
    pid = b.curvas[m].pts[10]
    x, y = b.coords(pid)
    for i in range(1, 4):
        b.puntos[pid].x, b.puntos[pid].y = x, y + i * 0.5
        r = resolver(b, valores, arrastrado=pid, previo=r, referencia=ref)
    antes = np.array([b.coords(p) for p in b.curvas[m].pts])
    monkeypatch.setattr(solver, "_afinar_parte", lambda *a, **k: pytest.fail("resolvió el sistema entero"))
    assert r.ok and resolver(b, valores).ok
    assert np.abs(np.array([b.coords(p) for p in b.curvas[m].pts]) - antes).max() < 1e-3


@pytest.mark.parametrize("otra, cerrada, orden", [("linea", False, 1), ("linea", False, -1), ("circulo", False, 1),
                                                  ("linea", True, 1)])
def test_b1530_la_derivada_de_la_tangencia_a_una_spline_va_por_los_polos(monkeypatch, otra, cerrada, orden):
    """Por diferencias finitas cada jacobiano reevaluaba la spline una vez por coordenada (0,6 s por evento de arrastre)."""
    b = Boceto()
    puntos = ([(30 * math.cos(i / 40 * math.tau), 20 * math.sin(i / 40 * math.tau)) for i in range(40)] if cerrada
              else [(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(40)])
    m = b.agregar_spline(puntos, cerrada=cerrada)
    cima = max(b.coords(p)[1] for p in b.curvas[m].pts[:20])
    x = 0.0 if cerrada else 21.0
    e = (b.agregar_linea((x - 9, cima + 0.3), (x + 9, cima + 0.2)) if otra == "linea"
         else b.agregar_circulo((x, cima + 5.3), 5))
    b.agregar_restriccion("tangente", [e, m][::orden])
    sis = solver._Sistema(b, {}, solver._grupos(b)[0])
    llamadas, movida = [], solver._Sistema._spline_movida
    monkeypatch.setattr(solver._Sistema, "_spline_movida", lambda *a: llamadas.append(1) or movida(*a))
    exacta = solver._jacobiano(sis, sis.x0)
    assert len(llamadas) < 8
    monkeypatch.setattr(solver._Sistema, "_exacta_contacto", lambda *a: 1 / 0)     # si falla, cae a diferencias
    assert np.abs(exacta - solver._jacobiano(sis, sis.x0)).max() < 1e-3
    monkeypatch.setattr(solver, "SENSIBILIDAD_SPLINES", False)
    assert np.abs(exacta - solver._jacobiano(sis, sis.x0)).max() < 1e-3


def test_b1530_en_conflicto_el_arrastre_no_prueba_dos_veces_cada_evento(monkeypatch):
    b = Boceto()
    m = b.agregar_spline([(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(12)])
    b.desfase(m, 3)
    cima = max(b.coords(p)[1] for p in b.curvas[m].pts)
    b.agregar_restriccion("tangente", [b.agregar_linea((12.0, cima + 0.3), (20.0, cima + 0.2)), m])
    valores = {max(b.cotas): 3.0}
    assert resolver(b, valores).ok
    llamadas = []
    monkeypatch.setattr(solver, "_resolver_grupo", lambda sis, *a, **k: llamadas.append(1) or (sis.x0, 1.0, None, None))
    hess = {"no": True}
    for _ in range(3):
        assert solver._arrastrar_desfase(b, valores, solver._grupos(b)[0], b.curvas[m].pts[5], None, hess) is None
    assert len(llamadas) == 1


def _tangente_sobre_cresta(n):
    """Spline en onda con una línea tangente a su primera cresta, ya resuelta."""
    b = Boceto()
    m = b.agregar_spline([(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(n)])
    cima = max(b.coords(p)[1] for p in b.curvas[m].pts[:20])
    linea = b.agregar_linea((12.0, cima + 0.3), (30.0, cima + 0.2))
    b.agregar_restriccion("tangente", [linea, m])
    assert resolver(b, {}).ok
    return b, m, linea


def _forma_dibujada(b, spline):
    """Muestreo denso de la spline: se compara la forma dibujada, no punto con punto."""
    prim = solver.primitivas_entidad(b.curvas[spline], b.coords, lambda k: b.curvas[k].radio)[0]
    return np.array(puntos_primitiva(prim, 960))


def _separacion_de_formas(a, z):
    d = np.hypot(*(a[:, None] - z[None]).transpose(2, 0, 1))
    return max(d.min(0).max(), d.min(1).max())


@pytest.mark.parametrize("que, k, paso", [("curva", 10, (0, 1)), ("curva", 20, (0.6, 0.8)),
                                          ("linea", 0, (0, 1)), ("linea", 1, (0, -1))])
def test_b1530_el_contacto_no_salta_de_valle_al_arrastrar(que, k, paso):
    """El contacto se elegía de cero en cada evento: al bajar un extremo de la línea pasaba a la otra punta y la curva
    saltaba 7 mm con 1 mm de ratón. Al soltar no se corre nada."""
    b, m, linea = _tangente_sobre_cresta(40)
    pid = (b.curvas[m].pts if que == "curva" else b.curvas[linea].puntos())[k]
    (x, y), r, ref, antes = b.coords(pid), resolver(b, {}), solver.foto(b), _forma_dibujada(b, m)
    for i in range(1, 16):
        b.puntos[pid].x, b.puntos[pid].y = x + paso[0] * i, y + paso[1] * i
        r = resolver(b, {}, arrastrado=pid, previo=r, referencia=ref)
        ahora = _forma_dibujada(b, m)
        assert r.ok and _separacion_de_formas(antes, ahora) < 1.05, i      # 1 mm de ratón, más el sobrepaso de la spline
        antes = ahora
    assert resolver(b, {}).ok
    assert _separacion_de_formas(antes, _forma_dibujada(b, m)) < 1e-4


def test_b1530_arrastrar_usa_el_contacto_a_mitad_de_la_linea():
    """Arrastrando no se buscaba el contacto a mitad de la línea: tirar un punto lejano mudaba la tangencia junto a una
    punta y deformaba 0,7 mm la curva lejos del ratón."""
    b, m, _linea = _tangente_sobre_cresta(100)
    b.contactos_linea = {}          # como sin memoria del contacto: lo tiene que encontrar solo
    pid = b.curvas[m].pts[30]
    x, y = b.coords(pid)
    r, ref, antes = resolver(b.copia(), {}), solver.foto(b), _forma_dibujada(b, m)
    b.puntos[pid].y = y + 1
    assert resolver(b, {}, arrastrado=pid, previo=r, referencia=ref).ok
    ahora = _forma_dibujada(b, m)
    assert _separacion_de_formas(antes[antes[:, 0] < x - 8], ahora[ahora[:, 0] < x - 8]) < 0.1


# ------------------------------------------------------------ B-2187: girar con una cota al origen no devuelve la figura
def test_b2187_girar_180_con_cotas_al_origen_deja_la_figura_girada():
    b = Boceto()
    a, z = b.agregar_punto(10, 5), b.agregar_punto(30, 9)
    linea = b.agregar_linea(a, z)
    b.asegurar_referencias([b.ORIGEN])
    b.agregar_cota("distancia_h", [b.ORIGEN, a], "10")
    b.agregar_cota("distancia_v", [b.ORIGEN, a], "5")
    b.transformar([linea], angulo=180, centro=(0, 0))
    _resolver_cotas(b)
    assert b.coords(a) == pytest.approx((-10, -5), abs=1e-6)
    assert b.coords(z) == pytest.approx((-30, -9), abs=1e-6)


# ------------------------------------------------------------ B-2189: un lado casi de canto a la cota gira, no se estira
@pytest.mark.parametrize("grados,tipo", [(84, "distancia_h"), (89, "distancia_h"), (96, "distancia_h"),
                                         (1, "distancia_v"), (-6, "distancia_v")])
@pytest.mark.parametrize("cambio", [1.0, -0.05])
def test_b2189_un_lado_de_canto_gira_en_vez_de_estirarse(grados, tipo, cambio):
    b, ls = _rect3p(grados)
    puntas, eje = b.curvas[ls[0]].puntos(), 0 if tipo == "distancia_h" else 1
    medido = abs(_vector(b, ls[0])[eje])
    cota = b.agregar_cota(tipo, puntas, repr(medido))
    _resolver_cotas(b)
    donde = b.coords(min(puntas))
    b.cotas[cota].expresion = repr(medido + cambio)
    _resolver_cotas(b)
    assert abs(_vector(b, ls[0])[eje]) == pytest.approx(medido + cambio, abs=1e-6)
    assert [math.hypot(*_vector(b, k)) for k in ls] == pytest.approx([40, 20, 40, 20], abs=1e-6)
    assert b.coords(min(puntas)) == pytest.approx(donde, abs=1e-3)


@pytest.mark.parametrize("sujeto,largo", [("esquina_opuesta", 40), ("angulo", 97.299)])
def test_b2189_si_no_puede_girar_no_mueve_el_alto(sujeto, largo):
    b, ls = _rect3p(89)
    if sujeto == "angulo":                  # no puede girar: se estira, como antes
        b.asegurar_referencias([b.EJE_X])
        b.agregar_cota("angulo", [b.EJE_X, ls[0]], "89")
    else:
        b.agregar_restriccion("fijo", [b.curvas[ls[2]].p1])
    medido = abs(_vector(b, ls[0])[0])
    cota = b.agregar_cota("distancia_h", b.curvas[ls[0]].puntos(), repr(medido))
    _resolver_cotas(b)
    b.cotas[cota].expresion = repr(medido + 1)
    _resolver_cotas(b)
    assert abs(_vector(b, ls[0])[0]) == pytest.approx(medido + 1, abs=1e-6)
    assert math.hypot(*_vector(b, ls[0])) == pytest.approx(largo, abs=1e-3)
    assert math.hypot(*_vector(b, ls[1])) == pytest.approx(20, abs=1e-6)


@pytest.mark.parametrize("cambio", [7.0, -0.5])
def test_b2189_en_un_rectangulo_de_centro_gira_sobre_el_centro(cambio):
    b, ls = _rect3p(89)
    diagonal = b.agregar_linea(b.curvas[ls[0]].p1, b.curvas[ls[2]].p1, True)
    centro = b.agregar_punto(*np.mean([b.coords(b.curvas[k].p1) for k in ls], axis=0))
    b.agregar_restriccion("punto_medio", [centro, diagonal])
    medido, donde = abs(_vector(b, ls[0])[0]), b.coords(centro)
    cota = b.agregar_cota("distancia_h", b.curvas[ls[0]].puntos(), repr(medido))
    _resolver_cotas(b)
    b.cotas[cota].expresion = repr(medido + cambio)
    _resolver_cotas(b)
    assert abs(_vector(b, ls[0])[0]) == pytest.approx(medido + cambio, abs=1e-6)
    assert [math.hypot(*_vector(b, k)) for k in ls] == pytest.approx([40, 20, 40, 20], abs=1e-6)
    assert b.coords(centro) == pytest.approx(donde, abs=1e-3)


def test_b2189_un_boceto_guardado_sigue_como_antes():
    b, ls = _rect3p(89)
    b.acomodo = 2
    cota = b.agregar_cota("distancia_h", b.curvas[ls[0]].puntos(), repr(abs(_vector(b, ls[0])[0])))
    _resolver_cotas(b)
    b.cotas[cota].expresion = repr(float(b.cotas[cota].expresion) + 1)
    _resolver_cotas(b)
    assert math.hypot(*_vector(b, ls[0])) > 90


# ------------------------------------------------------------ B-2191: acotar un polígono lo agranda sin girarlo
@pytest.mark.parametrize("circunscrito", [False, True])
@pytest.mark.parametrize("que", ["apotema", "lado"])
@pytest.mark.parametrize("lados", [3, 6, 8])
def test_b2191_acotar_un_poligono_no_lo_gira(circunscrito, que, lados):
    b = Boceto()
    ls, circulo = agregar_poligono(b, (3, 4), 20, lados, math.radians(17), circunscrito)
    centro = b.curvas[circulo].centro
    entidades = [centro, ls[1]] if que == "apotema" else [ls[1]]
    dibujo = {p: b.coords(p) for p in {p for k in ls for p in b.curvas[k].puntos()}}
    medido = b.medir_cota("distancia", entidades)
    cota = b.agregar_cota("distancia", entidades, repr(medido))
    _resolver_cotas(b)
    for factor in (1.5, 0.4):
        b.cotas[cota].expresion = repr(medido * factor)
        _resolver_cotas(b)
        for p, (x, y) in dibujo.items():
            assert b.coords(p) == pytest.approx((3 + factor * (x - 3), 4 + factor * (y - 4)), abs=1e-6)


@pytest.mark.parametrize("circunscrito", [False, True])
def test_b2191_con_el_circulo_fijo_avisa_sin_reventar(circunscrito):
    b = Boceto()
    ls, circulo = agregar_poligono(b, (3, 4), 20, 6, math.radians(17), circunscrito)
    b.agregar_restriccion("fijo", [circulo])
    entidades = [b.curvas[circulo].centro, ls[1]]
    medido = b.medir_cota("distancia", entidades)
    cota = b.agregar_cota("distancia", entidades, repr(medido * 1.5))
    assert not resolver(b, {cota: medido * 1.5}).ok


# ------------------------------------------------------------ Lote 39: mover SIN girar al otro lado del origen
@pytest.mark.parametrize("dx,dy", [(-200, 0), (0, -200), (-200, -200), (-15, 0)])
def test_mover_al_otro_lado_del_origen_no_devuelve_la_figura(dx, dy):
    """Gemelo de B-2187: la cota contra el origen conserva su valor, del lado en que quedó la figura."""
    b = Boceto()
    a, z = b.agregar_punto(10, 5), b.agregar_punto(30, 9)
    linea = b.agregar_linea(a, z)
    b.asegurar_referencias([b.ORIGEN])
    b.agregar_cota("distancia_h", [b.ORIGEN, a], "10")
    b.agregar_cota("distancia_v", [b.ORIGEN, a], "5")
    b.transformar([linea], dx=dx, dy=dy)
    _resolver_cotas(b)
    x, y = (-10 if 10 + dx < 0 else 10), (-5 if 5 + dy < 0 else 5)
    assert b.coords(a) == pytest.approx((x, y), abs=1e-6)          # del otro lado, a la distancia de la cota
    assert b.coords(z) == pytest.approx((30 + dx, 9 + dy), abs=1e-6)  # la punta libre queda donde se la dejó


@pytest.mark.parametrize("dx,izq,der", [(-20, 10, 50), (-200, -10, -50)])
def test_mover_con_dos_cotas_al_origen_no_estira_la_figura(dx, izq, der):
    """Si solo una de las dos caras acotadas cruza el origen, la figura queda donde estaba (voltear una la estiraba)."""
    b = Boceto()
    b.asegurar_referencias([b.ORIGEN])
    ps = [b.agregar_punto(*q) for q in ((10, 5), (50, 5), (50, 9), (10, 9))]
    ls = [b.agregar_linea(ps[i], ps[(i + 1) % 4]) for i in range(4)]
    for i, linea in enumerate(ls):
        b.agregar_restriccion("horizontal" if i % 2 == 0 else "vertical", [linea])
    b.agregar_cota("distancia_h", [b.ORIGEN, ps[0]], "10")
    b.agregar_cota("distancia_h", [b.ORIGEN, ps[1]], "50")
    b.transformar(ls, dx=dx)
    _resolver_cotas(b)
    assert (b.coords(ps[0])[0], b.coords(ps[1])[0]) == pytest.approx((izq, der), abs=1e-6)
