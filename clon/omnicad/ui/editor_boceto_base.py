"""LienzoBaseMixin: métodos del lienzo por tema."""

import contextlib
import sys
import threading
from itertools import accumulate, chain, product

from .. import nativo
from ..timeline.parametros import TEXTO, Magnitud, texto_resuelto, unidad_de
from ..timeline.parametros import evaluar as evaluar_expresion
from ..restricciones import objetos as _objetos
from ..restricciones.boceto import expresiones_de_texto
from .formulario import un_renglon
from .editor_boceto_comun import (
    ANGULO,
    AVISO_BORRADAS,
    Boceto,
    COMANDO_PROYECCION,
    Circulo,
    ESCALAR,
    ErrorBoceto,
    ErrorExpresion,
    Indice,
    LONGITUD,
    MODIFICAN,
    NOMBRES_ENTIDAD,
    PICKS,
    QPointF,
    Qt,
    RADIO_INTERIOR_PX,
    RESTRICCIONES_HERRAMIENTA,
    Spline,
    TIPOS_COTA,
    TIPOS_RESTRICCION,
    TOL_INFERENCIA,
    TOL_PUNTO,
    TOL_PX,
    TOPE_DIAGNOSTICO_S,
    Texto,
    _diff_uso,
    _dist_px,
    _foto_uso,
    _muestras,
    pasos_segun_zoom,
    _ru,
    _suelta_aislada,
    _tipo_valor,
    copy,
    inferencias,
    math,
    nombres_usados,
    np,
    primitivas_entidad,
    proyectar_bloqueo,
    re,
    replace,
    resolver,
    restricciones_redundantes,
    time,
)
from PySide6.QtCore import QRect
from PySide6.QtGui import QRegion
from PySide6.QtWidgets import QWidget

MARGEN_REPINTADO_PX = 60       # REN-09: lo que rodea a lo movido (cotas, glifos, el trazo y la punta de los puntos)


def _segmentos_cercanos(s, x, y, radio):
    """(índices, distancias) de los segmentos s (n, 4: ax ay bx by, en píxeles) a menos de `radio` de (x, y), por
    distancia y a igual distancia por índice. R9: con Rust (`omnicad._rs.segmentos_cercanos`) no arma arrays de n
    elementos por cada cuenta; si no está o falla, numpy con las mismas cuentas."""
    rs = nativo.disponible()
    if rs is not None and hasattr(rs, "segmentos_cercanos"):
        try:    # vía rápida: si algo falla, cae sola a numpy (CLAUDE.md, «Toda vía rápida o caché»)
            return rs.segmentos_cercanos(s, float(x), float(y), float(radio))
        except Exception:
            pass
    ax, ay, bx, by = s.T
    dx, dy = bx - ax, by - ay
    L2 = np.maximum(dx * dx + dy * dy, 1e-18)
    t = np.clip(((x - ax) * dx + (y - ay) * dy) / L2, 0.0, 1.0)
    d = np.hypot(x - ax - t * dx, y - ay - t * dy)
    i = np.flatnonzero(d < radio)
    i = i[np.argsort(d[i], kind="stable")]
    return i, d[i]


class LienzoBaseMixin:
    @property
    def _generacion(self):      # B-1057: vive en una lista, para que el hilo del diagnóstico la lea sin guardar el editor
        return self._gen_celda[0]

    @_generacion.setter
    def _generacion(self, valor):
        self._gen_celda[0] = valor

    mapa = None                    # P-552: `MapaDeCara` si se dibuja directo sobre una cara curva (`poner_mapa`)
    _rojo_previa = _previa_fuera = _aviso_previa_fuera = False     # B-1377: la vista previa del ratón también pinta rojo lo que sale de la cara
    caja_hoja = None               # B-1377: (x0, x1, y0, y1) de la hoja donde el dibujo cabe; lo que sale de ahí se pinta rojo
    _puntos_previos = None         # REN-09: dónde estaban los puntos en el cuadro anterior del arrastre
    _caja_movida = None            # REN-09: lo movido en el cuadro anterior (px), para borrarlo en el siguiente
    _region_pendiente = None       # REN-09: lo que se pidió repintar (None: todo); lo limpia `paintEvent`
    _repintado_pedido = False      # REN-09: `resolver` rápido ya pidió el repintado de este movimiento del ratón

    def _camara(self):
        if self.visor is not None:
            self._mvp = self.visor.matriz_mvp()

    def a_px(self, x, y):
        if self.visor is None:
            return QPointF((x - self.centro[0]) * self.escala + self.width() / 2,
                           self.height() / 2 - (y - self.centro[1]) * self.escala)
        if self._mvp is None:
            self._camara()
        if self.mapa is not None:                      # P-552: el punto de la hoja, puesto sobre la cara
            x_px, y_px = self._uv_px(np.array([[x, y]], float))
            return QPointF(float(x_px[0]), float(y_px[0]))
        # P-182: el plano y la cámara en una matriz 4×3 de floats, una vez por cámara (con numpy por punto: ~1000 por
        # cuadro en un boceto grande, la mitad del pintado de cotas e íconos). Mismo resultado que visor.proyectar.
        m, pl = self._mvp, self.plano
        cache = getattr(self, "_a_px_m", None)
        if cache is None or cache[0] is not m or cache[1] is not pl:
            k = m[:, :3] @ np.column_stack([pl.u, pl.v, pl.origen])
            k[:, 2] += m[:, 3]
            cache = self._a_px_m = (m, pl, tuple(map(float, k.ravel())))
        a, b, c, d, e, f, _, _, _, g, h, i = cache[2]
        w = g * x + h * y + i
        if w <= 1e-9:
            return QPointF(-1e5, -1e5)
        return QPointF(((a * x + b * y + c) / w + 1) / 2 * self.visor.width(),
                       (1 - (d * x + e * y + f) / w) / 2 * self.visor.height())

    def a_mm(self, p):
        if self.visor is None:
            return ((p.x() - self.width() / 2) / self.escala + self.centro[0],
                    (self.height() / 2 - p.y()) / self.escala + self.centro[1])
        if self.mapa is not None:                      # P-552: el rayo del mouse contra la cara (fuera de la silueta, su borde)
            hoja = self.mapa.interseccion_rayo(*self.visor.rayo(p))
            return (float(hoja[0]), float(hoja[1])) if hoja is not None else (self.cursor or (0.0, 0.0))
        p3 = self.visor.interseccion_plano(p, self.plano)
        return self.plano.a_uv(p3) if p3 is not None else (self.cursor or (0.0, 0.0))

    def poner_mapa(self, mapa, caja=None):
        """Dibujar directo sobre la cara curva (P-552) con su `MapaDeCara` y la `caja` de la hoja donde el dibujo cabe, o None
        para la hoja plana de siempre: se olvida todo lo que ya estaba proyectado a píxeles."""
        self.mapa, self.caja_hoja = mapa, (tuple(caja) if mapa is not None and caja is not None else None)
        self._a_px_m = self._firma_px = self._segs_uv = self._segs_px = self._puntos_np = None
        self._cache_px = {}
        self.update()

    def _paso_de_cara(self):
        """Largo máximo (mm de la hoja) de un tramo antes de proyectarlo: una recta de la hoja es un arco sobre la cara."""
        return max(self.mapa.radio * 0.08, 0.05)

    def px_por_mm(self):
        return self.visor.px_por_mm() if self.visor is not None else self.escala

    def paso_grilla(self):
        if self.visor is not None:
            return self.visor.paso_rejilla()
        bruto = 14 / self.escala
        e = 10 ** math.floor(math.log10(bruto))
        for m in (1, 2, 5, 10):
            if m * e >= bruto:
                return m * e
        return 10 * e

    def puntos_a_no_tapar(self):
        """H52: lo que una tarjeta no tiene que tapar, en px del lienzo: lo dibujado; sin dibujo, o eligiendo del modelo,
        también la pieza. En Mover y Escala manda lo elegido, con sus asas (B-1911)."""
        if elegido := self.transformar.puntos_a_no_tapar():
            return elegido
        pts = [self.a_px(*q) for c in self.b.curvas.values() for poli in self._polilineas(c) for q in poli]
        if self.visor is not None and (not pts or self.herramienta in COMANDO_PROYECCION):
            caja = self.visor._caja_escena()
            if caja is not None:
                pts += [q for p in product(*zip(*caja, strict=True)) if (q := self.visor.proyectar(np.array(p))) is not None]
        return pts

    def encuadrar(self, ids=None):
        """Centra y acerca la vista al boceto entero, o solo a `ids` («Ver qué falta fijar» lleva a la entidad
        elegida)."""
        xs, ys = [], []
        from ..restricciones import objetos
        internos = {p for cid in objetos.indice(self.b) for p in self.b.curvas[cid].puntos()}
        for p in self.b.puntos.values():
            if p.id in internos or (ids is not None and p.id not in ids):
                continue
            xs.append(p.x)
            ys.append(p.y)
        for c in self.b.curvas.values():
            if ids is not None and c.id not in ids:
                continue
            for poli in self._polilineas(c, 16):
                xs += [q[0] for q in poli]
                ys += [q[1] for q in poli]
        if self.visor is not None:
            if xs:
                self.visor.objetivo = self.plano.a_3d((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
                radio = max(max(xs) - min(xs), max(ys) - min(ys), 20) / 2
                self.visor.distancia = radio / math.sin(math.radians(self.visor.fov) / 2) * 1.3
                area = self.parentWidget()
                if self.b.objetos and area is not None and hasattr(area, "reubicar"):
                    area.reubicar()
                    izquierda, derecha = 24., self.width() - 24.
                    for w in area.arriba_izq:
                        if w.isVisible():
                            izquierda = max(izquierda, w.geometry().right() - self.x() + 24)
                    for w in [area.paleta, self.objetos.panel]:
                        if w is not None and w.isVisible():
                            derecha = min(derecha, w.x() - self.x() - 24)
                    alto_util = max(self.height() - 120, 80)
                    ancho_util = max(derecha - izquierda, 80)
                    alto_mm = max((max(xs) - min(xs)) * self.height() / ancho_util,
                                  (max(ys) - min(ys)) * self.height() / alto_util, 20)
                    self.visor.distancia = alto_mm / (2 * math.tan(math.radians(self.visor.fov) / 2)) * 1.3
                    self.visor.desplazar((izquierda + derecha) / 2 - self.width() / 2, 0)
                    self._camara()
                self.visor.update()
            return
        if not xs:
            self.centro, self.escala = [0.0, 0.0], 4.0
        else:
            self.centro = [(min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2]
            ancho, alto = max(max(xs) - min(xs), 20), max(max(ys) - min(ys), 20)
            self.escala = min(self.width() / (ancho * 1.4), self.height() / (alto * 1.4))
        self.update()

    _aviso_dicho = ""           # el último «ok, pero…» del solver que ya se mostró
    _soltando = None            # B-1530: [seguir | None, boceto como quedó] mientras se acomoda lo soltado

    def _cortar_tandas(self):
        """B-1530: antes de cambiar el boceto o entregarlo, lo que se estaba acomodando queda como está (cumple) y se
        resuelve como al soltar."""
        if self._soltando is not None:
            self._soltando = None
            self.resolver()

    def _instantanea(self):
        self._cortar_tandas()
        self.historial.append(self.b.a_dict())
        if self._recorte_arrastre is not True:     # los recortes siguientes usan una foto temporal para revertir errores
            del self.historial[:-(200 if len(self.b.puntos) < 3000 else 100)]    # un boceto enorme pesa MB por instantánea

    def _restaurar(self, datos):
        nuevo = Boceto.desde_dict(datos)
        self.b.__dict__.update(nuevo.__dict__)   # se conserva el mismo objeto (lo referencian otros)
        from ..restricciones import objetos
        objetos.invalidar(self.b)
        self.objetos._firma = None
        self._indice_inf = None

    def deshacer(self):
        self._terminar_arrastre()
        self._cortar_tandas()
        if self.historial:
            self._moverse(self.historial, self.pila_rehacer, atras=True)

    def rehacer(self):
        """Ctrl+Y dentro del boceto: vuelve lo último que se deshizo (cualquier cambio nuevo vacía la pila)."""
        self._terminar_arrastre()
        self._cortar_tandas()
        if self.pila_rehacer:
            self._moverse(self.pila_rehacer, self.historial, atras=False)

    def _moverse(self, desde, hacia, atras):
        datos, actual = desde.pop(), self.b.a_dict()
        if mover := datos.get("mover_documento"):     # B-1664: ese paso también cambió un parámetro del documento
            actual["mover_documento"] = mover
            mover(atras)
        hacia.append(actual)
        self._restaurar(datos)
        self._tras_deshacer()

    def anotar_cambio_de_documento(self, mover):
        """B-1664: el documento cambió con el boceto abierto: un paso del historial, que Deshacer revierte con
        `mover(True)` y Rehacer repite con `mover(False)`."""
        self._instantanea()
        self.historial[-1]["mover_documento"] = mover
        self.pila_rehacer.clear()

    def _quitar_proyecciones(self, n):
        """B-256: saca las últimas `n` proyecciones de la Curva de fusión sin dejarlas para rehacer (no se completó)."""
        for _ in range(n):
            self._restaurar(self.historial.pop())
        self._proy_fusion = 0
        self.resolver()
        self._emitir_proyeccion()

    def _tras_deshacer(self):
        self._proy_fusion = 0
        self._recorte_arrastre = None
        elegidos = [i for i in self.objetos.seleccion() if i in self.b.objetos]
        self.objetos.cancelar()
        self.seleccion, self.clics, self.picks, self.picks_xy = elegidos, [], [], []
        self.perfiles_sel = []
        self.inf_actual = self.inferencia = self._inf_inicio = None
        if self._cota_abierta is not None:      # su cota a medio poner se quedó sin lo elegido (puede ni existir ya)
            self._cerrar_entrada()
        self._reiniciar_vivo()
        self.resolver()
        self._emitir_proyeccion()

    def evaluar(self, expr, tipo=LONGITUD, estricto=False, unidad=None):
        """Evalúa contra el documento, pero una cota de ESTE boceto vale lo que dice acá (H15): al reabrir, la tabla del
        documento tiene el valor de antes, y una nombrada al citarla todavía no está (entra al terminar). Una referencia
        circular entre ellas es un error de expresión. `estricto`: lo que se acaba de teclear; además exige la magnitud
        del campo. `unidad`: la que toman los números pelados, si no es la interna (H29). Un parámetro que sale de una
        cota de acá se recalcula con ella (B-1997)."""
        usadas = nombres_usados(expr) if isinstance(expr, str) else set()
        propias = {k.nombre: k for k in self.b.cotas.values() if k.nombre} if usadas else {}
        de_aca = [n for n in usadas - propias.keys() if self._usa_lo_de_aca(n, propias, set())] if propias else []
        for nombre in usadas & propias.keys():
            cota = propias[nombre]
            if nombre in self._evaluando:
                raise ErrorExpresion(f"Referencia circular: la cota {nombre} depende de sí misma.")
            self._evaluando.add(nombre)
            try:
                valor = self.b.medir(cota) if cota.referencia else self.evaluar(cota.expresion, _tipo_valor(cota.tipo))
            finally:
                self._evaluando.discard(nombre)
            unidad = "deg" if cota.tipo == "angulo" else "mm"
            expr = re.sub(rf"\b{re.escape(nombre)}\b", f"({valor!r} {unidad})", expr)
        if de_aca:
            nombres = self.valores_parametros()
            self._recalcular(nombres, de_aca)
            return evaluar_expresion(expr, tipo, nombres, estricto, unidad)
        if unidad:
            return evaluar_expresion(expr, tipo, self.valores_parametros(), estricto, unidad)
        return self._evaluar_doc(expr, tipo, True) if estricto else self._evaluar_doc(expr, tipo)

    def _recalcular(self, nombres, cuales):
        for n in cuales:
            p = self.parametro(n)
            valor = self.evaluar(p.expresion, p.tipo, unidad=p.unidad)
            nombres[n] = Magnitud(valor, unidad_de(p.tipo, p.unidad).dim)

    def valores_de_aca(self, texto=None):
        """`valores_parametros`, con las cotas de ESTE boceto y los parámetros que salen de ellas como están ahora: con
        eso se dibujan los textos con {fórmula} (B-2031). Con `texto`, solo lo que citan sus {llaves}: se llama al
        dibujar, y evaluar 150 cotas costaba 9 ms por texto."""
        valores = self.valores_parametros()
        propias = {k.nombre: k for k in self.b.cotas.values() if k.nombre}
        if not propias:
            return valores
        usados = valores.keys() | propias.keys()
        if texto is not None:
            usados = {n for e in expresiones_de_texto(texto) for n in nombres_usados(e)}
        derivados = [n for n in usados - propias.keys() if self._usa_lo_de_aca(n, propias, set())]
        try:
            for n in usados & propias.keys():
                cota = propias[n]
                tipo = _tipo_valor(cota.tipo)
                dim = unidad_de(tipo, "deg" if cota.tipo == "angulo" else "mm").dim
                valores[n] = Magnitud(self.evaluar(n, tipo), dim)
            self._recalcular(valores, derivados)
        except (ErrorExpresion, ErrorBoceto):
            pass                    # una expresión rota la avisa `resolver`; se dibuja con lo que había
        return valores

    def _usa_lo_de_aca(self, nombre, propias, vistos):
        """¿El parámetro del documento se calcula, directa o indirectamente, con una cota de este boceto?"""
        p = self.parametro(nombre)
        if p is None or p.tipo == TEXTO or nombre in vistos:
            return False
        vistos.add(nombre)
        return any(n in propias or self._usa_lo_de_aca(n, propias, vistos) for n in nombres_usados(p.expresion))

    _rechazadas = (None, frozenset())     # B-1663: (generación, cotas que cita el último rechazo)

    def marcar_rechazadas(self, motivo):
        """B-1663: en rojo las cotas que nombra el motivo (o, si nombra otra cosa, las que la usan), hasta que el
        boceto cambie."""
        citados = set(re.findall(r"'([^']+)'", motivo))
        ids = ({i for i, k in self.b.cotas.items() if k.nombre in citados}
               or {i for i, k in self.b.cotas.items() if nombres_usados(k.expresion) & citados})
        self._rechazadas = (self._generacion, frozenset(ids))
        self.update()

    def cotas_en_rojo(self):
        """Las cotas en conflicto y las que el documento rechazó."""
        rojas = set(self.conflictos_sin_esperar()) if self.resultado is not None and not self.resultado.ok else set()
        generacion, rechazadas = self._rechazadas
        return rojas | rechazadas if generacion == self._generacion else rojas

    def valores_cotas(self):
        return {c.id: self.evaluar(c.expresion, _tipo_valor(c.tipo)) for c in self.b.cotas.values()}

    def resolver(self, arrastrado=None, rapido=False, referencia=None, quieta=None, tangentes=()):
        """`rapido` (arrastrar un punto): solo se resuelve la parte de ese punto y sin recontar grados de libertad;
        al soltar se resuelve todo (REN-03: las partes que no cambiaron reusan el resultado anterior). `referencia`,
        `quieta` y `tangentes`: ver `solver.resolver` (B-732, REN-11, FL-20)."""
        try:
            self.b.evaluar_patrones(self.evaluar)
            valores = self.valores_cotas()
        except (ErrorExpresion, ErrorBoceto) as e:
            self.mensaje.emit(f"Expresión inválida en cota o patrón: {e}")
            valores = {}
        if _objetos.expresiones(self.b):      # B-2031: un objeto vectorial con fórmula sigue a la cota que se edita
            try:
                _objetos.evaluar(self.b, lambda v, k: self.evaluar(
                    v, ANGULO if k == "angulo" else ESCALAR if k in ("sx", "sy") else LONGITUD))
            except (ErrorExpresion, ErrorBoceto) as e:
                self.mensaje.emit(str(e))
        self._soltando = None         # B-1530: lo que faltaba acomodar del último arrastre ya no vale
        previo = self.resultado if rapido or arrastrado is None else None
        t0 = time.perf_counter()
        self.resultado = resolver(self.b, valores, arrastrado, previo, referencia=referencia, quieta=quieta,
                                  tangentes=tangentes)
        ms =(time.perf_counter() - t0) * 1000
        r_uso = _ru.activo
        if r_uso is not None and time.monotonic() - getattr(self, "_uso_solver", 0.0) >= 0.5:
            self._uso_solver = time.monotonic()
            r_uso.emitir("boceto_solver", {"estado": self.resultado.estado, "gdl": self.resultado.gdl, "ms": round(ms, 1),
                                           "entidades": len(self.b.curvas), "restricciones": len(self.b.restricciones),
                                           "grupos": self.resultado.grupos})
        self._cache_cortes = {}
        self._indice_inf = None
        if arrastrado is None:
            self._caja_movida = self._puntos_previos = None
            self._generacion += 1
            self._diagnostico_agotado = False
            self._conflictos = [] if self.resultado.ok else None      # None: se diagnostica en otro hilo al pintar
            self._redundantes = None if self.resultado.ok else []     # F5: ídem para lo que sobra (solo si resolvió)
            self.cambio.emit()
            self._notificar_seleccion()
            if self.resultado.ok:      # «ok» con algo aproximado: que se vea, pero no otra vez en cada edición
                if self.resultado.aviso and self.resultado.aviso != self._aviso_dicho:
                    self.mensaje.emit(self.resultado.aviso)
                self._aviso_dicho = self.resultado.aviso
        if rapido:
            self._repintar_movido()
        else:
            self.update()
        return self.resultado

    def _repintar_movido(self):
        """REN-09 (arrastrar un punto): Qt repinta, encima del lienzo, el navegador y el cubo (~7 ms por evento) aunque
        lo movido no pase por debajo. Se pide el repintado de todo el lienzo menos lo que cubren los hermanos de
        encima que no tocan lo que cambió (lo movido, antes y ahora, más un margen). Soltar resuelve todo y repinta todo.
        shortcut: lo que cambia más lejos que el margen (una cota muy alejada) puede quedar viejo bajo un panel hasta soltar."""
        self._repintado_pedido = True
        actual = {i: (q.x, q.y) for i, q in self.b.puntos.items()}
        previo, self._puntos_previos = self._puntos_previos, actual      # el 1.er cuadro del arrastre repinta todo
        hermanos = self._hermanos_encima()
        if previo is None or not hermanos:
            self.update()
            return
        movidos = {i for i, xy in actual.items() if previo.get(i) != xy}
        puntos = [self.a_px(*previo[i]) for i in movidos if i in previo] + [self.a_px(*actual[i]) for i in movidos]
        for c in self.b.curvas.values():
            if movidos.intersection(c.puntos()):
                for poli in self._polilineas(c):
                    puntos += self._poli_px(poli)
        if puntos:
            xs, ys = [q.x() for q in puntos], [q.y() for q in puntos]
            caja = QRect(int(min(xs)), int(min(ys)), int(max(xs) - min(xs)) + 1, int(max(ys) - min(ys)) + 1)
        elif self._caja_movida is not None:
            caja = self._caja_movida      # nada se movió (el punto quedó pegado a un imán): se repinta donde estaba
        else:
            self.update()
            return
        sucia = caja if self._caja_movida is None else caja.united(self._caja_movida)
        self._caja_movida = caja          # el cuadro siguiente borra esto: lo de ahora es lo "de antes" del que viene
        sucia = sucia.adjusted(-MARGEN_REPINTADO_PX, -MARGEN_REPINTADO_PX, MARGEN_REPINTADO_PX, MARGEN_REPINTADO_PX)
        region = QRegion(self.rect())
        for w in hermanos:
            caja_w = QRect(self.mapFromParent(w.pos()), w.size())
            if not caja_w.intersects(sucia):
                region = region.subtracted(QRegion(caja_w))
        self._region_pendiente = region
        self.update(region)

    def _hermanos_encima(self):
        """Widgets visibles apilados sobre el lienzo (mismo padre, creados o subidos después) que lo tapan en parte."""
        padre = self.parentWidget()
        if padre is None:
            return []
        hijos = padre.children()
        despues = hijos[hijos.index(self) + 1:] if self in hijos else []
        return [w for w in despues if isinstance(w, QWidget) and w.isVisible() and not w.isWindow()
                and w.geometry().intersects(self.geometry())]

    def _valores_para_diagnostico(self):
        try:
            return self.valores_cotas()
        except ErrorExpresion:
            return {}

    def _sondear_conflictos(self):
        generacion, caja = self._diagnostico
        if not caja.get("listo"):
            self._t_diagnostico.start(40)
            return
        self._diagnostico = None
        if "error" in caja:
            raise caja["error"]
        if generacion != self._generacion:
            if self._conflictos is None:
                self.conflictos_sin_esperar()           # el boceto cambió mientras tanto: diagnosticar el nuevo estado
            return
        self._diagnostico_agotado = caja["res"] is None     # pasó el tope de tiempo: no se sabe cuál vínculo sobra
        self._conflictos = caja["res"] or []
        self.cambio.emit()
        self.update()
        if self._mostrar_conflictos_al_llegar:
            self._mostrar_conflictos_al_llegar = False
            self.mensaje.emit(self._aviso_conflictos() or "No hay restricciones ni cotas en conflicto.")
            self._nombrar_conflictos()

    def geometria_en_conflicto(self, esperar=True):
        """Puntos y curvas que tocan las restricciones/cotas en conflicto (se dibujan en rojo)."""
        vinculos = {**self.b.restricciones, **self.b.cotas}
        ids = self.conflictos if esperar else self.conflictos_sin_esperar()
        return {e for i in ids if i in vinculos for e in vinculos[i].entidades}

    def texto_conflictos(self, esperar=False):
        """Qué choca, en palabras: «cota d3 = 30, horizontal (5)»; vacío si el boceto está bien. Mientras el diagnóstico
        se calcula (otro hilo) todavía no nombra nada; `esperar=True` lo espera."""
        if self.resultado is None or self.resultado.ok:
            return ""
        ids = self.conflictos if esperar else self.conflictos_sin_esperar()
        if self._conflictos is None:
            return ""
        if self._diagnostico_agotado:
            return "Boceto muy grande: no se puede ver qué choca."
        nombres = self._nombres_de(ids)
        if not nombres:
            return "Hay que quitar o cambiar varios vínculos."
        return f"Chocan: {', '.join(nombres)}. Quitá o cambiá uno para resolverlo."

    def _nombres_de(self, ids):
        nombres = []
        for i in ids:
            if i in self.b.cotas:
                k = self.b.cotas[i]
                nombres.append(f"cota {k.nombre or TIPOS_COTA[k.tipo].lower()} = {k.expresion}")
            elif i in self.b.restricciones:
                nombres.append(f"{TIPOS_RESTRICCION[self.b.restricciones[i].tipo].lower()} ({i})")
        return nombres

    def _nombrar_conflictos(self):
        """H94: «Qué choca» deja a la vista los nombres, uno por renglón (la barra de abajo solo dice cuántos)."""
        texto = self.texto_conflictos()
        nombres = self._nombres_de(self.conflictos_sin_esperar()) if texto else []
        if nombres:
            resto = len(nombres) - 8
            renglones = nombres[:8] + ([f"y {resto} más"] if resto > 0 else [])
            # espacios duros: con la letra grande el aviso se ensancha en vez de partir «= 200» a otro renglón
            renglones = [un_renglon(r, 40).replace(" ", "\xa0") for r in renglones]
            self.conflictos_nombrados.emit("\n".join(["Chocan:" if len(nombres) > 1 else "Choca:", *renglones]), texto)

    def _aviso_conflictos(self):
        """B-1908: lo que dice la barra de abajo, que es angosta (con letra al 150 % entran unas 24 letras): cuántas
        chocan, que ya se ven en rojo. Los nombres salen aparte (`_nombrar_conflictos`) y en el globo del ⚠."""
        texto = self.texto_conflictos()
        ids = self.conflictos_sin_esperar() if texto else ()
        cotas, reglas = sum(i in self.b.cotas for i in ids), sum(i in self.b.restricciones for i in ids)
        if not cotas + reglas:
            return texto
        cosa = "cosa" if cotas and reglas else "cota" if cotas else "regla"
        return (f"Chocan {cotas + reglas} {cosa}s, en rojo." if cotas + reglas > 1 else f"Choca 1 {cosa}, en rojo.")

    def mostrar_conflictos(self):
        """F5 «Qué choca»: lista las restricciones y cotas en conflicto (ya pintadas en rojo)."""
        if self.resultado is not None and not self.resultado.ok and not self.conflictos_sin_esperar() \
                and self._conflictos is None:
            self._mostrar_conflictos_al_llegar = True       # el diagnóstico corre en otro hilo: el mensaje sale al llegar
            texto = "Calculando qué choca…"
            self.mensaje.emit(texto)
            return texto
        texto = self.texto_conflictos() or self.texto_redundantes() or "No hay restricciones ni cotas en conflicto."
        self.mensaje.emit(self._aviso_conflictos() or texto)
        self._nombrar_conflictos()
        self.update()
        return texto

    def redundantes_sin_esperar(self):
        """F5 sin pedir F5: ids de los vínculos que sobran (el boceto está bien resuelto pero sobre-definido). Se
        calculan en otro hilo con «lo último gana», igual que el diagnóstico de conflictos; [] mientras se calcula, y al
        llegar se repinta (borde naranja en el símbolo) y se avisa una vez. No corre arrastrando ni sin vínculos."""
        if self._redundantes is not None or self._arrastre is not None:
            return self._redundantes or []
        if self._diag_red is None and (self.b.restricciones or self.b.cotas):
            caja, generacion, celda = {}, self._generacion, self._gen_celda     # B-1057: el hilo no guarda `self` (un QWidget)
            copia, valores = self.b.copia(), self._valores_para_diagnostico()

            def correr():
                try:
                    time.sleep(0.4)             # sin competir con la ventana mientras se sigue editando (si cambia, se descarta)
                    limite = time.monotonic() + TOPE_DIAGNOSTICO_S
                    caja["res"] = restricciones_redundantes(
                        copia, valores, lambda: generacion != celda[0] or time.monotonic() > limite) \
                        if generacion == celda[0] else None
                except Exception:  # noqa: BLE001 — vía rápida: si falla, no se marca nada (sin avisar)
                    caja["res"] = None
                caja["listo"] = True
            self._diag_red = (generacion, caja)
            threading.Thread(target=correr, daemon=True).start()
            self._t_redundantes.start(40)
        return []

    def _sondear_redundantes(self):
        generacion, caja = self._diag_red
        if not caja.get("listo"):
            self._t_redundantes.start(40)
            return
        self._diag_red = None
        if generacion != self._generacion:
            if self._redundantes is None and self.resultado is not None and self.resultado.ok:
                self.redundantes_sin_esperar()          # el boceto cambió mientras tanto: diagnosticar el nuevo estado
            return
        self._redundantes = caja["res"] or []
        if self._redundantes:
            self.update()
        if set(self._redundantes) != self._sobran_avisado:      # el aviso sale una vez por cambio, no en cada edición
            self._sobran_avisado = set(self._redundantes)
            if self._redundantes:
                self.aviso_suave.emit(self._aviso_sobran(self._redundantes))

    def _nombres_sobran(self, sobran):
        return ", ".join(f"cota {self.b.cotas[i].nombre or TIPOS_COTA[self.b.cotas[i].tipo].lower()}" if i in self.b.cotas
                         else f"{TIPOS_RESTRICCION[self.b.restricciones[i].tipo].lower()} ({i})" for i in sobran)

    def _aviso_sobran(self, sobran):
        """Aviso de 1 renglón (UX-9, ≤ 60 caracteres); el detalle sale con F5 (`texto_redundantes`)."""
        if len(sobran) > 1:
            return f"Sobran {len(sobran)}: borde naranja (F5 dice cuáles)"
        texto = f"Sobra {self._nombres_sobran(sobran)}"
        return texto if len(texto) <= 60 else texto[:59] + "…"

    def texto_redundantes(self):
        """Boceto bien resuelto pero sobre-definido (no hay contradicción): cuáles restricciones y cotas no quitan ningún
        grado de libertad. Las deja elegidas: Supr las borra. Vacío si no sobra ninguna. Se calcula al pedirlo (F5): son
        varios cálculos de rango, demasiados para correrlos en cada cambio."""
        if self.resultado is None or not self.resultado.ok:
            return ""
        sobran = restricciones_redundantes(self.b, self._valores_para_diagnostico())
        if sobran is None:
            return "Demasiadas restricciones para ver cuáles sobran."
        if not sobran:
            return ""
        self.seleccion = list(sobran)
        self._notificar_seleccion()
        return f"Sobra: {self._nombres_sobran(sobran)}. Quedó elegida: Supr la borra."

    def subrestringidas(self):
        """«Ver qué falta fijar» (Fusion: Find Under-Constrained): [(id, texto)] de la geometría que todavía se puede
        mover, o sea la que el solver no marca como determinada ni fija. Vacío si está todo restringido; None si el
        solver no resolvió (H28: con un conflicto no se sabe qué queda libre)."""
        r = self.resultado
        if r is None:
            return []
        if not r.ok:
            return None
        salida = [(c.id, f"{NOMBRES_ENTIDAD.get(c.tipo, c.tipo)} {c.id}")
                  for c in self.b.curvas.values() if c.id not in r.determinadas]
        polos = self.b.polos_ocultos()      # los polos que no se ven de una spline cortada no se ofrecen (B-1672)
        salida += [(p.id, f"punto {p.id}") for p in self.b.puntos.values()
                   if p.id not in r.determinadas and p.id not in polos]
        return salida

    def resaltar(self, ids):
        """Deja elegido `ids` y lleva la vista ahí (una fila de «Ver qué falta fijar»)."""
        self.seleccion = list(ids)
        self._notificar_seleccion()
        self.encuadrar(ids)
        self.update()

    def borrar_ids(self, ids):
        """Borra `ids` en un solo paso de deshacer (la ✕ de una fila de «Ver qué falta fijar»)."""
        self.seleccion = list(ids)
        self.borrar_seleccion()
        self.update()

    @contextlib.contextmanager
    def _marco_como_se_ve(self, refs):
        """Fusion acota el marco del texto tal como se ve (girado o dentro de un grupo). Antes de confirmar, la cota
        se mide y se dibuja en una copia con el marco vinculado: salir con Esc no cambia la receta. Da el error o None."""
        b, refs = self.b, set(refs)
        if not (refs and b.objetos and any(refs & (lados | puntos) and "marco_base" not in b.objetos[oid]
                                  for oid, _t, lados, puntos in _objetos.marcos_editables(b))):
            yield None
            return
        # shortcut: copia el boceto en cada cuadro mientras se acota un marco (~35 ms con 5000 líneas); cachear por _generacion si molesta.
        copia = b.copia()
        try:
            _objetos.vincular_marcos(copia, refs)
        except ErrorBoceto as e:
            yield str(e)
            return
        self.b = copia
        try:
            yield None
        finally:
            self.b = b

    def _clic_cota(self, pos, ent=None):
        tocados = {*self.picks, self.entidad_en(pos) if ent is None else ent} if self.b.objetos else ()
        with self._marco_como_se_ve(tocados) as error:
            if error:
                self.mensaje.emit(error)
                return None
            return super()._clic_cota(pos, ent)

    def _dibujar_cotas(self, p):
        # La cota a medio poner sigue al marco como se ve, igual que al hacer clic.
        with self._marco_como_se_ve(self.picks if self.herramienta == "cota" else ()):
            return super()._dibujar_cotas(p)

    def _presionar_marco(self, pos):
        if any(i in lados for _oid, _t, lados, _pts in _objetos.marcos_editables(self.b) for i in self.seleccion):
            return False  # Elegir una línea no activa las asas del objeto de texto.
        return super()._presionar_marco(pos)

    def _dibujar_capa_curvas(self, p, capa, cuadros):
        elegidos = set(self.seleccion) | set(self.picks)
        if elegidos and self.b.objetos:
            dentro = _objetos.indice(self.b)
            for oid, t, lados, _pts in _objetos.marcos_editables(self.b):
                if t.id == self._texto_oculto or not all(self.b.objetos[k]["visible"] for k in _objetos.ancestros(self.b, oid)):
                    continue
                for i in sorted(lados & elegidos & dentro.keys()):
                    c = self.b.curvas[i]
                    if self._visible(c):
                        color, ancho = self._color_curva(c, (), ())
                        capa.append((i, color.rgba(), ancho, Qt.DashLine, tuple(self._polilineas(c)), None))
        super()._dibujar_capa_curvas(p, capa, cuadros)

    def aplicar_restriccion(self, tipo, ents):
        if tipo == "horizontal_vertical" and len(ents) == 1 and ents[0] in self.b.curvas:
            if any(ents[0] in lados for _oid, _t, lados, _pts in _objetos.marcos_editables(self.b)):
                (x0, y0), (x1, y1) = self.b.primitivas(ents[0])[0][2:]
                tipo = "horizontal" if abs(x1 - x0) >= abs(y1 - y0) else "vertical"
        self._marcos_por_vincular = ents
        try:
            return super().aplicar_restriccion(tipo, ents)
        finally:
            self._marcos_por_vincular = ()

    def aplicar_cambio(self, funcion, operacion=False, anclar=True, quieta=None, tangentes=()):
        """Aplica una modificación. Si deja en conflicto un boceto que estaba bien, se deshace sola.
        Lo que crean las herramientas de dibujo toma el tipo de línea elegido (normal / línea central).
        Con `operacion` (empalme, chaflán, recortar…), si se perdieron restricciones o cotas se avisa
        como Fusion. `quieta`: la figura que no se mueve al cumplir una Concéntrica, Punto medio o Igual (B-657).
        `tangentes`: las entidades de cada Tangente o Curvatura recién agregada (FL-20, `solver.resolver`)."""
        self._terminar_arrastre()      # H26: un cambio en pleno arrastre (Supr, Ctrl+V) no se mezcla con él
        self._cortar_tandas()          # B-1530: ni con lo que aún se acomoda del anterior
        estaba_ok = self.resultado is None or self.resultado.ok
        foto_uso = _foto_uso(self)
        antes = set(self.b.curvas)
        puntos_antes = set(self.b.puntos)
        vinculos = set(self.b.restricciones) | set(self.b.cotas)
        circular = self.cierra_circulo(self.b)         # uno que ya venía así se puede seguir arreglando
        self._instantanea()
        self.b.tomar_avisos()
        con_nombre, sueltas = self._valores_con_nombre(), []
        try:
            refs = getattr(self, "_marcos_por_vincular", ())
            if self.herramienta == "cota" and self._cota_abierta is not None:
                refs = self._cota_abierta[1]
            _objetos.vincular_marcos(self.b, refs)
            funcion()
            if self._post_crear is not None:        # cotas de lo escrito en las cajas de valor
                self._post_crear(sorted(set(self.b.curvas) - antes))
            if anclar and self.herramienta not in MODIFICAN:
                self._anclar_al_origen(set(self.b.puntos) - puntos_antes)
            if con_nombre:
                from ..timeline.operaciones import fijar_cotas_borradas
                sueltas = fijar_cotas_borradas(self.b, con_nombre)
            if anclar and self.herramienta not in MODIFICAN + ("linea", "texto") and set(self.b.puntos) - puntos_antes:
                self._restringir_clics(set(self.b.puntos) - puntos_antes, set(self.b.curvas) - antes)
            if anclar and self.eje and self.herramienta not in MODIFICAN:
                for cid in set(self.b.curvas) - antes:
                    c = self.b.curvas[cid]
                    if not c.construccion and not isinstance(c, Texto):
                        c.eje = True
            for cid in set(self.b.cotas) - vinculos:     # B-1996: lo tecleado al dibujar, ya con la figura unida
                k = self.b.cotas[cid]
                if not k.referencia:
                    self._exigir_sin_circulo(k.expresion, k)
            r = self.resolver(quieta=quieta, tangentes=tangentes)
            if estaba_ok and not r.ok:
                self._restaurar(self.historial.pop())
                self.resolver()
                self.mensaje.emit(r.aviso or "Choca con otra restricción: se deshizo.")
                return False
            if not circular and self.cierra_circulo(self.b):      # B-2033: Terminar lo iba a rechazar recién al final
                self._restaurar(self.historial.pop())
                self.resolver()
                self.mensaje.emit("Referencia circular: no se cambió nada.")
                return False
        except (ErrorBoceto, ErrorExpresion) as e:
            self._restaurar(self.historial.pop())
            self.mensaje.emit(str(e))
            self.update()
            return False
        except Exception:       # H5: algo que no se esperaba no puede dejar el boceto a medio cambiar
            self._restaurar(self.historial.pop())
            self.resolver()
            self.update()
            sys.excepthook(*sys.exc_info())     # queda en los informes de error, como cualquier otro
            self.mensaje.emit("Error inesperado: boceto sin cambios.")
            return False
        if (self._enganche and set(self.b.curvas) - antes and len(self.historial) > 1
                and self.historial[-2] is self._enganche[1] and self._enganche[2] & {c[0] for c in self.clics}):
            # B-1056: la figura y los puntos que se proyectaron para dibujarla son un solo paso de Deshacer
            del self.historial[next((i for i, f in enumerate(self.historial) if f is self._enganche[0]), -2) + 1:]
            self._enganche = None
        self.pila_rehacer.clear()
        self.perfiles_sel = []                     # los índices de perfil dejan de valer al cambiar el boceto
        if foto_uso is not None:
            _diff_uso(self, foto_uso)
        avisos = []
        if operacion and not vinculos <= (set(self.b.restricciones) | set(self.b.cotas)):
            avisos.append(AVISO_BORRADAS)
        if sueltas:         # H13
            avisos.append("Una cota la usaba: quedó con su número." if len(sueltas) == 1
                          else f"{len(sueltas)} cotas la usaban: quedan con su número.")
        avisos += dict.fromkeys(self.b.tomar_avisos())
        if avisos:          # el aviso flotante muestra solo el último: van juntos
            self.aviso.emit(" ".join(avisos))
        return True

    def _valores_con_nombre(self):
        """H13: {nombre: (valor, unidad)} de las cotas, antes de un cambio que puede borrar alguna que otra cita."""
        valores = {}
        for k in self.b.cotas.values():
            if k.nombre:
                with contextlib.suppress(ErrorExpresion, ErrorBoceto, KeyError, ZeroDivisionError):
                    v = self.b.medir(k) if k.referencia else self.evaluar(k.expresion, _tipo_valor(k.tipo))
                    valores[k.nombre] = v, "deg" if k.tipo == "angulo" else "mm"
        return valores

    def _anclar_al_origen(self, puntos_nuevos):
        """Anclaje compartido con los rectángulos de la API. H85: las referencias (origen y ejes, que entran con la cota
        de ángulo) ya son fijas; si se contaban, se anclaba el origen y la figura quedaba suelta."""
        return self.b.anclar_al_origen({p for p in puntos_nuevos if not self.b.puntos[p].proyectado})

    def _polilineas(self, c, pasos=None):
        """Polilíneas (u, v) de una curva (un texto da una por contorno). Con caché por primitiva: con miles de
        curvas, muestrear las splines en cada cuadro tardaba ~1 s y trababa el zoom y el paneo. `pasos` = muestras por
        vuelta; None = según el zoom (B-661: círculos, arcos y elipses redondos de cerca, `pasos_segun_zoom`)."""
        if pasos is None:
            escala = self.px_por_mm()
            return self._polilineas_con(c, lambda p: pasos_segun_zoom(p, escala))
        return self._polilineas_con(c, lambda p: pasos)

    def _polilineas_con(self, c, pasos_de):
        if isinstance(c, Texto) and c.parametro_texto:
            from ..timeline.operaciones import _contenido_texto
            valores = self.valores_parametros()
            if c.parametro_texto in valores:
                contenido = _contenido_texto(c, valores)
                if "{" in contenido:
                    valores = self.valores_de_aca(contenido)
                c = copy.copy(c)
                c.texto = texto_resuelto(contenido, valores)     # una fórmula que ya no da no corta el dibujo
                from ..restricciones import objetos
                prims = primitivas_entidad(c, self.b.coords, curvas=self.b.curvas)
                return [_muestras(p, pasos_de(p)) for p in objetos.aplicar_a_primitivas(self.b, c.id, prims)]
        if isinstance(c, Spline) and c.modo == "ajuste" and not self.b.objetos:
            # RS-X3: interpolar una spline de ajuste cuesta ~25 µs y se hacía en cada cuadro; la clave es todo lo que la
            # define (`primitivas_entidad`): sus puntos, grado, cierre y manijas (punta y curvatura)
            P = self.b.coords
            clave = (c.grado, c.cerrada, tuple(P(q) for q in c.pts), tuple((a, P(b), k) for a, b, k in c.manijas))
            hecho = self._cache_splines.get(c.id)
            if hecho is None or hecho[0] != clave:
                hecho = self._cache_splines[c.id] = (clave, self.b.primitivas(c.id))
            return [_muestras(p, pasos_de(p)) for p in hecho[1]]
        return [_muestras(p, pasos_de(p)) for p in self.b.primitivas(c.id)]

    def geometria_real(self):
        """`Boceto.geometria()` con el contenido de los textos ligados a un parámetro, no el «{Text}» que guardan."""
        from ..timeline.operaciones import _contenido_texto, texto_con_valores
        valores = self.valores_parametros()
        ligados = [(c, c.texto) for c in self.b.curvas.values() if isinstance(c, Texto) and c.parametro_texto in valores]
        try:
            for c, _texto in ligados:
                try:
                    contenido = _contenido_texto(c, valores)
                    c.texto = texto_con_valores(contenido, self.valores_de_aca(contenido))
                except ErrorExpresion:       # un {nombre} que no existe: el paso lo avisa; los demás perfiles siguen
                    pass
            return self.b.geometria()
        finally:
            for c, texto in ligados:
                c.texto = texto

    def _firma_camara(self):
        """Lo que define el paso de coordenadas del boceto a píxeles: si no cambia, lo proyectado sigue valiendo."""
        if self.visor is None:
            return (self.escala, self.centro[0], self.centro[1], self.width(), self.height())
        if self._mvp is None:
            self._camara()
        return (self._mvp.tobytes(), self.visor.width(), self.visor.height(), self.mapa is not None)

    def _revisar_firma(self):
        """Cambió la cámara o el tamaño: lo proyectado ya no vale."""
        firma = self._firma_camara()
        if firma != getattr(self, "_firma_px", None):
            self._firma_px, self._cache_px, self._cache_rala = firma, {}, {}

    def _poli_px(self, puntos):
        # Con la cámara quieta (repintar por el hover, una selección…) se reusa lo proyectado. Solo se guardan las
        # tuplas (las muestras cacheadas de `_muestras`, que no cambian); la entrada retiene la tupla: su id no se recicla.
        self._revisar_firma()
        hecho = self._cache_px.get(id(puntos))
        if hecho is not None and hecho[0] is puntos:
            return hecho[1]
        if self.visor is None:               # boceto 2D: la cuenta de a_px en línea (se hace miles de veces)
            s, cx, cy = self.escala, self.centro[0], self.centro[1]
            w2, h2 = self.width() / 2, self.height() / 2
            poli = [QPointF((x - cx) * s + w2, h2 - (y - cy) * s) for x, y in puntos]
        else:
            uv = np.asarray(puntos, dtype=float).reshape(-1, 2)
            if self.mapa is not None:
                from ..nucleo.envolver import densificar
                uv = densificar(uv, self._paso_de_cara())
            x, y = self._uv_px(uv)
            poli = [QPointF(a, b) for a, b in zip(x.tolist(), y.tolist(), strict=True)]
        if isinstance(puntos, tuple):
            if len(self._cache_px) > 20000:
                self._cache_px.clear()
            self._cache_px[id(puntos)] = (puntos, poli)
        return poli

    def _poli_rala(self, puntos):
        """H55: lo de `_poli_px` sin los puntos a menos de 2 px del anterior (trazarlos costaba el doble y no se ven).
        Solo para trazar curvas: medir y elegir usa la entera."""
        self._ralear((puntos,))
        return self._cache_rala[id(puntos)][1]

    def _ralear(self, polis):
        """Deja en `_cache_rala` cada polilínea de `polis` en píxeles y raleada. Las que faltan se proyectan juntas:
        de a una, mover la vista gastaba tres cuartos del cuadro en esto (H55)."""
        self._revisar_firma()
        faltan = [m for m in polis if (h := self._cache_rala.get(id(m))) is None or h[0] is not m]
        if not faltan:
            return
        if len(self._cache_rala) > 20000:
            self._cache_rala, faltan = {}, list(polis)
        if self.mapa is None:
            uv = np.fromiter(chain.from_iterable(chain.from_iterable(faltan)), float).reshape(-1, 2)
            x, y = (a.tolist() for a in self._uv_px(uv))
            fines = list(accumulate(map(len, faltan)))
            px = [(x[i:j], y[i:j]) for i, j in zip([0, *fines], fines, strict=False)]
        else:                                # P-552: sobre la cara cada una se densifica aparte
            px = [([q.x() for q in poli], [q.y() for q in poli]) for poli in map(self._poli_px, faltan)]
        for m, (xs, ys) in zip(faltan, px, strict=True):
            n = len(xs)
            quedan = range(n)
            if n > 3:
                pocos, u0, v0 = [0], xs[0], ys[0]
                for k in range(1, n - 1):
                    u, v = xs[k], ys[k]
                    if (u - u0) * (u - u0) + (v - v0) * (v - v0) >= 4.0:
                        pocos.append(k)
                        u0, v0 = u, v
                pocos.append(n - 1)
                if len(pocos) > 3:           # una figura de pocos píxeles, entera: rala se vería como una raya o nada
                    quedan = pocos
            self._cache_rala[id(m)] = (m, [QPointF(xs[k], ys[k]) for k in quedan])

    def _visible(self, c):
        return not ((c.construccion and not self.mostrar["construccion"])
                    or (c.proyectada and not self.mostrar["proyectadas"]) or c.id in self.copias_en_edicion
                    or self.b.objetos and _suelta_aislada(self.b, c.id)
                    or self.b.props_curvas.get(c.id, {}).get("visible", True) is False)     # H-69: curva oculta

    def _ocultos(self):
        """(curvas, puntos) que no se ven —construcción o proyectadas apagadas, o las copias de un patrón que se
        edita (BOC-60)—: tampoco se pueden capturar. Las esquinas filosas de una estrella redondeada (BOC-84) tampoco:
        no se dibujan, así que la ventana, el clic y la captura no las eligen."""
        virtuales = frozenset(self._vertices_virtuales_estrella() or ()) | self.b.polos_ocultos()
        if self.mostrar["construccion"] and self.mostrar["proyectadas"] and not self.copias_en_edicion and not self.b.objetos \
                and not self.b.props_curvas:
            return frozenset(), virtuales
        curvas = {c.id: c for c in self.b.curvas.values() if not self._visible(c)}
        vistos = {p for c in self.b.curvas.values() if c.id not in curvas for p in c.puntos()}
        ocultos = {p for c in curvas.values() for p in c.puntos()}
        ocultos |= {p.id for p in self.b.puntos.values() if p.proyectado and not self.mostrar["proyectadas"]}
        ocultos |= {i for i in self.copias_en_edicion if i in self.b.puntos}
        ocultos.discard(Boceto.ORIGEN)  # la referencia del origen se sigue dibujando con esas capas apagadas
        if self.b.objetos:
            from ..restricciones import objetos
            internos = {p for cid in objetos.indice(self.b) for p in self.b.curvas[cid].puntos()}
            return frozenset(curvas), frozenset(ocultos - vistos | internos | virtuales)
        return frozenset(curvas), frozenset(ocultos - vistos | virtuales)

    def _clave_geometria(self):
        """Cambia cada vez que se resuelve el boceto o crece: las cachés de ayudas de dibujo se rearman solas. Lleva el
        resultado mismo y no su `id`: mientras la clave viva, Python no puede darle ese id a otro (REN-03b)."""
        return self.resultado, len(self.b.puntos), len(self.b.curvas)

    def _puntos_en_px(self):
        """(ids, x, y): todos los puntos del boceto en píxeles con un solo producto de matrices (un `a_px` por punto
        costaba 20 ms por movimiento del ratón con 3000 líneas)."""
        clave = self._clave_geometria()
        if self._puntos_np is None or self._puntos_np[0] != clave:
            xy = np.array([(p.x, p.y) for p in self.b.puntos.values()], dtype=float).reshape(-1, 2)
            self._puntos_np = (clave, np.array(list(self.b.puntos), dtype=int), xy)
        _, ids, uv = self._puntos_np
        return (ids, *self._uv_px(uv))

    def _uv_px(self, uv):
        """(x, y) en píxeles de un array (n, 2) de coordenadas del boceto, en bloque: como `a_px` con un solo producto de
        matrices (punto a punto: 5 µs por punto). Lo que queda detrás de la cámara va a -1e5."""
        if self.visor is None:
            return ((uv[:, 0] - self.centro[0]) * self.escala + self.width() / 2,
                    self.height() / 2 - (uv[:, 1] - self.centro[1]) * self.escala)
        if self._mvp is None:
            self._camara()
        pl = self.plano
        p3 = self.mapa.a_cara(uv) if self.mapa is not None else pl.origen + uv[:, :1] * pl.u + uv[:, 1:] * pl.v
        c = np.hstack([p3, np.ones((len(uv), 1))]) @ self._mvp.T
        w = c[:, 3]
        delante = w > 1e-9
        w = np.where(delante, w, 1.0)
        return (np.where(delante, (c[:, 0] / w + 1) / 2 * self.visor.width(), -1e5),
                np.where(delante, (1 - c[:, 1] / w) / 2 * self.visor.height(), -1e5))

    def _segmentos_uv(self):
        """(ids de curva, a, b): los segmentos de las polilíneas de todas las curvas menos los textos, en coordenadas del
        boceto, con caché por geometría (RS-X3: el hover los mide todos juntos con numpy)."""
        clave = self._clave_geometria()
        if getattr(self, "_segs_uv", None) is None or self._segs_uv[0] != clave:
            ids, a, b = [np.zeros(0, int)], [np.zeros((0, 2))], [np.zeros((0, 2))]
            for c in self.b.curvas.values():
                if isinstance(c, Texto):
                    continue
                for poli in self._polilineas(c, 48):
                    q = np.asarray(poli, dtype=float).reshape(-1, 2)
                    ids.append(np.full(max(len(q) - 1, 0), c.id))
                    a.append(q[:-1])
                    b.append(q[1:])
            ids, a, b = np.concatenate(ids), np.concatenate(a), np.concatenate(b)
            if self.mapa is not None and len(a):        # P-552: tocar una recta de la hoja = tocar su arco en la cara (un solo paso)
                from ..nucleo.envolver import partir_segmentos
                a, b, de = partir_segmentos(a, b, self._paso_de_cara(), con_indice=True)
                ids = ids[de]
            self._segs_uv = (clave, ids, a, b)
        return self._segs_uv[1:]

    def _tramos_fuera(self):
        """(a, b) en la hoja: los tramos de curvas visibles (también los contornos de un texto) que se salen de la caja de la
        cara, o None. El lienzo va encima del visor y tapaba su capa roja con el verde de lo fijo (B-1377). Con caché por
        geometría y caja."""
        if self.mapa is None or self.caja_hoja is None:
            return None
        invisibles = self._ocultos()[0]       # ocultar una curva cambia lo que está fuera aunque la geometría sea la misma
        clave = (self._clave_geometria(), self.caja_hoja, id(self.mapa), invisibles)
        if getattr(self, "_fuera_cache", (None,))[0] == clave:
            return self._fuera_cache[1]
        from ..nucleo.envolver import fuera_de_caja, partir_segmentos
        ids, a, b = self._segmentos_uv()
        ocultas = invisibles | {c.id for c in self.b.curvas.values() if c.construccion}
        quedan = ~np.isin(ids, list(ocultas))
        a, b = a[quedan], b[quedan]
        for c in self.b.curvas.values():        # `_segmentos_uv` no trae los textos
            if isinstance(c, Texto) and c.id not in ocultas:
                for poli in self._polilineas(c, 48):
                    q = np.asarray(poli, dtype=float).reshape(-1, 2)
                    if len(q) >= 2:
                        t0, t1 = partir_segmentos(q[:-1], q[1:], self._paso_de_cara())
                        a, b = np.vstack([a, t0]), np.vstack([b, t1])
        mal = fuera_de_caja(a, b, self.caja_hoja)
        self._fuera_cache = (clave, (a[mal], b[mal]) if mal.any() else None)
        return self._fuera_cache[1]

    def _segmentos_px(self):
        """(ids, s): los segmentos de `_segmentos_uv` en píxeles, s = (n, 4) con ax ay bx by, guardados mientras no
        cambien la geometría ni la vista (R9: proyectarlos en cada movimiento del ratón era un tercio del hover)."""
        ids, a, b = self._segmentos_uv()
        if self.visor is not None and self._mvp is None:
            self._camara()
        objetos = (ids, self._mvp, self.plano)          # se comparan por identidad, como `_a_px_m`
        valores = ((self.visor.width(), self.visor.height()) if self.visor is not None
                   else (tuple(self.centro), self.escala, self.width(), self.height()))
        viejo = getattr(self, "_segs_px", None)
        if viejo is None or any(x is not y for x, y in zip(viejo[0], objetos, strict=True)) or viejo[1] != valores:
            (ax, ay), (bx, by) = self._uv_px(a), self._uv_px(b)
            self._segs_px = (objetos, valores, np.ascontiguousarray(np.column_stack([ax, ay, bx, by]), dtype=float))
        return ids, self._segs_px[2]

    def _punto_cercano(self, pos, excluir=None, radio_px=TOL_PUNTO):
        ids, x, y = self._puntos_en_px()
        if not len(ids):
            return None
        d = np.hypot(x - pos.x(), y - pos.y())
        if excluir is not None:
            d[np.isin(ids, excluir)] = np.inf
        ocultos = self._ocultos()[1]
        if ocultos:
            d[np.isin(ids, list(ocultos))] = np.inf
        i = int(np.argmin(d))
        return int(ids[i]) if d[i] < radio_px else None

    def _curva_cercana(self, pos, radio_px=6.0, tipos=None, interior=False):
        mejor, dmin = None, radio_px
        dentro = ()
        if self.b.objetos and tipos != ("texto",):
            from ..restricciones import objetos
            dentro = objetos.indice(self.b)

        def valida(c):
            return (self._visible(c) and not (tipos and c.tipo not in tipos)
                    and (isinstance(c, Texto) or c.id not in dentro))
        ids, s = self._segmentos_px()       # RS-X3 y R9: todos los segmentos de una vez (no los textos)
        for i, d in zip(*_segmentos_cercanos(s, pos.x(), pos.y(), dmin), strict=True):
            c = self.b.curvas[int(ids[i])]  # el más cercano de las curvas que valen (R9: solo se miran las cercanas)
            if valida(c):
                mejor, dmin = c.id, float(d)
                break
        for c in self.b.curvas.values():
            if not (isinstance(c, Texto) or interior and isinstance(c, Circulo)) or not valida(c):
                continue
            if interior and isinstance(c, Circulo) and radio_px * 0.8 < dmin:
                # círculo chico (un agujero): también se agarra desde adentro, cediendo ante lo que esté más cerca
                centro = self.a_px(*self.b.coords(c.centro))
                r_px = self.b.radio(c.id) * self.px_por_mm()
                if r_px <= RADIO_INTERIOR_PX and math.hypot(pos.x() - centro.x(), pos.y() - centro.y()) <= r_px:
                    mejor, dmin = c.id, radio_px * 0.8
            if not isinstance(c, Texto):
                continue
            xs, ys = [], []
            for poli in self._polilineas(c, 48):
                px = self._poli_px(poli)
                d = min(_dist_px(pos, a, b) for a, b in zip(px, px[1:], strict=False))
                if d < dmin:
                    mejor, dmin = c.id, d
                xs += [q.x() for q in px]
                ys += [q.y() for q in px]
            if xs and min(xs) - radio_px <= pos.x() <= max(xs) + radio_px                     and min(ys) - radio_px <= pos.y() <= max(ys) + radio_px and radio_px * 0.9 < dmin:
                mejor, dmin = c.id, radio_px * 0.9      # dentro de la caja del texto: cede ante lo que esté más cerca
            if xs and min(xs) <= pos.x() <= max(xs) and min(ys) <= pos.y() <= max(ys):
                # clic sobre la tinta de una letra: el texto gana (B-187), aunque la curva de abajo cruce la letra
                cruces = 0
                for poli in self._polilineas(c, 48):
                    px = self._poli_px(poli)
                    for a, b in zip(px, px[1:], strict=False):
                        if (a.y() > pos.y()) != (b.y() > pos.y()) and pos.x() < a.x() + (pos.y() - a.y()) * (b.x() - a.x()) / (b.y() - a.y()):
                            cruces += 1
                if cruces % 2 == 1:
                    mejor, dmin = c.id, -1.0

        return mejor

    def entidad_en(self, pos):
        if (self.herramienta in ("seleccionar", "cota") or self.herramienta in RESTRICCIONES_HERRAMIENTA
                ) and not self.objetos.modo_perfiles:
            mejor, distancia = None, 6.0
            for oid, t, lados, _pts in _objetos.marcos_editables(self.b):
                if t.id == self._texto_oculto or not all(self.b.objetos[k]["visible"] for k in _objetos.ancestros(self.b, oid)):
                    continue
                for lado in sorted(lados):
                    c = self.b.curvas[lado]
                    if not self._visible(c):
                        continue
                    a, b = (self.a_px(*q) for q in self.b.primitivas(lado)[0][2:])
                    if self.herramienta != "seleccionar":
                        for pid, q in zip(c.puntos(), (a, b), strict=True):
                            if math.hypot(q.x() - pos.x(), q.y() - pos.y()) < TOL_PUNTO:
                                return pid
                    d = _dist_px(pos, a, b)
                    if d < distancia:
                        mejor, distancia = lado, d
            if mejor is not None:
                return mejor
        if self.herramienta == "seleccionar":
            if self.objetos.modo_perfiles:
                return None
            oid = self.objetos.en(pos)
            if oid is not None:
                return oid
        # El origen se dibuja aunque todavía no lo haya citado ninguna restricción o cota.
        origen = self.a_px(0, 0)
        if math.hypot(pos.x() - origen.x(), pos.y() - origen.y()) < TOL_PUNTO:
            self.b.asegurar_referencias([Boceto.ORIGEN])
        pid = self._punto_cercano(pos)
        return pid if pid is not None else self._curva_cercana(pos, interior=True)

    def _plano_perfiles(self):
        from ..nucleo import geometria as geo
        return self.plano if self.plano is not None else geo.Plano("XY")

    def _perfiles(self):
        """Perfiles del boceto en el orden de `detectar_boceto` (el mismo índice que `profile` en la API). Con caché por
        geometría en el núcleo: repetir la consulta sin cambios no vuelve a partir caras."""
        from ..nucleo.perfiles import detectar_boceto
        self._perfiles_fallaron = False
        try:
            return detectar_boceto(self.b, self._plano_perfiles(), self.geometria_real())
        except Exception:  # noqa: BLE001 — un boceto a medio dibujar no debe romper la selección
            self._perfiles_fallaron = True
            return []

    def perfil_en(self, pos):
        """Índice del perfil (región cerrada) bajo `pos`, o None. Si hay varios (una letra sobre un disco), el más chico."""
        from .manipuladores import punto_en_cara
        p3 = self._plano_perfiles().a_3d(*self.a_mm(pos))
        dentro = [(p.area, i) for i, p in enumerate(self._perfiles()) if punto_en_cara(p.cara, p3, 1e-7)]
        return min(dentro)[1] if dentro else None

    def perfiles_seleccionados(self):
        """Perfiles elegidos con clic en el editor (objetos `Perfil` del núcleo: cara, área, centroide, firma)."""
        todos = self._perfiles()
        return [todos[i] for i in self.perfiles_sel if i < len(todos)]

    def _clic_perfil(self, pos):
        if self.herramienta != "seleccionar":
            return
        if self.b.objetos and not self.objetos.modo_perfiles and any(
                camino.boundingRect().contains(pos) for camino, _borde in self.objetos._datos().values()):
            return  # el vacío entre trazos de un recurso no cambia implícitamente a selección CAD
        i = self.perfil_en(pos)
        if i is None:
            if self._perfiles_fallaron:              # H115: que el clic no quede mudo
                self.mensaje.emit("No se pudieron calcular los perfiles.")
            return
        if i in self.perfiles_sel:            # con Ctrl o Mayús, un segundo clic lo quita
            self.perfiles_sel.remove(i)
        else:
            self.perfiles_sel.append(i)
        self._notificar_seleccion()
        self.update()

    def _base_inferencia(self):
        """Desde dónde se mide el segmento en curso (la última pulsación), o None si la herramienta no tiene base."""
        return self.clics[-1][1] if self.clics and self.herramienta not in ("circulo_3p",) else None

    def _inferir(self, xy, base, excluidos, previa):
        """Ayudas bajo el cursor según los ajustes. Con una bloqueada (Flecha arriba), el cursor sigue su guía."""
        a = self.ajustes_inf
        if self._inf_bloqueo is not None and len(self.clics) != self._inf_bloqueo_clics:
            self._inf_bloqueo = None
        if self._inf_bloqueo is not None:
            self.inf_lista = [proyectar_bloqueo(self._inf_bloqueo, xy)]
            return self.inf_lista[0]
        if self._indice_inf is None or self._indice_inf.b is not self.b or self._indice_clave != self._clave_geometria():
            self._indice_inf, self._indice_clave = Indice(self.b, self._indice_inf), self._clave_geometria()
        # Paralela/perpendicular/colineal e igual mueven el punto sobre un rayo desde la base: valen para el segmento de
        # una Línea (BOC-48: también el de la línea de punto medio y el primer lado del rectángulo 3p, donde no
        # deforman nada). Igual compara el largo con otras líneas, o el radio de un círculo o arco con centro.
        # (BOC-33) Con la base en el centro de un círculo o arco, el cursor fija el radio.
        h, n = self.herramienta, len(self.clics)
        centro = h in ("circulo", "arco_centro") and n == 1
        quitar = []
        if not (h == "linea" or (h in ("linea_medio", "rectangulo_3p") and n == 1)):
            quitar.append("paralela")
        if not (h == "linea" or centro):
            quitar.append("igual")
        tipos = tuple(t for t in a["tipos"] if t not in quitar)
        # Alternar con Espacio elige una de las ambiguas: sin histéresis, o la activa volvería siempre al primer lugar.
        lista = inferencias(self.b, xy, a["sensibilidad_px"] / self.px_por_mm(), base=base, excluir=excluidos,
                            coincidente=bool(self._modificadores_raton & Qt.ShiftModifier),
                            angulo_tol=TOL_INFERENCIA, previa=None if self._inf_alt else previa, tipos=tipos,
                            indice=self._indice_inf, extra=[c[1] for c in self.clics[:-1]], centro=centro)
        claves = [i.clave() for i in lista]
        if claves != self._inf_claves:
            self._inf_alt, self._inf_claves = 0, claves
        self.inf_lista = lista
        return lista[self._inf_alt % len(lista)] if lista else None

    def _punto_del_modelo(self, pos):
        """B-1056: el punto del modelo bajo el cursor (de otro boceto, vértice, medio o centro de arista, origen o punto
        de construcción) proyectado al plano del boceto, como `Inferencia` con su referencia en `ref_modelo`; None si no
        hay. Al hacer clic se proyecta de verdad (`proyectar_punto_modelo`) y queda ligado al modelo."""
        if self.visor is None or self.plano is None or self.mapa is not None:      # P-552: sobre la cara no se proyecta a la hoja
            return None
        from ..restricciones.inferencia import Inferencia
        from ..timeline.enganche import CLASE_PUNTO
        from .triada3d import modelo_de_la_vista
        modelo = modelo_de_la_vista(self.visor, self)
        if modelo is None:
            return None
        o, d = self.visor.rayo(pos)
        for e in modelo.buscar(o, d, TOL_PX / max(self.px_por_mm(), 1e-9), solo_puntos=True):
            if e.clase == CLASE_PUNTO:
                inf = Inferencia(e.tipo, tuple(map(float, self.plano.a_uv(e.punto))), None, None, [], e.etiqueta,
                                 e.distancia, CLASE_PUNTO, (e.clave(),))
                inf.ref_modelo = e.ref
                return inf
        return None

    def proyectar_punto_modelo(self, inf):
        """Proyecta al boceto el punto del modelo de `inf` (`_punto_del_modelo`), ligado si «Vínculo de proyección»
        está prendido, en un paso de deshacer (`aplicar_cambio` lo junta con la figura que lo usa). Devuelve el id del
        punto o None."""
        ya = next((i for i, p in self.b.puntos.items() if math.dist((p.x, p.y), inf.xy) < 1e-6), None)
        if ya is not None:
            return ya                          # ya hay un punto justo ahí (vista inclinada): no se duplica
        origen = {"modo": "project", "refs": [inf.ref_modelo]} if self.opciones["vinculo_proyeccion"] else None
        ids = []
        if not self.aplicar_cambio(lambda: ids.extend(self.b.agregar_proyeccion([], [inf.xy], False, origen)),
                                   anclar=False) or not ids:
            return None
        if self.herramienta == "punto":
            return ids[0]                      # ahí el punto es la figura: tiene su propio paso de Deshacer
        previa = self._enganche
        seguida = previa is not None and len(self.historial) > 1 and self.historial[-2] is previa[1]
        self._enganche = (previa[0] if seguida else self.historial[-1], self.historial[-1],
                          (previa[2] if seguida else set()) | {ids[0]})
        return ids[0]

    def _ajustar(self, pos, excluir=None, base=None):
        """Punto existente y origen primero; después ajustes a objetos, alineaciones, H/V y rejilla."""
        previa = self.inf_actual
        self.inf_actual = self.inferencia = None
        self.inf_lista = []
        excluir = [] if excluir is None else [excluir, *self._acompanan_a(excluir)]
        pid = self._punto_cercano(pos, excluir)
        if pid is not None:
            xy = self.b.coords(pid)
            if (self.herramienta == "linea" and base is not None and self.ajustes_inf["inferencias"]
                    and self.ajustes_inf["restricciones_auto"]
                    and not self._modificadores_raton & Qt.ControlModifier):
                # B-539: al cerrar en un punto que ya existe, Fusion también pone la perpendicular (o la paralela)
                excluidos = [*self._ocultos()[0], self._ultima_linea]
                self._inferir(xy, base, excluidos, previa)
                self.inf_actual = next((replace(i, restriccion=i.restriccion[:2]) for i in self.inf_lista
                                        if i.tipo in ("perpendicular", "paralela")), None)
                self.inf_lista = [self.inf_actual] if self.inf_actual else []
            return pid, xy
        o = self.a_px(0.0, 0.0)
        if math.hypot(o.x() - pos.x(), o.y() - pos.y()) < TOL_PX:
            return None, (0.0, 0.0)                     # el origen del boceto también engancha
        if (self.herramienta not in PICKS and self.herramienta != "seleccionar" and self.fase not in ("seleccion", "eje")
                and self.ajustes_inf["inferencias"] and not self._modificadores_raton & Qt.ControlModifier):
            externo = self._punto_del_modelo(pos)
            if externo is not None:                     # B-1056: un punto del modelo, proyectado (Fusion: auto project)
                self.inf_actual = externo
                return None, externo.xy
        x, y = self.a_mm(pos)
        excluidos = [*excluir, *self._ocultos()[0]]
        if self.herramienta == "linea" and self.clics and self._ultima_linea is not None:
            excluidos.append(self._ultima_linea)
        # Ctrl mantenido apaga las ayudas un momento (como Fusion); en Seleccionar solo ayudan al arrastrar; al elegir
        # geometría o el eje (Simetría, Empalme…) no hay punto que ajustar, solo qué tocar.
        ayuda = (self.ajustes_inf["inferencias"] and not self._modificadores_raton & Qt.ControlModifier
                 and self.fase not in ("seleccion", "eje") and self.herramienta not in PICKS
                 and (self.herramienta != "seleccionar" or self._arrastre is not None))
        if ayuda:
            self.inf_actual = self._inferir((x, y), base, excluidos, previa)
        if self.inf_actual is not None:
            if not self.ajustes_inf["restricciones_auto"]:
                self.inf_actual = replace(self.inf_actual, restriccion=None)
            elif self.inf_actual.restriccion in (("horizontal",), ("vertical",)):
                self.inferencia = self.inf_actual.tipo
            return None, self.inf_actual.xy
        if self.ajustar_grilla:
            s = self.paso_grilla()
            x, y = round(x / s) * s, round(y / s) * s
        return None, (x, y)
