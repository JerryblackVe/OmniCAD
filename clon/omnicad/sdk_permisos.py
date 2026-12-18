"""Qué toca un plugin Python (P-465): se lee del texto de su código con `ast`, sin importarlo ni correrlo.
Lo usa «Instalar plugin…» y `check_plugin_package` para decirle a la persona qué va a poder hacer antes de instalar.
shortcut: los permisos salen del texto del código y dicen qué toca, no lo limitan (un plugin que llega como entry point de pip no
está aislado; un `.whl` sí corre en su proceso, `sdk_proceso`); sin cambios mientras no haya más plugins de terceros que lo pidan."""
import ast
from zipfile import ZipFile
from . import sdk_paquetes
# método del plugin → permiso. «lee» no hace falta marcarlo aparte: todo plugin que tiene algo visible lee el diseño.
_METODO_PERMISO = {"herramienta": "lee", "panel": "lee", "mostrar": "lee", "barra": "lee",
                   "operacion": "cambia", "comando": "cambia", "accion": "cambia", "boceto": "cambia",
                   "formato": "archivos", "evento": "eventos", "datos": "datos", "guardar_datos": "datos"}
PERMISOS = {"lee": "Lee tu diseño", "cambia": "Cambia tu diseño", "archivos": "Abre o guarda archivos",
            "datos": "Anota dentro de tu archivo", "eventos": "Se entera de lo que hacés",
            "red": "Usa internet", "programas": "Corre otros programas"}
# Lo que un plugin de otra persona puede hacer sin pasar por `plugin.*`: por qué módulo entra o qué función de `os` usa.
_MODULO_PERMISO = {"socket": "red", "urllib": "red", "http": "red", "ftplib": "red", "smtplib": "red", "requests": "red",
                   "httpx": "red", "subprocess": "programas", "ctypes": "programas"}
_OS_PROGRAMAS = {"system", "popen", "startfile"}


def _permisos_de(fuentes):
    """Lo que toca el código de `fuentes` (texto o bytes de archivos .py), leído con `ast`: sin importarlo ni correrlo.
    shortcut: es lo que el código dice, no un límite; un plugin que esconde lo que hace (getattr, exec) no sale acá."""
    encontrados = set()
    for fuente in fuentes:
        try:
            arbol = ast.parse(fuente)
        except (SyntaxError, RecursionError, ValueError):      # no se puede leer: `sdk_paquetes.inspeccionar` ya lo avisa
            continue
        for nodo in ast.walk(arbol):
            if (isinstance(nodo, ast.Call) and (getattr(nodo.func, "attr", None) == "llamar"
                                                or getattr(nodo.func, "id", None) == "llamar")):
                encontrados.add("cambia")       # `sdk.llamar(sesion, herramienta, …)`: no se sabe cuál, vale la que cambia
                from .sdk_proceso import _PARAMETROS_DE_ARCHIVO     # shortcut: solo claves escritas en el código, no armadas
                from .api.permisos_plugin import ARCHIVOS      # la herramienta nombrada que usa archivos (B-1304)
                if any(isinstance(c, ast.Constant) and (c.value in _PARAMETROS_DE_ARCHIVO or c.value in ARCHIVOS)
                       for a in nodo.args for c in ast.walk(a)):
                    encontrados.add("archivos")         # pasa una ruta: el broker pedirá «archivos»
            if isinstance(nodo, ast.Call) and "recorrer_documentos" in (getattr(nodo.func, "attr", None),
                                                                        getattr(nodo.func, "id", None)):
                encontrados.add("archivos")     # P-507: abre (y guarda) documentos del disco
            if isinstance(nodo, ast.Attribute) and isinstance(nodo.value, ast.Name) and nodo.value.id == "plugin":
                encontrados.add(_METODO_PERMISO.get(nodo.attr))     # `plugin.x(...)` y también `@plugin.operacion` sin paréntesis
            elif isinstance(nodo, ast.Constant) and nodo.value == "archivo":    # un campo de archivo en una tarjeta
                encontrados.add("archivos")
            elif isinstance(nodo, (ast.Import, ast.ImportFrom)):
                modulos = [a.name for a in nodo.names] if isinstance(nodo, ast.Import) else [nodo.module or ""]
                encontrados.update(_MODULO_PERMISO.get(m.split(".", 1)[0]) for m in modulos)
                if isinstance(nodo, ast.ImportFrom) and nodo.module == "os" and _OS_PROGRAMAS & {a.name for a in nodo.names}:
                    encontrados.add("programas")       # `from os import system`
            elif (isinstance(nodo, ast.Attribute) and isinstance(nodo.value, ast.Name) and nodo.value.id == "os"
                  and nodo.attr in _OS_PROGRAMAS):
                encontrados.add("programas")
    return [{"key": clave, "text": texto} for clave, texto in PERMISOS.items() if clave in encontrados]


def permisos_paquete(ruta):
    """P-465: lo que toca un `.whl` (una persona o una IA lo hizo), leído de su texto.
    `ruta` ya pasó `sdk_paquetes.inspeccionar`; el código muy grande se lee hasta su tope y el resto se avisa ahí."""
    restante = sdk_paquetes._TOPE_CODIGO
    fuentes = []
    with ZipFile(ruta) as zip_:
        for miembro in zip_.infolist():
            if miembro.filename.endswith(".py") and not miembro.is_dir() and miembro.file_size <= restante:
                restante -= miembro.file_size
                with zip_.open(miembro) as f:
                    datos = f.read(miembro.file_size + 1)
                if len(datos) == miembro.file_size:      # si mide más de lo que declara, no se lee
                    fuentes.append(datos)
    return _permisos_de(fuentes)
