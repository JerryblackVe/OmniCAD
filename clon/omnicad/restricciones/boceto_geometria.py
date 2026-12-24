"""Boceto 2D: geometria."""
import bisect
import functools
import math

import numpy as np

from .. import nativo
from .boceto_entidades import _DOS_PI, ErrorBoceto


# ---------------------------------------------------------------- B-splines (The NURBS Book, Piegl y Tiller)
def nudos_uniformes(n_polos, grado):
    """Vector de nudos sujeto (clamped) y uniforme en [0, 1]."""
    p = min(grado, n_polos - 1)
    interiores = n_polos - p - 1
    return [0.0] * (p + 1) + [i / (interiores + 1) for i in range(1, interiores + 1)] + [1.0] * (p + 1)


def _tramo(nudos, p, n, t):
    """Índice k del tramo [u_k, u_k+1) que contiene t (fuera del dominio, el tramo extremo: así la
    evaluación extrapola el polinomio del borde)."""
    if t >= nudos[n + 1]:
        k = n
        while k > p and nudos[k] >= nudos[n + 1]:
            k -= 1
        return k
    k = bisect.bisect_right(nudos, t) - 1
    return min(max(k, p), n)


def _de_boor(ctrl, nudos, p, t):
    n = len(ctrl) - 1
    k = _tramo(nudos, p, n, t)
    d = [list(ctrl[j + k - p]) for j in range(p + 1)]
    for r in range(1, p + 1):
        for j in range(p, r - 1, -1):
            i = j + k - p
            den = nudos[i + p - r + 1] - nudos[i]
            a = (t - nudos[i]) / den if den else 0.0
            d[j] = [(1 - a) * x0 + a * x1 for x0, x1 in zip(d[j - 1], d[j], strict=True)]
    return d[p]


def _ctrl_derivada(ctrl, nudos, p):
    q = []
    for i in range(len(ctrl) - 1):
        den = nudos[i + p + 1] - nudos[i + 1]
        f = p / den if den else 0.0
        q.append([f * (b - a) for a, b in zip(ctrl[i], ctrl[i + 1], strict=True)])
    return q, nudos[1:-1], p - 1


def evaluar_bspline(polos, nudos, grado, pesos, t, derivadas=0):
    """[C, C', C''][:derivadas+1] de una B-spline (racional si hay pesos) en t. R5: con el módulo Rust
    (`bspline_evaluar`, mismas cuentas, igual bit a bit); si no está o rechaza la spline, el Python de abajo."""
    rs = nativo.disponible()
    if rs is not None and derivadas <= 2:
        try:
            if isinstance(polos, np.ndarray) and not pesos:     # los polos movidos del jacobiano: Rust pide tuplas, y en t solo
                k = _tramo(nudos, grado, len(polos) - 1, t)     # pesan los grado + 1 de su tramo (B-1530: caía al
                polos, nudos = list(map(tuple, polos[k - grado:k + 1].tolist())), nudos[k - grado:k + grado + 2]   # Python
            return rs.bspline_evaluar(polos, nudos, grado, pesos, t, derivadas)
        except (TypeError, ValueError, AttributeError):
            pass
    w = pesos if pesos and len(pesos) == len(polos) else [1.0] * len(polos)   # B-605: pesos de más (archivo externo) se ignoran
    ctrl = [(x * wi, y * wi, wi) for (x, y), wi in zip(polos, w, strict=True)]
    hs, k, q = [], list(nudos), grado
    c = ctrl
    for orden in range(derivadas + 1):
        hs.append(_de_boor(c, k, q, t) if q >= 0 and c else [0.0, 0.0, 0.0])
        if orden < derivadas:
            if q <= 0 or len(c) < 2:
                c, q = [], -1
            else:
                c, k, q = _ctrl_derivada(c, k, q)
    A = hs[0]
    ws = A[2] or 1e-300
    C = (A[0] / ws, A[1] / ws)
    salida = [C]
    if derivadas >= 1:
        A1 = hs[1]
        C1 = ((A1[0] - A1[2] * C[0]) / ws, (A1[1] - A1[2] * C[1]) / ws)
        salida.append(C1)
        if derivadas >= 2:
            A2 = hs[2]
            salida.append(((A2[0] - 2 * A1[2] * C1[0] - A2[2] * C[0]) / ws,
                           (A2[1] - 2 * A1[2] * C1[1] - A2[2] * C[1]) / ws))
    return salida


def _funciones_base(nudos, p, t, k):
    """N_{k-p..k, p}(t) (algoritmo A2.2)."""
    N = [1.0] + [0.0] * p
    izq, der = [0.0] * (p + 1), [0.0] * (p + 1)
    for j in range(1, p + 1):
        izq[j] = t - nudos[k + 1 - j]
        der[j] = nudos[k + j] - t
        salvado = 0.0
        for r in range(j):
            den = der[r + 1] + izq[j - r]
            temp = N[r] / den if den else 0.0
            N[r] = salvado + der[r + 1] * temp
            salvado = izq[j - r] * temp
        N[j] = salvado
    return N


def _resolver_lineal(A, B):
    if len(A) > 64:
        # B-914: la matriz de interpolación es de banda; densa, OpenBLAS con muchos hilos en una CPU ocupada tardaba
        # 0,1-1,4 s por spline de 200-1500 puntos (11 del Brazo: 1,2 s al abrir). Dispersa: ~1-20 ms, sin hilos.
        import warnings
        from scipy.sparse import csc_matrix
        from scipy.sparse.linalg import spsolve
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")                # singular: avisa y da nan; cae a la densa de abajo
            X = spsolve(csc_matrix(A), B)
        if np.all(np.isfinite(X)):
            return X.reshape(np.shape(B))
    try:
        return np.linalg.solve(A, B)
    except np.linalg.LinAlgError:
        return np.linalg.lstsq(A, B, rcond=None)[0]


def _base_derivada(nudos, p, t, k, d):
    """Derivada d-ésima de N_{k-p..k, p} en t (fórmula de la derivada de las funciones base)."""
    if d == 0:
        return _funciones_base(nudos, p, t, k)
    if d > p:
        return [0.0] * (p + 1)
    baja = [0.0] + _base_derivada(nudos, p - 1, t, k, d - 1) + [0.0]     # N_{k-p..k+1, p-1}
    salida = []
    for j, i in enumerate(range(k - p, k + 1)):
        d1, d2 = nudos[i + p] - nudos[i], nudos[i + p + 1] - nudos[i + 1]
        salida.append(p * ((baja[j] / d1 if d1 else 0.0) - (baja[j + 1] / d2 if d2 else 0.0)))
    return salida


def _bases_varias(nudos, p, t, d):
    """(k, N): `_tramo` y `_base_derivada` (d ≤ p) para un array de t a la vez, con las mismas operaciones (da lo mismo
    bit a bit). B-1530: punto por punto era un tercio de cada reinterpolación de una spline larga."""
    u, n = np.asarray(nudos, dtype=float), len(nudos) - p - 2
    k = np.clip(np.searchsorted(u, t, side="right") - 1, p, n)
    k[t >= u[n + 1]] = _tramo(nudos, p, n, u[n + 1])
    q = p - d
    N, izq, der = (np.zeros((len(t), q + 1)) for _ in range(3))
    N[:, 0] = 1.0
    for j in range(1, q + 1):
        izq[:, j] = t - u[k + 1 - j]
        der[:, j] = u[k + j] - t
        salvado = np.zeros(len(t))
        for r in range(j):
            den = der[:, r + 1] + izq[:, j - r]
            temp = np.divide(N[:, r], den, out=np.zeros_like(den), where=den != 0)
            N[:, r] = salvado + der[:, r + 1] * temp
            salvado = izq[:, j - r] * temp
        N[:, j] = salvado
    for g in range(q + 1, p + 1):      # cada vuelta sube un grado y un orden de derivada
        baja = np.pad(N, ((0, 0), (1, 1)))
        i = k[:, None] + np.arange(-g, 1)
        d1, d2 = u[i + g] - u[i], u[i + g + 1] - u[i + 1]
        N = g * (np.divide(baja[:, :-1], d1, out=np.zeros_like(d1), where=d1 != 0)
                 - np.divide(baja[:, 1:], d2, out=np.zeros_like(d2), where=d2 != 0))
    return k, N


def parametros_cuerda(Q, grado=3):
    """Parámetro 0-1 de cada punto de ajuste (largo de cuerda acumulado; la cerrada repite el primero al final).
    Grado 5 (la spline de ajuste de Fusion, B-463): centrípeto regularizado, sqrt(cuerda + 1,1·h) con la cuerda en cm
    (unidad interna de Fusion) y h = 1/(5m) el paso de nudos (método leído en BauhausCM10.dll de Fusion 360)."""
    m = len(Q) - 1
    if grado == 5:
        cuerdas = [math.sqrt(math.dist(Q[i], Q[i - 1]) / 10.0 + 1.1 / (5 * m)) for i in range(1, m + 1)]
    else:
        cuerdas = [math.dist(Q[i], Q[i - 1]) for i in range(1, m + 1)]
    total = sum(cuerdas)
    if total < 1e-12:
        cuerdas, total = [1.0] * m, float(m)
    cuerdas = [max(c, total * 1e-9) for c in cuerdas]
    total = sum(cuerdas)
    ub = [0.0]
    for c in cuerdas:
        ub.append(ub[-1] + c / total)
    ub[-1] = 1.0
    return ub


def peine_curvatura(prim, densidad=30, escala=1.0):
    """Peine de curvatura de una curva del boceto (Fusion: Toggle Curvature Display), con la escala del de las
    aristas 3D (`nucleo.analisis.peine_curvatura`): [(punto, curvatura con signo, punta)] y el factor (mm por 1/mm).
    Curvatura + = gira a la izquierda; la púa sale del lado opuesto al centro de curvatura."""
    t0, t1, _ = dominio(prim)
    muestras = []
    for i in range(densidad):
        c, d1, d2 = evaluar_primitiva(prim, t0 + (t1 - t0) * i / (densidad - 1), 2)
        v = math.hypot(*d1)
        k = (d1[0] * d2[1] - d1[1] * d2[0]) / v ** 3 if v > 1e-12 else 0.0
        muestras.append((c, k, (-d1[1] / v, d1[0] / v) if v > 1e-12 else (0.0, 0.0)))
    xs, ys = [m[0][0] for m in muestras], [m[0][1] for m in muestras]
    kmax = max(abs(m[1]) for m in muestras)
    factor = escala * 0.2 * (math.hypot(max(xs) - min(xs), max(ys) - min(ys)) or 1.0) / kmax if kmax > 1e-12 else 0.0
    return [(c, k, (c[0] - n[0] * k * factor, c[1] - n[1] * k * factor)) for c, k, n in muestras], factor


def aviso_quitadas(antes, boceto):
    """B-480: el aviso de Fusion si un cambio quitó restricciones o cotas (girar quita las horizontales y verticales que
    ya no valen); `antes` = (restricciones, cotas) contadas antes. None si no quitó nada."""
    r, c = antes[0] - len(boceto.restricciones), antes[1] - len(boceto.cotas)
    if r > 0 or c > 0:
        cuantas = lambda n, uno, varios: f"{n} {uno if n == 1 else varios}"  # noqa: E731
        return (f"Las restricciones o las cotas se han eliminado durante la operación "
                f"({cuantas(r, 'restricción', 'restricciones')}, {cuantas(c, 'cota', 'cotas')}).")
    return None


def interpolar_spline(puntos, grado=3, cerrada=False, derivadas=None):
    """(polos, nudos, grado) de la B-spline que PASA por los puntos (parámetros por cuerda, nudos
    promediados). Cerrada: vuelve al primer punto con la misma tangente (continuidad C1).
    `derivadas` (solo abierta): {índice del punto: (C' o None, C'' o None)} respecto del parámetro 0-1; cada una
    suma un polo y un nudo (Piegl y Tiller, 9.2.4): son las manijas de tangente y de curvatura."""
    Q = [(float(x), float(y)) for x, y in puntos]
    cerrar = cerrada and len(Q) >= 3
    if cerrar:
        Q = Q + [Q[0]]
    m = len(Q) - 1
    if m < 1:
        raise ErrorBoceto("Una spline necesita al menos dos puntos.")
    if grado == 5:
        return _quintica_fusion(Q, cerrar, derivadas)
    ub = parametros_cuerda(Q)
    if cerrar:
        p, n = 3, m + 2
        nudos = [0.0] * 4 + ub[1:m] + [1.0] * 4
        A, B = np.zeros((n + 1, n + 1)), np.zeros((n + 1, 2))
        for fila, (u, q) in enumerate(zip(ub, Q, strict=True)):
            k = _tramo(nudos, p, n, u)
            A[fila, k - p:k + 1] = _funciones_base(nudos, p, u, k)
            B[fila] = q
        D = ((Q[1][0] - Q[m - 1][0]) / (ub[1] + 1 - ub[m - 1]), (Q[1][1] - Q[m - 1][1]) / (ub[1] + 1 - ub[m - 1]))
        f0, f1 = p / nudos[p + 1], p / (1 - nudos[n])
        A[m + 1, 0], A[m + 1, 1], B[m + 1] = -f0, f0, D
        A[m + 2, n - 1], A[m + 2, n], B[m + 2] = -f1, f1, D
    else:
        extra = [(ub[i], orden, v) for i, par in sorted((derivadas or {}).items()) if 0 <= i <= m
                 for orden, v in enumerate(par, 1) if v is not None]
        n = m + len(extra)
        p = min(grado, n)
        ua = sorted(ub + [u for u, _o, _v in extra])
        nudos = [0.0] * (p + 1) + [sum(ua[j:j + p]) / p for j in range(1, n - p + 1)] + [1.0] * (p + 1)
        A, B = np.zeros((n + 1, n + 1)), np.array(Q + [tuple(v) for _u, _o, v in extra], dtype=float)
        for fila, (u, orden) in enumerate([(u, 0) for u in ub] + [(u, o) for u, o, _v in extra]):
            k = _tramo(nudos, p, n, u)
            A[fila, k - p:k + 1] = _base_derivada(nudos, p, u, k, orden)
    P = _resolver_lineal(A, B)
    return [(float(x), float(y)) for x, y in P], nudos, p


_GAUSS_X, _GAUSS_W = np.polynomial.legendre.leggauss(6)     # exacta para |C^(k)|² de una quíntica
_PESOS_ENERGIA = (0.0, 1.0, 0.03906249762079824, 0.008)     # C, C', C'', C''' (los de Fusion por defecto)


_MAX_DENSA = 16     # segmentos: hasta acá la quíntica de ajuste se resuelve densa


@functools.lru_cache(maxsize=64)
def _energia_quintica(m):
    """(nudos, 2H) de la quíntica de ajuste con m segmentos: solo dependen de m (caché: arrastrar un punto no la rehace).
    H es la matriz de Σ w_k ∫ N_a^(k) N_b^(k), exacta con Gauss de 6 puntos por tramo."""
    from scipy import sparse
    p, tramos = 5, 5 * m
    nudos = tuple([0.0] * p + [j / tramos for j in range(tramos)] + [1.0] * (p + 1))
    n = len(nudos) - p - 1

    # P-185: lejos de las puntas los nudos son uniformes y la matriz del tramo es la misma; con 200 puntos (1000 tramos)
    # armarla tramo por tramo tardaba 0,34 s y el refinado del desfase (B-711) la pide para cada cantidad de puntos
    medio = tramos > 2 * p + 1
    propios = [s for s in range(tramos) if not medio or s <= p or s > tramos - p - 1]
    # Σ w_k ∫ N_a^(k) N_b^(k) de esos tramos a la vez (B-1530: punto por punto eran 7 ms por cantidad de puntos, y el
    # arrastre de un desfase pide varias por evento). Se acumula en el mismo orden (Gauss, después k): mismos bits
    a0, a1 = np.array([[nudos[p + s], nudos[p + s + 1]] for s in propios]).T
    u = 0.5 * (a0[:, None] + a1[:, None] + (a1 - a0)[:, None] * _GAUSS_X)
    jac = 0.5 * (a1 - a0)[:, None] * _GAUSS_W
    terminos = []
    for orden in (1, 2, 3):
        b = _bases_varias(nudos, p, u.ravel(), orden)[1].reshape(len(propios), -1, p + 1)
        terminos.append((_PESOS_ENERGIA[orden] * jac)[:, :, None, None] * (b[:, :, :, None] * b[:, :, None, :]))
    terminos = np.stack(terminos, axis=2).reshape(len(propios), -1, p + 1, p + 1)
    local = dict(zip(propios, np.add.accumulate(terminos, axis=1)[:, -1], strict=True))
    # B-1364: la matriz es de banda, se arma por entradas (una densa de n×n pedía 800 MB con 2000 puntos)
    # B-1584: en una banda de 2p + 1 diagonales y con `np.add.at` (suma en orden, tramo a tramo, como la densa): `sum_duplicates`
    # sumaba en otro orden, los últimos bits de H cambiaban y el solver incremental y el completo se alejaban 1,2e-9 mm
    fil, col = np.repeat(np.arange(p + 1), p + 1), np.tile(np.arange(p + 1), p + 1)
    bloques = [local[s if s in local else p] for s in range(tramos)]
    banda = np.zeros((n, 2 * p + 1))
    np.add.at(banda, (np.concatenate([fil + s for s in range(tramos)]), np.tile(col - fil + p, tramos)),
              np.concatenate([L.ravel() for L in bloques]))
    r, o = np.nonzero(banda)
    H2 = sparse.coo_matrix((2 * banda[r, o], (r, r + o - p)), shape=(n, n))      # 2H (gradiente de la energía)
    return nudos, H2


def _quintica_fusion(Q, cerrar, derivadas, sensible=False):
    """B-463: la spline de ajuste de Fusion 360 (Fit Point Spline), con el método leído en BauhausCM10.dll
    (ingeniería inversa de Gerardo, ~/coordinador/casos/b463/INFORME_SPLINE_AJUSTE.md; código propio): B-spline
    quíntica con 5 tramos uniformes por segmento que pasa EXACTO por los puntos y minimiza
    Σ w_k ∫|C^(k)|² (w = 0; 1; 0,0390625; 0,008). Abierta: puntas libres. Cerrada: C1 a C4 en la costura.
    `derivadas` {índice: (C', C'')} suma esas condiciones exactas (manijas). Coincide con Fusion a ~1e-8 mm."""
    from scipy import sparse
    from scipy.sparse.linalg import splu
    m, p = len(Q) - 1, 5
    ub = parametros_cuerda(Q, 5)
    nudos, H2 = _energia_quintica(m)
    nudos = list(nudos)
    n = len(nudos) - p - 1                                  # cantidad de polos
    filas = [(ub[i], orden, v) for i, par in sorted((derivadas or {}).items()) if 0 <= i <= m
             for orden, v in enumerate(par, 1) if v is not None]     # las de las manijas, después de las de los puntos
    k, N = _bases_varias(nudos, p, np.asarray(ub), 0)
    fa, ca = np.repeat(np.arange(m + 1), p + 1).tolist(), (k[:, None] + np.arange(-p, 1)).ravel().tolist()
    va = N.ravel().tolist()                                 # B-1364: A es de banda (p + 1 por fila): por entradas, no densa
    B = np.zeros((m + 1 + len(filas) + (4 if cerrar else 0), 2))
    B[:m + 1] = Q
    for fila, (u, orden, v) in enumerate(filas, m + 1):
        k = _tramo(nudos, p, n - 1, u)
        fa += [fila] * (p + 1)
        ca += range(k - p, k + 1)
        va += list(_base_derivada(nudos, p, u, k, orden))
        B[fila] = v
    if cerrar:                                              # misma derivada 1.ª a 4.ª a los dos lados de la costura
        for fila, orden in enumerate(range(1, 5), m + 1 + len(filas)):
            fa += [fila] * (2 * p + 2)
            ca += [*range(p + 1), *range(n - p - 1, n)]
            va += [*_base_derivada(nudos, p, 0.0, p, orden), *(-x for x in _base_derivada(nudos, p, 1.0, n - 1, orden))]
    if m <= _MAX_DENSA and not sensible:    # B-2071: armar las dispersas de una spline chica costaba 4× resolverla
        A = np.zeros((len(B), n))
        np.add.at(A, (fa, ca), va)
        A *= (escala := abs(H2.data).max() / abs(A).max(axis=1, keepdims=True))
        K = np.zeros((n + len(B),) * 2)
        K[H2.row, H2.col], K[n:, :n], K[:n, n:] = H2.data, A, A.T
        D = np.vstack([np.zeros((n, 2)), B * escala])
        try:
            Z = np.linalg.solve(K, D)
        except np.linalg.LinAlgError:       # singular (puntos repetidos): mínimos cuadrados
            Z = _resolver_lineal(K, D)
        return list(map(tuple, Z[:n].tolist())), nudos, p
    A = sparse.csr_matrix((va, (fa, ca)), shape=(len(B), n))
    escala = abs(H2).max() / abs(A).max(axis=1).toarray()   # filas a la escala de H (h^-5): sin esto se pierde
    A, B = sparse.diags(escala[:, 0]) @ A, B * escala       # precisión en la punta con muchos puntos (1e-4 mm con 41)
    # Lagrange [[2H, Aᵀ], [A, 0]], armada de una vez: con `sparse.bmat` el armado costaba más que factorizar (P-184)
    A = A.tocoo()
    A.eliminate_zeros()
    fa, ca, va, nk = A.row, A.col, A.data, n + A.shape[0]
    K = sparse.csc_matrix((np.concatenate([H2.data, va, va]), (np.concatenate([H2.row, fa + n, ca]),
                                                            np.concatenate([H2.col, ca, fa + n]))), shape=(nk, nk))
    D = np.vstack([np.zeros((n, 2)), B])
    try:                                                    # disperso: ~1 ms con 100 puntos (el denso, cientos)
        lu = splu(K)
        Z = lu.solve(D)
    except RuntimeError:                                    # singular (puntos repetidos): mínimos cuadrados
        if sensible:
            raise
        Z = _resolver_lineal(K.toarray(), D)
    polos = list(map(tuple, Z[:n].tolist()))
    if not sensible:
        return polos, nudos, p
    derivar = _adjunta_quintica if sensible == "adjunta" else _derivada_quintica
    return polos, nudos, p, derivar(Q, ub, nudos, n, p, escala[:m + 1], Z, lu)


def _partes_derivada(Q, ub, nudos, n, p, escala, Z):
    """(N1, du_por, λ, N1·P) del sistema de Lagrange de la quíntica: lo que comparten su derivada y la adjunta. N1 son las
    derivadas primeras de la base en cada parámetro (a la escala de las filas) y du_por(H), con H (puntos × k), da
    (puntos × 2 × k) = Σ_j du_j/dQ[r, c] · H[j]. No arma du (puntos × 2·puntos, densa): con parámetros por cuerda, mover el
    punto r da un escalón, du_j = (g_{r−1} − g_r)·([j > r] − u_j) + g_{r−1}·[j = r], o sea una suma acumulada."""
    from scipy import sparse
    m = len(Q) - 1
    Qa = np.asarray(Q, dtype=float)
    dif = Qa[1:] - Qa[:-1]
    d = np.hypot(dif[:, 0], dif[:, 1])
    cu = np.sqrt(d / 10.0 + 1.1 / (5 * m))                 # las cuerdas de `parametros_cuerda` (grado 5)
    g = np.divide(dif, d[:, None], out=np.zeros_like(dif), where=d[:, None] > 0) / (20.0 * cu[:, None] * cu.sum())
    previo = np.vstack([(0.0, 0.0), g])
    salto = previo - np.vstack([g, (0.0, 0.0)])
    u = np.asarray(ub, dtype=float)

    def du_por(H):
        H = np.array(H, dtype=float)
        H[-1] = 0.0                                         # `parametros_cuerda` fija la última en 1
        cola = np.cumsum(H[::-1], axis=0)[::-1] - H - u @ H
        return salto[:, :, None] * cola[:, None, :] + previo[:, :, None] * H[:, None, :]

    k, N = _bases_varias(nudos, p, u, 1)                    # B-1510: N1 es de banda (p + 1 por fila): dispersa, no m × n densa
    N1 = sparse.csr_matrix((N.ravel(), (np.repeat(np.arange(m + 1), p + 1), (k[:, None] + np.arange(-p, 1)).ravel())),
                           shape=(m + 1, n))
    N1 = sparse.diags(escala[:, 0]) @ N1
    return N1, du_por, Z[n:n + m + 1], N1 @ Z[:n]


def _adjunta_quintica(Q, ub, nudos, n, p, escala, Z, lu):
    """B-1530: el producto por la traspuesta de `_derivada_quintica`. Devuelve f(V), con V (n × 2 × k) derivadas respecto
    de los polos, que da (puntos × 2 × k) derivadas respecto de Q con UNA resolución por columna (K es simétrica) en vez
    de armar la derivada densa. Las partes se arman recién al usarla (la búsqueda de línea solo quiere los polos)."""
    m, partes = len(Q) - 1, []

    def producto(V):
        if not partes:
            partes.extend(_partes_derivada(Q, ub, nudos, n, p, escala, Z))
        N1, du_por, lam, NP = partes
        k = V.shape[2]
        rhs = np.zeros((len(Z), 2 * k))
        rhs[:n] = V.reshape(n, 2 * k)
        a = lu.solve(rhs, trans="T")
        a1, a2 = a[:n], a[n:n + m + 1].reshape(m + 1, 2, k)
        h = ((N1 @ a1).reshape(m + 1, 2, k) * lam[:, :, None] + a2 * NP[:, :, None]).sum(1)
        return -du_por(h) + escala[:, :, None] * a2
    return producto


def _derivada_quintica(Q, ub, nudos, n, p, escala, Z, lu):
    """P-185b: dP[r, c] (n × 2), derivada de los polos de la quíntica sin manijas respecto de la coordenada c de la fila
    r de Q. Derivada implícita del sistema de Lagrange K·z = D: K·dz = [−dAᵀλ; dB − dA·P], con dA = N'(u)·du (los
    parámetros por cuerda se mueven con cada punto) y la misma factorización para todas las columnas. B-1530: con du en
    escalón (`_partes_derivada`) alcanza con resolver dos columnas por punto (X: N1ᵀ; Y: su fila), no cuatro."""
    N1, du_por, lam, NP = _partes_derivada(Q, ub, nudos, n, p, escala, Z)
    m1 = len(Q)
    rhs = np.zeros((len(Z), 2 * m1))
    rhs[:n, :m1] = N1.T.toarray()
    rhs[n + np.arange(m1), m1 + np.arange(m1)] = 1.0
    sol = lu.solve(rhs)[:n]
    X, Y = sol[:, :m1], sol[:, m1:]
    dP = np.empty((m1, 2, n, 2))
    for c in (0, 1):                                        # la coordenada c de los polos
        dP[:, :, :, c] = du_por(-(X * lam[:, c] + Y * NP[:, c]).T)
        dP[:, c, :, c] += (Y * escala[:, 0]).T              # dB: el punto movido
    return dP


MAX_PUNTOS_SENSIBILIDAD = 800   # B-1510: dP es densa (≈ 160·m² bytes: 800 pts ≈ 260 MB, 2000 ≈ 1,7 GB); más allá, que reinterpole


def sensibilidad_spline(puntos, cerrada=False, adjunta=False):
    """P-185b: (polos, nudos, grado, dP) de la quíntica de ajuste SIN manijas que pasa por `puntos`; dP[k, c] (n × 2) es
    la derivada de los polos respecto de la coordenada c del punto k. El jacobiano del solver mueve los polos con ella
    en vez de reinterpolar la spline en cada columna suya. Falla (ErrorBoceto o de numpy) si el sistema es singular.
    Con `adjunta`, en lugar de dP devuelve su producto por la traspuesta (`_adjunta_quintica`)."""
    Q = [(float(x), float(y)) for x, y in puntos]
    cerrar = cerrada and len(Q) >= 3
    if cerrar:
        Q = Q + [Q[0]]
    if len(Q) < 2:
        raise ErrorBoceto("Una spline necesita al menos dos puntos.")
    if len(Q) > MAX_PUNTOS_SENSIBILIDAD:
        raise ErrorBoceto("Spline demasiado larga para la vía rápida.")
    polos, nudos, p, dP = _quintica_fusion(Q, cerrar, None, sensible="adjunta" if adjunta else True)
    if cerrar:                                              # el último es el primero repetido
        if adjunta:
            producto = dP

            def dP(V):
                g = producto(V)
                return np.concatenate([g[:1] + g[-1:], g[1:-1]])
        else:
            dP = np.concatenate([dP[:1] + dP[-1:], dP[1:-1]])
    return polos, nudos, p, dP


_K_MANIJA = 4.8023      # B-463: medido contra Fusion (casos 7–15 de E11, ~/coordinador/casos/b463/)
_C_SUMA_CAJA = 0.8042     # B-738: cruce de la diagonal con la suma ancho+alto de la caja (aspecto ≈ 0,3)


@functools.lru_cache(maxsize=8)
def _caja_natural(Q):
    """Tamaño (diagonal o suma ancho+alto, ver B-738) de la caja de los polos de la quíntica sin manijas (una vez por spline, aunque tenga varias manijas)."""
    P = np.array(_quintica_fusion(list(Q), False, None)[0])
    ancho, alto = P.max(0) - P.min(0)
    # B-738: de 0° a 90° el largo de la manija de Fusion sube hasta ~12 % y vuelve (período 90°): la diagonal sola no lo
    # hace; cuando la caja se acerca a un cuadrado manda la suma ancho+alto. shortcut: ajuste empírico de 9 giros medidos
    # (caso 7 y 5 puntos a 15°–90°, ≤1 % en 4 puntos y ≤2,5 % en 5); cambiarlo si se mide otra forma.
    return max(math.hypot(ancho, alto), _C_SUMA_CAJA * (ancho + alto))


def escala_manija(Q, i, direccion, grado=5, caja_de=None):
    """|C'| por mm de manija (medio largo) en el punto de ajuste i, con la manija en `direccion` (unitaria).
    Grado 5 (Fusion, B-463; ajustado con 10 manijas medidas, a ≤0,3 %): κ·(3·Σ|d| − Σd·dirección)/ΣΔt, con d las
    cuerdas vecinas del punto, Δt sus tramos de parámetro y κ = 4,8023/diagonal de la caja de los polos de la curva
    sin manijas (handleScale de Fusion). Grado 3: la cantidad de tramos (la cúbica vieja).
    La caja está alineada a X/Y: una gemela girada pasa en `caja_de` los puntos de su original (B-2047)."""
    m = len(Q) - 1
    if grado != 5:
        return float(m)
    t = parametros_cuerda(Q, 5)
    largo, suma, dt = 0.0, np.zeros(2), 0.0
    for a in (i - 1, i):
        if 0 <= a < m:
            d = np.subtract(Q[a + 1], Q[a])
            largo, suma, dt = largo + 3 * math.hypot(*d), suma + d, dt + t[a + 1] - t[a]
    caja = _caja_natural(tuple(map(tuple, caja_de or Q)))
    if caja < 1e-12:
        return float(m)
    return _K_MANIJA / caja * (largo - suma @ direccion) / dt


def _insertar_nudo(ctrl, nudos, p, t):
    """Inserción de un nudo (Boehm) en coordenadas homogéneas."""
    n = len(ctrl) - 1
    k = _tramo(nudos, p, n, t)
    nuevo = []
    for i in range(n + 2):
        if i <= k - p:
            nuevo.append(list(ctrl[i]))
        elif i <= k:
            den = nudos[i + p] - nudos[i]
            a = (t - nudos[i]) / den if den else 0.0
            nuevo.append([(1 - a) * x0 + a * x1 for x0, x1 in zip(ctrl[i - 1], ctrl[i], strict=True)])
        else:
            nuevo.append(list(ctrl[i - 1]))
    return nuevo, nudos[:k + 1] + [t] + nudos[k + 1:]


def tramo_bspline(polos, nudos, grado, pesos, ta, tb):
    """(polos, nudos, pesos) del pedazo [ta, tb] de una B-spline (subdivisión por inserción de nudos)."""
    w = pesos or [1.0] * len(polos)
    ctrl = [[x * wi, y * wi, wi] for (x, y), wi in zip(polos, w, strict=True)]
    k = list(nudos)
    p = grado
    for t, lado in ((ta, "der"), (tb, "izq")):
        dom0, dom1 = k[p], k[len(k) - p - 1]
        if (lado == "der" and t <= dom0 + 1e-12) or (lado == "izq" and t >= dom1 - 1e-12):
            continue
        for _ in range(p - sum(1 for u in k if abs(u - t) < 1e-12)):
            ctrl, k = _insertar_nudo(ctrl, k, p, t)
        r = next(i for i, u in enumerate(k) if abs(u - t) < 1e-12)
        if lado == "der":
            ctrl, k = ctrl[r - 1:], [t] + k[r:]
        else:
            ctrl, k = ctrl[:r], k[:r + p] + [t]
    polos_n = [(c[0] / c[2], c[1] / c[2]) for c in ctrl]
    pesos_n = [c[2] for c in ctrl] if pesos else None
    return polos_n, k, pesos_n


def tramo_bspline_ciclico(polos, nudos, grado, pesos, ta, tb):
    """`tramo_bspline` que además sirve para una curva cerrada: el pedazo va de ta a tb hacia adelante y, si pasa por
    la costura, une los dos lados con un nudo de multiplicidad `grado` (la curva queda igual, H5)."""
    t0, t1 = nudos[grado], nudos[-grado - 1]
    eps = 1e-9 * (t1 - t0)
    ta = t0 if ta > t1 - eps else ta
    tb = t1 if tb < t0 + eps else tb
    if ta < tb:
        return tramo_bspline(polos, nudos, grado, pesos, ta, tb)
    pa, ka, wa = tramo_bspline(polos, nudos, grado, pesos, ta, t1)
    pb, kb, wb = tramo_bspline(polos, nudos, grado, pesos, t0, tb)
    ww = None if pesos is None else wa + [w * wa[-1] / wb[0] for w in wb[1:]]
    return pa + pb[1:], ka[:-1] + [u - t0 + t1 for u in kb[grado + 1:]], ww


# ---------------------------------------------------------------- primitivas 2D (salida de geometria())
def _rot(x, y, ang):
    c, s = math.cos(ang), math.sin(ang)
    return c * x - s * y, s * x + c * y


def _barrido(a0, a1):
    return (a1 - a0) % _DOS_PI or _DOS_PI


def parametro_elipse(c, a, b, ang, q):
    """Parámetro t (ángulo excéntrico) del punto de la elipse más alineado con q."""
    x, y = _rot(q[0] - c[0], q[1] - c[1], -ang)
    return math.atan2(y / (b or 1e-12), x / (a or 1e-12))


def dominio(prim):
    """(t0, t1, periódica) del parámetro de una primitiva."""
    t = prim[0]
    if t == "linea":
        return 0.0, 1.0, False
    if t in ("circulo", "elipse"):
        return 0.0, _DOS_PI, True
    if t == "arco":
        return 0.0, _barrido(prim[4], prim[5]), False
    if t == "arco_elipse":
        return 0.0, _barrido(prim[6], prim[7]), False
    nudos, p = prim[3], prim[4]
    return nudos[p], nudos[len(nudos) - p - 1], False


def evaluar_primitiva(prim, t, derivadas=0):
    """[C, C', C''][:derivadas+1] de una primitiva en el parámetro t (fuera del dominio, extrapola)."""
    tipo = prim[0]
    if tipo == "linea":
        (x1, y1), (x2, y2) = prim[2], prim[3]
        return [(x1 + t * (x2 - x1), y1 + t * (y2 - y1)), (x2 - x1, y2 - y1), (0.0, 0.0)][:derivadas + 1]
    if tipo in ("circulo", "arco"):
        (cx, cy), r = prim[2], prim[3]
        a = t + (prim[4] if tipo == "arco" else 0.0)
        c, s = math.cos(a), math.sin(a)
        return [(cx + r * c, cy + r * s), (-r * s, r * c), (-r * c, -r * s)][:derivadas + 1]
    if tipo in ("elipse", "arco_elipse"):
        (cx, cy), a, b, ang = prim[2], prim[3], prim[4], prim[5]
        u = t + (prim[6] if tipo == "arco_elipse" else 0.0)
        c, s = math.cos(u), math.sin(u)
        locales = [(a * c, b * s), (-a * s, b * c), (-a * c, -b * s)][:derivadas + 1]
        salida = [_rot(x, y, ang) for x, y in locales]
        salida[0] = (salida[0][0] + cx, salida[0][1] + cy)
        return salida
    return evaluar_bspline(prim[2], prim[3], prim[4], prim[5], t, derivadas)


def _cantidad_muestras(prim, pasos):
    t0, t1, _ = dominio(prim)
    if prim[0] == "linea":
        return 1
    if prim[0] == "spline":
        tramos = max(1, len(set(prim[3])) - 1)
        return max(12, min(4 * pasos, tramos * max(8, pasos // 4)))
    return max(8, int(math.ceil(pasos * (t1 - t0) / _DOS_PI)))


def puntos_primitiva(prim, pasos=64):
    """Polilínea [(u, v), ...] que muestrea CUALQUIER primitiva de `Boceto.geometria()` (las cerradas
    repiten el primer punto al final). `pasos` = muestras por vuelta completa."""
    if prim[0] == "linea":
        return [tuple(prim[2]), tuple(prim[3])]
    t0, t1, _ = dominio(prim)
    n = _cantidad_muestras(prim, pasos)
    ts = [t0 + (t1 - t0) * i / n for i in range(n + 1)]
    return _puntos_spline(prim, ts) or [evaluar_primitiva(prim, t)[0] for t in ts]


def _con_rust(prim, nombre, *args):
    """R5: la función `nombre` del módulo Rust para una spline (mismas cuentas que `evaluar_bspline`), o None si no
    hay módulo, no es spline o falla: entonces sigue el camino de Python."""
    rs = nativo.disponible()
    if rs is None or prim[0] != "spline":
        return None
    try:
        return getattr(rs, nombre)(np.asarray(prim[2], dtype=float).reshape(-1, 2), [float(u) for u in prim[3]],
                                   int(prim[4]), None if prim[5] is None else [float(w) for w in prim[5]], *args)
    except (TypeError, ValueError, AttributeError):
        return None


def _puntos_spline(prim, ts):
    a = _con_rust(prim, "bspline_puntos", ts)
    return None if a is None else [(x, y) for x, y in a.tolist()]


def firma_primitiva(prim):
    """Tipo y siete puntos (redondeados a 1e-5 mm, sin importar el sentido) de una primitiva: dos curvas iguales dan la
    misma firma aunque vengan de aristas distintas. Una polilínea de sección (spline sin nudos) se identifica por sus polos."""
    if prim[0] == "spline" and prim[3] is None:
        puntos = prim[2]
    else:
        t0, t1, _ = dominio(prim)
        puntos = [evaluar_primitiva(prim, t0 + (t1 - t0) * k / 6)[0] for k in range(7)]
    return prim[0], frozenset((round(x, 5) + 0.0, round(y, 5) + 0.0) for x, y in puntos)


def _muestras(prim, pasos=96):
    t0, t1, _ = dominio(prim)
    n = _cantidad_muestras(prim, pasos)
    ts = [t0 + (t1 - t0) * i / n for i in range(n + 1)]
    return ts, _puntos_spline(prim, ts) or [evaluar_primitiva(prim, t)[0] for t in ts]


def mas_cercano(prim, q, muestras=None):
    """(t, distancia, punto) del punto de la primitiva más cercano a q. `muestras`: `_muestras(prim, 128)` ya hecho."""
    tipo = prim[0]
    if tipo == "linea":
        (x1, y1), (x2, y2) = prim[2], prim[3]
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy or 1e-18
        t = max(0.0, min(1.0, ((q[0] - x1) * dx + (q[1] - y1) * dy) / L2))
        p = (x1 + t * dx, y1 + t * dy)
        return t, math.dist(p, q), p
    if tipo in ("circulo", "arco"):
        cx, cy = prim[2]
        a = math.atan2(q[1] - cy, q[0] - cx)
        if tipo == "circulo":
            t = a % _DOS_PI
        else:
            t = (a - prim[4]) % _DOS_PI
            barr = _barrido(prim[4], prim[5])
            if t > barr:
                t = barr if math.dist(evaluar_primitiva(prim, barr)[0], q) < math.dist(evaluar_primitiva(prim, 0)[0], q) else 0.0
        p = evaluar_primitiva(prim, t)[0]
        return t, math.dist(p, q), p
    ts, pts = muestras or _muestras(prim, 128)
    cerrada = tipo == "spline" and math.dist(pts[0], pts[-1]) < 1e-9
    r = _con_rust(prim, "bspline_mas_cercano", ts, float(q[0]), float(q[1]))
    # H5: en una spline cerrada el pie puede estar tras la costura, y ahí Rust (no periódico) no da la vuelta
    if r is not None and (not cerrada or ts[1] < r[0] < ts[-2]):
        return r[0], r[1], (r[2], r[3])
    i = min(range(len(pts)), key=lambda k: (pts[k][0] - q[0]) ** 2 + (pts[k][1] - q[1]) ** 2)
    lo, hi = ts[max(0, i - 1)], ts[min(len(ts) - 1, i + 1)]
    t0, t1, periodica = dominio(prim)
    periodica = periodica or cerrada
    if periodica:
        # El pie puede estar del otro lado de la unión 0/2π (o de la costura de una spline cerrada).
        if i == 0:
            lo = ts[-2] - (t1 - t0)
        elif i == len(ts) - 1:
            hi = ts[1] + (t1 - t0)
    # solo la spline: un círculo o una elipse ya se evalúan periódicos, y reducir t movía el arranque del solver
    vuelta = (lambda t: t0 + (t - t0) % (t1 - t0)) if cerrada else (lambda t: t)
    f = lambda t: (lambda p: (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2)(evaluar_primitiva(prim, vuelta(t))[0])  # noqa: E731
    g = (math.sqrt(5) - 1) / 2
    a, b = lo, hi
    c, d = b - g * (b - a), a + g * (b - a)
    fc, fd = f(c), f(d)
    for _ in range(60):
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - g * (b - a)
            fc = f(c)
        else:
            a, c, fc = c, d, fd
            d = a + g * (b - a)
            fd = f(d)
    t = (a + b) / 2
    if periodica:
        t = t0 + (t - t0) % (t1 - t0)
    p = evaluar_primitiva(prim, t)[0]
    return t, math.dist(p, q), p


def el_mas_cercano(puntos, prim):
    """El de `puntos` más cercano a la primitiva: lo mismo que probarlos todos con `mas_cercano`, sin repetir su muestreo
    y sin afinar (NumPy) los que ni acercándose una muestra entera podrían ganar (P-600: elipses y curvas libres)."""
    muestras = None
    if prim[0] not in ("linea", "circulo", "arco"):
        muestras = _muestras(prim, 128)
        curva = np.asarray(muestras[1], dtype=float)
        cerca = np.linalg.norm(np.asarray(puntos, dtype=float)[:, None] - curva, axis=2).min(axis=1)
        tope = cerca.min() + np.linalg.norm(np.diff(curva, axis=0), axis=1).max()
        puntos = [q for q, d in zip(puntos, cerca, strict=True) if d <= tope]
    return min(puntos, key=lambda q: math.dist(q, mas_cercano(prim, q, muestras)[2]))


def pie_normal(prim, q, pasos=96):
    """(t, punto, derivada) del punto de la curva cuya recta normal pasa más cerca de q (Perpendicular línea–spline,
    B-586): ahí basta girar la línea alrededor de q para dejarla normal a la curva."""
    t0, t1 = dominio(prim)[:2]
    def lejos(t):
        c, d = evaluar_primitiva(prim, t, 1)
        n = math.hypot(*d) or 1e-12
        return abs((q[0] - c[0]) * d[0] + (q[1] - c[1]) * d[1]) / n
    t = min((t0 + (t1 - t0) * k / pasos for k in range(pasos + 1)), key=lejos)
    a, b = max(t0, t - (t1 - t0) / pasos), min(t1, t + (t1 - t0) / pasos)
    for _ in range(40):                       # afina entre las muestras vecinas (búsqueda ternaria)
        m1, m2 = a + (b - a) / 3, b - (b - a) / 3
        a, b = (a, m2) if lejos(m1) < lejos(m2) else (m1, b)
    t = (a + b) / 2
    return (t, *evaluar_primitiva(prim, t, 1))


def distancia_primitiva(prim, q):
    """Distancia de un punto (u, v) a una primitiva."""
    return mas_cercano(prim, q)[1]


def caja_primitiva(prim):
    pts = puntos_primitiva(prim, 32)
    if prim[0] == "spline":       # la curva queda dentro del polígono de control
        pts = list(pts) + [tuple(p) for p in prim[2]]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def intersecciones(pa, pb, tol=1e-7):
    """[(ta, tb, (x, y))] cruces entre dos primitivas, dentro de sus dominios. Muestreo + Newton."""
    a0, a1, per_a = dominio(pa)
    b0, b1, per_b = dominio(pb)
    if {pa[0], pb[0]} <= {"linea", "arco", "circulo"} and not pa[0] == pb[0] == "linea":
        salida = []
        for q in _cruces_exactos(pa, pb, min(tol, 1e-7)):     # una `tol` grande no convierte en cruce lo que pasa cerca
            x, y = _parametro(pa, q), _parametro(pb, q)
            if x is not None and y is not None:
                salida.append((x, y, q))
        return salida
    ta, A = _muestras(pa)
    tb, B = _muestras(pb)
    A, B = np.array(A), np.array(B)
    p0, p1, q0, q1 = A[:-1][:, None, :], A[1:][:, None, :], B[:-1][None, :, :], B[1:][None, :, :]
    r, s, w = p1 - p0, q1 - q0, q0 - p0
    den = r[..., 0] * s[..., 1] - r[..., 1] * s[..., 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        u = (w[..., 0] * s[..., 1] - w[..., 1] * s[..., 0]) / den
        v = (w[..., 0] * r[..., 1] - w[..., 1] * r[..., 0]) / den
    m = (np.abs(den) > 1e-18) & (u >= -1e-6) & (u <= 1 + 1e-6) & (v >= -1e-6) & (v <= 1 + 1e-6)
    salida = []
    for i, j in zip(*np.nonzero(m), strict=True):
        x = ta[i] + float(u[i, j]) * (ta[i + 1] - ta[i])
        y = tb[j] + float(v[i, j]) * (tb[j + 1] - tb[j])
        for _ in range(30):
            Ca, Da = evaluar_primitiva(pa, x, 1)
            Cb, Db = evaluar_primitiva(pb, y, 1)
            F = (Ca[0] - Cb[0], Ca[1] - Cb[1])
            if abs(F[0]) + abs(F[1]) < 1e-13:
                break
            det = -Da[0] * Db[1] + Db[0] * Da[1]
            if abs(det) < 1e-18:
                break
            dx = (-F[0] * Db[1] + Db[0] * F[1]) / det
            dy = (Da[0] * F[1] - Da[1] * F[0]) / det
            x, y = x - dx, y - dy
        Ca, Cb = evaluar_primitiva(pa, x)[0], evaluar_primitiva(pb, y)[0]
        if math.dist(Ca, Cb) > tol:
            continue
        if per_a:
            x %= _DOS_PI
        if per_b:
            y %= _DOS_PI
        ea, eb = 1e-9 * (a1 - a0), 1e-9 * (b1 - b0)
        if not (a0 - ea <= x <= a1 + ea and b0 - eb <= y <= b1 + eb):
            continue
        x, y = min(max(x, a0), a1), min(max(y, b0), b1)
        if not any(math.dist(Ca, xy) < 1e-7 for _, _, xy in salida):
            salida.append((x, y, Ca))
    return salida


def _cruces_exactos(pa, pb, tol):
    """H40: cruces de la recta o el círculo que sostienen dos primitivas, al menos una circular. Con muestras, un cruce
    rasante quedaba entre dos cuerdas y no se veía. A menos de `tol` de tocarse es UN punto (la tangencia)."""
    if pb[0] == "linea":
        pa, pb = pb, pa
    c, r = pb[2], pb[3]
    if pa[0] == "linea":
        (ax, ay), (bx, by) = pa[2], pa[3]
        largo = math.hypot(bx - ax, by - ay)
        if largo < tol:
            return []
        ux, uy = (bx - ax) / largo, (by - ay) / largo
        t = (c[0] - ax) * ux + (c[1] - ay) * uy
        pie = (ax + t * ux, ay + t * uy)
        h = math.dist(pie, c)
        if h > r + tol:
            return []
        media = 0.0 if h >= r - tol else math.sqrt((r - h) * (r + h))
        return [(pie[0] + s * media * ux, pie[1] + s * media * uy) for s in ((-1, 1) if media else (0,))]
    c1, r1 = pa[2], pa[3]
    d = math.dist(c1, c)
    if d <= tol or d > r1 + r + tol or d < abs(r1 - r) - tol:     # concéntricos (o el mismo círculo): sin cruces
        return []
    ux, uy = (c[0] - c1[0]) / d, (c[1] - c1[1]) / d
    a = max(-r1, min(r1, (r1 * r1 - r * r + d * d) / (2 * d)))
    toca = d >= r1 + r - tol or d <= abs(r1 - r) + tol
    h = 0.0 if toca else math.sqrt((r1 - a) * (r1 + a))
    m = (c1[0] + a * ux, c1[1] + a * uy)
    return [(m[0] - s * h * uy, m[1] + s * h * ux) for s in ((-1, 1) if h else (0,))]


def _parametro(prim, q):
    """Parámetro de `q`, que está sobre la recta o el círculo de `prim`; None si cae fuera de la primitiva."""
    t0, t1, periodica = dominio(prim)
    eps = 1e-9 * (t1 - t0)
    if prim[0] == "linea":
        (ax, ay), (bx, by) = prim[2], prim[3]
        t = ((q[0] - ax) * (bx - ax) + (q[1] - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)
    else:
        t = (math.atan2(q[1] - prim[2][1], q[0] - prim[2][0]) - (prim[4] if prim[0] == "arco" else 0.0)) % _DOS_PI
        if periodica:
            return t
        if t > _DOS_PI - eps:           # justo antes del comienzo del arco
            t -= _DOS_PI
    return min(max(t, t0), t1) if t0 - eps <= t <= t1 + eps else None


def recta_interseccion(a1, d1, a2, d2):
    """Cruce de dos rectas (punto, dirección). None si son paralelas."""
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-12:
        return None
    t = ((a2[0] - a1[0]) * d2[1] - (a2[1] - a1[1]) * d2[0]) / den
    return a1[0] + t * d1[0], a1[1] + t * d1[1]


def _cruces_recta_circulo(a, d, c, r):
    """Cruces de la recta (a, d unitario) con la circunferencia (c, r)."""
    fx, fy = a[0] - c[0], a[1] - c[1]
    b = fx * d[0] + fy * d[1]
    disc = b * b - (fx * fx + fy * fy - r * r)
    if disc < -1e-12:
        return []
    raiz = math.sqrt(max(disc, 0.0))
    return [(a[0] + t * d[0], a[1] + t * d[1]) for t in {-b - raiz, -b + raiz}]


def _cruces_circulos(c1, r1, c2, r2):
    d = math.dist(c1, c2)
    if d < 1e-12 or d > r1 + r2 + 1e-12 or d < abs(r1 - r2) - 1e-12:
        return []
    a = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
    h = math.sqrt(max(r1 * r1 - a * a, 0.0))
    ux, uy = (c2[0] - c1[0]) / d, (c2[1] - c1[1]) / d
    m = (c1[0] + a * ux, c1[1] + a * uy)
    return [(m[0] - h * uy, m[1] + h * ux), (m[0] + h * uy, m[1] - h * ux)]
