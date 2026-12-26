"""LienzoDibujoMixin: métodos del lienzo por tema."""

from . import boceto_plugins, colores_boceto, iconos, iconos_tema
from .campo_medida import literal
from .editor_boceto_comun import (_es_numero, pasos_segun_zoom, circunferencia_3_puntos,
    Boceto,
    COMANDO_PROYECCION,
    Conica,
    ESCALAR,
    ErrorBoceto,
    ErrorExpresion,
    ICONO_RESTRICCION,
    LADO_SIMBOLO,
    NOMBRES_ENTIDAD,
    PATRON,
    QColor,
    QFontMetricsF,
    QPainter,
    QPen,
    QPointF,
    QPolygonF,
    QRectF,
    QTimer,
    QWidget,
    Qt,
    RELACION_ENTRE_DOS,
    SPLINES,
    Spline,
    TRANSFORMAR,
    Texto,
    _tenido,
    _unitario,
    _vertices_poligono,
    dibujar_casilla,
    dominio,
    color_lienzo,
    evaluar_primitiva,
    formato,
    mas_cercano,
    math,
    np,
    puntos_primitiva,
    temas,
    vertices_estrella,
)

from ..restricciones.boceto_crear import contorno_estrella_redondeado, redondeos_estrella

# B-1056: los tipos de enganche que son un punto del modelo (`timeline/enganche.py`): se resaltan llenos
_PUNTOS_MODELO = ("centro", "extremo", "punto", "vertice", "origen", "construccion")


class _Ocupadas:
    """Cajas ya ocupadas por textos e íconos, en una grilla de celdas: `choca` mira solo las de las celdas que toca la
    caja (antes, todas contra todas: 1 millón de comparaciones por arrastre con 100 cotas)."""
    CELDA = 64.0                                       # px

    def __init__(self, cajas):
        self.celdas = {}
        for caja in cajas:
            self.agregar(caja)

    def _claves(self, caja):
        c = self.CELDA
        x0, x1, y0, y1 = caja.left(), caja.right(), caja.top(), caja.bottom()
        if not math.isfinite(x0 + x1 + y0 + y1):
            return ()                                  # NaN o infinito: no ocupa ni choca (como `intersects`)
        return [(i, j) for i in range(math.floor(x0 / c), math.floor(x1 / c) + 1)
                for j in range(math.floor(y0 / c), math.floor(y1 / c) + 1)]

    def agregar(self, caja):
        for k in self._claves(caja):
            self.celdas.setdefault(k, []).append(caja)

    def tocadas(self, caja):
        """Las cajas ocupadas que pisan `caja` (una puede salir más de una vez)."""
        celdas = self.celdas
        for k in self._claves(caja):
            for o in celdas.get(k, ()):
                if caja.intersects(o):
                    yield o

    def choca(self, caja):
        return next(self.tocadas(caja), None) is not None


def _esquivar(caja, paso, ocupadas, lienzo):
    """Cuánto correr el texto `caja` para que no pise nada: de a `paso` hacia afuera. Si en su lugar se veía, no sale del
    `lienzo` (B-2089): prueba también hacia adentro y, sin hueco, queda donde estaba."""
    if not ocupadas.choca(caja):
        return QPointF()
    visible = lienzo.contains(caja.center())
    for sentido in (1, -1) if visible else (1,):
        for k in range(1, 21):
            corre = paso * (sentido * k)
            prueba = caja.translated(corre)
            if (not visible or lienzo.contains(prueba)) and not ocupadas.choca(prueba):
                return corre
    return QPointF() if visible else paso * 20


def _rotulo(caja, w, h, giro):
    """El fondo de un texto de cota como rectángulo girado: (centro x, y, medio ancho, medio alto, coseno, seno)."""
    a = math.radians(giro)
    return caja.center().x(), caja.center().y(), w / 2 + 3, h / 2 + 2, math.cos(a), math.sin(a)


def _apartar(rotulo, caja, puestas):
    """B-1998: cuánto correr `rotulo` (con su caja recta `caja`) para que no pise los de `puestas` (`_Ocupadas` de
    cajas rectas, {id(caja): rótulo}, cada uno en su lugar propio). Suma, por cada uno que pisa, lo justo para
    separarse en la dirección que une sus centros, hasta su propio largo. Cada parte crece desde cero y no cambia de
    lado, así que con el zoom no salta; dos textos quedan separados y muchos apiñados, encimados cerca de su cota."""
    ocupadas, datos = puestas
    cx, cy, mw, mh, ux, uy = rotulo
    x = y = 0.0
    vistas = set()                                        # una caja grande sale una vez por celda
    for otra in ocupadas.tocadas(caja):
        if id(otra) in vistas:
            continue
        vistas.add(id(otra))
        ox, oy, ow, oh, vx, vy = datos[id(otra)]
        rx, ry = cx - ox, cy - oy
        paralelo, cruzado = abs(ux * vx + uy * vy), abs(ux * vy - uy * vx)
        ejes = ((ux, uy, mw + ow * paralelo + oh * cruzado), (-uy, ux, mh + ow * cruzado + oh * paralelo),
                (vx, vy, ow + mw * paralelo + mh * cruzado), (-vy, vx, oh + mw * cruzado + mh * paralelo))
        if any(abs(rx * nx + ry * ny) >= junto for nx, ny, junto in ejes):
            continue                                      # hay un eje que los separa: no se pisan
        d = math.hypot(rx, ry)
        dx, dy = (rx / d, ry / d) if d > 1e-6 else (0.0, 1.0)
        paso = 0.5 + min((junto - (rx * nx + ry * ny) * math.copysign(1, s)) / abs(s)
                         for nx, ny, junto in ejes if abs(s := dx * nx + dy * ny) > 1e-6)
        x, y = x + dx * paso, y + dy * paso
    largo, tope = math.hypot(x, y), 2 * (mw + mh)
    if largo > tope:
        x, y = x * tope / largo, y * tope / largo
    return QPointF(x, y)


def icono(*args, **kwargs):
    from . import editor_boceto
    return editor_boceto.icono(*args, **kwargs)


class LienzoDibujoMixin:
    def _circulo_vista(self, centro, r):
        """Polilínea de la vista previa de un círculo, con las muestras que pide el zoom (B-661)."""
        n = pasos_segun_zoom(("circulo", None, centro, r), self.px_por_mm())
        return [(centro[0] + r * math.cos(2 * math.pi * i / n), centro[1] + r * math.sin(2 * math.pi * i / n))
                for i in range(n + 1)]

    def paintEvent(self, _):
        self._region_pendiente = None
        self._camara()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.visor is None:
            self._fondo_2d(p)
        elif self.mostrar["rejilla"]:
            self._numeros_rejilla(p)
        res = self.resultado
        determinadas = res.determinadas if res is not None else frozenset()
        fijos = self.b.puntos_fijos()
        # lo pegado al origen se ve como restringido (blanco), no como "fijo" (verde), igual que en Fusion
        en_origen = {e for r in self.b.restricciones.values() if r.tipo == "fijo" and r.datos.get("origen")
                     for e in r.entidades}
        fijos_verdes = fijos - en_origen
        en_conflicto = self.geometria_en_conflicto(esperar=False) if res is not None and not res.ok else set()
        self._dibujar_perfiles(p)
        ocultos = set()
        from ..restricciones import objetos
        internas = objetos.indice(self.b) if self.b.objetos else {}
        puntos_internos = {p for cid in internas for p in self.b.curvas[cid].puntos()}
        solo_auto, puntos_auto = self.b.ocultos_por_proyeccion_auto()    # no se dibujan (como Fusion)
        puntos_auto = puntos_auto | self._vertices_virtuales_estrella() | self.b.polos_ocultos()
        quietas = determinadas | en_origen        # RS-X3: una vez (por curva era cuadrático con miles de curvas)
        capa = []                                 # lo que se dibuja de cada curva: ver `_dibujar_capa_curvas`
        oscuro, escala = self._oscuro(), self.px_por_mm()       # H55: una vez por cuadro, no por curva
        def pasos_de(prim):
            return pasos_segun_zoom(prim, escala)
        encima = None                             # H55: la curva bajo el mouse se resalta sobre esa imagen
        for c in self.b.curvas.values():
            if c.id in internas:
                continue
            if c.id == self._texto_oculto or c.id in solo_auto:
                continue                     # se está editando: se ve la vista previa en vivo
            if not self._visible(c):
                ocultos.update(c.puntos())
                continue
            color, ancho = self._color_curva(c, quietas, fijos_verdes, en_conflicto, oscuro=oscuro)
            resaltada = None
            if c.id == self._sobre and not (c.construccion or c.eje) and self._brillantes is None and self.caja_hoja is None:
                normal = self._color_curva(c, quietas, fijos_verdes, en_conflicto, sobre=False, oscuro=oscuro)
                if normal != (color, ancho):     # punteadas, atenuadas y sobre la cara curva: como siempre, en la imagen
                    resaltada, (color, ancho) = (color.rgba(), ancho), normal
            if self._brillantes is not None and c.id not in self._brillantes:
                color = QColor(color)
                color.setAlphaF(0.2)
            estilo = Qt.DashLine if c.construccion else Qt.DashDotLine if c.eje else Qt.SolidLine
            extra = None
            if isinstance(c, Spline) and c.modo == "control" and not (c.proyectada or c.cortada):
                extra = ("marco", tuple(self.b.coords(q) for q in c.pts))
            elif isinstance(c, Conica) and c.id in self.seleccion:
                extra = ("guias", self.b.coords(c.inicio), self.b.coords(c.vertice), self.b.coords(c.fin))
            capa.append((c.id, color.rgba(), ancho, estilo, tuple(self._polilineas_con(c, pasos_de)), extra))
            if resaltada is not None:
                encima = (c.id, *resaltada, estilo, capa[-1][4])
        cuadros = []                              # los puntos: (x, y, borde, relleno), en la misma imagen que las curvas
        if self.mostrar["puntos"]:
            visibles = {q for c in self.b.curvas.values() if self._visible(c) for q in c.puntos()}
            vivos = None if self._brillantes is None else self._brillantes | {
                q for c in self.b.curvas.values() if c.id in self._brillantes for q in c.puntos()}
            ancho, alto = self.width() + 8, self.height() + 8
            # los colores, una vez (RS-X3: crearlos por punto costaba más que dibujar)
            celeste, verde = QColor(temas.color("acento")).rgba(), color_lienzo("fija").rgba()  # selección = acento del tema
            quieto = color_lienzo("restringida", oscuro).rgba()
            libre = color_lienzo("libre", oscuro).rgba()
            blanco, tenue = QColor(255, 255, 255).rgba(), round(0.2 * 255) << 24
            todos = list(self.b.puntos.values())
            en_px = self._uv_px(np.array([(pt.x, pt.y) for pt in todos], float).reshape(-1, 2))   # H55: juntos
            for pt, x, y in zip(todos, *(a.tolist() for a in en_px), strict=True):
                if pt.id in puntos_internos:
                    continue
                if pt.id in ocultos and pt.id not in visibles or (pt.proyectado and pt.id != Boceto.ORIGEN and not self.mostrar["proyectadas"]) \
                        or pt.id in puntos_auto:
                    continue
                if not (-8 <= x <= ancho and -8 <= y <= alto):
                    continue                          # fuera de la pantalla: no se dibuja
                if pt.id in self.seleccion or pt.id in self.picks:
                    color = relleno = celeste
                elif pt.id == Boceto.ORIGEN:
                    color = relleno = quieto          # B-1210: el origen se ve siempre igual (blanco), aunque exista como «proyectado»
                elif pt.proyectado:
                    color = relleno = color_lienzo("proyectada").rgba()
                elif pt.id in en_conflicto:
                    color = relleno = color_lienzo("conflicto").rgba()
                elif pt.id in fijos_verdes:
                    color = relleno = verde
                elif pt.id in determinadas or pt.id in en_origen:
                    color = relleno = quieto
                else:
                    color, relleno = libre, blanco
                if vivos is not None and pt.id not in vivos:          # el alfa de setAlphaF(0.2)
                    color, relleno = color & 0xFFFFFF | tenue, relleno & 0xFFFFFF | tenue
                cuadros.append((x, y, color, relleno))
        self._dibujar_capa_curvas(p, capa, cuadros)
        if encima is not None:
            self._trazar_curva(p, *encima)
            cajas = [QPolygonF(self._poli_px(poli)).boundingRect().adjusted(-7, -7, 7, 7) for poli in encima[-1]]
            # los puntos que toca (suyos o de otra curva apoyada en ella) siguen arriba del trazo
            self._dibujar_cuadros(p, [c for c in cuadros if any(k.contains(c[0], c[1]) for k in cajas)])
        self._zonas_glifos = self._dibujar_glifos(p) if self.mostrar["restricciones"] else {}
        if not self.mostrar["restricciones"]:
            self._zonas_glifos_extra = []
        if self.herramienta == "seleccionar":
            self._dibujar_casillas_patron(p)
            self._dibujar_manija_fantasma(p)
        self._trazos_cotas, self._fondos_cotas = {}, {}   # con las cotas ocultas no se agarra nada
        self._zonas_cotas = self._cotas_quietas(p) if self.mostrar["cotas"] else {}
        self._dibujar_previa_auto(p)
        self._dibujar_marco(p)
        self.objetos.dibujar(p)
        if self._zona_sobre is not None:                # la cota ya se resalta al dibujarse; el glifo, acá
            cajas = [self._zonas_glifos[self._zona_sobre]] if self._zona_sobre in self._zonas_glifos else []
            cajas += [c for i, c in self._zonas_glifos_extra if i == self._zona_sobre]
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(color_lienzo("hover"), 2))
            for rect in cajas:
                p.drawRect(rect.adjusted(-3, -3, 3, 3))
        p.save()
        if self._previa_texto is not None:
            p.setTransform(self.objetos.transformacion_texto(), True)
        self._rojo_previa = self.mapa is not None and self.caja_hoja is not None and self._previa_texto is None
        self._previa_fuera = False
        self._nota_error = None
        try:
            self._dibujar_previa(p)
        finally:
            self._rojo_previa = False
        p.restore()
        if self._previa_fuera and not self._aviso_previa_fuera:      # una sola vez por cruce, como el aviso de lo ya dibujado
            self.mensaje.emit("⚠ En rojo: sale de la cara o pasa de 180°.")
        self._aviso_previa_fuera = self._previa_fuera
        self._dibujar_campos_vivos(p)
        if self._nota_error is not None:
            self._dibujar_nota_error(p, *self._nota_error)
        if self._ventana is not None:
            a, b = self._ventana
            relleno, borde = self.colores_ventana(a, b)
            p.setPen(QPen(borde, 1) if borde is not None else Qt.NoPen)
            p.setBrush(relleno)
            p.drawRect(QRectF(a, b).normalized())
        p.end()
        self._notificar_seleccion()          # lo elegido pudo cambiar de tamaño o desaparecer

    def _dibujar_perfiles(self, p):
        """BOC-23: los perfiles elegidos con clic, rellenos en el acento del tema translúcido."""
        if not self.perfiles_sel:
            return
        from ..nucleo import geometria as geo
        pl = self._plano_perfiles()
        p.setPen(Qt.NoPen)
        _relleno = QColor(temas.color("acento"))
        _relleno.setAlpha(70)
        p.setBrush(_relleno)
        for perfil in self.perfiles_seleccionados():
            tris = np.asarray(geo.teselar(perfil.cara)[0], float).reshape(-1, 3) - pl.origen
            uv = np.column_stack([tris @ pl.u, tris @ pl.v]).reshape(-1, 3, 2)
            for tri in uv:
                p.drawPolygon(QPolygonF(self._poli_px([tuple(q) for q in tri])))
        p.setBrush(Qt.NoBrush)

    def _casillas_patron(self):
        """[(id del patrón, índice de copia, rectángulo en px, suprimida)] de los patrones que tienen algo elegido: una
        casilla junto a cada copia, marcada si existe (Fusion: se desmarca para suprimir esa instancia). Las suprimidas
        no tienen geometría: su lugar sale de la transformación del patrón aplicada al centro de lo original."""
        from .asas_boceto import centro_de
        elegidas, casillas = set(self.seleccion), []
        for r in self.b.patrones:
            copias = {i for lista in r["copias"].values() for i in lista}
            if not elegidas & (set(r["ids"]) | copias):
                continue
            try:
                trans = self.b._trans_rectangular(r["params"]) if r["tipo"] == "rectangular" \
                    else self.b._trans_circular(r["params"])[0]
            except (ErrorBoceto, KeyError):         # una línea de dirección o un centro que ya no existe: sin casillas
                continue
            centro = centro_de(self, r["ids"])
            for i, (fn, *_) in enumerate(trans):
                q = self.a_px(*fn(centro))
                casillas.append((r["id"], i, QRectF(q.x() + 6, q.y() - 18, 12, 12), i in r["suprimidos"]))
        return casillas

    def _dibujar_casillas_patron(self, p):
        p.save()
        for _pid, _i, caja, suprimida in self._casillas_patron():
            dibujar_casilla(p, caja, suprimida, self._oscuro())
        p.restore()

    def _manija_fantasma(self):
        """B-784: (id de la spline, id del punto, punta en mm) si lo elegido es UN punto de ajuste sin manija (Fusion la muestra)."""
        if len(self.seleccion) != 1 or self.seleccion[0] not in self.b.puntos:
            return None
        pid = self.seleccion[0]
        for c in self.b.curvas.values():
            punta = self.b.punta_manija_natural(c.id, pid) if pid in c.puntos() else None
            if punta is not None:
                return c.id, pid, punta
        return None

    def _dibujar_manija_fantasma(self, p):
        f = self._manija_fantasma()
        if f is None:
            return
        a, b = self.a_px(*self.b.coords(f[1])), self.a_px(*f[2])
        p.save()
        p.setPen(QPen(QColor(temas.color("acento")), 1, Qt.DashLine))
        p.drawLine(a, b)
        p.drawEllipse(b, 4, 4)
        p.restore()

    def _clic_casilla_patron(self, pos):
        """Clic en la casilla de una copia: la suprime o la vuelve a crear (un paso de deshacer). True si la tocó."""
        for pid, i, caja, _suprimida in self._casillas_patron():
            if not caja.adjusted(-3, -3, 3, 3).contains(pos):
                continue
            self._alternar_copia_patron(pid, i)
            return True
        return False

    def _alternar_copia_patron(self, pid, i):
        registro = next(r for r in self.b.patrones if r["id"] == pid)
        nuevos, perdidas = set(registro["suprimidos"]) ^ {i}, []
        ok = self.aplicar_cambio(lambda: perdidas.extend(self.b.editar_patron(pid, suprimidos=nuevos)), anclar=False)
        if ok and perdidas:
            self.mensaje.emit("Se borraron porque su copia ya no existe: " + ", ".join(perdidas))

    def _dibujar_glifos(self, p):
        """Un símbolo por restricción junto a su geometría (Fusion: uno en cada curva de una relación entre dos).
        Devuelve {id: caja} con el principal; los de la segunda curva quedan en `_zonas_glifos_extra`."""
        zonas, cuenta, grupos, pixmaps, glifos, lado = {}, {}, set(), {}, {}, LADO_SIMBOLO
        self._zonas_glifos_extra = extras = []
        en_conflicto = set(self.conflictos_sin_esperar()) if self.resultado is not None and not self.resultado.ok else set()
        sobran = set(self.redundantes_sin_esperar()) if self.resultado is not None and self.resultado.ok else set()
        p.setPen(QPen(color_lienzo("marco_control"), 1))
        from ..restricciones import objetos
        internas = set(objetos.indice(self.b))
        internas.update(p for cid in list(internas) for p in self.b.curvas[cid].puntos())
        for r in self.b.restricciones.values():
            if set(r.entidades) <= internas:
                continue
            if r.datos.get("origen"):                 # pegado al origen: Fusion no le dibuja ícono aparte
                continue
            grupo = r.datos.get("grupo")
            if grupo is not None and r.id not in en_conflicto:    # desfase, patrón y estrella: un glifo por grupo
                if (r.tipo, grupo) in grupos:
                    continue
                grupos.add((r.tipo, grupo))
            ent = r.entidades[-1] if r.tipo in ("coincidente", "punto_medio") else r.entidades[0]
            if r.tipo == "simetrica":
                ent = r.entidades[2]
            elif r.tipo == "desfase" and len(r.entidades) == 4:
                ent = r.entidades[1]
            elif r.tipo == "patron":
                ent = r.entidades[-1] if len(r.entidades) == 3 else r.entidades[1]
            destinos = [ent] + ([r.entidades[1]] if r.tipo in RELACION_ENTRE_DOS else [])
            for j, ent in enumerate(destinos):
                if ent not in self.b.puntos and ent not in self.b.curvas:
                    continue
                k = cuenta.get(ent, 0)
                cuenta[ent] = k + 1
                q = self._ancla(ent) + QPointF(8 + (lado + 2) * k, -18)
                caja = QRectF(round(q.x() - lado / 2), round(q.y() - lado / 2), lado, lado)    # en píxeles enteros: nítido
                glifos[(r.id, j)] = (caja.x(), caja.y(), r.tipo, r.id in self.seleccion, r.id in en_conflicto,
                                       r.id in sobran)
                if j == 0:
                    zonas[r.id] = caja
                else:
                    extras.append((r.id, caja))
        oscuro = self._oscuro()

        def pintar(p, claves):
            for clave in claves:
                x, y, tipo, seleccionada, choca, sobra = glifos[clave]
                # Como la referencia (SolidCraft) con identidad OmniCAD: caja clara siempre, borde y
                # glifo en el rojo de restricción de la app. Se lee sobre fondo oscuro y sobre cara clara
                # sin depender del fondo del visor; el choque se distingue por el borde grueso y el fondo rosado.
                if choca:                                   # BOC-7: el glifo que choca, con borde rojo grueso
                    p.setPen(QPen(color_lienzo("conflicto"), 2.5))
                    p.setBrush(color_lienzo("restriccion_conflicto_fondo"))
                elif seleccionada:
                    p.setPen(QPen(color_lienzo("borde_simbolo"), 1.8))
                    p.setBrush(QColor(temas.color("acento")))
                else:
                    p.setPen(QPen(color_lienzo("borde_simbolo"), 1.8))
                    p.setBrush(color_lienzo("restriccion_fondo"))
                if sobra and not choca:                     # F5: no quita ningún grado de libertad, el borde avisa en naranja
                    p.setPen(QPen(QColor(temas.color("aviso")), 2.5))
                p.drawRoundedRect(QRectF(x, y, lado, lado), 2, 2)
                llave = (tipo, choca, seleccionada)
                pm = pixmaps.get(llave)                      # P-182: teñir 200 íconos por cuadro costaba 4 ms
                if pm is None:
                    nombre_pm = ICONO_RESTRICCION.get(tipo, "")
                    tinta = colores_boceto.tinta_simbolo(p.brush().color().name())
                    pm = iconos_tema.glifo(nombre_pm, lado - 4, tinta)
                    pixmaps[llave] = pm
                p.drawPixmap(QPointF(x + 2, y + 2), pm)     # float: un glifo lejísimo (círculo de 1e9 mm) desbordaba el int de 32 bits
        resto = list(glifos)
        if self._arrastre is not None:
            try:
                resto = self._glifos_quietos_desde_imagen(p, glifos, oscuro, pintar)
            except Exception:                         # vía rápida: si falla, el camino normal (sin avisar)
                self._cache_glifos, resto = None, list(glifos)
        else:
            self._cache_glifos = self._firmas_glifos = None
        pintar(p, resto)
        p.setBrush(Qt.NoBrush)
        return zonas

    def _glifos_quietos_desde_imagen(self, p, glifos, oscuro, pintar):
        """P-182c: lo mismo que `_plan_cotas_arrastre` para los íconos de restricción. Arrastrando, los que no cambiaron
        desde el cuadro anterior se pintan una vez en una imagen y después se copian. Devuelve las claves a pintar encima."""
        from PySide6.QtGui import QImage
        clave = (self.width(), self.height(), self.devicePixelRatioF(), oscuro)
        cache = getattr(self, "_cache_glifos", None)
        if cache is None or cache["clave"] != clave or any(glifos.get(g) != f for g, f in cache["firmas"].items()):
            previas, cache = getattr(self, "_firmas_glifos", None) or {}, None
            quietos = [g for g, f in glifos.items() if previas.get(g) == f]
            if quietos:
                dpr = self.devicePixelRatioF()
                imagen = QImage(round(self.width() * dpr), round(self.height() * dpr), QImage.Format_ARGB32_Premultiplied)
                imagen.setDevicePixelRatio(dpr)
                imagen.fill(Qt.transparent)
                q = QPainter(imagen)
                q.setRenderHints(p.renderHints())
                pintar(q, quietos)
                q.end()
                cache = {"clave": clave, "firmas": {g: glifos[g] for g in quietos}, "imagen": imagen}
        self._cache_glifos, self._firmas_glifos = cache, glifos
        if cache is None:
            return list(glifos)
        p.drawImage(QPointF(0, 0), cache["imagen"])
        return [g for g in glifos if g not in cache["firmas"]]

    def _dibujar_previa_auto(self, p):
        if not self.previa_auto:
            return
        cuenta = {}
        lado = LADO_SIMBOLO
        p.save()
        p.setPen(QPen(color_lienzo("proyectada"), 2))
        p.setBrush(Qt.NoBrush)
        p.setFont(temas.qfont_cotas(9))
        for s in self.previa_auto:
            if not s.entidades or any(e not in self.b.puntos and e not in self.b.curvas for e in s.entidades):
                continue
            ent = s.entidades[0]
            if s.clase == "restriccion":
                if s.tipo in ("coincidente", "punto_medio"):
                    ent = s.entidades[-1]
                elif s.tipo == "simetrica":
                    ent = s.entidades[2]
                elif s.tipo == "desfase" and len(s.entidades) == 4:
                    ent = s.entidades[1]
                elif s.tipo == "patron":
                    ent = s.entidades[-1] if len(s.entidades) == 3 else s.entidades[1]
            k = cuenta.get(ent, 0)
            cuenta[ent] = k + 1
            q = self._ancla(ent)
            if s.clase == "restriccion":
                q += QPointF(8 + (lado + 2) * k, -18)
                caja = QRectF(q.x() - lado / 2, q.y() - lado / 2, lado, lado)
                p.drawRoundedRect(caja, 2, 2)
                pm = _tenido(icono(ICONO_RESTRICCION.get(s.tipo, "")).pixmap(lado - 4, lado - 4), color_lienzo("proyectada"))
                p.drawPixmap(QPointF(caja.x() + 2, caja.y() + 2), pm)
            elif s.clase == "cota":
                prefijo = {"radio": "R", "diametro": "⌀"}.get(s.tipo, "")
                unidad = "°" if s.tipo == "angulo" else ""
                texto = f"{prefijo}{formato.numero(s.valor, angular=s.tipo == 'angulo')}{unidad}"
                p.drawText(q + QPointF(10, 18 + 18 * k), texto)
        p.restore()

    @staticmethod
    def _flecha(p, punta, desde):
        ang = math.atan2(punta.y() - desde.y(), punta.x() - desde.x())
        p.drawPolygon(QPolygonF([punta, punta - QPointF(math.cos(ang - 0.35) * 7, math.sin(ang - 0.35) * 7),
                                 punta - QPointF(math.cos(ang + 0.35) * 7, math.sin(ang + 0.35) * 7)]))

    @staticmethod
    def _auxiliar_cota(desde, hasta):
        """Línea auxiliar como Fusion: 3 px de hueco desde la geometría y 4 px pasada la línea de cota."""
        dx, dy = hasta.x() - desde.x(), hasta.y() - desde.y()
        largo = math.hypot(dx, dy)
        if largo <= 4:
            return None
        ux, uy = dx / largo, dy / largo
        return (QPointF(desde.x() + ux * 3, desde.y() + uy * 3),
                QPointF(hasta.x() + ux * 4, hasta.y() + uy * 4))

    @staticmethod
    def _texto_cota(c, valor):
        """Lo que se lee en la cota: el valor con su prefijo; entre paréntesis si es de referencia (driven) y con
        «fx:» delante si sale de una expresión (Fusion). Con la unidad: «20 mm» (la del documento) o «90°»."""
        angular = c.tipo == "angulo"
        unidad = "°" if angular else f" {formato.sufijo()}"
        prefijo = {"radio": "R", "diametro": "⌀"}.get(c.tipo, "⌀" if c.datos.get("diametral") else "")
        texto = f"{prefijo}{formato.numero(valor if angular else formato.longitud(valor), angular=angular)}{unidad}"
        if c.referencia:
            return f"({texto})"
        return texto if _es_numero(c.expresion) or literal(c.expresion) else f"fx: {texto}"   # H29: «2 in» es un número

    _grilla_puntos = None       # B-1906: (dónde están los puntos en px, su grilla): ver `_ocupadas_tapadas`

    def _ocupadas_tapadas(self):
        """P-475: `_Ocupadas` con lo que un texto de cota no debe pisar: los puntos de la figura y los paneles
        flotantes que tapan el lienzo (paleta, tarjeta). La grilla de los puntos se guarda mientras no se muevan en la
        pantalla: armarla de cero era un cuarto de dibujar las cotas. Cada cuadro trabaja sobre una copia."""
        uv = np.array([self.b.coords(k) for k in self.b.puntos], float).reshape(-1, 2)
        x, y = self._uv_px(uv)
        clave = (x.tobytes(), y.tobytes())
        if self._grilla_puntos is None or self._grilla_puntos[0] != clave:
            self._grilla_puntos = (clave, _Ocupadas([QRectF(a - 6, b - 6, 12, 12)
                                                     for a, b in zip(x.tolist(), y.tolist(), strict=True)]))
        ocupadas = _Ocupadas(())
        ocupadas.celdas = {k: cajas.copy() for k, cajas in self._grilla_puntos[1].celdas.items()}
        for r in self._paneles_encima():
            ocupadas.agregar(r)
        return ocupadas

    def _paneles_encima(self):
        """Los paneles flotantes que tapan una parte del lienzo, en px del lienzo."""
        padre = self.parentWidget()
        for w in (padre.children() if padre is not None else ()):
            if w is self or not isinstance(w, QWidget) or not w.isVisible():
                continue
            r = QRectF(w.geometry().translated(-self.pos()))
            if r.intersects(QRectF(self.rect())) and r.width() * r.height() < 0.5 * self.width() * self.height():
                yield r.adjusted(-4, -4, 4, 4)

    _foto_cotas = None          # B-1906: (firma, imagen, zonas, trazos, fondos) de las cotas; imagen None = vista una vez

    def _cotas_quietas(self, p):
        """B-1906: las cotas que no cambiaron desde el cuadro anterior salen enteras (rayas y textos) de una imagen.
        Arrastrando o con una cota a medio poner van por `_dibujar_cotas`, igual que si esto falla."""
        con_viva = self._cota_previa is not None or (self.herramienta == "cota" and self.picks)  # sin calcularla dos veces
        if self._arrastre is None and not con_viva and self.b.cotas:
            try:
                return self._cotas_de_la_foto(p)
            except Exception:                         # vía rápida: si falla, el camino normal (sin avisar)
                self._foto_cotas = None
        else:
            self._foto_cotas = None
        return self._dibujar_cotas(p)

    def _cotas_de_la_foto(self, p):
        firma = self._firma_cotas_quietas()
        foto = self._foto_cotas
        if foto is None or foto[0] != firma:          # cambió algo: se dibujan derecho y todavía no se guarda
            self._foto_cotas = (firma, None)
            return self._dibujar_cotas(p)
        if foto[1] is None:                           # segundo cuadro igual: a la imagen
            imagen, q = self._lamina(p)
            try:
                zonas = self._dibujar_cotas(q)
            finally:
                q.end()
            self._foto_cotas = foto = (firma, imagen, zonas, self._trazos_cotas, self._fondos_cotas)
        _firma, imagen, zonas, trazos, fondos = foto
        p.drawImage(QPointF(0, 0), imagen)
        self._trazos_cotas, self._fondos_cotas = dict(trazos), dict(fondos)
        p.setBrush(Qt.NoBrush)
        return dict(zonas)

    def _firma_cotas_quietas(self):
        """Todo lo que cambia cómo se ven las cotas quietas: cámara, colores, lo que se lee en cada una, dónde está lo
        que miden y lo que sus textos esquivan (puntos, íconos de restricción y paneles)."""
        cotas = list(self.b.cotas.values())
        en_conflicto = self.cotas_en_rojo()
        linea = color_lienzo("cota_linea", self._oscuro())
        matrices = self._matrices_objetos(cotas)
        anchos = [self.b.radio(r.entidades[1]) for r in self.b.restricciones.values() if r.datos.get("punta")]
        por_cota = []
        for c in cotas:
            try:
                texto = self._texto_cota(c, self.b.medir(c))
            except (ErrorBoceto, KeyError, ZeroDivisionError):
                texto = None
            m = self._matriz_cota(c, matrices)
            por_cota.append((c.id, self._firma_cota(c), texto, self._color_linea_cota(c, en_conflicto, linea).name(),
                             None if m is None else m.tobytes()))
        uv = np.array([self.b.coords(k) for k in self.b.puntos], float)
        return (self._firma_camara(), self.width(), self.height(), self.devicePixelRatioF(), self._color_cota().name(),
                self._color_fondo().name(), color_lienzo("conflicto").name(), frozenset(en_conflicto), self._zona_sobre,
                self._cota_editada, temas.grosor("cotas"), temas.qfont_cotas(9).key(), uv.tobytes(), tuple(anchos),
                tuple(c.getRect() for c in self._zonas_glifos.values()),
                tuple(c.getRect() for _i, c in self._zonas_glifos_extra),
                tuple(r.getRect() for r in self._paneles_encima()), tuple(por_cota))

    def _color_linea_cota(self, c, en_conflicto, linea):
        """Color de la línea de cota: el conflicto avisa en rojo; si la persona eligió un color propio para
        «Línea de la medida», ese manda también elegida o bajo el ratón; sin color propio, elegida o resaltada
        va al acento (como siempre) y la de referencia a su gris."""
        if c.id in en_conflicto:
            return color_lienzo("conflicto")
        if colores_boceto.propio("cota_linea"):
            return linea
        if c.id in self.seleccion or (c.id == self._cita_sobre and self.entrada is not None) \
                or (c.id == self._zona_sobre and c.id >= 0):
            return self._color_resalte()
        return color_lienzo("cota_referencia") if c.referencia else linea

    _cotas_mudas = frozenset()      # H116: las que ya se avisó que no se pueden medir

    def _avisar_cota_muda(self, cota):
        """H116: una cota que no se puede medir no se dibuja; se dice una sola vez (fuera del repintado)."""
        if cota.id < 0 or cota.id in self._cotas_mudas:
            return
        self._cotas_mudas = self._cotas_mudas | {cota.id}
        texto = f"No se dibuja la cota {cota.nombre or cota.id}: no se puede medir."
        QTimer.singleShot(0, self, lambda: self.mensaje.emit(texto))

    _aviso_escala = False    # B-1929: ya se dijo que hay cotas de un objeto escalado sin dibujar

    def _matrices_objetos(self, cotas):
        """B-1929: {curva o punto que citan `cotas` y es de un objeto vectorial: su matriz}. Las cotas viven sin ella
        (B-1680)."""
        if not self.b.objetos or not cotas:
            return {}
        from ..restricciones import objetos
        indice = objetos.indice(self.b)
        citadas = {e for c in cotas for e in c.entidades}
        salida = {e: indice[e][2] for e in citadas if e in indice}
        if puntos := {e for e in citadas if e in self.b.puntos}:      # los puntos se buscan en las curvas de los objetos
            for cid, (_raiz, _objeto, m) in indice.items():
                salida.update(dict.fromkeys(puntos.intersection(self.b.curvas[cid].puntos()), m))
        return salida

    @staticmethod
    def _matriz_cota(c, matrices):
        """La matriz del objeto vectorial que contiene la cota `c`; None si la cota está suelta."""
        return next((matrices[e] for e in c.entidades if e in matrices), None)

    def _dibujar_cotas(self, p):
        """Cotas como las de Fusion en mecánica: texto legible contra la pastilla del fondo real (claro sobre
        oscuro, pizarra sobre claro/verde) y línea en el acento al elegirla o pasar el ratón —salvo color propio
        de «Línea de la medida» en Preferencias, que manda—, el valor SIN caja, al costado de la línea de cota, con un fondo redondeado del color
        del lienzo para que se lea sobre cualquier línea. La caja con borde aparece solo al editarla
        (doble clic). Los textos no se pisan (ni entre ellos ni con los íconos de restricción). Acá se dibujan las
        rayas; los textos, todos juntos al final (`_dibujar_textos_cotas`)."""
        zonas = {}
        viva = self._cota_viva()
        cotas = [*self.b.cotas.values(), *([viva] if viva is not None else [])]
        ocupadas = self._ocupadas_tapadas() if cotas else _Ocupadas(())     # H55: sin cotas no hay qué esquivar
        for caja in [*self._zonas_glifos.values(), *(c for _i, c in self._zonas_glifos_extra)] if cotas else ():
            ocupadas.agregar(caja)
        trazos = self._trazos_cotas = {}              # por cota, las rayas donde se puede agarrar (no el texto)
        fondos = self._fondos_cotas = {}              # por cota, la caja del fondo de su texto
        textos = {}                                   # por cota, su texto en su lugar propio (antes de acomodar)
        actual = []

        def raya(a, b):
            p.drawLine(a, b)
            actual.append((a, b))
        base = self._color_cota()
        linea = color_lienzo("cota_linea", self._oscuro())
        fondo_normal = QColor(colores_boceto.fondo_cota(self._color_fondo().name(), base.name()))
        en_conflicto = self.cotas_en_rojo()
        desfase = 22 / max(self.px_por_mm(), 1e-9)       # 22 px expresados en mm del boceto
        # ranura total: su largo se mide de punta a punta por el eje, así que el borde queda a medio ancho de ahí
        self._medio_ancho = {r.entidades[0]: self.b.radio(r.entidades[1])
                             for r in self.b.restricciones.values() if r.datos.get("punta")}
        fuente = temas.qfont_cotas(9)
        # B-741: suavizado en gris, no por subpíxel: arrastrando, las cotas quietas salen de una imagen transparente,
        # que no admite subpíxel, y el texto cambiaba de aspecto al empezar y al soltar el arrastre
        fuente.setStyleStrategy(fuente.StyleStrategy.NoSubpixelAntialias)
        p.setFont(fuente)
        fm = p.fontMetrics()
        pts = [self.b.coords(k) for k in self.b.puntos]
        centroide = (sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts)) if pts else (0.0, 0.0)
        matrices = self._matrices_objetos(cotas)
        escaladas = False
        pintor, plan, imagen = p, [(p, c) for c in cotas], None
        if self._arrastre is not None:
            try:
                plan, imagen = self._plan_cotas_arrastre(p, cotas, textos, trazos)
            except Exception:                         # vía rápida: si falla, el camino normal (sin avisar)
                self._cache_cotas, plan, imagen = None, [(p, c) for c in cotas], None
        else:
            self._cache_cotas = self._firmas_cotas = None
        for p, c in plan:
            if c is None:                              # fin de las quietas: su imagen va debajo de las que se mueven
                p.end()
                pintor.drawImage(QPointF(0, 0), imagen)
                cache, ids = self._cache_cotas, self._cache_cotas["ids"]
                cache.update(textos={i: textos[i] for i in ids if i in textos},
                             trazos={i: trazos[i] for i in ids if i in trazos})
                continue
            m = self._matriz_cota(c, matrices)
            if m is None:
                a_px = self.a_px
            elif np.allclose(m[:2, :2] @ m[:2, :2].T, np.eye(2), atol=1e-9):
                def a_px(x, y, m=m):                  # B-1929: la cota va donde se ve su objeto
                    return self.a_px(m[0, 0] * x + m[0, 1] * y + m[0, 2], m[1, 0] * x + m[1, 1] * y + m[1, 2])
            else:                                     # escalado: la medida ya no es la que se ve (como sus íconos)
                escaladas = True
                continue
            actual.clear()
            girar = None                             # ángulo del texto (grados) en las cotas lineales
            cola = None                              # (flecha, texto en la recta) si el texto pasa de un extremo
            try:
                valor = self.b.medir(c)
            except (ErrorBoceto, KeyError, ZeroDivisionError):
                self._avisar_cota_muda(c)
                continue
            texto = self._texto_cota(c, valor)
            resaltada = c.id == self._zona_sobre and c.id >= 0
            color = self._color_linea_cota(c, en_conflicto, linea)
            # El texto conserva el color legible contra la pastilla aunque la línea vaya al acento (sobre el
            # fondo verde del preset el acento como texto no se lee); el conflicto sí tiñe el texto.
            color_texto = color_lienzo("conflicto") if c.id in en_conflicto else base
            p.setPen(QPen(color, temas.grosor("cotas")))
            p.setBrush(color)
            afuera = QPointF(0, -1)                  # hacia dónde se aleja el texto de la línea de cota
            marco = self.b.ejes_cota(c)
            if marco is not None:
                a, b, u, n, s0 = marco
                off = c.datos.get("desfase")        # si el usuario la movió, manda su posición guardada
                if off is None:
                    off = desfase + min(self._medio_ancho.get(e, 0.0) for e in c.entidades)
                    if c.tipo == "distancia":        # del lado de afuera de la figura, como Fusion
                        medio = ((a[0] + b[0]) / 2 - centroide[0], (a[1] + b[1]) / 2 - centroide[1])
                        if medio[0] * n[0] + medio[1] * n[1] < 0:
                            off = -off
                s = s0 + off
                ua, ub = a[0] * u[0] + a[1] * u[1], b[0] * u[0] + b[1] * u[1]
                da = (u[0] * ua + n[0] * s, u[1] * ua + n[1] * s)
                db = (u[0] * ub + n[0] * s, u[1] * ub + n[1] * s)
                um = (ua + ub) / 2 + c.datos.get("texto", 0.0)
                qa, qb, pa, pb = a_px(*da), a_px(*db), a_px(*a), a_px(*b)
                auxiliares = [self._auxiliar_cota(pa, qa), self._auxiliar_cota(pb, qb)]
                for aux in auxiliares:
                    if aux is not None:
                        p.drawLine(*aux)
                raya(qa, qb)
                actual.extend(aux for aux in auxiliares if aux is not None)
                self._flecha(p, qa, qb)
                self._flecha(p, qb, qa)
                q = a_px(u[0] * um + n[0] * s, u[1] * um + n[1] * s)
                eje = qb - qa
                if (largo2 := QPointF.dotProduct(eje, eje)) > 1e-6:
                    t = QPointF.dotProduct(q - qa, eje) / largo2
                    if t < 0 or t > 1:
                        cola = (qa if t < 0 else qb), q
                d = (qa + qb) / 2 - (pa + pb) / 2
                largo = math.hypot(d.x(), d.y())
                if largo > 1e-6:
                    afuera = d / largo
                girar = math.degrees(math.atan2(qb.y() - qa.y(), qb.x() - qa.x()))
                if girar > 90:
                    girar -= 180
                elif girar <= -90:
                    girar += 180
            elif c.tipo in ("radio", "diametro"):
                cent = self.b.coords(self.b.curvas[c.entidades[0]].centro)
                r = self.b.radio(c.entidades[0])
                ubic = c.datos.get("ubic")              # arrastrada: la línea sale hacia donde se la dejó
                ang = math.atan2(ubic[1] - cent[1], ubic[0] - cent[0]) if ubic else math.pi / 4
                dx, dy = math.cos(ang), math.sin(ang)
                borde = a_px(cent[0] + r * dx, cent[1] + r * dy)
                q = a_px(*ubic) if ubic else borde + QPointF(26, -18)
                medio = a_px(*cent)
                raya(medio if c.tipo == "radio" else a_px(cent[0] - r * dx, cent[1] - r * dy), borde)
                if q != borde:
                    raya(borde, q)
                self._flecha(p, borde, medio)
                d = borde - medio                                    # en px: sale girado si el objeto lo está
                afuera = d / (math.hypot(d.x(), d.y()) or 1.0) if ubic else QPointF(1, 0)
            elif c.tipo == "angulo" and self._arco_cota(c) is not None:
                o, t0, t1 = self._arco_cota(c)
                ubic = c.datos.get("ubic")              # arrastrada: el radio del arco llega hasta donde se la dejó
                r = max(math.dist(o, ubic), 1e-6) if ubic else 40 / max(self.px_por_mm(), 1e-9)
                pasos = max(4, int(abs(t1 - t0) / 0.08))
                arco = [a_px(o[0] + r * math.cos(t0 + (t1 - t0) * i / pasos),
                              o[1] + r * math.sin(t0 + (t1 - t0) * i / pasos)) for i in range(pasos + 1)]
                for a, b in zip(arco, arco[1:], strict=False):
                    raya(a, b)
                if (te := self.b.rayo_angulo(c, o, t0, t1)) is not None:      # B-2025: el eje, corrido hasta el arco
                    largo = r + 4 / max(self.px_por_mm(), 1e-9)
                    raya(a_px(*o), a_px(o[0] + largo * math.cos(te), o[1] + largo * math.sin(te)))
                if abs(t1 - t0) > 0.15:
                    self._flecha(p, arco[0], arco[1])
                    self._flecha(p, arco[-1], arco[-2])
                tm = (t0 + t1) / 2
                q = a_px(o[0] + r * math.cos(tm), o[1] + r * math.sin(tm))
                d = q - a_px(*o)
                afuera = d / (math.hypot(d.x(), d.y()) or 1.0)
            else:
                seg = self.b.segmento_cota(c)
                if seg is not None:                     # BOC-37: la línea de cota con sus flechas, entre lo que mide
                    qa, qb = a_px(*seg[0]), a_px(*seg[1])
                    raya(qa, qb)
                    self._flecha(p, qa, qb)
                    self._flecha(p, qb, qa)
                    q, afuera, d = (qa + qb) / 2, QPointF(0, -1), qb - qa
                    largo = math.hypot(d.x(), d.y())
                    if largo > 1e-6:
                        afuera = QPointF(d.y() / largo, -d.x() / largo)       # la normal que mira hacia arriba
                        if afuera.y() > 1e-9 or (abs(afuera.y()) <= 1e-9 and afuera.x() < 0):
                            afuera = -afuera
                    girar = math.degrees(math.atan2(d.y(), d.x()))
                    girar = girar - 180 if girar > 90 else girar + 180 if girar <= -90 else girar
                else:
                    anclas = [self._ancla(e) for e in c.entidades]
                    q = sum(anclas[1:], anclas[0]) / len(anclas) + QPointF(0, 12)
                    afuera = QPointF(0, 1)
                if "ubic" in c.datos:                   # arrastrada: el texto va donde se la dejó, con una guía fina
                    p.drawLine(q, a_px(*c.datos["ubic"]))
                    q, afuera, girar = a_px(*c.datos["ubic"]), QPointF(0, 0), None
            w, h = fm.horizontalAdvance(texto) + 4, fm.height()
            if cola:                                 # B-1741: la línea de cota se estira hasta el texto, como Fusion
                flecha, medio_texto = cola
                d = medio_texto - flecha
                raya(flecha, medio_texto + d * (w / 2 / math.hypot(d.x(), d.y())))
            if girar is not None:                    # texto a lo largo de la línea: se aleja medio alto
                centro = q + afuera * (h / 2 + 1)
            else:
                centro = q + afuera * ((abs(afuera.x()) * w + abs(afuera.y()) * h) / 2 + 2)
            if girar is not None and abs(girar) > 1:     # el texto girado ocupa el rectángulo girado, no w × h
                cos, sin = abs(math.cos(math.radians(girar))), abs(math.sin(math.radians(girar)))
                caja = QRectF(0, 0, w * cos + h * sin, w * sin + h * cos)
                caja.moveCenter(centro)
            else:
                caja = QRectF(centro.x() - w / 2, centro.y() - h / 2, w, h)
            if c.id >= 0:
                trazos[c.id] = list(actual)
            textos[c.id] = (c, texto, caja, w, h, girar, afuera, color_texto, resaltada)
        if escaladas and not self._aviso_escala:      # una vez, hasta que vuelvan a verse todas
            QTimer.singleShot(0, self, lambda: self.mensaje.emit("Cotas ocultas por la escala: «Restablecer»."))
        self._aviso_escala = escaladas
        self._dibujar_textos_cotas(pintor, cotas, textos, ocupadas, zonas, fondos, base, fondo_normal)
        pintor.setBrush(Qt.NoBrush)
        return zonas

    def _dibujar_textos_cotas(self, p, cotas, textos, ocupadas, zonas, fondos, base, fondo_normal):
        """Acomoda y pinta los textos, siempre en el orden de la lista (arrastrando también: así no saltan al soltar).
        Primero los que ubicó la persona: quedan donde los dejó y, si dos se pisan (con la vista alejada), el de la
        cota más nueva se aparta lo justo (B-1998; la posición guardada no cambia). Después los demás, por pasos."""
        puestas, cajas = (_Ocupadas(()), {}), {}
        lienzo = QRectF(self.rect())
        for ubicado in (True, False):
            for c in cotas:
                if c.id not in textos or ("texto" in c.datos or "ubic" in c.datos) is not ubicado:
                    continue
                _c, _texto, propia, w, h, girar, afuera, *_ = textos[c.id]
                caja = cajas[c.id] = QRectF(propia)          # la propia puede venir de la imagen guardada: no se toca
                if girar is not None and abs(girar) > 1:
                    cos, sin = abs(math.cos(math.radians(girar))), abs(math.sin(math.radians(girar)))
                    fondo = QRectF(0, 0, (w + 6) * cos + (h + 4) * sin, (w + 6) * sin + (h + 4) * cos)
                    fondo.moveCenter(caja.center())
                else:
                    fondo = caja.adjusted(-3, -2, 3, 2)
                if ubicado:
                    rotulo = _rotulo(caja, w, h, girar or 0.0)
                    corre = _apartar(rotulo, fondo, puestas)
                    propio = QRectF(fondo)                   # los que siguen se apartan de su lugar propio
                    puestas[0].agregar(propio)
                    puestas[1][id(propio)] = rotulo
                    caja.translate(corre)
                    fondo.translate(corre)
                else:
                    paso = QPointF(afuera.x() * (w + 4), afuera.y() * (h + 2))
                    if math.hypot(paso.x(), paso.y()) < 1:
                        paso = QPointF(0, h + 2)
                    corre = _esquivar(caja, paso, ocupadas, lienzo)
                    caja.translate(corre)
                    fondo.translate(corre)
                ocupadas.agregar(caja)
                if c.id >= 0:
                    zonas[c.id] = caja
                    if c.id != self._cota_editada:
                        fondos[c.id] = fondo
        pendientes = cajas
        if self._cache_cotas is not None:
            try:
                pendientes = self._textos_quietos(p, textos, cajas, base, fondo_normal)
            except Exception:                         # vía rápida: si falla, se pintan todos (sin avisar)
                self._cache_cotas = None
        for i in pendientes:
            self._pintar_texto_cota(p, textos[i], cajas[i], base, fondo_normal)

    def _textos_quietos(self, p, textos, cajas, base, fondo_normal):
        """P-182: arrastrando, los textos de las cotas quietas también salen de una imagen, que se rehace solo si alguno
        tiene que moverse para esquivar a otro. Devuelve las cotas cuyo texto falta pintar."""
        cache = self._cache_cotas
        donde = {i: cajas[i].getRect() for i in cache["ids"] if i in cajas}
        if cache.get("donde") != donde:
            imagen, q = self._lamina(p)
            for i in donde:
                self._pintar_texto_cota(q, textos[i], cajas[i], base, fondo_normal)
            q.end()
            cache.update(rotulos=imagen, donde=donde)
        p.drawImage(QPointF(0, 0), cache["rotulos"])
        return [i for i in cajas if i not in donde]

    def _lamina(self, p):
        """Imagen transparente del tamaño del lienzo y su pintor, con los ajustes de `p`."""
        from PySide6.QtGui import QImage
        dpr = self.devicePixelRatioF()
        imagen = QImage(round(self.width() * dpr), round(self.height() * dpr), QImage.Format_ARGB32_Premultiplied)
        imagen.setDevicePixelRatio(dpr)
        imagen.fill(Qt.transparent)
        q = QPainter(imagen)
        q.setRenderHints(p.renderHints())
        q.setFont(p.font())
        return imagen, q

    def _pintar_texto_cota(self, p, datos, caja, base, fondo_normal):
        c, texto, _propia, w, h, girar, _afuera, color_texto, resaltada = datos
        if c.id == self._cota_editada:
            return
        girado = girar is not None and abs(girar) > 1
        fondo = QRectF(-w / 2 - 3, -h / 2 - 2, w + 6, h + 4) if girado else caja.adjusted(-3, -2, 3, 2)
        p.save()
        if girado:
            p.translate(caja.center())
            p.rotate(girar)
        p.setPen(Qt.NoPen)
        p.setBrush(fondo_normal if color_texto == base else
                   QColor(colores_boceto.fondo_cota(fondo_normal.name(), color_texto.name())))
        p.drawRoundedRect(fondo, 3, 3)
        if resaltada:
            tinte = self._color_resalte()
            tinte.setAlpha(32)
            p.setBrush(tinte)
            p.drawRoundedRect(fondo, 3, 3)
        p.setPen(color_texto)
        p.setBrush(color_texto)
        p.drawText(QRectF(-w / 2, -h / 2, w, h) if girado else caja, Qt.AlignCenter, texto)
        p.restore()

    def _firma_cota(self, c):
        """Lo que define cómo se ve una cota: sus puntos (y radios), su expresión y sus datos."""
        f = []
        for e in c.entidades:
            if e in self.b.puntos:
                f += [self.b.coords(e), self._medio_ancho.get(e)]      # la cota de la ranura sigue al ancho
            elif e in self.b.curvas:
                cu = self.b.curvas[e]
                f.extend(self.b.coords(q) for q in cu.puntos())
                f.append((getattr(cu, "radio", None), getattr(cu, "radio_menor", None)))
        return tuple(f), c.tipo, c.expresion, c.referencia, repr(sorted(c.datos.items()))

    def _plan_cotas_arrastre(self, p, cotas, textos, trazos):
        """P-182: mientras se arrastra, las rayas de las cotas que no cambiaron desde el cuadro anterior se dibujan una
        vez en una imagen y después se copian; cada cuadro rehace solo las que se mueven (el solver mueve una ventana
        alrededor del punto). Devuelve (plan [(pintor, cota)], imagen nueva o None); (pintor, None) en el plan = copiar
        la imagen. Los textos de las quietas se acomodan en cada cuadro y van en otra imagen (`_textos_quietos`)."""
        firmas = {c.id: self._firma_cota(c) for c in cotas if c.id >= 0}
        clave = (self._firma_camara(), self.width(), self.height(), self.devicePixelRatioF(), self._oscuro(),
                 frozenset(self.seleccion), self._zona_sobre, self._cita_sobre, self.entrada is None,
                 self._cota_editada, frozenset(self.cotas_en_rojo()), temas.grosor("cotas"))
        cache = getattr(self, "_cache_cotas", None)
        if cache is not None and cache["clave"] == clave and all(firmas.get(i) == f for i, f in cache["firmas"].items()):
            p.drawImage(QPointF(0, 0), cache["imagen"])
            textos.update(cache["textos"])
            trazos.update(cache["trazos"])
            return [(p, c) for c in cotas if c.id not in cache["firmas"]], None
        previas, self._firmas_cotas, self._cache_cotas = getattr(self, "_firmas_cotas", None) or {}, firmas, None
        quietas = [c for c in cotas if c.id >= 0 and previas.get(c.id) == firmas[c.id]]
        if not quietas:
            return [(p, c) for c in cotas], None
        imagen, q = self._lamina(p)
        ids = {c.id for c in quietas}
        self._cache_cotas = {"clave": clave, "firmas": {i: firmas[i] for i in ids}, "imagen": imagen, "ids": ids}
        return [(q, c) for c in quietas] + [(q, None)] + [(p, c) for c in cotas if c.id not in ids], imagen

    def _dibujar_guias_conica(self, p, inicio, vertice, fin):
        """Las rectas extremo–vértice son las tangentes de la cónica en sus extremos."""
        p.save()
        p.setPen(QPen(color_lienzo("marco_control"), 1, Qt.DotLine))
        self._dibujar_polilinea(p, [inicio, vertice, fin])
        p.restore()

    def _tramo_a_recortar(self, pos):
        """Polilínea (u, v) del tramo que quitaría Recortar con el cursor en `pos` (para resaltarlo)."""
        cid = self._curva_cercana(pos)
        if cid is None or isinstance(self.b.curvas[cid], Texto) or self.b.curvas[cid].proyectada:
            return None
        clave = (cid, len(self.historial))
        if clave not in self._cache_cortes:
            try:
                self._cache_cortes[clave] = [t for t, _xy, _o in self.b._cortes(cid)]
            except (ErrorBoceto, ValueError, ZeroDivisionError):
                return None
        ts = self._cache_cortes[clave]
        prim = self.b.primitivas(cid)[0]
        t0, t1, _ = dominio(prim)
        per = self.b._periodica(cid, prim)          # H5: también la spline cerrada
        tc = mas_cercano(prim, self.a_mm(pos))[0]
        antes, despues = [t for t in ts if t < tc], [t for t in ts if t > tc]
        if per:
            if len(ts) < 2:
                lo, hi = t0, t1
            else:
                lo = antes[-1] if antes else ts[-1] - (t1 - t0)
                hi = despues[0] if despues else ts[0] + (t1 - t0)
        else:
            lo, hi = (antes[-1] if antes else t0), (despues[0] if despues else t1)
        n = 32
        ts = [lo + (hi - lo) * i / n for i in range(n + 1)]
        if per:             # pasada la costura se vuelve al principio (una spline no es periódica: extrapolaría)
            ts = [t if t0 <= t <= t1 else t0 + (t - t0) % (t1 - t0) for t in ts]
        return [evaluar_primitiva(prim, t)[0] for t in ts]

    def _temporal(self, construir):
        """Geometría de una vista previa: se arma en un boceto aparte (sin tocar el real)."""
        tmp = Boceto()
        try:
            construir(tmp)
        except (ErrorBoceto, ValueError, ZeroDivisionError, IndexError):
            return []
        return [puntos_primitiva(prim) for prim in tmp.geometria(incluir_construccion=True)]

    def _dibujar_nota_error(self, p, texto, punto):
        """Un renglón «✖ motivo» junto al punto (mm), con los colores de la nota del Desfase: arriba de las cajas de valor
        y, si ahí lo tapa un panel (el Navegador, con letra grande), abajo de ellas."""
        texto = f"✖ {texto}"
        medidas, q, zona, area = QFontMetricsF(p.font()), self.a_px(*punto), self._zona_util(), self.parentWidget()
        w, h = medidas.horizontalAdvance(texto) + 12, medidas.height() + 8
        x = max(zona.left() + 4, min(q.x() - w / 2, zona.right() - w - 4))
        cajas = [c for _, c in self._cajas_vivas]
        tapan = cajas + [QRectF(v.geometry().translated(-self.pos())) for v in getattr(area, "arriba_izq", ()) if v.isVisible()]
        arriba = min([q.y(), *(c.top() for c in cajas)]) - h - 10
        abajo = max([q.y(), *(c.bottom() for c in cajas)]) + 2 * h       # salteando la etiqueta de la inferencia
        marcos = [QRectF(x, y, w, h) for y in (arriba, abajo)]
        marco = next((m for m in marcos if m.top() >= zona.top() and not any(m.intersects(t) for t in tapan)), marcos[-1])
        p.setPen(Qt.NoPen)
        p.setBrush(color_lienzo("aviso_error_fondo"))
        p.drawRoundedRect(marco, 4, 4)
        p.setPen(color_lienzo("aviso_error_texto"))
        p.drawText(marco, int(Qt.AlignCenter), texto)
        p.setBrush(Qt.NoBrush)
        return marco

    def _dibujar_previa(self, p):
        # con los valores escritos ya aplicados; P-591: en 3D el cursor y sus ayudas son los de la tríada, no estos
        h, cur = self.herramienta, None if self.en_3d() else self._cursor_efectivo()
        # Fusion dibuja la vista previa como geometría sin restringir: azul y continua
        acento = color_lienzo("libre", self._oscuro())
        if h == "simetria":
            self._dibujar_previa_simetria(p, acento)
        elif h in COMANDO_PROYECCION:
            self._dibujar_previa_proyeccion(p, acento)
        elif h in PATRON and self.patron.activo:
            self.patron.dibujar(p, acento)
        elif h in TRANSFORMAR and self.transformar.activo:
            self.transformar.dibujar(p, acento)
        elif boceto_plugins.declaracion(h) is not None:
            boceto_plugins.previa(self, p, acento, h, cur)
            boceto_plugins.dibujar_asas(self, p, acento)
        if self._previa_polis or self._caret is not None or (self._previa_texto and self._previa_texto.get("caja")):
            if self._sel_texto:                    # lo seleccionado del texto que se escribe
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(acento.red(), acento.green(), acento.blue(), 80))
                for cuadro in self._sel_texto:
                    p.drawPolygon(QPolygonF([self.a_px(*q) for q in cuadro]))
                p.setBrush(Qt.NoBrush)
            p.setPen(QPen(acento, 2.0))
            for poli in self._previa_polis:
                self._dibujar_polilinea(p, poli)
            if self._caret is not None and self._caret_on and self.hasFocus():
                p.setPen(QPen(color_lienzo("restringida", self._oscuro()), 2.0))
                self._dibujar_polilinea(p, list(self._caret))     # el cursor parpadeante: acá se escribe
            esquinas = self._cuadro_texto_previa()
            if esquinas:                     # el cuadro dibujado con el ratón (o el que envuelve el texto), en trazos
                p.setPen(QPen(acento, 1, Qt.DashLine))
                self._dibujar_polilinea(p, esquinas + esquinas[:1])
        if h == "recortar" and self._previa_recorte:
            p.setPen(QPen(color_lienzo("recorte"), 3, Qt.DashLine))
            self._dibujar_polilinea(p, self._previa_recorte)
        if self._asas is not None:
            self._asas.dibujar(p)
        elif h in ("empalme", "chaflan", "chaflan_dist_angulo", "chaflan_dos_dist") and self.entrada is None:
            from .asas_boceto import asas_chaflan, asas_empalme
            try:
                esquina = self._esquina_en_vertice(self._pos_cursor)
                if esquina is not None:
                    vertice, curvas, lados = esquina
                    d = self._radio_sugerido(curvas)
                    valores = [d, 45 if h == "chaflan_dist_angulo" else d]
                    asas = (asas_empalme(self, curvas, lados, vertice=vertice) if h == "empalme" else
                            asas_chaflan(self, h, curvas, lados))
                    p.setPen(QPen(acento, 2.0))
                    for poli in asas[2](valores):
                        self._dibujar_polilinea(p, poli)
            except (ErrorBoceto, ValueError, ZeroDivisionError):
                pass                   # un vértice no válido no tiene vista previa
        if self.ayuda_3d is not None:
            self._dibujar_ayuda_3d(p, acento)
        if h == "desfase" and self.picks and self.entrada is not None:
            polis, nota, error = self._previa_desfase()
            p.setPen(QPen(acento, 2.0))
            for poli in polis:
                self._dibujar_polilinea(p, poli)
            self._dibujar_nota_desfase(p, nota, error)
        if cur is not None and self._tangente is not None:
            inicio, linea = self._tangente
            p.setPen(QPen(acento, 2.0))
            self._dibujar_polilinea(p, [self.b.coords(inicio), cur])
        elif self.clics and cur is not None:
            p.setPen(QPen(acento, 2.0))
            a = self.clics[0][1]
            pts = [c[1] for c in self.clics]
            polis = []
            if h in ("linea", "linea_medio"):
                ini = self.clics[-1][1] if h == "linea" else (2 * a[0] - cur[0], 2 * a[1] - cur[1])
                if h == "linea" and self.inf_actual is not None and self.inf_actual.guias:
                    p.setPen(QPen(acento, 1.5, Qt.DashLine))
                self._dibujar_polilinea(p, [ini, cur])
            elif h == "rectangulo" or (h == "texto" and self.entrada is None):
                self._dibujar_polilinea(p, [a, (cur[0], a[1]), cur, (a[0], cur[1]), a])
            elif h == "rectangulo_centro":
                k = cur
                o = (2 * a[0] - k[0], 2 * a[1] - k[1])
                self._dibujar_polilinea(p, [o, (k[0], o[1]), k, (o[0], k[1]), o])
                p.setPen(QPen(color_lienzo("construccion", self._oscuro()), 1.2, Qt.DashLine))
                self._dibujar_polilinea(p, [o, k])                  # diagonales de construcción, como Fusion
                self._dibujar_polilinea(p, [(k[0], o[1]), (o[0], k[1])])
                p.setPen(QPen(acento, 2.0))
            elif h == "rectangulo_3p" and len(pts) == 2:
                ub = _unitario(pts[1][0] - a[0], pts[1][1] - a[1])
                d = (cur[0] - a[0]) * -ub[1] + (cur[1] - a[1]) * ub[0]
                n = (-ub[1] * d, ub[0] * d)
                self._dibujar_polilinea(p, [a, pts[1], (pts[1][0] + n[0], pts[1][1] + n[1]), (a[0] + n[0], a[1] + n[1]), a])
            elif h == "rectangulo_3p":
                self._dibujar_polilinea(p, pts + [cur])
            elif h in ("poligono_inscrito", "poligono_circunscrito") and math.dist(a, cur) > 1e-9:
                tipo = "inscrito" if h == "poligono_inscrito" else "circunscrito"
                r, esquinas = _vertices_poligono(a, cur, self.lados, tipo)
                self._dibujar_polilinea(p, esquinas + esquinas[:1])
                p.setPen(QPen(acento, 1, Qt.DotLine))           # el círculo de construcción
                self._dibujar_polilinea(p, self._circulo_vista(a, r))
            elif h == "estrella" and math.dist(a, cur) > 1e-9:
                r = math.dist(a, cur)
                try:
                    puntas, interior = int(self.opciones["puntas_estrella"]), self._interior_estrella(r)
                    esquinas = vertices_estrella(a, r, puntas, math.atan2(cur[1] - a[1], cur[0] - a[0]), interior)
                    if self.opciones["redondeo_puntas"] or self.opciones["redondeo_valles"]:     # BOC-84: la previa ya redondeada
                        esquinas = contorno_estrella_redondeado(
                            esquinas, *redondeos_estrella(r, interior, puntas, self.opciones["redondeo_puntas"],
                                                          self.opciones["redondeo_valles"]))
                except ErrorBoceto:
                    esquinas = []                       # un salto que no entra: el clic lo dice; acá no hay previa
                self._dibujar_polilinea(p, esquinas + esquinas[:1])
                p.setPen(QPen(acento, 1, Qt.DotLine))           # el círculo de las puntas
                self._dibujar_polilinea(p, self._circulo_vista(a, r))
            elif h == "arco" and len(pts) == 2:
                polis = self._temporal(lambda t: t.agregar_arco_3_puntos(pts[0], cur, pts[1]))
            elif h == "arco_centro" and len(pts) == 2 and math.dist(a, pts[1]) > 1e-9:
                r = math.dist(a, pts[1])
                ang = math.atan2(cur[1] - a[1], cur[0] - a[0])
                fin = (a[0] + r * math.cos(ang), a[1] + r * math.sin(ang))
                if self._sentido_barrido() > 0:
                    polis = self._temporal(lambda t: t.agregar_arco_centro(a, pts[1], fin))
                else:
                    polis = self._temporal(lambda t: t.agregar_arco_centro(a, fin, pts[1]))
            elif h in ("circulo", "circulo_2p", "poligono_inscrito", "poligono_circunscrito", "estrella", "espiral"):
                if h == "circulo_2p":
                    centro, r = ((a[0] + cur[0]) / 2, (a[1] + cur[1]) / 2), math.dist(a, cur) / 2
                else:
                    centro, r = a, math.dist(a, cur)
                self._dibujar_polilinea(p, self._circulo_vista(centro, r))
            elif h == "elipse" and len(pts) == 2:
                m = pts[1]
                aa = math.dist(a, m) or 1e-9
                b = abs((m[0] - a[0]) * (cur[1] - a[1]) - (m[1] - a[1]) * (cur[0] - a[0])) / aa
                polis = self._temporal(lambda t: t.agregar_elipse(a, m, max(b, 1e-3), ejes=True))
            elif h.startswith("ranura_") and len(pts) >= (2 if h in ("ranura_centro", "ranura_total", "ranura_punto") else 3):
                tipo = h[len("ranura_"):]
                n = 2 if h in ("ranura_centro", "ranura_total", "ranura_punto") else 3
                ancho = 2 * self._ancho_ranura(h, self.clics[:n], cur)
                motivo = self._motivo_ranura(tipo, pts[:n], ancho, cur)
                if motivo:                                          # B-1676 (UX-9): en rojo y con el porqué al lado
                    p.setPen(QPen(color_lienzo("conflicto"), 2.5))
                    self._dibujar_polilinea(p, pts[:n] + [cur])
                    self._nota_error = (motivo, cur)                # se escribe después de las cajas de valor
                else:
                    polis = self._temporal(lambda t: t.agregar_ranura(tipo, pts[:n], max(ancho, 1e-3)))
            elif h in SPLINES:
                todos = pts + [cur]
                if h == "spline_ajuste":
                    polis = self._temporal(lambda t: t.agregar_spline(todos, "ajuste"))
                else:
                    polis = self._temporal(lambda t: t.agregar_spline(todos, "control", self.opciones["grado_spline"]))
                    p.setPen(QPen(color_lienzo("marco_control"), 1, Qt.DotLine))
                    self._dibujar_polilinea(p, todos)
                    p.setPen(QPen(acento, 1.5, Qt.DashLine))
            elif h == "conica" and len(pts) >= 2:
                vertice = pts[2] if len(pts) == 3 else cur
                rho = 0.5
                if len(pts) == 3 and self.entrada is not None:
                    try:        # H83: igual que al crear (acepta «1/2»)
                        rho = self.evaluar(self.entrada.campos[0].text() or "0.5", ESCALAR, True)
                    except (ErrorExpresion, ValueError):
                        rho = 0.0
                self._dibujar_guias_conica(p, a, vertice, pts[1])
                if 0 < rho < 1:
                    polis = self._temporal(lambda t: t.agregar_conica(a, vertice, pts[1], rho))
                    if len(pts) == 3:
                        medio = ((a[0] + pts[1][0]) / 2, (a[1] + pts[1][1]) / 2)
                        p.setPen(QPen(acento, 1, Qt.DashLine))
                        self._dibujar_polilinea(p, [medio, vertice])
                        asa = self.a_px(medio[0] + rho * (vertice[0] - medio[0]),
                                        medio[1] + rho * (vertice[1] - medio[1]))
                        p.drawRect(QRectF(asa.x() - 4, asa.y() - 4, 8, 8))
                        p.setPen(QPen(acento, 2.0))
            elif h == "circulo_3p" and len(pts) == 2 and (circ := circunferencia_3_puntos(*pts, cur)):
                self._dibujar_polilinea(p, self._circulo_vista(circ[:2], circ[2]))       # B-2079: el círculo que va a quedar
            elif h in ("circulo_3p", "arco", "arco_centro", "arco_tangente", "poligono_arista", "conica") \
                    or h.startswith("ranura_"):
                self._dibujar_polilinea(p, pts + [cur])
            for poli in polis:
                self._dibujar_polilinea(p, poli)
        if cur is not None and self.herramienta not in ("seleccionar",) and self.visor is not None \
                and self.entrada is None:
            q = self.a_px(*cur)
            p.setPen(QPen(acento, 1))
            p.drawEllipse(q, 4, 4)
        elif cur is not None and self.visor is None and self.herramienta != "seleccionar":
            q = self.a_px(*cur)
            p.setPen(QPen(acento, 1))
            p.drawEllipse(q, 4, 4)
            if not self._claves_vivas():           # con cajas de valor, las coordenadas estorban
                p.setPen(QPen(color_lienzo("coordenadas"), 1))
                p.drawText(q + QPointF(10, -8), f"({cur[0]:.2f}; {cur[1]:.2f})")
        if cur is not None and self.inf_actual is not None and h != "seleccionar" and self.entrada is None:
            self._dibujar_inferencia(p, acento, cur)

    def _dibujar_inferencia(self, p, acento, cur):
        """Guías temporales, marcador del ajuste, ícono de la restricción y etiqueta (cada cosa se apaga en los ajustes)."""
        inf, a, q = self.inf_actual, self.ajustes_inf, self.a_px(*cur)
        guia = QColor(acento)
        guia.setAlpha(210)
        if a["guias"]:
            p.setPen(QPen(guia, 1.2, Qt.DashLine))
            for tramo in inf.guias:
                self._dibujar_polilinea(p, tramo)
            p.setPen(QPen(guia, 1.4))
            for tramo in inf.guias:                       # el punto de referencia de cada guía (la base no)
                if tramo[0] != self._base_inferencia():
                    p.drawEllipse(self.a_px(*tramo[0]), 3.5, 3.5)
        if a["indicadores"]:
            p.setPen(QPen(guia, 1.8))
            p.setBrush(Qt.NoBrush)                       # solo contorno, sea cual sea el pincel que quedó puesto
            x, y = q.x(), q.y()
            if inf.tipo == "punto_medio":
                p.drawPolygon(QPolygonF([QPointF(x, y - 6), QPointF(x - 6, y + 5), QPointF(x + 6, y + 5)]))
            elif inf.tipo.startswith("interseccion"):
                p.drawLine(QPointF(x - 5, y - 5), QPointF(x + 5, y + 5))
                p.drawLine(QPointF(x - 5, y + 5), QPointF(x + 5, y - 5))
            elif inf.tipo.startswith("alineado"):
                p.drawPolygon(QPolygonF([QPointF(x, y - 6), QPointF(x + 6, y), QPointF(x, y + 6), QPointF(x - 6, y)]))
            elif inf.tipo == "sobre_curva":
                p.drawEllipse(q, 5, 5)
            elif inf.tipo in _PUNTOS_MODELO:              # B-1056: punto del modelo que se proyecta al hacer clic
                p.setBrush(guia)
                p.drawEllipse(q, 5, 5)
            if inf.restriccion:
                nombre = ICONO_RESTRICCION.get(inf.restriccion[0], "r_coincidente")
                # Sin caja: la paleta sigue al fondo del visor (claro u oscuro), no al tema de la interfaz.
                pm_inf = iconos_tema.pixmap_en_paleta(
                    ("glifo_inf", nombre),
                    lambda n, _n=nombre: iconos.pixmap(_n, n, 1),
                    28,
                    temas.colores_navegador(self._oscuro()),
                )
                p.drawPixmap(QRectF(x + 10, y + 6, 14, 14), pm_inf, QRectF(0, 0, 28, 28))
        if a["etiquetas"] and inf.etiqueta:
            texto = inf.etiqueta + (" · bloqueada" if self._inf_bloqueo is not None else "")
            if len(self.inf_lista) > 1 and self._inf_bloqueo is None:
                texto += f" · Espacio: otra ({self._inf_alt % len(self.inf_lista) + 1}/{len(self.inf_lista)})"
            self._rotulo(p, q, texto, guia)

    def _rotulo(self, p, q, texto, color):
        """El cartelito de una ayuda de dibujo junto al cursor `q` (px): fondo, borde del color de la guía y texto."""
        fm = QFontMetricsF(p.font())
        caja = QRectF(q.x() + 12, q.y() + 24, fm.horizontalAdvance(texto) + 10, fm.height() + 4)
        if caja.right() > self.width():
            caja.moveRight(q.x() - 8)
        if caja.bottom() > self.height():
            caja.moveBottom(q.y() - 10)
        p.setPen(QPen(color, 1))
        p.setBrush(color_lienzo("rotulo_fondo", self._oscuro()))
        p.drawRoundedRect(caja, 3, 3)
        p.setBrush(Qt.NoBrush)
        p.setPen(color_lienzo("rotulo_texto", self._oscuro()))
        p.drawText(caja.adjusted(5, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, texto)

    def _dibujar_ayuda_3d(self, p, acento):
        """Marcador y etiqueta de la ayuda de dibujo del Boceto 3D (`ui/triada3d.py`; las guías van en la vista 3D)."""
        q, tipo, texto = self.ayuda_3d
        guia = QColor(acento)
        guia.setAlpha(210)
        p.setPen(QPen(guia, 1.8))
        p.setBrush(Qt.NoBrush)
        x, y = q.x(), q.y()
        if tipo == "punto_medio":
            p.drawPolygon(QPolygonF([QPointF(x, y - 6), QPointF(x - 6, y + 5), QPointF(x + 6, y + 5)]))
        elif tipo.startswith("interseccion"):
            p.drawLine(QPointF(x - 5, y - 5), QPointF(x + 5, y + 5))
            p.drawLine(QPointF(x - 5, y + 5), QPointF(x + 5, y - 5))
        elif tipo.startswith("alineado"):
            p.drawPolygon(QPolygonF([QPointF(x, y - 6), QPointF(x + 6, y), QPointF(x, y + 6), QPointF(x - 6, y)]))
        else:
            if tipo in _PUNTOS_MODELO:        # B-1056: un punto del modelo se resalta lleno, como en Fusion
                p.setBrush(guia)
            p.drawEllipse(q, 5, 5)
        self._rotulo(p, q, texto, guia)

    def describir(self, ids):
        return ", ".join(f"{NOMBRES_ENTIDAD[self.b.tipo_de(i)]} {i}" for i in ids if i in self.b.puntos or i in self.b.curvas)
