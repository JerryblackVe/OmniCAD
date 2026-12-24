"""B-1530: resolver un grupo con la copia de un desfase de spline como función de su madre, no como incógnita.

Sirve cuando algo usa la copia (cota, restricción, arco pegado) o al arrastrar. El problema es el MISMO que el del sistema
entero (mismos pesos y anclas; las ecuaciones del desfase se cumplen solas):

    mín Σ w²·(x(y) − ancla)²   con   F(x(y)) = 0

donde y son las incógnitas sin las coordenadas de la copia y x(y) agrega la copia: C(t) + lado·d·N(t) de la madre. Se
resuelve con Gauss-Newton: la matriz H = diag(w²) + Dqᵀ·diag(w²)·Dq es aproximada (Dq = derivada de la copia, de un x
anterior) y el gradiente y las filas de las restricciones son exactos (adjunta de la spline), así que el punto al que
converge es el exacto (un evento de arrastre puede cortar antes: `MAX_PASOS_ARRASTRE`). Si algo no cierra,
`resolver` devuelve None y rige el sistema entero."""
import time
from types import SimpleNamespace

import numpy as np

from . import solver as S
from .boceto import Spline
from .boceto_geometria import MAX_PUNTOS_SENSIBILIDAD, sensibilidad_spline

MAX_PASOS = 100            # con algo clavado a la copia converge lineal (falta la curvatura de la restricción en H)
MAX_PASOS_ARRASTRE = 25    # tope por evento del ratón: con 150 puntos, más no entra en `bloqueo_ui_ms`
# En un boceto grande el evento corta por tiempo apenas cumple; rearmar H (~0,3 s con 400 puntos) o rendirse y caer al
# sistema entero (16–40 s) traba la ventana: retrocede con la H que tiene y sigue en el evento siguiente o al soltar
INCOGNITAS_GRANDE = 600     # len(x): unos 170 puntos de madre
PLAZO_ARRASTRE = 0.05       # s de vueltas por evento del ratón en un boceto grande
VUELTAS_MINIMAS = 6         # con menos, la corrección de H (L-BFGS) no arranca y con el ratón quieto no converge nunca
VUELTAS_CON_H_VIEJA = 10   # pasadas estas, la madre cambió demasiado: rearmar H sale más barato que seguir
# Al soltar (B-1530), en tandas, como eventos seguidos con el ratón quieto: termina si converge, si en una ventana la mejor
# forma se movió menos de 1e-3 mm, o en el tope.
MAX_PASOS_SOLTAR = 400
VENTANA_SOLTAR = 100       # varios eventos: un atasco tiene antes varios rearmados de H
MAX_INCOGNITAS = 2500      # H es densa: más allá conviene el sistema entero (disperso)
MAX_AJENAS = 200           # incógnitas y ecuaciones fuera de las madres: un boceto grande va por ventana o disperso


class _Copia:
    """La copia de un desfase: q(x) = C(t) + lado·d·N(t) de su madre, su derivada y la adjunta."""

    def __init__(self, sis, directa):
        madre, pids, self.ts, self.lado, self.d = directa
        c = sis.b.curvas[madre]
        if not (isinstance(c, Spline) and c.modo == "ajuste" and c.grado == 5 and not c.manijas
                and len(c.pts) <= MAX_PUNTOS_SENSIBILIDAD):
            raise ValueError("madre sin derivada exacta")
        self.cerrada, self.madre = c.cerrada, c.pts
        self.fija = np.array([sis.b.coords(p) for p in c.pts], dtype=float)
        ix = np.array([sis.idx_p.get(p, (-1, -1)) for p in c.pts]).ravel()
        self.libre = ix >= 0                  # coordenadas de la madre que son incógnitas
        self.xm = ix[self.libre]
        self.iq = np.array([sis.idx_p[p] for p in pids]).ravel()
        self.pids, self.bases = pids, None

    def puntos(self, x):
        m = self.fija.copy().ravel()
        m[self.libre] = x[self.xm]
        return m.reshape(-1, 2)

    def _curva(self, x):
        """((C'/|C'|, |C'|) en cada t, adjunta de los polos, q) de la madre en x; deja armadas las bases B y B' en los t."""
        from scipy import sparse
        from scipy.interpolate import BSpline
        polos, nudos, p, producto = sensibilidad_spline(self.puntos(x), self.cerrada, adjunta=True)
        polos = np.asarray(polos, dtype=float)
        if self.bases is None:                # los nudos solo dependen de la cantidad de puntos y los t son fijos
            t0, t1 = nudos[p], nudos[-p - 1]
            ts = self.ts if self.cerrada else np.clip(self.ts, t0, t1)
            base = BSpline(np.asarray(nudos, dtype=float), np.eye(len(polos)), p)
            self.bases = sparse.csr_matrix(base(ts)), sparse.csr_matrix(base(ts, 1)), np.asarray(nudos), p
        B, B1 = self.bases[:2]
        C, D = B @ polos, B1 @ polos
        n = np.hypot(D[:, 0], D[:, 1])
        n[n == 0] = 1.0
        tau = D / n[:, None]
        N = np.column_stack([-tau[:, 1], tau[:, 0]])
        return (tau, n), producto, C + self.lado * self.d * N

    def q(self, x):
        tau_n, producto, q = self._curva(x)
        self.estado = tau_n, producto
        return q.ravel()

    def adjunta(self, G):
        """Gᵀ·dq/dm en el x del último `q`: G (2·copia × k) → (2·madre × k)."""
        (tau, n), producto = self.estado
        B, B1 = self.bases[:2]
        k = G.shape[1]
        G = G.reshape(-1, 2, k)
        # dN = R·(I − ττᵀ)/|C'| · dC', con R el giro de 90°: su traspuesta es (I − ττᵀ)/|C'| · Rᵀ
        g = np.stack([G[:, 1], -G[:, 0]], axis=1)
        g = (g - tau[:, :, None] * (tau[:, :, None] * g).sum(1, keepdims=True)) * (self.lado * self.d / n)[:, None, None]
        V = (B.T @ G.reshape(len(n), 2 * k) + B1.T @ g.reshape(len(n), 2 * k)).reshape(-1, 2, k)
        return producto(V).reshape(-1, k)

    def derivada(self, x):
        """dq/dm densa (2·copia × 2·madre) en x: solo para armar H."""
        from scipy.interpolate import BSpline
        self.q(x)
        (tau, n), _producto = self.estado
        _polos, _nudos, _p, dP = sensibilidad_spline(self.puntos(x), self.cerrada)
        S3 = dP.reshape(2 * len(self.madre), -1, 2).transpose(1, 2, 0)
        nudos, p = self.bases[2:]
        t0, t1 = nudos[p], nudos[-p - 1]
        curva = BSpline(nudos, S3, p)
        ts = self.ts if self.cerrada else np.clip(self.ts, t0, t1)
        dC, dD = curva(ts), curva(ts, 1)
        dtau = (dD - tau[:, :, None] * (tau[:, :, None] * dD).sum(1, keepdims=True)) / n[:, None, None]
        dN = np.stack([-dtau[:, 1], dtau[:, 0]], axis=1)
        return (dC + self.lado * self.d * dN).reshape(2 * len(tau), -1)


def _en_orden(boceto, directas):
    """Las copias con la madre antes que la hija (desfase de un desfase); None si dos comparten puntos o hacen un ciclo."""
    de = {pid: k for k, d in enumerate(directas) for pid in d[1]}
    orden, vistas = [], set()

    def poner(k):
        if k not in vistas:
            vistas.add(k)
            for pid in boceto.curvas[directas[k][0]].puntos():
                if pid in de:
                    poner(de[pid])
            orden.append(directas[k])

    for k in range(len(directas)):
        poner(k)
    hechas = set()
    for madre, pids, *_resto in orden:
        if hechas.intersection(pids) or any(q in de and q not in hechas for q in boceto.curvas[madre].puntos()):
            return None
        hechas.update(pids)
    return orden


class _Inversa:
    """v → B⁻¹·v (columnas), con B la matriz H corregida por los pasos dados (L-BFGS): H sola ignora la curvatura de la copia."""

    def __init__(self, H):
        self.H, self.pares = H, []

    def corregir(self, s, y):
        sy = float(s @ y)
        if sy > 1e-12 * float(np.linalg.norm(s) * np.linalg.norm(y)):
            self.pares = [*self.pares[-23:], (s, y, 1.0 / sy)]

    def __call__(self, V):
        from scipy.linalg import cho_solve
        V, usados = V.copy(), []
        for s, y, r in reversed(self.pares):
            a = r * (s @ V)
            V -= np.outer(y, a)
            usados.append(a)
        V = cho_solve(self.H, V)
        for (s, y, r), a in zip(self.pares, reversed(usados), strict=True):
            V += np.outer(s, a - r * (y @ V))
        return V


def resolver(boceto, valores, g, arrastrado, menor_cambio, fijos, referencia=None, previo=None):
    """(vista, y, error, A, rango) de la parte `g`, como `solver._resolver_parte`, o None si no se puede o no converge.
    Escribe en el boceto solo si cumple. Con `arrastrado` (un evento del ratón) no calcula A ni el rango. `previo`: dict
    donde se guarda H, con sus correcciones, entre los eventos de un arrastre y, si el evento cortó sin converger,
    `previo["sigue"](plazo)` para terminarlo al soltar."""
    sis = S._Sistema(boceto, valores, g, quieto=arrastrado, fijos=fijos, desfases="incognitas")
    if (not sis.directas or any(r.tipo == "concentrica" for r in sis._restricciones)
            or arrastrado is None and (sis.giros or sis.largos_angulo)):     # el ratón no usa los giros de la cota de ángulo
        return None
    pids_copia = {p for d in sis.directas for p in d[1]}
    curva = boceto.curvas.get(arrastrado)
    if pids_copia.intersection(curva.puntos() if curva else []):
        return None                       # arrastrar la curva entera de la copia: lo hace el sistema entero
    if arrastrado is not None and S._quietos(boceto, g, arrastrado):
        return None                       # B-707: hay una spline que se prefiere quieta
    if (orden := _en_orden(boceto, sis.directas)) is None:
        return None
    sis.directas = orden
    try:
        copias = [_Copia(sis, d) for d in sis.directas]
    except ValueError:                    # una madre sin derivada exacta (elipse, manijas, demasiados puntos)
        return None
    # Un contacto acotado a su tramo (línea tangente) no sabe llevarlo: solo lo toma al soltar, con todo ya casi cumplido
    # y cada copia donde la pide su madre (no mueve nada; por el sistema entero, con 100 puntos, eran 7 a 40 s)
    if sis._tramos_tangencia and (arrastrado is not None or max(
            np.abs(sis.residuos(sis.x0)).max(), *(np.abs(c.q(sis.x0) - sis.x0[c.iq]).max() for c in copias))
            >= S.TOLERANCIA_ACEPTA_ARRASTRE):
        return None
    iq = np.concatenate([c.iq for c in copias])
    libre = np.ones(len(sis.x0), bool)
    libre[iq] = False
    ny = int(libre.sum())
    xm = np.unique(np.concatenate([c.xm for c in copias]))
    encadenadas = not libre[xm].all()     # una madre es a su vez una copia
    ajenas = ny - int(libre[xm].sum())
    if not ny or ny > MAX_INCOGNITAS or ajenas > MAX_AJENAS or len(sis.terminos) > MAX_AJENAS:
        return None
    pos = np.cumsum(libre) - 1            # índice de x → índice de y
    pesos, ancla, inicio = S._pesos_y_ancla(sis, arrastrado, menor_cambio, referencia)
    w2 = (pesos / S._PESO_REGULARIZACION) ** 2
    meta, cursor = [], np.zeros(0)
    if arrastrado in pids_copia:    # B-2011: va al cursor como dos ecuaciones; con el peso del arrastre, Gauss-Newton diverge
        meta = list(sis.idx_p[arrastrado])
        cursor, w2[meta] = ancla[meta], sis.cuenta[meta]

    def completar(y):
        x = np.zeros(len(sis.x0))
        x[libre] = y
        for c in copias:
            x[c.iq] = c.q(x)
        return x

    def por_la_copia(G):
        """Eᵀ·G con E = dx/dy: las filas de cada copia bajan a su madre por la adjunta, la hija antes que la madre."""
        G = G.copy()
        for c in reversed(copias):
            if np.any(G[c.iq]):
                G[c.xm] += c.adjunta(G[c.iq])[c.libre]
        return G[libre]

    def armar(x):
        from scipy.linalg import cho_factor
        H = np.diag(w2[libre])
        if not np.any(w2[iq] > 1e-6):     # copias sueltas (B-2063): no tiran, H es la de la madre sola
            return cho_factor(H)
        if encadenadas:     # dx/dy: la derivada de la hija pasa por la de su madre. shortcut: densa (len(x) × ny)
            E = np.zeros((len(libre), ny))
            E[libre] = np.eye(ny)
        for c in copias:
            if encadenadas:
                E[c.iq] = Dq = c.derivada(x)[:, c.libre] @ E[c.xm]
                H += Dq.T @ (w2[c.iq, None] * Dq)
                continue
            if np.min(w2[libre][pos[c.xm]], initial=np.inf) > 1e6 * np.max(w2[c.iq]):
                continue        # la madre pesa como original (cambio de cota): Dqᵀ·Dq no llega a 1e-6 de su diagonal
            Dq = c.derivada(x)[:, c.libre]
            H[np.ix_(pos[c.xm], pos[c.xm])] += Dq.T @ (w2[c.iq, None] * Dq)
        try:
            return cho_factor(H)
        except np.linalg.LinAlgError:   # B-2149: en una cúspide de la copia Dq se dispara y el redondeo gana a diag(w²)
            H[np.diag_indices_from(H)] *= 1 + 1e-10     # H solo guía el paso: el punto al que converge no cambia
            return cho_factor(H, overwrite_a=True)

    arrastre = arrastrado is not None
    grande = arrastre and len(sis.x0) >= INCOGNITAS_GRANDE
    paso_tol, cumple = (2e-5, S.TOLERANCIA_ACEPTA_ARRASTRE) if arrastre else (1e-5, S.TOLERANCIA)
    clave = (libre.tobytes(), tuple((tuple(c.madre), tuple(c.pids), c.d, c.lado) for c in copias), w2.tobytes())
    inversa = previo.get(clave) if previo is not None else None
    y = inicio[libre]

    def evaluar(y):
        x = completar(y)
        F = sis.residuos(x) if sis.terminos else np.zeros(0)
        return x, np.concatenate([F, x[meta] - cursor])

    def valor(x, F, rho):
        return 0.5 * float(np.sum(w2 * (x - ancla) ** 2)) + rho * float(np.abs(F).sum())

    with S.un_hilo():
        x, F = evaluar(y)
        vieja = inversa is not None      # de un evento anterior: si no alcanza, se rehace (una vez)
        if inversa is None:
            inversa = _Inversa(armar(x))
        antes, lam, errores = None, None, []        # antes: (y, gradiente, filas) del paso anterior, para corregir H
        mejor = marca = None            # solo al soltar: (objetivo, x que cumple) y (vuelta, x) de la ventana
        vueltas = 0

        def iterar(pasos, plazo=None):
            """Hasta `pasos` vueltas (o hasta `plazo`): True convergió, False quedó a medias, None no va a cumplir."""
            nonlocal y, x, F, inversa, vieja, antes, lam, errores, vueltas, mejor, marca
            for _ in range(pasos):
                err = float(np.max(np.abs(F), initial=0.0))
                if (plazo is not None and time.perf_counter() > plazo
                        and (not grande or err < cumple and vueltas >= VUELTAS_MINIMAS)):
                    break
                vueltas += 1
                if mejor is not None:           # el objetivo puede subir (la normal de la madre salta): se guarda la mejor
                    if vueltas % MAX_PASOS_ARRASTRE == 0:     # otro evento: sin correcciones viejas (daban pasos de metros)
                        antes, errores, vieja = None, [], True
                    if err < cumple and (f := valor(x, F, 0.0)) < mejor[0]:
                        mejor = f, x
                    if vueltas - marca[0] >= VENTANA_SOLTAR:
                        if np.max(np.abs(mejor[1] - marca[1])) < 1e-3:
                            return True
                        marca = vueltas, mejor[1]
                # B-1981: un dibujo que ya cumple no se corre al volver a resolverlo (Deshacer, abrir el archivo)
                if not (arrastre or errores) and err < cumple and np.max(np.abs(x - sis.x0), initial=0.0) < cumple:
                    return True
                g_y = por_la_copia((w2 * (x - ancla))[:, None])[:, 0]
                A = np.zeros((0, ny))
                if len(F):
                    filas = np.zeros((len(meta), len(x)))
                    filas[range(len(meta)), meta] = 1.0
                    J = np.vstack([S._jacobiano(sis, x), filas]) if sis.terminos else filas
                    A = por_la_copia(J.T).T
                if antes is not None:
                    inversa.corregir(y - antes[0], g_y + A.T @ lam - (antes[1] + antes[2].T @ lam))
                delta = -inversa(g_y[:, None])[:, 0]
                lam = np.zeros(len(F))
                if len(F):
                    Z = inversa(A.T)
                    M = A @ Z
                    escala = 1 / np.sqrt(np.maximum(np.diag(M), 1e-300))
                    lam = escala * np.linalg.lstsq(escala[:, None] * M * escala, escala * (-F - A @ delta), rcond=None)[0]
                    delta = delta + Z @ lam
                paso = float(np.max(np.abs(delta), initial=0.0))
                if not np.isfinite(paso):
                    return None
                if paso < paso_tol and err < cumple:
                    return True
                errores.append(err)
                if vieja and len(errores) > VUELTAS_CON_H_VIEJA:
                    inversa, vieja, antes, errores = _Inversa(armar(x)), False, None, []
                    continue
                if not (grande or arrastre) and len(errores) > 10 and err >= cumple and err > 0.5 * errores[-11]:
                    return None                                # no va a cumplir (un conflicto): que lo diga el sistema entero
                # búsqueda de línea: con la copia muy curvada el paso entero se pasa de largo
                rho = 2.0 * float(np.max(np.abs(lam), initial=0.0)) + 1.0
                actual = valor(x, F, rho)
                antes, alfa = (y, g_y, A), 1.0
                while True:
                    nuevo = y + alfa * delta
                    x, F = evaluar(nuevo)
                    if valor(x, F, rho) <= actual * (1 + 1e-12) or paso * alfa < paso_tol:
                        y = nuevo
                        break
                    if vieja and not (grande and mejor is None):   # se descarta el paso y se rehace H donde estábamos
                        x, F = evaluar(y)
                        inversa, vieja, antes = _Inversa(armar(x)), False, None
                        break
                    alfa /= 4
            return False

        convergio = iterar(MAX_PASOS_ARRASTRE if arrastre else MAX_PASOS,
                           time.perf_counter() + PLAZO_ARRASTRE if grande else None)
        # shortcut: en un tirón que cruza la copia la cola converge lineal y el sistema entero tarda segundos. El evento
        # escribe lo que llevó (cumple, y la búsqueda de línea no lo empeoró) y el siguiente, o soltar, sigue desde ahí.
        if convergio is None or not (convergio or arrastre and np.max(np.abs(F), initial=0.0) < cumple):
            return None
        err = float(np.max(np.abs(F), initial=0.0))
        if previo is not None:
            previo.clear()
            previo[clave] = inversa

        def seguir(plazo):
            """Al soltar: el mismo evento, desde donde quedó, hasta `plazo`. Escribe la mejor forma que cumple y devuelve
            True cuando no hay más que hacer (convergió, no puede o llegó a `MAX_PASOS_SOLTAR`)."""
            nonlocal mejor, marca, vueltas
            with S.un_hilo():
                if mejor is None:
                    vueltas, mejor, marca = 0, (valor(x, F, 0.0), x), (0, x)
                listo = iterar(MAX_PASOS_SOLTAR - vueltas, plazo)
                if listo and np.max(np.abs(F), initial=0.0) < cumple and valor(x, F, 0.0) < mejor[0]:
                    mejor = valor(x, F, 0.0), x
            sis.escribir(mejor[1])
            return listo is not False or vueltas >= MAX_PASOS_SOLTAR

        if arrastre:
            sis.escribir(x)
            if not convergio and previo is not None:
                previo["sigue"] = seguir
            return None, None, err, None, None
        # grados de libertad y entidades determinadas, con las filas exactas de las restricciones
        A = por_la_copia(S._jacobiano_rango(sis, x).T).T if sis.terminos else np.zeros((0, ny))
        rango = int(np.linalg.matrix_rank(A, tol=1e-6)) if A.size else 0
        determinadas = _copias_determinadas(sis, copias, A, rango, x, por_la_copia) if rango else set()
    if any(x[i] < 0 for i in sis.idx_r.values()):
        return None                       # el radio negativo (B-582) lo informa el sistema entero
    sis.escribir(x)
    vista = SimpleNamespace(
        b=boceto, x0=y, deriva={}, directas=sis.directas, copias_determinadas=determinadas,
        idx_p={p: (pos[i], pos[j]) for p, (i, j) in sis.idx_p.items() if p not in pids_copia},
        idx_r={c: pos[i] for c, i in sis.idx_r.items()}, escribir=lambda _y: None)
    return vista, y, err, A, rango


def _copias_determinadas(sis, copias, A, rango, x, por_la_copia):
    """Puntos de la copia que las restricciones fijan (p. ej. coincidente con un punto fijo): su derivada está en el
    espacio de filas de A. Solo pueden serlo los que alguna ecuación usa; los demás siguen a su madre."""
    J = S._jacobiano(sis, x)
    usados = [(c, k, p) for c in copias for k, p in enumerate(c.pids) if np.any(J[:, c.iq[2 * k:2 * k + 2]])]
    if not usados:
        return set()
    Q = np.linalg.svd(A.T, full_matrices=False)[0][:, :rango]     # no QR: puede haber filas repetidas
    for c in copias:
        c.q(x)                    # deja el estado de la adjunta en x
    salida = set()
    for c, k, pid in usados:
        G = np.zeros((len(x), 2))
        G[c.iq[2 * k], 0] = G[c.iq[2 * k + 1], 1] = 1.0
        D = por_la_copia(G)
        if np.all(np.linalg.norm(D - Q @ (Q.T @ D), axis=0) <= 1e-5 * np.maximum(np.linalg.norm(D, axis=0), 1e-12)):
            salida.add(pid)
    return salida
