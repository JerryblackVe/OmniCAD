"""Adapta declaraciones del SDK a las tarjetas nativas, sin duplicar la geometría."""
import json
import re
import os
from contextlib import suppress
from copy import deepcopy

import numpy as np
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from ... import sdk as _sdk
from ...sdk import (_SUBTIPOS_SELECCION, CAMPOS_VISIBLES, VISTAS, Accion, AnilloAngulo, Angulo, AsaPropia, AsaRadial, CajaValor, Flecha, Triada,
                    _archivo_permitido, _campos_activos, _campos_visibles, _Panel, _permitir_archivo,
                    _ruta_de_archivo, _rutas_de_archivos, TOPE_VARIOS, celdas_validas, repetible_evaluado, repetible_valido, nueva_fila, ampliar_seleccion, rearmar_referencia, asas_de, coordenadas_de_asa, curvas_para_editar,
                    escrituras_de_asa, medida_de_asa, motivos_deshabilitado, nombre_seleccion, partes_campo,
                    pasos_de, punto_de_asa, resolver_seleccion, sellar_curvas, tipos_seleccion)
from ...sdk_acciones import ejecutar
from ...sdk_interfaz import Barra
from ...sdk_vista import Rotulo, controles_de, primitivas, separar_botones
from ...nucleo import geometria as geo
from ...timeline.documento import CalculoDiferido
from ...timeline import entidades as ent
from ...timeline.operaciones import ErrorOperacion
from ...timeline.parametros import ANGULO, ESCALAR, LONGITUD, ErrorExpresion
from .. import manipuladores as man
from ..aspectos_ui import BotonColor, _icono_color
from ..panel_plugins import contenido
from ..vista_plugins import ControlesEnVista, capas_de_visor
from ..comando import (entero_de, _ComboSinRueda, Botones, Casilla, Comando, Deslizador, DosTopes, Entero, ErrorArchivo, ErrorComando, Expresion, Info, ListaSeleccion,
                       Opciones, Personalizado, Seleccion, Texto, buscar_misma, hit_desde_ref, hits, hits_cuerpos)
from ..formulario import NumeroEntero, describir_ref, texto_filtros, un_renglon
from ..iconos import DIBUJOS, icono as icono_ui

_UNIDADES = {"longitud": LONGITUD, "angulo": ANGULO, "escalar": ESCALAR}


def _evaluar_o_nada(ctx, valor, tipo):
    """`ctx.evaluar` de una expresión de un subcampo; None si no vale."""
    try:
        return ctx.evaluar(valor, _UNIDADES[tipo])
    except ErrorExpresion:
        return None


def _visible_segura(funcion, valores):
    try:
        return bool(funcion(valores))
    except Exception:      # una función de plugin que falla solo oculta su campo
        return False


def _preferencias_de_la_tarjeta(tipo, campos):
    """SDK 1.84: las preferencias del plugin, leídas una sola vez, si algún campo arranca con una (`inicial_de`); {} si el
    plugin no está activo."""
    if not any("inicial_de" in partes_campo(c)[3] for c in campos):
        return {}
    try:
        return _sdk.preferencias_de(_sdk.id_de_tipo(tipo))
    except ValueError:
        return {}


def _inicial_de_preferencia(preferencias, tipo_campo, extras, defecto):
    """SDK 1.84: lo que la persona guardó en la preferencia `inicial_de`; sin ella, o con un valor que el campo ya no
    admite (fuera de `opciones`, o de `minimo`-`maximo` en un entero), queda el de PARAMS."""
    if extras["inicial_de"] not in preferencias:
        return defecto
    valor = preferencias[extras["inicial_de"]]
    if "opciones" in extras and valor not in extras["opciones"]:
        return defecto
    if tipo_campo == "color" and not re.fullmatch("#[0-9A-Fa-f]{6}", valor):
        return defecto
    if tipo_campo == "entero" and not extras.get("minimo", 0) <= valor <= extras.get("maximo", 100000):
        return defecto
    return valor


class _ComandoPlugin(Comando):
    ERROR_EN_UN_RENGLON = True       # P-410: el error que levanta el plugin no ocupa 2 renglones en la tarjeta
    CAMPOS_SDK = ()
    _en_vista = None          # controles y dibujos del plugin mientras la tarjeta está abierta
    VERTICES_DE_ANTES = True  # un vértice que nace en la previa daba «La pieza cambió y no sé cuál era»

    def al_tocar_paso(self, panel, op_id):
        # SDK 1.66: un paso del timeline puede entrar a un campo que acepta operaciones
        if panel.elegir_operacion(op_id):
            return
        super().al_tocar_paso(panel, op_id)

    def preparar_panel(self, panel):
        if (siguiente := _sdk.SIGUIENTES.get(self.CLAVE)) and panel.ctx.op is None:   # SDK 1.55: solo al crear, no al editar
            panel.aceptado.connect(lambda _op: QTimer.singleShot(0, lambda: _abrir_siguiente(panel, siguiente)))
        if VISTAS.get(self.CLAVE) or any(controles_de(self.CAMPOS_SDK)):
            def ancla(a, v, ctx=panel.ctx):
                return _punto_ancla(a, ctx.estado, v)
            self._en_vista = ControlesEnVista(panel, ancla)

    def al_cambiar(self, panel, clave):
        if self._en_vista is not None:
            self._en_vista.actualizar()

    def al_cerrar(self, ctx):
        if self._en_vista is not None:
            self._en_vista.cerrar()
            self._en_vista = None

    def campos_visibles(self, valores):
        return _campos_visibles(self.CAMPOS_SDK, valores)

    def dibujos(self, v, ctx):
        """Lo que la `vista` del plugin quiere pintar con lo que hay en la tarjeta."""
        funcion = VISTAS.get(self.CLAVE)
        return () if funcion is None else funcion(self._valores_vivos(v, ctx), ctx.estado.copia())

    def _defectos(self):
        return self.CLASE_OP.PARAMS

    def campos(self, ctx):
        self._avisos = {}      # clave de cada campo «calculado» → su aviso «⚠», o "" (B-2127)
        preferencias = _preferencias_de_la_tarjeta(self.CLAVE, self.CAMPOS_SDK) if ctx.op is None else {}
        campos, a_la_vista = [], {}                  # a_la_vista: cuántos van a la vista en cada paso (o en toda la tarjeta)
        pasos = pasos_de(self.CAMPOS_SDK)
        if pasos:                                    # SDK 1.55: un solo paso a la vez; `_paso` no es parámetro del plugin
            nombres = {n: f"{i}. {n}" for i, (n, _claves) in enumerate(pasos, 1)}
            campos.append(Opciones("_paso", "Paso", nombres, pasos[0][0], ayuda="Elegí el paso de la tarjeta."))
        for campo in self.CAMPOS_SDK:
            clave, etiqueta, tipo, extras = partes_campo(campo)
            paso = extras.get("paso")
            defecto = self._defectos().get(clave)     # un «calculado» no es parámetro
            if "inicial_de" in extras and ctx.op is None:     # SDK 1.84: al crear arranca con la preferencia, al editar manda el paso
                defecto = _inicial_de_preferencia(preferencias, tipo, extras, defecto)
            fijo = extras.get("a_la_vista", False)        # P-580: un campo condicional que no va a «Más opciones» ni ocupa cupo
            kw = {"ayuda": extras.get("ayuda", ""), "avanzado": not fijo and a_la_vista.get(paso, 0) >= CAMPOS_VISIBLES}
            if extras.get("oculto"):      # P-527: vive en PARAMS y en `valores`, pero nunca se dibuja
                kw["visible_si"] = lambda v: False
            elif not fijo:
                a_la_vista[paso] = a_la_vista.get(paso, 0) + 1
            if "grupo" in extras:
                kw["grupo"] = extras["grupo"]
            if "grupo_hint" in extras:
                kw["grupo_hint"] = extras["grupo_hint"]
            if "etiqueta_si" in extras:
                kw["etiqueta_si"] = extras["etiqueta_si"]
            if "etiqueta_arriba" in extras:
                kw["etiqueta_arriba"] = extras["etiqueta_arriba"]
            if "al_lado" in extras:
                kw["al_lado"] = extras["al_lado"]
            if "visible_si" in extras and callable(extras["visible_si"]):
                # SDK 1.61: una función pasa tal cual (los comandos nativos ya la reciben así), con red
                kw["visible_si"] = lambda v, f=extras["visible_si"]: _visible_segura(f, v)
            elif "visible_si" in extras:
                kw["visible_si"] = lambda v, c=clave: c in _campos_visibles(self.CAMPOS_SDK, v)
            if paso is not None:
                antes = kw.get("visible_si")
                kw["visible_si"] = lambda v, p=paso, a=antes: v.get("_paso", pasos[0][0]) == p and (a is None or a(v))
            if "habilitado_si" in extras:
                kw["motivo_si"] = lambda v, c=clave: motivos_deshabilitado(self.CAMPOS_SDK, v).get(c)
            if tipo == "calculado":
                campo = Info(clave, etiqueta, lambda v, ctx, f=extras["calcular"], c=clave: self._calculado(f, v, ctx, c), **kw)
                campo.derivado = True      # B-2579: con un valor mal escrito muestra «—», no la cuenta del valor anterior
            elif tipo == "color":
                campo = Personalizado(clave, etiqueta, lambda p, c=clave, t=etiqueta, m=extras.get("muestras"): _color(p, c, t, m),
                                      defecto=defecto, **kw)
            elif tipo == "archivo":
                campo = Personalizado(clave, etiqueta, lambda p, c=clave, e=extras: _archivo(p, c, e),
                                      defecto=defecto, **kw)
            elif tipo == "celdas":
                campo = Personalizado(clave, etiqueta, lambda p, c=clave, e=extras: _celdas(p, c, e),
                                      defecto=defecto, **kw)
            elif tipo == "repetible":
                campo = Personalizado(clave, etiqueta, lambda p, c=clave, e=extras: _repetible(p, c, e),
                                      defecto=defecto, ancho_completo=True, **kw)
            elif tipo == "deslizador":
                campo = Deslizador(clave, etiqueta, defecto, extras["minimo"], extras["maximo"],
                                   extras.get("decimales", 0), **kw)
            elif tipo == "rango":
                campo = DosTopes(clave, etiqueta, defecto, extras["minimo"], extras["maximo"], extras.get("decimales", 0),
                                 **kw)
            elif seleccion := tipos_seleccion(tipo):
                clase = ListaSeleccion if extras.get("lista") else Seleccion
                # SDK 1.66: «operacion» no es un filtro del visor (se elige tocando el paso en el timeline)
                campo = clase(clave, etiqueta, set(seleccion[0]) - {"operacion"},
                              minimo=0 if extras.get("opcional") else 1,
                              maximo=None if seleccion[1] else 1, **kw)
                campo.cuerpo_primero = {"cuerpo", "cara"} <= set(seleccion[0])      # B-2576
                campo.toma_clics = fijo                                                 # B-2575
                if "operacion" in seleccion[0]:
                    campo.acepta_operaciones = True
                # de varios: la ventana y el lazo también toman aristas, vértices y caras planas
                campo.lazo = seleccion[1] and bool(set(seleccion[0]) & {"arista", "vertice", "cara_plana"})
            elif tipo == "casilla":
                campo = Casilla(clave, etiqueta, defecto, **kw)
            elif tipo == "texto":
                campo = Texto(clave, etiqueta, defecto, **kw)
            elif tipo == "entero":
                campo = Entero(clave, etiqueta, defecto, extras.get("minimo", 0), extras.get("maximo", 100000),
                               expresion=extras.get("expresion", False), **kw)
            elif tipo == "opciones" and "iconos" in extras:      # SDK 1.41: mosaico de miniaturas
                dibujos = {k: _icono_comando(f"{self.CLAVE}:{clave}:{k}", extras["iconos"][k]) for k in extras["opciones"]}
                campo = Botones(clave, etiqueta, {k: (t, dibujos[k]) for k, t in extras["opciones"].items()}, defecto,
                                lado=32, por_fila=extras.get("por_fila", 6), **kw)
            elif tipo == "opciones" and "por_fila" in extras:      # P-580: botones con el nombre escrito
                campo = Botones(clave, etiqueta, extras["opciones"], defecto, por_fila=extras["por_fila"], **kw)
            elif tipo == "opciones":
                campo = Opciones(clave, etiqueta, extras["opciones"], defecto, **kw)
            else:
                # B-2094: la regla vacía hace que la tarjeta la evalúe al teclear, como en los comandos propios
                campo = Expresion(clave, etiqueta, defecto, tipo=_UNIDADES[tipo], validar=lambda _v: None, **kw)
            campos.append(campo)
        return campos

    def grupo_de(self, campo, hit, valores, ctx):
        """«ampliar»: un clic mete (o saca) la cadena tangente o todo lo que tiene la misma propiedad."""
        modo = next((partes_campo(c)[3].get("ampliar") for c in self.CAMPOS_SDK if c[0] == campo.clave), None)
        if modo is None or not hit.get("ref"):
            return None
        grupo = hits(ampliar_seleccion(hit["ref"], ctx.estado, modo), ctx.estado)
        actuales = valores.get(campo.clave) or []      # lo ya elegido es esa misma entrada, para poder sacarlo
        return [buscar_misma(actuales, h, ctx.estado) or h for h in grupo]

    def resaltes_extra(self, panel):
        """SDK 1.86: lo elegido dentro de las filas de un «repetible» también se resalta en la vista."""
        prims = []
        for campo in self.CAMPOS_SDK:
            clave, _etiqueta, tipo, extras = partes_campo(campo)
            if tipo != "repetible":
                continue
            claves = [c[0] for c in extras["campos"] if c[2] in _SUBTIPOS_SELECCION]
            for fila in panel.valores.get(clave) or ():
                for k in claves:
                    if isinstance(fila.get(k), dict):
                        prims.extend(hit_desde_ref(fila[k], panel.ctx.estado)["dibujo"])
        return prims

    def construir(self, v, ctx):
        params = self._params(v, ctx, ctx.op.p if ctx.op is not None else self.CLASE_OP.PARAMS)
        return self.crear_op(self.CLASE_OP, v, ctx, **params)

    def _params(self, v, ctx, base):
        """Lo elegido en la tarjeta, con la forma que guardan PARAMS (referencias persistentes, ids de cuerpo)."""
        params = deepcopy(base)
        activos = _campos_activos(self.CAMPOS_SDK, v)
        for campo in self.CAMPOS_SDK:
            clave, etiqueta, tipo, extras = partes_campo(campo)
            if tipo == "calculado":
                continue
            valor = v[clave]
            if clave not in activos or extras.get("opcional") and not valor:      # queda el valor de PARAMS
                params[clave] = deepcopy(self._defectos()[clave])
                continue
            if tipo == "rango":
                valor = _par(valor, extras)
            elif tipo == "celdas":
                try:
                    valor = celdas_validas(valor, extras["columnas"], extras["filas"])
                except ValueError as exc:     # un diseño de otro puede traer celdas que ya no existen
                    raise ErrorComando(str(exc)) from exc
            elif tipo == "repetible":
                try:
                    valor = repetible_valido(valor, extras)
                except ValueError as exc:     # filas de más o de menos, o un valor que ya no corresponde
                    raise ErrorComando(f"{etiqueta}: {exc}") from exc
                _comprobar_expresiones(valor, extras, ctx)
                valor = _filas_con_referencias(valor, extras, ctx)
            elif tipo == "archivo" and extras.get("modo") == "varios":
                if not valor:
                    raise ErrorComando(f"Elegí archivos: {etiqueta}")
                if not all(_archivo_permitido(r) for r in valor):
                    raise ErrorComando("No se leyó: elegí los archivos.")
                try:
                    valor = _rutas_de_archivos(valor, etiqueta)
                except ValueError as exc:
                    raise ErrorComando(str(exc)) from exc
            elif tipo == "archivo":
                if valor and not _archivo_permitido(valor):     # P-424: antes de preguntar si existe
                    raise ErrorComando("No se leyó: elegí el archivo.")
                try:
                    valor = _ruta_de_archivo(valor, extras.get("modo", "abrir"), etiqueta)
                except ValueError as exc:
                    raise ErrorComando(str(exc)) from exc
            elif tipo == "cuerpo":
                if len(valor) != 1 or valor[0]["ref"].get("cuerpo") not in ctx.estado.cuerpos:
                    raise ErrorComando("Elegí un cuerpo válido")
                valor = valor[0]["ref"]["cuerpo"]
            elif tipo == "cuerpos":
                ids = [h["ref"].get("cuerpo") for h in valor]
                if not ids or any(c not in ctx.estado.cuerpos for c in ids):
                    raise ErrorComando(f"Elegí al menos un cuerpo: {etiqueta}")
                valor = ids
            elif seleccion := tipos_seleccion(tipo):
                if not valor and len(seleccion[0]) > 3:       # P-683: la lista de tipos no entra en el renglón
                    raise ErrorComando(f"Elegí: {etiqueta}")
                refs = _referencias([h.get("ref") for h in valor], tipo, seleccion, ctx)
                valor = refs if seleccion[1] else refs[0]
            params[clave] = valor
        return params

    def _valores_vivos(self, v, ctx):
        """La tarjeta como la recibe el plugin, salvo las expresiones, que llegan ya en mm y grados (None si no valen).
        Sin elegir, queda el vacío."""
        visibles = _campos_activos(self.CAMPOS_SDK, v)
        valores = {}
        for campo in self.CAMPOS_SDK:
            clave, _etiqueta, tipo, extras = partes_campo(campo)
            if tipo == "calculado":
                continue
            visto = clave in visibles
            valor = v[clave] if visto else self._defectos()[clave]
            if tipo == "rango":
                valor = _par(valor, extras)
            elif tipo == "archivo" and extras.get("modo") == "varios":
                valor = [r for r in valor if _archivo_permitido(r)] if isinstance(valor, list) else []
            elif tipo == "archivo" and not _archivo_permitido(valor):
                valor = ""                       # P-424: el plugin no ve una ruta que nadie eligió
            elif tipo in _UNIDADES:
                try:
                    valor = ctx.evaluar(valor, _UNIDADES[tipo])
                except ErrorExpresion:
                    valor = None
            elif tipo == "entero" and isinstance(valor, str):
                try:
                    valor = entero_de(ctx.evaluar, valor, extras.get("minimo", 0), extras.get("maximo", 100000))
                except ValueError:
                    valor = None
            elif tipo == "repetible":
                valor = repetible_evaluado(valor, extras, lambda v, t: _evaluar_o_nada(ctx, v, t))
            elif visto and (seleccion := tipos_seleccion(tipo)):
                refs = [h["ref"] for h in valor]
                if tipo in ("cuerpo", "cuerpos"):
                    refs = [r["cuerpo"] for r in refs]
                valor = refs if seleccion[1] else refs[0] if refs else "" if tipo == "cuerpo" else None
            valores[clave] = deepcopy(valor)
        return valores

    def _calculado(self, funcion, v, ctx, clave=None):
        """El renglón de un campo «calculado»: `funcion(valores, estado)`. Un «⚠ …» del plugin queda anotado (B-2127)."""
        try:
            texto = _renglon(str(funcion(self._valores_vivos(v, ctx), ctx.estado.copia()) or ""))
            if clave is not None:
                self._avisos[clave] = texto[1:].strip() if texto.startswith("⚠") else ""
            return texto
        except Exception as exc:     # el error del plugin, en un renglón
            return _renglon(f"⚠ No disponible: {exc}")

    def desde_op(self, op, ctx):
        valores = deepcopy(op.p)
        for campo in self.CAMPOS_SDK:
            clave, _etiqueta, tipo, _extras = partes_campo(campo)
            if tipo in ("cuerpo", "cuerpos"):
                valores[clave] = hits_cuerpos(valores[clave], ctx.estado)
            elif tipos_seleccion(tipo):
                refs = valores[clave] if isinstance(valores[clave], list) else [valores[clave]]
                valores[clave] = hits(curvas_para_editar([r for r in refs if isinstance(r, dict)], ctx.estado),
                                      ctx.estado)
        return valores


def _comprobar_expresiones(filas, extras, ctx):
    """B-2094: una expresión mal escrita en una fila se dice acá; si no, el plugin recibía None o el texto crudo."""
    for i, fila in enumerate(filas, 1):
        for c in extras["campos"]:
            clave, etiqueta, tipo, _extras = partes_campo(c)
            if tipo in _UNIDADES:
                try:
                    ctx.evaluar(fila[clave], _UNIDADES[tipo])
                except ErrorExpresion as exc:
                    raise ErrorExpresion(f"Fila {i}, {etiqueta}: {exc}") from exc


def _filas_con_referencias(filas, extras, ctx):
    """SDK 1.86: lo elegido en los subcampos de selección de cada fila, como referencia persistente y comprobada."""
    for i, fila in enumerate(filas, 1):
        for c in extras["campos"]:
            if c[2] in _SUBTIPOS_SELECCION and fila[c[0]] is not None:
                try:
                    fila[c[0]] = _referencias([fila[c[0]]], c[2], tipos_seleccion(c[2]), ctx)[0]
                except ErrorComando as exc:
                    raise ErrorComando(f"Fila {i}: {exc}") from exc
    return filas


def _abrir_siguiente(panel, tipo):
    """SDK 1.55: abre la tarjeta del comando encadenado con los valores de los campos que se llaman igual y son del mismo
    tipo (los de selección no: lo elegido quedó atrás con el cambio que acaba de entrar)."""
    from . import CATALOGO
    ventana, clase = panel.ctx.ventana, CATALOGO.get(tipo)
    if ventana is None or clase is None or getattr(ventana, "panel", None) is not None:
        return                  # sin ventana, sin el comando, o la persona ya abrió otra tarjeta: no se le pisa
    nuevos = {partes_campo(c)[0]: partes_campo(c)[2] for c in clase.CAMPOS_SDK}
    valores = {k: deepcopy(panel.valores[k]) for k, t in ((partes_campo(c)[0], partes_campo(c)[2])
                                                          for c in panel.comando.CAMPOS_SDK)
               if nuevos.get(k) == t and k in panel.valores and not tipos_seleccion(t) and t != "calculado"}
    ventana.ejecutar_comando(clase(), None, valores or None)


def _par(valor, extras):
    """[desde, hasta] como lo guarda un «rango»: el deslizador doble entrega decimales de más."""
    decimales = extras.get("decimales", 0)
    return [round(float(x), decimales) if decimales else int(round(x)) for x in valor]


def _referencias(refs, tipo, seleccion, ctx):
    """Las referencias persistentes nativas de lo elegido, comprobadas con la misma regla que usará el paso."""
    tipos, varios = seleccion
    if not refs or not all(isinstance(r, dict) for r in refs) or not varios and len(refs) > 1:
        raise ErrorComando(f"Elegí: {nombre_seleccion(tipos)}")
    refs = sellar_curvas([rearmar_referencia(r, ctx.estado) for r in deepcopy(refs)], ctx.estado)
    try:
        resolver_seleccion(refs, ctx.estado, tipo)
    except ErrorOperacion as exc:
        raise ErrorComando(f"Volvé a elegir: {nombre_seleccion(tipos)}") from exc
    return refs


class _ComandoPluginConAsas(_ComandoPlugin):
    """Tarjeta cuyos campos declaran asas (`sdk.Flecha`…): las pone en la vista, sobre lo elegido."""
    ASAS_SDK = ()
    SIGUE_ASAS = True                      # P-697 y P-700: la vista se aleja si un cambio saca un asa de la pantalla
    _armadas = (None, ())                  # (de qué elección salieron, manipuladores)
    _sobre = (None, {})                    # (elección, {campo: de dónde sale la flecha que va sobre el resultado})

    def _eleccion(self, v):
        return repr([(clave, [h.get("ref") for h in v.get(a.ancla) or []] if isinstance(a.ancla, str) else 0,
                      [h.get("ref") for h in v.get(a.direccion_de) or []] if getattr(a, "direccion_de", None) else None)
                     for clave, a in self.ASAS_SDK])

    def previa_lista(self, panel, estado):
        gestor = panel.manipuladores
        if gestor is None:
            return
        sobre = {}
        for clave, asa in self.ASAS_SDK:
            if getattr(asa, "sobre_resultado", False) and (donde := _ancla(asa, panel.ctx.estado, panel.valores)):
                direccion = man.unitario(donde[1])
                corrido = gestor.valor(clave) * asa.factor
                cara = _cara_resultado(panel.ctx.estado, estado, direccion * (-1.0 if corrido < 0 else 1.0))
                if cara is not None:
                    sobre[clave] = cara - direccion * corrido
        if sobre or self._sobre[1]:      # el arrastre en curso guarda su propio origen: moverlo acá no lo altera
            self._sobre = (self._eleccion(panel.valores), sobre)
            gestor.actualizar()

    def manipuladores(self, ctx, v):
        visibles = _campos_activos(self.CAMPOS_SDK, v)      # un campo oculto o gris tampoco muestra su asa
        asas = [(clave, asa) for clave, asa in self.ASAS_SDK if clave in visibles]
        # Solo dependen de lo elegido: arrastrando no se vuelve a resolver la geometría en cada movimiento.
        eleccion = self._eleccion(v)
        centros = {clave: [_numero(ctx, v.get(k)) for k in (clave, a.y, a.z)]
                   for clave, a in asas if isinstance(a, Triada)}      # la tríada se corre con sus tres valores
        sobre = self._sobre[1] if self._sobre[0] == eleccion else {}
        calculadas, puntos = {}, {}
        if any(callable(getattr(a, "direccion", None)) or callable(a.ancla) for _c, a in asas):   # SDK 1.75 y 1.87: dependen de los valores
            vivos = self._valores_vivos(v, ctx)
            calculadas = {c: _direccion_calculada(a, vivos) for c, a in asas if callable(getattr(a, "direccion", None))}
            puntos = {c: _ancla_calculada(a, vivos) for c, a in asas if callable(a.ancla)}
        de = (ctx.estado, eleccion, repr([c for c, _a in asas]), repr(centros), repr(sobre), repr(calculadas), repr(puntos))
        if self._armadas[0] != de:
            armadas = [_manipulador(clave, asa, ctx.estado, v, centros.get(clave), sobre.get(clave), calculadas.get(clave),
                                    puntos.get(clave))
                       for clave, asa in asas]
            nativas = {clave for clave, a in asas if not isinstance(a, AsaPropia)}
            sin_caja = {c[0] for c in self.CAMPOS_SDK if c[2] in ("deslizador", "rango")}     # no son una medida con unidad
            for m in armadas:       # un campo, una caja: con dos asas la lleva la del programa (la flecha)
                if isinstance(m, _AsaPropia):
                    m.con_caja = m.clave not in nativas | sin_caja
            self._armadas = (de, armadas)
        return self._armadas[1]


class _SoloCaja(man.Manipulador):
    """`sdk.CajaValor`: la caja de valor en el ancla, sin asa."""

    def __init__(self, clave, punto):
        self.clave, self.punto, self.ident = clave, punto, f"caja:{clave}"

    def cajas(self, g, arrastre):
        return [(self.clave, self.punto)]


def _punto_de(entidad):
    if entidad.tipo == "curva_boceto":                       # no tiene área: el medio de la curva
        return man.centroide(entidad.forma)
    if entidad.forma is None and entidad.eje is not None:     # un eje de construcción o del origen: su punto
        return entidad.eje[0]
    return ent.como_punto(entidad)


def _direccion_calculada(asa, vivos):
    """SDK 1.75: el vector unitario que da `asa.direccion(valores)`; None si falla o no es un vector no nulo (el asa no sale)."""
    try:
        d = np.asarray(asa.direccion(vivos), float)
    except Exception:      # una función de plugin que falla solo deja sin asa
        return None
    largo = float(np.linalg.norm(d)) if d.shape == (3,) and np.all(np.isfinite(d)) else 0.0
    return tuple(d / largo) if largo > 1e-9 else None


def _ancla_calculada(asa, vivos):
    """SDK 1.87: el punto (x, y, z) que da `asa.ancla(valores)`; None si falla o no son tres números (el asa no sale)."""
    try:
        p = np.asarray(asa.ancla(vivos), float)
    except Exception:      # una función de plugin que falla solo deja sin asa
        return None
    return tuple(float(x) for x in p) if p.shape == (3,) and np.all(np.isfinite(p)) else None


def _ancla(asa, estado, v, calculada=None, punto=None):
    """(punto, dirección) de donde sale el asa; None mientras lo elegido no la dé. `calculada`: la dirección de una
    `direccion` que es una función (`_direccion_calculada`); `punto`: el de un `ancla` que es una función (`_ancla_calculada`)."""
    direccion = getattr(asa, "direccion", getattr(asa, "eje", None))
    if callable(direccion):
        if calculada is None:
            return None
        direccion = calculada
    elegidas = []
    if isinstance(asa.ancla, str):
        elegidas = [e for h in v.get(asa.ancla) or [] if (e := man.entidad(h, estado)) is not None]
        if not elegidas:
            return None
        punto = np.mean([_punto_de(e) for e in elegidas], axis=0)
    elif callable(asa.ancla):
        if punto is None:
            return None
        punto = np.asarray(punto, float)
    else:
        punto = np.asarray(asa.ancla, float)
    if getattr(asa, "direccion_de", None):
        elegidas_dir = [e for h in v.get(asa.direccion_de) or [] if (e := man.entidad(h, estado)) is not None]
        if elegidas_dir:
            try:
                base_d, d = ent.como_eje(elegidas_dir[0])
                direccion = man.unitario(d)
                punto = base_d + direccion * float((punto - base_d) @ direccion)
            except ent.ErrorReferencia:
                vdir = _punto_de(elegidas_dir[0]) - punto
                if float(vdir @ vdir) > 1e-12:
                    direccion = man.unitario(vdir)
        if isinstance(direccion, str) or direccion is None:
            direccion = (1.0, 0.0, 0.0)
        else:
            direccion = man.unitario(np.asarray(direccion, float))
        return punto, direccion
    if direccion == "normal":
        direccion = next((e.plano.normal for e in elegidas if e.plano is not None), None)
        if direccion is None:
            return None
    elif direccion == "eje":
        try:
            base, d = ent.como_eje(elegidas[0])
        except ent.ErrorReferencia:
            return None
        direccion = man.unitario(d)
        punto = base + direccion * float((punto - base) @ direccion)     # el centro, sobre el eje
    return punto, direccion


def _numero(ctx, texto):
    try:
        return float(ctx.evaluar(str(texto), LONGITUD))
    except Exception:  # noqa: BLE001 — lo tecleado no vale: ya lo marca la tarjeta
        return 0.0


def _cara_resultado(antes, despues, direccion):
    """Centro de la cara plana NUEVA del resultado que mira hacia `direccion` y llega más lejos; None si no hay."""
    mejor = None
    for ident, cuerpo in despues.cuerpos.items():
        viejo = antes.cuerpos.get(ident)
        if cuerpo.tipo == "malla" or viejo is not None and viejo.forma.IsSame(cuerpo.forma):
            continue
        viejas = [] if viejo is None else [np.array(man.centroide(c)) for c in geo.caras(viejo.forma)]
        for cara in geo.caras(cuerpo.forma):
            plano = geo.plano_de_cara(cara)
            if plano is None or float(plano.normal @ direccion) < 0.99:
                continue
            c = np.array(man.centroide(cara), float)
            if (mejor is None or c @ direccion > mejor @ direccion) and not any(np.allclose(c, o) for o in viejas):
                mejor = c
    return mejor


def _punto_ancla(ancla, estado, v):
    """El punto 3D del ancla de un control de la vista; None mientras lo elegido no lo dé."""
    if not isinstance(ancla, str):
        return np.asarray(ancla, float)
    elegidas = [e for h in v.get(ancla) or [] if (e := man.entidad(h, estado)) is not None]
    return np.mean([_punto_de(e) for e in elegidas], axis=0) if elegidas else None


class _AsaPropia(man.Manipulador):
    """`sdk.AsaPropia`: los dibujos y el gesto son del plugin; dónde está se pregunta al dibujar, con los valores de la
    tarjeta. Un error del plugin es un renglón en la tarjeta y el asa no se ve."""

    _candidato_cerca = man.Posicion._candidato_cerca      # el enganche de la posición del agujero
    _ofrecidos = man.Posicion._ofrecidos                  # de donde saca `_candidato_cerca` sus candidatos
    normales = None                                       # sin normales: se ofrecen todos (B-1190)

    def __init__(self, clave, asa, ancla, direccion, candidatos=()):
        self.candidatos = list(candidatos)
        self.clave, self.asa, self.ancla, self.direccion = clave, asa, ancla, direccion
        self.ident, self.minimo, self.maximo = f"propia:{clave}", asa.minimo, asa.maximo
        self._aviso, self.con_caja = "", True

    def _fallo(self, g, exc):
        aviso = f"⚠ Asa del plugin: {exc}"
        if aviso != self._aviso:
            self._aviso = aviso
            g.panel._mostrar(aviso if len(aviso) <= 60 else aviso[:59] + "…", aviso=True)

    def _valores(self, g):
        valores = g.panel.comando._valores_vivos(g.panel.valores, g.ctx)
        try:
            valores["_mm_por_pixel"] = 1.0 / g.visor.px_por_mm()   # SDK 1.68: tamaño de pantalla constante
        except Exception:      # noqa: BLE001 — sin el dato, el dibujo usa su tamaño de modelo de siempre
            pass
        return valores

    def _donde(self, g):
        """(valores, medida, punto) ahora; None si la tarjeta todavía no los da."""
        try:
            v = self._valores(g)
            if self.asa.donde is None and v[self.clave] is None:
                return None                     # lo tecleado no vale: ya lo marca la tarjeta
            medida = medida_de_asa(self.asa, self.clave, v)
            return v, medida, punto_de_asa(self.asa, self.ancla, self.direccion, medida)
        except Exception as exc:
            self._fallo(g, exc)
            return None

    def dibujar(self, g, activo):
        donde = self._donde(g)
        if donde is None:
            return []
        valores, _medida, p = donde
        enganche = next((c for c, _t in self.candidatos if np.linalg.norm(c - p) < 1e-3), None)
        return man.marcas_enganche(self, g, self.candidatos, enganche) + self._propio(g, activo, valores, p)

    def _propio(self, g, activo, valores, p):
        """Los dibujos del asa (sin las marcas de enganche, que no se agarran)."""
        color = man.AMARILLO if activo is None else man.AMARILLO_ACTIVO
        if self.asa.dibujos is None:
            return man._disco(g.visor, p, 6 * self.esc(g, p), color, man.BORDE_ESFERA)
        try:
            dibujos = tuple(self.asa.dibujos(tuple(float(x) for x in p), valores) or ())
            capas, rotulos = primitivas(dibujos)
            if rotulos or any(d.pantalla for d in dibujos):
                raise ValueError("un asa no lleva textos ni dibujos de pantalla")
        except Exception as exc:
            self._fallo(g, exc)
            return []
        prims = capas_de_visor(capas)
        return prims if activo is None else [(t, pts, color, extra) for t, pts, _c, extra in prims]

    def tocar(self, g, q):
        donde = self._donde(g)
        if donde is None:
            return float("inf"), None
        s, ok = g.pantalla(donde[2])
        mejor = float(np.linalg.norm(s[0] - q)) if ok[0] else float("inf")
        for tipo, puntos, _color, _extra in self._propio(g, None, donde[0], donde[2]):
            s, ok = g.pantalla(puntos)
            paso = 3 if tipo in ("tris", "silueta") else 2 if tipo == "lineas" else 1
            for i in range(0, len(s) - paso + 1, paso):
                if paso == 1:
                    d = float(np.linalg.norm(s[i] - q)) if ok[i] else float("inf")
                else:
                    vuelta = [*range(i, i + paso), i][: paso + (paso == 3)]
                    d = man._dist_segmentos_px(q, s[vuelta], ok[vuelta])
                mejor = min(mejor, d)
        # 0 es «la sub-asa»: con None el gestor no distingue el asa bajo el mouse de las demás
        return (min(mejor, man.TOL_PX - 1e-6), 0) if mejor <= self.asa.agarre else (float("inf"), None)

    def _gesto(self, g, pos):
        """Dónde está el cursor medido sobre la guía; None si desde esta vista no se puede."""
        o, r = g.rayo(pos)
        if self.asa.guia == "recta":
            return man.recta_rayo(o, r, self.ancla, self.direccion)
        q = man.plano_rayo(o, r, self.ancla, man.unitario(self.direccion))
        if q is None:
            return None
        x, y = coordenadas_de_asa(self.asa, self.ancla, self.direccion, q)
        return np.array((x, y)) if self.asa.guia == "plano" else float(np.degrees(np.arctan2(y, x)))

    def empezar(self, g, pos, sub):
        donde, s = self._donde(g), self._gesto(g, pos)
        if donde is None or s is None:
            return None
        return {"m0": np.asarray(donde[1], float), "s0": s, "previo": s, "giro": 0.0}

    def mover(self, g, estado, pos):
        s = self._gesto(g, pos)
        if s is None:
            return {}
        if self.asa.guia == "giro":              # se acumula: más de media vuelta no salta
            estado["giro"] += (s - estado["previo"] + 180) % 360 - 180
            estado["previo"], medida = s, float(estado["m0"]) + estado["giro"]
        elif self.asa.guia == "plano":
            imantado = self._candidato_cerca(g, pos)
            xy = (coordenadas_de_asa(self.asa, self.ancla, self.direccion, imantado) if imantado is not None
                  else estado["m0"] + s - estado["s0"])
            medida = tuple(float(x) for x in xy)
        else:
            medida = float(estado["m0"] + s - estado["s0"])
        try:
            return escrituras_de_asa(self.asa, self.clave, medida, self._valores(g), g.panel.comando.CAMPOS_SDK)
        except Exception as exc:
            self._fallo(g, exc)
            return {}

    def cajas(self, g, arrastre):
        donde = self._donde(g)
        return [] if donde is None or not self.con_caja else [(self.clave, donde[2])]


def _manipulador(clave, asa, estado, v, corrido=None, base=None, calculada=None, punto_calculado=None):
    """El manipulador nativo que dibuja y arrastra un descriptor del SDK; None si todavía no tiene dónde ir. `corrido`:
    los tres valores de una tríada; `base`: de dónde sale la flecha que va sobre el resultado."""
    donde = _ancla(asa, estado, v, calculada, punto_calculado)
    if donde is None:
        return None
    punto, direccion = donde
    punto = punto if base is None else base
    if isinstance(asa, Triada):
        triada = man.Triada(punto + np.array(corrido), claves=(clave, asa.y, asa.z), giros=tuple(asa.giros) or None)
        triada.ident = f"triada:{clave}"
        return triada
    if isinstance(asa, CajaValor):
        return _SoloCaja(clave, punto)
    if isinstance(asa, AsaPropia):
        caras = [e for h in v.get(asa.enganche) or [] if (e := man.entidad(h, estado)) is not None and e.tipo in ("cara", "perfil")]
        return _AsaPropia(clave, asa, punto, direccion,
                          [(np.asarray(q, float), t) for e in caras for q, t in man.puntos_enganche_cara(e.forma)])
    topes = {"minimo": asa.minimo, "maximo": asa.maximo}
    if isinstance(asa, Angulo):
        clase = man.AnilloAngulo if isinstance(asa, AnilloAngulo) else man.Angulo
        return clase(clave, punto, direccion, asa.inicio or (0, 0, 0), **topes)
    clase = {Flecha: man.Flecha, AsaRadial: man.AsaRadialEje}[type(asa)]
    return clase(clave, punto, direccion, factor=asa.factor, **topes)


class _PanelVivo(QWidget):
    """El contenido de un panel de plugin (SDK 1.42): se vuelve a calcular cuando cambia el diseño y después de cada botón
    o fila con acción, que corre la `@plugin.accion` del mismo plugin como un solo paso de deshacer."""

    def __init__(self, comando, ctx):
        super().__init__()
        self.comando, self.ctx, self._aviso = comando, ctx, ""
        self.setObjectName("panel_vivo_plugin")
        self._caja = QVBoxLayout(self)
        self._caja.setContentsMargins(0, 0, 0, 0)
        self._pendiente = QTimer(self, singleShot=True, interval=0)     # varios avisos seguidos: un solo recálculo
        self._pendiente.timeout.connect(self.refrescar)
        self._avisar = self._pendiente.start
        ctx.doc.suscribir(self._avisar)
        self.destroyed.connect(lambda *_: self._soltar())
        self.refrescar()

    def _soltar(self):
        with suppress(ValueError):
            self.ctx.doc.desuscribir(self._avisar)

    def refrescar(self):
        from ...api import Sesion
        self._pendiente.stop()      # la acción ya lo recalculó: el aviso de su propio cambio sobra
        while self._caja.count():
            viejo = self._caja.takeAt(0).widget()
            viejo.hide()
            viejo.setParent(None)      # ya no es hijo: nadie lo encuentra mientras Qt lo borra
            viejo.deleteLater()
        try:
            nuevo = contenido(self.comando.PANEL_SDK.funcion(Sesion(self.ctx.doc)), self._accion)
        except Exception as exc:     # el error del plugin, en un renglón dentro del panel
            nuevo = contenido(_renglon(f"⚠ No disponible: {exc}"))
        self._caja.addWidget(nuevo)
        if self._aviso:
            self._caja.addWidget(contenido(_renglon(f"⚠ No disponible: {self._aviso}")))
        tarjeta = self.parent()
        while tarjeta is not None and not hasattr(tarjeta, "_reubicar"):
            tarjeta = tarjeta.parent()
        if tarjeta is not None:        # el contenido cambió de alto: la tarjeta lo sigue (sin esto la tabla queda cortada)
            tarjeta._reubicar()

    def _accion(self, nombre, valores):
        from ...api import Sesion, llamar
        from ..puente import conectar_sesion
        sesion = Sesion(self.ctx.doc)
        conectar_sesion(sesion, self.ctx.ventana)         # las herramientas que usan la ventana (elegir, capturar…)
        r = llamar(sesion, f"plugin_{_sdk.id_de_tipo(self.comando.CLAVE)}__{nombre}", {"values": valores})
        self._aviso = "" if r["ok"] else _renglon(r["mensaje"].rpartition("como estaba): ")[2])
        self.refrescar()


class _PanelPlugin(Comando):
    """Panel de un plugin: muestra lo que devuelve su función (texto, tablas, gráficos, imágenes y, desde SDK 1.42,
    botones) y no agrega pasos."""
    SIN_OP = True
    PREVIA = False
    TEXTO_ACEPTAR = "Cerrar"
    PANEL_SDK = None

    def campos(self, ctx):
        return [Personalizado("contenido", "", self._vivo(ctx), ancho_completo=True)]

    def _vivo(self, ctx):
        def crear(_panel):
            self._contenido = _PanelVivo(self, ctx)
            return self._contenido
        return crear

    def al_cerrar(self, ctx):
        """Cerrada la tarjeta, el panel deja de escuchar al documento (el borrado de Qt llega después)."""
        contenido_vivo = getattr(self, "_contenido", None)
        if contenido_vivo is not None:
            contenido_vivo._soltar()
            self._contenido = None

    def preparar_panel(self, panel):
        panel.boton_cancelar.hide()        # «Cancelar» y «Cerrar» harían lo mismo; Esc sigue cerrando

    def aplicar(self, v, ctx):
        """Cerrar no cambia el diseño."""


class _BarraPlugin(Comando):
    """Mostrar u ocultar la barra de un plugin (lo resuelve la ventana antes de armar una tarjeta)."""
    SIN_OP = True
    PREVIA = False
    BARRA = None

    def campos(self, ctx):
        return []

    def aplicar(self, v, ctx):
        """No cambia el diseño."""


class _AccionPlugin(_ComandoPlugin):
    """Tarjeta de `@plugin.accion`: al Aceptar corre la función, que usa las herramientas de la app; no agrega un paso
    propio. La envuelve la transacción de Aceptar: un deshacer, o nada si algo falla."""
    SIN_OP = True
    PREVIA = False
    ACCION = None

    def _defectos(self):
        return self.ACCION.PARAMS

    def campos(self, ctx):     # UX-8: sin `vista` no hay previa (la función usa las herramientas sobre el diseño real)
        self._reloj, self._boton = None, ""
        if self.CLAVE in VISTAS or self.VIVA:
            return super().campos(ctx)
        return [*super().campos(ctx), Info("sin_previa", "", lambda _v, _c: "Previa no disponible: se ve al aceptar")]

    ERROR_EN_UN_RENGLON = True

    # ------------------------------------------------------------ P-603: la tarjeta viva

    def preparar_panel(self, panel):
        super().preparar_panel(panel)
        if not self.VIVA:
            return
        panel.boton_cancelar.hide()        # queda solo «Cerrar»; Esc también cierra, sin revertir nada
        doc = panel.ctx.doc
        self._base = len(doc._deshacer)    # shortcut: con 200 pasos o más la pila se poda y «Deshacer» se apaga antes
        self._deshacer_boton = None
        fila = QWidget(panel)
        botones = QHBoxLayout(fila)
        botones.setContentsMargins(10, 4, 10, 0)
        for clave, texto in self.ACCION.botones:
            boton = QPushButton(texto, objectName=f"boton_viva_{clave}", toolTip=texto, autoDefault=False)
            if clave == "deshacer":
                self._deshacer_boton = boton
                boton.clicked.connect(lambda _=False: self._deshacer_viva(panel))
            else:
                boton.clicked.connect(lambda _=False, c=clave: self._correr(panel, c))
            botones.addWidget(boton)
        caja = panel.layout()
        caja.insertWidget(caja.indexOf(panel._zona_mensaje), fila)
        self._al_cambiar_doc = lambda: self._refrescar_deshacer(doc)
        doc.suscribir(self._al_cambiar_doc)
        self._refrescar_deshacer(doc)
        self._reloj = QTimer(panel, singleShot=True)
        self._reloj.timeout.connect(lambda: self._correr(panel))
        self._reloj.start(0)               # al abrir corre una vez, con los valores de arranque

    def _refrescar_deshacer(self, doc):
        self._base = min(self._base, len(doc._deshacer))     # un Ctrl+Z pudo ir más atrás de cuando se abrió
        if self._deshacer_boton is not None:
            self._deshacer_boton.setEnabled(self._hay_que_deshacer(doc))

    def _hay_que_deshacer(self, doc):
        """Hay algo hecho en esta tarjeta o (B-2573) el último paso solo cambió lo que este plugin guarda en el diseño:
        lo hecho con la tarjeta abierta antes."""
        if len(doc._deshacer) > self._base:
            return True
        if not doc._deshacer:
            return False
        plugin = self.CLAVE.removeprefix("plugin_").split("__")[0]
        antes, ahora = (json.loads(x) for x in (doc._deshacer[-1], doc._instantanea()))
        de_antes, de_ahora = (x.pop("datos_plugins", {}) for x in (antes, ahora))
        suyos = de_antes.pop(plugin, None), de_ahora.pop(plugin, None)
        return antes == ahora and de_antes == de_ahora and suyos[0] != suyos[1]

    def al_cambiar(self, panel, clave):
        super().al_cambiar(panel, clave)
        if self.VIVA and self._reloj is not None:     # en lo que se teclea se espera un instante entre teclas
            campo = next((c for c in panel.campos if c.clave == clave), None)
            self._reloj.start(400 if isinstance(campo, (Expresion, Texto, Entero)) else 0)

    def confirmar(self, panel, despues=None):
        """Aplica ya lo que esperaba a que se dejara de teclear (Enter, «Cerrar», un botón). False si el cálculo pasó a
        segundo plano: `despues` se llama cuando termina."""
        if self._reloj is None or not self._reloj.isActive():
            return True
        self._reloj.stop()
        return self._correr(panel, despues=despues)

    def _correr(self, panel, boton="", despues=None):
        if panel.cerrando:
            return True
        if boton and not self.confirmar(panel, lambda: self._correr(panel, boton)):
            return False
        self._boton = boton
        self._refrescar_deshacer(panel.ctx.doc)
        invalido = panel._validar_expresiones()
        if invalido is not None:
            panel._mostrar(panel.widgets[invalido.clave].toolTip(), tipo="invalido")
            return True
        panel._mostrar("")

        def reintento():
            if self._correr(panel, boton, despues) and despues is not None:
                despues()
        hecho = panel._aplicar_sin_op(reintento)
        self._refrescar_deshacer(panel.ctx.doc)
        for campo in panel.campos:      # los calculados siguen al cambio (`_programar` borraría el mensaje)
            if isinstance(campo, Info) and campo.clave not in panel._pendientes:
                panel._poner_info(campo)
        return hecho is not None

    def _deshacer_viva(self, panel):
        if not self.confirmar(panel, lambda: self._deshacer_viva(panel)):
            return
        v, doc = panel.ctx.ventana, panel.ctx.doc
        if self._hay_que_deshacer(doc):
            v._cambio_aparte(lambda: v._deshacer_doc(doc.deshacer))

    def al_cerrar(self, ctx):
        super().al_cerrar(ctx)
        if self.VIVA and self._reloj is not None:
            self._reloj.stop()
            self._reloj = None
            ctx.doc.desuscribir(self._al_cambiar_doc)

    def mostrar(self, v, ctx):
        self._params(v, ctx, self.ACCION.PARAMS)     # falta elegir algo: lo dice y Aceptar queda gris
        if motivo := self._impedimento(v, ctx):      # B-2104, B-2127: el plugin avisa que así no se puede aplicar
            raise ErrorArchivo(motivo)               # B-2579: es un error (✖ rojo), no algo que falte elegir

    def _impedimento(self, v, ctx):
        """Por qué no se puede aplicar, según lo que el plugin ya muestra: un «⚠» en un campo calculado, o una vista que no
        dibuja nada más que un «No disponible» o un error. Con dibujos al lado es un aviso y Aceptar sigue verde, igual
        que si pide «tocá Aceptar»."""
        visibles = _campos_activos(self.CAMPOS_SDK, v)
        if motivo := next((t for c, t in self._avisos.items() if t and c in visibles), None):
            return motivo
        try:
            dibujos = separar_botones(self.dibujos(v, ctx))[1]     # shortcut: la vista corre dos veces por cambio; cachear si una pesa
        except Exception:      # noqa: BLE001 — el fallo de la vista ya lo dice `vista_plugins`; no impide aplicar
            return None
        if not dibujos or not all(isinstance(d, Rotulo) and (d.color == "error" or d.texto.startswith("No disponible"))
                                  and "tocá Aceptar" not in d.texto for d in dibujos):
            return None
        return dibujos[0].texto

    def aplicar(self, v, ctx):
        from ...api import Sesion
        from ..puente import conectar_sesion
        sesion = Sesion(ctx.doc)
        conectar_sesion(sesion, ctx.ventana)         # las herramientas que usan la ventana (elegir, capturar…)
        valores = self._params(v, ctx, self.ACCION.PARAMS)
        if self.VIVA:
            valores["boton"] = self._boton
        try:
            ejecutar(self.ACCION, sesion, valores)
        except CalculoDiferido:
            raise
        except Exception as exc:     # lo que falle en el plugin o en una herramienta: un renglón, y nada a medias
            if toast := getattr(getattr(ctx.ventana, "area", None), "toast", None):
                toast.hide()         # el flotante habla de un paso que ya se deshizo
            motivo = str(exc).rpartition("como estaba): ")[2]    # sin «El paso … falló y se deshizo»
            raise ErrorComando(motivo) from exc      # B-2102: la tarjeta acorta y deja el texto entero en el tooltip
        if sesion.avisos:            # P-701: lo que el plugin avisa (`sesion.avisar`) se ve; antes se perdía
            ctx.ventana.aviso_flotante("\n".join(sesion.avisos), "info")


def _nombre_color(hexa):
    """El nombre corriente de un color, para decirlo sin códigos (B-2148)."""
    matiz, saturacion, valor, _ = QColor(hexa).getHsvF()
    if valor < 0.2:
        return "Negro"
    if saturacion < 0.2:
        return "Blanco" if valor > 0.9 else "Gris"
    return next((nombre for hasta, nombre in ((15, "Rojo"), (40, "Naranja"), (70, "Amarillo"), (165, "Verde"),
                 (195, "Celeste"), (255, "Azul"), (290, "Violeta"), (345, "Rosa")) if matiz * 360 < hasta), "Rojo")


def _color(panel, clave, titulo, muestras=None):
    """La muestra de color de la app (sin códigos a la vista); guarda «#rrggbb»."""
    boton = BotonColor(QColor(panel.valores[clave]).getRgbF()[:3], titulo)
    boton.cambiado.connect(lambda rgb: panel._cambiar(clave, QColor.fromRgbF(*rgb).name()))
    boton.poner = lambda hexa: boton.set_color(QColor(hexa).getRgbF()[:3])
    if not muestras:
        return boton
    fila = QWidget()                        # P-580: colores a un clic y, al final, el selector de siempre
    caja = QGridLayout(fila)                # las muestras en un renglón y el selector abajo: entra en el panel
    caja.setContentsMargins(0, 0, 0, 0)
    botones = []

    def marcar(elegido):
        for boton_muestra, hexa in zip(botones, muestras, strict=True):
            boton_muestra.setChecked(QColor(hexa) == QColor(elegido))

    def elegir(hexa):
        boton.poner(hexa)
        panel._cambiar(clave, QColor(hexa).name())
        marcar(hexa)

    for i, hexa in enumerate(muestras):
        nombre = _nombre_color(hexa)
        muestra = QToolButton(objectName="opcion_texto", checkable=True, toolTip=nombre, accessibleName=nombre)
        muestra.setIcon(_icono_color(QColor(hexa).getRgbF()[:3]))    # con borde: la blanca se ve en el tema claro
        muestra.clicked.connect(lambda _=False, h=hexa: elegir(h))
        botones.append(muestra)
        caja.addWidget(muestra, 0, i)
    boton.cambiado.connect(lambda rgb: marcar(QColor.fromRgbF(*rgb).name()))
    caja.addWidget(boton, 1, 0, 1, len(muestras))
    caja.setColumnStretch(len(muestras), 1)
    marcar(panel.valores[clave])
    fila.poner = lambda hexa: (boton.poner(hexa), marcar(hexa))
    return fila


def _archivo(panel, clave, extras):
    """Un botón que abre el diálogo del sistema y muestra el nombre elegido; la ruta entera, en el tooltip. Solo así
    se elige: al guardar, el diálogo es el que pregunta antes de pisar."""
    boton = QPushButton(icono_ui("carpeta"), "")

    modo = extras.get("modo")
    vacio = {"carpeta": "Elegir carpeta…", "varios": "Elegir archivos…"}.get(modo, "Elegir archivo…")

    def mostrar(ruta):
        if modo == "varios":                      # una lista de rutas: se ve cuántas, y cuáles en el tooltip
            rutas = [str(r) for r in ruta] if isinstance(ruta, list) else []
            ajena = any(not _archivo_permitido(r) for r in rutas)
            nombre = ("⚠ " if ajena else "") + (f"{len(rutas)} archivo(s)" if rutas else vacio)
            boton.setText(nombre.replace("&", "&&"))
            boton.setToolTip("\n".join(rutas[:10] + (["…"] if len(rutas) > 10 else [])) or f"{vacio} (Espacio)")
            return
        ruta = str(ruta or "")                    # de un diseño ajeno puede venir cualquier cosa
        ajena = bool(ruta) and not _archivo_permitido(ruta)
        nombre = ("⚠ " if ajena else "") + (os.path.basename(ruta) or vacio)
        boton.setText(boton.fontMetrics().elidedText(nombre, Qt.ElideMiddle, 150).replace("&", "&&"))
        boton.setToolTip(f"No se leyó: {ruta}" if ajena else ruta or f"{vacio} (Espacio)")

    def elegir():
        actual = panel.valores[clave]
        previo = actual[0] if modo == "varios" and actual else actual
        inicio = previo if isinstance(previo, str) and _archivo_permitido(previo) else ""     # P-424: no abre una ruta ajena
        filtro = extras.get("filtro", "")
        if modo == "varios":
            elegidas, _filtro = QFileDialog.getOpenFileNames(panel, panel.comando.TITULO, inicio, filtro)
            ruta = elegidas[:TOPE_VARIOS]
        elif modo == "carpeta":
            ruta = QFileDialog.getExistingDirectory(panel, panel.comando.TITULO, inicio)
        else:
            pedir = QFileDialog.getSaveFileName if modo == "guardar" else QFileDialog.getOpenFileName
            ruta, _filtro = pedir(panel, panel.comando.TITULO, inicio, filtro)
        if ruta:
            ruta = [os.path.normpath(r) for r in ruta] if modo == "varios" else os.path.normpath(ruta)
            for r in ruta if modo == "varios" else [ruta]:
                _permitir_archivo(r)
                if modo not in ("guardar", "carpeta"):
                    _sdk.abrir_para_vista(r, _sdk.id_de_tipo(panel.comando.CLAVE))       # P-551: la previa lo lee ya, no recién al Aceptar
            mostrar(ruta)
            panel._cambiar(clave, ruta)

    boton.clicked.connect(elegir)
    mostrar(panel.valores[clave])
    boton.poner = mostrar
    return boton


def _repetible(panel, clave, extras):
    """SDK 1.74: las filas de un «repetible»: un renglón por fila con un editor por subcampo, «✕» para quitarla y «＋» para
    sumar otra (con los topes de `minimo` y `maximo`). Guarda [{subcampo: valor}, …]; una expresión se toma al terminar de
    escribirla (Enter o salir del campo)."""
    campos, minimo, maximo = extras["campos"], extras.get("minimo", 0), extras.get("maximo", 8)
    filas, propios = deepcopy(panel.valores[clave]), []
    w, rejilla = QWidget(), QGridLayout()
    rejilla.setContentsMargins(0, 0, 0, 0)
    mas = QPushButton("＋ Agregar")
    mas.setToolTip("Agregar una fila")
    caja = QVBoxLayout(w)
    caja.setContentsMargins(0, 0, 0, 0)
    caja.addLayout(rejilla)
    caja.addWidget(mas)

    def guardar():
        panel._cambiar(clave, deepcopy(filas))

    def editor(i, c):
        sub, _etiqueta, tipo, ex = c[0], c[1], c[2], partes_campo(c)[3]
        if tipo == "entero":
            e = NumeroEntero()
            e.setRange(ex.get("minimo", 0), ex.get("maximo", 100000))
            e.setValue(filas[i][sub])
            e.valueChanged.connect(lambda v: (filas[i].__setitem__(sub, v), guardar()))
        elif tipo == "casilla":
            e = QCheckBox()
            e.setChecked(filas[i][sub])
            e.toggled.connect(lambda v: (filas[i].__setitem__(sub, bool(v)), guardar()))
        elif tipo == "opciones":
            e = _ComboSinRueda()
            for k, texto in ex["opciones"].items():
                e.addItem(texto, k)
            e.setCurrentIndex(max(0, e.findData(filas[i][sub])))
            e.currentIndexChanged.connect(lambda _n: (filas[i].__setitem__(sub, e.currentData()), guardar()))
        elif tipo in _SUBTIPOS_SELECCION:                        # SDK 1.86: una arista, un eje… elegido en la vista
            e = _celda_seleccion(panel, filas, i, c, partes_campo(c)[3], propios, guardar)
        else:                                                   # longitud, ángulo, escalar y texto
            e = QLineEdit(str(filas[i][sub]))
            e.editingFinished.connect(lambda: filas[i][sub] != e.text() and (filas[i].__setitem__(sub, e.text()), guardar()))
        e.setToolTip(ex.get("ayuda") or c[1])
        return e

    def quitar(i):
        del filas[i]
        reconstruir()
        guardar()

    def reconstruir():
        if panel.activa in propios:           # las filas cambian de lugar: lo que esperaba una ya no es de la misma
            panel._activar(panel._seleccion_faltante())
        propios.clear()
        while rejilla.count():
            viejo = rejilla.takeAt(0).widget()
            viejo.setParent(None)         # ya no es hijo (un deleteLater solo no lo saca hasta el próximo ciclo)
            viejo.deleteLater()
        for j, c in enumerate(campos):
            rejilla.addWidget(QLabel(c[1]), 0, j)
        for i in range(len(filas)):
            for j, c in enumerate(campos):
                rejilla.addWidget(editor(i, c), i + 1, j)
            x = QToolButton()
            x.setText("✕")
            x.setToolTip("Quitar esta fila")
            x.setEnabled(len(filas) > minimo)
            x.clicked.connect(lambda _c=False, i=i: quitar(i))
            rejilla.addWidget(x, i + 1, len(campos))
        mas.setEnabled(len(filas) < maximo)

    def agregar():
        filas.append(nueva_fila(extras))
        reconstruir()
        guardar()

    mas.clicked.connect(agregar)
    reconstruir()

    def poner_filas(valor):          # escrita desde un evento: se ve sin avisar de nuevo
        filas[:] = deepcopy(valor)
        reconstruir()

    w.poner = poner_filas
    return w


def _celda_seleccion(panel, filas, i, c, ex, propios, guardar):
    """SDK 1.86: la celda de un subcampo de selección de la fila `i`: un botón que dice qué hay elegido (o qué falta) y, al
    tocarlo, deja la selección de la tarjeta esperando eso en la vista. «Quitar» solo en los opcionales."""
    sub, tipo = c[0], c[2]
    campo = Seleccion("_fila", c[1], tipos_seleccion(tipo)[0], 1, 1)
    propios.append(campo)
    w, caja = QWidget(), QHBoxLayout()
    caja.setContentsMargins(0, 0, 0, 0)
    w.setLayout(caja)
    boton, quitar = QPushButton(), QToolButton()
    boton.setCheckable(True)
    boton.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)         # el nombre largo no ensancha la tarjeta
    quitar.setText("–")
    quitar.setToolTip("Quitar lo elegido")
    caja.addWidget(boton, 1)
    caja.addWidget(quitar)

    def poner():
        ref = filas[i][sub]
        texto = describir_ref(ref, panel.ctx) if ref else texto_filtros(campo.filtros)
        boton.setText(boton.fontMetrics().elidedText(texto, Qt.ElideMiddle, 150).replace("&", "&&"))
        boton.setToolTip(ex.get("ayuda") or (describir_ref(ref, panel.ctx) if ref else texto))
        quitar.setVisible(bool(ref) and bool(ex.get("opcional")))

    def tocado(hit):
        filas[i][sub] = deepcopy(hit["ref"])
        poner()
        guardar()
        panel._activar(panel._seleccion_faltante())
        panel._refrescar_seleccion()

    def quitado():
        filas[i][sub] = None
        poner()
        guardar()
        panel._refrescar_seleccion()

    campo.destino = tocado
    boton.clicked.connect(lambda: panel._activar(campo if panel.activa is not campo else None))
    quitar.clicked.connect(quitado)

    def marcar(activo):
        try:
            boton.setChecked(activo is campo)
        except RuntimeError:                  # la fila se rehízo y este botón ya no existe: se despide solo
            panel.activada.disconnect(marcar)

    panel.activada.connect(marcar)
    poner()
    return w


def _celdas(panel, clave, extras):
    """La rejilla de celdas: un clic prende o apaga cada una, y «Todas» y «Ninguna» las cambian de una vez. Guarda
    [[columna, fila], …] desde 0; la fila 0 queda abajo, como el eje Y de la vista."""
    columnas, filas = extras["columnas"], extras["filas"]
    previas = {tuple(c) for c in panel.valores[clave] if isinstance(c, (list, tuple)) and len(c) == 2}
    lado = max(16, min(26, 260 // max(columnas, filas)))
    w, botones, rejilla = QWidget(), {}, QGridLayout()
    rejilla.setSpacing(2)

    def guardar():
        panel._cambiar(clave, sorted([c, f] for (c, f), b in botones.items() if b.isChecked()))

    def poner(prendidas):
        for b in botones.values():
            b.blockSignals(True)         # un solo recálculo para todas
            b.setChecked(prendidas)
            b.blockSignals(False)
        guardar()

    for f in range(filas):
        for c in range(columnas):
            b = QToolButton()
            b.setObjectName("alternar_cmd")     # el estilo de los interruptores de la tarjeta: borde visible apagado
            b.setCheckable(True)
            b.setChecked((c, f) in previas)
            b.setFixedSize(lado, lado)
            b.setToolTip(f"Columna {c + 1}, fila {f + 1}")
            b.toggled.connect(lambda _marcada: guardar())
            rejilla.addWidget(b, filas - 1 - f, c)
            botones[(c, f)] = b
    fila = QHBoxLayout()
    for texto, prendidas in (("Todas", True), ("Ninguna", False)):
        boton = QPushButton(texto)
        boton.clicked.connect(lambda _x=False, p=prendidas: poner(p))
        fila.addWidget(boton)
    fila.addStretch(1)
    caja = QVBoxLayout(w)
    caja.setContentsMargins(0, 0, 0, 0)
    caja.addLayout(rejilla)
    caja.addLayout(fila)
    w.botones = botones

    def poner_celdas(valor):         # escrita desde un evento: se ve sin avisar de nuevo
        prendidas = {tuple(c) for c in valor}
        for celda, b in botones.items():
            b.blockSignals(True)
            b.setChecked(celda in prendidas)
            b.blockSignals(False)

    w.poner = poner_celdas
    return w


_renglon = un_renglon


def _icono_comando(tipo, icono):
    if isinstance(icono, str):
        return icono if icono in DIBUJOS else "caja"
    imagen = QImage.fromData(icono)
    if imagen.isNull():
        return "caja"

    def dibujar(pintor):
        pintor.drawImage(QRectF(2, 2, 28, 28), imagen)

    # El tipo ya está prefijado con el ID del plugin y es único en el catálogo.
    DIBUJOS[tipo] = dibujar
    return tipo


def crear_comando(tipo, declaracion):
    """Un comando por tipo: se usa tanto al crear como al editar el paso."""
    clase, campos, icono, ayuda = declaracion
    if isinstance(clase, _Panel):
        return type(f"Panel_{tipo}", (_PanelPlugin,), {
            "CLAVE": tipo, "TITULO": clase.ETIQUETA, "ICONO": _icono_comando(tipo, icono),
            "AYUDA": ayuda, "PANEL_SDK": clase,
        })
    if isinstance(clase, Barra):                # P-430: no abre tarjeta; la ventana muestra u oculta la barra
        return type(f"Barra_{tipo}", (_BarraPlugin,), {
            "CLAVE": tipo, "TITULO": clase.ETIQUETA, "ICONO": _icono_comando(tipo, icono),
            "AYUDA": ayuda, "BARRA": clase,
        })
    if isinstance(clase, Accion):
        vivo = {"VIVA": True, "TEXTO_ACEPTAR": "Cerrar"} if clase.viva else {}
        return type(f"Accion_{tipo}", (_AccionPlugin,), {
            **vivo, "CLAVE": tipo, "TITULO": clase.ETIQUETA, "ICONO": _icono_comando(tipo, icono),
            "AYUDA": ayuda, "ACCION": clase, "CAMPOS_SDK": campos,
        })
    asas = asas_de(campos)     # solo con asas se arma el gestor de la vista
    planos = next((partes_campo(c)[0] for c in campos if "plano" in (tipos_seleccion(c[2]) or ((), 0))[0]), None)
    return type(f"Comando_{tipo}", (_ComandoPluginConAsas if asas else _ComandoPlugin,), {
        **({"OFRECE_PLANOS": True, "CAMPO_PLANO": planos} if planos else {}),       # P-697
        "CLAVE": tipo, "TITULO": clase.ETIQUETA, "ICONO": _icono_comando(tipo, icono),
        "AYUDA": ayuda, "CLASE_OP": clase, "CAMPOS_SDK": campos, "ASAS_SDK": asas,
    })
