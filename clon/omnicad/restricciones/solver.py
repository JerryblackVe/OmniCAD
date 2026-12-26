# -*- coding: utf-8 -*-
"""
Solver numérico de restricciones de boceto (kernel de restricciones).

Fusion 360 no documenta su solver (informe_analisis.md §1: el módulo no se identificó),
solo su comportamiento: restricciones geométricas + cotas, estado "totalmente restringido"
(`isFullyConstrained`) y errores ante restricciones en conflicto. Acá se implementa con un
enfoque estándar y propio:

  - Incógnitas: coordenadas (u, v) de los puntos no fijos, radios de círculos y radios menores de
    elipses no fijos, y parámetros auxiliares de contacto (punto sobre spline, tangencia entre curvas
    libres) que se estiman en cada resolución.
  - Cada restricción/cota aporta residuos que valen 0 cuando se cumple.
  - Se minimiza la suma de cuadrados con `scipy.optimize.least_squares` (Levenberg-Marquardt),
    más una regularización muy débil hacia la posición actual: así lo que queda libre
    (sub-restringido) no "salta", se mueve lo mínimo.
  - Grados de libertad restantes = incógnitas − rango del jacobiano de las restricciones.
  - Antes del numérico (SC4), coincidencias y horizontales/verticales se cumplen por construcción: esas
    coordenadas comparten incógnita (`_Sistema._fusionar`). Mismo mínimo y mismos grados de libertad, con
    muchas menos incógnitas (400 líneas encadenadas: arrastre de 23 s a ~0,27 s).

`auto_restringir` es la versión propia de AutoConstrain (SKT-AUTO-CONSTRAIN).
"""
import math
import time
from dataclasses import dataclass, field

import numpy as np

from .. import nativo
from ..hilos_blas import un_hilo
from . import auto_candidatos, diario
from .boceto import (CIRCULARES, ELIPTICAS, Arco, ArcoElipse, Circulo, Elipse, ErrorBoceto, Linea, Spline,
                     Cota, _numero, distancia_con_circulo, dominio, el_mas_cercano, evaluar_primitiva, mas_cercano,
                     primitivas_entidad,
                     puntos_primitiva, signos_cuadrante)
from .boceto_entidades import NOMBRES_ENTIDAD, TIPOS_COTA, TIPOS_RESTRICCION, largo_de_aviso
from .boceto_geometria import MAX_PUNTOS_SENSIBILIDAD, _bases_varias, sensibilidad_spline

TOLERANCIA = 1e-6
TOLERANCIA_ACEPTA_ARRASTRE = 1e-3  # mm: un movimiento del ratón se da por bueno con este residuo (soltar vuelve a exigir TOLERANCIA)
TOLERANCIA_ARRASTRE = 1e-10  # de Levenberg-Marquardt en un evento de arrastre: soltar vuelve a resolver todo a 1e-14
_DERIVADA = 1 << 40            # operando de la cinta: coordenada de una copia de patrón (`_Sistema._describir_copia`)
_PESO_REGULARIZACION = 1e-8  # No sesgar las restricciones de cadenas largas durante el arrastre.
# B-466: al agregar una tangente o una curvatura con el comando (`acomodar_tangente`), la primera corrida prefiere el
# menor cambio (con 1e-8 la spline se estiraba fuera de la vista); el pulido con `_PESO_REGULARIZACION` quita el sesgo.
# No va en toda resolución: le quitaría peso a `_PESO_ORIGINAL` (desfases) y a las copias de un patrón.
_PESO_MENOR_CAMBIO = 1e-4
_PESO_ARRASTRE = 1.0
_PESO_ORIGINAL = 1e-3  # Una curva desfasada se queda quieta: al cambiar la cota se mueve la copia, como en Fusion.
_PESO_COPIA_SUELTA = 1e-4     # B-2063: casi nada (no 0: sin peso el sistema entero queda sin su ancla)
_PESO_RADIO = 1e3      # B-585: el radio pesa más que una coordenada: cambiarlo mueve todo el círculo.
_ESCALA_TANGENTE = 10.0      # mm: convierte el seno del ángulo en un residuo comparable a una distancia
_ESCALA_CURVATURA = 100.0    # mm²
TOPE_AUTO_RESTRINGIR = 500
MAX_INTENTOS_EXTRA = 6       # alternativas repetidas que se descartan antes de rendirse (cada una cuesta un cálculo entero)
TOPE_TERMINAR_AUTO = 250      # «Terminar con AutoConstrain» de Fusion no corre con más de 250 entidades
# P-10b-f: códigos de los términos que Rust evalúa (`rust/src/solver.rs`, mismos números y mismas cuentas)
_DIF, _DIST, _DIST2, _DSIG, _PARPERP, _MEDIO, _SIMET, _ROT, _RK, _RDIF, _PCIRC, _ANG, _TANG, _CURV, _TPERP, _TLA, _TLC, _CC, \
    _SPT, _SDIST, _SPERP, _LIBRE_21, _SEPV, _SEP2, _DESL, _DESC, _ELI, _ELN, _ELT, _ELA, \
    _EDES, _DESN, _CONT, _PMA, _BORDE = range(35)
TROZO_EVALUACIONES = 60     # evaluaciones por tramo de Levenberg-Marquardt (ver `_resolver_grupo`)
VENTANA_MESETA = 4       # trozos seguidos con los que se mide el ritmo de bajada del costo: si no va a cumplir, se corta (`_resolver_grupo`)
PUNTOS_QUINTICA_RUST = 20   # hasta acá la quíntica va por Rust (densa, O(n³)); con más, la dispersa de Python es más rápida
PASO_JACOBIANO_LM = 1e-5    # SOLVER-FUSION: paso del jacobiano de LM en un evento de arrastre (Fusion lo deriva exacto,
                            # VCSNonLinearEqFAD). Con 1e-7 el ruido de la quíntica (B-463) pedía 15 iteraciones por movimiento en
                            # vez de 4. Soltar (tolerancia 1e-6, curvatura B-658) y el rango siguen con 1e-7
UMBRAL_VENTANA = 40         # puntos de la parte arrastrada desde los que un movimiento resuelve solo una ventana (B-111)
RADIO_VENTANA = 1           # pasos de vínculos alrededor del punto arrastrado que entran a la ventana; el resto se congela
TROZOS_PARA_CUMPLIR = 40    # B-1411: a este ritmo de bajada, trozos de más que se esperan para cumplir; más: es un conflicto (`_resolver_grupo`)
_PESO_LARGO_AJENO = 1e-3    # H6: en la pasada previa de un ángulo, el largo de las otras líneas (no le gana a los dos que giran)
UMBRAL_TRF = 200            # RS-S1: incógnitas desde las que una resolución completa va con «trf» y el jacobiano disperso (LSMR)
                            # en vez del QR denso de «lm»: 120 splines de 2,7 s a 0,5 s. Con pocas incógnitas «trf» llega a
                            # otro punto de un boceto subdeterminado (40 mm con 5 splines); desde ~240, a menos de 1e-4 mm
# shortcut: la pasada de `_Lados` es densa (84 ms con 242 incógnitas, 517 ms con 402): arriba de esto, una sola parte
TOPE_LADOS = 300            # tan grande queda como antes. Con la derivada dispersa exacta se podría subir (B-2049)
CACHE_SPLINES = True          # guardar la primitiva de cada spline por sus coordenadas (B-111); los tests lo apagan para comparar
SENSIBILIDAD_SPLINES = True   # P-185b: el jacobiano mueve los polos de la quíntica con su derivada (`_spline_movida`); los tests lo apagan


class ResultadoSolver:
    def __init__(self, estado, gdl, residuo_max, mensaje="", determinadas=frozenset()):
        self.estado = estado            # 'ok' | 'inconsistente'
        self.gdl = gdl                  # grados de libertad que quedan
        self.residuo_max = residuo_max
        self.mensaje = mensaje
        self.aviso = ""                 # B-2120: el renglón que la ventana muestra en lugar del genérico, si hay uno
        # Entidades que ya no se pueden mover (Fusion las dibuja en negro/blanco; las libres, en azul).
        self.determinadas = frozenset(determinadas)
        self.grupos = 0                 # partes independientes que entraron al resolver (REN-01, solo para el registro)
        self.sin_ventana = False        # un arrastre dejó de usar la ventana local (ver `_resolver_arrastre`)
        self.por_grupo = {}             # REN-03: {firma de una parte resuelta: (gdl, error, libres_p, libres_r)}

    @property
    def ok(self):
        return self.estado == "ok"

    @property
    def totalmente_restringido(self):
        return self.ok and self.gdl == 0

    def descripcion(self):
        if not self.ok:
            return f"Restricciones en conflicto (error {largo_de_aviso(self.residuo_max, f'{self.residuo_max:.3g}')}). {self.mensaje}".strip()
        estado = "Totalmente restringido." if self.gdl == 0 else f"Sub-restringido: quedan {self.gdl} grados de libertad."
        return f"{self.aviso} {estado}".strip()


def _signo(v):
    return 1.0 if v >= 0 else -1.0


def _cruz(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _en_tramo(prim, t):
    """B-564: el parámetro de un contacto, dentro del tramo de la curva (no en la prolongación de una spline abierta)."""
    a, z, periodica = dominio(prim)
    return t if periodica else min(max(t, a), z)


def _unitario(v):
    n = math.hypot(*v) or 1e-12
    return v[0] / n, v[1] / n


def _afinar_contacto(residuo, inicio, tope=TOLERANCIA):
    """B-121: afina parámetros de contacto con la geometría quieta. Si la restricción ya se cumple, el solver arranca
    de la solución y no mueve nada; si no, queda el arranque de siempre (punto más cercano o muestras), así una
    restricción nueva se resuelve igual que antes. Sin recortar al tramo: el solver tampoco lo hace, y el contacto
    puede caer en la prolongación de la curva (recortarlo al extremo en cada pasada era la deriva)."""
    from scipy.optimize import least_squares
    s = least_squares(residuo, inicio, method="lm", xtol=1e-15, ftol=1e-15, gtol=1e-15, max_nfev=200)
    return [float(v) for v in s.x] if max(abs(v) for v in residuo(s.x)) < tope else list(inicio)


def _contacto_exacto(pa, pb, ta, tb, buscar=True):
    """Parámetros de contacto de una tangencia general entre las primitivas `pa` y `pb` (ver `_afinar_contacto`)."""
    def residuo(t):
        Ca, Da = evaluar_primitiva(pa, t[0], 1)
        Cb, Db = evaluar_primitiva(pb, t[1], 1)
        return [Ca[0] - Cb[0], Ca[1] - Cb[1], _cruz(_unitario(Da), _unitario(Db)) * _ESCALA_TANGENTE]
    t = _afinar_contacto(residuo, [ta, tb])
    if not buscar or "linea" not in (pa[0], pb[0]) or max(map(abs, residuo(t))) < TOLERANCIA:
        return t
    # B-1530: de una línea solo se muestrean las puntas, así que el arranque cae lejos del contacto. Si YA es tangente a
    # mitad del tramo (como la deja un arrastre), ese es el contacto: sin esto, soltar deformaba la curva para cumplirlo
    # en otro lado (12 s)
    linea, curva = (pa, pb) if pa[0] == "linea" else (pb, pa)
    puntos = puntos_primitiva(curva, 96)
    d = [mas_cercano(linea, q)[1] for q in puntos]
    valles = [i for i in range(len(d)) if d[i] <= min(d[max(i - 1, 0):i + 2])]
    for i in sorted(valles, key=d.__getitem__)[:4]:
        otro = _afinar_contacto(residuo, [mas_cercano(pa, puntos[i])[0], mas_cercano(pb, puntos[i])[0]],
                                TOLERANCIA_ACEPTA_ARRASTRE)
        if max(map(abs, residuo(otro))) < TOLERANCIA_ACEPTA_ARRASTRE and all(
                abs(_en_tramo(prim, u) - u) < 1e-9 for prim, u in zip((pa, pb), otro, strict=True)):
            return otro
    return t


def _desfases_de(boceto, valores, restricciones, cotas, fijos_p):
    """B-1530: los desfases de spline con sus t (B-231) y su cota, que definen su copia: cada punto es C(t) + lado·d·N(t)
    de la madre. Devuelve [(restricción, cota, (madre, puntos de la copia, ts, lado, d), sola)]; `sola`: nada más usa la
    copia."""
    hallados = []
    for r in restricciones:
        if r.tipo != "desfase" or len(r.entidades) != 2:
            continue
        madre, cid = r.entidades
        copia, par, lado = boceto.curvas.get(cid), r.datos.get("parametros") or {}, r.datos.get("lado")
        if not (isinstance(copia, Spline) and copia.modo == "ajuste" and not copia.manijas and lado is not None
                and all(str(p) in par for p in copia.pts) and not fijos_p.intersection(copia.pts)):
            continue
        suyas = [c for c in cotas if c.tipo == "desfase" and c.entidades == r.entidades]
        if len(suyas) != 1 or suyas[0].id not in valores:
            continue
        suyos = {cid, *copia.pts}
        pegadas = [k for k in boceto.curvas.values() if k is not copia and suyos.intersection(k.puntos())]
        suyos.update(k.id for k in pegadas)      # una línea que cierra la punta no suma ecuaciones: solo si la restringen
        sola = not (any(isinstance(k, (Arco, ArcoElipse)) for k in pegadas)     # traen su ecuación (el radio)
                    or any(o is not r and o is not suyas[0] and suyos.intersection(o.entidades)
                           for o in (*restricciones, *cotas)))
        ts = np.array([par[str(p)] for p in copia.pts], dtype=float)
        hallados.append((r, suyas[0], (madre, copia.pts, ts, lado, valores[suyas[0].id]), sola))
    return hallados


def _copias_sueltas(boceto, valores, arrastrado):
    """B-2149/B-2063: [(restricción, puntos)] de las copias de desfase de spline que pueden seguir a su madre al arrastrar:
    nada propio las sujeta (cota, restricción, punto fijo, arco pegado o el ratón), ni a las copias hechas sobre ellas."""
    rs = list(boceto.restricciones.values())
    if not any(r.tipo == "desfase" for r in rs):
        return []
    ks = [k for k in boceto.cotas.values() if not k.referencia]
    sueltas = {r.entidades[1]: (r, k, directa[1]) for r, k, directa, _sola in _desfases_de(boceto, valores, rs, ks, _fijos(boceto)[0])}
    while True:
        propias = {id(o) for r, k, _pids in sueltas.values() for o in (r, k)}
        sujetas = []
        for cid, (_r, _k, pids) in sueltas.items():
            suyos = {cid, *pids}
            pegadas = [c for c in boceto.curvas.values() if c.id != cid and suyos.intersection(c.puntos())]
            suyos.update(c.id for c in pegadas)
            if (arrastrado in suyos or any(isinstance(c, (Arco, ArcoElipse)) for c in pegadas)
                    or any(suyos.intersection(o.entidades) and not (id(o) in propias and cid in o.entidades)
                           for o in (*rs, *ks))):
                sujetas.append(cid)
        if not sujetas:
            return [(r, pids) for r, _k, pids in sueltas.values()]
        for cid in sujetas:
            del sueltas[cid]


class _Sistema:
    """Arma el vector de incógnitas y la función de residuos de un boceto."""

    def __init__(self, boceto, valores_cotas, grupo=None, fusionar=False, quieto=None, derivar=False, fijos=None, desfases=None):
        """`grupo` (de `_grupos`) limita el sistema a una parte independiente del boceto: sus incógnitas y
        sus términos. Sin grupo, el boceto entero (como siempre). `fusionar` (SC4): ver `_fusionar`. `derivar`: las
        copias de los patrones no son incógnitas (`_derivar`), salvo el punto `quieto` (el arrastrado). `fijos`: el
        resultado de `_fijos(boceto)` ya calculado (con ~500 grupos, recorrer el boceto por cada uno costaba). `desfases`
        (B-1530, `_desfases_directos`): las copias de desfase de spline salen de sus ecuaciones; "calculadas": las que nada
        más usa tampoco son incógnitas (se calculan al final); "incognitas": todas siguen en x (`solver_desfase`)."""
        self.b = boceto
        self.valores = valores_cotas
        self.quieto = quieto           # el punto arrastrado (B-667b: la línea perpendicular gira alrededor de él)
        self._cache = {}
        self._movida = None            # P-185b: (x, xp, columnas) mientras `_jacobiano` evalúa una columna
        self._movida_hecha, self._base_movida = {}, {}   # B-1530: por curva, (xp, primitiva) y (x0, derivada, índices)
        rs = nativo.disponible()
        self._rs = rs if hasattr(rs, "spline_extremos") else None      # un .pyd viejo no la trae: rige Python
        self._curvas = list(boceto.curvas.values()) if grupo is None else grupo["curvas"]
        self._restricciones = list(boceto.restricciones.values()) if grupo is None else grupo["restricciones"]
        self._cotas = [c for c in (boceto.cotas.values() if grupo is None else grupo["cotas"]) if not c.referencia]
        self.fijos_p, self.fijos_r = fijos or _fijos(boceto)
        if grupo is not None and "congelados" in grupo:      # ventana de un arrastre: lo que queda afuera es constante
            self.fijos_p = self.fijos_p | grupo["congelados"][0]
            self.fijos_r = self.fijos_r | grupo["congelados"][1]
        self.deriva, mismo_radio = self._derivar(grupo, quieto) if derivar else ({}, {})
        raiz, self._cumplidas = self._fusionar() if fusionar else ((lambda k: k), set())
        self._cumplidas |= {r.id for r in self.deriva.values()} | set(mismo_radio.values())
        self._cumplidas |= self._implicadas_poligono()
        self.directas = self._desfases_directos(desfases == "calculadas") if desfases else []
        # idx_p[pid] = (índice de x, índice de y). Fusionadas, varias coordenadas comparten una incógnita, que
        # arranca en su promedio; `cuenta` dice cuántas coordenadas representa cada incógnita.
        self.idx_p, self.idx_r, x0, cuenta, var = {}, {}, [], [], {}
        calculados = {pid for _madre, pids, *_resto in self.directas for pid in pids} if desfases == "calculadas" else set()
        for pid in (boceto.puntos if grupo is None else sorted(grupo["p"])):      # el grupo no recorre todo el boceto
            p = boceto.puntos[pid]
            if pid not in self.fijos_p and pid not in self.deriva and pid not in calculados:
                ij = []
                for k, v in ((0, p.x), (1, p.y)):
                    j = var.setdefault(raiz((pid, k)), len(x0))
                    if j == len(x0):
                        x0.append(0.0)
                        cuenta.append(0)
                    x0[j] += v
                    cuenta[j] += 1
                    ij.append(j)
                self.idx_p[pid] = tuple(ij)
        x0 = [s / k for s, k in zip(x0, cuenta, strict=True)]
        for cid in (boceto.curvas if grupo is None else sorted(grupo["r"])):
            c = boceto.curvas[cid]
            if isinstance(c, (Circulo, Elipse, ArcoElipse)) and cid not in self.fijos_r and cid not in mismo_radio:
                self.idx_r[cid] = len(x0)
                x0.append(c.radio if isinstance(c, Circulo) else c.radio_menor)
        for cid in mismo_radio:              # la copia de un círculo usa el radio de su original (BOC-61)
            raiz_r, vistos = cid, set()
            while raiz_r in mismo_radio and raiz_r not in vistos:
                vistos.add(raiz_r)
                raiz_r = boceto.restricciones[mismo_radio[raiz_r]].entidades[0]
            if raiz_r not in self.idx_r:
                self.idx_r[raiz_r] = len(x0)
                x0.append(boceto.curvas[raiz_r].radio)
            self.idx_r[cid] = self.idx_r[raiz_r]
        self.n_base = len(x0)
        self.x0 = np.array(x0, dtype=float)
        self.largos_angulo = []     # B-786: (línea, largo inicial) de las cotas de ángulo
        self.giros = []              # H6: el residuo de cada cota de ángulo, para saber si hay que girar
        self.medidas = []            # B-2049: la dirección de cada cota de distancia que cambió (`_acomodar_cotas`)
        self.tumbadas = []           # B-2189: el punto quieto de cada cota que se cumple girando su lado, no estirándolo
        self.tumbar = True           # False si girando no se cumplía: se rehace el ancla como siempre
        self.no_entra = False        # B-2120: se cambió un chaflán o empalme y no entra en su lado (`_solo_el_corte`)
        self.planos = []             # H37: (término, residuo) de las cotas de ángulo de 0° o 180° (`_jacobiano_rango`)
        self._extra = []
        self._tramos_tangencia = {}
        self._contactos_linea = []   # (tangencia, curva, incognita) que `escribir` recuerda para el arrastre
        self.originales = set()      # curvas con una copia desfasada (`_resolver_grupo` no las mueve si puede evitarlo)
        self.ancladas = set()        # B-1690: la línea más vieja de un par de líneas suelto con cota de ángulo
        self.originales.update(d[0] for d in self.directas)
        self.quietas, self.inscritos = self._centros_inscritos()     # pesan como un radio: spline con Perpendicular (B-667), centro de polígono (B-991)
        self._dvar = {}              # (madre, copia) de un desfase de curva libre → índice de su distancia (incógnita)
        self.terminos = []
        self._desc, self._fijos_rs, self._sin_cinta, self._cinta = [], [], False, None     # P-10b-f: la cinta de Rust (`_c`)
        self._copias, self._ops_copia = [], {}                                             # H56: copias de patrón en la cinta
        self._armar()
        if self._extra:
            self.x0 = np.concatenate([self.x0, np.array(self._extra, dtype=float)])
        self.cuenta = np.ones(len(self.x0))
        self.cuenta[:len(cuenta)] = cuenta
        self._cinta = self._compilar_cinta()

    def _fusionar(self):
        """SC4 (colocación por construcción): las coincidencias punto-punto y las horizontales/verticales se cumplen
        compartiendo incógnita (la x o la y de los puntos), así no entran al solver: una cadena de líneas queda con
        ~4 veces menos incógnitas. Las coordenadas fijas no se fusionan: esas restricciones quedan como término.
        Devuelve (raíz de cada coordenada (pid, eje), ids de las restricciones que ya se cumplen así)."""
        padre, cumplidas = {}, set()

        def raiz(k):
            padre.setdefault(k, k)
            while padre[k] != k:
                padre[k] = padre[padre[k]]
                k = padre[k]
            return k
        for r in self._restricciones:
            e, tipos = r.entidades, [self.b.tipo_de(i) for i in r.entidades]
            if r.tipo == "coincidente" and tipos == ["punto", "punto"]:
                pares = [(e[0], e[1], 0), (e[0], e[1], 1)]
            elif r.tipo in ("horizontal", "vertical"):
                a, c = (self.b.curvas[e[0]].p1, self.b.curvas[e[0]].p2) if tipos == ["linea"] else e
                pares = [(a, c, 1 if r.tipo == "horizontal" else 0)]
            else:
                continue
            if any(p in self.fijos_p or p in self.deriva for a, c, _k in pares for p in (a, c)):
                continue
            for a, c, k in pares:
                padre[raiz((a, k))] = raiz((c, k))
            cumplidas.add(r.id)
        return raiz, cumplidas

    def _implicadas_poligono(self):
        """B-994: en un polígono circunscrito (todas sus líneas tangentes al mismo círculo), el centro del polígono es el
        del círculo y su radio, la distancia del centro a un lado: eso implica las tangencias y, con el polígono regular,
        los lados iguales. Repetidas, esas filas no coinciden al linealizar (error ~δ²/R al arrastrar un vértice δ) y el
        LM lo pagaba achicando el polígono a un punto. Devuelve los ids que sobran y anota {id del polígono: círculo}."""
        self._circulo_poligono, sobran = {}, set()
        tangentes = {}                                  # {línea: {círculo: id de la tangencia}}
        for r in self._restricciones:
            if r.tipo == "tangente" and len(r.entidades) == 2:
                l, c = r.entidades if self.b.tipo_de(r.entidades[0]) == "linea" else r.entidades[::-1]
                if self.b.tipo_de(l) == "linea" and isinstance(self.b.curvas.get(c), Circulo):
                    tangentes.setdefault(l, {})[c] = r.id
        for r in self._restricciones:
            # B-998: con una tangencia borrada, las que quedan (3 o más) siguen fijando el círculo si está en el centro
            comunes = [c for c in {c for l in r.entidades for c in tangentes.get(l, ())}
                       if sum(c in tangentes.get(l, ()) for l in r.entidades) >= min(3, len(r.entidades))
                       and self._en_el_centro(c, r.entidades)] if r.tipo == "poligono" else ()
            if comunes:
                c = self._circulo_poligono[r.id] = min(comunes)
                lados = set(r.entidades)
                sobran |= {tangentes[l][c] for l in r.entidades if c in tangentes.get(l, ())}
                sobran |= {q.id for q in self._restricciones if q.tipo == "igual" and set(q.entidades) <= lados}
        return sobran

    def _en_el_centro(self, circulo, lineas):
        """B-998: el centro del círculo cae dentro de su radio del centroide del polígono (no es un círculo tangente a
        tres lados desde afuera)."""
        vs = [self.b.coords(v) for v in self.b.vertices_cadena(lineas)]
        c = self.b.curvas[circulo]
        return math.dist(self.b.coords(c.centro), (sum(v[0] for v in vs) / len(vs), sum(v[1] for v in vs) / len(vs))) < c.radio

    def _centros_inscritos(self):
        """B-1000: (incógnitas del centro del círculo de un polígono inscrito, sus vértices); el polígono tiene 3 vértices
        o más coincidentes con el círculo y dos lados iguales entre ellos. Las del centro pesan como un radio, como el centro del circunscrito (B-991): acotar un
        lado achica el polígono alrededor del centro, como Fusion; el radio pesa ×1000 y sin esto el centro se corría."""
        quietas, vertices = set(), set()
        for c, _, extremos in self._lados_inscritos():
            quietas.update(self.idx_p.get(self.b.curvas[c].centro, ()))
            vertices |= extremos
        return quietas, vertices

    def _lados_inscritos(self):
        """(círculo, líneas «igual», sus puntas) de cada polígono inscrito: 3 puntos o más sobre el círculo y los lados
        entre ellos."""
        en = {}                                         # {círculo: puntos coincidentes con él}
        for r in self._restricciones:
            if r.tipo == "coincidente" and len(r.entidades) == 2:
                p, c = r.entidades if self.b.tipo_de(r.entidades[0]) == "punto" else r.entidades[::-1]
                if self.b.tipo_de(p) == "punto" and isinstance(self.b.curvas.get(c), Circulo):
                    en.setdefault(c, set()).add(p)
        for r in self._restricciones:
            if r.tipo == "igual" and all(self.b.tipo_de(l) == "linea" for l in r.entidades):
                extremos = set().union(*(self.b.curvas[l].puntos() for l in r.entidades))
                for c, ps in en.items():
                    if len(ps) >= 3 and extremos <= ps:
                        yield c, r.entidades, extremos

    def _poligonos(self):
        """[(círculo, sus lados, sus vértices)] de los polígonos regulares: inscritos (vértices sobre el círculo y lados
        «igual») y circunscritos (`_implicadas_poligono`)."""
        lados = {}
        for c, lineas, _ in self._lados_inscritos():
            lados.setdefault(c, set()).update(lineas)
        for rid, c in self._circulo_poligono.items():
            lados.setdefault(c, set()).update(self.b.restricciones[rid].entidades)
        return [(c, ls, {p for l in ls for p in self.b.curvas[l].puntos()}) for c, ls in lados.items()]

    def _ranuras_de_arco(self):
        """B-1674: incógnitas de cada ranura de arco: el recorrido (el arco cuyos extremos son los centros de dos tapas
        «igual») y las tapas, de donde salen los lados."""
        tapas = {}
        for r in self._restricciones:
            if r.tipo == "igual" and len(r.entidades) == 2 and all(self.b.tipo_de(k) == "arco" for k in r.entidades):
                a, c = (self.b.curvas[k] for k in r.entidades)
                tapas[frozenset((a.centro, c.centro))] = a, c
        puntos = set()
        for eje in self._curvas if tapas else ():
            par = frozenset((eje.inicio, eje.fin)) if isinstance(eje, Arco) else None
            if par in tapas:
                puntos.update(eje.puntos(), *(t.puntos() for t in tapas[par]))
        return [i for p in puntos for i in self.idx_p.get(p, ())]

    def _derivar(self, grupo, quieto):
        """BOC-61: la copia de un patrón no es incógnita: `P` la calcula desde su original (y el centro) con el giro o
        la traslación de su restricción, que queda cumplida; la copia de un círculo comparte el radio del original
        (su «igual»). Así 200 copias no arman un sistema de 600 incógnitas. No se deriva un punto fijo, el `quieto`
        (arrastrar una copia mueve el patrón entero) ni el que cerraría un ciclo. Devuelve ({copia: restricción},
        {círculo copia: id de su «igual»})."""
        deriva, mismo_radio = {}, {}
        for r in self._restricciones:
            c = r.entidades[1] if r.tipo == "patron" else None
            if c is None or c in deriva or c in self.fijos_p or c == quieto or (grupo is not None and c not in grupo["p"]):
                continue
            pendientes, ciclo = list(r.entidades[::2]), False
            while pendientes and not ciclo:
                q = pendientes.pop()
                ciclo = q == c
                pendientes += deriva[q].entidades[::2] if q in deriva else []
            if not ciclo:
                deriva[c] = r
        for r in self._restricciones:
            if r.tipo == "igual" and len(r.entidades) == 2:
                a, k = (self.b.curvas.get(i) for i in r.entidades)
                if (isinstance(a, Circulo) and isinstance(k, Circulo) and k.centro in deriva and k.id not in mismo_radio
                        and not {a.id, k.id} & self.fijos_r and (grupo is None or {a.id, k.id} <= grupo["r"])):
                    mismo_radio[k.id] = r.id
        return deriva, mismo_radio

    def _copia(self, x, r):
        """Coordenadas de la copia de un patrón: las mismas cuentas que su residuo («patron» en `_armar`)."""
        (px, py), d = self.P(x, r.entidades[0]), r.datos
        if len(r.entidades) == 3 or d.get("centro") is not None:
            ox, oy = self.P(x, r.entidades[2]) if len(r.entidades) == 3 else d["centro"]
            ca, sa = math.cos(d.get("angulo", 0.0)), math.sin(d.get("angulo", 0.0))
            return ox + ca * (px - ox) - sa * (py - oy), oy + sa * (px - ox) + ca * (py - oy)
        return px + d.get("dx", 0.0), py + d.get("dy", 0.0)

    def _desfases_directos(self, solas):
        """B-1530: saca del sistema las restricciones y cotas de los desfases de `_desfases_de` (quedan cumplidas) y
        devuelve [(madre, puntos de la copia, ts, lado, d)]. Con `solas`, solo los de copias que nada más usa."""
        directas, sobran = [], set()
        for r, cota, directa, sola in _desfases_de(self.b, self.valores, self._restricciones, self._cotas, self.fijos_p):
            if (solas and not sola) or self.deriva.keys() & set(directa[1]):
                continue
            directas.append(directa)
            sobran |= {id(r), id(cota)}
        if sobran:
            self._restricciones = [o for o in self._restricciones if id(o) not in sobran]
            self._cotas = [o for o in self._cotas if id(o) not in sobran]
        return directas

    def copias(self, x):
        """{punto: (x, y)} de las copias de `directas` sobre su madre en x."""
        from .boceto_desfase import _normales
        salida = {}
        for madre, pids, ts, lado, distancia in self.directas:
            prim = self.prim(x, madre)
            t0, t1, cerrada = dominio(prim)
            C, N = _normales(prim, ts if cerrada else np.clip(ts, t0, t1))
            salida.update(zip(pids, (C + lado * distancia * N).tolist(), strict=True))
        return salida

    def _parametro(self, valor):
        """Agrega una incógnita auxiliar (parámetro de contacto) y devuelve su índice."""
        self._extra.append(float(valor))
        return self.n_base + len(self._extra) - 1

    # ---- acceso a la geometría para un vector x
    def P(self, x, pid):
        i = self.idx_p.get(pid)
        if i is None:
            if pid in self.deriva:
                return self._copia(x, self.deriva[pid])
            p = self.b.puntos[pid]
            return p.x, p.y
        return x[i[0]], x[i[1]]

    def Rv(self, x, cid):
        """Radio guardado (círculo) o radio menor (elipse)."""
        c = self.b.curvas[cid]
        i = self.idx_r.get(cid)
        if i is not None:
            return x[i]
        return c.radio if isinstance(c, Circulo) else c.radio_menor

    def R(self, x, cid):
        c = self.b.curvas[cid]
        if isinstance(c, Circulo):
            return self.Rv(x, cid)
        (cx, cy), (sx, sy) = self.P(x, c.centro), self.P(x, c.inicio)
        return math.hypot(sx - cx, sy - cy)

    def C(self, x, cid):
        return self.P(x, self.b.curvas[cid].centro)

    def L(self, x, lid):
        ln = self.b.curvas[lid]
        return self.P(x, ln.p1), self.P(x, ln.p2)

    def _clave_spline(self, x, c):
        """Clave de caché de una spline: sus coordenadas, leídas todas con `P` (el patrón del jacobiano necesita ver qué
        lee cada término)."""
        clave = c.id, tuple(v for p in c.puntos() for v in self.P(x, p))
        if c.manijas and c.caja_de:        # B-2047: también depende de los puntos de su original
            clave += tuple(v for p in c.caja_de if p in self.b.puntos for v in self.P(x, p)),
        return clave

    def _guardar(self, clave, valor):
        if len(self._cache) > 16 * len(self._curvas) + 128:
            self._cache.clear()
        self._cache[clave] = valor
        return valor

    def _spline_cacheada(self, x, c):
        """Primitiva de una spline. Armarla (interpolar, nudos) es lo caro: el jacobiano mueve unas pocas
        incógnitas por vez, así que casi todas las splines se repiten con las mismas coordenadas."""
        mov = self._movida
        if mov is not None and x is mov[1] and (prim := self._spline_movida(x, c)) is not None:
            return prim        # B-1530: columna del jacobiano; la clave de 150 puntos se armaba dos veces por evaluación
        clave = self._clave_spline(x, c)
        prim = self._cache.get(clave)
        if prim is None:
            prim = self._guardar(clave, primitivas_entidad(c, lambda p: self.P(x, p))[0])
        return prim

    def _quinticas(self):
        """{id: {índice de x: [(punto k, coordenada)]}} de las quínticas de ajuste sin manijas cuyos puntos lee `P` directo
        de x (una copia de patrón depende de otras incógnitas: queda afuera)."""
        if not hasattr(self, "_quinticas_memo"):
            self._quinticas_memo = {}
            for c in self.b.curvas.values():
                if isinstance(c, Spline) and c.modo == "ajuste" and c.grado == 5 and not c.manijas \
                        and not any(p in self.deriva for p in c.pts):
                    mapa = {}
                    for k, pid in enumerate(c.pts):
                        for coord, i in enumerate(self.idx_p.get(pid, ())):
                            mapa.setdefault(i, []).append((k, coord))
                    if mapa:
                        self._quinticas_memo[c.id] = mapa
        return self._quinticas_memo

    def _spline_movida(self, x, c):
        """P-185b: primitiva de la quíntica `c` en el x perturbado de una columna del jacobiano (`_movida` = (x, xp, cols)),
        con los polos movidos por su derivada (`sensibilidad_spline`) en vez de reinterpolarla: la madre de un desfase
        largo se reinterpolaba en cada columna suya de cada jacobiano (~1 s por cambio de cota). None: el camino normal."""
        mov = self._movida
        if mov is None or x is not mov[1] or not SENSIBILIDAD_SPLINES or len(c.pts) > MAX_PUNTOS_SENSIBILIDAD:   # B-1510: sin armar los puntos en cada columna
            return None
        try:
            mapa = self._quinticas().get(c.id)
            if not mapa or not any(i in mapa for i in mov[2]):
                return None
            x0 = mov[0]
            hecha = self._movida_hecha.get(c.id)          # varios términos leen la misma spline en la misma columna
            if hecha is not None and hecha[0] is x:
                return hecha[1]
            base = self._base_movida.get(c.id)
            if base is None or not np.array_equal(base[0], x0):      # por valor: MINPACK puede reusar el buffer de x
                sens = self._sensibilidad(x0, c)
                idx = [(i, 2 * k + coord) for i, kc in mapa.items() for k, coord in kc]
                base = self._base_movida[c.id] = (x0.copy(), sens, np.array([i for i, _ in idx]), np.array([f for _, f in idx]))
            _, sens, xi, fila = base
            delta = x[xi] - x0[xi]
            nz = np.flatnonzero(delta)
            polos = sens[0] + (delta[nz] @ sens[3][fila[nz]]).reshape(-1, 2)
            prim = ("spline", c.id, polos, sens[1], sens[2], None)      # polos como array: pasarlos a tuplas costaba más que el resto
            self._movida_hecha[c.id] = (x, prim)
            return prim
        except Exception:   # vía rápida: si falla, se reinterpola la spline (el camino normal)
            return None

    def _sensibilidad(self, x, c):
        """(polos, nudos, grado, d polos / d puntos) de la quíntica `c` en x."""
        clave = ("sensibilidad", self._clave_spline(x, c))
        sens = self._cache.get(clave)
        if sens is None:
            polos, nudos, p, dP = sensibilidad_spline([self.P(x, q) for q in c.pts], c.cerrada)
            sens = self._guardar(clave, (np.array(polos), tuple(nudos), p, dP.reshape(-1, 2 * len(polos))))
        return sens

    def _exacta_contacto(self, x, ids, js):
        """B-1530: derivada del contacto general [Ca − Cb, u_a × u_b] respecto de los puntos de sus splines de ajuste, por
        los polos (`sensibilidad_spline`) en vez de mover punto por punto (200 evaluaciones por jacobiano con 100).
        (columnas, bloque 3 × columnas) o None; lo que no está en `columnas` sigue por diferencias."""
        curvas = [self.b.curvas[k] for k in ids]
        mapas = [self._quinticas().get(c.id) if SENSIBILIDAD_SPLINES and isinstance(c, Spline)
                 and len(c.pts) <= MAX_PUNTOS_SENSIBILIDAD else None for c in curvas]
        # fuera: un extremo derivado, o una gemela con manijas, que además lee los puntos de su original (B-2047)
        if (not any(mapas) or any(p in self.deriva for c in curvas for p in c.puntos())
                or any(getattr(c, "manijas", None) and c.caja_de for c in curvas)):
            return None
        leen = [{i for p in c.puntos() for i in self.idx_p.get(p, ())} | {self.idx_r.get(c.id)} for c in curvas]
        curva = []
        for k, j in zip(ids, js, strict=True):
            prim = self.prim(x, k)
            C, D = evaluar_primitiva(prim, _en_tramo(prim, x[j]), 1)
            n = math.hypot(*D) or 1e-12
            curva.append((_en_tramo(prim, x[j]), np.array(D) / n, n))
        columnas, bloques = [], []
        for s, mapa in enumerate(mapas):
            propias = [i for i in mapa or () if i not in leen[1 - s] and i not in js]
            if not propias:
                continue
            polos, nudos, p, dP = self._sensibilidad(x, curvas[s])
            t, u, n = curva[s]
            k, base = _bases_varias(nudos, p, np.array([t]), 0)
            base1 = _bases_varias(nudos, p, np.array([t]), 1)[1]
            otra, signo = curva[1 - s][1], 1.0 if s == 0 else -1.0
            w = signo * np.array([otra[1], -otra[0]])
            v = (w - u * (u @ w)) / n * _ESCALA_TANGENTE
            G = np.zeros((3, 2 * (p + 1)))
            G[0, 0::2] = G[1, 1::2] = signo * base[0]
            G[2, 0::2], G[2, 1::2] = base1[0] * v[0], base1[0] * v[1]
            cerca = (2 * np.arange(k[0] - p, k[0] + 1)[:, None] + (0, 1)).ravel()    # los polos que pesan en t
            columnas += propias
            bloques.append(G @ np.array([sum(dP[2 * q + e, cerca] for q, e in mapa[i]) for i in propias]).T)
        return (columnas, np.hstack(bloques)) if columnas else None

    def prim(self, x, cid):
        c = self.b.curvas[cid]
        if CACHE_SPLINES and isinstance(c, Spline):
            return self._spline_cacheada(x, c)
        return primitivas_entidad(c, lambda p: self.P(x, p), lambda k: self.Rv(x, k))[0]

    def elipse(self, x, cid):
        """(centro, a, b, ángulo del eje mayor)."""
        c = self.b.curvas[cid]
        (cx, cy), (mx, my) = self.P(x, c.centro), self.P(x, c.mayor)
        return (cx, cy), math.hypot(mx - cx, my - cy), self.Rv(x, cid), math.atan2(my - cy, mx - cx)

    def dist_signada(self, x, p, lid):
        (ax, ay), (bx, by) = self.L(x, lid)
        n = math.hypot(bx - ax, by - ay) or 1e-12
        return ((bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax)) / n

    def sobre_elipse(self, x, p, cid):
        """Residuo radial (mm) de un punto respecto de una elipse."""
        (cx, cy), a, b, ang = self.elipse(x, cid)
        ca, sa = math.cos(ang), math.sin(ang)
        dx, dy = p[0] - cx, p[1] - cy
        qx, qy = ca * dx + sa * dy, -sa * dx + ca * dy
        r = math.hypot(qx, qy)
        if r < 1e-12:
            return -min(a, b)
        c, s = qx / r, qy / r
        return r - a * b / (math.hypot(b * c, a * s) or 1e-12)

    def _normal_elipse(self, x, cid, q):
        """Normal unitaria de la elipse en la dirección del punto q (el gradiente de la elipse que pasa por q)."""
        o, ra, rb, ang = self.elipse(x, cid)
        cs, sn = math.cos(ang), math.sin(ang)
        du, dv = q[0] - o[0], q[1] - o[1]
        nu, nv = (du * cs + dv * sn) / (ra * ra or 1e-12), (-du * sn + dv * cs) / (rb * rb or 1e-12)
        return _unitario((nu * cs - nv * sn, nu * sn + nv * cs))

    def separacion(self, x, o, d):
        """Distancia con signo entre una curva y su desfase: el signo dice de qué lado quedó la copia y es lo que deja
        pasar por cero una cota editada a negativo (BOC-50)."""
        if isinstance(self.b.curvas[o], Linea):
            return self.dist_signada(x, self.P(x, self.b.curvas[d].p1), o)
        return abs(self.R(x, d)) - abs(self.R(x, o))    # un radio no pasa por cero: esa cota no tiene solución

    def extremo(self, x, cid, pid):
        """(tangente unitaria, curvatura con signo) al recorrer la curva ALEJÁNDOSE de su extremo pid."""
        c = self.b.curvas[cid]
        if CACHE_SPLINES and isinstance(c, Spline):
            clave = self._clave_spline(x, c), pid
            r = self._cache.get(clave)
            if r is None:
                r = self._guardar(clave, self._extremo_spline(x, c, clave[0], pid))
            return r
        return self._extremo(self.prim(x, cid), c, pid)

    def _extremo_spline(self, x, c, clave, pid):
        """`extremo` de una spline de ajuste abierta y sin manijas con el módulo Rust (R5: tangente y curvatura en los
        extremos sin armar la primitiva); el resto de las splines, por la primitiva de Python."""
        rapida = None
        if self._rs is not None and c.modo == "ajuste" and not c.cerrada and not c.manijas:
            if c.grado == 3:
                rapida = lambda q: self._rs.spline_extremos(q, 3)  # noqa: E731
            elif (c.grado == 5 and hasattr(self._rs, "spline_quintica_extremos")    # SOLVER-FUSION: un módulo viejo no la trae
                  and len(c.pts) <= PUNTOS_QUINTICA_RUST):     # Rust la resuelve densa: con más puntos rige la dispersa de Python
                rapida = self._rs.spline_quintica_extremos
        if rapida is not None:
            try:
                d = rapida(np.array(clave[1], dtype=float).reshape(-1, 2))
            except ValueError:               # sistema singular: Python lo resuelve por mínimos cuadrados
                d = None
            if d is not None:
                inicio = pid == c.pts[0]
                d1, d2 = (d[0:2], d[2:4]) if inicio else (d[4:6], d[6:8])
                return self._normalizar(d1, d2, 1.0 if inicio else -1.0)
        return self._extremo(self._spline_cacheada(x, c), c, pid)

    @staticmethod
    def _normalizar(D1, D2, s):
        n = math.hypot(*D1) or 1e-12
        return (s * D1[0] / n, s * D1[1] / n), s * _cruz(D1, D2) / n ** 3

    @staticmethod
    def _extremo(prim, c, pid):
        t0, t1, _ = dominio(prim)
        ini = c.extremos()[0]
        _C, D1, D2 = evaluar_primitiva(prim, t0 if pid == ini else t1, 2)
        return _Sistema._normalizar(D1, D2, 1.0 if pid == ini else -1.0)

    # ---- residuos
    def _armar(self):
        b, x0, T = self.b, self.x0, self.terminos
        for c in self._curvas:
            if isinstance(c, Arco):
                T.append(lambda x, c=c: [math.dist(self.P(x, c.inicio), self.P(x, c.centro))
                                         - math.dist(self.P(x, c.fin), self.P(x, c.centro))])
                self._c(_DIST2, self._op(c.inicio) + self._op(c.centro) + self._op(c.fin) + self._op(c.centro))
            elif isinstance(c, ArcoElipse):
                T.append(lambda x, c=c: [self.sobre_elipse(x, self.P(x, c.inicio), c.id),
                                         self.sobre_elipse(x, self.P(x, c.fin), c.id)])
                self._c(_ELI, self._op(c.inicio) + self._oelipse(c.id))
                self._c(_ELI, self._op(c.fin) + self._oelipse(c.id))
        for r in self._restricciones:
            t = r.tipo
            e = r.entidades
            tipos = [b.tipo_de(i) for i in e]
            if t == "fijo" or r.id in self._cumplidas:
                continue
            if t == "coincidente":
                if tipos[1] == "punto":
                    T.append(lambda x, a=e[0], c=e[1]: [self.P(x, a)[0] - self.P(x, c)[0], self.P(x, a)[1] - self.P(x, c)[1]])
                    pa, pc = self._op(e[0]), self._op(e[1])
                    self._c(_DIF, [pa[0], pc[0]], (1, 0))
                    self._c(_DIF, [pa[1], pc[1]], (1, 0))
                elif tipos[1] == "linea":
                    T.append(lambda x, a=e[0], l=e[1]: [self.dist_signada(x, self.P(x, a), l)])
                    self._c(_DSIG, self._op(e[0]) + self._ol(e[1]), (1, 0))
                elif tipos[1] in CIRCULARES:
                    T.append(lambda x, a=e[0], c=e[1]: [math.dist(self.P(x, a), self.C(x, c)) - self.R(x, c)])
                    bandera, rad = self._orad(e[1])
                    self._c(_PCIRC, self._op(e[0]) + self._op(b.curvas[e[1]].centro) + rad, (bandera,))
                elif tipos[1] in ELIPTICAS:
                    T.append(lambda x, a=e[0], c=e[1]: [self.sobre_elipse(x, self.P(x, a), c)])
                    self._c(_ELI, self._op(e[0]) + self._oelipse(e[1]))
                else:
                    self._contacto_punto(e[0], e[1])
            elif t in ("horizontal", "vertical"):
                k = 1 if t == "horizontal" else 0
                if tipos == ["linea"]:
                    T.append(lambda x, l=e[0], k=k: [self.L(x, l)[0][k] - self.L(x, l)[1][k]])
                    ol = self._ol(e[0])
                    self._c(_DIF, [ol[k], ol[2 + k]], (1, 0))
                else:
                    T.append(lambda x, a=e[0], c=e[1], k=k: [self.P(x, a)[k] - self.P(x, c)[k]])
                    self._c(_DIF, [self._op(e[0])[k], self._op(e[1])[k]], (1, 0))
            elif t == "perpendicular" and "spline" in tipos:
                self._perpendicular_spline(e, tipos)
            elif t in ("paralela", "perpendicular"):
                def f(x, l1=e[0], l2=e[1], par=(t == "paralela")):
                    (a, bb), (c, d) = self.L(x, l1), self.L(x, l2)
                    u = (bb[0] - a[0], bb[1] - a[1])
                    v = (d[0] - c[0], d[1] - c[1])
                    nu, nv = math.hypot(*u) or 1e-12, math.hypot(*v) or 1e-12
                    escala = (nu + nv) / 2
                    if par:
                        return [(u[0] * v[1] - u[1] * v[0]) / (nu * nv) * escala]
                    return [(u[0] * v[0] + u[1] * v[1]) / (nu * nv) * escala]
                T.append(f)
                if tipos == ["linea", "linea"]:
                    self._c(_PARPERP, self._ol(e[0]) + self._ol(e[1]), (t == "paralela",))
            elif t == "igual":
                if tipos == ["punto"] * 4:
                    T.append(lambda x, a=e[0], c=e[1], d=e[2], f=e[3]:
                             [math.dist(self.P(x, a), self.P(x, c)) - math.dist(self.P(x, d), self.P(x, f))])
                    self._c(_DIST2, [o for p in e for o in self._op(p)])
                elif tipos == ["linea", "linea"]:
                    T.append(lambda x, l1=e[0], l2=e[1]: [math.dist(*self.L(x, l1)) - math.dist(*self.L(x, l2))])
                    self._c(_DIST2, self._ol(e[0]) + self._ol(e[1]))
                elif tipos[0] in ELIPTICAS:
                    T.append(lambda x, c1=e[0], c2=e[1]: [self.elipse(x, c1)[1] - self.elipse(x, c2)[1],
                                                          self.elipse(x, c1)[2] - self.elipse(x, c2)[2]])
                    o1, o2 = self._oelipse(e[0]), self._oelipse(e[1])
                    self._c(_DIST2, o1[2:4] + o1[:2] + o2[2:4] + o2[:2])
                    self._c(_DIF, [o1[4], o2[4]], (1, 0))
                else:
                    T.append(lambda x, c1=e[0], c2=e[1]: [self.R(x, c1) - self.R(x, c2)])
                    self._radios_iguales(e)
            elif t == "tangente":
                self._tangencia(e, tipos)
            elif t == "curvatura":
                pa, pb = b.extremo_comun(e[0], e[1])

                def f(x, a=e[0], c=e[1], pa=pa, pb=pb):
                    (ta, ka), (tb, kb) = self.extremo(x, a, pa), self.extremo(x, c, pb)
                    return [_cruz(ta, tb) * _ESCALA_TANGENTE, (ka + kb) * _ESCALA_CURVATURA]
                T.append(f)
                self._c_extremos(_CURV, e[0], pa, e[1], pb)
            elif t == "concentrica":
                T.append(lambda x, c1=e[0], c2=e[1]: [self.C(x, c1)[0] - self.C(x, c2)[0],
                                                      self.C(x, c1)[1] - self.C(x, c2)[1]])
                o1, o2 = self._op(b.curvas[e[0]].centro), self._op(b.curvas[e[1]].centro)
                self._c(_DIF, [o1[0], o2[0]], (1, 0))
                self._c(_DIF, [o1[1], o2[1]], (1, 0))
            elif t == "punto_medio" and tipos[1] == "arco":
                def f(x, p=e[0], k=e[1]):
                    prim, q = self.prim(x, k), self.P(x, p)
                    m = evaluar_primitiva(prim, dominio(prim)[1] / 2)[0]
                    return [q[0] - m[0], q[1] - m[1]]
                T.append(f)
                arco = b.curvas[e[1]]
                self._c(_PMA, self._op(e[0]) + self._op(arco.centro) + self._op(arco.inicio) + self._op(arco.fin))
            elif t == "punto_medio":
                extremos = e[1:] if len(e) == 3 else self.b.curvas[e[1]].extremos()
                def f(x, p=e[0], a=extremos[0], c=extremos[1]):
                    (a, bb), q = (self.P(x, a), self.P(x, c)), self.P(x, p)
                    return [q[0] - (a[0] + bb[0]) / 2, q[1] - (a[1] + bb[1]) / 2]
                T.append(f)
                q, a, z = self._op(e[0]), self._op(extremos[0]), self._op(extremos[1])
                self._c(_MEDIO, [q[0], a[0], z[0]])
                self._c(_MEDIO, [q[1], a[1], z[1]])
            elif t == "colineal":
                T.append(lambda x, l1=e[0], l2=e[1]: [self.dist_signada(x, q, l1) for q in self.L(x, l2)])
                o1, o2 = self._ol(e[0]), self._ol(e[1])
                self._c(_DSIG, o2[:2] + o1, (1, 0))
                self._c(_DSIG, o2[2:] + o1, (1, 0))
            elif t == "simetrica":
                for a, c in self._pares_simetricos(e, tipos):
                    T.append(lambda x, a=a, c=c, l=e[2]: self._simetria(x, a, c, l))
                    self._c(_SIMET, self._op(a) + self._op(c) + self._ol(e[2]))
                if tipos[0] == "spline":
                    self._manijas_simetricas(*e)
                if tipos[0] in CIRCULARES:
                    T.append(lambda x, c1=e[0], c2=e[1]: [self.R(x, c1) - self.R(x, c2)])
                    self._radios_iguales(e)
                elif tipos[0] in ELIPTICAS:
                    T.append(lambda x, c1=e[0], c2=e[1]: [self.Rv(x, c1) - self.Rv(x, c2)])
            elif t == "poligono":
                self._poligono(e, self._circulo_poligono.get(r.id))
            elif t == "desfase":
                self.originales.update(e[:1] if len(e) < 4 else (e[0], e[2]))
                if len(e) == 2:
                    self._desfase_libre(e[0], e[1], r.datos.get("lado"), r.datos.get("parametros"))
                elif len(e) == 4:
                    s = _signo(self.separacion(self.x0, e[0], e[1]) * self.separacion(self.x0, e[2], e[3]))
                    T.append(lambda x, e=tuple(e), s=s: [s * self.separacion(x, e[2], e[3]) - self.separacion(x, e[0], e[1])])
                    (ka, oa), (kb, ob) = self._osep(e[0], e[1]), self._osep(e[2], e[3])
                    self._c(_SEP2, oa + ob, (s, *ka, *kb))
                else:
                    def f(x, k=e[0], p=e[1], q=e[2]):
                        a, c = self.P(x, p), self.P(x, q)
                        if isinstance(self.b.curvas[k], Linea):
                            d = _unitario(np.subtract(*self.L(x, k)[::-1]))
                            return [(c[0] - a[0]) * d[0] + (c[1] - a[1]) * d[1]]
                        o = self.C(x, k)
                        u = _unitario((a[0] - o[0], a[1] - o[1]))
                        return [_cruz(u, (c[0] - o[0], c[1] - o[1]))]
                    T.append(f)
                    if isinstance(self.b.curvas[e[0]], Linea):
                        self._c(_DESL, self._ol(e[0]) + self._op(e[1]) + self._op(e[2]))
                    else:
                        self._c(_DESC, self._op(self.b.curvas[e[0]].centro) + self._op(e[1]) + self._op(e[2]))
            elif t == "patron":
                if len(e) == 2:
                    centro_fijo = r.datos.get("centro")      # B-55: giro alrededor de un centro FIJO (coordenadas)
                    if centro_fijo is not None:
                        def f(x, a=e[0], c=e[1], o=centro_fijo, ang=r.datos.get("angulo", 0.0)):
                            (px, py), (qx, qy) = self.P(x, a), self.P(x, c)
                            ca, sa = math.cos(ang), math.sin(ang)
                            return [o[0] + ca * (px - o[0]) - sa * (py - o[1]) - qx,
                                    o[1] + sa * (px - o[0]) + ca * (py - o[1]) - qy]
                        T.append(f)
                        k = len(self._fijos_rs)
                        self._fijos_rs += [float(centro_fijo[0]), float(centro_fijo[1])]
                        ang = r.datos.get("angulo", 0.0)
                        self._c(_ROT, self._op(e[0]) + self._op(e[1]) + [-k - 1, -k - 2], (math.cos(ang), math.sin(ang)))
                    else:
                        T.append(lambda x, a=e[0], c=e[1], dx=r.datos.get("dx", 0.0), dy=r.datos.get("dy", 0.0):
                                 [self.P(x, c)[0] - self.P(x, a)[0] - dx, self.P(x, c)[1] - self.P(x, a)[1] - dy])
                        pa, pc = self._op(e[0]), self._op(e[1])
                        self._c(_DIF, [pc[0], pa[0]], (1, r.datos.get("dx", 0.0)))
                        self._c(_DIF, [pc[1], pa[1]], (1, r.datos.get("dy", 0.0)))
                else:
                    def f(x, a=e[0], c=e[1], o=e[2], ang=r.datos.get("angulo", 0.0)):
                        (px, py), (qx, qy), (ox, oy) = self.P(x, a), self.P(x, c), self.P(x, o)
                        ca, sa = math.cos(ang), math.sin(ang)
                        return [ox + ca * (px - ox) - sa * (py - oy) - qx, oy + sa * (px - ox) + ca * (py - oy) - qy]
                    T.append(f)
                    ang = r.datos.get("angulo", 0.0)
                    self._c(_ROT, self._op(e[0]) + self._op(e[1]) + self._op(e[2]), (math.cos(ang), math.sin(ang)))

        for c in self._cotas:
            if c.id not in self.valores:
                continue
            v, e, t = self.valores[c.id], c.entidades, c.tipo
            if c.datos.get("diametral"):
                v /= 2                    # cota con la línea central: el valor es el diámetro
            tipos = [b.tipo_de(i) for i in e]
            if t in ("radio", "diametro"):
                k = 1.0 if t == "radio" else 2.0
                T.append(lambda x, cid=e[0], v=v, k=k: [k * self.R(x, cid) - v])
                bandera, rad = self._orad(e[0])
                self._c(_RK, rad, (bandera, k, v))
            elif t == "desfase":
                self.originales.add(e[0])
                if tipos[1] == "elipse" and (e[0], e[1]) not in self._dvar:    # B-1686: la copia trae la cota sola
                    self._desfase_libre(e[0], e[1], c.datos.get("lado"))
                if (e[0], e[1]) in self._dvar:             # BOC-72: la restricción trae la distancia, la cota la fija
                    T.append(lambda x, j=self._dvar[e[0], e[1]], v=v: [x[j] - v])
                    self._fijos_rs.append(0.0)
                    self._c(_DIF, [self._dvar[e[0], e[1]], -len(self._fijos_rs)], (1.0, v))
                elif tipos[0] in ("spline", *ELIPTICAS):
                    self._desfase_normal(e[0], e[1], v, c.datos.get("lado"))
                else:
                    # BOC-50: el lado de la cota positiva se guarda al pasar a negativo, para poder volver.
                    lado = c.datos.get("lado") or _signo(self.separacion(self.x0, e[0], e[1]))
                    if v < 0:
                        c.datos["lado"] = lado
                    T.append(lambda x, o=e[0], d=e[1], v=v, s=lado: [s * self.separacion(x, o, d) - v])
                    kl, ol = self._osep(e[0], e[1])
                    self._c(_SEPV, ol, (lado, v, *kl))
            elif t == "angulo":
                (a0, b0), (c0, d0) = self.L(x0, e[0]), self.L(x0, e[1])
                # B-786: la escala se congela con la geometría inicial; si dependiera de x, el solver achicaba las
                # líneas para bajar el residuo en vez de girarlas.
                escala0 = (math.dist(a0, b0) + math.dist(c0, d0)) / 2 or 1.0
                self.largos_angulo += [(e[0], math.dist(a0, b0)), (e[1], math.dist(c0, d0))]

                if b.acomodo >= 3:      # casi lo mismo que la restricción del par: las líneas se encogían para cumplirlo
                    encima = {r.tipo for r in self._restricciones if set(r.entidades) == set(e)}
                    if encima & {"paralela", "colineal"} and abs(math.sin(math.radians(v))) < 2e-4:
                        continue        # la Paralela ya lo dice (B-1919): su ecuación no se suma
                    if "perpendicular" in encima and abs(math.cos(math.radians(v))) < 2e-4:
                        v = 90.0
                def f(x, l1=e[0], l2=e[1], v=math.radians(v), s=signos_cuadrante(c.datos.get("cuadrante")),
                      escala=escala0, lado=None):
                    (a, bb), (cc, d) = self.L(x, l1), self.L(x, l2)
                    u = (s[0] * (bb[0] - a[0]), s[0] * (bb[1] - a[1]))
                    w = (s[1] * (d[0] - cc[0]), s[1] * (d[1] - cc[1]))
                    cruz, punto = u[0] * w[1] - u[1] * w[0], u[0] * w[0] + u[1] * w[1]
                    # Como paralela/perpendicular: residuo en mm, sin perder peso ni rango al crecer las líneas.
                    if lado is None:
                        return [(math.atan2(abs(cruz), punto) - v) * escala]
                    return [math.remainder(math.atan2(cruz, punto) - lado * v, math.tau) * escala]     # H6: con signo
                T.append(f)
                self.giros.append(f)
                pts = {p for l in e for p in b.curvas[l].puntos()}
                if (pts.isdisjoint(self.fijos_p)     # «fijo» no entra en los grupos: se mira aparte
                        and all(r.tipo == "coincidente" and pts.issuperset(r.entidades) for r in self._restricciones)
                        and all(k.tipo == "angulo" and set(k.entidades) == set(e) for k in self._cotas)
                        and all(k.id in e for k in b.curvas.values() if pts.intersection(k.puntos()))):
                    self.ancladas.add(min(e))    # dos líneas sin nada más: gira la más nueva, no las dos
                repetida = abs(math.sin(math.radians(v))) < 2e-4 and any(     # B-1919: casi 0° o 180° sobre una Paralela
                    r.tipo == "paralela" and set(r.entidades) == set(e) for r in self._restricciones)
                if repetida or math.radians(v) in (0.0, math.pi):
                    self.planos.append((len(T) - 1, None if repetida else f))
                self._c(_ANG, self._ol(e[0]) + self._ol(e[1]),
                        (*signos_cuadrante(c.datos.get("cuadrante")), math.radians(v), escala0))
            elif t in ("distancia_h", "distancia_v"):
                k = 0 if t == "distancia_h" else 1
                s = c.datos.get("signo", 1.0)
                if tipos == ["linea"]:
                    T.append(lambda x, l=e[0], k=k, s=s, v=v: [s * (self.L(x, l)[1][k] - self.L(x, l)[0][k]) - v])
                    ol = self._ol(e[0])
                    self._c(_DIF, [ol[2 + k], ol[k]], (s, v))
                else:
                    T.append(lambda x, p1=e[0], p2=e[1], k=k, s=s, v=v: [s * (self.P(x, p2)[k] - self.P(x, p1)[k]) - v])
                    self._c(_DIF, [self._op(e[1])[k], self._op(e[0])[k]], (s, v))
            elif set(tipos) & set(CIRCULARES):
                self._distancia_circulo(e, tipos, c.datos.get("modo", "centro"), v)
            elif sorted(tipos) == ["punto", "spline"]:
                self._distancia_spline(e, tipos, v)
            elif tipos == ["punto", "punto"]:
                T.append(lambda x, p1=e[0], p2=e[1], v=v: [math.dist(self.P(x, p1), self.P(x, p2)) - v])
                self._c(_DIST, self._op(e[0]) + self._op(e[1]), (v,))
            elif tipos == ["linea"]:
                T.append(lambda x, l=e[0], v=v: [math.dist(*self.L(x, l)) - v])
                self._c(_DIST, self._ol(e[0]), (v,))
            elif tipos == ["punto", "linea"]:
                s = _signo(self.dist_signada(x0, self.P(x0, e[0]), e[1]))
                T.append(lambda x, p=e[0], l=e[1], s=s, v=v: [s * self.dist_signada(x, self.P(x, p), l) - v])
                self._c(_DSIG, self._op(e[0]) + self._ol(e[1]), (s, v))
            elif tipos == ["linea", "punto"]:
                s = _signo(self.dist_signada(x0, self.P(x0, e[1]), e[0]))
                T.append(lambda x, l=e[0], p=e[1], s=s, v=v: [s * self.dist_signada(x, self.P(x, p), l) - v])
                self._c(_DSIG, self._op(e[1]) + self._ol(e[0]), (s, v))
            elif tipos == ["linea", "linea"]:
                s = _signo(self.dist_signada(x0, self.P(x0, b.curvas[e[1]].p1), e[0]))
                T.append(lambda x, l1=e[0], l2=e[1], s=s, v=v:
                         [s * self.dist_signada(x, self.P(x, b.curvas[l2].p1), l1) - v])
                self._c(_DSIG, self._op(b.curvas[e[1]].p1) + self._ol(e[0]), (s, v))

    def _distancia_circulo(self, e, tipos, modo, v):
        """Distancia con un círculo o arco (BOC-3): el signo y si dos círculos están anidados se toman de la
        geometría inicial, así el residuo es suave."""
        x0 = self.x0
        anidados = None
        if all(t in CIRCULARES for t in tipos):
            anidados = math.dist(self.C(x0, e[0]), self.C(x0, e[1])) < abs(self.R(x0, e[0]) - self.R(x0, e[1]))

        def medida(x):
            return distancia_con_circulo(tipos, e, modo, lambda p: self.P(x, p), lambda k: self.C(x, k),
                                         lambda k: self.R(x, k), lambda k: self.L(x, k), anidados)
        s = _signo(medida(x0))
        self.terminos.append(lambda x: [s * medida(x) - v])
        # B-1917: la misma cuenta para la cinta de Rust. Al centro son `_DIST` y `_DSIG`; al borde, `_BORDE`
        (c, o), (_, otro) = (e, tipos) if tipos[0] in CIRCULARES else (e[::-1], tipos[::-1])
        ops = self._op(self.b.curvas[c].centro) + (
            self._op(o) if otro == "punto" else self._ol(o) if otro == "linea" else self._op(self.b.curvas[o].centro))
        if modo == "centro":
            self._c(_DSIG, ops, (s, v)) if otro == "linea" else self._c(_DIST, ops, (v,))
            return
        caso = 0 if otro == "punto" else 1 if otro == "linea" else 3 if anidados else 2
        (b1, r1), (b2, r2) = self._orad(c), self._orad(o) if caso > 1 else (0.0, [])
        self._c(_BORDE, ops + r1 + r2, (s, v, caso, b1, b2))

    def _distancia_spline(self, e, tipos, v):
        """Punto a spline (BOC-3): parámetro auxiliar t del pie, |P − S(t)| = v y P − S(t) perpendicular a la curva.
        Pasada la punta de una abierta, la distancia al extremo (con la perpendicular se medía a la prolongación).
        shortcut: se decide con el dibujo de partida; un punto que pasa la punta recién al resolver sigue como antes."""
        p, k = e if tipos[0] == "punto" else e[::-1]
        prim, a, c, T = self.prim(self.x0, k), self.P(self.x0, p), self.b.curvas[k], self.terminos
        t = mas_cercano(prim, a)[0]
        if self.b.acomodo >= 3 and not c.cerrada:
            (t0, t1, _), (q, d) = dominio(prim), evaluar_primitiva(prim, t, 1)
            alza = ((a[0] - q[0]) * d[0] + (a[1] - q[1]) * d[1]) / (math.hypot(*d) or 1e-12)    # a lo largo de la curva
            fin = 0 if t <= t0 + 1e-6 and alza < -TOLERANCIA else 1 if t >= t1 - 1e-6 and alza > TOLERANCIA else None
            if fin is not None:
                punta = c.extremos()[fin]
                T.append(lambda x, p=p, q=punta: [math.dist(self.P(x, p), self.P(x, q)) - v])
                self._c(_DIST, self._op(p) + self._op(punta), (v,))
                return
        j = self._parametro(t)

        def f(x):
            q, d = evaluar_primitiva(self.prim(x, k), x[j], 1)
            a = self.P(x, p)
            w = (a[0] - q[0], a[1] - q[1])
            return [math.hypot(*w) - v, (w[0] * d[0] + w[1] * d[1]) / (math.hypot(*d) or 1e-12)]
        self.terminos.append(f)
        self._c_spline(_SDIST, k, [j] + self._op(p), (v,))

    def _desfase_libre(self, madre, copia, lado, parametros=None):
        """Restricción de desfase de una curva libre (BOC-72): lo mismo que `_desfase_normal` pero con la distancia como
        incógnita común a todos los puntos, así que sobrevive a la cota y, sin ella, la distancia queda libre. Si la
        copia es una elipse (Fusion: elegida cerca de un eje) tiene los mismos centro y giro que la madre y sus
        semiejes difieren en esa distancia (`lado` +1 = más grande)."""
        if self.b.curvas[copia].tipo == "elipse":
            j = self._dvar[madre, copia] = self._parametro(abs(self.elipse(self.x0, copia)[1] - self.elipse(self.x0, madre)[1]))

            def f(x, m=madre, c=copia, j=j, s=lado or 1.0):
                # El extremo del eje mayor de la copia queda sobre el de la madre, alargado en la distancia: sin
                # trigonometría, así una madre girada de golpe converge igual.
                (cx, cy), a1, b1, _g = self.elipse(x, m)
                (c2x, c2y), _a2, b2, _g2 = self.elipse(x, c)
                (m1x, m1y), (m2x, m2y) = self.P(x, self.b.curvas[m].mayor), self.P(x, self.b.curvas[c].mayor)
                k = 1 + s * x[j] / (a1 or 1e-12)
                return [(m2x - c2x) - k * (m1x - cx), (m2y - c2y) - k * (m1y - cy), b2 - b1 - s * x[j]]
            self.terminos.append(f)
            self._c(_EDES, self._oelipse(madre) + self._oelipse(copia) + [j], (lado or 1.0,))
            return
        prim0 = self.prim(self.x0, madre)
        p0 = self.P(self.x0, self.b.curvas[copia].pts[0])
        j = self._dvar[madre, copia] = self._parametro(mas_cercano(prim0, p0)[1])
        self._desfase_normal(madre, copia, None, lado, j, parametros)

    def _desfase_normal(self, madre, copia, distancia, lado, jd=None, parametros=None):
        """Offset de Fusion: cada punto de ajuste queda a distancia firmada sobre la normal de la madre. Con `jd`, la
        distancia es la incógnita de ese índice en vez de un número. Un punto con su t guardado (B-231) queda en ese
        lugar de la madre; uno sin él (el de un recorte) desliza con su parámetro t libre."""
        prim0 = self.prim(self.x0, madre)
        atados = []     # (pid, t guardado, lado) de los puntos con su t (B-231): van todos en un término (P-184)
        for pid in self.b.curvas[copia].pts:
            tg = (parametros or {}).get(str(pid))
            if tg is not None and lado is not None:     # no hace falta su pie en la madre (~16 ms por punto)
                atados.append((pid, tg, lado))
                continue
            t, _, q = mas_cercano(prim0, self.P(self.x0, pid))
            if lado is None:
                _, d = evaluar_primitiva(prim0, t, 1)
                lado = _signo(_cruz(d, np.subtract(self.P(self.x0, pid), q)))
            if tg is not None:
                atados.append((pid, tg, lado))
                continue
            j = self._parametro(t)

            def f(x, pid=pid, j=j, lado=lado):
                prim = self.prim(x, madre)
                t0, t1, cerrada = dominio(prim)
                t = x[j] if cerrada else min(t1, max(t0, x[j]))
                q, d = evaluar_primitiva(prim, t, 1)
                ux, uy = _unitario(d)
                p = self.P(x, pid)
                dist = distancia if jd is None else x[jd]
                return [p[0] - q[0] + lado * dist * uy, p[1] - q[1] - lado * dist * ux]
            self.terminos.append(f)
            self._c_desfase(madre, pid, j, 0.0, lado, distancia, jd)
        if atados:
            self._desfase_atados(madre, atados, distancia, jd)

    def _desfase_atados(self, madre, atados, distancia, jd):
        """P-184: los puntos atados a su t de la madre en UN término, con la madre evaluada de una vez en todos los t
        (`_normales`, vectorizada). Con un término por punto, el jacobiano reevaluaba la madre punto por punto en
        cada columna suya: la spline larga (108 puntos) tardaba ~12 s en cambiar la cota. Las columnas de las copias
        no cambian la madre: `memo` guarda (C, N) por primitiva (la caché de `prim` devuelve el mismo objeto)."""
        from .boceto_desfase import _normales
        pids = [a[0] for a in atados]
        ts = np.array([a[1] for a in atados], dtype=float)
        lados = np.array([a[2] for a in atados], dtype=float)[:, None]
        memo = {}
        ix = [self.idx_p.get(p) for p in pids]
        ix = np.array(ix) if all(i is not None for i in ix) else None   # todas incógnitas: se leen de una vez

        def f(x):
            prim = self.prim(x, madre)
            hit = memo.get(id(prim))
            if hit is None or hit[0] is not prim:
                t0, t1, cerrada = dominio(prim)
                if len(memo) > 8:
                    memo.clear()
                hit = memo[id(prim)] = (prim, *_normales(prim, ts if cerrada else np.clip(ts, t0, t1)))
            dist = distancia if jd is None else x[jd]
            if ix is not None and isinstance(x, np.ndarray):
                P = x[ix]
            else:   # `_patron` lee con su lector: índice por índice
                P = np.array([self.P(x, p) for p in pids], dtype=float)
            return (P - hit[1] - lados * dist * hit[2]).ravel()
        if ix is not None:      # P-185: cada fila lee su punto (más la madre y la distancia); ver `_patron`
            f.propias = [self.idx_p[p] for p in pids for _xy in range(2)]
            if SENSIBILIDAD_SPLINES and len(set(lados.ravel())) == 1:
                f.exacta = self._exacta_atados((madre, pids, ts, float(lados[0, 0]), distancia), jd)
        self.terminos.append(f)
        for pid, tg, lado in atados:
            self._c_desfase(madre, pid, None, tg, lado, distancia, jd)

    def _exacta_atados(self, directa, jd):
        """B-1530: derivada de «punto de la copia − su lugar» por la derivada de la copia (`solver_desfase._Copia`), sin
        rearmar la madre una vez por columna suya (200 con 100 puntos). Devuelve la función que da (columnas, bloque)."""
        hecha = []

        def exacta(x):
            from .solver_desfase import _Copia
            if not hecha:
                try:
                    copia = _Copia(self, directa)
                except ValueError:      # madre sin derivada exacta: por diferencias
                    copia = None
                if copia is not None and any(p in self.deriva for p in copia.madre):
                    copia = None
                hecha.append(copia)
            if (copia := hecha[0]) is None:
                return None
            if jd is not None:          # la distancia es incógnita: su columna sigue por diferencias
                copia.d = x[jd]
            # fusionadas (`_fusionar`), varias coordenadas son una incógnita: sus columnas se suman
            columnas, donde = np.unique(np.concatenate([copia.xm, copia.iq]), return_inverse=True)
            sueltas = np.hstack([-copia.derivada(x)[:, copia.libre], np.eye(len(copia.iq))])
            bloque = np.zeros((len(columnas), len(sueltas)))
            np.add.at(bloque, donde, sueltas.T)
            return columnas, bloque.T
        return exacta

    def _contacto_punto(self, pid, cid):
        """Punto sobre una curva libre (spline o cónica): un parámetro auxiliar t y P(t) = punto."""
        prim0, p0 = self.prim(self.x0, cid), self.P(self.x0, pid)
        t0 = _afinar_contacto(lambda t: np.subtract(evaluar_primitiva(prim0, t[0])[0], p0),
                              [mas_cercano(prim0, p0)[0]])[0]
        j = self._parametro(_en_tramo(prim0, t0))

        def f(x, pid=pid, cid=cid, j=j):
            prim = self.prim(x, cid)
            q = evaluar_primitiva(prim, _en_tramo(prim, x[j]))[0]
            p = self.P(x, pid)
            return [q[0] - p[0], q[1] - p[1]]
        self.terminos.append(f)
        self._c_spline(_SPT, cid, [j] + self._op(pid))

    def _extremo_sobre(self, c, l):
        """Extremo de la curva `c` que una restricción «coincidente» deja sobre la línea `l`, o None."""
        extremos = self.b.curvas[c].extremos() or ()
        for r in self.b.restricciones.values():
            if r.tipo == "coincidente" and len(r.entidades) == 2 and r.entidades[1] == l and r.entidades[0] in extremos:
                return r.entidades[0]
        return None

    def _tangencia(self, e, tipos):
        T, x0 = self.terminos, self.x0
        comun = self.b.extremo_comun(e[0], e[1])
        if comun is not None:
            # Curvas encadenadas: tangentes paralelas en la unión (G1). Con un extremo compartido es la
            # única forma bien condicionada: la de "distancia al centro = radio" deja el jacobiano singular
            # justo en el punto de tangencia (y cuenta grados de libertad de más).
            pa, pb = comun
            T.append(lambda x, a=e[0], c=e[1], pa=pa, pb=pb:
                     [_cruz(self.extremo(x, a, pa)[0], self.extremo(x, c, pb)[0]) * _ESCALA_TANGENTE])
            self._c_extremos(_TANG, e[0], pa, e[1], pb)
            return
        if "linea" in tipos and (tipos[0] in CIRCULARES or tipos[1] in CIRCULARES):
            l, c = (e[0], e[1]) if tipos[0] == "linea" else (e[1], e[0])
            sobre = self._extremo_sobre(c, l)
            if sobre is not None:
                # B-255: el extremo del arco está sobre la línea (Recortar soltó la esquina): misma forma G1 que con
                # el extremo compartido; la de distancia al centro sería singular justo en el contacto.
                def f(x, l=l, c=c, p=sobre):
                    (a, bb) = self.L(x, l)
                    return [_cruz(_unitario((bb[0] - a[0], bb[1] - a[1])), self.extremo(x, c, p)[0]) * _ESCALA_TANGENTE]
                T.append(f)
                self._c_extremos(_TANG, l, self.b.curvas[l].p1, c, sobre)   # la línea desde p1: su vector unitario
                return
            sobre = self._extremo_sobre(l, c)
            if sobre is not None:
                # B-561: el extremo de la línea está sobre el círculo: la tangente es la línea perpendicular al radio en
                # ese extremo; la de distancia al centro sería singular ahí y el editor la quitaba por «sobrante».
                def f(x, l=l, c=c, p=sobre):
                    (a, bb), q, o = self.L(x, l), self.P(x, p), self.C(x, c)
                    u, v = _unitario((bb[0] - a[0], bb[1] - a[1])), _unitario((q[0] - o[0], q[1] - o[1]))
                    return [(u[0] * v[0] + u[1] * v[1]) * _ESCALA_TANGENTE]
                T.append(f)
                self._c(_TPERP, self._ol(l) + self._op(sobre) + self._op(self.b.curvas[c].centro))
                return
            (a0, b0), o0 = self.L(x0, l), self.C(x0, c)
            d0 = (b0[0] - a0[0], b0[1] - a0[1])
            u0 = ((o0[0] - a0[0]) * d0[0] + (o0[1] - a0[1]) * d0[1]) / ((d0[0] * d0[0] + d0[1] * d0[1]) or 1e-12)
            s = _signo(self.dist_signada(x0, o0, l))
            largo = math.hypot(*d0)
            # B-1050: la recta ya es tangente y el pie cae fuera del tramo (cuadrado ±10 y un círculo r10 en (20, 0)
            # tangente a sus lados prolongados): vale esa tangencia, a la recta, y no mueve nada (como con los arcos); 0,01 mm
            # de margen: el contacto que se arrastra hasta un extremo puede pasarse por el ruido y sigue acotado al tramo
            ya_tangente_fuera = (not -0.01 <= u0 * largo <= largo + 0.01
                                 and abs(s * self.dist_signada(x0, o0, l) - self.R(x0, c)) < 1e-6 * (1.0 + self.R(x0, c)))
            if not isinstance(self.b.curvas[c], Circulo) or ya_tangente_fuera:   # arcos: contra el círculo entero (BOC-52, aviso aparte)
                T.append(lambda x, l=l, c=c, s=s: [s * self.dist_signada(x, self.C(x, c), l) - self.R(x, c)])
                bandera, rad = self._orad(c)
                self._c(_TLA, self._op(self.b.curvas[c].centro) + self._ol(l) + rad, (s, bandera))
                return
            # B-650/B-651 (Fusion: «se tocan sin cruzarse»): el contacto Q(u) = a + u·(b − a), con u acotado al tramo
            # como B-564. Con la recta infinita el contacto se iba a la prolongación y, al arrastrar, el otro extremo
            # se escapaba. Q sobre el círculo y radio perpendicular a la línea: en el extremo, también es tangente.
            j = self._parametro(min(max(u0, 0.0), 1.0))

            def f(x, l=l, c=c, j=j):
                (a, bb), o = self.L(x, l), self.C(x, c)
                u = min(max(x[j], 0.0), 1.0)
                q = (a[0] + u * (bb[0] - a[0]) - o[0], a[1] + u * (bb[1] - a[1]) - o[1])
                d = _unitario((bb[0] - a[0], bb[1] - a[1]))
                return [math.hypot(*q) - self.R(x, c), q[0] * d[0] + q[1] * d[1]]
            T.append(f)
            bandera, rad = self._orad(c)
            self._c(_TLC, self._ol(l) + self._op(self.b.curvas[c].centro) + [j] + rad, (bandera,))
            return
        if tipos[0] in CIRCULARES and tipos[1] in CIRCULARES:
            c1, c2 = e
            d0 = math.dist(self.C(x0, c1), self.C(x0, c2))
            r1, r2 = self.R(x0, c1), self.R(x0, c2)
            # H16: entre radios iguales la tangencia interior es poner uno encima del otro: se separan hasta tocarse por fuera.
            # Cuentan los radios que van a quedar (los de las cotas): si no, al acotarlos iguales quedaban encimados.
            fin1, fin2 = self._radio_pedido(c1, r1), self._radio_pedido(c2, r2)
            igual = any(r.tipo == "igual" and set(r.entidades) == {c1, c2} for r in self._restricciones)
            iguales = math.isclose(fin1, fin2, rel_tol=1e-3) or igual
            if (self.b.acomodo >= 3 and (igual or abs(fin1 - fin2) <= 1e-5)
                    and _concentricos(self.b, self._restricciones, c1, c2)):
                # con el mismo centro solo se tocan si son el mismo círculo: d = r1 + r2 los llevaba a radio 0
                T.append(lambda x, c1=c1, c2=c2: [self.R(x, c1) - self.R(x, c2)])
                self._radios_iguales(e)
                return
            if d0 < TOLERANCIA:    # con los centros juntos la distancia no tiene dirección: se corre uno un pelo
                libre = next((p for p in (self.b.curvas[c2].centro, self.b.curvas[c1].centro) if p in self.idx_p), None)
                if libre is not None:
                    x0[self.idx_p[libre][0]] += 1e-3
            if d0 < max(r1, r2) and not iguales:   # tangencia interior
                s = _signo(fin1 - fin2)
                T.append(lambda x, c1=c1, c2=c2, s=s: [math.dist(self.C(x, c1), self.C(x, c2))
                                                       - s * (self.R(x, c1) - self.R(x, c2))])
            else:                  # tangencia exterior
                s = 0.0
                T.append(lambda x, c1=c1, c2=c2: [math.dist(self.C(x, c1), self.C(x, c2))
                                                  - (self.R(x, c1) + self.R(x, c2))])
            (b1, r1), (b2, r2) = self._orad(c1), self._orad(c2)
            self._c(_CC, self._op(self.b.curvas[c1].centro) + self._op(self.b.curvas[c2].centro) + r1 + r2,
                    (b1, b2, float(s != 0.0), s))
            return
        if "linea" in tipos and (tipos[0] in ELIPTICAS or tipos[1] in ELIPTICAS):
            l, c = (e[0], e[1]) if tipos[0] == "linea" else (e[1], e[0])
            sobre = self._extremo_sobre(l, c)
            if sobre is not None:
                # B-561 (gemelo): extremo de la línea sobre la elipse: la línea, perpendicular a la normal en ese extremo
                def f(x, l=l, c=c, p=sobre):
                    (a, bb), n = self.L(x, l), self._normal_elipse(x, c, self.P(x, p))
                    u = _unitario((bb[0] - a[0], bb[1] - a[1]))
                    return [(u[0] * n[0] + u[1] * n[1]) * _ESCALA_TANGENTE]
                T.append(f)
                self._c(_ELN, self._ol(l) + self._op(sobre) + self._oelipse(c))
                return
            s = _signo(self.dist_signada(x0, self.C(x0, c), l))   # arco de elipse: la elipse entera, como los arcos

            def f_recta(x, l=l, c=c, s=s):
                _o, a, bb, ang = self.elipse(x, c)
                (p, q) = self.L(x, l)
                n = _unitario((-(q[1] - p[1]), q[0] - p[0]))
                nu = n[0] * math.cos(ang) + n[1] * math.sin(ang)
                nv = -n[0] * math.sin(ang) + n[1] * math.cos(ang)
                return [s * self.dist_signada(x, self.C(x, c), l) - math.hypot(a * nu, bb * nv)]
            if isinstance(self.b.curvas[c], Elipse):
                # B-669 (gemelo de B-650): el contacto Q(u) = a + u·(b − a), con u acotado al tramo de la línea; Q sobre
                # la elipse y la línea perpendicular a su normal ahí. Arranca en el contacto de la recta infinita.
                (a0, b0), (o0, ra0, rb0, ang0) = self.L(x0, l), self.elipse(x0, c)
                d0 = (b0[0] - a0[0], b0[1] - a0[1])
                n0 = _unitario((-d0[1], d0[0]))
                cs, sn = math.cos(ang0), math.sin(ang0)
                nu, nv = n0[0] * cs + n0[1] * sn, -n0[0] * sn + n0[1] * cs
                h = math.hypot(ra0 * nu, rb0 * nv) or 1e-12
                tu, tv = ra0 * ra0 * nu / h, rb0 * rb0 * nv / h
                q0 = min(((o0[0] + k * (tu * cs - tv * sn), o0[1] + k * (tu * sn + tv * cs)) for k in (1, -1)),
                         key=lambda q: abs(self.dist_signada(x0, q, l)))
                u0 = ((q0[0] - a0[0]) * d0[0] + (q0[1] - a0[1]) * d0[1]) / ((d0[0] * d0[0] + d0[1] * d0[1]) or 1e-12)
                largo = math.hypot(*d0)
                # B-1341 (gemelo de B-1050): la recta ya es tangente y el pie cae fuera del tramo: vale esa tangencia, a la recta
                if (-0.01 <= u0 * largo <= largo + 0.01
                        or abs(f_recta(x0)[0]) >= 1e-6 * (1.0 + max(ra0, rb0))):
                    j = self._parametro(min(max(u0, 0.0), 1.0))

                    def f(x, l=l, c=c, j=j):
                        (a, bb) = self.L(x, l)
                        u = min(max(x[j], 0.0), 1.0)
                        q = (a[0] + u * (bb[0] - a[0]), a[1] + u * (bb[1] - a[1]))
                        n, d = self._normal_elipse(x, c, q), _unitario((bb[0] - a[0], bb[1] - a[1]))
                        return [self.sobre_elipse(x, q, c), (d[0] * n[0] + d[1] * n[1]) * _ESCALA_TANGENTE]
                    T.append(f)
                    self._c(_ELT, self._ol(l) + [j] + self._oelipse(c))
                    return
            T.append(f_recta)
            self._c(_ELA, self._ol(l) + self._oelipse(c), (s,))
            return
        for c, o in ((e[0], e[1]), (e[1], e[0])):
            sobre = self._extremo_sobre(c, o)
            if sobre is not None:
                # B-463: el extremo de una curva queda sobre la otra (coincidente): G1 ahí, como B-255. Con el contacto
                # libre la tangencia caía en otro punto, a un pelo del extremo.
                def g(x, c=c, o=o, p=sobre):
                    po = self.prim(x, o)
                    d = evaluar_primitiva(po, mas_cercano(po, self.P(x, p))[0], 1)[1]
                    return [_cruz(_unitario(d), self.extremo(x, c, p)[0]) * _ESCALA_TANGENTE]
                T.append(g)
                return
        # Caso general (curvas libres, elipses): un punto de contacto en cada curva, que coincidan y
        # con tangentes paralelas.
        pa0, pb0 = self.prim(x0, e[0]), self.prim(x0, e[1])
        clave = (e[0], e[1]) if "linea" in (pa0[0], pb0[0]) else None
        anterior = self.quieto is not None and self.b.contactos_linea.get(clave)
        if anterior:   # arrastrando, el contacto sigue al del evento anterior: elegirlo de cero saltaba a otro valle
            ta, tb = _contacto_exacto(pa0, pb0, mas_cercano(pa0, anterior)[0], mas_cercano(pb0, anterior)[0], False)
        else:
            mejor = el_mas_cercano(puntos_primitiva(pa0, 96), pb0)
            ta, tb = _contacto_exacto(pa0, pb0, mas_cercano(pa0, mejor)[0], mas_cercano(pb0, mejor)[0])
        ja, jb = self._parametro(ta), self._parametro(tb)
        if clave:
            self._contactos_linea.append((clave, e[0], ja))
        for j, cid, prim in ((ja, e[0], pa0), (jb, e[1], pb0)):
            curva = self.b.curvas[cid]
            a, z, periodica = dominio(prim)
            if not periodica and a < z and (isinstance(curva, Linea) or curva.proyectada):
                self._tramos_tangencia[j] = a, z

        def f(x, a=e[0], c=e[1], ja=ja, jb=jb):
            pa, pb = self.prim(x, a), self.prim(x, c)
            Ca, Da = evaluar_primitiva(pa, _en_tramo(pa, x[ja]), 1)
            Cb, Db = evaluar_primitiva(pb, _en_tramo(pb, x[jb]), 1)
            return [Ca[0] - Cb[0], Ca[1] - Cb[1], _cruz(_unitario(Da), _unitario(Db)) * _ESCALA_TANGENTE]
        f.exacta = lambda x, ids=(e[0], e[1]), js=(ja, jb): self._exacta_contacto(x, ids, js)
        T.append(f)
        ca, cb = self._ocurva(e[0]), self._ocurva(e[1])
        if ca is not None and cb is not None:
            self._c(_CONT, ca[1] + cb[1] + [ja, jb], ca[0] + cb[0])

    def _radio_pedido(self, cid, actual):
        """El radio que le fija una cota de radio o diámetro a `cid`; sin cota, `actual`."""
        for k in self._cotas:
            if k.tipo in ("radio", "diametro") and k.entidades == [cid] and self.valores.get(k.id) is not None:
                return self.valores[k.id] / (2.0 if k.tipo == "diametro" else 1.0)
        return actual

    def _perpendicular_spline(self, e, tipos):
        """B-586 (como Fusion): la línea queda normal a la spline. Su recta pasa por un punto S(t) de la spline (t es
        incógnita auxiliar) y es perpendicular a la tangente ahí. No pide que el segmento toque la spline: alcanza con
        girarlo."""
        l, s = (e[0], e[1]) if tipos[0] == "linea" else (e[1], e[0])
        a, bb = self.L(self.x0, l)
        self.quietas.update(k for pid in self.b.curvas[s].puntos() for k in self.idx_p.get(pid, ()))
        # B-667: arranca donde la recta ya toca la spline a 90° (al arrastrar, el contacto anterior). El pie de la
        # normal más cercana al punto medio podía ser otro y el solver saltaba a él deformando la spline.
        pr0, u0 = self.prim(self.x0, s), _unitario((bb[0] - a[0], bb[1] - a[1]))
        t0, t1 = dominio(pr0)[:2]

        def desajuste(t):
            C, D = evaluar_primitiva(pr0, t, 1)
            v = _unitario(D)
            return abs((C[0] - a[0]) * u0[1] - (C[1] - a[1]) * u0[0]) + abs(u0[0] * v[0] + u0[1] * v[1]) * _ESCALA_TANGENTE
        t = min((t0 + (t1 - t0) * k / 96 for k in range(97)), key=desajuste)
        izq, der = max(t0, t - (t1 - t0) / 96), min(t1, t + (t1 - t0) / 96)
        for _ in range(40):                   # afina entre las muestras vecinas: si ya se cumple, nada se mueve
            m1, m2 = izq + (der - izq) / 3, der - (der - izq) / 3
            izq, der = (izq, m2) if desajuste(m1) < desajuste(m2) else (m1, der)
        t = (izq + der) / 2
        if self.quieto in self.b.curvas[l].puntos():
            # B-667b: se arrastra un extremo: la línea gira alrededor de él, así que el contacto es un pie de la normal
            # desde ese punto (el más cercano al anterior). Si el punto cruzó adonde ese pie ya no existe, el arranque
            # quedaba lejos de toda solución con la spline quieta y el solver la deformaba (2.º arrastre en Windows).
            px, py = self.b.coords(self.quieto)

            def g(t):
                C, D = evaluar_primitiva(pr0, t, 1)
                return (C[0] - px) * D[0] + (C[1] - py) * D[1]
            pies, muestras = [], [t0 + (t1 - t0) * k / 96 for k in range(97)]
            for izq, der in zip(muestras[:-1], muestras[1:], strict=True):
                if g(izq) * g(der) <= 0:
                    for _ in range(40):
                        m = (izq + der) / 2
                        izq, der = (izq, m) if g(izq) * g(m) <= 0 else (m, der)
                    pies.append((izq + der) / 2)
            t = min(pies, key=lambda r: abs(r - t), default=t)
        j = self._parametro(t)

        def f(x, l=l, s=s, j=j):
            pr = self.prim(x, s)
            C, D = evaluar_primitiva(pr, _en_tramo(pr, x[j]), 1)
            (a, bb), v = self.L(x, l), _unitario(D)
            u = _unitario((bb[0] - a[0], bb[1] - a[1]))
            return [self.dist_signada(x, C, l), (u[0] * v[0] + u[1] * v[1]) * _ESCALA_TANGENTE]
        self.terminos.append(f)
        self._c_spline(_SPERP, s, [j] + self._ol(l))

    def _poligono(self, lineas, circulo=None):
        """Polígono regular: cada vértice es el primero girado k·2π/m alrededor del centro, v_k = c + Rot(k·paso)(v_0 − c).
        El centro es el del círculo del polígono circunscrito (`_implicadas_poligono`), que además queda a la distancia de
        su radio del primer lado; sin círculo, el centro es una incógnita auxiliar. Antes se pedían «radios iguales al
        centroide y lados iguales» (una familia plana por la que el solver se escapaba al arrastrar) y después centro,
        radio y giro auxiliares (B-994: no lineal y, con las tangencias repetidas, el LM achicaba el polígono a un punto)."""
        vertices = self.b.vertices_cadena(lineas)
        m = len(vertices)
        P0 = [self.P(self.x0, v) for v in vertices]
        area = sum(P0[i][0] * P0[(i + 1) % m][1] - P0[(i + 1) % m][0] * P0[i][1] for i in range(m))
        paso = (2 * math.pi / m) * (1.0 if area >= 0 else -1.0)         # el sentido en que se recorre la cadena
        giros = [(math.cos(k * paso), math.sin(k * paso)) for k in range(1, m)]
        # B-991: el centro pesa como un radio. Con 1e-8 el ruido de las diferencias finitas (~1e-8) movía la traslación
        # libre en el primer paso de LM: acotar un lado mandaba el polígono a metros. Como Fusion, el centro queda.
        if circulo is None:
            jc, jd = (self._parametro(sum(p[e] for p in P0) / m) for e in (0, 1))
            oc, centro = [jc, jd], (lambda x: (x[jc], x[jd]))
            self.quietas.update((jc, jd))
        else:
            pc = self.b.curvas[circulo].centro
            oc, centro = self._op(pc), (lambda x: self.P(x, pc))
            self.quietas.update(self.idx_p.get(pc, ()))

        def f(x, vs=tuple(vertices)):
            (ax, ay), (cx, cy) = self.P(x, vs[0]), centro(x)
            salida = []
            for v, (ca, sa) in zip(vs[1:], giros, strict=True):
                px, py = self.P(x, v)
                salida += [cx + ca * (ax - cx) - sa * (ay - cy) - px, cy + sa * (ax - cx) + ca * (ay - cy) - py]
            return salida
        self.terminos.append(f)
        for v, g in zip(vertices[1:], giros, strict=True):
            self._c(_ROT, self._op(vertices[0]) + self._op(v) + oc, g)
        if circulo is not None:      # el radio, como la tangencia a un arco (`_tangencia`): sin contacto que se escape
            l = lineas[0]
            s = _signo(self.dist_signada(self.x0, self.C(self.x0, circulo), l))
            self.terminos.append(lambda x, l=l, c=circulo, s=s: [s * self.dist_signada(x, self.C(x, c), l) - self.R(x, c)])
            bandera, rad = self._orad(circulo)
            self._c(_TLA, self._op(pc) + self._ol(l) + rad, (s, bandera))

    def _pares_simetricos(self, e, tipos):
        """Pares de puntos que deben quedar espejados. En dos líneas se emparejan los extremos
        más cercanos al reflejo (así no se cruzan)."""
        if tipos[0] == "punto":
            return [(e[0], e[1])]
        d = lambda p, q: math.dist(self._reflejar(self.x0, self.P(self.x0, p), e[2]), self.P(self.x0, q))  # noqa: E731
        ca, cb = self.b.curvas[e[0]], self.b.curvas[e[1]]
        if tipos[0] == "spline":
            return self.b.pares_spline(*e)[0]
        if tipos[0] in ("linea", "conica"):
            pa, pb = ca.puntos(), cb.puntos()
            directo = sum(d(p, q) for p, q in zip(pa, pb, strict=True))
            inverso = sum(d(p, q) for p, q in zip(pa, pb[::-1], strict=True))
            return list(zip(pa, pb if directo <= inverso else pb[::-1], strict=True))
        if tipos[0] == "elipse":
            return [(ca.centro, cb.centro), (ca.mayor, cb.mayor)]
        if tipos[:2] == ["arco", "arco"]:       # el reflejo invierte el sentido: inicio ↔ fin
            return [(ca.centro, cb.centro), (ca.inicio, cb.fin), (ca.fin, cb.inicio)]
        if tipos[0] == "arco_elipse":           # el reflejo invierte el sentido: inicio ↔ fin
            return [(ca.centro, cb.centro), (ca.mayor, cb.mayor), (ca.inicio, cb.fin), (ca.fin, cb.inicio)]
        return [(ca.centro, cb.centro)]

    def _manijas_simetricas(self, a, b, eje):
        """H19: las puntas de las manijas de dos splines simétricas. Recorrida al revés, la tangente de la segunda es la
        opuesta del reflejo: su punta y el reflejo de la otra quedan a los dos lados del punto de ajuste. Una manija
        sin pareja queda libre."""
        pares, al_reves = self.b.pares_spline(a, b, eje)
        de_a, de_b = ({m[0]: m[1] for m in self.b.curvas[k].manijas} for k in (a, b))
        for p, q in pares:
            if p not in de_a or q not in de_b:
                continue
            ta, tb = de_a[p], de_b[q]
            if not al_reves:
                self.terminos.append(lambda x, ta=ta, tb=tb: self._simetria(x, ta, tb, eje))
                self._c(_SIMET, self._op(ta) + self._op(tb) + self._ol(eje))
                continue
            self._sin_cinta = True
            self.terminos.append(lambda x, ta=ta, tb=tb, q=q: [
                r + t - 2 * c for r, t, c in zip(self._reflejar(x, self.P(x, ta), eje), self.P(x, tb), self.P(x, q),
                                                 strict=True)])

    def _reflejar(self, x, p, lid):
        (ax, ay), (bx, by) = self.L(x, lid)
        dx, dy = bx - ax, by - ay
        n2 = dx * dx + dy * dy or 1e-12
        t = ((p[0] - ax) * dx + (p[1] - ay) * dy) / n2
        fx, fy = ax + t * dx, ay + t * dy
        return 2 * fx - p[0], 2 * fy - p[1]

    def _simetria(self, x, a, c, lid):
        """El punto medio de a-c sobre la línea y el segmento a-c perpendicular a ella."""
        pa, pc = self.P(x, a), self.P(x, c)
        (ax, ay), (bx, by) = self.L(x, lid)
        dx, dy = bx - ax, by - ay
        n = math.hypot(dx, dy) or 1e-12
        medio = ((pa[0] + pc[0]) / 2, (pa[1] + pc[1]) / 2)
        return [self.dist_signada(x, medio, lid), ((pc[0] - pa[0]) * dx + (pc[1] - pa[1]) * dy) / n]

    # ---- P-10b-f: cada término que Rust sabe evaluar se describe al agregarlo (`_c`); si todos lo están, la cinta
    # (`omnicad._rs.CintaBoceto`) da los residuos y el jacobiano sin llamar a Python. Si no, o sin el módulo, Python.
    def _op(self, pid):
        """Operandos (x, y) de un punto: el índice de su incógnita o, si es fijo, -(k+1) de la constante k."""
        if pid in self.idx_p:
            return list(self.idx_p[pid])
        if pid in self.deriva:            # H56: la copia de un patrón es un valor que la cinta calcula antes de los términos
            return list(self._ops_copia.get(pid) or self._describir_copia(pid))
        k = len(self._fijos_rs)
        self._fijos_rs += list(self.b.coords(pid))
        return [-k - 1, -k - 2]

    def _describir_copia(self, pid):
        """Las cuentas de `_copia` para Rust: (giro, operandos del original y del centro, cos y sen o dx y dy). Sus dos
        coordenadas son operandos desde `_DERIVADA` (se corren a continuación de x al compilar: x0 todavía crece)."""
        r = self.deriva[pid]
        ops, d = self._op(r.entidades[0]), r.datos           # primero el original: puede ser otra copia
        giro = len(r.entidades) == 3 or d.get("centro") is not None
        if giro:
            if len(r.entidades) == 3:
                ops += self._op(r.entidades[2])
            else:
                ops += self._ofijo(d["centro"][0]) + self._ofijo(d["centro"][1])
            a, b = math.cos(d.get("angulo", 0.0)), math.sin(d.get("angulo", 0.0))
        else:
            a, b = d.get("dx", 0.0), d.get("dy", 0.0)
        j = _DERIVADA + 2 * len(self._copias)
        self._copias.append((giro, ops, float(a), float(b)))
        self._ops_copia[pid] = j, j + 1
        return j, j + 1

    def _ol(self, lid):
        ln = self.b.curvas[lid]
        return self._op(ln.p1) + self._op(ln.p2)

    def _orad(self, cid):
        """(bandera, 4 operandos) de `R`: 0 = el radio guardado de un círculo, 1 = |inicio − centro| de un arco."""
        c = self.b.curvas[cid]
        if isinstance(c, Circulo):
            if cid in self.idx_r:
                return 0.0, [self.idx_r[cid]] * 4
            self._fijos_rs.append(c.radio)
            return 0.0, [-len(self._fijos_rs)] * 4
        if not isinstance(c, Arco):
            self._sin_cinta = True
            return 0.0, [0] * 4
        return 1.0, self._op(c.centro) + self._op(c.inicio)

    def _radios_iguales(self, e):
        (b1, r1), (b2, r2) = self._orad(e[0]), self._orad(e[1])
        self._c(_RDIF, r1 + r2, (b1, b2))

    def _c_desfase(self, madre, pid, j, t, lado, distancia, jd):
        """Un punto pid de la copia desfasada de la madre (`_DESN`, cualquier curva de `_ocurva`), con su t incógnita j
        (`_desfase_normal`) o guardado t (`_desfase_atados`)."""
        curva = self._ocurva(madre)
        if curva is not None:
            resto = self._op(pid) + self._odist(distancia, jd)
            self._c(_DESN, curva[1] + ([j] if j is not None else []) + resto, (*curva[0], j is not None, t, lado))

    def _odist(self, distancia, jd):
        """Operando de la distancia de un desfase: su incógnita `jd` o la constante."""
        return [jd] if jd is not None else self._ofijo(distancia)

    def _ofijo(self, valor):
        """Operando de una constante."""
        self._fijos_rs.append(float(valor))
        return [-len(self._fijos_rs)]

    def _ocurva(self, cid):
        """RS-R4: ((tipo, 0, operandos), operandos) de una curva para `curva_en` de Rust: línea 0, arco 1, spline (su tipo
        de `_ospline`), círculo 20, elipse 21, arco de elipse 22. Otra curva: None y el grupo queda en Python."""
        c = self.b.curvas[cid]
        if isinstance(c, Linea):
            tipo, ops = 0.0, self._ol(cid)
        elif isinstance(c, Arco):
            tipo, ops = 1.0, self._op(c.centro) + self._op(c.inicio) + self._op(c.fin)
        elif isinstance(c, Circulo):
            tipo, ops = 20.0, self._op(c.centro) + ([self.idx_r[cid]] if cid in self.idx_r else self._ofijo(c.radio))
        elif isinstance(c, Elipse):
            tipo, ops = 21.0, self._oelipse(cid)
        elif isinstance(c, ArcoElipse):
            tipo, ops = 22.0, self._oelipse(cid) + self._op(c.inicio) + self._op(c.fin)
        elif (lado := self._ospline(cid)) is not None:
            tipo, ops = lado
        else:
            self._sin_cinta = True
            return None
        return (tipo, 0.0, float(len(ops))), ops

    def _oelipse(self, cid):
        """Operandos de `elipse(x, cid)`: centro, mayor y radio menor (su incógnita o la constante guardada)."""
        c = self.b.curvas[cid]
        # H118: el operando del radio va primero: `_op` suma constantes (puntos fijos) y corría su índice
        radio = [self.idx_r[cid]] if cid in self.idx_r else self._ofijo(c.radio_menor)
        return self._op(c.centro) + self._op(c.mayor) + radio

    def _osep(self, o, d):
        """(lado, operandos) de `separacion(x, o, d)` para la cinta: recta (0) o radios (1, con las banderas de `R`)."""
        if isinstance(self.b.curvas[o], Linea):
            return (0.0, 0.0, 0.0), self._op(self.b.curvas[d].p1) + self._ol(o)
        (bd, rd), (bo, ro) = self._orad(d), self._orad(o)
        return (1.0, bd, bo), rd + ro

    def _ospline(self, cid):
        """[tipo, operandos] de una spline de ajuste que la cinta interpola como `primitivas_entidad`
        (`spline::interpolar_lado`): cúbica (2) o quíntica de hasta `PUNTOS_QUINTICA_RUST` puntos (3), +4 cerrada, +8 con
        manijas (primero cuántas; después sus puntos y, por manija, punta, índice, si tiene curvatura y la curvatura). Si
        no, None y la cinta queda afuera."""
        c = self.b.curvas[cid]
        if not (isinstance(c, Spline) and CACHE_SPLINES and c.modo == "ajuste" and not (c.manijas and c.caja_de)
                and (c.grado == 3 or c.grado == 5 and len(c.pts) <= PUNTOS_QUINTICA_RUST)):
            self._sin_cinta = True
            return None
        ops = [o for q in c.pts for o in self._op(q)]
        manijas = [] if c.cerrada else [m for m in c.manijas if m[0] in c.pts]     # como `_derivadas_manijas`
        for a, punta, k in manijas:
            ops += self._op(punta) + self._ofijo(c.pts.index(a)) + self._ofijo(k is not None) + self._ofijo(k or 0.0)
        tipo = (2.0 if c.grado == 3 else 3.0) + 4.0 * bool(c.cerrada) + 8.0 * bool(manijas)
        return [tipo, (self._ofijo(len(manijas)) if manijas else []) + ops]

    def _c_spline(self, tipo, cid, resto, k=()):
        """`_SPT`, `_SDIST` o `_SPERP` de la spline cid: sus puntos, después `resto` (t y el punto o la línea)."""
        lado = self._ospline(cid)
        if lado is not None:
            self._c(tipo, lado[1] + resto, (lado[0], len(lado[1]), *k))

    def _c_extremos(self, tipo, a, pa, c, pc):
        """`_TANG` o `_CURV` entre el extremo pa de la curva a y el pc de c: líneas, arcos y las splines que `extremo`
        resuelve en Rust (`_extremo_spline`: de ajuste, abiertas y sin manijas, cúbicas o quínticas de hasta
        `PUNTOS_QUINTICA_RUST` puntos); lo demás, Python."""
        ops, k = [], []
        for cid, pid in ((a, pa), (c, pc)):
            curva = self.b.curvas[cid]
            if isinstance(curva, Linea):
                lado, ini = [0.0, self._ol(cid)], pid == curva.p1
            elif isinstance(curva, Arco):
                lado, ini = [1.0, self._op(curva.centro) + self._op(curva.inicio) + self._op(curva.fin)], pid == curva.inicio
            elif (lado := self._ospline(cid)) is not None:
                ini = pid == curva.pts[0]
            else:
                return
            ops += lado[1]
            k += [lado[0], float(ini), float(len(lado[1]))]
        self._c(tipo, ops, k)

    def _c(self, tipo, ops, k=()):
        """Describe (para Rust) las filas del último término agregado, en orden."""
        self._desc.append((len(self.terminos) - 1, tipo, ops, [float(v) for v in k]))

    def _compilar_cinta(self):
        rs = nativo.disponible()
        if (self._sin_cinta or not self.terminos or not hasattr(rs, "CintaBoceto")
                or [d[0] for d in self._desc] != sorted(d[0] for d in self._desc)
                or {d[0] for d in self._desc} != set(range(len(self.terminos)))
                or self.deriva and self._tramos_tangencia):      # la cinta no recorta el contacto al derivar (`_jacobiano`)
            return None
        try:   # vía rápida: si algo no cierra, cae sola a Python (CLAUDE.md, «Toda vía rápida o caché»)
            cinta = self._cinta_de([d[1] for d in self._desc], [o for d in self._desc for o in d[2]],
                                   [v for d in self._desc for v in d[3]], self._fijos_rs)
            x = np.ascontiguousarray(self.x0, dtype=float)
            python = np.concatenate([np.asarray(f(x), dtype=float) for f in self.terminos])
            if python.shape == (cinta.filas,) and np.max(np.abs(cinta.residuos(x) - python)) <= 1e-9:
                return cinta
        except Exception:
            pass
        return None

    def _cinta_de(self, tipos, ops, ks, fijos):
        """La cinta de Rust sobre las incógnitas y las copias de este sistema. Un `_rs` viejo no acepta las copias: falla
        y el que llama sigue en Python."""
        n = len(self.x0)

        def correr(o):
            return [n + j - _DERIVADA if j >= _DERIVADA else j for j in o]
        args = [tipos, correr(ops), ks, [float(v) for v in fijos], n]
        if self._copias:
            args.append([(giro, correr(o), a, b) for giro, o, a, b in self._copias])
        return nativo.disponible().CintaBoceto(*args)

    def residuos(self, x):
        if self._cinta is not None:
            return self._cinta.residuos(np.ascontiguousarray(x, dtype=float))
        salida = []
        for f in self.terminos:
            salida.extend(f(x))
        return np.array(salida, dtype=float)

    def escribir(self, x):
        for pid, (i, j) in self.idx_p.items():
            self.b.puntos[pid].x, self.b.puntos[pid].y = float(x[i]), float(x[j])
        for pid in self.deriva:
            self.b.puntos[pid].x, self.b.puntos[pid].y = map(float, self.P(x, pid))
        for pid, (u, v) in self.copias(x).items():
            self.b.puntos[pid].x, self.b.puntos[pid].y = u, v
        for cid, i in self.idx_r.items():
            c = self.b.curvas[cid]
            if isinstance(c, Circulo):
                c.radio = float(abs(x[i]))
            else:
                c.radio_menor = float(abs(x[i]))
        for clave, cid, j in self._contactos_linea:
            prim = self.prim(x, cid)
            punto = evaluar_primitiva(prim, _en_tramo(prim, x[j]))[0]
            # dict nuevo cada vez: `Boceto.copia` es superficial y una copia no debe pisar el del original
            self.b.contactos_linea = {**self.b.contactos_linea, clave: punto}


def _lm(fun, x, jac, tol, tope):
    """Levenberg-Marquardt de MINPACK con los mismos números que `least_squares(method="lm")` (mismo `lmder`, sin
    escala, factor 100), sin el envoltorio que compara y copia cada `x`: devuelve x, nfev, status (0 = se agotó) y cost.
    Llama directo a `_lmder`, el mismo que usa `leastsq`, sin su prueba de formas (una evaluación y un jacobiano de
    más) ni la covarianza que no se usa. Si scipy cambia ese nombre, va por `leastsq`, con los mismos números."""
    from types import SimpleNamespace
    try:
        from scipy.optimize._minpack import _lmder
        x, info, ier = _lmder(fun, jac, np.array(x, dtype=float).ravel(), (), 1, 0, tol, tol, tol, tope, 100.0, None)
    except ImportError:
        from scipy.optimize import leastsq
        x, _, info, _, ier = leastsq(fun, x, Dfun=jac, full_output=True, xtol=tol, ftol=tol, gtol=tol, maxfev=tope)
    return SimpleNamespace(x=x, nfev=info["nfev"], status=0 if ier == 5 else 1, cost=0.5 * float(info["fvec"] @ info["fvec"]))


def _jacobiano(sis, x, h=1e-7):
    """Jacobiano de los residuos por diferencias finitas, perturbando a la vez las incógnitas que ningún término
    comparte (columnas de un mismo «color»). Da lo mismo, bit a bit, que perturbar de a una, con muchas menos
    evaluaciones: el polígono de 24 lados pasaba de 95 evaluaciones por jacobiano a unas 5. En cada una solo se
    reevalúan los términos que leen alguna columna perturbada (el resto vale lo mismo que en x): con 100 splines
    encadenadas, cada término es una fracción mínima de las evaluaciones."""
    if getattr(sis, "_cinta", None) is not None and np.ndim(h) == 0:      # P-10b-f: las mismas diferencias finitas, en Rust
        return sis._cinta.jacobiano(np.ascontiguousarray(x, dtype=float), float(h))
    pasos = None if np.ndim(h) == 0 else np.asarray(h, dtype=float)     # `h` por columna: B-1412 (el paso relativo de MINPACK)
    if tramos := getattr(sis, "_tramos_tangencia", None):
        # El residuo ya recorta el contacto. En el borde, derivar hacia afuera inventa una columna nula.
        x = x.copy()
        pasos = np.full(len(x), h) if pasos is None else pasos.copy()
        for j, (a, z) in tramos.items():
            x[j] = min(max(x[j], a), z)
            hj = pasos[j]
            if not a <= x[j] + hj <= z:
                pasos[j] = -hj if a <= x[j] - hj <= z else (z - x[j] if z - x[j] >= x[j] - a else a - x[j])
    exactas = {}                     # {término: (columnas, bloque)} derivadas sin diferencias finitas
    for t, f in enumerate(sis.terminos):
        if (exacta := getattr(f, "exacta", None)) is not None:
            try:
                if (hallada := exacta(x)) is not None:
                    exactas[t] = hallada
            except Exception:        # vía rápida: ese término va entero por diferencias (el camino normal)
                pass
    patron, inicio, lee, f0 = _patron(sis, x)
    # solo las columnas que todos los que las leen dan exactas: esas ya no se perturban
    dan = np.zeros(lee.shape[1], int)
    for t, (cols, _bloque) in exactas.items():
        dan[cols] += lee[t, cols]
    exacta_entera = dan == lee.sum(axis=0)
    for t, (cols, bloque) in exactas.items():
        cols = np.array(cols)
        solas = exacta_entera[cols] & lee[t, cols]
        exactas[t] = cols, bloque = cols[solas], bloque[:, solas]
        patron[inicio[t]:inicio[t] + len(bloque), cols] = False
        lee[t, cols] = False
    J = np.zeros(patron.shape)
    clave = (patron.shape, patron.tobytes())
    if getattr(sis, "_coloreo", (None,))[0] != clave:     # P-184: el patrón casi nunca cambia entre iteraciones
        sis._coloreo = (clave, _colorear(patron))
    movible = hasattr(sis, "_movida")
    try:
        for cols in sis._coloreo[1]:
            if exactas:     # una columna sin filas va en cualquier color, y perturbada ensuciaría a las demás
                cols = np.asarray(cols)[lee[:, cols].any(axis=0)]
                if not len(cols):
                    continue
            xp = x.copy()
            paso = h if pasos is None else pasos[cols]
            xp[cols] += paso
            if movible:
                sis._movida = (x, xp, cols)
            f = f0.copy()
            for t in np.flatnonzero(lee[:, cols].any(axis=1)):
                r = sis.terminos[t](xp)
                f[inicio[t]:inicio[t] + len(r)] = r
            J[:, cols] = (f - f0)[:, None] / paso * patron[:, cols]
    finally:
        if movible:
            sis._movida = None
    for t, (cols, bloque) in exactas.items():
        J[inicio[t]:inicio[t] + len(bloque), cols] = bloque
    return J


def _jacobiano_rango(sis, x):
    """Jacobiano para contar el rango (grados de libertad), no para resolver: diferencias centradas. Las de un solo lado
    con paso 1e-7 dejaban más de 1e-6 de error en líneas de metros (redondeo) y en piezas de centésimas (curvatura), y
    una restricción repetida contaba como nueva (H37). Donde adelante y atrás no coinciden (un quiebre: distancia 0,
    valor absoluto) queda la de adelante, como antes."""
    h = 1e-5 * max(1.0, float(np.ptp(x)) / 1e4) if len(x) else 1e-5
    adelante, atras = _jacobiano(sis, x, h), _jacobiano(sis, x, -h)
    J = np.where(np.abs(adelante - atras) < 2e-2, (adelante + atras) / 2, adelante)
    for i, f in sis.planos:
        # En 0° y 180° el residuo sin signo tiene el quiebre justo en la solución y su derivada pierde el signo: una
        # paralela repetida contaba como otra restricción. Con signo (mismos ceros) es lisa; solo para contar el rango,
        # al resolver queda como está.
        fila = sum(len(t(x)) for t in sis.terminos[:i])
        if f is None:       # la Paralela ya la cuenta: a 0,001° sus filas difieren 1,7e-5 y sumaban dos
            J[fila] = 0.0
            continue
        for j, paso in enumerate(np.eye(len(x)) * h):
            J[fila, j] = (f(x + paso, lado=1.0)[0] - f(x - paso, lado=1.0)[0]) / (2 * h)
    return J


def _patron(sis, x):
    """(matriz booleana filas de residuos × incógnitas: qué incógnitas lee cada término al evaluarlo en x; primera fila
    de cada término; matriz término × incógnitas; residuos en x). Todo término lee x solo con `x[i]`, así que basta una
    evaluación con un lector que anota los índices, y sus valores son los residuos (no se evalúa otra vez: H56)."""
    leidos = set()

    class _Lector:
        def __getitem__(self, i):
            leidos.add(i)
            return x[i]

        def __len__(self):
            return len(x)

    lector, filas, inicio, lee, valores = _Lector(), [], [], [], []
    for f in sis.terminos:
        leidos.clear()
        r = f(lector)
        valores.extend(r)
        k = len(r)
        inicio.append(len(filas))
        lee.append(tuple(leidos))
        propias, mias = getattr(f, "propias", None), [tuple(leidos)] * k
        if propias is not None:
            # P-185: un término vectorizado que dice qué incógnitas son de cada fila (las demás las leen todas): el
            # coloreo junta sus columnas y el desfase de una spline larga (224 puntos) se deriva en pocas evaluaciones
            try:
                if len(propias) == k:
                    comunes = leidos.difference(*propias)
                    mias = [tuple(comunes.union(pr)) for pr in propias]
            except Exception:   # vía rápida: si falla, todas las filas leen todo (el camino normal)
                pass
        filas += mias
    patron = np.zeros((len(filas), len(x)), dtype=bool)
    for r, cols in enumerate(filas):
        patron[r, list(cols)] = True
    por_termino = np.zeros((len(lee), len(x)), dtype=bool)
    for t, cols in enumerate(lee):
        por_termino[t, list(cols)] = True
    return patron, inicio, por_termino, np.array(valores, dtype=float)


def _colorear(patron):
    """Columnas agrupadas sin filas en común (coloreo voraz): cada grupo se perturba en una sola evaluación."""
    colores = []
    usadas = np.zeros((patron.shape[1], patron.shape[0]), dtype=bool)    # filas tomadas por cada color
    for j in range(patron.shape[1]):
        filas = np.flatnonzero(patron[:, j])
        # P-184: el primer color libre, mirando solo las filas de la columna (antes, la columna entera por color)
        libre = np.flatnonzero(~usadas[:len(colores)][:, filas].any(axis=1))
        k = int(libre[0]) if len(libre) else len(colores)
        if k == len(colores):
            colores.append([])
        colores[k].append(j)
        usadas[k, filas] = True
    return colores


def _claves(b, eid):
    """Incógnitas posibles de una entidad: ('p', id) por punto y ('r', id) por radio."""
    if eid in b.puntos:
        return [("p", eid)]
    c = b.curvas.get(eid)
    if c is None:
        return []
    salida = [("p", p) for p in c.puntos()]
    if isinstance(c, (Circulo, Elipse, ArcoElipse)):
        salida.append(("r", eid))
    return salida


def _grupos(b):
    """Partes INDEPENDIENTES del boceto: dos incógnitas van juntas si alguna restricción, cota o curva con
    relación propia (arco, arco de elipse) las une. La geometría sin restricciones (un SVG o un texto
    importados) no forma ningún grupo: no entra al solver. Devuelve [{p, r, curvas, restricciones, cotas}]."""
    padre = {}

    def raiz(k):
        padre.setdefault(k, k)
        while padre[k] != k:
            padre[k] = padre[padre[k]]
            k = padre[k]
        return k

    def unir(claves):
        if claves:
            r0 = raiz(claves[0])
            for k in claves[1:]:
                padre[raiz(k)] = r0
            return r0
        return None
    con_terminos = []
    for c in b.curvas.values():
        if isinstance(c, (Arco, ArcoElipse)):
            con_terminos.append(("curvas", c, _claves(b, c.id)))
    for r in b.restricciones.values():
        if r.tipo != "fijo":
            con_terminos.append(("restricciones", r, [k for e in r.entidades for k in _claves(b, e)]))
    for k in b.cotas.values():
        if not k.referencia:
            con_terminos.append(("cotas", k, [q for e in k.entidades for q in _claves(b, e)]))
    for _tipo, _obj, claves in con_terminos:
        unir(claves)
    grupos = {}
    for tipo, obj, claves in con_terminos:
        if not claves:
            continue
        g = grupos.setdefault(raiz(claves[0]), {"p": set(), "r": set(), "curvas": [], "restricciones": [],
                                                "cotas": []})
        g[tipo].append(obj)
        for clase, i in claves:
            g[clase].add(i)
    return list(grupos.values())


def _sueltas(b, grupos, sis_fijos):
    """Incógnitas libres que no están en ningún grupo: (puntos, radios)."""
    en_grupo_p = set().union(*(g["p"] for g in grupos)) if grupos else set()
    en_grupo_r = set().union(*(g["r"] for g in grupos)) if grupos else set()
    fijos_p, fijos_r = sis_fijos
    puntos = {p for p in b.puntos if p not in fijos_p and p not in en_grupo_p}
    radios = {c for c, k in b.curvas.items() if isinstance(k, (Circulo, Elipse, ArcoElipse))
              and c not in fijos_r and c not in en_grupo_r}
    return puntos, radios


def _fijos(b):
    """(puntos fijos, radios fijos): restricción «fijo» y geometría proyectada (no son incógnitas)."""
    fijos_p, fijos_r = set(), set()
    for r in b.restricciones.values():
        if r.tipo == "fijo":
            for e in r.entidades:
                _fijar(b, e, fijos_p, fijos_r)
    for c in b.curvas.values():
        if c.proyectada:
            fijos_p.update(c.puntos())
            fijos_r.add(c.id)
    fijos_p.update(p.id for p in b.puntos.values() if p.proyectado)
    if b.objetos:
        from . import objetos
        for cid, (_raiz, hoja, _m) in objetos.indice(b).items():
            if b.objetos[hoja].get("texto_automatico"):          # un texto, aun dentro de un grupo
                continue
            fijos_p.update(b.curvas[cid].puntos())
            fijos_r.add(cid)
    return fijos_p, fijos_r


def _fijar(b, e, fijos_p, fijos_r):
    """Lo que la restricción «fijo» sobre `e` deja quieto: el punto, o los puntos de la curva y su radio."""
    ent = b.entidad(e)
    if ent.tipo == "punto":
        fijos_p.add(e)
    else:
        fijos_p.update(ent.puntos())
        if isinstance(ent, (Circulo, Elipse, ArcoElipse)):
            fijos_r.add(e)


def _salir_del_paralelismo(b, fijos_p):
    """Perpendicular entre dos líneas exactamente paralelas (p. ej. una restricción recién cambiada de Paralela): el
    residuo cos(ángulo) no tiene pendiente respecto al giro en 0°, y el solver la «cumplía» achicando una línea hasta
    dejarla casi en un punto. Se gira 90° un extremo libre de la segunda línea (conserva el largo) y el solver afina."""
    for r in b.restricciones.values():
        if r.tipo != "perpendicular" or len(r.entidades) != 2:
            continue
        l1, l2 = (b.curvas.get(i) for i in r.entidades)
        if getattr(l1, "tipo", "") != "linea" or getattr(l2, "tipo", "") != "linea":
            continue
        (ax, ay), (bx, by) = b.coords(l1.p1), b.coords(l1.p2)
        (cx, cy), (dx, dy) = b.coords(l2.p1), b.coords(l2.p2)
        nu, nv = math.hypot(bx - ax, by - ay), math.hypot(dx - cx, dy - cy)
        if nu < 1e-9 or nv < 1e-9 or abs((bx - ax) * (dy - cy) - (by - ay) * (dx - cx)) / (nu * nv) > 1e-9:
            continue
        mover, ancla = (l2.p2, l2.p1) if l2.p2 not in fijos_p else (l2.p1, l2.p2)
        if mover in fijos_p:
            continue
        (mx, my), (qx, qy) = b.coords(mover), b.coords(ancla)
        b.puntos[mover].x, b.puntos[mover].y = qx - (my - qy), qy + (mx - qx)
    if b.acomodo < 3:
        return
    # B-1918: lo mismo con Horizontal sobre una línea exactamente vertical (o al revés) que además lleva cota de ángulo:
    # se gira en vez de achicarla a cero. Sin la cota sigue siendo un conflicto, como en Fusion.
    medidas = {i for c in b.cotas.values() if c.tipo == "angulo" for i in c.entidades}
    for r in b.restricciones.values():
        if r.tipo not in ("horizontal", "vertical") or len(r.entidades) != 1 or r.entidades[0] not in medidas:
            continue
        linea = b.curvas.get(r.entidades[0])
        if getattr(linea, "tipo", "") != "linea":
            continue
        mover, ancla = (linea.p2, linea.p1) if linea.p2 not in fijos_p else (linea.p1, linea.p2)
        (mx, my), (qx, qy) = b.coords(mover), b.coords(ancla)
        dx, dy = mx - qx, my - qy
        if mover in fijos_p or abs(dx if r.tipo == "horizontal" else dy) > 1e-9 * math.hypot(dx, dy):
            continue
        b.puntos[mover].x, b.puntos[mover].y = qx - dy, qy + dx


def _invertir_para_el_angulo(b, valores, fijos_p):
    """B-1671: contra una línea fija, una horizontal o vertical solo cumple algunos ángulos recorrida al revés, y el
    solver no puede pasarla por el largo cero: se invierte antes de resolver."""
    if b.acomodo < 3:
        return
    derechas = {r.entidades[0]: r.tipo for r in b.restricciones.values()
                if r.tipo in ("horizontal", "vertical") and len(r.entidades) == 1}
    for c in b.cotas.values():
        if c.tipo != "angulo" or c.id not in valores or len(c.entidades) != 2:
            continue
        lineas = [b.curvas.get(i) for i in c.entidades]
        if any(getattr(l, "tipo", "") != "linea" for l in lineas):
            continue
        for linea, fija in (lineas, lineas[::-1]):
            mover, ancla = (linea.p2, linea.p1) if linea.p2 not in fijos_p else (linea.p1, linea.p2)
            if linea.id not in derechas or mover in fijos_p or not {fija.p1, fija.p2} <= fijos_p:
                continue
            k = 0 if derechas[linea.id] == "horizontal" else 1      # la coordenada que la línea recorre
            v = [list(np.subtract(b.coords(l.p2), b.coords(l.p1))) for l in lineas]
            v[lineas.index(linea)][1 - k] = 0.0                     # como va a quedar
            u, w = (np.multiply(s, d) for s, d in zip(signos_cuadrante(c.datos.get("cuadrante")), v, strict=True))
            hoy = math.atan2(abs(u[0] * w[1] - u[1] * w[0]), float(u @ w))
            pedido = math.radians(valores[c.id])
            if abs(hoy - pedido) > 1e-4 and abs(math.pi - hoy - pedido) < 1e-4:
                p = list(b.coords(mover))
                p[k] = 2 * b.coords(ancla)[k] - p[k]
                b.puntos[mover].x, b.puntos[mover].y = p


def foto(boceto):
    """Coordenadas y radios de todo el boceto (`referencia` de `resolver` al empezar a arrastrar un punto, B-732)."""
    return _foto(boceto, {"p": boceto.puntos, "r": boceto.curvas})


RADIOS_DISTINTOS, ANGULO_CONTRADICE = "Concéntricas y tangentes: radios distintos.", "El ángulo contradice a la restricción."


def resolver(boceto, valores_cotas=None, arrastrado=None, previo=None, menor_cambio=False, referencia=None, quieta=None,
             tangentes=()):
    """Resuelve el boceto en el lugar (modifica coordenadas y radios). Devuelve ResultadoSolver.

    valores_cotas: {id_cota: valor} en mm o grados (ya evaluados desde sus expresiones).
    arrastrado: id de un punto que el usuario está moviendo; se intenta respetar su posición.
    previo: resultado del último `resolver`. Con `arrastrado` (un evento de arrastre del ratón): se resuelve solo la
        parte que contiene a `arrastrado` (las otras ya estaban resueltas y no cambian) y se conservan los grados de
        libertad y las entidades determinadas de `previo` (arrastrar no cambia las restricciones). Sin `arrastrado`
        (REN-03): se resuelve todo, pero una parte idéntica a una ya resuelta en `previo` (misma `_firma`: mismas
        incógnitas con los mismos valores, fijos, curvas, restricciones y cotas con su valor) reusa su resultado sin
        volver a resolverla. Una parte que cambió, se partió o se unió tiene otra firma: se resuelve.
    menor_cambio: la primera corrida usa `_PESO_MENOR_CAMBIO` (B-466; solo `acomodar_tangente`).
    referencia: `foto` del boceto al empezar a arrastrar un punto (con `previo`): el menor cambio se mide desde ahí y
        no desde el evento anterior, como Fusion (B-732: un círculo que se achicó para dejar pasar el punto vuelve a
        su tamaño cuando el punto sale; antes quedaba chico para siempre).
    quieta: (sin `arrastrado`) la primera figura de una Concéntrica, Punto medio o Igual recién agregada (B-657): su
        parte se cumple primero sin moverla, así se mueve la segunda como en Fusion; si no se puede, queda el reparto
        del solver. Es `acomodar_segunda` dentro de la misma resolución (REN-11: antes eran 2 y una copia del boceto).
    tangentes: (sin `arrastrado`) las entidades de cada Tangente o Curvatura recién agregada: su parte se cumple
        primero como en `acomodar_tangente`, dentro de la misma resolución (FL-20: antes, una copia y otra más).

    Se resuelve cada parte independiente por separado (`_grupos`): la geometría sin restricciones no entra,
    así un dibujo importado de miles de curvas no arma un sistema gigante (antes, 30 000 incógnitas pedían
    una matriz de 6,7 GB y fallaba).
    """
    pedido = diario.entrada(boceto, valores_cotas, menor_cambio, quieta, tangentes) \
        if arrastrado is None and diario.activo() else None     # P-22b: los arrastres no se graban
    t0 = time.perf_counter()
    grupos = _grupos(boceto)
    imposible = ""
    if previo is not None and arrastrado is not None and previo.mensaje in (RADIOS_DISTINTOS, ANGULO_CONTRADICE):
        # ya en conflicto: arrastrar tampoco deforma para «cumplir» (solo entonces: en uno bien, al estirar un radio
        # o un arco la tangencia tiene que seguir mandando)
        sacadas = [_sin_imposibles(boceto, valores_cotas or {}, g) for g in grupos]
        grupos, imposible = [g for g, _ in sacadas], next((a for _, a in sacadas if a), "")
    quietos = boceto.guias_quietas() if boceto.patrones else ()    # H97: antes de que el solver mueva nada
    r = _resolver(boceto, valores_cotas, arrastrado, previo, menor_cambio, referencia, grupos, quieta, tangentes)
    if boceto.patrones:        # también con un conflicto: puede ser de otra parte del boceto
        r = _seguir_guias(boceto, valores_cotas or {}, r, grupos, quietos, arrastrado, previo, referencia)
    if imposible:
        r.estado, r.mensaje = "inconsistente", imposible
    if previo is not None and arrastrado is not None and r.ok:     # lo que soltar rehacía se rehace ya
        parte = next((g["p"] for g in grupos if arrastrado in g["p"] or arrastrado in g["r"]), set())
        if sueltas := [s for s, pids in _copias_sueltas(boceto, valores_cotas or {}, arrastrado) if pids[0] in parte]:
            from .boceto_desfase import refinar_desfases
            if refinar_desfases(boceto, sueltas) and r.buena:
                r.buena = foto(boceto)          # H71: la foto a la que vuelve la ranura, con los puntos de ahora
    r.grupos = len(grupos)           # REN-01: el registro de uso anota cuántas partes independientes se resolvieron
    if pedido is not None:
        diario.anotar(pedido, r, time.perf_counter() - t0)
    return r


def _seguir_guias(boceto, valores, r, grupos, quietos, arrastrado, previo, referencia):
    """H97: las copias de un patrón guiado por una línea van a la dirección con la que la línea quedó resuelta. Ninguna
    restricción las une a ella, así que se recalculan acá; si algo propio cuelga de una copia movida, su parte se vuelve a
    resolver (y la línea puede volver a girar: hasta 3 pasadas)."""
    for _ in range(3):
        movidos = boceto.seguir_guias(quietos)
        citan = []
        if movidos:
            copias = {i for registro in boceto.patrones for copia in registro["copias"].values() for i in copia}
            citan = [g for g in grupos if movidos & g["p"] and _cuelga(boceto, g, movidos, copias)]
        if not citan:
            break
        if previo is not None and arrastrado is not None:      # arrastrando: solo las partes que la citan
            err = max(_resolver_sub(boceto, valores, g, arrastrado if arrastrado in g["p"] | g["r"] else None, referencia)
                      for g in citan)
            if err >= TOLERANCIA_ACEPTA_ARRASTRE:
                r.estado, r.error, r.mensaje = "inconsistente", err, "Revisá las últimas restricciones o cotas."
        else:
            r = _resolver(boceto, valores, arrastrado, r if arrastrado is None else None, False, referencia, grupos)
        if not r.ok:
            return r
    giran = set()                   # una copia solo está definida si la dirección de su línea también
    for registro in boceto.patrones:
        for k in (registro.get("guia") or {}):
            linea = registro.get("params", {}).get(f"linea{k}")
            if linea in boceto.curvas and not (set(boceto.curvas[linea].puntos()) <= r.determinadas or any(
                    v.tipo in ("horizontal", "vertical") and v.entidades == [linea] for v in boceto.restricciones.values())):
                giran.update(i for copia in registro.get("copias", {}).values() for i in copia)
    if giran:
        r.determinadas = r.determinadas - giran
    return r


def _cuelga(b, g, movidos, copias):
    """¿Algo de la parte `g` que no es copia depende de dónde están los puntos `movidos`? Una restricción, una cota, un arco
    propio que use uno de ellos o un patrón hecho sobre las copias. Las del patrón que se movió y los «igual» se cumplen
    solas con una traslación."""
    return (any(q in movidos for v in [*g["restricciones"], *g["cotas"]]
                if v.tipo != "igual" and not (v.tipo == "patron" and v.entidades[1] in movidos)
                for e in v.entidades for clase, q in _claves(b, e) if clase == "p")
            or any(c.id not in copias and movidos.intersection(c.puntos()) for c in g["curvas"]))


def _sin_imposibles(b, valores, g):
    """La parte `g` sin las restricciones que solo se «cumplían» deformando la geometría, y el aviso ("" si no hay)."""
    aviso = ""
    for buscar, texto in ((_tangencias_imposibles, RADIOS_DISTINTOS), (_angulos_imposibles, ANGULO_CONTRADICE)):
        if malas := buscar(b, valores, g):
            g = {**g, "restricciones": [r for r in g["restricciones"] if r.id not in malas]}
            aviso = texto
    return g, aviso


def _concentricos(b, restricciones, c1, c2):
    """¿Los círculos o arcos `c1` y `c2` tienen el mismo centro, por cómo se hicieron o por una restricción?"""
    a, c = b.curvas[c1], b.curvas[c2]
    return a.centro == c.centro or any(
        r.tipo == "concentrica" and set(r.entidades) == {c1, c2}
        or r.tipo == "coincidente" and set(r.entidades) == {a.centro, c.centro} for r in restricciones)


def _tangencias_imposibles(b, valores, g):
    """B-1670: ids de las tangencias entre dos círculos o arcos con el mismo centro cuyos radios no pueden quedar
    iguales: solo se «cumplían» cambiando un radio sin avisar."""
    def pares(tipo):
        return {frozenset(r.entidades): r.id for r in g["restricciones"] if r.tipo == tipo and len(r.entidades) == 2}
    if b.acomodo < 3 or not (tangentes := pares("tangente")):
        return set()
    iguales = pares("igual")
    radios = {k.entidades[0]: valores[k.id] / (2 if k.tipo == "diametro" else 1)
              for k in g["cotas"] if k.tipo in ("radio", "diametro") and k.id in valores}
    malas = set()
    for par, rid in tangentes.items():
        curvas = [b.curvas.get(i) for i in par]
        if par in iguales or len(curvas) != 2 or any(getattr(c, "tipo", "") not in CIRCULARES for c in curvas):
            continue
        a, c = curvas
        if not _concentricos(b, g["restricciones"], a.id, c.id):
            continue
        if abs(radios.get(a.id, b.radio(a.id)) - radios.get(c.id, b.radio(c.id))) > 1e-5:
            malas.add(rid)
    return malas


def _angulos_imposibles(b, valores, g):
    """Ids de las paralelas, colineales y perpendiculares sobre un par de líneas cuya cota de ángulo pide otra cosa: solo
    se «cumplían» encogiendo las dos líneas casi a cero."""
    if b.acomodo < 3:
        return set()
    cotas = {frozenset(c.entidades): math.radians(valores[c.id]) for c in g["cotas"]
             if c.tipo == "angulo" and c.id in valores}
    return {r.id for r in g["restricciones"]
            if r.tipo in ("paralela", "colineal", "perpendicular") and (v := cotas.get(frozenset(r.entidades))) is not None
            and abs(math.cos(v) if r.tipo == "perpendicular" else math.sin(v)) >= 2e-4}


def _resolver(boceto, valores_cotas, arrastrado, previo, menor_cambio, referencia, grupos, quieta=None, tangentes=()):
    valores = valores_cotas or {}
    if previo is not None and arrastrado is not None:
        return _resolver_arrastre(boceto, valores, grupos, arrastrado, previo, referencia)
    fijos = _fijos(boceto)
    vuelve = arrastrado is None and boceto.acomodo >= 3     # sin solución, queda como estaba (no la «mejor aproximación»)
    antes = foto(boceto) if boceto.cotas or vuelve else None    # B-2120: si un corte no entra, no queda corrida ninguna parte
    chatas = _curvas_colapsadas(boceto) if vuelve else ""
    _salir_del_paralelismo(boceto, fijos[0])
    _invertir_para_el_angulo(boceto, valores, fijos[0])
    sueltos_p, sueltos_r = _sueltas(boceto, grupos, fijos)
    libres_p, libres_r = set(sueltos_p), set(sueltos_r)
    gdl, err_max, inconsistente, invertidas = 2 * len(sueltos_p) + len(sueltos_r), 0.0, False, []
    hechos = getattr(previo, "por_grupo", None) or {}
    por_grupo = {}
    imposible = ""
    for g in grupos:
        firma = _firma_segura(boceto, g, valores, fijos) if hechos else None
        if firma in hechos:          # REN-03: la parte no cambió desde que se resolvió: su resultado sigue valiendo
            g_gdl, g_err, lp, lr = por_grupo[firma] = hechos[firma]
            gdl, err_max = gdl + g_gdl, max(err_max, g_err)
            libres_p |= lp
            libres_r |= lr
            continue
        g, aviso = _sin_imposibles(boceto, valores, g)
        imposible = aviso or imposible
        if quieta is not None and arrastrado is None and _en_parte(boceto, g, quieta):
            _cumplir_con_quieta(boceto, valores, g, fijos, quieta)
        for ents in tangentes if arrastrado is None else ():
            if _en_parte(boceto, g, ents[0]):
                _cumplir_tangente(boceto, valores, g, fijos, ents)
        sis, x, err, J, rango = _resolver_parte(boceto, valores, g, arrastrado, menor_cambio, fijos)
        if getattr(sis, "no_entra", False):   # la via rapida de desfases devuelve un sistema de mentira
            _volver(boceto, antes)          # las partes ya resueltas habían escrito
            r = ResultadoSolver("inconsistente", gdl, 0.0, NO_ENTRA)
            r.aviso = NO_ENTRA
            return r
        inv = []
        if x is not None:
            sis.escribir(x)   # aunque no cumpla: el arrastre la muestra; sin arrastre, abajo vuelve atrás (marca 3)
            inv = [cid for cid, i in sis.idx_r.items() if x[i] < 0]
            invertidas += inv
        if vuelve and (err >= TOLERANCIA or inv or aviso == ANGULO_CONTRADICE):
            _volver(boceto, ({p: antes[0][p] for p in g["p"]}, {k: antes[1][k] for k in g["r"]}))
        gdl += len(sis.x0) - rango
        err_max = max(err_max, err)
        inconsistente = inconsistente or err >= TOLERANCIA
        lp, lr = _libres(sis, J, rango)
        libres_p |= lp
        libres_r |= lr
        # Con `arrastrado`, su parte no se guarda (`quieto` cambia las copias de patrón y el rango); las demás se
        # resuelven igual que sin él: soltar reusa su resultado en vez de resolver todo otra vez (REN-03b)
        if (arrastrado is None or (arrastrado not in g["p"] and arrastrado not in g["r"])) and err < TOLERANCIA and not inv:
            firma = _firma_segura(boceto, g, valores, fijos)
            if firma is not None:
                por_grupo[firma] = (len(sis.x0) - rango, err, frozenset(lp), frozenset(lr))
    determinadas = _determinadas(boceto, libres_p, libres_r)
    colapsadas = _curvas_colapsadas(boceto) if grupos else ""
    if vuelve and grupos and colapsadas != chatas:
        _volver(boceto, antes)
    if imposible:
        return ResultadoSolver("inconsistente", gdl, 0.0, imposible, determinadas)
    if inconsistente:
        return ResultadoSolver("inconsistente", gdl, err_max, "Revisá las últimas restricciones o cotas.", determinadas)
    if invertidas:
        # B-582: el radio es una incógnita con signo y se escribe en valor absoluto. Negativo, «cumple» lo imposible
        # (tangente exterior + concéntrica: d = r1 + r2 con d = 0) y el boceto parecía bien. Fusion lo marca en conflicto.
        return ResultadoSolver("inconsistente", gdl, 0.0, "Para cumplirse, un radio tendría que ser negativo: "
                               f"curva {', '.join(map(str, sorted(invertidas)))}.", determinadas)
    if colapsadas:
        # Ej.: "horizontal" sobre una línea vertical se "cumple" achicándola a largo cero. Fusion lo
        # rechaza como conflicto; acá también.
        return ResultadoSolver("inconsistente", gdl, 0.0,
                               f"Para cumplirse, la geometría colapsa (largo o radio cero): {colapsadas}.")
    if grupos and _ranura_dada_vuelta(boceto):
        if vuelve:
            _volver(boceto, antes)
        return ResultadoSolver("inconsistente", gdl, 0.0, "Para cumplirse, la ranura se daría vuelta: el ancho tiene "
                               "que ser menor que el largo total.", determinadas)
    from .boceto_desfase import refinar_desfases
    refinar_desfases(boceto)    # B-711: rehace la copia de un desfase de spline que se alejó (ya queda exacta y atada)
    r = ResultadoSolver("ok", gdl, err_max, determinadas=determinadas)
    if arrastrado is None and (lejos := getattr(boceto, "desfase_aprox", 0.0)):
        r.aviso = (f"Desfase aproximado: hasta {largo_de_aviso(lejos, f'{lejos:.2g}')} de la curva real. "
                   "Sacá lo atado a la copia para que quede exacta.")
    r.por_grupo = por_grupo     # solo de un resultado bien: uno en conflicto se vuelve a resolver entero
    if any(v.datos.get("punta") for v in boceto.restricciones.values()):
        r.buena = foto(boceto)  # H71: adonde vuelve un arrastre que daría vuelta la ranura
    return r


def _firma(b, g, valores, fijos):
    """REN-03: todo lo que entra a resolver la parte `g` (`_Sistema` con ese grupo), como texto: sus incógnitas con su
    valor exacto, cuáles están fijas, las curvas que nombran sus vínculos, sus restricciones y sus cotas con el valor
    evaluado. Misma firma, mismo problema: si ya se resolvió, su resultado vale (y cualquier cambio da otra firma)."""
    curvas = {c.id for c in g["curvas"]} | g["r"]
    for v in g["restricciones"] + g["cotas"]:
        curvas.update(e for e in v.entidades if e in b.curvas)
    return repr(([(p, b.puntos[p].x, b.puntos[p].y, p in fijos[0]) for p in sorted(g["p"])],
                 [(b.curvas[c].a_dict(), c in fijos[1]) for c in sorted(curvas, key=str)],
                 [r.a_dict() for r in g["restricciones"]], [(k.a_dict(), valores.get(k.id)) for k in g["cotas"]]))


def _firma_segura(b, g, valores, fijos):
    """`_firma`, o None si falla: la vía rápida cae sola al camino normal (esa parte se resuelve, sin error)."""
    try:
        return _firma(b, g, valores, fijos)
    except Exception:
        return None


def _resolver_parte(boceto, valores, g, arrastrado, menor_cambio, fijos):
    """(sistema, x, error, jacobiano, rango) de la parte `g`. Sin arrastre, los desfases de spline no resuelven su copia
    (B-1530): si nada más la usa, se calcula al final; si algo la usa, se lee de su madre (`solver_desfase`). Si eso falla
    o no cumple, el sistema entero."""
    if arrastrado is None:
        antes = _foto(boceto, g)
        try:
            hallados = _desfases_de(boceto, valores, g["restricciones"], g["cotas"], fijos[0])
            if not all(h[3] for h in hallados):       # algo usa una copia
                from . import solver_desfase
                salida = solver_desfase.resolver(boceto, valores, g, None, menor_cambio, fijos)
                if salida is not None:
                    return salida
            if any(h[3] for h in hallados):
                salida = _afinar_parte(boceto, valores, g, None, menor_cambio, fijos, desfases="calculadas")
                sis, x, err = salida[:3]
                if not sis.directas or err < TOLERANCIA and np.isfinite(list(sis.copias(x).values())).all():
                    return salida
        except Exception:   # vía rápida: cae sola al camino normal
            pass
        _volver(boceto, antes)      # el afinado de B-658 escribe entre corridas: el camino normal parte del dibujo
    return _afinar_parte(boceto, valores, g, arrastrado, menor_cambio, fijos)


def _afinar_parte(boceto, valores, g, arrastrado, menor_cambio, fijos, desfases=None):
    """`_resolver_parte` sobre un sistema. Un residuo apenas sobre TOLERANCIA (Curvatura, diferencias finitas) se afina
    desde ahí (B-658)."""
    sis = _Sistema(boceto, valores, g, fusionar=True, quieto=arrastrado, derivar=True, fijos=fijos, desfases=desfases)
    x, err, J, rango = _resolver_grupo(sis, arrastrado, menor_cambio=menor_cambio)
    for _ in range(3):
        if x is None or not TOLERANCIA <= err < TOLERANCIA_ACEPTA_ARRASTRE:
            break
        sis.escribir(x)
        otro = _Sistema(boceto, valores, g, fusionar=True, quieto=arrastrado, derivar=True, fijos=fijos, desfases=desfases)
        x2, err2, J2, rango2 = _resolver_grupo(otro, arrastrado, menor_cambio=menor_cambio)
        if x2 is None or err2 >= err:
            break
        lento = err2 >= TOLERANCIA and err2 > 0.5 * err      # B-1411: sin bajar a la mitad es un conflicto, no un afinado
        sis, x, err, J, rango = otro, x2, err2, J2, rango2
        if lento:
            break
    return sis, x, err, J, rango


def _en_parte(b, g, e):
    ent = b.entidad(e)
    return e in g["r"] or any(p in g["p"] for p in ([e] if ent.tipo == "punto" else ent.puntos()))


def _cumplir_con_quieta(boceto, valores, g, fijos, quieta):
    """`resolver(quieta=)`: cumple la parte `g` sin mover `quieta` (como con «fijo») y con el menor cambio. Si así no
    queda bien (no cumple, un radio negativo o una curva colapsada), la parte vuelve a como estaba."""
    fp, fr = set(fijos[0]), set(fijos[1])
    _fijar(boceto, quieta, fp, fr)
    antes = _foto(boceto, g)
    sis, x, err, _j, _rango = _resolver_parte(boceto, valores, g, None, True, (fp, fr))
    if x is None or err >= TOLERANCIA or any(x[i] < 0 for i in sis.idx_r.values()):
        _volver(boceto, antes)
        return
    sis.escribir(x)
    if _curvas_colapsadas(boceto):
        _volver(boceto, antes)


def acomodar_tangente(boceto, entidades, valores_cotas=None):
    """Después de agregar una tangente (o una curvatura, B-466) con el comando: la cumple sin mover el primer arco o
    círculo (o la línea si no hay ninguno, B-487) y sin cambiar ningún radio de arco, ni el radio o el largo de las
    curvas de la tangente (`boceto3d.acomodar_tangente` en 3D, BOC-83). Si no, el solver reparte el salto entre los puntos sueltos del arco y
    su radio cambia. Si la otra curva no puede moverse, se mueve el arco entero; si tampoco, queda el reparto del
    solver. Las recetas guardadas no pasan por acá. El editor y la API lo hacen dentro de su única resolución con
    `resolver(tangentes=)` (FL-20)."""
    fijos = _fijos(boceto)
    for g in _grupos(boceto):
        if _en_parte(boceto, g, entidades[0]):
            _cumplir_tangente(boceto, valores_cotas or {}, g, fijos, entidades)


def _cumplir_tangente(boceto, valores, g, fijos, entidades):
    """`acomodar_tangente` sobre su parte `g`, sin copiar el boceto: el radio o el largo que se conserva va como cota
    de paso (id negativa, no entra al boceto). Lo que no queda bien vuelve a como estaba."""
    # B-487: sin arco ni círculo (línea–spline), queda quieta la línea: Fusion ajusta la spline.
    quieta = ([e for e in entidades if boceto.tipo_de(e) in CIRCULARES]
              or [e for e in entidades if boceto.tipo_de(e) == "linea"])[:1]
    medir = [(cid, "distancia" if c.tipo == "linea" else "radio") for cid, c in boceto.curvas.items()
             if not c.proyectada and (c.tipo == "arco" or (cid in entidades and c.tipo in ("linea", "circulo")))
             and _en_parte(boceto, g, cid)]
    conservar = [Cota(-i, tipo, [cid], "0") for i, (cid, tipo) in enumerate(medir, 1)]
    valores = {**valores, **{k.id: boceto.medir_cota(k.tipo, k.entidades) for k in conservar}}
    g = {**g, "cotas": g["cotas"] + conservar}
    antes = _foto(boceto, g)
    for quietas in (quieta, ()) if quieta else ():
        fp, fr = set(fijos[0]), set(fijos[1])
        for k in quietas:
            _fijar(boceto, k, fp, fr)
        for escala in _ESCALAS_SEMILLA if quietas else (None,):
            if escala is not None and not _semilla_curvatura(boceto, entidades, escala):
                break
            sis, x, err, _j, _rango = _resolver_parte(boceto, valores, g, None, True, (fp, fr))
            if x is not None and err < TOLERANCIA and all(x[i] >= 0 for i in sis.idx_r.values()):
                sis.escribir(x)
                if not _curvas_colapsadas(boceto):
                    return
            _volver(boceto, antes)


_ESCALAS_SEMILLA = (None, 1.0, 0.25, 0.05)


def _semilla_curvatura(b, entidades, escala):
    """B-512: arranque para la Curvatura arco–spline cuando el arranque tal cual no converge (la spline pide más
    curvatura que la que tiene y, con un punto de ajuste del lado contrario al centro del arco, el solver no lo
    cruza). Pasa del lado del centro los puntos de ajuste de la spline y la achica hacia el extremo común (`escala`;
    la curvatura crece al achicar). Solo mueve puntos de la spline; False si no es una curvatura arco–spline."""
    if len(entidades) != 2 or sorted(b.tipo_de(k) for k in entidades) != ["arco", "spline"]:
        return False
    union = b.extremo_comun(*entidades)
    if union is None:
        return False
    sp, pj = next((k, u) for k, u in zip(entidades, union, strict=True) if b.tipo_de(k) == "spline")
    ar = next(k for k in entidades if k != sp)
    j, o = b.coords(pj), b.coords(b.curvas[ar].centro)
    n = _unitario((o[0] - j[0], o[1] - j[1]))
    t = (-n[1], n[0])
    for pid in b.curvas[sp].pts:
        if pid == pj:
            continue
        q = b.coords(pid)
        a = ((q[0] - j[0]) * t[0] + (q[1] - j[1]) * t[1]) * escala
        h = max(abs((q[0] - j[0]) * n[0] + (q[1] - j[1]) * n[1]), abs(a) / escala * 0.2) * escala   # colineal: curvatura 0, sin gradiente
        b.puntos[pid].x, b.puntos[pid].y = j[0] + a * t[0] + h * n[0], j[1] + a * t[1] + h * n[1]
    return True


def acomodar_segunda(boceto, quieta, valores_cotas=None):
    """B-657: después de agregar Concéntrica, Punto medio o Igual con el comando: la cumple sin mover la primera figura
    elegida (`quieta`), así se mueve o cambia la segunda, como Fusion. Si la primera no puede quedar quieta, queda el
    reparto del solver. Solo resuelve la parte de `quieta`, sin copiar el boceto (FL-20); el editor lo hace dentro de
    su única resolución con `resolver(quieta=)` (REN-11)."""
    fijos = _fijos(boceto)
    for g in _grupos(boceto):
        if _en_parte(boceto, g, quieta):
            _cumplir_con_quieta(boceto, valores_cotas or {}, g, fijos, quieta)


def restricciones_en_conflicto(boceto, valores_cotas=None, cancelar=None):
    """Ids de restricciones/cotas cuya retirada individual deja el boceto consistente.

    Trabaja sobre copias: consultar el diagnóstico no mueve ni modifica el boceto.
    `cancelar` (opcional): función sin argumentos; si devuelve True entre un vínculo y el siguiente, se abandona y
    devuelve None (el editor la usa para descartar un diagnóstico que ya quedó viejo).
    shortcut: prueba una retirada por vínculo, no busca conjuntos mínimos de varios
    conflictos independientes; ampliar si se necesita ese diagnóstico completo.
    """
    if resolver(boceto.copia(), valores_cotas).ok:
        return []
    conflictos = []
    for ident in sorted(set(boceto.restricciones) | {i for i, k in boceto.cotas.items() if not k.referencia}):
        if cancelar is not None and cancelar():
            return None
        prueba = boceto.copia()
        prueba.eliminar(ident)
        if resolver(prueba, valores_cotas).ok:
            conflictos.append(ident)
    return conflictos


TOPE_REDUNDANTES = 150     # vínculos: el diagnóstico cuenta rangos una vez por vínculo, y más allá deja de ser instantáneo


def restricciones_redundantes(boceto, valores_cotas=None, cancelar=None):
    """Ids de las restricciones y cotas (no de referencia) que NO quitan ningún grado de libertad: el boceto está
    sobre-definido pero sin contradicción (a diferencia de `restricciones_en_conflicto`, donde no hay solución).

    Se suman los vínculos de a uno en orden de id y se reporta el que no baja el rango: de una terna que se implica
    entre sí (A∥B, B∥C, A∥C) sale solo la última, la que sobra. Trabaja sobre copias y no mueve el boceto.
    Devuelve None si hay más de `TOPE_REDUNDANTES` vínculos o si `cancelar()` dijo que sí. Si el boceto ya está en
    conflicto devuelve [] (ahí manda `restricciones_en_conflicto`)."""
    ids = sorted(set(boceto.restricciones) | {i for i, k in boceto.cotas.items() if not k.referencia})
    if len(ids) > TOPE_REDUNDANTES:
        return None
    valores = valores_cotas or {}
    if not resolver(boceto.copia(), valores).ok:
        return []
    prueba = boceto.copia()
    todas, todas_cotas = prueba.restricciones, prueba.cotas
    prueba.restricciones, prueba.cotas = {}, {i: k for i, k in todas_cotas.items() if k.referencia}
    gdl, salida = grados_de_libertad(prueba, valores), []
    for i in ids:
        if cancelar is not None and cancelar():
            return None
        tabla, destino = (todas, prueba.restricciones) if i in todas else (todas_cotas, prueba.cotas)
        destino[i] = tabla[i]
        nuevo = grados_de_libertad(prueba, valores)
        if nuevo >= gdl:
            salida.append(i)
            del destino[i]
        else:
            gdl = nuevo
    return salida


def restriccion_quita_grados(boceto, rid, valores_cotas=None):
    """True si la restricción `rid` baja los grados de libertad del boceto respecto de no tenerla (BOC-53: «Cambiar
    por» lo usa para rechazar una restricción nueva que sobra, igual que Agregar). No mueve el boceto."""
    sin = boceto.copia()
    sin.restricciones.pop(rid)
    return grados_de_libertad(boceto, valores_cotas) < grados_de_libertad(sin, valores_cotas)


def _ventana(boceto, g, arrastrado, radio):
    """Parte de `g` a `radio` pasos de vínculos del punto arrastrado: sus incógnitas y los vínculos que las tocan. Lo
    demás de `g` queda congelado (constante). Un vínculo que solo toca lo congelado no cambia al arrastrar, así que el
    error de la ventana cubre todo lo que puede romperse."""
    vinculos = [("curvas", c, _claves(boceto, c.id)) for c in g["curvas"]]
    vinculos += [(t, o, [k for e in o.entidades for k in _claves(boceto, e)]) for t in ("restricciones", "cotas")
                 for o in g[t]]
    dentro = {("p", arrastrado)}
    for _ in range(radio):
        dentro |= {k for _t, _o, claves in vinculos if dentro.intersection(claves) for k in claves}
    w = {"p": {i for c, i in dentro if c == "p"} & g["p"], "r": {i for c, i in dentro if c == "r"} & g["r"],
         "curvas": [], "restricciones": [], "cotas": []}
    for tipo, obj, claves in vinculos:
        if dentro.intersection(claves):
            w[tipo].append(obj)
    w["congelados"] = (g["p"] - w["p"], g["r"] - w["r"])
    return w


def _foto(boceto, g):
    """Coordenadas y radios de las incógnitas de `g`, para volver atrás con `_volver`."""
    return ({pid: (boceto.puntos[pid].x, boceto.puntos[pid].y) for pid in g["p"]},
            {cid: (getattr(boceto.curvas[cid], "radio", None), getattr(boceto.curvas[cid], "radio_menor", None))
             for cid in g["r"]})


def _volver(boceto, foto):
    for pid, (x, y) in foto[0].items():
        boceto.puntos[pid].x, boceto.puntos[pid].y = x, y
    for cid, (radio, menor) in foto[1].items():
        c = boceto.curvas[cid]
        if radio is not None:
            c.radio = radio
        if menor is not None:
            c.radio_menor = menor


def _resolver_arrastre(boceto, valores, grupos, arrastrado, previo, referencia=None):
    """`resolver` para un evento de arrastre: solo la parte del punto arrastrado y sin el rango ni el núcleo del
    jacobiano (se conservan los de `previo`). Si esa parte es grande (`UMBRAL_VENTANA`), primero se resuelve solo una
    ventana alrededor del punto y el resto se congela. La ventana vale si cumple todo Y el punto queda donde lo puso el
    ratón o la parte entera tampoco lo acercaría (un punto que solo puede deslizar, BOC-38). Si no (una cadena rígida
    que tiene que moverse entera), se vuelve atrás y se resuelve la parte entera, y los demás movimientos de ese arrastre
    ya van directo a la parte entera (`sin_ventana`, que pasa de un resultado al siguiente). Soltar resuelve todo (sin
    `previo`). `arrastrado` también puede ser un círculo cuyo radio se arrastra (REN-02): sin ventana."""
    chatas = _curvas_colapsadas(boceto, TOLERANCIA_ACEPTA_ARRASTRE)     # las que ya estaban (un DXF trae mínimas)
    err, sin_ventana, usada_parte_entera = 0.0, getattr(previo, "sin_ventana", False), False
    hess = getattr(previo, "hess_desfase", {})     # B-1530: la matriz de `solver_desfase` sirve entre eventos
    hess.pop("sigue", None)                        # lo que faltaba del evento anterior ya no vale
    for g in grupos:
        if arrastrado in g["p"] or arrastrado in g["r"]:
            if (rapido := _arrastrar_desfase(boceto, valores, g, arrastrado, referencia, hess)) is not None:
                err = rapido
                break
            es_punto = arrastrado in g["p"]
            posicion = (lambda: boceto.coords(arrastrado)) if es_punto else (lambda: (boceto.radio(arrastrado),))
            objetivo = posicion()
            intentos = [g]
            if len(g["p"]) > UMBRAL_VENTANA and not sin_ventana and es_punto:
                intentos.insert(0, _ventana(boceto, g, arrastrado, RADIO_VENTANA))
            quietos = _quietos(boceto, g, arrastrado)
            for sub in intentos:
                antes = _foto(boceto, sub)
                usada_parte_entera = sub is g and len(intentos) > 1
                # B-707: como Fusion (sin pesos por tipo), la spline queda fija si así se cumple todo y el punto llega al
                # cursor; si no (B-690: sin normal desde el punto; un punto pegado a la spline), se mueve como siempre
                err = (_resolver_sub(boceto, valores, _congelar(sub, quietos), arrastrado, referencia) if quietos
                       else math.inf)
                if (err >= TOLERANCIA_ACEPTA_ARRASTRE
                        or math.dist(posicion(), objetivo) >= 10 * TOLERANCIA_ACEPTA_ARRASTRE):   # LM deja ~6 µm
                    _volver(boceto, antes)
                    err = _resolver_sub(boceto, valores, sub, arrastrado, referencia)
                if sub is g or (err < TOLERANCIA_ACEPTA_ARRASTRE
                                and (math.dist(posicion(), objetivo) < TOLERANCIA_ACEPTA_ARRASTRE
                                     or not _la_parte_entera_lo_acerca(boceto, valores, g, arrastrado, objetivo))):
                    break
                _volver(boceto, antes)
            break
    # B-2262: soltar rechaza una curva colapsada; el evento también, o el arrastre llega ahí con «ok»
    chata = _curvas_colapsadas(boceto, TOLERANCIA_ACEPTA_ARRASTRE) != chatas or (
        referencia is not None and _ranuras_de_arco_dadas_vuelta(boceto, boceto.coords)
        - _ranuras_de_arco_dadas_vuelta(boceto, lambda p: referencia[0].get(p) or boceto.coords(p)))
    if err >= TOLERANCIA_ACEPTA_ARRASTRE or chata:
        r = ResultadoSolver("inconsistente", previo.gdl, err, "Revisá las últimas restricciones o cotas.",
                            previo.determinadas)
    else:
        r = ResultadoSolver("ok", previo.gdl, err, determinadas=previo.determinadas)
    r.buena = getattr(previo, "buena", None)
    if r.buena:                  # H71: la ranura total no pasa su límite, el arrastre se queda en el evento anterior
        if _ranura_dada_vuelta(boceto):
            _volver(boceto, r.buena)
        elif r.ok:
            r.buena = foto(boceto)
    r.sin_ventana = sin_ventana or (usada_parte_entera and err < TOLERANCIA_ACEPTA_ARRASTRE)   # solo si la parte entera cumplió
    r.hess_desfase = hess
    r.por_grupo = getattr(previo, "por_grupo", {})  # REN-03: la parte arrastrada ya tiene otra firma; soltar resuelve solo esa
    return r


def _arrastrar_desfase(boceto, valores, g, arrastrado, referencia, hess):
    """B-1530: el error de un evento de arrastre en una parte con un desfase de spline sin resolver su copia; None si no
    hay ninguno o no se puede: rige el camino de siempre. Primero `solver_desfase`; lo que rechaza o no converge (en el
    resto de ese arrastre no se vuelve a intentar: `hess` pasa de un evento al siguiente), si nada usa la copia (una
    tangencia en la madre), es el sistema sin ella y la copia calculada al final."""
    antes = None
    try:
        if not any(r.tipo == "desfase" for r in g["restricciones"]):
            return None             # sin recorrer el boceto en cada evento de cualquier otro arrastre
        fijos = _fijos(boceto)
        if "no" not in hess:
            from . import solver_desfase
            salida = solver_desfase.resolver(boceto, valores, g, arrastrado, False, fijos, referencia, hess)
            if salida is not None:
                return salida[2]
            hess["no"] = True
        sueltas = {e for h in _desfases_de(boceto, valores, g["restricciones"], g["cotas"], fijos[0]) if h[3]
                   for e in (h[0].entidades[1], *h[2][1])}
        if "sin_copias" in hess or not sueltas or arrastrado in sueltas or _quietos(boceto, g, arrastrado):
            return None
        sis = _Sistema(boceto, valores, g, fusionar=True, quieto=arrastrado, derivar=True, fijos=fijos,
                       desfases="calculadas")
        x, err, _J, _rango = _resolver_grupo(sis, arrastrado, con_rango=False, referencia=referencia)
        if x is None or err >= TOLERANCIA_ACEPTA_ARRASTRE or not np.isfinite(list(sis.copias(x).values())).all():
            hess["sin_copias"] = True     # en conflicto: en el resto del arrastre no se intenta dos veces cada evento
            return None
        antes = _foto(boceto, g)
        sis.escribir(x)
        return err
    except Exception:   # vía rápida: cae sola al camino normal
        if antes is not None:
            _volver(boceto, antes)
        return None


def _resolver_sub(boceto, valores, sub, arrastrado, referencia=None):
    """Resuelve un evento de arrastre sobre `sub` (parte o ventana), escribe el resultado y devuelve el error máximo."""
    sis = _Sistema(boceto, valores, sub, fusionar=True, quieto=arrastrado, derivar=True)
    x, err, _J, _rango = _resolver_grupo(sis, arrastrado, con_rango=False, referencia=referencia)
    if x is not None:
        sis.escribir(x)
    return err


def _quietos(boceto, g, arrastrado):
    """B-707: puntos de las splines con Perpendicular a una línea en la parte `g` (los que Fusion no mueve al arrastrar
    la línea). Ninguno si el arrastrado es uno de ellos. B-2005: al arrastrar la punta de una manija, los puntos de ajuste
    de las splines con manijas: la espejada sigue a la punta sin correr las curvas ni el eje de la Simetría."""
    splines = [c for c in boceto.curvas.values() if isinstance(c, Spline) and c.manijas]
    if any(arrastrado == m[1] for c in splines for m in c.manijas):
        return {p for c in splines for p in c.pts} & g["p"]
    q = set()
    for r in g["restricciones"]:
        tipos = [boceto.tipo_de(e) for e in r.entidades]
        if r.tipo == "perpendicular" and sorted(tipos) == ["linea", "spline"]:
            q |= set(boceto.curvas[r.entidades[tipos.index("spline")]].puntos())
    return set() if arrastrado in q else q & g["p"]


def _congelar(sub, puntos):
    """`sub` con `puntos` como constantes (igual que lo de afuera de una ventana, `_ventana`)."""
    cp, cr = sub.get("congelados", (set(), set()))
    return dict(sub, p=sub["p"] - puntos, congelados=(cp | (sub["p"] & puntos), cr))


def _la_parte_entera_lo_acerca(boceto, valores, g, arrastrado, objetivo):
    """BOC-38: ¿la parte entera podría acercar el punto arrastrado al cursor, cuando su ventana ya no puede? A primer
    orden: el movimiento de las incógnitas que no rompe ningún vínculo (J·dx = 0) y lleva el punto hacia el cursor. Un
    punto que solo puede deslizar ya quedó lo más cerca que puede: no avanza (y no se resuelve la parte entera, que
    tarda ~0,9 s con 60 splines). Una cadena rígida que tiene que moverse entera, sí avanza."""
    sis = _Sistema(boceto, valores, g, fusionar=True, quieto=arrastrado, derivar=True)
    ij = list(sis.idx_p.get(arrastrado, ()))
    falta = np.subtract(objetivo, boceto.coords(arrastrado))
    if len(ij) != 2 or not sis.terminos:
        return True
    hacia = falta / np.linalg.norm(falta)
    J = _jacobiano(sis, sis.x0)
    punto = np.zeros((2, len(sis.x0)))
    punto[[0, 1], ij] = 1.0
    dx = np.linalg.lstsq(np.vstack([1e3 * J, punto]), np.concatenate([np.zeros(len(J)), hacia]), rcond=None)[0]
    # dx·hacia = (t·hacia)² con t lo que el punto puede moverse: 0,2 = ganar al menos ~10 % de lo que falta (un punto que
    # desliza da ~0,02 y ganaría centésimas; una cadena rígida, ~1)
    return float(dx[ij] @ hacia) > 0.2


def _acomodar_cotas(sis, ancla):
    """B-413: como en Fusion, la cota de distancia que cambió (de una línea o entre dos puntos) arranca con su punto más
    nuevo ya corrido a la medida y el más viejo en su lugar: el mínimo movimiento parte de ahí (antes repartía el cambio y
    un rectángulo crecía a los dos lados). Si el más nuevo no es incógnita (fijo o copia de un patrón), queda el reparto
    de siempre. En orden de creación, así una cadena de cotas cambiadas se acomoda entera."""
    cortes, escalados = None, set()
    for c in sorted(sis._cotas, key=lambda c: c.id):
        v, tipos = sis.valores.get(c.id), [sis.b.tipo_de(e) for e in c.entidades]
        if sis.b.acomodo >= 3 and c.tipo == "distancia" and v is not None:
            medido = sis.b.medir(c)
            if abs(medido - v) >= TOLERANCIA_ACEPTA_ARRASTRE and medido > TOLERANCIA and _escalar_poligono(
                    sis, ancla, c.entidades, v, medido, escalados):
                continue
        entre_lados = tipos == ["linea", "linea"] and sis.b.acomodo >= 2       # tanda 25 (B-2121); 32C: y punto–línea
        if c.tipo == "distancia" and (entre_lados or sorted(tipos) == ["linea", "punto"] and sis.b.acomodo >= 3):
            if v is not None and abs(sis.b.medir(c) - v) >= TOLERANCIA_ACEPTA_ARRASTRE:
                cortes = _cortes(sis.b) if cortes is None else cortes
                _correr_un_lado(sis, ancla, *c.entidades, v, cortes)
            continue
        if c.tipo not in ("distancia", "distancia_h", "distancia_v") or v is None or tipos not in (["linea"], ["punto", "punto"]):
            continue
        viejo, nuevo = sorted(sis.b.curvas[c.entidades[0]].puntos() if tipos == ["linea"] else c.entidades)
        # B-1008: el lado de un polígono inscrito se achica alrededor del centro (B-1000); llevar un vértice junto al otro
        # sobre el círculo viejo dejaba un mínimo falso (triángulo de radio 40 a lado 0,1: «inconsistente»)
        if {viejo, nuevo} <= sis.inscritos:
            continue
        (ax, ay), (bx, by) = sis.P(ancla, viejo), sis.P(ancla, nuevo)
        d = {"distancia_h": abs(bx - ax), "distancia_v": abs(by - ay)}.get(c.tipo, math.hypot(bx - ax, by - ay))
        if abs(d - v) < TOLERANCIA_ACEPTA_ARRASTRE:      # se cumple (o la dejó así un arrastre): nada que acomodar
            continue
        if sis.b.acomodo >= 3 and _es_punta_que_no_llegaba(sis.b, nuevo, viejo):     # B-1692: ella queda, se mueve la línea
            viejo, nuevo, (ax, ay), (bx, by) = nuevo, viejo, (bx, by), (ax, ay)
        marco = centro = None
        if sis.b.acomodo >= 3:                  # en un rectángulo de centro, el centro queda (se mueve la esquina)
            cortes = _cortes(sis.b) if cortes is None else cortes
            marco, centro, lado = _rectangulo_central(sis.b, {viejo, nuevo}, cortes)
            if nuevo == centro:
                viejo, nuevo, (ax, ay), (bx, by) = nuevo, viejo, (bx, by), (ax, ay)
            if sis.tumbar and c.tipo != "distancia" and _lado_de_canto(sis, {viejo, nuevo}, d, v):
                sis.tumbadas.append(centro if marco else viejo)
                continue
        # La cota de un vértice virtual a un punto (el tamaño de un chaflán) corre el corte: no estira ningún lado.
        virtuales = [sum(r.tipo == "coincidente" and r.entidades[0] == p and isinstance(sis.b.curvas.get(r.entidades[1]), Linea)
                         for r in sis._restricciones) > 1 for p in (viejo, nuevo)]
        if sis.b.acomodo and virtuales[0] == virtuales[1]:
            (x1, y1), (x2, y2) = sis.b.coords(viejo), sis.b.coords(nuevo)
            sis.medidas.append((x2 - x1, y2 - y1, viejo))
        if nuevo not in sis.idx_p:
            continue
        i, j = sis.idx_p[nuevo]
        previa = ancla.copy()
        if c.tipo == "distancia_h":
            ancla[i] = ax + math.copysign(v, bx - ax)
        elif c.tipo == "distancia_v":
            ancla[j] = ay + math.copysign(v, by - ay)
        elif d > TOLERANCIA:
            ancla[i], ancla[j] = ax + (bx - ax) * v / d, ay + (by - ay) * v / d
        if not sis.b.acomodo:
            continue
        cortes = _cortes(sis.b) if cortes is None else cortes
        if not any({viejo, nuevo} - {v} <= set(sis.b.curvas[k].extremos()) for k, v in cortes.items()):
            if marco:                                               # una medida del propio corte no: ese corre solo
                _estirar(sis, ancla, previa, marco, centro, lado, nuevo, (ancla[i] - previa[i], ancla[j] - previa[j]),
                         viejo == centro, viejo)
            else:
                _correr_con_los_cortes(sis, ancla, previa, cortes)


def _es_punta_que_no_llegaba(b, v, otro):
    """¿`v` es la punta vieja de una línea que no llegaba a la esquina (H33)? Quedó suelta sobre su recta, pasando el
    empalme o chaflán, y la cota de largo va de ella a `otro`, la punta libre de la línea."""
    if any(v in c.puntos() for c in b.curvas.values()):
        return False
    for r in b.restricciones.values():
        linea = b.curvas.get(r.entidades[-1]) if r.tipo == "coincidente" and r.entidades[0] == v else None
        if isinstance(linea, Linea) and otro in linea.puntos():
            cerca = next(p for p in linea.puntos() if p != otro)
            (ax, ay), (bx, by), (vx, vy) = b.coords(otro), b.coords(cerca), b.coords(v)
            return (vx - bx) * (bx - ax) + (vy - by) * (by - ay) > 0 and any(
                cerca in (b.curvas[k].extremos() or ()) for k in _cortes(b))
    return False


def _escalar_poligono(sis, ancla, entidades, v, medido, hechos):
    """B-2191: una cota de distancia de un polígono regular (apotema, lado, entre lados o vértices) lo agranda entero
    desde su centro. Desde el dibujo viejo, o corriendo una sola punta, el mínimo movimiento lo giraba (hasta 17°)."""
    for circulo, lados, vertices in sis._poligonos():
        centro = sis.b.curvas[circulo].centro
        if not set(entidades) <= lados | vertices | {centro} or not vertices <= sis.idx_p.keys() or circulo not in sis.idx_r:
            continue            # con un vértice o el círculo fijo no se escala
        if circulo not in hechos:       # dos cotas del mismo polígono: se escala una sola vez
            hechos.add(circulo)
            k, (cx, cy) = v / medido, sis.P(ancla, centro)
            for p in vertices:
                i, j = sis.idx_p[p]
                ancla[i], ancla[j] = cx + k * (ancla[i] - cx), cy + k * (ancla[j] - cy)
            ancla[sis.idx_r[circulo]] *= k
        return True
    return False


def _lado_de_canto(sis, puntas, medido, v):
    """B-2189: ¿`puntas` son las de un lado sujeto derecho (paralela, perpendicular o colineal) que la cota horizontal o
    vertical ve casi de canto (desde 83°)? Estirarlo sin girarlo (B-2049) lo alargaba 8 mm o más por cada mm pedido
    (40 → 97 mm a 89°). Solo si `v` entra en su largo actual."""
    for r in sis._restricciones:
        if r.tipo in ("paralela", "perpendicular", "colineal"):
            for e in r.entidades:
                linea = sis.b.curvas.get(e)
                if isinstance(linea, Linea) and set(linea.puntos()) == puntas:
                    largo = math.dist(*(sis.b.coords(p) for p in puntas))
                    return medido < largo / 8 and v < largo
    return False


def _correr_un_lado(sis, ancla, l1, l2, v, cortes):
    """B-2121 (como B-413): al cambiar la cota entre dos líneas queda quieta la del punto más viejo y la otra va entera a
    la medida, con los chaflanes y empalmes de sus puntas. No en una ranura ni un polígono: esos crecen parejo alrededor
    del centro, con el reparto de siempre. El rectángulo de centro se estira desde su centro.

    En una cota punto–línea, el punto vale por su lado paralelo a la línea; si no tiene, por él solo."""
    b = sis.b
    desde, redondas = {}, set()     # el lado que vale por un punto se mide desde él; redondas: las que tienen ese centro
    if l1 not in b.curvas or l2 not in b.curvas:
        punto, linea = (l1, l2) if l2 in b.curvas else (l2, l1)
        redondas = {k for k, c in b.curvas.items() if getattr(c, "centro", None) == punto
                    and (k in cortes or isinstance(c, Circulo))}
        l1, l2 = linea, _lado_del_punto(b, punto, linea, cortes, redondas) or punto
        # La medida de un chaflán o de un radio corre solo el corte; el lado de un polígono crece alrededor del centro
        if linea in cortes or l2 == linea or set(b.curvas[linea].puntos()) <= sis.inscritos:
            return
        desde[l2] = punto

    def puntos(e):
        return b.curvas[e].puntos() if e in b.curvas else [e]

    quieta, movida = sorted((l1, l2), key=lambda e: min(puntos(e)))
    if set(puntos(l1)) | set(puntos(l2)) <= sis.inscritos:
        return

    def suyos(l):       # sus puntas y el vértice virtual de sus cortes: ahí sigue atada la diagonal
        return set(puntos(l)) | {r.entidades[0] for r in sis._restricciones
                if r.tipo == "coincidente" and r.entidades[-1] == l and r.entidades[0] in cortes.values()}

    marco = medio = None
    if b.acomodo >= 3:
        marco, medio, lado = _rectangulo_central(b, {p for l in (l1, l2) for p in puntos(l)}, cortes)
        if medio in (l1, l2):               # medida desde el centro: queda él
            quieta, movida = (l1, l2) if medio == l1 else (l2, l1)
    for r in sis._restricciones:
        if r.tipo == "tangente" and {l1, l2} & set(r.entidades) and not (cortes.keys() | redondas) & set(r.entidades):
            return                  # tangente a algo que no es un corte: ranura o polígono circunscrito
        if marco is None and r.tipo == "punto_medio" and isinstance(d := b.curvas.get(r.entidades[-1]), Linea) and all(
                suyos(l) & set(d.puntos()) for l in (l1, l2)):
            return                  # el centro es el punto medio de una diagonal
    (ax, ay), (bx, by) = (sis.P(ancla, p) for p in puntos(quieta if quieta in b.curvas else movida))
    largo = math.hypot(bx - ax, by - ay)
    if largo < TOLERANCIA:
        return
    nx, ny = (ay - by) / largo, (bx - ax) / largo
    (qx, qy), (px, py) = (sis.P(ancla, desde.get(e, puntos(e)[0])) for e in (quieta, movida))
    d = (px - qx) * nx + (py - qy) * ny
    corre = math.copysign(v, d) - d
    movidos = set(puntos(movida)) | ({desde[movida]} if movida in desde else set())
    for k, vertice in cortes.items():
        if set(b.curvas[k].extremos()) & set(puntos(movida)):
            movidos.update([*b.curvas[k].puntos(), vertice])
    previa = ancla.copy()
    for p in movidos & sis.idx_p.keys():
        i, j = sis.idx_p[p]
        ancla[i], ancla[j] = previa[i] + corre * nx, previa[j] + corre * ny
    if np.any(ancla != previa):
        sis.medidas.append((nx, ny, puntos(quieta)[0]))        # B-2049: en uno inclinado, los otros lados quedan derechos
        if marco:
            _estirar(sis, ancla, previa, marco, medio, lado, puntos(movida)[0], (corre * nx, corre * ny), quieta == medio)


def _lado_del_punto(b, punto, linea, cortes, redondas):
    """El lado que tiene a `punto` (de punta, de vértice virtual o de centro de su empalme o círculo) y es paralelo a `linea`;
    None si no hay. `linea` si el punto ya es de ella."""
    def rumbo(k):
        (ax, ay), (bx, by) = (b.coords(p) for p in b.curvas[k].puntos())
        largo = math.hypot(bx - ax, by - ay) or 1.0
        return (bx - ax) / largo, (by - ay) / largo
    ux, uy = rumbo(linea)
    suyas = [k for k, c in b.curvas.items() if isinstance(c, Linea) and punto in c.puntos()]
    if punto in cortes.values():
        suyas += [r.entidades[-1] for r in b.restricciones.values()
                  if r.tipo == "coincidente" and r.entidades[0] == punto]
    suyas += [e for r in b.restricciones.values() if r.tipo == "tangente" and redondas & set(r.entidades)
              for e in r.entidades if e not in redondas]
    if linea in suyas:
        return linea
    return next((k for k in suyas if k not in cortes and isinstance(b.curvas.get(k), Linea)
                 and abs(ux * rumbo(k)[1] - uy * rumbo(k)[0]) < 1e-6), None)


def _rectangulo_central(b, medidos, cortes):
    """(puntos con los de sus cortes, centro, un lado) del rectángulo de centro dueño de `medidos` (el centro puede ser
    uno); tres None si no son de uno. Es el que tiene su centro de punto medio de una diagonal: de cada punta de ella salen
    dos lados que se juntan en las otras dos."""
    suyos = {k: set(c.puntos()) for k, c in b.curvas.items() if isinstance(c, Linea) and k not in cortes}
    for r in b.restricciones.values():       # con la esquina cortada, el lado llega a su vértice virtual
        if r.tipo == "coincidente" and r.entidades[-1] in suyos and r.entidades[0] in cortes.values():
            suyos[r.entidades[-1]].add(r.entidades[0])
    for r in b.restricciones.values():
        diagonal = r.entidades[-1]
        if r.tipo != "punto_medio" or diagonal not in suyos:
            continue
        puntas = set(b.curvas[diagonal].puntos())
        de_a, de_b = ([k for k, v in suyos.items() if k != diagonal and p in v] for p in b.curvas[diagonal].puntos())
        pares = [(a, suyos[a] | suyos[z], min((suyos[a] & suyos[z]) - puntas)) for a in de_a for z in de_b
                 if (suyos[a] & suyos[z]) - puntas]
        # El centro lo es también de la otra diagonal: un punto medio de un lado no hace «de centro» a un rectángulo
        if len(pares) < 2 or math.dist(b.coords(r.entidades[0]),
                                       np.mean([b.coords(p) for *_, p in pares], axis=0)) > 1e-4:
            continue
        marco = set().union(*(lados for _, lados, _ in pares))
        for k, v in cortes.items():
            if marco & set(b.curvas[k].extremos()):
                marco.update(b.curvas[k].puntos(), () if v is None else (v,))
        if medidos <= marco | {r.entidades[0]}:
            return marco, r.entidades[0], pares[0][0]
    return None, None, None


def _estirar(sis, ancla, previa, marco, centro, lado, medido, corre, desde_centro, otro=None):
    """El rectángulo de centro arranca estirado parejo desde su centro, en los ejes de su `lado` (puede estar inclinado):
    lo que la cota corre a `medido` (`corre`, desde `previa`) lo hace cada punto hacia afuera de su lado, entero si la
    medida es desde el centro o la mitad si es un ancho o un alto. `otro`: la otra punta de una cota entre puntos; si los
    dos van a lo largo de un lado inclinado, una horizontal o vertical estira solo ese eje."""
    (ax, ay), (bx, by) = (sis.b.coords(p) for p in sis.b.curvas[lado].puntos())
    largo = math.hypot(bx - ax, by - ay) or 1.0
    ejes = np.array([[(bx - ax) / largo, (by - ay) / largo], [(ay - by) / largo, (bx - ax) / largo]])
    c = np.array(sis.b.coords(centro))
    if otro is not None:
        corre, par = np.array(corre), ejes @ np.subtract(sis.b.coords(medido), sis.b.coords(otro))
        eje = ejes[np.argmax(np.abs(par))]
        if np.min(np.abs(par)) < 1e-5 and abs(eje @ corre) > 1e-6 * np.linalg.norm(corre):
            corre = eje * (corre @ corre) / (eje @ corre)
    pasos = ejes @ corre * np.sign(ejes @ (sis.b.coords(medido) - c)) * (1.0 if desde_centro else 0.5)
    for p in marco & sis.idx_p.keys():
        ij = list(sis.idx_p[p])
        ancla[ij] = previa[ij] + (np.sign(ejes @ (sis.b.coords(p) - c)) * pasos) @ ejes


def _correr_con_los_cortes(sis, ancla, previa, cortes):
    """B-2098: si lo que corrió una cota toca un chaflán o un empalme, el corte entero va con él (y con el corte, el
    lado que comparte coordenada): el ancho de un rectángulo con la esquina cortada deja quieto el lado opuesto. Solo en
    un corte entre lados horizontales o verticales: con lados inclinados, llevarse el corte los giraba más."""
    hecho = set(np.flatnonzero(ancla != previa))
    derechas = {p for r in sis.b.restricciones.values() if r.tipo in ("horizontal", "vertical") and len(r.entidades) == 1
                and isinstance(sis.b.curvas.get(r.entidades[0]), Linea) for p in sis.b.curvas[r.entidades[0]].puntos()}
    grupos = [{sis.idx_p[p][eje] for p in [*sis.b.curvas[k].puntos(), v] if p in sis.idx_p}
              for k, v in cortes.items() if set(sis.b.curvas[k].extremos()) <= derechas
              for eje in (0, 1)]                                   # las incógnitas x (o y) de cada corte
    while grupo := next((g for g in grupos if g & hecho), None):
        grupos.remove(grupo)
        base = next(iter(grupo & hecho))
        for u in grupo - hecho:
            ancla[u] += ancla[base] - previa[base]
        hecho |= grupo


NO_ENTRA = "El chaflán o empalme no entra en el lado."


def _cortes(b):
    """{chaflán o arco de empalme: su vértice virtual (None en un empalme que no lo tiene)}. Un chaflán une las puntas
    cercanas de dos líneas que se cruzan en un punto «coincidente» con las dos; un empalme es un arco tangente a las curvas
    de sus dos puntas (los de una ranura de arco no: son medias circunferencias o tocan una)."""
    sobre, tangentes = {}, {}
    for r in b.restricciones.values():
        if r.tipo == "coincidente" and isinstance(b.curvas.get(r.entidades[-1]), Linea):
            sobre.setdefault(r.entidades[0], []).append(r.entidades[-1])
        elif r.tipo == "tangente" and len(r.entidades) == 2:
            for a, otra in (r.entidades, r.entidades[::-1]):
                tangentes.setdefault(a, set()).add(otra)
    def media(k):       # media circunferencia: la tapa de una ranura, no la esquina de nada
        c = b.curvas[k]
        return isinstance(c, Arco) and math.dist(*(b.coords(p) for p in c.extremos())) > (2 - 1e-6) * b.radio(k)

    cortes = {k: None for k, c in b.curvas.items() if isinstance(c, Arco) and not media(k) and all(
        any(t in b.curvas and p in (b.curvas[t].extremos() or ()) and not media(t) for t in tangentes.get(k, ()))
        for p in c.extremos())}
    for k in cortes:      # el vértice virtual de un empalme: el punto sobre sus dos líneas tangentes
        cortes[k] = next((v for v, ls in sobre.items() if len(ls) > 1 and set(ls) <= tangentes[k]), None)
    lineas = [(k, set(c.puntos())) for k, c in b.curvas.items() if isinstance(c, Linea)]
    for v, ls in sobre.items():
        if v in b.puntos and len(ls) > 1:
            cerca = {min(b.curvas[l].puntos(), key=lambda p: math.dist(b.coords(p), b.coords(v))) for l in ls[:2]}
            cortes.update({k: v for k, puntas in lineas if puntas == cerca and k not in ls})
    return cortes


def _solo_el_corte(sis, paso):
    """B-2097 (como Fusion): cambiar el tamaño de un chaflán o el radio de un empalme corre solo el corte; los lados
    quedan sobre sus rectas y nada más se mueve. None si no cambió un corte o si así no se cumple (sigue lo de siempre);
    si se cumple pero el corte no entra en su lado, además marca `sis.no_entra` (B-2120)."""
    b = sis.b
    cambiadas = [c for c in sis._cotas if (v := sis.valores.get(c.id)) is not None and c.tipo in
                 ("distancia", "radio", "diametro", "angulo") and abs(b.medir(c) - v) >= TOLERANCIA]
    if not cambiadas or not (cortes := _cortes(b)):
        return None
    activos = {k for c in cambiadas for k, v in cortes.items()
               if k in c.entidades or v in c.entidades and set(c.entidades) - {v} <= set(b.curvas[k].extremos())}
    activos |= {e for r in b.restricciones.values() if r.tipo == "igual" and activos & set(r.entidades)
                for e in r.entidades if e in cortes}
    if not activos:
        return None
    puntos = {p for k in activos for p in b.curvas[k].puntos()}
    puntos |= {r.entidades[0] for r in b.restricciones.values()      # lo apoyado en el corte se va con él
               if r.tipo in ("coincidente", "punto_medio") and r.entidades[-1] in activos}
    puntos -= {cortes[k] for k in activos}
    libres = sorted({j for p in puntos for j in sis.idx_p.get(p, ())})
    if not libres:
        return None
    rectas = []      # (punta que se corre, punta vieja del lado, otra punta del lado): sobre la misma recta y sin darse vuelta
    for k in activos:
        for p in b.curvas[k].extremos():
            for l, c in b.curvas.items():
                if l not in activos and isinstance(c, Linea) and p in c.puntos():
                    rectas += [(p, b.coords(p), o) for o in c.puntos() if o != p]

    def fun(z):
        x = sis.x0.copy()
        x[libres] = z
        fuera = []
        for p, (px, py), o in rectas:
            (ax, ay), (qx, qy) = b.coords(o), sis.P(x, p)
            fuera.append(((qx - ax) * (py - ay) - (qy - ay) * (px - ax)) / (math.hypot(px - ax, py - ay) or 1.0))
        return np.concatenate([sis.residuos(x), fuera, 1e-8 * (z - sis.x0[libres])])

    def jac(z):     # como en `_acercar_conservando_largos` (H6): el paso relativo de MINPACK se anula con x ≈ 0
        h = paso * np.maximum(1.0, np.abs(z))
        return np.array([(fun(z + d) - fun(z - d)) / (2 * d.sum()) for d in np.diag(h)]).T

    from scipy.optimize import least_squares
    x = sis.x0.copy()
    x[libres] = least_squares(fun, x[libres], jac=jac, method="lm", xtol=1e-14, ftol=1e-14, max_nfev=100).x
    if np.max(np.abs(fun(x[libres])), initial=0.0) >= TOLERANCIA_ACEPTA_ARRASTRE:
        return None
    for p, (px, py), o in rectas:
        (vx, vy), (ax, ay), (qx, qy) = b.coords(o), sis.P(x, o), sis.P(x, p)     # la otra punta pudo correrse (2 cortes)
        if (qx - ax) * (px - vx) + (qy - ay) * (py - vy) <= TOLERANCIA_ACEPTA_ARRASTRE * math.hypot(px - vx, py - vy):
            sis.no_entra = True     # el lado quedaría dado vuelta o en cero
            return None
    return x


def _pesos_y_ancla(sis, arrastrado, menor_cambio, referencia):
    """(pesos de la regularización, ancla, arranque) de cada incógnita de `sis`."""
    # Una incógnita fusionada vale por `cuenta` coordenadas: misma regularización que si estuvieran separadas.
    base = _PESO_REGULARIZACION * np.sqrt(sis.cuenta)
    pesos, ancla = base.copy(), sis.x0.copy()
    if menor_cambio:
        pesos = _PESO_MENOR_CAMBIO * np.sqrt(sis.cuenta)
    if arrastrado is None:
        _acomodar_cotas(sis, ancla)
        pesos[sis._ranuras_de_arco()] = _PESO_ORIGINAL   # B-1674: menor cambio: el ancho no mueve el recorrido
        for cid in sis.originales:
            ij = [j for pid in sis.b.curvas[cid].puntos() for j in sis.idx_p.get(pid, ())]
            pesos[ij + ([sis.idx_r[cid]] if cid in sis.idx_r else [])] = _PESO_ORIGINAL
        for cid in sis.ancladas:     # con menos peso, una vieja corta contra una nueva larga todavía giraba
            pesos[[j for pid in sis.b.curvas[cid].puntos() for j in sis.idx_p.get(pid, ())]] = _PESO_ARRASTRE
    # B-585: si un punto suelto puede ir a la curva, va él y el círculo no se agranda (como Fusion). También sobre
    # el radio de un original: así sigue pesando más que el de su copia desfasada. B-649: también al arrastrar (mover
    # el centro de un círculo tangente lo agrandaba); arrastrar el borde cambia el radio antes de resolver.
    pesos[list(set(sis.idx_r.values()))] *= _PESO_RADIO
    # B-667: la spline de una Perpendicular queda. B-1000: sin arrastre (una cota), el centro del polígono pesa más que su
    # radio y el polígono se achica alrededor; al arrastrar, como un radio (B-994: el vértice tira del tamaño)
    pesos[list(sis.quietas)] *= _PESO_RADIO if arrastrado in sis.idx_p else _PESO_RADIO ** 2
    if arrastrado in sis.idx_p:
        ij = list(sis.idx_p[arrastrado])
        pesos[ij] = _PESO_ARRASTRE
        ancla[ij] = sis.b.coords(arrastrado)     # la incógnita arranca donde está el punto arrastrado
    elif arrastrado in sis.idx_r:                # REN-02: el radio arrastrado sigue al cursor; su «igual» lo acompaña
        pesos[sis.idx_r[arrastrado]] = _PESO_ARRASTRE
    inicio = ancla.copy()
    if referencia is not None:                   # B-732: menor cambio desde el comienzo del arrastre, como Fusion
        propias = set(sis.idx_p.get(arrastrado, ()))     # fusionadas con el arrastrado: van al cursor
        for pid, ij in sis.idx_p.items():
            if pid in referencia[0] and not propias.intersection(ij):
                ancla[list(ij)] = referencia[0][pid]
        for cid, j in sis.idx_r.items():
            v = next((r for r in referencia[1].get(cid, ()) if r is not None), None)      # radio (o el menor)
            if v is not None:
                ancla[j] = v
    if arrastrado is not None:      # la copia suelta sigue a su madre y no tira de ella: como si no hubiera copia
        for _r, pids in _copias_sueltas(sis.b, sis.valores, arrastrado):
            ij = [j for p in pids for j in sis.idx_p.get(p, ())]
            pesos[ij] = base[ij] * _PESO_COPIA_SUELTA
    return pesos, ancla, inicio


def _resolver_grupo(sis, arrastrado, con_rango=True, menor_cambio=False, referencia=None):
    """(x resuelto o None, error máximo, jacobiano, rango) de un grupo. Sin `con_rango`, el jacobiano y el rango
    quedan en None (un evento de arrastre no los usa)."""
    n = len(sis.x0)
    pesos, ancla, inicio = _pesos_y_ancla(sis, arrastrado, menor_cambio, referencia)
    base = _PESO_REGULARIZACION * np.sqrt(sis.cuenta)
    if n == 0 or not sis.terminos:
        r = sis.residuos(sis.x0) if sis.terminos else np.zeros(0)
        err = float(np.max(np.abs(r))) if len(r) else 0.0
        return (inicio if n or sis.directas else None), err, np.zeros((0, n)), 0    # ya cumple lo fusionado: se escribe

    cumple = TOLERANCIA if con_rango else TOLERANCIA_ACEPTA_ARRASTRE
    paso = 1e-7 if con_rango else PASO_JACOBIANO_LM
    acercar = arrastrado is None and bool(sis.largos_angulo)     # B-786: pasada previa en cada corrida
    gira = arrastrado is None and any(abs(f(inicio)[0]) >= TOLERANCIA_ACEPTA_ARRASTRE for f in sis.giros)
    corte = _solo_el_corte(sis, paso) if arrastrado is None and sis.b.acomodo else None
    if sis.no_entra:                 # sin x: no se escribe nada y `_resolver` lo informa
        return None, 0.0, None, None
    if corte is not None:      # ya cumple todo sin tocar lo demás: ni giros ni lados que acomodar
        inicio, ancla, gira, acercar = corte, corte.copy(), False, False
    if sis.tumbadas and arrastrado is None and corte is None:      # B-2189: girar el lado, con su punto quieto
        quedan = pesos.copy()
        viejos = [j for p in sis.tumbadas for j in sis.idx_p.get(p, ())]
        quedan[viejos] = _PESO_MENOR_CAMBIO
        prueba = _acercar_conservando_largos(sis, inicio, quedan, ancla, paso)
        if np.max(np.abs(prueba[viejos] - ancla[viejos]), initial=0.0) >= TOLERANCIA:   # no podía quedarse (algo fijo)
            prueba = _acercar_conservando_largos(sis, prueba, pesos, prueba, paso)
        if np.max(np.abs(sis.residuos(prueba))) < TOLERANCIA_ACEPTA_ARRASTRE:
            inicio, ancla, gira, acercar = prueba, prueba.copy(), False, False
        else:                                                      # no puede girar: se estira, como siempre
            sis.tumbar, sis.tumbadas, sis.medidas = False, [], []
            pesos, ancla, inicio = _pesos_y_ancla(sis, arrastrado, menor_cambio, referencia)
    if gira:
        # H6: cambió un ángulo: se gira conservando los largos y la corrida exacta se ancla ahí. Anclada en el dibujo
        # viejo, la regularización acortaba la línea girada para quedar más cerca de él (30 mm → 7 mm a 150°). Si con esos
        # largos no se cumple (una restricción obliga a cambiarlos), el giro es solo el arranque y el ancla queda.
        inicio = _acercar_conservando_largos(sis, inicio, pesos, ancla, paso)
        if np.max(np.abs(sis.residuos(inicio))) < TOLERANCIA_ACEPTA_ARRASTRE:
            ancla, acercar = inicio.copy(), False     # ya girado y cumplido: repetir la pasada solo cuesta tiempo
    # B-2049. Si además cambió un ángulo, manda H6: conservar las direcciones de antes le discutía el giro.
    if arrastrado is None and corte is None and not gira and not sis.tumbadas and sis.medidas and n <= TOPE_LADOS and (lados := _Lados(sis)).terminos:
        libres = pesos.copy()      # el original de un desfase no se queda: la medida que cambió es justamente suya
        for cid in sis.originales:
            ij = [j for pid in sis.b.curvas[cid].puntos() for j in sis.idx_p.get(pid, ())]
            libres[ij] = base[ij]
        quedan = libres.copy()     # el punto viejo de cada cota se queda (B-413): decide dónde queda la figura
        viejos = [j for *_, p in sis.medidas for j in sis.idx_p.get(p, ())]
        quedan[viejos] = _PESO_MENOR_CAMBIO
        prueba = _acercar_conservando_largos(sis, inicio, quedan, ancla, paso, lados)
        # Otra vez desde ahí sin ese peso: si el punto viejo no podía quedarse (algo fijo), tiraba la figura de costado.
        if np.max(np.abs(prueba[viejos] - ancla[viejos]), initial=0.0) >= TOLERANCIA:
            prueba = _acercar_conservando_largos(sis, prueba, libres, prueba, paso, lados)
        if np.max(np.abs(sis.residuos(prueba))) < TOLERANCIA_ACEPTA_ARRASTRE:     # si no cumple, queda lo de siempre
            inicio, ancla = prueba, prueba.copy()

    def corrida(x_inicio, ancla, w, tol=1e-14, meseta=False):
        reg = _QuietasCopias(sis, ancla)
        dw = np.diag(w)
        if sis.deriva:
            fun = lambda x: np.concatenate([sis.residuos(x), w * (x - ancla), reg.residuos(x)])  # noqa: E731
            jac = lambda x: np.vstack([_jacobiano(sis, x, paso), dw, _jacobiano(reg, x)])  # noqa: E731
        else:
            fun = lambda x: np.concatenate([sis.residuos(x), w * (x - ancla)])  # noqa: E731
            bloque = []     # [J; diag(w)] armado una vez: cada jacobiano pisa sus filas (MINPACK copia lo que recibe)

            def jac(x):
                if not bloque:
                    bloque.append(np.vstack([_jacobiano(sis, x, paso), dw]))
                elif sis._cinta is not None:      # Rust pisa sus casillas en el bloque (fuera del patrón quedan en 0)
                    sis._cinta.jacobiano(np.ascontiguousarray(x, dtype=float), float(paso), bloque[0])
                else:
                    J = _jacobiano(sis, x, paso)
                    bloque[0][:len(J)] = J
                return bloque[0]
        from scipy.optimize import least_squares   # perezoso: importarlo cuesta ~0,8 s al arrancar la CLI y el MCP
        # Levenberg-Marquardt (MINPACK, QR): "trf" hacía una SVD por iteración y con los hilos de OpenBLAS cada
        # una costaba ~2,4 ms en matrices de 100×100; con "lm" el arrastre del polígono de 24 lados baja a ~15 ms.
        # En trozos de TROZO_EVALUACIONES: con tolerancias de 1e-14 el ruido de las diferencias finitas a veces impide
        # «converger» una solución que ya cumple todo, y daba vueltas hasta max_nfev (14 200 evaluaciones: 73 s con 12
        # splines). Si un trozo se agota y los residuos ya cumplen, se termina.
        # Un movimiento gasta un solo trozo, y menos cuanto más grande es el sistema (un punto arrastrado sobre otro deja una
        # spline degenerada que ninguna solución cumple: no se la persigue durante segundos).
        tope = 200 * (n + 1) if con_rango else max(10, TROZO_EVALUACIONES * 100 // max(n, 100))
        hechas, x, costo, historia = 0, x_inicio, None, []
        if acercar:
            x = _acercar_conservando_largos(sis, x, w, ancla, paso)
        while True:
            if con_rango and n >= UMBRAL_TRF:     # un arrastre (tope chico de evaluaciones) sigue con «lm»: «trf» no
                                                  # llegaba a cumplir la cadena rígida de 300 líneas (test_b101)
                from scipy.sparse import csr_matrix
                r = least_squares(fun, x, jac=lambda x: csr_matrix(jac(x)), method="trf", tr_solver="lsmr",
                                  xtol=tol, ftol=tol, gtol=tol, max_nfev=min(TROZO_EVALUACIONES, tope - hechas))
            else:   # el mismo MINPACK que least_squares(method="lm"), sin su envoltorio (~2 ms por arrastre del octógono)
                r = _lm(fun, x, jac, tol, min(TROZO_EVALUACIONES, tope - hechas))
            x, hechas = r.x, hechas + r.nfev
            if r.status != 0 or hechas >= tope or float(np.max(np.abs(sis.residuos(x)), initial=0.0)) < cumple:
                return x
            # B-659: con menor cambio, un trozo que baja el costo menos del 5 % es la meseta: seguir cambiaba cumplir la
            # restricción por cambiar menos, de a 0,3-9 % por trozo (37 trozos, 3,4 s), hasta una spline con 2 puntos
            # encimados. La 1.ª corrida solo elige la solución cercana; el pulido la deja exacta (B-466 baja 17-60 %).
            if meseta and costo is not None and r.cost > 0.95 * costo:
                return x
            costo = r.cost
            # BOCETOS-2 / B-1411: un conflicto casi singular (residuo ~3e-5 mm) baja el costo ~0,1 % por trozo (846 trozos, 124 s) o
            # sin parar a ritmo de 1/k (135 trozos, 18 s) para decir «en conflicto». Con lo que bajó en los últimos VENTANA_MESETA
            # trozos, si llegar al costo que cumple (0,5·cumple²) pide más de TROZOS_PARA_CUMPLIR trozos, no cumple: se devuelve lo que hay.
            historia.append(costo)
            if len(historia) > VENTANA_MESETA and (costo - 0.5 * cumple**2) * VENTANA_MESETA > TROZOS_PARA_CUMPLIR * (
                    historia[-1 - VENTANA_MESETA] - costo):
                return x

    x = corrida(inicio, ancla, pesos, 1e-14 if con_rango else TOLERANCIA_ARRASTRE, meseta=menor_cambio)
    # Pulido: re-anclar en la solución elimina el sesgo de la regularización y rescata una primera corrida que se quedó
    # en una meseta. Un evento de arrastre (`con_rango=False`) lo hace solo si no cumple, y en un solo trozo.
    if con_rango or float(np.max(np.abs(sis.residuos(x)), initial=0.0)) >= cumple:
        x = corrida(x, x, base)
    res = sis.residuos(x)
    err = float(np.max(np.abs(res))) if len(res) else 0.0
    if not con_rango:
        x = _trasladar_arcos_concentricos(sis, x, TOLERANCIA_ACEPTA_ARRASTRE)
        err = float(np.max(np.abs(sis.residuos(x)), initial=0.0))
        return x, err, None, None
    if arrastrado is None:
        x = _preferir_traslacion(sis, x)
        x = _trasladar_arcos_concentricos(sis, x)
        x = _sin_corrimiento(sis, x)
        err = float(np.max(np.abs(sis.residuos(x)), initial=0.0))
    J = _jacobiano_rango(sis, x)
    with un_hilo():     # P-201: con la máquina cargada, los hilos de OpenBLAS duplicaban el tiempo de estas cuentas
        rango = int(np.linalg.matrix_rank(J, tol=1e-6)) if J.size else 0
    return x, err, J, rango


class _Giro:
    """Lo que la pasada previa de B-786 suma al sistema: conservar el largo de las líneas y girar cada ángulo sin
    cambiar de lado (el residuo del sistema no tiene signo y la línea podía terminar del otro lado). `terminos` y
    `residuos` para que `_jacobiano` la derive igual que al sistema."""

    def __init__(self, sis, x):
        def dibujado(l):        # el del dibujo: en `x` los puntos que una coincidencia junta ya están promediados
            return math.dist(*(sis.b.coords(p) for p in sis.b.curvas[l].puntos()))
        largos = {l: dibujado(l) for l, _ in sis.largos_angulo}       # las líneas de las cotas de ángulo: peso 1
        pesos = dict.fromkeys(largos, 1.0)
        for c in sis.b.curvas.values():                               # las demás del grupo: que cambien lo menos posible
            if isinstance(c, Linea) and c.id not in largos and (c.p1 in sis.idx_p or c.p2 in sis.idx_p):
                largos[c.id], pesos[c.id] = dibujado(c.id), _PESO_LARGO_AJENO
        for k in sis._cotas:            # el largo que manda una cota no se conserva: tironeaba contra ella e invertía líneas
            if k.tipo == "distancia":
                for l in [l for l in largos if k.entidades == [l] or set(sis.b.curvas[l].puntos()) == set(k.entidades)]:
                    del largos[l]
        self.terminos = [lambda x, l=l, v=v, p=pesos[l]: [p * (math.dist(*sis.L(x, l)) - v)] for l, v in largos.items()]
        for f in sis.giros:
            lado = min((1.0, -1.0), key=lambda s: abs(f(x, lado=s)[0]))      # el lado en que está dibujado
            self.terminos.append(lambda x, f=f, s=lado: f(x, lado=s))

    def residuos(self, x):
        return np.array([v for f in self.terminos for v in f(x)], dtype=float)


class _Lados:
    """B-2049 (como Fusion): al cambiar una medida, las líneas perpendiculares a ella que una paralela, perpendicular o
    colineal mantiene derechas conservan largo y dirección: el ancho de un rectángulo de 3 puntos no mueve el alto. Si
    otra cota también las estira, conservan solo la dirección. Las horizontales y verticales ya comparten incógnita
    (`_fusionar`). Se usa como `_Giro`."""

    def __init__(self, sis):
        derechas = {e for r in sis._restricciones if r.tipo in ("paralela", "perpendicular", "colineal") for e in r.entidades
                    if isinstance(sis.b.curvas.get(e), Linea)}
        self.terminos = []
        for l in sorted(derechas):
            (x1, y1), (x2, y2) = (sis.b.coords(p) for p in sis.b.curvas[l].puntos())
            u, v = x2 - x1, y2 - y1
            largo = math.hypot(u, v) or 1.0
            cortes = [(abs(u * sx + v * sy), abs(u * sy - v * sx), 1e-4 * largo * math.hypot(sx, sy))
                      for sx, sy, _ in sis.medidas]
            if not any(punto <= tope for punto, _, tope in cortes):
                continue
            estirada = any(giro <= tope for _, giro, tope in cortes)

            def f(x, l=l, u=u, v=v, n=largo, estirada=estirada):
                a, c = sis.L(x, l)
                du, dv = c[0] - a[0], c[1] - a[1]
                if estirada:
                    return [_PESO_LARGO_AJENO * (u * dv - v * du) / n]
                return [_PESO_LARGO_AJENO * (du - u), _PESO_LARGO_AJENO * (dv - v)]
            self.terminos.append(f)

    def residuos(self, x):
        return np.array([v for f in self.terminos for v in f(x)], dtype=float)


def _acercar_conservando_largos(sis, x, w, ancla, paso, suma=None):
    """B-786 (como Fusion): una cota de ángulo grande se resuelve girando las líneas, no achicándolas. Pasada previa
    que suma lo de `_Giro` (o `suma`: `_Lados`); después la corrida normal la deja exacta (si una restricción obliga a otro
    largo, esa pasada solo da el punto de partida)."""
    giro = suma or _Giro(sis, x)
    fun = lambda x: np.concatenate([sis.residuos(x), w * (x - ancla), giro.residuos(x)])  # noqa: E731
    dw = np.diag(w)

    def jac(x):     # H6: el paso relativo de MINPACK (h = paso·|x|) se anulaba con x ≈ 0 (una línea vertical) y no giraba
        return np.vstack([_jacobiano(sis, x, paso), dw, _jacobiano(giro, x, paso)])

    from scipy.optimize import least_squares
    try:
        return least_squares(fun, x, jac=jac, method="lm", max_nfev=200).x
    except Exception:   # shortcut: la pasada previa es solo una ayuda; si falla, sigue la corrida normal
        return x


class _QuietasCopias:
    """BOC-61: la regularización de las copias derivadas de un patrón (`_Sistema._derivar`), como si siguieran siendo
    incógnitas: el solver sigue prefiriendo mover lo que menos arrastra (un patrón circular no corre su centro, que
    movería todas las copias). Tiene `terminos` y `residuos` para que `_jacobiano` la derive igual que al sistema."""

    def __init__(self, sis, ancla):
        self.terminos = [lambda x, p=p, a=sis.P(ancla, p): [_PESO_REGULARIZACION * (v - c) for v, c in zip(sis.P(x, p), a,
                                                                                                         strict=True)]
                         for p in sis.deriva]
        self._cinta = None
        if sis.deriva and sis._cinta is not None:       # H56: las mismas filas en Rust (`_DIF`: s·(copia − ancla) − 0)
            try:
                pares = [(sis._op(p), sis.P(ancla, p)) for p in sis.deriva]     # `_op` puede sumar constantes: primero
                ops, fijos = [], list(sis._fijos_rs)
                for js, anclas in pares:
                    for j, c in zip(js, anclas, strict=True):
                        fijos.append(c)
                        ops += [j, -len(fijos)]
                filas = len(ops) // 2
                self._cinta = sis._cinta_de([_DIF] * filas, ops, [_PESO_REGULARIZACION, 0.0] * filas, fijos)
            except Exception:   # vía rápida: si algo falla, Python
                self._cinta = None

    def residuos(self, x):
        if self._cinta is not None:
            return self._cinta.residuos(np.ascontiguousarray(x, dtype=float))
        return np.array([v for f in self.terminos for v in f(x)], dtype=float)


def _trasladar_arcos_concentricos(sis, x, tol=TOLERANCIA):
    """B-617: acompañar el centro con los dos extremos, salvo que otra restricción lo impida.

    Vale al aplicar la restricción y al arrastrar (`tol` es la del arrastre); cada arco se prueba solo."""
    for cid in {e for r in sis._restricciones if r.tipo == "concentrica" for e in r.entidades}:
        arco = sis.b.curvas[cid]
        if not isinstance(arco, Arco) or not all(p in sis.idx_p for p in arco.extremos()):
            continue
        cx, cy = sis.b.coords(arco.centro)
        x1, y1 = sis.P(x, arco.centro)
        dx, dy = x1 - cx, y1 - cy
        if math.hypot(dx, dy) <= TOLERANCIA:
            continue
        candidata = x.copy()
        for p in arco.extremos():
            px, py = sis.b.coords(p)
            i, j = sis.idx_p[p]
            candidata[i], candidata[j] = px + dx, py + dy
        if np.max(np.abs(sis.residuos(candidata)), initial=0.0) < tol:
            x = candidata
    return x


def _preferir_traslacion(sis, x):
    """Si el mínimo local colapsa o invierte una curva, prueba mover el grupo sin deformarlo.

    Solo dos incógnitas y una corrida acotada; si no cumple TODAS las restricciones, queda el resultado original.
    No interviene en el arrastre ni impone dimensiones nuevas al boceto.
    """
    if np.allclose(x, sis.x0, rtol=0.0, atol=TOLERANCIA):
        return x  # nada se movió: no hay nada que dar vuelta (el caso de cada recálculo)
    invertida = False
    # shortcut: recorre todas las curvas del boceto en cada grupo; con cientos de grupos y miles de curvas conviene un
    # índice punto → curvas armado una vez por `resolver`.
    for c in sis.b.curvas.values():
        puntos = c.puntos()
        if not any(p in sis.idx_p for p in puntos):
            continue
        if not all(p in sis.idx_p for p in puntos):
            return x  # Una curva parcialmente fija no puede trasladarse entera.
        a, q = sis.b.coords(puntos[0]), sis.P(x, puntos[0])
        for p in puntos[1:]:
            b, r = sis.b.coords(p), sis.P(x, p)
            u, v = (b[0] - a[0], b[1] - a[1]), (r[0] - q[0], r[1] - q[1])
            if math.hypot(*u) >= TOLERANCIA and (math.hypot(*v) < TOLERANCIA or u[0] * v[0] + u[1] * v[1] < 0):
                invertida = True
    if not invertida:
        return x
    # Una fusión que ya alteró la forma inicial no se puede deshacer trasladando sus incógnitas.
    if any(math.dist(sis.P(sis.x0, p), sis.b.coords(p)) >= TOLERANCIA for p in sis.idx_p):
        return x
    movimiento = np.zeros((len(x), 2))
    for i, j in sis.idx_p.values():
        movimiento[i, 0] = movimiento[j, 1] = 1.0

    def trasladar(delta):
        return sis.x0 + movimiento @ delta

    def residuos(delta):
        return np.concatenate([sis.residuos(trasladar(delta)), _PESO_REGULARIZACION * delta])

    from scipy.optimize import least_squares
    r = least_squares(residuos, np.zeros(2), method="lm", max_nfev=TROZO_EVALUACIONES,
                      xtol=1e-14, ftol=1e-14, gtol=1e-14)
    candidata = trasladar(r.x)
    if float(np.max(np.abs(sis.residuos(candidata)), initial=0.0)) < TOLERANCIA:
        return candidata
    return x


def _sin_corrimiento(sis, x):
    """B-1981: un dibujo que ya cumple no se corre. En un contacto casi degenerado cada resolución lo movía unos µm más,
    y lo visto al editar (reusado de `previo`) no era lo que Deshacer recalculaba. Un retoque menor que TOLERANCIA queda.
    Los puntos que una coincidencia junta cuentan: si todavía no están juntos, hay que moverlos."""
    # shortcut: un contacto o la distancia de un desfase se prueban con el valor hallado en `x`; si el corrimiento los
    # cambia más que TOLERANCIA, queda `x`. Ajustarlos con el dibujo quieto si aparece un boceto así que se corra.
    dibujo = np.concatenate([sis.x0[:sis.n_base], x[sis.n_base:]])
    if (np.max(np.abs(x - dibujo), initial=0.0) >= TOLERANCIA
            and all(math.dist(sis.P(sis.x0, p), sis.b.coords(p)) < TOLERANCIA for p in sis.idx_p)
            and np.max(np.abs(sis.residuos(dibujo)), initial=0.0) < TOLERANCIA):
        return dibujo
    return x


def _libres(sis, J, rango, tol=1e-6):
    """(puntos, radios) del grupo que siguen libres: una incógnita está determinada si no aparece en el
    núcleo del jacobiano (ningún movimiento que respete las restricciones la cambia)."""
    n = len(sis.x0)
    if n == 0:
        return set(), set()
    if rango >= n:
        libres = np.zeros(n, bool)
    elif J.size:
        # RS-S1: SVD económica (sin la V entera de n × n, 0,9 s con 120 splines). La parte de cada incógnita en el núcleo
        # es lo que le falta a su parte en el espacio de filas: |núcleo|² = 1 − |filas|².
        with un_hilo():     # P-201
            libres = _libres_qr(J, rango, tol)
            if libres is None:
                _, _, vt = np.linalg.svd(J, full_matrices=False)
                libres = 1 - np.linalg.norm(vt[:rango].T, axis=1) ** 2 > tol ** 2
    else:
        libres = np.ones(n, bool)
    puntos = {pid for pid, (i, j) in sis.idx_p.items() if libres[i] or libres[j]}
    nuevos = True
    while nuevos:                # la copia de un patrón queda libre si su original o su centro lo están
        nuevos = {pid for pid, r in sis.deriva.items() if pid not in puntos and puntos.intersection(r.entidades[::2])}
        puntos |= nuevos
    radios = {cid for cid, i in sis.idx_r.items() if libres[i]}
    for madre, pids, *_resto in getattr(sis, "directas", ()):      # B-1530: la copia calculada queda libre si su madre lo está
        if madre in radios or puntos.intersection(sis.b.curvas[madre].puntos()):
            puntos.update(pids)
    puntos -= getattr(sis, "copias_determinadas", set())     # B-1530: las fijadas a algo (`solver_desfase`)
    return puntos, radios


def _libres_qr(J, rango, tol):
    """P-185b: lo mismo que la SVD de `_libres` con QR con pivoteo de Jᵀ (las primeras `rango` columnas de Q generan el
    espacio de filas): 6 ms contra 150 ms en el desfase de una spline larga (473 incógnitas). None si el QR no confirma
    el rango con margen (cae a la SVD)."""
    try:
        from scipy.linalg import qr
        Q, R, _piv = qr(J.T, mode="economic", pivoting=True)
        d = np.abs(np.diag(R))
        # la base de filas se aparta de la de la SVD ~ cola / menor diagonal: así queda muy debajo de tol²
        if rango and d[rango - 1] < 1e3 * tol or rango < len(d) and d[rango] > tol ** 2:
            return None
        return 1 - np.linalg.norm(Q[:, :rango], axis=1) ** 2 > tol ** 2
    except Exception:   # vía rápida: si falla, la SVD (el camino normal)
        return None


def _determinadas(b, libres_p, libres_r):
    """Entidades que ya no se pueden mover: puntos sin coordenadas libres (los fijos y proyectados lo están
    siempre) y curvas con todos sus puntos determinados y el radio (si tiene) también."""
    puntos = {pid for pid in b.puntos if pid not in libres_p}
    salida = set(puntos)
    for cid, c in b.curvas.items():
        if set(c.puntos()) <= puntos and cid not in libres_r:
            salida.add(cid)
    return salida


def _ranura_dada_vuelta(boceto):
    """H71: con el largo total acotado, un ancho mayor que él (o centros más separados) se «cumple» dando vuelta las
    tapas: la punta queda del lado de la otra tapa. Las tapas de una ranura son las que un mismo lado toca tangente."""
    puntas = {r.entidades[1]: r.entidades[0] for r in boceto.restricciones.values() if r.datos.get("punta")}
    if not puntas:
        return False
    lados = {}
    for r in boceto.restricciones.values():
        if r.tipo == "tangente" and r.entidades[1] in puntas:
            lados.setdefault(r.entidades[0], []).append(r.entidades[1])
    for tapas in lados.values():
        for k, otra in zip(tapas, tapas[::-1], strict=True) if len(tapas) == 2 else ():
            c = boceto.coords(boceto.curvas[k].centro)
            t, o = boceto.coords(puntas[k]), boceto.coords(boceto.curvas[otra].centro)
            if (t[0] - c[0]) * (o[0] - c[0]) + (t[1] - c[1]) * (o[1] - c[1]) > -1e-4 * boceto.radio(k):     # centros a menos de 0,1 µm: ya es un círculo
                return True
    return False


def _ranuras_de_arco_dadas_vuelta(b, coords):
    """B-2262: las tapas (ids) de las ranuras de arco con medio ancho mayor que el radio del eje: la punta de la tapa
    pasó al otro lado del centro. Se reconocen por sus dos tapas iguales con los centros en las puntas del eje."""
    ejes = {frozenset((c.inicio, c.fin)): c.centro for c in b.curvas.values() if isinstance(c, Arco) and c.construccion}
    salida = set()
    for r in b.restricciones.values() if ejes else ():
        tapas = [b.curvas.get(i) for i in r.entidades] if r.tipo == "igual" else []
        if len(tapas) != 2 or not all(isinstance(k, Arco) for k in tapas):
            continue
        centro = ejes.get(frozenset(k.centro for k in tapas))
        if centro is None:
            continue
        o = coords(centro)
        for k in tapas:
            m = coords(k.centro)
            for p in (k.inicio, k.fin):
                q = coords(p)
                if (q[0] - o[0]) * (m[0] - o[0]) + (q[1] - o[1]) * (m[1] - o[1]) < 0:
                    salida.add(k.id)
    return salida


def _curvas_colapsadas(boceto, minimo=1e-6):
    salida = []
    for c in boceto.curvas.values():
        if isinstance(c, Linea):
            if math.dist(boceto.coords(c.p1), boceto.coords(c.p2)) < minimo:
                salida.append(f"línea {c.id}")
        elif isinstance(c, (Circulo, Arco)):
            if boceto.radio(c.id) < minimo:
                salida.append(f"{c.tipo} {c.id}")
        elif isinstance(c, (Elipse, ArcoElipse)):
            if c.radio_menor < minimo or math.dist(boceto.coords(c.centro), boceto.coords(c.mayor)) < minimo:
                salida.append(f"elipse {c.id}")
        elif isinstance(c, Spline):
            pts = [boceto.coords(p) for p in c.pts]
            if max(math.dist(pts[0], q) for q in pts[1:]) < minimo:
                salida.append(f"spline {c.id}")
    return ", ".join(salida)


def grados_de_libertad(boceto, valores_cotas=None, previo=None):
    """GDL sin mover la geometría (para mostrar el estado). `previo`: como en `resolver` sin arrastrar (REN-03), las
    partes que no cambiaron desde ese resultado usan sus GDL."""
    valores = valores_cotas or {}
    grupos = _grupos(boceto)
    fijos = _fijos(boceto)
    sueltos_p, sueltos_r = _sueltas(boceto, grupos, fijos)
    gdl = 2 * len(sueltos_p) + len(sueltos_r)
    hechos = getattr(previo, "por_grupo", None) or {}
    for g in grupos:
        hecho = hechos.get(_firma_segura(boceto, g, valores, fijos)) if hechos else None
        if hecho is not None:
            gdl += hecho[0]
            continue
        sis = _Sistema(boceto, valores, g, derivar=True, fijos=fijos)
        if len(sis.x0) == 0:
            continue
        if not sis.terminos:
            gdl += len(sis.x0)
            continue
        J = _jacobiano_rango(sis, sis.x0)
        with un_hilo():     # P-201
            gdl += len(sis.x0) - int(np.linalg.matrix_rank(J, tol=1e-6))
    return gdl


# ---------------------------------------------------------------- AutoConstrain
class _GradosAuto:
    """Rango incremental: AutoConstrain agrega términos, pero nunca mueve la geometría.

    Conserva una base ortonormal de las filas del jacobiano. Cada candidato solo necesita su
    jacobiano local y dos proyecciones (Gram-Schmidt con reortogonalización), no otra SVD global.
    """

    def __init__(self, boceto, valores):
        self.b, self.valores = boceto, valores
        self.sis = _Sistema(boceto, valores)
        n = len(self.sis.x0)
        self.base = np.empty((n, n))
        self.rango = 0
        J = _jacobiano_rango(self.sis, self.sis.x0)
        if J.size:
            _, s, vt = np.linalg.svd(J, full_matrices=False)
            self.rango = int(np.count_nonzero(s > 1e-6))
            self.base[:self.rango] = vt[:self.rango]

    def __call__(self, ident=None, tolerancia=None):
        """Grados de libertad tras sumar la restricción o cota `ident`. Con `tolerancia` = (mm, seno del ángulo), una
        restricción que la geometría actual NO cumple (su residuo pasa la tolerancia) no suma filas: dejaría el rango
        contado de más y, al aplicarla, el solver movería la geometría."""
        n = len(self.sis.x0)
        if ident is None:
            return n - self.rango
        b = self.b
        r = b.restricciones.get(ident)
        c = b.cotas.get(ident)
        obj = r if r is not None else c
        claves = {k for e in obj.entidades for k in _claves(b, e)}
        if r is not None and r.tipo == "fijo":
            # Fijar coordenadas equivale a agregar sus filas unidad, sin renumerar el sistema.
            columnas = []
            for clase, eid in claves:
                indice = (self.sis.idx_p if clase == "p" else self.sis.idx_r).get(eid)
                if indice is not None:
                    columnas.extend(indice if clase == "p" else [indice])
            filas = np.zeros((len(columnas), n))
            for i, j in enumerate(columnas):
                filas[i, j] = 1
        else:
            grupo = {"p": {eid for clase, eid in claves if clase == "p"},
                     "r": {eid for clase, eid in claves if clase == "r"}, "curvas": [],
                     "restricciones": [r] if r is not None else [], "cotas": [c] if c is not None else []}
            local = _Sistema(b, self.valores, grupo)
            columnas = []
            for pid in local.idx_p:
                columnas.extend(self.sis.idx_p[pid])
            columnas.extend(self.sis.idx_r[cid] for cid in local.idx_r)
            J = _jacobiano_rango(local, local.x0)
            if J.shape[1] > local.n_base:
                # Contactos con parámetro auxiliar (B-564, B-650): se elimina proyectando las filas sobre lo que el
                # parámetro no puede absorber. shortcut: un parámetro clavado en el borde (columna nula) no suma su
                # grado libre como en `grados_de_libertad`; si AutoConstrain cuenta de más ahí, guardarlo en el estado.
                u, s, _ = np.linalg.svd(J[:, local.n_base:])
                J = u[:, int(np.count_nonzero(s > 1e-9)):].T @ J[:, :local.n_base]
            filas = np.zeros((len(J), n))
            filas[:, columnas] = J
            if tolerancia is not None:
                res = local.residuos(local.x0)
                puntos = [b.coords(eid) for clase, eid in claves if clase == "p"]
                escala = max([float(np.ptp(puntos, axis=0).max()) if len(puntos) > 1 else 0.0,
                              *(b.radio(eid) for clase, eid in claves if clase == "r")])
                if len(res) and np.max(np.abs(res)) > (tolerancia[0] * max(1.0, escala)
                                                       + tolerancia[1] * max(escala, _ESCALA_TANGENTE)):
                    return n - self.rango
        for fila in filas:
            base, previa = self.base[:self.rango], np.linalg.norm(fila)
            for _ in range(2):
                fila -= (base @ fila) @ base
                norma = np.linalg.norm(fila)
                if norma > 0.5 * previa:      # sin cancelación fuerte, una pasada alcanza; si no, se reortogonaliza
                    break
                previa = norma
            if norma > 1e-6:
                self.base[self.rango] = fila / norma
                self.rango += 1
        return n - self.rango


TIPOS_AUTO = ("coincidente", "concentrica", "horizontal", "vertical", "colineal", "paralela", "perpendicular",
              "tangente", "igual", "punto_medio", "simetrica", "cota")
# Familias que AutoConstrain puede inferir, en el orden en que las prueba. «cota» incluye el dato (punto fijo en el
# origen) y las cotas con las medidas actuales.


@dataclass(frozen=True)
class Sugerencia:
    """Una restricción o cota que AutoConstrain agregó (o agregaría). `gdl`: grados de libertad que quedan con ella."""
    clase: str                   # "restriccion" | "cota"
    tipo: str
    entidades: tuple
    valor: float | None
    descripcion: str
    gdl: int

    @property
    def clave(self):
        """Identifica la sugerencia sin su valor: sirve para excluirla (`excluir=`) al regenerar."""
        return self.clase, self.tipo, self.entidades


@dataclass
class ResultadoAuto:
    """Una alternativa de AutoConstrain: lo que agregaría y cómo queda el boceto."""
    nombre: str
    sugerencias: list
    gdl_inicial: int
    gdl: int
    opciones: dict = field(default_factory=dict)      # las de `auto_restringir` que reproducen este resultado

    @property
    def totalmente_restringido(self):
        return self.gdl == 0


def _describir(b, clase, tipo, entidades):
    """Lo que se lee en la lista de Restringir automáticamente, sin códigos (H62):
    «Distancia horizontal: origen y punto 2»."""
    fijas = {b.ORIGEN: "origen", b.EJE_X: "eje X", b.EJE_Y: "eje Y"}
    *resto, ultimo = [fijas.get(i) or f"{NOMBRES_ENTIDAD.get(b.tipo_de(i), b.tipo_de(i))} {i}" for i in entidades]
    nombre = TIPOS_RESTRICCION[tipo] if clase == "restriccion" else TIPOS_COTA[tipo]
    if clase == "cota" and tipo == "distancia" and not resto:
        nombre = "Largo"
    return f"{nombre}: " + (", ".join(resto) + " y " if resto else "") + ultimo


def contar_entidades(b):
    """Curvas más puntos sueltos: lo que cuenta el tope de AutoConstrain."""
    en_curvas = {p for c in b.curvas.values() for p in c.puntos()}
    return len(b.curvas) + len(b.puntos.keys() - en_curvas)


@un_hilo()      # B-1004: miles de productos chicos de `_GradosAuto`; con hilos de OpenBLAS sin tope, 28 s en vez de 1
def _auto(b, valores_cotas, tol_angulo, tol_distancia, tipos, limite, datum, excluir):
    """Núcleo de AutoConstrain: agrega a `b` lo que cumple y baja los grados de libertad. Devuelve
    (sugerencias, gdl inicial, gdl final)."""
    tipos = set(TIPOS_AUTO if tipos is None else tipos)
    if tipos - set(TIPOS_AUTO):
        raise ErrorBoceto(f"Tipo desconocido: {', '.join(sorted(tipos - set(TIPOS_AUTO)))}. "
                          f"Válidos: {', '.join(TIPOS_AUTO)}.")
    if datum is not None and datum not in b.puntos:
        raise ErrorBoceto(f"El datum {datum} no es un punto del boceto.")
    cantidad = contar_entidades(b)
    if cantidad > TOPE_AUTO_RESTRINGIR:
        raise ErrorBoceto(f"Boceto: {cantidad} entidades; tope {TOPE_AUTO_RESTRINGIR}; dividí")
    excluir = set(excluir)
    ocultos = b.polos_ocultos()     # B-1672: lo que no se ve no se restringe ni se acota
    valores = dict(valores_cotas or {})
    salida = []
    calcular_gdl = _GradosAuto(b, valores)
    gdl_inicial = gdl = calcular_gdl()
    sen = math.sin(math.radians(tol_angulo))

    def terminado():
        return gdl == 0 or (limite is not None and len(salida) >= limite)

    def probar(tipo, entidades, valor=None):
        nonlocal gdl
        clase = "restriccion" if valor is None else "cota"
        if terminado() or ("cota" if clase == "cota" or tipo == "fijo" else tipo) not in tipos:
            return False
        if (clase, tipo, tuple(entidades)) in excluir or ocultos.intersection(entidades):
            return False
        try:
            ident = (b.agregar_restriccion(tipo, entidades) if valor is None
                     else b.agregar_cota(tipo, entidades, _numero(valor)))
        except ErrorBoceto:
            return False
        if valor is not None:
            valores[ident] = valor
        # Red de seguridad: una restricción que la geometría no cumple dentro de la tolerancia no entra.
        nuevo = calcular_gdl(ident, (tol_distancia, sen) if valor is None else None)
        if nuevo < gdl:
            gdl = nuevo
            salida.append(Sugerencia(clase, tipo, tuple(entidades), valor, _describir(b, clase, tipo, entidades), gdl))
            return True
        b.eliminar(ident)
        valores.pop(ident, None)
        return False

    for etapa, produce in auto_candidatos.ETAPAS:
        if terminado():
            break
        if tipos.isdisjoint(produce):
            continue
        for tipo, entidades in etapa(b, tol_angulo, tol_distancia, tipos):
            probar(tipo, entidades)
            if terminado():
                break
    if "cota" in tipos and not terminado():
        _cotas_auto(b, probar, tol_distancia, datum)
    return salida, gdl_inicial, gdl


def _cotas_auto(b, probar, tol_distancia, datum):
    """Dato (punto fijo en el origen) y cotas con las medidas actuales: largos, radios, ángulos y posiciones."""
    lineas = [c for c in b.curvas.values() if isinstance(c, Linea) and not c.proyectada]
    ocultos = b.polos_ocultos()
    puntos = [p for p in b.puntos if p > 0 and p not in ocultos]  # ni las referencias reservadas ni lo que no se ve
    if not b.puntos_fijos().intersection(puntos) and puntos:
        dato = datum if datum is not None else min(puntos, key=lambda p: math.hypot(*b.coords(p)))
        if math.hypot(*b.coords(dato)) < tol_distancia:
            probar("fijo", [dato])
        else:
            origen = b.ORIGEN
            b.asegurar_referencias([origen])
            for tipo in ("distancia_h", "distancia_v"):
                probar(tipo, [origen, dato], round(b.medir_cota(tipo, [origen, dato]), 4))
    for ln in lineas:
        probar("distancia", [ln.id], round(math.dist(*b._extremos_linea(ln.id)), 4))
    for c in list(b.curvas.values()):
        if c.tipo in CIRCULARES and not c.proyectada:
            tipo = "diametro" if c.tipo == "circulo" else "radio"
            probar(tipo, [c.id], round(b.medir_cota(tipo, [c.id]), 4))
    for i, l1 in enumerate(lineas):
        for l2 in lineas[i + 1:]:
            if set(l1.puntos()) & set(l2.puntos()):
                v = round(b.medir_cota("angulo", [l1.id, l2.id]), 4)
                if 1e-3 < v < 180 - 1e-3:
                    probar("angulo", [l1.id, l2.id], v)
    fijos = sorted(b.puntos_fijos().intersection(puntos))
    if not fijos and b.ORIGEN in b.puntos:
        fijos = [b.ORIGEN]
    if fijos:
        referencia = fijos[0]
        if datum is not None and datum != referencia:       # el datum se ubica respecto del dato y ordena el resto
            for tipo in ("distancia_h", "distancia_v"):
                probar(tipo, [referencia, datum], round(b.medir_cota(tipo, [referencia, datum]), 4))
            referencia = datum
        for p in list(b.puntos):
            if p != referencia:
                for tipo in ("distancia_h", "distancia_v"):
                    probar(tipo, [referencia, p], round(b.medir_cota(tipo, [referencia, p]), 4))


def auto_restringir(boceto, valores_cotas=None, tol_angulo=1.0, tol_distancia=1e-3, tipos=None, limite=None,
                    datum=None, excluir=()):
    """Restringir automáticamente (SKT-AUTO-CONSTRAIN): detecta lo que el boceto ya cumple (coincidencias,
    concentricidad, horizontales/verticales, colineales, paralelas, perpendiculares, tangencias, igualdades,
    puntos medios y simetrías) y después propone cotas (largos, radios, ángulos y posiciones desde un dato) hasta
    dejarlo totalmente restringido. Cada candidato se agrega solo si baja los grados de libertad sin entrar en
    conflicto. `tipos`: familias a inferir (`TIPOS_AUTO`; todas por defecto); `limite`: tope de agregados;
    `datum`: punto desde el que se miden las posiciones; `excluir`: claves de `Sugerencia` que no se agregan.
    Devuelve las `Sugerencia` agregadas, en orden."""
    return _auto(boceto, valores_cotas, tol_angulo, tol_distancia, tipos, limite, datum, excluir)[0]


def _variantes(b, opciones):
    """(nombre, cambios a las opciones) de las alternativas, en orden: el resultado completo, solo restricciones,
    tolerancias diez veces más estrictas y después una por cada punto elegido como datum."""
    tipos = TIPOS_AUTO if opciones["tipos"] is None else opciones["tipos"]
    yield "Completo", {}
    yield "Solo restricciones", {"tipos": [t for t in tipos if t != "cota"]}
    yield "Estricto", {"tol_angulo": opciones["tol_angulo"] / 10, "tol_distancia": opciones["tol_distancia"] / 10}
    ocultos = b.polos_ocultos()
    for p in sorted((p for p in b.puntos if not b.puntos[p].proyectado and p != opciones["datum"] and p not in ocultos),
                    key=lambda p: (math.hypot(*b.coords(p)), p)):
        yield f"Desde el punto {p}", {"datum": p}


def sugerir_auto_restricciones(boceto, valores_cotas=None, resultados=1, tol_angulo=1.0, tol_distancia=1e-3,
                               tipos=None, limite=None, datum=None, excluir=()):
    """Hasta `resultados` alternativas de AutoConstrain SIN tocar el boceto (se calculan sobre copias): cada una
    es un `ResultadoAuto` con sus sugerencias en orden de prioridad y los grados de libertad tras cada una, así
    cualquier prefijo es una alternativa más suave. Las alternativas que dan lo mismo que una anterior se saltean,
    así que pueden ser menos de las pedidas. Mismas opciones que `auto_restringir`."""
    opciones = {"tol_angulo": tol_angulo, "tol_distancia": tol_distancia, "tipos": tipos, "limite": limite,
                "datum": datum, "excluir": excluir}
    salida, vistos = [], set()
    for intento, (nombre, cambios) in enumerate(_variantes(boceto, opciones)):
        if len(salida) >= resultados or intento >= resultados + MAX_INTENTOS_EXTRA:
            break
        sugerencias, inicial, final = _auto(boceto.copia(), valores_cotas, **{**opciones, **cambios})
        huella = tuple((s.clave, s.valor) for s in sugerencias)
        if huella not in vistos:
            vistos.add(huella)
            salida.append(ResultadoAuto(nombre, sugerencias, inicial, final, {**opciones, **cambios}))
    return salida


def cotas_que_gobiernan(b, c, cita, grupos=None):
    """{id: cota} de las que mandan sobre lo que mide la cota de referencia `c`: las de sus grupos, menos las que citan
    una referencia (`cita(cota)`) y no mueven lo medido: el ancho de un rectángulo puede citar su alto (B-2003)."""
    puntos = set(b.puntos_de(c.entidades))
    cotas = {k.id: k for g in (_grupos(b) if grupos is None else grupos)
             if puntos & g["p"] or set(c.entidades) & g["r"] for k in g["cotas"]}

    def influye(cid):
        """True si cambiar la cota `cid` cambia lo que mide `c` (o no se puede comprobar)."""
        valores = {i: b.medir(k) for i, k in cotas.items()}
        medidas = []
        for suyo in (valores[cid], valores[cid] * 1.01 + 0.1):
            copia = b.copia()
            copia.cotas = {i: copia.cotas[i] for i in cotas}
            if not resolver(copia, {**valores, cid: suyo}).ok:
                return True
            medidas.append(copia.medir(c))
        return abs(medidas[1] - medidas[0]) > 1e-6

    return {i: k for i, k in cotas.items() if not cita(k) or influye(i)}
