"""Formatos de archivo de plugins (SDK 1.9, P-402): se suman a Archivo › Abrir, Insertar y Exportar, y a MCP y CLI.

Un plugin los declara con `Plugin.formato` (guía: docs/plugins/README.md › «Formatos de archivo»). Sin Qt. El archivo
que se lee es de OTRO: tope de tamaño antes de leerlo y revisión de lo que devuelve el plugin. Lo que entra al
documento es una malla o un B-rep nativo: el diseño se abre después aunque falte el plugin."""
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

REGISTRADOS = {}   # «.ext» → Formato de los plugins que cargaron
_EXTENSION = re.compile(r"\.[a-z0-9]{1,12}\Z")


class ErrorFormato(ValueError):
    """El plugin no pudo leer o escribir el archivo: el mensaje dice cuál y por qué."""


@dataclass(frozen=True)
class Formato:
    plugin: str
    extension: str
    etiqueta: str
    importar: Callable | None
    exportar: Callable | None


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


def declarar(extension, etiqueta, importar, exportar):
    """Valida los datos de `Plugin.formato`; devuelve (extensión, etiqueta, importar, exportar)."""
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
    return extension, etiqueta.strip(), importar, exportar


def preparar(plugin, nombre):
    """{extensión: Formato} del plugin, sin publicarlos todavía; falla si otro plugin ya tiene la extensión."""
    resultado = {}
    for extension, etiqueta, importar, exportar in plugin._formatos.values():
        if extension in REGISTRADOS:
            raise ValueError(f"Formato {extension}: ya lo agrega el plugin {REGISTRADOS[extension].plugin}")
        resultado[extension] = Formato(nombre, extension, etiqueta, importar, exportar)
    return resultado


def de(ruta, funcion):
    """El Formato de plugin de esa ruta que sepa `funcion` («importar» o «exportar»); None si no hay."""
    formato = REGISTRADOS.get(Path(ruta).suffix.lower())
    return formato if formato and getattr(formato, funcion) else None


def etiquetas(funcion):
    """{extensión: nombre} de los formatos de plugin que saben `funcion` («importar» o «exportar»)."""
    return {ext: f.etiqueta for ext, f in REGISTRADOS.items() if getattr(f, funcion)}


def leer(formato, ruta):
    """Lo que el plugin leyó de `ruta`, ya revisado: una `Malla` o una lista de (forma, «solido»|«superficie»)."""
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
    from OCP.TopoDS import TopoDS_Shape

    from .nucleo import consultas
    from .nucleo import geometria as geo
    formas = leido if isinstance(leido, list) else [leido]
    partes = []
    for forma in formas:
        if not isinstance(forma, TopoDS_Shape) or forma.IsNull():
            raise ValueError("devolvió algo que no es (vértices, triángulos) ni formas de OpenCascade")
        for hijo in consultas.hijos_compuesto(forma):     # como al abrir un BREP: una cara suelta no se pierde
            solidos = geo.solidos(hijo)
            partes += [(s, "solido") for s in solidos] or ([(hijo, "superficie")] if geo.caras(hijo) else [])
    if not partes or not all(geo.es_valida(f) for f, _ in partes):
        raise ValueError("devolvió una geometría sin sólidos ni caras, o inválida")
    return partes


def escribir(formato, cuerpos, ruta):
    """Escribe en `ruta` lo que devuelve la función que exporta (bytes o texto). Si falla, no toca el archivo."""
    ruta = Path(ruta)
    try:
        datos = formato.exportar(cuerpos)
        if isinstance(datos, str):
            datos = datos.encode("utf-8")
        if not isinstance(datos, bytes) or not datos:
            raise ValueError("la función que exporta tiene que devolver bytes o texto, no vacíos")
    except Exception as e:  # noqa: BLE001 — código de terceros
        raise ErrorFormato(f"El plugin «{formato.plugin}» no pudo exportar {ruta.name}: "
                           f"{str(e) or type(e).__name__}") from e
    ruta.write_bytes(datos)
