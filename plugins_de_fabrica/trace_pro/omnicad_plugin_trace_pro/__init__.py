"""OmniCAD Trace PRO (id `trace_pro`): una sola herramienta para convertir imágenes en bocetos
editables y archivos SVG de alta calidad, todo local y sin IA. El motor puro vive en `.motor`
(sin SDK); el boceto y el SVG salen del mismo modelo vectorial. La tarjeta muestra el vector
en vivo (`vista=`, rápida y cacheada) mientras se la edita."""
import gc
import math
import os
import re
import threading

import numpy as np
from omnicad import sdk

# PIL se importa al cargar: la primera vista no paga el import (tope de 0,25 s)
from PIL import Image, ImageOps, UnidentifiedImageError

from . import motor
from .base import ErrorAPI
from .icono_b64 import PNG as _ICONO
from .salida import ajustar_entidades_al_ancho, caja_de_entidades, desplazar_entidades

plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.68",
                    descripcion="Convertí imágenes en bocetos editables y archivos SVG de alta calidad.")

# El orden manda: la tarjeta deja a la vista los primeros cinco campos declarados (protocolo UX):
# destino (solo con SVG) y Plano o cara (solo con boceto) aparecen según «¿Qué querés crear?»,
# y Calidad, Tipo y Detalle quedan en «Más opciones».
_CAMPOS = [
    ("imagen", "Imagen", "archivo", {"modo": "abrir",
                                     "filtro": "Imágenes (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff)",
                                     "ayuda": "La imagen a trazar (logotipo, dibujo, foto recortada…)."}),
    ("salida", "¿Qué querés crear?", "opciones", {"opciones": {"boceto": "Boceto editable",
                                                                "svg": "Archivo SVG",
                                                                "ambos": "Boceto y SVG"}}),
    ("destino", "Archivo SVG", "archivo", {"modo": "guardar", "filtro": "SVG (*.svg)",
                                           "visible_si": {"salida": ["svg", "ambos"]},
                                           "ayuda": "Dónde guardar el SVG (solo si la salida es SVG)."}),
    ("ancho_final", "Ancho final", "longitud", {"ayuda": "Ancho del dibujo. Sin unidad es en mm; también podés escribir cm, m, in o ft (6 cm). Máximo 100 m."}),
    ("plano", "Plano o cara", ("plano", "cara_plana"),
     {"opcional": True, "visible_si": {"salida": ["boceto", "ambos"]},
      "ayuda": "Tocá un plano de origen o de construcción, o una cara plana del modelo; vacío = XY."}),
    ("solo_trazo", "Solo trazo", "casilla", {"ayuda": "Una línea por trazo. La vista previa no la muestra."}),
    ("reemplazar", "Reemplazar si existe", "casilla", {"visible_si": {"salida": ["svg", "ambos"]},
                                                       "ayuda": "Si el archivo SVG ya existe, lo pisa. Apagada, no toca un SVG que ya está."}),
    ("calidad", "Calidad", "opciones", {"opciones": {"rapida": "Rápida", "alta": "Alta", "ultra": "Ultra"}}),
    ("tipo", "Tipo", "opciones", {"opciones": {"automatico": "Automático", "logotipo": "Logotipo",
                                                "tecnico": "Dibujo técnico"}}),
    ("detalle", "Detalle", "deslizador", {"minimo": 0, "maximo": 100, "decimales": 0,
                                          "ayuda": "Más detalle: contornos más fieles y más entidades."}),
    ("sombras", "Sombras", "deslizador", {"minimo": 0, "maximo": 100, "decimales": 0,
                                          "visible_si": {"salida": ["svg", "ambos"]},
                                          "ayuda": "Separa matices dentro de cada color (sombras, franjas). 0 = como antes. "
                                                   "Más sombras tarda más; el tope es el doble de regiones. La vista previa no las muestra."}),
]
_VALORES = {"imagen": "", "salida": "boceto", "destino": "", "ancho_final": "60 mm", "plano": None,
            "calidad": "alta", "tipo": "automatico", "detalle": 50, "sombras": 0, "solo_trazo": False,
            "reemplazar": False}
_CACHE_VISTA = {}
_MINIATURAS = {}     # (ruta, mtime_ns, tamaño) -> miniatura de esa imagen (o el error de leerla): las vistas siguientes no la decodifican de nuevo
_DECODIFICANDO = {}  # lo mismo -> el hilo que la está decodificando
_ESPERA_DECODIFICAR = 0.12   # lo que espera la vista a una imagen que no es JPEG (tiene 0,25 s en total)
_LADO_VISTA = 400
# B-2581: parte de los píxeles que cambian de lado contra el vecino, a lo ancho y a lo alto. El ruido da 0,41 o más en los
# dos sentidos; un texto chico, 0,22; una cuadrícula cada 4 píxeles, 0,37.
_RUIDO_VISTA = 0.39
_BORDES_VISTA = 2500     # bordes de píxel que la previa traza holgada dentro del tope (~40 ms)
# La vista tiene 0,25 s o el anfitrión detiene el plugin: `en_plano` carga OpenCascade la primera vez (~0,5 s),
# así que se paga acá, al cargar el plugin (tope de 40 s), y no en la primera vista.
sdk.en_plano("XY", sdk.Polilinea(((0.0, 0.0), (1.0, 0.0))))


def _ancho_mm_accion(sesion, valores):
    """El ancho final evaluado con las unidades del documento, sin interpretar a mano."""
    crudo = valores.get("ancho_final", "60 mm")
    if isinstance(crudo, str):      # B-2567: «60 MM» es 60 mm
        crudo = re.sub(r"(?i)^(\s*[\d.,]+\s*)(mm|cm|m|in|ft)(\s*)$", lambda m: m[1] + m[2].lower() + m[3], crudo)
    try:
        return float(sesion.doc.parametros.evaluar(crudo))
    except Exception as exc:  # noqa: BLE001 — se reformula en una línea, no se tapa
        detalle = " ".join(str(exc).split())[:120]
        raise motor.ErrorTrazado("El ancho final no es una medida válida.", f"{crudo!r} ({detalle})") from None


def _resumen(modelo):
    d = modelo["diagnostico"]
    return {"contornos": d["contornos"], "agujeros": d["agujeros"], "regiones": d["regiones"],
            "entidades": d["entidades_por_tipo"], "ancho_dibujo_mm": modelo["ancho_dibujo_mm"], "ancho_mm": modelo["ancho_mm"],
            "alto_mm": modelo["alto_mm"], **({"colores": d["colores"]} if "colores" in d else {}),
            **({"solo_trazo": True} if d.get("solo_trazo") else {})}


_TIPO_PLANO = ("plano", "cara_plana")   # «plano» solo ya acepta caras planas (sdk._es_del_tipo)


def _resolver_plano(ref, estado):
    """Entidad (plano de origen/construcción o cara plana) de la referencia elegida."""
    return sdk.resolver_seleccion(ref, estado, _TIPO_PLANO)[0]


def _plano_para_spec(ref, sesion):
    """Referencia elegida -> (plane, body) para `sketch_from_spec`; sin elección, XY."""
    if not ref:
        return "XY", None
    ent = _resolver_plano(ref, sesion.doc.estado_final)
    if ent.tipo == "plano":
        return str(ref["id"]), None
    cuerpo_id = ref["cuerpo"]
    centro = sdk.geo.centro_masa(ent.forma, superficie=True)
    caras = sdk.llamar(sesion, "find_faces", {"body": cuerpo_id})["faces"]
    mejor = min(caras, key=lambda f: math.dist(f["center"], centro))
    return str(mejor["id"]), cuerpo_id


def _hueco_del_dibujo(ref, estado):
    """Dónde cae el dibujo con un plano o una cara elegidos: ((cx, cy), tamaño o None), en coordenadas del boceto.
    Un plano deja el dibujo centrado en su origen. En una cara, centrado en la cara: su origen local es la
    proyección del origen del mundo, que puede quedar fuera de ella. Sin elección: None (la esquina de la imagen
    en el origen, como siempre)."""
    if not ref:
        return None
    ent = _resolver_plano(ref, estado)
    if ent.tipo == "plano":
        return (0.0, 0.0), None
    pl = ent.plano
    centro = np.asarray(sdk.geo.centro_masa(ent.forma, superficie=True), float) - pl.origen
    lo, hi = sdk.geo.caja_envolvente(ent.forma)
    esquinas = np.array([(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]) - pl.origen
    us, vs = esquinas @ pl.u, esquinas @ pl.v
    # shortcut: tamaño = caja envolvente de la cara proyectada (una cara inclinada no rectangular parece más grande), mejorar si falta un aviso
    return ((round(float(centro @ pl.u), 4), round(float(centro @ pl.v), 4)),
            (round(float(us.max() - us.min()), 4), round(float(vs.max() - vs.min()), 4)))


def _centrar(hueco, caja):
    """(dx, dy, aviso o None): lo que hay que mover el dibujo (caja = x0, y0, x1, y1) para que quede en el hueco."""
    (cx, cy), tam = hueco
    x0, y0, x1, y1 = caja
    grande = tam is not None and (x1 - x0 > tam[0] + 0.01 or y1 - y0 > tam[1] + 0.01)
    return cx - (x0 + x1) / 2, cy - (y0 + y1) / 2, "El dibujo es más grande que la cara." if grande else None


def _marco(plano):
    """Clave de caché del plano: la previa ya viene dibujada en él, así que si la cara se movió, es otra previa."""
    if isinstance(plano, str):
        return plano
    return tuple(round(float(x), 4) for v in (plano.origen, plano.u, plano.normal) for x in v)


def _rotulo(texto):
    """Rótulo de la vista: el SDK rechaza más de 60 letras (y sin vista no se ve nada)."""
    texto = " ".join(str(texto).split())
    return sdk.Rotulo((0.0, 0.0, 0.0), texto if len(texto) <= 60 else texto[:59] + "…")


def _no_disponible(motivo):
    motivo = " ".join(str(motivo).split())
    return (_rotulo(f"No disponible: {motivo if len(motivo) <= 45 else motivo[:44] + '…'}"),)    # con el prefijo, 60 en total


def _ancho_previa(crudo):
    """(ancho_mm, aviso|None) para la previa.

    La tarjeta entrega el ancho ya evaluado en mm (float; ver `_valores_vivos` del anfitrión:
    `ctx.evaluar` con los parámetros del documento) o None si la expresión no vale. El `estado`
    de la vista es un EstadoModelo sin parámetros ni unidades: no puede evaluar. Un string con
    unidad explícita se interpreta igual que en el documento; sin unidad o inválido, la previa
    se dibuja con un aviso de una línea en vez de mentir en silencio."""
    if isinstance(crudo, (int, float)) and not isinstance(crudo, bool):
        return float(crudo), None
    if crudo is None:
        return 60.0, "ancho: no se pudo evaluar; la previa va a 60 mm"
    texto = str(crudo).strip()
    m = re.fullmatch(r"[0-9]+(?:[.,][0-9]*)?\s*([a-z]*)", texto.lower())
    if m and m.group(1) in motor._UNIDADES and m.group(1):
        return motor.parsear_longitud_mm(texto), None
    try:
        return motor.parsear_longitud_mm(texto), \
            "sin unidad el ancho es en mm"
    except motor.ErrorTrazado:
        return 60.0, "ancho: no se pudo evaluar; la previa va a 60 mm"


def _miniatura(ruta):
    """Archivo -> copia de ≤400 px, derecha (EXIF) y con el presupuesto de bordes de la previa."""
    with Image.open(ruta, formats=motor.FORMATOS) as original:
        ancho_px, alto_px = original.size
        if ancho_px * alto_px > motor._PIXELES_MAX:
            raise motor.ErrorTrazado("La imagen es enorme: achicala.")
        original.draft(original.mode, (_LADO_VISTA, _LADO_VISTA))   # JPEG: decodifica ya achicado
        original.load()
        img = ImageOps.exif_transpose(original)
    img.thumbnail((_LADO_VISTA, _LADO_VISTA), Image.BILINEAR)      # la previa no necesita el filtro fino (LANCZOS costaba la mitad del tiempo de achicar)
    # bordes de píxel en cualquier canal, con lo transparente sobre blanco (convert("L") tiraba el alfa y el color)
    rgba = img.convert("RGBA")
    fondo = Image.new("RGBA", rgba.size, "white")
    fondo.alpha_composite(rgba)
    canales = np.concatenate([np.asarray(fondo.convert("RGB"), dtype=np.int16),
                              np.asarray(rgba.getchannel("A"), dtype=np.int16)[:, :, None]], axis=2)
    fg = canales < canales.mean(axis=(0, 1))
    a_lo_ancho, a_lo_alto = (fg[:, 1:] != fg[:, :-1]).any(axis=2), (fg[1:] != fg[:-1]).any(axis=2)
    img.info["ruido"] = bool(a_lo_ancho.size and a_lo_alto.size
                             and min(a_lo_ancho.mean(), a_lo_alto.mean()) > _RUIDO_VISTA)
    bordes = int(a_lo_ancho.sum() + a_lo_alto.sum())
    if bordes > _BORDES_VISTA:   # foto con mucho detalle: menos píxeles, o la vista pasa el tope
        lado = max(64, int(_LADO_VISTA * _BORDES_VISTA / bordes))
        img.thumbnail((lado, lado), Image.BILINEAR)
    return img


def _guardar_miniatura(firma, valor):
    if len(_MINIATURAS) >= 8:
        _MINIATURAS.clear()
    _MINIATURAS[firma] = valor


def _decodificar(ruta, firma):
    try:
        _guardar_miniatura(firma, _miniatura(ruta))
    except Exception as exc:  # noqa: BLE001 — el error se guarda y la vista lo muestra
        _guardar_miniatura(firma, exc)
    finally:
        _DECODIFICANDO.pop(firma, None)


def _imagen_de_la_vista(ruta, firma):
    """Miniatura de la imagen, o None si todavía se decodifica. Un JPEG se decodifica ya achicado y entra en
    el tiempo de la vista; los demás formatos se decodifican enteros en un hilo y, si no alcanzan a tiempo,
    la vista avisa y la siguiente ya encuentra la miniatura hecha (no se relee ni se vuelve a decodificar)."""
    if firma not in _MINIATURAS:
        hilo = _DECODIFICANDO.get(firma)
        if hilo is None:
            with Image.open(ruta, formats=motor.FORMATOS) as encabezado:
                jpeg = encabezado.format == "JPEG"
            if jpeg:
                _guardar_miniatura(firma, _miniatura(ruta))
            else:
                hilo = _DECODIFICANDO[firma] = threading.Thread(target=_decodificar, args=(ruta, firma), daemon=True)
                hilo.start()
        if hilo is not None:
            hilo.join(_ESPERA_DECODIFICAR)
    resultado = _MINIATURAS.get(firma)
    if isinstance(resultado, Exception):
        if isinstance(resultado, PermissionError):
            _MINIATURAS.pop(firma, None)         # el permiso llega con Aceptar: no se recuerda el rechazo
        raise resultado
    return resultado


def _vista(valores, estado):
    """Vista previa en vivo: vectoriza una copia chica (≤400 px) y cachea por archivo (ruta, fecha, tamaño) y ajustes."""
    ruta = str(valores.get("imagen") or "")
    if not ruta:
        return ()
    plano_geo, aviso_plano, hueco = "XY", None, None
    if valores.get("plano") and estado is not None:
        try:
            hueco = _hueco_del_dibujo(valores["plano"], estado)      # antes que el plano: si falla, queda XY como dice el aviso
            plano_geo = _resolver_plano(valores["plano"], estado).plano
        except Exception:  # noqa: BLE001 — la previa cae a XY y avisa, no tumba la tarjeta
            aviso_plano = "no se halló el plano o la cara: se muestra en XY"
    try:
        info = os.stat(ruta)
    except PermissionError:
        return _no_disponible("tocá Aceptar una vez para abrir la imagen")
    except OSError as exc:
        return _no_disponible(exc.strerror or exc)
    firma = (ruta, info.st_mtime_ns, info.st_size)
    clave = (firma, valores.get("tipo", "automatico"),
             valores.get("calidad", "alta"), valores.get("detalle", 50),
             str(valores.get("ancho_final", "60 mm")), _marco(plano_geo), hueco, aviso_plano)
    if clave in _CACHE_VISTA:
        return _CACHE_VISTA[clave]
    try:
        img = _imagen_de_la_vista(ruta, firma)
        if img is None:
            return _no_disponible("imagen grande; tocá Aceptar")
        ancho_mm, aviso = _ancho_previa(valores.get("ancho_final", "60 mm"))
        recolector = gc.isenabled()
        gc.disable()         # la previa crea ~1e5 objetos chicos: una pasada del recolector, en un proceso grande, pasa de 0,1 s
        try:
            lazos = motor.vectorizar_pil(img, ancho_mm, tipo=valores.get("tipo", "automatico"),
                                         calidad=valores.get("calidad", "alta"),
                                         detalle=valores.get("detalle", 50), suavizar=False, solo_contornos=True)
        finally:
            if recolector:
                gc.enable()
    except PermissionError:
        return _no_disponible("tocá Aceptar una vez para abrir la imagen")
    except UnidentifiedImageError:
        return _no_disponible("formato no admitido")
    except motor.ErrorTrazado as exc:
        return _no_disponible(exc)
    except Exception as exc:  # noqa: BLE001 — la previa nunca tumba la tarjeta
        return _no_disponible(exc)
    listas, total = [], 0
    for lazo in lazos:
        n = len(lazo)
        if n < 2:
            continue
        paso = max(1, n // 2000)
        cuenta = len(range(0, n, paso)) + ((n - 1) % paso != 0)
        if total + cuenta > 19000:
            continue                  # este lazo ya no entra: los que siguen (más chicos) todavía pueden
        pts = [(float(x), float(y)) for x, y in lazo[::paso]]
        if (n - 1) % paso:
            pts.append((float(lazo[-1][0]), float(lazo[-1][1])))     # el último punto (cierre o unión) siempre
        total += cuenta
        listas.append(pts)
        if len(listas) >= 1000:
            break
    aviso_cara = None
    if hueco and listas:          # como el boceto: centrado en el plano o la cara elegidos
        xs, ys = [p[0] for pts in listas for p in pts], [p[1] for pts in listas for p in pts]
        dx, dy, aviso_cara = _centrar(hueco, (min(xs), min(ys), max(xs), max(ys)))
        listas = [[(x + dx, y + dy) for x, y in pts] for pts in listas]
    dibujos = [sdk.Polilinea(tuple(pts), color="aviso") for pts in listas]
    dibujos = sdk.en_plano(plano_geo, *dibujos) if dibujos else []
    if img.info.get("ruido"):      # B-2581: se dice antes de Aceptar, que con ruido tarda minutos o falla
        dibujos.append(_rotulo("Aviso: parece puro ruido: usá otra imagen"))
    if aviso:
        dibujos.append(_rotulo(f"Aviso: {aviso}"))
    if aviso_cara:
        dibujos.append(_rotulo(f"Aviso: {aviso_cara}"))
    if aviso_plano:
        dibujos.append(_rotulo(f"Aviso: {aviso_plano}"))
    resultado = tuple(dibujos)
    if len(_CACHE_VISTA) >= 8:
        _CACHE_VISTA.clear()
    _CACHE_VISTA[clave] = resultado
    return resultado


@plugin.accion("trace_pro", "Trace PRO", _CAMPOS, icono=_ICONO, vista=_vista,
               ayuda="Traza la imagen (la vista previa se ve mientras editás) y crea el boceto, "
                     "guarda el SVG o hace ambos.",
               valores=_VALORES)
def trace_pro(sesion, valores):
    """Imagen -> modelo vectorial -> boceto y/o SVG, según «¿Qué querés crear?»."""
    try:
        return _trazar(sesion, valores)
    except motor.ErrorTrazado as exc:      # B-2567: un dato mal puesto no es «falló el plugin»
        # la tarjeta muestra el mensaje corto; el detalle viaja en las pistas del resultado de MCP/CLI
        raise ErrorAPI(str(exc), exc.detalle) from None


def _trazar(sesion, valores):
    salida = valores.get("salida", "boceto")
    if salida not in ("boceto", "svg", "ambos"):
        raise motor.ErrorTrazado("La salida es boceto, SVG o ambos.")
    destino = str(valores.get("destino") or "")
    if salida in ("svg", "ambos") and not destino.strip():
        raise motor.ErrorTrazado("Elegí dónde guardar el SVG.", "Falta el campo «Archivo SVG» (destino).")
    if salida in ("svg", "ambos") and os.path.splitext(destino)[1].lower() != ".svg":
        raise motor.ErrorTrazado("El SVG tiene que terminar en .svg.")     # antes de crear el boceto de «ambos»
    reemplazar = valores.get("reemplazar", False)
    if not isinstance(reemplazar, bool):
        raise motor.ErrorTrazado("«Reemplazar» tiene que ser sí o no.")
    # la app crea vacío el archivo a guardar antes de llamar al plugin (sdk._abrir_elegidos): 0 bytes = todavía no existe
    if salida in ("svg", "ambos") and not reemplazar and os.path.exists(destino) and os.path.getsize(destino):
        raise motor.ErrorTrazado("Ese SVG ya existe: «Reemplazar si existe».", "Ese SVG ya existe: marcá la casilla (reemplazar=true) para pisarlo.")
    try:
        detalle = float(valores.get("detalle", 50))
    except (TypeError, ValueError):
        raise motor.ErrorTrazado("El detalle va de 0 a 100.") from None
    try:
        sombras = float(valores.get("sombras", 0))
    except (TypeError, ValueError):
        raise motor.ErrorTrazado("Las sombras van de 0 a 100.") from None
    solo_trazo = valores.get("solo_trazo", False)
    if not isinstance(solo_trazo, bool):
        raise motor.ErrorTrazado("«Solo trazo» tiene que ser sí o no.")
    if salida == "boceto" or solo_trazo:
        sombras = 0     # el campo solo se ve con SVG: un valor viejo no cambia el boceto; «Solo trazo» no usa colores
    modelo = motor.vectorizar(valores.get("imagen", ""), _ancho_mm_accion(sesion, valores),
                               tipo=valores.get("tipo", "automatico"),
                               calidad=valores.get("calidad", "alta"), detalle=detalle, sombras=sombras,
                               solo_trazo=solo_trazo)
    resultado = {"salida": salida, **_resumen(modelo)}
    aviso_cara = None
    if salida in ("boceto", "ambos"):
        entidades = motor.entidades_boceto(modelo)
        if not entidades:
            raise motor.ErrorTrazado("No se generó ninguna entidad.")
        plane_arg, body_arg = _plano_para_spec(valores.get("plano"), sesion)
        hueco = _hueco_del_dibujo(valores.get("plano"), sesion.doc.estado_final)
        entidades = ajustar_entidades_al_ancho(entidades, modelo["ancho_dibujo_mm"])      # B-2565
        if hueco:
            dx, dy, aviso_cara = _centrar(hueco, caja_de_entidades(entidades))
            entidades = desplazar_entidades(entidades, dx, dy)
        resultado["plano"] = plane_arg
        args_spec = {"plane": plane_arg, "entities": entidades, "name": "Trace PRO"}
        if body_arg:
            args_spec["body"] = body_arg
        r = sdk.llamar(sesion, "sketch_from_spec", args_spec)
        resultado["entidades_total"] = len(entidades)
        if isinstance(r, dict):
            resultado["boceto"] = r.get("sketch") or r.get("id")
    if salida in ("svg", "ambos"):
        resultado.update(motor.guardar_svg(modelo, destino))
    if aviso_cara:
        sesion.avisar(aviso_cara)
    for aviso in modelo["diagnostico"].get("avisos", ()):     # al final: la llamada al boceto de arriba empieza su propia lista
        sesion.avisar(aviso)
    return resultado
