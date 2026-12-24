"""Boceto 2D: splines."""
import math

import numpy as np

from .boceto_entidades import ErrorBoceto, Linea, Spline
from .boceto_geometria import (
    dominio, escala_manija, evaluar_primitiva, _funciones_base, _insertar_nudo, mas_cercano, nudos_uniformes,
    parametros_cuerda, _rot, _tramo,
)
from .boceto_primitivas import caja_de_gemela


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
            largo = math.hypot(*d) / escala_manija(Q, c.pts.index(pid), (math.cos(a), math.sin(a)), c.grado,
                                                   caja_de_gemela(c, Q, self.coords))
        return a, largo

    # ---- H19 / B-2005: una spline, su espejada y sus copias llevan las mismas manijas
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

    def _transformacion(self, r, directo=True):
        """punto → su espejo (Simetría) o su lugar en la copia (Patrón; con `directo` False, de la copia al original)."""
        if r.tipo == "simetrica":
            return lambda q: self._reflejo(q, r.entidades[2])
        d, s = r.datos, 1 if directo else -1
        centro = self.coords(r.entidades[2]) if len(r.entidades) == 3 else d.get("centro")
        if centro is None:
            return lambda q: (q[0] + s * d.get("dx", 0.0), q[1] + s * d.get("dy", 0.0))

        def girado(q):
            x, y = _rot(q[0] - centro[0], q[1] - centro[1], s * d.get("angulo", 0.0))
            return centro[0] + x, centro[1] + y
        return girado

    def _lazos_puntos(self):
        """{punto: {lazo: (imagen, restricción, del original a la copia)}}: la Simetría de puntos y el Patrón."""
        lazos = {}
        for r in self.restricciones.values():
            if r.tipo == "simetrica" and r.entidades[0] in self.puntos:
                a, b, eje = r.entidades
                lazos.setdefault(a, {})["simetrica", eje] = (b, r, True)
                lazos.setdefault(b, {})["simetrica", eje] = (a, r, True)
            elif r.tipo == "patron":
                p, q = r.entidades[:2]
                lazos.setdefault(p, {})["patron", str(r.datos)] = (q, r, True)
                lazos.setdefault(q, {})["original", str(r.datos)] = (p, r, False)
        return lazos

    def _gemelas(self, sid, pid, lazos):
        """[(spline, punto, vínculo)]: las que llevan en `punto` el espejo o la copia de `pid` de `sid`, por Simetría
        entre las dos splines o porque Simetría o Patrón atan cada punto de ajuste de una con uno de la otra (uno
        compartido, sobre el eje, es su propia imagen). `vínculo`: (transformación, si espeja, si va al revés,
        (restricción, sentido) con la que se atan las puntas, o None si las ata el solver)."""
        salida = {}
        for r in self.restricciones.values():
            if r.tipo != "simetrica" or sid not in r.entidades[:2]:
                continue
            a, b, eje = r.entidades
            if not all(isinstance(self.curvas.get(k), Spline) for k in (a, b)):
                continue
            pares, al_reves = self.pares_spline(a, b, eje)
            if sid == b:
                pares, b = [(q, p) for p, q in pares], a
            salida.update({(b, q): (self._transformacion(r), True, al_reves, None) for p, q in pares if p == pid})
        pts = self.curvas[sid].pts
        for lazo in dict.fromkeys(k for p in pts for k in lazos.get(p, ())):
            imagen = [lazos.get(p, {}).get(lazo, (p,))[0] for p in pts]
            r, directo = next(lazos[p][lazo][1:] for p in pts if lazo in lazos.get(p, {}))
            f = self._transformacion(r, directo)
            if any(p == q and math.dist(f(self.coords(p)), self.coords(p)) > 1e-6 for p, q in zip(pts, imagen, strict=True)):
                continue
            for c in self.curvas.values():
                if c.id != sid and isinstance(c, Spline) and imagen in (c.pts, c.pts[::-1]):
                    vinculo = (f, r.tipo == "simetrica", imagen != c.pts, (r, directo))
                    salida.setdefault((c.id, imagen[pts.index(pid)]), vinculo)
        return [(otra, q, vinculo) for (otra, q), vinculo in salida.items()]

    def _familia(self, sid, pid, exigir=True):
        """[(spline, punto, otra, su punto, vínculo)]: el camino desde la manija de `pid` a cada espejada y copia.
        Con `exigir`, si alguna no puede llevarla, ErrorBoceto antes de tocar nada."""
        cola, vistas, pasos, lazos = [(sid, pid)], {(sid, pid)}, [], self._lazos_puntos()
        for s, p in cola:                       # crece mientras se recorre
            for otra, q, vinculo in self._gemelas(s, p, lazos):
                if (otra, q) in vistas:
                    continue
                if exigir:
                    self._exigir_admiten_manija([otra])
                    if vinculo[2] and vinculo[3]:
                        raise ErrorBoceto("Manijas: splines en sentidos opuestos.")
                cola.append((otra, q))
                vistas.add((otra, q))
                pasos.append((s, p, otra, q, vinculo))
        return pasos

    def _exigir_admiten_manija(self, splines):
        """Antes de tocar nada: las que van a recibir la manija espejada tienen que poder llevarla."""
        if any(self.curvas[k].modo != "ajuste" or self.curvas[k].cerrada for k in splines):
            raise ErrorBoceto("Manijas: solo en splines de ajuste abiertas.")

    def _manija_espejada(self, sid, pid, vinculo):
        """(ángulo en grados, largo, curvatura) que en la gemela espeja o copia la manija de `pid` de `sid`."""
        m = self._manija(self.curvas[sid], pid)
        f, espeja, al_reves, _atadura = vinculo
        (ox, oy), (rx, ry) = f(self.coords(pid)), f(self.coords(m[1]))
        dx, dy = rx - ox, ry - oy
        if al_reves:                # recorrida al revés, la tangente apunta al otro lado y el giro no cambia de signo
            dx, dy = -dx, -dy
        k = None if m[2] is None else (-m[2] if espeja != al_reves else m[2])
        return math.degrees(math.atan2(dy, dx)), math.hypot(dx, dy), k

    def _poner_manija(self, c, pid, angulo, largo, curvatura):
        """Punta y línea de construcción de una manija (`angulo` en radianes). Devuelve el id de la línea."""
        fx, fy = self.coords(pid)
        punta = self.agregar_punto(fx + largo * math.cos(angulo), fy + largo * math.sin(angulo))
        c.manijas.append([pid, punta, None if curvatura is None else float(curvatura)])
        return self.agregar_linea(pid, punta, construccion=True)

    def _ligar_familia(self, pasos):
        """B-2047: la spline, su espejada y sus copias miden la misma caja, la de la más vieja (la que no se deforma)."""
        familia = {s for paso in pasos for s in (paso[0], paso[2])}
        if not familia:
            return
        vieja = self.curvas[min(familia)]
        raiz = list(vieja.caja_de or vieja.pts)
        for k in familia:
            self.curvas[k].caja_de = [] if raiz == self.curvas[k].pts else list(raiz)

    def _llevar_a_familia(self, pasos):
        """Pone en cada gemela de `_familia` la manija que corresponde (la activa si falta) y ata las puntas."""
        atadas = {(r.tipo, frozenset(r.entidades)) for r in self.restricciones.values()}
        self._ligar_familia(pasos)
        for sid, pid, otra, q, vinculo in pasos:
            angulo, largo, k = self._manija_espejada(sid, pid, vinculo)
            angulo = math.radians(angulo)
            gemela = next((g for g in self.curvas[otra].manijas if g[0] == q), None)
            if gemela is not None and gemela[1] == self._manija(self.curvas[sid], pid)[1]:
                self.curvas[otra].manijas.remove(gemela)    # punta compartida de un archivo anterior: cada una la suya
                gemela = None
            if gemela is None:
                self._poner_manija(self.curvas[otra], q, angulo, largo, k)
            else:
                punta, (fx, fy) = self.puntos[gemela[1]], self.coords(q)
                punta.x, punta.y = fx + largo * math.cos(angulo), fy + largo * math.sin(angulo)
                gemela[2] = k
            if vinculo[3] is not None:
                self._atar_puntas(sid, pid, otra, q, *vinculo[3], atadas)

    def _atar_puntas(self, sid, pid, otra, q, r, directo, atadas):
        """La misma Simetría o Patrón que ata los puntos ata las puntas: arrastrar una mueve la otra."""
        puntas = [self._manija(self.curvas[sid], pid)[1], self._manija(self.curvas[otra], q)[1]]
        if not directo:
            puntas.reverse()                    # el patrón va del original a la copia
        entidades = puntas + r.entidades[2:]
        if (r.tipo, frozenset(entidades)) in atadas:
            return
        self.agregar_restriccion(r.tipo, entidades, dict(r.datos))
        if r.tipo == "patron":                  # la punta es de la copia: editar o mover el patrón la lleva
            copia = otra if directo else sid
            for lista in (l for reg in self.patrones for l in reg["copias"].values() if copia in l):
                lista += [i for i in (puntas[1], *self._lineas_auxiliares(self.curvas[copia])) if i not in lista]

    def igualar_manijas(self, a, b, eje):
        """Antes de poner Simetría entre dos splines: activa en cada una las manijas que solo tiene la otra."""
        pares, al_reves = self.pares_spline(a, b, eje)
        con_a, con_b = ({m[0] for m in self.curvas[k].manijas} for k in (a, b))
        faltan = [(a, p, b, q) for p, q in pares if p in con_a and q not in con_b]
        faltan += [(b, q, a, p) for p, q in pares if q in con_b and p not in con_a]
        self._exigir_admiten_manija(otra for _sid, _pid, otra, _q in faltan)
        vinculo = (lambda q: self._reflejo(q, eje), True, al_reves, None)
        if con_a or con_b:
            self._ligar_familia([(a, None, b, None)])      # B-2047: también si las dos ya tenían manija
        for sid, pid, otra, q in faltan:
            self.activar_manija(otra, q, *self._manija_espejada(sid, pid, vinculo))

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
        if largo is not None and not 1e-6 < largo < math.inf:
            raise ErrorBoceto("El largo de la manija tiene que ser positivo.")
        pasos = self._familia(sid, pid)
        self._ligar_familia(pasos)                  # antes del largo natural: se mide con la caja ya compartida
        a, largo = self._manija_natural(c, pid, angulo, largo)
        if not 1e-6 < largo < math.inf:
            raise ErrorBoceto("El largo de la manija tiene que ser positivo.")
        linea = self._poner_manija(c, pid, a, largo, curvatura)
        self._llevar_a_familia(pasos)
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
        pasos = self._familia(sid, pid)
        q = self.puntos[m[1]]
        q.x, q.y = fx + largo * math.cos(a), fy + largo * math.sin(a)
        if curvatura is not None:
            m[2] = float(curvatura)
        self._llevar_a_familia(pasos)           # si no, el solver promedia lo escrito con la otra

    def desactivar_manija(self, sid, pid):
        """Quita la manija del punto `pid` (su línea y su punta), y la de sus espejadas y copias: la tangente vuelve a
        la natural."""
        self._manija(self._spline(sid, "ajuste"), pid)
        for s, p in [(sid, pid)] + [paso[2:4] for paso in self._familia(sid, pid, exigir=False)]:
            c = self.curvas[s]
            m = next((m for m in c.manijas if m[0] == p), None)
            if m is None:
                continue
            c.manijas.remove(m)                 # antes que su línea: borrarla ya no vuelve a entrar acá
            for lid in [l.id for l in self.curvas.values() if isinstance(l, Linea) and {l.p1, l.p2} == {m[0], m[1]}]:
                self.eliminar(lid)
            if m[1] in self.puntos and not self._punto_en_uso(m[1]):
                self.eliminar(m[1])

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
            self._soltar_gemelas(c)                  # B-2047: con un punto más ya no son la misma figura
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
