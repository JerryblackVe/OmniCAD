"""Lote 33C de Boceto: cota que no entra, cotas H/V de un rectángulo de centro inclinado, tangencia y cota a círculo."""
import math

import numpy as np
import pytest

from omnicad import nativo
from omnicad.restricciones import Boceto, resolver
from omnicad.restricciones import solver as S
from omnicad.restricciones.boceto import el_mas_cercano, mas_cercano, puntos_primitiva
from omnicad.restricciones.boceto_crear import agregar_rectangulo_3p


def _coords(b):
    return {p: b.coords(p) for p in b.puntos}


def _con_chaflan():
    b = Boceto()
    lados = b.agregar_rectangulo((13, 7), (53, 27))
    b.chaflan(lados[1], lados[2], 3)
    return b, lados


def _valores(b):
    return {k.id: float(k.expresion) for k in b.cotas.values()}


@pytest.mark.parametrize("grados", [30, 100])
def test_cota_de_angulo_que_no_entra_deja_el_boceto_como_estaba(grados):
    b, lados = _con_chaflan()                       # lado contra chaflán: antes quedaba en decenas de millones de mm
    corte = next(i for i, c in b.curvas.items() if c.tipo == "linea" and i not in lados)
    b.agregar_cota("angulo", [lados[0], corte], str(grados))
    antes = _coords(b)
    assert not resolver(b, _valores(b)).ok
    assert _coords(b) == antes


def test_un_angulo_que_contradice_a_la_paralela_tampoco_mueve_nada():
    b = Boceto()
    lados = agregar_rectangulo_3p(b, (13, 7), (47.64, 27), (37.64, 44.32))   # inclinado 30°: lados opuestos paralelos
    b.agregar_cota("angulo", [lados[0], lados[2]], "100")
    antes = _coords(b)
    r = resolver(b, _valores(b))
    assert not r.ok and r.mensaje == S.ANGULO_CONTRADICE
    assert _coords(b) == antes


def test_un_colapso_de_lineas_tambien_deja_el_boceto_como_estaba():
    b = Boceto()
    lados = agregar_rectangulo_3p(b, (13, 7), (47.64, 27), (37.64, 44.32))
    b.agregar_cota("angulo", [lados[1], lados[2]], "30")            # vecinos: perpendiculares, se «cumple» colapsando
    antes = _coords(b)
    r = resolver(b, _valores(b))
    assert not r.ok and "colapsa" in r.mensaje
    assert _coords(b) == antes


def test_la_parte_que_si_entra_se_resuelve_igual():
    b, lados = _con_chaflan()
    corte = next(i for i, c in b.curvas.items() if c.tipo == "linea" and i not in lados)
    b.agregar_cota("angulo", [lados[0], corte], "30")
    aparte = b.agregar_linea((100, 0), (110, 0))
    k = b.agregar_cota("distancia", [aparte], "25")
    antes = {p: b.coords(p) for p in b.curvas[lados[0]].puntos()}
    valores = _valores(b)
    assert not resolver(b, valores).ok
    assert b.medir(b.cotas[k]) == pytest.approx(25, abs=1e-6)
    assert {p: b.coords(p) for p in antes} == antes


# ------------------------------------------------------- distancia_h / distancia_v en un rectángulo de centro inclinado
def _inclinado(grados):
    """Rectángulo de centro 40×20 girado `grados`: (boceto, centro, puntas)."""
    b, t = Boceto(), math.radians(grados)

    def p(x, y):
        return 13 + x * math.cos(t) - y * math.sin(t), 17 + x * math.sin(t) + y * math.cos(t)

    ls = agregar_rectangulo_3p(b, p(-20, -10), p(20, -10), p(20, 10))
    puntas = [b.curvas[linea].p1 for linea in ls]
    diagonal = b.agregar_linea(puntas[0], puntas[2], True)
    b.agregar_linea(puntas[1], puntas[3], True)
    centro = b.agregar_punto(13, 17)
    b.agregar_restriccion("punto_medio", [centro, diagonal])
    return b, centro, puntas


@pytest.mark.parametrize("delta", [7, -4])
@pytest.mark.parametrize("par", [(0, 1), (1, 0), (1, 2), (3, 2), (0, 2), (3, 1)])
@pytest.mark.parametrize("tipo", ["distancia_h", "distancia_v"])
@pytest.mark.parametrize("grados", [10, 30, 80, 200])
def test_cota_hv_de_esquinas_de_un_rectangulo_de_centro_inclinado_no_corre_el_centro(grados, tipo, par, delta):
    b, centro, puntas = _inclinado(grados)
    ends = [puntas[i] for i in par]
    valor = b.medir_cota(tipo, ends)
    if valor < 5:
        pytest.skip("casi a plomo: no hay medida que achicar")
    cota = b.agregar_cota(tipo, ends, repr(valor))
    assert resolver(b, {cota: valor}).ok
    donde = b.coords(centro)
    assert resolver(b, {cota: valor + delta}).ok
    assert b.medir(b.cotas[cota]) == pytest.approx(valor + delta, abs=1e-6)
    assert b.coords(centro) == pytest.approx(donde, abs=1e-4)
    if abs(par[0] - par[1]) == 1:                               # entre vecinas: el otro lado no cambia
        largos = sorted(round(math.dist(b.coords(puntas[i]), b.coords(puntas[(i + 1) % 4])), 4) for i in (0, 1))
        assert min(abs(v - w) for v in largos for w in (20, 40)) < 1e-3, largos


# ------------------------------------------------------- P-600: el contacto de una tangencia general, igual y más rápido
def _curvas(desplazo, giro):
    """(elipse, otra elipse, spline abierta, spline cerrada, círculo) como primitivas, la 2.ª en adelante corridas."""
    b, (dx, dy) = Boceto(), desplazo
    c, s = math.cos(giro), math.sin(giro)

    def p(x, y):
        return dx + x * c - y * s, dy + x * s + y * c

    ids = [b.agregar_elipse((0, 0), (20, 0), 7, ejes=False), b.agregar_elipse(p(0, 0), p(14, 0), 5, ejes=False),
           b.agregar_spline([p(-20, -5), p(0, 10), p(20, -5), p(40, 5)]),
           b.agregar_spline([p(-10, 0), p(0, 12), p(10, 0), p(0, -6)], cerrada=True)]
    return [b.primitivas(i)[0] for i in ids] + [("circulo", None, p(0, 0), 6.0)]


@pytest.mark.parametrize("desplazo,giro", [((35, 4), 0.3), ((3, 2), 1.1), ((-18, 25), 2.0), ((0, 0), 0.0),
                                           ((60, -40), -0.7), ((21, 0), math.pi / 2)])
def test_el_punto_mas_cercano_podado_es_el_mismo_que_probandolos_todos(desplazo, giro):
    curvas = _curvas(desplazo, giro)
    for a in curvas:
        puntos = puntos_primitiva(a, 96)
        for b in curvas:
            todos = min(puntos, key=lambda q: math.dist(q, mas_cercano(b, q)[2]))
            assert el_mas_cercano(puntos, b) == todos, (a[0], b[0])


def test_las_tangencias_generales_quedan_donde_quedaban(monkeypatch):
    """Elipse–elipse, elipse–curva libre y curva cerrada: abrir y arrastrar dan exactamente lo de probar punto por punto."""
    from omnicad.restricciones import solver

    def correr():
        b = Boceto()
        e1 = b.agregar_elipse((20, 12), (40, 12), 10, ejes=False)
        e2 = b.agregar_elipse((66, 12), (80, 12), 6, ejes=False)
        b.agregar_restriccion("tangente", [e1, e2])
        abierta = b.agregar_spline([(0, -40), (20, -25), (40, -35), (60, -20)])
        b.agregar_restriccion("tangente", [abierta, b.agregar_elipse((30, -14), (40, -14), 6, ejes=False)])
        cerrada = b.agregar_spline([(-60, 0), (-45, 14), (-30, 0), (-45, -12)], cerrada=True)
        b.agregar_restriccion("tangente", [cerrada, b.agregar_elipse((-14, 0), (-4, 0), 6, ejes=False)])
        fotos = [resolver(b).estado, _coords(b)]
        punto = b.curvas[e2].centro
        x, y = b.coords(punto)
        b.puntos[punto].x, b.puntos[punto].y = x + 3, y - 2
        fotos += [resolver(b, arrastrado=punto).estado, _coords(b)]
        return fotos

    nuevo = correr()
    monkeypatch.setattr(solver, "el_mas_cercano",
                        lambda puntos, prim: min(puntos, key=lambda q: math.dist(q, mas_cercano(prim, q)[2])))
    assert nuevo == correr()
    assert nuevo[0] == "ok"


# ------------------------------------------------------- B-1917: la cota a un círculo o arco, en la cinta de Rust
def _a_circulo(primero, otro, modo, anidado=False):
    """Boceto con una cota de distancia de un círculo o arco a `otro`, pidiendo algo más de lo que mide."""
    b = Boceto()

    def redonda(cual, x, y, r):
        if cual == "circulo":
            return b.agregar_circulo((x, y), r)
        return b.agregar_arco_centro((x, y), (x + r, y), (x, y + r))

    a = redonda(primero, 2, 3, 20 if anidado else 8)
    if otro == "punto":
        e = b.agregar_punto(31, 17)
    elif otro == "linea":
        e = b.agregar_linea((-5, 30), (40, 34))
    else:
        e = redonda(otro, 9 if anidado else 45, 5 if anidado else 21, 5)
    entidades = [e, a] if otro == "linea" else [a, e]           # en cualquier orden
    medida = b.medir_cota("distancia", entidades, modo)
    k = b.agregar_cota("distancia", entidades, repr(medida + 1.5), {"modo": modo})
    return b, {k: medida + 1.5}


FORMAS = [(p, o, m, False) for p in ("circulo", "arco") for o in ("punto", "linea", "circulo", "arco")
          for m in ("centro", "tangente")] + [(p, o, "tangente", True) for p in ("circulo", "arco") for o in ("circulo", "arco")]


def _sin_el_modulo(monkeypatch):
    monkeypatch.setattr(nativo, "_rs", None)


@pytest.mark.parametrize("forma", FORMAS, ids=["-".join(map(str, f)) for f in FORMAS])
def test_la_cota_a_un_circulo_da_en_rust_lo_mismo_que_en_python(forma, monkeypatch):
    try:                                        # 34: la operación «al borde», la única nueva
        nativo.disponible().CintaBoceto([34], [0] * 8, [1.0, 0.0, 0.0, 0.0, 0.0], [], 8)
    except (AttributeError, ValueError):
        if forma[2] == "tangente":
            pytest.skip("omnicad._rs sin compilar o viejo")
    b, v = _a_circulo(*forma)
    sis = S._Sistema(b, v, S._grupos(b)[0], fusionar=True)
    assert sis._cinta is not None
    azar = np.random.default_rng(1)
    for _ in range(5):
        x = sis.x0 + azar.uniform(-0.5, 0.5, len(sis.x0))
        assert np.allclose(sis._cinta.residuos(x), np.concatenate([f(x) for f in sis.terminos]), rtol=0, atol=1e-9)
    rapido = b.copia()
    assert resolver(rapido, v).ok
    _sin_el_modulo(monkeypatch)
    assert resolver(b, v).ok
    assert _coords(rapido) == {p: pytest.approx(q, abs=1e-6) for p, q in _coords(b).items()}


@pytest.mark.parametrize("modo", ["centro", "tangente"])
def test_la_cota_a_un_circulo_con_un_modulo_viejo_va_por_python(modo, monkeypatch):
    class Viejo:
        @staticmethod
        def CintaBoceto(*args):
            raise ValueError("Término del solver desconocido.")

    b, v = _a_circulo("circulo", "linea", modo)
    monkeypatch.setattr(nativo, "_rs", Viejo())
    assert S._Sistema(b, v, S._grupos(b)[0], fusionar=True)._cinta is None
    assert resolver(b, v).ok
