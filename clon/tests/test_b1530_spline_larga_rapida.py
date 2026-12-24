"""B-1530: cambiar la cota del desfase de una spline larga (150 puntos) tardaba 5,8 s: en cada columna del jacobiano se armaba
dos veces la clave de caché de la spline (todas sus coordenadas) y los polos movidos pasaban a tuplas y de vuelta a arrays.
Además, si nada más usa la copia del desfase, sus puntos ya no se resuelven: se calculan desde la madre (`_desfases_directos`)."""
import math

import numpy as np
import pytest

from omnicad import api
from omnicad.restricciones import boceto_geometria as G
from omnicad.restricciones import solver as S
from omnicad.restricciones import solver_desfase as SD
from omnicad.restricciones.boceto import Boceto
from omnicad.restricciones.boceto_desfase import _normales
from omnicad.restricciones.boceto_geometria import sensibilidad_spline
from omnicad.restricciones.solver import foto, resolver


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
    monkeypatch.setattr(S, "_desfases_de", lambda *a: [])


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
    assert S._Sistema(b1, {cota: 4.0}, S._grupos(b1)[0], fusionar=True, derivar=True, desfases="calculadas").directas   # va por la vía nueva
    monkeypatch.setattr(S, "_desfases_de", lambda *a: [])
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
    sis = S._Sistema(b, {cota: 4.0, largo: 12.0}, S._grupos(b)[0], fusionar=True, derivar=True, desfases="calculadas")
    assert not sis.directas
    assert resolver(b, {cota: 4.0, largo: 12.0}).ok
    assert math.isclose(math.dist(b.coords(extremo), b.coords(copia.pts[0])), 12.0, abs_tol=1e-6)


@pytest.mark.parametrize("falla", ["excepcion", "no_finito"])
def test_si_la_via_de_las_copias_falla_cae_al_sistema_entero(monkeypatch, falla):
    if falla == "excepcion":
        def romper(self, solas):
            raise RuntimeError("roto")
        monkeypatch.setattr(S._Sistema, "_desfases_directos", romper)
    else:
        original = S._Sistema.copias
        monkeypatch.setattr(S._Sistema, "copias", lambda self, x: {p: (math.nan, math.nan) for p in original(self, x)})
    b, madre, r = _cambiar_cota("libre", n=20)
    assert r.ok and all(math.isfinite(v) for p in b.puntos for v in b.coords(p))


# ---- algo usa la copia, o se arrastra la madre (`solver_desfase`): la copia se lee de su madre

def _usado(que, n=24):
    """(boceto, madre, copia, valores): un desfase de 3 con algo que usa la copia."""
    b, madre, cota = _boceto(n)
    copia = next(i for i in b.curvas if i != madre)
    valores = {cota: 3.0}
    m, q = b.curvas[madre].pts, b.curvas[copia].pts
    if que == "arco":                  # un arco en cada punta, de la madre a la copia
        for k in (0, -1):
            (ax, ay), (zx, zy) = b.coords(m[k]), b.coords(q[k])
            c = b.agregar_punto((ax + zx) / 2, (ay + zy) / 2)
            b.agregar_arco_centro(c, m[k], q[k]) if k == 0 else b.agregar_arco_centro(c, q[k], m[k])
    elif que == "clavado":             # un punto de la copia pegado a un punto fijo: la madre tiene que acomodarse
        p = b.agregar_punto(*b.coords(q[n // 2]))
        b.agregar_restriccion("fijo", [p])
        b.agregar_restriccion("coincidente", [q[n // 2], p])
    else:                              # una cota a un punto suelto o fijo
        e = b.agregar_punto(-10.0, 1.0)
        if que == "punto_fijo":
            b.agregar_restriccion("fijo", [e])
        valores[b.agregar_cota("distancia", [e, q[0]], "1")] = math.dist(b.coords(e), b.coords(q[0]))
    assert resolver(b, valores).ok
    return b, madre, copia, valores


def _espiar(monkeypatch):
    """Cuántas veces `solver_desfase` dio resultado."""
    hechas, original = [], SD.resolver

    def espia(*a, **k):
        salida = original(*a, **k)
        hechas.append(salida is not None)
        return salida
    monkeypatch.setattr(SD, "resolver", espia)
    return hechas


def _sin_via(monkeypatch):
    monkeypatch.setattr(S, "_desfases_de", lambda *a: [])


def _cambio(b, madre, valores):
    b.puntos[b.curvas[madre].pts[8]].y += 2       # la madre ya modificada por un paso anterior
    cota = next(k for k, c in b.cotas.items() if c.tipo == "desfase")
    r = resolver(b, {**valores, cota: 4.0})
    assert r.ok, r.mensaje
    return r


@pytest.mark.parametrize("que", ["cota", "arco", "punto_fijo"])
def test_lo_que_usa_la_copia_da_lo_mismo_que_el_sistema_entero(monkeypatch, que):
    hechas = _espiar(monkeypatch)
    b1, madre, _c, valores = _usado(que)
    r1 = _cambio(b1, madre, valores)
    assert hechas and all(hechas)          # fue por la vía nueva
    _sin_via(monkeypatch)
    b2, madre, _c, valores = _usado(que)
    r2 = _cambio(b2, madre, valores)
    a, c = _coords(b1), _coords(b2)
    assert max(abs(np.subtract(a[p], c[p])).max() for p in a) < 1e-4
    assert (r1.gdl, r1.determinadas) == (r2.gdl, r2.determinadas)


def test_la_copia_clavada_cuenta_los_grados_y_lo_determinado(monkeypatch):
    """Acá la madre se mueve 1 mm: las dos resoluciones llegan al mismo cambio mínimo (el valle es plano: las coordenadas
    difieren hasta ~0,02 mm), con los mismos grados de libertad y el punto clavado como determinado."""
    movido, resultados = [], []
    for via in (True, False):
        if not via:
            _sin_via(monkeypatch)
        b, madre, copia, valores = _usado("clavado")
        antes = _coords(b)
        r = _cambio(b, madre, valores)
        antes[b.curvas[madre].pts[8]] = (antes[b.curvas[madre].pts[8]][0], antes[b.curvas[madre].pts[8]][1] + 2)
        movido.append(sum(math.dist(antes[p], b.coords(p)) ** 2 for p in b.curvas[madre].pts))
        resultados.append((r.gdl, r.determinadas, b.curvas[copia].pts[12] in r.determinadas))
    assert resultados[0] == resultados[1] and resultados[0][2]
    assert math.isclose(movido[0], movido[1], rel_tol=1e-3)


def _arrastrar(b, valores, pid, r, eventos=3, referencia=None):
    for _ in range(eventos):
        x, y = b.coords(pid)
        b.puntos[pid].x, b.puntos[pid].y = x + 0.1, y + 0.4
        r = resolver(b, valores, arrastrado=pid, previo=r, referencia=referencia)
        assert r.ok, r.mensaje
    return r


@pytest.mark.parametrize("que", ["punto_fijo", "clavado"])
def test_arrastrar_la_madre_con_algo_atado_a_la_copia(monkeypatch, que):
    hechas = _espiar(monkeypatch)
    salidas = []
    for via in (True, False):
        if not via:
            # con el punto clavado a 6 puntos del arrastrado, 24 en total, el paso no converge: cae al sistema entero
            assert hechas == ([True] * 3 if que == "punto_fijo" else [False])     # falló: no insiste
            _sin_via(monkeypatch)
        b, madre, _c, valores = _usado(que)
        r = resolver(b, valores)
        hechas.clear()
        _arrastrar(b, valores, b.curvas[madre].pts[6], r, referencia=foto(b))
        salidas.append(_coords(b))
    # con el punto clavado las dos ramas van por el sistema entero, que corta antes de converger: para en uno de
    # dos puntos a ~5e-4 mm y el redondeo decide cuál (mover la entrada 1e-15 mm alcanza; en Windows daba 4,9e-4)
    tope = 1e-4 if que == "punto_fijo" else 1e-3
    assert max(abs(np.subtract(salidas[0][p], salidas[1][p])).max() for p in salidas[0]) < tope


def _minimo_exacto(b, madre, copia, valores, pid, destino):
    """Aparte del solver: Gauss-Newton con derivada por diferencias del cambio mínimo de (madre, copia) con el punto `pid`
    de la copia en `destino`."""
    mp, qp = b.curvas[madre].pts, b.curvas[copia].pts
    m0, q0 = np.array([b.coords(p) for p in mp]), np.array([b.coords(p) for p in qp])

    def q_de(m):
        for p, (x, y) in zip(mp, m, strict=True):
            b.puntos[p].x, b.puntos[p].y = float(x), float(y)
        s = S._Sistema(b, valores, S._grupos(b)[0], desfases="calculadas")
        puntos = s.copias(s.x0)
        return np.array([puntos[p] for p in qp])

    m = m0.copy()
    k = 2 * qp.index(pid)                            # B-2011: se tira de la copia: q[pid](m) = destino, exacto
    libres = list(range(2 * len(mp)))
    for _ in range(30):
        q = q_de(m)
        J = np.zeros((q.size, len(libres)))
        for c, i in enumerate(libres):
            otra = m.ravel().copy()
            otra[i] += 1e-6
            J[:, c] = (q_de(otra.reshape(-1, 2)) - q).ravel() / 1e-6
        resto = np.concatenate([(m - m0).ravel()[libres], (q - q0).ravel()])
        M = np.vstack([np.eye(len(libres)), J])
        A, falta = J[k:k + 2], q.ravel()[k:k + 2] - destino
        M, resto = np.delete(M, [len(libres) + k, len(libres) + k + 1], 0), np.delete(resto, [len(libres) + k, len(libres) + k + 1])
        kkt = np.block([[M.T @ M, A.T], [A, np.zeros((2, 2))]])
        paso = np.linalg.solve(kkt, -np.concatenate([M.T @ resto, falta]))[:len(libres)]
        plano = m.ravel().copy()
        plano[libres] += paso
        m = plano.reshape(-1, 2)
        if np.abs(paso).max() < 1e-7:
            break
    q = q_de(m)
    for p, (x, y) in zip([*mp, *qp], [*m0, *q0], strict=True):
        b.puntos[p].x, b.puntos[p].y = float(x), float(y)
    return m, q


def _solo_se_mueve_lo_arrastrado(b, madre, valores, pid, destino, r, hechas):
    """Arrastra `pid` de la madre a `destino`: los otros puntos de la madre no se mueven, cada copia es el desfase de su
    madre y soltar (resolver entero) deja exactamente lo que se veía."""
    quietos = {p: b.coords(p) for p in b.curvas[madre].pts if p != pid}
    b.puntos[pid].x, b.puntos[pid].y = map(float, destino)
    r = resolver(b, valores, arrastrado=pid, previo=r)
    assert r.ok and hechas == [True] and "sigue" not in r.hess_desfase
    assert math.dist(b.coords(pid), destino) < 1e-6
    assert max(math.dist(b.coords(p), xy) for p, xy in quietos.items()) < 1e-3
    for directa in _directas(b, valores):
        assert np.abs(np.array([b.coords(p) for p in directa[1]]) - _desfasada(b, valores, directa)).max() < 1e-4
    visto = _coords(b)
    assert resolver(b, valores, previo=r).ok
    assert set(_coords(b)) == set(visto)             # soltar no rehace ninguna copia
    assert max(math.dist(b.coords(p), xy) for p, xy in visto.items()) < 0.05


@pytest.mark.parametrize("cerrada", [False, True])
def test_arrastrar_la_madre_la_deja_quieta_y_la_copia_queda_como_al_soltar(monkeypatch, cerrada):
    """B-2063: la copia no tira de su madre. Antes se repartía el cambio entre las dos (los otros puntos se corrían)."""
    b, madre, cota = _boceto(24, cerrada=cerrada)
    valores = {cota: 3.0}
    b.puntos[b.curvas[madre].pts[5]].y += 1       # la madre ya modificada por un paso anterior
    r = resolver(b, valores)
    pid = b.curvas[madre].pts[0 if not cerrada else 9]
    destino = np.add(b.coords(pid), (0.1, 0.4))
    _solo_se_mueve_lo_arrastrado(b, madre, valores, pid, destino, r, _espiar(monkeypatch))


@pytest.mark.parametrize("cerrada", [False, True])
def test_b2011_arrastrar_un_punto_de_la_copia_da_el_cambio_minimo_exacto(monkeypatch, cerrada):
    """Iba por el sistema entero, que corta antes de converger y tarda 5 a 10 veces más."""
    b, madre, cota = _boceto(24, cerrada=cerrada)
    copia = next(i for i in b.curvas if i != madre)
    valores = {cota: 3.0}
    b.puntos[b.curvas[madre].pts[5]].y += 1       # la madre ya modificada por un paso anterior
    r = resolver(b, valores)
    pid = b.curvas[copia].pts[9]
    destino = np.add(b.coords(pid), (0.1, 0.4))
    m, q = _minimo_exacto(b, madre, copia, valores, pid, destino)
    hechas = _espiar(monkeypatch)
    b.puntos[pid].x, b.puntos[pid].y = map(float, destino)
    assert resolver(b, valores, arrastrado=pid, previo=r).ok and hechas == [True]
    assert math.dist(b.coords(pid), destino) < 1e-6
    a = np.array([b.coords(p) for p in b.curvas[madre].pts + b.curvas[copia].pts])
    assert np.abs(a - np.vstack([m, q])).max() < 1e-4


def test_b2011_con_una_cota_de_angulo_en_la_parte_el_arrastre_no_resuelve_el_sistema_entero(monkeypatch):
    b, madre, cota = _boceto(30)
    fin = b.coords(b.curvas[madre].pts[-1])
    lineas = [b.agregar_linea(b.curvas[madre].pts[-1], (fin[0] + dx, fin[1] + dy)) for dx, dy in ((20, 0), (14, 14))]
    valores = {cota: 3.0, b.agregar_cota("angulo", lineas, "45"): 45.0}
    r = resolver(b, valores)
    assert r.ok, r.mensaje
    monkeypatch.setattr(S, "_resolver_grupo", lambda *a, **k: pytest.fail("se resolvió el sistema entero"))
    _arrastrar(b, valores, b.curvas[madre].pts[7], r, referencia=foto(b))


def test_la_cota_y_el_arrastre_no_resuelven_el_sistema_entero(monkeypatch):
    b, madre, _c, valores = _usado("cota", n=150)
    monkeypatch.setattr(S, "_resolver_grupo", lambda *a, **k: pytest.fail("se resolvió el sistema entero"))
    r = _cambio(b, madre, valores)
    _arrastrar(b, {**valores, next(k for k, c in b.cotas.items() if c.tipo == "desfase"): 4.0}, b.curvas[madre].pts[70], r, 2)


@pytest.mark.parametrize("que", ["cota", "clavado"])
def test_en_un_boceto_grande_el_evento_corta_por_tiempo_cumpliendo_y_no_resuelve_el_sistema_entero(monkeypatch, que):
    b, madre, _c, valores = _usado(que, n=200)
    r = resolver(b, valores)
    assert r.ok, r.mensaje
    monkeypatch.setattr(SD, "PLAZO_ARRASTRE", 0.0)       # corta apenas cumple, sin depender de lo que tarde la máquina
    monkeypatch.setattr(S, "_resolver_grupo", lambda *a, **k: pytest.fail("se resolvió el sistema entero"))
    pid, ref = b.curvas[madre].pts[70], foto(b)
    r = _arrastrar(b, valores, pid, r, referencia=ref)
    assert "no" not in r.hess_desfase and "sigue" in r.hess_desfase
    for directa in _directas(b, valores):
        assert np.abs(np.array([b.coords(p) for p in directa[1]]) - _desfasada(b, valores, directa)).max() < 1e-4


def _cadena(n=12, acomodo=2):
    """(boceto, madre, [copia, copia de la copia], valores) con la madre ya modificada por un paso anterior."""
    b, madre, cota = _boceto(n)
    b.acomodo = acomodo
    primera = next(i for i in b.curvas if i != madre)
    segunda = b.desfase(primera, 2)[0]
    valores = {cota: 3.0, max(k for k, c in b.cotas.items() if c.tipo == "desfase"): 2.0}
    b.puntos[b.curvas[madre].pts[5]].y += 1
    assert resolver(b, valores).ok
    return b, madre, [primera, segunda], valores


def _desfasada(b, valores, directa):
    """Los puntos que la copia de `directa` tiene que tener según su madre tal como está, sin pasar por el solver."""
    madre, _pids, ts, lado, d = directa
    C, N = _normales(b.primitiva_propia(madre), ts)
    return C + lado * d * N


def _directas(b, valores):
    return [h[2] for h in S._desfases_de(b, valores, list(b.restricciones.values()), list(b.cotas.values()), set())]


@pytest.mark.parametrize("acomodo", [1, 2])
def test_arrastrar_la_madre_de_un_desfase_de_un_desfase_la_deja_quieta(monkeypatch, acomodo):
    b, madre, _copias, valores = _cadena(acomodo=acomodo)
    r = resolver(b, valores)
    pid = b.curvas[madre].pts[0]
    destino = np.add(b.coords(pid), (0.1, 0.4))
    monkeypatch.setattr(S, "_resolver_grupo", lambda *a, **k: pytest.fail("se resolvió el sistema entero"))
    _solo_se_mueve_lo_arrastrado(b, madre, valores, pid, destino, r, _espiar(monkeypatch))


# 12 mm: la primera copia se rehace arrastrando y corre los t de la segunda (quedaba 0,17 mm fuera hasta soltar)
@pytest.mark.parametrize("punto, direccion", [(8, (0.6, 0.8)), (8, (1, 0)), (5, (-0.8, 0.6))])
def test_b2149_soltar_un_tiron_no_cambia_lo_que_se_veia(punto, direccion):
    b, madre, _copias, valores = _cadena()
    r, ref = resolver(b, valores), foto(b)
    pid = b.curvas[madre].pts[punto]
    quietos = {p: b.coords(p) for p in b.curvas[madre].pts if p != pid}
    x, y = b.coords(pid)
    for i in range(1, 13):
        b.puntos[pid].x, b.puntos[pid].y = x + direccion[0] * i, y + direccion[1] * i
        r = resolver(b, valores, arrastrado=pid, previo=r, referencia=ref)
        assert r.ok, r.mensaje
    assert max(math.dist(b.coords(p), xy) for p, xy in quietos.items()) < 1e-3
    visto = _coords(b)
    assert resolver(b, valores, previo=r).ok and set(_coords(b)) == set(visto)
    assert max(math.dist(b.coords(p), xy) for p, xy in visto.items()) < 0.05


def test_b2063_mover_un_punto_sin_resultado_previo_tampoco_corre_la_madre():
    """El camino de `move_sketch_point` (sistema entero, sin `previo`)."""
    b, madre, cota = _boceto(24)
    assert resolver(b, {cota: 3.0}).ok
    pid = b.curvas[madre].pts[8]
    quietos = {p: b.coords(p) for p in b.curvas[madre].pts if p != pid}
    b.puntos[pid].x += 3
    assert resolver(b, {cota: 3.0}, arrastrado=pid).ok
    assert max(math.dist(b.coords(p), xy) for p, xy in quietos.items()) < 1e-3


def test_al_rehacer_una_copia_que_es_madre_su_hija_usa_su_distancia():
    """La distancia de la hija se medía contra la madre ya rehecha (t corridos) y quedaba 0,04 mm fuera."""
    b, madre, _copias, valores = _cadena(acomodo=3)
    p = b.puntos[b.curvas[madre].pts[5]]
    p.x, p.y = p.x - 8, p.y + 6
    assert resolver(b, valores).ok
    for directa in _directas(b, valores):
        assert np.abs(np.array([b.coords(q) for q in directa[1]]) - _desfasada(b, valores, directa)).max() < 0.01


def test_b2063_la_copia_sujeta_sigue_tirando_de_la_madre():
    b, madre, copias, valores = _cadena()
    pid = b.curvas[madre].pts[5]
    assert len(S._copias_sueltas(b, valores, pid)) == 2
    assert not S._copias_sueltas(b, valores, b.curvas[copias[1]].pts[3])     # se tira de la segunda: ninguna es libre
    fijo = b.agregar_punto(*b.coords(b.curvas[copias[0]].pts[9]))
    b.agregar_restriccion("coincidente", [fijo, b.curvas[copias[0]].pts[9]])
    b.agregar_restriccion("fijo", [fijo])
    assert [p for _r, p in S._copias_sueltas(b, valores, pid)] == [b.curvas[copias[1]].pts]   # la hija sí es libre
    b.agregar_restriccion("fijo", [b.curvas[copias[1]].pts[0]])
    assert not S._copias_sueltas(b, valores, pid)


def test_la_cota_de_un_desfase_de_un_desfase_no_resuelve_el_sistema_entero(monkeypatch):
    """Antes: 9 a 12 s por cada cambio de cota, también con 4 puntos."""
    b, madre, copias, valores = _cadena()
    punta = b.curvas[copias[1]].pts[0]
    fijo = b.agregar_punto(-10.0, 1.0)
    b.agregar_restriccion("fijo", [fijo])
    cota = b.agregar_cota("distancia", [fijo, punta], "1")
    valores[cota] = math.dist(b.coords(fijo), b.coords(punta))
    hechas = _espiar(monkeypatch)
    monkeypatch.setattr(S, "_resolver_grupo", lambda *a, **k: pytest.fail("se resolvió el sistema entero"))
    r = resolver(b, {**valores, min(valores): 3.5})
    assert r.ok and hechas == [True], r.mensaje
    assert r.gdl == 2 * len(b.curvas[madre].pts) - 1            # la cota sobre la segunda copia le quita uno a la madre
    assert math.isclose(math.dist(b.coords(fijo), b.coords(punta)), valores[cota], abs_tol=1e-4)


def test_un_punto_clavado_en_la_segunda_copia_cuenta_como_determinado(monkeypatch):
    b, _madre, copias, valores = _cadena()
    punto = b.curvas[copias[1]].pts[6]
    fijo = b.agregar_punto(*b.coords(punto))
    b.agregar_restriccion("fijo", [fijo])
    b.agregar_restriccion("coincidente", [punto, fijo])
    hechas = _espiar(monkeypatch)
    r = resolver(b, valores)
    assert r.ok and hechas == [True] and punto in r.determinadas


def test_copias_que_hacen_un_ciclo_no_van_por_la_via_rapida():
    b, _madre, (primera, segunda), valores = _cadena(6)
    uno, dos = _directas(b, valores)
    assert SD._en_orden(b, [dos, uno]) == [uno, dos]            # la madre antes, vengan como vengan
    assert SD._en_orden(b, [(segunda, *uno[1:]), (primera, *dos[1:])]) is None


@pytest.mark.parametrize("donde", ["cota", "arrastre"])
def test_si_el_resolvedor_reducido_falla_rige_el_sistema_entero(monkeypatch, donde):
    b, madre, _c, valores = _usado("cota", n=12)

    def romper(*a, **k):
        raise RuntimeError("roto")
    monkeypatch.setattr(SD, "_Copia", romper)
    r = _cambio(b, madre, valores)
    if donde == "arrastre":
        _arrastrar(b, {**valores, next(k for k, c in b.cotas.items() if c.tipo == "desfase"): 4.0}, b.curvas[madre].pts[6], r, 1)
    assert all(math.isfinite(v) for p in b.puntos for v in b.coords(p))


@pytest.mark.parametrize("cerrada", [False, True])
def test_la_adjunta_de_la_spline_es_la_traspuesta_de_su_derivada(cerrada):
    Q = [(80 * math.cos(i / 3.5), 50 * math.sin(i / 3.5) + i % 3) for i in range(20)]
    polos, _n, _p, dP = sensibilidad_spline(Q, cerrada)
    *_, producto = sensibilidad_spline(Q, cerrada, adjunta=True)
    V = np.random.default_rng(1).random((len(polos), 2, 3))
    assert np.abs(producto(V) - np.einsum("kcnd,ndr->kcr", dP, V)).max() < 1e-9


def test_una_cota_en_conflicto_sobre_la_copia_la_informa_el_sistema_entero(monkeypatch):
    b, _m, copia, valores = _usado("punto_fijo", n=12)
    q = b.curvas[copia].pts[0]
    otro = b.agregar_punto(500.0, 0.0)
    b.agregar_restriccion("fijo", [otro])
    valores[b.agregar_cota("distancia", [otro, q], "1")] = 1.0
    hechas = _espiar(monkeypatch)
    assert not resolver(b, valores).ok and hechas == [False]


def test_una_parte_grande_con_un_desfase_no_va_por_la_via_densa(monkeypatch):
    b, madre, _c, valores = _usado("cota", n=12)
    monkeypatch.setattr(SD, "MAX_AJENAS", 1)            # el punto suelto de la cota ya son 2 incógnitas ajenas
    hechas = _espiar(monkeypatch)
    _cambio(b, madre, valores)
    assert hechas == [False]


def test_una_madre_sin_derivada_exacta_deja_calcular_las_otras_copias(monkeypatch):
    """Grupo mixto: la copia usada tiene una madre que la vía reducida no admite; la otra se sigue calculando aparte."""
    b, madre, copia, valores = _usado("cota", n=12)
    otra = b.desfase(madre, -3)[0]
    valores[max(k for k, c in b.cotas.items() if c.tipo == "desfase")] = 3.0
    monkeypatch.setattr(SD, "MAX_PUNTOS_SENSIBILIDAD", 4)       # como una madre demasiado larga
    calculadas, original = [], S._Sistema.copias
    monkeypatch.setattr(S._Sistema, "copias", lambda self, x: calculadas.append(len(self.directas)) or original(self, x))
    assert resolver(b, valores).ok and 1 in calculadas and copia != otra


@pytest.mark.parametrize("que", ["cota", "arco", "arrastre", "punto_fijo", "clavado"])
def test_volver_a_resolver_no_corre_el_dibujo(que):
    """B-1981: Deshacer, Rehacer y abrir el archivo vuelven a resolver un boceto que ya cumple."""
    b, madre, _c, valores = _usado("cota" if que == "arrastre" else que, n=150)
    cota = next(k for k, c in b.cotas.items() if c.tipo == "desfase")
    m = b.curvas[madre].pts
    b.puntos[m[8]].y += 2
    valores = {**valores, cota: 4.0}
    r = resolver(b, valores)
    if que == "arrastre":          # después de soltar
        r = resolver(b, valores, previo=_arrastrar(b, valores, m[70], r, referencia=foto(b)))
    assert r.ok, r.mensaje
    antes = _coords(b)
    for _ in range(3):
        assert resolver(b, valores).ok
    assert max(math.dist(antes[p], q) for p, q in _coords(b).items()) < 1e-6


def test_deshacer_y_rehacer_con_una_cota_sobre_la_copia_muestran_lo_mismo(monkeypatch):
    s, hechas = api.Sesion(), _espiar(monkeypatch)

    def ok(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], r
        return r.get("result", {})

    ok("create_sketch", name="S", plane="XY")
    ok("draw_spline", sketch="S", points=[[i * 2.0, 10 * math.sin(i * 0.15)] for i in range(150)])
    madre = next(e for e in ok("get_sketch", sketch="S")["entities"] if e["type"] == "spline")["id"]
    ok("offset_sketch_curves", sketch="S", entity=madre, distance=3)
    suelto = ok("draw_point", sketch="S", x=-10, y=1)["points"][0]
    b = next(op for op in s.doc.operaciones if op.nombre == "S").boceto
    copia = next(i for i in b.curvas if i != madre)
    ok("add_dimension", sketch="S", type="distance", entities=[suelto, b.curvas[copia].pts[0]], value=12)
    vistas = [ok("get_sketch", sketch="S")]
    desfase = next(d for d in vistas[0]["dimensions"] if d["type"] == "offset")["id"]
    ok("edit_dimension", sketch="S", dimension=desfase, value=4)
    vistas.append(ok("get_sketch", sketch="S"))
    assert vistas[0] != vistas[1]
    for _ in range(2):
        ok("undo")
        assert ok("get_sketch", sketch="S") == vistas[0]
        ok("redo")
        assert ok("get_sketch", sketch="S") == vistas[1]
    assert hechas and all(hechas)          # la cota sobre la copia se resolvió por la vía nueva


def test_si_un_arrastre_no_converge_no_se_vuelve_a_intentar_hasta_soltar(monkeypatch):
    """Un intento fallido cuesta: repetirlo en cada evento dejaba el arrastre más lento que sin la vía nueva."""
    b, madre, _c, valores = _usado("cota", n=12)
    r = resolver(b, valores)
    llamadas = []
    monkeypatch.setattr(SD, "resolver", lambda *a, **k: llamadas.append(a[3]))       # siempre None
    pid = b.curvas[madre].pts[6]
    r = _arrastrar(b, valores, pid, r)
    assert llamadas == [pid]
    resolver(b, valores, previo=r)                 # soltar
    _arrastrar(b, valores, pid, resolver(b, valores), eventos=1)
    assert llamadas.count(pid) == 2


# ---- B-1530 (resto): arrastrar 400 puntos


def test_las_bases_de_a_muchas_dan_lo_mismo_bit_a_bit():
    from omnicad.restricciones import boceto_geometria as G
    nudos = [0.0] * 6 + [0.1, 0.1, 0.35, 0.8] + [1.0] * 6
    t = np.array([0.0, 0.05, 0.1, 0.35, 0.5, 0.999, 1.0, -0.1, 1.2])
    for d in (0, 1):
        k, N = G._bases_varias(nudos, 5, t, d)
        for j, u in enumerate(t):
            uno = G._tramo(nudos, 5, len(nudos) - 7, u)
            assert k[j] == uno and list(N[j]) == G._base_derivada(nudos, 5, u, uno, d)


@pytest.mark.parametrize("cerrada", [False, True])
def test_la_derivada_de_la_spline_es_la_de_reinterpolar(cerrada):
    b, madre, _c = _boceto(n=20, cerrada=cerrada)
    pts = np.array([b.coords(p) for p in b.curvas[madre].pts], dtype=float)
    pts[5] += (1.5, 4.0)                       # ya modificada por un paso anterior
    dP = sensibilidad_spline(pts, cerrada)[3]
    for k in (0, 5, len(pts) - 1):
        for c in (0, 1):
            h = np.zeros_like(pts)
            h[k, c] = 1e-5
            mas, menos = (np.array(sensibilidad_spline(pts + s * h, cerrada)[0]) for s in (1, -1))
            assert np.abs(dP[k, c] - (mas - menos) / 2e-5).max() < 1e-4


def test_el_arrastre_no_rearma_la_matriz_en_cada_evento(monkeypatch):
    b, madre, cota = _boceto(n=150)
    b.puntos[b.curvas[madre].pts[20]].y += 4   # ya modificada por un paso anterior
    r = resolver(b, {cota: 3.0})
    armadas, original = [], SD._Copia.derivada
    monkeypatch.setattr(SD._Copia, "derivada", lambda self, x: armadas.append(1) or original(self, x))
    vias = _espiar(monkeypatch)
    pid = b.curvas[madre].pts[75]
    x, y, ref = *b.coords(pid), foto(b)
    for i in range(1, 9):
        b.puntos[pid].x, b.puntos[pid].y = x + 0.1 * i, y + 0.15 * i
        r = resolver(b, {cota: 3.0}, arrastrado=pid, previo=r, referencia=ref)
    assert len(vias) == 8 and len(armadas) <= 2, (len(vias), len(armadas))   # antes: casi una por evento, ~150 ms cada una


def test_un_tiron_que_cruza_la_copia_no_cae_al_sistema_entero(monkeypatch):
    """Al cruzarse la copia la cola converge lineal: pasado el tope, ese evento y los que siguen iban al sistema entero."""
    def tirar(tope):
        monkeypatch.setattr(SD, "MAX_PASOS_ARRASTRE", tope)
        b, madre, cota = _boceto(n=60)
        b.puntos[b.curvas[madre].pts[5]].y += 4       # la madre ya modificada por un paso anterior
        r = resolver(b, {cota: 3.0})
        pid = b.curvas[madre].pts[30]
        x, y, ref = *b.coords(pid), foto(b)
        for i in range(1, 6):
            b.puntos[pid].x, b.puntos[pid].y = x, y + i
            r = resolver(b, {cota: 3.0}, arrastrado=pid, previo=r, referencia=ref)
            assert r.ok, r.mensaje
        return _coords(b)

    tope, hechas = SD.MAX_PASOS_ARRASTRE, _espiar(monkeypatch)
    con_tope = tirar(tope)
    assert hechas == [True] * 5          # los cinco eventos, ninguno cae al sistema entero
    convergido = tirar(200)
    assert max(math.dist(con_tope[p], convergido[p]) for p in convergido) < 0.05      # medido: 0,02 mm


def test_al_tope_no_se_escribe_un_arrastre_que_no_cumple(monkeypatch):
    monkeypatch.setattr(SD, "MAX_PASOS_ARRASTRE", 1)      # con una vuelta la cota sobre la copia todavía no cierra
    b, madre, copia, valores = _usado("punto_fijo", n=12)
    r = resolver(b, valores)
    hechas, pid = _espiar(monkeypatch), b.curvas[madre].pts[1]
    x, y = b.coords(pid)
    b.puntos[pid].x, b.puntos[pid].y = x + 2, y + 5
    r = resolver(b, valores, arrastrado=pid, previo=r, referencia=foto(b))
    (cota,) = [k for k, c in b.cotas.items() if c.tipo == "distancia"]
    medido = math.dist(*(b.coords(p) for p in b.cotas[cota].entidades))
    assert hechas == [False] and r.ok and math.isclose(medido, valores[cota], abs_tol=1e-3)


@pytest.mark.parametrize("m", [4, 13, 60])
def test_la_matriz_de_energia_vectorizada_da_los_mismos_bits_que_tramo_por_tramo(m):
    """B-1530: `_energia_quintica` arma sus tramos a la vez; la referencia, uno por uno con `_base_derivada`."""
    nudos, H2 = G._energia_quintica.__wrapped__(m)
    n = len(nudos) - 6
    esperada = np.zeros((n, n))
    for s in range(5 * m):      # los tramos del medio comparten la matriz del tramo 5 (P-185)
        t = 5 if 5 * m > 11 and 5 <= s <= 5 * m - 6 else s
        a0, a1, L = nudos[5 + t], nudos[6 + t], np.zeros((6, 6))
        for x, w in zip(G._GAUSS_X, G._GAUSS_W, strict=True):
            u, jac = 0.5 * (a0 + a1 + (a1 - a0) * x), 0.5 * (a1 - a0) * w
            for orden in (1, 2, 3):
                base = np.asarray(G._base_derivada(nudos, 5, u, 5 + t, orden))
                L += G._PESOS_ENERGIA[orden] * jac * np.outer(base, base)
        esperada[s:s + 6, s:s + 6] += L
    assert H2.toarray().tobytes() == (2 * esperada).tobytes()


def test_un_tiron_con_un_punto_de_la_copia_clavado_no_cae_al_sistema_entero(monkeypatch):
    """B-1530: en el 4.º evento el directo avanza lento y la guarda de conflicto lo abandonaba: el resto del arrastre iba
    por el sistema entero (1,5 a 3,6 s por evento). Boceto ya modificado: la copia tiene un punto pegado a uno fijo."""
    b, madre, cota = _boceto(150)
    copia = next(i for i in b.curvas if i != madre)
    q = b.curvas[copia].pts[len(b.curvas[copia].pts) // 2]
    clavo = b.agregar_punto(*b.coords(q))
    b.agregar_restriccion("fijo", [clavo])
    b.agregar_restriccion("coincidente", [q, clavo])
    valores = {cota: 3.0}
    assert resolver(b, valores).ok
    r, ref = resolver(b, valores), foto(b)
    monkeypatch.setattr(S, "_resolver_grupo", lambda *a, **k: pytest.fail("se resolvió el sistema entero"))
    pid = b.curvas[madre].pts[81]
    x, y = b.coords(pid)
    for i in range(1, 7):
        b.puntos[pid].x, b.puntos[pid].y = x, y + i
        r = resolver(b, valores, arrastrado=pid, previo=r, referencia=ref)
        assert r.ok and "no" not in r.hess_desfase
        assert math.dist(b.coords(q), b.coords(clavo)) < S.TOLERANCIA_ACEPTA_ARRASTRE
    assert math.dist(b.coords(pid), (x, y + 6)) < 1e-3


@pytest.mark.parametrize("cadena", [False, True])
def test_arrastrar_con_una_tangencia_no_resuelve_las_copias_que_nada_usa(monkeypatch, cadena):
    """B-1530: con una tangente en la madre el directo no sirve y cada evento resolvía la copia como incógnita (~1 s). La
    que nada usa queda fuera del sistema y se calcula al final. Boceto ya modificado por la tangente."""
    b, madre, cota = _boceto(40)
    copia = next(i for i in b.curvas if i != madre)
    valores = {cota: 3.0}
    if cadena:
        b.acomodo = 2
        b.desfase(copia, 2)
        valores[max(b.cotas)] = 2.0
    cima = max(b.coords(q)[1] for q in b.curvas[madre].pts[:20])
    linea = b.agregar_linea((12.0, cima + 0.3), (30.0, cima + 0.2))
    b.agregar_restriccion("tangente", [linea, madre])
    assert resolver(b, valores).ok
    r, ref = resolver(b, valores), foto(b)
    monkeypatch.setattr(S, "_resolver_sub", lambda *a, **k: pytest.fail("se resolvió con las copias de incógnitas"))
    pid = b.curvas[madre].pts[12]
    x, y = b.coords(pid)
    for i in range(1, 5):
        b.puntos[pid].x, b.puntos[pid].y = x, y + i
        r = resolver(b, valores, arrastrado=pid, previo=r, referencia=ref)
        assert r.ok
        for directa in _directas(b, valores):      # cada copia es el desfase de su madre como quedó
            copias = np.array([b.coords(q) for q in directa[1]])
            assert np.abs(copias - _desfasada(b, valores, directa)).max() < 1e-3
    assert math.dist(b.coords(pid), (x, y + 4)) < 1e-2


def test_los_polos_movidos_del_jacobiano_van_por_rust(monkeypatch):
    """B-1530: llegan como array, Rust pide tuplas y cada evaluación caía al de Boor en Python sobre todos los polos."""
    if G.nativo.disponible() is None:
        pytest.skip("sin el módulo Rust")
    polos, nudos, p = G.interpolar_spline([(i, math.sin(i)) for i in range(30)], 5)
    esperado = [G.evaluar_bspline(polos, nudos, p, None, t, 2) for t in (0.0, 0.31, 0.5, 1.0)]
    monkeypatch.setattr(G, "_de_boor", lambda *a: pytest.fail("evaluó en Python"))
    assert [G.evaluar_bspline(np.array(polos), tuple(nudos), p, None, t, 2) for t in (0.0, 0.31, 0.5, 1.0)] == esperado


def test_move_sketch_point_sobre_un_desfase_de_un_desfase_llega_y_deja_quieta_la_original():
    """B-1530: la API resolvía sin resultado previo (todo el sistema con las copias): desde 3 mm no convergía."""
    s = api.Sesion()

    def ok(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], r
        return r.get("result", {})

    def curvas():
        return {e["id"]: e for e in ok("get_sketch", sketch="S")["entities"]}

    def punto(pid):
        return next((p["x"], p["y"]) for p in ok("get_sketch", sketch="S")["points"] if p["id"] == pid)

    ok("create_sketch", name="S", plane="XY")
    ok("draw_spline", sketch="S", points=[[i * 2.0, 10 * math.sin(i * 0.15)] for i in range(12)])
    madre = next(e for e in curvas().values() if e["type"] == "spline")
    ok("offset_sketch_curves", sketch="S", entity=madre["id"], distance=3)
    copia = next(e for e in curvas().values() if e["type"] == "spline" and e["id"] != madre["id"])
    ok("offset_sketch_curves", sketch="S", entity=copia["id"], distance=2)
    ids = madre["points"]
    antes = [punto(p) for p in ids]
    x, y = antes[8]
    r = ok("move_sketch_point", sketch="S", point=ids[8], x=x + 1.8, y=y + 2.4)
    assert r["reached"], r["point"]
    assert all(math.dist(punto(p), q) < 1e-3 for k, (p, q) in enumerate(zip(ids, antes, strict=True)) if k != 8)


@pytest.mark.parametrize("que", ["solo", "tangente", "fusionados"])
def test_b1530_el_sistema_entero_deriva_el_desfase_sin_rearmar_la_madre_por_columna(que):
    """Con una tangente en la copia (o algo clavado) va el sistema entero: la derivada de «punto de la copia en su lugar»
    sale de la derivada de la copia. Antes evaluaba ese término una vez por columna de la madre (cientos)."""
    b = Boceto()
    madre = b.agregar_spline([(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(40)])
    b.desfase(madre, 3)
    copia = next(i for i in b.curvas if i != madre)
    valores = {max(b.cotas): 3.0}
    if que == "fusionados":                              # dos puntos de la madre comparten la incognita de su altura
        b.agregar_restriccion("horizontal", list(b.curvas[madre].pts[10:12]))
    if que == "tangente":
        y = max(b.coords(p)[1] for p in b.curvas[copia].pts[:20])
        b.agregar_restriccion("tangente", [b.agregar_linea((12.0, y + 0.3), (30.0, y + 0.2)), copia])
    assert resolver(b, valores).ok
    (grupo,) = S._grupos(b)
    sis = S._Sistema(b, valores, grupo, fusionar=que == "fusionados")
    madre_x = [i for p in b.curvas[madre].pts for i in sis.idx_p.get(p, ())]
    assert (len(set(madre_x)) < len(madre_x)) == (que == "fusionados")
    k, atados = next((k, f) for k, f in enumerate(sis.terminos) if "_desfase_atados" in f.__qualname__)
    llamadas = []

    def contar(x):
        llamadas.append(1)
        return atados(x)
    contar.__dict__.update(atados.__dict__)
    sis.terminos[k] = contar
    x = sis.x0
    jacobiano = S._jacobiano(sis, x)
    assert len(llamadas) <= 12, len(llamadas)
    del contar.exacta                                    # la de siempre, moviendo columna por columna
    sis._coloreo = (None, None)
    por_diferencias = S._jacobiano(sis, x)
    assert len(llamadas) > 40
    assert np.abs(jacobiano - por_diferencias).max() < 2e-3     # la spline tiene quiebres: adelante y atras ya difieren
