# -*- coding: utf-8 -*-
"""Espacio de trabajo exportable (P-397), sin Qt: tema, apariencia, cinta, herramientas ocultas y atajos de una persona en
UN archivo .json que otra PC o un agente puede importar. Lo usan `export_workspace` / `import_workspace` y los botones de
Preferencias › General.

Un archivo ajeno es entrada no confiable: tope de tamaño, solo claves de la lista blanca de preferencias y cada valor
pasa por el mismo lector que su página de Preferencias. Lo que no sirve se ignora con un aviso, nunca se aplica a medias.
"""
import json
import re

from ..ui import colores_boceto, estilo_asas, temas
from . import atajos as at
from . import cinta_personal as cp
from .errores import ErrorAPI, error
from .herramientas_preferencias import _OPCIONES, _valor, _validar

VERSION = 1
TOPE_BYTES = 262144
CLAVE_TEMA = "general/tema"
CINTA, CATALOGO, ATAJOS = "cinta/personal", "cinta/catalogo", "atajos/teclas"
ICONOS = "cinta/iconos"
# Apariencia: la tipografía, los colores y las asas. Lo demás (gráficos, unidades, asistente) es de cada PC.
PREFERENCIAS = tuple(k for k in _OPCIONES if k.startswith(("interfaz/", "boceto/fuente_cotas", "boceto/tamano_cotas",
                                                              "boceto/grosor_"))
                     or k in estilo_asas.DEFECTOS or k in colores_boceto.DEFECTOS)
VISTA = ("general/tamano_viewcube", "graficos/luces", "vista/efecto_suelo", "vista/efecto_sombra_suelo",
         "vista/efecto_reflejo", "material/aspecto")
APARIENCIA = tuple(k for k in PREFERENCIAS if k != "interfaz/modo") + VISTA


def exportar_apariencia(valores, nombre=""):
    """Subconjunto visual del espacio. Lee la vista previa sin confirmar el resto del diálogo."""
    tema = valores[CLAVE_TEMA]
    datos = {"omnicad_espacio": VERSION, "nombre": nombre, "tema": tema,
             "preferencias": {k: _validar(k, valores[k]) for k in APARIENCIA}}
    if tema.startswith(temas.PREFIJO_USUARIO):
        propio = temas.resolver(tema)[0]
        datos["tema_propio"] = {k: propio[k] for k in ("nombre", "base", "colores")}
    return datos


def leer_apariencia(datos):
    """Importa solo lo visual. Acepta también las plantillas antiguas y los espacios completos.
    Un tema ajeno se reproduce sobre su base, sin sobrescribir archivos locales con el mismo nombre."""
    if not isinstance(datos, dict):
        raise error("INVALID_ARGUMENTS", "Elegí un archivo de apariencia.")
    if "omnicad_espacio" not in datos and isinstance(datos.get("colores"), dict):
        datos = {"omnicad_espacio": VERSION, "tema": "usuario:importado", "tema_propio": datos,
                 "preferencias": datos.get("preferencias", {})}
    prefs = datos.get("preferencias", {})
    if not isinstance(prefs, dict) or not isinstance(datos.get("tema"), str):
        raise error("INVALID_ARGUMENTS", "El archivo no contiene una apariencia.")
    elegido = datos["tema"]
    propio = datos.get("tema_propio")
    if propio is not None and (not isinstance(propio, dict) or not isinstance(propio.get("base", ""), str)
                               or not isinstance(propio.get("colores"), dict)):
        raise error("INVALID_ARGUMENTS", "El tema del archivo no es válido.")
    solo = {"omnicad_espacio": datos.get("omnicad_espacio"), "tema": elegido, "tema_propio": propio,
            "preferencias": {k: v for k, v in prefs.items() if k in APARIENCIA}}
    cambios, avisos, tema = leer(solo, permitidas=APARIENCIA)
    if avisos:
        raise error("INVALID_ARGUMENTS", "El archivo tiene ajustes inválidos.", *avisos)
    if tema:
        local = temas.temas_usuario()[0].get(elegido)
        if local and local["colores"] == tema["colores"] and local["base"] == tema["base"]:
            cambios[CLAVE_TEMA] = elegido
        else:
            cambios[CLAVE_TEMA] = base = tema["base"]
            for k, token in {**temas.COLORES_VENTANAS, temas.FONDO_VISOR: "visor_arriba",
                             temas.GRILLA_VISOR: "rejilla"}.items():
                color = temas.normalizar_color(tema["colores"].get(token))
                if color and not cambios.get(k) and color != temas.INCLUIDOS[base]["colores"][token]:
                    cambios[k] = color
    return cambios


def exportar(ajustes, nombre=""):
    """El espacio de trabajo vigente en `ajustes` (QSettings) como dict JSON."""
    texto = lambda clave: str(ajustes.value(clave, "{}", type=str) or "{}")      # noqa: E731
    tema = str(ajustes.value(CLAVE_TEMA, temas.DEFECTO, type=str) or temas.DEFECTO)
    datos = {"omnicad_espacio": VERSION, "nombre": str(nombre).strip()[:80], "tema": tema,
             "preferencias": {k: _valor(ajustes, k) for k in PREFERENCIAS},
             "cinta": cp.leer(texto(CINTA)), "catalogo": cp.leer_catalogo(texto(CATALOGO)), "atajos": at.leer(texto(ATAJOS)),
             "iconos": str(ajustes.value(ICONOS, "", type=str) or "")}
    if tema.startswith(temas.PREFIJO_USUARIO):          # un tema propio es un archivo de esta PC: viaja adentro
        propio = temas.temas_usuario()[0].get(tema)
        if propio:
            datos["tema_propio"] = {"nombre": propio["nombre"], "base": propio["base"], "colores": propio["colores"]}
    return datos


def _leer_bloque(datos, clave, lector, avisos, nombre):
    """El bloque `clave` de `datos` pasado por `lector` (texto JSON → dict) y cuántas entradas no sirvieron."""
    bruto = datos.get(clave)
    if bruto is None:
        return None
    if not isinstance(bruto, dict):
        avisos.append(f"«{clave}» no es un objeto: se ignora ({nombre}).")
        return None
    limpio = lector(json.dumps(bruto))
    if len(limpio) < len(bruto):
        avisos.append(f"{len(bruto) - len(limpio)} entradas de {nombre} ya no existen o no valen: se ignoran.")
    return limpio


def leer(datos, *, permitidas=PREFERENCIAS):
    """Valida `datos` (el JSON ya cargado) → (cambios, avisos, tema_propio).

    `cambios` es {clave de preferencia: valor a guardar}; no escribe nada. Lanza INVALID_ARGUMENTS si no es un espacio
    de trabajo de OmniCAD."""
    if not isinstance(datos, dict) or type(datos.get("omnicad_espacio")) is not int:
        raise error("INVALID_ARGUMENTS", "El archivo no es un espacio de trabajo de OmniCAD.",
                    "Se genera con export_workspace o con Preferencias › General › Exportar espacio de trabajo.")
    if datos["omnicad_espacio"] > VERSION:
        raise error("INVALID_ARGUMENTS", f"El archivo es de una versión más nueva ({datos['omnicad_espacio']}) que "
                    f"esta OmniCAD ({VERSION}).", "Actualizá OmniCAD o volvé a exportarlo desde esa versión.")
    cambios, avisos, propio = {}, [], None
    preferencias = datos.get("preferencias", {})
    if not isinstance(preferencias, dict):
        avisos.append("«preferencias» no es un objeto: se ignora.")
        preferencias = {}
    for clave, valor in preferencias.items():
        if clave not in permitidas:
            avisos.append(f"La preferencia «{clave}» no forma parte de un espacio de trabajo: se ignora.")
            continue
        try:
            cambios[clave] = _validar(clave, valor)
        except ErrorAPI as exc:
            avisos.append(f"«{clave}»: {exc.mensaje} Se deja la actual.")
    tema = datos.get("tema")
    if tema is not None:
        tema, propio = _leer_tema(tema, datos.get("tema_propio"), avisos)
        if tema:
            cambios[CLAVE_TEMA] = tema
    iconos = datos.get("iconos")
    if iconos is not None:
        from .. import sdk          # perezoso: sdk importa la API
        if isinstance(iconos, str) and (iconos == "" or iconos in sdk.ICONOS):
            cambios[ICONOS] = iconos
        else:
            avisos.append("El paquete de íconos del archivo no existe en esta PC (¿falta su plugin?): se deja el actual.")
    cinta = _leer_bloque(datos, "cinta", cp.leer, avisos, "la cinta")
    if cinta is not None:
        cambios[CINTA] = cp.a_texto(cinta)
    catalogo = _leer_bloque(datos, "catalogo", cp.leer_catalogo, avisos, "el catálogo de herramientas")
    if catalogo is not None:
        cambios[CATALOGO] = cp.a_texto(catalogo)
    atajos = _leer_bloque(datos, "atajos", at.leer, avisos, "los atajos")
    if atajos is not None:
        if at.choques(at.efectivos(atajos)):
            avisos.append("Los atajos del archivo repiten una combinación: se dejan los actuales.")
        else:
            cambios[ATAJOS] = json.dumps(atajos, sort_keys=True)
    return cambios, avisos, propio


def _leer_tema(tema, propio, avisos):
    """(clave del tema a usar o None, tema propio a guardar o None)."""
    if not isinstance(tema, str):
        avisos.append("«tema» no es un texto: se deja el actual.")
        return None, None
    if tema.startswith(temas.PREFIJO_USUARIO):
        if propio is None:
            if tema in temas.temas_usuario()[0]:
                return tema, None
            avisos.append(f"El tema «{tema}» no está en esta PC y el archivo no lo trae: se deja el actual.")
            return None, None
        if not isinstance(propio, dict) or not isinstance(propio.get("base", ""), str):
            avisos.append("El tema propio no es válido: se deja el actual.")
            return None, None
        slug = re.sub(r"[^a-z0-9_]+", "_", str(propio.get("nombre", "")).lower()).strip("_")[:40] or "espacio"
        clave = f"{temas.PREFIJO_USUARIO}espacio_{slug}"
        try:
            valido, extra = temas.tema_desde_dict(propio, clave, slug)
        except temas.ErrorTema as exc:
            avisos.append(f"El tema propio del archivo no sirve ({exc}): se deja el actual.")
            return None, None
        avisos += [f"Tema propio: {a}" for a in extra]
        return clave, {"clave": clave, "nombre": valido["nombre"], "base": propio.get("base", temas.DEFECTO),
                       "colores": propio.get("colores", {})}
    if not temas.existe(tema):
        avisos.append(f"El tema «{tema}» no existe en esta PC (¿falta su plugin?): se deja el actual.")
        return None, None
    return tema, None


def aplicar(ajustes, cambios, propio=None):
    """Guarda `cambios` (de `leer`) en `ajustes` y, si trae un tema propio, su archivo en la carpeta de temas."""
    if propio is not None:
        carpeta = temas.carpeta_temas(crear=True)
        archivo = carpeta / (propio["clave"].removeprefix(temas.PREFIJO_USUARIO) + ".json")
        archivo.write_text(json.dumps({"nombre": propio["nombre"], "base": propio["base"], "colores": propio["colores"]},
                                      ensure_ascii=False, indent=2), encoding="utf-8")
    for clave, valor in cambios.items():
        ajustes.setValue(clave, valor)
    ajustes.sync()
    if ajustes.status() != ajustes.Status.NoError:
        raise error("FILE_ERROR", "No se pudieron guardar las preferencias.")
    if any(k in temas.COLORES_VISOR for k in cambios):
        temas.configurar_lienzo({k: _valor(ajustes, k) for k in temas.COLORES_VISOR})


def cargar_archivo(ruta):
    """El JSON de un archivo de espacio de trabajo, con tope de tamaño."""
    if not ruta.is_file():
        raise error("FILE_NOT_FOUND", f"No existe el archivo: {ruta}")
    if ruta.stat().st_size > TOPE_BYTES:
        raise error("INVALID_ARGUMENTS", f"El archivo supera el tope de {TOPE_BYTES} bytes.")
    try:
        return json.loads(ruta.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError) as exc:
        raise error("INVALID_ARGUMENTS", f"No se pudo leer el archivo como JSON ({exc}).") from None
