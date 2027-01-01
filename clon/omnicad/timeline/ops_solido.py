# -*- coding: utf-8 -*-
"""
Operaciones de SÓLIDO › CREAR (además de Extruir, Revolución y las primitivas de `operaciones.py`):
barrido, solevación, nervio, red, repujado, agujero, rosca, bobina, tubería, patrones (rectangular,
circular, en ruta con giro y en puntos; de cuerpos o de operaciones), multitransformación, simetría, relleno de
contorno, sólido envolvente y las de plástico (saliente, labio).
El núcleo geométrico está en `nucleo/solidos_crear.py`.
"""
import math
import re
import weakref

import numpy as np

from ..nucleo import geometria as geo
from . import entidades as ent
from .operaciones import (ANGULO, OPERACIONES_CUERPO, ErrorOperacion, Operacion, ParametroMalFormado, _deps_objetivo,
                          angulo_desmoldeo_plastico, espesor_plastico, radio_nominal_plastico,
                          _migrador, _resolver, _resolver_todas, _version_de, anotar_movimiento, aplicar_resultado, atributos_copia,
                          en_componente_nuevo, poner_resultado, registrar_operacion)
from .parametros import ESCALAR, ErrorExpresion

ESPESORES = ("simetrica", "lado1", "lado2")     # dirección del espesor de nervio y red (nucleo.solidos_crear)


def _sc():
    from ..nucleo import solidos_crear
    return solidos_crear


def _sm():
    from ..nucleo import solidos_modificar
    return solidos_modificar


def _pg():
    from ..nucleo import patron_geometrico
    return patron_geometrico


PLAZO_CRUCES = 5.0   # s de tope para contar autointersecciones de un paso (los tests con carga lo suben)


def _cruces(forma):
    """(autointersecciones que tocan una cara, problemas), o (None, problemas) si no se pudo contar. Las de solo aristas
    no cuentan: el barrido cerrado de un círculo por una pista redondeada da 4 «arista y arista» en las uniones tangentes
    y es sano; los cruces reales de los repros de B-462 siempre tocan una cara."""
    from ..nucleo import revision                  # local: revision carga medio núcleo
    n, problemas, _ = revision._autointersecciones_seguras(forma, 1000, PLAZO_CRUCES)
    return (None if n is None else sum("cara" in p["mensaje"] for p in problemas)), problemas


def _exigir_sin_autointersecciones(ctx, forma, que, causa, antes=None, *, superficie=False, avisar=False):
    """Un paso no deja un cuerpo que se cruza consigo mismo (B-462, como Fusion: ASM_SELF_INTER): es un error, con el
    mismo análisis BOPAlgo que usa el desfase de superficies (`nucleo/superficies.py`). BRepCheck no lo ve: el barrido
    de un perfil r15 en un arco R10 da «válido» con volumen −22206. `que` es lo que creó el paso y `causa` cómo
    evitarlo. `antes`: el cuerpo antes del paso, cuyas autointersecciones no son de este paso (Labio). La vista previa
    no analiza (es para mirar rápido): ahí solo se rechaza el volumen negativo, que es barato. `avisar`: en un paso
    guardado antes los cruces avisan en vez de fallar (B-2202: la misma receta arma otra pared según el procesador)."""
    if not superficie and antes is None and geo.volumen_exacto(forma) < 0:
        raise ErrorOperacion(f"⚠ {que} se autointerseca: {causa}")
    if not ctx.revisar_autointersecciones:
        if ctx.revisiones is not None:     # REN-14: Aceptar la corre sobre esta misma forma en vez de recalcular
            ctx.revisiones.append(lambda c: _exigir_sin_autointersecciones(c, forma, que, causa, antes,
                                                                         superficie=superficie, avisar=avisar))
        return
    n, problemas = _cruces(forma)
    if n is None:                                  # no se pudo contar (forma B-spline lenta): tampoco queda callado
        ctx.aviso(problemas[0]["mensaje"])
        return
    if n and antes is not None:
        n_antes, _ = _cruces(antes)
        if n_antes is None:                # B-859: sin referencia no se pueden atribuir cruces al paso
            ctx.aviso("Autointersecciones previas sin revisar.")
            return
        n -= n_antes
    if n > 0 and avisar:
        if (texto := f"{que} se autointerseca.") not in ctx.avisos:     # B-2204: el kernel puede haberlo anotado ya
            ctx.aviso(texto)
    elif n > 0:
        raise ErrorOperacion(f"⚠ {que} se autointerseca ({n}): {causa}")


def _caras(refs, estado, que="perfiles", envuelto_ok=False):
    """(plano, caras) de perfiles de boceto y caras planas. Un perfil de un boceto envuelto en una cara curva (P-76) solo
    sirve para el Repujado (`envuelto_ok`): con los demás pasos queda en gris, con el aviso de 1 renglón."""
    ents = _resolver_todas(refs, estado)
    if not envuelto_ok and any(getattr(e.boceto, "envuelto", None) for e in ents):
        raise ErrorOperacion("No disponible: solo relieve o grabado.")
    caras = [e.forma for e in ents if e.forma is not None and e.tipo in ("perfil", "cara")]
    if not caras:
        raise ErrorOperacion(f"Elegí {que}.")
    plano = next((e.plano for e in ents if e.plano is not None), None)
    return plano, caras


def _aristas(refs, estado, que="curvas"):
    ents = _resolver_todas(refs, estado)
    aristas = [e.forma for e in ents if e.forma is not None]
    if not aristas:
        raise ErrorOperacion(f"Elegí {que}.")
    return ents, aristas


def _en_cadena(ents, aristas, estado, formas_boceto=None):
    """Chain Selection: a cada arista de un cuerpo y a cada curva de boceto se le suman las que le siguen tangentes.
    `formas_boceto` (id del boceto → sus curvas unidas): el mismo dict entre llamadas deja las mismas aristas, y así
    `IsSame` reconoce los tramos ya elegidos."""
    from ..nucleo import referencias
    from ..nucleo.perfiles import aristas_boceto
    from ..nucleo.solidos_modificar import aristas_cadena_tangente
    formas_boceto = {} if formas_boceto is None else formas_boceto
    salida = []
    for e in ents:
        if e.tipo == "arista" and e.cuerpo:
            tramo = aristas_cadena_tangente(estado.cuerpo(e.cuerpo).forma, e.forma)
        elif e.tipo == "curva_boceto" and e.boceto:
            br = e.boceto
            if br.op_id not in formas_boceto:
                # MakeWire comparte los vértices coincidentes de las curvas independientes del boceto.
                formas_boceto[br.op_id] = geo.compuesto(_sc()._cadenas([a for _, a in aristas_boceto(br.boceto.geometria(), br.plano)]))
            forma = formas_boceto[br.op_id]
            arista = referencias.resolver(forma, {"tipo": "arista", "firma": referencias.firma_arista(e.forma)})
            tramo = [e.forma] if arista is None else aristas_cadena_tangente(forma, arista)    # None: curva de construcción
        else:
            tramo = [e.forma]
        salida += [a for a in tramo if not any(a.IsSame(x) for x in salida)]
    return salida or aristas


def _cuerpo_objetivo(estado, ents, p):
    """El cuerpo sobre el que trabaja un nervio/red/repujado: el elegido o el sólido más cercano a la curva."""
    if p.get("objetivo"):
        return estado.cuerpo(p["objetivo"])
    solidos = [c for c in estado.cuerpos.values() if getattr(c, "tipo", "solido") == "solido"]
    if not solidos:
        raise ErrorOperacion("⚠ No hay un cuerpo sólido para trabajar.")
    from ..nucleo.consultas import distancia
    forma = ents[0].forma
    return min(solidos, key=lambda c: distancia(c.forma, forma))


class _OpCrear(Operacion):
    REFS = ()

    def dependencias(self):
        p = self.p
        return (ent.dependencias_de(*(p.get(k) for k in self.REFS)) | _deps_objetivo(p.get("objetivos")) |
                _deps_objetivo(p.get("objetivo")) | _deps_objetivo(p.get("cuerpos"))) - {self.id}

    def _aplicar(self, estado, ctx, forma, operacion=None):
        operacion = operacion or self.p.get("operacion", "nuevo")
        componente = operacion == "componente_nuevo"
        afectados = aplicar_resultado(estado, ctx, self.id, forma, "nuevo" if componente else operacion,
                                      "" if componente else self.p.get("objetivos") or "")
        self._registrar_usados(afectados)
        if componente:
            en_componente_nuevo(self, estado, afectados)


class OpBarrido(_OpCrear):
    """Barrido de Fusion [SLD-SWEEP-SOLID]: tipo ruta única o ruta + carril guía; distancia, orientación,
    ángulo de torsión y de conicidad; con carril, `extension` (Extent: "perpendicular" a la ruta o "completa", con
    `distancia_carril` como fracción del carril). `orientacion` "alineada" mantiene `eje_alineado` (eje, arista, plano o cara) como
    binormal; `superficie_guia` (caras sobre las que va la ruta) es el tipo Ruta + Superficie guía."""
    TIPO, ETIQUETA, ICONO = "barrido", "Barrido", "↝"
    REVISA_AUTOINTERSECCIONES = True
    PARAMS = {"perfiles": [], "ruta": [], "carril": [], "orientacion": "perpendicular", "distancia": "1",
              "torsion": "0 deg", "conicidad": "0 deg", "escala_carril": "escalar", "operacion": "nuevo",
              "objetivos": [], "eje_alineado": None, "superficie_guia": [], "cuerpos": [], "cadena": False,
              "extension": "completa", "distancia_carril": "1"}      # «completa» con 1 = los pasos de antes de H-89
    EXPRESIONES = ("distancia", "torsion", "conicidad", "distancia_carril")
    OPCIONES = {"orientacion": ("perpendicular", "paralela", "alineada"), "escala_carril": ("escalar", "estirar", "ninguna"),
                "extension": ("perpendicular", "completa"),
                "operacion": OPERACIONES_CUERPO}
    REFS = ("perfiles", "ruta", "carril", "eje_alineado", "superficie_guia")

    def _eje_alineado(self, estado):
        if not self.p.get("eje_alineado"):
            raise ErrorOperacion("⚠ Elegí el eje de la orientación alineada.")
        e = _resolver(self.p["eje_alineado"], estado)
        eje = e.eje[1] if e.eje is not None else e.plano.normal if e.plano is not None else None
        if eje is None:
            raise ErrorOperacion("⚠ Eje no vale: tiene que ser recto o plano.")
        return eje

    def _ruta(self, estado, ctx):
        """Las aristas de la ruta; con `cadena` (Chain Selection), cada arista de un cuerpo y cada curva de boceto
        suma las que le siguen tangentes (`_en_cadena`, igual que en el barrido de superficie)."""
        ents, ruta = _aristas(self.p["ruta"], estado, "la ruta")
        if not self.p.get("cadena"):
            return ruta
        return _en_cadena(ents, ruta, estado)

    def _barrer_cuerpos(self, estado, ctx, ruta, eje):
        """Solid Sweep: el volumen que recorre cada cuerpo elegido a lo largo de la ruta."""
        orientacion = self.p["orientacion"]
        if self.p["carril"] or self.p.get("superficie_guia") or abs(ctx.evaluar(self.p["torsion"], ANGULO)) > 1e-9 or abs(
                ctx.evaluar(self.p["conicidad"], ANGULO)) > 1e-9:
            raise ErrorOperacion("⚠ Barrido de cuerpo: sin carril ni torsión.")
        distancia = ctx.evaluar(self.p["distancia"], "escalar")
        for cid in self.p["cuerpos"]:
            c = estado.cuerpo(cid)
            if getattr(c, "tipo", "solido") != "solido":
                raise ErrorOperacion(f"⚠ «{c.nombre}» no es un cuerpo sólido.")
            forma = _sc().barrer_cuerpo(c.forma, ruta, orientacion=orientacion, distancia=distancia, eje_alineado=eje)
            _exigir_sin_autointersecciones(
                ctx, forma, "El barrido del cuerpo",
                "el cuerpo se pisa al recorrer la ruta. Probá un cuerpo más chico o una ruta más abierta, sin cruces.")
            self._aplicar(estado, ctx, forma)

    def ejecutar(self, estado, ctx):
        if self.p.get("cuerpos"):
            ruta = self._ruta(estado, ctx)
            eje = self._eje_alineado(estado) if self.p["orientacion"] == "alineada" else None
            return self._barrer_cuerpos(estado, ctx, ruta, eje)
        _, caras = _caras(self.p["perfiles"], estado)
        ruta = self._ruta(estado, ctx)
        carril = _aristas(self.p["carril"], estado)[1] if self.p["carril"] else None
        eje = self._eje_alineado(estado) if self.p["orientacion"] == "alineada" else None
        superficie = geo.compuesto([e.forma for e in _resolver_todas(self.p["superficie_guia"], estado)])             if self.p.get("superficie_guia") else None
        forma = _sc().barrer(caras, ruta, carril=carril, orientacion=self.p["orientacion"],
                             distancia=ctx.evaluar(self.p["distancia"], "escalar"),
                             torsion=ctx.evaluar(self.p["torsion"], ANGULO),
                             conicidad=ctx.evaluar(self.p["conicidad"], ANGULO), escala_carril=self.p["escala_carril"],
                             eje_alineado=eje, superficie_guia=superficie, extension=self.p["extension"],
                             distancia_carril=ctx.evaluar(self.p["distancia_carril"], "escalar"))
        if geo.sin_volumen(forma):
            causa = None if carril is not None else _sc().causa_barrido(ruta, self.p["orientacion"])    # B-477
            raise ErrorOperacion(f"⚠ Barrido: {causa}" if causa else "⚠ El barrido no encierra volumen.")
        _exigir_sin_autointersecciones(
            ctx, forma, "El barrido",
            "el perfil se pisa al recorrer la ruta. Probá un perfil más chico o una ruta más abierta, sin cruces.")
        self._aplicar(estado, ctx, forma)


def _angulo_desde_la_normal(texto):
    """P-147d: un ángulo de despegue viejo (desde el plano del perfil, 90 = perpendicular) en la convención de Fusion
    (desde la normal, 0 = perpendicular): 90 − ángulo. Un número queda número; una expresión, envuelta."""
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*(?:deg)?\s*", str(texto))
    return f"{90 - float(m.group(1)):g} deg" if m else f"90 deg - ({texto})"


def angulo_sin_signo(grados):
    """P-147: como Loft de Fusion, el Ángulo de despegue no tiene signo (+30° y −30° dan lo mismo, medido en Fusion por
    API) y da vueltas (−330° y 390° son 30°): se lleva a 0…180 desde la normal."""
    return abs((float(grados) + 180.0) % 360.0 - 180.0)


def _migrar_angulo_despegue(d):
    """`migrar_receta` de la Solevación (sólida y de superficie): una receta sin `version_angulo` guarda el Ángulo de
    despegue desde el plano; se pasa al de Fusion para que abra con el mismo sólido (P-147d)."""
    params = d.get("params", {})
    if not isinstance(params, dict) or "version_angulo" in params:
        return d

    def pasar(c):
        return dict(c, angulo=_angulo_desde_la_normal(c.get("angulo", "90 deg"))) if isinstance(c, dict) else c
    params = dict(params, version_angulo=2, condicion_inicio=pasar(params.get("condicion_inicio")),
                  condicion_fin=pasar(params.get("condicion_fin")))
    if isinstance(params.get("condiciones_medias"), dict):
        params["condiciones_medias"] = {k: pasar(v) for k, v in params["condiciones_medias"].items()}
    return dict(d, params=params)


# B-1410 / B-1451: Fusion no publica el rango del peso (docs/fusion_docs: solo «Tangency Weight» y «Takeoff Weight»). Tope seguro =
# lo más alto medido contra Fusion (5, en la cúpula); con 10 el área de la superficie saltaba de 314 a 25 840 mm² y con 1000 a
# 6·10⁸; en la solevación sólida, Tangente con 10 o 1000 falla y Suave da un sólido de 1,8·10⁵ mm² sin sentido.
PESO_MAXIMO = 5.0
# Un diseño guardado sin estas claves abre como antes: sin tope de peso (B-1464), y sin error ni geometría nueva por
# agujeros o línea central corta (SOLIDO-23)
_migrar_solevacion = _migrador("version_tope", "version_solevacion")


def con_nombre_de_perfil(exc, refs, estado):
    """B-1963: «la sección 3» no dice cuál es: se suma el boceto, que es lo que muestra su fila en el panel."""
    k = getattr(exc, "seccion", None)
    br = estado.bocetos.get(refs[k - 1].get("boceto")) if k and k <= len(refs) else None
    return geo.ErrorGeometria(str(exc).replace(f"sección {k}", f"sección {k} (boceto {br.nombre})")) if br else exc


class OpSolevacion(_OpCrear):
    """Solevación de Fusion [SLD-LOFT-SOLID]: perfiles en orden (o un punto en los extremos), carril o
    línea central, cerrada y tramos rectos. `cadena` (Chain Selection): una arista de un cuerpo o una curva de boceto,
    elegida como sección o como carril, suma las que le siguen tangentes."""
    TIPO, ETIQUETA, ICONO = "solevacion", "Solevación", "⌓"
    REVISA_AUTOINTERSECCIONES = True
    PARAMS = {"secciones": [], "carriles": [], "linea_central": [], "cerrada": False, "reglada": False,
              "operacion": "nuevo", "objetivos": [], "condicion_inicio": None, "condicion_fin": None,
              "fusionar_tangentes": False, "condiciones_medias": {}, "cadena": False, "version_angulo": 2,
              "condicion_exacta": False, "version_tope": 2, "version_solevacion": 7}      # H-91: las recetas viejas siguen con secciones auxiliares
    OPCIONES = {"operacion": {**OPERACIONES_CUERPO, "componente_nuevo": "Componente nuevo"}}
    REFS = ("secciones", "carriles", "linea_central")
    # P-147d: el ángulo de despegue, desde la normal
    migrar_receta = staticmethod(lambda d: _migrar_solevacion(_migrar_angulo_despegue(d)))

    def dependencias(self):
        caras = [c.get("cara") for c in (self.p.get("condicion_inicio"), self.p.get("condicion_fin")) if c]
        return super().dependencias() | ent.dependencias_de(*caras)

    def _condicion(self, clave, ctx, estado=None, cond=None):
        """La condición de borde guardada {"tipo", "angulo", "peso", "cara"} con el ángulo (expresión) evaluado y la cara
        resuelta (Tangente), o None."""
        c = cond if cond is not None else self.p.get(clave)
        if not c:
            return None
        peso = ctx.evaluar(str(c.get("peso", "1")), "escalar")
        if peso > PESO_MAXIMO and _version_de(self.p, "version_tope") == 2:
            from ..nucleo.superficies import _nombre_peso
            raise ErrorOperacion(f"{_nombre_peso(c.get('tipo'))}: {PESO_MAXIMO:g} o menos.")
        salida = {"tipo": c.get("tipo", "libre"), "angulo": angulo_sin_signo(ctx.evaluar(str(c.get("angulo", "0 deg")), ANGULO)),
                  "peso": peso}
        if salida["tipo"] in ("tangente", "suave"):
            if not c.get("cara"):
                raise ErrorOperacion("⚠ Condición Tangente o Suave pide una cara.")
            cara = _resolver(c["cara"], estado)
            if cara.tipo != "cara":
                raise ErrorOperacion("La condición Tangente se apoya en una cara.")
            salida["cara"] = cara.forma
        return salida

    def ejecutar(self, estado, ctx):
        secciones = []
        for e in _resolver_todas(self.p["secciones"], estado, de_a_una=True):
            if self.p.get("cadena") and e.tipo in ("arista", "curva_boceto"):
                secciones.append(geo.compuesto(_en_cadena([e], [e.forma], estado)))
                continue
            secciones.append(e.forma if e.forma is not None and e.tipo != "vertice" else ent.como_punto(e))
        if len(secciones) < 2:
            raise ErrorOperacion("Elegí al menos dos perfiles, en orden.")
        carriles, formas_boceto = [], {}
        for r in self.p["carriles"]:
            ents_riel, aristas = _aristas([r], estado)
            riel = _en_cadena(ents_riel, aristas, estado, formas_boceto) if self.p.get("cadena") else aristas
            if not any(a.IsSame(x) for otro in carriles for x in otro for a in riel):    # otro tramo de una cadena ya elegida
                carriles.append(riel)
        central = _aristas(self.p["linea_central"], estado)[1] if self.p["linea_central"] else None
        version = _version_de(self.p, "version_solevacion", self.PARAMS["version_solevacion"])
        avisos, notas = [] if version == 1 else None, []       # avisos None: lo que no se puede, es error
        guardado = version < self.PARAMS["version_solevacion"]   # B-2202: sus autointersecciones avisan
        try:
            forma = _sc().solevar(secciones, avisos=avisos, version=version, notas=notas, carriles=[c[0] if len(c) == 1 else c for c in carriles], linea_central=central,
                                  cerrada=self.p["cerrada"], reglada=self.p["reglada"],
                                  condicion_inicio=self._condicion("condicion_inicio", ctx, estado),
                                  condicion_fin=self._condicion("condicion_fin", ctx, estado),
                                  condiciones_medias={int(k): self._condicion(None, ctx, estado, cond)
                                                      for k, cond in (self.p.get("condiciones_medias") or {}).items()},
                                  fusionar_tangentes=bool(self.p.get("fusionar_tangentes")),
                                  condicion_exacta=bool(self.p.get("condicion_exacta")), avisar_cruces=guardado)
        except geo.ErrorGeometria as e:
            raise con_nombre_de_perfil(e, self.p["secciones"], estado) from None
        for texto in [*(avisos or ()), *notas]:
            ctx.aviso(texto)
        if geo.sin_volumen(forma):
            raise ErrorOperacion("La solevación no encierra volumen.")
        _exigir_sin_autointersecciones(
            ctx, forma, "La solevación",
            "la superficie se pisa entre los perfiles. Probá perfiles menos girados entre sí, una línea central más "
            "abierta o, si es cerrada, perfiles que no obliguen a volver cruzando el cuerpo.",
            avisar=guardado)
        self._aplicar(estado, ctx, forma)


def _ancho_en(forma, normal):
    """Cuánto ocupa la caja envolvente de `forma` a lo largo de `normal`."""
    mn, mx = geo.caja_envolvente(forma)
    return sum(abs(n) * (b - a) for n, a, b in zip(normal, mn, mx, strict=True))


class OpNervio(_OpCrear):
    """Nervio de Fusion [SLD-RIB]: pared desde una o varias curvas abiertas del boceto hasta el cuerpo, un nervio
    por curva en un solo paso. `direccion` es la Direction y el Start de Fusion juntos: simétrica, o a un lado
    empezando abajo («lado1») o arriba («lado2»).
    `angulo_desmoldeo` y `direccion_desmoldeo` (referencia a un plano, cara o eje) son Draft Angle y Draft Pull
    Direction, `invertir_desmoldeo` su Flip Direction; `radio_empalme` es Fillet Radius (redondea donde el nervio toca el
    cuerpo; vacío = el radio nominal de la regla de plástico) y `extender` es Extend Curves."""
    TIPO, ETIQUETA, ICONO = "nervio", "Nervio", "⊥"
    PARAMS = {"curvas": [], "espesor": "", "extension": "hasta_siguiente", "profundidad": "10 mm",
              "direccion": "simetrica", "invertir": False, "objetivo": "", "angulo_desmoldeo": "0 deg",
              "direccion_desmoldeo": None, "invertir_desmoldeo": False, "radio_empalme": "0 mm", "extender": True}
    EXPRESIONES = ("espesor", "profundidad", "angulo_desmoldeo", "radio_empalme")
    OPCIONES = {"extension": ("hasta_siguiente", "profundidad"), "direccion": ESPESORES}
    REFS = ("curvas", "direccion_desmoldeo")

    def ejecutar(self, estado, ctx):
        ents, aristas = _aristas(self.p["curvas"], estado)
        plano = next((e.plano for e in ents if e.plano is not None), None)
        if plano is None:
            raise ErrorOperacion("El nervio se dibuja con curvas de un boceto.")
        cuerpo = _cuerpo_objetivo(estado, ents, self.p)
        prof = ctx.evaluar(self.p["profundidad"]) if self.p["extension"] == "profundidad" else None
        if prof == 0:
            raise ErrorOperacion("La profundidad no puede ser 0.")
        pull = ent.direccion(_resolver(self.p["direccion_desmoldeo"], estado)) if self.p.get("direccion_desmoldeo") else None
        # Ángulo de desmoldeo vacío = el de la regla de plástico del componente (Fusion: la regla da Draft Angle).
        angulo = str(self.p["angulo_desmoldeo"] or "").strip() or angulo_desmoldeo_plastico(estado, (cuerpo.id,))
        # Grosor vacío = el de la regla de plástico del componente (Fusion: la regla da Thickness y la usa Rib).
        espesor = str(self.p["espesor"] or "").strip() or espesor_plastico(estado, (cuerpo.id,), "2 mm")
        grosor = ctx.evaluar(espesor)
        forma = _sc().nervio(cuerpo.forma, aristas, plano.normal, grosor, profundidad=prof,
                             direccion=self.p["direccion"], invertir=self.p["invertir"], extender=self.p["extender"],
                             angulo_desmoldeo=ctx.evaluar(angulo, ANGULO), direccion_desmoldeo=pull,
                             invertir_desmoldeo=bool(self.p.get("invertir_desmoldeo")))
        # B-1620: más grueso que todo el cuerpo a lo ancho del boceto, el nervio sale afuera: se avisa (la forma no cambia)
        if grosor > _ancho_en(cuerpo.forma, plano.normal) * (1 + 1e-9):
            ctx.aviso("⚠ El grosor pasa el cuerpo: el nervio sobresale")
        # Radio del empalme vacío = el radio nominal de la regla (Fusion: la regla da Nominal Radius).
        radio = str(self.p["radio_empalme"] or "").strip() or radio_nominal_plastico(estado, (cuerpo.id,))
        cuerpo.forma = _sc().unir_con_empalme(cuerpo.forma, forma, ctx.evaluar(radio))
        self._registrar_usados([cuerpo.id])

    def crecimiento(self, estado):
        """(punto medio de la primera curva, sentido en que crece, normal del plano) con el mismo cuerpo y sentido que
        el cálculo: lo usan las asas de la ventana (B-219)."""
        ents, aristas = _aristas(self.p["curvas"], estado)
        plano = next((e.plano for e in ents if e.plano is not None), None)
        if plano is None:
            raise ErrorOperacion("Elegí curvas de un boceto.")
        cuerpo = _cuerpo_objetivo(estado, ents, self.p)
        punto, d = _sc().sentido_crecimiento(cuerpo.forma, aristas, plano.normal, self.p["invertir"],
                                             red=self.TIPO == "red")
        return punto, d, plano.normal


class OpRed(OpNervio):
    """Red de Fusion [SLD-WEB]: varias curvas abiertas extruidas perpendiculares al boceto hasta el cuerpo."""
    TIPO, ETIQUETA, ICONO = "red", "Red", "#"

    def ejecutar(self, estado, ctx):
        ents, aristas = _aristas(self.p["curvas"], estado)
        plano = next((e.plano for e in ents if e.plano is not None), None)
        if plano is None:
            raise ErrorOperacion("La red se dibuja con curvas de un boceto.")
        cuerpo = _cuerpo_objetivo(estado, ents, self.p)
        prof = ctx.evaluar(self.p["profundidad"]) if self.p["extension"] == "profundidad" else None
        if prof == 0:
            raise ErrorOperacion("La profundidad no puede ser 0.")
        # Ángulo de desmoldeo vacío = el de la regla de plástico del componente (Fusion: la regla da Draft Angle).
        angulo = str(self.p["angulo_desmoldeo"] or "").strip() or angulo_desmoldeo_plastico(estado, (cuerpo.id,))
        # Radio del empalme vacío = el radio nominal de la regla (Fusion: la regla da Nominal Radius y lo usa Web).
        radio = str(self.p["radio_empalme"] or "").strip() or radio_nominal_plastico(estado, (cuerpo.id,))
        # Grosor vacío = el de la regla de plástico del componente (Fusion: la regla da Thickness y la usa Web).
        espesor = str(self.p["espesor"] or "").strip() or espesor_plastico(estado, (cuerpo.id,), "2 mm")
        forma = _sc().red(cuerpo.forma, aristas, plano.normal, ctx.evaluar(espesor), prof,
                          direccion=self.p["direccion"], invertir=self.p["invertir"], extender=self.p["extender"],
                          angulo_desmoldeo=ctx.evaluar(angulo, ANGULO))
        cuerpo.forma = _sc().unir_con_empalme(cuerpo.forma, forma, ctx.evaluar(radio))
        self._registrar_usados([cuerpo.id])


class OpRepujado(_OpCrear):
    """Repujado de Fusion [SLD-EMBOSS]: relieve o grabado de perfiles (o texto) sobre una o VARIAS caras (también de
    cuerpos distintos) a la vez: el texto se reparte entre las caras paralelas (cada una recibe lo que le cae
    encima); o envuelto en un cilindro."""
    TIPO, ETIQUETA, ICONO = "repujado", "Repujado", "Ⓐ"
    PARAMS = {"perfiles": [], "cara": None, "caras": [], "profundidad": "1 mm", "tipo": "relieve",
              "envolver": False, "cadena_tangente": False, "desfase_h": "0 mm", "desfase_v": "0 mm",
              "giro": "0 deg", "invertir": False, "recto": False}      # recto: lo pone Extruir (P-607)
    EXPRESIONES = ("profundidad", "desfase_h", "desfase_v", "giro")
    OPCIONES = {"tipo": ("relieve", "grabado")}
    REFS = ("perfiles", "cara", "caras")

    def ejecutar(self, estado, ctx):
        _, caras = _caras(self.p["perfiles"], estado, envuelto_ok=True)
        envuelto = next((e.boceto.envuelto["ancla"] for e in _resolver_todas(self.p["perfiles"], estado)
                         if getattr(e.boceto, "envuelto", None)), None)
        # «caras» (varias a la vez) y «cara» (una sola: los documentos viejos)
        cara = self.p.get("cara")
        refs_cara = [r for r in list(self.p.get("caras") or []) + (cara if isinstance(cara, list) else [cara]) if r]
        if not refs_cara:
            raise ErrorOperacion("Elegí la cara sobre la que va el repujado.")
        por_cuerpo = {}
        for r in refs_cara:
            e = _resolver(r, estado, ("cara",))
            por_cuerpo.setdefault(e.cuerpo, []).append(e.forma)
        # todas las caras a la vez (aunque sean de cuerpos distintos): el texto se reparte entre ellas
        cuerpos = [estado.cuerpo(cid) for cid in por_cuerpo]
        usadas = []
        nuevas = _sc().repujado_en_cuerpos([(c.forma, f) for c, f in zip(cuerpos, por_cuerpo.values(), strict=True)],
                                           caras,
                                           ctx.evaluar(self.p["profundidad"]), tipo=self.p["tipo"],
                                           envolver=self.p["envolver"], cadena_tangente=self.p["cadena_tangente"],
                                           desfase_h=ctx.evaluar(self.p["desfase_h"]),
                                           desfase_v=ctx.evaluar(self.p["desfase_v"]),
                                           giro=ctx.evaluar(self.p["giro"], ANGULO), invertir=self.p["invertir"],
                                           envuelto=envuelto, recto=bool(self.p.get("recto")), usadas=usadas)
        for c, forma in zip(cuerpos, nuevas, strict=True):
            c.forma = forma
        # como `aplicar_resultado`: el patrón y la simetría repiten la herramienta del paso (B-2254)
        estado.herramientas[self.id] = tuple((h, operacion, (cuerpos[i].id,), "solido") for i, h, operacion in usadas)
        self._registrar_usados(list(por_cuerpo))


# Tipos de rosca: las claves de nucleo.solidos_crear.FAMILIAS_ROSCA (acá sin cargar el núcleo; un test las compara)
FAMILIAS_ROSCA = ("ansi_metrica", "gb_metrica", "iso_metrica", "gost_autorroscante", "din_madera", "pulgadas_autorroscante",
                  "pulgadas_plasticos", "metrica_plasticos", "acme", "unificada", "bsp_paralela", "din_tuberia", "gb_tuberia",
                  "iso_tuberia", "jis_tuberia", "metrica_formado", "trapezoidal", "afbma", "bsp_conica", "din_conica", "iso_conica",
                  "jis_conica", "npt", "npt_pvc")


def _tol():
    from ..nucleo import tolerancias
    return tolerancias


def punto_a_la_pose_actual(estado, cuerpo_id, punto, pose):
    """B-178: `punto` (mundo) se dio con el componente del cuerpo en `pose`; el mismo punto del componente hoy."""
    comp = estado.cuerpo(cuerpo_id).componente
    ahora = np.asarray(estado.componentes.get(comp, {}).get("matriz", np.identity(4).tolist()), float)
    return (ahora @ np.linalg.inv(np.asarray(pose, float)) @ np.append(np.asarray(punto, float), 1.0))[:3]


class OpAgujero(_OpCrear):
    """Agujero de Fusion [GUID-0DFCBD4F, GUID-3A76B269]: posición en puntos de boceto, vértices, puntos sobre una
    cara o por referencias (dos aristas y dos distancias); simple, abocardado o avellanado; extensión distancia,
    todo o hasta (cara, plano o cuerpo); punta plana o en ángulo; rosca simple, con holgura (ISO 273), roscado
    cosmético o modelado (con clase y holgura para impresión 3D) o roscado cónico (tubería R/NPT)."""
    TIPO, ETIQUETA, ICONO = "agujero", "Agujero", "◎"
    # Las claves que siguen a "objetivos" son nuevas: una receta vieja que no las tiene se calcula igual que antes.
    PARAMS = {"posiciones": [], "puntos_cara": [], "tipo": "simple", "diametro": "6 mm", "extension": "distancia",
              "profundidad": "10 mm", "punta": "angulo", "angulo_punta": "118 deg", "diam_abocardado": "10 mm",
              "prof_abocardado": "4 mm", "diam_avellanado": "12 mm", "angulo_avellanado": "90 deg",
              "rosca": "simple", "designacion": "M6", "invertir": False, "objetivos": [],
              "clase_rosca": "", "holgura_3d": "0 mm", "otra_pieza": "metalica", "mano": "derecha", "ajuste": "normal", "hasta": None,
              "desfase_hasta": "0 mm", "ref_cara": None, "ref_aristas": [], "ref_distancia1": "10 mm",
              "ref_distancia2": "10 mm", "version_rosca": 2}
    EXPRESIONES = ("diametro", "profundidad", "angulo_punta", "diam_abocardado", "prof_abocardado", "diam_avellanado",
                   "angulo_avellanado", "holgura_3d", "desfase_hasta", "ref_distancia1", "ref_distancia2")
    OPCIONES = {"tipo": ("simple", "abocardado", "avellanado"), "extension": ("distancia", "todo", "hasta"),
                "punta": ("angulo", "plana"), "rosca": ("simple", "holgura", "cosmetica", "modelada", "conico"),
                "ajuste": ("fino", "normal", "grueso"), "mano": ("derecha", "izquierda")}
    REFS = ("posiciones", "hasta", "ref_cara", "ref_aristas")
    migrar_receta = _migrador("version_rosca")     # B-122: las clases de tabla modelan sus Ø; una receta vieja, no

    def dependencias(self):
        return super().dependencias() | ent.dependencias_de([d["cara"] for d in self.p.get("puntos_cara") or [] if isinstance(d, dict) and "cara" in d])

    def _colocaciones(self, estado, ctx=None, fuera=None):
        """[(punto, dirección hacia el material)] de cada agujero. La posición por referencias necesita `ctx`
        para evaluar sus distancias (sin él no se incluye). `fuera`: conjunto donde anotar los índices de los puntos que
        no tocan su cara (afuera, o sobre un agujero ya hecho)."""
        salida = []
        for e in _resolver_todas(self.p["posiciones"], estado):
            n = e.plano.normal if e.plano is not None else np.array([0.0, 0.0, 1.0])
            salida.append((ent.como_punto(e), -n))
        for d in self.p.get("puntos_cara") or []:
            if not isinstance(d, dict) or "cara" not in d:
                raise ParametroMalFormado(d, 'se esperaba {"cara": <referencia de cara>, "punto": [x, y, z]}', "puntos_cara")
            e = _resolver(d["cara"], estado, ("cara",))
            if e.plano is None:
                raise ErrorOperacion("El agujero va sobre una cara plana.")
            p = np.asarray(d["punto"], float)
            if d.get("pose") is not None:         # B-178: el punto se dio con el componente en esa pose; lo sigue
                p = punto_a_la_pose_actual(estado, d["cara"]["cuerpo"], p, d["pose"])
            punto = e.plano.origen + (p - e.plano.origen) - e.plano.normal * float((p - e.plano.origen) @
                                                                                   e.plano.normal)
            self._anotar_si_fuera(e, punto, len(salida), fuera)
            salida.append((punto, -e.plano.normal))
        if self.p.get("ref_cara") and ctx is not None:
            salida.append(self._por_referencias(estado, ctx, len(salida), fuera))
        if not salida:
            raise ErrorOperacion("Elegí dónde van los agujeros.")
        return [(p, -d if self.p["invertir"] else d) for p, d in salida]

    @staticmethod
    def _anotar_si_fuera(cara, punto, i, fuera):
        if fuera is not None and not geo.punto_toca(cara.forma, punto, 1e-5):
            fuera.add(i)

    def _por_referencias(self, estado, ctx, i, fuera):
        """Posición «Referencias»: el punto de la cara a las dos distancias de las dos aristas."""
        e = _resolver(self.p["ref_cara"], estado, ("cara",))
        if e.plano is None:
            raise ErrorOperacion("⚠ Posición por referencias: cara plana.")
        aristas = _resolver_todas(self.p.get("ref_aristas") or [], estado, ("arista",))
        if len(aristas) != 2:
            raise ErrorOperacion("⚠ Referencias: elegí dos aristas rectas.")
        distancias = [ctx.evaluar(self.p["ref_distancia1"]), ctx.evaluar(self.p["ref_distancia2"])]
        punto = _sc().punto_por_referencias(e.forma, [a.forma for a in aristas], distancias)
        self._anotar_si_fuera(e, punto, i, fuera)
        return punto, -e.plano.normal

    def _objetivo_hasta(self, estado):
        if not self.p.get("hasta"):
            raise ErrorOperacion("⚠ «Hasta»: elegí cara, plano o cuerpo.")
        e = _resolver(self.p["hasta"], estado, ("cara", "plano", "cuerpo"))
        if e.tipo == "plano":
            return e.plano
        return e.forma

    def opciones_herramienta(self, ctx, rapido=False):
        """Argumentos de `herramienta_agujero` (sin la profundidad) según el tipo de rosca. `rapido`: la rosca
        modelada se reemplaza por su agujero liso (vista previa)."""
        p, sc = self.p, _sc()
        A = lambda k: ctx.evaluar(p[k], ANGULO)  # noqa: E731
        L = lambda k: ctx.evaluar(p[k])  # noqa: E731
        opciones = {"tipo": p["tipo"], "punta": p["punta"], "angulo_punta": A("angulo_punta")}
        rosca = p["rosca"]
        if rosca == "modelada":
            datos = sc.datos_rosca(p["designacion"])
            if datos["conica"]:
                raise ErrorOperacion(f"⚠ {datos['designacion']} es rosca cónica: usá Roscado cónico.")
            clase, _ = _tol().resolver_clase(datos["familia"], datos["diametro"], datos["paso"],
                                             p.get("clase_rosca") or "", True)
            if rapido:
                opciones["diametro"] = sc.diametro_taladro_rosca(p["designacion"], clase, L("holgura_3d"))
            else:
                opciones.update(diametro=L("diametro"), roscado=p["designacion"], clase=clase,
                                holgura=L("holgura_3d"), mano=p.get("mano") or "derecha",
                                tabla=_version_de(p, "version_rosca") == 2)
        elif rosca == "holgura":
            opciones["diametro"] = sc.diametro_paso_libre(p["designacion"], p.get("ajuste") or "normal")
        elif rosca == "conico":
            datos = sc.datos_rosca(p["designacion"])
            if not datos["conica"]:
                raise ErrorOperacion(f"⚠ Roscado cónico: {datos['designacion']} no es rosca R/NPT.")
            opciones.update(diametro=datos["diametro_menor"], conicidad=datos["conicidad"])
        else:
            opciones["diametro"] = L("diametro")
        if p["tipo"] == "abocardado":
            opciones.update(diam_abocardado=L("diam_abocardado"), prof_abocardado=L("prof_abocardado"))
        elif p["tipo"] == "avellanado":
            opciones.update(diam_avellanado=L("diam_avellanado"), angulo_avellanado=A("angulo_avellanado"))
        return opciones

    def exigir_dentro(self, estado, ctx):
        """B-1396: al CREAR el paso, un punto fuera de la cara que no corta nada es un error."""
        fuera = set()
        self._colocaciones(estado, ctx, fuera)
        if fuera:
            self.herramientas(estado, ctx, rapido=True)

    def herramientas(self, estado, ctx, rapido=False, variante=0, omitidos=None):
        """Sólidos a restar, uno por agujero. Un punto fuera de la cara que no corta nada es un error, salvo que se pase
        la lista `omitidos`: ahí se anota su índice (su sólido vuelve igual: no corta, pero un patrón puede llevarlo
        sobre material)."""
        p, sc = self.p, _sc()
        if p["objetivos"]:
            # Solo sus objetivos: el pasante los abarca (cuerpos ajenos no deben alargar el barrido de la rosca) y el
            # paso no lee los demás cuerpos, así la memoria del documento lo reusa si otro cuerpo cambia.
            solidos = [estado.cuerpo(cid).forma for cid in p["objetivos"]]
        else:
            solidos = [c.forma for c in estado.cuerpos.values() if getattr(c, "tipo", "solido") == "solido"]
        if not solidos:
            raise ErrorOperacion("No hay cuerpos sólidos para agujerear.")
        opciones = self.opciones_herramienta(ctx, rapido)
        if variante:
            opciones["variante_surco"] = variante
        todo = geo.compuesto(solidos) if p["extension"] == "todo" else None
        hasta = self._objetivo_hasta(estado) if p["extension"] == "hasta" else None
        herramientas, fuera = [], set()
        for punto, direccion in self._colocaciones(estado, ctx, fuera):
            if p["extension"] == "todo":
                herramientas.append(sc.agujero(todo, punto, direccion, profundidad=None, **opciones))
            elif p["extension"] == "hasta":
                prof = sc.profundidad_hasta(punto, direccion, hasta, ctx.evaluar(p.get("desfase_hasta") or "0 mm"))
                herramientas.append(sc.herramienta_agujero_en(solidos, punto, direccion, profundidad=prof, **opciones))
            else:
                herramientas.append(sc.herramienta_agujero_en(solidos, punto, direccion,
                                                              profundidad=ctx.evaluar(p["profundidad"]), **opciones))
        # B-1396: fuera de la cara solo es error si no corta nada (un abocardado sobre un agujero ya hecho sí corta)
        sin_cortar = {i for i in fuera if not any(geo.solapan(herramientas[i], s) for s in solidos)}
        if sin_cortar:
            if omitidos is None:
                raise ErrorOperacion("⚠ El punto queda fuera de la cara.")
            omitidos.extend(sorted(sin_cortar))
        return herramientas

    def ejecutar(self, estado, ctx):
        p = self.p
        # B-2159: un paso guardado (o una pieza que cambió) no pierde los agujeros buenos por uno que quedó afuera
        omitidos = []
        herramientas = self.herramientas(estado, ctx, omitidos=omitidos)
        if omitidos:
            ctx.aviso(f"⚠ Puntos fuera de la cara, sin agujero: {len(omitidos)}.")
            if len(omitidos) == len(herramientas):      # nada que cortar, pero queda anotado para un patrón
                estado.herramientas[self.id] = ((geo.unir_todos(herramientas), "cortar", p.get("objetivos") or "",
                                                 "solido"),)
                self._registrar_usados([])
                return
        # B-506: los del mismo paso, entre sí. shortcut: con rosca modelada no se mide (dos M8 a 8 mm: 5 s; a 7 mm: 14 s,
        # la distancia entre hélices es lenta). B-521: con las crestas tangentes (M8 a 7,99/8/8,01) el cuerpo queda válido
        # y sin aristas de 3+ caras, y el radio exacto del surco depende de la clase y la holgura: medir contra cilindros
        # de ese radio si aparece un caso que rompa.
        if p["rosca"] != "modelada":
            _sc().exigir_agujeros_separados([h for i, h in enumerate(herramientas) if i not in omitidos])
        if p["rosca"] == "cosmetica":
            ctx.aviso(f"Rosca cosmética {p['designacion']}: no cambia la geometría.")
        elif p["rosca"] == "conico":
            ctx.aviso(f"Roscado cónico {p['designacion']}: el agujero se angosta 1:16 desde la boca (diámetro menor "
                      "en el plano de calibre); la rosca es cosmética.")
        elif p["rosca"] == "modelada" and p.get("clase_rosca"):
            datos = _sc().datos_rosca(p["designacion"])
            _, aviso = _tol().resolver_clase(datos["familia"], datos["diametro"], datos["paso"], p["clase_rosca"],
                                             True)
            if aviso:
                ctx.aviso(aviso)
        antes = {cid: c.forma for cid, c in estado.cuerpos.items()}
        nombres = {cid: c.nombre for cid, c in estado.cuerpos.items()}
        sc = _sc()
        # B-373: con rosca modelada el filete puede caer justo sobre una tapa y dejar una arista de más de dos caras
        # (1/2-10 ACME de 10 mm en Linux); armar el surco con otro margen (`_EXTRAS`) la evita.
        ultimo = len(sc._EXTRAS) - 1 if p["rosca"] == "modelada" else 0
        for variante in range(ultimo + 1):
            if variante:
                herramientas = self.herramientas(estado, ctx, variante=variante, omitidos=[])
            afectados = aplicar_resultado(estado, ctx, self.id, geo.unir_todos(herramientas), "cortar",
                                          p.get("objetivos") or "")
            vacios = [nombres[c] for c in afectados if c in antes and c not in estado.cuerpos]
            if vacios:       # B-346: un agujero no borra cuerpos (el corte general sí, con aviso): es un error, no un paso verde
                raise ErrorOperacion(f"⚠ El agujero borra {', '.join(vacios)} entero: achicalo.")
            ant = [antes[c] for c in afectados if c in antes]
            desp = [estado.cuerpos[c].forma for c in afectados if c in estado.cuerpos]
            if variante == ultimo or sc.agujero_sin_pellizco(ant, desp):
                break
            for cid in afectados:             # este margen dejó una arista de más: se deshace y se prueba otro
                if cid in antes:
                    estado.cuerpos[cid].forma = antes[cid]
                else:
                    estado.cuerpos.pop(cid, None)
            estado.herramientas[self.id] = estado.herramientas[self.id][:-1]
        self._registrar_usados(afectados)
        sc.exigir_agujero_sin_pellizco(ant, desp)
        if p["rosca"] == "cosmetica":
            self._anotar_sombra(estado, [h for i, h in enumerate(herramientas) if i not in omitidos], afectados,
                                ctx.evaluar(p["diametro"]) / 2)

    def _anotar_sombra(self, estado, herramientas, afectados, radio):
        """H-114: el taladro de cada agujero con rosca cosmética, para pintarle la sombra."""
        from ..nucleo import solidos_crear_roscas as ros
        paso = _sc().datos_rosca(self.p["designacion"])["paso"]
        for i, herramienta in enumerate(herramientas):
            for cara in ros._caras_cilindricas(herramienta):
                if abs(ros._radio_cilindro(cara) - radio) > 1e-6:
                    continue          # el abocardado no se rosca
                info = _sc().analizar_rosca(herramienta, cara, designacion=self.p["designacion"], interna=True)
                for cid in afectados:
                    estado.roscas[f"{self.id}:{i}:{cid}"] = ros.registro_sombra(
                        cid, info["origen"], info["eje"], radio, info["zmin"], info["zmax"], paso,
                        self.p.get("mano") or "derecha", True)


class OpRosca(_OpCrear):
    """Rosca de Fusion [GUID-7BD8CD24, GUID-C37E8172]: sobre una cara cilíndrica; tipo (familia: métrica ISO,
    unificada, trapezoidal, ACME, tubería BSP/NPT), tamaño automático o elegido, clase de tolerancia (6g/6H,
    2A/2B…) y holgura para impresión 3D; largo completo o con desfase; cosmética o modelada; mano derecha o
    izquierda."""
    TIPO, ETIQUETA, ICONO = "rosca", "Rosca", "⌇"
    PARAMS = {"caras": [], "designacion": "", "largo_completo": True, "longitud": "10 mm", "desfase": "0 mm",
              "modelada": True, "mano": "derecha", "invertir": False,
              "familia": "iso_metrica", "clase_rosca": "", "holgura_3d": "0 mm", "otra_pieza": "metalica",   # nuevas: «familia» y siguientes
              "version_rosca": 3, "version_tamano": 3}
    EXPRESIONES = ("longitud", "desfase", "holgura_3d")
    OPCIONES = {"mano": ("derecha", "izquierda"), "familia": FAMILIAS_ROSCA}
    REFS = ("caras",)
    # B-122: las clases de tabla modelan sus Ø; B-497: el tamaño automático elige entre todas las filas de Fusion.
    # B-2437: en un agujero, la de paso normal. Una receta vieja conserva lo que elegía.
    migrar_receta = _migrador("version_rosca", "version_tamano")

    def ejecutar(self, estado, ctx):
        ents = _resolver_todas(self.p["caras"], estado, ("cara",))
        if not ents:
            raise ErrorOperacion("Elegí las caras cilíndricas a roscar.")
        p, sc = self.p, _sc()
        holgura = ctx.evaluar(p.get("holgura_3d") or "0 mm")
        self.roscas = []                     # lo que quedó en cada cara (designación y clase): para informar
        for i, e in enumerate(ents):
            cuerpo = estado.cuerpo(e.cuerpo)
            info = sc.analizar_rosca(cuerpo.forma, e.forma, designacion=p["designacion"] or None,
                                     familia=p.get("familia") or None,
                                     version=_version_de(p, "version_tamano", ultima=3))
            datos, modelada = info["datos"], p["modelada"]
            ya = modelada and sc.esta_roscada(e.forma)      # B-2446: antes se armaba otra encima sin decir nada
            if ya:
                ctx.aviso("⚠ Esa cara ya está roscada: editá esa rosca.")
            # P-153: un agujero se compara con el Ø menor (el del taladro); un eje, con el nominal
            diametro_cara, propio = 2 * info["radio"], datos["diametro_menor" if info["interna"] else "diametro"]
            otro_tamano = abs(propio - diametro_cara) > 0.05 * diametro_cara
            if otro_tamano and not ya:
                origen, nominal = (f"{d:.4g}".replace(".", ",") for d in (diametro_cara, propio))
                ctx.aviso(f"{datos['designacion']} va en una cara de Ø{nominal} mm y esta mide Ø{origen}"
                          + (": la rosca modelada cambia el Ø de la cara." if modelada else "."))
            if modelada and datos["conica"]:
                ctx.aviso(f"{datos['designacion']} es una rosca cónica: sobre una cara cilíndrica queda cosmética.")
                modelada = False
            clase, aviso = _tol().resolver_clase(datos["familia"], datos["diametro"], datos["paso"],
                                                 p.get("clase_rosca") or "", info["interna"])
            if aviso and modelada:
                ctx.aviso(aviso)
            avisos = []
            cuerpo.forma = sc.rosca(cuerpo.forma, e.forma, designacion=datos["designacion"],
                                    longitud=None if p["largo_completo"] else ctx.evaluar(p["longitud"]),
                                    desfase=ctx.evaluar(p["desfase"]), modelada=modelada, mano=p["mano"],
                                    invertir=p["invertir"], clase=clase, holgura=holgura,
                                    tabla=_version_de(p, "version_rosca", ultima=3) >= 2,
                                    cresta_holgura=_version_de(p, "version_rosca", ultima=3) == 3,   # B-2459
                                    avisos=avisos)
            if avisos and not otro_tamano and not ya:      # el aviso de arriba ya lo dice
                ctx.aviso(avisos[0])
            self.roscas.append({"cuerpo": cuerpo.id, "designacion": datos["designacion"], "clase": clase,
                                "interna": info["interna"], "modelada": modelada})
            # H-114: la sombra de la rosca cosmética (y la que hubiera en esa cara se reemplaza)
            from ..nucleo import solidos_crear_roscas as ros
            largo = info["zmax"] - info["zmin"] - ctx.evaluar(p["desfase"]) if p["largo_completo"] else ctx.evaluar(p["longitud"])
            desfase = ctx.evaluar(p["desfase"])
            z0 = info["zmax"] - desfase - largo if p["invertir"] else info["zmin"] + desfase
            sombra = ros.registro_sombra(cuerpo.id, info["origen"], info["eje"], info["radio"], z0, z0 + largo,
                                         datos["paso"], p["mano"], info["interna"])
            for clave in [k for k, r in estado.roscas.items() if ros.mismo_cilindro(r, sombra)]:
                del estado.roscas[clave]
            if not modelada:
                estado.roscas[f"{self.id}:{i}"] = sombra


class OpBobina(_OpCrear):
    """Bobina de Fusion [SLD-COIL-SOLID]: plano/cara + centro, diámetro, tipo (revoluciones y altura,
    revoluciones y paso, altura y paso o espiral plana), ángulo, sección, su posición y giro de 90° en Y local."""
    TIPO, ETIQUETA, ICONO = "bobina", "Bobina", "➰"
    PARAMS = {"plano": None, "centro": None, "diametro": "20 mm", "tipo": "rev_altura", "revoluciones": "5",
              "altura": "30 mm", "paso": "6 mm", "angulo": "0 deg", "seccion": "circular", "tamano": "3 mm",
              "posicion": "sobre", "horario": False, "girar": False, "operacion": "nuevo", "objetivos": [], "centro_xyz": None,
              "version_tope": 2}
    migrar_receta = _migrador("version_tope")    # B-1464: un diseño guardado antes del tope de hélice abre como antes
    EXPRESIONES = ("diametro", "revoluciones", "altura", "paso", "angulo", "tamano")
    DATOS = {"rev_altura": ("revoluciones", "altura"), "rev_paso": ("revoluciones", "paso"),
             "altura_paso": ("altura", "paso"), "espiral": ("revoluciones", "paso")}  # tipo → los dos datos
    OPCIONES = {"tipo": DATOS, "seccion": ("circular", "cuadrada", "triangular_externa", "triangular_interna"),
                "posicion": ("dentro", "sobre", "fuera"), "operacion": OPERACIONES_CUERPO}
    REFS = ("plano", "centro")

    def expresiones(self):
        clic = self.p.get("centro_xyz")      # B-2498: cada coordenada puede ser una expresión
        return super().expresiones() + [v for v in clic if isinstance(v, str)] if isinstance(clic, list) else super().expresiones()

    @staticmethod
    def punto_clic(valores, evaluar):
        """`centro_xyz` en mm: los números van tal cual y las expresiones se calculan con `evaluar`."""
        try:
            return [evaluar(v) if isinstance(v, str) else float(v) for v in valores or ()]
        except (TypeError, ValueError):
            raise ErrorOperacion("centro_xyz: números en mm o expresiones.") from None

    def ejecutar(self, estado, ctx):
        p = self.p
        plano = ent.como_plano(_resolver(p["plano"], estado)) if p["plano"] else geo.Plano("XY")
        clic = self.punto_clic(p.get("centro_xyz"), ctx.evaluar)     # el clic sobre el plano
        centro = ent.como_punto(_resolver(p["centro"], estado)) if p["centro"] else clic or plano.origen
        datos = {"revoluciones": None, "altura": None, "paso": None}
        for k in self.DATOS[p["tipo"]]:
            datos[k] = ctx.evaluar(p[k], "escalar" if k == "revoluciones" else "longitud")
        angulo = 0.0 if p["tipo"] == "espiral" else ctx.evaluar(p["angulo"], ANGULO)
        forma = _sc().bobina(centro, plano.normal, diametro=ctx.evaluar(p["diametro"]), angulo=angulo,
                             seccion=p["seccion"], tamano_seccion=ctx.evaluar(p["tamano"]), posicion_seccion=p["posicion"],
                             horario=p["horario"], eje_x=plano.u, tipo=p["tipo"], girar=p["girar"],
                             con_tope=_version_de(p, "version_tope") == 2, **datos)
        self._aplicar(estado, ctx, forma)


class OpTuberia(_OpCrear):
    """Tubería de Fusion [SLD-PIPE-SOLID]: cadena tangente, límites fraccionales distancia2 (inicio) y
    distancia (fin), sección y tamaño, hueca con espesor. Sin cadena se conserva solo la ruta elegida."""
    TIPO, ETIQUETA, ICONO = "tuberia", "Tubería", "⊃"
    REVISA_AUTOINTERSECCIONES = True
    PARAMS = {"ruta": [], "distancia": "1", "seccion": "circular", "tamano": "5 mm", "hueca": False,
              "espesor": "0.5 mm", "operacion": "nuevo", "objetivos": [], "cadena": False, "distancia2": "0"}
    EXPRESIONES = ("distancia", "distancia2", "tamano", "espesor")
    OPCIONES = {"seccion": ("circular", "cuadrada", "triangular"), "operacion": OPERACIONES_CUERPO}
    REFS = ("ruta",)

    def ejecutar(self, estado, ctx):
        ents, ruta = _aristas(self.p["ruta"], estado, "la ruta")
        if self.p["cadena"]:
            ruta = _en_cadena(ents, ruta, estado)
        forma = _sc().tuberia(ruta, seccion=self.p["seccion"], tamano=ctx.evaluar(self.p["tamano"]),
                              hueca=self.p["hueca"], espesor=ctx.evaluar(self.p["espesor"]),
                              distancia=ctx.evaluar(self.p["distancia"], "escalar"),
                              distancia2=ctx.evaluar(self.p["distancia2"], "escalar"))
        # shortcut: con un solo tramo la ruta no tiene esquina donde la sección se pliegue, y el chequeo de una
        # forma B-spline se corre a un proceso aparte (~1 s). Se hace recién con dos tramos o más.
        if len(ruta) > 1:
            _exigir_sin_autointersecciones(
                ctx, forma, "El tubo",
                "en las esquinas de la ruta la sección se pliega sobre sí misma y el kernel no logra "
                "redondear esas esquinas. Probá una sección más chica o una ruta con esquinas menos cerradas.")
        self._aplicar(estado, ctx, forma)


# Tipos de paso que dejan su herramienta (el sólido que cortan, unen o crean, vía `aplicar_resultado`) y por eso se
# pueden repetir con un patrón de operaciones; también los patrones y multitransformaciones de operaciones. Es la
# lista que muestran los errores (la API y el diálogo la controlan antes de crear el paso).
TIPOS_REPETIBLES = ("extrusion", "revolucion", "agujero", "primitiva", "barrido", "solevacion", "bobina", "tuberia",
                    "relleno_contorno", "solido_envolvente", "repujado", "patron", "multitransformar")
OBJETOS_PATRON = ("cuerpos", "operaciones", "caras", "componentes", "construccion")
CALCULOS_PATRON = ("identico", "optimizado", "ajustar")      # «Compute Type» del patrón de operaciones de Fusion


def _ids_pasos(p):
    pasos = p.get("pasos") or []
    if not isinstance(pasos, (list, tuple)):
        raise ParametroMalFormado(pasos, "tiene que ser una lista de ids de pasos", "pasos")
    return [str(x) for x in pasos if x]


def _pasos_y_componentes(p):
    """Ids de los pasos que un patrón o una simetría repite y de los pasos que crearon sus componentes."""
    try:
        pasos = set(_ids_pasos(p))
    except ErrorOperacion:
        pasos = set()
    comps = {str(c).split(".")[0] for c in p.get("componentes") or [] if isinstance(c, str) and re.fullmatch(r"op\d+(\..*)?", c)}
    return pasos | comps


def _xyz(ctx, valores, que):
    """[x, y, z] de números o expresiones (mm) → array de 3 floats."""
    if not isinstance(valores, (list, tuple)) or len(valores) != 3:
        raise ErrorOperacion(f"{que} tiene que ser [x, y, z]: llegó {ent.describir_valor(valores)}.")
    return np.array([ctx.evaluar(v) if isinstance(v, str) else float(v) for v in valores], float)


def _puntos_de(entidad):
    """Puntos 3D de una entidad del patrón en puntos: un boceto entero da sus puntos sueltos (los que no son de
    ninguna curva); lo demás, su punto (punto de boceto, vértice, punto de construcción, centro de una curva)."""
    if entidad.tipo == "boceto":
        b = entidad.boceto.boceto
        en_curvas = {i for c in b.curvas.values() for i in c.puntos()}
        return [entidad.plano.a_3d(pt.x, pt.y) for pid, pt in sorted(b.puntos.items()) if pid not in en_curvas]
    return [ent.como_punto(entidad)]


def _eje_pasante(herramienta, cuerpos):
    """Eje de coordenadas (0, 1 o 2) sobre el que la herramienta es un prisma recto que atraviesa el cuerpo de lado a
    lado (agujero «Todo», corte pasante: sus dos extremos quedan fuera del material, sobre su eje central), o None. Un
    escalón, un avellanado o una herramienta que termina dentro del cuerpo no son pasantes: se copian tal cual."""
    if not any(geo.se_tocan(c.forma, herramienta) for c in cuerpos):
        return None
    h = geo.caja_envolvente(herramienta)
    centro = [(h[0][i] + h[1][i]) / 2 for i in range(3)]
    for eje in range(3):
        extremos = []
        for valor, signo in ((h[0][eje], -1), (h[1][eje], 1)):
            p = list(centro)
            p[eje] = valor + signo * 1e-3
            extremos.append(tuple(p))
        if any(geo.punto_toca(c.forma, p, 1e-9) for c in cuerpos for p in extremos):
            continue
        otros = [i for i in range(3) if i != eje]          # una caja corrida un 10 % sobre cualquier eje deja el 90 %: la herramienta
        if any(h[0][i] < min(geo.caja_envolvente(c.forma)[0][i] for c in cuerpos) - 1e-6   # tiene que caber en el cuerpo a lo ancho
               or h[1][i] > max(geo.caja_envolvente(c.forma)[1][i] for c in cuerpos) + 1e-6 for i in otros):
            continue
        largo, v = h[1][eje] - h[0][eje], np.zeros(3)
        v[eje] = 0.1 * largo
        comun = geo.booleano(herramienta, _sc().aplicar(herramienta, _sc()._traslacion(v)), "intersecar")
        if geo.volumen(comun) > 0.9 * geo.volumen(herramienta) - 1e-6 * max(1.0, geo.volumen(herramienta)):
            return eje
    return None


def _prolongar_pasante(copia, eje, cuerpos, t):
    """La copia (con el gp_Trsf `t`) de un prisma pasante sobre el eje de coordenadas `eje`, prolongada a lo largo de ese eje
    ya girado por `t` hasta cubrir `cuerpos` (su copia pudo caer sobre una zona más gruesa: «Ajustar» recalcula el alcance
    de cada instancia). Une corrimientos de la misma copia que se pisan."""
    v = _sc().a_matriz(t)[:3, :3] @ np.eye(3)[eje]
    v = v / np.linalg.norm(v)

    def rango(caja):                      # intervalo de la proyección de una caja sobre v
        puntos = [(x, y, z) for x in (caja[0][0], caja[1][0]) for y in (caja[0][1], caja[1][1]) for z in (caja[0][2], caja[1][2])]
        k = [float(np.dot(p, v)) for p in puntos]
        return min(k), max(k)
    lo = min(rango(geo.caja_envolvente(c.forma))[0] for c in cuerpos)
    hi = max(rango(geo.caja_envolvente(c.forma))[1] for c in cuerpos)
    h0, h1 = rango(geo.caja_envolvente(copia))
    largo = h1 - h0
    faltan_abajo, faltan_arriba = max(0.0, h0 - lo), max(0.0, hi - h1)
    if faltan_abajo <= 1e-6 and faltan_arriba <= 1e-6:
        return copia
    piezas = [copia]
    for sentido, falta in ((-1, faltan_abajo), (1, faltan_arriba)):
        for k in range(1, int(math.ceil(falta / (0.9 * largo))) + 1):
            piezas.append(_sc().aplicar(copia, _sc()._traslacion(sentido * k * 0.9 * largo * v)))
    return _sc().unir_instancias(piezas)


def _cuerpos_objetivo(estado, objetivo):
    """Los cuerpos a los que se aplica una herramienta: los de `objetivo` o, si está vacío, los sólidos del documento."""
    lista = list(objetivo) if isinstance(objetivo, (list, tuple)) else [objetivo] if objetivo else []
    return [estado.cuerpo(o) for o in lista] or [c for c in estado.cuerpos.values() if getattr(c, "tipo", "solido") == "solido"]


def _con_partes(estado, pid, objetivo):
    """El `objetivo` elegido en el paso `pid` más las partes en que ese corte lo dividió: una copia del patrón puede caer
    en cualquiera de ellas."""
    lista = list(objetivo) if isinstance(objetivo, (list, tuple)) else [objetivo] if objetivo else []
    if not lista:
        return objetivo
    return lista + [c.id for c in estado.cuerpos.values() if c.op_id == pid and c.origen and c.origen[0] in lista]


def _patronear_caras(op, estado, ctx, copias, trsfs, operacion, objetivo):
    """Ids de los cuerpos a los que se les patronearon las caras («Optimizado»), o None si queda para la herramienta unida: el
    mismo resultado, más lento. Solo con un cuerpo tocado: varios piden una booleana por cuerpo igual, y un objetivo
    elegido que no se toca lleva su aviso."""
    herramienta = geo.compuesto(copias)
    cuerpos = _cuerpos_objetivo(estado, objetivo)
    tocados = [c for c in cuerpos if geo.se_tocan(c.forma, herramienta)]
    if len(tocados) != 1 or (objetivo and len(cuerpos) > 1):
        return None
    forma = _sc().patronear_caras(tocados[0].forma, copias, trsfs, operacion)
    if forma is None:
        return None
    anotado = tuple(objetivo) if isinstance(objetivo, list) else objetivo
    estado.herramientas[op.id] = estado.herramientas.get(op.id, ()) + ((herramienta, operacion, anotado, "solido"),)
    if operacion == "cortar":
        return poner_resultado(estado, ctx, op.id, tocados[0], forma)
    tocados[0].forma = forma
    return [tocados[0].id]


def repetir_pasos(op, estado, ctx, trsfs):
    """Patrón de operaciones (el de features de Fusion, con cálculo «Idéntico»): la herramienta que dejó cada paso
    de `op.p["pasos"]` (la extrusión que corta, el agujero…) se copia con cada gp_Trsf de `trsfs` (sin el original)
    y se aplica con la MISMA operación (cortar, unir o cuerpo nuevo) a los mismos cuerpos que el paso original.
    Con «identico» las extensiones no se recalculan por copia: un agujero «Todo» copiado a una zona más gruesa no la atraviesa.
    `calculo`: "identico" copia la herramienta tal cual; "optimizado" da el mismo resultado patroneando las caras de una
    copia (`solidos_crear.patronear_caras`, más rápido) y, donde no se puede, como "identico"; "ajustar" recalcula cada
    copia: un corte pasante (prisma que cruza el cuerpo de lado a lado) se prolonga hasta cubrir el cuerpo en su
    nueva zona, y las copias que ya no tocan al cuerpo se omiten. Devuelve los ids de los cuerpos afectados."""
    pasos = _ids_pasos(op.p)
    if not pasos:
        raise ErrorOperacion("⚠ Elegí los pasos del timeline a repetir.")
    if not trsfs:
        ctx.aviso("El patrón no tiene copias: no cambió nada.")
        return []
    sc, afectados = _sc(), []
    for pid in pasos:
        registros = estado.herramientas.get(pid)
        if not registros:
            raise ErrorOperacion(
                f"El paso «{pid}» no se puede repetir.")
        for forma, operacion, objetivo, tipo in registros:
            if operacion == "intersecar":
                raise ErrorOperacion(f"El paso «{pid}» interseca: no se repite.")
            objetivo = _con_partes(estado, pid, objetivo)
            copias = [sc.aplicar(forma, t) for t in trsfs]
            if op.p.get("calculo") == "optimizado" and operacion in ("cortar", "unir") and tipo == "solido":
                if (ids := _patronear_caras(op, estado, ctx, copias, trsfs, operacion, objetivo)) is not None:
                    afectados += ids
                    continue
            if op.p.get("calculo") == "ajustar" and operacion in ("cortar", "unir") and tipo == "solido":
                # Ajustar (Compute Type › Adjust): cada instancia se calcula por su cuenta; la que ya no toca al cuerpo
                # no hace nada, así que se omite en vez de dejar una herramienta suelta
                cuerpos = _cuerpos_objetivo(estado, objetivo)
                if operacion == "cortar" and cuerpos and (eje := _eje_pasante(forma, cuerpos)) is not None:
                    copias = [_prolongar_pasante(c, eje, cuerpos, t) for c, t in zip(copias, trsfs, strict=True)]   # el «Todo» llega al fondo
                tocan = [c for c in copias if any(geo.se_tocan(cu.forma, c) for cu in cuerpos)]
                if len(tocan) < len(copias):
                    ctx.aviso(f"Ajustar: {len(copias) - len(tocan)} copia(s) no tocan al cuerpo y se omitieron.")
                copias = tocan
                if not copias:
                    continue
            if operacion == "nuevo":              # cada copia, su propio cuerpo (aunque se toquen)
                for copia in copias:
                    afectados += aplicar_resultado(estado, ctx, op.id, copia, operacion, objetivo, tipo)
                continue
            herramienta = sc.unir_instancias(copias) if tipo == "solido" else geo.compuesto(copias)
            afectados += aplicar_resultado(estado, ctx, op.id, herramienta, operacion, objetivo, tipo)
    return afectados


def copiar_caras(op, estado, trsfs):
    """Patrón o simetría de CARAS (Object Type › Faces): cada cara de `op.p["caras"]`, transformada con cada gp_Trsf de
    `trsfs`, queda como un cuerpo de superficie nuevo (el cuerpo del que salen no cambia)."""
    caras = [e.forma for e in _resolver_todas(op.p.get("caras"), estado, ("cara",))]
    if not caras:
        raise ErrorOperacion("Elegí las caras.")
    for cara in caras:
        for t in trsfs:
            estado.nuevo_cuerpo(op.id, _sc().aplicar(cara, t), "superficie")


def copiar_construccion(op, estado, trsfs):
    """Patrón o simetría de GEOMETRÍA DE CONSTRUCCIÓN (Object Type › Construction Geometry): cada plano, eje o punto de
    `op.p["construccion"]`, transformado con cada gp_Trsf de `trsfs`, queda como una entidad de construcción nueva
    (`<paso>_k<n>`, nombre « (copia)»)."""
    entidades = _resolver_todas(op.p.get("construccion"), estado, ("plano", "eje", "punto"))
    if not entidades:
        raise ErrorOperacion("⚠ Elegí la geometría de construcción.")
    n, nombrar = 0, estado.nombres_de_copia()
    for ref, e in zip(op.p["construccion"], entidades, strict=True):
        for t in trsfs:
            n += 1
            m = _sc().a_matriz(t)
            r, v = m[:3, :3], m[:3, 3]
            nuevo = f"{op.id}_k{n}"
            if e.tipo == "plano":
                estado.planos[nuevo] = geo.Plano.desde_marco(r @ e.plano.origen + v, r @ e.plano.normal, r @ e.plano.u,
                                                              nombrar(e.plano.nombre or "Plano"))
            elif e.tipo == "eje":
                d = r @ np.asarray(e.eje[1], float)
                nombre = estado.ejes.get(ref["id"], (None, None, f"Eje {ref['id']}"))[2]
                estado.ejes[nuevo] = (r @ np.asarray(e.eje[0], float) + v, d / np.linalg.norm(d), nombrar(nombre))
            else:
                nombre = estado.puntos.get(ref["id"], (None, f"Punto {ref['id']}"))[1]
                estado.puntos[nuevo] = (r @ np.asarray(e.punto, float) + v, nombrar(nombre))


def copiar_componentes(op, estado, trsfs):
    """Patrón o simetría de COMPONENTES (Object Type › Components): cada componente de `op.p["componentes"]` (id o
    nombre) se copia con cada gp_Trsf de `trsfs` como un componente nuevo con copias de todos sus cuerpos. Solo
    componentes en su lugar de modelado (si una unión los movió, la copia no sabría dónde ir)."""
    from .ops_ensamblar import componente_por_ref, copiar_componente, familia
    ids = []
    for ref in op.p.get("componentes") or []:
        k = componente_por_ref(estado, ref)
        if k is None:
            raise ErrorOperacion(f"No encuentro el componente «{ref}».")
        ids.append(k)
    if not ids:
        raise ErrorOperacion("Elegí los componentes.")
    n = 0
    for k in ids:
        for m in sorted(familia(estado, k)):       # el subensamblaje entero tiene que estar donde se modeló
            if not np.allclose(np.asarray(estado.componentes[m].get("matriz", np.identity(4)), float), np.identity(4)):
                raise ErrorOperacion(f"⚠ «{estado.componentes[m].get('nombre') or m}» ya lo movió una unión.")
        for t in trsfs:
            n += 1
            copiar_componente(estado, k, f"{op.id}.k{n}", op.id, lambda c, t=t: _sc().aplicar(c.forma, t))


def copiar_objetos(op, estado, ctx, trsfs, sin_cuerpos):
    """Lo que repiten el Patrón y la Simetría según su «Tipo de objeto»; `trsfs` NO incluye el original."""
    objeto = op.p.get("objeto", "cuerpos")
    if objeto == "operaciones":
        if not _ids_pasos(op.p):
            raise ErrorOperacion("⚠ Elegí los pasos del timeline a repetir.")
        op._registrar_usados(repetir_pasos(op, estado, ctx, trsfs))
    elif objeto == "caras":
        copiar_caras(op, estado, trsfs)
    elif objeto == "componentes":
        copiar_componentes(op, estado, trsfs)
    elif objeto == "construccion":
        copiar_construccion(op, estado, trsfs)
    else:
        if not op.p["cuerpos"]:
            raise ErrorOperacion(sin_cuerpos)
        copiar_cuerpos(op, estado, trsfs, ctx)


def _coincide(a, b):
    """True si dos cuerpos ocupan el mismo lugar (la copia queda superpuesta)."""
    # shortcut: caja, volumen y centro son una heurística; comparar geometría si aparecen falsos positivos.
    return (np.allclose(geo.caja_envolvente(a), geo.caja_envolvente(b), rtol=0, atol=1e-6)
            and math.isclose(geo.volumen_exacto(a), geo.volumen_exacto(b), rel_tol=1e-6, abs_tol=1e-9)
            and np.allclose(geo.centro_directo(a), geo.centro_directo(b), rtol=0, atol=1e-6))


COPIAS_RIGIDAS = {}    # B-425: id(copia) → (ref. débil a la copia, ref. débil al original, gp_Trsf)


def copia_rigida(forma):
    """(original, gp_Trsf) si `forma` es la copia rígida que hizo un patrón de un original todavía vivo; si no, None.
    El visor mueve la malla del original en vez de teselar cada copia (5000 copias: ~20 s en el hilo de la ventana)."""
    e = COPIAS_RIGIDAS.get(id(forma))
    if e is not None and e[0]() is forma and e[1]() is not None:
        return e[1](), e[2]
    return None


def _anotar_copia(copia, original, t):
    if not t.IsNegative() and abs(t.ScaleFactor() - 1.0) <= 1e-9:
        k = id(copia)
        COPIAS_RIGIDAS[k] = (weakref.ref(copia, lambda _r, k=k: COPIAS_RIGIDAS.pop(k, None)), weakref.ref(original), t)


def copiar_cuerpos(op, estado, trsfs, ctx):
    """Copias de los cuerpos de `op.p["cuerpos"]` con cada gp_Trsf de `trsfs`: cuerpos nuevos (heredan aspecto,
    material y nombre, con « (copia)») o, con `combinar`, unidas al original. Con `ligeras` las copias son instancias
    (`solidos_crear.instanciar`: comparten la geometría del original); al combinar se unen de verdad."""
    copiar = _sc().instanciar if op.p.get("ligeras") and not op.p["combinar"] else _sc().aplicar
    nombrar, k = estado.nombres_de_copia(), None
    for cid in op.p["cuerpos"]:
        c = estado.cuerpo(cid)
        copias = [copiar(c.forma, t) for t in trsfs]
        # el centro transformado es gratis: la comparación entera solo si la copia no se corrió (5000 copias)
        if any(quieto and _coincide(c.forma, copia)
               for quieto, copia in zip(geo.centro_quieto(c.forma, trsfs), copias, strict=True)):
            ctx.aviso(f"Hay copias de «{c.nombre}» encimadas con el original: cambiá el eje, el ángulo o la cantidad.")
        if copiar is _sc().aplicar and not op.p["combinar"]:
            for copia, t in zip(copias, trsfs, strict=True):
                _anotar_copia(copia, c.forma, t)
        if op.p["combinar"]:
            c.forma = geo.unir_todos([c.forma] + copias)
        else:
            for forma, t in zip(copias, trsfs, strict=True):
                nuevo = estado.nuevo_cuerpo(op.id, forma, c.tipo, nombre=nombrar(c.nombre), k=k, **atributos_copia(c))
                anotar_movimiento(estado, estado.cuerpos[nuevo], _sc().a_matriz(t))
                k = int(nuevo.rsplit(".c", 1)[1]) + 1


def _medidas_de_patron(p):
    """Claves de `p` (un patrón o una transformación de la multitransformación) que una macro ofrece según su forma."""
    forma = p.get("forma_patron") or p.get("tipo")
    if forma == "circular":
        return [k for k in ("n", "angulo") if k in p]
    if forma in ("rectangular", "ruta"):
        dos = forma == "rectangular" and (p.get("dir2") or str(p.get("n2", 1)).strip() not in ("0", "1"))
        return [k for k in ("n1", "d1", *(("n2", "d2") if dos else ())) if k in p]
    return []


class OpPatron(_OpCrear):
    """Patrón rectangular, circular, en ruta o en puntos de Fusion [SLD-PATTERNS] (el «en puntos» es el Point Pattern
    de FreeCAD; el giro en ruta, su Twisted Path Array).
    `objeto` es el «Tipo de objeto» de Fusion: "cuerpos" (`cuerpos`: cada instancia es un cuerpo nuevo, o se une al
    original con «Combinar») u "operaciones" (`pasos`: ids de pasos anteriores —una extrusión que corta, un
    agujero…—; su herramienta se repite transformada y se aplica con la misma operación a los mismos cuerpos: ver
    `repetir_pasos`).
    `ligeras` (PL8, copias ligeras): las copias de cuerpos son instancias que comparten la geometría del original
    (no se duplica), cada una con su ubicación; con `combinar` no se usan.
    `distribucion` es el «Tipo de distancia» de Fusion: con "extension" (por defecto) d1/d2 son la distancia TOTAL
    entre la primera y la última instancia y, en el circular, `angulo` es el ángulo total; con "espaciado" son la
    separación (o el ángulo) entre instancias consecutivas.
    En ruta, `giro` hace girar cada copia alrededor de la ruta, progresivo hasta ese ángulo total en la última.
    `simetrico` es la simetría de la dirección 1 (y de la 2 si `simetrico2` es None, como en las recetas viejas); con
    `simetrico2` (True o False) la dirección 2 se elige aparte. `dir2_derivada` (True en lo que crea el diálogo): sin
    `dir2` y con n2 > 1 la dirección 2 es la perpendicular a la 1 (`entidades.direccion_perpendicular`), dentro del plano
    `plano_dir2` si se eligió uno (un plano o una cara plana); sin esa marca
    una n2 > 1 sin `dir2` se ignora, con un aviso. `suprimir`: identificadores estables de instancia: un par [i, j]
    en el rectangular (los pasos desde el original en cada dirección; un entero i es (i, 0)), el paso k en el circular
    y en ruta (k negativo = el otro lado con simetría) y el n.º de punto (1 = el primero) en puntos. Los que ya no
    caen en el patrón (menos cantidad, sin simetría…) se conservan y se avisa; nunca se reasignan a otra copia.
    En el circular, `distribucion` es "completo" (360° sin repetir el cierre), "parcial" (`angulo` es el total desde el
    original), "simetrico" (a los dos lados del original) o, como en las recetas viejas, "extension" (usa `simetrico`)
    y "espaciado" (`angulo` es el ángulo entre copias).
    `version_simetria`: 2 (PAT-1, lo medido en Fusion real): la cantidad simétrica de los patrones rectangular y circular
    es el total con el original; 1 (recetas viejas): n a cada lado y ±`angulo`.
    En puntos: `puntos` (puntos de boceto, vértices, puntos de construcción o un boceto entero = sus puntos sueltos)
    y `coordenadas` ([x, y, z], números o expresiones); cada copia lleva el punto de referencia (`referencia`, o
    `referencia_xyz` [x, y, z]; por defecto el origen) a uno de los puntos."""
    TIPO, ETIQUETA, ICONO = "patron", "Patrón", "⁂"
    PARAMS = {"forma_patron": "rectangular", "cuerpos": [], "dir1": None, "n1": 3, "d1": "30 mm", "dir2": None,
              "n2": 1, "d2": "30 mm", "distribucion": "extension", "simetrico": False, "eje": None, "n": 6,
              "angulo": "360 deg", "ruta": [], "orientacion": "identica", "inicio": "0", "suprimir": [],
              "combinar": False, "giro": "0 deg", "puntos": [], "coordenadas": [], "referencia": None,
              "referencia_xyz": [], "objeto": "cuerpos", "pasos": [], "ligeras": False, "caras": [],
              "componentes": [], "construccion": [], "calculo": "identico", "simetrico2": None, "dir2_derivada": False,
              "plano_dir2": None, "version_simetria": 2}
    EXPRESIONES = ("d1", "d2", "angulo", "inicio", "giro")
    OPCIONES = {"forma_patron": ("rectangular", "circular", "ruta", "puntos"),
                "distribucion": ("extension", "espaciado", "completo", "parcial", "simetrico"),
                "orientacion": ("identica", "direccion_ruta"), "objeto": OBJETOS_PATRON, "calculo": CALCULOS_PATRON}
    REFS = ("dir1", "dir2", "eje", "ruta", "puntos", "referencia", "caras", "construccion", "plano_dir2")
    migrar_receta = _migrador("version_simetria")

    def dependencias(self):
        return (super().dependencias() | _pasos_y_componentes(self.p)) - {self.id}

    def pasos_repetidos(self):
        """Pasos cuya herramienta repite (objeto = "operaciones"); [] con cuerpos."""
        try:
            return _ids_pasos(self.p) if self.p.get("objeto") == "operaciones" else []
        except ErrorOperacion:
            return []

    ROTULOS_MACRO = {"n1": "cantidad", "d1": "distancia", "n2": "cantidad en la 2.ª dirección",
                     "d2": "distancia en la 2.ª dirección", "n": "cantidad", "angulo": "ángulo"}

    def claves_macro(self):
        """La cantidad y la distancia (o el ángulo) de la forma elegida; las de las otras formas no se ofrecen."""
        return _medidas_de_patron(self.p)

    def expresiones(self):
        xyz = list(self.p.get("coordenadas") or []) + [self.p.get("referencia_xyz") or []]
        return super().expresiones() + [v for c in xyz if isinstance(c, (list, tuple)) for v in c if isinstance(v, str)]

    def puntos_patron(self, estado, ctx):
        """(puntos, referencia) del patrón en puntos, en 3D."""
        p = self.p
        coordenadas = p.get("coordenadas") or []
        if not isinstance(coordenadas, (list, tuple)):
            raise ParametroMalFormado(coordenadas, "tiene que ser una lista de [x, y, z]", "coordenadas")
        puntos = [q for e in _resolver_todas(p.get("puntos"), estado) for q in _puntos_de(e)]
        puntos += [_xyz(ctx, c, "Cada coordenada") for c in coordenadas]
        if not puntos:
            raise ErrorOperacion("Elegí los puntos del patrón.")
        if p.get("referencia"):
            ref = ent.como_punto(_resolver(p["referencia"], estado))
        elif p.get("referencia_xyz"):
            ref = _xyz(ctx, p["referencia_xyz"], "«referencia_xyz»")
        else:
            ref = np.zeros(3)
        return puntos, ref

    def aclaracion_distancias(self):
        """Frase que dice cómo se leen las distancias (o el ángulo) con la `distribucion` actual."""
        forma = self.p["forma_patron"]
        campo = {"circular": "angulo", "ruta": "d1"}.get(forma, "d1/d2")
        if self.p["distribucion"] == "espaciado":
            return f"{campo} es la separación entre instancias consecutivas (distribucion = \"espaciado\")."
        return (f"{campo} es la distancia TOTAL entre la primera y la última instancia (distribucion = \"extension\", "
                "como «Extensión»); para dar la separación entre instancias usá distribucion = \"espaciado\".")

    def _suprimidos(self):
        """Identificadores de instancia que pide suprimir `suprimir` (pares (i, j) en el rectangular, enteros en el resto)."""
        crudo = self.p.get("suprimir") or []
        if not isinstance(crudo, (list, tuple)):
            raise ErrorOperacion(f"⚠ «suprimir» debe ser lista: llegó {ent.describir_valor(crudo)}.")
        try:
            if self.p["forma_patron"] == "rectangular":
                return [_sc()._id_rectangular(i) for i in crudo]
            if any(isinstance(i, bool) or int(i) != i for i in crudo):
                raise ValueError
            return [int(i) for i in crudo]
        except (TypeError, ValueError, geo.ErrorGeometria):
            raise ErrorOperacion(f"⚠ «suprimir»: enteros o [i, j]: llegó {ent.describir_valor(crudo)}.") from None

    def _direcciones(self, estado, ctx):
        """(dirección 1, dirección 2 o None) del rectangular: la 2 elegida, la derivada perpendicular o ninguna."""
        p = self.p
        d1 = ent.direccion(_resolver(p["dir1"], estado))
        if p["dir2"]:
            return d1, ent.direccion(_resolver(p["dir2"], estado))
        n2 = self.entero("n2", minimo=0)                  # sin dirección 2, un 0 no cuenta (como siempre)
        if n2 > 1:
            if p.get("dir2_derivada"):
                plano = ent.como_plano(_resolver(p["plano_dir2"], estado)) if p.get("plano_dir2") else None
                return d1, ent.direccion_perpendicular(_resolver(p["dir1"], estado), plano)
            ctx.aviso(f"{self._prefijo}Cantidad 2 = {n2} no hace nada: falta la dirección 2.")
        return d1, None

    def instancias(self, estado, ctx):
        """Todas las instancias del patrón con su identificador estable: [(id, gp_Trsf o None, estado)] con estado "ok",
        "suprimida", "fuera" (más allá del extremo de una ruta abierta) o "repetida" (cae sobre otra); la primera, el
        original, siempre es "ok". Es la única fuente de las posiciones: el cálculo, la vista previa y las casillas de
        supresión la usan."""
        p, sc = self.p, _sc()
        sup = self._suprimidos()
        forma = p["forma_patron"]
        total = _version_de(p, "version_simetria") == 2
        if forma != "circular" and p["distribucion"] not in ("extension", "espaciado"):
            raise ErrorOperacion(f"⚠ «{p['distribucion']}» solo vale en el patrón circular.")
        if forma == "rectangular":
            if not p["dir1"]:
                raise ErrorOperacion("Elegí la dirección 1.")
            d1, d2 = self._direcciones(estado, ctx)
            sim1 = bool(p["simetrico"])
            sim2 = sim1 if p.get("simetrico2") is None else bool(p["simetrico2"])
            return [(i, t, "suprimida" if s_ else "ok") for i, t, s_ in sc.instancias_rectangulares(
                d1, self.entero("n1"), ctx.evaluar(p["d1"]), d2, self.entero("n2") if d2 is not None else 1,
                ctx.evaluar(p["d2"]), distribucion=p["distribucion"], simetrico1=sim1, simetrico2=sim2, suprimir=sup,
                total=total)]
        if forma == "circular":
            if not p["eje"]:
                raise ErrorOperacion("Elegí el eje.")
            punto, eje = ent.como_eje(_resolver(p["eje"], estado))
            modo, simetrico, angulo = p["distribucion"], bool(p["simetrico"]), None
            if modo == "completo":
                angulo, simetrico, modo = 360.0, False, "completa"
            elif modo in ("parcial", "simetrico"):
                simetrico, modo = modo == "simetrico", "completa"
            else:
                modo = "completa" if modo == "extension" else "espaciado"
            if angulo is None:
                angulo = ctx.evaluar(p["angulo"], ANGULO)
            return [(k, t, "suprimida" if s_ else "ok") for k, t, s_ in sc.instancias_circulares(
                punto, eje, self.entero("n"), angulo_total=angulo, distribucion=modo, simetrico=simetrico, suprimir=sup,
                total=total)]
        if forma == "puntos":
            puntos, ref = self.puntos_patron(estado, ctx)
            return sc.instancias_en_puntos(puntos, ref, suprimir=sup)
        _, ruta = _aristas(p["ruta"], estado, "la ruta")
        inicio = ctx.evaluar(p["inicio"], "escalar")
        if not -1e-9 <= inicio <= 1 + 1e-9:
            raise ErrorOperacion("⚠ Inicio fuera de la ruta: de 0 a 1 (100 %).")
        return sc.instancias_en_ruta(ruta, self.entero("n1", minimo=None), ctx.evaluar(p["d1"]), orientacion=p["orientacion"],
                                     inicio=inicio, distribucion=p["distribucion"],
                                     simetrico=p["simetrico"], suprimir=sup, giro=ctx.evaluar(p.get("giro") or "0", ANGULO))

    _prefijo = ""

    def avisos_instancias(self, instancias):
        """Textos sobre lo que el patrón NO hace como se pidió: exclusiones que ya no caen en el patrón, instancias más allá
        del extremo de la ruta o repetidas. Los pedidos se conservan; nada se reasigna a otra copia."""
        conocidos = {i for i, _, _ in instancias}
        avisos = []
        perdidas = [i for i in self._suprimidos() if i not in conocidos]
        if perdidas:
            lista = ", ".join(str(list(i)) if isinstance(i, tuple) else str(i) for i in perdidas)
            avisos.append(f"{len(perdidas)} copia(s) a suprimir ({lista}) ya no existen en el patrón: se conservan pero no "
                          "se aplican; si volvés a la cantidad o la simetría de antes, vuelven a valer.")
        fuera = sum(e == "fuera" for _, _, e in instancias)
        if fuera:
            creadas = sum(e == "ok" for _, _, e in instancias)
            avisos.append(f"La ruta no alcanza: {fuera} instancia(s) caerían pasado su extremo y no se crean ({creadas} en "
                          f"total, el original incluido). Bajá la distancia o la cantidad, o corré el punto de inicio.")
        repetidas = sum(e == "repetida" for _, _, e in instancias)
        if repetidas:
            avisos.append(f"{repetidas} instancia(s) caerían sobre otra y no se repiten.")
        return [self._prefijo + a for a in avisos]

    def transformaciones(self, estado, ctx):
        """gp_Trsf de las instancias que se crean (la primera, la identidad = el original); avisa lo que no se aplica."""
        instancias = self.instancias(estado, ctx)
        for a in self.avisos_instancias(instancias):
            ctx.aviso(a)
        return [t for _, t, e in instancias if e == "ok"]

    def ejecutar(self, estado, ctx):
        _ejecutar_patron(self, estado, ctx, "Elegí los cuerpos del patrón.")


def _ejecutar_patron(op, estado, ctx, sin_cuerpos):
    """`ejecutar` común del Patrón y la Multitransformación: repite pasos, caras o componentes, o copia cuerpos."""
    trsfs = op.transformaciones(estado, ctx)[1:]                        # la primera es el original
    if not trsfs and op.p.get("objeto", "cuerpos") != "operaciones":
        ctx.aviso("El patrón no crea copias (solo queda el original): revisá las cantidades y las copias suprimidas.")
    copiar_objetos(op, estado, ctx, trsfs, sin_cuerpos)


TIPOS_TRANSFORMACION = ("rectangular", "circular", "ruta", "puntos", "simetria", "escala")


class OpMultitransformar(_OpCrear):
    """Multitransformación (PartDesign › MultiTransform de FreeCAD; en Fusion se encadenan patrones y simetrías):
    una lista de transformaciones apilables en un solo paso. Cada una se aplica a TODAS las instancias que dejaron
    las anteriores: patrón rectangular de 3 + simetría = 6 instancias.

    `transformaciones`: lista de dicts con "tipo" ("rectangular", "circular", "ruta", "puntos", "simetria" o
    "escala") y los campos de ese tipo con las mismas claves que el Patrón (dir1, n1, d1, dir2, n2, d2, distribucion,
    simetrico, eje, n, angulo, ruta, orientacion, inicio, giro, puntos, coordenadas, referencia, referencia_xyz,
    suprimir) o, en la simetría, "plano". La escala (Scaled de FreeCAD, F18) lleva "factor" (expresión sin unidad)
    y "n" (cantidad de instancias con el original, ≥ 2): la copia k queda escalada factor^k respecto del origen de
    coordenadas. `objeto`, `cuerpos`, `pasos` y `combinar`, como en el Patrón."""
    TIPO, ETIQUETA, ICONO = "multitransformar", "Multitransformación", "✣"
    PARAMS = {"objeto": "cuerpos", "cuerpos": [], "pasos": [], "transformaciones": [], "combinar": False,
              "ligeras": False, "caras": [], "componentes": [], "construccion": [], "calculo": "identico",
              "version_simetria": 2}
    OPCIONES = {"objeto": OBJETOS_PATRON, "calculo": CALCULOS_PATRON}
    REFS = ("caras", "construccion")
    migrar_receta = _migrador("version_simetria")

    def _lista(self):
        lista = self.p.get("transformaciones") or []
        if not isinstance(lista, (list, tuple)) or not all(isinstance(t, dict) for t in lista):
            raise ParametroMalFormado(lista, 'se esperaba una lista de dicts como {"tipo": "rectangular", …}',
                                      "transformaciones")
        return list(lista)

    def _patron(self, t, i=0):
        op = OpPatron(self.id, forma_patron=t.get("tipo"), version_simetria=self.p["version_simetria"],
                      **{k: v for k, v in t.items() if k != "tipo"})
        op._prefijo = f"Transformación {i}: " if i else ""
        return op

    def dependencias(self):
        deps = super().dependencias()
        try:
            lista, pasos = self._lista(), _pasos_y_componentes(self.p)
        except ErrorOperacion:
            return deps
        for t in lista:
            deps |= ent.dependencias_de(*(t.get(k) for k in OpPatron.REFS + ("plano",)))
        return (deps | pasos) - {self.id}

    pasos_repetidos = OpPatron.pasos_repetidos

    def claves_macro(self):
        """Las medidas de cada transformación, como «transformaciones.0.n1»; la escala ofrece su factor y su cantidad."""
        try:
            lista = self._lista()
        except ErrorOperacion:
            return []
        return [f"transformaciones.{i}.{k}" for i, t in enumerate(lista)
                for k in (("factor", "n") if t.get("tipo") == "escala" else _medidas_de_patron(t)) if k in t]

    def rotulo_macro(self, clave):
        _, i, k = clave.split(".")
        return f"transformación {int(i) + 1}: {OpPatron.ROTULOS_MACRO.get(k, k)}"

    def expresiones(self):
        try:
            lista = self._lista()
        except ErrorOperacion:
            return []
        salida = [t["factor"] for t in lista if t.get("tipo") == "escala" and isinstance(t.get("factor"), str)]
        return salida + [e for t in lista if t.get("tipo") in TIPOS_TRANSFORMACION and t.get("tipo") not in ("simetria", "escala")
                         for e in self._patron(t).expresiones()]

    def transformaciones(self, estado, ctx):
        """Lista compuesta de gp_Trsf (la primera, la identidad = el original)."""
        lista = self._lista()
        if not lista:
            raise ErrorOperacion("⚠ Agregá al menos una transformación.")
        from ..nucleo.consultas import transformacion_identidad
        sc, listas = _sc(), []
        for i, t in enumerate(lista, start=1):
            tipo = t.get("tipo")
            if tipo not in TIPOS_TRANSFORMACION:
                raise ErrorOperacion(f"⚠ Transformación {i}: «tipo» mal: {ent.describir_valor(tipo)}.")
            try:
                if tipo == "simetria":
                    if not t.get("plano"):
                        raise ErrorOperacion("elegí el plano de simetría.")
                    plano = ent.como_plano(_resolver(t["plano"], estado))
                    listas.append([transformacion_identidad(), sc.transformacion_simetria(plano)])
                    continue
                if tipo == "escala":
                    listas.append(self._escalas(t, ctx, transformacion_identidad()))
                    continue
                patron = self._patron(t, i)
                patron.revisar_parametros()
                patron.validar_opciones()
                listas.append(patron.transformaciones(estado, ctx))
            except ParametroMalFormado:
                raise
            except (ErrorOperacion, ErrorExpresion, ent.ErrorReferencia, geo.ErrorGeometria) as e:
                raise ErrorOperacion(f"Transformación {i} ({tipo}): {e}") from e
        return sc.componer_transformaciones(listas)

    @staticmethod
    def _escalas(t, ctx, identidad):
        """[identidad, escala factor, escala factor², …] de una transformación de escala (n instancias con el original)."""
        n = t.get("n", 2)
        if isinstance(n, str) and n.strip().isdigit():       # un campo de macro llega como texto
            n = int(n)
        if isinstance(n, bool) or not isinstance(n, (int, float)) or int(n) != n or n < 2:
            raise ErrorOperacion("⚠ «n» tiene que ser un entero de al menos 2.")
        _sc()._exigir_instancias(int(n))
        factor = ctx.evaluar(str(t.get("factor", "2")), ESCALAR)
        if not factor > 0:
            raise ErrorOperacion("⚠ «factor» tiene que ser mayor que 0.")
        if abs(factor - 1) < 1e-9:
            raise ErrorOperacion("⚠ «factor» no puede ser 1: copias encimadas.")
        escalas = [factor ** k if k * abs(math.log(factor)) < 14 else None for k in range(1, int(n))]
        if None in escalas:                                    # la última copia sale de 1e-6…1e6 (el kernel no la calcula)
            raise ErrorOperacion(f"⚠ factor {factor:g}: escala fuera de 1e-6 a 1e6.")
        return [identidad] + [_sc().transformacion_escala(s) for s in escalas]

    def ejecutar(self, estado, ctx):
        _ejecutar_patron(self, estado, ctx, "Elegí los cuerpos de la multitransformación.")


class OpSimetria(_OpCrear):
    """Simetría de Fusion [GUID-77CE43FF]: copia reflejada en un plano de cuerpos (nuevos o unidos), de caras (queda una
    superficie por cara), de componentes (copias reflejadas) o de operaciones del timeline (`pasos`: su herramienta se
    refleja y se aplica con la misma operación). `objeto` elige cuál."""
    TIPO, ETIQUETA, ICONO = "simetria", "Simetría", "⇋"
    PARAMS = {"cuerpos": [], "plano": None, "combinar": False, "objeto": "cuerpos", "caras": [], "componentes": [],
              "pasos": [], "construccion": [], "calculo": "identico"}
    OPCIONES = {"objeto": OBJETOS_PATRON, "calculo": CALCULOS_PATRON}
    REFS = ("plano", "caras", "construccion")

    pasos_repetidos = OpPatron.pasos_repetidos      # al abrir, esos pasos se calculan: la herramienta no se guarda

    def dependencias(self):
        return (super().dependencias() | _pasos_y_componentes(self.p)) - {self.id}

    def ejecutar(self, estado, ctx):
        if not self.p["plano"]:
            raise ErrorOperacion("Elegí el plano de simetría.")
        plano = ent.como_plano(_resolver(self.p["plano"], estado))
        if self.p.get("objeto", "cuerpos") != "cuerpos":
            copiar_objetos(self, estado, ctx, [_sc().transformacion_simetria(plano)], "Elegí los cuerpos.")
            return
        if not self.p["cuerpos"]:
            raise ErrorOperacion("Elegí los cuerpos y el plano de simetría.")
        for cid in self.p["cuerpos"]:
            c = estado.cuerpo(cid)
            reflejo = _sc().simetria(c.forma, plano)
            if self.p["combinar"]:
                c.forma = geo.booleano(c.forma, reflejo, "unir")
            else:
                if _coincide(c.forma, reflejo):
                    ctx.aviso(f"La copia de «{c.nombre}» coincide con el cuerpo original: queda superpuesta. "
                              "Elegí otro plano de simetría o activá «Unir al original».")
                cid = estado.nuevo_cuerpo(self.id, reflejo, c.tipo, nombre=estado.nombre_de_copia(c.nombre), **atributos_copia(c))
                anotar_movimiento(estado, estado.cuerpos[cid], _sc().a_matriz(_sc().transformacion_simetria(plano)))


class OpPatronGeometrico(_OpCrear):
    """Patrón geométrico de Fusion [Plastic > Create > Geometric Pattern]: esferas, cilindros, cajas u objetos a medida
    repartidos sobre las caras planas `caras` con un gradiente de tamaño (`nucleo/patron_geometrico.py` explica cada
    opción). `operacion`: unir, cortar, intersecar o cuerpo nuevo."""
    TIPO, ETIQUETA, ICONO = "patron_geometrico", "Patrón geométrico", "⁘"
    PARAMS = {"caras": [], "objeto": "esfera", "personalizado": None, "tamano1": "2 mm", "tamano2": "4 mm",
              "dispersion": "1", "distribucion": "rectangular", "separacion": "incremento", "distancia": "6 mm",
              "cantidad_u": 5, "cantidad_v": 5, "distancia_radial": "6 mm", "rayos": 8, "orientacion": "cara",
              "alineacion_u": "centro", "desfase_u": "0 mm", "alineacion_v": "medio", "desfase_v": "0 mm",
              "limpiar_perimetro": True, "desfase_perimetro": "0 mm", "operacion": "cortar", "objetivos": []}
    EXPRESIONES = ("tamano1", "tamano2", "dispersion", "distancia", "distancia_radial", "desfase_u", "desfase_v",
                   "desfase_perimetro")
    OPCIONES = {"objeto": ("esfera", "cilindro", "caja", "personalizado"), "operacion": OPERACIONES_CUERPO,
                "distribucion": ("rectangular", "triangular", "hexagonal", "circular", "radial"),
                "separacion": ("incremento", "extension"), "orientacion": ("paralela", "cara"),
                "alineacion_u": ("izquierda", "centro", "derecha"), "alineacion_v": ("abajo", "medio", "arriba")}
    REFS = ("caras", "personalizado")

    def ejecutar(self, estado, ctx):
        p = self.p
        if not p["caras"]:
            raise ErrorOperacion("Elegí las caras planas donde va el patrón.")
        L = lambda k: ctx.evaluar(p[k])  # noqa: E731
        custom = None
        if p["objeto"] == "personalizado":
            if not p["personalizado"]:
                raise ErrorOperacion("⚠ Elegí el cuerpo que se repite.")
            custom = _resolver(p["personalizado"], estado).forma
        formas = []
        for e in _resolver_todas(p["caras"], estado):
            try:
                formas.append(_pg().patron_geometrico(
                    e.forma, p["objeto"], L("tamano1"), L("tamano2"), dispersion=ctx.evaluar(p["dispersion"], "escalar"),
                    distribucion=p["distribucion"], sobre_la_cara=p["operacion"] in ("unir", "nuevo"), personalizado=custom,
                    separacion=p["separacion"], distancia=L("distancia"), cantidad_u=int(p["cantidad_u"]),
                    cantidad_v=int(p["cantidad_v"]), distancia_radial=L("distancia_radial"), rayos=int(p["rayos"]),
                    orientacion=p["orientacion"], alineacion_u=p["alineacion_u"], desfase_u=L("desfase_u"),
                    alineacion_v=p["alineacion_v"], desfase_v=L("desfase_v"),
                    limpiar_perimetro=bool(p["limpiar_perimetro"]), desfase_perimetro=L("desfase_perimetro")))
            except geo.ErrorGeometria as err:
                raise ErrorOperacion(str(err)) from err
        # B-167: las copias que se pisan (o las de dos caras cercanas) se funden en una sola herramienta; como compuesto
        # eran cientos de autointersecciones, una booleana de minutos y un resultado «imposible»
        copias = [sol for f in formas for sol in geo.solidos(f)]
        herramienta = geo.unir_todos(copias)
        if not _sc().agujero_sin_pellizco(copias, [herramienta]):   # B-521: cilindros que se tocan justo (aristas de 3+ caras)
            raise ErrorOperacion("Dos copias se tocan justo: espesor cero.")
        self._aplicar(estado, ctx, herramienta)


class OpReticulaVolumetrica(Operacion):
    """Retícula volumétrica de Fusion [Solid > Modify > Volumetric Lattice]: llena el sólido `cuerpo` con una estructura
    interna por celdas (`nucleo/reticula.py` explica las formas); también una malla cerrada. El cuerpo queda reemplazado
    por la retícula (sólido para las barras; cuerpo de malla para las superficies mínimas). `tamano` es la celda;
    `tamano_y` y `tamano_z` (vacíos = el mismo) la hacen no uniforme. `barras`: celda a medida, [x1,y1,z1,x2,y2,z2] en
    fracciones de la celda. `solidez` es el porcentaje de material (1 a 99); con `solidez_final` y `ruta` (una arista o
    curva, o puntos) va en gradiente por la ruta. `desfase`/`mezcla` > 0 arman la zona de desfase alrededor de `zonas`
    (vacío = todas las caras del cuerpo), con `solidez_desfase` (0 a 100). `mover_*` y `girar_*` mueven y giran las
    celdas."""
    TIPO, ETIQUETA, ICONO = "reticula_volumetrica", "Retícula volumétrica", "▦"
    PARAMS = {"cuerpo": "", "forma_celda": "gyroid", "tamano": "5 mm", "tamano_y": "", "tamano_z": "", "solidez": "30",
              "resolucion": 8, "barras": [], "solidez_final": "", "ruta": [], "zonas": [], "desfase": "0 mm",
              "solidez_desfase": "100", "mezcla": "0 mm", "mover_x": "0 mm", "mover_y": "0 mm", "mover_z": "0 mm",
              "girar_x": "0 deg", "girar_y": "0 deg", "girar_z": "0 deg"}
    EXPRESIONES = ("tamano", "tamano_y", "tamano_z", "solidez", "solidez_final", "desfase", "solidez_desfase", "mezcla",
                   "mover_x", "mover_y", "mover_z", "girar_x", "girar_y", "girar_z")
    OPCIONES = {"forma_celda": ("cross", "x_cell", "x_cell_25d", "custom", "gyroid", "schwarz_p", "schwarz_d")}

    def dependencias(self):
        p = self.p
        return (_deps_objetivo(p.get("cuerpo")) | ent.dependencias_de(p.get("ruta"), p.get("zonas"))) - {self.id}

    def _puntos(self, refs, estado, paso):
        """Polilínea/nube de puntos de las referencias: un punto o vértice da su punto; una arista o curva, su
        polilínea; una cara o cuerpo, puntos sobre su superficie."""
        from ..nucleo import reticula
        salida = []
        for e in _resolver_todas(refs, estado):
            if e.punto is not None:
                salida.append(np.reshape(e.punto, (1, 3)))
            elif e.forma is not None and e.tipo in ("cara", "cuerpo"):
                salida.append(reticula.muestrear(e.forma, paso))
            elif e.forma is not None:
                salida.extend(p for p in geo.polilineas_aristas(e.forma, paso / 4) if len(p))
            else:
                raise ErrorOperacion("⚠ Ruta y zonas: puntos, curvas, caras…")
        return np.concatenate(salida).astype(float) if salida else np.zeros((0, 3))

    def ejecutar(self, estado, ctx):
        from ..nucleo import reticula
        from .parametros import ESCALAR, LONGITUD
        p = self.p
        if not p["cuerpo"]:
            raise ErrorOperacion("⚠ Elegí el sólido o la malla que se llena.")
        c = estado.cuerpo(p["cuerpo"])
        if getattr(c, "tipo", "solido") not in ("solido", "malla"):
            raise ErrorOperacion("⚠ Retícula: solo sólido o malla cerrada.")

        def opcional(clave, tipo=LONGITUD):
            texto = str(p.get(clave) or "").strip()
            return ctx.evaluar(texto, tipo) if texto else None
        s = ctx.evaluar(p["tamano"])
        tam = (s, *(s if (v := opcional(k)) is None else v for k in ("tamano_y", "tamano_z")))
        solidez = ctx.evaluar(p["solidez"], ESCALAR) / 100.0
        final = opcional("solidez_final", ESCALAR)
        desfase, mezcla = opcional("desfase") or 0.0, opcional("mezcla") or 0.0
        en_zona = (100.0 if opcional("solidez_desfase", ESCALAR) is None else opcional("solidez_desfase", ESCALAR)) / 100
        if min(tam) <= 0 or not 0.01 <= solidez <= 0.99 or (final is not None and not 1 <= final <= 99):
            raise ErrorOperacion("⚠ Tamaño de celda > 0; solidez de 1 a 99 %.")
        if desfase < 0 or mezcla < 0 or not 0 <= en_zona <= 1:
            raise ErrorOperacion("⚠ Desfase y mezcla ≥ 0 y solidez de 0 a 100.")
        paso = min(tam) / 8
        ruta = self._puntos(p.get("ruta") or [], estado, paso) if final is not None else None
        zona = None
        if desfase > 0 or mezcla > 0:
            zona = self._puntos(p["zonas"], estado, paso) if p.get("zonas") else reticula.muestrear(c.forma, paso)
        try:
            rejilla = reticula.Rejilla(reticula.caja(c.forma)[0], tam, [opcional(f"mover_{e}") or 0.0 for e in "xyz"],
                                       [opcional(f"girar_{e}", ANGULO) or 0.0 for e in "xyz"])
            solidez_en = reticula.campo_solidez(solidez, None if final is None else final / 100, ruta, zona, desfase,
                                                en_zona, mezcla)
            if p["forma_celda"] in reticula.FORMAS_BARRAS:
                c.forma = reticula.reticula_barras(c.forma, p["forma_celda"], solidez_en, rejilla, p.get("barras"))
                c.tipo = "solido"
            else:
                c.forma = reticula.reticula_malla(c.forma, p["forma_celda"], solidez_en, rejilla, int(p["resolucion"]))
                c.tipo = "malla"
        except geo.ErrorGeometria as err:
            raise ErrorOperacion(str(err)) from err


class OpRellenoContorno(_OpCrear):
    """Relleno de contorno de Fusion [GUID-575E005F]: las herramientas (cuerpos, caras, planos) forman celdas
    cerradas y las elegidas pasan a ser sólido.

    `herramientas`: lista de referencias: cuerpo {"tipo": "cuerpo", "cuerpo": "op1.c1"}, plano {"tipo": "plano",
    "id": "XY"} (o el id de un plano de construcción) o cara {"tipo": "cara", "cuerpo": …, "firma": …} (copiada de
    find_faces). `celdas`: índices de las regiones cerradas, ordenadas por centroide (x, y, z); [] = la celda 0.
    `operacion`: nuevo/unir/cortar/intersecar; `objetivos`: ids de los cuerpos a unir, cortar o intersecar.
    `eliminar_herramientas` (Remove Tools) quita los cuerpos usados como herramienta."""
    TIPO, ETIQUETA, ICONO = "relleno_contorno", "Relleno de contorno", "▩"
    PARAMS = {"herramientas": [], "celdas": [], "operacion": "nuevo", "objetivos": [], "eliminar_herramientas": False}
    OPCIONES = {"operacion": OPERACIONES_CUERPO}
    REFS = ("herramientas",)

    def formas_herramienta(self, estado):
        formas = []
        for e in _resolver_todas(self.p["herramientas"], estado):
            formas.append(e.plano if e.tipo == "plano" else e.forma)
        if len(formas) < 1:
            raise ErrorOperacion("⚠ Elegí herramientas que cierran el volumen.")
        return formas

    def ejecutar(self, estado, ctx):
        celdas = self.p["celdas"] or [0]
        forma = _sc().relleno_contorno(self.formas_herramienta(estado), [int(i) for i in celdas])
        self._aplicar(estado, ctx, forma)
        if self.p.get("eliminar_herramientas"):
            for r in self.p["herramientas"]:
                if r.get("tipo") == "cuerpo":
                    estado.cuerpos.pop(r["cuerpo"], None)


class OpSolidoEnvolvente(_OpCrear):
    """Sólido envolvente de Fusion [SLD-CREATE-BOUNDING-SOLID]: caja, cilindro o tubo que contiene los cuerpos.

    `orientacion` (Coordinate System de Fusion): "modelo" (ejes del modelo; `eje` fija el del cilindro),
    "automatica" (la menor), "z_x" / "z_y" / "x_y" (dos ejes en `eje_a` y `eje_b`, el primero manda) o "scu"
    (un sistema de coordenadas de usuario en `scu`). `componente` deja el sólido en un componente nuevo (como
    Fusion) y `grupo_rigido` lo liga a los componentes de los cuerpos envueltos. `origen` (Origin Mode) es dónde queda
    el origen del componente: "modelo" (el del documento), "centro" del sólido o su "esquina" mínima; la geometría no
    cambia y el origen acompaña al componente cuando se mueve (get_assembly › origin).

    Con `reemplazar`, el paso hace lo que «Reemplazar con primitivas» de Fusion › Simplificar: crea la primitiva
    y quita los cuerpos envueltos (uno de cada componente envuelto), todo en un solo paso."""
    TIPO, ETIQUETA, ICONO = "solido_envolvente", "Sólido envolvente", "⬚"
    PARAMS = {"cuerpos": [], "tipo": "caja", "margen": "0 mm", "eje": "z", "operacion": "nuevo", "objetivos": [],
              "orientacion": "modelo", "eje_a": None, "eje_b": None, "scu": None, "espesor_tubo": "",
              "componente": False, "grupo_rigido": False, "origen": "modelo", "reemplazar": False}
    EXPRESIONES = ("margen", "espesor_tubo")        # espesor_tubo "" = la décima parte del radio
    OPCIONES = {"tipo": ("caja", "cilindro", "tubo", "esfera"), "operacion": OPERACIONES_CUERPO,
                "orientacion": ("modelo", "automatica", "z_x", "z_y", "x_y", "scu"),    # eje: "x", "y", "z" o un vector
                "origen": ("modelo", "centro", "esquina")}
    REFS = ("eje_a", "eje_b")

    def dependencias(self):
        extra = {self.p["scu"]} if self.p.get("scu") else set()
        return super().dependencias() | extra

    def _marco(self, estado):
        o = self.p["orientacion"]
        if o == "modelo":
            return None
        if o == "automatica":
            return "automatica"
        sc = _sc()
        if o == "scu":
            sid = self.p["scu"]
            if f"{sid}_x" not in estado.ejes:
                raise ErrorOperacion("⚠ Elegí el sistema de coordenadas de usuario.")
            return sc.marco_ortonormal(z=estado.ejes[f"{sid}_z"][1], x=estado.ejes[f"{sid}_x"][1])

        def direccion(clave):
            if not self.p[clave]:
                raise ErrorOperacion("⚠ La orientación pide ejes eje_a y eje_b.")
            return np.asarray(ent.como_eje(_resolver(self.p[clave], estado))[1], float)
        a, b = direccion("eje_a"), direccion("eje_b")
        n1, n2 = o.split("_")
        return sc.marco_ortonormal(**{n1: a, n2: b})

    def _reemplazar(self, estado, ctx):
        """Como Fusion: una primitiva por componente envuelto, en ese componente; los cuerpos sin componente quedan
        todos en una sola. Después se van los cuerpos originales."""
        grupos = {}
        for cid in self.p["cuerpos"]:
            grupos.setdefault(estado.cuerpo(cid).componente or "", []).append(estado.cuerpo(cid).forma)
        espesor = self.p["espesor_tubo"]
        for comp, formas in grupos.items():
            forma = _sc().solido_envolvente(formas, tipo=self.p["tipo"], margen=ctx.evaluar(self.p["margen"]),
                                            eje=self.p["eje"], marco=self._marco(estado),
                                            espesor_tubo=ctx.evaluar(espesor) if str(espesor).strip() else None)
            creados = aplicar_resultado(estado, ctx, self.id, forma, "nuevo", "")
            self._registrar_usados(creados)
            for cid in creados:
                estado.cuerpo(cid).componente = comp
        for cid in self.p["cuerpos"]:              # como OpQuitar: el id real, no la referencia guardada
            del estado.cuerpos[estado.cuerpo(cid).id]

    def ejecutar(self, estado, ctx):
        if not self.p["cuerpos"]:
            raise ErrorOperacion("Elegí los cuerpos.")
        if self.p.get("reemplazar") and self.p["operacion"] == "nuevo" and self.p["tipo"] == "tubo":
            raise ErrorOperacion("⚠ Reemplazar con primitivas: no hace tubo.")
        if self.p.get("reemplazar") and self.p["operacion"] == "nuevo":
            self._reemplazar(estado, ctx)
            return
        formas = [estado.cuerpo(c).forma for c in self.p["cuerpos"]]
        espesor = self.p["espesor_tubo"]
        forma = _sc().solido_envolvente(formas, tipo=self.p["tipo"], margen=ctx.evaluar(self.p["margen"]),
                                        eje=self.p["eje"], marco=self._marco(estado),
                                        espesor_tubo=ctx.evaluar(espesor) if str(espesor).strip() else None)
        creados = aplicar_resultado(estado, ctx, self.id, forma, self.p["operacion"], self.p.get("objetivos") or "")
        self._registrar_usados(creados)
        if self.p["operacion"] != "nuevo" or not (self.p["componente"] or self.p["grupo_rigido"]):
            if self.p.get("origen", "modelo") != "modelo":
                ctx.aviso("El origen solo vale con «En un componente nuevo»: no se cambió.")
            return
        envueltos = {estado.cuerpo(c).componente for c in self.p["cuerpos"]} - {"", None}
        en_componente_nuevo(self, estado, creados)
        if self.p.get("origen", "modelo") != "modelo":
            marco = self._marco(estado)             # esquina y centro en el marco de la orientación, no el del mundo
            if isinstance(marco, str):
                marco = _sc()._marco_automatico(geo.compuesto(formas))
            r = np.identity(3) if marco is None else np.asarray(marco, float)
            a_marco = np.identity(4)
            a_marco[:3, :3] = r.T
            caja = geo.caja_envolvente(geo.transformar(
                geo.compuesto([estado.cuerpo(c).forma for c in creados]), a_marco))
            estado.componentes[self.id]["origen"] = [float(x) for x in r @ (
                np.mean(caja, axis=0) if self.p["origen"] == "centro" else caja[0])]
        if self.p["grupo_rigido"]:
            if not envueltos:
                ctx.aviso("«Grupo rígido» solo vale cuando el sólido envuelve componentes: no se creó el grupo.")
            else:
                estado.grupos_rigidos = estado.grupos_rigidos + [[self.id, *sorted(envueltos)]]


class OpVolumenFluido(_OpCrear):
    """Volumen de fluido de Fusion [SLD-FLUID-VOLUME]: el sólido del interior o del exterior de un diseño, en un
    componente nuevo. `tapas` son superficies que cubren las aberturas; `separar_caras` es «Split Result»."""
    TIPO, ETIQUETA, ICONO = "volumen_fluido", "Volumen de fluido", "≋"
    PARAMS = {"cuerpos": [], "tapas": [], "tipo": "interno", "forma_externa": "caja", "margen": "10 mm",
              "separar_caras": False}
    EXPRESIONES = ("margen",)
    OPCIONES = {"tipo": ("interno", "externo"), "forma_externa": ("caja", "cilindro", "semiesfera")}

    def dependencias(self):
        return (_deps_objetivo(self.p["cuerpos"]) | _deps_objetivo(self.p["tapas"])) - {self.id}

    def ejecutar(self, estado, ctx):
        if not self.p["cuerpos"]:
            raise ErrorOperacion("Elegí los cuerpos del diseño.")
        solidos = [estado.cuerpo(c).forma for c in self.p["cuerpos"]]
        tapas = [estado.cuerpo(c).forma for c in self.p["tapas"]]
        forma = _sc().volumen_fluido(solidos, tapas, tipo=self.p["tipo"], forma_externa=self.p["forma_externa"],
                                     margen=ctx.evaluar(self.p["margen"]), separar_caras=self.p["separar_caras"])
        creados = aplicar_resultado(estado, ctx, self.id, forma, "nuevo", "")
        self._registrar_usados(creados)
        en_componente_nuevo(self, estado, creados)


class OpReglaPlastico(_OpCrear):
    """Asignar regla de plástico [Plastic > Setup > Assign Plastic Rule]: la regla (una COPIA en la receta: queda
    «en este diseño») pasa al componente `componente` y su material físico a todos sus cuerpos. Los valores
    físicos quedan en `estado.componentes[componente]["regla_plastico"]`. Una regla distinta, asignada después al
    mismo componente, reemplaza a esta."""
    TIPO, ETIQUETA, ICONO = "regla_plastico", "Regla de plástico", "◈"
    PARAMS = {"componente": "", "regla": None}

    def dependencias(self):
        return {str(self.p["componente"]).split(".")[0]} - {"", self.id}

    def ejecutar(self, estado, ctx):
        from .ops_ensamblar import componente_por_ref
        k = componente_por_ref(estado, self.p["componente"])
        if k is None:
            raise ErrorOperacion("⚠ Elegí el componente: ENSAMBLAR › Nuevo.")
        regla = self.p["regla"]
        if not isinstance(regla, dict) or "espesor" not in regla:
            raise ErrorOperacion("Elegí la regla de plástico.")
        estado.componentes[k]["regla_plastico"] = dict(regla)
        if regla.get("material"):
            for c in estado.cuerpos.values():
                if (c.componente or "") == k:
                    c.material = regla["material"]


class OpSaliente(_OpCrear):
    """Saliente (Boss) de PLÁSTICO [SLD-BOSS], simplificado: columna con agujero que nace en un punto.

    `sentido` (hacia dónde crece, sobre la normal del plano del boceto): "auto" (como Fusion) = hacia afuera del
    material si el punto está sobre una cara del cuerpo, y hacia el cuerpo si está en el aire; "plano" = siempre
    −normal del plano (el cálculo de las recetas guardadas antes del automático, ver `migrar_receta`).
    `invertir` (Flip) da vuelta el sentido elegido."""
    TIPO, ETIQUETA, ICONO = "saliente", "Saliente", "⌾"
    PARAMS = {"posiciones": [], "diametro_exterior": "8 mm", "diametro_agujero": "3 mm", "altura": "",
              "profundidad_agujero": "", "angulo_desmoldeo": "0 deg", "invertir": False, "sentido": "auto"}
    EXPRESIONES = ("diametro_exterior", "diametro_agujero", "angulo_desmoldeo")
    OPCIONES = {"sentido": ("auto", "plano")}
    REFS = ("posiciones",)

    @staticmethod
    def migrar_receta(d):
        """Un saliente guardado sin «sentido» (antes del automático) conserva el cálculo de antes: "plano"."""
        params = d.get("params", {})
        if isinstance(params, dict) and "sentido" not in params:
            d = dict(d, params=dict(params, sentido="plano"))
        return d

    def ejecutar(self, estado, ctx):
        ents = _resolver_todas(self.p["posiciones"], estado)
        if not ents:
            raise ErrorOperacion("⚠ Elegí puntos de boceto para los salientes.")
        L = lambda k: ctx.evaluar(self.p[k]) if str(self.p.get(k) or "").strip() else None  # noqa: E731
        for e in ents:
            n = e.plano.normal if e.plano is not None else np.array([0.0, 0.0, 1.0])
            cuerpo = _cuerpo_objetivo(estado, [e] if e.forma is not None else
                                      [ent.Entidad("punto", forma=_vertice(ent.como_punto(e)))], self.p)
            d = _sentido_saliente(cuerpo.forma, ent.como_punto(e), n) if self.p["sentido"] == "auto" else -n
            if self.p["invertir"]:
                d = -d
            cuerpo.forma = _sc().saliente(cuerpo.forma, ent.como_punto(e), d, diametro_exterior=L("diametro_exterior"),
                                          diametro_agujero=L("diametro_agujero"), altura=L("altura"),
                                          profundidad_agujero=L("profundidad_agujero"),
                                          angulo_desmoldeo=ctx.evaluar(self.p["angulo_desmoldeo"], ANGULO))
            self._registrar_usados([cuerpo.id])


def _sentido_saliente(forma, punto, normal):
    """Sentido automático del saliente sobre `normal`: si `punto` está sobre una cara de `forma` (material de un
    solo lado), hacia afuera del material; si está en el aire (o dentro), hacia el cuerpo: +normal cuando el cuerpo
    entero queda de ese lado y −normal si no (lo de antes)."""
    from ..nucleo.consultas import dentro_solidos
    n = np.asarray(normal, float) / np.linalg.norm(normal)
    p = np.asarray(punto, float)
    solidos = geo.solidos(forma) or [forma]

    def dentro(q):
        return dentro_solidos(solidos, q)

    arriba, abajo = dentro(p + 1e-3 * n), dentro(p - 1e-3 * n)
    if arriba != abajo:
        return -n if arriba else n
    (x0, y0, z0), (x1, y1, z1) = geo.caja_envolvente(forma)
    esquinas = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)])
    return n if float(((esquinas - p) @ n).min()) >= -1e-6 else -n


def _vertice(p):
    from ..nucleo.consultas import vertice
    return vertice(p)


class OpLabio(_OpCrear):
    """Labio / ranura / labio y acanalado de PLÁSTICO [SLD-LIP], simplificado: sección rectangular a lo largo del
    borde. El tipo "labio y acanalado" une el labio a un cuerpo y le corta al otro la ranura del labio (con holgura)."""
    TIPO, ETIQUETA, ICONO = "labio", "Labio", "⊓"
    REVISA_AUTOINTERSECCIONES = True
    PARAMS = {"aristas": [], "tipo": "labio", "ancho": "1 mm", "alto": "1.5 mm", "holgura": "0.1 mm",
              "direccion": None, "invertir": False, "cuerpo_ranura": None}
    EXPRESIONES = ("ancho", "alto", "holgura")
    OPCIONES = {"tipo": ("labio", "ranura", "labio y acanalado")}
    REFS = ("aristas", "direccion", "cuerpo_ranura")

    def ejecutar(self, estado, ctx):
        ents, aristas = _aristas(self.p["aristas"], estado, "las aristas del borde")
        cuerpo = estado.cuerpo(ents[0].cuerpo)
        d = ent.direccion(_resolver(self.p["direccion"], estado)) if self.p["direccion"] else np.array([0, 0, 1.0])
        ancho, alto, holgura = (ctx.evaluar(self.p[k]) for k in ("ancho", "alto", "holgura"))
        antes = geo.volumen(cuerpo.forma)
        previas = {cuerpo.id: cuerpo.forma}          # B-358: lo que el cuerpo ya traía no es culpa del labio
        if self.p["tipo"] == "labio y acanalado":
            if not self.p.get("cuerpo_ranura"):
                raise ErrorOperacion("⚠ Elegí el cuerpo de la ranura.")
            ranura = estado.cuerpo(_resolver(self.p["cuerpo_ranura"], estado, ("cuerpo",)).cuerpo)
            if ranura.id == cuerpo.id:
                raise ErrorOperacion("⚠ Ranura y labio: cuerpos distintos.")
            antes_ranura = geo.volumen(ranura.forma)
            previas[ranura.id] = ranura.forma
            r = _sc().labio_y_ranura(cuerpo.forma, ranura.forma, aristas, -d if self.p["invertir"] else d,
                                     ancho=ancho, alto=alto, holgura=holgura)
            cuerpo.forma, ranura.forma = r["labio"], r["ranura"]
            usados = [cuerpo.id, ranura.id]
            if abs(geo.volumen(ranura.forma) - antes_ranura) <= max(antes_ranura, 1.0) * 1e-9:
                ctx.aviso(f"{ranura.nombre}: la ranura del labio no cortó nada "
                          "(¿los cuerpos no se tocan o las aristas no están alineadas?)")
        else:
            cuerpo.forma = _sc().labio_ranura(cuerpo.forma, aristas, -d if self.p["invertir"] else d,
                                              tipo=self.p["tipo"], ancho=ancho, alto=alto, holgura=holgura)
            usados = [cuerpo.id]
        dv = geo.volumen(cuerpo.forma) - antes
        if abs(dv) <= max(antes, 1.0) * 1e-9:   # un labio que quedó entero dentro no avisa solo (B-62)
            ctx.aviso(f"{cuerpo.nombre}: el {self.p['tipo']} no cambió el volumen "
                      "(¿la dirección o el lado lo dejaron dentro de la pared? Probá «Invertir»).")
        for cid in usados:
            revisado = estado.cuerpo(cid)
            que = "La ranura" if cid != cuerpo.id or self.p["tipo"] == "ranura" else "El labio"
            _exigir_sin_autointersecciones(
                ctx, revisado.forma, f"{que} de «{revisado.nombre}»",
                "la sección se pisa al recorrer el borde. Reducí el ancho, el alto o la holgura, "
                "o elegí un borde con curvas y esquinas más abiertas.", antes=previas[cid])
        self._registrar_usados(usados)


class OpApoyo(_OpCrear):
    """Apoyo (Rest) de PLÁSTICO [PLA-2]: desde perfiles cerrados de boceto, una pared de `grosor` que deja un área
    plana en la cara del cuerpo. `lado1`/`lado2` (distancia a cada lado del perfil, 0 = sin ese lado), desmoldeo y
    extensión "todo" o "objeto" (hasta las caras del cuerpo elegido). El grosor tiene que ser la suma de los lados."""
    TIPO, ETIQUETA, ICONO = "apoyo", "Apoyo", "apoyo"
    PARAMS = {"perfiles": [], "cuerpo": None, "desfase": "0 mm", "grosor": "2 mm", "lado1": "2 mm", "lado2": "0 mm",
              "angulo_desmoldeo": "0 deg", "invertir": False, "extension": "todo",
              "caras_superiores": [], "recortar": True}
    EXPRESIONES = ("desfase", "grosor", "lado1", "lado2", "angulo_desmoldeo")
    OPCIONES = {"extension": ("todo", "objeto")}
    REFS = ("perfiles", "cuerpo", "caras_superiores")

    def ejecutar(self, estado, ctx):
        perfiles = []
        planos = []
        for e in _resolver_todas(self.p["perfiles"], estado, ("perfil", "cara")):
            if e.plano is None:
                raise ErrorOperacion("⚠ Apoyo: perfiles cerrados o caras planas.")
            perfiles.append(e.forma)
            planos.append(e.plano)
        if len({tuple(np.round(p.normal, 6)) for p in planos if p is not None}) > 1:
            raise ErrorOperacion("⚠ Perfiles del apoyo: planos paralelos.")
        if not self.p.get("cuerpo"):
            raise ErrorOperacion("Elegí el cuerpo del apoyo.")
        cuerpo = estado.cuerpo(_resolver(self.p["cuerpo"], estado, ("cuerpo",)).cuerpo)
        caras = [e.forma for e in _resolver_todas(self.p.get("caras_superiores", []), estado, ("cara",))]
        L = lambda k: ctx.evaluar(self.p[k])  # noqa: E731
        herramienta = _sc().apoyo([cuerpo.forma], perfiles, direccion=planos[0].normal, invertir=self.p["invertir"],
                                  desfase=L("desfase"), grosor=L("grosor"),
                                  lados=[(1, L("lado1")), (-1, L("lado2"))] if L("lado2") > 0 else [(1, L("lado1"))],
                                  angulo_desmoldeo=ctx.evaluar(self.p["angulo_desmoldeo"], ANGULO),
                                  extension=self.p["extension"], caras_superiores=caras,
                                  recortar=bool(self.p.get("recortar", True)))
        self._aplicar(estado, ctx, herramienta, "unir")


class OpGrampa(_OpCrear):
    """Grampa de fijación (Snap Fit) de PLÁSTICO [PLA-1]: en cada punto del boceto arma un gancho en voladizo que
    se une al cuerpo del gancho y le copia al cuerpo de la ranura un hueco con holgura. Geometría en
    `nucleo.solidos_crear.grampa`."""
    TIPO, ETIQUETA, ICONO = "grampa", "Grampa", "encaje_presion"
    PARAMS = {"posiciones": [], "cuerpo_gancho": None, "cuerpo_ranura": None, "tipo": "paralelo",
              "largo": "10 mm", "ancho": "4 mm", "espesor": "1.5 mm", "alto_gancho": "1 mm", "holgura": "0.1 mm",
              "angulo": "0 deg", "extension": "siguiente", "distancia": "", "invertir": False}
    EXPRESIONES = ("largo", "ancho", "espesor", "alto_gancho", "holgura", "angulo", "distancia")
    OPCIONES = {"tipo": ("paralelo", "perpendicular", "contorno"), "extension": ("siguiente", "distancia")}
    REFS = ("posiciones", "cuerpo_gancho", "cuerpo_ranura")

    def ejecutar(self, estado, ctx):
        ents = _resolver_todas(self.p["posiciones"], estado)
        if not ents:
            raise ErrorOperacion("⚠ Elegí puntos de boceto para las grampas.")
        if not self.p.get("cuerpo_gancho"):
            raise ErrorOperacion("Elegí el cuerpo del gancho.")
        gancho = estado.cuerpo(_resolver(self.p["cuerpo_gancho"], estado, ("cuerpo",)).cuerpo)
        ranura = (estado.cuerpo(_resolver(self.p["cuerpo_ranura"], estado, ("cuerpo",)).cuerpo)
                  if self.p.get("cuerpo_ranura") else None)
        if ranura is not None and ranura.id == gancho.id:
            raise ErrorOperacion("⚠ Gancho y ranura: cuerpos distintos.")
        marcos = []
        for e in ents:
            n = e.plano.normal if e.plano is not None else np.array([0.0, 0.0, 1.0])
            u = e.plano.u if e.plano is not None else np.array([1.0, 0.0, 0.0])
            marcos.append((ent.como_punto(e), -n if self.p["invertir"] else n, u))
        # Las medidas del gancho son obligatorias: una vacía tiene que dar «Expresión vacía», no un TypeError.
        L = lambda k: ctx.evaluar(self.p[k])  # noqa: E731
        distancia = ctx.evaluar(self.p["distancia"]) if str(self.p.get("distancia") or "").strip() else None
        r = _sc().grampa(gancho.forma, ranura.forma if ranura else None, marcos, tipo=self.p["tipo"],
                         largo=L("largo"), ancho=L("ancho"), espesor=L("espesor"), alto_gancho=L("alto_gancho"),
                         holgura=L("holgura"), angulo=ctx.evaluar(self.p["angulo"], ANGULO),
                         extension=self.p["extension"], distancia=distancia)
        gancho.forma = r["gancho"]
        usados = [gancho.id]
        if ranura:
            ranura.forma = r["ranura"]
            usados.append(ranura.id)
        self._registrar_usados(usados)


registrar_operacion(OpBarrido, OpSolevacion, OpNervio, OpRed, OpRepujado, OpAgujero, OpRosca, OpBobina, OpTuberia,
                    OpPatron, OpSimetria, OpRellenoContorno, OpSolidoEnvolvente, OpVolumenFluido, OpReglaPlastico, OpSaliente, OpLabio,
                    OpApoyo, OpGrampa)
registrar_operacion(OpMultitransformar, OpPatronGeometrico, OpReticulaVolumetrica)
