# -*- coding: utf-8 -*-
import math

import pytest

from omnicad.restricciones import Boceto, ErrorBoceto, grados_de_libertad, resolver
from omnicad.restricciones.boceto import distancia_punto_recta


def _rect_acotado(ancho=50, alto=25):
    b = Boceto()
    lineas = b.agregar_rectangulo((0, 0), (30, 20))
    esquina = b.curvas[lineas[0]].p1
    b.agregar_restriccion("fijo", [esquina])
    c1 = b.agregar_cota("distancia", [lineas[0]], str(ancho))
    c2 = b.agregar_cota("distancia", [lineas[1]], str(alto))
    return b, lineas, {c1: ancho, c2: alto}


def test_rectangulo_libre_tiene_4_gdl():
    b = Boceto()
    b.agregar_rectangulo((0, 0), (30, 20))
    assert grados_de_libertad(b) == 4          # posición (2) + ancho + alto


def test_rectangulo_totalmente_restringido():
    b, lineas, valores = _rect_acotado()
    r = resolver(b, valores)
    assert r.ok and r.totalmente_restringido
    xs = sorted(round(p.x, 6) for p in b.puntos.values())
    ys = sorted(round(p.y, 6) for p in b.puntos.values())
    assert xs == [0, 0, 50, 50] and ys == [0, 0, 25, 25]


def test_cambio_de_cota_mueve_geometria():
    b, lineas, valores = _rect_acotado()
    resolver(b, valores)
    valores = {k: (80 if v == 50 else v) for k, v in valores.items()}
    assert resolver(b, valores).ok
    assert b.medir_cota("distancia", [lineas[0]]) == pytest.approx(80, abs=1e-6)


@pytest.mark.parametrize("tipo,construir,verificar", [
    ("paralela", lambda b: [b.agregar_linea((0, 0), (10, 1)), b.agregar_linea((0, 5), (10, 8))],
     lambda b, e: abs(b._direccion(e[0])[0] * b._direccion(e[1])[1] - b._direccion(e[0])[1] * b._direccion(e[1])[0])),
    ("perpendicular", lambda b: [b.agregar_linea((0, 0), (10, 1)), b.agregar_linea((0, 0.5), (1, 8))],
     lambda b, e: abs(sum(a * c for a, c in zip(b._direccion(e[0]), b._direccion(e[1]), strict=True)))),
    ("igual", lambda b: [b.agregar_linea((0, 0), (10, 0)), b.agregar_linea((0, 5), (4, 5))],
     lambda b, e: abs(b.medir_cota("distancia", [e[0]]) - b.medir_cota("distancia", [e[1]]))),
    ("concentrica", lambda b: [b.agregar_circulo((0, 0), 5), b.agregar_circulo((1, 2), 2)],
     lambda b, e: math.dist(b.coords(b.curvas[e[0]].centro), b.coords(b.curvas[e[1]].centro))),
    ("tangente", lambda b: [b.agregar_linea((-10, 0), (10, 0)), b.agregar_circulo((0, 4), 3)],
     lambda b, e: abs(abs(distancia_punto_recta(b.coords(b.curvas[e[1]].centro), *b._extremos_linea(e[0])))
                      - b.curvas[e[1]].radio)),
])
def test_restricciones_se_cumplen(tipo, construir, verificar):
    b = Boceto()
    e = construir(b)
    b.agregar_restriccion(tipo, e)
    assert resolver(b).ok
    assert verificar(b, e) < 1e-6


def test_horizontal_vertical_coincidente_punto_medio():
    b = Boceto()
    l1 = b.agregar_linea((0, 0), (10, 2))
    l2 = b.agregar_linea((3, 3), (4, 9))
    p = b.agregar_punto(7, 7)
    b.agregar_restriccion("horizontal", [l1])
    b.agregar_restriccion("vertical", [l2])
    b.agregar_restriccion("punto_medio", [p, l1])
    b.agregar_restriccion("coincidente", [b.curvas[l2].p1, l1])
    assert resolver(b).ok
    (x1, y1), (x2, y2) = b._extremos_linea(l1)
    assert abs(y1 - y2) < 1e-6
    (a, _), (c, _) = b._extremos_linea(l2)
    assert abs(a - c) < 1e-6
    assert b.coords(p) == pytest.approx(((x1 + x2) / 2, (y1 + y2) / 2), abs=1e-6)


def test_cotas_radio_diametro_angulo():
    b = Boceto()
    c = b.agregar_circulo((0, 0), 3)
    a = b.agregar_arco_3_puntos((10, 0), (14, 4), (18, 0))
    l1 = b.agregar_linea((0, 20), (10, 20))
    l2 = b.agregar_linea((0, 20), (5, 28))
    k1 = b.agregar_cota("radio", [c], "7")
    k2 = b.agregar_cota("diametro", [a], "20")
    k3 = b.agregar_cota("angulo", [l1, l2], "30")
    assert resolver(b, {k1: 7, k2: 20, k3: 30}).ok
    assert b.radio(c) == pytest.approx(7, abs=1e-6)
    assert b.radio(a) == pytest.approx(10, abs=1e-6)
    assert b.medir_cota("angulo", [l1, l2]) == pytest.approx(30, abs=1e-5)


def test_conflicto_se_detecta():
    b, lineas, valores = _rect_acotado()
    b.agregar_restriccion("horizontal", [lineas[1]])   # un lado vertical no puede ser horizontal
    r = resolver(b, valores)
    assert not r.ok and r.estado == "inconsistente"


def test_colapso_a_largo_cero_es_conflicto():
    """'Horizontal' sobre un lado vertical se cumpliría achicándolo a cero: debe contar como conflicto."""
    b = Boceto()
    lineas = b.agregar_rectangulo((0, 0), (30, 20))
    c = b.agregar_cota("distancia", [lineas[0]], "60")
    b.agregar_restriccion("horizontal", [lineas[1]])
    r = resolver(b, {c: 60})
    assert not r.ok and "colapsa" in r.mensaje


def test_b582_concentrica_sobre_tangente_exterior_es_conflicto():
    """B-582: d = r1 + r2 con d = 0 solo se «cumplía» con un radio negativo (al escribirlo queda r1 = r2 = 1)."""
    b = Boceto()
    a, c = b.agregar_circulo((0, 0), 10), b.agregar_circulo((25, 0), 8)
    b.agregar_restriccion("tangente", [a, c])
    assert resolver(b).ok
    b.agregar_restriccion("concentrica", [a, c])
    r = resolver(b)
    assert not r.ok and r.mensaje == "Concéntricas y tangentes: radios distintos."     # B-1670: antes del radio negativo
    assert b.radio(a) == pytest.approx(10, abs=1e-4) and b.radio(c) == pytest.approx(8, abs=1e-4)


def test_b582_por_mcp_se_rechaza_y_los_circulos_quedan_como_estaban():
    from omnicad import api
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"name": "U"})
    ids = [api.llamar(s, "draw_circle", {"sketch": "U", "center_x": x, "center_y": 0, "radius": rr})["result"]
           ["entities"][0]["id"] for x, rr in ((0, 10), (25, 8))]
    assert api.llamar(s, "add_constraint", {"sketch": "U", "type": "tangent", "entities": ids})["ok"]
    r = api.llamar(s, "add_constraint", {"sketch": "U", "type": "concentric", "entities": ids})
    assert not r["ok"] and r["error_kind"] == "SKETCH_OVERCONSTRAINED", r
    radios = [e["radius"] for e in api.llamar(s, "get_sketch", {"sketch": "U"})["result"]["entities"]
              if e["type"] == "circle"]
    assert min(radios) > 5


def test_b585_coincidente_punto_circulo_mueve_el_punto_no_agranda_el_circulo():
    b = Boceto()
    c = b.agregar_circulo((0, 0), 10)
    b.agregar_restriccion("fijo", [b.curvas[c].centro])
    p = b.agregar_punto(30, 0)
    b.agregar_restriccion("coincidente", [p, c])
    assert resolver(b).ok
    assert b.curvas[c].radio == pytest.approx(10, abs=1e-3)       # antes: 20 (el radio se llevaba la mitad)
    assert b.coords(p) == pytest.approx((10, 0), abs=1e-3)
    # Si el punto no se puede mover, el radio cambia igual.
    b2 = Boceto()
    c2 = b2.agregar_circulo((0, 0), 10)
    b2.agregar_restriccion("fijo", [b2.curvas[c2].centro])
    p2 = b2.agregar_punto(30, 0)
    b2.agregar_restriccion("fijo", [p2])
    b2.agregar_restriccion("coincidente", [p2, c2])
    assert resolver(b2).ok and b2.curvas[c2].radio == pytest.approx(30, abs=1e-6)


def test_validaciones_de_tipo():
    b = Boceto()
    c = b.agregar_circulo((0, 0), 3)
    with pytest.raises(ErrorBoceto):
        b.agregar_restriccion("horizontal", [c])
    with pytest.raises(ErrorBoceto):
        b.agregar_cota("radio", [b.curvas[c].centro], "3")
    with pytest.raises(ErrorBoceto):
        b.agregar_arco_3_puntos((0, 0), (1, 1), (2, 2))   # alineados


def test_eliminar_en_cascada_y_serializar():
    b, lineas, _ = _rect_acotado()
    n_restr = len(b.restricciones)
    b.eliminar(lineas[0])
    assert lineas[0] not in b.curvas
    assert len(b.restricciones) < n_restr          # se fue la horizontal de esa línea
    b2 = Boceto.desde_dict(b.a_dict())
    assert b2.a_dict() == b.a_dict()
    nuevo = b2.agregar_punto(1, 1)
    assert nuevo not in b.puntos or nuevo > max(b.puntos)   # los ids nuevos no chocan


def test_tangencia_con_extremo_compartido_no_cuenta_grados_de_libertad_de_mas():
    """Línea fija + arco tangente que nace en su extremo + radio + fin a la altura del centro: GDL 0.
    (Con "distancia del centro a la recta = radio" el jacobiano es singular en el punto de tangencia.)"""
    b = Boceto()
    ln = b.agregar_linea((0, 0), (10, 0))
    b.agregar_restriccion("fijo", [ln])
    arco = b.agregar_arco_centro((10, 5), b.curvas[ln].p2, (15, 5))
    b.agregar_restriccion("tangente", [ln, arco])
    b.agregar_restriccion("horizontal", [b.curvas[arco].centro, b.curvas[arco].fin])
    k = b.agregar_cota("radio", [arco], "5")
    r = resolver(b, {k: 5})
    assert r.ok and r.gdl == 0
    assert b.coords(b.curvas[arco].centro) == pytest.approx((10, 5))


@pytest.mark.parametrize("linea, valor, esperado", [
    (0, 100, [(-50, 20), (50, 20), (50, -10), (-50, -10)]),    # ancho por la línea de arriba
    (1, 50, [(-50, 20), (30, 20), (30, -30), (-50, -30)]),     # alto por la derecha: la línea de arriba queda quieta
])
def test_b413_rectangulo_sin_restringir_crece_desde_la_primera_esquina(linea, valor, esperado):
    """B-413: como en Fusion, al cambiar una cota de un rectángulo de 2 esquinas sin restringir queda quieta la
    primera esquina y se mueve la opuesta (antes crecía ±10 mm a los dos lados). La cota que cambia deja quieto su
    punto más viejo."""
    b = Boceto()
    lineas = b.agregar_rectangulo((-50, 20), (30, -10))
    k = b.agregar_cota("distancia", [lineas[linea]], "1")
    assert resolver(b, {k: valor}).ok
    assert [b.coords(b.curvas[ln].p1) for ln in lineas] == [pytest.approx(p, abs=1e-6) for p in esperado]


def test_b413_linea_suelta_acotada_mueve_el_segundo_extremo():
    b = Boceto()
    ln = b.agregar_linea((0, 0), (30, 40))
    k = b.agregar_cota("distancia", [ln], "50")
    assert resolver(b, {k: 100}).ok
    assert b.coords(b.curvas[ln].p1) == pytest.approx((0, 0), abs=1e-6)
    assert b.coords(b.curvas[ln].p2) == pytest.approx((60, 80), abs=1e-5)


def test_b786_cota_de_angulo_grande_conserva_el_largo():
    """33,7° → 135° entre dos líneas con vértice común: giran, no colapsan (antes quedaban en ~11 mm)."""
    b = Boceto()
    r = math.radians(33.7)
    l1 = b.agregar_linea((0, 0), (50, 0))
    l2 = b.agregar_linea((0, 0), (50 * math.cos(r), 50 * math.sin(r)))
    b.agregar_restriccion("coincidente", [b.curvas[l1].p1, b.curvas[l2].p1])
    k = b.agregar_cota("angulo", [l1, l2], "33.7")
    assert resolver(b, {k: 33.7}).ok
    for v in (135, 170):
        assert resolver(b, {k: v}).ok
        assert b.medir_cota("angulo", [l1, l2]) == pytest.approx(v, abs=1e-4)
        for ln in (l1, l2):
            assert math.dist(b.coords(b.curvas[ln].p1), b.coords(b.curvas[ln].p2)) == pytest.approx(50, abs=0.5)


def test_b1412_la_pasada_previa_de_una_cota_de_angulo_es_rapida_con_muchas_incognitas():
    """Una cadena tensa de 60 líneas (118 incógnitas): la pasada previa de B-786 con diferencias finitas de scipy tardaba ~11 s
    (con 250 incógnitas, ~100 s); con el jacobiano por colores tarda menos de 2 s y la cota queda exacta."""
    import time
    b = Boceto()
    prev, x, pares = None, 0.0, []
    for i in range(60):
        ln = b.agregar_linea((x, 0.2 * (i % 2)), (x + 10, 0.2 * ((i + 1) % 2)))
        if prev is not None:
            b.agregar_restriccion("coincidente", [b.curvas[prev].p2, b.curvas[ln].p1])
            pares.append((prev, ln))
        prev, x = ln, x + 10
    b.agregar_restriccion("fijo", [b.curvas[pares[0][0]].p1])
    b.agregar_restriccion("fijo", [b.curvas[prev].p2])
    for a, _ in pares:
        b.agregar_cota("distancia", [a], "10")
    k = b.agregar_cota("angulo", list(pares[0]), "168")
    t0 = time.perf_counter()
    assert resolver(b, {k: 168}).ok
    assert time.perf_counter() - t0 < 5
    assert b.medir_cota("angulo", list(pares[0])) == pytest.approx(168, abs=1e-4)


def test_b1412_el_jacobiano_con_paso_por_columna_da_lo_mismo_que_con_paso_escalar():
    """El paso por columna (el relativo de MINPACK) pasa también por el recorte de tangencia, que antes comparaba un escalar."""
    import numpy as np

    from omnicad.restricciones import solver as S
    b = Boceto()
    l1 = b.agregar_linea((0, 0), (10, 0))
    l2 = b.agregar_linea((10, 0), (14, 7))
    b.agregar_restriccion("coincidente", [b.curvas[l1].p2, b.curvas[l2].p1])
    k = b.agregar_cota("angulo", [l1, l2], "60")
    sis = S._Sistema(b, {k: 60.0}, S._grupos(b)[0], fusionar=True, derivar=True)
    sis._cinta = None
    x = sis.x0.copy()
    esperado = S._jacobiano(sis, x, 1e-7)
    assert np.allclose(S._jacobiano(sis, x, np.full(len(x), 1e-7)), esperado, atol=1e-9)
    sis._tramos_tangencia = {0: (x[0] - 1.0, x[0] + 1.0)}          # un tramo con holgura: nada se recorta
    assert np.allclose(S._jacobiano(sis, x, np.full(len(x), 1e-7)), esperado, atol=1e-9)
