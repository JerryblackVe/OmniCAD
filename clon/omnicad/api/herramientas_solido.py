# -*- coding: utf-8 -*-
"""
Herramientas del grupo "solido": extrusión, revolución, barrido, solevación, primitivas, booleanas, simetría,
patrones y movimiento de cuerpos.

Todas devuelven lo necesario para seguir: el paso creado (`feature`: id, nombre, tipo), los cuerpos creados,
modificados y quitados (`bodies_created`, `bodies_modified` con id, nombre y volumen mm³, `bodies_removed` con
ids) y, en el sobre de `llamar`, los avisos.

`operation`: new_body (cuerpo nuevo), join (unir), cut (cortar) o intersect (intersecar). Con join, cut e
intersect, `target` elige los cuerpos afectados (ids o nombres); sin `target` son los sólidos que toca la
herramienta (como el modo automático de Fusion).

Empalmes, chaflanes, vaciado, agujeros y desmoldeo (los que eligen caras o aristas con selectores) están en
`herramientas_modificar.py`; los selectores, en `selectores.py`.
"""
import math
from typing import Literal

import numpy as np

from ..nucleo import geometria as geo
from ..nucleo.malla import Malla
from ..timeline.operaciones import OpCombinar, OpExtrusion, OpPrimitiva, OpRevolucion
from ..timeline import entidades as ent
from ..timeline.ops_modificar import OpApoyar, OpMover
from ..timeline.ops_solido import OpBarrido, OpMultitransformar, OpPatron, OpSimetria, OpSolevacion, PESO_MAXIMO, angulo_sin_signo
from .errores import ErrorAPI, error
from .herramientas_boceto import (boceto_activo, nombre_nuevo, referencia_plano_o_cara, seleccionar_perfiles,
                                  texto_expr)
from .herramientas_documento import _r_chico
from .registro import Expr, herramienta

OPERACIONES = {"new_body": "nuevo", "join": "unir", "cut": "cortar", "intersect": "intersecar"}
Operacion = Literal["new_body", "join", "cut", "intersect"]
Perfiles = int | list[int] | str
Cuerpos = str | list[str]
Pasos = str | list[str]
Calculo = Literal["identical", "optimized", "adjust"]
Elementos = str | list[str]


def _r(x):
    return None if x is None else round(float(x), 4) + 0.0


# ---------------------------------------------------------------- informes y utilidades
def _lista(x):
    return [] if x is None else [x] if isinstance(x, str) else list(x)


def _ids_cuerpos(sesion, refs):
    return [sesion.cuerpo(r).id for r in _lista(refs)]


def _objetivos(sesion, operation, target):
    ids = _ids_cuerpos(sesion, target)
    if ids and operation == "new_body":
        sesion.avisar("«target» se ignora con operation=new_body: el cuerpo es nuevo.")
        return []
    return ids


def _solidos_auto(sesion, op):
    """Los cuerpos que mira operation="auto": `target` o los sólidos visibles."""
    doc = sesion.doc
    entrada = doc.estado_en(doc.marcador)
    ocultos = set(doc.propiedad("__navegador__", "ocultos", []))
    return ([entrada.cuerpo(c) for c in op.p["objetivos"]] or
            [c for c in entrada.cuerpos.values() if c.tipo == "solido"
             and c.id not in ocultos and c.componente not in ocultos])


def _se_mete(sesion, op):
    """operation="auto": ¿la extrusión (cuerpo nuevo) comparte volumen con `target` o con un sólido visible? La misma
    regla que el panel Extruir. Lo que no se puede calcular da False: si el paso falla, el error lo informa `_agregar`."""
    doc = sesion.doc
    entrada = doc.estado_en(doc.marcador)
    solidos = _solidos_auto(sesion, op)
    try:
        estado, _ = doc.previsualizar(op)
        formas = [c.forma for k, c in estado.cuerpos.items() if k not in entrada.cuerpos]
        return any(geo.solapan(f, c.forma) for f in formas for c in solidos)
    except Exception:  # noqa: BLE001 — ver el docstring
        return False


def _foto(sesion):
    return {c.id: c.forma for c in sesion.doc.estado_final.cuerpos.values()}


def _info_cuerpo(sesion, c):
    return {"id": c.id, "name": sesion.nombre_cuerpo(c),
            "volume": _r_chico(geo.volumen(c.forma)) if getattr(c, "tipo", "solido") == "solido" else None}


def _informe(sesion, op, antes, combina=False):
    """Paso creado y cuerpos que aparecieron, cambiaron o desaparecieron respecto de `antes` (`_foto`).
    Un cuerpo "modificado" es uno cuya forma recalculó el paso (trae también `previous_volume`). Con
    `combina` (join, cut, intersect) se avisa si ningún volumen cambió: la herramienta no tocó al objetivo."""
    cuerpos = sesion.doc.estado_final.cuerpos
    modificados = []
    for cid, c in cuerpos.items():
        if cid in antes and antes[cid] is not c.forma:
            info = _info_cuerpo(sesion, c)
            previo_solido = info["volume"] is not None and not isinstance(antes[cid], Malla)   # una malla no tiene volumen B-rep
            info["previous_volume"] = _r_chico(geo.volumen(antes[cid])) if previo_solido else None
            modificados.append(info)
    creados = [_info_cuerpo(sesion, c) for cid, c in cuerpos.items() if cid not in antes]
    quitados = [cid for cid in antes if cid not in cuerpos]
    if combina and not creados and not quitados and all(
            m["volume"] is not None and abs(m["volume"] - m["previous_volume"]) < 1e-6 * max(1.0, m["volume"])
            for m in modificados):
        sesion.avisar("La operación no cambió el volumen de ningún cuerpo: ¿la herramienta toca al objetivo?")
    return {"feature": {"id": op.id, "name": op.nombre, "type": op.TIPO}, "bodies_created": creados,
            "bodies_modified": modificados, "bodies_removed": quitados}


def _agregar(sesion, op, combina=False):
    antes = _foto(sesion)
    sesion.doc.agregar(op)
    return _informe(sesion, op, antes, combina)


def _nombrar(sesion, res, name):
    """B-23: nombra el cuerpo recién creado (el paso sigue con su nombre). Con varios no se repite el nombre."""
    if not name or not name.strip():
        return
    if len(res["bodies_created"]) != 1:
        sesion.avisar(f"«name» no se aplicó: el paso creó {len(res['bodies_created'])} cuerpos; usá rename.")
        return
    cuerpo = res["bodies_created"][0]
    sesion.doc.set_propiedad([cuerpo["id"]], "nombre", name.strip())
    cuerpo["name"] = name.strip()


def _ref_perfil(sop, perfil, br):
    return dict(OpExtrusion.referencia_perfil(perfil, br), tipo="perfil", boceto=sop.id)


def _numero_positivo(valor, que, minimo=0.0):
    """Medida en mm: mayor que `minimo` (0 por defecto) y de hasta 1.000.000 (1 km), como las cotas (B-53). Un texto
    que es un número limpio se valida acá (SUP-8: «tolerance: "0"» se colaba); una expresión de verdad la valida el
    núcleo al calcular el paso (y también le pone el tope de 1 km)."""
    from ..restricciones.boceto import MEDIDA_MAXIMA
    if isinstance(valor, str):
        try:
            valor = float(valor.strip())
        except ValueError:
            return                                       # expresión («espesor / 2»): la valida el núcleo
    if isinstance(valor, (int, float)) and not minimo < valor <= MEDIDA_MAXIMA:
        if minimo:
            raise error("INVALID_ARGUMENTS", f"{que} tiene que ser de más de {minimo:g} mm y de hasta 1.000.000 mm "
                                              f"(1 km) (recibió {valor:g}): menos que eso el kernel no lo distingue.")
        raise error("INVALID_ARGUMENTS", f"{que} tiene que ser mayor que 0 y de hasta 1.000.000 mm (1 km) "
                                          f"(recibió {valor:g}).")


def _exigir_instancias(total, que):
    """Tope de instancias de un patrón, antes de gastar un id (el núcleo lo vuelve a frenar en run_operation)."""
    from ..nucleo.solidos_crear import INSTANCIAS_MAXIMAS      # local: el núcleo se carga recién al calcular
    if total > INSTANCIAS_MAXIMAS:
        maximo, pedido = (f"{n:,}".replace(",", ".") for n in (INSTANCIAS_MAXIMAS, total))
        raise error("INVALID_ARGUMENTS", f"Un patrón admite como máximo {maximo} instancias, el original incluido "
                                         f"({que} = {pedido}).")


def _forma_del_objetivo(sesion, target):
    """Forma sobre la que medir el lado del material: el cuerpo de `target` si se dio, si no todos los sólidos
    (o None si no hay ninguno: no se invierte)."""
    if target is not None and (isinstance(target, str) and target.strip() or target):
        cuerpos = [sesion.cuerpo(x) for x in (target if isinstance(target, list) else [target])]
    else:
        cuerpos = [c for c in sesion.doc.estado_final.cuerpos.values() if getattr(c, "tipo", "solido") == "solido"]
    if not cuerpos:
        return None
    from ..nucleo import geometria as geo
    return geo.compuesto([c.forma for c in cuerpos]) if len(cuerpos) > 1 else cuerpos[0].forma


# ---------------------------------------------------------------- extrusión y revolución
def _avisar_curvas_sin_perfil(sesion, br, sop):
    """H-52: con profile="all" las curvas que no forman ninguna región cerrada quedan afuera; que no sea en silencio."""
    usadas = set().union(*(p.firma for p in br.perfiles))
    sueltas = sorted(i for i, c in br.boceto.curvas.items() if not c.construccion and i not in usadas)
    if sueltas:
        sesion.avisar(f"{len(sueltas)} curva(s) del boceto «{sop.nombre}» no cierran ninguna región y se ignoraron: "
                      f"{sueltas} (ids de get_sketch).")


@herramienta("extrude", "solido",
             "Extruye perfiles coplanares de uno (sketch y profile) o varios bocetos (profiles), o caras planas (faces). "
             "La distancia positiva sigue la normal del boceto (−Y en XZ); reverse la invierte. "
             "Con reverse vacío, cut entra hacia el material.",
             modifica=True)
def extrude(sesion, sketch: str | None = None, profile: Perfiles = 0, distance: Expr = "10 mm",
            operation: Literal["new_body", "new_component", "join", "cut", "intersect", "auto"] = "new_body",
            direction: Literal["one_side", "two_sides", "symmetric"] = "one_side", taper_angle: Expr = 0,
            target: Cuerpos | None = None, distance2: Expr | None = None, reverse: bool | None = None,
            faces: Cuerpos | None = None, thin: bool = False, wall_thickness: Expr | None = None,
            wall_location: Literal["side1", "side2", "center"] = "side1",
            start: Literal["profile_plane", "offset", "object"] = "profile_plane", start_offset: Expr = 0,
            start_object: str | None = None, symmetric_measure: Literal["total", "half"] = "total",
            extent: Literal["distance", "to_object", "all"] = "distance", to: str | None = None,
            to_mode: Literal["face", "adjacent", "body", "through"] = "face", to_offset: Expr = 0,
            taper_angle2: Expr | None = None, open_curves: list[int] | None = None, body: str | None = None,
            tangent_chain: bool = True,
            side2_extent: Literal["distance", "to_object", "all"] = "distance", side2_to: str | None = None,
            profiles: list[dict] | None = None, face_shape: Literal["curved", "flat"] = "curved",
            name: str | None = None):
    """
    sketch: id o nombre del boceto de los perfiles; vacío si el perfil son solo caras (faces) o si usás profiles.
    profile: perfil(es): índice (get_sketch los lista), lista de índices, "all", "largest", "text" (las letras de los textos, sin sus huecos), "text:<id>" o "sketch" (todos los perfiles sin esos huecos). Se ignora con open_curves.
    profiles: lista de perfiles coplanares, p. ej. [{"sketch": "A", "profile": 0}, {"sketch": "B", "profile": "all"}].
        sketch es id o nombre y profile usa las opciones de profile (0 por defecto). Sin sketch, profile ni open_curves externos.
    distance: distancia de extrusión: número en mm o expresión, p. ej. "espesor" o "2 * radio".
    operation: new_body, new_component (en un componente), join, cut, intersect o auto ("cut" si la extrusión comparte volumen con un sólido visible o con target; "join" si no se mete y el perfil es una cara (faces) de ese sólido; si no, "new_body"; apoyarse en una cara no cuenta).
    direction: lados de la extrusión.
    taper_angle: conicidad en grados (número o expresión): positivo ensancha hacia el final, negativo estrecha; 0 = recto.
    target: cuerpo(s) afectados por join, cut, intersect o auto (id o nombre); vacío = los sólidos visibles que toca (join: sin los que solo se apoyan).
    distance2: distancia del segundo lado con direction="two_sides"; vacío = igual a distance.
    reverse: true para extruir hacia el lado contrario de la normal del plano. Vacío = automático: un cut entra al
        material (sobre una cara, o con faces como único perfil, va contra la normal exterior; en un boceto flotante
        va hacia el lado que tiene material).
    faces: caras planas (selector o id de find_faces, o lista) usadas como perfil, solas o junto con los perfiles de boceto; tienen que ser coplanares. Con solo una cara: join la empuja hacia afuera; cut, hacia adentro (ver reverse).
    thin: true = extrusión delgada (pared de wall_thickness), no sólida.
    wall_thickness: espesor de la pared en mm (número o expresión); solo con thin. Vacío = el de la regla de
        plástico del componente (1 mm sin regla).
    wall_location: lado del contorno donde va la pared; solo con thin.
    start: dónde empieza: "profile_plane" (plano del perfil), "offset" (a start_offset) u "object" (en start_object).
    start_offset: desfase del inicio en mm según la dirección (número o expresión); con start=offset desde el perfil, con start=object desde el objeto.
    start_object: cara plana (selector o id) o plano de construcción donde empieza; con start=object.
    symmetric_measure: con direction=symmetric, "total" (distance es el largo total) o "half" (distance es la mitad, a cada lado).
    extent: hasta dónde llega: "distance" (distance), "to_object" (hasta to) o "all" (atraviesa todos los cuerpos; con one_side va hacia el lado donde hay cuerpos y, si hay de los dos, hacia el de reverse).
    to: con extent=to_object: cara (selector o id), plano o cuerpo hasta donde llega.
    to_mode: "face" (cara), "adjacent" (cara y vecinas), "body" (cuerpo) o "through" (atravesarlo).
    to_offset: desfase en mm sobre el «hasta» (positivo = más lejos); con extent=to_object.
    taper_angle2: conicidad del lado 2 en grados con direction=two_sides; vacío = la misma que taper_angle.
    side2_extent: extensión del lado 2 con direction=two_sides: distance (distance2), to_object (hasta side2_to) o all.
    side2_to: cara (selector o id), plano o cuerpo límite del lado 2; obligatorio con side2_extent=to_object. Usa to_mode y to_offset.
    open_curves: ids de curvas ABIERTAS de sketch (get_sketch) para extruir con thin=true; reemplazan a profile.
    tangent_chain: con open_curves, suma las curvas tangentes a cada una, también al recalcular.
    body: cuerpo donde se evalúan los selectores de faces, start_object, to y side2_to; vacío = el único cuerpo.
    face_shape: sobre cara curva: "curved" (envuelve el perfil) o "flat" (frente plano y lados paralelos; join o cut, una distancia).
    name: nombre del cuerpo nuevo (vacío = «CuerpoN»).
    """
    if sketch is None and profiles is None and not faces:
        raise error("INVALID_ARGUMENTS", "Falta el perfil: sketch (con profile), profiles (varios bocetos) o faces "
                                         "(caras planas).")
    auto = operation == "auto"
    if auto:
        operation = "new_body"
    if open_curves and not thin:
        raise error("INVALID_ARGUMENTS", "open_curves (curvas abiertas) necesita thin=true: una curva abierta solo se extruye con pared.")
    if open_curves and sketch is None:
        raise error("INVALID_ARGUMENTS", "open_curves necesita sketch: son curvas de ese boceto.")
    if thin and wall_thickness is not None:
        _numero_positivo(wall_thickness, "wall_thickness")
    sop = br = None
    grupos = []                                  # B-637: (sop, br, perfiles elegidos), uno por boceto
    if profiles is not None:
        if sketch is not None or profile != 0:
            raise error("INVALID_ARGUMENTS", "Usá sketch con profile, o profiles (varios bocetos), pero no los dos.")
        if not profiles:
            raise error("INVALID_ARGUMENTS", "profiles necesita al menos un elemento.")
        for item in profiles:
            if (not isinstance(item, dict) or set(item) - {"sketch", "profile"}
                    or not isinstance(item.get("sketch"), str) or not item["sketch"].strip()):
                raise error("INVALID_ARGUMENTS", "Cada elemento de profiles necesita un sketch (id o nombre) y admite "
                            "un profile opcional, p. ej. "
                            '{"sketch": "Boceto1", "profile": 0}.')
            sop_i, br_i = boceto_activo(sesion, item["sketch"])
            seleccion = item.get("profile", 0)
            elegidos = seleccionar_perfiles(br_i, sop_i, seleccion)
            if isinstance(seleccion, str) and seleccion.strip().casefold() == "all":
                _avisar_curvas_sin_perfil(sesion, br_i, sop_i)
            if sop is None:
                sop, br = sop_i, br_i
            grupos.append((sop_i, br_i, elegidos))
    elif sketch is not None:
        sop, br = boceto_activo(sesion, sketch)
        if not open_curves:
            elegidos = seleccionar_perfiles(br, sop, profile)
            if isinstance(profile, str) and profile.strip().casefold() == "all":
                _avisar_curvas_sin_perfil(sesion, br, sop)
            grupos.append((sop, br, elegidos))
    if reverse is None and br is not None:
        if operation == "cut" and sop.p.get("plano") == "cara":
            reverse = True                        # sobre una cara: entra al material (la normal mira afuera)
        elif operation == "cut" and direction == "one_side":
            # B-10: boceto flotante (p. ej. un plano de construcción por encima de la pieza): el cut va
            # hacia el lado que tiene material, no siempre hacia +normal.
            from .herramientas_modificar import _hacia_el_material
            forma = _forma_del_objetivo(sesion, target)
            if forma is not None and not _hacia_el_material(forma, br.plano.origen, br.plano.normal):
                reverse = True
    elif reverse is None and br is None and operation == "cut" and direction == "one_side":
        reverse = True                            # solo caras: su normal mira afuera, el cut entra al material
    from .herramientas_construccion import _referencia
    doc = sesion.doc
    p = {"boceto": sop.id if sop is not None else "",
         "perfiles": [(_ref_perfil(sop_i, x, br_i) if profiles is not None else OpExtrusion.referencia_perfil(x, br_i))
                      for sop_i, br_i, elegidos in grupos for x in elegidos],
         "distancia": texto_expr(distance),
         "operacion": "componente_nuevo" if operation == "new_component" else OPERACIONES[operation],
         "objetivos": _objetivos(sesion, "cut" if auto else "new_body" if operation == "new_component" else operation, target),
         "invertir": reverse,
         "conicidad": texto_expr(taper_angle),
         "conicidad2": texto_expr(taper_angle if taper_angle2 is None else taper_angle2)}
    if face_shape == "flat":
        if not any(br_i.envuelto for _sop, br_i, _elegidos in grupos):
            raise error("INVALID_ARGUMENTS", "face_shape=flat necesita un boceto sobre una cara curva.")
        p["forma_cara"] = "recto"
    if faces:
        from .herramientas_modificar import _refs
        p["caras"] = _refs(sesion, faces, "cara", body)[0]
    if thin:
        p.update(tipo="delgada", espesor=texto_expr(wall_thickness) if wall_thickness is not None else "",
                 ubicacion={"side1": "lado1", "side2": "lado2", "center": "centro"}[wall_location])
        if open_curves:
            for c in open_curves:
                if c not in br.boceto.curvas:
                    raise error("ENTITY_NOT_FOUND", f"El boceto «{sop.nombre}» no tiene la curva {c} (get_sketch las lista).")
            if tangent_chain:
                from ..restricciones.auto_candidatos import cadena_tangente_de
                open_curves = [x for c in open_curves for x in cadena_tangente_de(br.boceto, c)]
            p["curvas"] = [{"tipo": "curva_boceto", "boceto": sop.id, "curva": int(c)} for c in dict.fromkeys(open_curves)]
            p["cadena"] = tangent_chain
    if start == "offset":
        p.update(inicio="desfase", desfase_inicio=texto_expr(start_offset))
    elif start == "object":
        if start_object is None:
            raise error("INVALID_ARGUMENTS", "start=object necesita start_object (una cara plana o un plano).")
        p.update(inicio="objeto", inicio_objeto=_referencia(sesion, start_object, {"cara", "plano"}, body, "plano"),
                 desfase_inicio=texto_expr(start_offset))
    if extent == "to_object":
        if to is None:
            raise error("INVALID_ARGUMENTS", "extent=to_object necesita to (una cara, un plano o un cuerpo).")
        p.update(extension="objeto", hasta=_referencia(sesion, to, {"cara", "plano", "cuerpo"}, body),
                 hasta_modo={"face": "cara", "adjacent": "adyacentes", "body": "cuerpo", "through": "a_traves"}[to_mode],
                 desfase_hasta=texto_expr(to_offset))
    elif extent == "all":
        p["extension"] = "todo"
    if direction == "two_sides":
        p.update(direccion="dos_lados", distancia2=texto_expr(distance if distance2 is None else distance2))
        p["extension2"] = {"distance": "distancia", "to_object": "objeto", "all": "todo"}[side2_extent]
        if side2_extent == "to_object":
            if side2_to is None:
                raise error("INVALID_ARGUMENTS", "side2_extent=to_object necesita side2_to (el objeto límite del lado 2).")
            p.update(hasta2=_referencia(sesion, side2_to, {"cara", "plano", "cuerpo"}, body),
                     hasta_modo={"face": "cara", "adjacent": "adyacentes", "body": "cuerpo", "through": "a_traves"}[to_mode],
                     desfase_hasta=texto_expr(to_offset))
    elif direction == "symmetric":
        if symmetric_measure == "half":
            p.update(direccion="simetrica", simetrica=False, medida="mitad")
        else:
            p.update(direccion="simetrica", simetrica=True, medida="total")
    op = OpExtrusion(doc.nuevo_id(), nombre_nuevo(doc, "Extrusión", OpExtrusion), **p)
    if auto and _se_mete(sesion, op):
        op.p["operacion"] = "cortar"
        operation = "cut"
    elif auto and {r["cuerpo"] for r in op.p.get("caras") or []} & {c.id for c in _solidos_auto(sesion, op)}:
        op.p["operacion"] = "unir"               # B-338: nace de una cara del sólido y sale (como Fusion)
        operation = "join"
    resultado = _agregar(sesion, op, operation not in ("new_body", "new_component"))
    if operation == "new_component":
        from .herramientas_ensamble import info_componente
        resultado["component"] = info_componente(sesion, op.id)
    resultado["profiles_used"] = [br_i.perfiles.index(x) for _sop, br_i, elegidos in grupos for x in elegidos]
    if auto:
        resultado["operation"] = operation
    if operation in ("new_body", "auto"):
        _nombrar(sesion, resultado, name)
    return resultado


def _eje_revolucion(sesion, sop, br, axis, body=None):
    s = str(axis).strip().casefold()
    if s == "sketch_x" and br is not None:
        return {"eje": "u"}
    if s == "sketch_y" and br is not None:
        return {"eje": "v"}
    if s in ("x", "y", "z"):
        return {"eje_ref": {"tipo": "eje", "id": s.upper()}}
    if br is not None and s.isdigit() and int(s) in br.boceto.curvas and br.boceto.curvas[int(s)].tipo == "linea":
        return {"eje": str(int(s))}
    if isinstance(axis, dict) or (isinstance(axis, str) and not s.isdigit() and s not in ("sketch_x", "sketch_y")):
        # un eje de construcción, una arista recta, una cara cilíndrica o una línea de OTRO boceto
        from .herramientas_construccion import _eje_de_giro
        try:
            return {"eje_ref": _eje_de_giro(sesion, axis, body)}
        except ErrorAPI as e:
            if e.error_kind != "INVALID_ARGUMENTS":
                raise
    raise error("INVALID_AXIS", f"El eje '{axis}' no sirve para girar"
                + (f" el boceto «{sop.nombre}»" if sop is not None else "") +
                (": esa entidad no es una línea del boceto." if s.isdigit() else "."))


@herramienta("revolve", "solido",
             "Revoluciona perfiles de un boceto alrededor de un eje. axis: 'sketch_x' o 'sketch_y' (ejes del plano del "
             "boceto que pasan por su origen), 'x', 'y', 'z' (ejes del origen del diseño) o el id de una línea del "
             "boceto (get_sketch; puede ser de construcción); también un eje de construcción (id o nombre), una "
             "arista recta o una cara cilíndrica (selector o id de find_edges / find_faces) o una línea de OTRO boceto "
             "({\"sketch\": id, \"curve\": n}). El perfil no debe cruzar el eje; puede ser una cara plana (faces). angle "
             "acepta número (grados) o expresión. direction: one_side, two_sides (angle y angle2) o symmetric. to_object "
             "(Extent Type › To Object) gira el perfil hasta un vértice, un plano, una cara plana o un cuerpo en lugar "
             "de un ángulo (con two_sides, to_object2 es el del otro lado; no con symmetric). project_axis lleva el eje al "
             "plano del perfil (Project Axis). thin=true gira una pared de wall_thickness en vez del perfil macizo.",
             modifica=True)
def revolve(sesion, sketch: str | None = None, profile: Perfiles = 0, axis: int | str | dict | None = None,
            angle: Expr = "360 deg", operation: Operacion = "new_body",
            direction: Literal["one_side", "two_sides", "symmetric"] = "one_side",
            angle2: Expr | None = None, target: Cuerpos | None = None, reverse: bool = False,
            faces: Cuerpos | None = None, body: str | None = None, to_object: str | dict | list[float] | None = None,
            project_axis: bool = True, to_object2: str | dict | list[float] | None = None,
            name: str | None = None, thin: bool = False, wall_thickness: Expr | None = None,
            wall_location: Literal["side1", "side2", "center"] = "side1"):
    """
    sketch: id o nombre del boceto de los perfiles; vacío si el perfil son solo caras (faces).
    profile: perfil(es): índice, lista de índices, "all", "largest", "text", "text:<id>" o "sketch".
    axis: "sketch_x", "sketch_y", "x", "y", "z", el id de una línea del boceto, un eje de construcción (id o nombre), una arista recta o una cara cilíndrica (selector o id) o {"sketch": id, "curve": n} (línea de otro boceto).
    angle: ángulo de giro: número en grados o expresión, p. ej. "270 deg" o "giro".
    operation: "new_body", "join", "cut" o "intersect".
    direction: "one_side", "two_sides" o "symmetric" (el ángulo se reparte a los dos lados).
    angle2: ángulo del segundo lado con direction="two_sides"; vacío = igual a angle.
    target: cuerpo(s) afectados por join, cut o intersect (id o nombre); vacío = los sólidos visibles que toca (join: sin los que solo se apoyan).
    reverse: true para girar en el sentido contrario.
    faces: caras planas (selector o id de find_faces, o lista) usadas como perfil, solas o junto con los perfiles de sketch.
    body: cuerpo donde se evalúan los selectores de faces y de axis (arista o cara); vacío = el único cuerpo.
    to_object: vértice ([x, y, z] o selector), plano (XY/XZ/YZ o de construcción), cara plana (selector o id) o cuerpo (id o nombre) hasta donde gira el perfil; reemplaza a angle.
    project_axis: true proyecta el eje al plano del perfil (como el panel de Fusion, que lo trae encendido); false lo deja donde está.
    to_object2: con to_object y direction=two_sides, el objeto hasta donde gira el otro lado (mismos tipos que to_object).
    name: nombre del cuerpo nuevo (vacío = «CuerpoN»).
    thin: true = revolución delgada (gira una pared de wall_thickness sobre el contorno), no el perfil macizo.
    wall_thickness: espesor de la pared en mm (número o expresión); solo con thin. Vacío = el de la regla de
        plástico del componente (1 mm sin regla).
    wall_location: lado del contorno donde va la pared; solo con thin.
    """
    if thin and wall_thickness is not None:
        _numero_positivo(wall_thickness, "wall_thickness")
    if sketch is None and not faces:
        raise error("INVALID_ARGUMENTS", "Falta el perfil: sketch (con profile) o faces (caras planas).")
    sop = br = None
    perfiles = []
    if sketch is not None:
        sop, br = boceto_activo(sesion, sketch)
        perfiles = seleccionar_perfiles(br, sop, profile)
        if axis is None:                        # Fusion: la línea central del boceto es el eje
            centrales = [c.id for c in br.boceto.curvas.values() if c.eje and c.tipo == "linea"]
            if len(centrales) > 1:
                raise error("INVALID_AXIS", f"El boceto tiene {len(centrales)} líneas centrales ({centrales}): "
                            "indicá cuál es el eje con axis.")
            axis = centrales[0] if centrales else None
    if axis is None:
        raise error("INVALID_ARGUMENTS", "Falta axis: el eje de giro (o una línea central en el boceto).")
    doc = sesion.doc
    p = {"boceto": sop.id if sop is not None else "", "perfiles": [OpRevolucion.referencia_perfil(x, br) for x in perfiles],
         "angulo": texto_expr(angle), "operacion": OPERACIONES[operation],
         "objetivos": _objetivos(sesion, operation, target), "invertir": reverse}
    if faces:
        from .herramientas_modificar import _refs
        p["caras"] = _refs(sesion, faces, "cara", body)[0]
    p.update(_eje_revolucion(sesion, sop, br, axis, body))
    p["proyectar_eje"] = project_axis
    if to_object is not None:
        if direction == "symmetric":
            raise error("INVALID_ARGUMENTS", "to_object gira hasta el objeto de cada lado: usá one_side o two_sides.")
        if direction == "two_sides" and to_object2 is None:
            raise error("INVALID_ARGUMENTS", "Con to_object y direction=two_sides falta to_object2 (el objeto del otro lado).")
        from .herramientas_construccion import _referencia
        tipos = {"vertice", "punto", "punto_boceto", "plano", "cara", "cuerpo"}
        p.update(extension="objeto", hasta=_referencia(sesion, to_object, tipos, body))
        if direction == "two_sides":
            p["hasta2"] = _referencia(sesion, to_object2, tipos, body)
    if thin:
        p.update(tipo="delgada", espesor=texto_expr(wall_thickness) if wall_thickness is not None else "",
                 ubicacion={"side1": "lado1", "side2": "lado2", "center": "centro"}[wall_location])
    if direction == "two_sides":
        p.update(direccion="dos_lados", angulo2=texto_expr(angle if angle2 is None else angle2))
    elif direction == "symmetric":
        p["direccion"] = "simetrica"
    op = OpRevolucion(doc.nuevo_id(), nombre_nuevo(doc, "Revolución", OpRevolucion), **p)
    resultado = _agregar(sesion, op, operation != "new_body")
    if operation == "new_body":
        _nombrar(sesion, resultado, name)
    resultado["profiles_used"] = [br.perfiles.index(x) for x in perfiles] if br is not None else []
    return resultado


@herramienta("sweep", "solido",
             "Barre un perfil a lo largo de una ruta de otro boceto (o del mismo). La ruta es una cadena continua de "
             "curvas: path_curves da sus ids (get_sketch) o, vacío, se usan todas las curvas no de construcción del "
             "boceto de la ruta. El perfil tiene que estar en el plano perpendicular al inicio de la ruta. Opciones: "
             "faces (una cara plana como perfil), path_edges (aristas de un cuerpo como ruta, en lugar de path_sketch), "
             "rail_sketch y rail_curves (ruta + carril guía; rail_scale elige cómo sigue el perfil al carril: scale, "
             "stretch o none) y path_distance (fracción de la ruta que se barre, de 0 a 1). orientation=aligned mantiene "
             "el perfil con el eje align_axis como binormal (eje, arista recta, plano o cara plana). guide_surface (caras "
             "sobre las que va la ruta) es el tipo Ruta + Superficie guía: el perfil sigue la normal de la superficie. "
             "sweep_bodies barre un cuerpo sólido (Solid Sweep) en lugar de un perfil: lo que recorre el cuerpo al "
             "moverse a lo largo de la ruta (aproximado con copias del cuerpo: el borde de un barrido curvo queda "
             "escalonado). chain=true suma a cada arista de path_edges y a cada curva de path_sketch las que le siguen "
             "tangentemente (Chain Selection).",
             modifica=True)
def sweep(sesion, sketch: str | None = None, profile: Perfiles = 0, path_sketch: str | None = None,
          path_curves: list[int] | None = None,
          operation: Operacion = "new_body", orientation: Literal["perpendicular", "parallel", "aligned"] = "perpendicular",
          taper_angle: Expr = 0, twist_angle: Expr = 0, target: Cuerpos | None = None,
          faces: Cuerpos | None = None, path_edges: Cuerpos | None = None, rail_sketch: str | None = None,
          rail_curves: list[int] | None = None, rail_scale: Literal["scale", "stretch", "none"] = "scale",
          path_distance: Expr = 1, body: str | None = None, align_axis: str | dict | None = None,
          guide_surface: Cuerpos | None = None, sweep_bodies: Cuerpos | None = None, chain: bool = False,
          extent: Literal["perpendicular", "full"] = "perpendicular", rail_distance: Expr = 1,
          name: str | None = None):
    """
    sketch: id o nombre del boceto con el perfil; vacío si el perfil es una cara (faces).
    profile: perfil(es): índice, lista de índices, "all", "largest", "text", "text:<id>" o "sketch".
    path_sketch: id o nombre del boceto con la ruta; vacío si la ruta son aristas de un cuerpo (path_edges).
    path_curves: ids de las curvas de la ruta; vacío = todas las curvas no de construcción de path_sketch.
    operation: "new_body", "join", "cut" o "intersect".
    orientation: "perpendicular" (sigue la tangente), "parallel" (mantiene su orientación) o "aligned" (align_axis como binormal).
    align_axis: con orientation=aligned, el eje: eje de construcción, arista recta, plano o cara plana (id o selector).
    guide_surface: caras (selector o ids) sobre las que va la ruta; el perfil sigue su normal; sin carril ni torsión.
    taper_angle: ángulo de conicidad en grados.
    twist_angle: torsión total en grados (máximo ±3600; ±1800 en rutas cerradas; la ruta no puede tener esquinas).
    target: cuerpo(s) afectados por join, cut o intersect (id o nombre); vacío = los sólidos visibles que toca (join: sin los que solo se apoyan).
    faces: cara plana (selector o id de find_faces) usada como perfil, sola o junto con los perfiles de sketch.
    path_edges: aristas de un cuerpo (selector "edges:…" o ids de find_edges, o lista) como ruta continua, en lugar de path_sketch.
    rail_sketch: id o nombre del boceto del carril guía (tipo «ruta + carril»); vacío = sin carril.
    rail_curves: ids de las curvas del carril; vacío = todas las no de construcción.
    rail_scale: cómo sigue el perfil al carril: "scale", "stretch" o "none".
    extent: con rail_sketch: perpendicular (termina en un plano perpendicular a la ruta) o full (path_distance sobre la ruta y rail_distance sobre el carril); sin carril se ignora.
    rail_distance: con extent=full, fracción del carril que se usa, de 0 (sin incluir) a 1; sin carril se ignora.
    path_distance: fracción de la ruta que se barre (>0 hasta 1); 1 = toda.
    body: cuerpo donde se evalúan los selectores de faces y path_edges; vacío = el único cuerpo.
    sweep_bodies: cuerpo(s) (id o nombre) que se barren por la ruta (Solid Sweep) en vez de un perfil; sin carril, superficie guía, torsión ni conicidad.
    chain: true suma a cada arista de path_edges y a cada curva de path_sketch las que le siguen tangentemente (Chain Selection).
    name: nombre del cuerpo nuevo (vacío = «CuerpoN»).
    """
    cuerpos_barrido = _ids_cuerpos(sesion, sweep_bodies)
    if cuerpos_barrido and (sketch is not None or faces or rail_sketch is not None or guide_surface
                            or any(isinstance(x, (int, float)) and not isinstance(x, bool) and x
                                   for x in (twist_angle, taper_angle))):
        raise error("INVALID_ARGUMENTS", "sweep_bodies no se combina con perfil (sketch, faces), carril, superficie guía, "
                                         "torsión ni conicidad.")
    if sketch is None and not faces and not cuerpos_barrido:
        raise error("INVALID_ARGUMENTS", "Falta el perfil: sketch (con profile), faces (una cara plana) o sweep_bodies.")
    if path_sketch is None and not path_edges:
        raise error("INVALID_ARGUMENTS", "Falta la ruta: path_sketch (con path_curves) o path_edges (aristas de un cuerpo).")
    if path_sketch is not None and path_edges:
        raise error("INVALID_ARGUMENTS", "Pasá path_sketch o path_edges, no los dos.")
    if isinstance(path_distance, (int, float)) and not isinstance(path_distance, bool) and not 0 < path_distance <= 1:
        raise error("INVALID_ARGUMENTS", f"path_distance tiene que ser mayor que 0 y hasta 1 (recibió {path_distance}).")
    if rail_sketch is not None:
        distancia_carril = sesion.doc.parametros.evaluar(texto_expr(rail_distance), "escalar")
        if not 0 < distancia_carril <= 1:
            raise error("INVALID_ARGUMENTS", f"rail_distance tiene que ser mayor que 0 y hasta 1 (recibió {rail_distance}).")
    if isinstance(twist_angle, (int, float)) and not isinstance(twist_angle, bool):
        from ..nucleo.solidos_crear import TORSION_MAXIMA      # local: el núcleo se carga recién al calcular
        if not math.isfinite(twist_angle) or abs(twist_angle) > TORSION_MAXIMA:
            raise error("INVALID_ARGUMENTS", f"twist_angle admite como máximo ±{TORSION_MAXIMA:g}° "
                                             f"({TORSION_MAXIMA / 360:g} vueltas); recibió {twist_angle:g}°.")
    from .herramientas_modificar import _refs
    perfiles_refs = []
    if sketch is not None:
        sop, br = boceto_activo(sesion, sketch)
        perfiles_refs = [_ref_perfil(sop, x, br) for x in seleccionar_perfiles(br, sop, profile)]
    if faces:
        perfiles_refs += _refs(sesion, faces, "cara", body)[0]
    if path_edges:
        ruta = _refs(sesion, path_edges, "arista", body)[0]
    else:
        ruta = _curvas_de_boceto(sesion, path_sketch, path_curves, "la ruta")
    carril = _curvas_de_boceto(sesion, rail_sketch, rail_curves, "el carril") if rail_sketch is not None else []
    extra = {}
    if orientation == "aligned":
        if align_axis is None:
            raise error("INVALID_ARGUMENTS", "orientation=aligned necesita align_axis.")
        from .herramientas_construccion import _referencia as _ref_construccion
        extra["eje_alineado"] = _ref_construccion(sesion, align_axis, {"eje", "arista", "plano", "cara"}, body, "direccion")
    if guide_surface:
        if carril or (isinstance(twist_angle, (int, float)) and twist_angle):
            raise error("INVALID_ARGUMENTS", "guide_surface no se combina con carril ni con torsión.")
        extra["superficie_guia"] = _refs(sesion, guide_surface, "cara", body)[0]
    doc = sesion.doc
    op = OpBarrido(doc.nuevo_id(), nombre_nuevo(doc, "Barrido", OpBarrido), perfiles=perfiles_refs, ruta=ruta,
                   carril=carril, escala_carril={"scale": "escalar", "stretch": "estirar", "none": "ninguna"}[rail_scale],
                   extension="completa" if extent == "full" else "perpendicular",
                   distancia_carril=texto_expr(rail_distance) if carril else "1",
                   distancia=texto_expr(path_distance), **extra,
                   orientacion={"perpendicular": "perpendicular", "parallel": "paralela", "aligned": "alineada"}[orientation],
                   conicidad=texto_expr(taper_angle), torsion=texto_expr(twist_angle),
                   operacion=OPERACIONES[operation], objetivos=_objetivos(sesion, operation, target),
                   cuerpos=cuerpos_barrido, cadena=bool(chain))
    resultado = _agregar(sesion, op, operation != "new_body")
    if operation == "new_body":
        _nombrar(sesion, resultado, name)
    return resultado


def _curvas_de_boceto(sesion, boceto, curvas, que):
    """Referencias a curvas de un boceto: las `curvas` pedidas o, vacío, todas las que no son de construcción."""
    rop, rbr = boceto_activo(sesion, boceto)
    curvas3d = rbr.boceto.geo3d.get("curvas", {})        # las del Boceto 3D también sirven de ruta
    ids = list(curvas) if curvas else ([c.id for c in rbr.boceto.curvas.values() if not c.construccion]
                                       + [k for k, c in curvas3d.items() if not c["construccion"]])
    for cid in ids:
        if cid not in rbr.boceto.curvas and cid not in curvas3d:
            raise error("ENTITY_NOT_FOUND", f"El boceto «{rop.nombre}» no tiene la curva {cid}.")
    if not ids:
        raise error("ENTITY_NOT_FOUND", f"El boceto de {que} «{rop.nombre}» no tiene curvas.")
    return [{"tipo": "curva_boceto", "boceto": rop.id, "curva": cid} for cid in ids]


def _condicion_borde(cond, sesion=None, body=None):
    """{"type", "angle", "weight", "face"} de la API → la condición que guarda OpSolevacion."""
    if not isinstance(cond, dict) or set(cond) - {"type", "angle", "weight", "face"}:
        raise error("INVALID_ARGUMENTS", 'La condición de borde es {"type": "free" | "direction" | "tangent" | "smooth" | "point_tangent", "angle": '
                                         'grados, "weight": número, "face": cara (con tangent y smooth)}.')
    tipo = cond.get("type", "free")
    if tipo not in ("free", "direction", "tangent", "smooth", "point_tangent"):
        raise error("INVALID_ARGUMENTS", "type es free, direction, tangent, smooth o point_tangent.")
    angulo, peso = cond.get("angle", 0), cond.get("weight", 1)
    if isinstance(angulo, (int, float)) and angulo_sin_signo(angulo) >= 90:      # P-147: desde la normal, sin signo, da vueltas
        raise error("INVALID_ARGUMENTS", "angle se mide desde la normal de la sección: menos de 90 grados (el signo no cuenta, como Fusion).")
    if isinstance(peso, (int, float)) and peso <= 0:
        raise error("INVALID_ARGUMENTS", "weight tiene que ser positivo.")
    if isinstance(peso, (int, float)) and peso > PESO_MAXIMO:       # B-1451: igual que la solevación de superficie (B-1410)
        raise error("INVALID_ARGUMENTS", f"weight tiene que ser {PESO_MAXIMO:g} o menos.")
    salida = {"tipo": {"free": "libre", "direction": "direccion", "tangent": "tangente", "smooth": "suave",
                       "point_tangent": "punto_tangente"}[tipo],
              "angulo": texto_expr(angulo), "peso": texto_expr(peso)}
    if tipo in ("tangent", "smooth"):
        if cond.get("face") is None:
            raise error("INVALID_ARGUMENTS", f"{tipo} necesita face: la cara a la que la superficie es tangente (la sección "
                                             "está sobre su borde).")
        from .herramientas_modificar import _refs
        referencias, _ = _refs(sesion, cond["face"], "cara", body)
        if len(referencias) != 1:
            raise error("INVALID_ARGUMENTS", f"{tipo} necesita UNA cara y face eligió {len(referencias)}: afiná el selector.")
        salida["cara"] = referencias[0]
    elif "face" in cond:
        raise error("INVALID_ARGUMENTS", "face solo vale con type=tangent o smooth.")
    return salida


@herramienta("loft", "solido",
             "Solevación: un sólido que pasa por los perfiles de varios bocetos, en el orden dado (mínimo dos). "
             "profiles elige un perfil por boceto (índice o 'largest'); vacío = el perfil 0 de cada uno. ruled usa "
             "tramos rectos entre secciones y closed une la última con la primera. Opciones: sections (en lugar de "
             "sketches: cada sección es un perfil {\"sketch\", \"profile\"}, una cara o arista (selector o id), un "
             "vértice [x, y, z] o un punto de construcción: sirve para terminar en punta), rails (curvas guía: "
             "{\"sketch\", \"curve\"} o aristas) o center_line (una línea central), sin combinar las dos. start_condition y end_condition fijan cómo sale la "
             "superficie de la primera y la última sección: {\"type\": \"free\"} o {\"type\": \"direction\", \"angle\": "
             "grados desde la normal de la sección (0 = perpendicular, como Fusion; menos de 90; el signo no cuenta), \"weight\": 1} o {\"type\": \"tangent\" | \"smooth\", "
             "\"face\": cara, \"weight\": 1} (tangente a esa cara, que tiene la sección en su borde). Las condiciones se "
             "pueden usar con una guía, no con ruled ni closed; point_tangent no admite center_line. "
             "section_conditions pone una condición direction en secciones intermedias. "
             "smooth (G2) es como tangent y sigue también la curvatura de la cara. "
             "point_tangent (con weight) crea una cúpula en un extremo que es un punto; sin condición queda agudo.",
             modifica=True)
def loft(sesion, sketches: list[str] | None = None, profiles: list[int | str] | None = None,
         operation: Literal["new_body", "new_component", "join", "cut", "intersect"] = "new_body", ruled: bool = False,
         closed: bool = False, target: Cuerpos | None = None, sections: list[str | dict | list[float]] | None = None, rails: list[str | dict] | None = None,
         center_line: list[str | dict] | None = None, body: str | None = None, start_condition: dict | None = None,
         end_condition: dict | None = None, merge_tangent_edges: bool = False, section_conditions: dict | None = None,
         chain: bool = False,
         name: str | None = None):
    """
    sketches: ids o nombres de los bocetos, en el orden de las secciones; vacío si se da sections.
    profiles: un perfil por boceto (índice o "largest"); vacío = el perfil 0 de cada boceto.
    operation: "new_body", "new_component" (el sólido en un componente nuevo, en el mismo paso), "join", "cut" o "intersect".
    ruled: true para tramos rectos entre secciones; no con rails, center_line ni condiciones de borde.
    closed: true para cerrar el sólido uniendo la última sección con la primera.
    target: cuerpo(s) afectados por join, cut o intersect (id o nombre); vacío = los sólidos visibles que toca (join: sin los que solo se apoyan).
    sections: secciones en orden, en lugar de sketches: {"sketch": id, "profile": índice} (profile 0 por defecto), una cara o arista (selector o id de find_faces / find_edges), un vértice [x, y, z] o un punto de construcción (id o nombre). Mínimo dos.
    rails: curvas guía {"sketch": id, "curve": n} o aristas (selector o id), una por carril; cualquier cantidad de carriles.
    center_line: la línea central de la solevación: {"sketch": id, "curve": n} o aristas; no se combina con rails.
    body: cuerpo donde se evalúan los selectores de sections, rails y center_line; vacío = el único cuerpo.
    start_condition: condición de borde de la primera sección: {"type": "free" | "direction" | "tangent" | "smooth" | "point_tangent", "angle": grados desde la normal de la sección (0 = perpendicular, por defecto, como Fusion; menos de 90; el signo no cuenta), "weight": número (1 por defecto), "face": cara (selector o id; solo con tangent y smooth)}; point_tangent solo en un punto (cúpula; sin condición queda agudo).
    end_condition: lo mismo para la última sección.
    section_conditions: condiciones direction en secciones intermedias: {"2": {"type": "direction", "angle": 60}} (el número es la posición de la sección, 1 = la primera; no vale tangent).
    merge_tangent_edges: true une las caras tangentes (Tangent Edges › Merge), también las de aristas tangentes de los perfiles (misma cantidad en cada uno; con center_line, proporcionales).
    chain: true suma a cada arista de sections las que le siguen tangentes (Chain Selection).
    name: nombre del cuerpo nuevo (vacío = «CuerpoN»).
    """
    if rails and center_line:
        raise error("INVALID_ARGUMENTS", "Pasá rails (carriles) o center_line (línea central), no los dos.")
    if sections is None and sketches is None:
        raise error("INVALID_ARGUMENTS", "Falta indicar las secciones: sketches o sections.")
    if sections is not None and sketches is not None:
        raise error("INVALID_ARGUMENTS", "Pasá sketches o sections, no los dos.")
    from .herramientas_construccion import _referencia
    if sections is not None:
        if len(sections) < 2:
            raise error("INVALID_ARGUMENTS", "Una solevación necesita al menos dos secciones.")
        secciones = []
        for item in sections:
            if isinstance(item, dict) and "sketch" in item and set(item) <= {"sketch", "profile"}:
                sop, br = boceto_activo(sesion, item["sketch"])
                secciones.append(_ref_perfil(sop, seleccionar_perfiles(br, sop, item.get("profile", 0))[0], br))
            else:
                secciones.append(_referencia(sesion, item, {"cara", "arista", "curva_boceto", "vertice", "punto",
                                                             "punto_boceto"}, body))
    else:
        if len(sketches) < 2:
            raise error("INVALID_ARGUMENTS", "Una solevación necesita al menos dos bocetos.")
        if profiles is not None and len(profiles) != len(sketches):
            raise error("INVALID_ARGUMENTS", f"profiles tiene {len(profiles)} elementos y hay {len(sketches)} bocetos.")
        secciones = []
        for i, ref in enumerate(sketches):
            sop, br = boceto_activo(sesion, ref)
            secciones.append(_ref_perfil(sop, seleccionar_perfiles(br, sop, 0 if profiles is None else profiles[i])[0], br))
    guias = {k: [_referencia(sesion, r, {"arista", "curva_boceto"}, body) for r in lista]
             for k, lista in (("carriles", rails), ("linea_central", center_line)) if lista}
    for clave, cond, seccion in (("condicion_inicio", start_condition, secciones[0]),
                                 ("condicion_fin", end_condition, secciones[-1])):
        if cond is not None:
            condicion = _condicion_borde(cond, sesion, body)
            if condicion["tipo"] == "punto_tangente" and seccion["tipo"] not in ("punto", "punto_boceto", "vertice"):
                raise error("INVALID_ARGUMENTS", "point_tangent solo vale si la sección de ese extremo es un punto.")
            guias[clave] = condicion
    if section_conditions:
        n = len(secciones)
        medias = {}
        for k, cond in section_conditions.items():
            if not str(k).isdigit() or not 1 < int(k) < n:
                raise error("INVALID_ARGUMENTS", f"section_conditions: «{k}» no es una sección intermedia (de 2 a {n - 1}).")
            c = _condicion_borde(cond, sesion, body)
            if c["tipo"] not in ("libre", "direccion"):
                raise error("INVALID_ARGUMENTS", "section_conditions solo admite free y direction.")
            medias[str(int(k) - 1)] = c
        guias["condiciones_medias"] = medias
    guias["fusionar_tangentes"] = bool(merge_tangent_edges)
    guias["cadena"] = bool(chain)
    guias["condicion_exacta"] = True        # H-91: las condiciones fijan la derivada de salida, como la superficie
    doc = sesion.doc
    op = OpSolevacion(doc.nuevo_id(), nombre_nuevo(doc, "Solevación", OpSolevacion), secciones=secciones,
                      cerrada=closed, reglada=ruled,
                      operacion="componente_nuevo" if operation == "new_component" else OPERACIONES[operation],
                      objetivos=[] if operation == "new_component" else _objetivos(sesion, operation, target), **guias)
    resultado = _agregar(sesion, op, operation not in ("new_body", "new_component"))
    if operation == "new_body":
        _nombrar(sesion, resultado, name)
    if operation == "new_component":
        from .herramientas_ensamble import info_componente
        resultado["component"] = info_componente(sesion, op.id)
    return resultado


# ---------------------------------------------------------------- primitivas
def _plano_primitiva(sesion, plane, body=None):
    """Referencia del plano o la cara plana sobre la que se crea una primitiva (o {} si no se pidió)."""
    if plane is None:
        return {}
    from .herramientas_construccion import _referencia
    return {"plano": _referencia(sesion, plane, {"plano", "cara"}, body, "plano")}


def _primitiva(sesion, forma, base, medidas, x, y, z, operation, target, name=None, **extra):
    doc = sesion.doc
    objetivos = _objetivos(sesion, operation, target)
    if len(objetivos) > 1:
        sesion.avisar("Las primitivas solo aceptan un cuerpo en «target»: se usan los sólidos que toca.")
    p = {"forma": forma, "x": texto_expr(x), "y": texto_expr(y), "z": texto_expr(z),
         "operacion": OPERACIONES[operation], "objetivo": objetivos[0] if len(objetivos) == 1 else ""}
    p.update({k: texto_expr(v) for k, v in medidas.items()})
    p.update(extra)
    op = OpPrimitiva(doc.nuevo_id(), nombre_nuevo(doc, base, OpPrimitiva, lambda o: o.p["forma"] == forma), **p)
    res = _agregar(sesion, op, operation != "new_body")
    if operation == "new_body":
        _nombrar(sesion, res, name)
    return res


@herramienta("create_box", "solido",
             "Crea una caja alineada con los ejes. length es el tamaño en X, width en Y y height en Z (mm). (x, y, z) "
             "es el centro de la cara de abajo con anchor=center (por defecto), o la esquina mínima con anchor=corner. Medidas y posición "
             "aceptan expresiones con parámetros. En el timeline el paso guarda x, y, z con el mismo significado "
             "(caja_centrada) y edit_feature acepta length, width y height. Con plane la crea sobre un plano o una cara "
             "plana cualquiera, también inclinada.", modifica=True)
def create_box(sesion, length: Expr, width: Expr, height: Expr, x: Expr = 0, y: Expr = 0, z: Expr = 0,
               operation: Operacion = "new_body", target: Cuerpos | None = None, name: str | None = None,
               anchor: Literal["center", "corner"] = "center", plane: str | dict | None = None,
               body: str | None = None):
    """
    length: tamaño en X (mm, positivo).
    width: tamaño en Y (mm, positivo).
    height: tamaño en Z (mm, positivo).
    x: x del centro de la base o de la esquina mínima, según anchor (mm).
    y: y del centro de la base o de la esquina mínima, según anchor (mm).
    z: z de la base (mm).
    operation: "new_body", "join", "cut" o "intersect".
    target: cuerpo afectado por join, cut o intersect (id o nombre); vacío = los sólidos visibles que toca (join: sin los que solo se apoyan).
    name: nombre del cuerpo creado (vacío = el automático «CuerpoN»); solo con operation "new_body".
    anchor: "center" sitúa (x, y, z) en el centro de la base; "corner", en la esquina mínima (crece hacia +X, +Y, +Z).
    plane: plano (XY/XZ/YZ o de construcción) o cara plana (selector o id) sobre el que se crea; vacío = el mundo. Con plane, x e y son coordenadas en el plano, z la distancia sobre su normal (en XZ apunta a −Y) y la altura crece por la normal.
    body: cuerpo donde se evalúa el selector de plane; vacío = el único cuerpo.
    """
    for valor, que in ((length, "length"), (width, "width"), (height, "height")):
        _numero_positivo(valor, que)
    return _primitiva(sesion, "caja", "Caja", {"ancho": length, "largo": width, "alto": height},
                      x, y, z, operation, target, name, caja_centrada=anchor == "center",
                      **_plano_primitiva(sesion, plane, body))


def _radio_o_diametro(radio, diametro, nombre_radio, nombre_diametro):
    """El radio que guarda el paso, dado el radio o el diámetro (uno solo, como el campo Diámetro del panel de la
    app). Un diámetro numérico se guarda como su mitad; con parámetros, como «(expresión) / 2»."""
    if (radio is None) == (diametro is None):
        raise error("INVALID_ARGUMENTS", f"Indicá {nombre_radio} o {nombre_diametro} (uno solo).")
    if radio is not None:
        _numero_positivo(radio, nombre_radio)
        return radio
    _numero_positivo(diametro, nombre_diametro)
    return diametro / 2 if isinstance(diametro, (int, float)) else f"({diametro.strip()}) / 2"


@herramienta("create_cylinder", "solido",
             "Crea un cilindro con el eje en Z (con plane, sobre la normal de un plano o una cara cualquiera). (x, y, z) "
             "es el centro de la base; la altura crece hacia +Z. La medida va como radius o como diameter (uno solo).",
             modifica=True)
def create_cylinder(sesion, height: Expr, radius: Expr | None = None, x: Expr = 0, y: Expr = 0, z: Expr = 0,
                    operation: Operacion = "new_body", target: Cuerpos | None = None, diameter: Expr | None = None,
                    name: str | None = None, plane: str | dict | None = None, body: str | None = None):
    """
    height: altura en mm (positiva).
    radius: radio en mm (positivo). Alternativa: diameter.
    x: x del centro de la base (mm).
    y: y del centro de la base (mm).
    z: z de la base (mm).
    operation: "new_body", "join", "cut" o "intersect".
    target: cuerpo afectado por join, cut o intersect (id o nombre); vacío = los sólidos visibles que toca (join: sin los que solo se apoyan).
    diameter: diámetro en mm, en vez de radius (como el panel Cilindro de la app); el paso guarda la mitad.
    name: nombre del cuerpo creado (vacío = el automático «CuerpoN»); solo con operation "new_body".
    plane: plano (XY/XZ/YZ o de construcción) o cara plana (selector o id) sobre el que se crea; vacío = el mundo. Con plane, x e y son coordenadas en el plano, z la distancia sobre su normal (en XZ apunta a −Y) y el eje va por la normal.
    body: cuerpo donde se evalúa el selector de plane; vacío = el único cuerpo.
    """
    radio = _radio_o_diametro(radius, diameter, "radius", "diameter")
    _numero_positivo(height, "height")
    return _primitiva(sesion, "cilindro", "Cilindro", {"radio": radio, "alto": height}, x, y, z, operation, target,
                      name, **_plano_primitiva(sesion, plane, body))


@herramienta("create_sphere", "solido", "Crea una esfera. (x, y, z) es su centro. La medida va como radius o como "
             "diameter (uno solo).", modifica=True)
def create_sphere(sesion, radius: Expr | None = None, x: Expr = 0, y: Expr = 0, z: Expr = 0,
                  operation: Operacion = "new_body", target: Cuerpos | None = None, diameter: Expr | None = None,
                  name: str | None = None, plane: str | dict | None = None, body: str | None = None):
    """
    radius: radio en mm (positivo). Alternativa: diameter.
    x: x del centro (mm).
    y: y del centro (mm).
    z: z del centro (mm).
    operation: "new_body", "join", "cut" o "intersect".
    target: cuerpo afectado por join, cut o intersect (id o nombre); vacío = los sólidos visibles que toca (join: sin los que solo se apoyan).
    diameter: diámetro en mm, en vez de radius (como el panel Esfera de la app); el paso guarda la mitad.
    name: nombre del cuerpo creado (vacío = el automático «CuerpoN»); solo con operation "new_body".
    plane: plano (XY/XZ/YZ o de construcción) o cara plana (selector o id) sobre el que se crea; vacío = el mundo. Con plane, x e y son coordenadas en el plano, z la distancia sobre su normal (en XZ apunta a −Y) y el centro queda a esa altura.
    body: cuerpo donde se evalúa el selector de plane; vacío = el único cuerpo.
    """
    radio = _radio_o_diametro(radius, diameter, "radius", "diameter")
    return _primitiva(sesion, "esfera", "Esfera", {"radio": radio}, x, y, z, operation, target, name,
                      **_plano_primitiva(sesion, plane, body))


@herramienta("create_torus", "solido", "Crea un toroide con el eje en Z (con plane, sobre la normal de un plano o una cara cualquiera). "
             "(x, y, z) es su centro. Medidas como radios (major_radius, minor_radius) o diámetros (major_diameter, "
             "minor_diameter), uno de cada par. position pone el tubo adentro, centrado o afuera de ese círculo.",
             modifica=True)
def create_torus(sesion, major_radius: Expr | None = None, minor_radius: Expr | None = None, x: Expr = 0, y: Expr = 0,
                 z: Expr = 0, operation: Operacion = "new_body", target: Cuerpos | None = None,
                 major_diameter: Expr | None = None, minor_diameter: Expr | None = None, name: str | None = None,
                 plane: str | dict | None = None, body: str | None = None,
                 position: Literal["inside", "center", "outside"] = "center"):
    """
    major_radius: radio del círculo de referencia en mm (con position=center, del centro al centro del tubo); tiene que ser mayor que minor_radius.
    minor_radius: radio menor en mm (del tubo).
    x: x del centro (mm).
    y: y del centro (mm).
    z: z del centro (mm).
    operation: "new_body", "join", "cut" o "intersect".
    target: cuerpo afectado por join, cut o intersect (id o nombre); vacío = los sólidos visibles que toca (join: sin los que solo se apoyan).
    major_diameter: diámetro del círculo que recorre el centro del tubo, en vez de major_radius (panel Toroide).
    minor_diameter: diámetro del tubo, en vez de minor_radius.
    name: nombre del cuerpo creado (vacío = el automático «CuerpoN»); solo con operation "new_body".
    plane: plano (XY/XZ/YZ o de construcción) o cara plana (selector o id) sobre el que se crea; vacío = el mundo. Con plane, x e y son coordenadas en el plano, z la distancia sobre su normal (en XZ apunta a −Y) y el eje va por la normal.
    body: cuerpo donde se evalúa el selector de plane; vacío = el único cuerpo.
    position: inside (el tubo adentro del círculo), center (centrado, por defecto) u outside (afuera); Position de Fusion.
    """
    mayor = _radio_o_diametro(major_radius, major_diameter, "major_radius", "major_diameter")
    menor = _radio_o_diametro(minor_radius, minor_diameter, "minor_radius", "minor_diameter")
    return _primitiva(sesion, "toroide", "Toroide", {"radio_mayor": mayor, "radio_menor": menor},
                      x, y, z, operation, target, name, **_plano_primitiva(sesion, plane, body),
                      posicion_toroide={"inside": "interior", "center": "centro", "outside": "exterior"}[position])


# ---------------------------------------------------------------- booleanas, simetría, patrones, movimiento
@herramienta("boolean_operation", "solido",
             "Combina cuerpos: join (unir), cut (restar las herramientas al objetivo) o intersect (quedarse con lo "
             "común). El resultado queda en el cuerpo objetivo; las herramientas se consumen salvo keep_tools. "
             "print_clearance (solo cut) deja holgura de impresión 3D: corta con la herramienta agrandada (molde).",
             modifica=True)
def boolean_operation(sesion, target: str, tools: list[str], operation: Literal["join", "cut", "intersect"] = "join",
                      keep_tools: bool = False, print_clearance: Expr = 0,
                      other_part: Literal["printed", "metal"] = "printed"):
    """
    target: cuerpo objetivo (id o nombre).
    tools: cuerpos herramienta (ids o nombres). Si el objetivo es un sólido, tienen que ser sólidos: para partirlo con una superficie o una cara, split_body.
    operation: "join", "cut" o "intersect".
    keep_tools: true para conservar los cuerpos herramienta.
    print_clearance: solo con cut: mm por lado que se agranda la herramienta antes de cortar (el hueco queda con juego); "general" = la de Preferencias (impresion/holgura_mm). La herramienta conservada no cambia.
    other_part: con print_clearance="general": "printed" (la otra pieza también impresa: esta se lleva la mitad) o "metal" (la otra es metálica: esta se lleva la holgura entera). Con un número no cambia nada.
    """
    from .herramientas_modificar import _holgura_impresion
    if operation == "cut" and not isinstance(print_clearance, str) and not print_clearance >= 0:
        raise error("INVALID_ARGUMENTS", "print_clearance: la holgura no puede ser negativa.")      # B-1405
    holgura, otra = _holgura_impresion(print_clearance if operation == "cut" else 0, other_part)
    if operation != "cut" and print_clearance != 0:
        sesion.avisar("La holgura solo vale al cortar.")        # B-2591
    objetivo = sesion.cuerpo(target).id
    herramientas = list(dict.fromkeys(_ids_cuerpos(sesion, tools)))       # B-127: una herramienta repetida cuenta una vez
    doc = sesion.doc
    cuerpos = doc.estado_final.cuerpos
    # B-347: el aviso mide con OCC; con una malla se caía (TypeError) y la operación no llegaba a dar su error
    if operation == "join" and not any(isinstance(cuerpos[c].forma, Malla) for c in (objetivo, *herramientas)):
        # unir lo separado es válido (cuerpo de varios sólidos), pero casi siempre es un descuido
        unidos, pendientes = [cuerpos[objetivo].forma], list(herramientas)
        while pendientes:        # una herramienta que toca a otra ya unida también queda unida (A-B-C en fila)
            h = next((x for x in pendientes if any(geo.se_tocan(u, cuerpos[x].forma) for u in unidos)), None)
            if h is None:
                break
            unidos.append(cuerpos[h].forma)
            pendientes.remove(h)
        for h in pendientes:
            sesion.avisar(f"{cuerpos[h].nombre} no toca a {cuerpos[objetivo].nombre}: la unión deja un cuerpo con "
                          "piezas sueltas.")
    op = OpCombinar(doc.nuevo_id(), nombre_nuevo(doc, "Combinar", OpCombinar), objetivo=objetivo,
                    herramientas=herramientas, operacion=OPERACIONES[operation], mantener=keep_tools, holgura=holgura,
                    otra_pieza=otra)
    return _agregar(sesion, op, True)


@herramienta("mirror", "solido",
             "Refleja cuerpos respecto de un plano (origen, de construcción o una CARA PLANA de un cuerpo: selector o "
             "id de find_faces). Crea cuerpos nuevos, o con combine=true une cada reflejo a su cuerpo original. En vez "
             "de cuerpos puede reflejar caras (faces: cada reflejo queda como una superficie nueva), componentes "
             "(components: copias reflejadas) u operaciones del timeline (features: su herramienta se refleja y se "
             "aplica con la misma operación).", modifica=True)
def mirror(sesion, bodies: Cuerpos | None = None, plane: str = "YZ", combine: bool = False,
           plane_body: str | None = None, features: Pasos | None = None, faces: Elementos | None = None,
           components: list[str] | None = None,
           construction: list[str] | None = None, compute: Calculo = "identical"):
    """
    bodies: cuerpo(s) a reflejar (id o nombre).
    plane: plano de simetría: "XY", "XZ", "YZ", el id/nombre de un plano de construcción, o una cara plana (selector ">X" o id de find_faces).
    combine: true para unir el reflejo al cuerpo original en vez de crear un cuerpo nuevo (solo con bodies).
    plane_body: cuerpo donde se evalúa el selector de cara de plane; vacío = el único cuerpo.
    features: pasos anteriores del timeline (id o nombre) cuyo efecto se refleja en vez de cuerpos. No se combina con bodies.
    faces: caras a reflejar (selector, ids de find_faces o lista): cada reflejo queda como un cuerpo de superficie nuevo. No se combina con bodies, features ni components.
    components: componentes a reflejar (id o nombre): cada reflejo es un componente nuevo con copias reflejadas de sus cuerpos. No se combina con bodies, features ni faces.
    construction: planos, ejes o puntos de construcción a repetir (id o nombre): cada copia es una entidad nueva. No se combina con bodies, features, faces ni components.
    compute: cálculo de las copias de features (Compute Type): identical repite la herramienta del paso tal cual; optimized da el mismo resultado patroneando las caras de una copia (más rápido) y, si las copias no son intercambiables, como identical; adjust omite las copias cuya herramienta no toca al cuerpo.
    """
    objeto = _objeto_patron(sesion, bodies, features, False, combine, faces, components, construction, compute)
    ref = referencia_plano_o_cara(sesion, plane, plane_body)     # antes de gastar un id: si falla, el documento no cambia
    doc = sesion.doc
    op = OpSimetria(doc.nuevo_id(), nombre_nuevo(doc, "Simetría", OpSimetria), plano=ref,
                    combinar=combine and objeto["objeto"] == "cuerpos", **objeto)
    return _agregar_patron(sesion, op)


def _objeto_patron(sesion, bodies, features, lightweight, combine, faces=None, components=None, construction=None,
                   compute="identical"):
    """Lo que repite un patrón o una simetría, más el cálculo (Compute Type) cuando son operaciones."""
    objeto = _objeto_patron_tipos(sesion, bodies, features, lightweight, combine, faces, components, construction)
    if compute != "identical":
        if objeto["objeto"] != "operaciones":
            raise error("INVALID_ARGUMENTS", "compute solo vale con features (operaciones del timeline).")
        objeto["calculo"] = {"optimized": "optimizado", "adjust": "ajustar"}[compute]
    return objeto


def _objeto_patron_tipos(sesion, bodies, features, lightweight, combine, faces, components, construction):
    """objeto, cuerpos y pasos de un patrón: cuerpos (bodies), operaciones del timeline (features), caras (faces) o
    componentes (components). `ligeras` solo tiene sentido con cuerpos y sin combine (las copias unidas al original
    no quedan como instancias)."""
    from ..timeline.ops_solido import TIPOS_REPETIBLES
    ids = _ids_cuerpos(sesion, bodies)
    pasos = [sesion.paso(f) for f in _lista(features)]
    if construction is not None:
        if ids or pasos or faces is not None or components is not None:
            raise error("INVALID_ARGUMENTS", "Un patrón repite cuerpos (bodies), operaciones (features), caras (faces), "
                                             "componentes (components) o geometría de construcción (construction): una sola cosa.")
        if lightweight or combine:
            raise error("INVALID_ARGUMENTS", "lightweight y combine son para cuerpos (bodies): la geometría de "
                                             "construcción deja entidades nuevas.")
        from .herramientas_construccion import _referencia
        refs = [_referencia(sesion, c, {"plano", "eje", "punto"}) for c in _lista(construction)]
        if not refs:
            raise error("INVALID_ARGUMENTS", "Indicá al menos un plano, eje o punto en 'construction'.")
        return {"objeto": "construccion", "construccion": refs}
    if faces is not None or components is not None:
        if ids or pasos or (faces is not None and components is not None):
            raise error("INVALID_ARGUMENTS", "Un patrón repite cuerpos (bodies), operaciones (features), caras (faces) "
                                             "o componentes (components): una sola cosa.")
        if lightweight or combine:
            raise error("INVALID_ARGUMENTS", "lightweight y combine son para cuerpos (bodies): las caras dejan "
                                             "superficies nuevas y los componentes, componentes nuevos.")
        if faces is not None:
            from .herramientas_modificar import _refs
            return {"objeto": "caras", "caras": _refs(sesion, faces, "cara", None)[0]}
        estado = sesion.doc.estado_final
        from ..timeline.ops_ensamblar import componente_por_ref
        lista = _lista(components)
        ids_comp = []
        for c in lista:
            k = componente_por_ref(estado, c)
            if k is None:
                raise error("ENTITY_NOT_FOUND", f"No hay un componente «{c}».", "get_assembly lista los componentes.")
            ids_comp.append(k)
        if not ids_comp:
            raise error("INVALID_ARGUMENTS", "Indicá al menos un componente en 'components'.")
        return {"objeto": "componentes", "componentes": ids_comp}
    if lightweight and pasos:
        raise error("INVALID_ARGUMENTS", "lightweight (copias ligeras) es para cuerpos (bodies): las operaciones "
                                         "(features) no se pueden instanciar.")
    if lightweight and combine:
        sesion.avisar("lightweight se ignora con combine: las copias se unen al original y no quedan como instancias.")
    if ids and pasos:
        raise error("INVALID_ARGUMENTS", "Un patrón repite cuerpos (bodies) u operaciones (features), no las dos cosas.")
    if not ids and not pasos:
        raise error("INVALID_ARGUMENTS", "Indicá al menos un cuerpo en 'bodies', una operación del timeline en "
                                         "'features', caras en 'faces' o componentes en 'components'.")
    doc = sesion.doc
    for op in pasos:
        if doc.indice(op.id) >= doc.marcador:
            raise error("INVALID_ARGUMENTS", f"El paso «{op.nombre}» está después del marcador del timeline: no se "
                                             "puede repetir desde acá.")
        if op.TIPO not in TIPOS_REPETIBLES or (op.TIPO in ("patron", "multitransformar")
                                               and op.p.get("objeto") != "operaciones"):
            raise error("INVALID_ARGUMENTS", f"El paso «{op.nombre}» ({op.ETIQUETA}) no deja una herramienta para "
                        "repetir.", "Se repiten los pasos que cortan, unen o crean con una herramienta: "
                        + ", ".join(TIPOS_REPETIBLES) + " (patrones y multitransformaciones, solo de operaciones).",
                        "Para repetir un cuerpo entero usá bodies.")
        if op.p.get("operacion") == "intersecar":
            raise error("INVALID_ARGUMENTS", f"El paso «{op.nombre}» interseca: repetirlo dejaría solo lo común a todas "
                                             "las copias. Se repiten los que cortan, unen o crean un cuerpo nuevo.")
    return {"objeto": "operaciones" if pasos else "cuerpos", "cuerpos": ids, "pasos": [o.id for o in pasos]}


def _agregar_patron(sesion, op):
    return _agregar(sesion, op, op.p["objeto"] == "operaciones")


_DOC_FACES = ("    faces: caras a repetir (selector, ids de find_faces o lista): cada copia queda como un cuerpo de superficie "
              "nuevo. No se combina con bodies, features ni components.\n")
_DOC_COMPONENTS = ("    components: componentes a repetir (id o nombre): cada copia es un componente nuevo con copias de sus "
                   "cuerpos. No se combina con bodies, features ni faces.\n")


def _dir_patron(sesion, valor, que, body=None):
    """Dirección o eje de un patrón: "x", "y", "z" (ejes del origen) o un eje de construcción, una arista recta, una
    cara plana (su normal) o un plano (selector, id o nombre)."""
    texto = str(valor).strip()
    if texto.lower() in ("x", "y", "z"):
        return {"tipo": "eje", "id": texto.upper()}
    from .herramientas_construccion import _referencia
    return _referencia(sesion, valor, {"eje", "arista", "curva_boceto", "cara", "plano"}, body, "direccion")


def _extremos(n, simetrico, de_mas=1):
    """(primer, último) paso desde el original de un patrón de n instancias, como `solidos_crear._indices`."""
    if not simetrico:
        return 0, n - 1
    menos = (n - 1) // 2
    return (-menos, n - 1 - menos) if de_mas > 0 else (menos + 1 - n, menos)


def _suprimir(suppress, limite, simetrico=False, que="suppress", de_mas=0):
    """Índices de copia a suprimir (0 = el original no se puede suprimir): enteros de 1 a limite − 1; con simetría
    también sus opuestos (−1 es la primera copia hacia el otro lado). Con `de_mas` (ver `_extremos`), limite es el total
    y el índice tiene que caer en el reparto a los dos lados."""
    if not suppress:
        return []
    if limite <= 1:
        raise error("INVALID_ARGUMENTS", f"{que}: no hay copias para suprimir (con una sola instancia solo existe el original).")
    primero, ultimo = _extremos(limite, simetrico, de_mas) if de_mas else (1 - limite if simetrico else 0, limite - 1)
    rango = (f"de {primero} a {ultimo}" if simetrico and de_mas else
             f"de 1 a {limite - 1}{' (o negativo, hacia el otro lado)' if simetrico else ''}")
    for i in suppress:
        if isinstance(i, bool) or not isinstance(i, int) or i == 0 or not primero <= i <= ultimo:
            raise error("INVALID_ARGUMENTS", f"{que}: cada índice es un entero {rango}; el original, 0, no se suprime: "
                        f"llegó {i!r}.")
    return sorted(set(suppress))


def _suprimir_rect(suppress, n1, n2, sim1, sim2, hay_dir2):
    """Copias a suprimir del patrón rectangular: pares [i, j] (pasos desde el original en cada dirección; con
    simetría hay negativos) o un entero i (= [i, 0], la primera fila, como en las recetas viejas)."""
    if not suppress:
        return []
    salida = []
    for s in suppress:
        par = [s, 0] if isinstance(s, int) and not isinstance(s, bool) else s
        if (not isinstance(par, (list, tuple)) or len(par) != 2
                or any(isinstance(x, bool) or not isinstance(x, int) for x in par)):
            raise error("INVALID_ARGUMENTS", f"suppress: cada copia es un entero i o un par [i, j]: llegó {s!r}.")
        i, j = par
        if (i, j) == (0, 0):
            raise error("INVALID_ARGUMENTS", "suppress: el original, [0, 0], no se puede suprimir.")
        (i0, i1), (j0, j1) = _extremos(n1, sim1), _extremos(n2 if hay_dir2 else 1, sim2)
        if not (i0 <= i <= i1 and j0 <= j <= j1):
            raise error("INVALID_ARGUMENTS", f"suppress: la copia {list(par)} no existe en el patrón (i va de {i0} a "
                                             f"{i1}; j, de {j0} a {j1}).")
        if list(par) not in salida:
            salida.append(list(par))
    return salida


@herramienta("realize_copies", "solido",
             "Vuelve copias de verdad las copias ligeras (instancias) de un patrón o de Mover/copiar («Realizar "
             "instancias» de Plasticity): cada copia pasa a tener su propia geometría y deja de seguir a la original. "
             "Las posiciones y los volúmenes no cambian. Falla con INVALID_ARGUMENTS si el paso no tiene copias "
             "ligeras (lightweight=true en el patrón o en move_body).", modifica=True)
def realize_copies(sesion, feature: str):
    """
    feature: id (p. ej. "op3") o nombre del paso (patrón, multitransformación o mover) con copias ligeras.
    """
    op = sesion.paso(feature)
    clave = "ligera" if op.TIPO == "mover" else "ligeras"
    sin_copias = op.p.get("combinar") if op.TIPO != "mover" else not op.p.get("copiar")   # unidas al original / sin copia
    if clave not in op.PARAMS or not op.p.get(clave) or sin_copias:
        raise error("INVALID_ARGUMENTS", f"El paso «{op.nombre}» ({op.TIPO}) no tiene copias ligeras.",
                    "Las crean los patrones y la multitransformación con lightweight=true, y move_body con "
                    "copy=true y lightweight=true.")
    nueva = op.copia()
    nueva.p[clave] = False
    antes = _foto(sesion)
    sesion.doc.reemplazar(op.id, nueva)
    resultado = _informe(sesion, nueva, antes)
    propios = f"{nueva.id}.c"      # los cuerpos de otro paso que siguen a estos (otro patrón) cambian de forma pero no son copias de acá
    resultado["realized"] = sum(1 for c in resultado["bodies_modified"] + resultado["bodies_created"]
                                if c["id"].startswith(propios))
    return resultado


@herramienta("rectangular_pattern", "solido",
             "Patrón rectangular de cuerpos (bodies) o de operaciones del timeline (features: un agujero, una "
             "extrusión que corta… se repiten sobre la pieza, como el patrón de features de Fusion): copias en una o "
             "dos direcciones (ejes del origen), con la separación entre copias consecutivas. Con bodies las copias "
             "son cuerpos nuevos (o se unen al original con combine). Cantidades incluyen el original.", modifica=True)
def rectangular_pattern(sesion, bodies: Cuerpos | None = None, x_count: int = 1, x_spacing: Expr = "10 mm",
                        y_count: int = 1, y_spacing: Expr = "10 mm", axis1: str = "x",
                        axis2: str = "y", combine: bool = False, features: Pasos | None = None,
                        faces: Elementos | None = None, components: list[str] | None = None,
                        construction: list[str] | None = None, compute: Calculo = "identical",
                        lightweight: bool = False, distribution: Literal["spacing", "extent"] = "spacing",
                        symmetric: bool = False, suppress: list[int | list[int]] | None = None,
                        body: str | None = None, symmetric2: bool | None = None, plane2: str | None = None):
    """
    bodies: cuerpo(s) a repetir (id o nombre).
    plane2: plano de referencia de la dirección 2 derivada (plano, cara plana; id, nombre o selector): con él axis2 se ignora y la dirección 2 es la perpendicular a la 1 dentro de ese plano (como el diálogo con la dirección 2 vacía). None = la dirección 2 es axis2.
    x_count: cantidad de instancias en la dirección 1, original incluido (1 = sin copias; x_count × y_count ≤ 10.000).
    x_spacing: separación entre instancias consecutivas en la dirección 1 (mm o expresión). Se guarda como d1 con distribucion="espaciado": edit_feature d1 sigue siendo la separación.
    y_count: cantidad de instancias en la dirección 2, original incluido (x_count × y_count ≤ 10.000).
    y_spacing: separación entre instancias consecutivas en la dirección 2 (se guarda como d2).
    axis1: dirección 1: "x", "y", "z", o un eje de construcción (id o nombre), una arista recta, una cara plana (su normal) o un plano (selector o id).
    axis2: dirección 2 (mismas formas que axis1).
    distribution: "spacing" (x_spacing e y_spacing son la separación entre copias consecutivas) o "extent" (son la distancia TOTAL de la primera a la última).
    symmetric: true reparte las copias de la dirección 1 a los dos lados del original, como Fusion: x_count sigue siendo el total con el original (si es par, la de más va al lado +) y con distribution=extent la medida es por lado (3 en 100: −100, 0, +100); si symmetric2 no se indica, vale también para la dirección 2.
    symmetric2: simetría de la dirección 2 por separado (true o false); None = la misma que symmetric.
    suppress: copias a suprimir: pares [i, j] con los pasos desde el original en la dirección 1 y la 2 (con simetría hay negativos, hacia el otro lado) o un entero i (= [i, 0], la primera fila). Cada identificador sigue a SU copia aunque cambien las cantidades o distancias; el original, [0, 0], no se puede suprimir.
    body: cuerpo donde se evalúan los selectores de axis1 y axis2; vacío = el único cuerpo.
    combine: true para unir las copias al cuerpo original (solo con bodies).
    features: pasos anteriores del timeline (id o nombre) cuyo efecto se repite en vez de cuerpos: su herramienta (el agujero, la extrusión que corta o une…) se copia y se aplica con la misma operación a los mismos cuerpos, como el patrón de features de Fusion. No se combina con bodies.
    faces: caras a repetir (selector, ids de find_faces o lista): cada copia queda como un cuerpo de superficie nuevo. No se combina con bodies, features ni components.
    components: componentes a repetir (id o nombre): cada copia es un componente nuevo con copias de sus cuerpos. No se combina con bodies, features ni faces.
    construction: planos, ejes o puntos de construcción a repetir (id o nombre): cada copia es una entidad nueva. No se combina con bodies, features, faces ni components.
    compute: cálculo de las copias de features (Compute Type): identical repite la herramienta del paso tal cual; optimized da el mismo resultado patroneando las caras de una copia (más rápido) y, si las copias no son intercambiables, como identical; adjust omite las copias cuya herramienta no toca al cuerpo.
    lightweight: true hace copias ligeras (instancias): comparten la geometría del original, cada una con su propia posición, y editar la original las cambia a todas. Solo con bodies y sin combine; realize_copies las vuelve copias de verdad.
    """
    objeto = _objeto_patron(sesion, bodies, features, lightweight, combine, faces, components, construction, compute)
    if x_count < 1 or y_count < 1:
        raise error("INVALID_ARGUMENTS", "x_count e y_count tienen que ser 1 o más.")
    if x_count == 1 and y_count == 1:
        raise error("INVALID_ARGUMENTS", "Con x_count = 1 e y_count = 1 el patrón no crea copias.")
    if y_count > 1 and plane2 is None and str(axis1).strip().lower() == str(axis2).strip().lower():
        raise error("INVALID_ARGUMENTS", "axis1 y axis2 tienen que ser direcciones distintas.")
    sim2 = symmetric if symmetric2 is None else bool(symmetric2)
    _exigir_instancias(x_count * y_count, "x_count × y_count")
    dir1 = _dir_patron(sesion, axis1, "axis1", body)
    dir2 = _dir_patron(sesion, axis2, "axis2", body) if y_count > 1 and plane2 is None else None
    plano2 = _dir_patron(sesion, plane2, "plane2", body) if plane2 is not None and y_count > 1 else None
    doc = sesion.doc
    op = OpPatron(doc.nuevo_id(), nombre_nuevo(doc, "Patrón rectangular", OpPatron,
                                               lambda o: o.p["forma_patron"] == "rectangular"),
                  forma_patron="rectangular", dir1=dir1, n1=x_count, d1=texto_expr(x_spacing), dir2=dir2,
                  n2=y_count, d2=texto_expr(y_spacing),
                  distribucion="espaciado" if distribution == "spacing" else "extension", simetrico=bool(symmetric),
                  simetrico2=None if symmetric2 is None else bool(symmetric2),
                  dir2_derivada=plano2 is not None, plano_dir2=plano2,
                  suprimir=_suprimir_rect(suppress, x_count, y_count, bool(symmetric), sim2, y_count > 1),
                  combinar=combine, ligeras=lightweight and not combine, **objeto)
    return _agregar_patron(sesion, op)


@herramienta("circular_pattern", "solido",
             "Patrón circular de cuerpos (bodies) o de operaciones del timeline (features) alrededor de un eje del "
             "origen (x, y o z). Con 360° las copias se reparten en toda la vuelta; con menos, entre el original y el "
             "ángulo total. count incluye el original.", modifica=True)
def circular_pattern(sesion, count: int, bodies: Cuerpos | None = None, axis: str = "z",
                     total_angle: Expr = 360, combine: bool = False, features: Pasos | None = None,
                     faces: Elementos | None = None, components: list[str] | None = None,
                     construction: list[str] | None = None, compute: Calculo = "identical",
                     lightweight: bool = False, distribution: Literal["extent", "spacing", "full", "partial", "symmetric"] = "extent",
                     symmetric: bool = False, suppress: list[int] | None = None, body: str | None = None):
    """
    count: cantidad de instancias, original incluido (2 a 10.000).
    bodies: cuerpo(s) a repetir (id o nombre).
    axis: eje de giro: "x", "y", "z", o un eje de construcción (id o nombre), una arista recta o una cara cilíndrica (selector o id).
    total_angle: ángulo en grados (número o expresión): con distribution=extent, el total (360 = vuelta completa); con spacing, el ángulo entre copias consecutivas.
    combine: true para unir las copias al cuerpo original (solo con bodies).
    features: pasos anteriores del timeline (id o nombre) cuyo efecto se repite en vez de cuerpos (agujeros, cortes…; ver rectangular_pattern). No se combina con bodies.
    faces: caras a repetir (selector, ids de find_faces o lista): cada copia queda como un cuerpo de superficie nuevo. No se combina con bodies, features ni components.
    components: componentes a repetir (id o nombre): cada copia es un componente nuevo con copias de sus cuerpos. No se combina con bodies, features ni faces.
    construction: planos, ejes o puntos de construcción a repetir (id o nombre): cada copia es una entidad nueva. No se combina con bodies, features, faces ni components.
    compute: cálculo de las copias de features (Compute Type): identical repite la herramienta del paso tal cual; optimized da el mismo resultado patroneando las caras de una copia (más rápido) y, si las copias no son intercambiables, como identical; adjust omite las copias cuya herramienta no toca al cuerpo.
    lightweight: true hace copias ligeras (instancias): comparten la geometría del original, cada una con su propia posición, y editar la original las cambia a todas. Solo con bodies y sin combine; realize_copies las vuelve copias de verdad.
    distribution: "full" (360° sin repetir el cierre; total_angle no se usa), "partial" (total_angle es el ángulo TOTAL entre el original y la última copia, a un lado), "symmetric" (count es el total con el original, repartido a los dos lados dentro de total_angle) o, como antes, "extent" (como partial, o symmetric con symmetric=true) y "spacing" (total_angle es el ángulo entre copias consecutivas).
    symmetric: true reparte las copias a los dos lados del original (con extent o spacing), como distribution="symmetric": count es el total con el original y total_angle, el ángulo total (3 en 90°: −45, 0, +45; si count es par, la de más va al lado −: 4 en 90°: −60, −30, 0, +30).
    suppress: copias a suprimir por su posición (1 a count−1; 0 es el original; con symmetric también negativos, hacia el otro lado).
    body: cuerpo donde se evalúan los selectores de axis; vacío = el único cuerpo.
    """
    objeto = _objeto_patron(sesion, bodies, features, lightweight, combine, faces, components, construction, compute)
    if count < 2:
        raise error("INVALID_ARGUMENTS", "count tiene que ser 2 o más (el original cuenta).")
    simetrico = bool(symmetric) or distribution == "symmetric"
    _exigir_instancias(count, "count")
    eje = _dir_patron(sesion, axis, "axis", body)
    doc = sesion.doc
    op = OpPatron(doc.nuevo_id(), nombre_nuevo(doc, "Patrón circular", OpPatron,
                                               lambda o: o.p["forma_patron"] == "circular"),
                  forma_patron="circular", eje=eje, n=count, angulo=texto_expr(360 if distribution == "full" else total_angle),
                  distribucion={"extent": "extension", "spacing": "espaciado", "full": "completo", "partial": "parcial",
                                "symmetric": "simetrico"}[distribution],
                  simetrico=bool(symmetric) and distribution in ("extent", "spacing"),
                  suprimir=_suprimir(suppress, count, simetrico, de_mas=-1), combinar=combine,
                  ligeras=lightweight and not combine, **objeto)
    return _agregar_patron(sesion, op)


def _xyz_api(valores, que):
    if not isinstance(valores, (list, tuple)) or len(valores) != 3:
        raise error("INVALID_ARGUMENTS", f"{que} tiene que ser [x, y, z] (3 valores): recibió {valores!r}.")
    return [texto_expr(v) for v in valores]


def _params_puntos(sesion, points, sketch, reference, point_refs=None, reference_point=None, body=None):
    """Parámetros del Patrón en puntos: coordenadas (points), vértices o puntos de construcción (point_refs), los
    puntos sueltos de un boceto (sketch) y la referencia (reference [x, y, z] o reference_point asociativo)."""
    from .herramientas_construccion import _PUNTO, _referencia
    coordenadas = [_xyz_api(p, f"points[{i}]") for i, p in enumerate(points or [])]
    puntos = [_referencia(sesion, p, _PUNTO, body) for p in point_refs or []]
    if sketch is not None:
        sop, br = boceto_activo(sesion, sketch)
        en_curvas = {i for c in br.boceto.curvas.values() for i in c.puntos()}
        if not [i for i in br.boceto.puntos if i not in en_curvas]:
            raise error("ENTITY_NOT_FOUND", f"El boceto «{sop.nombre}» no tiene puntos sueltos (puntos que no son de "
                                            "ninguna curva).", "Dibujalos con draw_point.")
        puntos.append({"tipo": "boceto", "boceto": sop.id})
    if not coordenadas and not puntos:
        raise error("INVALID_ARGUMENTS", "Indicá los puntos: coordenadas en 'points', vértices o puntos de construcción "
                                         "en 'point_refs' y/o un boceto con puntos sueltos en 'sketch'.")
    if reference is not None and reference_point is not None:
        raise error("INVALID_ARGUMENTS", "Pasá reference o reference_point, no los dos.")
    salida = {"forma_patron": "puntos", "coordenadas": coordenadas, "puntos": puntos,
              "referencia_xyz": _xyz_api(reference, "reference") if reference is not None else []}
    if reference_point is not None:
        salida["referencia"] = _referencia(sesion, reference_point, _PUNTO | {"punto_boceto"}, body)
    return salida


ESPACIADOS = {"extent": "extension", "spacing": "espaciado"}
ORIENTACIONES = {"identical": "identica", "path_direction": "direccion_ruta"}


def _params_ruta(sesion, path_sketch, path_curves, count, distance, spacing_mode, start, orientation, twist, symmetric,
                 path_edges=None, body=None):
    """Parámetros del Patrón en ruta (curvas de un boceto, como la ruta de sweep, o aristas de un cuerpo)."""
    from ..nucleo.solidos_crear import exigir_cantidad_patron_ruta
    try:
        exigir_cantidad_patron_ruta(count)
    except geo.ErrorGeometria as e:
        raise error("INVALID_ARGUMENTS", str(e)) from None
    if distance is None:
        raise error("INVALID_ARGUMENTS", "Falta distance (el largo total o la separación entre copias).")
    _exigir_instancias(2 * count - 1 if symmetric else count, "count")
    if path_edges:
        if path_sketch is not None:
            raise error("INVALID_ARGUMENTS", "Pasá path_sketch o path_edges, no los dos.")
        from .herramientas_modificar import _refs
        ruta = _refs(sesion, path_edges, "arista", body)[0]
    elif path_sketch is None:
        raise error("INVALID_ARGUMENTS", "Falta la ruta: path_sketch (con path_curves) o path_edges (aristas de un cuerpo).")
    else:
        ruta = _curvas_de_boceto(sesion, path_sketch, path_curves, "la ruta")
    if spacing_mode not in ESPACIADOS or orientation not in ORIENTACIONES:
        raise error("INVALID_ARGUMENTS", f"spacing_mode: {', '.join(ESPACIADOS)}; orientation: "
                                         f"{', '.join(ORIENTACIONES)}.")
    return {"forma_patron": "ruta", "ruta": ruta,
            "n1": count, "d1": texto_expr(distance), "distribucion": ESPACIADOS[spacing_mode],
            "inicio": texto_expr(start), "orientacion": ORIENTACIONES[orientation], "giro": texto_expr(twist),
            "simetrico": bool(symmetric)}


@herramienta("point_pattern", "solido",
             "Patrón en puntos (Point Pattern de FreeCAD; en Fusion, los agujeros en varios puntos de boceto): copia "
             "cuerpos (bodies) —o repite operaciones del timeline (features), p. ej. un agujero o una extrusión que "
             "corta— en cada punto. Los puntos son coordenadas (points) y/o todos los puntos sueltos de un boceto "
             "(sketch). Cada copia lleva el punto de referencia (reference; por defecto el origen) a uno de los "
             "puntos: para repetir un agujero, reference es el punto donde está el agujero. Un punto igual a la "
             "referencia no repite la copia.", modifica=True)
def point_pattern(sesion, bodies: Cuerpos | None = None, features: Pasos | None = None,
                  faces: Elementos | None = None, components: list[str] | None = None,
                  construction: list[str] | None = None, compute: Calculo = "identical",
                  points: list[list[Expr]] | None = None, sketch: str | None = None,
                  reference: list[Expr] | None = None, combine: bool = False, lightweight: bool = False,
                  point_refs: list[str | dict | list[float]] | None = None,
                  reference_point: str | dict | list[float] | None = None, suppress: list[int] | None = None,
                  body: str | None = None):
    """
    bodies: cuerpo(s) a repetir (id o nombre).
    features: pasos anteriores del timeline (id o nombre) cuyo efecto se repite en vez de cuerpos (agujeros, cortes…; ver rectangular_pattern). No se combina con bodies.
    faces: caras a repetir (selector, ids de find_faces o lista): cada copia queda como un cuerpo de superficie nuevo. No se combina con bodies, features ni components.
    components: componentes a repetir (id o nombre): cada copia es un componente nuevo con copias de sus cuerpos. No se combina con bodies, features ni faces.
    construction: planos, ejes o puntos de construcción a repetir (id o nombre): cada copia es una entidad nueva. No se combina con bodies, features, faces ni components.
    compute: cálculo de las copias de features (Compute Type): identical repite la herramienta del paso tal cual; optimized da el mismo resultado patroneando las caras de una copia (más rápido) y, si las copias no son intercambiables, como identical; adjust omite las copias cuya herramienta no toca al cuerpo.
    points: puntos [[x, y, z], …] en mm (números o expresiones) donde va cada copia.
    sketch: id o nombre de un boceto: se usan todos sus puntos sueltos (los que no son de ninguna curva) y siguen al boceto si se edita.
    reference: punto [x, y, z] que se lleva a cada punto; vacío = el origen [0, 0, 0].
    point_refs: puntos asociativos: vértices [x, y, z] del modelo, puntos de construcción (id o nombre) o {"sketch", "point"}; siguen al modelo si cambia.
    reference_point: punto de referencia asociativo (vértice [x, y, z], punto de construcción o de boceto) en lugar de reference.
    suppress: índices de las copias a suprimir (1 a N−1; 0 es el original), en este orden de puntos: primero los de point_refs y sketch y al final los de points.
    body: cuerpo donde se buscan los vértices de point_refs y reference_point; vacío = todos.
    combine: true para unir las copias al cuerpo original (solo con bodies).
    lightweight: true hace copias ligeras (instancias): comparten la geometría del original, cada una con su propia posición, y editar la original las cambia a todas. Solo con bodies y sin combine; realize_copies las vuelve copias de verdad.
    """
    objeto = _objeto_patron(sesion, bodies, features, lightweight, combine, faces, components, construction, compute)
    params = _params_puntos(sesion, points, sketch, reference, point_refs, reference_point, body)
    cantidad = len(params["coordenadas"]) + len(params["puntos"]) + 1
    _exigir_instancias(cantidad, "points")
    doc = sesion.doc
    op = OpPatron(doc.nuevo_id(), nombre_nuevo(doc, "Patrón en puntos", OpPatron,
                                               lambda o: o.p["forma_patron"] == "puntos"),
                  combinar=combine, suprimir=_suprimir(suppress, 10 ** 6 if sketch is not None else cantidad),
                  **params, **objeto, ligeras=lightweight and not combine)
    return _agregar_patron(sesion, op)


@herramienta("path_pattern", "solido",
             "Patrón en ruta (Pattern on Path de Fusion; con twist, el Twisted Path Array de FreeCAD): copias de "
             "cuerpos (bodies) —o de operaciones del timeline (features)— a lo largo de curvas de un boceto. count "
             "incluye el original. distance es el largo TOTAL de la primera a la última (spacing_mode=\"extent\") o la "
             "separación entre copias (\"spacing\"). start ubica el original sobre la ruta (0 a 1). "
             "orientation=\"path_direction\" gira cada copia con la ruta; twist además la gira alrededor de la ruta, "
             "de a poco, hasta ese ángulo total en la última.", modifica=True)
def path_pattern(sesion, path_sketch: str | None = None, count: int = 0, distance: Expr | None = None,
                 bodies: Cuerpos | None = None,
                 features: Pasos | None = None, faces: Elementos | None = None,
                 components: list[str] | None = None,
                 construction: list[str] | None = None, compute: Calculo = "identical", path_curves: list[int] | None = None,
                 spacing_mode: Literal["extent", "spacing"] = "extent", start: Expr = 0,
                 orientation: Literal["identical", "path_direction"] = "identical", twist: Expr = 0,
                 symmetric: bool = False, combine: bool = False, lightweight: bool = False,
                 path_edges: Cuerpos | None = None, suppress: list[int] | None = None, body: str | None = None):
    """
    path_sketch: id o nombre del boceto con la ruta; vacío si la ruta son aristas de un cuerpo (path_edges).
    count: cantidad de instancias, original incluido (2 a 10.000).
    distance: largo total (extent) o separación entre copias (spacing), en mm o expresión.
    bodies: cuerpo(s) a repetir (id o nombre).
    features: pasos anteriores del timeline (id o nombre) cuyo efecto se repite en vez de cuerpos (agujeros, cortes…; ver rectangular_pattern). No se combina con bodies.
    faces: caras a repetir (selector, ids de find_faces o lista): cada copia queda como un cuerpo de superficie nuevo. No se combina con bodies, features ni components.
    components: componentes a repetir (id o nombre): cada copia es un componente nuevo con copias de sus cuerpos. No se combina con bodies, features ni faces.
    construction: planos, ejes o puntos de construcción a repetir (id o nombre): cada copia es una entidad nueva. No se combina con bodies, features, faces ni components.
    compute: cálculo de las copias de features (Compute Type): identical repite la herramienta del paso tal cual; optimized da el mismo resultado patroneando las caras de una copia (más rápido) y, si las copias no son intercambiables, como identical; adjust omite las copias cuya herramienta no toca al cuerpo.
    path_curves: ids de las curvas de la ruta (get_sketch); vacío = todas las curvas no de construcción del boceto.
    spacing_mode: "extent" (distance es el largo total) o "spacing" (distance es la separación).
    start: dónde está el original sobre la ruta, de 0 (inicio) a 1 (fin).
    orientation: "identical" (las copias solo se trasladan) o "path_direction" (giran con la tangente de la ruta).
    twist: giro total alrededor de la ruta en grados (número o expresión): la copia k gira twist · k / (count − 1).
    path_edges: aristas de un cuerpo (selector "edges:…" o ids de find_edges, o lista) como ruta continua, en lugar de path_sketch.
    suppress: copias a suprimir por su posición sobre la ruta (1 a count−1; 0 es el original; con symmetric también negativos).
    body: cuerpo donde se evalúan los selectores de path_edges; vacío = el único cuerpo.
    symmetric: true para repartir count copias hacia cada lado del original.
    combine: true para unir las copias al cuerpo original (solo con bodies).
    lightweight: true hace copias ligeras (instancias): comparten la geometría del original, cada una con su propia posición, y editar la original las cambia a todas. Solo con bodies y sin combine; realize_copies las vuelve copias de verdad.
    """
    objeto = _objeto_patron(sesion, bodies, features, lightweight, combine, faces, components, construction, compute)
    params = _params_ruta(sesion, path_sketch, path_curves, count, distance, spacing_mode, start, orientation, twist,
                          symmetric, path_edges, body)
    doc = sesion.doc
    op = OpPatron(doc.nuevo_id(), nombre_nuevo(doc, "Patrón en ruta", OpPatron, lambda o: o.p["forma_patron"] == "ruta"),
                  combinar=combine, suprimir=_suprimir(suppress, count, symmetric), **params, **objeto,
                  ligeras=lightweight and not combine)
    return _agregar_patron(sesion, op)


_CLAVES_TRANSFORMACION = {
    "rectangular": {"type", "axis", "count", "spacing", "axis2", "plane2", "count2", "spacing2", "symmetric",
                    "symmetric2", "distribution", "suppress", "body"},
    "circular": {"type", "axis", "count", "total_angle", "symmetric", "distribution", "suppress", "body"},
    "mirror": {"type", "plane", "body"},
    "scale": {"type", "factor", "count"},
    "points": {"type", "points", "sketch", "reference", "point_refs", "reference_point", "suppress", "body"},
    "path": {"type", "path_sketch", "path_curves", "count", "distance", "spacing_mode", "start", "orientation",
             "twist", "symmetric", "path_edges", "suppress", "body"},
}


def _entero_api(valor, que, minimo=1):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or int(valor) != valor or valor < minimo:
        raise error("INVALID_ARGUMENTS", f"{que} tiene que ser un entero ≥ {minimo}: recibió {valor!r}.")
    return int(valor)


def _transformacion_api(sesion, t, i):
    """Una transformación de multi_transform (claves en inglés) → dict de OpMultitransformar. Devuelve (dict,
    cantidad de instancias que aporta, el original incluido)."""
    que = f"transforms[{i}]"
    if not isinstance(t, dict) or t.get("type") not in _CLAVES_TRANSFORMACION:
        raise error("INVALID_ARGUMENTS", f"{que} tiene que ser un dict con \"type\": "
                                         f"{', '.join(_CLAVES_TRANSFORMACION)}.")
    tipo = t["type"]
    sobran = set(t) - _CLAVES_TRANSFORMACION[tipo]
    if sobran:
        raise error("INVALID_ARGUMENTS", f"{que} ({tipo}) no acepta {', '.join(sorted(sobran))}.",
                    f"Claves válidas: {', '.join(sorted(_CLAVES_TRANSFORMACION[tipo]))}.")
    if tipo == "rectangular":
        n1 = _entero_api(t.get("count", 2), f"{que}.count")
        n2 = _entero_api(t.get("count2", 1), f"{que}.count2")
        plano2 = _dir_patron(sesion, t["plane2"], f"{que}.plane2", t.get("body")) if n2 > 1 and "plane2" in t else None
        dir2 = (_dir_patron(sesion, t["axis2"], f"{que}.axis2", t.get("body"))
                if n2 > 1 and "axis2" in t and plano2 is None else None)
        if t.get("distribution", "spacing") not in ESPACIADOS:
            raise error("INVALID_ARGUMENTS", f"{que}.distribution: {', '.join(ESPACIADOS)}.")
        sim1 = bool(t.get("symmetric", False))
        sim2 = sim1 if t.get("symmetric2") is None else bool(t["symmetric2"])
        d = {"tipo": "rectangular", "dir1": _dir_patron(sesion, t.get("axis", "x"), f"{que}.axis", t.get("body")),
             "n1": n1,
             "d1": texto_expr(t.get("spacing", 10)), "dir2": dir2, "n2": n2, "d2": texto_expr(t.get("spacing2", 10)),
             "distribucion": ESPACIADOS[t.get("distribution", "spacing")], "simetrico": sim1,
             "simetrico2": None if t.get("symmetric2") is None else sim2,
             "dir2_derivada": plano2 is not None, "plano_dir2": plano2,
             "suprimir": _suprimir_rect(t.get("suppress"), n1, n2, sim1, sim2, n2 > 1)}
        if n2 > 1 and "axis2" not in t and plano2 is None:
            raise error("INVALID_ARGUMENTS", f"{que}: con count2 > 1 falta axis2 (o plane2).")
        return d, n1 * n2
    if tipo == "circular":
        n = _entero_api(t.get("count", 2), f"{que}.count", 2)
        modos = {"extent": "extension", "spacing": "espaciado", "full": "completo", "partial": "parcial",
                 "symmetric": "simetrico"}
        modo = t.get("distribution", "extent")
        if modo not in modos:
            raise error("INVALID_ARGUMENTS", f"{que}.distribution: {', '.join(modos)}.")
        simetrico = bool(t.get("symmetric", False)) or modo == "symmetric"
        d = {"tipo": "circular", "eje": _dir_patron(sesion, t.get("axis", "z"), f"{que}.axis", t.get("body")), "n": n,
             "angulo": texto_expr(360 if modo == "full" else t.get("total_angle", 360)), "distribucion": modos[modo],
             "simetrico": bool(t.get("symmetric", False)) and modo in ("extent", "spacing"),
             "suprimir": _suprimir(t.get("suppress"), n, simetrico, f"{que}.suppress", de_mas=-1)}
        return d, n
    if tipo == "mirror":
        return {"tipo": "simetria", "plano": referencia_plano_o_cara(sesion, t.get("plane", "YZ"), t.get("body"))}, 2
    if tipo == "scale":
        n = _entero_api(t.get("count", 2), f"{que}.count", 2)
        return {"tipo": "escala", "factor": texto_expr(t.get("factor", 2)), "n": n}, n
    if tipo == "points":
        d = _params_puntos(sesion, t.get("points"), t.get("sketch"), t.get("reference"), t.get("point_refs"),
                           t.get("reference_point"), t.get("body"))
        d["tipo"] = d.pop("forma_patron")
        d["suprimir"] = _suprimir(t.get("suppress"), 10 ** 6 if t.get("sketch") is not None else
                                  len(d["coordenadas"]) + len(d["puntos"]) + 1, False, f"{que}.suppress")
        return d, len(d["coordenadas"]) + len(d["puntos"]) + 1
    d = _params_ruta(sesion, t.get("path_sketch"), t.get("path_curves"), _entero_api(t.get("count"), f"{que}.count", 2),
                     t.get("distance", 10), t.get("spacing_mode", "extent"), t.get("start", 0),
                     t.get("orientation", "identical"), t.get("twist", 0), bool(t.get("symmetric", False)),
                     t.get("path_edges"), t.get("body"))
    d["tipo"] = d.pop("forma_patron")
    d["suprimir"] = _suprimir(t.get("suppress"), d["n1"], bool(t.get("symmetric", False)), f"{que}.suppress")
    return d, d["n1"]


@herramienta("multi_transform", "solido",
             "Multitransformación (MultiTransform de FreeCAD): patrón + simetría + patrón… en UN paso. transforms es "
             "una lista ordenada y cada transformación se aplica a TODAS las instancias de las anteriores (rectangular "
             "de 3 + mirror = 6). Tipos: {\"type\": \"rectangular\", \"axis\": \"x\", \"count\": 3, \"spacing\": 20} "
             "(y axis2 o plane2, count2, spacing2, symmetric), {\"type\": \"circular\", \"axis\": \"z\", \"count\": 6, "
             "\"total_angle\": 360}, {\"type\": \"mirror\", \"plane\": \"YZ\"}, {\"type\": \"scale\", \"factor\": 2, \"count\": 3} (la copia k queda escalada factor^k respecto del origen), {\"type\": \"points\", \"points\": "
             "[[x, y, z]], \"sketch\": …, \"reference\": [x, y, z]} y {\"type\": \"path\", \"path_sketch\": …, "
             "\"count\": 4, \"distance\": 60, \"twist\": 90} (las mismas opciones que path_pattern). Repite cuerpos "
             "(bodies) u operaciones del timeline (features).", modifica=True)
def multi_transform(sesion, transforms: list[dict], bodies: Cuerpos | None = None, features: Pasos | None = None,
                    combine: bool = False, lightweight: bool = False, faces: Elementos | None = None,
                    components: list[str] | None = None,
                    construction: list[str] | None = None, compute: Calculo = "identical"):
    """
    transforms: lista ordenada de transformaciones (dicts con "type": rectangular, circular, mirror, scale, points o path; ver la descripción).
    bodies: cuerpo(s) a repetir (id o nombre).
    features: pasos anteriores del timeline (id o nombre) cuyo efecto se repite en vez de cuerpos (agujeros, cortes…; ver rectangular_pattern). No se combina con bodies.
    faces: caras a repetir (selector, ids de find_faces o lista): cada copia queda como un cuerpo de superficie nuevo. No se combina con bodies, features ni components.
    components: componentes a repetir (id o nombre): cada copia es un componente nuevo con copias de sus cuerpos. No se combina con bodies, features ni faces.
    construction: planos, ejes o puntos de construcción a repetir (id o nombre): cada copia es una entidad nueva. No se combina con bodies, features, faces ni components.
    compute: cálculo de las copias de features (Compute Type): identical repite la herramienta del paso tal cual; optimized da el mismo resultado patroneando las caras de una copia (más rápido) y, si las copias no son intercambiables, como identical; adjust omite las copias cuya herramienta no toca al cuerpo.
    combine: true para unir las copias al cuerpo original (solo con bodies).
    lightweight: true hace copias ligeras (instancias): comparten la geometría del original, cada una con su propia posición, y editar la original las cambia a todas. Solo con bodies y sin combine; realize_copies las vuelve copias de verdad.
    """
    objeto = _objeto_patron(sesion, bodies, features, lightweight, combine, faces, components, construction, compute)
    if not transforms:
        raise error("INVALID_ARGUMENTS", "transforms necesita al menos una transformación.")
    lista, total = [], 1
    for i, t in enumerate(transforms):
        d, n = _transformacion_api(sesion, t, i)
        lista.append(d)
        total *= n
    _exigir_instancias(total, "el producto de las transformaciones")
    if lightweight and any(d["tipo"] in ("simetria", "escala") for d in lista):
        sesion.avisar("Las copias de una simetría o de una escala son copias de verdad (no son un movimiento rígido): solo las "
                      "demás transformaciones quedan como copias ligeras.")
    doc = sesion.doc
    op = OpMultitransformar(doc.nuevo_id(), nombre_nuevo(doc, "Multitransformación", OpMultitransformar),
                            transformaciones=lista, combinar=combine, **objeto, ligeras=lightweight and not combine)
    return _agregar_patron(sesion, op)


def _centro(cuerpos, exacto=False):
    """Centro de un grupo de cuerpos como el pivote por defecto de Mover: promedio de los centros de sus cajas
    (redondeado a 1e-4 mm para informar; `exacto` sin redondear, para calcular)."""
    centros = []
    for c in cuerpos:
        caja = c.forma.caja() if getattr(c, "tipo", "solido") == "malla" else geo.caja_envolvente(c.forma)
        if caja:
            centros.append([(a + b) / 2 for a, b in zip(caja[0], caja[1], strict=True)])
    if not centros:
        return None
    return [(float if exacto else _r)(sum(v) / len(centros)) for v in zip(*centros, strict=True)]


def _menos(expr, valor):
    """Expresión «expr − valor» (valor en mm, ya calculado): un número si expr lo es; si no, texto que conserva los
    parámetros de expr («(alto_eje) - (15.0 mm)»)."""
    if isinstance(expr, (int, float)):
        return repr(round(float(expr) - valor, 6) + 0.0)
    if abs(valor) < 1e-9:
        return expr.strip()
    return f"({expr.strip()}) - ({round(valor, 6) + 0.0!r} mm)"


@herramienta("distribute_bodies", "solido",
             "Reparte cuerpos a lo largo de un eje con separación pareja (Smart Gizmo; no es un comando de Fusion). Los "
             "ordena por su posición sobre el eje y solo los mueve a lo largo de él. mode=gaps: el primero y el último "
             "quedan y los espacios libres entre vecinos son iguales; centers: el primero y el último quedan y los "
             "centros quedan parejos; spacing: el primero queda y cada uno sigue al anterior a spacing mm. El paso se "
             "recalcula con el modelo. El resultado trae gaps_mm (los espacios entre vecinos, en orden) y order.",
             modifica=True)
def distribute_bodies(sesion, bodies: list[str], axis: str | dict = "x",
                      mode: Literal["gaps", "centers", "spacing"] = "gaps", spacing: Expr = 0, ref_body: str | None = None):
    """
    bodies: cuerpos a repartir (id o nombre); al menos dos.
    axis: "x", "y" o "z" (ejes del diseño), o un eje de construcción o una arista recta (selector, id o nombre).
    mode: gaps (huecos iguales), centers (centros parejos) o spacing (separación fija).
    spacing: mode=spacing: espacio libre entre un cuerpo y el siguiente en mm (número o expresión; puede ser 0 o negativo).
    ref_body: cuerpo donde se evalúa el selector de axis; vacío = el único cuerpo.
    """
    from ..timeline.ops_distribuir import OpDistribuir
    ids = _ids_cuerpos(sesion, bodies)
    if len(set(ids)) < 2:
        raise error("INVALID_ARGUMENTS", "Indicá al menos dos cuerpos distintos en 'bodies'.")
    if mode != "spacing" and spacing not in (0, "0"):
        raise error("INVALID_ARGUMENTS", "spacing es de mode=spacing.")
    if isinstance(axis, str) and axis.lower() in ("x", "y", "z"):
        eje = axis.lower()
    else:
        from .herramientas_construccion import _referencia
        eje = _referencia(sesion, axis, {"eje", "arista"}, ref_body, "eje", "axis")
    doc = sesion.doc
    modo = {"gaps": "huecos", "centers": "centros", "spacing": "separacion"}[mode]
    op = OpDistribuir(doc.nuevo_id(), nombre_nuevo(doc, "Repartir", OpDistribuir), cuerpos=ids, eje=eje, modo=modo,
                      separacion=texto_expr(spacing))
    foto = _foto(sesion)
    doc.agregar(op)
    resultado = _informe(sesion, op, foto)
    n = np.array((1.0, 0.0, 0.0) if eje == "x" else (0.0, 1.0, 0.0) if eje == "y" else (0.0, 0.0, 1.0) if eje == "z"
                 else ent.como_eje(ent.resolver(eje, doc.estado_final))[1], float)
    n = n / np.linalg.norm(n)
    cero, cuerpos = np.zeros(3), doc.estado_final.cuerpos
    tramos = sorted(((OpApoyar.distancia_minima(cuerpos[i], cero, n), -OpApoyar.distancia_minima(cuerpos[i], cero, -n), i)
                     for i in dict.fromkeys(ids)), key=lambda t: t[0] + t[1])  # mismo orden que OpDistribuir: por centro
    resultado["order"] = [i for _, _, i in tramos]
    resultado["gaps_mm"] = [_r_chico(b[0] - a[1]) for a, b in zip(tramos, tramos[1:], strict=False)]
    return resultado


@herramienta("drop_to_plane", "solido",
             "Apoya cuerpos en el plano del piso (Z = 0): los baja o sube en Z hasta que lo más bajo toque Z = 0. "
             "Con plane (un plano de construcción o una cara plana) los empuja por su normal hasta que lo más cercano "
             "toque ese plano, del lado hacia donde mira la normal. "
             "No es 'ground_component' (eso fija una pieza del ensamble). Sin body, apoya todos los cuerpos. El paso "
             "se recalcula con el modelo. El resultado trae z_min.before y z_min.after (y, con plane, "
             "plane_distance.before y after: la menor distancia al plano).", modifica=True)
def drop_to_plane(sesion, body: Cuerpos | None = None, keep_relative: bool = True, plane: str | dict | None = None,
                  ref_body: str | None = None):
    """
    body: cuerpo(s) a apoyar (id o nombre); vacío = todos los cuerpos del diseño.
    keep_relative: true mueve todo junto (conserva las posiciones relativas); false apoya cada cuerpo por su cuenta.
    plane: plano o cara plana donde apoyar (id o nombre de un plano de construcción, selector o id de find_faces); vacío = el piso Z = 0.
    ref_body: cuerpo donde se evalúa el selector de plane; vacío = el único cuerpo.
    """
    ids = _ids_cuerpos(sesion, body) if body else []
    doc = sesion.doc
    estado = doc.estado_final
    objetivo = ids or list(estado.cuerpos)
    if not objetivo:
        raise error("INVALID_ARGUMENTS", "No hay cuerpos para apoyar en el plano.")

    def z_min(cuerpos):
        zs = [OpApoyar._z_min(c) for c in cuerpos]
        zs = [z for z in zs if z is not None]
        return round(min(zs), 6) if zs else None
    antes = z_min([estado.cuerpos[i] for i in objetivo if i in estado.cuerpos])
    ref = None
    if plane is not None:
        from .herramientas_construccion import _PLANO, _referencia
        ref = _referencia(sesion, plane, _PLANO, ref_body, "plano", "plane")
    op = OpApoyar(doc.nuevo_id(), nombre_nuevo(doc, "Apoyar en el plano", OpApoyar), cuerpos=ids,
                  juntos=bool(keep_relative), plano=ref)

    def distancia(cuerpos):
        pl = ent.como_plano(ent.resolver(ref, sesion.doc.estado_final))
        ds = [OpApoyar.distancia_minima(c, pl.origen, pl.normal) for c in cuerpos]
        return round(min(d for d in ds if d is not None), 6)
    d_antes = distancia([estado.cuerpos[i] for i in objetivo if i in estado.cuerpos]) if ref else None
    foto = _foto(sesion)
    doc.agregar(op)
    resultado = _informe(sesion, op, foto)
    final = sesion.doc.estado_final.cuerpos
    resultado["z_min"] = {"before": antes, "after": z_min([final[i] for i in objetivo if i in final])}
    if ref:
        resultado["plane_distance"] = {"before": d_antes, "after": distancia([final[i] for i in objetivo if i in final])}
    return resultado


@herramienta("suggest_move_axes", "solido",
             "Ejes sugeridos para mover o girar un cuerpo (Smart Gizmo): sus ejes principales de inercia (terna derecha) y "
             "los planos de simetría que pasan por su centro de masa. Solo lee. Para mover alineado a esos ejes pasá "
             "frame_body=<el mismo cuerpo> a move_body.")
def suggest_move_axes(sesion, body: str):
    """
    body: cuerpo a analizar (id o nombre).
    """
    from ..nucleo.analisis import ejes_de_pieza
    c = sesion.cuerpo(body)
    if getattr(c, "tipo", "solido") != "solido":
        raise error("INVALID_ARGUMENTS", f"«{c.nombre}» no es un sólido: los ejes principales piden un sólido.")
    try:
        r = ejes_de_pieza(c.forma)
    except geo.ErrorGeometria as e:
        raise error("OPERATION_FAILED", str(e)) from e
    return {"body": c.id, "center": [_r_chico(x) for x in r["centro"]],
            "axes": [[_r_chico(x) for x in e] for e in r["ejes"]], "moments": [_r_chico(m) for m in r["momentos"]],
            "symmetry_planes": [{"normal": [_r_chico(x) for x in q["normal"]], "origin": [_r_chico(x) for x in q["origen"]]}
                                for q in r["simetrias"]]}


@herramienta("move_body", "solido",
             "Mueve (o copia) cuerpos, como Mover › Movimiento libre de Fusion: primero gira rotate = [rx, ry, rz] "
             "grados alrededor del pivote y después SUMA translate = [dx, dy, dz] mm a la posición actual (no es "
             "absoluta: centro en z = 2 y translate [0, 0, 15] queda en z = 17); para una posición absoluta usá "
             "position = [x, y, z]. type elige otro modo (translate, rotate, point_to_point, point_to_position); "
             "components mueve o copia componentes enteros. El resultado trae center.before y center.after.",
             modifica=True)
def move_body(sesion, body: Cuerpos | None = None, translate: list[Expr] | None = None, rotate: list[Expr] | None = None,
              pivot: Literal["center", "origin"] = "center", copy: bool = False, position: list[Expr] | None = None,
              lightweight: bool = False, type: Literal["free", "translate", "rotate", "point_to_point", "point_to_position"] = "free",
              direction: str | dict | None = None, distance: Expr = 10, axis: str | dict | None = None,
              angle: Expr = 90, origin_point: str | dict | list[float] | None = None,
              destination_point: str | dict | list[float] | None = None,
              pivot_point: str | dict | list[float] | None = None, pivot_position: list[float] | None = None,
              ref_body: str | None = None, target_position: list[Expr] | None = None, components: list[str] | None = None,
              sketches: list[str] | None = None, sketch_curves: list[dict] | None = None, frame: str | dict | None = None,
              frame_body: str | None = None, piece_axes: bool = False):
    """
    body: cuerpo(s) a mover (id o nombre); vacío si solo se mueven bocetos.
    sketches: bocetos enteros a mover o copiar (id o nombre); quedan derivados (sin edición a mano); no con position.
    sketch_curves: curvas sueltas de un boceto: lista de {"sketch": id o nombre, "curve": n}; el movimiento queda en su plano.
    translate: DESPLAZAMIENTO [dx, dy, dz] en mm que se suma a la posición actual (números o expresiones); vacío = sin desplazamiento.
    rotate: giro [rx, ry, rz] en grados (números o expresiones); vacío = sin giro.
    pivot: centro del giro: "center" (centro de las cajas de los cuerpos; se recalcula si la pieza cambia) u "origin" (estable).
    copy: true para dejar el original y crear cuerpos nuevos con el movimiento.
    position: posición ABSOLUTA [x, y, z] en mm del centro de la caja de los cuerpos; sin translate (guarda el desplazamiento de ahora).
    lightweight: true (con copy=true): copia ligera que comparte la geometría del original; realize_copies la vuelve real.
    type: "free" (por defecto), "translate" (direction + distance), "rotate" (axis + angle), "point_to_point" o "point_to_position".
    direction: type=translate: eje, arista recta, cara plana o plano (id o nombre); se mueve distance por él.
    distance: type=translate con direction: desplazamiento en mm (número o expresión).
    axis: type=rotate: eje de construcción, arista recta o circular, cara cilíndrica o cónica, o línea o círculo de boceto {"sketch", "curve"}.
    angle: type=rotate: ángulo en grados (número o expresión).
    origin_point: type=point_to_point o point_to_position: punto de partida (vértice [x, y, z], punto de construcción, {"sketch", "point"} o cara o arista: su centro).
    destination_point: type=point_to_point: punto de llegada (mismas formas que origin_point).
    target_position: type=point_to_position: posición ABSOLUTA [x, y, z] a la que va origin_point.
    components: componentes enteros a mover o copiar (id o nombre, con sus subcomponentes); va solo, sin body, sketches ni lightweight.
    pivot_point: type=free: pivote del giro (vértice [x, y, z], punto de construcción o {"sketch", "point"}); reemplaza a pivot.
    pivot_position: type=free: pivote del giro en un punto suelto [x, y, z] mm; reemplaza a pivot.
    frame: plano de construcción o cara plana (id o nombre): translate y rotate se miden sobre sus ejes (X = u, Y = v, Z = normal) y no los del diseño; type=free o translate sin direction.
    frame_body: cuerpo (id o nombre) cuyos ejes principales de inercia (suggest_move_axes) son los ejes de translate y rotate; mismos casos que frame, y no junto a él.
    piece_axes: true: translate y rotate se miden sobre los ejes del componente («Component XYZ» de Fusion); mismos casos que frame, y no junto a él.
    ref_body: cuerpo donde se evalúan los selectores de direction, axis, frame y los puntos; vacío = el único cuerpo.
    """
    if frame_body is not None and (frame is not None or type not in ("free", "translate") or direction is not None
                                   or position is not None):
        raise error("INVALID_ARGUMENTS", "frame_body solo vale con type=free o translate sin direction ni position, "
                    "y no junto a frame.")
    if piece_axes and (frame is not None or type not in ("free", "translate") or direction is not None or position is not None):
        raise error("INVALID_ARGUMENTS", "piece_axes solo vale con type=free o translate sin direction, position ni frame: "
                    "alinea los ejes de translate y rotate.")
    if frame is not None and (type not in ("free", "translate") or direction is not None or position is not None):
        raise error("INVALID_ARGUMENTS", "frame solo vale con type=free o translate sin direction ni position: "
                    "alinea los ejes de translate y rotate.")
    if type != "free" and (rotate is not None or position is not None):
        raise error("INVALID_ARGUMENTS", f"type={type} no se combina con rotate ni position: son del movimiento libre.")
    if lightweight and not copy:
        raise error("INVALID_ARGUMENTS", "lightweight (copia ligera) necesita copy=true: sin copia no hay "
                                         "qué compartir.")
    ids = _ids_cuerpos(sesion, body) if body else []
    if components is not None:
        if ids or sketches or sketch_curves or lightweight or position is not None:
            raise error("INVALID_ARGUMENTS", "components va solo: no se combina con body, sketches, sketch_curves, "
                        "position ni lightweight.")
        from ..timeline.ops_ensamblar import componente_por_ref
        comps = []
        for c in components:
            k = componente_por_ref(sesion.doc.estado_final, c)
            if k is None:
                raise error("ENTITY_NOT_FOUND", f"No hay un componente «{c}».", "get_assembly lista los componentes.")
            comps.append(k)
        if not comps:
            raise error("INVALID_ARGUMENTS", "Indicá al menos un componente en 'components'.")
    else:
        comps = []
    bocetos = [sesion.paso(b).id for b in sketches or []]
    curvas = [{"tipo": "curva_boceto", "boceto": sesion.paso(c["sketch"]).id, "curva": int(c["curve"])} for c in sketch_curves or []]
    if curvas and (ids or bocetos):
        raise error("INVALID_ARGUMENTS", "sketch_curves va solo: mueve curvas dentro de su boceto, no se combina con body ni sketches.")
    if not ids and not bocetos and not curvas and not comps:
        raise error("INVALID_ARGUMENTS", "Indicá al menos un cuerpo en 'body', un boceto en 'sketches' o un componente "
                    "en 'components'.")
    if target_position is not None and type != "point_to_position":
        raise error("INVALID_ARGUMENTS", "target_position es de type=point_to_position.")
    if (bocetos or curvas) and position is not None:
        raise error("INVALID_ARGUMENTS", "position no vale para bocetos: usá translate o type=translate/rotate.")
    for valor, que in ((translate, "translate"), (rotate, "rotate"), (position, "position")):
        if valor is not None and len(valor) != 3:
            raise error("INVALID_ARGUMENTS", f"{que} tiene que ser [x, y, z] (3 valores).")
    if translate is not None and position is not None:
        raise error("INVALID_ARGUMENTS", "translate (desplazamiento) y position (posición absoluta) no se combinan: "
                    "usá uno de los dos.")
    t, g = translate or [0, 0, 0], rotate or [0, 0, 0]
    doc = sesion.doc
    from .herramientas_construccion import _PUNTO, _referencia
    _PUNTO_O_CENTRO = _PUNTO | {"cara", "arista"}      # P-433: el centro de una cara o de un círculo
    nuevos = {}
    if type == "translate":
        nuevos = dict(tipo="traslacion")
        if direction is None and translate is None:
            raise error("INVALID_ARGUMENTS", "type=translate necesita direction (+ distance) o translate [dx, dy, dz]: "
                        "sin eso el paso Mover queda vacío.")
        if direction is not None:
            if not copy and doc.parametros.evaluar(texto_expr(distance)) == 0:
                raise error("INVALID_ARGUMENTS", "La distancia de Mover no puede ser cero.")
            nuevos.update(direccion=_referencia(sesion, direction, {"eje", "arista", "cara", "plano"}, ref_body,
                                                "direccion"), distancia=texto_expr(distance))
    elif type == "rotate":
        if axis is None:
            raise error("INVALID_ARGUMENTS", "type=rotate necesita axis (un eje de construcción, una arista recta o "
                        "circular o una cara cilíndrica).")
        eje = _referencia(sesion, axis, {"eje", "arista", "curva_boceto", "cara"}, ref_body, "eje")
        if eje["tipo"] == "cara" and (eje.get("firma") or {}).get("geom") not in ("cilindro", "cono"):
            raise error("INVALID_ARGUMENTS", "Una cara solo sirve de eje si es cilíndrica o cónica (igual que en la tarjeta).")
        nuevos = dict(tipo="rotacion", eje=eje, angulo=texto_expr(angle))
    elif type == "point_to_position":
        if origin_point is None or target_position is None or len(target_position) != 3:
            raise error("INVALID_ARGUMENTS", "type=point_to_position necesita origin_point y target_position [x, y, z].")
        nuevos = dict(tipo="punto_a_posicion", origen=_referencia(sesion, origin_point, _PUNTO_O_CENTRO, ref_body, campo="origin_point"),
                      **dict(zip("xyz", map(texto_expr, target_position), strict=True)))
    elif type == "point_to_point":
        if origin_point is None or destination_point is None:
            raise error("INVALID_ARGUMENTS", "type=point_to_point necesita origin_point y destination_point.")
        nuevos = dict(tipo="punto_a_punto", origen=_referencia(sesion, origin_point, _PUNTO_O_CENTRO, ref_body),
                      destino=_referencia(sesion, destination_point, _PUNTO_O_CENTRO, ref_body))
    if pivot_position is not None and len(pivot_position) != 3:
        raise error("INVALID_ARGUMENTS", "pivot_position: [x, y, z] en mm.")
    marco = _referencia(sesion, frame, {"plano", "cara"}, ref_body, "marco", "frame") if frame is not None else None
    pivote = {"tipo": "punto", "id": "O"} if pivot == "origin" else None
    if pivot_point is not None and type == "free":
        pivote = _referencia(sesion, pivot_point, _PUNTO_O_CENTRO, ref_body)
    op = OpMover(doc.nuevo_id(), nombre_nuevo(doc, "Mover", OpMover), cuerpos=ids, componentes=comps, bocetos=bocetos, curvas_boceto=curvas, tipo="libre",
                 dx=texto_expr(t[0]), dy=texto_expr(t[1]), dz=texto_expr(t[2]),
                 rx=texto_expr(g[0]), ry=texto_expr(g[1]), rz=texto_expr(g[2]),
                 pivote=pivote, copiar=copy, ligera=lightweight,
                 pivote_xyz=[float(x) for x in pivot_position] if pivot_position is not None and type == "free" else None)
    op.p["marco"] = marco
    op.p["marco_pieza"] = sesion.cuerpo(frame_body).id if frame_body is not None else None
    op.p["ejes_pieza"] = bool(piece_axes)
    for k, v in nuevos.items():
        op.p[k] = v
    if not ids:                                   # solo bocetos o componentes: no hay centro de cuerpos que informar
        return _agregar(sesion, op)
    cuerpos = sesion.doc.estado_final.cuerpos
    antes = _centro([cuerpos[i] for i in ids])
    foto = _foto(sesion)
    doc.agregar(op)
    if position is not None:
        movidos = [c for c in doc.estado_final.cuerpos if c not in foto] if copy else ids
        girado = _centro([doc.estado_final.cuerpos[i] for i in movidos if i in doc.estado_final.cuerpos], exacto=True)
        if girado is None:
            raise error("INVALID_ARGUMENTS", "Los cuerpos no tienen caja (están vacíos): no hay centro que llevar a "
                        "position.")
        nueva = op.copia()
        nueva.p.update({k: _menos(texto_expr(v) if isinstance(v, str) else v, c)
                        for k, v, c in zip(("dx", "dy", "dz"), position, girado, strict=True)})
        doc.reemplazar(op.id, nueva)
        op = nueva
    resultado = _informe(sesion, op, foto)
    cuerpos = sesion.doc.estado_final.cuerpos
    movidos = [b["id"] for b in resultado["bodies_created"]] if copy else ids
    resultado["center"] = {"before": antes, "after": _centro([cuerpos[i] for i in movidos if i in cuerpos])}
    return resultado

