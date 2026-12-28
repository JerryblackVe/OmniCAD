# -*- coding: utf-8 -*-
"""P-10b-f (R4): los términos del solver de bocetos y su jacobiano en Rust (`omnicad._rs.CintaBoceto`).

`tests/datos/p10bf_solver_ref.json` se grabó con el solver de Python ANTES de escribir la versión Rust (método de
`docs/plan_fluidez.md`): resolver, arrastrar con `previo` y grados de libertad en bocetos con líneas, círculos, arcos y
cotas. Las dos vías (Rust y `OMNICAD_SIN_RUST=1`) tienen que dar lo mismo, con tolerancia 1e-9 mm.
La referencia se grabó en una máquina Linux: en otra el solver de antes ya se aparta (hasta 3e-7 mm en Windows el
2026-12-03, y 1,4e-9 en el Linux de GitHub, B-1119), así que contra ella se compara con la tolerancia del solver (1e-6).
Regrabar (solo si cambia el solver a propósito): `python tests/test_p10bf_solver_rust.py` con `OMNICAD_SIN_RUST=1`.
"""
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omnicad import nativo  # noqa: E402
from omnicad.restricciones import Boceto, grados_de_libertad, resolver  # noqa: E402
from omnicad.restricciones import solver as S  # noqa: E402

REF = Path(__file__).resolve().parent / "datos" / "p10bf_solver_ref.json"
TOL = 1e-9
TOL_REF = S.TOLERANCIA
# Rust y Python terminan el solver con distinto redondeo: en Ubuntu 22.04 las elipses se apartan 1,2e-9 (B-1119). Es
# 1000 veces menos que la tolerancia del solver, así que ahí se compara con 1e-8 y no con 1e-9.
TOL_RUST = {"elipses": 1e-8}


def poligono(n=24):
    b, v = Boceto(), {}
    pts = [(math.cos(2 * math.pi * i / n) * 50, math.sin(2 * math.pi * i / n) * 50) for i in range(n)]
    ls = [b.agregar_linea(pts[i], pts[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        b.agregar_restriccion("coincidente", [b.curvas[ls[i]].p2, b.curvas[ls[(i + 1) % n]].p1])
    b.agregar_restriccion("fijo", [b.curvas[ls[0]].p1])
    for i in range(n):
        v[b.agregar_cota("distancia", [ls[i]], "20")] = 20
    return b, v, b.curvas[ls[n // 4]].p1


def _placa(b, v, ox, oy, k):
    """Una placa con casi todas las restricciones que Rust describe (sin tangencias: esas van por Python)."""
    r = b.agregar_rectangulo((ox, oy), (ox + 100, oy + 60))
    v[b.agregar_cota("distancia", [r[0]], "100")] = 100
    v[b.agregar_cota("distancia", [r[1]], "60")] = 60
    c1 = b.agregar_circulo((ox + 30, oy + 30), 10)
    c2 = b.agregar_circulo((ox + 31, oy + 29), 6)
    b.agregar_restriccion("concentrica", [c1, c2])
    v[b.agregar_cota("radio", [c1], "12")] = 12
    v[b.agregar_cota("diametro", [c2], "8")] = 8
    v[b.agregar_cota("distancia_h", [b.curvas[r[0]].p1, b.curvas[c1].centro], "28")] = 28
    v[b.agregar_cota("distancia_v", [b.curvas[r[0]].p1, b.curvas[c1].centro], "20")] = 20
    inc = b.agregar_linea((ox + 60, oy + 10), (ox + 80, oy + 40))
    v[b.agregar_cota("angulo", [r[0], inc], "55")] = 55
    par = b.agregar_linea((ox + 70, oy + 8), (ox + 90, oy + 38))
    b.agregar_restriccion("paralela", [inc, par])
    b.agregar_restriccion("igual", [inc, par])
    v[b.agregar_cota("distancia", [inc, par], "7")] = 7
    per = b.agregar_linea((ox + 60, oy + 50), (ox + 75, oy + 45))
    b.agregar_restriccion("perpendicular", [inc, per])
    b.agregar_restriccion("coincidente", [b.curvas[inc].p2, per])
    v[b.agregar_cota("distancia", [b.curvas[per].p2, r[2]], "9")] = 9
    a = b.agregar_arco_centro((ox + 30, oy + 30), (ox + 50, oy + 30), (ox + 30, oy + 50))
    b.agregar_restriccion("concentrica", [a, c1])
    v[b.agregar_cota("radio", [a], "25")] = 25
    b.agregar_restriccion("coincidente", [b.curvas[a].inicio, r[0]])
    m = b.agregar_punto(ox + 50, oy + 2)
    b.agregar_restriccion("punto_medio", [m, r[0]])
    eje = b.agregar_linea((ox + 50, oy), (ox + 50, oy + 60), construccion=True)
    b.agregar_restriccion("vertical", [eje])
    b.agregar_restriccion("coincidente", [b.curvas[eje].p1, m])
    s1, s2 = b.agregar_punto(ox + 40, oy + 20), b.agregar_punto(ox + 62, oy + 21)
    b.agregar_restriccion("simetrica", [s1, s2, eje])
    p = b.agregar_punto(ox + 45, oy + 31)
    b.agregar_restriccion("coincidente", [p, c1])
    col = b.agregar_linea((ox + 110, oy + 1), (ox + 130, oy - 1))
    b.agregar_restriccion("colineal", [r[0], col])
    v[b.agregar_cota("distancia", [b.curvas[col].p1, b.curvas[col].p2], "15")] = 15
    if k:
        b.agregar_restriccion("fijo", [b.curvas[r[0]].p1])
    return r, inc


def placas(n):
    """`n` placas encadenadas (la base de cada una, colineal con la anterior): un boceto real grande de una pieza."""
    b, v, previa = Boceto(), {}, None
    for k in range(n):
        r, inc = _placa(b, v, k * 150, (k % 3) * 2.0, k == 0)
        if previa is not None:
            b.agregar_restriccion("colineal", [previa[0], r[0]])
            v[b.agregar_cota("distancia", [b.curvas[previa[0]].p2, b.curvas[r[0]].p1], "50")] = 50
        previa = r
    return b, v, b.curvas[inc].p2


def tangencias():
    """Un rectángulo con empalmes (G1 en extremos comunes) y cada forma de tangencia de líneas, arcos y círculos."""
    b, v = Boceto(), {}
    r = b.agregar_rectangulo((0, 0), (100, 60))
    for i in range(4):
        b.empalme(r[i], r[(i + 1) % 4], 8)
    v[b.agregar_cota("distancia", [r[0]], "90")] = 90
    c1, c2 = b.agregar_circulo((30, 80), 10), b.agregar_circulo((52, 80), 12)
    b.agregar_restriccion("tangente", [c1, c2])                       # exterior
    c3 = b.agregar_circulo((50, 82), 4)
    b.agregar_restriccion("tangente", [c2, c3])                       # interior
    ln = b.agregar_linea((0, 100), (100, 100))
    b.agregar_restriccion("tangente", [ln, c2])                       # contacto sobre el tramo (B-650)
    a = b.agregar_arco_centro((150, 30), (170, 30), (150, 50))
    la = b.agregar_linea((120, 55), (190, 55))
    b.agregar_restriccion("tangente", [la, a])                        # arco contra la recta
    a2 = b.agregar_arco_centro((171, -21), (170, -40), (190, -20))
    lb = b.agregar_linea((140, -40), (200, -40))
    b.agregar_restriccion("coincidente", [b.curvas[a2].inicio, lb])
    b.agregar_restriccion("tangente", [lb, a2])                       # extremo del arco sobre la línea (B-255)
    c4 = b.agregar_circulo((250, 0), 15)
    lc = b.agregar_linea((265, 0), (270, 30))
    b.agregar_restriccion("coincidente", [b.curvas[lc].p1, c4])
    b.agregar_restriccion("tangente", [lc, c4])                       # extremo de la línea sobre el círculo (B-561)
    return b, v, b.curvas[r[1]].p2


def splines():
    """Línea → spline de ajuste (Tangente) → arco (Curvatura, G2) y una segunda spline tangente a la primera."""
    b, v = Boceto(), {}
    ln = b.agregar_linea((-40, 0), (0, 0))
    v[b.agregar_cota("distancia", [ln], "40")] = 40
    b.agregar_restriccion("horizontal", [ln])
    b.agregar_restriccion("fijo", [b.curvas[ln].p1])
    s1 = b.agregar_spline([(0, 1), (20, 8), (40, 5), (60, 15)])
    b.agregar_restriccion("coincidente", [b.curvas[ln].p2, b.curvas[s1].pts[0]])
    b.agregar_restriccion("tangente", [ln, s1])
    a = b.agregar_arco_centro((60, 40), (61, 15), (85, 40))
    b.agregar_restriccion("coincidente", [b.curvas[s1].pts[-1], b.curvas[a].inicio])
    b.agregar_restriccion("curvatura", [s1, a])
    s2 = b.agregar_spline([(86, 41), (100, 60), (120, 55)])
    b.agregar_restriccion("coincidente", [b.curvas[a].fin, b.curvas[s2].pts[0]])
    b.agregar_restriccion("tangente", [a, s2])
    s3 = b.agregar_spline([(121, 56), (140, 40), (160, 45)])
    b.agregar_restriccion("coincidente", [b.curvas[s2].pts[-1], b.curvas[s3].pts[0]])
    b.agregar_restriccion("tangente", [s2, s3])
    return b, v, b.curvas[s1].pts[2]


def poligonos():
    """Polígonos circunscritos (los que llevan la restricción `poligono`, `_poligono`) con su cota de lado."""
    from omnicad.restricciones.boceto_crear import agregar_poligono
    b, v = Boceto(), {}
    for i in range(3):
        ls, _ = agregar_poligono(b, (i * 100, 0), 40, 6 + i, 0.3 * i, circunscrito=True)
        v[b.agregar_cota("distancia", [ls[0]], "30")] = 30
    return b, v, b.curvas[ls[2]].p1


def desfases():
    """Rectángulo con un empalme y su desfase simétrico (Desfase de Fusion): distancias ligadas, extremos y cotas."""
    b, v = Boceto(), {}
    pts = [(0, 0), (80, 0), (80, 50), (0, 50)]
    r = [b.agregar_linea(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    for i in range(4):
        b.agregar_restriccion("coincidente", [b.curvas[r[i]].p2, b.curvas[r[(i + 1) % 4]].p1])
    for i, t in enumerate(("horizontal", "vertical", "horizontal", "vertical")):
        b.agregar_restriccion(t, [r[i]])
    b.empalme(r[0], r[1], 8)
    b.desfasar(r[0], 5.0, direccion="simetrico")
    v.update({k: float(c.expresion) for k, c in b.cotas.items()})
    return b, v, b.curvas[r[2]].p1


def elipses():
    """Punto sobre elipse, tangentes a una elipse (en un extremo, libre y a un arco de elipse) y elipses iguales."""
    b, v = Boceto(), {}
    e1 = b.agregar_elipse((0, 0), (40, 0), 20)
    t = b.agregar_linea((60, 30), (20, 18))
    b.agregar_restriccion("coincidente", [b.curvas[t].p2, e1])
    b.agregar_restriccion("tangente", [t, e1])
    b.agregar_restriccion("tangente", [b.agregar_linea((-60, -24), (60, -24)), e1])
    b.agregar_restriccion("igual", [e1, b.agregar_elipse((120, 0), (150, 0), 15)])
    e3 = b.agregar_elipse((0, -100), (30, -100), 12)
    b.agregar_linea((-40, -110), (40, -90))
    b.partir(e3, (0, -88))
    arco = next(k for k, c in b.curvas.items() if c.tipo == "arco_elipse")
    b.agregar_restriccion("tangente", [b.agregar_linea((-50, -80), (50, -80)), arco])
    return b, v, b.curvas[t].p1


def desfases_elipse():
    """Desfase de una elipse: copia elipse (elegida cerca de un eje) y copia spline atada a la madre."""
    b, v = Boceto(), {}
    e = b.agregar_elipse((0, 0), (40, 0), 20)
    b.desfasar(e, 4.0, elipse=True)
    b.desfasar(b.agregar_elipse((0, -80), (40, -80), 20), 4.0)
    v.update({k: float(c.expresion) for k, c in b.cotas.items()})
    return b, v, b.curvas[e].mayor


# Sin el módulo, la quíntica la arma Python (`interpolar_spline`) y no `spline_quintica_extremos`: las dos se apartan
# ~1e-12 y, con grados de libertad sueltos, el solver termina en otra solución (0,19 mm, ya antes de la cinta). Con
# splines, la vía de Python que se compara es la del módulo cargado sin la cinta.
CON_MODULO = {"splines"}
REF_DE_LINUX = {"splines", "poligonos", "desfases"}     # con libertades sueltas: en Windows dan otra solución
ESCENARIOS = {"poligono24": poligono, "placa": lambda: placas(1), "placas6": lambda: placas(6),
              "tangencias": tangencias, "splines": splines, "poligonos": poligonos, "desfases": desfases,
              "elipses": elipses, "desfases_elipse": desfases_elipse}


def correr(nombre):
    """Lo que se compara: coordenadas y radios tras resolver, tras cada evento de arrastre y al soltar; GDL y error."""
    b, v, pid = ESCENARIOS[nombre]()
    salida = {}
    previo = resolver(b, v)
    salida["resolver"] = _estado(b, previo)
    referencia = S.foto(b)
    x0, y0 = b.coords(pid)
    for i in range(8):
        b.puntos[pid].x, b.puntos[pid].y = x0 + 0.7 * (i + 1), y0 - 0.4 * (i + 1)
        previo = resolver(b, v, arrastrado=pid, previo=previo, referencia=referencia)
        salida[f"arrastre{i}"] = _estado(b, previo)
    salida["soltar"] = _estado(b, resolver(b, v))
    salida["gdl"] = grados_de_libertad(b, v)
    return salida


def _estado(b, r):
    return {"puntos": {str(k): [p.x, p.y] for k, p in b.puntos.items()},
            "radios": {str(k): getattr(c, "radio", None) for k, c in b.curvas.items()},
            "gdl": r.gdl, "ok": r.ok}


def _comparar(a, ref, donde="", tol=TOL):
    if isinstance(ref, dict):
        assert set(a) == set(ref), donde
        for k in ref:
            _comparar(a[k], ref[k], f"{donde}/{k}", tol)
    elif isinstance(ref, list):
        assert len(a) == len(ref), donde
        for i, (x, y) in enumerate(zip(a, ref, strict=True)):
            _comparar(x, y, f"{donde}[{i}]", tol)
    elif isinstance(ref, float):
        assert abs(a - ref) <= tol, f"{donde}: {a!r} contra {ref!r} (dif {abs(a - ref):.3g})"
    else:
        assert a == ref, donde


def _linux_de_la_referencia():
    """La referencia se grabó en Ubuntu 24.04: con libertades sueltas, otro SciPy/BLAS (22.04) termina en otra solución."""
    if sys.platform != "linux":
        return False
    try:
        return 'VERSION_ID="24.04"' in Path("/etc/os-release").read_text(encoding="utf-8")
    except OSError:
        return False


def _con_rust(con, monkeypatch, nombre=None):
    if con or nombre in CON_MODULO:
        monkeypatch.delenv("OMNICAD_SIN_RUST", raising=False)
        if not hasattr(nativo.disponible(), "CintaBoceto"):
            pytest.skip("omnicad._rs sin CintaBoceto (módulo sin compilar o viejo)")
        if not con:
            monkeypatch.setattr(S._Sistema, "_compilar_cinta", _sin_cinta)
    else:
        monkeypatch.setenv("OMNICAD_SIN_RUST", "1")


def _sin_cinta(_sistema):
    return None


@pytest.mark.parametrize("con", [True, False], ids=["rust", "python"])
@pytest.mark.parametrize("nombre", list(ESCENARIOS))
def test_igual_que_la_referencia(nombre, con, monkeypatch):
    if nombre in REF_DE_LINUX and not _linux_de_la_referencia():
        # La referencia de splines, polígonos y desfases se grabó en Ubuntu 24.04; con libertades sueltas, otro SciPy/BLAS
        # termina en otra solución (Windows, Ubuntu 22.04: 0,27 mm; igual antes y después de la cinta). La equivalencia
        # Rust/Python la cubre el test de abajo.
        pytest.skip("referencia grabada en Ubuntu 24.04")
    _con_rust(con, monkeypatch, nombre)
    _comparar(correr(nombre), json.loads(REF.read_text(encoding="utf-8"))[nombre], nombre, TOL_REF)


@pytest.mark.parametrize("nombre", list(ESCENARIOS))
def test_rust_igual_que_python(nombre, monkeypatch):
    _con_rust(False, monkeypatch, nombre)
    python = correr(nombre)
    _con_rust(True, monkeypatch)
    _comparar(correr(nombre), python, nombre, TOL_RUST.get(nombre, TOL))


@pytest.mark.parametrize("armar", [poligonos, desfases, elipses, desfases_elipse],
                         ids=["poligonos", "desfases", "elipses", "desfases_elipse"])
def test_poligono_y_desfase_en_la_cinta(armar, monkeypatch):
    """El polígono regular, los desfases de rectas, arcos y elipses y las elipses ya no mandan su grupo a Python."""
    _con_rust(True, monkeypatch)
    b, v, _ = armar()
    assert all(S._Sistema(b, v, g, fusionar=True)._cinta is not None for g in S._grupos(b) if g["p"])


def test_usa_rust_y_cae_a_python(monkeypatch):
    """Con Rust, el sistema arma su cinta; sin el módulo o con OMNICAD_SIN_RUST=1, no (rige Python)."""
    _con_rust(True, monkeypatch)
    b, v, _ = poligono(6)
    g = S._grupos(b)[0]
    assert S._Sistema(b, v, g, fusionar=True)._cinta is not None
    monkeypatch.setenv("OMNICAD_SIN_RUST", "1")
    assert S._Sistema(b, v, g, fusionar=True)._cinta is None


def test_lo_que_rust_no_describe_va_por_python(monkeypatch):
    """Una spline de puntos de control no tiene descripción en Rust: su grupo entero sigue por Python."""
    _con_rust(True, monkeypatch)
    b, v = Boceto(), {}
    s = b.agregar_spline([(0, 0), (20, 15), (40, 5), (60, 20)], modo="control")
    b.agregar_restriccion("coincidente", [b.agregar_punto(30, 10), s])
    assert all(S._Sistema(b, v, g)._cinta is None for g in S._grupos(b) if g["p"])
    assert resolver(b, v).ok


def test_distancia_igual_bit_a_bit_que_math_dist(monkeypatch):
    """`math.dist` de Python 3.12 no es el `hypot` de libm (1 ulp en ~0,6 % de los casos): Rust copia su algoritmo."""
    _con_rust(True, monkeypatch)
    pts = np.random.default_rng(1).normal(size=(20000, 2)) * np.exp(np.random.default_rng(2).normal(size=(20000, 1)) * 5)
    n = len(pts)
    cinta = nativo.disponible().CintaBoceto([S._DIST] * n, [o for i in range(n) for o in (2 * i, 2 * i + 1, -1, -2)],
                                            [0.0] * n, [0.0, 0.0], 2 * n)
    assert cinta.residuos(pts.ravel().copy()).tolist() == [math.dist(p, (0.0, 0.0)) for p in pts.tolist()]


def test_jacobiano_en_el_bloque_de_salida(monkeypatch):
    """El arrastre reusa el bloque [J; diag(w)]: Rust escribe J en sus primeras filas, igual que el jacobiano nuevo."""
    _con_rust(True, monkeypatch)
    pts = np.random.default_rng(3).normal(size=(5, 2)) * 10
    cinta = nativo.disponible().CintaBoceto([S._DIST] * 5, [o for i in range(5) for o in (2 * i, 2 * i + 1, -1, -2)],
                                            [3.0] * 5, [1.0, -2.0], 10)
    x = pts.ravel().copy()
    bloque = np.zeros((5 + 10, 10))
    assert cinta.jacobiano(x, 1e-7, bloque) is None
    assert np.array_equal(bloque[:5], cinta.jacobiano(x, 1e-7)) and not bloque[5:].any()
    with pytest.raises(ValueError):
        cinta.jacobiano(x, 1e-7, np.zeros((4, 10)))


def test_lm_sin_lmder_va_por_leastsq(monkeypatch):
    """`solver._lm` llama al `_lmder` privado de scipy; si desaparece, `leastsq` da los mismos números."""
    import types
    fun = lambda x: np.array([x[0] ** 2 + x[1] - 3, x[0] - x[1] ** 3, 1e-3 * (x[0] - 1)])  # noqa: E731
    jac = lambda x: np.array([[2 * x[0], 1.0], [1.0, -3 * x[1] ** 2], [1e-3, 0.0]])  # noqa: E731
    directo = S._lm(fun, np.array([2.0, 0.5]), jac, 1e-14, 60)
    monkeypatch.setitem(sys.modules, "scipy.optimize._minpack", types.ModuleType("sin_lmder"))   # leastsq guarda el suyo
    respaldo = S._lm(fun, np.array([2.0, 0.5]), jac, 1e-14, 60)
    assert directo.x.tolist() == respaldo.x.tolist()
    assert (directo.nfev, directo.status, directo.cost) == (respaldo.nfev, respaldo.status, respaldo.cost)


@pytest.mark.parametrize("armar", [lambda: placas(2), tangencias, splines], ids=["placas2", "tangencias", "splines"])
def test_jacobiano_igual_al_de_python(armar, monkeypatch):
    """Mismos residuos y mismo jacobiano (diferencias finitas, mismos pasos) en cada grupo, sobre un cuerpo ya
    modificado por un arrastre anterior."""
    _con_rust(True, monkeypatch)
    b, v, pid = armar()
    previo = resolver(b, v)
    b.puntos[pid].x += 3.0
    resolver(b, v, arrastrado=pid, previo=previo)
    for g in S._grupos(b):
        sis = S._Sistema(b, v, g, fusionar=True)
        assert sis._cinta is not None
        x = sis.x0 + 0.01 * np.sin(np.arange(len(sis.x0)))
        np.testing.assert_allclose(sis.residuos(x), np.concatenate([f(x) for f in sis.terminos]), rtol=0, atol=1e-12)
        cinta = sis._cinta
        for h in (1e-7, S.PASO_JACOBIANO_LM):
            sis._cinta = cinta
            rapido = S._jacobiano(sis, x, h)
            sis._cinta = None
            lento = S._jacobiano(sis, x, h)
            assert np.abs(rapido - lento).max() <= 1e-6, h      # 1 ulp del residuo / h


def _sobre_spline(grado):
    """Tres puntos sobre una spline de ajuste, una cota de distancia a ella y una línea perpendicular (R5)."""
    b, v = Boceto(), {}
    s = b.agregar_spline([(0, 0), (20, 15), (40, 5), (60, 20), (80, 0), (100, 10)])
    b.curvas[s].grado = grado
    for x, y in ((10, 9), (50, 13), (90, 4)):
        b.agregar_restriccion("coincidente", [b.agregar_punto(x, y), s])
    v[b.agregar_cota("distancia", [b.agregar_punto(30, 30), s], "12")] = 12
    b.agregar_restriccion("perpendicular", [b.agregar_linea((-30, 20), (-20, 40)), s])
    return b, v, b.curvas[s].pts[2]


@pytest.mark.parametrize("armar", [lambda: _sobre_spline(3), lambda: _sobre_spline(5)], ids=["cubica", "quintica"])
def test_spline_en_la_cinta(armar, monkeypatch):
    """Punto sobre spline, distancia y perpendicular a una spline entran en la cinta. Rust interpola la
    spline por su cuenta (redondeo ~1e-11), así que se compara con tolerancia (Gerardo, 2026-12-04): el mismo
    arrastre de un boceto ya resuelto da lo mismo con y sin cinta."""
    salidas = []
    for con in (True, False):
        _con_rust(con, monkeypatch, "splines")
        b, v, pid = armar()
        monkeypatch.setattr(S._Sistema, "_compilar_cinta", _sin_cinta)
        previo = resolver(b, v)
        monkeypatch.undo()
        _con_rust(con, monkeypatch, "splines")
        assert all((S._Sistema(b, v, g, fusionar=True)._cinta is not None) == con for g in S._grupos(b) if g["p"])
        x0, y0 = b.coords(pid)
        for i in range(4):
            b.puntos[pid].x, b.puntos[pid].y = x0 + 0.7 * (i + 1), y0 - 0.4 * (i + 1)
            previo = resolver(b, v, arrastrado=pid, previo=previo)
            assert previo.ok
        salidas.append({k: (p.x, p.y) for k, p in b.puntos.items()})
    assert max(math.dist(salidas[0][k], salidas[1][k]) for k in salidas[1]) < 1e-6


def splines_cerradas():
    """RS-R4: splines de ajuste cerradas, cúbica y quíntica, con un punto encima y una cota de distancia a cada una."""
    b, v = Boceto(), {}
    for grado, oy in ((3, 0), (5, 80)):
        s = b.agregar_spline([(0, oy), (30, oy + 20), (60, oy + 5), (40, oy - 25)], grado=grado, cerrada=True)
        b.agregar_restriccion("coincidente", [b.agregar_punto(28, oy + 19), s])
        v[b.agregar_cota("distancia", [b.agregar_punto(80, oy + 30), s], "15")] = 15
    return b, v, b.curvas[s].pts[1]


def splines_manijas():
    """RS-R4: splines con manijas (de tangente, y de tangente con curvatura), cúbica y quíntica, tangentes a una línea
    en su extremo."""
    b, v = Boceto(), {}
    for grado, oy in ((3, 0), (5, 80)):
        ln = b.agregar_linea((-40, oy), (0, oy))
        b.agregar_restriccion("horizontal", [ln])
        s = b.agregar_spline([(0, oy + 1), (20, oy + 8), (40, oy + 5), (60, oy + 15)], grado=grado)
        b.agregar_restriccion("coincidente", [b.curvas[ln].p2, b.curvas[s].pts[0]])
        b.agregar_restriccion("tangente", [ln, s])
        b.activar_manija(s, b.curvas[s].pts[1], angulo=20)
        b.activar_manija(s, b.curvas[s].pts[2], curvatura=0.01)
    return b, v, b.curvas[s].pts[3]


def tangencias_generales():
    """RS-R4: tangencias de contacto general (sin extremo común): círculo–elipse, elipse–elipse, spline–círculo y arco
    de elipse–círculo."""
    b, v = Boceto(), {}
    ci = b.agregar_circulo((0, 0), 8)
    e1 = b.agregar_elipse((20, 12), (40, 12), 10, ejes=False)
    b.agregar_restriccion("tangente", [ci, e1])
    e2 = b.agregar_elipse((66, 12), (80, 12), 6, ejes=False)
    b.agregar_restriccion("tangente", [e1, e2])
    s = b.agregar_spline([(0, -40), (20, -25), (40, -35), (60, -20)])
    b.agregar_restriccion("tangente", [s, b.agregar_circulo((30, -14), 8)])
    e3 = b.agregar_elipse((0, -100), (30, -100), 12, ejes=False)
    b.agregar_linea((-40, -110), (40, -90))
    b.partir(e3, (0, -88))
    arco = next(k for k, c in b.curvas.items() if c.tipo == "arco_elipse")
    b.agregar_restriccion("tangente", [arco, b.agregar_circulo((0, -80), 7)])
    return b, v, b.curvas[e2].centro


def desfases_madre():
    """RS-R4: desfases con madre spline (cúbica y quíntica) y arco de elipse."""
    b, v = Boceto(), {}
    b.desfasar(b.agregar_spline([(0, 0), (30, 20), (60, 5), (90, 25)]), 4.0)
    s5 = b.agregar_spline([(0, 60), (30, 80), (60, 65), (90, 85)], grado=5)
    b.desfasar(s5, 4.0)
    e = b.agregar_elipse((0, -100), (30, -100), 12, ejes=False)
    b.agregar_linea((-40, -110), (40, -90))
    b.partir(e, (0, -88))
    b.desfasar(next(k for k, c in b.curvas.items() if c.tipo == "arco_elipse"), 3.0)
    v.update({k: float(c.expresion) for k, c in b.cotas.items()})
    return b, v, b.curvas[s5].pts[1]


@pytest.mark.parametrize("armar", [splines_cerradas, splines_manijas, tangencias_generales, desfases_madre],
                         ids=["cerradas", "manijas", "tangencias", "desfases"])
def test_rsr4_en_la_cinta_igual_que_python(armar, monkeypatch):
    """RS-R4: splines cerradas o con manijas, tangencias de contacto general y desfases con madre spline o arco de
    elipse van por la cinta y, arrastrando un boceto ya resuelto, dan lo mismo que Python (con tolerancia: Rust
    interpola las splines por su cuenta, como en `test_spline_en_la_cinta`). El desfase de una spline deja libre el
    parámetro de cada punto desfasado: el arrastre se corre ~4e-6 mm por esa holgura, con la solución de Rust
    cumpliendo las ecuaciones de Python. La comparación es a 10 × `TOLERANCIA` (la del solver): dos soluciones
    buenas ya difieren en ese orden y cambia con el procesador («cerradas»: 0,3e-6 a 1,5e-6 mm)."""
    salidas, residuos = [], []
    for con in (True, False):
        _con_rust(con, monkeypatch, "splines")
        b, v, pid = armar()
        monkeypatch.setattr(S._Sistema, "_compilar_cinta", _sin_cinta)
        previo = resolver(b, v)
        monkeypatch.undo()
        _con_rust(con, monkeypatch, "splines")
        assert all((S._Sistema(b, v, g, fusionar=True)._cinta is not None) == con for g in S._grupos(b) if g["p"])
        x0, y0 = b.coords(pid)
        for i in range(4):
            b.puntos[pid].x, b.puntos[pid].y = x0 + 0.7 * (i + 1), y0 - 0.4 * (i + 1)
            previo = resolver(b, v, arrastrado=pid, previo=previo)
            assert previo.ok
        salidas.append({k: (p.x, p.y) for k, p in b.puntos.items()})
        monkeypatch.setattr(S._Sistema, "_compilar_cinta", _sin_cinta)
        sistemas = [S._Sistema(b, v, g, fusionar=True) for g in S._grupos(b) if g["p"]]
        residuos.append(max(np.abs(sis.residuos(sis.x0)).max() for sis in sistemas))
        monkeypatch.undo()
    assert max(math.dist(salidas[0][k], salidas[1][k]) for k in salidas[1]) < 10 * S.TOLERANCIA
    assert residuos[0] <= 10 * residuos[1] + 1e-9      # la solución de Rust cumple las ecuaciones de Python


if __name__ == "__main__":
    ref = {k: correr(k) for k in ESCENARIOS if k not in CON_MODULO}
    S._Sistema._compilar_cinta = _sin_cinta
    os.environ.pop("OMNICAD_SIN_RUST", None)
    ref.update({k: correr(k) for k in CON_MODULO})
    REF.write_text(json.dumps({k: ref[k] for k in ESCENARIOS}, separators=(",", ":")), encoding="utf-8")
    print("grabado", REF, "OMNICAD_SIN_RUST =", os.environ.get("OMNICAD_SIN_RUST"))
