"""B-1530: cambiar la cota del desfase de una spline larga (150 puntos) tardaba 5,8 s: en cada columna del jacobiano se armaba
dos veces la clave de caché de la spline (todas sus coordenadas) y los polos movidos pasaban a tuplas y de vuelta a arrays.
Además, si nada más usa la copia del desfase, sus puntos ya no se resuelven: se calculan desde la madre (`_desfases_directos`)."""
import math

import numpy as np
import pytest

from omnicad.restricciones import solver as S
from omnicad.restricciones.boceto import Boceto
from omnicad.restricciones.solver import resolver


def _boceto(n=60, deformada=False, cerrada=False):
    b = Boceto()
    if cerrada:
        madre = b.agregar_spline([(80 * math.cos(2 * math.pi * i / n), 50 * math.sin(2 * math.pi * i / n)) for i in range(n)],
                                 cerrada=True)
    else:
        madre = b.agregar_spline([(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(n)])
    b.desfase(madre, 3)
    cota = next(k for k, c in b.cotas.items() if c.tipo == "desfase")
    if deformada:           # la madre ya modificada por un paso anterior (la vía rápida parte de otro x)
        b.agregar_restriccion("fijo", [madre])
        b.puntos[b.curvas[madre].pts[5]].y += 4
    return b, madre, cota


def _coords(b):
    return {p: b.coords(p) for p in b.puntos}


@pytest.fixture
def sistema_entero(monkeypatch):
    """Sin la vía de las copias calculadas: lo que sigue prueba la derivada de la spline dentro del sistema."""
    monkeypatch.setattr(S._Sistema, "_desfases_directos", lambda self: [])


def test_la_via_rapida_da_lo_mismo_que_reinterpolar(monkeypatch, sistema_entero):
    for deformada in (False, True):
        b1, _m, c1 = _boceto(deformada=deformada)
        assert resolver(b1, {c1: 4.0}).ok
        monkeypatch.setattr(S, "SENSIBILIDAD_SPLINES", False)
        b2, _m, c2 = _boceto(deformada=deformada)
        assert resolver(b2, {c2: 4.0}).ok
        monkeypatch.setattr(S, "SENSIBILIDAD_SPLINES", True)
        a, c = _coords(b1), _coords(b2)
        assert a.keys() == c.keys()
        assert max(abs(np.subtract(a[p], c[p])).max() for p in a) < 1e-3     # distinto jacobiano (exacto o por diferencias): la solución cambia dentro de la tolerancia del solver


def test_la_clave_de_la_spline_no_se_arma_por_columna(monkeypatch, sistema_entero):
    """Antes: dos claves por evaluación de columna (~10 000 con 150 puntos); ahora solo las de las evaluaciones enteras."""
    llamadas = []
    original = S._Sistema._clave_spline
    monkeypatch.setattr(S._Sistema, "_clave_spline", lambda self, x, c: llamadas.append(1) or original(self, x, c))
    b, _m, cota = _boceto(n=150)
    assert resolver(b, {cota: 4.0}).ok
    assert len(llamadas) < 400, len(llamadas)


def test_el_jacobiano_sigue_a_un_x_cambiado_en_el_lugar(sistema_entero):
    """La derivada de la spline se guarda por el x de partida: si el mismo array cambia de valores entre dos jacobianos
    (MINPACK puede reusar su buffer), el segundo no puede usar la derivada del primero."""
    b, madre, cota = _boceto(n=30)
    sis = S._Sistema(b, {cota: 5.0}, S._grupos(b)[0], fusionar=True)
    nuevo = S._Sistema(b, {cota: 5.0}, S._grupos(b)[0], fusionar=True)
    sis._cinta = nuevo._cinta = None
    x = sis.x0.copy()
    S._jacobiano(sis, x)
    x[sis.idx_p[b.curvas[madre].pts[10]][1]] += 3.0          # mueve un punto de la madre, en el mismo array
    assert np.array_equal(S._jacobiano(sis, x), S._jacobiano(nuevo, x.copy()))


def _cambiar_cota(variante, n=40):
    """Boceto ya resuelto y modificado, y después un cambio de la cota del desfase (más, si hay, la de la madre)."""
    b, madre, cota = _boceto(n, cerrada=variante == "cerrada")
    valores = {cota: 3.0}
    a, z = b.curvas[madre].pts[0], b.curvas[madre].pts[-1]
    if variante == "cota_en_la_madre":
        largo = b.agregar_cota("distancia", [a, z], "1")
        valores[largo] = math.dist(b.coords(a), b.coords(z))
    elif variante == "con_lineas":      # el perfil cerrado con una línea en cada punta, lo habitual
        copia = next(k for i, k in b.curvas.items() if i != madre)
        for k in (0, -1):
            b.agregar_linea(b.curvas[madre].pts[k], copia.pts[k])
    elif variante == "madre_fija":
        b.agregar_restriccion("fijo", [madre])
    assert resolver(b, valores).ok
    b.puntos[b.curvas[madre].pts[5]].y += 4      # la madre ya modificada por un paso anterior
    valores[cota] = 4.0
    if variante == "cota_en_la_madre":
        valores[largo] += 2.0
    r = resolver(b, valores)
    assert r.ok, r.mensaje
    return b, madre, r


@pytest.mark.parametrize("variante", ["libre", "cota_en_la_madre", "madre_fija", "cerrada", "con_lineas"])
def test_la_copia_calculada_da_lo_mismo_que_el_sistema_entero(monkeypatch, variante):
    b1, _m, r1 = _cambiar_cota(variante)
    cota = next(k for k, c in b1.cotas.items() if c.tipo == "desfase")
    assert S._Sistema(b1, {cota: 4.0}, S._grupos(b1)[0], fusionar=True, derivar=True, directo=True).directas   # va por la vía nueva
    monkeypatch.setattr(S._Sistema, "_desfases_directos", lambda self: [])
    b2, _m, r2 = _cambiar_cota(variante)
    a, c = _coords(b1), _coords(b2)
    assert a.keys() == c.keys()
    assert max(abs(np.subtract(a[p], c[p])).max() for p in a) < 1e-4
    assert (r1.gdl, r1.determinadas) == (r2.gdl, r2.determinadas)


def test_un_desfase_solo_no_deriva_nada(monkeypatch):
    """Antes: un jacobiano del sistema entero por iteración (2 s con 150 puntos, 10 s con 400)."""
    b, madre, cota = _boceto(n=150)
    llamadas = []
    original = S._jacobiano
    monkeypatch.setattr(S, "_jacobiano", lambda *a: llamadas.append(1) or original(*a))
    r = resolver(b, {cota: 4.0})
    assert r.ok and not llamadas and r.gdl == 2 * len(b.curvas[madre].pts)


def test_la_copia_que_usa_otra_cota_no_se_calcula_aparte():
    b, madre, cota = _boceto(n=20)
    copia = next(c for i, c in b.curvas.items() if i != madre)
    extremo = b.agregar_punto(-10.0, 0.0)
    largo = b.agregar_cota("distancia", [extremo, copia.pts[0]], "1")
    sis = S._Sistema(b, {cota: 4.0, largo: 12.0}, S._grupos(b)[0], fusionar=True, derivar=True, directo=True)
    assert not sis.directas
    assert resolver(b, {cota: 4.0, largo: 12.0}).ok
    assert math.isclose(math.dist(b.coords(extremo), b.coords(copia.pts[0])), 12.0, abs_tol=1e-6)


@pytest.mark.parametrize("falla", ["excepcion", "no_finito"])
def test_si_la_via_de_las_copias_falla_cae_al_sistema_entero(monkeypatch, falla):
    if falla == "excepcion":
        def romper(self):
            raise RuntimeError("roto")
        monkeypatch.setattr(S._Sistema, "_desfases_directos", romper)
    else:
        original = S._Sistema.copias
        monkeypatch.setattr(S._Sistema, "copias", lambda self, x: {p: (math.nan, math.nan) for p in original(self, x)})
    b, madre, r = _cambiar_cota("libre", n=20)
    assert r.ok and all(math.isfinite(v) for p in b.puntos for v in b.coords(p))
