# -*- coding: utf-8 -*-
"""Herramientas del grupo "documento": archivo, escena, timeline, deshacer y rehacer."""
import copy
import fnmatch
import math
import re
import time
import weakref
from collections import Counter
from pathlib import Path
from typing import Literal

from ..io_archivos.exportar import (archivos_de_malla, cuerpos_de_malla, exportar, formatos,
                                    lleva_solo_visibles)
from .. import sdk, sdk_formatos_archivo
from ..nucleo import geometria as geo
from ..timeline import parametros
from ..timeline.documento import ErrorDocumento
from ..timeline.operaciones import VERSIONES_QUE_SE_RENUEVAN, OpCongelada
from .registro import herramienta
from .errores import ErrorAPI, desde_mensaje, error
from .herramientas_guardar_malla import cuerpos_a_exportar
from .sesion import borrar_carpetas, crear_carpeta

def formatos_exportacion():
    """Extensiones que escribe export: las de io_archivos.exportar (con las de los plugins), y sus alias."""
    return {f".{f}" for f in formatos()} | {".stp", ".igs", ".brp"}

# ResultadoPaso.estado → healthState de Fusion (en inglés, como las demás claves).
ESTADOS = {"ok": "ok", "aviso": "warning", "error": "error", "suprimida": "suppressed", "retrocedida": "rolled_back"}
_LARGO_MAXIMO = 200   # textos más largos (B-rep o STEP embebidos) se resumen en get_timeline


def _r(x):
    return None if x is None else round(float(x), 4)


def _r_chico(x):
    """Como `_r`, pero un valor menor que 0,001 conserva 4 cifras significativas en vez de redondearse a 0 (T-19:
    el volumen de un cuerpo de 1e-9 mm³ no es «0»)."""
    return None if x is None else round(float(x), 4) if abs(x) >= 1e-3 else float(f"{x:.4g}")


# P-260: forma → (tipo, hijos, (volumen, área, caja)). Débil: se va con la forma, sin tope ni memoria retenida. Las
# cachés del núcleo guardan 16 formas y el Brazo Robótico tiene 257 cuerpos: cada get_scene_info medía todo (7,4 s).
_MEDIDAS = weakref.WeakKeyDictionary()


def _medidas(forma, tipo):
    """(volumen, área, caja) de un sólido o superficie, recordados por forma. `hijos` detecta un compuesto al que se le
    agregó algo (como `geo.caja_envolvente`). Si la caché falla, se mide por el camino normal."""
    try:
        guardada = _MEDIDAS.get(forma)
        if guardada is not None and guardada[:2] == (tipo, forma.NbChildren()):
            return guardada[2]
    except Exception:  # noqa: BLE001 — caché: cualquier falla cae a medir
        pass
    medidas = (geo.volumen(forma) if tipo == "solido" else None, geo.area(forma), geo.caja_envolvente(forma))
    try:
        _MEDIDAS[forma] = (tipo, forma.NbChildren(), medidas)
    except Exception:  # noqa: BLE001
        pass
    return medidas


def _info_cuerpo(sesion, c):
    forma, tipo = c.forma, getattr(c, "tipo", "solido")
    if tipo == "malla":
        volumen, area, caja = forma.volumen(), forma.area(), forma.caja()
    else:
        volumen, area, caja = _medidas(forma, tipo)
    info = {"id": c.id, "name": sesion.nombre_cuerpo(c), "type": {"solido": "solid", "superficie": "surface",
                                                                   "malla": "mesh"}.get(tipo, tipo),
            "volume": _r_chico(volumen), "area": _r(area), "bounding_box": None}
    if caja:
        p0, p1 = caja
        info["bounding_box"] = {"min": [_r(v) for v in p0], "max": [_r(v) for v in p1],
                                "size": [_r(b - a) for a, b in zip(p0, p1, strict=True)]}
    if tipo == "superficie":                    # SUP-23: de qué lado está el «positivo» de Desfase y Engrosar
        from ..nucleo import superficies
        try:
            punto, normal = superficies.normal_muestra(forma)
            info["normal"] = {"point": [_r(v) for v in punto], "direction": [_r(v) for v in normal]}
        except geo.ErrorGeometria:
            info["normal"] = None
    return info


def _info_boceto(sesion, b):
    op = next((o for o in sesion.doc.operaciones if o.id == b.op_id), None)
    return {"id": b.op_id, "name": op.nombre if op is not None else b.nombre, "plane": op.p.get("plano") if op is not None else None,
            "profiles": len(b.perfiles), "solved": bool(getattr(b.solver, "ok", True))}


# Tipos de unión (ENSAMBLAR) con los nombres de Fusion en inglés; claves de sus valores (grados y mm).
TIPOS_UNION = {"rigida": "rigid", "revolucion": "revolute", "deslizante": "slider", "cilindrica": "cylindrical",
               "pasador_ranura": "pin_slot", "planar": "planar", "bola": "ball"}
_VALORES_UNION = {"giro": "rotation", "giro2": "rotation2", "giro3": "rotation3", "desliz": "slide",
                  "desliz2": "slide2"}


def _info_componentes(sesion, estado):
    """Componentes (ENSAMBLAR › Nuevo componente, STEP con estructura, Insertar diseño): solo lectura del estado."""
    salida = []
    for k, c in estado.componentes.items():
        matriz = c.get("matriz")
        salida.append({"id": k, "name": c.get("nombre") or k, "parent": c.get("padre") or None,
                       "grounded": bool(c.get("fijo")),
                       "bodies": [b.id for b in estado.cuerpos.values() if (b.componente or "") == k],
                       "transform": [[round(float(v), 6) + 0.0 for v in fila] for fila in matriz]
                       if matriz is not None else None})
    return salida


def _info_uniones(estado):
    """Uniones calculadas (ENSAMBLAR › Unión): tipo, componentes y valores de su movimiento."""
    return [{"id": k, "name": u.get("nombre") or k, "type": TIPOS_UNION.get(u.get("tipo"), u.get("tipo")),
             "component1": u.get("comp1") or None, "component2": u.get("comp2") or None,
             "moves": list(u.get("componentes") or []),
             "values": {_VALORES_UNION.get(n, n): _r(v) for n, v in (u.get("valores") or {}).items()}}
            for k, u in estado.uniones.items()]


def _info_construccion(estado, nombres):
    """P-79: planos, ejes y puntos de construcción (también los de cada SCU) donde quedaron tras el último cálculo."""
    v = lambda x: [_r(c) for c in x]  # noqa: E731
    return {"planes": [{"id": i, "name": nombres.get(i, p.nombre), "origin": v(p.origen), "point": v(p.origen), "normal": v(p.normal), "u_axis": v(p.u)}
                       for i, p in estado.planos.items()],
            "axes": [{"id": i, "name": nombres.get(i, e[2] if len(e) > 2 else i), "point": v(e[0]), "origin": v(e[0]), "direction": v(e[1])}
                     for i, e in estado.ejes.items()],
            "points": [{"id": i, "name": nombres.get(i, p[1] if len(p) > 1 else i), "point": v(p[0]), "origin": v(p[0])}
                       for i, p in estado.puntos.items()]}


def _otra_version(doc):
    """B-2470: {"computed_with": versión, "changed_bodies": n} si lo que se ve lo calculó otra versión; si no, {}."""
    if doc.calculado_con is None:
        return {}
    return {"computed_with": doc.calculado_con[0], "changed_bodies": doc.piezas_distintas}


def _resumen(sesion, resumido=False):
    from .herramientas_calcomania import info_calcomanias
    from .herramientas_parametros import info_parametros   # import diferido: "documento" se registra primero
    doc = sesion.doc
    estado = doc.estado_final
    nombres = {o.id: o.nombre for o in doc.operaciones}     # B-273: renombrar no recalcula el estado
    if resumido:         # solo nombres y cantidades: con decenas de cuerpos el resumen entero pasa de los 100 KB (T-18)
        tipos = {"solido": "solid", "superficie": "surface", "malla": "mesh"}
        return {"name": doc.nombre, "path": doc.ruta, "modified": doc.modificado, **_otra_version(doc),
                "units": {"length": "mm", "angle": "deg"},
                "display_units": {"length": doc.unidades["longitud"], "mass": doc.unidades["masa"]},
                "bodies": [{"id": c.id, "name": sesion.nombre_cuerpo(c), "type": tipos.get(getattr(c, "tipo", "solido"))}
                           for c in estado.cuerpos.values()],
                "sketches": [{"id": b.op_id, "name": nombres.get(b.op_id, b.nombre)} for b in estado.bocetos.values()],
                "decals": [{"id": d["id"], "name": d["name"], "body": d["body"]} for d in info_calcomanias(sesion)],
                "counts": {"bodies": len(estado.cuerpos), "sketches": len(estado.bocetos),
                           "construction": len(estado.planos) + len(estado.ejes) + len(estado.puntos),
                           "components": len(estado.componentes), "joints": len(estado.uniones),
                           "parameters": sum(p.op is None for p in doc.parametros)},
                "timeline_steps": len(doc.operaciones), "marker": doc.marcador}
    return {"name": doc.nombre, "path": doc.ruta, "modified": doc.modificado, **_otra_version(doc),
            "units": {"length": "mm", "angle": "deg"},          # en lo que vienen TODOS los números de la API
            "display_units": {"length": doc.unidades["longitud"], "mass": doc.unidades["masa"]},   # lo que muestra la app
            "bodies": [_info_cuerpo(sesion, c) for c in estado.cuerpos.values()],
            "sketches": [_info_boceto(sesion, b) for b in estado.bocetos.values()],
            "decals": info_calcomanias(sesion),
            "components": _info_componentes(sesion, estado), "joints": _info_uniones(estado),
            "rigid_groups": [list(g) for g in estado.grupos_rigidos],
            "construction": _info_construccion(estado, nombres),
            "timeline_steps": len(doc.operaciones), "marker": doc.marcador,
            "parameters": [p for p in info_parametros(doc) if p.get("source") != "feature"]}   # los de cada paso inflarían esto


def _params_json(op):
    params = op.a_dict()["params"]
    for k, v in params.items():
        if isinstance(v, str) and len(v) > _LARGO_MAXIMO:
            params[k] = f"<texto de {len(v)} caracteres>"
        elif k == "cuerpos" and isinstance(v, list) and v and isinstance(v[0], dict) and "brep" in v[0]:
            params[k] = [{c: d for c, d in x.items() if c != "brep"} for x in v]
    return params


def _nombres_parametros(doc):
    try:
        return doc.parametros.valores()
    except parametros.ErrorExpresion:
        return {}


def _valores_json(op, nombres):
    """Cuánto da cada expresión del paso (mm o grados, según la unidad que escribió): `params` guarda el texto
    («5 * placa») para ver de qué parámetro depende; esto, el valor con los parámetros actuales."""
    claves = [k for k in op.EXPRESIONES if k in op.p]
    campos = getattr(op, "CAMPOS", None)
    if isinstance(campos, dict):                         # primitiva: las medidas de su forma y la posición
        claves += [k for k in campos.get(op.p.get("forma"), []) + ["x", "y", "z"] if k in op.p and k not in claves]
    valores = {}
    for k in claves:
        v = op.p[k]
        if isinstance(v, bool) or not isinstance(v, (str, int, float)) or v == "":
            continue
        try:
            valores[k] = round(parametros.evaluar(v, parametros.ESCALAR, nombres), 6)
        except (parametros.ErrorExpresion, TypeError, ValueError):
            continue
    return valores


def _tiene_referencias(v):
    """True si `v` es una referencia persistente a cara/arista (`nucleo.referencias`) o una lista de ellas."""
    if isinstance(v, dict):
        return "firma" in v and "tipo" in v
    return isinstance(v, list) and bool(v) and all(_tiene_referencias(x) for x in v)


def _paso_info(op):
    return {"id": op.id, "name": op.nombre, "type": op.TIPO}


@herramienta("get_scene_info", "documento", "Resumen del documento: nombre, archivo, cambios sin guardar, unidades, "
             "cuerpos (id, nombre, tipo, volumen mm³, área mm², caja envolvente y, en las superficies, normal: un punto y "
             "la dirección del lado positivo), bocetos (plano y perfiles), "
             "componentes (id, nombre, fijo, cuerpos, matriz 4×4 en mm), uniones (tipo, componente 1 que se mueve "
             "y 2, valores: rotation en grados, slide en mm), grupos rígidos, construcción (planos, ejes "
             "y puntos), cantidad de pasos del timeline y "
             "parámetros. summary=true: solo nombres y cantidades (para modelos grandes).")
def get_scene_info(sesion, summary: bool = False):
    """
    summary: true devuelve solo nombre, ruta, unidades, cuerpos (id, nombre, tipo), bocetos (id, nombre) y cantidades.
    """
    return _resumen(sesion, summary)


@herramienta("select_bodies", "documento", "Selecciona cuerpos en la ventana y los revela en el navegador. "
             "Solo en vivo; una lista vacía limpia la selección. No cambia el documento.")
def select_bodies(sesion, bodies: list[str] | None = None, by_name: str | None = None,
                  by_size: dict | None = None, invert: bool = False):
    """
    bodies: ids o nombres de los cuerpos; [] limpia la selección. Omitido con filtros = todos; sin filtros = ninguno.
    by_name: parte del nombre o patrón con * y ?, sin distinguir mayúsculas; se combina con los demás filtros.
    by_size: límites inclusivos {"min": mm, "max": mm} de la diagonal de la caja envolvente; ambos opcionales.
    invert: true selecciona el complemento de los cuerpos elegidos por bodies y los filtros.
    """
    seleccionar = getattr(sesion, "seleccionar_cuerpos", None)
    if seleccionar is None:
        raise error("APP_NOT_RUNNING", "select_bodies necesita la ventana de OmniCAD en vivo.")
    todos = sesion.doc.estado_final.cuerpos
    ids = (list(dict.fromkeys(sesion.cuerpo(c).id for c in bodies)) if bodies is not None
           else list(todos) if by_name is not None or by_size is not None else [])
    if by_name is not None:
        patron = by_name.strip().casefold()
        if not any(c in patron for c in "*?"):
            patron = f"*{patron}*"
        ids = [cid for cid in ids if fnmatch.fnmatchcase(sesion.nombre_cuerpo(todos[cid]).casefold(), patron)]
    if by_size is not None:
        if set(by_size) - {"min", "max"}:
            raise error("INVALID_ARGUMENTS", "by_size solo acepta min y max (mm).")
        for valor in by_size.values():
            if (isinstance(valor, bool) or not isinstance(valor, (int, float))
                    or not math.isfinite(valor) or valor < 0):
                raise error("INVALID_ARGUMENTS", "Los límites de by_size deben ser números finitos no negativos.")
        minimo, maximo = by_size.get("min", 0), by_size.get("max", math.inf)
        if minimo > maximo:
            raise error("INVALID_ARGUMENTS", "El mínimo de by_size no puede superar el máximo.")
        elegidos = []
        for cid in ids:
            c = todos[cid]
            caja = c.forma.caja() if getattr(c, "tipo", "solido") == "malla" else geo.caja_envolvente(c.forma)
            diagonal = math.dist(*caja) if caja else 0.0
            if minimo <= diagonal <= maximo:
                elegidos.append(cid)
        ids = elegidos
    if invert:
        elegidos = set(ids)
        ids = [cid for cid in todos if cid not in elegidos]
    seleccionar(ids)
    return {"selected_bodies": ids}


@herramienta("set_document_units", "documento", "Elige las unidades con que la app MUESTRA las medidas del documento "
             "(el menú «Unidades» de la barra de abajo): longitud en mm, cm, m, in o ft y masa en g, kg o lb. Se guardan "
             "con el proyecto. No cambia el modelo ni los números de la API, que siguen en mm y g; get_scene_info las "
             "informa en display_units. Sin parámetros solo las consulta.", modifica=True, transaccion=False)
def set_document_units(sesion, length: Literal["mm", "cm", "m", "in", "ft"] | None = None,
                       mass: Literal["g", "kg", "lb"] | None = None):
    """
    length: unidad de longitud para mostrar (omitido o null = no cambia).
    mass: unidad de masa para mostrar (omitido o null = no cambia).
    """
    try:
        sesion.doc.fijar_unidades(length, mass)
    except ErrorDocumento as e:
        raise error("INVALID_ARGUMENTS", str(e)) from None
    return {"display_units": {"length": sesion.doc.unidades["longitud"], "mass": sesion.doc.unidades["masa"]}}


@herramienta("recompute_all", "documento", "Calcular todo (Ctrl+B; Compute All de Fusion): vuelve a ejecutar TODOS "
             "los pasos del timeline, sin reusar los resultados guardados de los pasos que no cambiaron. Sirve si algo "
             "se ve mal o para medir cuánto tarda el modelo entero. También actualiza un diseño abierto de otra versión "
             "(computed_with). No cambia la receta.", modifica=True,
             transaccion=False)
def recompute_all(sesion):
    inicio = time.perf_counter()
    sesion.doc.olvidar_memoria()
    sesion.doc.recalcular(0)
    fallidos = [{"id": op.id, "name": op.nombre, "message": r.mensaje}
                for op, r in zip(sesion.doc.operaciones, sesion.doc.resultados, strict=False) if r.estado == "error"]
    from .herramientas_revision import avisar_partidos
    avisar_partidos(sesion, sesion.doc.estado_final.cuerpos.values())
    return {"steps": len(sesion.doc.operaciones), "seconds": round(time.perf_counter() - inicio, 3),
            "failed_steps": fallidos}


def _exigir_sin_cambios(sesion, discard):
    """Misma regla con y sin ventana: no se tira trabajo sin guardar salvo que se pida (Document.close(False))."""
    if sesion.doc.modificado and not discard:
        raise error("UNSAVED_CHANGES", f"«{sesion.doc.nombre}» tiene cambios sin guardar y sigue abierto.")


@herramienta("new_document", "documento", "Empieza un documento vacío (o el modelo de ejemplo con example=true) en lugar del actual. Si el actual tiene cambios "
             "sin guardar falla con UNSAVED_CHANGES, salvo discard=true (los descarta).", modifica=True,
             transaccion=False)
def new_document(sesion, name: str = "Sin título", discard: bool = False, example: bool = False):
    """
    name: nombre del documento nuevo (con example, vacío = «Ejemplo»).
    discard: true para descartar los cambios sin guardar del documento actual.
    example: true abre el modelo de ejemplo (placa con agujero, aro, parámetros y booleanos) en lugar de uno vacío, como Ayuda › Cargar ejemplo.
    """
    _exigir_sin_cambios(sesion, discard)
    if example:
        from ..ejemplo import crear_documento_ejemplo
        sesion.reemplazar_doc(crear_documento_ejemplo())
        if name != "Sin título":
            sesion.doc.nombre = name
    else:
        sesion.nuevo(name)
    return {"name": sesion.doc.nombre}


@herramienta("list_examples", "documento", "Lista las piezas de ejemplo de la pantalla de Inicio («Aprendé con "
             "ejemplos»).")
def list_examples(sesion):
    """
    """
    from ..ejemplo import EJEMPLOS
    return {"examples": [{"example": clave, "name": nombre, "summary": linea}
                         for clave, (nombre, linea, _crear) in EJEMPLOS.items()]}


@herramienta("open_example", "documento", "Abre una pieza de ejemplo (list_examples) como documento nuevo en lugar del "
             "actual. Si el actual tiene cambios sin guardar falla con UNSAVED_CHANGES, salvo discard=true.",
             modifica=True, transaccion=False)
def open_example(sesion, example: str, discard: bool = False):
    """
    example: clave de list_examples ('placa', 'caja', 'brida'…).
    discard: true para descartar los cambios sin guardar del documento actual.
    """
    from ..ejemplo import EJEMPLOS, crear_ejemplo
    if example not in EJEMPLOS:
        raise error("INVALID_ARGUMENTS", f"No existe el ejemplo «{example}».", "list_examples los lista.")
    _exigir_sin_cambios(sesion, discard)
    sesion.reemplazar_doc(crear_ejemplo(example))
    return {"example": example, "name": sesion.doc.nombre, "bodies": len(sesion.doc.estado_final.cuerpos)}


_UNIDADES_MALLA = {"mm": "mm", "cm": "cm", "m": "m", "in": "pulgadas", "ft": "pies"}


@herramienta("open_document", "documento", "Abre un archivo y lo deja como documento activo: proyecto .omnicad (o "
             ".fclone), o como documento nuevo con un paso de importación STEP (.step/.stp, con nombres, colores y "
             "componentes), IGES (.iges/.igs), malla (.stl, .obj, .3mf, .ply), DXF (boceto en XY), BREP (.brep/.brp, "
             "como operación base) o Fusion 360 (.f3d, .f3z: se leen sus cuerpos SIN Fusion, como operación base, cada "
             "componente en su lugar del ensamblaje y con una copia ligera por cada repetición; el historial, los "
             "parámetros y los nombres de los cuerpos no se leen; inspect_f3d cuenta qué trae). Si el actual tiene cambios "
             "sin guardar falla con UNSAVED_CHANGES, salvo discard=true (los descarta). Para meter el archivo en el "
             "documento actual: insert_file. Los formatos que agregan los plugins (list_plugins › formats) también se "
             "abren. Un proyecto guardado por otra versión se abre con lo guardado: el resultado trae computed_with (la "
             "versión) y changed_bodies; recompute_all o el primer cambio lo recalculan entero.", modifica=True,
             transaccion=False)
def open_document(sesion, path: str, mesh_units: Literal["mm", "cm", "m", "in", "ft"] = "mm", discard: bool = False,
                  summary: bool = False):
    """
    path: ruta del archivo.
    mesh_units: unidades de un .stl, .obj o .ply (no las guardan); el .3mf trae las suyas.
    discard: true para descartar los cambios sin guardar del documento actual.
    summary: true devuelve solo nombres y cantidades (como get_scene_info con summary=true), no el detalle de todo.
    """
    _exigir_sin_cambios(sesion, discard)
    sesion.abrir(path, _UNIDADES_MALLA[mesh_units])
    from ..io_archivos import proyecto
    if sesion.doc.ruta and proyecto.autoguardado_pendiente(sesion.doc.ruta):
        sesion.avisar("Este proyecto tiene un autoguardado más nuevo que el archivo (cambios que no se guardaron): "
                      "se abrió el guardado. list_recoverable_documents con recent lo muestra y recover_document "
                      "lo abre.")
    for op, r in zip(sesion.doc.operaciones, sesion.doc.resultados, strict=False):
        if r.estado in ("error", "aviso"):
            sesion.avisar(f"{op.nombre} ({op.id}) [{ESTADOS[r.estado]}]: {r.mensaje}")
    if aviso := sesion.doc.aviso_otra_version():
        sesion.avisar(f"{aviso} recompute_all lo rehace con esta versión; cualquier cambio también.")
    for aviso in [*getattr(sesion.doc, "avisos_apertura", []), *getattr(sesion.doc, "avisos_plugins", [])]:
        sesion.avisar(aviso)       # P-535: lo que se pasó o quedó sin pasar en los datos de un plugin (y un paso repetido quitado)
    return _resumen(sesion, summary)


@herramienta("insert_file", "documento", "Inserta un archivo en el documento ACTUAL como un paso nuevo del timeline "
             "(Insertar de Fusion): STEP .step/.stp (con nombres, colores y componentes), IGES .iges/.igs, malla "
             ".stl/.obj/.3mf/.ply, B-rep de OpenCascade .brep/.brp, Fusion 360 .f3d/.f3z (sus cuerpos, leídos sin Fusion y con cada componente en su lugar) u otro diseño "
             ".omnicad/.fclone (entra como componente). El contenido se copia "
             "dentro de la receta. Para abrirlo como documento nuevo: open_document. Los formatos que agregan los "
             "plugins (list_plugins › formats) también se insertan.", modifica=True)
def insert_file(sesion, path: str, mesh_units: Literal["mm", "cm", "m", "in", "ft"] = "mm", name: str | None = None):
    """
    path: ruta del archivo a insertar.
    mesh_units: unidades de un .stl, .obj o .ply (no las guardan); el .3mf trae las suyas.
    name: nombre del paso en el timeline; vacío = «Importar archivo.ext» / «Insertar archivo».
    """
    from ..io_archivos import abrir_externo
    ruta = Path(path).expanduser()
    if ruta.suffix.lower() not in abrir_externo.insertables():
        raise error("UNSUPPORTED_FILE_TYPE", f"Formato no soportado para insertar: {ruta.suffix or '(sin extensión)'}."
                    f" Se insertan: {', '.join(abrir_externo.insertables())}.",
                    "Un .dxf se abre como documento nuevo con open_document.")
    if not ruta.is_file():
        raise error("FILE_NOT_FOUND", f"No existe el archivo: {ruta}")
    doc = sesion.doc
    op = abrir_externo.operacion_para_insertar(ruta, doc.nuevo_id(), _UNIDADES_MALLA[mesh_units], doc.al_esperar)
    if name and name.strip():
        op.nombre = name.strip()
    antes = set(doc.estado_final.cuerpos)
    r = doc.agregar(op)
    nuevos = [c for c in doc.estado_final.cuerpos if c not in antes]
    if ruta.suffix.lower() == ".3mf" and nuevos:
        grupos = len({int(g) for g in getattr(doc.estado_final.cuerpos[nuevos[0]].forma, "grupos", [])})
        if grupos > 1:
            sesion.avisar(f"El 3MF tiene {grupos} objetos: entran como UN cuerpo de malla con un grupo de caras por "
                          "objeto. separate_mesh con by=face_groups los separa en cuerpos.")
    resultado = {"id": op.id, "name": op.nombre, "type": op.TIPO, "status": r.estado, "message": r.mensaje,
                 "new_bodies": nuevos, "bodies": list(doc.estado_final.cuerpos)}
    if informe := op.p.get("informe"):      # P-511: un formato de plugin con informe de importación
        resultado["report"] = cuenta = sdk_formatos_archivo.resumen_informe(informe)
        if cuenta["error"] or cuenta["aviso"]:
            sesion.avisar(f"La importación dejó {cuenta['error']} error(es) y {cuenta['aviso']} aviso(s): "
                          f"get_import_report step={op.id} los lista.")
    return resultado


@herramienta("get_import_report", "documento", "Informe de importación de un paso que trajo un formato de plugin "
             "(insert_file u open_document): renglones con severidad (error, aviso, info), agrupados. "
             "format=text lo devuelve listo para copiar y save_to lo guarda en un archivo de texto.")
def get_import_report(sesion, step: str, format: Literal["json", "text"] = "json", save_to: str | None = None,
                      overwrite: bool = False):
    """
    step: id o nombre del paso que importó el archivo (una operación base).
    format: "json" (renglones y conteo) o "text" (el informe agrupado, listo para copiar).
    save_to: ruta de un archivo de texto donde guardar el informe (crea las carpetas que falten); vacío = no se guarda.
    overwrite: true para reemplazar save_to si ya existe.
    """
    op = sesion.paso(step)
    if op.TIPO != "operacion_base":
        raise error("INVALID_ARGUMENTS", f"«{op.nombre}» ({op.id}) no es una importación de un formato de plugin.",
                    "Lo trae insert_file u open_document con un formato de plugin con informe (list_plugins › formats).")
    informe = sdk_formatos_archivo.leer_informe(op.p.get("informe"))
    texto = sdk_formatos_archivo.informe_a_texto(informe, f"Informe de importación: {op.nombre}")
    resultado = {"step": op.id, "name": op.nombre, "summary": sdk_formatos_archivo.resumen_informe(informe),
                 "items": informe} if format == "json" else {"step": op.id, "name": op.nombre, "text": texto}
    if save_to and save_to.strip():
        destino = Path(save_to).expanduser()
        if destino.is_dir():
            raise error("INVALID_ARGUMENTS", f"save_to es una carpeta ({destino}): tiene que ser un archivo.")
        if destino.exists() and not overwrite:
            raise error("FILE_EXISTS", f"Ya existe el archivo: {destino}")
        crear_carpeta(destino.parent)
        destino.write_text(texto, encoding="utf-8")
        resultado["saved_to"] = str(destino.resolve())
    return resultado


@herramienta("insert_derive", "documento", "Deriva de OTRO proyecto .omnicad al documento actual (Insert Derive "
             "de Fusion): los cuerpos, bocetos y parámetros elegidos entran como UN paso del timeline que guarda "
             "la ruta del origen y qué se derivó; al recalcular vuelve a leer el origen (si cambió, se actualiza; "
             "si falta, el paso queda con error). Los parámetros derivados se copian también al documento. "
             "A diferencia de insert_file con un .omnicad (que copia el diseño adentro), la derivación queda "
             "asociada al archivo de origen.", modifica=True)
def insert_derive(sesion, source_path: str, bodies: list[str] | None = None, sketches: list[str] | None = None,
                  parameters: list[str] | None = None, name: str | None = None):
    """
    source_path: ruta del proyecto .omnicad (o .fclone) de origen.
    bodies: ids o nombres de los cuerpos del origen a derivar (get_scene_info del origen los lista).
    sketches: ids o nombres de los bocetos del origen a derivar.
    parameters: nombres de los parámetros del origen a derivar; quedan también como parámetros del documento.
    name: nombre del paso en el timeline; vacío = «Derivación de <archivo>».
    """
    from ..io_archivos import proyecto
    from ..timeline.ops_derivacion import OpDerivacion
    ruta = Path(source_path).expanduser().resolve()
    if ruta.suffix.lower() not in proyecto.EXTENSIONES:
        raise error("UNSUPPORTED_FILE_TYPE", f"insert_derive deriva de un proyecto {proyecto.EXTENSION} (o "
                    f"{'/'.join(proyecto.EXTENSIONES)}); llegó {ruta.suffix or '(sin extensión)'}.",
                    "Para copiar un archivo de otro formato al documento: insert_file.")
    if not ruta.is_file():
        raise error("FILE_NOT_FOUND", f"No existe el archivo: {ruta}")
    try:
        otro = proyecto.abrir(ruta)
    except proyecto.ErrorProyecto as e:
        raise error("IMPORT_FAILED", f"No se pudo leer el proyecto de origen: {e}") from e
    from ..timeline.ops_derivacion import boceto_origen, cuerpo_origen
    bodies, sketches, parameters = list(bodies or []), list(sketches or []), list(parameters or [])
    if not (bodies or sketches or parameters):
        raise error("INVALID_ARGUMENTS", "Elegí al menos un cuerpo, boceto o parámetro del origen "
                    "(bodies, sketches, parameters).")
    for ref in bodies:
        if cuerpo_origen(otro.estado_final, ref) is None:
            raise error("ENTITY_NOT_FOUND", f"El origen no tiene el cuerpo '{ref}'.",
                        "get_scene_info sobre el documento de origen lista sus cuerpos.")
    for ref in sketches:
        if boceto_origen(otro.estado_final, ref) is None:
            raise error("ENTITY_NOT_FOUND", f"El origen no tiene el boceto '{ref}'.")
    for nombre in parameters:
        if nombre not in otro.parametros:
            raise error("ENTITY_NOT_FOUND", f"El origen no tiene el parámetro '{nombre}'.",
                        ", ".join(p.nombre for p in otro.parametros) or "El origen no tiene parámetros.")
    from ..sdk import _permitir_archivo
    _permitir_archivo(str(ruta))     # B-1109: la ruta la puso quien llama, no un archivo
    doc = sesion.doc
    op = OpDerivacion(doc.nuevo_id(), name or f"Derivación de {ruta.stem}", archivo=str(ruta), cuerpos=bodies,
                      bocetos=sketches, parametros=parameters)
    antes = set(doc.estado_final.cuerpos)
    r = doc.agregar(op)
    if r.estado == "error":
        raise desde_mensaje(r.mensaje, f"El paso «{op.nombre}» falló y se deshizo (el documento quedó como estaba): ")
    nuevos = [c for c in doc.estado_final.cuerpos if c not in antes]
    return {"id": op.id, "name": op.nombre, "type": op.TIPO, "status": r.estado, "message": r.mensaje,
            "new_bodies": nuevos, "bodies": list(doc.estado_final.cuerpos), "parameters": parameters,
            "source": str(ruta)}


@herramienta("inspect_f3d", "documento", "Mira un archivo de Fusion 360 (.f3d o .f3z) SIN abrirlo: cuántos cuerpos "
             "guarda su geometría tal cual (bodies_stored, cada uno en las coordenadas de su componente) y cuántos "
             "salen al poner cada componente en su lugar del ensamblaje (bodies_placed), con el volumen de uno y otro "
             "(mm³), qué componentes se mueven y cuáles tienen copias (instancias que comparten la geometría), y lo que "
             "se vio en la escena del archivo. open_document e insert_file abren el archivo con los cuerpos ya "
             "ubicados. Los cuerpos que no se pueden ubicar quedan donde están guardados (unplaced_bodies); los "
             "cuerpos viejos del historial que Fusion deja en el archivo y la escena no muestra no se importan "
             "(discarded_bodies). components[].name es el nombre del componente, si el archivo lo dice; "
             "components[].hidden marca los cuerpos que el diseño tiene ocultos (sin malla en la escena: open_document "
             "los abre con el ojo cerrado) y bodies_hidden los cuenta. sketches cuenta los bocetos que se leen de los "
             "perfiles del archivo (count, y curves por tipo): open_document los abre como pasos Boceto. history.operations "
             "lista las operaciones del historial de Fusion que trae el archivo (tipo, nombre en español y cantidad): "
             "NO se traducen, el modelo entra como su forma final.")
def inspect_f3d(sesion, path: str):
    """
    path: ruta del archivo .f3d o .f3z.
    """
    import numpy as np

    from ..io_archivos import f3d_historial, f3d_nativo
    ruta = Path(path).expanduser()
    if ruta.suffix.lower() not in (".f3d", ".f3z"):
        raise error("UNSUPPORTED_FILE_TYPE", f"inspect_f3d lee .f3d y .f3z; llegó {ruta.suffix or '(sin extensión)'}.")
    if not ruta.is_file():
        raise error("FILE_NOT_FOUND", f"No existe el archivo: {ruta}")
    visto, bocetos = {}, []
    try:
        componentes, avisos = f3d_nativo.leer_componentes(ruta, visto, bocetos=bocetos)
    except f3d_nativo.ErrorF3D as e:
        raise error("IMPORT_FAILED", str(e)) from e
    filas, guardado, colocado = [], 0.0, 0.0
    for c in componentes:
        vol = geo.volumen(c["forma"]) if c["tipo"] == "solido" else 0.0
        marcos = c["marcos"]
        movido = any(not np.allclose(M, np.eye(4), atol=1e-6) for M in marcos)
        guardado += vol
        colocado += vol * len(marcos)
        filas.append({"block": c["bloque"], "name": c.get("nombre"), "type": c["tipo"], "volume_mm3": _r(vol),
                      "copies": len(marcos),
                      "moved": movido, "hidden": bool(c.get("oculto")), "positions_mm": [[_r(x) for x in M[:3, 3]] for M in marcos],
                      "rotated": any(not np.allclose(M[:3, :3], np.eye(3), atol=1e-6) for M in marcos)})
    return {"path": str(ruta), "bodies_stored": len(componentes), "bodies_placed": sum(f["copies"] for f in filas),
            "volume_stored_mm3": _r(guardado), "volume_placed_mm3": _r(colocado),
            "components_moved": sum(1 for f in filas if f["moved"]),
            "components_with_copies": sum(1 for f in filas if f["copies"] > 1),
            "bodies_hidden": sum(1 for f in filas if f["hidden"]),
            "history": {"operations": [{"type": t, "name": f3d_historial.nombre(t), "count": n}
                                       for t, n in visto.get("historial", [])], "translated": False},
            "sketches": {"count": len(bocetos), "curves": dict(Counter(c.tipo for b in bocetos
                                                                      for c in b["boceto"].curvas.values()))},
            "unplaced_bodies": visto.get("sin_ubicar", 0), "discarded_bodies": visto.get("descartados", 0),
            "scene": {"nodes": visto.get("nodos", 0), "copies": visto.get("copias", 0),
                      "bodies": visto.get("cuerpos_escena", 0), "bodies_with_mesh": visto.get("cuerpos_con_malla", 0),
                      "blocks": visto.get("bloques", 0), "blocks_placed": visto.get("bloques_ubicados", 0)},
            "components": filas, "warnings": avisos}


@herramienta("save_document", "documento", "Guarda el documento como proyecto .omnicad. Sin path, guarda en su "
             "archivo actual. Crea las carpetas que falten (create_folders=false para que falle con FILE_NOT_FOUND). "
             "No reemplaza otro archivo existente salvo con overwrite=true.")
def save_document(sesion, path: str | None = None, overwrite: bool = False, create_folders: bool = True):
    """
    path: ruta del archivo; si no termina en .omnicad se le agrega. Vacío = el archivo actual del documento.
    overwrite: true para reemplazar un archivo existente que no es el actual.
    create_folders: true (por defecto) crea las carpetas de la ruta que no existen (se avisa); false = FILE_NOT_FOUND.
    """
    final = sesion.guardar(path, overwrite, crear_carpetas=create_folders)
    return {"path": str(final.resolve()), "name": sesion.doc.nombre}


@herramienta("export", "documento", "Exporta cuerpos a un archivo; el formato sale de la extensión: .stl, .obj, .3mf, "
             ".ply (mallas), .glb/.gltf (glTF 2.0 para web y realidad aumentada: malla con el color y el acabado de "
             "cada cuerpo como material PBR, en metros y con Y arriba), .step/.stp, .iges/.igs, .brep (sólidos "
             "exactos). En .3mf y .obj (que escribe además su .mtl) cada "
             "cuerpo lleva su nombre y color; en .stl, solo el nombre. Sin bodies, las mallas llevan solo los cuerpos "
             "visibles (include_hidden=true suma los ocultos). Crea las carpetas que falten "
             "(create_folders=false para que falle con FILE_NOT_FOUND). Los formatos que agregan los plugins "
             "(list_plugins › formats) también se exportan; llevan lo mismo que las mallas.")
def export(sesion, path: str, bodies: list[str] | None = None, overwrite: bool = False, create_folders: bool = True,
           include_hidden: bool = False, options: dict | None = None):
    """
    path: ruta del archivo a escribir.
    bodies: ids o nombres de los cuerpos; vacío = todos los cuerpos del final del timeline (en las mallas .stl,
        .obj, .3mf, .ply, .glb y .gltf, solo los visibles).
    overwrite: true para reemplazar el archivo si ya existe.
    create_folders: true (por defecto) crea las carpetas de la ruta que no existen (se avisa); false = FILE_NOT_FOUND.
    include_hidden: en las mallas y con bodies vacío, true exporta también los cuerpos ocultos en el navegador.
    options: solo para un formato de plugin con opciones de exportación (list_plugins › formats › export_options): {clave: valor}; lo que falte toma el valor por defecto.
    """
    if not str(path).strip():
        raise error("INVALID_ARGUMENTS", "path está vacío: tiene que ser la ruta del archivo a escribir, con extensión.")
    ruta = Path(path)
    if ruta.is_dir():
        raise error("INVALID_ARGUMENTS", f"path es una carpeta ({ruta}): tiene que ser un archivo, con extensión.")
    if bodies:
        cuerpos = [sesion.cuerpo(b) for b in bodies]
    elif lleva_solo_visibles(ruta.suffix.lower().lstrip(".")):
        cuerpos = cuerpos_a_exportar(sesion, include_hidden)
    else:
        cuerpos = list(sesion.doc.estado_final.cuerpos.values())
    if existente := next((a for a in archivos_de_malla(ruta) if a.exists() and not overwrite), None):
        raise error("FILE_EXISTS", f"Ya existe el archivo: {existente}")
    if options:
        _revisar_opciones(ruta, options)
    if ruta.suffix.lower() not in formatos_exportacion():    # antes de crear carpetas para nada
        raise error("INVALID_FORMAT", f"Formato no soportado: {ruta.suffix or '(sin extensión)'} (usá "
                    f"{', '.join(sorted(formatos_exportacion()))}).")
    nuevas = crear_carpeta(ruta.parent) if create_folders else []
    if not ruta.parent.is_dir():
        raise error("FILE_NOT_FOUND", f"No existe la carpeta: {ruta.parent}",
                    "export crea las carpetas que faltan con create_folders=true.")
    try:
        resultado = _exportar_a(sesion, cuerpos, ruta, options)
    except BaseException:
        borrar_carpetas(nuevas)
        raise
    if nuevas:
        sesion.avisar(f"Se creó la carpeta {ruta.parent}.")
    return resultado


def _revisar_opciones(ruta, options):
    """P-511: antes de crear carpetas, las opciones tienen que ser de un formato de plugin y valer."""
    formato = sdk_formatos_archivo.de(ruta, "exportar")
    if formato is None or not formato.opciones:
        raise error("INVALID_ARGUMENTS", f"{ruta.suffix or 'Ese formato'} no tiene opciones de exportación.",
                    "Solo las tienen los formatos de plugin que las declaran: list_plugins › formats › export_options.")
    try:
        sdk_formatos_archivo.completar_opciones(formato, options)
    except sdk_formatos_archivo.ErrorFormato as e:
        raise error("INVALID_ARGUMENTS", str(e), "Las opciones válidas están en list_plugins › formats › export_options.") from None


def _exportar_a(sesion, cuerpos, ruta, options=None):
    formato = {"stp": "step"}.get(ruta.suffix.lower().lstrip("."), ruta.suffix.lower().lstrip("."))
    if formato in ("step", "iges", "brep"):   # B-68: los formatos B-rep dejan afuera las mallas: avisarlo
        omitidas = cuerpos_de_malla(cuerpos)
        if omitidas:
            sesion.avisar(f"{len(omitidas)} cuerpo(s) de malla no se pueden guardar en .{formato} "
                          f"(solo B-rep): {', '.join(sesion.nombre_cuerpo(c) for c in omitidas)} quedaron afuera; "
                          "convertilos antes con convert_mesh si los querés.")
    avisos = []
    n = exportar(cuerpos, ruta, propiedades=sesion.doc.propiedades, componentes=sesion.doc.estado_final.componentes,
                 opciones=options, avisos=avisos)
    for aviso in avisos:
        sesion.avisar(aviso + ".")
    sdk.emitir("exportado", sesion.doc, {"ruta": str(ruta.resolve()), "formato": ruta.suffix.lower().lstrip("."),
                                         "cuerpos": [c.id for c in cuerpos]})
    resultado = {"path": str(ruta.resolve()), "format": ruta.suffix.lower().lstrip("."),
                 "bodies": [c.id for c in cuerpos], "size_bytes": ruta.stat().st_size}
    if isinstance(n, int):
        resultado["triangles"] = n
    return resultado


def _pila(sesion):
    doc = sesion.doc
    return {"timeline_steps": len(doc.operaciones), "bodies": len(doc.estado_final.cuerpos),
            "can_undo": doc.puede_deshacer(), "can_redo": doc.puede_rehacer()}


def _aplicar_pila(sesion, accion):
    """B-766: en vivo, la ventana deshace/rehace por su camino (`_deshacer_doc`: relee espacios y muestra u oculta los
    bocetos consumidos); sin ventana, directo."""
    if sesion.al_deshacer is not None:
        sesion.al_deshacer(accion)
        return
    accion()
    if sesion.al_cambiar_espacios is not None:
        sesion.al_cambiar_espacios()


@herramienta("undo", "documento", "Deshace el último cambio del documento (cada herramienta que modifica es un paso).",
             modifica=True, transaccion=False)
def undo(sesion):
    if not sesion.doc.puede_deshacer():
        raise error("NOTHING_TO_UNDO", "No hay nada para deshacer.")
    _aplicar_pila(sesion, sesion.doc.deshacer)
    return _pila(sesion)


@herramienta("redo", "documento", "Rehace el último cambio deshecho.", modifica=True, transaccion=False)
def redo(sesion):
    if not sesion.doc.puede_rehacer():
        raise error("NOTHING_TO_REDO", "No hay nada para rehacer.")
    _aplicar_pila(sesion, sesion.doc.rehacer)
    return _pila(sesion)


@herramienta("get_timeline", "documento", "Pasos del timeline en orden: índice, id, tipo, nombre, carpeta (group, o "
             "null), suprimido, estado (ok, warning, error, suppressed, rolled_back), mensaje, params guardados "
             "(expresiones como «5 * placa»), values (en mm o grados) y, en primitivas y Mover, aliases de cada "
             "argumento (length → ancho = X…), que edit_feature también acepta.")
def get_timeline(sesion, include_params: bool = True):
    """
    include_params: false para omitir los parámetros de cada paso (respuesta más corta).
    """
    doc = sesion.doc
    nombres = _nombres_parametros(doc) if include_params else {}
    pasos = []
    for i, (op, r) in enumerate(zip(doc.operaciones, doc.resultados, strict=False)):
        g = doc.grupo_de(op.id)
        paso = dict(_paso_info(op), index=i, suppressed=op.suprimida, status=ESTADOS.get(r.estado, r.estado),
                    group={"id": g["id"], "name": g["nombre"]} if g else None, message=r.mensaje)
        if isinstance(op, OpCongelada):
            paso["frozen"] = True
        if include_params:
            paso["params"] = _params_json(op)
            paso["values"] = _valores_json(op, nombres)
            alias = _alias_del_paso(op)
            if alias:
                paso["aliases"] = alias
        pasos.append(paso)
    return {"steps": pasos, "marker": doc.marcador}


# Nombres de las herramientas que edit_feature acepta además de los de la receta (que no cambian).
_ALIAS = {
    "primitiva": {"length": "ancho", "width": "largo", "height": "alto", "radius": "radio",
                  "major_radius": "radio_mayor", "minor_radius": "radio_menor"},
    "mover": {"pivot": "pivote"},
    "extrusion": {"profile": "perfiles"},
}
_ALIAS["sup_primitiva"] = _ALIAS["primitiva"]
# B-477: los mismos nombres y valores en inglés que `sweep` y `create_surface_sweep` (taper_angle, rail_scale="stretch"…).
_ALIAS["barrido"] = {"path_distance": "distancia", "taper_angle": "conicidad", "twist_angle": "torsion",
                     "orientation": "orientacion", "rail_scale": "escala_carril", "extent": "extension",
                     "rail_distance": "distancia_carril", "chain": "cadena", "operation": "operacion"}
_ALIAS["sup_barrido"] = {k: v for k, v in _ALIAS["barrido"].items() if k != "operation"}
_VALORES_ALIAS = {
    "orientacion": {"perpendicular": "perpendicular", "parallel": "paralela", "aligned": "alineada"},
    "escala_carril": {"scale": "escalar", "stretch": "estirar", "none": "ninguna"},
    "extension": {"full": "completa", "full_extents": "completa", "perpendicular": "perpendicular"},
    "operacion": {"new_body": "nuevo", "join": "unir", "cut": "cortar", "intersect": "intersecar"},
}
_PIVOTE_ORIGEN = {"tipo": "punto", "id": "O"}


def _alias_del_paso(op):
    """{argumento de la herramienta: campo guardado} que valen para ESTE paso (en una caja, length → ancho, que es
    el tamaño en X). Así get_timeline dice qué campo es qué sin tener que conocer la receta."""
    alias = _ALIAS.get(op.TIPO, {})
    if op.TIPO in ("primitiva", "sup_primitiva"):
        campos = getattr(op, "CAMPOS", {}).get(op.p.get("forma"), [])
        alias = {a: c for a, c in alias.items() if c in campos}
    return dict(alias)


def _traducir_alias(op, params):
    alias = _ALIAS.get(op.TIPO, {})
    salida = {}
    for k, v in params.items():
        clave = alias.get(k, k)
        if clave in salida:
            otro = next(a for a, c in alias.items() if c == clave)
            raise error("INVALID_ARGUMENTS", f"{otro} y {clave} son el mismo campo: indicá uno solo.")
        if op.TIPO in ("barrido", "sup_barrido") and isinstance(v, str):
            v = _VALORES_ALIAS.get(clave, {}).get(v, v)
        salida[clave] = v
    return salida


def _pivote(valor):
    """Valor de 'pivote' de un paso Mover: None (centro), el origen o una referencia a un punto o vértice. Las
    demás formas cortas (punto de construcción, de boceto…) las traduce `traducir_referencias`."""
    if valor is None or (isinstance(valor, str) and valor.strip().lower() in ("center", "centro", "")):
        return None
    if isinstance(valor, str) and valor.strip().lower() in ("origin", "origen"):
        return dict(_PIVOTE_ORIGEN)
    if isinstance(valor, dict) and "tipo" in valor and valor.get("tipo") not in ("punto", "vertice", "punto_boceto"):
        raise error("INVALID_ARGUMENTS", f"pivote no acepta {valor!r}: tiene que ser un punto.",
                    "pivote acepta 'center', 'origin', un punto de construcción, {'sketch': …, 'point': n} o una "
                    "referencia {'tipo': 'punto', 'id': 'O'}.")
    return valor


def _exigir_tipos(op, params):
    """Un campo que guarda una referencia o una lista (por defecto None o lista, y no es una expresión) no acepta un
    texto ni un número: sin este control el paso fallaba con «Error inesperado: string indices must be integers»."""
    for k, v in params.items():
        defecto = op.PARAMS.get(k)
        if k in op.EXPRESIONES or v is None or not (defecto is None or isinstance(defecto, list)):
            continue
        if isinstance(v, (dict, list)) if defecto is None else isinstance(v, list):
            continue
        raise error("INVALID_ARGUMENTS", f"«{k}» del paso «{op.nombre}» guarda "
                    f"{'una referencia (punto, eje, plano, cara…)' if defecto is None else 'una lista'}, "
                    f"no {v!r}.", "Mirá el formato con get_timeline o describe_operation; null = valor por defecto.")


@herramienta("edit_feature", "documento", "Cambia parámetros de un paso del timeline (conserva su id) y recalcula. "
             "Si el paso u otro posterior queda con error, el cambio se descarta. Usa los nombres de get_timeline; "
             "en primitivas también acepta los de las herramientas: length (= ancho, X), width (= largo, Y), "
             "height (= alto, Z), radius (= radio), major_radius, minor_radius; en Barrido, los de sweep (taper_angle, "
             "path_distance, orientation=parallel…). En pasos Mover, pivot/pivote acepta "
             "'center' u 'origin'. Devuelve params (lo guardado, con sus expresiones) y values (cuánto da cada una, en mm o "
             "grados). Los campos que guardan una referencia (pivote, eje, plano, cara…) aceptan la referencia guardada "
             "o las formas cortas que no dependen de la pieza terminada: \"XY\", \"Z\", \"O\", construcción y bocetos "
             "por id o nombre, {\"sketch\": …, \"point\" | \"curve\" | \"profile\": …}, {\"body\": …} y nombres de "
             "cuerpo en los campos de ids de cuerpo; no aceptan ids de find_faces ni selectores.", modifica=True)
def edit_feature(sesion, feature: str, params: dict):
    """
    feature: id (p. ej. "op3") o nombre del paso.
    params: parámetros a cambiar, con los nombres que muestra get_timeline, p. ej. {"distancia": "15 mm"}.
    """
    from .herramientas_avanzado import traducir_referencias     # diferido: no cambia el orden del catálogo
    op = sesion.paso(feature)
    sesion.doc.exigir_editable(op.id)      # P-404: sin su plugin no se edita
    params = _traducir_alias(op, params)
    desconocidos = [k for k in params if k not in op.PARAMS]
    if desconocidos:
        alias = _ALIAS.get(op.TIPO)
        extra = f" También acepta: {', '.join(f'{a} (= {c})' for a, c in alias.items())}." if alias else ""
        raise error("INVALID_ARGUMENTS", f"El paso «{op.nombre}» ({op.TIPO}) no tiene: {', '.join(desconocidos)}.",
                    f"Parámetros de '{op.TIPO}': {', '.join(op.PARAMS)}.{extra}")
    if op.TIPO == "mover" and "pivote" in params:
        params["pivote"] = _pivote(params["pivote"])
    params, _ = traducir_referencias(sesion, type(op), params, actuales=op.p, elementos=False)
    _exigir_tipos(op, params)
    params = {k: op.PARAMS[k] if v is None and k in op.EXPRESIONES else v for k, v in params.items()}   # null = por defecto (B-261)
    if not params:
        raise error("INVALID_ARGUMENTS", "No se indicó ningún parámetro para cambiar.",
                    f"Parámetros de '{op.TIPO}': {', '.join(op.PARAMS)}.")
    # Las caras/aristas de un paso son referencias PERSISTENTES (dicts con firma), no selectores. Un selector no se
    # puede traducir acá: se evaluaría sobre la pieza terminada y no sobre la de antes del paso. Sin este control el
    # paso fallaba con un error interno («string indices must be integers»), visto en la prueba real del 2026-10-09.
    for k, v in params.items():
        if v == op.PARAMS.get(k):
            continue          # B-1368: volver al valor por defecto (cara: null) no es cambiarla por texto
        if _tiene_referencias(op.p.get(k)) and not _tiene_referencias(v):
            raise error("INVALID_ARGUMENTS", f"«{k}» del paso «{op.nombre}» guarda referencias a caras o aristas, no "
                        "texto: con edit_feature no se cambia.",
                        "Borrá el paso (delete_feature) y crealo de nuevo con su herramienta eligiendo con selectores "
                        "(p. ej. shell con faces=\">Z\"), o deshacelo con undo si recién lo creaste.")
    nueva = op.copia()
    nueva.p.update(copy.deepcopy(params))
    if nueva.p != op.p:          # sin cambiar nada, la forma guardada queda: no se renueva el cálculo
        nueva.p.update({k: nueva.PARAMS[k] for k in VERSIONES_QUE_SE_RENUEVAN if k in nueva.PARAMS})     # B-1464, SOLIDO-23
    if (nueva.TIPO == "plano" and nueva.p.get("tipo") == "angulo" and nueva.p.get("refs")
            and nueva.p["refs"] != op.p.get("refs") and "eje_0" not in params):
        from ..timeline.entidades import como_eje, resolver
        from ..timeline.ops_construir import eje_cero
        estado = sesion.doc.estado_en(sesion.doc.indice(op.id))
        nueva.p["eje_0"] = eje_cero(como_eje(resolver(nueva.p["refs"][0], estado))[1])
    from ..sdk import _permitir_archivos
    _permitir_archivos(nueva.TIPO, params)     # P-424: la ruta la puso quien llama, no un archivo
    antes = sesion._estados_pasos().get(op.id)
    res = sesion.doc.reemplazar(op.id, nueva)
    if res.estado == "aviso" and (res.estado, res.mensaje) == antes:   # sigue avisando: la transacción solo cuenta lo nuevo
        sesion.avisar(f"{nueva.nombre} ({nueva.id}): {res.mensaje}")
    if nueva.TIPO == "patron" and {"d1", "d2", "angulo", "distribucion"} & set(params):
        sesion.avisar(f"«{nueva.nombre}»: {nueva.aclaracion_distancias()}")
    return dict(_paso_info(nueva), params=_params_json(nueva),
                values=_valores_json(nueva, _nombres_parametros(sesion.doc)))


def _componente_sin_cuerpo(sesion, op):
    """B-180: el primer componente posterior que usa un cuerpo de `op` y quedó con error al suprimirlo."""
    doc = sesion.doc
    i = doc.indice(op.id)
    for o in doc.operaciones[i + 1:doc.marcador]:
        if (o.TIPO == "componente" and doc.resultados[doc.indice(o.id)].estado == "error"
                and any(str(c).split(".")[0] == op.id for c in o.p.get("cuerpos") or [])):
            return o
    return None


def _exigir_sin_componente(sesion, op):
    """B-180/B-1253: rechaza suprimir `op` diciendo qué componente hay que suprimir antes."""
    componente = _componente_sin_cuerpo(sesion, op)
    if componente is not None:
        raise error("BODY_NOT_FOUND",
                    f"Para suprimir «{op.nombre}» ({op.id}) hay que suprimir antes el componente "
                    f"«{componente.nombre}» ({componente.id}), que usa el cuerpo que crea.",
                    f"suppress_feature con feature=[\"{componente.id}\", \"{op.id}\"].")


@herramienta("suppress_feature", "documento", "Suprime o reactiva uno o varios pasos del timeline (suprimido = no se "
             "calcula). Con dos o más pasos, un solo paso de deshacer y lo que dependa de ellos queda con error, avisado, "
             "sin rechazar todo; con uno solo (texto o lista de uno) se rechaza si algo se rompe.", modifica=True)
def suppress_feature(sesion, feature: str | list[str], suppressed: bool = True):
    """
    feature: id o nombre del paso, o una lista de ellos (de dos o más: lo que dependa queda con error en vez de rechazar).
    suppressed: true para suprimir, false para reactivar.
    """
    if isinstance(feature, list):
        if not feature:
            raise error("INVALID_ARGUMENTS", "Indicá al menos un paso.")
        ops = list(dict.fromkeys(sesion.paso(f).id for f in feature))
        cambiados = [i for i in ops if sesion.paso(i).suprimida != suppressed]
        sesion.tolerar_errores = len(cambiados) > 1    # dos o más cambios: lo que dependa queda en rojo, con aviso; uno solo, estricto (ASM-8)
        for i in cambiados:
            sesion.doc.suprimir(i, suppressed)
        if suppressed and len(cambiados) == 1:
            _exigir_sin_componente(sesion, sesion.paso(cambiados[0]))
        if len(cambiados) < len(ops):
            sesion.avisar(f"{len(ops) - len(cambiados)} paso(s) ya estaban "
                          f"{'suprimidos' if suppressed else 'activos'}: no cambiaron.")
        return {"features": [_paso_info(sesion.paso(i)) for i in ops], "suppressed": suppressed}
    op = sesion.paso(feature)
    if op.suprimida == suppressed:
        sesion.avisar(f"«{op.nombre}» ya estaba {'suprimido' if suppressed else 'activo'}: no cambió nada.")
    else:
        sesion.doc.suprimir(op.id, suppressed)
        if suppressed:
            _exigir_sin_componente(sesion, op)
    return dict(_paso_info(op), suppressed=suppressed)


@herramienta("delete_feature", "documento", "Borra pasos del timeline (una lista va junta, en un solo deshacer). "
             "No se puede si otro paso de fuera los usa.", modifica=True)
def delete_feature(sesion, feature: str | list[str]):
    """
    feature: id, nombre o lista de ellos.
    """
    if isinstance(feature, list):
        if not feature:
            raise error("INVALID_ARGUMENTS", "Indicá al menos un paso.")
        ops = list(dict.fromkeys(sesion.paso(f).id for f in feature))
        infos = [_paso_info(sesion.paso(i)) for i in ops]
        sesion.doc.eliminar_varios(ops)
        return {"features": infos, "deleted": True}
    op = sesion.paso(feature)
    sesion.doc.eliminar(op.id)
    return dict(_paso_info(op), deleted=True)


def _exigir_no_id(nombre, id_propio):
    """Un nombre con forma de id (op3, op3.c1) taparía al paso o cuerpo con ese id: la búsqueda mira ids primero."""
    if re.fullmatch(r"op\d+(\.c\d+)?", nombre, re.IGNORECASE) and nombre.casefold() != id_propio.casefold():
        raise error("INVALID_ARGUMENTS", f"«{nombre}» tiene la forma de un id de paso o de cuerpo (op3, op3.c1) y se "
                    "confundiría con él.", "Elegí otro nombre, p. ej. «Brazo izquierdo».")


def _avisar_duplicado(sesion, nuevo, id_propio, cuerpos):
    """B-54: renombrar a un nombre que ya existe deja dos iguales y la búsqueda por nombre pasa a dar
    AMBIGUOUS_REFERENCE. Se avisa (no se rechaza: las copias de un patrón comparten nombre a propósito)."""
    if cuerpos:
        repetidos = [c.id for c in sesion.doc.estado_final.cuerpos.values()
                     if c.id != id_propio and sesion.nombre_cuerpo(c).casefold() == nuevo.casefold()]
    else:
        repetidos = [o.id for o in sesion.doc.operaciones
                     if o.id != id_propio and o.nombre.casefold() == nuevo.casefold()]
    if repetidos:
        sesion.avisar(f"Ya hay {'un cuerpo' if cuerpos else 'un paso'} llamado «{nuevo}» "
                      f"({', '.join(repetidos)}): buscarlo por nombre va a dar AMBIGUOUS_REFERENCE; usá el id.")


@herramienta("rename", "documento", "Renombra un paso del timeline o un cuerpo. Con una lista en target, todos "
             "toman el mismo nombre en un solo paso de deshacer (renombrar varios en el navegador).", modifica=True)
def rename(sesion, target: str | list[str], new_name: str, kind: Literal["auto", "feature", "body"] = "auto"):
    """
    target: id o nombre actual del paso o del cuerpo; o una lista de ellos, para ponerles a todos new_name.
    new_name: nombre nuevo (no vacío).
    kind: "feature" o "body" para desambiguar; "auto" busca primero entre los pasos y después entre los cuerpos.
    """
    nuevo = new_name.strip()
    if not nuevo:
        raise error("INVALID_ARGUMENTS", "El nombre nuevo está vacío.")
    varios = isinstance(target, list)
    if varios and not target:
        raise error("INVALID_ARGUMENTS", "La lista de elementos a renombrar está vacía.")
    # primero se encuentran todos: al renombrar, el nombre nuevo no puede volver ambiguo al que falta buscar
    elegidos = {}
    for t in target if varios else [target]:
        que, objeto = _a_renombrar(sesion, t, kind)
        elegidos[que, objeto.id] = objeto
    hechos = []
    for (que, ident), objeto in elegidos.items():
        _exigir_no_id(nuevo, ident)
        if not varios:                          # con varios, los nombres repetidos son lo pedido
            _avisar_duplicado(sesion, nuevo, ident, cuerpos=que == "body")
        if que == "feature":
            anterior = objeto.nombre
            sesion.doc.renombrar(ident, nuevo)
        else:
            anterior = sesion.nombre_cuerpo(objeto)
            sesion.doc.set_propiedad([ident], "nombre", nuevo)
        hechos.append({"kind": que, "id": ident, "old_name": anterior, "new_name": nuevo})
    return {"renamed": hechos, "new_name": nuevo} if varios else hechos[0]


def _a_renombrar(sesion, target, kind):
    """("feature", paso) o ("body", cuerpo) que nombra `target`."""
    if kind in ("auto", "feature"):
        try:
            return "feature", sesion.paso(target)
        except ErrorAPI as e:
            if kind == "feature" or e.error_kind != "FEATURE_NOT_FOUND":
                raise
    try:
        return "body", sesion.cuerpo(target)
    except ErrorAPI as e:
        if kind == "body" or e.error_kind != "BODY_NOT_FOUND":
            raise
        raise error("NOT_FOUND", f"No existe un paso ni un cuerpo '{target}'.") from None


# ---------------------------------------------------------------- recuperación (P21)
@herramienta("list_recoverable_documents", "documento", "Lista los autoguardados pendientes de recuperar "
             "(cambios que no se llegaron a guardar): los de documentos «Sin título» y, si se pasan "
             "`recent`, el autoguardado más nuevo de cada uno de esos proyectos.", modifica=False)
def list_recoverable_documents(sesion, recent: list[str] | None = None):
    """
    recent: rutas de proyectos propios que también revisar; vacío = solo los «Sin título» huérfanos.
    """
    from ..io_archivos import proyecto
    return {"pending": proyecto.pendientes_de_recuperacion(recent or [])}


@herramienta("recover_document", "documento", "Recupera una copia de autoguardado y la deja como documento "
             "activo, como el botón Abrir de «Documentos recuperados»: huérfanos entran como «Recuperado» sin "
             "ruta; con project, guardar a mano pisa el proyecto original. Si el actual tiene cambios sin "
             "guardar falla con UNSAVED_CHANGES, salvo discard=true.", modifica=True, transaccion=False)
def recover_document(sesion, path: str, project: str | None = None, discard: bool = False):
    """
    path: ruta de la copia de autoguardado (de list_recoverable_documents).
    project: ruta del proyecto original si la copia era de un proyecto con ruta; vacío = huérfano.
    discard: true para descartar los cambios sin guardar del documento actual.
    """
    from ..io_archivos import proyecto
    if not Path(path).is_file():
        raise error("FILE_NOT_FOUND", f"No existe el autoguardado: {path}")
    if project is not None and not Path(project).is_file():
        raise error("FILE_NOT_FOUND", f"No existe el proyecto original: {project}")
    _exigir_sin_cambios(sesion, discard)
    try:
        sesion.reemplazar_doc(proyecto.abrir_recuperado(path, project or None))
    except (proyecto.ErrorProyecto, OSError, ValueError) as e:
        raise error("OPERATION_FAILED", f"No se pudo recuperar el autoguardado: {e}") from None
    return _resumen(sesion)


@herramienta("discard_recoverable_document", "documento", "Suprime una copia de autoguardado de la lista de "
             "documentos recuperables (el botón Suprimir de «Documentos recuperados»). Borra SOLO la copia "
             "(*.autoguardado.omnicad), nunca el proyecto guardado ni otro archivo; no cambia el documento abierto.",
             modifica=False)
def discard_recoverable_document(sesion, path: str):
    """
    path: ruta de la copia de autoguardado (de list_recoverable_documents).
    """
    from ..io_archivos import proyecto
    ruta = Path(path)
    if not proyecto.es_copia_de_autoguardado(ruta):
        raise error("INVALID_ARGUMENTS", f"«{ruta.name}» no es una copia de autoguardado (*.autoguardado.omnicad): "
                    "no se borra.", "Las copias salen de list_recoverable_documents (campo backup).")
    if not ruta.is_file():
        raise error("FILE_NOT_FOUND", f"No existe el autoguardado: {path}")
    try:
        proyecto.suprimir_copia(ruta)
    except OSError as e:
        raise error("OPERATION_FAILED", f"No se pudo suprimir el autoguardado: {e}") from None
    return {"discarded": str(ruta)}
