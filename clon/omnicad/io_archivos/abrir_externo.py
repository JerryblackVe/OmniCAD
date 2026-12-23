# -*- coding: utf-8 -*-
"""
Archivo › Abrir para archivos que no son proyectos de OmniCAD: cada uno crea un documento nuevo con UN paso
en el timeline (como Fusion, que al abrir un STEP o un STL crea un diseño nuevo con su paso de importación).

  STEP (.step/.stp)   → Importar STEP con nombres, colores y componentes (XCAF)
  IGES (.iges/.igs)   → Importar IGES
  Mallas (.stl/.obj/.3mf/.ply) → Insertar malla (las unidades del archivo se eligen; el 3MF trae las suyas)
  DXF (.dxf)          → Boceto sobre el plano XY
  BREP (.brep/.brp)   → Operación base con sus sólidos y superficies (el B-rep de OpenCascade que escribe Exportar)
  De un plugin        → Insertar malla u Operación base, según lo que devuelva (`sdk_formatos_archivo`)
  Fusion (.f3d/.f3z)  → Operación base con los cuerpos que trae el archivo, leídos SIN Fusion (`f3d_nativo`).
                        Si eso falla y Fusion está abierto con su complemento, se convierte por el puente
                        (`puente_fusion`, que además trae los parámetros). El historial de Fusion NO se traduce.

`operacion_para_insertar` arma el mismo paso (STEP, IGES, malla, Fusion u otro diseño .omnicad) para agregarlo al documento
ACTUAL, como Insertar de Fusion (la herramienta insert_file).

Sin Qt: lo usan la ventana, la API, la CLI y el MCP.
"""
import math
from pathlib import Path

from .. import sdk_formatos_archivo
from ..nucleo import consultas
from ..nucleo import geometria as geo
from ..nucleo import intercambio
from ..timeline.documento import Documento, ErrorDocumento
from ..timeline.operaciones import OpBoceto, OpImportarSTEP, OpOperacionBase, operacion_desde_dict
from ..timeline.ops_insertar import OpImportarIGES
from ..timeline.ops_malla import OpInsertarMalla
from ..timeline.parametros import ANGULO, ESCALAR, LONGITUD, ErrorExpresion, TablaParametros
from . import puente_fusion
from .dxf import leer_dxf
from ..registro_uso.ganchos import archivo as _registrar_archivo

FORMATOS = {".step": "STEP", ".stp": "STEP", ".iges": "IGES", ".igs": "IGES", ".stl": "STL", ".obj": "OBJ",
            ".3mf": "3MF", ".ply": "PLY", ".dxf": "DXF", ".brep": "BREP", ".brp": "BREP",
            ".f3d": "Fusion 360", ".f3z": "Fusion 360"}
MALLAS = (".stl", ".obj", ".3mf", ".ply")
UNIDADES_MALLA = ("mm", "cm", "m", "pulgadas", "pies")
INSERTABLES = (".step", ".stp", ".iges", ".igs", ".brep", ".brp") + MALLAS + (".f3d", ".f3z", ".omnicad", ".fclone")
_LONGITUDES_FUSION = {"mm", "cm", "m", "in", "ft"}
_TOLERANCIA_VOLUMEN = 0.01            # con Fusion: 1 % (en superficies libres los núcleos difieren ~0,5 %)


class ErrorAbrir(ValueError):
    """No se pudo abrir el archivo: el mensaje dice por qué y qué hacer."""


def formatos():
    """{extensión: nombre} de lo que se abre como documento nuevo: los propios y los de los plugins."""
    return {**FORMATOS, **sdk_formatos_archivo.etiquetas("importar")}


def insertables():
    return INSERTABLES + tuple(sdk_formatos_archivo.etiquetas("importar"))


def es_externo(ruta):
    return Path(ruta).suffix.lower() in formatos()


def pide_unidades(ruta):
    """Las mallas sin unidades en el archivo (STL, OBJ, PLY) necesitan que se elija la unidad."""
    return Path(ruta).suffix.lower() in (".stl", ".obj", ".ply")


@_registrar_archivo("archivo_abrir")
def documento_desde_archivo(ruta, unidades="mm", progreso=None, esperar=None):
    """Abre `ruta` como documento nuevo. Devuelve (documento, avisos). Lanza ErrorAbrir o
    puente_fusion.ErrorPuenteFusion (Fusion no disponible: el mensaje trae los pasos para hacerlo a mano).
    `progreso(texto)`, si se pasa, se llama al empezar cada etapa de un .f3d/.f3z (la lenta). `esperar(segundos)`: la
    ventana avisa y repinta mientras el cálculo corre en un proceso aparte (B-337)."""
    ruta = Path(ruta)
    ext = ruta.suffix.lower()
    if ext not in formatos():
        raise ErrorAbrir(f"Formato no soportado: {ext or '(sin extensión)'}. "
                         f"Se abren: .omnicad, {', '.join(sorted(formatos()))}.")
    if not ruta.is_file():
        raise ErrorAbrir(f"No existe el archivo: {ruta}")
    doc, avisos = Documento(), []
    doc.nombre = ruta.stem
    nombre = f"Importar {ruta.name}"
    fusion, ocultos, bocetos = None, [], []
    if ext in (".step", ".stp", ".iges", ".igs") + MALLAS or sdk_formatos_archivo.de(ruta, "importar"):
        op = operacion_para_insertar(ruta, doc.nuevo_id(), unidades, esperar)
    elif ext == ".dxf":
        op = OpBoceto(doc.nuevo_id(), "Boceto1", boceto=_boceto_dxf(ruta, avisos), plano="XY")
    elif ext in (".brep", ".brp"):
        # Sin historial, como la «operación base» que crea Fusion al traer geometría suelta: el B-rep va en la receta.
        oid = doc.nuevo_id()
        op = OpOperacionBase(oid, nombre, cuerpos=_cuerpos_brep(ruta, oid))
    else:
        op, fusion = _paso_fusion(ruta, doc, nombre, avisos, progreso, ocultos, bocetos)
    if progreso is not None:
        progreso("Armando el documento…")
    doc.operaciones = [op] + [_paso_boceto(doc.nuevo_id(), k, b) for k, b in enumerate(bocetos, 1)]
    doc.marcador = len(doc.operaciones)
    if esperar is not None and not isinstance(op, OpInsertarMalla) and doc._prevuelo_corresponde(aparte=True):
        # B-337: el lector de OpenCascade no suelta el GIL (un STEP de 95 MB, minutos): en otro hilo la ventana seguiría
        # congelada. El proceso aparte de B-48 lo calcula y la ventana espera atendiendo con `esperar`. Una malla no usa
        # OpenCascade y numpy suelta el GIL: mandarla y traerla costaba 4,7 s de 15,6 con un STL de 100 MB (P-239).
        doc.al_esperar = esperar
        try:
            doc._aplicar_calculo(doc._solicitar_calculo("recalcular_documento", {"receta": doc.a_dict()}))
        except ErrorDocumento as e:
            raise ErrorAbrir(f"No se pudo leer {ruta.name}: {e}") from e
        finally:
            doc.al_esperar = None
    else:
        doc.recalcular(0)
    r = doc.resultados[0]
    if r.estado == "error":
        raise ErrorAbrir(f"No se pudo leer {ruta.name}: {r.mensaje}")
    if r.estado == "aviso":
        avisos.append(r.mensaje)
    if bocetos:          # B-1043: como en Fusion, los bocetos que ya dieron forma no tapan el modelo; quedan en el Navegador
        ocultos += [p.id for p in doc.operaciones[1:]]
        avisos.append("Los bocetos entran ocultos: se encienden con su ojo en el Navegador.")
    if ocultos:                                       # los cuerpos con el ojo cerrado en Fusion, cerrados acá también
        doc.propiedades.setdefault("__navegador__", {})["ocultos"] = sorted(ocultos)
    if fusion is not None:
        avisos += comparar_con_fusion(doc, fusion.get("cuerpos") or [])
    doc.modificado = False
    return doc, avisos


def _paso_fusion(ruta, doc, nombre, avisos, progreso=None, ocultos=None, bocetos=None):
    """Paso de un .f3d/.f3z. Primero se lee el B-rep que trae el archivo, SIN Fusion (`f3d_nativo`). Solo si eso
    falla y Fusion está abierto con el complemento, se le pide a Fusion (el puente también trae los parámetros).
    Devuelve (paso, resultado del puente o None) y agrega los avisos a `avisos`."""
    oid = doc.nuevo_id()
    try:
        return _operacion_f3d(ruta, oid, nombre, avisos, progreso, ocultos, bocetos), None
    except ErrorAbrir as e:
        error_nativo = e
    if puente_fusion.leer_info() is None:
        raise ErrorAbrir(f"{error_nativo}\n\n{puente_fusion.PASOS_A_MANO}") from None
    fusion = puente_fusion.convertir(ruta)
    op = OpImportarSTEP(oid, nombre, archivo=ruta.name, contenido=fusion["step_texto"], estructura=True)
    doc.parametros, extra = parametros_desde_fusion(fusion.get("parametros") or [])
    avisos += extra
    avisos.append("El historial de pasos de Fusion no se traduce todavía: entra la forma y los parámetros de "
                  "usuario (que no mueven la geometría importada).")
    return op, fusion


def _operacion_f3d(ruta, op_id, nombre, avisos, progreso=None, ocultos=None, bocetos=None):
    """Operación base con los cuerpos que trae el .f3d, leídos sin Fusion. Lanza ErrorAbrir si no se puede. Si se pasa
    la lista `ocultos`, se le agregan los ids de los cuerpos que Fusion tiene ocultos, y con `bocetos`, los bocetos del
    archivo (`f3d_nativo.leer_componentes`)."""
    from . import f3d_escena, f3d_historial, f3d_nativo        # perezoso: arma OpenCascade y numpy solo al abrir un .f3d
    try:
        visto = {}
        componentes, extra = f3d_nativo.leer_componentes(ruta, visto, progreso=progreso, bocetos=bocetos)
    except f3d_nativo.ErrorF3D as e:
        raise ErrorAbrir(str(e)) from None
    avisos += extra
    cobertura = f3d_historial.aviso(visto.get("historial") or [], len(bocetos or []), ruta.name)
    if cobertura:
        avisos.append(cobertura)
    varios = sum(len(c["marcos"]) for c in componentes) > 1
    cuerpos_del = {}                                  # nombre de componente → cuerpos que lo llevan (para numerarlos)
    for c in componentes:
        if c.get("nombre"):
            cuerpos_del.setdefault(c["nombre"], []).append(c)
    cuerpos, comps = [], {}                           # comps: nombre del componente → su clave (ASM-21, como Fusion)
    for c in componentes:
        base = None
        hermanos = cuerpos_del.get(c.get("nombre"), [])
        for n, M in enumerate(c["marcos"], 1):       # una copia por ocurrencia: la primera lleva el B-rep, las demás lo citan
            k = len(cuerpos) + 1
            if hermanos:                              # «Panel», «Pernos (2)», «Panel:2» (la copia, como en Fusion)
                orden = next(i for i, h in enumerate(hermanos, 1) if h is c)
                nombre_c = c["nombre"] + (f" ({orden})" if len(hermanos) > 1 else "")
                nombre_c += f":{n}" if len(c["marcos"]) > 1 else ""
            else:
                nombre_c = ruta.stem + (f" ({k})" if varios else "")
            d = {"id": f"{op_id}.c{k}", "nombre": nombre_c, "tipo": c["tipo"], "apariencia": None}
            if c.get("nombre"):                       # una copia del ensamble = un componente; sus cuerpos van juntos
                nombre_k = c["nombre"] + (f":{n}" if len(c["marcos"]) > 1 else "")
                d["componente"] = comps.setdefault(nombre_k, f"k{len(comps) + 1}")
            if base is None:
                d["brep"], base = intercambio.brep_a_texto(c["forma"]), d["id"]
            else:
                d["ref"] = base
            if not f3d_escena.es_identidad(M):
                d["matriz"] = [round(float(x), 9) for x in M.ravel()]
            cuerpos.append(d)
            if c.get("oculto") and ocultos is not None:
                ocultos.append(d["id"])
    return OpOperacionBase(op_id, nombre, cuerpos=cuerpos, componentes={k: n for n, k in comps.items()})


_PLANOS_ORIGEN = {"XY": ((0, 0, 1), (1, 0, 0)), "XZ": ((0, -1, 0), (1, 0, 0)), "YZ": ((1, 0, 0), (0, 1, 0))}


def _paso_boceto(op_id, k, b):
    """Paso Boceto de un boceto de .f3d (`f3d_bocetos`): sobre el plano de origen si coincide, o sobre su marco."""
    m = b["marco"]
    for plano, (n, u) in _PLANOS_ORIGEN.items():
        if all(math.isclose(x, y, abs_tol=1e-6) for x, y in zip([*m["normal"], *m["u"], *m["origen"]], [*n, *u, 0, 0, 0],
                                                                   strict=True)):
            return OpBoceto(op_id, f"Boceto{k}", boceto=b["boceto"], plano=plano)
    return OpBoceto(op_id, f"Boceto{k}", boceto=b["boceto"], plano="cara", marco=m)


@_registrar_archivo("archivo_importar")
def operacion_para_insertar(ruta, op_id, unidades="mm", esperar=None):
    """Insertar en el diseño actual de Fusion (Insertar desde mi PC / Insertar malla / Insertar componente): lee
    `ruta` y devuelve el paso con el contenido COPIADO adentro, listo para `doc.agregar`. STEP (con nombres,
    colores y componentes), IGES, malla (`unidades` para STL/OBJ/PLY), Fusion (.f3d/.f3z, leído sin Fusion) u otro
    diseño .omnicad (entra como componente). Lanza ErrorAbrir si no existe, no se puede leer o el formato no se inserta.
    `esperar(segundos)`: la pasa la ventana; un formato de plugin se lee entonces en el proceso aparte."""
    ruta = Path(ruta)
    ext = ruta.suffix.lower()
    if ext not in insertables():
        raise ErrorAbrir(f"Formato no soportado para insertar: {ext or '(sin extensión)'}. "
                         f"Se insertan: {', '.join(insertables())}.")
    if not ruta.is_file():
        raise ErrorAbrir(f"No existe el archivo: {ruta}")
    if formato := sdk_formatos_archivo.de(ruta, "importar"):
        return _operacion_de_plugin(formato, ruta, op_id, esperar)
    if ext in (".step", ".stp"):
        return OpImportarSTEP(op_id, f"Importar {ruta.name}", archivo=ruta.name, contenido=_texto(ruta),
                              estructura=True)
    if ext in (".iges", ".igs"):
        return OpImportarIGES(op_id, f"Importar {ruta.name}", archivo=ruta.name, contenido=_texto(ruta))
    if ext in (".brep", ".brp"):
        return OpOperacionBase(op_id, f"Insertar {ruta.name}", cuerpos=_cuerpos_brep(ruta, op_id))
    if ext in MALLAS:
        return OpInsertarMalla(op_id, f"Insertar {ruta.name}", archivo=ruta.stem, datos=_malla(ruta, unidades))
    if ext in (".f3d", ".f3z"):
        return _operacion_f3d(ruta, op_id, f"Insertar {ruta.name}", [])
    from ..timeline.ops_ensamblar import OpInsertarDiseno
    from . import proyecto
    try:
        otro = proyecto.abrir(ruta)
    except (proyecto.ErrorProyecto, OSError, ValueError, KeyError) as e:
        raise ErrorAbrir(f"No se pudo leer el diseño {ruta.name}: {e}") from None
    return OpInsertarDiseno(op_id, f"Insertar {ruta.stem}", archivo=ruta.stem, receta=otro.a_dict())


def _operacion_de_plugin(formato, ruta, op_id, esperar=None):
    """El paso nativo con lo que leyó el plugin: el diseño no necesita el plugin para volver a abrirse."""
    if esperar is not None:
        # P-409: un importador lento (o un cálculo de OpenCascade, que no suelta el GIL) no traba la ventana, y Cancelar
        # lo corta de verdad. Si allá no sale (no arranca, no tiene el plugin, o el plugin falla: pide la ventana o más
        # memoria), se lee acá como siempre. Una caída o el tope de tiempo NO: repetirlo acá tiraría o colgaría el programa.
        from ..nucleo import aislado
        try:
            r = aislado.correr_json("importar_de_plugin", {"ruta": str(ruta), "op_id": op_id},
                                    aislado.TOPE_PREVUELO_ABRIR, esperar)
        except (aislado.Cancelado, aislado.CaidaNativa, aislado.TiempoAgotado) as e:
            raise ErrorAbrir(f"El plugin «{formato.plugin}» no pudo leer {ruta.name}: {e}") from None
        except aislado.TareaAislada:
            r = {}
        if "op" in r:
            return operacion_desde_dict(r["op"])
    try:
        leido = sdk_formatos_archivo.leer(formato, ruta)
    except sdk_formatos_archivo.ErrorFormato as e:
        raise ErrorAbrir(str(e)) from None
    if isinstance(leido, sdk_formatos_archivo.Importado):
        return _operacion_de_importado(leido, ruta, op_id)
    if isinstance(leido, list):
        return OpOperacionBase(op_id, f"Importar {ruta.name}", cuerpos=_cuerpos_base(leido, ruta, op_id))
    return OpInsertarMalla(op_id, f"Importar {ruta.name}", archivo=ruta.stem, datos=leido.a_dict())


def _operacion_de_importado(leido, ruta, op_id):
    """P-511: los cuerpos con su nombre y color, el árbol de componentes que arman sus «grupo» ("Carcasa/Tapas") y el
    informe de la lectura, todo en el paso (el diseño no necesita el plugin para volver a abrirse)."""
    claves, componentes, cuerpos = {}, {}, []
    for k, (forma, tipo, nombre, color, grupo) in enumerate(leido.partes, 1):
        d = {"id": f"{op_id}.c{k}", "tipo": tipo, "apariencia": list(color) if color else None,
             "nombre": nombre or ruta.stem + (f" ({k})" if len(leido.partes) > 1 else ""),
             "brep": intercambio.brep_a_texto(forma)}
        padre = None
        for n, segmento in enumerate(grupo, 1):          # un componente por nivel, cada uno hijo del anterior
            ruta_grupo = tuple(grupo[:n])
            if ruta_grupo not in claves:
                claves[ruta_grupo] = f"k{len(claves) + 1}"
                componentes[claves[ruta_grupo]] = {"nombre": segmento, "padre": padre}
            padre = claves[ruta_grupo]
        if padre:
            d["componente"] = padre
        cuerpos.append(d)
    return OpOperacionBase(op_id, f"Importar {ruta.name}", cuerpos=cuerpos, componentes=componentes,
                           informe=leido.informe)


def _texto(ruta):
    try:
        return ruta.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise ErrorAbrir(f"No se pudo leer {ruta.name}: {e}") from None


def _malla(ruta, unidades):
    if unidades not in UNIDADES_MALLA:
        raise ErrorAbrir(f"Unidades de malla inválidas: {unidades} (usá {', '.join(UNIDADES_MALLA)}).")
    from ..nucleo import malla          # perezoso: la ventana importa este módulo al arrancar
    try:
        m = malla.leer(ruta) if ruta.suffix.lower() == ".3mf" else malla.leer(ruta, unidades=unidades)
    except (geo.ErrorGeometria, OSError, ValueError) as e:
        raise ErrorAbrir(f"No se pudo leer la malla {ruta.name}: {e}") from None
    return m.a_dict()


def _cuerpos_brep(ruta, op_id):
    """Cuerpos de un .brep para OpOperacionBase. Exportar escribe un cuerpo solo, o un compuesto con un hijo por
    cuerpo: cada hijo da un cuerpo por sólido o, si no tiene sólidos, un cuerpo de superficie."""
    try:
        forma = intercambio.leer_brep(ruta)
    except geo.ErrorGeometria:
        raise ErrorAbrir(f"No se pudo leer el BREP {ruta.name}: el archivo está dañado o no es un BREP de "
                         "OpenCascade.") from None
    hijos = consultas.hijos_compuesto(forma)
    partes = []
    for h in hijos:
        solidos = geo.solidos(h)
        if solidos:
            partes += [(s, "solido") for s in solidos]
        elif geo.caras(h):
            partes.append((h, "superficie"))
    if not partes:
        raise ErrorAbrir(f"El BREP {ruta.name} no tiene sólidos ni superficies.")
    return _cuerpos_base(partes, ruta, op_id)


def _cuerpos_base(partes, ruta, op_id):
    """(forma, tipo) → los cuerpos que guarda OpOperacionBase."""
    return [{"id": f"{op_id}.c{k}", "nombre": ruta.stem + (f" ({k})" if len(partes) > 1 else ""), "tipo": tipo,
             "apariencia": None, "brep": intercambio.brep_a_texto(f)} for k, (f, tipo) in enumerate(partes, 1)]


def _boceto_dxf(ruta, avisos):
    from .boceto_archivos import boceto_desde_primitivas
    try:
        primitivas = leer_dxf(ruta)
    except (ValueError, OSError) as e:
        raise ErrorAbrir(f"No se pudo leer el DXF {ruta.name}: {e}") from None
    if not primitivas:
        raise ErrorAbrir(f"El DXF {ruta.name} no tiene geometría 2D que se pueda leer. {primitivas.aviso}".strip())
    if primitivas.aviso:
        avisos.append(primitivas.aviso)
    return boceto_desde_primitivas(primitivas)


# ---------------------------------------------------------------- parámetros de Fusion
def _tipo_y_valor(p):
    """(tipo de OmniCAD, valor en mm/grados/número) de un parámetro de Fusion; valor en unidades internas de
    Fusion: cm para longitudes y radianes para ángulos. (None, None) si la unidad no es de longitud ni ángulo."""
    unidad, valor = (p.get("unidad") or "").strip(), p.get("valor")
    if not isinstance(valor, (int, float)):
        return None, None
    if unidad in _LONGITUDES_FUSION:
        return LONGITUD, valor * 10.0
    if unidad in ("deg", "rad"):
        return ANGULO, math.degrees(valor)
    if unidad == "":
        return ESCALAR, float(valor)
    return None, None


def _como_numero(tipo, valor):
    texto = f"{valor:.10g}"
    return {LONGITUD: f"{texto} mm", ANGULO: f"{texto} deg"}.get(tipo, texto)


def parametros_desde_fusion(lista):
    """Parámetros de usuario de Fusion → (TablaParametros, avisos). Se conserva la expresión si OmniCAD la entiende
    y da el MISMO valor que en Fusion; si no, queda el valor y el aviso dice cuál era la expresión. (En Fusion un
    número sin unidad toma la unidad del parámetro, p. ej. «2» en pulgadas: acá se compara para no equivocarse.)"""
    avisos, esperados, pendientes = [], {}, []
    for p in lista:
        nombre = str(p.get("nombre") or "")
        tipo, valor = _tipo_y_valor(p)
        if tipo is None:
            avisos.append(f"Parámetro «{nombre}» no se trajo: su unidad «{p.get('unidad')}» no es de longitud ni de ángulo.")
            continue
        esperados[nombre] = (tipo, valor)
        pendientes.append((nombre, str(p.get("expresion") or ""), tipo, str(p.get("comentario") or "")))
    tabla = TablaParametros()
    # Varias pasadas: un parámetro puede usar otro que viene más abajo en la lista.
    while pendientes:
        quedan = []
        for nombre, expr, tipo, comentario in pendientes:
            try:
                tabla.agregar(nombre, expr, tipo, comentario)
            except ErrorExpresion:
                quedan.append((nombre, expr, tipo, comentario))
        if len(quedan) == len(pendientes):
            break
        pendientes = quedan
    for nombre, expr, tipo, comentario in pendientes:
        try:
            tabla.agregar(nombre, _como_numero(tipo, esperados[nombre][1]), tipo, comentario)
            avisos.append(f"Parámetro «{nombre}»: la expresión «{expr}» no se pudo leer; quedó el valor.")
        except ErrorExpresion as e:
            del esperados[nombre]
            avisos.append(f"Parámetro «{nombre}» no se trajo: {e}")
    # Que cada uno valga lo mismo que en Fusion; si no, se fija el valor (y los que lo usan se recalculan).
    for _ in range(len(esperados) + 1):
        valores = tabla.valores()
        malos = [n for n, (_, v) in esperados.items() if not math.isclose(valores[n], v, rel_tol=1e-6, abs_tol=1e-9)]
        if not malos:
            break
        n = malos[0]
        expr = tabla.obtener(n).expresion
        tabla.modificar(n, _como_numero(esperados[n][0], esperados[n][1]))
        avisos.append(f"Parámetro «{n}»: «{expr}» no da lo mismo que en Fusion; quedó el valor.")
    return tabla, avisos


def comparar_con_fusion(doc, cuerpos_fusion):
    """Avisos si el volumen total importado no coincide con el que midió Fusion (control de la conversión)."""
    medidos = [c.get("volumen_mm3") for c in cuerpos_fusion if c.get("visible", True) and c.get("volumen_mm3") is not None]
    if not medidos or any(not isinstance(v, (int, float)) for v in medidos):
        return []
    fusion = sum(medidos)
    propio = sum(geo.volumen(c.forma) for c in doc.estado_final.cuerpos.values() if c.tipo == "solido")
    if fusion <= 0 or math.isclose(propio, fusion, rel_tol=_TOLERANCIA_VOLUMEN):
        return []
    return [f"El volumen importado ({propio:.3f} mm³) no coincide con el de Fusion ({fusion:.3f} mm³): revisá que "
            "estén todos los cuerpos (Fusion solo exporta los visibles)."]
