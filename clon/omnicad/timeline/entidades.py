# -*- coding: utf-8 -*-
"""
Referencias de las operaciones a lo que el usuario elige en la vista 3D (las "selecciones" de los
diálogos de Fusion) y su resolución en cada recálculo.

Tipos de referencia (dicts serializables):
  - {"tipo": "cara"|"arista"|"vertice", "cuerpo": id, "firma": {...}}   subforma de un cuerpo
  - {"tipo": "cuerpo", "cuerpo": id}
  - {"tipo": "componente", "componente": id}                            todos los cuerpos del componente y sus hijos
  - {"tipo": "plano", "id": "XY"|"XZ"|"YZ"|id de operación}             plano de origen o de construcción
  - {"tipo": "eje", "id": "X"|"Y"|"Z"|id}                               eje de origen o de construcción
  - {"tipo": "punto", "id": "O"|id}                                     punto de origen o de construcción
  - {"tipo": "perfil", "boceto": id, "firma": [...], "centroide": [u, v]}
  - {"tipo": "curva_boceto", "boceto": id, "curva": n}
  - {"tipo": "punto_boceto", "boceto": id, "punto": n}
  - {"tipo": "boceto", "boceto": id}
  - {"tipo": "forzado", "modo": ..., "base": referencia, ...}           punto de forzado sobre una cara, arista o plano:
        centro_cara, tangencial ("indice"), lugar_cara ("uv": fracción del rango de la cara), centro_arista,
        en_arista ("fraccion" del largo), lugar_plano ("uv": coordenadas del plano) o en_eje ("distancia" en mm
        desde el punto del eje), o centro_circulo (el centro de una arista circular, también de un arco); centro_hueco (lo que encierra el
        hueco que bordea la arista)
`resolver` devuelve una `Entidad` con lo que cada operación necesita (forma OCC, plano, eje o
punto) y `dependencias` dice de qué pasos del timeline depende la referencia.
"""
import json
import logging
import numbers
import re

import numpy as np

from ..nucleo import geometria as geo
from ..nucleo import referencias as refs
from ..nucleo.perfiles import (UNIDA, aristas_boceto, buscar_perfiles, buscar_por_firma_tolerante, intersecar_forma,
                               paso_sin_contorno_nuevo, seguir_texto,
                               proyectar_forma,
                               proyectar_giro_forma, silueta_forma)

EJES_ORIGEN = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}


class ErrorReferencia(RuntimeError):
    pass


class ReferenciaMalFormada(ErrorReferencia):
    """La referencia no tiene la forma de la tabla de arriba (texto, None, dict sin «tipo» o sin sus claves).
    `valor` es lo que llegó: las operaciones lo usan para nombrar el campo del paso que está mal."""

    def __init__(self, valor, detalle):
        self.valor, self.detalle = valor, detalle
        super().__init__(f"Referencia mal formada: llegó {describir_valor(valor)}; {detalle}")


def describir_valor(valor):
    """Texto corto de un valor recibido, para los mensajes de error («el texto 'x'», JSON si no)."""
    if isinstance(valor, str):
        return f"el texto {valor[:40]!r}"
    try:
        texto = json.dumps(valor, ensure_ascii=False)
    except (TypeError, ValueError):
        texto = repr(valor)
    return texto if len(texto) <= 70 else texto[:69] + "…"


# Claves obligatorias de cada tipo de referencia (con su tipo) y un ejemplo para los mensajes de error.
_CLAVES = {
    "cara": (("cuerpo", str), ("firma", dict)), "arista": (("cuerpo", str), ("firma", dict)),
    "vertice": (("cuerpo", str), ("firma", dict)), "cuerpo": (("cuerpo", str),), "componente": (("componente", str),),
    "plano": (("id", str),), "eje": (("id", str),), "punto": (("id", str),),
    "perfil": (("boceto", str), ("firma", (list, tuple))), "curva_boceto": (("boceto", str), ("curva", int)),
    "punto_boceto": (("boceto", str), ("punto", int)), "boceto": (("boceto", str),),
    "forzado": (("modo", str), ("base", dict)), "operacion": (("id", str),),
}
_EJEMPLOS = {
    "cara": '{"tipo": "cara", "cuerpo": "op1.c1", "firma": {"geom": "plano", …}}',
    "arista": '{"tipo": "arista", "cuerpo": "op1.c1", "firma": {"geom": "linea", …}}',
    "vertice": '{"tipo": "vertice", "cuerpo": "op1.c1", "firma": {"geom": "punto", …}}',
    "cuerpo": '{"tipo": "cuerpo", "cuerpo": "op1.c1"}', "componente": '{"tipo": "componente", "componente": "op3"}',
    "plano": '{"tipo": "plano", "id": "XY"}',
    "eje": '{"tipo": "eje", "id": "Z"}', "punto": '{"tipo": "punto", "id": "O"}',
    "perfil": '{"tipo": "perfil", "boceto": "op1", "firma": […]}',
    "curva_boceto": '{"tipo": "curva_boceto", "boceto": "op1", "curva": 1}',
    "punto_boceto": '{"tipo": "punto_boceto", "boceto": "op1", "punto": 1}',
    "boceto": '{"tipo": "boceto", "boceto": "op1"}',
    "forzado": '{"tipo": "forzado", "modo": "centro_cara", "base": {"tipo": "cara", …}}',
    "operacion": '{"tipo": "operacion", "id": "op1", "nombre": "Empalme1"}',
}
_NOMBRE_TIPO = {str: "texto", dict: "un dict", int: "un entero"}


def _problema_forzado(ref):
    """Qué le falta a una referencia «forzado» según su modo; None si está bien."""
    modo = ref["modo"]
    es_numero = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)  # noqa: E731
    if modo == "libre":
        p = ref.get("punto")
        if not (_es_lista_de_numeros(p, 3) and np.isfinite(p).all()):
            return "El punto libre requiere tres números finitos."
    elif modo in ("lugar_cara", "lugar_plano"):
        uv = ref.get("uv")
        if not (isinstance(uv, (list, tuple)) and len(uv) == 2 and all(map(es_numero, uv))):
            return f"el modo «{modo}» necesita «uv»: dos números"
    elif modo == "en_arista":
        if not es_numero(ref.get("fraccion")):
            return "el modo «en_arista» necesita «fraccion»: un número"
    elif modo == "en_eje":
        if not es_numero(ref.get("distancia")):
            return "el modo «en_eje» necesita «distancia»: mm desde el punto del eje"
    elif modo == "tangencial":
        if not isinstance(ref.get("indice"), int):
            return "el modo «tangencial» necesita «indice»: un entero"
    elif modo not in ("centro_cara", "centro_arista", "centro_circulo", "centro_hueco"):
        return f"modo de punto de forzado desconocido: «{modo}»"
    return None


def validar(ref):
    """Comprueba la FORMA de una referencia (no que exista lo que nombra). Lanza ReferenciaMalFormada."""
    tipos = ", ".join(_CLAVES)
    if not isinstance(ref, dict):
        raise ReferenciaMalFormada(ref, f"se esperaba una referencia como {_EJEMPLOS['punto']} o "
                                        f"{_EJEMPLOS['cuerpo']} (tipos: {tipos})")
    t = ref.get("tipo")
    if not isinstance(t, str) or t not in _CLAVES:
        raise ReferenciaMalFormada(ref, f"«tipo» tiene que ser uno de: {tipos}")
    for clave, tipo in _CLAVES[t]:
        if not isinstance(ref.get(clave), tipo):
            raise ReferenciaMalFormada(ref, f"a la referencia «{t}» le falta «{clave}» "
                                            f"({_NOMBRE_TIPO.get(tipo, 'una lista')}): se esperaba como {_EJEMPLOS[t]}")
    if t in _FIRMA:
        detalle = _problema_firma(t, ref["firma"])
    elif t == "perfil":
        detalle = problema_perfil(ref)
    elif t == "forzado":
        detalle = _problema_forzado(ref)
    else:
        detalle = None
    if detalle:
        raise ReferenciaMalFormada(ref, detalle)
    if isinstance(ref.get("completada"), dict):      # REF-3: viene del archivo; vale lo mismo que la referencia
        validar({**ref, **ref["completada"], "completada": None})


def _es_numero(v):
    return isinstance(v, numbers.Real) and not isinstance(v, bool)


def _es_lista_de_numeros(v, n):
    return isinstance(v, (list, tuple, np.ndarray)) and len(v) == n and all(_es_numero(x) for x in v)


_FORMAS_FIRMA = {
    "numero": ("un número", _es_numero),
    "punto": ("[x, y, z]", lambda v: _es_lista_de_numeros(v, 3)),
    "extremos": ("[[x, y, z], [x, y, z]]",
                 lambda v: isinstance(v, (list, tuple)) and len(v) == 2 and all(_es_lista_de_numeros(p, 3) for p in v)),
}
# Claves de la firma de una subforma que lee nucleo/referencias._distancia: las obligatorias por tipo y las que
# solo algunas geometrías tienen (normal de un plano, eje y radio de un cilindro, «rel» de la caja…).
_FIRMA = {"cara": (("centro", "punto"), ("area", "numero")),
          "arista": (("medio", "punto"), ("largo", "numero"), ("extremos", "extremos")),
          "vertice": (("punto", "punto"),)}
_FIRMA_OPCIONAL = (("rel", "punto"), ("normal", "punto"), ("eje", "punto"), ("radio", "numero"), ("centro", "punto"))


def _problema_firma(t, firma):
    """Qué le falta a la firma de una cara, arista o vértice (None si está completa)."""
    if not isinstance(firma.get("geom"), str):
        return f"la «firma» de la referencia «{t}» no tiene «geom» (texto): se esperaba como {_EJEMPLOS[t]}"
    for clave, forma in _FIRMA[t]:
        if not _FORMAS_FIRMA[forma][1](firma.get(clave)):
            return (f"a la «firma» de la referencia «{t}» le falta «{clave}» ({_FORMAS_FIRMA[forma][0]}); conviene "
                    "copiar la referencia entera de find_faces / find_edges o de la selección, no armarla a mano")
    for clave, forma in _FIRMA_OPCIONAL:
        if clave in firma and not _FORMAS_FIRMA[forma][1](firma[clave]):
            return f"en la «firma» de la referencia «{t}», «{clave}» tiene que ser {_FORMAS_FIRMA[forma][0]}"
    return None


def problema_perfil(ref):
    """Qué está mal en un perfil de boceto ({"firma": [ids de curva], "centroide": [u, v]}; None si nada)."""
    if not isinstance(ref, dict):
        return 'se esperaba un perfil del boceto como {"firma": [1, 2, 3], "centroide": [u, v]}'
    firma = ref.get("firma")
    if not isinstance(firma, (list, tuple)) or not all(isinstance(c, numbers.Integral) and not isinstance(c, bool)
                                                       for c in firma):
        return 'la «firma» del perfil tiene que ser la lista de ids de sus curvas (enteros), p. ej. [1, 2, 3]'
    if ref.get("centroide") is not None and not _es_lista_de_numeros(ref["centroide"], 2):
        return "el «centroide» del perfil tiene que ser [u, v] (dos números)"
    if "texto" in ref:
        t = ref["texto"]
        if not (isinstance(t, dict) and isinstance(t.get("forma"), numbers.Real) and isinstance(t.get("hueco"), bool)
                and all(isinstance(t.get(k), int) for k in ("puesto", "de")) and t["puesto"] >= 0
                and ref.get("centroide") is not None):
            return 'el «texto» del perfil es {"forma", "puesto", "de", "hueco"}, con su «centroide»'
    return None


def es_de_texto(firma, br):
    """True si la firma de la referencia incluye el id de algún texto del boceto: desde B-134 cada texto se calcula
    entero y un pedazo viejo de letra no siempre tiene a dónde volver (B-154)."""
    textos = {c.id for c in br.boceto.curvas.values() if c.tipo == "texto"}
    return any(i in textos for i in firma)


class Entidad:
    """Resultado de resolver una referencia. Solo se llenan los campos que tienen sentido."""

    def __init__(self, tipo, forma=None, cuerpo=None, plano=None, eje=None, punto=None, boceto=None, perfil=None):
        self.tipo, self.forma, self.cuerpo = tipo, forma, cuerpo
        self.plano, self.eje, self.punto, self.boceto, self.perfil = plano, eje, punto, boceto, perfil

    def __repr__(self):
        return f"Entidad({self.tipo})"


def _cuerpo(estado, cid):
    if cid not in estado.cuerpos:
        raise ErrorReferencia(f"El cuerpo «{cid}» ya no existe en este punto del timeline.")
    return estado.cuerpos[cid]


def _boceto(estado, bid):
    br = estado.bocetos.get(bid)
    if br is None:
        raise ErrorReferencia("El boceto de referencia no está disponible (¿borrado, suprimido o después del marcador?).")
    return br


def _forma_local(cuerpo, estado):
    """La forma en las coordenadas de su componente, si una unión lo movió; None si no."""
    m = estado.componentes.get(cuerpo.componente, {}).get("matriz") if cuerpo.componente else None
    if m is None or np.allclose(m, np.identity(4), atol=1e-9):
        return None
    return geo.transformar(cuerpo.forma, np.linalg.inv(np.asarray(m, float)))


def dudosa(ref, entidad, estado):
    """True si la cara, arista o vértice que dio `resolver` para `ref` puede no ser el referido (`refs.es_dudosa`)."""
    cuerpo = estado.cuerpos[entidad.cuerpo]
    i = next(k for k, s in enumerate(refs.subformas(cuerpo.forma, ref["tipo"])) if s.IsSame(entidad.forma))
    local = _forma_local(cuerpo, estado)
    return refs.es_dudosa(cuerpo.forma if local is None else local, ref, i)


def _resolver_en_componente(cuerpo, ref, estado):
    """B-71: si una unión movió el componente del cuerpo, la firma (tomada donde se modeló) se busca en las
    coordenadas del componente; con la pose del mundo, otra cara equivalente (la opuesta de una caja) la confunde
    y la unión que cuelga de ese componente no lo sigue o pierde la referencia. None: no se movió o no está."""
    local = _forma_local(cuerpo, estado)
    if local is None:
        return None
    sub = refs.resolver(local, ref)
    if sub is None:
        return None
    i = next((k for k, s in enumerate(refs.subformas(local, ref["tipo"])) if s.IsSame(sub)), None)
    return None if i is None else refs.subformas(cuerpo.forma, ref["tipo"])[i]


def entorno_en_componente(ref, estado):
    """REF-3: en un componente que una unión movió, la vecindad de una referencia recién elegida tomada como la va a
    buscar `resolver` (en las coordenadas del componente): si no, mover la unión parece girar el cuerpo. {} si no se
    movió o no hay vecindad."""
    cuerpo = estado.cuerpos.get(ref.get("cuerpo"))
    local = None if cuerpo is None or "entorno" not in ref else _forma_local(cuerpo, estado)
    if local is None:
        return {}
    subs, k = refs.subformas(local, ref["tipo"]), ref.get("indice")
    if ref.get("de") != len(subs) or type(k) is not int or not 0 <= k < len(subs):
        return {}
    # La referencia tiene que ser de ESTE cuerpo: en su índice está hoy la misma, no otra con la misma cantidad.
    if not refs._quieta(ref, refs.firma(refs.subformas(cuerpo.forma, ref["tipo"])[k]), con_tamano=True):
        return {}
    return {"entorno": refs.referencia(ref["cuerpo"], subs[k], local)["entorno"]}


def cambiar_refs(x, f):
    """`x` (parámetros de un paso) con `f` aplicada a cada referencia vieja a una cara, arista o vértice. Sin cambios
    devuelve el mismo objeto; no toca el original."""
    if refs.es_vieja(x):
        return f(x)
    if isinstance(x, dict):
        y = {k: cambiar_refs(v, f) for k, v in x.items()}
        return x if all(y[k] is x[k] for k in x) else y
    if isinstance(x, list):
        y = [cambiar_refs(v, f) for v in x]
        return x if all(a is b for a, b in zip(x, y, strict=True)) else y
    return x


def completar(ref, estado):
    """`ref` vieja completada contra su cuerpo en `estado` (ver `refs.completar`); sin el cuerpo, igual."""
    cuerpo = estado.cuerpos.get(ref.get("cuerpo"))
    if cuerpo is None or getattr(cuerpo, "tipo", "solido") == "malla":
        return ref
    validar(ref)
    local = _forma_local(cuerpo, estado)       # B-71, como al resolver
    return refs.completar(local if local is not None and refs.resolver(local, ref) is not None else cuerpo.forma, ref)


def resolver(ref, estado):
    validar(ref)
    t = ref["tipo"]
    if t in ("cara", "arista", "vertice"):
        cuerpo = _cuerpo(estado, ref["cuerpo"])
        sub = _resolver_en_componente(cuerpo, ref, estado) or refs.resolver(cuerpo.forma, ref)
        if sub is None:
            raise ErrorReferencia(f"Se perdió la referencia a una {t} de {cuerpo.nombre}: la geometría cambió "
                                  "demasiado. Editá la operación y volvé a elegirla.")
        ent = Entidad(t, forma=sub, cuerpo=cuerpo.id)
        if t == "cara":
            ent.plano = geo.plano_de_cara(sub)
        elif t == "vertice":
            ent.punto = refs.punto_de_vertice(sub)
        elif t == "arista" and ref["firma"]["geom"] == "linea":
            a, b = (np.array(p) for p in refs.firma_arista(sub)["extremos"])
            sentido = ref.get("sentido")
            if type(sentido) is int and sentido in (1, -1):    # B-283: sigue a la curva; sin clave, como antes
                d = refs.direccion_curva(sub) * sentido
                ent.eje = (a, d) if float(d @ (b - a)) > 0 else (b, d)
            else:
                ent.eje = (a, geo_dir(b - a))
        return ent
    if t == "cuerpo":
        c = _cuerpo(estado, ref["cuerpo"])
        return Entidad(t, forma=c.forma, cuerpo=c.id)
    if t == "operacion":
        # SDK 1.66: un paso del timeline como referencia (su resultado en este estado, compuesto).
        oid = ref.get("id")
        cuerpos = [c for c in estado.cuerpos.values() if c.op_id == oid and getattr(c, "tipo", "solido") != "malla"]
        if not cuerpos:
            # Pasos que modifican en sitio (chaflán, empalme…) no crean cuerpos con su id: valen los que referencian.
            op = next((o for o in getattr(estado, "operaciones", []) or [] if o.id == oid), None)
            if op is not None:
                vistos = []
                for cid in _cuerpos_en_params(op.p):
                    if cid in estado.cuerpos and cid not in vistos:
                        vistos.append(cid)
                cuerpos = [estado.cuerpos[cid] for cid in vistos
                           if getattr(estado.cuerpos[cid], "tipo", "solido") != "malla"]
        if not cuerpos:
            # B-1322: cortar o unir sin cuerpo elegido (automático) no nombra nada en los parámetros: valen los sólidos que
            # tocan la herramienta anotada del paso
            herr = [h[0] for h in estado.herramientas.get(oid, ()) if h[1] != "nuevo"]
            cuerpos = [c for c in estado.cuerpos.values() if getattr(c, "tipo", "solido") == "solido"
                       and any(geo.se_tocan(c.forma, h) for h in herr)]
        if not cuerpos:
            raise ErrorReferencia(f"El paso {oid} no dejó cuerpos en este estado: no se puede repetir.")
        ent = Entidad(t, forma=geo.compuesto([c.forma for c in cuerpos]), cuerpo=oid)
        ent.op_id = oid
        ent.nombre_op = ref.get("nombre") or oid
        ent.tipo_cuerpo_op = "solido" if all(c.tipo == "solido" for c in cuerpos) else "superficie"
        return ent
    if t == "componente":
        from .ops_ensamblar import familia
        if ref["componente"] not in estado.componentes:
            raise ErrorReferencia("El componente de referencia no está disponible.")
        grupo = familia(estado, ref["componente"])
        formas = [c.forma for c in estado.cuerpos.values() if c.componente in grupo and getattr(c, "tipo", "solido") != "malla"]
        if not formas:
            raise ErrorReferencia("El componente no tiene cuerpos.")
        return Entidad(t, forma=geo.compuesto(formas))
    if t == "plano":
        i = ref["id"]
        if i in geo.Plano.DEFINICIONES:
            return Entidad(t, plano=geo.Plano(i))
        if i not in estado.planos:
            raise ErrorReferencia("El plano de construcción de referencia no está disponible.")
        return Entidad(t, plano=estado.planos[i])
    if t == "eje":
        i = ref["id"]
        if i in EJES_ORIGEN:
            return Entidad(t, eje=(np.zeros(3), np.array(EJES_ORIGEN[i])))
        if i not in estado.ejes:
            raise ErrorReferencia("El eje de construcción de referencia no está disponible.")
        p, d, _ = estado.ejes[i]
        return Entidad(t, eje=(np.asarray(p, float), np.asarray(d, float)))
    if t == "punto":
        i = ref["id"]
        if i == "O":
            return Entidad(t, punto=np.zeros(3))
        if i not in estado.puntos:
            raise ErrorReferencia("El punto de construcción de referencia no está disponible.")
        return Entidad(t, punto=np.asarray(estado.puntos[i][0], float))
    if t == "perfil":
        br = _boceto(estado, ref["boceto"])
        if "texto" in ref:                  # H2: una sola referencia vale por una sola región
            ref = secciones_al_dia([ref], estado)[0]
        perfil, nota = buscar_por_firma_tolerante(br.perfiles, ref["firma"], ref.get("centroide"), br.plano, br.boceto)
        if perfil is None:
            if es_de_texto(ref["firma"], br):
                raise ErrorReferencia("Un perfil seleccionado era un pedazo de una letra y ya no existe como "
                                      "región: volvé a elegir el texto.")
            raise ErrorReferencia("Un perfil seleccionado ya no existe en el boceto (cambió su contorno).")
        if nota:
            logging.getLogger("omnicad").warning(nota + " (boceto %s)", ref["boceto"])
        return Entidad(t, forma=perfil.cara, plano=br.plano, boceto=br, perfil=perfil)
    if t == "curva_boceto":
        br = _boceto(estado, ref["boceto"])
        curvas3d = br.boceto.geo3d.get("curvas", {})
        if ref["curva"] in curvas3d:                   # curva del Boceto 3D
            from ..restricciones import boceto3d
            ent = Entidad(t, forma=boceto3d.arista(br.boceto, ref["curva"], br.plano), plano=br.plano, boceto=br)
            if curvas3d[ref["curva"]]["tipo"] == "linea":
                a, b = (boceto3d.a_mundo(br.plano, br.boceto.geo3d["puntos"][p])
                        for p in curvas3d[ref["curva"]]["puntos"])
                ent.eje = (a, geo_dir(b - a))
            return ent
        geom = [g for g in br.boceto.geometria(incluir_construccion=True) if g[1] == ref["curva"]]
        aristas = aristas_boceto(geom, br.plano)
        if not aristas:
            raise ErrorReferencia("La curva del boceto ya no existe.")
        ent = Entidad(t, forma=aristas[0][1], plano=br.plano, boceto=br)
        if geom[0][0] == "linea":
            a, b = br.plano.a_3d(*geom[0][2]), br.plano.a_3d(*geom[0][3])
            ent.eje = (a, geo_dir(b - a))
        return ent
    if t == "punto_boceto":
        br = _boceto(estado, ref["boceto"])
        puntos3d = br.boceto.geo3d.get("puntos", {})
        if ref["punto"] not in br.boceto.puntos and ref["punto"] in puntos3d:     # B-1056: punto del Boceto 3D
            from ..restricciones import boceto3d
            return Entidad(t, punto=boceto3d.a_mundo(br.plano, puntos3d[ref["punto"]]), plano=br.plano, boceto=br)
        if ref["punto"] not in br.boceto.puntos:
            raise ErrorReferencia("El punto del boceto ya no existe.")
        return Entidad(t, punto=br.plano.a_3d(*br.boceto.coords(ref["punto"])), plano=br.plano, boceto=br)
    if t == "boceto":
        br = _boceto(estado, ref["boceto"])
        return Entidad(t, plano=br.plano, boceto=br)
    if t == "forzado":
        return Entidad(t, punto=np.asarray(_punto_forzado(ref, estado), float))
    raise ErrorReferencia(f"Tipo de referencia desconocido: {t}")


def _punto_forzado(ref, estado):
    from ..nucleo import construccion as cs
    modo = ref["modo"]
    if modo == "libre":
        return np.asarray(ref["punto"], float)
    base = resolver(ref["base"], estado)
    if modo == "en_eje":                       # B-1056: un punto sobre un eje, a `distancia` mm de su punto
        p, d = como_eje(base)
        return np.asarray(p, float) + geo_dir(d) * float(ref["distancia"])
    if modo == "lugar_plano":
        if base.plano is None:
            raise ErrorReferencia("El punto de forzado se perdió: su plano ya no está.")
        return base.plano.a_3d(*ref["uv"])
    if base.forma is None:
        raise ErrorReferencia("El punto de forzado se perdió: su cara o arista ya no está.")
    if modo == "centro_cara":
        return cs.centro_cara(base.forma)
    if modo == "lugar_cara":
        return cs.punto_lugar(base.forma, ref["uv"])
    if modo == "tangencial":
        puntos = cs.puntos_tangenciales(base.forma)
        if ref.get("indice") not in puntos:
            raise ErrorReferencia("El punto tangencial ya no cae sobre su cara. Editá la operación y volvé a elegirlo.")
        return puntos[ref["indice"]]
    if modo == "centro_arista":
        return cs.centro_arista(base.forma)
    if modo == "centro_hueco":
        cuerpo = estado.cuerpos.get(base.cuerpo)
        centro = None if cuerpo is None else cs.centro_hueco(cuerpo.forma, base.forma)
        if centro is None:
            raise ErrorReferencia("El centro del hueco se perdió: esa arista ya no bordea un hueco.")
        return centro
    if modo == "centro_circulo":                 # B-1056: el centro de un arco (empalme, ranura), no su medio
        return cs.punto_centro(base.forma)
    return cs.punto_en_ruta(base.forma, ref["fraccion"])


def geo_dir(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    if n < 1e-12:
        raise ErrorReferencia("La dirección elegida tiene largo cero.")
    return v / n


def _perfiles_juntos(lista, estado):
    """{posición: Entidad} de los perfiles de un mismo boceto que vienen juntos en la lista: se buscan todos a la vez
    (`buscar_perfiles`, B-404) para que dos no caigan en la misma región. El resto lo resuelve `resolver`."""
    por_boceto = {}
    for i, ref in enumerate(lista):
        if isinstance(ref, dict) and ref.get("tipo") == "perfil" and not problema_perfil(ref) and \
                isinstance(ref.get("boceto"), str):
            por_boceto.setdefault(ref["boceto"], []).append(i)
    salida = {}
    for bid, indices in por_boceto.items():
        if len(indices) < 2:
            continue
        br = _boceto(estado, bid)
        for i, (perfil, nota) in zip(indices, buscar_perfiles(br.perfiles, [lista[i] for i in indices], br.plano,
                                                              br.boceto), strict=True):
            if perfil is None:
                raise ErrorReferencia(nota or "Un perfil seleccionado ya no existe en el boceto (cambió su contorno).")
            if nota and nota is not UNIDA:      # B-995: la letra unida se repite y abajo queda una vez
                logging.getLogger("omnicad").warning(nota + " (boceto %s)", bid)
            salida[i] = Entidad("perfil", forma=perfil.cara, plano=br.plano, boceto=br, perfil=perfil)
    return salida


def perfiles_al_dia(lista, estado, boceto=""):
    """H2: (`lista` con las referencias a letras de texto puestas al día (`seguir_texto`), avisos). `boceto`: el de las
    referencias que no traen el suyo. Las de un mismo texto se miran juntas: de ahí sale si se eligió entero."""
    lista = list(lista or [])
    grupos = {}
    for i, ref in enumerate(lista):
        if not isinstance(ref, dict) or "texto" not in ref or problema_perfil(ref):
            continue
        bid = ref.get("boceto") or boceto
        br = estado.bocetos.get(bid) if isinstance(bid, str) else None
        if br is not None and len(ref["firma"]) == 1 and es_de_texto(ref["firma"], br):
            grupos.setdefault((bid, ref["firma"][0]), []).append(i)
    nuevas, avisos = {}, []
    for (bid, tid), indices in grupos.items():
        nuevas[indices[0]], propios = seguir_texto(estado.bocetos[bid], tid, [lista[i] for i in indices])
        nuevas.update((i, []) for i in indices[1:])
        avisos += propios
    return [r for i, ref in enumerate(lista) for r in nuevas.get(i, [ref])], avisos


def secciones_al_dia(lista, estado):
    """H2: `lista` al día mirando cada referencia sola (las secciones de una solevación): cada una vale por un perfil, y
    si hoy son varios o ninguno, es un error."""
    salida = []
    for ref in lista or []:
        nuevas, avisos = perfiles_al_dia([ref], estado)
        if len(nuevas) != 1:
            raise ErrorReferencia(avisos[0] if avisos else "El texto elegido ahora tiene otras letras: volvé a elegir.")
        salida += nuevas
    return salida


def _tramos(ref, estado, juntar):
    """B-2146: las aristas en que un paso de antes partió la referida, o [] (ver `referencias.tramos`)."""
    if not (isinstance(ref, dict) and ref.get("tipo") == "arista"):
        return []
    validar(ref)
    cuerpo = _cuerpo(estado, ref["cuerpo"])
    local = _forma_local(cuerpo, estado)       # B-71, como `_resolver_en_componente`
    forma = cuerpo.forma if local is None else local
    subs = refs.tramos(forma, ref, juntar)
    if subs and local is not None:
        aca, alla = refs.subformas(local, "arista"), refs.subformas(cuerpo.forma, "arista")
        subs = [alla[next(k for k, x in enumerate(aca) if x.IsSame(s))] for s in subs]
    return [Entidad("arista", forma=s, cuerpo=cuerpo.id) for s in subs]


def resolver_todas(lista, estado, de_a_una=False, tramos=None):
    """Resuelve una lista de referencias (None = vacía). Las subformas del mismo cuerpo y los perfiles no se repiten.
    `de_a_una` (solevación): cada referencia vale por una sola sección (H2). `tramos` (empalme y chaflán, B-2146):
    una arista partida por un paso de antes vale por todos sus tramos (True) o solo se avisa (False)."""
    if lista is not None and not isinstance(lista, (list, tuple)):
        raise ReferenciaMalFormada(lista, "se esperaba una lista de referencias")
    lista, avisos = perfiles_al_dia(secciones_al_dia(lista, estado) if de_a_una else lista, estado)
    if avisos:
        raise ErrorReferencia(avisos[0])
    salida, juntos = [], _perfiles_juntos(lista, estado)
    for i, ref in enumerate(lista):
        partes = [] if tramos is None else _tramos(ref, estado, tramos)
        for ent in partes or [juntos[i] if i in juntos else resolver(ref, estado)]:
            if ent.forma is not None and ent.tipo in ("cara", "arista", "vertice", "perfil") and any(
                    e.forma is not None and e.forma.IsSame(ent.forma) for e in salida):
                continue
            salida.append(ent)
    return salida


def _cuerpos_en_params(valor, salida=None):
    """Ids de cuerpo («opN.cM») nombrados en los parámetros de un paso (refs con «cuerpo» o ids sueltos)."""
    if salida is None:
        salida = []
    if isinstance(valor, dict):
        c = valor.get("cuerpo")
        if isinstance(c, str) and c not in salida:
            salida.append(c)
        for v in valor.values():
            _cuerpos_en_params(v, salida)
    elif isinstance(valor, (list, tuple)):
        for v in valor:
            _cuerpos_en_params(v, salida)
    elif isinstance(valor, str) and re.fullmatch(r"op\d+\.c\d+", valor) and valor not in salida:
        salida.append(valor)
    return salida


def dependencias(ref):
    """Ids de operaciones de las que depende la referencia. Con un valor mal formado devuelve lo que se pueda
    (o nada): el error con el campo lo da la ejecución del paso, no esto."""
    if not isinstance(ref, dict):
        return set()
    t = ref.get("tipo")
    if t in ("cara", "arista", "vertice", "cuerpo"):
        cid = ref.get("cuerpo")
        return {cid.split(".c")[0]} if cid and isinstance(cid, str) else set()
    if t in ("plano", "eje", "punto"):
        i = ref.get("id")
        if not i or not isinstance(i, str):
            return set()
        # los planos/ejes/puntos de un SCU llevan sufijo: "op7_xy" depende de "op7"
        return set() if i in geo.Plano.DEFINICIONES or i in EJES_ORIGEN or i == "O" else {i.split("_")[0]}
    if t in ("perfil", "curva_boceto", "punto_boceto", "boceto"):
        b = ref.get("boceto")
        return {b.split(".", 1)[0]} if b and isinstance(b, str) else set()
    if t == "operacion":
        oid = ref.get("id")
        return {oid} if oid and isinstance(oid, str) else set()
    if t == "forzado":
        return dependencias(ref.get("base"))
    return set()


def dependencias_de(*listas):
    deps = set()
    for lista in listas:
        if isinstance(lista, dict):
            lista = [lista]
        if not isinstance(lista, (list, tuple)):
            continue
        for ref in lista:
            if ref:
                deps |= dependencias(ref)
    return deps


# ---------------------------------------------------------------- conversiones útiles para las operaciones
def como_plano(ent):
    if ent.plano is not None and ent.tipo in ("plano", "cara", "boceto", "perfil"):
        return ent.plano
    raise ErrorReferencia("Se esperaba un plano o una cara plana.")


def como_eje(ent):
    """(punto, dirección) de un eje, una arista lineal, una línea de boceto o una cara cilíndrica/cónica."""
    if ent.eje is not None:
        return ent.eje
    if ent.tipo == "cara" and ent.forma is not None:
        f = refs.firma_cara(ent.forma)
        if "eje" in f:
            from ..nucleo.consultas import eje_cara
            return eje_cara(ent.forma, f["geom"])
        if ent.plano is not None:
            return ent.plano.origen, ent.plano.normal
    if ent.tipo == "plano" and ent.plano is not None:
        return ent.plano.origen, ent.plano.normal
    if ent.tipo in ("arista", "curva_boceto") and ent.forma is not None:      # un círculo o un arco: su eje
        from ..nucleo.consultas import eje_de_curva_circular
        circular = eje_de_curva_circular(ent.forma)
        if circular is not None:
            return circular
    raise ErrorReferencia("Se esperaba un eje, una arista recta o circular, una línea, un círculo o una cara cilíndrica.")


def como_punto(ent):
    if ent.punto is not None:
        return np.asarray(ent.punto, float)
    if ent.forma is not None:
        return np.array(geo.centro_masa(ent.forma, superficie=ent.tipo != "cuerpo") if ent.tipo != "arista"
                        else refs.firma_arista(ent.forma)["medio"])
    if ent.plano is not None:
        return ent.plano.origen
    raise ErrorReferencia("Se esperaba un punto.")


def como_punto_centro(ent, estado=None):
    """P-433: como `como_punto`, pero una cara da su centro y una arista circular o elíptica cerrada, el de su círculo
    (Mover/copiar: «Punto de giro», «Origen» y «Destino»). Se recalcula con la forma actual del paso anterior."""
    if ent.punto is None and ent.forma is not None and ent.tipo in ("cara", "arista"):
        from ..nucleo import construccion as cs
        if ent.tipo == "arista" and estado is not None and ent.cuerpo in estado.cuerpos:      # P-434: arista de un hueco
            centro = cs.centro_hueco(estado.cuerpos[ent.cuerpo].forma, ent.forma)
            if centro is not None:
                return centro
        return np.asarray(cs.centro_cara(ent.forma) if ent.tipo == "cara" else cs.centro_arista(ent.forma), float)
    return como_punto(ent)


def direccion(ent):
    """Dirección de un eje, arista recta, normal de una cara plana o de un plano."""
    if ent.eje is not None:
        return ent.eje[1]
    if ent.plano is not None:
        return ent.plano.normal
    return como_eje(ent)[1]


def direccion_perpendicular(ent, plano=None):
    """Segunda dirección DERIVADA de un patrón rectangular (la que Fusion muestra perpendicular a la primera cuando no
    se elige otra): siempre ⟂ a la dirección de `ent`, y estable porque sale de la propia referencia.
    Línea de boceto: la perpendicular dentro del plano del boceto. Cara plana o plano (su dirección es la normal): el eje
    u de ese plano. Eje o arista recta: el giro de +90° alrededor de Z (X → Y, Y → −X) o, si la dirección es Z, el eje X.
    Con `plano` (un `geo.Plano` elegido como referencia de la dirección 2) la perpendicular queda dentro de ese plano."""
    d = geo_dir(direccion(ent))
    if plano is not None:
        v = np.cross(plano.normal, d)
        if float(np.linalg.norm(v)) < 1e-6:
            raise ErrorReferencia("La dirección 1 es perpendicular al plano elegido: no define una dirección 2 dentro de él.")
        return geo_dir(v)
    if ent.eje is not None and ent.plano is not None:
        v = np.cross(ent.plano.normal, d)
    elif ent.eje is None and ent.plano is not None:
        u = np.asarray(ent.plano.u, float)
        v = u - d * float(u @ d)
    else:
        v = np.cross([0.0, 0.0, 1.0] if abs(float(d[2])) < 0.99 else [0.0, 1.0, 0.0], d)
    return geo_dir(v)


EXTENSION_EJE = 100.0       # mm a cada lado: un eje o la traza de un plano son infinitos y el boceto no


def proyectar_entidad(e, plano, modo="project", giro=None):
    """(primitivas, puntos) de la entidad resuelta `e` proyectada (o intersecada, `modo="intersect"`) sobre el plano de
    un boceto: formas con `proyectar_forma` / `intersecar_forma`; un punto de trabajo, su proyección; un eje, una
    línea; un plano, su traza en el plano del boceto. shortcut: el eje y la traza se dibujan de ±EXTENSION_EJE mm.
    Con `giro` ({"eje": (punto, dirección), "tolerancia", "invertir"}) es el perfil giratorio de la forma.
    `modo="silueta"` (Proyectar con el filtro Cuerpos, B-119): un cuerpo o un componente da el contorno cerrado de su
    sombra (`silueta_forma`); lo demás se proyecta como con "project"."""
    n = plano.normal
    if giro is not None:
        if e.forma is None:
            return [], []
        return proyectar_giro_forma(e.forma, plano, giro["eje"], giro["tolerancia"], giro["invertir"],
                                    margen=giro.get("margen", 1.25))
    if modo == "silueta" and e.forma is not None and e.tipo in ("cuerpo", "componente"):
        return silueta_forma(e.forma, plano)
    if e.forma is not None:
        return (intersecar_forma if modo == "intersect" else proyectar_forma)(e.forma, plano)
    if e.punto is not None:
        if modo == "intersect" and abs(float((e.punto - plano.origen) @ n)) > 1e-6:
            return [], []
        return [], [plano.a_uv(e.punto)]
    if e.eje is not None:
        p, d = e.eje
        den = float(d @ n)
        if modo == "intersect":
            if abs(den) < 1e-9:
                return [], []
            return [], [plano.a_uv(p - d * (float((p - plano.origen) @ n) / den))]
        q = p - n * float((p - plano.origen) @ n)
        d2 = d - n * den
        largo = float(np.linalg.norm(d2))
        if largo < 1e-9:                        # eje perpendicular al plano: se ve como un punto
            return [], [plano.a_uv(q)]
        d2 = d2 / largo
        return [("linea", None, plano.a_uv(q - d2 * EXTENSION_EJE), plano.a_uv(q + d2 * EXTENSION_EJE))], []
    if e.plano is not None:
        n2 = e.plano.normal
        d = np.cross(n, n2)
        largo = float(np.linalg.norm(d))
        if largo < 1e-9:                        # planos paralelos: no hay traza
            return [], []
        d = d / largo
        p = np.linalg.solve(np.array([n, n2, d]), [float(n @ plano.origen), float(n2 @ e.plano.origen), 0.0])
        return [("linea", None, plano.a_uv(p - d * EXTENSION_EJE), plano.a_uv(p + d * EXTENSION_EJE))], []
    return [], []


def _refs_de_perfil(dato, boceto_del_paso, bid):
    """Las referencias a perfiles del boceto `bid` en los parámetros de un paso (ver `referencia`)."""
    if isinstance(dato, dict):
        if "firma" in dato:
            if (dato.get("boceto") or boceto_del_paso) == bid:
                yield dato
            return
        dato = list(dato.values())
    if isinstance(dato, list):
        for valor in dato:
            yield from _refs_de_perfil(valor, boceto_del_paso, bid)


def aviso_contorno_fuera(operaciones, br_antes, br):
    """H79: el renglón que se dice tras editar un boceto que ya usa un paso, si se agregó un contorno cerrado y ningún
    paso lo toma (la pieza no cambia, B-329), o None. `br_antes` y `br`: el boceto resuelto de antes y el de ahora, con
    los perfiles que dejó el recálculo. Primero se descarta lo barato: sin curvas nuevas o sin pasos que lo usen."""
    nuevas = set(br.boceto.curvas) - set(br_antes.boceto.curvas)
    if not nuevas:
        return None
    try:
        usos = [(op, refs) for op in operaciones if not op.suprimida and op.id != br.op_id
                and (refs := list(_refs_de_perfil(op.p, op.p.get("boceto"), br.op_id)))]
        paso = usos and paso_sin_contorno_nuevo(br.plano, br.perfiles, br_antes.perfiles, nuevas, set(br.boceto.curvas),
                                                usos)
    except Exception:  # noqa: BLE001 — es un aviso: si falla, la edición sigue como si no existiera
        logging.getLogger("omnicad").warning("No se pudo revisar el contorno nuevo.", exc_info=True)
        return None
    return f"El contorno nuevo no entró en la pieza: elegilo en «{paso.nombre}»." if paso else None
