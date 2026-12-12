"""Estado persistente del visor para agentes, sin ventana ni Qt."""
import copy
import math
from typing import Literal

import numpy as np

from ..nucleo import geometria as geo
from ..nucleo import render_cpu as rc
from ..timeline import entidades, ops_chapa
from .errores import error
from .herramientas_inspeccion import _VISTAS, _camara, _cuerpos, _distancia, _es_malla, _esquinas
from .herramientas_modificar import _refs
from .registro import herramienta


def _datos(sesion):
    return copy.deepcopy(sesion.doc.espacios.get("visor") or {})


def _vista_guardada(sesion, nombre):
    if nombre not in sesion.doc.vistas:
        raise error("INVALID_ARGUMENTS", f"No existe la vista «{nombre}».", f"Vistas estándar: {', '.join(_VISTAS)}.",
                    f"Vistas guardadas: {', '.join(sesion.doc.vistas) or 'ninguna'}.")
    d = sesion.doc.vistas[nombre]
    return rc.camara(d["R"], d["objetivo"], d["distancia"], d.get("fov", 40.0),
                     d.get("camara") == "ortografica")


def _cajas(sesion, bodies):
    """Las cajas ((mín), (máx)) de los cuerpos pedidos; sin ninguna, no hay nada que encuadrar."""
    cajas = [c.forma.caja() if _es_malla(c) else geo.caja_envolvente(c.forma) for c in _cuerpos(sesion, bodies)]
    if not any(cajas):
        raise error("NOTHING_TO_RENDER", "No hay cuerpos para encuadrar.")
    return [c for c in cajas if c]


def _encuadrar(sesion, view="iso", direction=None, bodies=None, aspecto=4 / 3):
    if direction is None and view not in _VISTAS:
        return _vista_guardada(sesion, view)
    atras = direction if direction is not None else _VISTAS[view]
    if len(atras) != 3 or not all(math.isfinite(x) for x in atras) or not any(atras):
        raise error("INVALID_ARGUMENTS", "direction necesita tres números finitos no todos cero.")
    atras = np.asarray(atras, float) / max(abs(x) for x in atras)
    return _camara(atras, _esquinas(_cajas(sesion, bodies)), aspecto, 40.0)[0]


def _con_roll(cam, roll):
    """Gira la escena `roll` grados sobre el eje de la pantalla, contra el reloj (las flechas curvas del ViewCube)."""
    if roll:
        r, u, b = np.asarray(cam["R"], float)
        c, s = math.cos(math.radians(roll)), math.sin(math.radians(roll))
        cam["R"] = [(c * r - s * u).tolist(), (s * r + c * u).tolist(), b.tolist()]


@herramienta("set_view", "inspeccion", "Guarda la cámara del visor: vista, órbita, proyección, zoom y objetivo. "
             "Admite deshacer y clear vuelve al encuadre automático.", modifica=True)
def set_view(sesion, view: str = "iso", direction: list[float] | None = None,
             projection: Literal["perspective", "orthographic"] = "perspective",
             azimuth: float = 0, elevation: float = 0, zoom: float = 1,
             look_at: list[float] | None = None, bodies: list[str] | None = None, clear: bool = False,
             roll: float = 0):
    """
    view: vista estándar o nombre de una vista guardada.
    direction: vector [x, y, z] hacia la cámara; reemplaza a view.
    projection: perspective u orthographic.
    azimuth: órbita horizontal en grados relativa a la vista indicada.
    elevation: órbita vertical en grados relativa a la vista indicada.
    zoom: factor positivo sobre la distancia de encuadre; mayor que uno acerca.
    look_at: objetivo [x, y, z] en mm; vacío usa el centro de los cuerpos.
    bodies: cuerpos a encuadrar por nombre o id; vacío encuadra todos.
    clear: borra la cámara guardada y vuelve al encuadre automático.
    roll: giro de la escena sobre el eje de la pantalla, en grados y contra el reloj (90 = las flechas curvas del ViewCube).
    """
    datos = _datos(sesion)
    cam = None
    if not clear:
        if not all(math.isfinite(x) for x in (azimuth, elevation, zoom, roll)) or zoom <= 0:
            raise error("INVALID_ARGUMENTS", "La órbita y el giro necesitan ángulos finitos y zoom debe ser finito y positivo.")
        if look_at and (len(look_at) != 3 or not all(math.isfinite(x) for x in look_at)):
            raise error("INVALID_ARGUMENTS", "look_at necesita tres números finitos [x, y, z].")
        cam = _encuadrar(sesion, view, direction, bodies)
        if azimuth or elevation:
            b = np.asarray(cam["R"])[2]
            a = math.atan2(b[1], b[0]) + math.radians(azimuth)
            e = max(-math.pi / 2, min(math.pi / 2, math.asin(float(np.clip(b[2], -1, 1))) + math.radians(elevation)))
            cam = _encuadrar(sesion, direction=[math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)],
                             bodies=bodies)
        _con_roll(cam, roll)
        cam["distancia"] /= zoom
        if not math.isfinite(cam["distancia"]) or cam["distancia"] <= 0:
            raise error("INVALID_ARGUMENTS", "El zoom deja una distancia de cámara fuera de rango.")
        if look_at:
            cam["objetivo"] = list(look_at)
        cam["ortografica"] = projection == "orthographic"
    datos["camara"] = cam
    sesion.doc.espacios["visor"] = datos
    return {"camera": copy.deepcopy(cam)}


@herramienta("manage_named_views", "inspeccion", "Lista, guarda, aplica, renombra o elimina vistas con nombre "
             "compatibles con el navegador de la ventana. Como en la ventana, no entran en deshacer.", modifica=True)
def manage_named_views(sesion, action: Literal["list", "save", "apply", "rename", "delete"],
                       name: str = "", new_name: str = ""):
    """
    action: list, save, apply, rename o delete.
    name: nombre de la vista guardada.
    new_name: nombre nuevo para rename.
    """
    name, new_name = name.strip(), new_name.strip()
    vistas = sesion.doc.vistas
    if action != "list":
        if not name or (action != "save" and name not in vistas):
            raise error("INVALID_ARGUMENTS", "Indicá el nombre de una vista válida.")
        if action == "save":
            if name in vistas or name in _VISTAS:
                raise error("INVALID_ARGUMENTS", "Ese nombre de vista ya está en uso.")
            cam = _datos(sesion).get("camara") or _encuadrar(sesion)
            vistas[name] = {**copy.deepcopy(cam), "camara": "ortografica" if cam["ortografica"] else "perspectiva"}
        elif action == "apply":
            datos = _datos(sesion)
            datos["camara"] = _vista_guardada(sesion, name)
            sesion.doc.espacios["visor"] = datos
        else:
            if action == "rename" and (not new_name or new_name in vistas or new_name in _VISTAS):
                raise error("INVALID_ARGUMENTS", "El nombre nuevo está vacío o ya está en uso.")
            cam = vistas.pop(name)
            if action == "rename":
                vistas[new_name] = cam
        sesion.doc.modificado = True
    return {"views": [{"name": n, "camera": _vista_guardada(sesion, n)} for n in vistas], "count": len(vistas)}


@herramienta("set_grid", "inspeccion", "Guarda mostrar rejilla, forzar a la rejilla, cuatro vistas y el Desplazamiento "
             "incremental de las asas con sus incrementos (Rejilla y forzados › Definir incrementos). "
             "La imagen dibuja la rejilla del suelo cuando está visible.", modifica=True)
def set_grid(sesion, show: bool | None = None, snap: bool | None = None, four_views: bool | None = None,
             incremental_move: bool | None = None, linear_increment: float | None = None,
             angular_increment: float | None = None):
    """
    show: muestra u oculta la rejilla del suelo.
    snap: activa o desactiva forzar a la rejilla.
    four_views: activa o desactiva la opción de cuatro vistas.
    incremental_move: las asas de los comandos saltan de a un incremento fijo al arrastrarlas.
    linear_increment: salto de las medidas en mm, de 0,001 a 10000 (por defecto 5, como Fusion).
    angular_increment: salto de los ángulos en grados, de 0,01 a 360 (por defecto 5, como Fusion).
    """
    if linear_increment is not None and not 0.001 <= linear_increment <= 10000:
        raise error("INVALID_ARGUMENTS", "El incremento lineal va de 0,001 a 10000 mm.")
    if angular_increment is not None and not 0.01 <= angular_increment <= 360:
        raise error("INVALID_ARGUMENTS", "El incremento angular va de 0,01 a 360 grados.")
    datos = _datos(sesion)
    rejilla = {"mostrar": False, "forzar": False, "cuatro_vistas": False, "incremental": False,
               "incremento_lineal": 5.0, "incremento_angular": 5.0, **datos.get("rejilla", {})}
    for clave, valor in (("mostrar", show), ("forzar", snap), ("cuatro_vistas", four_views),
                         ("incremental", incremental_move), ("incremento_lineal", linear_increment),
                         ("incremento_angular", angular_increment)):
        if valor is not None:
            rejilla[clave] = valor
    datos["rejilla"] = rejilla
    sesion.doc.espacios["visor"] = datos
    return {"show": rejilla["mostrar"], "snap": rejilla["forzar"], "four_views": rejilla["cuatro_vistas"],
            "incremental_move": rejilla["incremental"], "linear_increment": rejilla["incremento_lineal"],
            "angular_increment": rejilla["incremento_angular"]}


@herramienta("set_clean_inspection", "inspeccion", "Inspección limpia de la ventana en vivo: oculta la rejilla y los "
             "paneles (datos, navegador, cinta, timeline, comentarios) y deja la selección vacía para ver solo la pieza. "
             "Con active=false vuelven la cámara, la selección, la rejilla y cada panel como estaban. No toca el "
             "documento ni el historial de deshacer.")
def set_clean_inspection(sesion, active: bool = True):
    """
    active: true entra en la inspección limpia; false sale y lo restaura todo.
    """
    poner = getattr(sesion, "inspeccion_limpia", None)
    if poner is None:
        raise error("APP_NOT_RUNNING", "La inspección limpia necesita la ventana en vivo.")
    return {"active": poner(active)}


@herramienta("set_flat_pattern_view", "chapa", "Activa solo el desarrollo de chapa o vuelve al modelo plegado. "
             "Admite deshacer.", modifica=True)
def set_flat_pattern_view(sesion, active: bool = True, body: str | None = None):
    """
    active: true activa el patrón plano; false termina su visualización.
    body: cuerpo de chapa o su patrón por nombre o id; vacío elige el último patrón.
    """
    elegido = None
    if active:
        cid = sesion.cuerpo(body).id if body else None
        patrones = [c for c in sesion.doc.estado_final.cuerpos.values() if ops_chapa.es_patron_plano(c)
                    and (cid is None or c.id == cid or c.chapa.get("patron_de") == cid)]
        if not patrones:
            raise error("INVALID_ARGUMENTS", "No hay un patrón plano para ese cuerpo o diseño.",
                        "Creá el desarrollo con create_flat_pattern.")
        elegido = patrones[-1].id
    datos = _datos(sesion)
    datos["patron_activo"] = elegido
    sesion.doc.espacios["visor"] = datos
    return {"active": elegido is not None, "body": elegido}


_CARAS_VIEWCUBE = {"front": "frente", "back": "atras", "right": "derecha", "left": "izquierda", "top": "arriba",
                   "bottom": "abajo"}


@herramienta("set_home_view", "inspeccion", "Fija o restablece la vista Inicio del ViewCube (la casita) o la vista de una "
             "de sus caras: «Establecer la vista actual como Inicio / como Frontal» y «Restablecer» de su menú. La ventana "
             "la usa al pulsar la casita o la cara; se guarda en el documento y admite deshacer.", modifica=True)
def set_home_view(sesion, view: str | None = None, direction: list[float] | None = None, roll: float = 0,
                  mode: Literal["fit", "fixed_distance"] = "fit",
                  face: Literal["front", "back", "right", "left", "top", "bottom"] | None = None, reset: bool = False,
                  bodies: list[str] | None = None):
    """
    view: vista estándar o guardada que pasa a ser el Inicio; vacía = "iso", o la propia cara si se indica face.
    direction: vector [x, y, z] hacia la cámara, también de una arista o un vértice del cubo; reemplaza a view.
    roll: giro de la escena sobre el eje de la pantalla, en grados y contra el reloj.
    mode: fit encuadra los cuerpos al volver; fixed_distance vuelve al mismo objetivo y distancia (solo el Inicio).
    face: cara del ViewCube cuya vista se cambia en lugar del Inicio.
    reset: borra el Inicio (o la vista de esa cara) y vuelve a la de fábrica.
    bodies: cuerpos que se encuadran para calcular el Inicio; vacío = todos.
    """
    if not math.isfinite(roll):
        raise error("INVALID_ARGUMENTS", "roll necesita un ángulo finito.")
    datos = _datos(sesion)
    caras = datos.get("vistas_cara") or {}
    if reset:
        if face:
            caras.pop(_CARAS_VIEWCUBE[face], None)
        else:
            datos.pop("home", None)
    else:
        cam = _encuadrar(sesion, view or (face or "iso"), direction, bodies)
        _con_roll(cam, roll)
        if face:
            caras[_CARAS_VIEWCUBE[face]] = {"R": np.asarray(cam["R"], float).tolist()}
        else:
            datos["home"] = {"R": np.asarray(cam["R"], float).tolist(), "objetivo": np.asarray(cam["objetivo"], float).tolist(),
                             "distancia": float(cam["distancia"]), "modo": "distancia_fija" if mode == "fixed_distance" else "ajustar"}
    if caras:
        datos["vistas_cara"] = caras
    else:
        datos.pop("vistas_cara", None)
    sesion.doc.espacios["visor"] = datos
    return {"home": copy.deepcopy(datos.get("home")), "face_views": sorted(caras)}


# ---------------------------------------------------------------- cámara y navegación (P-428, SDK 1.21)
def _camara_actual(sesion):
    """(cámara, (ancho, alto) o None, cursor o None). En vivo, la que se ve en la ventana (`ui/puente.py` presta
    `leer_camara`); sin ventana, la guardada en el documento o la isométrica."""
    leer = getattr(sesion, "leer_camara", None)
    if leer is None:
        return _datos(sesion).get("camara") or _encuadrar(sesion), None, None
    d = leer()
    return d["camara"], (d["ancho"], d["alto"]), d["cursor"]


def _mover_camara(sesion, cam, de_frente=False):
    """En vivo mueve la ventana como lo haría la persona: sin paso de deshacer y sin marcar el diseño. Sin ventana, la
    cámara guardada es la única que hay: queda como con `set_view`."""
    poner = getattr(sesion, "poner_camara", None)
    if poner is not None:
        poner(cam, de_frente)
        cam = sesion.leer_camara()["camara"]        # lo que quedó de verdad: «de frente» puede pasar a ortográfica
    else:
        datos = _datos(sesion)
        datos["camara"] = cam
        sesion.doc.espacios["visor"] = datos
    return {"camera": copy.deepcopy(cam)}


@herramienta("get_camera", "inspeccion", "Lee la cámara del visor: orientación R (filas: derecha, arriba, hacia el "
             "ojo), objetivo, distancia, fov, proyección y posición del ojo. En vivo es la que se ve en la ventana; "
             "sin ventana, la guardada en el documento (set_view) o la isométrica encuadrada en los cuerpos (sin "
             "cuerpos no hay: NOTHING_TO_RENDER).")
def get_camera(sesion):
    cam, tam, _ = _camara_actual(sesion)
    ojo = np.asarray(cam["objetivo"], float) + np.asarray(cam["R"], float)[2] * cam["distancia"]
    return {"camera": copy.deepcopy(cam), "eye": ojo.tolist(), "view_size": list(tam) if tam else None}


@herramienta("get_cursor_ray", "inspeccion", "El rayo (origen y dirección en mm del modelo) que sale de un píxel de "
             "la vista. Sin x ni y, el del cursor sobre la vista 3D de la ventana (solo en vivo). Sin ventana, pasá "
             "x, y, width y height.")
def get_cursor_ray(sesion, x: float | None = None, y: float | None = None, width: int | None = None,
                   height: int | None = None):
    """
    x: píxel desde la izquierda de la vista; con y. Vacío = el cursor.
    y: píxel desde arriba de la vista; con x.
    width: ancho en píxeles de la vista a la que se refieren x e y; con height. Vacío = el de la ventana.
    height: alto en píxeles de esa vista; con width.
    """
    if (x is None) != (y is None) or (width is None) != (height is None):
        raise error("INVALID_ARGUMENTS", "x va con y, y width con height.")
    if x is None and (width is not None or getattr(sesion, "leer_camara", None) is None):
        raise error("APP_NOT_RUNNING" if width is None else "INVALID_ARGUMENTS",
                    "El cursor solo se lee con la ventana en vivo y en su propio tamaño; para otra vista, pasá x e y.")
    cam, tam, cursor = _camara_actual(sesion)
    if x is None:
        if cursor is None:
            raise error("INVALID_ARGUMENTS", "El cursor no está sobre la vista 3D.")
        x, y = cursor
    if width is None:
        if tam is None:
            raise error("INVALID_ARGUMENTS", "Sin ventana hay que decir el tamaño de la vista: width y height.")
        width, height = tam
    if not (math.isfinite(x) and math.isfinite(y) and width > 0 and height > 0):
        raise error("INVALID_ARGUMENTS", "x e y tienen que ser finitos, y width y height positivos.")
    proyeccion, vista = rc.matrices_camara(cam, width / height)
    inversa = np.linalg.inv(proyeccion @ vista)
    px, py = 2 * x / width - 1, 1 - 2 * y / height
    a, b = (inversa @ (px, py, z, 1.0) for z in (-1.0, 1.0))
    a, b = a[:3] / a[3], b[:3] / b[3]
    return {"origin": a.tolist(), "direction": ((b - a) / np.linalg.norm(b - a)).tolist(), "x": x, "y": y,
            "width": width, "height": height}


@herramienta("fit_view", "inspeccion", "Encuadra (Ajustar / Fit de Fusion): acerca o aleja la cámara hasta que "
             "entren los cuerpos, sin cambiar la orientación ni la proyección. En vivo solo mueve la vista (se ve con "
             "capture_viewport); sin ventana queda guardada, como con set_view.",
             modifica=True)
def fit_view(sesion, bodies: list[str] | None = None):
    """
    bodies: cuerpos a encuadrar por nombre o id; vacío encuadra todos.
    """
    cam, tam, _ = _camara_actual(sesion)
    cajas = _esquinas(_cajas(sesion, bodies))
    # las esquinas de la caja de TODO: simétricas respecto del centro, así entran también en ortográfica
    distancia, centro = _distancia(np.asarray(cam["R"], float), _esquinas([(cajas.min(0), cajas.max(0))]),
                                   tam[0] / tam[1] if tam else 4 / 3, cam.get("fov", 40.0))
    return _mover_camara(sesion, {**cam, "objetivo": centro.tolist(), "distancia": distancia})


@herramienta("look_at_face", "inspeccion", "Mirar a (Look At de Fusion): gira la cámara para ver de frente una cara "
             "plana (o un plano de construcción) y acerca hasta que entre. En vivo solo mueve la vista (se ve con "
             "capture_viewport); sin ventana queda guardada, como con set_view.",
             modifica=True)
def look_at_face(sesion, face: str | dict, body: str | None = None):
    """
    face: una cara plana (selector como ">Z", id de find_faces) o una referencia persistente de cara o plano ({"tipo": "cara", ...}, la que da un campo de selección de plugin o get_selection).
    body: cuerpo donde se evalúa el selector; vacío = el único cuerpo.
    """
    ref = face
    if isinstance(face, str):
        refs = _refs(sesion, face, "cara", body)[0]
        if len(refs) != 1:
            raise error("INVALID_ARGUMENTS", f"Elegí UNA cara: «{face}» da {len(refs)}.")
        ref = refs[0]
    try:
        entidad = entidades.resolver(ref, sesion.doc.estado_final)
        plano = entidades.como_plano(entidad)
    except entidades.ErrorReferencia as exc:
        raise error("INVALID_ARGUMENTS", str(exc)) from exc
    cam, tam, _ = _camara_actual(sesion)
    if entidad.tipo == "cara":
        cajas = [geo.caja_envolvente(entidad.forma)]
    else:       # un plano no tiene tamaño: se gira sin cambiar el zoom
        cajas = [(plano.origen, plano.origen)]
    nueva = _camara(plano.normal, _esquinas(cajas), tam[0] / tam[1] if tam else 4 / 3, cam.get("fov", 40.0))[0]
    if entidad.tipo != "cara":
        nueva["distancia"] = cam["distancia"]
    nueva["ortografica"] = cam.get("ortografica", False)
    return _mover_camara(sesion, nueva, de_frente=True)
