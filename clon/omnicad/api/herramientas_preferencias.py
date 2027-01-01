"""Preferencias autorizadas, con QSettings cargado solo al usarse."""
import os
import re

from .. import NOMBRE_APP
from ..ui import colores_boceto, estilo_asas, temas
from .errores import error
from .registro import herramienta

def _opciones_asas(clave):
    """Opciones válidas de una clave de `estilo_asas`: el color es libre («#rrggbb» o vacío); el tamaño y la opacidad,
    enteros dentro de su rango."""
    if clave.endswith("_color"):
        return []
    minimo, maximo = estilo_asas.TAMANO if clave.endswith("_tamano_pct") else estilo_asas.OPACIDAD
    return list(range(minimo, maximo + 1))


# shortcut: catálogo de la UI replicado porque ui/preferencias importa QtWidgets; extraerlo a un módulo
# compartido cuando se autorice editar la UI. test_preferencias_coinciden_con_la_ventana detecta desvíos.
_OPCIONES = {
    "medir/secundarias": ("ninguno", ["ninguno", "cm", "m", "pulg", "ft"]),
    "general/raton": ("fusion", ["omnicad", "fusion", "alias", "inventor", "powermill", "solidworks", "tinkercad"]),
    "general/invertir_zoom": (False, [False, True]),
    "general/camara": ("perspectiva", ["perspectiva", "ortografica", "persp_orto_caras"]),
    "general/tipo_orbita": ("libre", ["libre", "restringida"]),
    "general/auto_mirar_boceto": (True, [False, True]),
    "modelo/parametros_pasos": (True, [False, True]),
    "general/animar_vistas": (True, [False, True]),
    "general/tamano_viewcube": ("automatico", ["automatico", "grande", "normal", "pequeno", "diminuto"]),
    "general/espacio_repite": (False, [False, True]),
    "general/info_herramientas": (True, [False, True]),
    "general/avisar_versiones": (True, [False, True]),
    "navegador/no_desplegar_al_seleccionar": (False, [False, True]),
    "general/autoguardado_min": (1, list(range(1, 61))),
    "interfaz/modo": ("simple", ["simple", "experto"]),
    "inicio/vista": ("cuadricula", ["cuadricula", "lista"]),
    "inicio/orden": ("apertura", ["apertura", "modificacion", "nombre", "tipo", "tamano"]),
    "inicio/orden_desc": (True, [True, False]),
    "interfaz/fuente": ("Segoe UI", []),
    "interfaz/tamano_pct": (100, list(range(80, 151, 5))),
    "interfaz/perfil": ("personalizado", ["personalizado", "normal", "lectura_comoda"]),
    **{k: ("", []) for k in temas.COLORES_VENTANAS},
    **{k: (v, [] if v == "" else [0, *range(70, 151, 5)]) for k, v in temas.LETRAS_EXTRA.items()},
    **{k: (v, []) for k, v in temas.COLORES_VISOR.items()},
    "boceto/fuente_cotas": ("", []),
    "boceto/tamano_cotas_pct": (0, [0, *range(70, 201, 5)]),
    "boceto/grosor_lineas_pct": (100, list(range(50, 301, 5))),
    "boceto/grosor_cotas_pct": (100, list(range(50, 301, 5))),
    "vista/barra_abierta": (True, [False, True]),
    "vista/barra_explorar_abierta": (True, [False, True]),
    "boceto/barra_abierta": (True, [False, True]),
    "boceto/barra_tamano": ("mediana", ["chica", "mediana", "grande"]),
    "boceto/inferencias": (True, [False, True]),
    "boceto/restricciones_auto": (True, [False, True]),
    "boceto/sensibilidad_px": (8, list(range(3, 21))),
    "boceto/guias_inferencia": (True, [False, True]),
    "boceto/indicadores_inferencia": (True, [False, True]),
    "boceto/etiquetas_inferencia": (True, [False, True]),
    "boceto/inf_medio": (True, [False, True]),
    "boceto/inf_interseccion": (True, [False, True]),
    "boceto/inf_tangente": (True, [False, True]),
    "boceto/inf_perpendicular": (True, [False, True]),
    "boceto/inf_curva": (True, [False, True]),
    "boceto/inf_alineacion": (True, [False, True]),
    "boceto/inf_horizontal_vertical": (True, [False, True]),
    "boceto/inf_paralela": (True, [False, True]),
    "boceto/inf_igual": (True, [False, True]),
    "material/aspecto": ("acero", ["acero", "paleta"]),
    "graficos/preset": ("personalizar", ["rendimiento", "equilibrado", "calidad", "personalizar"]),
    "graficos/detalle": ("automatico", ["automatico", "bajo", "medio", "alto"]),
    "graficos/dinamico": (True, [False, True]),
    "graficos/fps_minimo": (30, [15, 20, 30, 45, 60]),
    "graficos/limite_fps": (0, [0, 60, 30, 15]),
    "graficos/luces": ("una", ["una", "tres"]),
    "graficos/tamano_planos": ("normal", ["chico", "normal", "grande"]),
    "graficos/indicador_giro": (True, [False, True]),
    "graficos/sin_placa": (False, [False, True]),       # Windows, al volver a abrir (ui/sin_placa.py)
    "unidades/precision": (3, list(range(6))),
    "unidades/precision_angular": (1, list(range(4))),
    "unidades/ocultar_ceros": (True, [False, True]),
    "vista/efecto_cupula": (True, [False, True]),
    "vista/efecto_suelo": (False, [False, True]),
    "vista/efecto_sombra_suelo": (False, [False, True]),
    "vista/efecto_reflejo": (False, [False, True]),
    "vista/efecto_aa": (True, [False, True]),
    "timeline/color_componente": (False, [False, True]),
    "impresion/holgura_mm": (0.2, []),      # P-156: mm por lado, de 0 a 1 (la usa print_clearance="general")
    "impresion/pared_min_mm": (0.8, []),    # P-262b: mm, de 0 a 1 (la usa create_organic_voronoi)
    # P-149: color, tamaño y opacidad de asas y superposiciones (la tabla y los valores de fábrica viven en ui/estilo_asas.py)
    **{k: (v, _opciones_asas(k)) for k, v in estilo_asas.DEFECTOS.items()},
    # Colores del boceto y el lienzo (la tabla y los valores de fábrica viven en ui/colores_boceto.py)
    **{k: (v, []) for k, v in colores_boceto.DEFECTOS.items()},
}
_FUENTES = {"interfaz/fuente", "boceto/fuente_cotas"} | {k for k, v in temas.LETRAS_EXTRA.items() if v == ""}
_COLORES = {*temas.COLORES_VENTANAS, *temas.COLORES_VISOR} | {
    k for k in estilo_asas.DEFECTOS if k.endswith("_color")} | set(colores_boceto.DEFECTOS)
_HEX = re.compile(r"#[0-9a-fA-F]{6}")
_PERFILES = temas.PERFILES
_EFECTOS_BASE = {"vista/efecto_suelo": False,
                 "vista/efecto_sombra_suelo": False, "vista/efecto_reflejo": False}
_PRESETS = {
    "rendimiento": {**_EFECTOS_BASE, "vista/efecto_aa": False, "graficos/detalle": "bajo", "graficos/dinamico": True},
    "equilibrado": {**_EFECTOS_BASE, "vista/efecto_aa": True, "graficos/detalle": "automatico", "graficos/dinamico": True},
    "calidad": {**_EFECTOS_BASE, "vista/efecto_suelo": True, "vista/efecto_sombra_suelo": True,
                "vista/efecto_aa": True, "graficos/detalle": "alto", "graficos/dinamico": False},
}


def _ajustes():
    """Los ajustes de la aplicación. Las pruebas los redirigen a un .ini con OMNICAD_AJUSTES_INI; un agente no puede
    elegir el archivo (escribiría un .ini ajeno)."""
    from PySide6.QtCore import QSettings
    ruta = os.environ.get("OMNICAD_AJUSTES_INI")
    return QSettings(ruta, QSettings.IniFormat) if ruta else QSettings(NOMBRE_APP, NOMBRE_APP)


def _exigir_clave(clave):
    if clave not in _OPCIONES:
        raise error("INVALID_ARGUMENTS", f"La preferencia «{clave}» no está autorizada: no se permiten permisos "
                    "de agentes, temas, rutas ni claves fuera de la lista blanca.")


def _valor(ajustes, clave):
    defecto = _OPCIONES[clave][0]
    valor = ajustes.value(clave, defecto)
    if isinstance(defecto, bool):
        return valor if isinstance(valor, bool) else str(valor).lower() in ("true", "1")
    if isinstance(defecto, (int, float)):
        try:
            return type(defecto)(valor)
        except (TypeError, ValueError):
            return defecto
    return str(valor)


def _validar(key, value):
    """Tipo y valor de una preferencia; las de fuente y color tienen su propio mensaje en español."""
    defecto, opciones = _OPCIONES[key]
    if key in _FUENTES:
        if not isinstance(value, str):
            raise error("INVALID_ARGUMENTS", f"«{key}» espera el nombre de una fuente (texto), no {value!r}.")
        nombre = value.strip()
        if any(c in nombre for c in '"\\;') or any(ord(c) < 32 for c in nombre):
            raise error("INVALID_ARGUMENTS", "El nombre de la fuente no puede tener comillas, punto y coma ni saltos "
                        "de línea.")
        if not nombre and key == "interfaz/fuente":
            raise error("INVALID_ARGUMENTS", "La fuente de la interfaz no puede quedar vacía: poné una fuente "
                        "instalada, por ejemplo «Segoe UI».")
        return nombre
    if key in _COLORES:
        de_fabrica = "grilla automática" if key == temas.GRILLA_VISOR else "color del tema"
        if not isinstance(value, str):
            raise error("INVALID_ARGUMENTS", f"«{key}» espera un color «#rrggbb» o vacío ({de_fabrica}), no {value!r}.")
        color = value.strip()
        if color and not _HEX.fullmatch(color):
            raise error("INVALID_ARGUMENTS", f"«{color}» no es un color #rrggbb: usá «#rrggbb» o vacío para "
                         f"volver a: {de_fabrica}.")
        return color.lower()
    if isinstance(defecto, float):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            raise error("INVALID_ARGUMENTS", f"«{key}» espera mm por lado entre 0 y 1 (por ejemplo 0.2), no {value!r}.")
        return round(float(value), 3)
    # La app permite teclear también los porcentajes entre dos marcas del deslizador.
    if key.endswith("_pct") and type(value) is int and opciones and min(n for n in opciones if n > 0) <= value <= max(opciones):
        return value
    if type(value) is not type(defecto) or value not in opciones:
        raise error("INVALID_ARGUMENTS", f"Valor inválido para «{key}»: opciones válidas {opciones}.")
    return value


@herramienta("get_preferences", "documento", "Consulta las preferencias autorizadas, sus valores por defecto y opciones válidas.")
def get_preferences(sesion, keys: list[str] | None = None):
    """
    keys: claves a consultar; omitido devuelve toda la lista blanca de preferencias. Las de fuente devuelven una lista de opciones vacía: aceptan el nombre de cualquier fuente instalada (en «boceto/fuente_cotas», vacío = la de la interfaz). Las de color aceptan «#rrggbb» o vacío (de fábrica).
    """
    claves = list(_OPCIONES) if keys is None else keys
    for clave in claves:
        _exigir_clave(clave)
    ajustes = _ajustes()
    return {"preferences": [{"key": k, "value": _valor(ajustes, k), "default": _OPCIONES[k][0],
                             "options": list(_OPCIONES[k][1])} for k in claves]}


@herramienta("get_print_clearance", "documento", "La holgura de impresión 3D de Preferencias (impresion/holgura_mm), "
             "en mm por lado, y la de fábrica. Solo lee; la puede usar un plugin.")
def get_print_clearance(sesion):
    return {"clearance_mm": holgura_general(), "default_mm": _OPCIONES["impresion/holgura_mm"][0]}


@herramienta("reset_overlay_style", "documento", "Devuelve al color, tamaño y opacidad de fábrica todas las asas y "
             "superposiciones del visor (Preferencias › Asas y superposiciones). No modifica el documento ni entra en "
             "deshacer.", modifica=True, transaccion=False)
def reset_overlay_style(sesion):
    ajustes = _ajustes()
    for clave in estilo_asas.CLAVES:
        ajustes.remove(clave)
    ajustes.sync()
    if ajustes.status() != ajustes.Status.NoError:
        raise error("FILE_ERROR", "No se pudieron guardar las preferencias.")
    return {"reset": list(estilo_asas.CLAVES)}


@herramienta("set_preference", "documento", "Valida y guarda una preferencia autorizada. No modifica el documento "
             "ni entra en deshacer; los ajustes se usan cuando la aplicación los relee.", modifica=True, transaccion=False)
def set_preference(sesion, key: str, value: str | int | float | bool):
    """
    key: clave autorizada devuelta por get_preferences; permisos, motor, temas y rutas están prohibidos. Para «Tamaño de planos» usá graficos/tamano_planos con chico, normal o grande. «interfaz/modo» (simple o experto) es el modo de la interfaz: en simple la cinta muestra menos botones grandes y el resto queda en el menú de cada grupo.
    value: valor del tipo y de las opciones indicados por get_preferences. Las fuentes son texto libre («Segoe UI»; en «boceto/fuente_cotas» vacío = la de la interfaz) y los colores «#rrggbb» o vacío. En «interfaz/fondo_visor», vacío sigue al tema; en «interfaz/grilla_visor», vacío ajusta el contraste automáticamente.
    """
    _exigir_clave(key)
    value = _validar(key, value)
    ajustes = _ajustes()
    cambios = {key: value}
    perfil_actual = _valor(ajustes, "interfaz/perfil")
    if key == "interfaz/perfil" and value in _PERFILES:
        cambios.update(_PERFILES[value])
    elif key in _PERFILES.get(perfil_actual, {}) and value != _PERFILES[perfil_actual][key]:
        cambios["interfaz/perfil"] = "personalizado"
    if key == "graficos/preset" and value in _PRESETS:
        cambios.update(_PRESETS[value])
    elif key != "graficos/preset":
        preset = _valor(ajustes, "graficos/preset")
        if preset in _PRESETS and key in _PRESETS[preset] and value != _PRESETS[preset][key]:
            cambios["graficos/preset"] = "personalizar"
    for clave, valor in cambios.items():
        ajustes.setValue(clave, valor)
    ajustes.sync()
    if ajustes.status() != ajustes.Status.NoError:
        raise error("FILE_ERROR", "No se pudieron guardar las preferencias.")
    if key in temas.COLORES_VISOR:
        temas.configurar_lienzo({k: _valor(ajustes, k) for k in temas.COLORES_VISOR})
    if key == "modelo/parametros_pasos":
        from ..timeline.documento import Documento
        Documento.parametros_de_pasos = value
    return {"key": key, "value": _valor(ajustes, key), "updated": cambios}


def holgura_general():
    """P-156: la holgura de impresión 3D de Preferencias, en mm por lado (`print_clearance="general"`)."""
    return _valor(_ajustes(), "impresion/holgura_mm")


def pared_minima():
    """P-262b: la pared más fina imprimible de Preferencias, en mm (`min_thickness` de create_organic_voronoi)."""
    return _valor(_ajustes(), "impresion/pared_min_mm")
