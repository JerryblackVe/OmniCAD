"""Ajuste de primitivas: círculos, rectas, arcos y splines sobre el contorno crudo,
rectificado de esquinas y muestreo canónico de segmentos."""
import itertools
import math

import numpy as np

from .base import _pt
from .contornos import _esquinas, _rdp, _simplificar_cerrado

RAZON_EXTREMO = 4.0       # lo mismo para la primera y la última cuerda de una spline abierta (la que se pega a otra curva)
RAZON_CUERDAS = 8.0      # una cuerda de spline más corta que 1/4 de la vecina se funde con ella
FRACCION_CORRIMIENTO = 0.5   # lo más que se corre una unión al rectificar: esta fracción del más corto de sus dos segmentos


def _ajustar_circulo(pts, cobertura=True):
    """Círculo por Kasa con 3 pasadas geométricas. (centro, radio, desvío máximo, cobertura en grados).
    `cobertura=False` se ahorra el cálculo de la cuarta (queda en 0.0): `_circ_ok`, que lo llama miles de
    veces por imagen, no la usa."""
    x, y = pts[:, 0], pts[:, 1]
    a = np.ones((len(pts), 3))      # una sola reserva por ajuste: es la parte que más pesa en el tiempo
    a[:, 0] = x
    a[:, 1] = y
    a[:, :2] *= 2
    try:
        sol, *_ = np.linalg.lstsq(a, x * x + y * y, rcond=None)
    except np.linalg.LinAlgError:
        return None
    cx, cy = float(sol[0]), float(sol[1])
    radio = math.sqrt(max(sol[2] + cx * cx + cy * cy, 0.0))
    if not (math.isfinite(radio) and radio > 0):
        return None
    jac = a                         # misma reserva: la tercera columna ya vale 1, acá va -1
    jac[:, 2] = -1.0
    for _ in range(3):
        dx, dy = x - cx, y - cy
        dist = np.hypot(dx, dy)
        np.maximum(dist, 1e-12, out=dist)
        np.divide(dx, -dist, out=jac[:, 0])
        np.divide(dy, -dist, out=jac[:, 1])
        try:
            delta, *_ = np.linalg.lstsq(jac, dist - radio, rcond=None)
        except np.linalg.LinAlgError:
            break
        cx, cy, radio = cx - float(delta[0]), cy - float(delta[1]), radio - float(delta[2])
        if radio <= 0:
            return None
    desvio = float(np.max(np.abs(np.hypot(x - cx, y - cy) - radio)))
    if not cobertura:
        return (cx, cy), radio, desvio, 0.0
    ang = np.sort(np.degrees(np.arctan2(y - cy, x - cx)) % 360.0)
    hueco = float(np.max(np.diff(np.concatenate([ang, ang[:1] + 360.0])))) if len(ang) else 360.0
    return (cx, cy), radio, desvio, 360.0 - hueco


def _barrido(centro, pts):
    """Barrido firmado (grados) recorriendo los puntos alrededor del centro."""
    ang = np.arctan2(pts[:, 1] - centro[1], pts[:, 0] - centro[0])
    dif = np.diff(ang)
    dif = (dif + math.pi) % (2 * math.pi) - math.pi
    return float(np.degrees(np.sum(dif)))


def _es_linea(pts, tol):
    a, b = pts[0], pts[-1]
    d = b - a
    largo = float(np.hypot(d[0], d[1]))
    if largo < 1e-12:
        return False
    dist = np.abs(d[0] * (pts[:, 1] - a[1]) - d[1] * (pts[:, 0] - a[0])) / largo
    return bool(np.max(dist) <= tol)


def _circ_ok(pts, umb, barrido_min=None):
    """Arco válido para esta cadena (dict del segmento) o None. Exige puntos bien repartidos:
    sin eso, un círculo puede «pasar» por puntos amontonados en los extremos y dispararse."""
    if len(pts) < 5:
        return None
    circ = _ajustar_circulo(pts, cobertura=False)
    if not circ:
        return None
    (cx, cy), radio, desvio, _cob = circ
    minimo = umb.barrido_min if barrido_min is None else barrido_min
    # lo barato primero: el desvío y el radio ya descartan casi todos los candidatos del crecimiento voraz
    if desvio > umb.tol_arco or radio < umb.tol:
        return None
    barrido = _barrido((cx, cy), pts)
    ang = np.unwrap(np.arctan2(pts[:, 1] - cy, pts[:, 0] - cx))
    hueco_max = float(np.degrees(np.max(np.abs(np.diff(ang))))) if len(ang) > 1 else 360.0
    if minimo < abs(barrido) < 355.0 and hueco_max < umb.hueco_arco:
        return {"tipo": "arco", "centro": _pt((cx, cy)), "radio": round(radio, 5),
                "p1": _pt(pts[0]), "p2": _pt(pts[-1]), "barrido": round(barrido, 4)}
    return None


def _ajustar_cadena(pts, umb):
    """Cadena abierta (puntos crudos, densos) -> [(segmento, crudo|None)], por crecimiento voraz:
    desde cada punto se estira la recta o el arco más largo que entre en tolerancia y se corta ahí
    (las uniones tangentes recta-arco salen solas, con el corte a lo sumo a una tolerancia de la
    unión). Lo que no estira va en spline de pocos puntos. El crudo viaja junto al segmento (par
    explícito) para que `_rectificar` reajuste las rectas sobre él."""
    if len(pts) < 2:
        return []
    if _es_linea(pts, umb.tol_linea):
        return [({"tipo": "linea", "p1": _pt(pts[0]), "p2": _pt(pts[-1])}, pts)]
    circ = _circ_ok(pts, umb)
    if circ:
        return [(circ, pts)]
    paso = max(1, len(pts) // 400)
    salida = []
    i, n = 0, len(pts)
    while i < n - 1:
        if n - i == 2 or _es_linea(pts[i:], umb.tol_linea):
            salida.append(({"tipo": "linea", "p1": _pt(pts[i]), "p2": _pt(pts[-1])}, pts[i:]))
            break
        candidatos = sorted(set(range(i + 2, n, paso)) | {n - 1})
        j_linea = i + 1
        for j in candidatos:
            if _es_linea(pts[i:j + 1], umb.tol_linea):
                j_linea = j
            elif j > i + 3 * paso:
                break
        j_circ, seg_circ = i + 1, None
        for j in candidatos:
            if j < i + 4:
                continue
            seg = _circ_ok(pts[i:j + 1], umb, barrido_min=umb.barrido_min_ext)
            if seg:
                j_circ, seg_circ = j, seg
            elif (seg_circ is not None and j > i + 6 * paso) or (seg_circ is None and j > i + max(60, 15 * paso)):
                break
        if seg_circ is not None and abs(seg_circ["barrido"]) < umb.barrido_min:
            seg_circ = None
        if seg_circ is not None and j_circ - i > umb.factor_arco * (j_linea - i):
            salida.append((seg_circ, pts[i:j_circ + 1]))
            i = j_circ
        elif j_linea > i + 1:
            salida.append(({"tipo": "linea", "p1": _pt(pts[i]), "p2": _pt(pts[j_linea])}, pts[i:j_linea + 1]))
            i = j_linea
        else:
            fin = min(n - 1, i + 2)
            salida.append(({"tipo": "spline", "puntos": [_pt(p) for p in _rdp(pts[i:fin + 1], umb.tol)]}, None))
            i = fin
    # Las splines largas se simplifican para la salida (los ajustes ya se juzgaron en crudo).
    for seg, _crudo in salida:
        if seg["tipo"] == "spline" and len(seg["puntos"]) > 8:
            seg["puntos"] = [_pt(p) for p in _rdp(np.array(seg["puntos"], dtype=float), umb.tol_spline)]
    return salida


def extremos(seg):
    """(inicio, fin) del segmento; (None, None) para el círculo completo."""
    if seg["tipo"] in ("linea", "arco"):
        return seg["p1"], seg["p2"]
    if "puntos" in seg:
        return seg["puntos"][0], seg["puntos"][-1]
    return None, None


def fijar_extremo(seg, es_fin, valor):
    """Mueve un extremo (solo recta/arco) y recalcula el barrido del arco si hizo falta."""
    if seg["tipo"] not in ("linea", "arco"):
        return
    seg["p2" if es_fin else "p1"] = _pt(valor)
    if seg["tipo"] == "arco":
        cx, cy = seg["centro"]
        a0 = math.atan2(seg["p1"][1] - cy, seg["p1"][0] - cx)
        a1 = math.atan2(seg["p2"][1] - cy, seg["p2"][0] - cx)
        d = math.degrees((a1 - a0 + math.pi) % (2 * math.pi) - math.pi)
        if seg["barrido"] >= 0:
            seg["barrido"] = round(d if d >= 0 else d + 360.0, 4)
        else:
            seg["barrido"] = round(d if d <= 0 else d - 360.0, 4)


def _rectificar(pares, umb, cerrado=True):
    """Toma [(segmento, crudo|None)] y devuelve los segmentos. Reajusta cada recta por PCA sobre
    sus puntos crudos (recortando los extremos, que traen la esquina redondeada) y mueve las
    uniones a la geometría ya ajustada: intersección recta-recta, tangente recta-arco o cruce de
    dos círculos. Solo si el movimiento queda cerca del punto viejo. Con `cerrado=False` los dos
    extremos de la lista no se tocan (son uniones con otras cadenas: tienen que coincidir exactos)."""
    segmentos = [seg for seg, _crudo in pares]
    ajustadas = []
    for seg, crudo in pares:
        if seg["tipo"] == "linea" and crudo is not None and len(crudo) >= 3:
            rec = max(1, int(umb.recorte_pca * len(crudo))) if len(crudo) > 8 else 0
            core = crudo[rec:len(crudo) - rec] if len(crudo) - 2 * rec >= 2 else crudo
            centro = core.mean(axis=0)
            try:
                _u, _s, vt = np.linalg.svd(core - centro, full_matrices=False)
                ajustadas.append((centro, vt[0]))
            except np.linalg.LinAlgError:
                ajustadas.append(None)
        else:
            ajustadas.append(None)
    n = len(segmentos)
    for k in (range(n) if cerrado else range(1, n)):
        prev, sig = segmentos[k - 1], segmentos[k]
        _ini_prev, esquina = extremos(prev)
        ini_sig, _fin_sig = extremos(sig)
        if esquina is None or ini_sig is None or math.dist(esquina, ini_sig) > 1e-6:
            continue
        nuevo = None
        # una unión no se corre más que una fracción del más corto de sus dos segmentos: sin esto, la intersección
        # de dos rectas casi paralelas (o la tangente de un arco que da la vuelta en la punta de un trazo fino)
        # cae lejos de los datos y alarga la punta en una espina
        corto = FRACCION_CORRIMIENTO * min(largo_segmento(prev), largo_segmento(sig))
        tope = min(umb.tope_esquina, corto)
        if prev["tipo"] == "linea" and sig["tipo"] == "linea" and ajustadas[k - 1] and ajustadas[k]:
            (a, d1), (c, d2) = ajustadas[k - 1], ajustadas[k]
            den = d1[0] * d2[1] - d1[1] * d2[0]
            if abs(den) > 1e-12:
                t = ((c[0] - a[0]) * d2[1] - (c[1] - a[1]) * d2[0]) / den
                cand = a + t * d1
                if math.dist(cand, esquina) <= tope:
                    nuevo = cand
        elif "arco" in (prev["tipo"], sig["tipo"]) and "linea" in (prev["tipo"], sig["tipo"]):
            linea_idx = k - 1 if prev["tipo"] == "linea" else k
            arco = sig if prev["tipo"] == "linea" else prev
            if ajustadas[linea_idx]:
                a, d = ajustadas[linea_idx]
                centro = np.array(arco["centro"], float)
                cand = a + d * float(np.dot(centro - a, d))
                if (abs(math.dist(cand, arco["centro"]) - arco["radio"]) <= umb.tol_tangencia
                        and math.dist(cand, esquina) <= min(umb.tope_tangente, corto)):
                    nuevo = cand
        elif prev["tipo"] == "arco" and sig["tipo"] == "arco":
            c1, r1 = np.array(prev["centro"], float), prev["radio"]
            c2, r2 = np.array(sig["centro"], float), sig["radio"]
            dvec = c2 - c1
            d = float(np.hypot(*dvec))
            if 0 < d <= r1 + r2 and d >= abs(r1 - r2):
                a = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
                h = math.sqrt(max(r1 * r1 - a * a, 0.0))
                unidad = dvec / d
                base = c1 + a * unidad
                perp = np.array([-unidad[1], unidad[0]])
                for cand in (base + h * perp, base - h * perp):
                    if math.dist(cand, esquina) <= tope:
                        nuevo = cand
                        break
        if nuevo is not None:
            fijar_extremo(prev, True, nuevo)
            fijar_extremo(sig, False, nuevo)
    return segmentos


def _tangentes(seg):
    """(rumbo de entrada, rumbo de salida) del segmento, en radianes."""
    if seg["tipo"] == "linea":
        a = math.atan2(seg["p2"][1] - seg["p1"][1], seg["p2"][0] - seg["p1"][0])
        return a, a
    if seg["tipo"] == "arco":
        cx, cy = seg["centro"]
        giro = math.copysign(math.pi / 2, seg["barrido"])
        return (math.atan2(seg["p1"][1] - cy, seg["p1"][0] - cx) + giro,
                math.atan2(seg["p2"][1] - cy, seg["p2"][0] - cx) + giro)
    p = seg["puntos"]
    return math.atan2(p[1][1] - p[0][1], p[1][0] - p[0][0]), math.atan2(p[-1][1] - p[-2][1], p[-1][0] - p[-2][0])


def _con_quiebres(segmentos, umb, cerrado=False):
    """True si una unión interna quiebra la tangente sin ser esquina de polígono: el ajuste voraz
    partió una curva libre en rectas y arcos que no empalman (se ve como un trazo poligonal)."""
    uniones = range(len(segmentos)) if cerrado else range(1, len(segmentos))
    for k in uniones:
        prev, sig = segmentos[k - 1], segmentos[k]
        giro = abs(math.degrees((_tangentes(sig)[0] - _tangentes(prev)[1] + math.pi) % (2 * math.pi) - math.pi))
        poligono = prev["tipo"] == sig["tipo"] == "linea" and giro >= umb.giro_poligono
        if giro > umb.giro_suave and not poligono:
            return True
    return False


def equilibrar(puntos, crudo=None, cerrada=False):
    """Puntos de una spline sin cuerdas muy cortas junto a una larga (menos de 1/RAZON_CUERDAS): la spline del
    boceto se pasa de largo en esa cuerda, hace un gancho y se cruza con la curva de al lado. A la cuerda larga
    se le agrega, tantas veces como haga falta, el punto de la cadena `crudo` más cercano a su medio (sin `crudo`,
    el medio mismo)."""
    p = [tuple(q) for q in puntos]
    for _ in range(40):
        n = len(p)
        m = n if cerrada else n - 1                                    # cuerdas
        largo = [math.dist(p[k], p[(k + 1) % n]) for k in range(m)]
        larga = None
        for k in range(m):
            vecinas = [j % m for j in (k - 1, k + 1) if cerrada or 0 <= j < m]
            j = max(vecinas, key=lambda v: largo[v])
            razon = RAZON_EXTREMO if not cerrada and k in (0, m - 1) else RAZON_CUERDAS
            if largo[k] * razon < largo[j]:
                larga = j
                break
        if larga is None:
            return [list(q) for q in p]
        a, b = np.array(p[larga]), np.array(p[(larga + 1) % n])
        medio = (a + b) / 2.0
        q = _pt(medio if crudo is None else crudo[int(np.argmin(np.hypot(*(crudo - medio).T)))])    # redondeado: sus vecinos ya lo están
        if min(math.dist(q, a), math.dist(q, b)) < 1e-6:
            break
        p.insert(larga + 1, q)
    return [list(q) for q in p]


def _spline_de(segmentos, cadena, umb):
    """Una spline abierta por la cadena cruda, con los extremos de los segmentos ya rectificados
    (así sigue pegada a los tramos vecinos)."""
    n = len(cadena)
    if n >= 14:      # junto a la esquina la spline libre se abre y cruza a la vecina: dos puntos crudos fijan la salida
        medio = [cadena[2]] + list(_rdp(cadena[5:n - 5], umb.tol_spline)) + [cadena[n - 3]]
    else:
        medio = _rdp(cadena, umb.tol_spline)[1:-1]
    return {"tipo": "spline", "puntos": [extremos(segmentos[0])[0]] + [_pt(p) for p in medio]
            + [extremos(segmentos[-1])[1]]}


def largo_segmento(seg):
    """Longitud aproximada del segmento en mm."""
    if seg["tipo"] == "linea":
        return math.dist(seg["p1"], seg["p2"])
    if seg["tipo"] == "arco":
        return abs(math.radians(seg["barrido"])) * seg["radio"]
    if seg["tipo"] == "circulo":
        return 2 * math.pi * seg["radio"]
    return sum(math.dist(a, b) for a, b in itertools.pairwise(seg["puntos"]))


def _segmentos(pts, umb):
    """Contorno cerrado crudo -> segmentos con primitivas donde se puede (los ajustes se juzgan
    en crudo; solo la spline de salida se simplifica)."""
    if len(pts) >= 8:
        circ = _ajustar_circulo(pts)
        if circ:
            (cx, cy), radio, desvio, cobertura = circ
            if desvio <= umb.tol_arco and radio >= umb.tol and cobertura >= umb.cobertura_circulo:
                return [{"tipo": "circulo", "centro": _pt((cx, cy)), "radio": round(radio, 5)}]
    esquinas = _esquinas(pts, umb)
    if len(esquinas) >= 1:      # con una sola (la punta de una gota) la cadena da la vuelta entera: i == j
        pares, tramos = [], []          # tramos: (cadena cruda, cuántos segmentos dio)
        for k, i in enumerate(esquinas):
            j = esquinas[(k + 1) % len(esquinas)]
            cadena = pts[i:j + 1] if i < j else np.vstack([pts[i:], pts[:j + 1]])
            if len(cadena) >= 2:
                de_cadena = _ajustar_cadena(cadena, umb)
                pares.extend(de_cadena)
                tramos.append((cadena, len(de_cadena)))
        segmentos = _rectificar(pares, umb)
        salida, i = [], 0
        for cadena, n in tramos:        # el tramo entre esquinas que quedó quebrado va en una spline
            propios = segmentos[i:i + n]
            i += n
            salida += [_spline_de(propios, cadena, umb)] if _con_quiebres(propios, umb) else propios
        if len(esquinas) > 1 or len(salida) > 1:
            return salida
        # shortcut: una esquina y una sola spline es un lazo que vuelve a su punto (una espina fina que la cruza
        # consigo misma y deja el perfil sin cerrar): sigue de spline cerrada como antes; si aparece uno que importe, ajustar la espina
    cadena = np.vstack([pts, pts[:1]])
    pares = _ajustar_cadena(cadena, umb)
    segmentos = [seg for seg, _crudo in pares]
    primitivas = sum(1 for s in segmentos if s["tipo"] in ("linea", "arco", "circulo"))
    # Con muchos segmentos, solo son primitivas de verdad si las rectas pesan en el perímetro
    # (el estadio pasa; una curva libre partida en arcos y cuerdas cortas va a spline cerrada).
    perimetro = sum(largo_segmento(s) for s in segmentos) or 1.0
    peso_rectas = sum(largo_segmento(s) for s in segmentos if s["tipo"] == "linea") / perimetro
    if segmentos and primitivas >= umb.acept_frac * len(segmentos) and len(segmentos) <= umb.acept_max \
            and (len(segmentos) <= 6 or peso_rectas >= umb.acept_peso):
        segmentos = _rectificar(pares, umb)
        if not _con_quiebres(segmentos, umb, cerrado=True):
            return segmentos
    return [{"tipo": "spline_cerrada", "puntos": [_pt(p) for p in _simplificar_cerrado(pts, umb.tol_spline)]}]


def _segmentos_cadena(pts, umb, spline=_spline_de):
    """Cadena abierta cruda (sus dos extremos son uniones con otras cadenas y no se mueven) ->
    segmentos: igual que el caso con esquinas de `_segmentos`, pero sin cerrar la vuelta. `spline` arma la
    curva de un tramo quebrado (`_spline_de`; el solo trazo usa una de pocos puntos)."""
    esquinas = [0] + _esquinas(pts, umb, cerrado=False) + [len(pts) - 1]
    pares, tramos = [], []
    for i, j in itertools.pairwise(esquinas):
        cadena = pts[i:j + 1]
        de_cadena = _ajustar_cadena(cadena, umb)
        pares.extend(de_cadena)
        tramos.append((cadena, len(de_cadena)))
    segmentos = _rectificar(pares, umb, cerrado=False)
    salida, i = [], 0
    for cadena, n in tramos:
        propios = segmentos[i:i + n]
        i += n
        if _con_quiebres(propios, umb):
            curva = spline(propios, cadena, umb)
            salida += curva if isinstance(curva, list) else [curva]      # el solo trazo puede devolver rectas y arcos
        else:
            salida += propios
    return salida


def invertir(segmentos):
    """Los mismos segmentos recorridos al revés (la región del otro lado del borde los usa así)."""
    salida = []
    for s in reversed(segmentos):
        if s["tipo"] == "linea":
            s = {**s, "p1": s["p2"], "p2": s["p1"]}
        elif s["tipo"] == "arco":
            s = {**s, "p1": s["p2"], "p2": s["p1"], "barrido": -s["barrido"]}
        elif "puntos" in s:
            s = {**s, "puntos": s["puntos"][::-1]}
        salida.append(s)
    return salida


def _densificar(pts, cerrado, paso):
    pts = list(pts) + ([pts[0]] if cerrado and len(pts) > 2 else [])
    salida = []
    for a, b in itertools.pairwise(pts):
        n = max(1, int(math.dist(a, b) / paso))
        salida += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
    if pts:
        salida.append(pts[-1])
    return salida


def muestrear_segmento(seg, paso=0.04):
    """Puntos del segmento a paso dado (mm): la única definición de «dónde está» un segmento."""
    if seg["tipo"] == "circulo":
        cx, cy = seg["centro"]
        n = max(72, int(2 * math.pi * seg["radio"] / paso))
        return [(cx + seg["radio"] * math.cos(2 * math.pi * i / n),
                 cy + seg["radio"] * math.sin(2 * math.pi * i / n)) for i in range(n)]
    if seg["tipo"] == "linea":
        return _densificar([tuple(seg["p1"]), tuple(seg["p2"])], False, paso)
    if seg["tipo"] == "arco":
        cx, cy = seg["centro"]
        a0 = math.atan2(seg["p1"][1] - cy, seg["p1"][0] - cx)
        largo = abs(math.radians(seg["barrido"])) * seg["radio"]
        n = max(8, int(largo / paso))
        return [(cx + seg["radio"] * math.cos(a0 + math.radians(seg["barrido"]) * i / n),
                 cy + seg["radio"] * math.sin(a0 + math.radians(seg["barrido"]) * i / n)) for i in range(n + 1)]
    return _densificar([tuple(p) for p in seg["puntos"]], seg["tipo"] == "spline_cerrada", paso)


def muestrear_contorno(contorno, paso=0.04):
    salida = []
    for seg in contorno["segmentos"]:
        salida += muestrear_segmento(seg, paso)
    return salida


def muestrear_modelo(modelo, paso=0.04):
    """Todos los puntos del modelo (para medir errores y dibujar la vista previa)."""
    salida = []
    for contorno in modelo["contornos"]:
        salida += muestrear_contorno(contorno, paso)
    return np.array(salida) if salida else np.zeros((0, 2))
