"""Boceto 2D: splines."""
import math

import numpy as np

from .boceto_entidades import ErrorBoceto, Linea, Spline
from .boceto_geometria import (
    dominio, escala_manija, evaluar_primitiva, _funciones_base, _insertar_nudo, mas_cercano, nudos_uniformes,
    parametros_cuerda, _tramo,
)


class _Splines:
    # ------------------------------------------------------------ MODIFICAR: curva de fusión
    def _salida_extremo(self, cid, pid):
        """(punto, dirección unitaria que SALE de la curva por el extremo `pid`)."""
        prim = self.primitivas(cid)[0]
        t0, t1, _ = dominio(prim)
        ini, _fin = self.curvas[cid].extremos()
        C, D = evaluar_primitiva(prim, t0 if pid == ini else t1, 1)
        s = -1.0 if pid == ini else 1.0
        n = math.hypot(*D) or 1.0
        return C, (s * D[0] / n, s * D[1] / n)

    def curva_fusion(self, c1, pick1, c2, pick2, continuidad="G1"):
        """Curva de fusión (SKT-BLEND-CURVE): spline de puntos de control entre los extremos de dos
        curvas, tangente (G1) o con curvatura continua (G2) en ambas uniones."""
        extremos = []
        for cid, pick in ((c1, pick1), (c2, pick2)):
            ext = self.curvas[cid].extremos()
            if not ext:
                raise ErrorBoceto("La fusión une extremos de curvas abiertas.")
            extremos.append(min(ext, key=lambda p, pick=pick: math.dist(self.coords(p), pick)))
        (e1, t1), (e2, t2) = self._salida_extremo(c1, extremos[0]), self._salida_extremo(c2, extremos[1])
        L = math.dist(e1, e2)
        if L < 1e-9:
            raise ErrorBoceto("Los extremos ya se tocan.")
        if continuidad == "G2":
            k = L / 5
            polos_extremos = []
            for cid, pid, e, t in ((c1, extremos[0], e1, t1), (c2, extremos[1], e2, t2)):
                prim = self.primitivas(cid)[0]
                inicio = pid == self.curvas[cid].extremos()[0]
                parametro = dominio(prim)[0 if inicio else 1]
                _, d1, d2 = evaluar_primitiva(prim, parametro, 2)
                signo = -1.0 if inicio else 1.0
                curvatura = signo * (d1[0] * d2[1] - d1[1] * d2[0]) / (math.hypot(*d1) or 1.0) ** 3
                # Seis polos de grado 5: Bézier con curvatura = (4/5) * desplazamiento normal / k².
                normal = 5 / 4 * curvatura * k ** 2
                polos_extremos.append([(e[0] + k * t[0], e[1] + k * t[1]),
                                       (e[0] + 2 * k * t[0] - normal * t[1],
                                        e[1] + 2 * k * t[1] + normal * t[0])])
            internos = polos_extremos[0] + polos_extremos[1][::-1]
            grado, tipo = 5, "curvatura"
        else:
            k = L / 3
            internos = [(e1[0] + k * t1[0], e1[1] + k * t1[1]), (e2[0] + k * t2[0], e2[1] + k * t2[1])]
            grado, tipo = 3, "tangente"
        sid = self.agregar_spline([extremos[0]] + internos + [extremos[1]], "control", grado)
        self.agregar_restriccion(tipo, [c1, sid])
        self.agregar_restriccion(tipo, [c2, sid])
        return sid

    # ------------------------------------------------------------ editar una spline (SKT-CREATE-SPLINES, BOC-11)
    def _spline(self, sid, modo=None):
        c = self.curvas.get(sid)
        if not isinstance(c, Spline):
            raise ErrorBoceto(f"La entidad {sid} no es una spline.")
        if modo and c.modo != modo:
            raise ErrorBoceto("Eso solo se puede en una spline de ajuste." if modo == "ajuste"
                              else "Eso solo se puede en una spline de puntos de control.")
        return c

    def _manija(self, c, pid):
        m = next((m for m in c.manijas if m[0] == pid), None)
        if m is None:
            raise ErrorBoceto(f"El punto {pid} no tiene manija activa.")
        return m

    def _manija_natural(self, c, pid, angulo=None, largo=None):
        """(ángulo en radianes, largo) de la manija que no cambia la forma de la spline en el punto `pid`."""
        Q = [self.coords(p) for p in c.pts]
        u = parametros_cuerda(Q, c.grado)[c.pts.index(pid)]
        d = evaluar_primitiva(self.primitivas(c.id)[0], u, 1)[1]
        a = math.radians(angulo) if angulo is not None else math.atan2(d[1], d[0])
        if largo is None:                                   # la derivada de hoy: no cambia la forma
            largo = math.hypot(*d) / escala_manija(Q, c.pts.index(pid), (math.cos(a), math.sin(a)), c.grado)
        return a, largo

    # ---- H19: dos splines con Simetría llevan las mismas manijas
    def pares_spline(self, a, b, eje):
        """(puntos de ajuste emparejados, al revés) de dos splines simétricas respecto de `eje`: se empareja cada punto
        con el más cercano a su reflejo; `al revés` si la segunda se recorre en sentido contrario."""
        pa, pb = self.curvas[a].pts, self.curvas[b].pts
        reflejos = [self._reflejo(self.coords(p), eje) for p in pa]

        def distancia(orden):
            return sum(math.dist(q, self.coords(p)) for q, p in zip(reflejos, orden, strict=True))
        al_reves = distancia(pb[::-1]) < distancia(pb)
        return list(zip(pa, pb[::-1] if al_reves else pb, strict=True)), al_reves

    def _reflejo(self, q, eje):
        (ax, ay), (bx, by) = self._extremos_linea(eje)
        dx, dy = bx - ax, by - ay
        t = ((q[0] - ax) * dx + (q[1] - ay) * dy) / (dx * dx + dy * dy or 1e-12)
        return 2 * (ax + t * dx) - q[0], 2 * (ay + t * dy) - q[1]

    def _gemelas(self, sid, pid):
        """[(spline, punto, eje, al revés)] que la Simetría empareja con el punto de ajuste `pid` de `sid`."""
        salida = []
        for r in self.restricciones.values():
            if r.tipo != "simetrica" or sid not in r.entidades[:2]:
                continue
            a, b, eje = r.entidades
            if not all(isinstance(self.curvas.get(k), Spline) for k in (a, b)):
                continue
            pares, al_reves = self.pares_spline(a, b, eje)
            if sid == b:
                pares, a, b = [(q, p) for p, q in pares], b, a
            salida += [(b, q, eje, al_reves) for p, q in pares if p == pid]
        return salida

    def _exigir_admiten_manija(self, splines):
        """Antes de tocar nada: las que van a recibir la manija espejada tienen que poder llevarla."""
        if any(self.curvas[k].modo != "ajuste" or self.curvas[k].cerrada for k in splines):
            raise ErrorBoceto("Manijas: solo en splines de ajuste abiertas.")

    def _manija_espejada(self, sid, pid, otra, q, eje, al_reves):
        """(ángulo en grados, largo, curvatura) que en `q` de `otra` espeja la manija de `pid` de `sid`."""
        m = self._manija(self.curvas[sid], pid)
        (fx, fy), (ex, ey) = self.coords(pid), self.coords(m[1])
        (rx, ry), (ox, oy) = self._reflejo((ex, ey), eje), self._reflejo((fx, fy), eje)
        dx, dy = rx - ox, ry - oy
        if al_reves:                # recorrida al revés, la tangente apunta al otro lado y el giro no cambia de signo
            dx, dy = -dx, -dy
        k = None if m[2] is None else (m[2] if al_reves else -m[2])
        return math.degrees(math.atan2(dy, dx)), math.hypot(dx, dy), k

    def igualar_manijas(self, a, b, eje):
        """Antes de poner Simetría entre dos splines: activa en cada una las manijas que solo tiene la otra."""
        pares, al_reves = self.pares_spline(a, b, eje)
        con_a, con_b = ({m[0] for m in self.curvas[k].manijas} for k in (a, b))
        faltan = [(a, p, b, q) for p, q in pares if p in con_a and q not in con_b]
        faltan += [(b, q, a, p) for p, q in pares if q in con_b and p not in con_a]
        self._exigir_admiten_manija(otra for _sid, _pid, otra, _q in faltan)
        for sid, pid, otra, q in faltan:
            self.activar_manija(otra, q, *self._manija_espejada(sid, pid, otra, q, eje, al_reves))

    def punta_manija_natural(self, sid, pid):
        """(x, y) de la punta que tendría la manija de `pid` al activarla, o None si ahí no se puede (B-784)."""
        c = self.curvas.get(sid)
        if not isinstance(c, Spline) or c.modo != "ajuste" or c.cerrada or pid not in c.pts or any(m[0] == pid for m in c.manijas):
            return None
        a, largo = self._manija_natural(c, pid)
        fx, fy = self.coords(pid)
        return fx + largo * math.cos(a), fy + largo * math.sin(a)

    def activar_manija(self, sid, pid, angulo=None, largo=None, curvatura=None):
        """Activa la manija de tangente (y, con `curvatura`, la de curvatura) en el punto de ajuste `pid`: una
        línea de construcción con la tangente actual de la curva (o `angulo`, grados) y largo `largo` (por defecto
        |C'| / `escala_manija`, que no cambia la forma). Devuelve el id de la línea."""
        c = self._spline(sid, "ajuste")
        if c.cerrada:
            raise ErrorBoceto("Las manijas piden una spline abierta: abrila.")
        if pid not in c.pts:
            raise ErrorBoceto(f"{pid} no es punto de ajuste de la spline.")
        if any(m[0] == pid for m in c.manijas):
            raise ErrorBoceto(f"El punto {pid} ya tiene manija: editala.")
        a, largo = self._manija_natural(c, pid, angulo, largo)
        if not 1e-6 < largo < math.inf:
            raise ErrorBoceto("El largo de la manija tiene que ser positivo.")
        gemelas = self._gemelas(sid, pid)
        self._exigir_admiten_manija(g[0] for g in gemelas)
        fx, fy = self.coords(pid)
        punta = self.agregar_punto(fx + largo * math.cos(a), fy + largo * math.sin(a))
        c.manijas.append([pid, punta, None if curvatura is None else float(curvatura)])
        linea = self.agregar_linea(pid, punta, construccion=True)
        for otra, q, eje, al_reves in gemelas:
            if not any(m[0] == q for m in self.curvas[otra].manijas):
                self.activar_manija(otra, q, *self._manija_espejada(sid, pid, otra, q, eje, al_reves))
        return linea

    def editar_manija(self, sid, pid, angulo=None, largo=None, curvatura=None):
        """Cambia la dirección (grados), el largo o la curvatura (1/mm) de una manija activa."""
        c = self._spline(sid, "ajuste")
        m = self._manija(c, pid)
        (fx, fy), (ex, ey) = self.coords(pid), self.coords(m[1])
        a = math.radians(angulo) if angulo is not None else math.atan2(ey - fy, ex - fx)
        largo = math.hypot(ex - fx, ey - fy) if largo is None else largo
        if not 1e-6 < largo < math.inf:
            raise ErrorBoceto("El largo de la manija tiene que ser positivo.")
        q = self.puntos[m[1]]
        q.x, q.y = fx + largo * math.cos(a), fy + largo * math.sin(a)
        if curvatura is not None:
            m[2] = float(curvatura)
        for otra, q, eje, al_reves in self._gemelas(sid, pid):   # si no, el solver promedia lo escrito con la otra
            gemela = next((g for g in self.curvas[otra].manijas if g[0] == q), None)
            if gemela is not None:
                angulo, largo, k = self._manija_espejada(sid, pid, otra, q, eje, al_reves)
                punta, t = self.puntos[gemela[1]], math.radians(angulo)
                punta.x, punta.y = self.coords(q)[0] + largo * math.cos(t), self.coords(q)[1] + largo * math.sin(t)
                gemela[2] = k

    def desactivar_manija(self, sid, pid):
        """Quita la manija del punto `pid` (su línea y su punta): la tangente vuelve a la natural."""
        c = self._spline(sid, "ajuste")
        m = self._manija(c, pid)
        gemelas = self._gemelas(sid, pid)
        c.manijas.remove(m)
        for lid in [l.id for l in self.curvas.values() if isinstance(l, Linea) and {l.p1, l.p2} == {m[0], m[1]}]:
            self.eliminar(lid)
        if m[1] in self.puntos and not self._punto_en_uso(m[1]):
            self.eliminar(m[1])
        for otra, q, _eje, _al_reves in gemelas:
            if any(g[0] == q for g in self.curvas[otra].manijas):
                self.desactivar_manija(otra, q)

    def _exigir_sin_simetria(self, sid, accion):
        """La Simetría empareja los puntos de las dos splines: cambiarle los puntos o cerrar solo una la rompe."""
        if any(r.tipo == "simetrica" and sid in r.entidades[:2] for r in self.restricciones.values()):
            raise ErrorBoceto(f"Quitá la Simetría antes de {accion}.")

    def cerrar_spline(self, sid, cerrada=True):
        """Abrir / cerrar una spline de ajuste. Al cerrar, si el último punto cae sobre el primero se une con él; al
        abrir, se corta en el primer punto (queda un punto final nuevo encima)."""
        c = self._spline(sid, "ajuste")
        if c.cerrada == bool(cerrada):
            raise ErrorBoceto(f"La spline ya está {'cerrada' if cerrada else 'abierta'}.")
        self._exigir_sin_simetria(sid, "abrir o cerrar la spline")
        if cerrada:
            if c.manijas:
                raise ErrorBoceto("Desactivá las manijas antes de cerrar.")
            ultimo = c.pts[-1]
            if len(c.pts) > 3 and math.dist(self.coords(c.pts[0]), self.coords(ultimo)) < 1e-9:
                c.pts.pop()
                self._depurar([ultimo])
            if len(c.pts) < 3:
                raise ErrorBoceto("Spline cerrada: al menos 3 puntos.")
            c.cerrada = True
        else:
            c.pts.append(self.agregar_punto(*self.coords(c.pts[0])))
            c.cerrada = False
        self._depurar()

    def insertar_punto_spline(self, sid, q):
        """Insertar punto de ajuste (en la de ajuste, sobre la curva, cerca de `q`) o punto de control (inserción de
        un nudo: la forma no cambia). Devuelve el id del punto nuevo."""
        c = self._spline(sid)
        self._exigir_sin_simetria(sid, "insertar un punto")
        prim = self.primitivas(sid)[0]
        t, _d, sobre = mas_cercano(prim, q)
        t0, t1, _ = dominio(prim)
        if not t0 + 1e-9 < t < t1 - 1e-9:
            raise ErrorBoceto("Punto nuevo: debe caer dentro de la spline.")
        if c.modo == "ajuste":
            Q = [self.coords(p) for p in c.pts]
            ub = parametros_cuerda(Q + [Q[0]] if c.cerrada else Q, c.grado)
            i = next(j for j in range(len(ub) - 1) if t <= ub[j + 1])
            if min(t - ub[i], ub[i + 1] - t) < 1e-6:
                raise ErrorBoceto("Ya hay un punto de ajuste ahí.")
            nuevo = self.agregar_punto(*sobre)
            c.pts.insert(i + 1, nuevo)
            return nuevo
        self._polos_propios(c)
        polos, nudos, p, pesos = prim[2], list(prim[3]), prim[4], prim[5]
        w = pesos or [1.0] * len(polos)
        ctrl = [[x * wi, y * wi, wi] for (x, y), wi in zip(polos, w, strict=True)]
        k = _tramo(nudos, p, len(polos) - 1, t)
        ctrl, c.nudos = _insertar_nudo(ctrl, nudos, p, t)
        for j in range(k - p + 1, k):
            self.puntos[c.pts[j]].x, self.puntos[c.pts[j]].y = ctrl[j][0] / ctrl[j][2], ctrl[j][1] / ctrl[j][2]
        nuevo = self.agregar_punto(ctrl[k][0] / ctrl[k][2], ctrl[k][1] / ctrl[k][2])
        c.pts.insert(k, nuevo)
        c.pesos = [h[2] for h in ctrl] if pesos else None
        return nuevo

    def _polos_propios(self, c):
        """Un polo interior que repite un punto de la spline (B-320: polo doble de un .f3d, texto o proyección) pasa
        a tener su propio punto en el mismo lugar (B-352): insertar un nudo o cambiar el grado los separa. Los
        extremos quedan como están (una spline cerrada sigue cerrada)."""
        vistos = {c.pts[0], c.pts[-1]}
        for j in range(1, len(c.pts) - 1):
            if c.pts[j] in vistos:
                c.pts[j] = self.agregar_punto(*self.coords(c.pts[j]))
            vistos.add(c.pts[j])

    def cambiar_grado_spline(self, sid, grado):
        """Change Spline Degree de Fusion (spline de puntos de control, 3 ↔ 5). Subir no cambia la forma (los nudos
        interiores ganan multiplicidad y suman polos); bajar la simplifica (menos polos, nudos uniformes) y conserva
        los extremos. Ajuste por mínimos cuadrados sobre la curva; una spline racional pasa a no racional."""
        c = self._spline(sid, "control")
        if grado not in (3, 5):
            raise ErrorBoceto("Grado de la spline de control: 3 o 5.")
        prim = self.primitivas(sid)[0]
        polos, nudos, p0 = prim[2], prim[3], prim[4]
        if grado == p0:
            raise ErrorBoceto(f"La spline ya es de grado {grado}.")
        self._exigir_sin_simetria(sid, "cambiar el grado")
        t0, t1, _ = dominio(prim)
        if grado > p0:
            interiores = list(nudos[p0 + 1:len(nudos) - p0 - 1])
            nuevos = [t0] * (grado + 1) + sorted(interiores + [u for u in dict.fromkeys(interiores)
                                                                for _ in range(grado - p0)]) + [t1] * (grado + 1)
        else:
            nuevos = [t0 + (t1 - t0) * u for u in nudos_uniformes(max(grado + 1, len(polos) - (p0 - grado)), grado)]
        n = len(nuevos) - grado - 1
        ts = [t0 + (t1 - t0) * i / (20 * n) for i in range(20 * n + 1)]
        A = np.zeros((len(ts), n))
        for fila, t in enumerate(ts):
            k = _tramo(nuevos, grado, n - 1, t)
            A[fila, k - grado:k + 1] = _funciones_base(nuevos, grado, t, k)
        B = np.array([evaluar_primitiva(prim, t)[0] for t in ts])
        ini, fin = np.array(B[0]), np.array(B[-1])
        B = B - np.outer(A[:, 0], ini) - np.outer(A[:, -1], fin)
        medio = np.linalg.lstsq(A[:, 1:-1], B, rcond=None)[0]
        coords = [tuple(ini)] + [tuple(r) for r in medio] + [tuple(fin)]
        self._polos_propios(c)
        viejos = list(c.pts)
        ids = viejos[:min(n, len(viejos)) - 1]
        ids += [self.agregar_punto(0.0, 0.0) for _ in range(n - 1 - len(ids))] + [viejos[-1]]
        for pid, (x, y) in zip(ids, coords, strict=True):
            self.puntos[pid].x, self.puntos[pid].y = float(x), float(y)
        c.pts, c.grado, c.nudos, c.pesos = ids, grado, nuevos, None
        self._depurar([v for v in viejos if v not in ids])
