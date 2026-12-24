"""LienzoRestriccionesMixin: métodos del lienzo por tema."""

from ..restricciones.boceto import validar_cota_pedida
from ..restricciones.solver import cotas_que_gobiernan
from .editor_boceto_comun import (
    ErrorBoceto,
    ErrorExpresion,
    PORTAPAPELES,
    RESTRICCIONES_HERRAMIENTA,
    TIPOS_COTA,
    TIPOS_RESTRICCION,
    _registro_uso,
    _tipo_valor,
    aviso_tangencias_fuera,
    grados_de_libertad,
    nombres_usados,
    restriccion_quita_grados,
    separar_nombre,
)


SEGUNDA_SE_MUEVE = ("concentrica", "punto_medio", "igual")     # B-657: la primera figura elegida queda quieta


def QMenu(*args, **kwargs):
    from . import editor_boceto
    return editor_boceto.QMenu(*args, **kwargs)


class LienzoRestriccionesMixin:
    def _menu_restriccion(self, rid):
        """Clic derecho en el símbolo de una restricción (Fusion): elegir la geometría que restringe o borrarla."""
        r = self.b.restricciones[rid]
        m = QMenu(self)
        m.addAction("Seleccionar la geometría restringida", lambda: self._elegir_entidades(r.entidades))
        otros = self.b.tipos_compatibles(rid)
        if otros:                     # una restricción no tiene valores que editar: se cambia por otra sobre lo mismo
            sub = m.addMenu("Cambiar por")
            for tipo in otros:
                sub.addAction(TIPOS_RESTRICCION[tipo], lambda t=tipo: self.reemplazar_restriccion(rid, t))
        m.addSeparator()
        m.addAction(f"Borrar restricción {TIPOS_RESTRICCION[r.tipo].lower()}", lambda: self.borrar_restriccion(rid))
        return m

    def _elegir_entidades(self, ids):
        self.seleccion = [i for i in ids if i in self.b.puntos or i in self.b.curvas]
        self._notificar_seleccion()
        self.update()

    def reemplazar_restriccion(self, rid, tipo):
        """Cambia una restricción por otra sobre las mismas entidades, en un solo paso; si choca con las demás, no cambia."""
        r = self.b.restricciones.get(rid)
        if r is None:
            return False
        antes = TIPOS_RESTRICCION[r.tipo].lower()
        estaba_ok = self.resultado is None or self.resultado.ok

        def cambiar():
            if tipo == "perpendicular":
                self.b.girar_a_perpendicular(*r.entidades)       # B-586: sin esto el solver deformaba la spline
            self.b.reemplazar_restriccion(rid, tipo)
        # B-663: la primera queda quieta, dentro de la única resolución (REN-11); la Tangente, igual (FL-20)
        quieta = r.entidades[0] if tipo in SEGUNDA_SE_MUEVE else None
        tangentes = [r.entidades] if tipo == "tangente" else ()
        if not self.aplicar_cambio(cambiar, quieta=quieta, tangentes=tangentes):
            return False
        # BOC-53: una restricción que sobra se rechaza, como en Agregar (FL-20: ya resuelta, sin otra copia del boceto)
        if estaba_ok and self.resultado.ok and not restriccion_quita_grados(self.b, rid, self.valores_cotas()):
            self._restaurar(self.historial.pop())
            self.resolver()
            self.mensaje.emit(f"«{TIPOS_RESTRICCION[tipo]}» no agrega nada: ya se cumple.")
            return False
        self.mensaje.emit(f"Restricción cambiada: {antes} → {TIPOS_RESTRICCION[tipo].lower()}.")
        return True

    def borrar_restriccion(self, rid):
        """Quita una restricción sola: la geometría y las demás restricciones quedan como estaban."""
        r = self.b.restricciones.get(rid)
        if r is None:
            return False
        self.seleccion = [i for i in self.seleccion if i != rid]
        if not self.aplicar_cambio(lambda: self.b.eliminar(rid)):
            return False
        self.mensaje.emit(f"Restricción borrada: {TIPOS_RESTRICCION[r.tipo].lower()}.")
        self._notificar_seleccion()
        return True

    def editar_cota(self, cid, pos):
        cota = self.b.cotas[cid]
        if cota.referencia:
            self.mensaje.emit("Esta cota solo mide. Mayús + doble clic la cambia.")
            return

        def aceptar(v):
            nombre, texto = separar_nombre(v[0])
            self._comprobar_nombre_cota(nombre, cota)
            self._exigir_sin_circulo(texto, cota)
            validar_cota_pedida(cota.tipo, self.evaluar(texto, _tipo_valor(cota.tipo), estricto=True))

            def cambiar():
                cota.expresion = texto
                _registro_uso("boceto_cota", {"accion": "editada", "tipo": cota.tipo, "valor": texto})
                if nombre:
                    self._poner_nombre(cota, nombre)
            self.aplicar_cambio(cambiar)
        self._abrir_entrada([TIPOS_COTA[cota.tipo]], [cota.expresion], pos, aceptar,
                            medidas=() if cota.tipo == "angulo" else (0,))
        self._cota_editada = cid             # mientras se edita, la caja con borde reemplaza al texto
        zona = self._zonas_cotas.get(cid)
        if zona is not None:
            self.entrada.move(int(zona.left()) - 4, int(zona.top()) - 4)

    def _exigir_sin_circulo(self, texto, cota):
        """B-1662: lo tecleado no puede citar a su propia cota, ni a través de otras cotas o de parámetros. Una cota
        de referencia depende de las que gobiernan lo que mide (B-1996)."""
        propias = {k.nombre: k for k in self.b.cotas.values() if k.nombre}
        pendientes, vistos = set(nombres_usados(texto)), set()
        while pendientes:
            nombre = pendientes.pop()
            if nombre == cota.nombre:
                raise ErrorExpresion(f"Referencia circular: la cota {nombre} depende de sí misma.")
            if nombre in vistos:
                continue
            vistos.add(nombre)
            k = propias.get(nombre)       # la de acá manda: la del documento es la de antes de abrir
            if k is None:
                p = self.parametro(nombre)
                pendientes |= nombres_usados(p.expresion if p else "")
            elif not k.referencia:
                pendientes |= nombres_usados(k.expresion)
            else:
                mandan = self._cotas_que_mueven(k, cota)
                if cota in mandan:
                    if cota.id < 0 and self._sobraria(cota, texto):
                        continue      # entra solo informando: no manda nada, así que no cierra ningún círculo
                    raise ErrorExpresion(f"Referencia circular: {nombre} mide la figura que esta cota mueve.")
                for otra in mandan:
                    pendientes |= nombres_usados(otra.expresion)
        # B-2032: el círculo también puede pasar por la referencia de OTRO boceto; esa cuenta la tiene el documento (B-2033)
        falta, antes = cota.id not in self.b.cotas, cota.expresion
        self.b.cotas[cota.id], cota.expresion = cota, texto
        try:
            circular = self.cierra_circulo(self.b)
        finally:
            cota.expresion = antes
            if falta:
                del self.b.cotas[cota.id]
        if circular and not (falta and self._sobraria(cota, texto)) and not self.cierra_circulo(self.b):
            raise ErrorExpresion("Referencia circular con otro boceto.")

    def _cotas_que_mueven(self, referencia, nueva):
        """Las cotas que gobiernan lo que mide `referencia`: la misma cuenta que hace «Terminar boceto»
        (`cotas_que_gobiernan`), con la cota `nueva` todavía sin crear incluida."""
        falta = nueva.id not in self.b.cotas
        if falta:
            self.b.cotas[nueva.id] = nueva
        propias = {k.nombre: k for k in self.b.cotas.values() if k.nombre}

        def cita(expresion, vistos=()):
            for n in nombres_usados(expresion):
                k = propias.get(n)
                if k is not None and k.referencia:
                    return True
                p = k or self.parametro(n)
                if p is not None and n not in vistos and cita(p.expresion, (*vistos, n)):
                    return True
            return False

        try:            # `nueva` va a citar la referencia, aunque su expresión todavía sea la de antes
            return list(cotas_que_gobiernan(self.b, referencia, lambda k: k is nueva or cita(k.expresion)).values())
        finally:
            if falta:
                del self.b.cotas[nueva.id]

    def _sobraria(self, nueva, texto):
        """¿La cota a medio crear va a quedar de referencia? La misma prueba que al crearla, con lo tecleado."""
        antes, self.b.cotas[nueva.id] = nueva.expresion, nueva
        try:
            nueva.expresion = texto
            return self._sobre_restringe(nueva.id)
        finally:
            nueva.expresion = antes
            del self.b.cotas[nueva.id]

    def aplicar_restriccion(self, tipo, ents):
        """Aplica una restricción a las entidades, en el orden en que se eligieron. Devuelve True si quedó."""
        grupos = None
        if tipo == "horizontal_vertical":
            lineas = [i for i in ents if self.b.tipo_de(i) == "linea"]
            if lineas:                    # cada línea elegida queda horizontal o vertical, la que le queda más cerca
                grupos = [[i] for i in lineas]
            elif len(ents) == 2 and all(self.b.tipo_de(i) == "punto" for i in ents):
                grupos = [list(ents)]
            else:
                self.mensaje.emit("Horizontal/Vertical: elegí una o más líneas, o dos puntos.")
                return False
            tipos = []
            for g in grupos:
                (x1, y1), (x2, y2) = (self.b._extremos_linea(g[0]) if len(g) == 1
                                      else (self.b.coords(g[0]), self.b.coords(g[1])))
                tipos.append("horizontal" if abs(x2 - x1) >= abs(y2 - y1) else "vertical")
            tipo = tipos[0]
            ents = grupos[0]
        elif tipo == "simetrica" and len(ents) == 3 and self.b.tipo_de(ents[-1]) != "linea":
            self.mensaje.emit("Simetría: elegí los dos elementos y después el eje.")
            return False
        elif tipo == "fijo":
            # H42: si todo lo elegido ya está fijo (solo o en grupo), se suelta eso y el resto del grupo sigue fijo
            fijos = [r for r in self.b.restricciones.values() if r.tipo == "fijo" and set(r.entidades) & set(ents)]
            if set(ents) <= {e for r in fijos for e in r.entidades}:
                def soltar():
                    for r in fijos:
                        resto = [e for e in r.entidades if e not in ents]
                        self.b.eliminar(r.id)
                        if resto:
                            self.b.agregar_restriccion("fijo", resto, dict(r.datos))
                return self.aplicar_cambio(soltar)
        elif tipo == "poligono":
            if len(ents) == 1:            # un clic en un lado: se toma la cadena cerrada de líneas
                cadena, cerrada = self.b.cadena(ents[0])
                if not cerrada or any(self.b.tipo_de(k) != "linea" for k, _ in cadena):
                    self.mensaje.emit("Polígono: clic en un lado de una cadena cerrada.")
                    return False
                ents = [k for k, _ in cadena]
        pedidos = [(tipo, ents)] if grupos is None else list(zip(tipos, grupos, strict=True))
        # los GDL de ANTES se cuentan ahora (no con `self.resultado`, que puede estar viejo si el boceto se tocó directo)
        gdl = (grados_de_libertad(self.b, self._valores_para_diagnostico(), self.resultado)
               if self.resultado is not None and self.resultado.ok else None)

        def agregar():
            for t, e in pedidos:
                self.b.exigir_disponible(t, e)                  # B-690: antes de girar o deslizar la línea
                if t == "tangente":
                    self.b.deslizar_a_tangente(*e)
                elif t == "perpendicular":
                    self.b.girar_a_perpendicular(*e)           # B-586: línea–spline, como Fusion
                self.b.agregar_restriccion(t, e)
        # B-657: la primera queda quieta, dentro de la única resolución (REN-11: antes, una más y una copia del boceto);
        # la Tangente y la Curvatura, igual (FL-20)
        quieta = next((e[0] for t, e in pedidos if t in SEGUNDA_SE_MUEVE), None)
        tangentes = [e for t, e in pedidos if t in ("tangente", "curvatura")]
        ok = self.aplicar_cambio(agregar, quieta=quieta, tangentes=tangentes)
        if ok and tipo != "fijo" and gdl is not None and self.resultado.gdl >= gdl:    # no quitó ningún GDL: sobra
            self._restaurar(self.historial.pop())
            self.resolver()
            # ≤ 45 caracteres: cabe entero en la barra de estado (no marca el símbolo existente: puede haber varios)
            self.mensaje.emit(f"{TIPOS_RESTRICCION.get(tipo, tipo)}: ya se cumple, no se agregó.")
            return False
        if ok:
            fuera = self.b.tangencias_fuera_del_arco() if tipo == "tangente" else []
            self.mensaje.emit(aviso_tangencias_fuera() if fuera else f"Restricción agregada: {TIPOS_RESTRICCION.get(tipo, tipo)}.")
        return ok

    def entidades_para(self, herramienta):
        """Lo elegido, si con eso la restricción `herramienta` se aplica en el acto; si no, []."""
        tipo, n = RESTRICCIONES_HERRAMIENTA[herramienta]
        ents = [i for i in self.seleccion if i in self.b.puntos or i in self.b.curvas]
        listo = (len(ents) == n
                 or (tipo == "horizontal_vertical" and (len(ents) == 2 or all(self.b.tipo_de(i) == "linea" for i in ents)))
                 or (tipo == "fijo" and len(ents) >= 1) or (tipo == "poligono" and len(ents) >= 3))
        return ents if listo else []

    def _restriccion_con_seleccion(self):
        ents = self.entidades_para(self.herramienta)
        if not ents:
            return False
        self.aplicar_restriccion(RESTRICCIONES_HERRAMIENTA[self.herramienta][0], ents)
        self.seleccion = []
        self.update()
        return True

    def _clic_restriccion(self, pos):
        ent = self.entidad_en(pos)
        if ent is None:
            self.mensaje.emit("Hacé clic sobre una curva o un punto del boceto.")
            return
        tipo, n = RESTRICCIONES_HERRAMIENTA[self.herramienta]
        if ent in self.picks:
            return
        self.picks.append(ent)
        if tipo == "horizontal_vertical":
            if self.b.tipo_de(self.picks[0]) == "linea" or len(self.picks) == 2:
                self.aplicar_restriccion(tipo, list(self.picks))
                self.picks = []
        elif len(self.picks) >= n:
            self.aplicar_restriccion(tipo, list(self.picks))
            self.picks = []
        self.update()

    def borrar_seleccion(self):
        ids = [i for i in self.seleccion if i in self.b.puntos or i in self.b.curvas
               or i in self.b.restricciones or i in self.b.cotas or i in self.b.objetos]
        fijas = [i for i in ids if i <= 0]      # B-241: un recuadro que toma el origen o un eje no frena el resto
        ids = [i for i in ids if i > 0]
        if fijas:
            self.mensaje.emit("El origen y los ejes no se borran."
                              + (" El resto se borró." if ids else ""))
        if not ids:
            return

        def borrar():
            for i in ids:
                if i in self.b.objetos:
                    from ..restricciones import objetos
                    if self.b.objetos[i]["bloqueado"]:
                        raise ErrorBoceto("Desbloqueá el objeto antes de borrarlo.")
                    for cid in objetos.curvas(self.b, [i]):
                        self.b.eliminar(cid)
                    continue
                if i in self.b.puntos or i in self.b.curvas or i in self.b.restricciones or i in self.b.cotas:
                    self.b.eliminar(i)
        self.aplicar_cambio(borrar)
        self.seleccion = []
        self._notificar_seleccion()

    def copiar_seleccion(self):
        """Ctrl+C: guarda la selección (con una copia del boceto) para pegarla en este u otro boceto."""
        ids = [i for i in self.seleccion if i > 0 and (i in self.b.puntos or i in self.b.curvas)]
        if ids:
            PORTAPAPELES.update(boceto=self.b.copia(), ids=ids)
            self.mensaje.emit(f"{len(ids)} elemento(s) copiado(s): Ctrl+V los pega.")

    def pegar(self):
        """Ctrl+V: pega lo copiado en el mismo lugar, como geometría normal, y lo deja seleccionado."""
        nuevos = []
        origen, ids = PORTAPAPELES["boceto"], PORTAPAPELES["ids"]
        if self.aplicar_cambio(lambda: nuevos.extend(self.b.pegar_de(origen, ids)), operacion=True, anclar=False):
            self.seleccion = nuevos
            self._notificar_seleccion()
            self.update()

    def alternar_construccion(self):
        curvas = [i for i in self.seleccion if i in self.b.curvas]
        if not curvas:
            self.construccion = not self.construccion
            if self.construccion:
                self.eje = False
            self.mensaje.emit("Las curvas nuevas son de construcción." if self.construccion
                              else "Las curvas nuevas son normales.")
            self._emitir_proyeccion()
            return

        def cambiar():
            for i in curvas:
                self.b.curvas[i].construccion = not self.b.curvas[i].construccion
                if self.b.curvas[i].construccion:
                    self.b.curvas[i].eje = False
        self.aplicar_cambio(cambiar)
