# -*- coding: utf-8 -*-
"""
Herramientas del grupo "vectores": TEXTO y VECTORES del boceto: fuentes instaladas, texto con todas sus opciones,
e Insertar SVG / DXF / imagen vectorizada en un boceto (nuevo sobre un plano o en uno que ya existe).

El texto de un boceto es una curva más (`add_text`): sus letras dan perfiles para extruir; `explode_text` lo
vuelve líneas y splines fijas. Los archivos se insertan con `insert_svg`, `insert_dxf` y `trace_image`.
Unidades: mm y grados. En el boceto, y crece hacia arriba (como en Fusion).
"""
import math
from pathlib import Path
from typing import Literal

from ..io_archivos.boceto_archivos import boceto_desde_primitivas, caja_primitivas
from ..nucleo import fuentes
from ..restricciones import ErrorBoceto
from ..restricciones.boceto import (MEDIDA_MINIMA, ArcoElipse, Elipse, Texto, _validar_opciones_texto, aviso_quitadas,
                                    puntos_de_elipse, validar_texto_boceto)
from ..timeline.operaciones import OpBoceto, _contenido_texto, texto_con_valores
from ..timeline.parametros import ESCALAR, ErrorExpresion, TablaParametros
from .errores import error
from .herramientas_boceto import (_claves, _dibujar, _exigir_finitos, _exigir_tamano, _informe_edicion, _paso,
                                  _rechazar_ignorados, _sincronizar_con_solver, _valor_expr, boceto_activo, boceto_resuelto, estado_solver,
                                  ligar_parametro_texto, nombre_nuevo, op_boceto, plano_o_cara,
                                  valores_cotas)
from .registro import Expr, herramienta

_ALINEACION = {"left": "izq", "center": "centro", "right": "der"}
_ANCLAJE = {"baseline": "base", "top": "arriba", "middle": "medio", "bottom": "abajo"}
_ALINEACION_INV = {v: k for k, v in _ALINEACION.items()}
_ANCLAJE_INV = {v: k for k, v in _ANCLAJE.items()}
_CAPITALIZACION = {"none": "ninguno", "upper": "mayusculas", "lower": "minusculas", "title": "titulo",
                   "small_caps": "versalitas"}
_DECORACION = {"none": "ninguno", "single": "simple", "double": "doble"}


def _archivo(path, extensiones, que):
    ruta = Path(str(path)).expanduser()
    if not ruta.is_file():
        raise error("FILE_NOT_FOUND", f"No existe el archivo: {path}")
    if ruta.suffix.lower() not in extensiones:
        raise error("UNSUPPORTED_FILE_TYPE", f"{que} lee archivos {', '.join(extensiones)}; llegó "
                    f"{ruta.suffix or '(sin extensión)'}.")
    return ruta


# ---------------------------------------------------------------- fuentes
@herramienta("list_fonts", "vectores",
             "Lista las fuentes que puede usar el texto de boceto: todas las instaladas (sistema, usuario y "
             "carpetas sumadas con add_font_folder), TrueType, OpenType, colecciones y variables. Usá el nombre de "
             "la familia en add_text(font=...); font también acepta la ruta a un .ttf/.otf. Las de un trazo "
             "(single_line, nombre terminado en SHX, como en Fusion) van primero: sus letras son líneas abiertas "
             "para grabar o marcar, no forman perfiles; hay tres propias (Trazo, Cursiva, Extendida).")
def list_fonts(sesion, query: str | None = None, limit: int = 100, include_styles: bool = False):
    """
    query: texto a buscar dentro del nombre de la familia (sin distinguir mayúsculas); vacío = todas.
    limit: cuántas familias devolver como máximo (1 a 1000).
    include_styles: true para incluir los estilos de cada familia (peso, cursiva y archivo).
    """
    if not 1 <= int(limit) <= 1000:
        raise error("INVALID_ARGUMENTS", "limit va de 1 a 1000.")
    todas = fuentes.catalogo()
    q = (query or "").strip().casefold()
    por_familia = {}
    for r in todas:
        if not q or q in r["familia"].casefold():
            por_familia.setdefault(r["familia"], []).append(r)
    nombres = sorted(por_familia, key=lambda n: (not por_familia[n][0].get("una_linea", False), n.casefold()))
    salida = []
    for n in nombres[:int(limit)]:
        regs = por_familia[n]
        e = {"name": n, "styles_count": len(regs), "variable": any("wght" in r["ejes"] for r in regs),
             "single_line": any(r.get("una_linea", False) for r in regs)}
        if include_styles:
            e["styles"] = [{"style": r["estilo"], "weight": r["peso"], "italic": r["cursiva"], "file": r["ruta"]}
                           for r in sorted(regs, key=lambda r: (r["peso"], r["cursiva"]))]
        salida.append(e)
    return {"families": salida, "matching": len(nombres), "total_families": len(fuentes.familias()),
            "total_fonts": len(todas), "folders": [str(c) for c in fuentes.carpetas_de_fuentes()]}


@herramienta("add_font_folder", "vectores",
             "Suma una carpeta de fuentes (.ttf, .otf y .ttc) a las que ve OmniCAD en "
             "esta sesión. Para que quede fija, definí la variable de entorno OMNICAD_FUENTES con la carpeta.")
def add_font_folder(sesion, path: str):
    """
    path: carpeta con las fuentes (se busca también en sus subcarpetas).
    """
    try:
        sumadas = fuentes.agregar_carpeta(path)
    except fuentes.ErrorFuente as e:
        raise error("FILE_NOT_FOUND", str(e)) from e
    return {"added_fonts": sumadas, "total_fonts": len(fuentes.catalogo()), "total_families": len(fuentes.familias())}


# ---------------------------------------------------------------- texto
def _texto_de(b, entity):
    c = b.curvas.get(entity)
    if not isinstance(c, Texto):
        existe = "no es un texto" if c is not None else "no existe"
        raise error("ENTITY_NOT_FOUND", f"La entidad {entity} {existe} en el boceto.",
                    "get_sketch lista las curvas; los textos tienen type 'text'.")
    return c


def _pivote_texto(b, tid, pivot):
    if isinstance(pivot, str):
        if pivot not in ("corner:bl", "corner:br", "corner:tl", "corner:tr", "corner:center"):
            raise error("INVALID_ARGUMENTS", "pivot es [x, y] o corner:bl, br, tl, tr o center.")
        return b.esquina_marco(tid, pivot.removeprefix("corner:"))
    if pivot is not None:
        if len(pivot) != 2:
            raise error("INVALID_ARGUMENTS", "pivot es [x, y] en mm.")
        _exigir_finitos({"pivot": pivot})
    return pivot


def _opciones_camino(path_entity, path_side, path_position, path_offset, fit_path, path_placement=None):
    """Opciones del texto en curva (solo las que llegaron). path_entity 0 = quitar el camino."""
    if path_side is not None and path_side not in ("left", "right"):
        raise error("INVALID_ARGUMENTS", "path_side es left o right.")
    if path_placement is not None and path_placement not in ("above", "below"):
        raise error("INVALID_ARGUMENTS", "path_placement es above o below.")
    if path_position is not None and not (math.isfinite(path_position) and 0.0 <= path_position <= 1.0):
        raise error("INVALID_ARGUMENTS", "path_position va de 0 a 1 (fracción del largo de la curva).")
    if path_offset is not None and not math.isfinite(path_offset):
        raise error("INVALID_ARGUMENTS", "path_offset tiene que ser un número finito (mm).")
    op = {}
    if path_entity is not None:
        op["camino"] = None if int(path_entity) == 0 else int(path_entity)
        if path_entity:
            op["camino_alineado"] = path_position is None
            if path_position is None:
                op["camino_pos"] = 0.5
    if path_side is not None:
        op["camino_lado"] = "izq" if path_side == "left" else "der"
    if path_placement is not None:
        op["camino_colocacion"] = "arriba" if path_placement == "above" else "abajo"
    if path_position is not None:
        op["camino_pos"] = float(path_position)
        op["camino_alineado"] = False
    if path_offset is not None:
        op["camino_desfase"] = float(path_offset)
    if fit_path is not None:
        op["camino_ajustar"] = bool(fit_path)
    return op


def _mm_de_caracter(character_spacing, letter_spacing, fuente, altura, negrita, cursiva):
    """Los mm de `character_spacing`, el % de Fusion (`fuentes.espaciado_cien`)."""
    if letter_spacing:
        raise error("INVALID_ARGUMENTS", "letter_spacing (mm) o character_spacing (%): uno de los dos.")
    _exigir_finitos({"character_spacing": character_spacing})
    return character_spacing * fuentes.espaciado_cien(fuente, altura, negrita, cursiva) / 100


def _opciones_texto(letter_spacing, line_spacing, align, anchor, box_width, flip_h, flip_v, kerning=None,
                    skew=None, scale_x=None, scale_y=None, baseline_shift=None, case=None, underline=None,
                    strikethrough=None, decoration_thickness=None, no_wrap=None, kerning_pairs=None):
    if align is not None and align not in _ALINEACION:
        raise error("INVALID_ARGUMENTS", "align es left, center o right.")
    if anchor is not None and anchor not in _ANCLAJE:
        raise error("INVALID_ARGUMENTS", "anchor es baseline, top, middle o bottom.")
    if case is not None and case not in _CAPITALIZACION:
        raise error("INVALID_ARGUMENTS", "case es none, upper, lower, title o small_caps.")
    for nombre, valor in (("underline", underline), ("strikethrough", strikethrough)):
        if valor is not None and valor not in _DECORACION:
            raise error("INVALID_ARGUMENTS", f"{nombre} es none, single o double.")
    if kerning_pairs is not None:
        try:
            pares = [[int(i), float(x)] for i, x in kerning_pairs]
        except (TypeError, ValueError):
            raise error("INVALID_ARGUMENTS", "kerning_pairs es una lista de [posición, mm].") from None
        if any(i < 0 or not math.isfinite(x) for i, x in pares):
            raise error("INVALID_ARGUMENTS", "kerning_pairs: posiciones desde 0 y valores finitos (mm).")
    _exigir_finitos({k: v for k, v in (("skew", skew), ("scale_x", scale_x), ("scale_y", scale_y),
                                       ("baseline_shift", baseline_shift),
                                       ("decoration_thickness", decoration_thickness)) if v is not None})
    op = {}
    for clave, valor in (("espaciado", letter_spacing), ("interlineado", line_spacing), ("ancho_caja", box_width),
                         ("voltear_h", flip_h), ("voltear_v", flip_v), ("kerning", kerning), ("inclinacion", skew),
                         ("escala_h", scale_x), ("escala_v", scale_y), ("desfase_base", baseline_shift),
                         ("grosor_decoracion", decoration_thickness), ("sin_division", no_wrap)):
        if valor is not None:
            op[clave] = valor
    if align is not None:
        op["alineacion"] = _ALINEACION[align]
    if anchor is not None:
        op["ancla_v"] = _ANCLAJE[anchor]
    if case is not None:
        op["capitalizacion"] = _CAPITALIZACION[case]
    if kerning_pairs is not None:
        op["ajustes_kerning"] = pares
    if underline is not None:
        op["subrayado"] = _DECORACION[underline]
    if strikethrough is not None:
        op["tachado"] = _DECORACION[strikethrough]
    return op


def _altura(sesion, height):
    """(mm, expresión o None) de la altura del texto: un número, o una expresión con parámetros que queda ligada
    (el «Text height» de Fusion)."""
    if not isinstance(height, str):
        return float(height), None
    try:
        expresion, valor = _valor_expr(sesion, height)
    except ErrorExpresion as e:
        raise error("INVALID_ARGUMENTS", f"height: {e}") from e
    try:
        float(expresion)
    except ValueError:
        return valor, expresion
    return valor, None


def _avisos_texto(sesion, texto, font, bold, italic):
    """Avisa si un {parámetro} del texto no se puede calcular (se dibuja tal cual) o si a la fuente le faltan
    glifos (se dibujaría el cuadrito vacío .notdef)."""
    if "{" in texto:
        try:
            texto = texto_con_valores(texto, sesion.doc.parametros.valores())
        except ErrorExpresion as e:
            sesion.avisar(f"El texto «{texto}» no se puede calcular ({e}): se dibuja tal cual.")
    try:
        faltan = fuentes.glifos_faltantes(texto, font, bold, italic)
    except fuentes.ErrorFuente:
        return
    if faltan:
        sesion.avisar(f"La fuente «{font}» no tiene glifo para {' '.join(faltan)}: se dibuja un cuadrito vacío "
                      "(.notdef). Probá otra fuente (list_fonts).")


def _verificar_fuente(font, bold, italic):
    if fuentes.resolver_fuente(font, bold, italic) is None:
        cercanas = [f for f in fuentes.familias() if str(font).casefold() in f.casefold()][:5]
        raise error("INVALID_ARGUMENTS", f"No se encontró la fuente «{font}».",
                    *([f"Parecidas: {', '.join(cercanas)}."] if cercanas else []),
                    "list_fonts(query=...) busca por nombre; font también acepta la ruta a un .ttf/.otf.")


@herramienta("add_text", "vectores",
             "Escribe un texto en el boceto (un paso de deshacer). Sus letras forman perfiles que se pueden extruir "
             "o cortar. Crea los parámetros automáticos Text y Text_height (como Fusion). (x, y) es el ancla: por "
             "defecto la esquina izquierda de la línea base. Varias líneas con '\\n'. TEXTO EN CURVA: con path_entity "
             "(línea, arco, círculo, elipse o spline) las letras la siguen y (x, y, angle) no se usan; en un círculo, "
             "arriba por fuera = path_side right + path_position 0.25, abajo por dentro = left + 0.75. MARCO (el "
             "rectángulo de Text de Fusion): frame=true lo dibuja con (x, y) abajo a la izquierda; el texto se "
             "acomoda adentro según align y anchor.",
             modifica=True)
def add_text(sesion, text: str, x: float = 0.0, y: float = 0.0, height: Expr = 5.0, angle: float = 0.0,
             font: str = "Arial", bold: bool = False, italic: bool = False, letter_spacing: float = 0.0,
             line_spacing: float = 1.0, align: Literal["left", "center", "right"] | None = None,
             anchor: Literal["baseline", "top", "middle", "bottom"] = "baseline", box_width: float = 0.0,
             flip_h: bool = False, flip_v: bool = False, path_entity: int | None = None,
             path_side: Literal["left", "right"] = "left", path_placement: Literal["above", "below"] = "above",
             path_position: float | None = None, path_offset: float = 0.0,
             fit_path: bool = False, kerning: bool = True, skew: float = 0.0, scale_x: float = 100.0,
             scale_y: float = 100.0, baseline_shift: float = 0.0,
             case: Literal["none", "upper", "lower", "title", "small_caps"] = "none",
             underline: Literal["none", "single", "double"] = "none",
             strikethrough: Literal["none", "single", "double"] = "none", decoration_thickness: float = 0.0,
             no_wrap: bool = False, kerning_pairs: list[list[float]] | None = None, frame: bool = False,
             frame_height: float = 0.0, sketch: str | None = None, pivot: list[float] | str | None = None,
             character_spacing: float | None = None):
    """
    text: contenido del parámetro automático Text (Text_1… si ya existe); '\\n' separa líneas. Con {parámetro} o {expresión:formato} (p. ej. 'Ancho {ancho:.1f} mm') muestra el valor y se actualiza solo; {'Rev ' + rev} los junta.
    x: x del ancla (mm).
    y: y del ancla (mm).
    height: alto de la letra A en mm, como Fusion (positivo), o una expresión con parámetros («h_texto») que sigue.
    angle: giro del texto en grados alrededor de pivot (antihorario; por defecto, el ancla).
    font: familia (Arial, Segoe UI…; list_fonts) o ruta a un archivo de fuente.
    bold: negrita (el peso más cercano a 700 de la familia).
    italic: cursiva.
    letter_spacing: mm extra entre letras (negativo junta).
    character_spacing: lo mismo en %, como Character Spacing de Fusion: % del ancho medio de la fuente (en lugar de letter_spacing).
    line_spacing: factor del salto de línea de la fuente (1 = el de la fuente).
    align: left, center o right; en curva, inicio, centro o fin del camino. Vacío = left (recto) o center (curva).
    anchor: qué parte del bloque cae sobre (x, y): baseline (línea base de la primera), top, middle o bottom.
    box_width: ancho de la caja en mm; 0 = sin caja (el bloque mide lo que mide su línea más larga).
    flip_h: espejo horizontal del texto dentro de su bloque.
    flip_v: espejo vertical del texto dentro de su bloque.
    path_entity: id de la curva (get_sketch) que sigue el texto; vacío = texto recto.
    path_side: left = letras a la izquierda de la curva; right = del otro lado, recorriéndola al revés.
    path_placement: above = la línea base apoya en la curva; below = las letras cuelgan del otro lado, con la misma lectura (Placement de Fusion).
    path_position: ancla manual 0-1 en la curva (círculo: 0.25 = arriba). Omitir = alineado al camino (path_aligned en get_sketch).
    path_offset: mm entre la curva y la línea base (positivo = hacia el lado de las letras).
    fit_path: true reparte el texto en todo el largo de la curva.
    kerning: false ignora el kerning de la fuente.
    skew: inclinación de las letras en grados (-80 a 80; no es la cursiva de la fuente).
    scale_x: ancho de las letras en % del normal (1 a 1000).
    scale_y: alto de las letras en % del normal (1 a 1000).
    baseline_shift: mm que sube (+) o baja (-) todo el texto.
    case: none, upper (mayúsculas), lower (minúsculas), title (Título) o small_caps (versalitas); no cambia lo escrito.
    underline: none, single o double: barras bajo cada línea, que forman perfiles. No se aplica en curva.
    strikethrough: none, single o double: barras a media altura. No se aplica en curva.
    decoration_thickness: grosor en mm de esas barras (0 = el de la fuente).
    no_wrap: true hace que box_width no parta las líneas en palabras.
    kerning_pairs: kerning a mano entre letras: lista de [posición, mm]; la posición i es el hueco entre la letra i-1 y la i (1 = entre la 1.ª y la 2.ª); mm positivo separa, negativo junta.
    frame: true dibuja el marco del texto (4 líneas de construcción acotables); no va con path_entity.
    frame_height: alto del marco en mm; 0 = el del texto. El ancho es box_width (0 = el del texto).
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    pivot: [x, y] en mm o corner:tl, corner:tr, corner:bl, corner:br, corner:center (requiere frame); vacío = el ancla. El marco se crea sin giro antes de elegir su pivote.
    """
    _exigir_finitos({"x": x, "y": y, "height": height, "angle": angle, "frame_height": frame_height})
    texto = str(text).replace("\\n", "\n")
    if not path_entity:
        _rechazar_ignorados("son del texto en curva: van con path_entity.", path_side=path_side != "left",
                            path_placement=path_placement != "above", path_position=path_position is not None,
                            path_offset=path_offset != 0, fit_path=fit_path)
    _rechazar_ignorados("solo va con frame=true.", frame_height=not frame and frame_height != 0)
    _verificar_fuente(font, bold, italic)
    if frame and path_entity:
        raise error("INVALID_ARGUMENTS", "frame no va con path_entity: el texto en curva no tiene marco.")
    altura, altura_expr = _altura(sesion, height)
    if character_spacing is not None:
        letter_spacing = _mm_de_caracter(character_spacing, letter_spacing, font, altura, bold, italic)
    if align is None:
        align = "center" if path_entity else "left"
    op = _opciones_texto(letter_spacing, line_spacing, align, anchor, box_width, flip_h, flip_v, kerning, skew,
                         scale_x, scale_y, baseline_shift, case, underline, strikethrough, decoration_thickness,
                         no_wrap, kerning_pairs)
    if path_entity:
        op |= _opciones_camino(path_entity, path_side, path_position, path_offset, fit_path, path_placement)
        if underline != "none" or strikethrough != "none":
            sesion.avisar("El subrayado y el tachado no se dibujan en un texto en curva.")
    _avisos_texto(sesion, texto, font, bold, italic)

    def crear(b):
        tid = b.agregar_texto((x, y), texto, altura=altura, angulo=angle if pivot is None else 0,
                              fuente=font, negrita=bold, cursiva=italic,
                              altura_expr=altura_expr, **op)
        if frame:
            b.marco_texto_ajustado(tid, box_width, frame_height)
        if pivot is not None:
            b.girar_texto(tid, angle, _pivote_texto(b, tid, pivot))
        ligar_parametro_texto(sesion.doc, b.curvas[tid], texto)
    return _dibujar(sesion, sketch, crear)


@herramienta("edit_text", "vectores",
             "Cambia un texto existente del boceto (un paso de deshacer): lo que no se pasa queda como estaba. "
             "Los perfiles de las letras se recalculan; lo que dependa de ellos (extrusiones) sigue al texto.",
             modifica=True)
def edit_text(sesion, entity: int, text: str | None = None, x: float | None = None, y: float | None = None,
              height: Expr | None = None, angle: float | None = None, font: str | None = None,
              bold: bool | None = None, italic: bool | None = None, letter_spacing: float | None = None,
              line_spacing: float | None = None, align: Literal["left", "center", "right"] | None = None,
              anchor: Literal["baseline", "top", "middle", "bottom"] | None = None, box_width: float | None = None,
              flip_h: bool | None = None, flip_v: bool | None = None, path_entity: int | None = None,
              path_side: Literal["left", "right"] | None = None,
              path_placement: Literal["above", "below"] | None = None, path_position: float | None = None,
              path_offset: float | None = None, fit_path: bool | None = None, kerning: bool | None = None,
              skew: float | None = None, scale_x: float | None = None, scale_y: float | None = None,
              baseline_shift: float | None = None,
              case: Literal["none", "upper", "lower", "title", "small_caps"] | None = None,
              underline: Literal["none", "single", "double"] | None = None,
              strikethrough: Literal["none", "single", "double"] | None = None,
              decoration_thickness: float | None = None, no_wrap: bool | None = None,
              kerning_pairs: list[list[float]] | None = None, pivot: list[float] | str | None = None,
              sketch: str | None = None, character_spacing: float | None = None,
               height_basis: Literal["letter_a", "font_size"] | None = None,
               frame: bool = False, frame_height: float = 0.0):
    """
    entity: id de la curva de texto (get_sketch).
    text: texto nuevo ('\\n' separa líneas; {parámetro} muestra su valor); actualiza su parámetro Text si lo tiene.
    x: x nueva del ancla (mm).
    y: y nueva del ancla (mm).
    height: altura nueva en mm, o una expresión con parámetros que queda ligada.
    height_basis: qué mide height: letter_a (el alto de la A, como Fusion y los textos nuevos) o font_size (el tamaño de la fuente, los textos anteriores). Cambiarlo agranda o achica las letras.
    angle: giro nuevo en grados (el texto y su marco giran alrededor de pivot).
    font: familia o ruta de la fuente nueva.
    bold: negrita.
    italic: cursiva.
    letter_spacing: mm extra entre letras.
    character_spacing: lo mismo en %, como Character Spacing de Fusion: % del ancho medio de la fuente (en lugar de letter_spacing).
    line_spacing: factor del salto de línea.
    align: alineación.
    anchor: ancla vertical.
    box_width: ancho de la caja en mm (0 = sin caja).
    flip_h: espejo horizontal.
    flip_v: espejo vertical.
    path_entity: id de la curva que sigue el texto; 0 = quitar la curva (texto recto otra vez).
    path_side: lado de la curva.
    path_placement: apoyado en la curva o colgando de ella.
    path_position: ancla manual 0-1 en la curva; omitir conserva la actual.
    path_offset: mm entre la curva y la línea base.
    fit_path: repartir el texto en todo el largo.
    kerning: false ignora los pares de letras de la fuente.
    skew: inclinación de las letras en grados (-80 a 80).
    scale_x: ancho de las letras en % (1 a 1000).
    scale_y: alto de las letras en % (1 a 1000).
    baseline_shift: mm que sube (+) o baja (-) todo el texto.
    case: mayúsculas.
    underline: subrayado.
    strikethrough: tachado.
    decoration_thickness: grosor en mm de las barras (0 = el de la fuente).
    no_wrap: true hace que box_width no parta las líneas.
    kerning_pairs: kerning a mano entre letras: lista de [posición, mm] (reemplaza la anterior; [] la borra).
    pivot: [x, y] en mm o corner:tl, corner:tr, corner:bl, corner:br, corner:center del marco actual; vacío = el ancla del texto.
    frame: true agrega un marco acotable si no hay uno; no quita ni reemplaza un marco existente.
    frame_height: alto inicial del marco en mm al crearlo (0 = automático); el ancho inicial es box_width.
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    """
    _exigir_finitos({k: v for k, v in (("x", x), ("y", y), ("height", height), ("angle", angle))
                      if v is not None})
    _exigir_finitos({"frame_height": frame_height})
    if frame_height < 0 or (frame_height and not frame):
        raise error("INVALID_ARGUMENTS", "frame_height no puede ser negativo y requiere frame=true.")
    altura, altura_expr = (None, None) if height is None else _altura(sesion, height)
    op = _opciones_texto(letter_spacing, line_spacing, align, anchor, box_width, flip_h, flip_v, kerning, skew,
                         scale_x, scale_y, baseline_shift, case, underline, strikethrough, decoration_thickness,
                         no_wrap, kerning_pairs)
    op |= _opciones_camino(path_entity, path_side, path_position, path_offset, fit_path, path_placement)

    def cambiar(b):
        t = _texto_de(b, entity)
        if frame and op.get("camino", t.camino) is not None:
            raise error("INVALID_ARGUMENTS", "El texto en curva no usa un marco rectangular.")
        if frame_height and t.marco:
            raise error("INVALID_ARGUMENTS", "El marco ya existe: para cambiar su altura, editá la cota del lado.")
        nuevo_texto = _contenido_texto(t, sesion.doc.parametros.valores()) if text is None else str(text).replace("\\n", "\n")
        validar_texto_boceto(nuevo_texto, altura)
        _f, _b, _i = (t.fuente if font is None else font), (t.negrita if bold is None else bold), \
            (t.cursiva if italic is None else italic)
        _verificar_fuente(_f, _b, _i)
        _avisos_texto(sesion, nuevo_texto, _f, _b, _i)
        if path_position is None and op.get("camino") is not None and op["camino"] == t.camino:
            op.pop("camino_alineado", None)             # misma curva y sin posición nueva: conserva el ancla del texto
            op.pop("camino_pos", None)
        _validar_opciones_texto(op)
        if character_spacing is not None:
            op["espaciado"] = _mm_de_caracter(character_spacing, letter_spacing, _f, t.altura if altura is None else altura, _b, _i)
        if op.get("camino") is not None:
            b._validar_camino(op["camino"])
        if t.parametro_texto:
            if text is not None:
                tabla = TablaParametros.desde_lista(sesion.doc.parametros.a_lista())
                tabla.modificar(t.parametro_texto, nuevo_texto)
                sesion.doc.aplicar_parametros(tabla)
                t.texto = nuevo_texto if "{" in nuevo_texto else "{" + t.parametro_texto + "}"
        else:
            t.texto = nuevo_texto
        t.fuente, t.negrita, t.cursiva = _f, _b, _i
        if altura is not None:
            t.altura = altura
            t.altura_expr = altura_expr or (f"{altura:.12g} mm" if t.parametro_altura else None)
        if height_basis is not None:
            t.altura_a = height_basis == "letter_a"
        for k, v in op.items():
            if k in ("espaciado", "interlineado", "ancho_caja", "camino_pos", "camino_desfase", "inclinacion",
                     "escala_h", "escala_v", "desfase_base", "grosor_decoracion"):
                v = float(v)
            elif k.startswith("voltear") or k in ("camino_ajustar", "kerning", "sin_division"):
                v = bool(v)
            elif k == "ajustes_kerning":
                v = [[int(i), float(x)] for i, x in v]
            setattr(t, k, v)
        if frame and not t.marco:
            guardado = t.texto
            t.texto = nuevo_texto
            try:
                b.marco_texto_ajustado(entity, box_width or 0.0, frame_height)
            finally:
                t.texto = guardado
        pivote = _pivote_texto(b, entity, pivot)
        if angle is not None and (pivot is not None or t.marco):
            b.girar_texto(entity, float(angle), pivote)
        elif angle is not None:
            t.angulo = float(angle)
        if (x is not None or y is not None) and t.marco:     # el marco entero se corre con su esquina
            px, py = b.coords(t.punto)
            b.transformar([entity] + b._lineas_auxiliares(t), (px if x is None else x) - px,
                          (py if y is None else y) - py)
        elif x is not None or y is not None:
            px, py = b.coords(t.punto)
            b.mover_punto(t.punto, px if x is None else x, py if y is None else y) \
                if hasattr(b, "mover_punto") else _mover(b, t.punto, px if x is None else x, py if y is None else y)
    return _dibujar(sesion, sketch, cambiar)


def _mover(b, pid, x, y):
    p = b.puntos[pid]
    p.x, p.y = float(x), float(y)


@herramienta("explode_text", "vectores",
             "Desglosa un texto del boceto (Fusion: Explode Text): el texto pasa a ser líneas y splines fijas, que "
             "se pueden editar curva por curva. Ya no se puede cambiar la fuente ni el contenido. Sus parámetros Text y "
             "Text_height se borran, salvo los que use otro.", modifica=True)
def explode_text(sesion, entity: int, sketch: str | None = None):
    """
    entity: id de la curva de texto (get_sketch).
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    """
    def desglosar(b):
        t = _texto_de(b, entity)
        t.texto = _contenido_texto(t, sesion.doc.parametros.valores())
        if "{" in t.texto:                      # el desglose congela el texto con los valores de ahora
            try:
                t.texto = texto_con_valores(t.texto, sesion.doc.parametros.valores())
            except ErrorExpresion as e:
                raise ErrorBoceto(f"No se pudo calcular el texto: {e}") from e
        b.desglosar_texto(entity)
    return _dibujar(sesion, sketch, desglosar)


# ---------------------------------------------------------------- insertar archivos 2D
def _insertar(sesion, prims, plane, sketch, name, body, **transformacion):
    """Agrega las primitivas a un boceto nuevo sobre `plane` o al boceto `sketch` (por defecto, el último)."""
    doc = sesion.doc
    objetos_antes = set()
    nuevo = plane is not None and bool(str(plane).strip())
    if nuevo:
        _rechazar_ignorados("plane crea un boceto nuevo: no va con sketch (que suma a uno que ya existe).",
                            sketch=bool(sketch))
    else:
        _rechazar_ignorados("son del boceto nuevo: van con plane.", name=bool(name), body=bool(body))
    try:
        if nuevo:
            b = boceto_desde_primitivas(prims, **transformacion)
            ref, marco, cara, ref_cara = plano_o_cara(sesion, plane, body)
            nombre = name.strip() if name and name.strip() else nombre_nuevo(doc, "Boceto", OpBoceto)
            op = OpBoceto(doc.nuevo_id(), nombre, plano=ref, marco=marco, cara=ref_cara, boceto=b)
            doc.agregar(op)
            nuevas = len(b.curvas)
        else:
            op0 = op_boceto(sesion, sketch)
            nueva = op0.copia()
            objetos_antes = set(nueva.boceto.objetos)
            antes = len(nueva.boceto.curvas)
            boceto_desde_primitivas(prims, destino=nueva.boceto, **transformacion)
            nuevas = len(nueva.boceto.curvas) - antes
            doc.reemplazar(op0.id, nueva)
            op = nueva
    except ValueError as e:
        raise error("INVALID_GEOMETRY", str(e)) from e
    br = boceto_resuelto(sesion, op)
    estado, gdl = estado_solver(br)
    caja = caja_primitivas(prims)
    return {"sketch": _paso(op), "entities_added": nuevas, "profiles": None if br is None else len(br.perfiles),
            "dof": gdl, "status": estado, "object_ids": [i for i in op.boceto.objetos if i not in objetos_antes
                                                           and not any(i in o["entidades"] for o in op.boceto.objetos.values())],
            "source_size_mm": None if caja is None else [round(caja[1][0] - caja[0][0], 4),
                                                         round(caja[1][1] - caja[0][1], 4)]}


def _transformacion(scale, width, x, y, angle, flip_h, flip_v):
    _exigir_finitos({"scale": scale, "x": x, "y": y, "angle": angle})
    if width is not None and not (math.isfinite(width) and width > 0):
        raise error("INVALID_ARGUMENTS", "width tiene que ser un número positivo (mm).")
    if not scale > 0:
        raise error("INVALID_ARGUMENTS", "scale tiene que ser positivo.")
    return {"escala": scale, "ancho": width, "desplazamiento": (x, y), "angulo": angle,
            "voltear_h": flip_h, "voltear_v": flip_v}


@herramienta("inspect_svg", "vectores",
             "Mira un archivo SVG antes de insertarlo: tamaño en mm, y qué capas (grupos) y colores trae, con la "
             "cantidad de trazos de cada uno. Sirve para elegir layers o colors de insert_svg.")
def inspect_svg(sesion, path: str):
    """
    path: ruta del archivo .svg.
    """
    from ..io_archivos.svg import ErrorSVG, leer_svg, listar_capas_svg
    ruta = _archivo(path, (".svg",), "inspect_svg")
    try:
        info = listar_capas_svg(ruta)
        caja = caja_primitivas(leer_svg(ruta))
    except ErrorSVG as e:
        raise error("IMPORT_FAILED", str(e)) from e
    return {"layers": info["capas"], "colors": info["colores"], "primitives": info["total"],
            "size_mm": None if caja is None else [round(caja[1][0] - caja[0][0], 4), round(caja[1][1] - caja[0][1], 4)]}


@herramienta("insert_svg", "vectores",
             "Inserta un dibujo SVG en un boceto (Fusion: Insertar > Insertar SVG) y lo deja como curvas editables "
             "(las curvas Bézier pasan a splines de control; círculos y arcos quedan exactos). Con plane crea un "
             "boceto nuevo sobre ese plano o cara; sin plane suma el dibujo al boceto sketch (por defecto el "
             "último). Orden: voltear, escalar (o ajustar a width), girar y mover. Con layers o colors importa solo "
             "esa parte del archivo (inspect_svg dice cuáles hay). Los textos y los estilos por clase (CSS) no se leen: "
             "se avisa.", modifica=True)
def insert_svg(sesion, path: str, plane: str | None = None, sketch: str | None = None, scale: float = 1.0,
               width: float | None = None, x: float = 0.0, y: float = 0.0, angle: float = 0.0,
               flip_h: bool = False, flip_v: bool = False, layers: list[str] | None = None,
               colors: list[str] | None = None, name: str | None = None, body: str | None = None):
    """
    path: ruta del archivo .svg.
    plane: "XY", "XZ", "YZ", un plano de construcción o una cara plana: crea un boceto nuevo ahí. Vacío = usar sketch.
    sketch: id o nombre del boceto donde sumar el dibujo (sin plane); vacío = el último boceto.
    scale: factor de escala sobre el tamaño del archivo (1 = tal cual, en mm reales).
    width: ancho final del dibujo en mm (pisa a scale); el alto sigue la proporción.
    x: desplazamiento en X del boceto (mm), después de escalar y girar.
    y: desplazamiento en Y del boceto (mm).
    angle: giro en grados (antihorario) alrededor del origen del boceto.
    flip_h: espejo horizontal alrededor del centro del dibujo.
    flip_v: espejo vertical alrededor del centro del dibujo.
    layers: solo los grupos con estos ids o etiquetas (inkscape:label); vacío = todo.
    colors: solo los trazos o rellenos de estos colores, como '#rrggbb'; vacío = todo.
    name: nombre del boceto nuevo (con plane); vacío = "BocetoN".
    body: cuerpo donde se evalúa el selector de cara de plane.
    """
    from ..io_archivos.svg import ErrorSVG, leer_svg
    ruta = _archivo(path, (".svg",), "insert_svg")
    _rechazar_ignorados("width fija el ancho final y pisa a scale: pasá uno de los dos.",
                        scale=width is not None and scale != 1)
    transf = _transformacion(scale, width, x, y, angle, flip_h, flip_v)
    try:
        prims = leer_svg(ruta, capas=layers, colores=colors)
    except ErrorSVG as e:
        raise error("IMPORT_FAILED", str(e)) from e
    resultado = _insertar(sesion, prims, plane, sketch, name, body, **transf)
    if prims.aviso:
        sesion.avisar(prims.aviso)
    return resultado


@herramienta("insert_dxf", "vectores",
             "Inserta la geometría 2D de un archivo DXF en un boceto (Fusion: Insertar > Insertar DXF): líneas, "
             "arcos (también los de las polilíneas), círculos, elipses, polilíneas, splines, textos y bloques. Mismo manejo de plane / sketch / "
             "transformación que insert_svg. Las unidades del DXF se pasan a mm; lo que no se puede traer "
             "(sombreados, imágenes, puntos…) se avisa con tipo y cantidad.", modifica=True)
def insert_dxf(sesion, path: str, plane: str | None = None, sketch: str | None = None, scale: float = 1.0,
               width: float | None = None, x: float = 0.0, y: float = 0.0, angle: float = 0.0,
               flip_h: bool = False, flip_v: bool = False, name: str | None = None, body: str | None = None):
    """
    path: ruta del archivo .dxf.
    plane: "XY", "XZ", "YZ", un plano de construcción o una cara plana: crea un boceto nuevo ahí. Vacío = usar sketch.
    sketch: id o nombre del boceto donde sumar el dibujo (sin plane); vacío = el último boceto.
    scale: factor de escala (1 = tal cual).
    width: ancho final del dibujo en mm (pisa a scale).
    x: desplazamiento en X (mm).
    y: desplazamiento en Y (mm).
    angle: giro en grados alrededor del origen del boceto.
    flip_h: espejo horizontal alrededor del centro del dibujo.
    flip_v: espejo vertical alrededor del centro del dibujo.
    name: nombre del boceto nuevo (con plane).
    body: cuerpo donde se evalúa el selector de cara de plane.
    """
    from ..io_archivos.dxf import ErrorDXF, leer_dxf
    ruta = _archivo(path, (".dxf",), "insert_dxf")
    _rechazar_ignorados("width fija el ancho final y pisa a scale: pasá uno de los dos.",
                        scale=width is not None and scale != 1)
    transf = _transformacion(scale, width, x, y, angle, flip_h, flip_v)
    try:
        prims = leer_dxf(ruta)
    except (ErrorDXF, ValueError) as e:
        raise error("IMPORT_FAILED", str(e)) from e
    resultado = _insertar(sesion, prims, plane, sketch, name, body, **transf)
    if prims.aviso:
        sesion.avisar(prims.aviso)
    return resultado


@herramienta("trace_image", "vectores",
             "Vectoriza una imagen (PNG, JPG, BMP, GIF, WEBP) y la inserta en un boceto como contornos cerrados "
             "(logos, siluetas, dibujos en blanco y negro). Mismo manejo de plane / sketch / transformación que "
             "insert_svg. Los agujeros salen como contornos aparte (forman perfiles anillo). Con curves=true cada "
             "contorno es UNA spline suave; con false, una polilínea simplificada. Con corner_angle > 0 el contorno "
             "se parte en sus esquinas y las puntas del dibujo quedan vivas. El tamaño sale de width (mm) o, "
             "si falta, de dpi.", modifica=True)
def trace_image(sesion, path: str, plane: str | None = None, sketch: str | None = None, width: float | None = None,
                dpi: float = 96.0, threshold: float | None = None, invert: bool = False, smoothing: float = 1.0,
                tolerance: float = 0.5, min_area: float = 4.0,
                channel: Literal["auto", "luminance", "alpha"] = "auto", curves: bool = False,
                corner_angle: float = 0.0, x: float = 0.0,
                y: float = 0.0, angle: float = 0.0, flip_h: bool = False, flip_v: bool = False,
                name: str | None = None, body: str | None = None):
    """
    path: ruta de la imagen.
    plane: "XY", "XZ", "YZ", un plano de construcción o una cara plana: crea un boceto nuevo ahí. Vacío = usar sketch.
    sketch: id o nombre del boceto donde sumar el dibujo (sin plane); vacío = el último boceto.
    width: ancho final en mm; vacío = el ancho de la imagen en píxeles según dpi.
    dpi: píxeles por pulgada para el tamaño cuando no hay width.
    threshold: umbral de la tinta (1 a 254); vacío = automático (Otsu).
    invert: true si la tinta es lo claro (letras blancas sobre fondo oscuro).
    smoothing: suavizado previo en píxeles (0 = ninguno); quita el ruido y el dentado.
    tolerance: desvío máximo al simplificar los contornos, en píxeles (más alto = menos puntos).
    min_area: los contornos de menos píxeles² se descartan como ruido.
    channel: auto (usa la transparencia si la hay), luminance o alpha.
    curves: true = una spline suave por contorno; false = polilínea.
    corner_angle: ángulo de esquina en grados (0 a 180): los vértices que doblen más que esto son esquinas y el
        contorno se parte ahí, así las puntas del dibujo quedan vivas (0 = sin detección: todo como antes).
        Solo con curves=true.
    x: desplazamiento en X (mm).
    y: desplazamiento en Y (mm).
    angle: giro en grados alrededor del origen del boceto.
    flip_h: espejo horizontal alrededor del centro del dibujo.
    flip_v: espejo vertical alrededor del centro del dibujo.
    name: nombre del boceto nuevo (con plane).
    body: cuerpo donde se evalúa el selector de cara de plane.
    """
    from ..io_archivos.vectorizar import ErrorVectorizar, vectorizar_imagen
    ruta = _archivo(path, (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff"), "trace_image")
    if not (math.isfinite(dpi) and dpi > 0):
        raise error("INVALID_ARGUMENTS", "dpi tiene que ser positivo.")
    if not (math.isfinite(corner_angle) and 0 <= corner_angle <= 180):
        raise error("INVALID_ARGUMENTS", "corner_angle tiene que estar entre 0 y 180.")
    _rechazar_ignorados("width fija el ancho final y pisa a dpi: pasá uno de los dos.",
                        dpi=width is not None and dpi != 96)
    transf = _transformacion(25.4 / dpi, width, x, y, angle, flip_h, flip_v)
    canal = {"auto": "auto", "luminance": "luminosidad", "alpha": "alfa"}[channel]
    try:
        prims = vectorizar_imagen(ruta, umbral=threshold, invertir=invert, suavizado=smoothing, tolerancia=tolerance,
                                  area_minima=min_area, canal=canal, curvas=curves, angulo_esquina=corner_angle)
    except ErrorVectorizar as e:
        raise error("IMPORT_FAILED", str(e)) from e
    return _insertar(sesion, prims, plane, sketch, name, body, **transf)


_VISTAS_SVG = {"front": "frontal", "back": "trasera", "top": "superior", "bottom": "inferior", "right": "derecha",
               "left": "izquierda", "iso": "iso_se"}


@herramienta("export_hidden_line_svg", "vectores",
             "Guarda un SVG de líneas ocultas de los cuerpos vistos desde una vista estándar («Export Hidden Line» de "
             "Plasticity): las aristas visibles en línea continua gruesa y, con hidden=\"dashed\", las tapadas en "
             "trazos finos, en milímetros reales (por scale) y con la Y hacia arriba; cada tipo de línea va en su "
             "grupo (VISIBLE, OCULTA, TANGENTE). Las vistas son las del ViewCube, con Z arriba y nombradas por los "
             "ejes del MUNDO (front: cámara en -Y, se ve la cara -Y con +X a la derecha). Dibuja con eliminación "
             "exacta de líneas ocultas de OpenCascade; con roscas modeladas o superficies B-spline el método exacto "
             "tiene tope de tiempo (15 s) y, si no termina, sigue con el rápido (aristas curvas poligonales) y lo "
             "avisa. Las mallas no se proyectan.")
def export_hidden_line_svg(sesion, path: str, view: Literal["front", "back", "top", "bottom", "right", "left",
                                                           "iso"] = "front",
                           bodies: list[str] | None = None, hidden: Literal["dashed", "none"] = "dashed",
                           scale: float = 1.0, overwrite: bool = False,
                           method: Literal["auto", "exact", "fast"] = "auto"):
    """
    path: ruta del archivo .svg a escribir.
    view: vista estándar: front, back, top, bottom, right, left o iso (esquina frente-derecha-arriba).
    bodies: ids o nombres de los cuerpos a dibujar; vacío = todos los sólidos y superficies.
    hidden: dashed = las aristas tapadas salen en trazos; none = no se dibujan.
    scale: factor de escala del dibujo (1 = 1 mm del modelo es 1 mm del SVG; 0,5 = a la mitad).
    overwrite: true para reemplazar el archivo si ya existe.
    method: auto = exacto y, si pasa el tope de tiempo, rápido; exact = solo exacto (falla si no termina);
        fast = rápido siempre (aristas curvas poligonales).
    """
    import numpy as np

    from ..io_archivos.svg_salida import MARGEN, escribir_svg
    from ..nucleo import dibujo as nd
    from ..nucleo import geometria as geo
    ruta = Path(str(path)).expanduser()
    if ruta.suffix.lower() != ".svg":
        raise error("INVALID_FORMAT", f"export_hidden_line_svg escribe .svg; llegó {ruta.suffix or '(sin extensión)'}.")
    if not math.isfinite(scale) or scale <= 0:
        raise error("INVALID_ARGUMENTS", "scale tiene que ser un número mayor que cero.")
    if ruta.exists() and not overwrite:
        raise error("FILE_EXISTS", f"Ya existe el archivo: {ruta}")
    if not ruta.parent.is_dir():
        raise error("FILE_NOT_FOUND", f"No existe la carpeta: {ruta.parent}")
    cuerpos = ([sesion.cuerpo(b) for b in bodies] if bodies
               else list(sesion.doc.estado_final.cuerpos.values()))
    mallas = [c for c in cuerpos if getattr(c, "tipo", "solido") == "malla"]
    if mallas and bodies:
        raise error("UNSUPPORTED_BODY_TYPE", f"«{sesion.nombre_cuerpo(mallas[0])}» es una malla: no se proyecta.")
    formas = [c.forma for c in cuerpos if getattr(c, "tipo", "solido") != "malla"]
    if not formas:
        raise error("NOTHING_TO_EXPORT", "No hay cuerpos para dibujar.")
    info = {}
    try:
        proy = nd.proyectar(geo.compuesto(formas) if len(formas) > 1 else formas[0],
                            nd.marco_orientacion(_VISTAS_SVG[view]), "rapido" if method == "fast" else "exacto",
                            respaldo=method != "exact", info=info)
    except geo.ErrorGeometria as e:
        raise error("OPERATION_FAILED", str(e)) from e
    if "motivo" in info:
        sesion.avisar(f"El método exacto no terminó ({info['motivo']}): se dibujó con el rápido.")
    capas = {"VISIBLE": proy["visibles"] + proy["silueta"], "TANGENTE": proy["tangentes"],
             "OCULTA": (proy["ocultas"] + proy["silueta_oculta"]) if hidden == "dashed" else []}
    prims = []
    for capa, lineas in capas.items():
        for pl in lineas:
            pl = np.asarray(pl, float) * scale
            prims.append((capa, ("linea", tuple(pl[0]), tuple(pl[1])) if len(pl) == 2
                          else ("polilinea", [tuple(q) for q in pl], False)))
    if not prims:
        raise error("NOTHING_TO_EXPORT", "La vista no deja ninguna línea para guardar.")
    try:
        archivo = escribir_svg(ruta, prims, nd.CAPAS)
    except PermissionError as e:
        raise error("PERMISSION_DENIED", str(e)) from e
    except OSError as e:
        raise error("FILE_ERROR", str(e)) from e
    todas = [q for _c, p in prims for q in (p[1:3] if p[0] == "linea" else p[1])]
    return {"path": str(ruta.resolve()), "view": view, "visible_lines": len(capas["VISIBLE"]),
            "hidden_lines": len(capas["OCULTA"]), "tangent_lines": len(capas["TANGENTE"]), "scale": scale,
            "method": "fast" if info["metodo"] == "rapido" else "exact",
            "size_mm": [round(max(q[0] for q in todas) - min(q[0] for q in todas) + 2 * MARGEN, 4),
                        round(max(q[1] for q in todas) - min(q[1] for q in todas) + 2 * MARGEN, 4)],
            "size_bytes": archivo.stat().st_size}


@herramienta("export_sketch", "vectores",
             "Guarda un boceto como archivo 2D para corte láser, vinilo o CNC (Fusion: Guardar como DXF); el formato "
             "sale de la extensión: .dxf o .svg. Las letras del texto salen como curvas. En DXF las elipses salen como "
             "ELLIPSE; las splines y cónicas, como polilíneas. En SVG el dibujo queda con "
             "su esquina inferior izquierda en el origen y en milímetros reales; la geometría de construcción va en "
             "un grupo aparte (DXF: capa CONSTRUCCION) y solo si include_construction.")
def export_sketch(sesion, path: str, sketch: str | None = None, include_construction: bool = False,
                  overwrite: bool = False):
    """
    path: ruta del archivo a escribir (.dxf o .svg).
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    include_construction: true para incluir las curvas de construcción.
    overwrite: true para reemplazar el archivo si ya existe.
    """
    from ..io_archivos.boceto_archivos import aviso_polilineas, primitivas_dxf_de_boceto
    from ..io_archivos.dxf import ErrorDXF, escribir_dxf
    from ..io_archivos.svg import ErrorSVG, escribir_svg
    ruta = Path(str(path)).expanduser()
    ext = ruta.suffix.lower()
    if ext not in (".dxf", ".svg"):
        raise error("INVALID_FORMAT", f"export_sketch escribe .dxf o .svg; llegó {ext or '(sin extensión)'}.")
    op, br = boceto_activo(sesion, sketch)
    if ruta.exists() and not overwrite:
        raise error("FILE_EXISTS", f"Ya existe el archivo: {ruta}")
    if not ruta.parent.is_dir():
        raise error("FILE_NOT_FOUND", f"No existe la carpeta: {ruta.parent}")
    prims = br.boceto.geometria(incluir_construccion=include_construction)
    if not prims:
        raise error("NOTHING_TO_EXPORT", f"El boceto «{op.nombre}» no tiene geometría para guardar.")
    try:
        if ext == ".dxf":
            prims_dxf = primitivas_dxf_de_boceto(br.boceto, incluir_construccion=include_construction)
            escribir_dxf(ruta, prims_dxf, capas={"CONSTRUCCION": {"color": 30, "tipo": "trazos"}})
            if aviso := aviso_polilineas(prims_dxf):
                sesion.avisar(aviso)
            ancho = alto = None
        else:
            construccion = [c.id for c in br.boceto.curvas.values() if c.construccion]
            ancho, alto = escribir_svg(ruta, prims, construccion)
    except (ErrorDXF, ErrorSVG) as e:
        raise error("FILE_ERROR", str(e)) from e
    except PermissionError as e:
        raise error("PERMISSION_DENIED", str(e)) from e
    except OSError as e:
        raise error("FILE_ERROR", str(e)) from e
    if ext == ".dxf" and (n := sum(p[0] in ("spline", "conica") for p in prims)):
        sesion.avisar(f"{n} curvas (splines, cónicas o letras) salieron en el DXF como polilíneas.")
    return {"path": str(ruta.resolve()), "format": ext.lstrip("."), "sketch": _paso(op), "primitives": len(prims),
            "size_mm": None if ancho is None else [round(ancho, 4), round(alto, 4)],
            "size_bytes": ruta.stat().st_size}


# ---------------------------------------------------------------- operaciones con perfiles (fase 6)
def _perfiles_y_boceto(sesion, sketch, profiles, tool_profiles):
    from .herramientas_boceto import seleccionar_perfiles
    op, br = boceto_activo(sesion, sketch, derivados=False)       # el resultado se escribe en el boceto
    a = seleccionar_perfiles(br, op, profiles)
    b_ = seleccionar_perfiles(br, op, tool_profiles) if tool_profiles is not None else []
    return op, br, a, b_


def _volcar(sesion, op, br, formas, borrar, area):
    from ..io_archivos.boceto_archivos import agregar_geometria
    from ..nucleo import vectores
    prims = vectores.primitivas_de_formas(formas, br.plano)
    if not prims:
        raise error("INVALID_GEOMETRY", "La operación no dejó curvas.")
    nueva = op.copia()
    b = nueva.boceto
    _sincronizar_con_solver(sesion, op, b)
    borradas = 0
    for cid in sorted(borrar):
        if cid in b.curvas:
            b.eliminar(cid)
            borradas += 1
    try:
        ids = agregar_geometria(b, prims)
    except ErrorBoceto as e:
        raise error("INVALID_GEOMETRY", str(e)) from e
    sesion.doc.reemplazar(op.id, nueva)
    brn = boceto_resuelto(sesion, nueva)
    estado, gdl = estado_solver(brn)
    return {"sketch": _paso(nueva), "entities_added": len(ids), "entities_deleted": borradas,
            "result_area": None if area is None else round(area, 4),
            "profiles": None if brn is None else len(brn.perfiles), "dof": gdl, "status": estado}


@herramienta("combine_profiles", "vectores",
             "Une, resta o interseca perfiles (regiones cerradas) del boceto y deja el contorno resultante como "
             "curvas nuevas, sin las líneas internas: juntar letras que se pisan, restar un marco, quedarse con lo "
             "común. Con keep_original=false (por defecto) se borran las curvas de los perfiles usados (un texto "
             "usado se borra entero). Índices de perfil: get_sketch.", modifica=True)
def combine_profiles(sesion, profiles: list[int] | str, operation: Literal["union", "subtract", "intersect"] = "union",
                     tool_profiles: list[int] | None = None, keep_original: bool = False, sketch: str | None = None):
    """
    profiles: índices de los perfiles (o "all"); en subtract e intersect son los que se cortan.
    operation: union (todo junto), subtract (profiles menos tool_profiles) o intersect (lo común).
    tool_profiles: índices de los perfiles herramienta (subtract e intersect); en union se suman a profiles.
    keep_original: true para dejar las curvas originales además del resultado.
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    """
    from ..nucleo import geometria as geo
    from ..nucleo import vectores
    op, br, a, b_ = _perfiles_y_boceto(sesion, sketch, profiles, tool_profiles)
    oper = {"union": "union", "subtract": "resta", "intersect": "interseccion"}[operation]
    if oper != "union" and not b_:
        raise error("INVALID_ARGUMENTS", f"{operation} necesita tool_profiles.")
    try:
        forma = vectores.booleana_caras([p.cara for p in a], [p.cara for p in b_], oper)
    except geo.ErrorGeometria as e:
        raise error("OPERATION_FAILED", str(e)) from e
    area = sum(geo.area(c) for c in geo.caras(forma))
    borrar = set() if keep_original else set().union(*(p.firma for p in a + b_))
    return _volcar(sesion, op, br, [forma], borrar, area)


@herramienta("offset_profiles", "vectores",
             "Desfase (offset) del contorno de perfiles del boceto, con agujeros incluidos: distance > 0 agranda, < 0 "
             "achica. Sirve con cualquier curva (letras, splines de un SVG), no solo líneas y arcos encadenados. "
             "Esquinas redondas o vivas. Las curvas originales quedan (keep_original=true por defecto).",
             modifica=True)
def offset_profiles(sesion, profiles: list[int] | str, distance: float,
                    corners: Literal["round", "sharp"] = "round", keep_original: bool = True,
                    sketch: str | None = None):
    """
    profiles: índices de los perfiles (get_sketch) o "all".
    distance: mm; positivo agranda la región, negativo la achica.
    corners: round (arcos en las esquinas) o sharp (las esquinas se prolongan hasta cortarse).
    keep_original: false para borrar las curvas de los perfiles usados.
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    """
    from ..nucleo import geometria as geo
    from ..nucleo import vectores
    if not math.isfinite(distance) or abs(distance) < 1e-9:
        raise error("INVALID_ARGUMENTS", "distance tiene que ser un número distinto de cero (mm).")
    op, br, a, _ = _perfiles_y_boceto(sesion, sketch, profiles, None)
    try:
        formas = vectores.desfase_caras([p.cara for p in a], distance, "redondas" if corners == "round" else "vivas")
    except geo.ErrorGeometria as e:
        raise error("OPERATION_FAILED", str(e)) from e
    borrar = set() if keep_original else set().union(*(p.firma for p in a))
    return _volcar(sesion, op, br, formas, borrar, None)


@herramienta("transform_sketch", "vectores",
             "Mueve, gira, escala y/o espeja curvas de un boceto (un paso de deshacer): lo importado de un SVG, un "
             "texto, una selección. Orden: espejo, escala, giro y desplazamiento, todo alrededor del centro (por "
             "defecto el de la caja de la selección). Con copy=true trabaja sobre una copia. Las cotas de largo de "
             "lo escalado se multiplican por el factor. Si se transforma un patrón completo (originales y copias), su "
             "dirección, separación y centro van con él.", modifica=True)
def transform_sketch(sesion, entities: list[int] | None = None, dx: float = 0.0, dy: float = 0.0, angle: float = 0.0,
                     scale: Expr = 1.0, mirror: Literal["none", "horizontal", "vertical"] = "none",
                     center_x: float | None = None, center_y: float | None = None, copy: bool = False,
                     sketch: str | None = None):
    """
    entities: ids de curvas o puntos (get_sketch); vacío = todas las curvas del boceto.
    dx: desplazamiento en X (mm).
    dy: desplazamiento en Y (mm).
    angle: giro en grados (antihorario) alrededor del centro.
    scale: factor de escala, número o expresión con parámetros ("ancho / 20"), entre 1e-6 y 1.000.000 (1 = igual); el resultado no puede pasar de 1 km del origen.
    mirror: horizontal (izquierda ↔ derecha), vertical (arriba ↔ abajo) o none.
    center_x: x del centro de giro, escala y espejo; vacío = centro de la caja (atajo de la API; Escala en la ventana exige punto base, como Fusion).
    center_y: y del centro; vacío = centro de la caja de la selección.
    copy: true para transformar una copia y dejar el original.
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    """
    from ..restricciones.boceto import puntos_primitiva
    try:
        scale = _valor_expr(sesion, scale, ESCALAR)[1]
    except ErrorExpresion as e:
        raise error("INVALID_ARGUMENTS", f"scale: {e}") from e
    _exigir_finitos({"dx": dx, "dy": dy, "angle": angle, "scale": scale})
    if not MEDIDA_MINIMA <= scale <= 1 / MEDIDA_MINIMA:
        raise error("INVALID_ARGUMENTS", f"scale tiene que estar entre {MEDIDA_MINIMA:g} y {1 / MEDIDA_MINIMA:,.0f} "
                    f"(llegó {scale:g}): fuera de eso las cotas quedan en cero o más allá de 1 km.".replace(",", "."))
    avisos, origen, pedido = [], {}, []

    def cambiar(b):
        ids = list(entities) if entities else list(b.curvas)
        faltan = [i for i in ids if i not in b.curvas and i not in b.puntos]
        if faltan:
            raise error("ENTITY_NOT_FOUND", f"No existen en el boceto: {faltan}.")
        if not ids:
            raise ErrorBoceto("El boceto no tiene curvas para transformar.")
        cx, cy = center_x, center_y
        if cx is None or cy is None:
            pts = [q for i in ids for prim in (b.primitivas(i) if i in b.curvas else [("punto",)])
                   for q in (puntos_primitiva(prim, 32) if prim[0] != "punto" else [b.coords(i)])]
            xs, ys = [q[0] for q in pts], [q[1] for q in pts]
            cx = (min(xs) + max(xs)) / 2 if cx is None else cx
            cy = (min(ys) + max(ys)) / 2 if cy is None else cy
        if copy:
            ids = b.transformar(ids, copiar=True)
        else:
            origen.update((q, b.coords(q)) for q in b.puntos_de(ids))
            ids = [i for i in ids if i in b.curvas or i in b.puntos]
        if mirror != "none":
            _hechos, textos = b.reflejar(ids, (cx, cy), horizontal=(mirror == "horizontal"))
            if textos:
                avisos.append(f"Los textos {textos} no se espejan (usá flip_h / flip_v de edit_text).")
        if abs(scale - 1.0) > 1e-12:
            b.escalar(ids, (cx, cy), scale)
        if angle or dx or dy:
            antes = len(b.restricciones), len(b.cotas)
            b.transformar(ids, dx=dx, dy=dy, angulo=angle, centro=(cx, cy))
            if aviso := aviso_quitadas(antes, b):
                avisos.append(aviso)
        avisos.extend(dict.fromkeys(b.tomar_avisos()))
        _exigir_tamano(b)
        pedido.append(any(math.dist(b.coords(q), xy) > 1e-6 for q, xy in origen.items()))
    r = _dibujar(sesion, sketch, cambiar, sin_conflicto="Mover")
    # B-245: lo atado a algo que no se mueve (p. ej. coincidente con el origen) el solver lo devuelve a su lugar;
    # «ok» sin cambio no vale: se rechaza y la transacción deja el boceto como estaba. Si se movió aunque sea en
    # parte (el solver reparte con lo que está atado y libre, p. ej. las copias de un patrón), sigue siendo válido.
    br = boceto_resuelto(sesion, op_boceto(sesion, r["sketch"]["id"]))
    if br is not None and any(pedido) and all(math.dist(br.boceto.coords(q), xy) < 1e-6 for q, xy in origen.items()
                                         if q in br.boceto.puntos):
        raise error("SKETCH_OVERCONSTRAINED", "Las restricciones o cotas que atan la selección a lo que no se "
                    "mueve (p. ej. una coincidencia con el origen) no la dejan llegar: el boceto quedó como estaba. "
                    "Borrá ese anclaje (o incluí lo que la ata en la selección) y volvé a moverla.")
    for a in avisos:
        sesion.avisar(a)
    return r


# ---------------------------------------------------------------- limpiar y editar nodos
@herramienta("clean_sketch", "vectores",
             "Limpia geometría importada (SVG, DXF, imagen vectorizada): borra curvas repetidas, une extremos sueltos "
             "a menos de tolerance mm (cierra huecos para que los contornos formen perfiles) y junta líneas seguidas "
             "alineadas en una sola. No toca nada que tenga restricciones o cotas (la Horizontal o Vertical de una línea sola no cuenta), y las líneas de construcción y "
             "centrales solo se limpian entre las de su mismo tipo.", modifica=True)
def clean_sketch(sesion, tolerance: float = 0.01, remove_duplicates: bool = True, close_gaps: bool = True,
                 merge_collinear: bool = True, sketch: str | None = None):
    """
    tolerance: distancia máxima en mm para considerar dos puntos iguales o tres puntos alineados.
    remove_duplicates: borrar curvas repetidas.
    close_gaps: unir extremos sueltos cercanos.
    merge_collinear: juntar líneas seguidas alineadas.
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    """
    if not (math.isfinite(tolerance) and tolerance > 0):
        raise error("INVALID_ARGUMENTS", "tolerance tiene que ser positiva (mm).")
    hecho = {}

    def limpiar(b):
        hecho.update(b.limpiar(tolerance, remove_duplicates, close_gaps, merge_collinear))
    r = _dibujar(sesion, sketch, limpiar)
    r.pop("entities", None)
    r.update(duplicates_removed=hecho["duplicadas"], gaps_closed=hecho["huecos"],
             lines_merged=hecho["colineales"])
    return r


@herramienta("move_sketch_point", "vectores",
             "Mueve un punto del boceto (edición de nodos): extremos de líneas y arcos, puntos de control de splines "
             "(las curvas Bézier de un SVG), centros. Como arrastrar en la interfaz: el punto va a (x, y) y el resto se "
             "acomoda para seguir cumpliendo restricciones y cotas; si ellas no lo dejan llegar (por ejemplo, una cota "
             "fija su distancia), queda lo más cerca posible: reached indica si quedó a menos de 0,001 mm "
             "del destino pedido y point dónde quedó.",
             modifica=True)
def move_sketch_point(sesion, point: int, x: float, y: float, sketch: str | None = None):
    """
    point: id del punto (get_sketch lista los puntos de cada curva en 'points').
    x: x nueva (mm).
    y: y nueva (mm).
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    """
    from ..restricciones.solver import foto, resolver
    _exigir_finitos({"x": x, "y": y})
    op = op_boceto(sesion, sketch)
    previo = boceto_resuelto(sesion, op)

    def quedo(r, boceto):
        px, py = boceto.coords(point)
        r["point"] = {"id": point, "x": round(px, 4) + 0.0, "y": round(py, 4) + 0.0}
        r["reached"] = math.hypot(px - x, py - y) < 1e-3       # el solver converge a ~1e-5 mm: <1e-6 daba false estando en el lugar
        return r

    # Como Fusion (y la ventana, `_empezar_arrastre`): lo totalmente restringido no se arrastra; si no, el solver del
    # arrastre podía saltar a otra solución (la cuerda de un arco de 20 a 0 mm con dof = 0). H110: antes de editar,
    # para no dejar un paso de deshacer sin cambios. Un punto fijo sigue de largo y da error.
    if (previo is not None and previo.solver.ok and point in previo.solver.determinadas and point in previo.boceto.puntos
            and point not in previo.boceto.puntos_fijos()):
        sesion.avisar(f"El punto {point} está totalmente restringido: no se mueve.")
        return quedo(_informe_edicion(sesion, op, previo.boceto, _claves(previo.boceto)), previo.boceto)

    def mover(b):
        if point not in b.puntos:
            raise error("ENTITY_NOT_FOUND", f"No existe el punto {point} en el boceto.")
        if point in b.puntos_fijos():
            raise ErrorBoceto(f"El punto {point} está fijo o proyectado.")
        # se resuelve acá como lo hace la ventana (un arrastre y soltar): sin el punto «arrastrado» el solver del
        # recálculo repartía el movimiento y quedaba a mitad de camino (p. ej. con una simetría), y con él pero sin el
        # resultado previo iba el sistema entero: un desfase de un desfase no convergía y corría la original (B-1530)
        valores = valores_cotas(sesion, b)
        antes, ref = resolver(b, valores), foto(b)
        px, py = b.coords(point)
        for c in b.curvas.values():     # por el centro, la elipse va entera, como en la ventana
            if isinstance(c, (Elipse, ArcoElipse)) and c.centro == point:
                for q in puntos_de_elipse(b, c) - b.puntos_fijos() - {point}:
                    qx, qy = b.coords(q)
                    _mover(b, q, qx + x - px, qy + y - py)
                    ref[0][q] = b.coords(q)
        _mover(b, point, x, y)
        res = resolver(b, valores, arrastrado=point, previo=antes, referencia=ref)
        if res.ok:
            res = resolver(b, valores, previo=res)
        if not res.ok and (previo is None or previo.solver.ok):
            raise ErrorBoceto(f"No se pudo mover el punto {point}: {res.descripcion()}")
    r = _dibujar(sesion, sketch, mover)
    br = boceto_resuelto(sesion, op_boceto(sesion, r["sketch"]["id"]))
    return quedo(r, br.boceto if br is not None else op_boceto(sesion, r["sketch"]["id"]).boceto)


@herramienta("delete_sketch_entities", "vectores",
             "Borra curvas, puntos, restricciones o cotas del boceto (un paso de deshacer); lo que dependa de ellos se "
             "borra también (un punto se lleva sus curvas).", modifica=True)
def delete_sketch_entities(sesion, entities: list[int], sketch: str | None = None):
    """
    entities: ids a borrar (get_sketch).
    sketch: id o nombre del boceto; vacío = el último boceto del timeline.
    """
    if not entities:
        raise error("INVALID_ARGUMENTS", "entities está vacía.")
    borradas = []

    def borrar(b):
        faltan = [i for i in entities if i not in b.curvas and i not in b.puntos and i not in b.restricciones
                  and i not in b.cotas]
        if faltan:
            raise error("ENTITY_NOT_FOUND", f"No existen en el boceto: {faltan}.")
        for i in entities:
            if i in b.curvas or i in b.puntos or i in b.restricciones or i in b.cotas:
                b.eliminar(i)
                borradas.append(i)
    def cotas():
        return boceto_activo(sesion, sketch, derivados=False)[0].boceto.cotas
    previas = {i: k.expresion for i, k in cotas().items()}
    r = _dibujar(sesion, sketch, borrar)
    r["deleted"] = borradas
    sueltas = [k.nombre for i, k in cotas().items() if k.expresion != previas.get(i, k.expresion)]
    if sueltas:
        sesion.avisar(f"{', '.join(sueltas)}: citaba una cota borrada; quedó con su número.")
    return r
