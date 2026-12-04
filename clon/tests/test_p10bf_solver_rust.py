# -*- coding: utf-8 -*-
"""P-10b-f (R4): los términos del solver de bocetos y su jacobiano en Rust (`omnicad._rs.CintaBoceto`).

`tests/datos/p10bf_solver_ref.json` se grabó con el solver de Python ANTES de escribir la versión Rust (método de
`docs/plan_fluidez.md`): resolver, arrastrar con `previo` y grados de libertad en bocetos con líneas, círculos, arcos y
cotas. Las dos vías (Rust y `OMNICAD_SIN_RUST=1`) tienen que dar lo mismo, con tolerancia 1e-9 mm.
La referencia se grabó en Linux: en otra plataforma el solver de antes ya se aparta hasta 3e-7 mm (medido en Windows
el 2026-12-03, con el nuevo idéntico bit a bit al anterior), así que ahí se compara con 1e-6 y vale la prueba entre vías.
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
TOL_REF = TOL if sys.platform == "linux" else 1e-6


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
    """Una pieza de chapa con casi todas las restricciones que Rust describe (sin tangencias: esas van por Python)."""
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


ESCENARIOS = {"poligono24": poligono, "placa": lambda: placas(1), "placas6": lambda: placas(6)}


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


def _con_rust(con, monkeypatch):
    if con:
        monkeypatch.delenv("OMNICAD_SIN_RUST", raising=False)
        if not hasattr(nativo.disponible(), "CintaBoceto"):
            pytest.skip("omnicad._rs sin CintaBoceto (módulo sin compilar o viejo)")
    else:
        monkeypatch.setenv("OMNICAD_SIN_RUST", "1")


@pytest.mark.parametrize("con", [True, False], ids=["rust", "python"])
@pytest.mark.parametrize("nombre", list(ESCENARIOS))
def test_igual_que_la_referencia(nombre, con, monkeypatch):
    _con_rust(con, monkeypatch)
    _comparar(correr(nombre), json.loads(REF.read_text(encoding="utf-8"))[nombre], nombre, TOL_REF)


@pytest.mark.parametrize("nombre", list(ESCENARIOS))
def test_rust_igual_que_python(nombre, monkeypatch):
    _con_rust(False, monkeypatch)
    python = correr(nombre)
    _con_rust(True, monkeypatch)
    _comparar(correr(nombre), python, nombre)


def test_usa_rust_y_cae_a_python(monkeypatch):
    """Con Rust, el sistema arma su cinta; sin el módulo o con OMNICAD_SIN_RUST=1, no (rige Python)."""
    _con_rust(True, monkeypatch)
    b, v, _ = poligono(6)
    g = S._grupos(b)[0]
    assert S._Sistema(b, v, g, fusionar=True)._cinta is not None
    monkeypatch.setenv("OMNICAD_SIN_RUST", "1")
    assert S._Sistema(b, v, g, fusionar=True)._cinta is None


def test_lo_que_rust_no_describe_va_por_python(monkeypatch):
    """Una tangencia (o una spline) no tiene descripción en Rust: el sistema entero sigue por Python."""
    _con_rust(True, monkeypatch)
    b, v = Boceto(), {}
    ln = b.agregar_linea((0, 0), (50, 0))
    c = b.agregar_circulo((20, 12), 10)
    b.agregar_restriccion("tangente", [ln, c])
    assert S._Sistema(b, v, S._grupos(b)[0])._cinta is None
    assert resolver(b, v).ok


def test_distancia_igual_bit_a_bit_que_math_dist(monkeypatch):
    """`math.dist` de Python 3.12 no es el `hypot` de libm (1 ulp en ~0,6 % de los casos): Rust copia su algoritmo."""
    _con_rust(True, monkeypatch)
    pts = np.random.default_rng(1).normal(size=(20000, 2)) * np.exp(np.random.default_rng(2).normal(size=(20000, 1)) * 5)
    n = len(pts)
    cinta = nativo.disponible().CintaBoceto([S._DIST] * n, [o for i in range(n) for o in (2 * i, 2 * i + 1, -1, -2)],
                                            [0.0] * n, [0.0, 0.0], 2 * n)
    assert cinta.residuos(pts.ravel().copy()).tolist() == [math.dist(p, (0.0, 0.0)) for p in pts.tolist()]


def test_jacobiano_igual_al_de_python(monkeypatch):
    """Mismo jacobiano (diferencias finitas, mismos pasos) en un cuerpo ya modificado por un arrastre anterior."""
    _con_rust(True, monkeypatch)
    b, v, pid = placas(2)
    previo = resolver(b, v)
    b.puntos[pid].x += 3.0
    resolver(b, v, arrastrado=pid, previo=previo)
    g = next(g for g in S._grupos(b) if pid in g["p"])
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


if __name__ == "__main__":
    REF.write_text(json.dumps({k: correr(k) for k in ESCENARIOS}, separators=(",", ":")), encoding="utf-8")
    print("grabado", REF, "OMNICAD_SIN_RUST =", os.environ.get("OMNICAD_SIN_RUST"))
