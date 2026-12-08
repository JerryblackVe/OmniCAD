"""SDK de plugins: herramientas, operaciones, tarjetas, paneles, eventos y preferencias de confianza, sin Qt.

Guía completa para personas e IA: docs/plugins/README.md. `VERSION_API` cambia solo si se rompe algo; `VERSION_SDK`
sube su segundo número con cada función nueva compatible (un plugin la pide con `Plugin(1, sdk_minimo="1.1")`)."""
import json
import logging
import os
import re
import sys
from collections import Counter
from contextlib import suppress
from importlib.metadata import entry_points
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import carpeta_datos, sdk_paquetes

VERSION_API = 1
VERSION_SDK = "1.1"
GRUPO_ENTRADA = "omnicad.plugins"
_LOG = logging.getLogger(__name__)
_NOMBRE = re.compile(r"[a-z][a-z0-9_]{0,23}\Z")
COMANDOS_VISUALES = {}  # tipo de operación → (clase, campos, icono, ayuda)
REFERENCIAS_VISUALES = frozenset(("cara", "arista", "vertice"))
SELECCIONES_MULTIPLES = {"caras": "cara", "aristas": "arista", "vertices": "vertice", "cuerpos": "cuerpo"}
_TIPOS_EXPRESION = ("longitud", "angulo", "escalar")
TIPOS_CAMPO = (*_TIPOS_EXPRESION, "entero", "casilla", "texto", "opciones", "cuerpo", "cara", "arista", "vertice",
               *SELECCIONES_MULTIPLES)
CAMPOS_VISIBLES = 5   # protocolo UX: el resto va a «Más opciones»
_TOPE_CAMPOS = 15
_TOPE_ICONO = 65536  # PNG cuadrado, hasta 128 px; no se leen rutas ni URLs
_TOPE_TEXTO = 1000
EVENTOS = ("documento_abierto", "documento_guardado", "paso_agregado", "paso_editado")
_MANEJADORES = {evento: [] for evento in EVENTOS}   # evento → [(id del plugin, función)]
CARGADOS = {}        # id → Plugin registrado en este proceso
ERRORES_CARGA = {}   # id → motivo legible por el que no se cargó
_PREFERENCIAS = "plugins_preferencias.json"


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
    from . import sdk_gestor_nativo    # importa este módulo: va acá para no hacer un ciclo
    # Un permiso antiguo para un paquete ausente no debe activar otro recién instalado; un .omplugin ya ocupa su ID.
    return sdk_paquetes.instalar(ruta, carpeta_datos() / "plugins", GRUPO_ENTRADA, _id_valido,
                                 lambda: set(plugins_instalados()) | set(autorizados()) | sdk_gestor_nativo.ids())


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
    _escribir_json(carpeta_datos() / "plugins.json", sorted(set(nombres)))


def _escribir_json(ruta, datos):
    """Reemplazo atómico: un corte a mitad no deja el archivo a medias."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=ruta.parent,
                                delete=False) as archivo:
            temporal = Path(archivo.name)
            json.dump(datos, archivo, ensure_ascii=False)
        os.replace(temporal, ruta)
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)


def _version(texto):
    partes = texto.split(".") if isinstance(texto, str) else ()
    if len(partes) != 2 or not all(p.isdigit() for p in partes):
        raise ValueError(f"Versión de SDK inválida: {texto!r} (formato «1.1»)")
    return tuple(int(p) for p in partes)


def _valor_preferencia(defecto, valor):
    """El valor convertido al tipo del valor por defecto, o ValueError si no corresponde."""
    if type(defecto) is bool or type(defecto) is str:
        if type(valor) is not type(defecto) or (type(valor) is str and len(valor) > _TOPE_TEXTO):
            raise ValueError
        return valor
    if type(valor) is bool or not isinstance(valor, (int, float)) or (type(defecto) is int and type(valor) is not int):
        raise ValueError
    return type(defecto)(valor)


def _leer_preferencias():
    try:
        with (carpeta_datos() / _PREFERENCIAS).open(encoding="utf-8") as archivo:
            datos = json.loads(archivo.read(1 << 20))
        return datos if isinstance(datos, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        _LOG.exception("No se pudieron leer las preferencias de plugins")
        return {}


def preferencias_de(nombre):
    """{clave: valor} de un plugin cargado: lo guardado si sigue siendo válido, si no el valor por defecto."""
    plugin = _cargado(nombre)
    guardadas = _leer_preferencias().get(nombre)
    guardadas = guardadas if isinstance(guardadas, dict) else {}
    resultado = {}
    for clave, (_etiqueta, defecto, _ayuda) in plugin._preferencias.items():
        try:
            resultado[clave] = _valor_preferencia(defecto, guardadas[clave])
        except (KeyError, ValueError):
            resultado[clave] = defecto
    return resultado


def guardar_preferencias(nombre, valores):
    """Valida contra lo declarado y guarda; devuelve las preferencias resultantes."""
    plugin = _cargado(nombre)
    if not isinstance(valores, dict):
        raise ValueError("Las preferencias van como {clave: valor}")
    nuevas = preferencias_de(nombre)
    for clave, valor in valores.items():
        if clave not in plugin._preferencias:
            raise ValueError(f"El plugin {nombre} no tiene la preferencia «{clave}»; tiene: "
                             f"{', '.join(plugin._preferencias) or 'ninguna'}")
        defecto = plugin._preferencias[clave][1]
        try:
            nuevas[clave] = _valor_preferencia(defecto, valor)
        except ValueError:
            raise ValueError(f"«{clave}» espera {type(defecto).__name__}, como {defecto!r}") from None
    todas = _leer_preferencias()
    todas[nombre] = nuevas
    _escribir_json(carpeta_datos() / _PREFERENCIAS, todas)
    return nuevas


def _cargado(nombre):
    if nombre not in CARGADOS:
        motivo = ERRORES_CARGA.get(nombre)
        raise ValueError(f"El plugin {nombre} no está activo" + (f": {motivo}" if motivo else ""))
    return CARGADOS[nombre]


def emitir(evento, doc, detalle):
    """Avisa a los plugins. Un manejador que falla se anota y nunca corta la operación de OmniCAD."""
    manejadores = _MANEJADORES.get(evento)
    if not manejadores:
        return
    from .nucleo import aislado
    if aislado.EN_HIJO:   # el proceso aparte recalcula; el aviso ya lo da la ventana o la sesión
        return
    for nombre, funcion in list(manejadores):
        try:
            funcion(doc, detalle)
        except Exception:
            _LOG.exception("El plugin %s falló en el evento %s", nombre, evento)


def partes_campo(campo):
    """(clave, etiqueta, tipo, extras) de un campo de 3 o 4 elementos."""
    return (*campo[:3], dict(campo[3]) if len(campo) == 4 else {})


class _Panel:
    """Lo que la tarjeta y los catálogos necesitan de un panel declarado (ocupa el lugar de la clase de operación)."""

    def __init__(self, titulo, funcion):
        self.ETIQUETA, self.funcion = titulo, funcion


class Plugin:
    """Declara herramientas y operaciones antes de registrarlas en OmniCAD."""

    def __init__(self, version_api: int, *, sdk_minimo=None, descripcion=""):
        if sdk_minimo is not None:
            _version(sdk_minimo)
        if not isinstance(descripcion, str):
            raise ValueError("La descripción del plugin es un texto")
        self.version_api, self.sdk_minimo, self.descripcion = version_api, sdk_minimo, descripcion.strip()
        self.id = None          # lo pone OmniCAD al cargarlo
        self._herramientas = {}
        self._operaciones = []
        self._comandos = {}
        self._paneles = {}
        self._eventos = []
        self._preferencias = {}

    @property
    def preferencias(self):
        """{clave: valor}: lo que guardó la persona o el valor por defecto (antes de cargar, los valores por defecto)."""
        if self.id in CARGADOS:
            return preferencias_de(self.id)
        return {clave: defecto for clave, (_e, defecto, _a) in self._preferencias.items()}

    def preferencia(self, clave, etiqueta, defecto, *, ayuda=""):
        """Declara una opción persistente (bool, int, float o str) que se edita en Archivo › Plugins › Preferencias
        y con `set_plugin_settings`."""
        if not _id_valido(clave) or clave in self._preferencias:
            raise ValueError(f"Clave de preferencia inválida o repetida: {clave!r}")
        if type(defecto) not in (bool, int, float, str) or not isinstance(etiqueta, str) or not etiqueta.strip():
            raise ValueError(f"Preferencia «{clave}»: falta la etiqueta o el valor no es bool, int, float ni str")
        if not isinstance(ayuda, str):
            raise ValueError(f"Preferencia «{clave}»: la ayuda es un texto")
        self._preferencias[clave] = (etiqueta.strip(), defecto, ayuda)

    def evento(self, nombre):
        """Declara `funcion(doc, detalle)` para un evento de `EVENTOS` (detalle: la ruta o el paso)."""
        if nombre not in EVENTOS:
            raise ValueError(f"Evento desconocido {nombre!r}; eventos: {', '.join(EVENTOS)}")

        def declarar(funcion):
            if not callable(funcion):
                raise ValueError("El manejador del evento debe ser una función")
            self._eventos.append((nombre, funcion))
            return funcion

        return declarar

    def panel(self, nombre, titulo, *, icono="caja", ayuda):
        """Declara `funcion(sesion) -> str`: un panel de texto en la cinta y la herramienta MCP/CLI con su nombre."""
        if not _id_valido(nombre) or nombre in self._paneles:
            raise ValueError(f"Nombre de panel inválido o repetido: {nombre!r}")

        def declarar(funcion):
            self._paneles[nombre] = (titulo, funcion, icono, ayuda)
            return funcion

        return declarar

    def operacion(self, clase):
        """Declara una subclase de Operacion con TIPO estable y prefijado."""
        self._operaciones.append(clase)
        return clase

    def comando(self, clase, campos, *, icono, ayuda):
        """Declara la tarjeta nativa de una operación propia, sin importar Qt.

        Cada campo es (clave, etiqueta, tipo) o (clave, etiqueta, tipo, extras), con extras
        «ayuda», «opciones» (tipo opciones) y «minimo»/«maximo» (tipo entero). Hasta 15 campos:
        los primeros cinco se ven y el resto va a «Más opciones». Los parámetros sin campo
        conservan el valor por defecto o ya guardado. Icono: nombre nativo o bytes PNG cuadrados.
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
            raise ValueError(f"{clase!r}: no es una subclase de Operacion con su propio ejecutar()")
        tipo = clase.TIPO
        if (not isinstance(tipo, str) or not tipo.startswith(prefijo)
                or not _id_valido(tipo[len(prefijo):]) or tipo in tipos):
            raise ValueError(f"{clase.__name__}: TIPO {tipo!r} inválido o repetido; debe ser «{prefijo}<nombre>»")
        if (not isinstance(clase.PARAMS, dict) or not all(isinstance(k, str) for k in clase.PARAMS)
                or not set(clase.EXPRESIONES) <= clase.PARAMS.keys()
                or not isinstance(clase.ETIQUETA, str) or not clase.ETIQUETA.strip()):
            raise ValueError(f"{clase.__name__}: PARAMS debe ser un dict, EXPRESIONES claves de PARAMS y ETIQUETA "
                             "un texto")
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


def _validar_campo(clase, campo):
    """Comprueba un campo contra PARAMS y EXPRESIONES de su operación; el error dice qué corregir."""
    if not isinstance(campo, tuple) or len(campo) not in (3, 4) or len(campo) == 4 and not isinstance(campo[3], dict):
        raise ValueError(f"{clase.__name__}: cada campo es (clave, etiqueta, tipo) o (clave, etiqueta, tipo, extras)")
    clave, etiqueta, tipo, extras = partes_campo(campo)
    donde = f"{clase.__name__}, campo «{clave}»"
    if clave not in clase.PARAMS:
        raise ValueError(f"{donde}: no está en PARAMS")
    if not isinstance(etiqueta, str) or not etiqueta.strip():
        raise ValueError(f"{donde}: falta la etiqueta")
    if set(extras) - {"ayuda", "opciones", "minimo", "maximo"} or not isinstance(extras.get("ayuda", ""), str):
        raise ValueError(f"{donde}: extras admitidos: ayuda (texto), opciones, minimo y maximo")
    defecto, expresion = clase.PARAMS[clave], clave in clase.EXPRESIONES
    if tipo in _TIPOS_EXPRESION:
        valido = expresion and type(defecto) in (str, int, float)
    elif tipo == "entero":
        minimo, maximo = extras.get("minimo", 0), extras.get("maximo", 100000)
        valido = all(type(x) is int for x in (defecto, minimo, maximo)) and minimo <= defecto <= maximo
    elif tipo == "opciones":
        opciones = extras.get("opciones")
        valido = (isinstance(opciones, dict) and opciones and defecto in opciones
                  and all(isinstance(k, str) and isinstance(t, str) and t.strip() for k, t in opciones.items()))
    elif tipo == "casilla":
        valido = type(defecto) is bool
    elif tipo == "texto":
        valido = isinstance(defecto, str)
    elif tipo == "cuerpo":
        valido = defecto == ""
    elif tipo in REFERENCIAS_VISUALES:
        valido = defecto is None
    elif tipo in SELECCIONES_MULTIPLES:
        valido = defecto == []
    else:
        raise ValueError(f"{donde}: tipo {tipo!r} desconocido; tipos: {', '.join(TIPOS_CAMPO)}")
    if not valido or expresion and tipo not in _TIPOS_EXPRESION:
        raise ValueError(f"{donde}: el tipo «{tipo}» no coincide con su valor por defecto {defecto!r} o con "
                         "EXPRESIONES (tabla de tipos en docs/plugins/README.md)")
    return clave


def _validar_comandos(plugin):
    """Valida descripciones sin Qt y devuelve solo declaraciones completas."""
    resultado = {}
    for clase, (campos, icono, ayuda) in plugin._comandos.items():
        nombre = getattr(clase, "__name__", repr(clase))
        if clase not in plugin._operaciones:
            raise ValueError(f"Comando de {nombre}: declará antes la clase con @plugin.operacion")
        if not 1 <= len(campos) <= _TOPE_CAMPOS:
            raise ValueError(f"Comando de {nombre}: entre 1 y {_TOPE_CAMPOS} campos")
        if not _icono_valido(icono):
            raise ValueError(f"Comando de {nombre}: icono inválido (nombre nativo o PNG cuadrado de hasta 128 px)")
        if not isinstance(ayuda, str) or not ayuda.strip():
            raise ValueError(f"Comando de {nombre}: falta la ayuda")
        claves = [_validar_campo(clase, campo) for campo in campos]
        if len(set(claves)) != len(claves):
            raise ValueError(f"Comando de {nombre}: campo repetido")
        resultado[clase.TIPO] = (clase, campos, icono, ayuda)
    return resultado


def _validar_paneles(plugin, nombre, ocupados):
    resultado = {}
    for clave, (titulo, funcion, icono, ayuda) in plugin._paneles.items():
        tipo = f"plugin_{nombre}__{clave}"
        if tipo in ocupados:
            raise ValueError(f"Panel «{clave}»: el nombre ya lo usa una operación")
        if not callable(funcion) or not isinstance(titulo, str) or not titulo.strip():
            raise ValueError(f"Panel «{clave}»: falta el título o la función")
        if not _icono_valido(icono) or not isinstance(ayuda, str) or not ayuda.strip():
            raise ValueError(f"Panel «{clave}»: icono inválido o falta la ayuda")
        resultado[tipo] = (_Panel(titulo.strip(), funcion), (), icono, ayuda)
    return resultado


def texto_panel(declaracion, sesion):
    """Lo que muestra un panel: el texto que devuelve su función, recortado a un tope razonable."""
    texto = declaracion.funcion(sesion)
    if not isinstance(texto, str):
        raise ValueError("El panel debe devolver un texto")
    return texto[:20000]


def _herramienta_de_panel(declaracion):
    def mostrar_panel(sesion):
        """Devuelve el texto del panel del plugin."""
        return {"text": texto_panel(declaracion, sesion)}
    return mostrar_panel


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
    try:
        from . import sdk_ejecutor_nativo, sdk_gestor_nativo
        sdk_gestor_nativo.limpiar()     # restos de una instalación nativa cortada por una caída
        sdk_ejecutor_nativo.limpiar()   # carpetas de trabajos de un OmniCAD que se cerró
    except Exception:
        _LOG.exception("No se pudieron limpiar los temporales de plugins nativos")
    permitidos = autorizados()
    if not permitidos:
        return
    try:
        entradas = tuple(_entradas())
    except Exception:
        _LOG.exception("No se pudieron descubrir plugins")
        return
    fechas = {}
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
            punto, ruta = coincidencias[0]
            plugin = sdk_paquetes.cargar(punto, ruta)
            if not isinstance(plugin, Plugin):
                raise ValueError("El punto de entrada debe ser un objeto Plugin (plugin = Plugin(1))")
            if plugin.version_api != VERSION_API:
                raise ValueError(f"El plugin usa la API {plugin.version_api!r}; esta OmniCAD tiene la API {VERSION_API}")
            if plugin.sdk_minimo is not None and _version(plugin.sdk_minimo) > _version(VERSION_SDK):
                raise ValueError(f"El plugin necesita el SDK {plugin.sdk_minimo}; esta OmniCAD tiene el {VERSION_SDK}")
            if not (plugin._herramientas or plugin._operaciones or plugin._paneles or plugin._eventos):
                raise ValueError("Plugin vacío: declará una herramienta, operación, panel o evento")
            _registrar_operaciones(plugin, nombre, operaciones)
            comandos = _validar_comandos(plugin)
            comandos.update(_validar_paneles(plugin, nombre, set(comandos) | set(tipos or ())))
            for clave, (descripcion, modifica, funcion) in plugin._herramientas.items():
                # El separador doble evita colisiones entre IDs y nombres de herramienta.
                if "__" in clave or clave.startswith("_"):
                    raise ValueError(f"Herramienta {clave!r}: sin «__» ni «_» al empezar")
                registrar(f"plugin_{nombre}__{clave}", "avanzado", descripcion,
                          modifica=modifica)(funcion)
            for clave, (titulo, _f, _i, _a) in plugin._paneles.items():
                tipo = f"plugin_{nombre}__{clave}"
                registrar(tipo, "avanzado", f"Panel «{titulo}» del plugin {nombre}: devuelve su texto.")(
                    _herramienta_de_panel(comandos[tipo][0]))
            COMANDOS_VISUALES.update(comandos)
            for evento, funcion in plugin._eventos:
                _MANEJADORES[evento].append((nombre, funcion))
            plugin.id = nombre
            CARGADOS[nombre] = plugin
            ERRORES_CARGA.pop(nombre, None)
            if comandos and ruta is not None:
                with suppress(OSError):
                    fechas.update(dict.fromkeys(comandos, ruta.stat().st_mtime_ns))
        except Exception as exc:
            catalogo.clear()
            catalogo.update(anterior)
            if tipos is not None:
                tipos.clear()
                tipos.update(anteriores)
            ERRORES_CARGA[nombre] = str(exc) or type(exc).__name__
            _LOG.exception("No se pudo cargar el plugin %s", nombre)
    if fechas:
        # La rueda local se escribe al instalar o actualizar. Solo cambia el orden de presentación.
        recientes = sorted(COMANDOS_VISUALES.items(), key=lambda par: fechas.get(par[0], 0), reverse=True)
        COMANDOS_VISUALES.clear()
        COMANDOS_VISUALES.update(recientes)
