"""Formatos de archivo de plugins (SDK 1.9, P-402): se suman a Archivo › Abrir, Insertar y Exportar, y a MCP y CLI.

Un plugin los declara con `Plugin.formato` (guía: docs/plugins/README.md › «Formatos de archivo»). Sin Qt. El archivo
que se lee es de OTRO: tope de tamaño antes de leerlo y revisión de lo que devuelve el plugin. Lo que entra al
documento es una malla o un B-rep nativo: el diseño se abre después aunque falte el plugin."""
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

REGISTRADOS = {}   # «.ext» → Formato de los plugins que cargaron
_EXTENSION = re.compile(r"\.[a-z0-9]{1,12}\Z")
_CLAVE = re.compile(r"[a-z][a-z0-9_]{0,23}\Z")
SEVERIDADES = ("error", "aviso", "info")      # de la más grave a la más leve: el informe las ordena así
TOPES = {"cuerpos": 2000, "informe": 500, "mensaje": 300, "nombre": 80, "grupo": 8, "segmento": 60, "opciones": 6}


class ErrorFormato(ValueError):
    """El plugin no pudo leer o escribir el archivo: el mensaje dice cuál y por qué."""


@dataclass(frozen=True)
class Formato:
    plugin: str
    extension: str
    etiqueta: str
    importar: Callable | None
    exportar: Callable | None
    opciones: dict = field(default_factory=dict)    # P-511: lo que pide la ventana al exportar (`_validar_opciones`)


@dataclass(frozen=True)
class Importado:
    """P-511: lo que leyó un plugin que devuelve cuerpos con nombre, color y grupos, y el informe de la lectura.
    `partes`: lista de (forma, «solido»|«superficie», nombre|None, (r, g, b)|None, ["Grupo", "Subgrupo"])."""
    partes: list
    informe: list


@dataclass(frozen=True)
class CuerpoExportado:
    """Un cuerpo como lo recibe la función que exporta. `forma` es el B-rep de OpenCascade, o None si es de malla."""
    nombre: str
    color: tuple          # (r, g, b) de 0 a 1, como en el visor
    forma: object
    _triangular: Callable

    def triangulos(self, deflexion=0.02):
        """(vértices n×3 en mm, índices m×3). `deflexion`: desvío máximo respecto del sólido (mm)."""
        return self._triangular(deflexion)


def declarar(extension, etiqueta, importar, exportar, opciones=None):
    """Valida los datos de `Plugin.formato`; devuelve (extensión, etiqueta, importar, exportar, opciones)."""
    from .io_archivos import abrir_externo, exportar as nativo, proyecto
    if not isinstance(extension, str) or not _EXTENSION.fullmatch(extension):
        raise ValueError(f"Formato: la extensión es como «.off», en minúscula y sin espacios; llegó {extension!r}")
    propias = {*abrir_externo.FORMATOS, *proyecto.EXTENSIONES, *(f".{f}" for f in nativo.FORMATOS),
               ".stp", ".igs", ".brp", ".dxf", ".svg"}
    if extension in propias:
        raise ValueError(f"Formato {extension}: OmniCAD ya lo usa")
    # Los paréntesis y el «;» romperían el filtro de los diálogos de archivo.
    if not isinstance(etiqueta, str) or not etiqueta.strip() or any(c in etiqueta for c in "();\n"):
        raise ValueError(f"Formato {extension}: el nombre es un texto sin paréntesis, «;» ni saltos de línea")
    if importar is None and exportar is None or any(f is not None and not callable(f) for f in (importar, exportar)):
        raise ValueError(f"Formato {extension}: pasá importar=función, exportar=función o las dos")
    return extension, etiqueta.strip(), importar, exportar, _validar_opciones(extension, exportar, opciones)


def _validar_opciones(extension, exportar, opciones):
    """P-511: `opciones_exportar` = {clave: {"etiqueta", "tipo", "defecto", …}}; tipos: casilla, entero (minimo y maximo),
    numero (minimo y maximo), texto y opciones ("opciones": {clave: texto}). Devuelve una copia ya revisada."""
    if opciones is None:
        return {}
    donde = f"Formato {extension}, opciones_exportar"
    if exportar is None or not isinstance(opciones, dict) or not 0 < len(opciones) <= TOPES["opciones"]:
        raise ValueError(f"{donde}: va con exportar y es un diccionario de 1 a {TOPES['opciones']} opciones")
    for clave, o in opciones.items():
        d = f"{donde}, «{clave}»"
        if not isinstance(clave, str) or not _CLAVE.fullmatch(clave) or not isinstance(o, dict):
            raise ValueError(f"{d}: la clave es como «unidades» y su valor un diccionario")
        if set(o) - {"etiqueta", "tipo", "defecto", "minimo", "maximo", "opciones"}:
            raise ValueError(f"{d}: admite etiqueta, tipo, defecto, minimo, maximo y opciones")
        if not isinstance(o.get("etiqueta"), str) or not o["etiqueta"].strip() or len(o["etiqueta"]) > 40:
            raise ValueError(f"{d}: «etiqueta» es un texto de 1 a 40 letras")
        tipo, defecto = o.get("tipo"), o.get("defecto")
        if tipo == "casilla":
            valido = type(defecto) is bool
        elif tipo in ("entero", "numero"):
            minimo, maximo = o.get("minimo", -1e6), o.get("maximo", 1e6)
            clase = int if tipo == "entero" else (int, float)
            valido = (all(isinstance(x, clase) and not isinstance(x, bool) for x in (defecto, minimo, maximo))
                      and minimo <= defecto <= maximo)
        elif tipo == "texto":
            valido = isinstance(defecto, str) and len(defecto) <= 200
        elif tipo == "opciones":
            lista = o.get("opciones")
            valido = (isinstance(lista, dict) and lista and defecto in lista
                      and all(isinstance(k, str) and isinstance(t, str) and t.strip() for k, t in lista.items()))
        else:
            raise ValueError(f"{d}: tipo {tipo!r} desconocido (casilla, entero, numero, texto u opciones)")
        if not valido:
            raise ValueError(f"{d}: el defecto no coincide con el tipo «{tipo}» o está fuera de minimo y maximo")
    return {k: dict(o) for k, o in opciones.items()}


def completar_opciones(formato, dadas):
    """Las opciones de exportar con sus valores por defecto y lo que se dio, revisado contra lo que el plugin declaró."""
    dadas = dict(dadas or {})
    if desconocidas := sorted(set(dadas) - set(formato.opciones)):
        raise ErrorFormato(f"El formato {formato.extension} no tiene la opción {desconocidas[0]!r}. Tiene: "
                           f"{', '.join(formato.opciones) or 'ninguna'}.")
    completas = {}
    for clave, o in formato.opciones.items():
        valor = dadas.get(clave, o["defecto"])
        tipo = o["tipo"]
        if tipo == "casilla":
            ok = type(valor) is bool
        elif tipo in ("entero", "numero"):
            clase = int if tipo == "entero" else (int, float)
            ok = (isinstance(valor, clase) and not isinstance(valor, bool)
                  and o.get("minimo", -1e6) <= valor <= o.get("maximo", 1e6))
        elif tipo == "texto":
            ok = isinstance(valor, str) and len(valor) <= 200
        else:
            ok = valor in o["opciones"]
        if not ok:
            raise ErrorFormato(f"Opción «{o['etiqueta']}» ({clave}): {valor!r} no sirve; es {_descripcion(o)}.")
        completas[clave] = valor
    return completas


def _descripcion(o):
    tipo = o["tipo"]
    if tipo == "casilla":
        return "true o false"
    if tipo in ("entero", "numero"):
        return f"un {'entero' if tipo == 'entero' else 'número'} de {o.get('minimo', -1e6):g} a {o.get('maximo', 1e6):g}"
    return "un texto de hasta 200 letras" if tipo == "texto" else f"una de: {', '.join(o['opciones'])}"


def preparar(plugin, nombre):
    """{extensión: Formato} del plugin, sin publicarlos todavía; falla si otro plugin ya tiene la extensión."""
    resultado = {}
    for extension, etiqueta, importar, exportar, opciones in plugin._formatos.values():
        if extension in REGISTRADOS:
            raise ValueError(f"Formato {extension}: ya lo agrega el plugin {REGISTRADOS[extension].plugin}")
        resultado[extension] = Formato(nombre, extension, etiqueta, importar, exportar, opciones)
    return resultado


def de(ruta, funcion):
    """El Formato de plugin de esa ruta que sepa `funcion` («importar» o «exportar»); None si no hay."""
    formato = REGISTRADOS.get(Path(ruta).suffix.lower())
    return formato if formato and getattr(formato, funcion) else None


def etiquetas(funcion):
    """{extensión: nombre} de los formatos de plugin que saben `funcion` («importar» o «exportar»)."""
    return {ext: f.etiqueta for ext, f in REGISTRADOS.items() if getattr(f, funcion)}


def leer(formato, ruta):
    """Lo que el plugin leyó de `ruta`, ya revisado: una `Malla`, una lista de (forma, «solido»|«superficie») o, si el
    plugin devolvió cuerpos con nombre, color y grupos (P-511), un `Importado` con su informe."""
    from .io_archivos.proyecto import TOPE_MIEMBRO_ZIP
    ruta = Path(ruta)
    culpa = f"El plugin «{formato.plugin}» no pudo leer {ruta.name}"
    try:
        with ruta.open("rb") as archivo:
            datos = archivo.read(TOPE_MIEMBRO_ZIP + 1)
    except OSError as e:
        raise ErrorFormato(f"No se pudo leer {ruta.name}: {e}") from None
    if len(datos) > TOPE_MIEMBRO_ZIP:
        raise ErrorFormato(f"{ruta.name} pasa el tope de {TOPE_MIEMBRO_ZIP // 1024 ** 2} MB.")
    try:
        leido = formato.importar(datos)
        if isinstance(leido, dict):
            return _importado(leido)
        return _malla(*leido) if isinstance(leido, tuple) else _formas(leido)
    except Exception as e:  # noqa: BLE001 — código de terceros leyendo un archivo ajeno
        raise ErrorFormato(f"{culpa}: {str(e) or type(e).__name__}") from e


def _malla(vertices, triangulos):
    from .nucleo.malla import Malla
    v, t = np.asarray(vertices, float), np.asarray(triangulos)
    if v.ndim != 2 or v.shape[1] != 3 or not np.isfinite(v).all():
        raise ValueError("los vértices tienen que ser filas de 3 números finitos")
    if (t.ndim != 2 or t.shape[1] != 3 or not len(t) or not np.issubdtype(t.dtype, np.integer)
            or t.min() < 0 or t.max() >= len(v)):
        raise ValueError("los triángulos tienen que ser filas de 3 índices de vértices existentes (al menos una)")
    return Malla(v, t)


def _formas(leido):
    from .nucleo import consultas
    from .nucleo import geometria as geo
    formas = leido if isinstance(leido, list) else [leido]
    partes = []
    for forma in formas:
        if not consultas.es_forma(forma):
            raise ValueError("devolvió algo que no es (vértices, triángulos) ni formas de OpenCascade")
        for hijo in consultas.hijos_compuesto(forma):     # como al abrir un BREP: una cara suelta no se pierde
            solidos = geo.solidos(hijo)
            partes += [(s, "solido") for s in solidos] or ([(hijo, "superficie")] if geo.caras(hijo) else [])
    if not partes or not all(geo.es_valida(f) for f, _ in partes):
        raise ValueError("devolvió una geometría sin sólidos ni caras, o inválida")
    return partes


def _nombre(valor, donde, tope):
    if valor is None:
        return None
    if not isinstance(valor, str) or not valor.strip() or len(valor.strip()) > tope or "\n" in valor:
        raise ValueError(f"{donde}: el nombre es un texto de 1 a {tope} letras, en un renglón")
    return valor.strip()


def _color(valor, donde):
    if valor is None:
        return None
    if (not isinstance(valor, (tuple, list)) or len(valor) != 3
            or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= 1 for x in valor)):
        raise ValueError(f"{donde}: el color es (r, g, b) con tres números de 0 a 1")
    return tuple(float(x) for x in valor)


def _grupo(valor, donde):
    if valor is None:
        return []
    segmentos = [s.strip() for s in valor.split("/") if s.strip()] if isinstance(valor, str) else None
    if segmentos is None or len(segmentos) > TOPES["grupo"] or any(len(s) > TOPES["segmento"] for s in segmentos):
        raise ValueError(f"{donde}: el grupo es un texto como «Carcasa/Tapas» (hasta {TOPES['grupo']} niveles de "
                         f"{TOPES['segmento']} letras)")
    return segmentos


def normalizar_informe(lista):
    """P-511: el informe de importación revisado: lista de {"severidad": error|aviso|info, "mensaje", "grupo"}.
    Pasa de 500 renglones se corta y lo dice en el último."""
    if not isinstance(lista, list):
        raise ValueError('"informe" es una lista de {"severidad": "aviso", "mensaje": "…", "grupo": "…"}')
    salida = []
    for k, e in enumerate(lista, 1):
        if not isinstance(e, dict) or set(e) - {"severidad", "mensaje", "grupo"} or e.get("severidad") not in SEVERIDADES:
            raise ValueError(f'el renglón {k} del informe es {{"severidad": {"|".join(SEVERIDADES)}, "mensaje": "…", '
                             '"grupo": "…" (opcional)}')
        mensaje = e.get("mensaje")
        if not isinstance(mensaje, str) or not mensaje.strip():
            raise ValueError(f"el renglón {k} del informe no tiene mensaje")
        grupo = _nombre(e.get("grupo"), f"renglón {k} del informe", TOPES["segmento"])
        salida.append({"severidad": e["severidad"], "mensaje": " ".join(mensaje.split())[:TOPES["mensaje"]],
                       "grupo": grupo or ""})
    if len(salida) > TOPES["informe"]:
        de = len(salida)
        salida = salida[:TOPES["informe"] - 1] + [{"severidad": "aviso", "grupo": "",
                                                    "mensaje": f"El informe tenía {de} renglones: se muestran "
                                                               f"{TOPES['informe'] - 1}."}]
    return salida


def leer_informe(guardado):
    """El informe guardado en un paso, a prueba de archivos ajenos: un `.omnicad` de otra persona puede traerlo roto, y
    lo que no tiene forma de renglón se descarta en vez de romper `get_import_report`."""
    if not isinstance(guardado, list):
        return []
    return [{"severidad": e["severidad"], "mensaje": str(e.get("mensaje") or "")[:TOPES["mensaje"]],
             "grupo": str(e.get("grupo") or "")[:TOPES["segmento"]]}
            for e in guardado[:TOPES["informe"]] if isinstance(e, dict) and e.get("severidad") in SEVERIDADES]


def resumen_informe(informe):
    """{"error": n, "aviso": n, "info": n} de un informe de importación."""
    return {s: sum(1 for e in informe if e["severidad"] == s) for s in SEVERIDADES}


def informe_a_texto(informe, titulo=""):
    """El informe como texto para copiar o guardar: agrupado (los renglones sin grupo, en «General») y, dentro de
    cada grupo, los errores primero, después los avisos y al final la información."""
    cuenta = resumen_informe(informe)
    lineas = [titulo] if titulo else []
    lineas.append(f"{cuenta['error']} error(es), {cuenta['aviso']} aviso(s), {cuenta['info']} información.")
    grupos = {}
    for e in informe:
        grupos.setdefault(e["grupo"] or "General", []).append(e)
    for grupo, renglones in grupos.items():
        lineas += ["", f"{grupo}:"]
        lineas += [f"  [{e['severidad'].upper()}] {e['mensaje']}"
                   for e in sorted(renglones, key=lambda r: SEVERIDADES.index(r["severidad"]))]
    return "\n".join(lineas) + "\n"


def _importado(leido):
    """P-511: {"cuerpos": [{"forma", "nombre", "color", "grupo"}], "informe": [...]} → `Importado`. Un cuerpo con
    geometría inválida no tira la importación: se omite y queda en el informe."""
    if set(leido) - {"cuerpos", "informe"} or not isinstance(leido.get("cuerpos"), list):
        raise ValueError('el diccionario es {"cuerpos": [...], "informe": [...]} (el informe es opcional)')
    entradas = leido["cuerpos"]
    if not 0 < len(entradas) <= TOPES["cuerpos"]:
        raise ValueError(f'"cuerpos" lleva de 1 a {TOPES["cuerpos"]} cuerpos')
    informe = normalizar_informe(leido.get("informe", []))
    partes = []
    for k, e in enumerate(entradas, 1):
        donde = f"cuerpo {k}"
        if not isinstance(e, dict) or set(e) - {"forma", "nombre", "color", "grupo"} or "forma" not in e:
            raise ValueError(f'el {donde} es {{"forma": …, "nombre": "…", "color": (r, g, b), "grupo": "A/B"}}')
        nombre = _nombre(e.get("nombre"), donde, TOPES["nombre"])
        color, grupo = _color(e.get("color"), donde), _grupo(e.get("grupo"), donde)
        try:
            formas = _formas(e["forma"])
        except ValueError as por_que:
            informe.append({"severidad": "aviso", "grupo": "Cuerpos omitidos",
                            "mensaje": f"«{nombre or donde}» no se importó: {por_que}"})
            continue
        for i, (forma, tipo) in enumerate(formas, 1):
            partes.append((forma, tipo, nombre and (f"{nombre} ({i})" if len(formas) > 1 else nombre), color, grupo))
    if not partes:
        raise ValueError("ningún cuerpo tiene geometría válida: " + "; ".join(r["mensaje"] for r in informe[:3]))
    return Importado(partes, informe)


def escribir(formato, cuerpos, ruta, opciones=None):
    """Escribe en `ruta` lo que devuelve la función que exporta (bytes o texto). Si falla, no toca el archivo.
    P-511: un formato con opciones declaradas recibe además el diccionario de opciones (ya completo y revisado)."""
    ruta = Path(ruta)
    if formato.opciones:
        opciones = completar_opciones(formato, opciones)
    elif opciones:
        raise ErrorFormato(f"El formato {formato.extension} no tiene opciones de exportación.")
    try:
        datos = formato.exportar(cuerpos, opciones) if formato.opciones else formato.exportar(cuerpos)
        if isinstance(datos, str):
            datos = datos.encode("utf-8")
        if not isinstance(datos, bytes) or not datos:
            raise ValueError("la función que exporta tiene que devolver bytes o texto, no vacíos")
    except Exception as e:  # noqa: BLE001 — código de terceros
        raise ErrorFormato(f"El plugin «{formato.plugin}» no pudo exportar {ruta.name}: "
                           f"{str(e) or type(e).__name__}") from e
    ruta.write_bytes(datos)
