# -*- coding: utf-8 -*-
"""
Operaciones de la pestaña SUPERFICIE de Fusion [Fusion-Patch]: crean o modifican cuerpos de superficie
(`tipo="superficie"`), que se ven en tono arena y pueden coserse o engrosarse para volver a ser sólidos.
"""
import math

import numpy as np

from ..nucleo import geometria as geo
from ..nucleo.solidos_modificar import caras_en_cadena
from . import entidades as ent
from .operaciones import (ANGULO, OPERACIONES_CUERPO, ErrorOperacion, Operacion, OpPrimitiva, _caja_todo, _deps_objetivo,
                          _migrador, _resolver, _resolver_todas, _version_de, aplicar_resultado, en_componente_nuevo,
                          espesor_plastico, registrar_operacion)
from .ops_modificar import OpEmpalme, empalme_de_reglas
from .ops_solido import PESO_MAXIMO, OpBobina, _migrar_solevacion, OpTuberia, _en_cadena, angulo_sin_signo, con_nombre_de_perfil, _exigir_sin_autointersecciones, _migrar_angulo_despegue

LADOS = {"un_lado": "Un lado", "dos_lados": "Dos lados", "simetrica": "Simétrica"}


def _sf():
    from ..nucleo import superficies
    return superficies


def _trazos_texto(ref, estado):
    """Las aristas de un texto de boceto de una sola línea (una por trazo); None si `ref` no es un texto. Fusion solo
    extruye como superficie los textos de una línea: con una fuente de contornos es un error con la causa."""
    if not (isinstance(ref, dict) and ref.get("tipo") == "curva_boceto" and ref.get("boceto") in estado.bocetos):
        return None
    br = estado.bocetos[ref["boceto"]]
    curva = br.boceto.curvas.get(ref.get("curva"))
    if curva is None or getattr(curva, "tipo", "") != "texto":
        return None
    from ..nucleo import fuentes, perfiles
    registro = fuentes.buscar_fuente(curva.fuente, curva.negrita, curva.cursiva)
    if not (registro or {}).get("una_linea"):
        raise ErrorOperacion(f"«{curva.fuente}» no es una fuente de una línea.")
    geom = [g for g in br.boceto.geometria(incluir_construccion=True) if g[1] == ref["curva"]]
    return [arista for _, arista in perfiles.aristas_boceto(geom, br.plano)]


def _curvas(refs, estado, que="curvas", cadena=False):
    """Las aristas de lo elegido; con `cadena` (Encadenado de Fusion) cada arista o curva de boceto arrastra a las que
    le siguen tangentes (`_en_cadena`). Un texto de una línea ya trae todos sus trazos: no se encadena."""
    ents, aristas, formas_boceto = [], [], {}
    refs, avisos = ent.perfiles_al_dia(refs, estado)          # H2: antes de mirarlas de a una
    if avisos:
        raise ErrorOperacion(avisos[0])
    for ref in refs:
        trazos = _trazos_texto(ref, estado)
        resueltas = _resolver_todas([ref], estado)
        ents += resueltas
        nuevas = trazos if trazos else [e.forma for e in resueltas if e.forma is not None]
        if cadena and not trazos:
            nuevas = _en_cadena(resueltas, nuevas, estado, formas_boceto)
        aristas += [a for a in nuevas if not any(a.IsSame(x) for x in aristas)]
    if not aristas:
        raise ErrorOperacion(f"Elegí {que}.")
    return ents, aristas


def _caras_de_la_cadena(ents, estado):
    """Chain Selection de caras: cada cara arrastra a las tangentes de su cuerpo (`caras_en_cadena`); lo que no es cara
    (un cuerpo entero) pasa igual."""
    salida, por_cuerpo = [], {}
    for e in ents:
        if e.tipo == "cara" and e.cuerpo:
            por_cuerpo.setdefault(e.cuerpo, []).append(e.forma)
        else:
            salida.append(e.forma)
    for cid, caras in por_cuerpo.items():
        salida += [c for c in caras_en_cadena(estado.cuerpo(cid).forma, caras) if not any(c.IsSame(x) for x in salida)]
    return salida


def _direccion_curvas(ents, ref_dir, estado):
    if ref_dir:
        return ent.direccion(_resolver(ref_dir, estado))
    plano = next((e.plano for e in ents if e.plano is not None), None)
    return plano.normal if plano is not None else np.array([0.0, 0.0, 1.0])


class _OpSuperficie(Operacion):
    REFS = ()

    def dependencias(self):
        return (ent.dependencias_de(*(self.p.get(k) for k in self.REFS)) |
                _deps_objetivo(self.p.get("cuerpos")) | _deps_objetivo(self.p.get("cuerpo"))) - {self.id}

    def _nuevo(self, estado, ctx, forma):
        caja = geo.caja_envolvente(forma)
        diagonal = math.dist(*caja) if caja else 0.0
        # SUP-6: un resultado inválido o sin extensión (área despreciable frente a su tamaño: aspecto > 1e6) no
        # puede quedar como cuerpo. `aplicar_resultado` solo mira que no esté vacío.
        if not geo.es_valida(forma) or diagonal <= 0 or geo.area(forma) <= 1e-6 * diagonal * diagonal:
            raise ErrorOperacion("Superficie degenerada: revisá las curvas.")
        afectados = aplicar_resultado(estado, ctx, self.id, forma, "nuevo", tipo="superficie")
        self._registrar_usados(afectados)
        if self.p.get("operacion") == "componente_nuevo":       # H-83: Operation › New Component
            en_componente_nuevo(self, estado, afectados)


class OpSupExtruir(_OpSuperficie):
    """SUPERFICIE › Extruir [SFC-EXTRUDE]: curvas abiertas o cerradas (o un texto de una línea) → superficie.
    `inicio` (plano del perfil, desfase u objeto), `lados` (un lado, dos lados con distancias distintas, simétrica
    por longitud total o `medida` mitad) y `extension` (distancia, al objeto o todo). `simetrica` es el campo de las
    recetas viejas: vale como lados = simétrica. `version_normal`: 2 (SUP-23): un contorno cerrado da la normal hacia
    afuera, como Fusion; 1 (recetas viejas): el lado que dio siempre. `cadena` (Chaining) toma la cadena tangente
    entera de cada arista o curva elegida."""
    TIPO, ETIQUETA, ICONO = "sup_extruir", "Extrusión de superficie", "⬆"
    PARAMS = {"curvas": [], "direccion": None, "distancia": "10 mm", "simetrica": False, "conicidad": "0 deg",
              "lados": "un_lado", "medida": "total", "distancia2": "10 mm", "inicio": "plano", "desfase_inicio": "0 mm",
              "inicio_objeto": None, "extension": "distancia", "hasta": None, "desfase_hasta": "0 mm", "invertir": False,
              "cadena": False, "version_normal": 2, "hasta_modo": "cara"}
    EXPRESIONES = ("distancia", "conicidad", "distancia2", "desfase_inicio", "desfase_hasta")
    OPCIONES = {"lados": LADOS, "medida": ("mitad", "total"), "inicio": ("plano", "desfase", "objeto"),
                "extension": ("distancia", "objeto", "todo"), "hasta_modo": ("cara", "extender", "cadena")}
    REFS = ("curvas", "direccion", "inicio_objeto", "hasta")
    migrar_receta = _migrador("version_normal")

    def ejecutar(self, estado, ctx):
        p = self.p
        ents, aristas = _curvas(p["curvas"], estado, cadena=p["cadena"])
        d = _direccion_curvas(ents, p["direccion"], estado) * (-1 if p["invertir"] else 1)
        lados = "simetrica" if p["simetrica"] else p["lados"]
        desfase = 0.0
        if p["inicio"] in ("desfase", "objeto"):
            desfase = ctx.evaluar(p["desfase_inicio"])
        if p["inicio"] == "objeto":
            e = _resolver(p["inicio_objeto"], estado) if p["inicio_objeto"] else None
            if e is None or e.plano is None:
                raise ErrorOperacion("Elegí una cara plana o un plano de inicio.")
            u = d / np.linalg.norm(d)
            if abs(float(e.plano.normal @ u)) < 1 - 1e-9:
                # Fusion (Start = Object): el objeto inclinado es la base; paralelo, alcanza con el desfase.
                aristas = [geo.proyectar_sobre_plano(a, u, e.plano) for a in aristas]
            else:
                caja = geo.caja_envolvente(aristas[0])
                desfase += float((e.plano.origen - np.mean(caja, axis=0)) @ u)
        hasta = caja_todo = dueno = None
        modo = p.get("hasta_modo", "cara")
        if p["extension"] == "objeto":
            if not p["hasta"]:
                raise ErrorOperacion("Elegí hasta dónde llega la extrusión.")
            o = _resolver(p["hasta"], estado)
            hasta = o.forma if o.forma is not None else o.plano
            if hasta is None:
                raise ErrorOperacion("Ese objeto no limita la extrusión.")
            if modo != "cara" and o.tipo != "cara":
                raise ErrorOperacion("Extender o encadenar: el límite es una cara.")
            if modo == "cadena" and o.cuerpo:
                dueno = estado.cuerpos[o.cuerpo].forma
        elif p["extension"] == "todo":
            caja_todo = _caja_todo(estado)
        self._nuevo(estado, ctx, _sf().extruir_superficie(
            aristas, d, ctx.evaluar(p["distancia"]), conicidad=ctx.evaluar(p["conicidad"], ANGULO), lados=lados,
            distancia2=ctx.evaluar(p["distancia2"]) if lados == "dos_lados" else None, medida=p["medida"],
            desfase_inicio=desfase, hasta=hasta, hasta_desfase=ctx.evaluar(p["desfase_hasta"]) if hasta is not None else 0.0,
            caja=caja_todo, afuera=_version_de(p, "version_normal") == 2, hasta_modo=modo, hasta_dueno=dueno))


class OpSupRevolucion(_OpSuperficie):
    """SUPERFICIE › Revolución [SFC-REVOLVE]: `extension` (ángulo, completa o al objeto), `lados` (un lado, dos lados
    con `angulo2`, simétrica), `proyectar_eje` (el eje se lleva al plano del perfil) y `cadena` (Chaining: la cadena
    tangente entera de cada arista o curva elegida)."""
    TIPO, ETIQUETA, ICONO = "sup_revolucion", "Revolución de superficie", "↻"
    PARAMS = {"curvas": [], "eje": None, "angulo": "360 deg", "extension": "angulo", "lados": "un_lado",
              "angulo2": "90 deg", "hasta": None, "hasta2": None,
              # El panel y la API arrancan con «Eje de proyecto» y «Selección de cadena» encendidos (captura de
              # Fusion); los dos PARAMS quedan False: es lo que calcula una receta guardada sin la clave (SUP-29).
              "proyectar_eje": False, "cadena": False}
    EXPRESIONES = ("angulo", "angulo2")
    OPCIONES = {"extension": ("angulo", "completa", "objeto"), "lados": LADOS}
    REFS = ("curvas", "eje", "hasta", "hasta2")

    def _objeto(self, estado, clave="hasta"):
        """El límite de «A objeto» (`hasta2`: el del lado 2) como lo entiende `superficies.revolver_superficie`."""
        if not self.p.get(clave):
            raise ErrorOperacion("Elegí el vértice, el plano, la cara plana o el cuerpo hasta donde gira el perfil"
                                 + (" en el lado 2." if clave == "hasta2" else "."))
        e = _resolver(self.p[clave], estado)
        if e.tipo in ("vertice", "punto", "punto_boceto"):
            return "punto", ent.como_punto(e)
        if e.plano is not None:
            return "plano", e.plano
        if e.tipo == "cuerpo" and e.forma is not None:
            return "forma", e.forma
        raise ErrorOperacion("Elegí vértice, plano, cara plana o cuerpo.")

    def ejecutar(self, estado, ctx):
        p = self.p
        ents, aristas = _curvas(p["curvas"], estado, cadena=p["cadena"])
        if not p["eje"]:
            raise ErrorOperacion("Elegí el eje.")
        punto, d = ent.como_eje(_resolver(p["eje"], estado))
        if p["proyectar_eje"]:            # «Eje de proyecto»: el eje se lleva al plano del perfil
            plano = next((e.plano for e in ents if e.plano is not None), None)
            if plano is not None:         # aristas de un cuerpo no tienen plano de perfil: no hay a dónde proyectar
                n = np.asarray(plano.normal, float)
                proyectado = np.asarray(d, float) - n * float(np.asarray(d, float) @ n)
                if np.linalg.norm(proyectado) >= 1e-9:   # eje perpendicular: no se proyecta, queda donde está
                    punto = np.asarray(punto, float) - n * float((np.asarray(punto, float) - plano.origen) @ n)
                    d = proyectado
        if p["extension"] == "objeto":
            lados = p.get("lados", "un_lado")
            forma = _sf().revolver_superficie(aristas, punto, d, 0.0, direccion=lados, hasta=self._objeto(estado),
                                              hasta2=self._objeto(estado, "hasta2") if lados == "dos_lados" else None)
        else:
            completa = p["extension"] == "completa"
            lados = "un_lado" if completa else p["lados"]
            forma = _sf().revolver_superficie(
                aristas, punto, d, 360.0 if completa else ctx.evaluar(p["angulo"], ANGULO), direccion=lados,
                angulo2=ctx.evaluar(p["angulo2"], ANGULO) if lados == "dos_lados" else None)
        self._nuevo(estado, ctx, forma)


class OpSupBarrido(_OpSuperficie):
    """SUPERFICIE › Barrido [SFC-SWEEP]: el tipo sale de lo elegido: Ruta individual (`orientacion`, `torsion`,
    `conicidad`), Ruta + Riel guía (`carril`, `escala_carril`, `extension` y, con extensión completa, `distancia_carril`)
    o Ruta + Superficie guía (`superficie_guia`). `distancia` es la fracción de la ruta (Distance, de 0 a 1) y `cadena`
    (Chain Selection) suma a la ruta, al perfil y al riel lo que les sigue tangente."""
    TIPO, ETIQUETA, ICONO = "sup_barrido", "Barrido de superficie", "↝"
    PARAMS = {"perfil": [], "ruta": [], "orientacion": "perpendicular", "torsion": "0 deg", "distancia": "1",
              "conicidad": "0 deg", "carril": [], "escala_carril": "escalar", "extension": "perpendicular",
              "distancia_carril": "1", "superficie_guia": [], "cadena": False}
    EXPRESIONES = ("torsion", "distancia", "conicidad", "distancia_carril")
    OPCIONES = {"orientacion": ("perpendicular", "paralela"), "escala_carril": ("escalar", "estirar", "ninguna"),
                "extension": ("perpendicular", "completa")}
    REFS = ("perfil", "ruta", "carril", "superficie_guia")

    def _elegidas(self, clave, estado, que):
        ents, aristas = _curvas(self.p[clave], estado, que)
        return _en_cadena(ents, aristas, estado) if self.p["cadena"] else aristas

    def ejecutar(self, estado, ctx):
        p = self.p
        guia = [e.forma for e in _resolver_todas(p["superficie_guia"], estado)]
        self._nuevo(estado, ctx, _sf().barrer_superficie(
            self._elegidas("perfil", estado, "el perfil"), self._elegidas("ruta", estado, "la ruta"),
            orientacion=p["orientacion"], torsion=ctx.evaluar(p["torsion"], ANGULO),
            distancia=ctx.evaluar(p["distancia"], "escalar"), conicidad=ctx.evaluar(p["conicidad"], ANGULO),
            carril=self._elegidas("carril", estado, "el riel guía") if p["carril"] else None,
            escala=p["escala_carril"], extension=p["extension"], superficie_guia=guia or None,
            distancia_carril=ctx.evaluar(p["distancia_carril"], "escalar")))


class OpSupSolevacion(_OpSuperficie):
    """SUPERFICIE › Solevación [SFC-LOFT]: cada selección es una sección (curva, arista o punto). `carriles` (Rail) y
    `linea_central` (Centerline) guían la forma. `condicion_inicio`, `condicion_fin` y `condiciones_medias` son como en la
    solevación sólida, más `alineacion` (Edge Alignment) y el tipo `punto_tangente`; sin `cara`, una condición Tangente o
    Suave usa la cara de la que sale el perfil. `condicion_exacta`: las condiciones fijan la derivada de salida; los pasos
    guardados antes de que existiera siguen con las secciones auxiliares, y dan lo mismo que entonces."""
    TIPO, ETIQUETA, ICONO = "sup_solevacion", "Solevación de superficie", "⌓"
    PARAMS = {"secciones": [], "cerrada": False, "reglada": False, "carriles": [], "linea_central": [],
              "condicion_inicio": None, "condicion_fin": None, "condiciones_medias": {}, "fusionar_tangentes": False,
              "cadena": False, "condicion_exacta": False, "version_angulo": 2, "version_tope": 2, "version_solevacion": 7,
              "operacion": "nuevo"}
    OPCIONES = {"operacion": {"nuevo": "Cuerpo nuevo", "componente_nuevo": "Componente nuevo"}}
    REFS = ("secciones", "carriles", "linea_central")
    REVISA_AUTOINTERSECCIONES = True
    # P-147d: el ángulo de despegue, desde la normal
    migrar_receta = staticmethod(lambda d: _migrar_solevacion(_migrar_angulo_despegue(d)))

    def dependencias(self):
        caras = [c.get("cara") for c in (self.p["condicion_inicio"], self.p["condicion_fin"]) if c]
        return super().dependencias() | ent.dependencias_de(*caras)

    def _condicion(self, cond, ents, i, ctx, estado):
        """La condición guardada para la sección `i`, con el ángulo y el peso evaluados y la cara resuelta (o la de la
        sección)."""
        if not cond:
            return None
        peso = ctx.evaluar(str(cond.get("peso", "1")), "escalar")
        if peso > PESO_MAXIMO and _version_de(self.p, "version_tope") == 2:
            raise ErrorOperacion(f"{_sf()._nombre_peso(cond.get('tipo'))}: {PESO_MAXIMO:g} o menos.")
        salida = {"tipo": cond.get("tipo", "libre"), "angulo": angulo_sin_signo(ctx.evaluar(str(cond.get("angulo", "0 deg")), ANGULO)),
                  "peso": peso, "alineacion": cond.get("alineacion", "libre")}
        if salida["tipo"] in ("tangente", "suave"):
            e = _resolver(cond["cara"], estado) if cond.get("cara") else ents[i] if -len(ents) <= i < len(ents) else None
            if e is not None and e.tipo == "cara":
                salida["cara"] = e.forma
            elif e is not None and e.tipo == "arista" and e.cuerpo:
                caras = _sf()._caras_de(_sf()._mapa_aristas(estado.cuerpo(e.cuerpo).forma), e.forma)
                salida["cara"] = caras[0] if caras else None
            if salida.get("cara") is None:
                raise ErrorOperacion("Tangente o Suave: elegí el borde de una cara.")
        return salida

    def ejecutar(self, estado, ctx):
        p = self.p
        ents = _resolver_todas(p["secciones"], estado, de_a_una=True)
        secciones = []
        for e in ents:
            if p["cadena"] and e.tipo in ("arista", "curva_boceto"):
                secciones.append(geo.compuesto(_en_cadena([e], [e.forma], estado)))
            else:
                secciones.append(e.forma if e.forma is not None and e.tipo not in ("vertice",) else ent.como_punto(e))
        rieles, formas_boceto = [], {}
        for r in p["carriles"]:
            ents_riel, aristas = _curvas([r], estado, "el riel")
            riel = _en_cadena(ents_riel, aristas, estado, formas_boceto) if p["cadena"] else aristas
            if not any(a.IsSame(x) for otro in rieles for x in otro for a in riel):     # otro tramo de una cadena ya elegida
                rieles.append(riel)
        central = _curvas(p["linea_central"], estado, "la línea central")[1] if p["linea_central"] else None
        version = _version_de(p, "version_solevacion", self.PARAMS["version_solevacion"])
        avisos, notas = [] if version == 1 else None, []
        try:
            forma = _sf().solevar_superficie(
                secciones, avisos=avisos, version=version, notas=notas, cerrada=p["cerrada"], reglada=p["reglada"], rieles=rieles, linea_central=central,
                condicion_inicio=self._condicion(p["condicion_inicio"], ents, 0, ctx, estado),
                condicion_fin=self._condicion(p["condicion_fin"], ents, -1, ctx, estado),
                condiciones_medias={int(k): self._condicion(c, ents, int(k), ctx, estado)
                                    for k, c in p["condiciones_medias"].items()},
                fusionar_tangentes=p["fusionar_tangentes"], condicion_exacta=p["condicion_exacta"])
        except geo.ErrorGeometria as e:
            raise con_nombre_de_perfil(e, p["secciones"], estado) from None
        for texto in [*(avisos or ()), *notas]:
            ctx.aviso(texto)
        _exigir_sin_autointersecciones(ctx, forma, "La lámina", "reordená los perfiles.", superficie=True,
                                       avisar=version < self.PARAMS["version_solevacion"])
        self._nuevo(estado, ctx, forma)


class OpParche(_OpSuperficie):
    """SUPERFICIE › Parche [SFC-PATCH]: cierra un contorno con una superficie. `agrupar` (Group Edges): una
    continuidad para todo el contorno; sin agrupar, `continuidades` da una por cada referencia de `contorno` (vacía =
    la general). `interior`: curvas, aristas o puntos que guían el parche. `invertir`: da vuelta la normal. `cadena`
    (Tangent Chain) suma al contorno las aristas o curvas tangentes a las elegidas; las agregadas toman la
    continuidad general."""
    TIPO, ETIQUETA, ICONO = "parche", "Parche", "◍"
    PARAMS = {"contorno": [], "continuidad": "G0", "agrupar": True, "continuidades": [], "interior": [],
              "invertir": False, "cadena": False}
    OPCIONES = {"continuidad": ("G0", "G1", "G2")}
    REFS = ("contorno", "interior")

    def ejecutar(self, estado, ctx):
        p = self.p
        ents, aristas = _curvas(p["contorno"], estado, "el contorno", p["cadena"])
        cont = p["continuidad"]
        por = []
        if not p["agrupar"]:
            for ref, c in zip(p["contorno"], p["continuidades"], strict=False):
                if c in ("G0", "G1", "G2"):
                    e = _resolver(ref, estado)
                    if e.forma is not None:
                        por.append((e.forma, c))
        soporte = None
        if cont != "G0" or any(c != "G0" for _, c in por):
            cid = next((e.cuerpo for e in ents if e.cuerpo), None)
            soporte = estado.cuerpo(cid).forma if cid else None
        guias = []
        for e in _resolver_todas(p["interior"], estado):
            guias.append(e.forma if e.forma is not None else ent.como_punto(e))
        forma = _sf().parche(aristas, continuidad=cont, interior=guias, soporte=soporte, por_arista=por)
        self._nuevo(estado, ctx, _sf().invertir_normal(forma) if p["invertir"] else forma)


class OpReglada(_OpSuperficie):
    """SUPERFICIE › Reglada [SFC-RULED]. `cadena` (Tangent Chain) suma a cada arista las que le siguen tangentes."""
    TIPO, ETIQUETA, ICONO = "reglada", "Superficie reglada", "▥"
    PARAMS = {"aristas": [], "tipo": "normal", "distancia": "10 mm", "angulo": "0 deg", "direccion": None,
              "ingletear": False, "alternas": False, "cadena": False}
    EXPRESIONES = ("distancia", "angulo")
    OPCIONES = {"tipo": ("normal", "tangente", "direccion")}
    REFS = ("aristas", "direccion")

    def ejecutar(self, estado, ctx):
        ents, aristas = _curvas(self.p["aristas"], estado, "las aristas", self.p["cadena"])
        cid = next((e.cuerpo for e in ents if e.cuerpo), None)
        referencia = estado.cuerpo(cid).forma if cid else next((e.plano for e in ents if e.plano is not None), None)
        direccion = ent.direccion(_resolver(self.p["direccion"], estado)) if self.p["direccion"] else None
        avisos = []
        self._nuevo(estado, ctx, _sf().reglada(aristas, ctx.evaluar(self.p["distancia"]),
                                               ctx.evaluar(self.p["angulo"], ANGULO), tipo=self.p["tipo"],
                                               direccion=direccion, referencia=referencia,
                                               ingletear=self.p["ingletear"], alternas=self.p["alternas"],
                                               avisos=avisos))
        for texto in avisos:
            ctx.aviso(texto)


class OpSupDesfase(_OpSuperficie):
    """SUPERFICIE › Desfase [SFC-OFFSET]: crea una superficie paralela a caras o cuerpos. `cadena` (Chain Selection)
    suma a cada cara las tangentes de su cuerpo, como Fusion."""
    TIPO, ETIQUETA, ICONO = "sup_desfase", "Desfase de superficie", "⧉"
    PARAMS = {"caras": [], "distancia": "2 mm", "tipo": "agudo", "cadena": False}
    EXPRESIONES = ("distancia",)
    OPCIONES = {"tipo": ("agudo", "redondeado")}
    REFS = ("caras",)

    def ejecutar(self, estado, ctx):
        ents = _resolver_todas(self.p["caras"], estado)
        if not ents:
            raise ErrorOperacion("Elegí caras o un cuerpo.")
        formas = _caras_de_la_cadena(ents, estado) if self.p["cadena"] else [e.forma for e in ents]
        base = geo.compuesto(formas) if len(formas) > 1 else formas[0]
        avisos = []                      # B-855: si el conteo no llegó, aviso de 1 renglón (la compuerta no rechaza)
        forma = _sf().desfasar_superficie(base, ctx.evaluar(self.p["distancia"]), tipo=self.p["tipo"], avisos=avisos)
        for texto in avisos:
            ctx.aviso(texto)
        self._nuevo(estado, ctx, forma)


class OpRecortar(_OpSuperficie):
    """SUPERFICIE › Recortar [SFC-TRIM]: la herramienta parte el cuerpo y se quita la región elegida."""
    TIPO, ETIQUETA, ICONO = "recortar_sup", "Recortar", "✂"
    PARAMS = {"cuerpo": "", "herramienta": None, "punto": [0.0, 0.0, 0.0]}
    REFS = ("herramienta",)

    def ejecutar(self, estado, ctx):
        if not self.p["cuerpo"] or not self.p["herramienta"]:
            raise ErrorOperacion("Elegí la herramienta y la región a quitar.")
        c = estado.cuerpo(self.p["cuerpo"])
        e = _resolver(self.p["herramienta"], estado)
        herramienta = ent.como_plano(e) if e.tipo == "plano" else e.forma
        antes = c.forma
        c.forma = _sf().recortar(c.forma, herramienta, np.asarray(self.p["punto"], float))
        estado.recortes[c.id] = antes       # SUP-5: Destrimar recupera los límites de la cara sin recortar


class OpDestrimar(_OpSuperficie):
    """SUPERFICIE › Destrimar [SFC-UNTRIM]: `contornos` exteriores, interiores, todos o manual (los de `aristas`);
    `extension` estira los bordes exteriores; `mantener_copia` deja la superficie original como cuerpo aparte."""
    TIPO, ETIQUETA, ICONO = "destrimar", "Destrimar", "◰"
    PARAMS = {"caras": [], "contornos": "exteriores", "aristas": [], "extension": "0 mm", "mantener_copia": False}
    EXPRESIONES = ("extension",)
    OPCIONES = {"contornos": ("exteriores", "interiores", "todos", "manual")}
    REFS = ("caras", "aristas")

    def ejecutar(self, estado, ctx):
        if not self.p["caras"]:
            raise ErrorOperacion("Elegí las caras a destrimar.")
        manual = self.p["contornos"] == "manual"
        elegidas = [e.forma for e in _resolver_todas(self.p["aristas"], estado, ("arista",))] if manual else []
        if manual and not elegidas:
            raise ErrorOperacion("Modo manual: elegí las aristas a destrimar.")
        extension = ctx.evaluar(self.p["extension"])
        for e in _resolver_todas(self.p["caras"], estado, ("cara",)):
            c = estado.cuerpo(e.cuerpo)
            if c.tipo != "superficie":      # B-163: Destrimar solo toca superficies, como Untrim de Fusion
                raise ErrorOperacion(f"Destrimar: «{c.nombre}» no es superficie.")
            original = _sf().cara_original(e.forma, estado.recortes.get(c.id))
            if manual:                    # las aristas elegidas son las de la cara que se ve, no las de la original
                nueva = _sf().destrimar(e.forma, contornos="manual", aristas=elegidas, extension=extension,
                                        original=original)
            else:
                nueva = _sf().destrimar(original or e.forma, contornos=self.p["contornos"], extension=extension)
            if self.p["mantener_copia"]:
                estado.nuevo_cuerpo(self.id, _sf().descoser(e.forma)[0], "superficie", apariencia=c.apariencia)
            resto = [f for f in geo.caras(c.forma) if not f.IsSame(e.forma)]
            cosido = _sf().coser(resto + [nueva]) if resto else {"forma": nueva}
            if resto and cosido["aristas_libres"] > _sf().coser(geo.caras(c.forma))["aristas_libres"]:
                # B-1037: la cara ya no calza con sus vecinas (se cruzaría con ellas): queda como superficie aparte
                c.forma = _sf().coser(resto)["forma"]
                estado.nuevo_cuerpo(self.id, nueva, "superficie", apariencia=c.apariencia)
                ctx.aviso("La cara destrimada ya no calza con las vecinas: queda como superficie aparte.")
            else:
                c.forma = cosido["forma"]


class OpExtenderSup(_OpSuperficie):
    """SUPERFICIE › Extender [SFC-EXTEND]. `cadena` (Enable Chaining) estira toda la cadena tangente del borde elegido."""
    TIPO, ETIQUETA, ICONO = "extender_sup", "Extender", "⇲"
    PARAMS = {"aristas": [], "distancia": "5 mm", "tipo": "natural", "alineacion": "alinear", "cadena": False}
    EXPRESIONES = ("distancia",)
    OPCIONES = {"tipo": ("natural", "tangente", "perpendicular"), "alineacion": ("libre", "alinear")}
    REFS = ("aristas",)

    def ejecutar(self, estado, ctx):
        grupos = {}
        for e in _resolver_todas(self.p["aristas"], estado, ("arista",)):
            if e.cuerpo is None:
                raise ErrorOperacion("Elegí bordes de un cuerpo de superficie.")
            grupos.setdefault(e.cuerpo, []).append(e)
        if not grupos:
            raise ErrorOperacion("Elegí los bordes a extender.")
        for cid, ents in grupos.items():
            c = estado.cuerpo(cid)
            if c.tipo != "superficie":      # B-163: Extender solo toca superficies, como Extend de Fusion
                raise ErrorOperacion(f"Extender: «{c.nombre}» no es superficie.")
            formas = [e.forma for e in ents]
            aristas = _en_cadena(ents, formas, estado) if self.p["cadena"] else formas
            c.forma = _sf().extender(c.forma, aristas, ctx.evaluar(self.p["distancia"]), tipo=self.p["tipo"],
                                     alineacion=self.p["alineacion"])


AVISO_NADA_COSIDO = "No se cosió nada: ninguna arista entra en la tolerancia. Probá con una tolerancia mayor."


class OpCoser(_OpSuperficie):
    """SUPERFICIE › Coser [SFC-STITCH]: une superficies; si quedan cerradas, el resultado es un sólido."""
    TIPO, ETIQUETA, ICONO = "coser", "Coser", "⧓"
    PARAMS = {"cuerpos": [], "tolerancia": "0.01 mm"}
    EXPRESIONES = ("tolerancia",)

    def ejecutar(self, estado, ctx):
        if len(self.p["cuerpos"]) < 1:
            raise ErrorOperacion("Elegí los cuerpos de superficie a coser.")
        cuerpos = [estado.cuerpo(c) for c in self.p["cuerpos"]]
        for c in cuerpos:       # un sólido cosido a una superficie se perdía como cara suelta
            if c.tipo != "superficie":
                raise ErrorOperacion(f"Coser: «{c.nombre}» no es superficie.")
        r = _sf().coser([c.forma for c in cuerpos], ctx.evaluar(self.p["tolerancia"]))
        if not r["aristas_cosidas"] and not r["es_solido"]:
            ctx.aviso(AVISO_NADA_COSIDO)           # B-1393: nada se cosió → los cuerpos quedan aparte, como en Fusion
            return
        principal = cuerpos[0]
        principal.forma, principal.tipo = r["forma"], "solido" if r["es_solido"] else "superficie"
        for c in cuerpos[1:]:
            del estado.cuerpos[c.id]
        if not r["es_solido"]:
            n = r["aristas_libres"]
            donde = ", ".join(str(q) for q in r["libres_en"][:3]) + ("…" if n > 3 else "")
            ctx.aviso(f"Quedaron {n} {'borde libre' if n == 1 else 'bordes libres'}"
                      + (f" (cerca de {donde} mm)" if donde else "") + ": el resultado sigue siendo una superficie.")


class OpDescoser(_OpSuperficie):
    """SUPERFICIE › Descoser [SFC-UNSTITCH]: cada cara de los `cuerpos` pasa a ser un cuerpo de superficie; con
    `caras` solo esas se separan y lo demás queda cosido. `cadena` (Chain Selection) suma las caras tangentes."""
    TIPO, ETIQUETA, ICONO = "descoser", "Descoser", "⧈"
    PARAMS = {"cuerpos": [], "caras": [], "cadena": False}
    REFS = ("caras",)

    def ejecutar(self, estado, ctx):
        if not self.p["cuerpos"] and not self.p["caras"]:
            raise ErrorOperacion("Elegí las caras o los cuerpos a descoser.")
        for cid in self.p["cuerpos"]:
            c = estado.cuerpo(cid)
            caras = _sf().descoser(c.forma)
            del estado.cuerpos[c.id]
            for cara in caras:
                estado.nuevo_cuerpo(self.id, cara, "superficie", apariencia=c.apariencia)
        por_cuerpo = {}
        for e in _resolver_todas(self.p["caras"], estado, ("cara",)):
            if e.cuerpo in estado.cuerpos:
                por_cuerpo.setdefault(e.cuerpo, []).append(e.forma)
        for cid, formas in por_cuerpo.items():
            c = estado.cuerpo(cid)
            if self.p["cadena"]:
                formas = caras_en_cadena(c.forma, formas)
            resto, sueltas = _sf().descoser_caras(c.forma, formas)
            if resto is None:
                del estado.cuerpos[c.id]
            else:
                c.forma, c.tipo = resto, "superficie"
            for cara in sueltas:
                estado.nuevo_cuerpo(self.id, cara, "superficie", apariencia=c.apariencia)


class OpInvertirNormal(_OpSuperficie):
    """SUPERFICIE › Invertir normal [GUID-3B2D0A04]."""
    TIPO, ETIQUETA, ICONO = "invertir_normal", "Invertir normal", "⇅"
    PARAMS = {"cuerpos": []}

    def ejecutar(self, estado, ctx):
        if not self.p["cuerpos"]:
            raise ErrorOperacion("Elegí los cuerpos a invertir la normal.")
        for cid in self.p["cuerpos"]:
            c = estado.cuerpo(cid)
            c.forma = _sf().invertir_normal(c.forma)


class OpEngrosar(_OpSuperficie):
    """CREAR › Engrosar [GUID-471827A2]: da espesor a caras o superficies (cuerpo nuevo o booleana).
    `tipo`: "agudo" (Sharp Thicken, esquinas en punta) o "redondeado" (Rounded Thicken). `cadena` (Chain Selection)
    suma a cada cara de un cuerpo las que le siguen tangentes."""
    TIPO, ETIQUETA, ICONO = "engrosar", "Engrosar", "▤"
    PARAMS = {"caras": [], "espesor": "", "direccion": "un_lado", "tipo": "agudo", "operacion": "nuevo",
              "objetivos": [], "cadena": False, "version_engrosar": 2}
    migrar_receta = _migrador("version_engrosar")     # B-2457: un paso guardado abre igual, con aviso
    EXPRESIONES = ("espesor",)
    OPCIONES = {"direccion": ("un_lado", "simetrica"), "tipo": ("agudo", "redondeado"),
                "operacion": OPERACIONES_CUERPO}
    REFS = ("caras",)
    REVISA_AUTOINTERSECCIONES = True    # B-630: la previa difiere el análisis de las formas libres; Aceptar lo hace

    def ejecutar(self, estado, ctx):
        ents = _resolver_todas(self.p["caras"], estado)
        if not ents:
            raise ErrorOperacion("Elegí las caras o superficies a engrosar.")
        formas = [e.forma for e in ents]
        if self.p.get("cadena"):
            formas = _caras_de_la_cadena(ents, estado)
        base = geo.compuesto(formas) if len(formas) > 1 else formas[0]
        # Espesor vacío = el de la regla de plástico del componente de las caras (Fusion: la regla da Thickness y la
        # usa Thicken).
        espesor = str(self.p["espesor"] or "").strip() or espesor_plastico(
            estado, [e.cuerpo for e in ents if e.cuerpo], "2 mm")
        avisos = None if _version_de(self.p, "version_engrosar") == 2 else []
        forma = _sf().engrosar_superficie(base, ctx.evaluar(espesor),
                                          simetrica=self.p["direccion"] == "simetrica", tipo=self.p["tipo"],
                                          diferir_libres=not ctx.revisar_autointersecciones, avisos=avisos)
        for texto in dict.fromkeys(avisos or ()):
            ctx.aviso(texto)
        if not ctx.revisar_autointersecciones:
            ctx.revisiones = None           # REN-14: la previa difiere el análisis por dentro (B-630): Aceptar recalcula
            if geo.es_forma_libre(forma):
                ctx.aviso("Se comprueba al aceptar.")
        self._registrar_usados(aplicar_resultado(estado, ctx, self.id, forma, self.p["operacion"],
                                                 self.p.get("objetivos") or ""))


class OpSupEmpalme(_OpSuperficie):
    """SUPERFICIE › Empalme/chaflán de aristas de superficies [SFC-FILLET-CHAMFER]. SUP-28: las opciones del sólido.
    Empalme: `tipo_radio` constante, cuerda (`medida` es el largo de cuerda) o variable (de `medida` a `radio_fin`) y
    esquina bola o setback. Chaflán: distancia igual, dos distancias o distancia y ángulo, Voltear y esquina chaflán,
    inglete o mezcla. `cadena_tangente` suma las aristas tangentes (las recetas viejas, sin la clave, quedan sin).
    También radio asimétrico (`radio2` sobre la 2.ª cara), continuidad G2, Empalme de reglas (`caras_a`, `caras_b`,
    `regla`, `redondeos`, con `medida` de radio) y Redondo completo (`central` y dos `laterales`), como `OpEmpalme`."""
    TIPO, ETIQUETA, ICONO = "sup_empalme", "Empalme de superficie", "◜"
    PARAMS = {"aristas": [], "tipo": "empalme", "medida": "1 mm", "cadena_tangente": True,
              "tipo_radio": "constante", "radio_fin": "2 mm", "esquina": "bola", "setback": "2 mm",
              "tipo_chaflan": "distancia_igual", "distancia2": "1 mm", "angulo": "45 deg", "voltear": False,
              "esquina_chaflan": "chaflan", "radio2": "1 mm", "continuidad": "g1", "caras_a": [], "caras_b": [],
              "regla": "todas", "redondeos": "ambos", "central": None, "laterales": [], "version_perfil": 2,
              "version_tramos": 2, "version_cadena": 2}
    EXPRESIONES = ("medida", "radio_fin", "setback", "distancia2", "angulo", "radio2")
    OPCIONES = {"tipo": ("empalme", "chaflan", "reglas", "completo"),
                "tipo_radio": ("constante", "cuerda", "variable", "asimetrico"), "continuidad": ("g1", "g2"),
                "regla": ("todas", "entre"), "redondeos": ("ambos", "redondeos", "empalmes"),
                "esquina": ("bola", "setback"), "tipo_chaflan": ("distancia_igual", "dos_distancias", "distancia_angulo"),
                "esquina_chaflan": ("chaflan", "inglete", "mezcla")}
    REFS = ("aristas", "caras_a", "caras_b", "central", "laterales")

    @staticmethod
    def migrar_receta(d):
        params = d.get("params", {})
        if isinstance(params, dict):
            d = dict(d, params={"cadena_tangente": False, "version_perfil": 1, "version_tramos": 1,
                                  "version_cadena": 1, **params})
        return d

    def _grupo(self, ctx, medida):
        """Las opciones para el núcleo; None con las de siempre (radio constante o distancia igual, esquina común)."""
        p = self.p
        if p["tipo"] == "empalme":
            if (p["tipo_radio"], p["esquina"], p["continuidad"]) == ("constante", "bola", "g1"):
                return None
            setback = p["tipo_radio"] == "constante" and p["esquina"] == "setback"    # como en el sólido
            g2 = p["tipo_radio"] in ("constante", "asimetrico") and p["continuidad"] == "g2"
            return {"tipo": p["tipo_radio"], "cuerda": medida, "esquina": "setback" if setback else "bola",
                    "setback": ctx.evaluar(p["setback"]), "radio2": ctx.evaluar(p["radio2"]),
                    "continuidad": "g2" if g2 else "g1",
                    "radios": [(0.0, medida), (1.0, ctx.evaluar(p["radio_fin"]))]}
        if (p["tipo_chaflan"], p["esquina_chaflan"]) == ("distancia_igual", "chaflan"):
            return None
        return {"tipo": p["tipo_chaflan"], "distancia2": ctx.evaluar(p["distancia2"]),
                "angulo": ctx.evaluar(p["angulo"], ANGULO), "voltear": p["voltear"], "esquina": p["esquina_chaflan"]}

    def ejecutar(self, estado, ctx):
        if self.p["tipo"] == "reglas":
            return empalme_de_reglas(self.p, estado, ctx.evaluar(self.p["medida"]), ctx)
        if self.p["tipo"] == "completo":
            return OpEmpalme._completo(self, estado)
        grupos = {}
        juntar = (_version_de(self.p, "version_tramos") == 2       # B-2146, como en el sólido
                  and not (self.p["tipo"] == "empalme" and self.p["tipo_radio"] == "variable"))
        for e in _resolver_todas(self.p["aristas"], estado, ("arista",), tramos=juntar):
            grupos.setdefault(e.cuerpo, []).append(e.forma)
        if not grupos:
            raise ErrorOperacion("Elegí las aristas.")
        medida = ctx.evaluar(self.p["medida"])
        opciones = self._grupo(ctx, medida)
        avisos = []
        if (self.p["tipo"] == "empalme" and _version_de(self.p, "version_perfil") == 1
                and (opciones or self.p["cadena_tangente"])):     # B-2143: por el camino del sólido
            opciones = dict(opciones or {}, por_centro=True, avisos=avisos)
        for cid, aristas in grupos.items():
            c = estado.cuerpo(cid)
            f = _sf().empalme_superficie if self.p["tipo"] == "empalme" else _sf().chaflan_superficie
            c.forma = f(c.forma, aristas, medida, opciones, self.p["cadena_tangente"],
                        solo_elegidas=_version_de(self.p, "version_cadena") == 2)     # B-2154, como en el sólido
        for texto in dict.fromkeys(avisos):
            ctx.aviso(texto)


class _Cascaron:
    """Primitiva de superficie [SFC-CREATE-SURFACE-PRIMITIVE]: el paso sólido de la misma forma, del que queda el cascarón
    como cuerpo de superficie. Fusion las limita al modelado directo; acá van en el timeline como cualquier paso."""

    def ejecutar(self, estado, ctx):
        antes = set(estado.cuerpos)
        super().ejecutar(estado, ctx)
        for cid in set(estado.cuerpos) - antes:
            c = estado.cuerpo(cid)
            c.forma, c.tipo = _sf().primitiva_superficie(c.forma), "superficie"


class OpSupPrimitiva(_Cascaron, OpPrimitiva):
    """SUPERFICIE › Caja, Cilindro, Esfera y Toroide [SFC-BOX, SFC-CYLINDER, SFC-SPHERE, SFC-TORUS]."""
    TIPO = "sup_primitiva"


class OpSupBobina(_Cascaron, OpBobina):
    """SUPERFICIE › Bobina [SFC-COIL]."""
    TIPO, ETIQUETA = "sup_bobina", "Bobina de superficie"


class OpSupTuberia(_Cascaron, OpTuberia):
    """SUPERFICIE › Tubería [SFC-PIPE]."""
    TIPO, ETIQUETA = "sup_tuberia", "Tubería de superficie"


registrar_operacion(OpSupExtruir, OpSupRevolucion, OpSupBarrido, OpSupSolevacion, OpParche, OpReglada, OpSupDesfase,
                    OpRecortar, OpDestrimar, OpExtenderSup, OpCoser, OpDescoser, OpInvertirNormal, OpEngrosar,
                    OpSupEmpalme, OpSupPrimitiva, OpSupBobina, OpSupTuberia)
