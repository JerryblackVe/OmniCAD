"""Boceto 2D: transformar."""
import math
import copy

import numpy as np

from .boceto_entidades import (
    Arco, ArcoElipse, Circulo, distancia_punto_recta, Elipse, ErrorBoceto,
    _invertir_curvatura, Linea, _numero, Spline, Texto, _tras_girar,
)
from .boceto_geometria import _rot, dominio
from .boceto_primitivas import razon_caja


class _Transformar:
    def pegar_de(self, origen, ids, dx=0.0, dy=0.0):
        """Pegar elementos de OTRO boceto (Fusion: Copiar y Pegar entre bocetos): copia las curvas y los puntos
        `ids` de `origen`, corridos (dx, dy), con las restricciones y cotas que quedan enteras dentro de la selección.
        Lo pegado es geometría normal (la proyectada deja de ser fija). Devuelve los ids de las curvas y puntos nuevos."""
        ids = [i for i in ids if i > 0 and (i in origen.curvas or i in origen.puntos)]
        if not ids:
            raise ErrorBoceto("Seleccioná la geometría a copiar.")
        mapa, mapa_c = self._copiar(ids, lambda q: (q[0] + dx, q[1] + dy), origen=origen)
        return list(mapa_c.values()) + [q for p, q in mapa.items() if p in ids]

    def _datos_copiados(self, datos, regrupo):
        """Datos de la copia de una restricción. BOC-84: la copia de una estrella es otro grupo (el ícono es uno por grupo):
        si no, comparte el de la original y se queda sin los suyos. `regrupo` = {grupo viejo: grupo nuevo} de esta copia."""
        datos = copy.deepcopy(datos)
        g = datos.get("grupo")
        if g is not None:
            datos["grupo"] = regrupo.setdefault(g, f"{str(g).rstrip('0123456789')}{self._nuevo_id()}")
        return datos

    def _ligar_cotas_copiadas(self, origen, copias):
        """La copia de una cota que sigue a otra copiada («d1» o `igual_a`: el par de un chaflán) sigue a la copia
        de su par, no al original; el documento la liga al nombrarla (B-236). `copias`: id en `origen` → id nuevo."""
        por_nombre = {origen.cotas[k].nombre: k for k in copias if origen.cotas[k].nombre}
        for k, nueva in copias.items():
            par = por_nombre.get(origen.cotas[k].expresion.strip(), origen.cotas[k].datos.get("igual_a"))
            if par in copias:
                self.cotas[nueva].datos["igual_a"] = copias[par]

    # ------------------------------------------------------------ MODIFICAR: escala, mover/copiar
    def _transformar_puntos(self, pids, f):
        for p in pids:
            q = self.puntos[p]
            q.x, q.y = f((q.x, q.y))

    def _copiar(self, ids, f, restricciones=True, angulo=0.0, compartidos=(), origen=None, ligar=False):
        """Copia curvas y puntos sueltos de `origen` (este boceto por defecto) aplicando `f` a las coordenadas (los
        `compartidos` no se duplican). El texto en curva sigue a la copia de su curva; si la curva no se copia, queda
        recto. Devuelve (mapa de puntos nuevos, mapa de curvas)."""
        origen = origen or self
        ids = origen._con_manijas(ids)
        pts = origen.puntos_de(ids)
        if restricciones:                       # el vértice virtual de un chaflán viaja con sus cotas (B-236)
            pts = origen._con_vertices_virtuales(ids, pts)
        mapa = {p: self.agregar_punto(*f(origen.coords(p))) for p in pts if p not in compartidos}
        mapa_c = {}
        for i in ids:
            if i in origen.curvas:
                c = origen.curvas[i].remapear(mapa, self._nuevo_id())
                c.proyectada = False
                if isinstance(c, Texto):
                    c.angulo += angulo
                    c.parametro_texto = c.parametro_altura = None
                self.curvas[c.id] = c
                mapa_c[i] = c.id
                if ligar:
                    self._ligar_caja(origen.curvas[i], c)
                elif isinstance(c, Spline) and origen.curvas[i].caja_de:     # B-2047: copia suelta de una gemela
                    q = [origen.coords(p) for p in origen.curvas[i].pts]
                    self._estirar_manijas(c, razon_caja(origen.curvas[i], q, origen.coords))
        for i in mapa_c.values():               # H36
            if isinstance(self.curvas[i], Texto):
                self.curvas[i].camino = mapa_c.get(self.curvas[i].camino)
        if restricciones:
            todo = {**mapa, **mapa_c}
            regrupo = {}
            for r in list(origen.restricciones.values()):
                if r.tipo not in ("fijo", "patron", "desfase") and set(r.entidades) <= set(todo) and (
                        girada := _tras_girar(r.tipo, r.datos, angulo)):
                    self.agregar_restriccion(girada[0], [todo[e] for e in r.entidades],
                                             self._datos_copiados(girada[1], regrupo))
            copias = {}
            for k in list(origen.cotas.values()):
                if set(k.entidades) <= set(todo) and (girada := _tras_girar(k.tipo, k.datos, angulo)):
                    copias[k.id] = self.agregar_cota(girada[0], [todo[e] for e in k.entidades], k.expresion,
                                                     copy.deepcopy(girada[1]), k.referencia)
            self._ligar_cotas_copiadas(origen, copias)
        return mapa, mapa_c

    def comprobar_mover(self, ids):
        """ErrorBoceto si `transformar` (sin copiar) no puede mover lo elegido: lo de adentro es fijo o proyectado.
        Es la misma comprobación de `transformar`; el panel la usa para avisar antes de aceptar sin copiar el boceto."""
        fijos = self.puntos_fijos(origen=False)
        if any(self.objetos[i]["bloqueado"] for i in ids if i in self.objetos):
            raise ErrorBoceto("Desbloqueá el objeto antes de moverlo.")
        self.exigir_desbloqueadas(ids, "moverla")
        if any(p in fijos for p in self.puntos_de(ids)):
            raise ErrorBoceto("Hay geometría fija: no se puede mover.")

    def transformar(self, ids, dx=0.0, dy=0.0, angulo=0.0, centro=(0.0, 0.0), copiar=False):
        """Mover/copiar (M): traslada (dx, dy) y gira `angulo` grados alrededor de `centro`. Con `copiar`
        duplica la geometría con sus restricciones internas. Devuelve los ids resultantes."""
        from . import objetos
        ids = objetos.normalizar_seleccion(self, ids)
        objetos_ids = [i for i in ids if i in self.objetos]
        medidas = [] if copiar else self._medidas_orientadas()
        if objetos_ids:
            if copiar:
                objetos_ids = objetos.duplicar(self, objetos_ids, 0, 0)
            objetos.transformar(self, objetos_ids, objetos.afin(dx, dy, angulo, pivote=centro), seguir_patrones=False)
            ids = [i for i in ids if i not in self.objetos]
        a = math.radians(angulo)

        def f(q):
            x, y = _rot(q[0] - centro[0], q[1] - centro[1], a)
            return x + centro[0] + dx, y + centro[1] + dy
        if copiar:
            mapa, mapa_c = self._copiar(ids, f, True, angulo)
            return objetos_ids + list(mapa_c.values()) + [mapa[i] for i in ids if i in mapa]
        self.comprobar_mover(ids)
        pts = self._con_vertices_virtuales(ids, self.puntos_de(ids))
        pts += self._patrones_siguen(ids, objetos_ids, pts, f)
        for k in [k for k, r in self.restricciones.items()     # B-538: el anclaje al origen se suelta al moverlo
                  if r.tipo == "fijo" and r.datos.get("origen") and set(r.entidades) <= set(pts)
                  and math.dist(f(self.coords(r.entidades[0])), self.coords(r.entidades[0])) > 1e-9]:   # B-1684: si se mueve
            del self.restricciones[k]
        self._transformar_puntos(pts, f)
        for i in ids:
            if isinstance(self.curvas.get(i), Texto):
                self.curvas[i].angulo += angulo
        afectados = set(ids) | set(pts)
        for tabla in (self.restricciones, self.cotas):      # horizontales y verticales: se cruzan, o ya no valen
            for k, r in list(tabla.items()):
                if set(r.entidades) <= afectados:
                    if girada := _tras_girar(r.tipo, r.datos, angulo):
                        r.tipo, r.datos = girada
                    else:
                        del tabla[k]
        # B-2187: contra algo que no se movió (el origen) la cota conserva su valor, del lado en que quedó la figura
        externas = [(k, v) for k, v in medidas if not set(k.entidades) <= afectados]
        if not angulo % 360:     # al trasladar, si en un eje unas cruzan y otras no, voltear estiraba la figura
            quedan = {k.tipo for k, v in externas
                      if not k.referencia and abs(self._medido(k) - v) > 1e-9 and v * self._medido(k) > 0}
            externas = [(k, v) for k, v in externas if k.tipo not in quedan]
        self._voltear_invertidas(externas)
        return objetos_ids + list(ids)

    def _medido(self, k):
        """Lo que mide una cota horizontal o vertical, con signo."""
        a, b = self._extremos_cota(k.entidades)
        eje = 0 if k.tipo == "distancia_h" else 1
        return b[eje] - a[eje]

    def _medidas_orientadas(self):
        return [(k, self._medido(k)) for k in self.cotas.values() if k.tipo in ("distancia_h", "distancia_v")]

    def _voltear_invertidas(self, medidas):
        """La cota que ahora mide al revés cambia su signo: si no, el solver devolvía la figura a su lugar."""
        for k, antes in medidas:
            if antes * self._medido(k) < 0:
                k.datos = {**k.datos, "signo": -k.datos.get("signo", 1.0)}

    # ------------------------------------------------------------ limpiar geometría importada
    def _referencias(self, sueltas=()):
        """Ids usados por alguna restricción o cota (eso no se toca al limpiar). `sueltas`: ids que no atan."""
        return {e for t in (self.restricciones, self.cotas) for k, v in t.items() if k not in sueltas
                for e in v.entidades}

    def _usos_de_puntos(self):
        usos = {}
        for c in self.curvas.values():
            for p in c.puntos():
                usos.setdefault(p, []).append(c.id)
        return usos

    def _reapuntar(self, mapa):
        """Lo que cite un id de `mapa` (viejo → nuevo) pasa a citar el nuevo: curvas, restricciones y cotas."""
        for c in self.curvas.values():
            for a in c.PUNTOS:
                setattr(c, a, mapa.get(getattr(c, a), getattr(c, a)))
            if isinstance(c, Spline):
                c.pts = [mapa.get(p, p) for p in c.pts]
                c.manijas = [[mapa.get(p, p) for p in m[:2]] + m[2:] for m in c.manijas]
                c.caja_de = [mapa.get(p, p) for p in c.caja_de]
            if isinstance(c, Texto) and c.marco:
                c.marco = [mapa.get(p, p) for p in c.marco]
        for t in (self.restricciones, self.cotas):
            for v in t.values():
                v.entidades = [mapa.get(e, e) for e in v.entidades]

    def _fusionar_punto(self, queda, sale):
        """Todo lo que usaba el punto `sale` pasa a usar `queda`; `sale` se borra."""
        self._reapuntar({sale: queda})
        self.puntos.pop(sale, None)

    def _formas_curva(self, c):
        """Las formas de `c` para buscar repetidas: (lo que tiene que ser igual, los puntos que se comparan por distancia).
        Una línea o una spline sin manijas trae dos, al derecho y al revés. Vacío: no se busca."""
        q = self.coords
        if isinstance(c, Linea):
            return [("linea", (q(c.p1), q(c.p2))), ("linea", (q(c.p2), q(c.p1)))]
        if isinstance(c, Circulo):      # el radio va como un punto más: se compara con la misma tolerancia
            return [("circulo", (q(c.centro), (c.radio, 0.0)))]
        if isinstance(c, Arco):
            return [("arco", (q(c.centro), q(c.inicio), q(c.fin)))]
        if isinstance(c, Spline):    # H99: los mismos puntos no alcanzan: pesos, nudos, cierre y manijas dan otra curva
            pts = tuple(q(p) for p in c.pts)
            w = c.pesos or [1.0] * len(pts)
            u = [(k - c.nudos[0]) / (c.nudos[-1] - c.nudos[0]) for k in c.nudos or ()]
            manijas = sorted((c.pts.index(a), q(punta), None if k is None else round(k, 9))
                             for a, punta, k in c.manijas if a in c.pts)
            resto = tuple((i, k) for i, _punta, k in manijas)
            # shortcut: con manijas no se busca la repetida invertida (su signo cambia con el recorrido)
            return [(("spline", c.modo, c.grado, c.cerrada, resto, tuple(round(v / w[::s][0], 9) for v in w[::s]),
                      tuple(round(v if s > 0 else 1 - v, 9) for v in u[::s])),
                     pts[::s] + tuple(punta for _i, punta, _k in manijas)) for s in ((1,) if manijas else (1, -1))]
        return []

    def limpiar(self, tolerancia=0.01, duplicados=True, huecos=True, colineales=True, solo=None):
        """Limpieza de geometría importada (SVG, DXF, imagen vectorizada), sin tocar lo que tiene restricciones o
        cotas (la Horizontal o Vertical de una línea sola no cuenta: la hereda la que queda): borra curvas
        repetidas, une extremos sueltos que quedaron a menos de `tolerancia` mm (cierra huecos para que los contornos
        formen perfiles) y junta líneas seguidas que están alineadas en una sola.
        Cada tipo (normal, construcción, línea central) se limpia solo consigo mismo.
        `solo`: las repetidas se buscan únicamente entre esas curvas.
        Devuelve {"duplicadas": n, "huecos": n, "colineales": n}."""
        if not tolerancia > 0:
            raise ErrorBoceto("La tolerancia tiene que ser positiva.")
        propias = {}    # línea → sus Horizontal/Vertical (las pone el dibujo): no la atan a nada (P-589)
        for r in self.restricciones.values():
            if r.tipo in ("horizontal", "vertical") and len(r.entidades) == 1 and r.entidades[0] in self.curvas:
                propias.setdefault(r.entidades[0], []).append(r)
        refs = self._referencias({r.id for rs in propias.values() for r in rs})

        def heredar(queda, sale):       # si la que queda no tenía H/V, se lleva la de la que se va
            if queda not in propias and sale in propias:
                propias[queda] = propias[sale]
                for r in propias[queda]:
                    r.entidades = [queda]
        salida = {"duplicadas": 0, "huecos": 0, "colineales": 0}
        estilo = lambda c: (c.construccion, c.eje)  # noqa: E731    una guía nunca reemplaza ni se funde con lo normal
        absorbidos = {}     # H20: línea → puntos originales que reemplaza; el desvío no se acumula de unión en unión
        if duplicados:
            usos = self._usos_de_puntos()

            def atada(k):       # algo propio: cota o restricción en la curva, o en una punta que es solo suya
                return k in refs or any(p in refs and len(usos[p]) == 1 for p in self.curvas[k].puntos())
            vistas = {}     # (estilo, celda del centro) → [(forma, curva)]: las que quedan
            # B-2228: las repetidas simples se borran juntas al final; de a una, `eliminar` recorre todo cada vez
            sobran, manijas = [], [{m[0], m[1]} for s in self.curvas.values() if isinstance(s, Spline) for m in s.manijas]
            # las atadas van primero: no se borran ni cambian, pero sirven como la que queda
            for cid in sorted((k for k in self.curvas if solo is None or k in solo), key=lambda k: not atada(k)):
                c = self.curvas[cid]
                formas = [] if c.proyectada else self._formas_curva(c)
                if not formas:
                    continue
                # B-1682: se compara por distancia; la celda solo junta candidatas (por eso se miran también las vecinas)
                x, y = (math.floor(sum(v) / len(v) / tolerancia) for v in zip(*formas[0][1], strict=True))
                igual = next((otra for i in (x - 1, x, x + 1) for j in (y - 1, y, y + 1)
                              for (que, pts), otra in vistas.get((estilo(c), i, j), ())
                              if any(que == mio and all(math.dist(a, b) <= tolerancia for a, b in zip(pts, mios, strict=True))
                                     for mio, mios in formas)), None)
                if igual is not None and not atada(cid):
                    if not atada(igual):
                        heredar(igual, cid)
                    if isinstance(c, (Spline, Texto)) or (isinstance(c, Linea) and {c.p1, c.p2} in manijas):
                        self.eliminar(cid)                      # arrastran manijas, gemelas o el marco
                    else:
                        sobran.append(cid)
                    salida["duplicadas"] += 1
                else:
                    vistas.setdefault((estilo(c), x, y), []).append((formas[0], cid))
            if sobran:
                self.exigir_desbloqueadas(sobran, "borrarla")
                sueltos = {p for k in sobran for p in self.curvas.pop(k).puntos()}
                for p in sueltos - {p for k in self.curvas.values() for p in k.puntos()}:
                    self.puntos.pop(p, None)
                self._quitar_huerfanas()
        if huecos:
            todos = self._usos_de_puntos()
            usos = {}       # (punto, estilo) → curvas: la punta de una línea es suelta aunque una guía también llegue ahí
            for p, cs in todos.items():
                for k in cs:
                    usos.setdefault((p, estilo(self.curvas[k])), []).append(k)
            sueltos = [(p, e) for (p, e), cs in usos.items() if len(cs) == 1 and p not in refs
                       and self.curvas[cs[0]].extremos() and p in self.curvas[cs[0]].extremos()
                       and not self.puntos[p].proyectado]
            sueltos.sort(key=lambda s: s[1])          # lo normal primero: una guía no le gana la punta
            hechos = set()
            for i, (a, e) in enumerate(sueltos):
                if a in hechos:
                    continue
                qa = self.coords(a)
                for b, otro in sueltos[i + 1:]:
                    if b in hechos or otro != e or math.dist(qa, self.coords(b)) > tolerancia:
                        continue
                    if set(todos[a]) & set(todos[b]):     # una misma curva (guía o no) quedaría de largo cero
                        continue
                    for k in todos[b]:
                        absorbidos.setdefault(k, []).append(self.coords(b))
                    self._fusionar_punto(a, b)
                    hechos.update((a, b))
                    salida["huecos"] += 1
                    break
        if colineales:
            cambio = True
            while cambio:
                cambio = False
                usos = self._usos_de_puntos()
                for p, cs in usos.items():
                    if len(cs) != 2 or p in refs or self.puntos[p].proyectado:
                        continue
                    l1, l2 = (self.curvas.get(k) for k in cs)
                    if not (isinstance(l1, Linea) and isinstance(l2, Linea)) or estilo(l1) != estilo(l2) \
                            or l1.id in refs or l2.id in refs:
                        continue
                    a = l1.p1 if l1.p2 == p else l1.p2
                    b = l2.p1 if l2.p2 == p else l2.p2
                    if a == b or abs(distancia_punto_recta(self.coords(p), self.coords(a), self.coords(b))) > tolerancia:
                        continue
                    qa, qb, qp = self.coords(a), self.coords(b), self.coords(p)
                    if (qp[0] - qa[0]) * (qb[0] - qp[0]) + (qp[1] - qa[1]) * (qb[1] - qp[1]) <= 0:
                        continue                       # vuelve para atrás: no es una sola recta
                    ejes = {1 if r.tipo == "horizontal" else 0 for k in (l1.id, l2.id) for r in propias.get(k, [])}
                    if any(abs(qa[i] - qb[i]) > tolerancia for i in ejes):
                        continue                       # la H/V de un tramo no vale para la línea entera
                    viejos = np.concatenate([np.reshape(absorbidos.get(k, []), (-1, 2)) for k in (l1.id, l2.id)] + [[qp]])
                    dx, dy = qb[0] - qa[0], qb[1] - qa[1]
                    if np.any(np.abs(dx * (viejos[:, 1] - qa[1]) - dy * (viejos[:, 0] - qa[0]))
                              > tolerancia * math.hypot(dx, dy)):
                        continue
                    if l1.p1 == p:
                        l1.p1 = b
                    else:
                        l1.p2 = b
                    heredar(l1.id, l2.id)
                    self.curvas.pop(l2.id)
                    self.puntos.pop(p, None)
                    absorbidos[l1.id] = viejos
                    salida["colineales"] += 1
                    cambio = True
                    break
        self._quitar_huerfanas()
        return salida

    def reflejar(self, ids, centro, horizontal=True):
        """Espejo en el lugar (sin copia) respecto de la recta vertical (horizontal=True) u horizontal que pasa
        por `centro`. Los arcos invierten su sentido para seguir siendo antihorarios. Los textos rectos no se
        pueden espejar así (sus letras no se reflejan): se dejan como están y se devuelven aparte.
        Devuelve (ids espejados, ids de textos que no se espejaron)."""
        from . import objetos
        ids = objetos.normalizar_seleccion(self, ids)
        objetos_ids = [i for i in ids if i in self.objetos]

        medidas = self._medidas_orientadas()
        if objetos_ids:
            objetos.transformar(self, objetos_ids, objetos.afin(sx=-1 if horizontal else 1,
                                                              sy=1 if horizontal else -1, pivote=centro),
                                seguir_patrones=False)
            ids = [i for i in ids if i not in self.objetos]
        cx, cy = centro
        textos = [i for i in ids if isinstance(self.curvas.get(i), Texto) and self.curvas[i].camino is None]
        ids = [i for i in ids if i not in textos]
        self.exigir_desbloqueadas(ids, "espejarla")
        pts = self.puntos_de(ids)
        if any(p in self.puntos_fijos() for p in pts):
            raise ErrorBoceto("Hay geometría fija: no se puede espejar.")

        def f(q):
            return (2 * cx - q[0], q[1]) if horizontal else (q[0], 2 * cy - q[1])
        pts += self._patrones_siguen(ids, objetos_ids, pts, f)
        self._transformar_puntos(pts, f)
        # H35: el lado de un desfase es «izquierda o derecha» del recorrido de la madre: en una spline espejada se cruza
        # (en una elipse o un arco no: se sigue recorriendo en el mismo sentido).
        for k in (*self.restricciones.values(), *self.cotas.values()):
            if (k.tipo == "desfase" and k.datos.get("lado") and k.entidades[0] in ids
                    and isinstance(self.curvas.get(k.entidades[0]), Spline)):
                k.datos["lado"] = -k.datos["lado"]
        self._voltear_invertidas(medidas)     # se espejó una punta o las dos (B-1684)
        for i in ids:
            c = self.curvas.get(i)
            if isinstance(c, (Arco, ArcoElipse)):
                c.inicio, c.fin = c.fin, c.inicio
            elif isinstance(c, Spline):
                _invertir_curvatura(c)
            elif isinstance(c, Texto):                   # texto en curva: sigue a su curva, del otro lado
                c.camino_lado = "der" if c.camino_lado == "izq" else "izq"
                c.camino_pos = 1.0 - c.camino_pos
        for k in self.restricciones.values():   # B-1681: el t guardado sobre una elipse se cuenta al revés al espejarla
            if (k.tipo == "desfase" and k.datos.get("parametros") and k.entidades[0] in ids
                    and isinstance(self.curvas.get(k.entidades[0]), (Elipse, ArcoElipse))):
                fin = dominio(self.primitivas(k.entidades[0])[0])[1]          # ya con inicio y fin cruzados
                k.datos["parametros"] = {p: fin - t for p, t in k.datos["parametros"].items()}
        return objetos_ids + list(ids), textos

    def comprobar_escalar(self, ids, base):
        """ErrorBoceto si `escalar` no puede mover lo elegido desde `base`: un punto fijo solo vale como base."""
        fijos = self.puntos_fijos(origen=False)
        if any(self.objetos[i]["bloqueado"] for i in ids if i in self.objetos):
            raise ErrorBoceto("Desbloqueá el objeto antes de escalarlo.")
        self.exigir_desbloqueadas(ids, "escalarla")
        if any(p in fijos and math.dist(self.coords(p), base) > 1e-9 for p in self.puntos_de(ids)):
            raise ErrorBoceto("Geometría fija fuera de base: no se escala.")

    def escalar(self, ids, base, factor):
        """Escala del boceto (SKT-SCALE): agranda o achica la geometría desde el punto base; las cotas
        de longitud de esa geometría se multiplican por el factor. Un punto fijo puede ser la base."""
        if factor <= 0:
            raise ErrorBoceto("El factor de escala debe ser positivo.")
        from . import objetos
        ids = objetos.normalizar_seleccion(self, ids)
        objetos_ids = [i for i in ids if i in self.objetos]
        if objetos_ids:
            objetos.transformar(self, objetos_ids, objetos.afin(sx=factor, sy=factor, pivote=base), seguir_patrones=False)
            ids = [i for i in ids if i not in self.objetos]
        self.comprobar_escalar(ids, base)
        pts = self._con_vertices_virtuales(ids, self.puntos_de(ids))

        def f(q):
            return base[0] + factor * (q[0] - base[0]), base[1] + factor * (q[1] - base[1])
        pts += self._patrones_siguen(ids, objetos_ids, pts, f)
        for k in [k for k, r in self.restricciones.items()     # B-512: el anclaje al origen se suelta si el punto se mueve
                  if r.tipo == "fijo" and r.datos.get("origen") and set(r.entidades) <= set(pts)
                  and math.dist(self.coords(r.entidades[0]), base) > 1e-9]:
            del self.restricciones[k]
        self._transformar_puntos(pts, f)
        afectados = set(pts) | set(ids)
        for i in ids:
            c = self.curvas.get(i)
            if isinstance(c, Circulo):
                c.radio *= factor
            elif isinstance(c, (Elipse, ArcoElipse)):
                c.radio_menor *= factor
            elif isinstance(c, Spline):          # la curvatura es 1/mm: crece el tamaño, baja la curvatura
                c.manijas = [[a, b, None if k is None else k / factor] for a, b, k in c.manijas]
            elif isinstance(c, Texto):
                c.altura *= factor
                if c.parametro_altura and c.altura_expr == c.parametro_altura:
                    c.altura_expr = _numero(c.altura) + " mm"  # la API actualiza Text_height; sin autorreferencia
                elif c.altura_expr:                # si no, el recálculo vuelve a la altura de antes
                    try:
                        c.altura_expr = _numero(float(c.altura_expr.replace(",", ".")) * factor)
                    except ValueError:
                        c.altura_expr = f"({c.altura_expr}) * {_numero(factor)}"
                c.espaciado *= factor
                c.ancho_caja *= factor
                c.camino_desfase *= factor
                c.desfase_base *= factor
                c.grosor_decoracion *= factor
                c.ajustes_kerning = [[i, x * factor] for i, x in c.ajustes_kerning]
        escaladas = {kid for kid, k in self.cotas.items() if k.tipo != "angulo" and set(k.entidades) <= afectados}
        nombres = {self.cotas[kid].nombre for kid in escaladas} - {None}
        for kid in escaladas:
            k = self.cotas[kid]
            for clave in ("desfase", "texto"):          # la ubicación de la cota crece con la figura
                if clave in k.datos:
                    k.datos[clave] *= factor
            # Una cota que copia a otra que también se escala («d1» o `igual_a`, el chaflán de distancias iguales)
            # ya crece con ella: multiplicarla otra vez la duplicaba.
            if k.datos.get("igual_a") in escaladas or k.expresion.strip() in nombres:
                continue
            try:
                k.expresion = _numero(float(k.expresion.replace(",", ".")) * factor)
            except ValueError:
                k.expresion = f"({k.expresion}) * {_numero(factor)}"
        return objetos_ids + list(ids)
