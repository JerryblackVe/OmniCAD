"""SDK v1: herramientas Python de confianza, sin Qt ni dependencias nuevas."""
import json
import logging
import os
import re
import sys
from collections import Counter
from importlib.metadata import entry_points
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import carpeta_datos, sdk_paquetes

VERSION_API = 1
GRUPO_ENTRADA = "omnicad.plugins"
_LOG = logging.getLogger(__name__)
_NOMBRE = re.compile(r"[a-z][a-z0-9_]{0,23}\Z")
COMANDOS_VISUALES = {}  # tipo de operación → (clase, campos, icono, ayuda)
REFERENCIAS_VISUALES = frozenset(("cara", "arista", "vertice"))
_TOPE_ICONO = 65536  # PNG cuadrado, hasta 128 px; no se leen rutas ni URLs



def _id_valido(nombre):
    return (isinstance(nombre, str) and _NOMBRE.fullmatch(nombre) is not None
            and "__" not in nombre and not nombre.endswith("_"))


def _entradas():
    yield from ((punto, None) for punto in entry_points(group=GRUPO_ENTRADA))
    yield from sdk_paquetes.entradas_locales(carpeta_datos() / "plugins", GRUPO_ENTRADA, _id_valido)


def instalar_plugin(ruta):
    """Guarda un paquete local de confianza, sin activarlo."""
    if "OMNICAD_PLUGINS" in os.environ:
        raise ValueError("La variable OMNICAD_PLUGINS tiene prioridad")
    # Un permiso antiguo para un paquete ausente no debe activar otro recién instalado.
    return sdk_paquetes.instalar(ruta, carpeta_datos() / "plugins", GRUPO_ENTRADA, _id_valido,
                                 lambda: set(plugins_instalados()) | set(autorizados()))


def plugins_editables():
    """Solo ruedas locales, únicas, desactivadas y no importadas en este proceso."""
    if "OMNICAD_PLUGINS" in os.environ:
        return set()
    entradas = [(p, ruta) for p, ruta in _entradas() if _id_valido(p.name)]
    cantidades = Counter(p.name for p, _ in entradas)
    activos = set(autorizados())
    return {p.name for p, ruta in entradas if ruta is not None and cantidades[p.name] == 1
            and p.name not in activos and p.module.split(".", 1)[0] not in sys.modules}


def actualizar_plugin(nombre, ruta):
    """Reemplaza una rueda local desactivada sin importarla ni autorizarla."""
    if nombre not in plugins_editables():
        raise ValueError("Desactivá el plugin y reiniciá primero")
    return sdk_paquetes.instalar(ruta, carpeta_datos() / "plugins", GRUPO_ENTRADA, _id_valido,
                                 plugins_editables, actualizar=nombre)


def eliminar_plugin(nombre):
    """Elimina únicamente la rueda local desactivada que eligió la persona."""
    if nombre not in plugins_editables():
        raise ValueError("Desactivá el plugin y reiniciá primero")
    (carpeta_datos() / "plugins" / f"{nombre}.whl").unlink()


def plugins_instalados():
    """IDs y cantidad de entradas instaladas, sin importar código de plugins."""
    return dict(sorted(Counter(p.name for p, _ruta in _entradas()
                               if _id_valido(p.name)).items()))


def autorizados():
    """Autorización para el próximo arranque; la variable explícita tiene prioridad."""
    if "OMNICAD_PLUGINS" in os.environ:
        nombres = (nombre.strip() for nombre in os.environ["OMNICAD_PLUGINS"].split(","))
        return tuple(dict.fromkeys(nombre for nombre in nombres if nombre))
    try:
        with (carpeta_datos() / "plugins.json").open(encoding="utf-8") as archivo:
            nombres = json.loads(archivo.read(65537))
        if not isinstance(nombres, list) or not all(_id_valido(n) for n in nombres):
            raise ValueError("Lista de plugins inválida")
        return tuple(dict.fromkeys(nombres))
    except FileNotFoundError:
        return ()
    except (OSError, ValueError):
        _LOG.exception("No se pudo leer la lista de plugins")
        return ()


def guardar_autorizados(nombres):
    """Persiste una selección explícita; nunca importa ni ejecuta los paquetes."""
    if "OMNICAD_PLUGINS" in os.environ:
        raise ValueError("La variable OMNICAD_PLUGINS tiene prioridad")
    nombres = tuple(nombres)
    if not all(_id_valido(n) for n in nombres):
        raise ValueError("ID de plugin inválido")
    instalados = plugins_instalados()
    if any(instalados.get(n) != 1 for n in nombres):
        raise ValueError("Plugin ausente o duplicado")
    ruta = carpeta_datos() / "plugins.json"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=ruta.parent,
                                delete=False) as archivo:
            temporal = Path(archivo.name)
            json.dump(sorted(set(nombres)), archivo)
        os.replace(temporal, ruta)
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)


class Plugin:
    """Declara herramientas y operaciones antes de registrarlas en OmniCAD."""

    def __init__(self, version_api: int):
        self.version_api = version_api
        self._herramientas = {}
        self._operaciones = []
        self._comandos = {}

    def operacion(self, clase):
        """Declara una subclase de Operacion con TIPO estable y prefijado."""
        self._operaciones.append(clase)
        return clase

    def comando(self, clase, campos, *, icono, ayuda):
        """Declara la tarjeta nativa de una operación propia, sin importar Qt.

        Cada campo es (clave, etiqueta, tipo). Se muestran hasta cinco campos;
        el resto de los parámetros conserva el valor por defecto o ya guardado.
        Icono: nombre nativo o bytes PNG cuadrados.
        """
        if clase in self._comandos:
            raise ValueError("Comando repetido en el plugin")
        self._comandos[clase] = (tuple(tuple(campo) for campo in campos), icono, ayuda)

    def herramienta(self, nombre, descripcion, *, modifica=False):
        """Declara una función con sesión, anotaciones y docstring de la API."""
        if not isinstance(nombre, str) or not _NOMBRE.fullmatch(nombre):
            raise ValueError("Nombre de herramienta inválido")

        def declarar(funcion):
            if nombre in self._herramientas:
                raise ValueError("Herramienta repetida en el plugin")
            self._herramientas[nombre] = (descripcion, modifica, funcion)
            return funcion

        return declarar


def _registrar_operaciones(plugin, nombre, operaciones):
    if not plugin._operaciones:
        return
    if operaciones is None:
        raise ValueError("Registro de operaciones no disponible")
    tipos = operaciones.TIPOS_OPERACION
    prefijo = f"plugin_{nombre}__"
    for clase in plugin._operaciones:
        if (not isinstance(clase, type) or not issubclass(clase, operaciones.Operacion)
                or clase.ejecutar is operaciones.Operacion.ejecutar):
            raise ValueError("Clase de operación inválida")
        tipo = clase.TIPO
        if (not isinstance(tipo, str) or not tipo.startswith(prefijo)
                or not _id_valido(tipo[len(prefijo):]) or tipo in tipos):
            raise ValueError("Tipo de operación inválido o repetido")
        if (not isinstance(clase.PARAMS, dict) or not all(isinstance(k, str) for k in clase.PARAMS)
                or not set(clase.EXPRESIONES) <= clase.PARAMS.keys()
                or not isinstance(clase.ETIQUETA, str) or not clase.ETIQUETA.strip()):
            raise ValueError("Parámetros de operación inválidos")
        json.dumps(clase.PARAMS, allow_nan=False)
        tipos[tipo] = clase


def _icono_valido(icono):
    if isinstance(icono, str):
        return _id_valido(icono)
    # Comprueba tamaño y cabecera antes de que Qt intente decodificarlo.
    if (not isinstance(icono, bytes) or not 33 <= len(icono) <= _TOPE_ICONO
            or icono[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
        return False
    ancho = int.from_bytes(icono[16:20], "big")
    alto = int.from_bytes(icono[20:24], "big")
    return 1 <= ancho == alto <= 128


def _validar_comandos(plugin):
    """Valida descripciones sin Qt y devuelve solo declaraciones completas."""
    resultado = {}
    for clase, (campos, icono, ayuda) in plugin._comandos.items():
        if clase not in plugin._operaciones or not 1 <= len(campos) <= 5:
            raise ValueError("Comando sin operación o campos inválidos")
        if not _icono_valido(icono):
            raise ValueError("Icono inválido")
        if not isinstance(ayuda, str) or not ayuda.strip():
            raise ValueError("Falta ayuda del comando")
        claves = set()
        for clave, etiqueta, tipo in campos:
            if clave not in clase.PARAMS or clave in claves or not isinstance(etiqueta, str) or not etiqueta.strip():
                raise ValueError("Campo inválido o repetido")
            defecto = clase.PARAMS[clave]
            if tipo in ("longitud", "angulo", "escalar"):
                valido = clave in clase.EXPRESIONES and type(defecto) in (str, int, float)
            elif tipo == "casilla":
                valido = type(defecto) is bool and clave not in clase.EXPRESIONES
            elif tipo in ("texto", "cuerpo"):
                valido = isinstance(defecto, str) and clave not in clase.EXPRESIONES
                if tipo == "cuerpo":
                    valido = valido and defecto == ""
            elif tipo in REFERENCIAS_VISUALES:
                valido = defecto is None and clave not in clase.EXPRESIONES
            else:
                valido = False
            if not valido:
                raise ValueError("Tipo de campo incompatible")
            claves.add(clave)
        resultado[clase.TIPO] = (clase, campos, icono, ayuda)
    return resultado


def _publicar_comandos(atajos, secciones):
    """Añade los comandos autorizados a los catálogos sin importar Qt."""
    for tipo, (clase, _campos, _icono, _ayuda) in COMANDOS_VISUALES.items():
        atajos[tipo] = (clase.ETIQUETA, "")
    if COMANDOS_VISUALES:
        base = secciones["UTILIDADES/COMPLEMENTOS"]
        # El menú contiene todos; solo los primeros tres son botones grandes de fábrica.
        secciones["UTILIDADES/COMPLEMENTOS"] = list(dict.fromkeys([*base, *list(COMANDOS_VISUALES)[:3]]))


def _cargar_plugins(registrar, catalogo, operaciones=None):
    """Carga solo los plugins autorizados al arrancar; revierte el registro fallido.

    No aísla código Python: los paquetes deben ser de confianza. La lista vacía
    no descubre ni importa paquetes. Los cambios requieren reiniciar el proceso.
    """
    permitidos = autorizados()
    if not permitidos:
        return
    try:
        entradas = tuple(_entradas())
    except Exception:
        _LOG.exception("No se pudieron descubrir plugins")
        return
    for nombre in permitidos:
        anterior = catalogo.copy()
        tipos = operaciones.TIPOS_OPERACION if operaciones is not None else None
        anteriores = tipos.copy() if tipos is not None else None
        try:
            if not _id_valido(nombre):
                raise ValueError("Nombre de plugin inválido")
            coincidencias = [(punto, ruta) for punto, ruta in entradas if punto.name == nombre]
            if len(coincidencias) != 1:
                raise ValueError("Plugin ausente o duplicado")
            plugin = sdk_paquetes.cargar(*coincidencias[0])
            if not isinstance(plugin, Plugin) or plugin.version_api != VERSION_API:
                raise ValueError("Versión de plugin incompatible")
            if not (plugin._herramientas or plugin._operaciones):
                raise ValueError("Plugin vacío")
            _registrar_operaciones(plugin, nombre, operaciones)
            comandos = _validar_comandos(plugin)
            for clave, (descripcion, modifica, funcion) in plugin._herramientas.items():
                # El separador doble evita colisiones entre IDs y nombres de herramienta.
                if "__" in clave or clave.startswith("_"):
                    raise ValueError("Nombre de plugin o herramienta inválido")
                registrar(f"plugin_{nombre}__{clave}", "avanzado", descripcion,
                          modifica=modifica)(funcion)
            COMANDOS_VISUALES.update(comandos)
        except Exception:
            catalogo.clear()
            catalogo.update(anterior)
            if tipos is not None:
                tipos.clear()
                tipos.update(anteriores)
            _LOG.exception("No se pudo cargar el plugin %s", nombre)
