# -*- coding: utf-8 -*-
"""Comandos de SÓLIDO › CREAR con diálogo al estilo Fusion: Extruir y Revolución."""
import functools
import json
import math
import weakref

import numpy as np

from ...nucleo import geometria as geo
from ...nucleo.malla import Malla
from ...timeline.operaciones import OpExtrusion, OpRevolucion, espesor_plastico
from ...timeline.parametros import ANGULO, LONGITUD
from ..comando import (CARAS_PESADAS, Botones, Casilla, Comando, ErrorComando, ErrorSeleccion, Expresion, Info, Opciones,
                        OpcionesVivas, Seleccion, exigir, hit_desde_ref, hits, ref1)
from . import registrar
from .comunes import (DIRECCIONES_UI, ajustar_operacion, caja_cuerpo, caja_nueva, campo_objetivos, campo_operacion, fijar_al_elegir,
                      direcciones_revolucion, evaluar_o_cero as _evaluar, objetivos, objetivos_desde_op, perfil_apoyado,
                      perfiles_a_params, perfiles_desde_op, solidos_visibles)


EXTENSIONES = {"distancia": ("Distancia", "ext_distancia"), "objeto": ("Al objeto", "ext_objeto"),
               "todo": ("Todo", "ext_todo")}
# B-2161: lo único que vale con un perfil de una cara curva (`OpExtrusion._envuelta`)
FIJOS_CURVA = {"tipo": "solida", "inicio": "plano", "direccion": "un_lado", "extension": "distancia", "conicidad": "0 deg"}


def _sobre_curva(ctx, v):
    """El boceto resuelto del primer perfil elegido que está dibujado sobre una cara curva (P-76), o None."""
    for h in v.get("perfiles") or []:
        ref = h.get("ref", h)
        br = ctx.estado.bocetos.get(ref.get("boceto")) if ref.get("tipo") == "perfil" else None
        if br is not None and br.envuelto:
            return br
    return None


def _otro_plano(v, hit, ctx):
    """B-338, como Fusion («one or more coplanar … planar faces»): con algo ya elegido, una cara de otro plano no se
    suma a los perfiles; pasa a ser el «Hasta objeto»."""
    from .. import manipuladores as mp
    if _sobre_curva(ctx, v) is not None:     # el «Hasta objeto» no vale sobre una cara curva
        return None
    firma = hit["ref"].get("firma") or {}
    base = mp.base_perfiles(v.get("perfiles"), ctx.estado) if hit["ref"].get("tipo") == "cara" else None
    if base is None or "normal" not in firma:
        return None
    plano = base[1]
    n = mp.unitario(plano.normal)
    if np.linalg.norm(np.cross(n, firma["normal"])) < 1e-4 and abs((np.asarray(firma["centro"]) - plano.origen) @ n) < 1e-4:
        return None
    return "hasta", {"extension": "objeto"}


def _otro_plano_revolucion(v, hit, ctx):
    """B-339, como Fusion («a coplanar sketch profile or face»): lo de otro plano no se suma a «Perfil». Una cara de otro
    plano pasa a ser el «Objeto límite» (como en Extruir, B-338); un perfil de otro plano reemplaza a los elegidos (los
    coplanares no se mezclan con él)."""
    from .. import manipuladores as mp
    tipo = hit["ref"].get("tipo")
    base = mp.base_perfiles(v.get("perfiles"), ctx.estado) if tipo in ("cara", "perfil") else None
    entidad = mp.entidad(hit, ctx.estado) if base is not None else None
    if entidad is None or entidad.plano is None:
        return None
    plano, n = base[1], mp.unitario(base[1].normal)
    if (np.linalg.norm(np.cross(n, mp.unitario(entidad.plano.normal))) < 1e-4
            and abs((np.asarray(entidad.plano.origen) - plano.origen) @ n) < 1e-4):
        return None
    return ("hasta", {"extension": "objeto"}) if tipo == "cara" else ("perfiles", {})


_RADIOS_POR_CARA = []     # (cara, (adentro, afuera)) de los perfiles elegidos ahora


def _flecha_todo(ctx, borde, n):
    """P-160: la flecha de «Todo» con «Un lado» apunta hacia los cuerpos (`lado_todo`, lo mismo que la extrusión);
    sin cuerpos, en rojo sobre la normal: el aviso de 1 renglón ya sale de la previa."""
    from .. import colores_boceto, manipuladores as mp
    from ...nucleo import solidos_crear as sc
    from ...timeline.operaciones import _caja_todo
    try:
        lo, hi = sc._proyectar_caja(_caja_todo(ctx.estado), borde, n)
        return mp.FlechaSentido(borde, n * sc.lado_todo(lo, hi, 1.0))
    except Exception:  # noqa: BLE001 — sin cuerpos (ErrorOperacion o ErrorGeometria): la flecha en rojo
        return mp.FlechaSentido(borde, n, colores_boceto.rgb("triada_x"))


def _radios_conicidad(formas):
    """(adentro, afuera) de los perfiles, que frenan las asas de la conicidad (B-343); sin tope para lo que no se puede
    medir (curvas sueltas de la extrusión delgada). Se guarda por cara: las asas se rearman en cada cuadro del arrastre y
    en cada clic que suma un perfil, y así solo se mide el perfil nuevo (B-361)."""
    from ...nucleo.solidos_crear import radios_conicidad
    adentro = afuera = math.inf
    vistos = []
    for forma in formas:
        radios = next((r for cara, r in _RADIOS_POR_CARA if cara.IsSame(forma)), None)
        if radios is None:
            try:
                radios = radios_conicidad([forma])
            except Exception:  # noqa: BLE001 — una curva o un perfil raro: sin tope
                radios = (math.inf, math.inf)
        vistos.append((forma, radios))
        adentro, afuera = min(adentro, radios[0]), min(afuera, radios[1])
    _RADIOS_POR_CARA[:] = vistos
    return adentro, afuera


def _distancia_maxima(medir, conicidad):
    """Distancia a la que la conicidad cierra el perfil (Fusion frena ahí la flecha); None si no hay tope. `medir` da
    los radios: sin conicidad no se mide."""
    if abs(conicidad) < 1e-9:
        return None
    r = medir()[0 if conicidad < 0 else 1]
    if math.isinf(r):
        return None
    return r / math.tan(math.radians(abs(conicidad)))


def _anillo_conicidad(anillo, medir, distancia):
    """B-403: el tope del anillo se mide al moverlo, no al elegir perfiles (8 letras de un texto: ~40 desfases del
    kernel cada una, 1 s de ventana trabada al elegirlas)."""
    anillo.minimo, anillo.maximo = -89.0, 89.0
    anillo.limites = lambda: _angulos(medir(), distancia)
    return anillo


def _angulos(radios, distancia):
    """(mínimo, máximo) del asa de conicidad: ±89° o el ángulo que cierra el perfil a esa distancia."""
    d = abs(distancia)
    if d < 1e-9:
        return {"minimo": -89.0, "maximo": 89.0}
    return {"minimo": max(-89.0, -math.degrees(math.atan(radios[0] / d))),
            "maximo": min(89.0, math.degrees(math.atan(radios[1] / d)))}


class Extruir(Comando):
    CLAVE, TITULO, ICONO, ATAJO = "extruir", "Extruir", "extruir", "E"
    AYUDA = "Agrega profundidad a perfiles de boceto o caras planas: cuerpo nuevo, unir, cortar o intersecar."
    CLASE_OP = OpExtrusion
    PERFIL_UNICO = True            # P-161: con un solo perfil a la vista lo toma solo, como Fusion (y Revolución, B-471)
    TITULOS_MODO = ("tipo", {"solida": ("Extruir", "extruir"), "delgada": ("Extrusión delgada", "extruir")})
    _herramienta_previa = None      # (estado, índice, receta del paso) → formas de `_formas_herramienta` (P-99)
    _base_asas = None               # (estado, perfiles, base, borde): las asas se rearman en cada tecla (FL-1)
    _cortar_a_mano = False          # B-2161: «Cortar» elegido sobre una cara curva: la distancia positiva entra

    def campos(self, ctx):
        dos = lambda v: v.get("direccion") == "dos_lados"  # noqa: E731
        vacio = not ctx.estado.bocetos and not ctx.estado.cuerpos
        curva = lambda v: "sobre una cara curva." if _sobre_curva(ctx, v) is not None else None  # noqa: E731

        def motivo_operacion(v, opcion):
            if curva(v) is None:
                return None
            if opcion not in ("unir", "cortar"):
                return curva(v)
            return "la distancia va hacia adentro." if opcion == "unir" and _evaluar(ctx, v.get("distancia")) < 0 else None
        operacion = campo_operacion(componente=True)
        operacion.motivo_opcion_si = motivo_operacion
        return [
            Botones("tipo", "Tipo", {"solida": ("Extruir", "extruir"), "delgada": ("Extrusión delgada", "ext_delgada")},
                    motivo_opcion_si=lambda v, opcion: curva(v) if opcion == "delgada" else None),
            # B-772: sin boceto el panel abre igual (como Fusion) y avisa acá, sin cuadro modal
            Info("sin_boceto", "", lambda v, c: "Primero creá un boceto con un contorno cerrado.", visible_si=lambda v: vacio),
            Seleccion("perfiles", "Perfiles", {"perfil", "cara_plana", "curva_boceto"}, maximo=None,
                      ayuda="Perfiles cerrados o caras planas; en la extrusión delgada también curvas abiertas.",
                      # B-265: en la sólida un clic sobre el borde elige el perfil, no la curva (Fusion: Extrude reference)
                      filtros_si=lambda v: {"perfil", "cara_plana"} | (
                          {"curva_boceto", "sin_construccion"} if v.get("tipo") == "delgada" else set()),
                      desvio=_otro_plano),
            Opciones("forma_cara", "Forma", {"curvo": "Curvo", "recto": "Recto"},         # P-607
                     visible_si=lambda v: curva(v) is not None,
                     ayuda="Curvo sigue la cara. Recto deja el frente plano y los lados paralelos."),
            Opciones("inicio", "Inicio", {"plano": ("Plano de perfil", "ini_plano"), "desfase": ("Desfase", "ini_desfase"),
                                          "objeto": ("Objeto", "ini_objeto")}, avanzado=True, motivo_si=curva),
            Expresion("desfase_inicio", "Desfase de inicio", "0 mm", visible_si=lambda v: v.get("inicio") in ("desfase", "objeto"), avanzado=True),
            Seleccion("inicio_objeto", "Objeto de inicio", {"cara_plana", "plano"},
                      visible_si=lambda v: v.get("inicio") == "objeto"),
            Opciones("direccion", "Dirección", DIRECCIONES_UI, avanzado=True, motivo_si=curva),
            Opciones("medida", "Medida", {"mitad": "Media longitud", "total": "Longitud total"}, defecto="total",
                     visible_si=lambda v: v.get("direccion") == "simetrica", avanzado=True),
            Opciones("extension", "Tipo de extensión", EXTENSIONES, avanzado=True, motivo_si=curva),
            Expresion("distancia", "Distancia", "0 mm", visible_si=lambda v: v.get("extension") == "distancia"),
            Seleccion("hasta", "Objeto límite", {"cara", "plano", "cuerpo"}, visible_si=lambda v: v.get("extension") == "objeto"),
            Opciones("hasta_modo", "Extender", {"cara": "Hasta la cara seleccionada", "adyacentes": "Hasta caras adyacentes",
                                                 "cuerpo": "Hasta el cuerpo",
                                                 "a_traves": "A través del cuerpo"},
                     visible_si=lambda v: v.get("extension") == "objeto" or (dos(v) and v.get("extension2") == "objeto"), avanzado=True),
            Expresion("desfase_hasta", "Desfase del límite", "0 mm",
                      visible_si=lambda v: v.get("extension") == "objeto" or (dos(v) and v.get("extension2") == "objeto"), avanzado=True),
            Expresion("conicidad", "Ángulo de conicidad", "0 deg", ANGULO, rango=(-89, 89),   # P-140: a la vista bajo Distancia, como Fusion
                      visible_si=lambda v: curva(v) is None),     # P-607: sobre una cara curva su lugar lo toma «Forma» (UX-5)
            Casilla("invertir", "Invertir dirección", avanzado=True, motivo_si=curva),
            Opciones("extension2", "Tipo de extensión del lado 2", EXTENSIONES, visible_si=dos, avanzado=True),
            Expresion("distancia2", "Distancia del lado 2", "0 mm",
                      visible_si=lambda v: dos(v) and v.get("extension2") == "distancia", avanzado=True),
            Seleccion("hasta2", "Objeto límite del lado 2", {"cara", "plano", "cuerpo"},
                      visible_si=lambda v: dos(v) and v.get("extension2") == "objeto"),
            Expresion("conicidad2", "Conicidad del lado 2", "0 deg", ANGULO, visible_si=dos, rango=(-89, 89), avanzado=True),
            Expresion("espesor", "Grosor de pared", espesor_plastico(ctx.estado),
                      visible_si=lambda v: v.get("tipo") == "delgada"),
            Opciones("ubicacion", "Ubicación de pared", {"lado1": "Lado 1", "lado2": "Lado 2", "centro": "Centro"},
                     visible_si=lambda v: v.get("tipo") == "delgada", avanzado=True),
            Casilla("cadena", "Cadena tangente", True, visible_si=lambda v: v.get("tipo") == "delgada",
                    ayuda="Al elegir una curva abierta se eligen también las que siguen por tangencia, y al cambiar el "
                          "boceto la pared sigue a las curvas tangentes nuevas (un empalme).", avanzado=True),
            operacion,
            campo_objetivos(),
        ]

    def grupo_de(self, campo, hit, valores, ctx):
        """«Cadena tangente» (Extrusión delgada): una curva abierta entra, o sale, con las que siguen por tangencia."""
        ref = hit.get("ref") or {}
        if campo.clave != "perfiles" or ref.get("tipo") != "curva_boceto" or valores.get("tipo") != "delgada" \
                or not valores.get("cadena", True):
            return None
        from ...restricciones.auto_candidatos import cadena_tangente_de
        boceto = ctx.estado.bocetos[ref["boceto"]].boceto
        cadena = cadena_tangente_de(boceto, ref["curva"], incluir_construccion=False)
        if len(cadena) < 2:
            return None
        return hits([{"tipo": "curva_boceto", "boceto": ref["boceto"], "curva": c} for c in cadena], ctx.estado)

    def construir(self, v, ctx):
        curvas = [h["ref"] for h in v.get("perfiles") or [] if h["ref"]["tipo"] == "curva_boceto"]
        resto = [h for h in v.get("perfiles") or [] if h["ref"]["tipo"] != "curva_boceto"]
        if curvas and v.get("tipo") != "delgada":
            raise ErrorComando("Curva abierta: usá «Extrusión delgada».")
        boceto, perfiles, caras = perfiles_a_params(resto) if resto or not curvas else ("", [], [])
        if caras and _sobre_curva(ctx, v) is not None:
            raise ErrorSeleccion("perfiles", "Sobre una cara curva: solo sus perfiles.")
        for clave, tipo in (("distancia", None), ("desfase_inicio", None), ("conicidad", ANGULO)):
            ctx.evaluar(v.get(clave) or "0", tipo or LONGITUD)
        if v.get("extension") == "distancia" and ctx.evaluar(v.get("distancia") or "0") == 0:
            raise ErrorComando("La distancia no puede ser cero.")
        if (v.get("direccion") == "dos_lados" and v.get("extension2") == "distancia"
                and ctx.evaluar(v.get("distancia2") or "0") == 0):
            raise ErrorComando("La distancia del lado 2 no puede ser cero.")
        if v.get("extension") == "objeto" and not v.get("hasta"):
            raise ErrorComando("Elegí el objeto límite de la extrusión.")
        if v.get("direccion") == "dos_lados" and v.get("extension2") == "objeto" and not v.get("hasta2"):
            raise ErrorComando("Elegí el objeto límite del lado 2.")
        for lado in ("", "2") if v.get("direccion") == "dos_lados" else ("",):
            campo = "hasta" + lado
            limite = ref1(v, campo)
            if v.get("extension" + lado) != "objeto" or not limite or limite["tipo"] != "plano":
                continue
            from ..manipuladores import entidad
            plano = next((e.plano for h in (resto or v.get("perfiles") or [])
                          if (e := entidad(h, ctx.estado)) is not None and e.plano is not None), None)
            if plano is not None and (problema := OpExtrusion.problema_plano_limite(entidad(limite, ctx.estado), plano.normal)):
                raise ErrorSeleccion(campo, problema)
        params = {k: v.get(k) for k in ("tipo", "inicio", "desfase_inicio", "direccion", "medida", "extension",
                                         "distancia", "invertir", "conicidad", "distancia2", "conicidad2", "espesor",
                                         "ubicacion", "operacion", "hasta_modo", "desfase_hasta", "extension2")}
        params["cadena"] = bool(v.get("cadena", True))
        params["forma_cara"] = v.get("forma_cara") or "curvo"
        params.update(boceto=boceto, perfiles=perfiles, caras=caras, curvas=curvas,
                      objetivos=[] if v.get("operacion") == "componente_nuevo" else objetivos(v),
                      objetivo="", inicio_objeto=ref1(v, "inicio_objeto"), hasta=ref1(v, "hasta"),
                      hasta2=ref1(v, "hasta2"), simetrica=False)
        return self.crear_op(OpExtrusion, v, ctx, **params)

    def manipuladores(self, ctx, v):
        """La flecha de distancia sale del centro del perfil a lo largo de la normal (B-472), con el anillo de la
        conicidad alrededor de su pie (P-139), el desfase de inicio y la conicidad del lado 2 cuando corresponden."""
        from .. import manipuladores as mp
        if v.get("extension") not in ("distancia", "todo"):
            return []
        referencias = [h.get("ref", h) if isinstance(h, dict) else h for h in v.get("perfiles") or []]
        texto = repr(referencias)   # sin sus mallas
        if self._base_asas is None or self._base_asas[0]() is not ctx.estado or self._base_asas[1] != texto:
            # FL-1: resolver y teselar el texto «EMILIA» tardaba 350 ms en cada tecla de la distancia
            base = mp.base_perfiles(v.get("perfiles"), ctx.estado)
            type(self)._base_asas = weakref.ref(ctx.estado), texto, base  # B-546: en la clase, sirve al reabrir; débil: no retiene el documento viejo
        _, _, base = self._base_asas
        if base is None:
            return []
        centro, plano, formas = base
        br = _sobre_curva(ctx, v)
        if br is not None:
            return self._flecha_curva(ctx, v, br, centro)
        n = mp.unitario(plano.normal) * (-1.0 if v.get("invertir") else 1.0)
        lateral = -mp.unitario(plano.u)
        antes = [mp.Flecha("desfase_inicio", centro, n)] if v.get("inicio") == "desfase" else []
        if v.get("inicio") == "desfase":
            centro = centro + n * _evaluar(ctx, v.get("desfase_inicio"))
        direccion = v.get("direccion")
        if v.get("extension") == "todo":     # P-160: la flecha muestra hacia dónde atraviesa; en rojo si no hay cuerpos
            if direccion not in (None, "un_lado"):
                return antes
            return antes + [_flecha_todo(ctx, centro, n * (-1.0 if _evaluar(ctx, v.get("distancia")) < 0 else 1.0))]
        if direccion == "simetrica":
            return antes + [mp.Flecha("distancia", centro, n, factor=1.0 if v.get("medida") != "total" else 0.5,
                                       minimo=0.0)]
        d = _evaluar(ctx, v.get("distancia"))
        medir = functools.cache(lambda: _radios_conicidad(formas))     # B-403: solo si hay conicidad o se mueve el anillo
        if direccion != "dos_lados":
            t = n * (-1.0 if d < 0 else 1.0)
            dmax = _distancia_maxima(medir, _evaluar(ctx, v.get("conicidad"), ANGULO))
            menos = None if dmax is None else -dmax
            # P-139: como Fusion, la flecha sale del centro del perfil y el anillo del ángulo rodea su pie
            flecha = mp.Flecha("distancia", centro, n, minimo=menos, maximo=dmax, estricto=True)
            flecha.cede_a = "angulo:conicidad"
            return antes + [flecha, _anillo_conicidad(mp.AnilloAngulo("conicidad", centro, np.cross(t, lateral), t,
                                                                      sigue=("distancia", n, False), estricto=True), medir, d)]

        def lado(clave, valor, sentido, conicidad):
            # B-205: en «Dos lados» cada número es una magnitud de su lado; la flecha queda a |valor| de ese lado
            # y no cruza el cero (con un valor negativo, el eje se da vuelta y el tope pasa a ser el máximo)
            dmax = _distancia_maxima(medir, _evaluar(ctx, v.get(conicidad), ANGULO))
            if valor < 0:
                flecha = mp.Flecha(clave, centro, -sentido, minimo=None if dmax is None else -dmax, maximo=0.0,
                                   estricto=True)
            else:
                flecha = mp.Flecha(clave, centro, sentido, minimo=0.0, maximo=dmax, estricto=True)
            flecha.cede_a = f"angulo:{conicidad}"
            return flecha
        d2 = _evaluar(ctx, v.get("distancia2"))
        flechas = [lado("distancia", d, n, "conicidad")]
        if v.get("extension2", "distancia") == "distancia":
            flechas.append(lado("distancia2", d2, -n, "conicidad2"))
        return antes + flechas + [
            _anillo_conicidad(mp.AnilloAngulo(clave, centro, np.cross(t, lateral), t, sigue=(lado_d, t, True),
                                              estricto=True), medir, dist)
            for clave, lado_d, t, dist in (("conicidad", "distancia", n, d), ("conicidad2", "distancia2", -n, d2))]

    def _flecha_curva(self, ctx, v, br, centro):
        """B-2161: la flecha sale del centro del perfil ya puesto sobre la cara, según su normal; sin asa de conicidad."""
        from .. import manipuladores as mp
        sobre = mp.base_sobre_cara(br, centro, ctx.estado)
        if sobre is None:
            return []
        punto, n = sobre
        if not self._cortar_a_mano:
            return [mp.Flecha("distancia", punto, n)]
        if _evaluar(ctx, v.get("distancia")) >= 0:
            return [mp.Flecha("distancia", punto, -n, minimo=0.0)]
        return [mp.Flecha("distancia", punto, n, maximo=0.0)]

    @staticmethod
    def _herramienta(op):
        """La misma extrusión como cuerpo nuevo: el volumen que corta."""
        import copy
        herramienta = copy.copy(op)
        herramienta.p = dict(op.p, operacion="nuevo", objetivos=[])
        return herramienta

    def _formas_herramienta(self, ctx, op, en_vivo=False):
        # P-99: el rojo de «Cortar» y el choque con los sólidos piden la misma herramienta en el mismo clic
        clave = ctx.estado, ctx.indice, json.dumps(op.a_dict())
        if self._herramienta_previa is None or self._herramienta_previa[0] != clave:
            with geo.en_serie():         # B-293: previa dentro de la ventana
                estado, _avisos = ctx.doc.previsualizar(self._herramienta(op), ctx.indice, en_vivo=en_vivo)
            self._herramienta_previa = clave, [c.forma for k, c in estado.cuerpos.items() if k not in ctx.estado.cuerpos]
        return self._herramienta_previa[1]

    def previa_vista(self, ctx, v, op):
        """Con «Cortar», Fusion muestra en ROJO el volumen de la extrusión mientras el diálogo está abierto."""
        if op.p.get("operacion") != "cortar" or _sobre_curva(ctx, v) is not None:     # la previa ya muestra el corte
            return None
        from .. import manipuladores as mp
        return mp.herramientas_rojas(self._formas_herramienta(ctx, op))

    def preparar_panel(self, panel):
        self._fija = panel.ctx.op is not None    # un paso reabierto no cambia solo de operación
        self._antes_auto = None                  # la operación que había antes de pasar sola a Cortar o Unir
        self._ajustando = True
        if not self._fija:
            panel.set_valor("operacion", "nuevo")   # B-431: el objetivo de un preajuste o del último uso no viaja con él
        self._ajustando = False
        fijar_al_elegir(self, panel)
        self._cajas = {}                         # id de cuerpo → caja envolvente: el estado no cambia con el panel abierto
        self._apoyos = {}                        # B-344/P-99: perfil → ¿se apoya en un sólido visible? (y los clasificadores)
        self._hijo, self._op_hijo = None, None
        self._herramienta_previa = None
        self._t_hijo = None
        self._cortar_a_mano = (self._fija and panel.valores.get("operacion") == "cortar"
                               and _evaluar(panel.ctx, panel.valores.get("distancia")) >= 0)
        panel.widgets["operacion"].activated.connect(
            lambda i: setattr(self, "_cortar_a_mano", panel.widgets["operacion"].itemData(i) == "cortar"))
        self._unir_si_apoyado(panel)

    def al_cambiar(self, panel, clave):
        if clave == "operacion" and not self._ajustando:
            self._fija = True                    # la eligió la persona: queda hasta cerrar el panel
            self._cancelar_hijo()
        elif clave == "perfiles":
            self._unir_si_apoyado(panel)
        elif clave == "distancia" and _sobre_curva(panel.ctx, panel.valores) is not None:
            self._seguir_curva(panel)

    def _seguir_curva(self, panel):
        """B-2161: sobre una cara curva queda «Un lado» con una distancia, y la operación la da el sentido: hacia afuera
        une, hacia adentro corta (el Repujado de `OpExtrusion._envuelta`). «Cortar» elegido a mano se respeta."""
        for clave, valor in FIJOS_CURVA.items():
            if panel.valores.get(clave) != valor:
                panel.set_valor(clave, valor)
        adentro = self._cortar_a_mano or _evaluar(panel.ctx, panel.valores.get("distancia")) < 0
        operacion, actual = "cortar" if adentro else "unir", panel.valores.get("operacion")
        if operacion == actual:
            return
        if self._antes_auto is None:
            self._antes_auto = actual
        self._ajustando = True
        try:
            panel.set_valor("operacion", operacion)
        finally:
            self._ajustando = False

    def _unir_si_apoyado(self, panel):
        """B-753: con la distancia en 0 no hay previa y nadie corre `previa_lista`: el perfil de un boceto dibujado sobre un
        sólido ya abre en Unir (video de Gerardo 20/11), sin esperar a que se arrastre la flecha. Una cara del cuerpo elegida
        como perfil sigue en «Cuerpo nuevo» con 0 mm (P-136/B-338b: así lo muestra Fusion) hasta que la previa decida."""
        if _sobre_curva(panel.ctx, panel.valores) is not None:
            self._seguir_curva(panel)
            return
        perfiles = panel.valores.get("perfiles") or []
        if not self._fija and perfiles:
            de_boceto = all(h["ref"].get("tipo") == "perfil" for h in perfiles)
            self._ajustar(panel, "unir" if de_boceto and self._perfil_apoyado(panel.ctx, panel.valores) else None)

    def al_cerrar(self, ctx):
        self._cancelar_hijo()

    def previa_lista(self, panel, estado):
        """Como Fusion: si la persona no tocó Operación, la extrusión que se mete con volumen en un sólido visible pasa
        a Cortar; la que sale de una cara de un sólido visible sin meterse, a Unir (B-338: rellenar un hueco); si deja
        de hacerlo, vuelve a lo que estaba. Primero las cajas envolventes (con la flecha agarrada,
        sin tocar el kernel); con un cuerpo pesado, el común se calcula en un proceso aparte."""
        op = panel.ultima_op
        if self._fija or op is None or _sobre_curva(panel.ctx, panel.valores) is not None:
            return
        ctx = panel.ctx
        cajas, formas = getattr(estado, "_cajas_previa", None), None
        if cajas:
            cajas = list(cajas.values())
        else:   # P-99: la herramienta se extruye una vez por clic, y con «Nuevo» la previa exacta ya es la herramienta
            # FL-1: la previa aparte trae el B-Rep (`formas`); la malla del arrastre (P-44) no sirve para ver si solapa
            exacta = op.p.get("operacion") == "nuevo" and not any(
                isinstance(c.forma, Malla) for k, c in estado.cuerpos.items() if k not in ctx.estado.cuerpos)
            nuevos = [(k, c.forma) for k, c in estado.cuerpos.items() if k not in ctx.estado.cuerpos]
            formas = [f for _, f in nuevos] if exacta else self._formas_herramienta(ctx, op, True)
            cajas = ([caja_nueva(estado, k, f) for k, f in nuevos] if exacta     # FL-1b: de la malla, sin kernel
                     else [geo.caja_envolvente(f) for f in formas])
        solidos = [c for c in self._visibles(ctx) if any(geo.cajas_solapan(self._caja(c), k) for k in cajas)]
        if any(len(geo.caras(c.forma)) >= CARAS_PESADAS for c in solidos):
            self._pedir_al_hijo(panel, op, solidos)
            return
        self._cancelar_hijo()
        if formas is None:
            formas = self._formas_herramienta(ctx, op, True) if solidos else []
        self._ajustar(panel, self._auto(ctx, op, any(geo.solapan(f, c.forma) for f in formas for c in solidos),
                                        self._perfil_apoyado(ctx, panel.valores)))

    def _auto(self, ctx, op, solapa, apoyado=False):
        """La operación automática: Cortar si se mete, Unir si nace de una cara de un sólido visible o el perfil está
        dibujado sobre uno (B-344), None si ninguna."""
        if solapa:
            return "cortar"
        visibles = {c.id for c in self._visibles(ctx)}
        return "unir" if apoyado or any(r.get("cuerpo") in visibles for r in op.p.get("caras") or []) else None

    def _perfil_apoyado(self, ctx, v):
        return perfil_apoyado(ctx, v, self._apoyos, self._cajas)

    @staticmethod
    def _visibles(ctx):
        return solidos_visibles(ctx)

    def _caja(self, cuerpo):
        return caja_cuerpo(cuerpo, self._cajas)

    def _ajustar(self, panel, auto):
        ajustar_operacion(self, panel, auto)

    def _pedir_al_hijo(self, panel, op, solidos):
        """Un solo cálculo a la vez: el que termina con una extrusión vieja pide otra vuelta de la previa."""
        # shortcut: aceptar antes de que vuelva el hijo deja la operación que estaba; esperarlo si alguien lo nota en piezas pesadas.
        from PySide6.QtCore import QTimer

        from ...nucleo.aislado import CalculoPendiente, TareaAislada
        if self._hijo is not None:
            return
        ctx = panel.ctx
        self._op_hijo = self._herramienta(op).a_dict()
        try:
            self._hijo = CalculoPendiente("solape_herramienta", {
                "receta": ctx.doc.a_dict(), "operacion": self._op_hijo, "indice": ctx.indice,
                "cuerpos": [c.id for c in solidos]})
        except TareaAislada as e:
            panel._mostrar(str(e), tipo="aviso")
            return
        self._t_hijo = QTimer(panel, interval=50)
        self._t_hijo.timeout.connect(lambda: self._leer_hijo(panel))
        self._t_hijo.start()

    def _leer_hijo(self, panel):
        try:
            salida = self._hijo.sondear()
            if salida is None:
                return
        except Exception as e:  # noqa: BLE001 — un hijo caído o vencido deja la operación que estaba
            from ...nucleo.aislado import FalloInterno
            self._cancelar_hijo()
            if not isinstance(e, FalloInterno):        # B-455: un bug de esta vía no se le muestra a la persona
                panel._mostrar(f"⚠ {e}", tipo="aviso")
            return
        vigente = panel.ultima_op is not None and self._herramienta(panel.ultima_op).a_dict() == self._op_hijo
        self._cancelar_hijo()
        if vigente:
            self._ajustar(panel, self._auto(panel.ctx, panel.ultima_op, salida["solapa"],
                                                self._perfil_apoyado(panel.ctx, panel.valores)))
        else:
            panel._programar()

    def _cancelar_hijo(self):
        if self._t_hijo is not None:
            self._t_hijo.stop()
            self._t_hijo.deleteLater()
            self._t_hijo = None
        if self._hijo is not None:
            self._hijo.cancelar()
            self._hijo = None

    def desde_op(self, op, ctx):
        v = dict(op.p)
        if op.p.get("simetrica"):
            v.update(direccion="simetrica", medida="total")
        v["perfiles"] = perfiles_desde_op(op, ctx.estado) + hits(op.p.get("curvas") or [], ctx.estado)
        v["objetivos"] = objetivos_desde_op(op, ctx.estado)
        for clave in ("inicio_objeto", "hasta", "hasta2"):
            v[clave] = [hit_desde_ref(op.p[clave], ctx.estado)] if op.p.get(clave) else []
        return v


class ExtruirCara(Comando):
    """Extruye SOLO la cara elegida: hacia afuera agrega material (unir) y hacia adentro lo corta."""

    CLAVE, TITULO, ICONO = "extruir_cara", "Extruir cara", "extruir_cara"
    AYUDA = "Extruye la cara plana elegida hacia afuera (agrega material) o hacia adentro (corta)."
    CLASE_OP = None          # el paso creado se edita con el comando «Extruir» de siempre

    def verificar(self, ctx):
        return None if ctx.estado.cuerpos else "Este comando necesita un cuerpo."

    def campos(self, ctx):
        return [
            Seleccion("caras", "Cara plana", {"cara_plana"}, maximo=None),
            Opciones("sentido", "Sentido", {"afuera": "Hacia afuera (agrega)", "adentro": "Hacia adentro (corta)"}),
            Expresion("distancia", "Distancia", "0 mm"),
        ]

    def construir(self, v, ctx):
        exigir(v, "caras", "Elegí una cara plana.")
        if ctx.evaluar(v.get("distancia") or "0") <= 0:
            raise ErrorComando("La distancia tiene que ser mayor que cero.")
        adentro = v.get("sentido") == "adentro"
        return self.crear_op(OpExtrusion, v, ctx,
                             caras=[h["ref"] for h in v["caras"]],
                             distancia=v.get("distancia") or "5 mm",
                             operacion="cortar" if adentro else "unir",
                             invertir=adentro)

    def manipuladores(self, ctx, v):
        """Flecha de distancia sobre la cara: apunta hacia donde crece la distancia."""
        from .. import manipuladores as mp
        base = mp.base_perfiles(v.get("caras"), ctx.estado)
        if base is None:
            return []
        centro, plano, _formas = base
        n = mp.unitario(plano.normal) * (-1.0 if v.get("sentido") == "adentro" else 1.0)
        return [mp.Flecha("distancia", centro, n)]


class Revolucion(Comando):
    CLAVE, TITULO, ICONO, ATAJO = "revolucion", "Revolución", "revolucion", None
    AYUDA = "Gira perfiles de boceto o caras planas alrededor de un eje."
    CLASE_OP = OpRevolucion
    PERFIL_UNICO = True            # con un solo perfil a la vista, el comando lo toma solo (como Fusion)

    def campos(self, ctx):
        vacio = not ctx.estado.bocetos and not ctx.estado.cuerpos
        return [
            # B-782: sin boceto el panel abre igual (como Fusion) y avisa acá, sin cuadro modal
            Info("sin_boceto", "", lambda v, c: "Primero creá un boceto con un contorno cerrado.", visible_si=lambda v: vacio),
            Seleccion("perfiles", "Perfil", {"perfil", "cara_plana"}, maximo=None, desvio=_otro_plano_revolucion),
            Seleccion("eje", "Eje", {"eje"}),
            Opciones("extension", "Tipo de extensión", {"angulo": "Ángulo", "objeto": "A objeto", "completa": "Completo"}),
            Seleccion("hasta", "Objeto límite", {"vertice", "cara", "plano", "cuerpo"},
                      visible_si=lambda v: v.get("extension") == "objeto"),
            OpcionesVivas("direccion", "Dirección", direcciones_revolucion, "un_lado",
                          visible_si=lambda v: v.get("extension") in ("angulo", "objeto"), avanzado=True),
            Seleccion("hasta2", "Objeto límite del lado 2", {"vertice", "cara", "plano", "cuerpo"},
                      visible_si=lambda v: v.get("extension") == "objeto" and v.get("direccion") == "dos_lados"),
            Expresion("angulo", "Ángulo", "360 deg", ANGULO, visible_si=lambda v: v.get("extension") == "angulo",
                      validar=geo.exigir_angulo_revolucion,
                      etiqueta_si=lambda v: "Ángulo del lado 1" if v.get("direccion") == "dos_lados" else "Ángulo"),
            Expresion("angulo2", "Ángulo del lado 2", "90 deg", ANGULO,
                      validar=geo.exigir_angulo_revolucion,
                      visible_si=lambda v: v.get("extension") == "angulo" and v.get("direccion") == "dos_lados", avanzado=True),
            Casilla("proyectar_eje", "Eje de proyecto", True, ayuda="Proyecta el eje sobre el plano del perfil antes de girar.", avanzado=True),
            Casilla("invertir", "Invertir dirección", avanzado=True),
            campo_operacion(),
            campo_objetivos(),
        ]

    def construir(self, v, ctx):
        boceto, perfiles, caras = perfiles_a_params(v.get("perfiles"), un_solo_boceto=True)
        eje = ref1(v, "eje")
        if eje is None and boceto:
            # Como Fusion: si el boceto tiene una línea central, es el eje por defecto.
            br = ctx.estado.bocetos.get(boceto)
            central = next((c.id for c in br.boceto.curvas.values() if getattr(c, "eje", False)
                            and c.tipo == "linea"), None) if br else None
            if central is not None:
                eje = {"tipo": "curva_boceto", "boceto": boceto, "curva": central}
        if eje is None:
            raise ErrorComando("Elegí el eje de revolución.")
        ctx.evaluar(v.get("angulo") or "0", ANGULO)
        if v.get("extension") == "objeto":
            exigir(v, "hasta", "Seleccioná el objeto hasta donde gira el perfil.")
            if v.get("direccion") == "dos_lados":
                exigir(v, "hasta2", "Seleccioná el objeto hasta donde gira el perfil en el lado 2.")
        params = {k: v.get(k) for k in ("extension", "direccion", "angulo", "angulo2", "invertir", "operacion")}
        params.update(boceto=boceto, perfiles=perfiles, caras=caras, eje_ref=eje, eje="v",
                      objetivos=objetivos(v), objetivo="", proyectar_eje=bool(v.get("proyectar_eje")),
                      hasta=ref1(v, "hasta") if v.get("extension") == "objeto" else None,
                      hasta2=ref1(v, "hasta2") if v.get("extension") == "objeto" and v.get("direccion") == "dos_lados" else None)
        if ctx.op is not None:      # la pared fina (de un agente) no tiene campos acá: editar no la borra
            params.update({k: ctx.op.p[k] for k in ("tipo", "espesor", "ubicacion")})
        return self.crear_op(OpRevolucion, v, ctx, **params)

    def manipuladores(self, ctx, v):
        """El anillo del ángulo alrededor del eje, como Fusion (P-139, B-471), sobre el eje a media altura del perfil (el
        segundo lado en «Dos lados»; en «Simétrica» el asa va a la mitad del ángulo, como el resultado)."""
        from .. import manipuladores as mp
        if v.get("extension") != "angulo":
            return []
        base = mp.base_perfiles(v.get("perfiles"), ctx.estado)
        if base is None:
            return []
        try:
            op = self.construir(v, ctx)
            punto, d = op._eje(ctx.estado, base[1])
        except Exception:  # noqa: BLE001 — sin eje todavía no hay manipulador
            return []
        d = mp.unitario(d) * (-1.0 if v.get("invertir") else 1.0)
        if np.linalg.norm(d) < 1e-9:
            return []
        centro = base[0]
        pie = np.asarray(punto, float) + d * float((centro - punto) @ d)
        # B-471: como Fusion, el anillo (de tamaño fijo en pantalla, perpendicular al eje) va SOBRE el eje, a media altura
        # del perfil, separado del cuerpo; el asa queda hacia el perfil
        borde = pie
        if v.get("direccion") == "simetrica":
            return [mp.AnilloAngulo("angulo", borde, d, centro - pie, factor=0.5, caja_siempre=True)]
        # B-210: en «Dos lados» cada ángulo es una magnitud de su lado (el lado lo elige la dirección), como en
        # Extruir (B-205): el asa no se arrastra por debajo de 0, donde ya no cambiaría nada.
        dos = v.get("direccion") == "dos_lados"
        salida = [mp.AnilloAngulo("angulo", borde, d, centro - pie, minimo=0.0 if dos else -360.0, caja_siempre=True)]
        if dos:
            salida.append(mp.AnilloAngulo("angulo2", borde, -d, centro - pie, minimo=0.0))
        return salida

    def desde_op(self, op, ctx):
        v = dict(op.p)
        v["perfiles"] = perfiles_desde_op(op, ctx.estado)
        v["objetivos"] = objetivos_desde_op(op, ctx.estado)
        v["hasta"] = [hit_desde_ref(op.p["hasta"], ctx.estado)] if op.p.get("hasta") else []
        v["hasta2"] = [hit_desde_ref(op.p["hasta2"], ctx.estado)] if op.p.get("hasta2") else []
        if op.p.get("eje_ref"):
            v["eje"] = [hit_desde_ref(op.p["eje_ref"], ctx.estado)]
        elif op.p.get("eje") not in ("u", "v", None):
            v["eje"] = [hit_desde_ref({"tipo": "curva_boceto", "boceto": op.p["boceto"], "curva": int(op.p["eje"])},
                                      ctx.estado)]
        else:
            br = ctx.estado.bocetos.get(op.p.get("boceto"))
            v["eje"] = []
            if br is not None:              # eje u/v del boceto: equivale al eje de origen paralelo (si pasa por 0)
                import numpy as np
                d = br.plano.u if op.p["eje"] == "u" else br.plano.v
                nombre = "XYZ"[int(np.argmax(np.abs(d)))]
                if np.allclose(br.plano.origen, 0):
                    v["eje"] = [hit_desde_ref({"tipo": "eje", "id": nombre}, ctx.estado)]
        return v



registrar(Extruir, ExtruirCara, Revolucion)
