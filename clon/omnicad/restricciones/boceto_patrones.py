"""Boceto 2D: patrones."""
import math
import re

import numpy as np

from .boceto_entidades import (
    Arco, ArcoElipse, Circulo, distancia_punto_recta, Elipse, ErrorBoceto, _invertir_curvatura, Linea,
    MAX_COPIAS_PATRON, MAX_PUNTOS_PATRON, MEDIDA_MINIMA, _numero, Restriccion, Spline, Texto,
)
from .boceto_geometria import _rot


def _matriz_de(f):
    """Matriz afín 3×3 de una transformación de copia `f` (giro o traslación del patrón)."""
    o = np.asarray(f((0.0, 0.0)), float)
    ex, ey = np.asarray(f((1.0, 0.0)), float) - o, np.asarray(f((0.0, 1.0)), float) - o
    return np.array([[ex[0], ey[0], o[0]], [ex[1], ey[1], o[1]], [0.0, 0.0, 1.0]])


_SIN_PARAMETROS = {"mm", "cm", "m", "in", "deg", "rad", "pi", "PI"}


def _ajustar_expresion(texto, valor, factor=1.0, signo=1, grados=0.0):
    """H3: la expresión de un patrón que se transformó. Sin parámetros queda con su número nuevo (`valor`); con
    parámetros se envuelve, como `escalar` con las cotas, así el parámetro sigue mandando."""
    if set(re.findall(r"[^\W\d]\w*", texto)) <= _SIN_PARAMETROS:
        return _numero(valor)
    salida = texto if signo > 0 else f"-({texto})"
    if factor != 1.0:
        salida = f"({salida}) * {_numero(factor)}"
    if abs(grados) > 1e-9:
        base = f"({texto})" if signo > 0 else salida
        salida = f"{base} {'+' if grados > 0 else '-'} {_numero(abs(grados))} deg"
    return salida


class _Patrones:
    # ------------------------------------------------------------ CREAR: simetría y patrones
    def simetria(self, ids, eje):
        """Simetría (SKT-CREATE-MIRROR): copia espejada respecto de la línea `eje`, con restricciones
        de simetría entre los puntos (los que están sobre el eje se comparten). Devuelve las curvas nuevas.
        Lo que ya es su propio reflejo (una línea sobre el eje, un círculo centrado en él) no se copia: la copia
        quedaría encimada. El eje puede estar entre los `ids`: se ignora. BOC-40: como en Fusion («line or axis»), el
        eje puede ser uno del origen (`EJE_X` o `EJE_Y`): se materializa como línea de construcción fija."""
        self.asegurar_referencias([eje])
        if self.tipo_de(eje) != "linea":
            raise ErrorBoceto("La línea de simetría tiene que ser una línea.")
        from . import objetos
        obj = [i for i in ids if i in self.objetos]
        if set(obj) - set(objetos.raices(self)):
            raise ErrorBoceto("Elegí el objeto vectorial entero.")
        de_objetos = set(objetos.curvas(self, obj))     # B-660: el objeto se refleja entero, no sus curvas ni puntos
        de_objetos |= set(self.puntos_de(de_objetos))
        ids = [i for i in ids if i != eje and i not in self.objetos and i not in de_objetos
               and not isinstance(self.curvas.get(i), Texto)]
        if not ids and not obj:
            raise ErrorBoceto("Seleccioná la geometría a reflejar.")
        a, b = self._extremos_linea(eje)
        if math.dist(a, b) < MEDIDA_MINIMA:
            raise ErrorBoceto("Línea de simetría: no puede tener largo 0.")

        def reflejo(q):
            dx, dy = b[0] - a[0], b[1] - a[1]
            t = ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / (dx * dx + dy * dy)
            fx, fy = a[0] + t * dx, a[1] + t * dy
            return 2 * fx - q[0], 2 * fy - q[1]

        def sobre(q):
            return abs(distancia_punto_recta(q, a, b)) < MEDIDA_MINIMA

        def encimada(i):
            """Su copia quedaría exactamente sobre ella."""
            c, P = self.curvas.get(i), self.coords
            if isinstance(c, Linea):
                return sobre(P(c.p1)) and sobre(P(c.p2))
            if isinstance(c, Circulo):
                return sobre(P(c.centro))
            if isinstance(c, Arco):          # centrado en el eje y con los extremos espejados entre sí
                return sobre(P(c.centro)) and math.dist(reflejo(P(c.inicio)), P(c.fin)) < MEDIDA_MINIMA
            if isinstance(c, (Elipse, ArcoElipse)):     # centrada en el eje y con su eje mayor paralelo o perpendicular a él
                (cx, cy), (mx, my) = P(c.centro), P(c.mayor)
                m, d = (mx - cx, my - cy), (b[0] - a[0], b[1] - a[1])
                alineada = min(abs(m[0] * d[1] - m[1] * d[0]), abs(m[0] * d[0] + m[1] * d[1]))
                return (sobre((cx, cy)) and alineada < 1e-9 * math.hypot(*m) * math.hypot(*d)
                        and (isinstance(c, Elipse) or math.dist(reflejo(P(c.inicio)), P(c.fin)) < MEDIDA_MINIMA))
            return False         # shortcut: una spline o una cónica que ya es simétrica se copia encima; si molesta, comparar la curva con su reflejo
        ids = [i for i in ids if not encimada(i)]
        if not ids and not obj:
            raise ErrorBoceto("Ya está sobre el eje: nada que reflejar.")
        ids = self._con_manijas(ids)
        puntas = {m[1] for i in ids if isinstance(self.curvas.get(i), Spline) for m in self.curvas[i].manijas}
        mapa = {}
        for p in self.puntos_de(ids):
            q = self.coords(p)
            if sobre(q) and p not in puntas:    # la punta de una manija nunca se comparte: cada curva mueve la suya
                mapa[p] = p
            else:
                mapa[p] = self.agregar_punto(*reflejo(q))
                self.agregar_restriccion("simetrica", [p, mapa[p], eje])
        nuevos = []
        for i in ids:
            if i not in self.curvas:
                continue
            c = self.curvas[i].remapear(mapa, self._nuevo_id())
            c.proyectada = False
            if isinstance(c, (Arco, ArcoElipse)):
                c.inicio, c.fin = c.fin, c.inicio
            elif isinstance(c, Spline):
                _invertir_curvatura(c)
                self._ligar_caja(self.curvas[i], c)
            self.curvas[c.id] = c
            nuevos.append(c.id)
            if isinstance(c, (Circulo, Elipse, ArcoElipse)):
                self.agregar_restriccion("igual", [i, c.id])
        if obj:
            # shortcut: la copia no sigue al original si este se mueve después (igual que en Patrón, B-599)
            obj = objetos.duplicar(self, obj, 0, 0)
            objetos.transformar(self, obj, _matriz_de(reflejo), seguir_patrones=False)
            nuevos += objetos.curvas(self, obj)
        return nuevos

    def _patron(self, ids, trans, tipo, params, suprimidos=(), pid=None):
        """Copia `ids` por cada transformación `(f, ángulo, extra, datos)` de `trans` (salvo las suprimidas, por
        índice) y registra el patrón para poder editarlo (`editar_patron`). Devuelve las curvas nuevas."""
        from . import objetos
        ids = [i for i in ids if i in self.curvas or i in self.puntos or i in self.objetos]
        if not ids:
            raise ErrorBoceto("Seleccioná la geometría del patrón.")
        grupo = self._siguiente
        nuevos, copias = [], {}
        for n, (f, angulo, extra, datos) in enumerate(trans):
            if n in suprimidos:
                continue
            # B-599: un objeto vectorial (SVG) se copia entero, con su matriz movida como en Mover/Copiar.
            # shortcut: sus copias no siguen al original si este se mueve después; atarlas pide restricciones por objeto
            obj = [i for i in ids if i in self.objetos]
            if obj:
                obj = objetos.duplicar(self, obj, 0, 0)
                objetos.transformar(self, obj, _matriz_de(f), seguir_patrones=False)
            mapa, mapa_c = self._copiar(ids, f, False, angulo, extra, ligar=True)
            for p, q in mapa.items():
                self.agregar_restriccion("patron", [p, q] + extra, {**datos, "grupo": grupo})
            for i, k in mapa_c.items():
                if isinstance(self.curvas[i], (Circulo, Elipse, ArcoElipse)):
                    self.agregar_restriccion("igual", [i, k])
            copias[str(n)] = list(mapa_c.values()) + list(mapa.values()) + obj
            nuevos += list(mapa_c.values())
        registro = {"id": pid if pid is not None else self._nuevo_id(), "tipo": tipo, "ids": list(ids),
                    "params": params, "suprimidos": sorted(suprimidos), "copias": copias}
        if tipo == "rectangular" and (guia := self._guias(params)):
            registro["guia"] = guia                 # H97: la dirección con la que quedaron las copias
        self.patrones = [r for r in self.patrones if r["id"] != registro["id"]] + [registro]
        self.ultimo_patron = registro["id"]
        return nuevos

    def _dir_patron(self, vector, linea):
        """Dirección de un patrón: la de la línea del boceto (de su inicio a su fin) o el vector dado."""
        if linea is None:
            return vector
        a, b = self._extremos_linea(linea)
        return b[0] - a[0], b[1] - a[1]

    def _trans_rectangular(self, p):
        """Una traslación por copia: P(i, j) = P0 + i·paso1·u + j·paso2·w, siempre desde el original (nada se acumula).
        u y w son las direcciones unitarias (de un vector o de una línea del boceto); con `modo` extensión el paso es
        distancia / (n - 1) y con espaciado la distancia misma; con n = 1 la distancia no se usa. Simétrico: el original
        queda en el medio (con cantidad par, una copia más de un lado). El índice de copia sigue el orden i, j sin el
        original."""
        self.validar_patron("rectangular", p)
        n1, n2 = p["cantidad1"], p["cantidad2"]
        dir1 = self._dir_patron(p["dir1"], p.get("linea1"))
        dir2 = self._dir_patron(p["dir2"], p.get("linea2"))
        largo1, largo2 = math.hypot(*dir1), math.hypot(*dir2)
        if largo1 < 1e-9 or largo2 < 1e-9:
            raise ErrorBoceto("La dirección del patrón es de largo 0.")

        def paso(n, d):
            if n <= 1:
                return 0.0
            return d / (n - 1) if p["modo"] == "extension" else d
        u, w = (dir1[0] / largo1, dir1[1] / largo1), (dir2[0] / largo2, dir2[1] / largo2)
        s1, s2 = paso(n1, p["distancia1"]), paso(n2, p["distancia2"])
        o1 = -(n1 - 1) // 2 if p["simetrico"] else 0
        o2 = -(n2 - 1) // 2 if p.get("simetrico2", p["simetrico"]) else 0
        trans = []
        for i in range(n1):
            for j in range(n2):
                if i + o1 == 0 and j + o2 == 0:
                    continue
                dx = (i + o1) * s1 * u[0] + (j + o2) * s2 * w[0]
                dy = (i + o1) * s1 * u[1] + (j + o2) * s2 * w[1]
                trans.append((lambda q, dx=dx, dy=dy: (q[0] + dx, q[1] + dy), 0.0, [], {"dx": dx, "dy": dy}))
        return trans

    def patron_rectangular(self, ids, cantidad1, distancia1, cantidad2=1, distancia2=0.0, dir1=(1.0, 0.0),
                           dir2=(0.0, 1.0), modo="extension", simetrico=False, linea1=None, linea2=None,
                           suprimir=(), simetrico2=None, expresiones=None):
        """Patrón rectangular (SKT-CREATE-RECTANGULAR-PATTERN). La cantidad cuenta el original. modo "extension": la
        distancia es la total (de la primera a la última copia); "espaciado": la de cada paso. `linea1` / `linea2`
        toman la dirección de una línea del boceto; las direcciones pueden ser cualquiera, no solo X e Y.
        `simetrico2` (por defecto igual a `simetrico`) es el de la dirección 2. Las copias quedan atadas al original
        (restricción de patrón); `suprimir` son índices de copia que no se crean. `expresiones` guarda los textos
        de distancia1/2 y angulo1/2 junto a sus valores evaluados, para el recálculo del boceto."""
        params = {"cantidad1": cantidad1, "distancia1": distancia1, "cantidad2": cantidad2, "distancia2": distancia2,
                  "dir1": list(dir1), "dir2": list(dir2), "modo": modo, "simetrico": simetrico,
                  "linea1": linea1, "linea2": linea2}
        if simetrico2 is not None:
            params["simetrico2"] = simetrico2
        if expresiones:
            params["expresiones"] = dict(expresiones)
        trans, _cp, ids = self.comprobar_patron("rectangular", params, ids)
        return self._patron(ids, trans, "rectangular", params, set(suprimir))

    @staticmethod
    def validar_patron(tipo, p):
        """Reglas de un patrón (ventana, MCP y CLI usan estas): cantidades enteras, números finitos, distancias y ángulo
        distintos de cero y las dos direcciones del rectangular no paralelas. Con una sola copia en una dirección su
        distancia no se usa (0 vale). Lo que tendría que ser otro valor lo dice el mensaje."""
        def entero(n, que, minimo):
            if isinstance(n, bool) or not isinstance(n, (int, np.integer)) or n < minimo:
                raise ErrorBoceto(f"{que}: entero desde {minimo} (llegó {n!r}).")

        def finito(x, que):
            if isinstance(x, bool) or not isinstance(x, (int, float, np.integer, np.floating)) or not math.isfinite(x):
                raise ErrorBoceto(f"{que}: número finito (llegó {x!r}).")
        if tipo == "rectangular":
            n1, n2 = p["cantidad1"], p["cantidad2"]
            entero(n1, "La cantidad en la dirección 1", 1)
            entero(n2, "La cantidad en la dirección 2", 1)
            if n1 * n2 < 2:
                raise ErrorBoceto("El patrón necesita al menos 2 ejemplares.")
            if n1 * n2 - 1 > MAX_COPIAS_PATRON:
                raise ErrorBoceto(f"Patrón: máx. {MAX_COPIAS_PATRON} copias (pediste {n1 * n2 - 1}).")
            if p["modo"] not in ("extension", "espaciado"):
                raise ErrorBoceto("Distancia: total o de cada paso.")
            for n, d, eje in ((n1, p["distancia1"], 1), (n2, p["distancia2"], 2)):
                finito(d, f"La distancia en la dirección {eje}")
                if n > 1 and d == 0:
                    raise ErrorBoceto(f"Distancia {eje} = 0: las copias se pisan.")
            vectores = [p["dir1"], p["dir2"]]
            for k, (v, linea) in enumerate(zip(vectores, (p.get("linea1"), p.get("linea2")), strict=True), 1):
                if linea is None:
                    finito(v[0], f"La dirección {k}")
                    finito(v[1], f"La dirección {k}")
                    if math.hypot(*v) < 1e-9:
                        raise ErrorBoceto(f"Dirección {k} del patrón: largo 0.")
            if n1 > 1 and n2 > 1 and p.get("linea1") is None and p.get("linea2") is None:
                (a, b), (c, d) = p["dir1"], p["dir2"]
                if abs(a * d - b * c) < 1e-9 * math.hypot(a, b) * math.hypot(c, d):
                    raise ErrorBoceto("Direcciones paralelas: cambiá la 2.")
        else:
            n, total = p["cantidad"], p["angulo_total"]
            entero(n, "La cantidad", 2)
            if n - 1 > MAX_COPIAS_PATRON:
                raise ErrorBoceto(f"Patrón: máx. {MAX_COPIAS_PATRON} copias (pediste {n - 1}).")
            finito(total, "El ángulo total")
            if not 0 < abs(total) <= 360:
                raise ErrorBoceto("Ángulo total: de -360 a 360, sin 0.")

    def exigir_tamano_patron(self, ids, copias, sin=(), reemplaza=None):
        """Cada copia queda atada al original y el solver resuelve todo junto: tope de puntos copiados (copias × puntos
        de la selección) y de copias en TODO el boceto (B-1380: el costo crece más que lineal con las curvas; dos
        patrones de 1000 seguidos tardaban 20 s). `reemplaza`: el patrón que se edita, que no cuenta."""
        otras = sum(len(r["copias"]) for r in self.patrones if r["id"] != reemplaza)
        propias = sum(len(r["copias"]) for r in self.patrones if r["id"] == reemplaza)
        if otras + copias > MAX_COPIAS_PATRON and copias > propias:       # un archivo viejo que ya pasa del tope se sigue pudiendo editar sin crecer
            raise ErrorBoceto(f"Máx. {MAX_COPIAS_PATRON} por boceto (ya hay {otras}).")
        puntos = len([q for q in self.puntos_de(ids) if q not in sin])
        if copias * puntos > MAX_PUNTOS_PATRON:
            raise ErrorBoceto(f"Patrón: máx. {MAX_PUNTOS_PATRON} puntos (pediste {copias * puntos}).")

    def comprobar_patron(self, tipo, params, ids, reemplaza=None):
        """Todo lo que puede rechazar un patrón antes de crearlo, sin tocar el boceto: reglas de `validar_patron`,
        tope de puntos y centro apartado de la geometría. Devuelve (transformaciones, punto del centro o None, ids
        sin ese punto): lo que usan la creación, la edición y la vista previa."""
        from . import objetos
        trans, cp = (self._trans_rectangular(params), None) if tipo == "rectangular" else self._trans_circular(params)
        if tipo == "rectangular" and params["cantidad1"] > 1 and params["cantidad2"] > 1:   # H73: también por línea
            (a, b), (c, d) = (self._dir_patron(params[f"dir{k}"], params.get(f"linea{k}")) for k in (1, 2))
            if abs(a * d - b * c) <= 1e-9 * math.hypot(a, b) * math.hypot(c, d):
                raise ErrorBoceto("Direcciones paralelas: cambiá la 2.")
        obj = [i for i in ids if i in self.objetos]
        if set(obj) - set(objetos.raices(self)):
            raise ErrorBoceto("Patrón: elegí el objeto entero, no una parte.")
        de_objetos = set(self.puntos_de(objetos.curvas(self, obj)))
        ids = [i for i in ids if i != cp and i not in de_objetos]       # sus puntos viajan con el objeto (B-599)
        if tipo == "circular":
            self._exigir_centro_aparte(ids, params["centro"], cp)
        self.exigir_tamano_patron(ids, len(trans), sin=(cp,), reemplaza=reemplaza)
        return trans, cp, ids

    def previa_patron(self, tipo, params, polilineas, suprimidos=(), ids=(), reemplaza=None):
        """Polilíneas de TODAS las copias del patrón (sin crear nada): cada polilínea elegida pasa por la misma
        transformación que usa la creación, salvo las copias `suprimidos`. Es la vista previa de la ventana: no toca
        el boceto ni el solver. Con `ids` también aplica las comprobaciones de la creación."""
        trans = self.comprobar_patron(tipo, params, ids, reemplaza)[0] if ids else (
            self._trans_rectangular(params) if tipo == "rectangular" else self._trans_circular(params)[0])
        return [[[f(q) for q in poli] for poli in polilineas] for n, (f, *_r) in enumerate(trans) if n not in suprimidos]

    def _trans_circular(self, p):
        """Una rotación por copia, siempre desde el original: Q_k = C + R(k·paso)(Q − C). Con 360° el paso es
        total / cantidad (la última copia no repite al original); con otro ángulo, total / (cantidad − 1) (el original y
        la última copia quedan en los extremos). Negativo = sentido horario. Simétrico (solo si no es la vuelta
        entera): el original queda en el medio. El índice de copia es k − 1."""
        self.validar_patron("circular", p)
        centro = p["centro"]
        es_punto = isinstance(centro, (int, np.integer)) and not isinstance(centro, bool)
        cp = self._punto(centro) if es_punto else None
        c = self.coords(cp) if cp is not None else (float(centro[0]), float(centro[1]))
        cantidad, total = p["cantidad"], p["angulo_total"]
        completo = abs(abs(total) - 360.0) < 1e-9
        paso = total / cantidad if completo else total / (cantidad - 1)
        desde = -(cantidad - 1) // 2 if p["simetrico"] and not completo else 0
        trans = []
        for k in range(cantidad):
            if k + desde == 0:
                continue
            a = math.radians((k + desde) * paso)
            datos = {"angulo": a} if cp is not None else {"angulo": a, "centro": c}
            trans.append((lambda q, a=a: (lambda r: (r[0] + c[0], r[1] + c[1]))(_rot(q[0] - c[0], q[1] - c[1], a)),
                          math.degrees(a), [cp] if cp is not None else [], datos))
        return trans, cp

    def patron_circular(self, ids, centro, cantidad, angulo_total=360.0, simetrico=False, suprimir=(), expresiones=None):
        """Patrón circular (SKT-CREATE-CIRCULAR-PATTERN) alrededor de `centro` (id de punto o (u, v)). Con
        coordenadas NO se crea un punto en el centro (B-55): el giro queda atado a un centro fijo; con id de
        punto, las copias lo siguen si se mueve. `suprimir`: índices de copia que no se crean.
        `expresiones` conserva el texto de angulo_total junto a su valor evaluado."""
        es_punto = isinstance(centro, (int, np.integer)) and not isinstance(centro, bool)
        params = {"centro": int(centro) if es_punto else list(centro), "cantidad": cantidad,
                  "angulo_total": angulo_total, "simetrico": simetrico}
        if expresiones:
            params["expresiones"] = dict(expresiones)
        trans, _cp, ids = self.comprobar_patron("circular", params, ids)
        return self._patron(ids, trans, "circular", params, set(suprimir))

    def _exigir_centro_aparte(self, ids, centro, cp):
        """Si todo lo elegido está sobre el centro, girarlo lo deja donde está: las copias quedarían encimadas."""
        c = self.coords(cp) if cp is not None else (float(centro[0]), float(centro[1]))
        puntos = self.puntos_de(ids)
        if puntos and all(math.dist(self.coords(q), c) < MEDIDA_MINIMA for q in puntos):
            raise ErrorBoceto("El centro cae sobre la geometría.")

    def evaluar_patrones(self, evaluar):
        """Reevalúa los valores de los patrones de Fusion sin reemplazar entidades ni sus referencias.

        `evaluar(texto, tipo)` usa las mismas unidades y parámetros que las cotas del boceto.
        """
        for registro in self.patrones:
            p = registro["params"]
            if not p.get("expresiones"):
                continue
            nuevo = dict(p)
            for clave, texto in p.get("expresiones", {}).items():
                valor = evaluar(texto, "angulo" if clave.startswith("angulo") else "longitud")
                if clave in ("angulo1", "angulo2"):
                    a = math.radians(valor)
                    nuevo["dir" + clave[-1]] = [math.cos(a), math.sin(a)]
                else:
                    nuevo[clave] = valor
            if nuevo == p:
                continue
            trans, _cp, _ids = self.comprobar_patron(registro["tipo"], nuevo, registro["ids"], registro["id"])
            self._mover_copias(registro, trans)
            registro["params"] = nuevo          # «guia» no se toca: `seguir_guias` todavía tiene que ver el giro

    def _mover_copias(self, registro, trans):
        """Lleva las copias ya creadas de un patrón a sus transformaciones nuevas, sin cambiar ningún id. Devuelve los
        puntos de copia que se movieron."""
        movidos = set()
        ataduras = {}                     # punto copia → sus restricciones de patrón
        for r in self.restricciones.values():
            if r.tipo == "patron":
                ataduras.setdefault(r.entidades[1], []).append(r)
        curvas = [i for i in registro["ids"] if i in self.curvas]
        textos = any(isinstance(self.curvas[i], Texto) for i in curvas)
        objs = [i for i in registro["ids"] if i in self.objetos]
        for n, copia in registro["copias"].items():
            f, angulo, _extra, datos = trans[int(n)]
            for r in (r for i in copia if i in self.puntos for r in ataduras.get(i, ())):
                r.datos = {**datos, "grupo": r.datos["grupo"]}
                q = self.puntos[r.entidades[1]]
                x, y = f(self.coords(r.entidades[0]))
                if math.dist((x, y), (q.x, q.y)) > 1e-9:
                    movidos.add(q.id)
                q.x, q.y = x, y
            if textos:
                for original, cid in zip(curvas, (i for i in copia if i in self.curvas), strict=False):
                    if isinstance(self.curvas[cid], Texto):
                        self.curvas[cid].angulo = self.curvas[original].angulo + angulo
            if objs:
                for original, oid in zip(objs, (i for i in copia if i in self.objetos), strict=False):
                    self.objetos[oid]["matriz"] = (_matriz_de(f) @ np.asarray(self.objetos[original]["matriz"])).tolist()
        from . import objetos
        objetos.invalidar(self)
        return movidos

    # ------------------------------------------------------------ H97: las copias siguen a la línea guía
    def _guias(self, p):
        """{"1": [ux, uy], "2": …}: dirección unitaria de cada línea guía de un patrón rectangular (sin la línea borrada
        ni la de largo casi 0)."""
        guias = {}
        for k in (1, 2):
            linea = p.get(f"linea{k}")
            if linea in self.curvas:
                dx, dy = self._dir_patron(None, linea)
                largo = math.hypot(dx, dy)
                if largo >= MEDIDA_MINIMA:
                    guias[str(k)] = [dx / largo, dy / largo]
        return guias

    def seguir_guias(self, quietos=()):
        """H97 (Fusion guarda la línea en la restricción: directionOneEntity / directionTwoEntity): cada patrón guiado por
        una línea lleva sus copias a la dirección que la línea tiene ahora, sin volver a editarlo. La otra dirección, si no
        tiene línea y era perpendicular a ella, sigue perpendicular. Una línea borrada o de largo casi 0, o dos
        direcciones que quedarían paralelas, dejan las copias donde están. `quietos`: patrones que no se tocan. Devuelve
        los puntos de copia que se movieron."""
        movidos, fijos = set(), None
        for registro in self.patrones:
            try:
                p = registro["params"]
                if registro["tipo"] != "rectangular" or registro["id"] in quietos:
                    continue
                ahora, antes = self._guias(p), registro.get("guia") or {}
                if all(math.dist(u, antes.get(k, (0.0, 0.0))) < 1e-9 for k, u in ahora.items()):
                    continue
                fijos = self.puntos_fijos() if fijos is None else fijos
                if fijos.intersection(i for copia in registro["copias"].values() for i in copia if i in self.puntos):
                    continue                        # una copia «fija» no se mueve: el patrón espera a que se suelte
                movidos |= self._seguir_guia(registro, ahora, antes)
            except (ErrorBoceto, KeyError, IndexError, TypeError, ValueError):
                continue        # línea de largo casi 0 o registro dañado de un archivo: el patrón queda como está
        return movidos

    def _seguir_guia(self, registro, ahora, antes):
        """Un patrón de `seguir_guias`: su línea pasó de la dirección `antes` a `ahora`."""
        p = registro["params"]
        nuevo, expresiones = dict(p), dict(p.get("expresiones", {}))
        for k, otra in (("1", "2"), ("2", "1")):
            if k not in ahora or p.get(f"linea{otra}") is not None:
                continue
            (ax, ay), (wx, wy) = antes.get(k) or p[f"dir{k}"], p[f"dir{otra}"]
            if abs(ax * wx + ay * wy) > 1e-6 * math.hypot(ax, ay) * math.hypot(wx, wy):
                continue                        # su ángulo se eligió aparte: queda como estaba
            lado = 1.0 if ax * wy - ay * wx > 0 else -1.0
            perpendicular = [-lado * ahora[k][1], lado * ahora[k][0]]
            if math.dist(perpendicular, (wx, wy)) > 1e-9:
                nuevo[f"dir{otra}"] = perpendicular
                expresiones.pop(f"angulo{otra}", None)      # si no, el recálculo lo volvería a su ángulo viejo
        if "expresiones" in p:
            nuevo["expresiones"] = expresiones
        calculo = dict(nuevo)
        for k in ("1", "2"):
            if k not in ahora and k in antes:                # la otra línea se borró: queda su última dirección
                calculo[f"linea{k}"], calculo[f"dir{k}"] = None, antes[k]
        if p["cantidad1"] > 1 and p["cantidad2"] > 1:
            (a, b), (c, d) = (self._dir_patron(calculo[f"dir{k}"], calculo.get(f"linea{k}")) for k in (1, 2))
            if abs(a * d - b * c) <= 1e-9 * math.hypot(a, b) * math.hypot(c, d):
                return set()
        movidos = self._mover_copias(registro, self._trans_rectangular(calculo))
        registro["params"], registro["guia"] = nuevo, {**antes, **ahora}
        return movidos

    def _firma_dibujo(self):
        """Distingue un boceto tocado de uno recién abierto (H97): puntos, radios, curvas, restricciones y cotas."""
        return hash((tuple((i, round(p.x, 6), round(p.y, 6)) for i, p in self.puntos.items()),
                     tuple((i, round(getattr(c, "radio", 0.0), 6)) for i, c in self.curvas.items()),
                     tuple(self.restricciones), tuple((i, c.expresion) for i, c in self.cotas.items())))

    def anotar_guias_viejas(self):
        """Al abrir: un patrón guiado guardado sin «guia» (versión anterior) no se toca hasta que cambie su boceto."""
        viejos = [r for r in self.patrones if r.get("tipo") == "rectangular" and "guia" not in r
                  and any(r.get("params", {}).get(k) is not None for k in ("linea1", "linea2"))]
        if viejos:
            firma = self._firma_dibujo()
            self._guias_viejas = {r["id"]: firma for r in viejos}

    def guias_quietas(self):
        """Ids de los patrones de una versión anterior cuyo boceto sigue como se abrió (ver `seguir_guias`)."""
        if not self._guias_viejas:
            return ()
        firma = self._firma_dibujo()
        return {pid for pid, vieja in self._guias_viejas.items() if vieja == firma}

    def tomar_avisos(self):
        """Avisos de un renglón que dejó el último cambio (un patrón que perdió un vínculo…); al leerlos se borran."""
        avisos, self.avisos_patron = self.avisos_patron, []
        return avisos

    def _patrones_siguen(self, ids, objetos_ids, puntos, f):
        """H3: antes de transformar (`f`: punto → punto) una selección que se lleva un patrón ENTERO (originales y
        copias), su dirección, separación y centro van con ella. Si va solo una parte no se toca nada: las copias siguen
        al original, como siempre. Devuelve los puntos de centro que hay que mover además de los elegidos."""
        m = _matriz_de(f)[:2, :2]
        signo = 1 if np.linalg.det(m) > 0 else -1
        movidos, extra = set(puntos), []

        def va(i):
            if i in self.curvas:
                return set(self.curvas[i].puntos()) <= movidos
            if i in self.puntos:
                return i in movidos
            return i not in self.objetos or i in objetos_ids         # lo que ya no existe no cuenta
        enteros = []
        for registro in self.patrones:
            copias = [i for lista in registro["copias"].values() for i in lista]
            if copias and all(va(i) for i in [*registro["ids"], *copias]):
                enteros.append((registro, copias))
        van = {r["id"] for r, _ in enteros}
        quietos = {c for r in self.patrones if r["id"] not in van                   # puntos que son centro de los demás
                   and isinstance(c := r["params"].get("centro"), int)}             # por coordenadas es una lista
        for registro, copias in enteros:
            p, nuevo = registro["params"], dict(registro["params"])
            expresiones = dict(p.get("expresiones", {}))
            centro = None                        # el centro nuevo, si es uno por coordenadas
            if registro["tipo"] == "rectangular":
                for k in (1, 2):
                    linea = p.get(f"linea{k}")
                    linea = linea if linea in self.curvas else None
                    antes = self._dir_patron(p[f"dir{k}"], linea)
                    despues = m @ antes
                    factor = math.hypot(*despues) / math.hypot(*antes)     # B-1665: sin proporciones, uno por dirección
                    factor = 1.0 if abs(factor - 1.0) < 1e-9 else factor
                    a0, a1 = (math.degrees(math.atan2(v[1], v[0])) for v in (antes, despues))
                    if factor != 1.0:
                        nuevo[f"distancia{k}"] = p[f"distancia{k}"] * factor
                        if f"distancia{k}" in expresiones:
                            expresiones[f"distancia{k}"] = _ajustar_expresion(
                                expresiones[f"distancia{k}"], nuevo[f"distancia{k}"], factor)
                    if abs(math.remainder(a1 - a0, 360.0)) < 1e-9:
                        continue                                   # la dirección no cambió
                    nuevo[f"dir{k}"] = (despues / np.linalg.norm(despues)).tolist()
                    if str(k) in registro.get("guia", {}):        # H97: la guía gira con lo que se transforma
                        g = m @ registro["guia"][str(k)]
                        registro["guia"] = {**registro["guia"], str(k): (g / np.linalg.norm(g)).tolist()}
                    if linea is not None and not va(linea):       # la línea queda quieta: ya no puede mandar
                        nuevo[f"linea{k}"] = None
                        if p[f"cantidad{k}"] > 1:
                            self.avisos_patron.append("La línea ya no guía el patrón: quedó con su ángulo.")
                    if f"angulo{k}" in expresiones:
                        texto = expresiones[f"angulo{k}"]
                        expresiones[f"angulo{k}"] = _numero(a1) if linea is not None else _ajustar_expresion(
                            texto, a1, signo=signo, grados=math.remainder(a1 - signo * a0, 360.0))
            else:
                if signo < 0:
                    nuevo["angulo_total"] = -p["angulo_total"]
                    if "angulo_total" in expresiones:
                        expresiones["angulo_total"] = _ajustar_expresion(
                            expresiones["angulo_total"], nuevo["angulo_total"], signo=-1)
                c = p["centro"]
                if not isinstance(c, int):
                    centro = nuevo["centro"] = list(f(c))
                elif c not in movidos and math.dist(f(self.coords(c)), self.coords(c)) > 1e-9:
                    if c > 0 and not (c in quietos or c in self.puntos_fijos(origen=False) or self._punto_en_uso(c)):
                        extra.append(c)
                        movidos.add(c)
                    else:                                          # el punto es de otra cosa: no se lo arrastra
                        centro = nuevo["centro"] = list(f(self.coords(c)))
                        self.avisos_patron.append("El patrón soltó su centro: quedó donde lo moviste.")
            if "expresiones" in p:
                nuevo["expresiones"] = expresiones
            registro["params"] = nuevo
            puntos_copia = set(copias) & set(self.puntos)
            for r in self.restricciones.values():
                if r.tipo != "patron" or r.entidades[1] not in puntos_copia:
                    continue
                datos = dict(r.datos)
                if registro["tipo"] == "rectangular":
                    datos["dx"], datos["dy"] = (m @ (datos["dx"], datos["dy"])).tolist()
                else:
                    datos["angulo"] *= signo
                    if centro is not None:
                        datos["centro"], r.entidades = tuple(centro), r.entidades[:2]
                r.datos = datos
        return extra

    def _pares_copias(self, registro):
        """{(índice de copia, original): copia} de los puntos y las curvas de un patrón (no de sus objetos)."""
        de = {r.entidades[1]: r.entidades[0] for r in self.restricciones.values() if r.tipo == "patron"}
        pares = {}
        esquinas = {}        # B-1666: empalmada en las dos puntas, a la copia le quedan solo sus vértices virtuales
        for r in self.restricciones.values():
            if r.tipo == "coincidente":
                esquinas.setdefault(r.entidades[1], set()).add(r.entidades[0])
        toca = lambda i: set(self.curvas[i].puntos()) | esquinas.get(i, set())  # noqa: E731
        for n, lista in registro["copias"].items():
            puntos = {de[q]: q for q in lista if q in de}
            pares.update({(n, p): q for p, q in puntos.items()})
            libres = {}                                   # (tipo, puntos) → copias: dos círculos concéntricos comparten
            for i in (i for i in lista if i in self.curvas):
                libres.setdefault((type(self.curvas[i]), *self.curvas[i].puntos()), []).append(i)
            sin_par = []
            for o in (i for i in self._con_manijas(registro["ids"]) if i in self.curvas):
                clave = (type(self.curvas[o]), *(puntos.get(p, p) for p in self.curvas[o].puntos()))
                if libres.get(clave):
                    pares[n, o] = libres[clave].pop(0)
                else:
                    sin_par.append(o)
            sobran = [i for iguales in libres.values() for i in iguales]
            for o in sin_par:               # una copia recortada o empalmada: le queda alguno de sus puntos
                suyos = {puntos[p] for p in self.curvas[o].puntos() if p in puntos}
                iguales = [i for i in sobran if type(self.curvas[i]) is type(self.curvas[o]) and suyos & toca(i)]
                if iguales:
                    i = max(iguales, key=lambda i: len(suyos & toca(i)))
                    pares[n, o] = i
                    sobran.remove(i)
        return pares

    def _rehacer_esquinas(self, antes, despues, puntas, copia_de, seguidos, lugar, quedan):
        """B-1666: las copias se rehacen enteras. La que tenía un empalme o un chaflán recupera sus puntas y el arco o la
        línea que las une viaja con ella, lo que su copia se movió (`antes` y `despues`: transformaciones del patrón), así
        que salen de `quedan`. Si la unía con algo propio, que no se mueve, solo se sueltan sus tangencias con la copia.
        `seguidos`: puntos de copia que ya están en su sitio nuevo."""
        recortes = {}                                    # copia → [(curva, punta vieja, punta nueva)]
        for cid, viejas in puntas.items():
            if cid in self.curvas:
                for v, n in zip(viejas, self.curvas[cid].extremos() or (), strict=True):
                    if v != n and v in self.puntos:      # la punta vieja sigue: la usa algo propio
                        recortes.setdefault(copia_de[cid], []).append((cid, v, n))
        previas = antes() if recortes else []
        for copia, cortes in recortes.items():
            viejas = {v for _c, v, _n in cortes}
            quietos = {p for p in seguidos if copia_de.get(p) == copia and p in self.puntos}
            f0, f1 = previas[int(copia)][0], despues[int(copia)][0]
            (a0, b0), (a1, b1) = ((f((0.0, 0.0)), f((1.0, 0.0))) for f in (f0, f1))       # giro y traslado de la copia
            giro = math.atan2(b1[1] - a1[1], b1[0] - a1[0]) - math.atan2(b0[1] - a0[1], b0[0] - a0[0])
            movidos, enteras = set(), set()
            for u in [c for c in self.curvas.values() if c.id not in lugar and viejas & set(c.extremos() or ())]:
                if set(u.extremos()) <= viejas | quietos:
                    movidos |= set(u.puntos()) - quietos
                    enteras |= viejas & set(u.extremos())
                    continue
                suyas = {cid for cid, v, _n in cortes if v in u.extremos()}
                for k in [k for k, r in self.restricciones.items()     # solo las tangencias: lo demás es de la persona
                          if r.tipo == "tangente" and u.id in r.entidades and suyas & set(r.entidades)]:
                    del self.restricciones[k]
            for p in movidos:
                x, y = _rot(self.coords(p)[0] - a0[0], self.coords(p)[1] - a0[1], giro)
                self.puntos[p].x, self.puntos[p].y = a1[0] + x, a1[1] + y
                quedan.pop(p, None)
            for cid, v, n in cortes:
                if v in enteras:
                    c = self.curvas[cid]
                    for atributo in c.PUNTOS:
                        if getattr(c, atributo) == n:
                            setattr(c, atributo, v)
                    if isinstance(c, Spline):
                        c.pts = [v if p == n else p for p in c.pts]

    def editar_patron(self, pid, **cambios):
        """Edita un patrón ya hecho (cantidades, distancias, direcciones, `suprimidos`) y regenera sus copias. Las que
        siguen existiendo (mismo índice y mismo original) conservan sus ids, así lo propio unido a ellas (curvas, textos,
        restricciones, cotas, otros patrones) queda como estaba. Devuelve la descripción de lo que se pierde porque su
        copia ya no existe (suprimida o fuera de la cantidad nueva); las curvas propias unidas a ella quedan donde
        estaban y se avisa (`tomar_avisos`)."""
        registro = next((r for r in self.patrones if r["id"] == pid), None)
        if registro is None:
            raise ErrorBoceto(f"No existe el patrón {pid}.")
        suprimidos = set(cambios.pop("suprimidos", registro["suprimidos"]))
        params = {**registro["params"], **cambios}
        ids = [i for i in registro["ids"] if i in self.curvas or i in self.puntos or i in self.objetos]
        if not ids:
            raise ErrorBoceto("El patrón ya no tiene geometría original.")
        trans, cp, _ids = self.comprobar_patron(registro["tipo"], params, ids, pid)
        tipo, viejas = registro["tipo"], registro["params"]
        anteriores = lambda: (self._trans_rectangular(viejas) if tipo == "rectangular"  # noqa: E731
                              else self._trans_circular(viejas)[0])
        lugar = {i for lista in registro["copias"].values() for i in lista}
        self.exigir_desbloqueadas([i for i in lugar if i in self.curvas], "borrarla")
        antes = self._pares_copias(registro)
        puntas = {i: self.curvas[i].extremos() or () for i in lugar if i in self.curvas}     # B-1666
        copia_de = {i: n for n, lista in registro["copias"].items() for i in lista}
        viejos = [i for i in lugar if i in self.objetos]
        if viejos:
            from . import objetos
            objetos.eliminar(self, viejos)
        originales = set(registro["ids"])
        sobre_copias = []          # lo que cita una copia y no es del propio patrón: vuelve si lo que cita sigue
        for tabla in (self.restricciones, self.cotas):
            for k in [k for k, v in tabla.items() if set(v.entidades) & lugar]:
                v = tabla.pop(k)
                if not (isinstance(v, Restriccion) and v.entidades[1:2] and v.entidades[1] in lugar and (
                        v.tipo == "patron" or v.tipo == "igual" and v.entidades[0] in originales)):
                    sobre_copias.append(v)
        # Se sacan sin la cascada de `eliminar`: las curvas propias que usan sus puntos no se tocan.
        propios = set(self.puntos_de(ids)) | {cp}
        curvas, sueltos = [i for i in lugar if i in self.curvas], {i for i in lugar if i in self.puntos}
        for cid in curvas:
            c = self.curvas.pop(cid, None)
            if c is None:
                continue
            sueltos.update(c.puntos())
            for linea in self._lineas_auxiliares(c):
                sueltos.update(self.curvas.pop(linea).puntos())
        guardados = {i: self.puntos.pop(i) for i in sueltos - propios if i in self.puntos}
        self._patron([i for i in ids if i != cp], trans, registro["tipo"], params, suprimidos, pid)
        registro = next(r for r in self.patrones if r["id"] == pid)
        nuevas = self._pares_copias(registro)
        mapa = {nuevas[k]: viejo for k, viejo in antes.items() if k in nuevas}
        for nuevo, viejo in mapa.items():
            tabla = self.puntos if nuevo in self.puntos else self.curvas
            entidad = tabla[viejo] = tabla.pop(nuevo)
            entidad.id = viejo
        self._reapuntar(mapa)
        registro["copias"] = {n: [mapa.get(i, i) for i in lista] for n, lista in registro["copias"].items()}
        # Copias que ya no están: el punto que todavía usa algo propio se queda donde estaba.
        en_uso = {p for c in self.curvas.values() for p in c.puntos()}
        en_uso |= {r["params"].get("centro") for r in self.patrones if isinstance(r["params"].get("centro"), int)}
        quedan = {i: q for i, q in guardados.items() if i not in self.puntos and i in en_uso}
        self.puntos.update(quedan)
        perdidas = [f"camino del texto {c.id}" for c in self.curvas.values()
                    if isinstance(c, Texto) and c.camino in lugar and c.camino not in self.curvas]
        for v in sobre_copias:
            if all(e <= 0 or e in self.curvas or e in self.puntos for e in v.entidades):
                (self.restricciones if isinstance(v, Restriccion) else self.cotas)[v.id] = v
            else:
                que = "restricción" if isinstance(v, Restriccion) else "cota"
                perdidas.append(f"{que} {v.id} ({v.tipo}{' ' + v.nombre if getattr(v, 'nombre', '') else ''})")
        self._rehacer_esquinas(anteriores, trans, puntas, copia_de, set(mapa.values()), lugar, quedan)
        self._quitar_huerfanas()
        if quedan:
            self.avisos_patron.append("Se soltaron curvas de una copia: quedaron donde estaban.")
        return perdidas
