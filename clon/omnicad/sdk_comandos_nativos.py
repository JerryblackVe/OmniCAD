"""P-442 (SDK 1.30): la tarjeta y las asas de una operación con motor externo, declaradas como DATOS en el manifiesto de
un `.omplugin` (clave «commands»). Un solo paquete trae el motor y su tarjeta: sin Python, sin segundo paquete y con una
sola autorización (la del propio `.omplugin`). Acá se convierte esa declaración en un `sdk.Plugin` con una clase
`OperacionMotor` generada, y desde ahí corre el mismo cargador y las mismas validaciones que un plugin de Python.
El formato está en docs/plugins/README.md › «Motor externo». Sin Qt."""
import logging
from dataclasses import fields
from types import SimpleNamespace

from .sdk_puertos_nativos import _claves, _exigir, _texto

_LOG = logging.getLogger(__name__)
TOPE_COMANDOS = 10
_TOPE_CAMPOS = 15
_CLAVE_COMANDO = ("title", "task", "help", "fields")
_OPCIONALES_COMANDO = ("icon", "tab", "group", "context", "approximate_preview", "next")
_CLAVE_CAMPO = ("key", "label", "type")
_OPCIONALES_CAMPO = ("default", "help", "options", "min", "max", "optional", "handle", "visible_if", "decimals",
                     "expand", "list", "enabled_if", "reason", "step")
# Clave del manifiesto → nombre del extra de la tarjeta (sdk.py › _EXTRAS).
_EXTRAS = {"help": "ayuda", "options": "opciones", "min": "minimo", "max": "maximo", "optional": "opcional",
           "visible_if": "visible_si", "decimals": "decimales", "expand": "ampliar", "list": "lista",
           "enabled_if": "habilitado_si", "reason": "motivo", "step": "paso"}
_ARGUMENTOS_ASA = {"anchor": "ancla", "direction": "direccion", "axis": "eje", "start": "inicio", "factor": "factor",
                   "min": "minimo", "max": "maximo"}
_TIPOS_ASA = ("Flecha", "AsaRadial", "Angulo", "AnilloAngulo", "CajaValor")     # AsaPropia lleva código: no es un dato
_SIN_VALOR_FIJO = ("archivo", "calculado")      # un motor aislado no lee archivos del usuario; «calculado» es código
_FORMATOS_RESULTADO = ("brep", "step", "stl", "3mf")


def _tupla(valor):
    return tuple(valor) if isinstance(valor, list) else valor


def _asa(donde, datos):
    from . import sdk
    _exigir(isinstance(datos, dict) and datos.get("type") in _TIPOS_ASA, f"{donde}: «handle» lleva «type»: "
            f"{', '.join(_TIPOS_ASA)} (o una lista de hasta 5 asas)")
    clase = getattr(sdk, datos["type"])
    propios = {f.name for f in fields(clase)}
    _exigir(set(datos) - {"type"} <= set(_ARGUMENTOS_ASA) and all(_ARGUMENTOS_ASA[k] in propios for k in datos
                                                                  if k != "type"),
            f"{donde}: «{datos['type']}» admite solo {', '.join(k for k, v in _ARGUMENTOS_ASA.items() if v in propios)}")
    _exigir("anchor" in datos, f"{donde}: el asa necesita «anchor» (un campo de selección o un punto [x, y, z])")
    return clase(**{_ARGUMENTOS_ASA[k]: _tupla(v) for k, v in datos.items() if k != "type"})


def _campo(donde, campo, anteriores):
    """(campo de la tarjeta, valor por defecto o None, ¿lleva defecto?) de un campo del manifiesto."""
    from . import sdk
    _claves(campo, _CLAVE_CAMPO, _OPCIONALES_CAMPO, donde)
    clave, tipo = campo["key"], _tupla(campo["type"])
    _exigir(sdk._id_valido(clave) and _texto(campo["label"], 80), f"{donde}: «key» es un nombre válido y «label» un texto")
    _exigir(isinstance(tipo, (str, tuple)) and tipo not in _SIN_VALOR_FIJO and (
        tipo in sdk.TIPOS_CAMPO or sdk.tipos_seleccion(tipo)), f"{donde}: «type» desconocido o sin sentido para un "
            "motor externo (sin «archivo» ni «calculado»)")
    extras = {}
    for origen, destino in _EXTRAS.items():
        if origen in campo:
            valor = campo[origen]
            if origen in ("visible_if", "enabled_if"):
                _exigir(isinstance(valor, dict), f"{donde}: «{origen}» es {{campo anterior: valor o lista de valores}}")
                valor = {k: _tupla(v) for k, v in valor.items()}
            extras[destino] = valor
    if "handle" in campo:
        asas = campo["handle"] if isinstance(campo["handle"], list) else [campo["handle"]]
        _exigir(1 <= len(asas) <= 5, f"{donde}: «handle» lleva de 1 a 5 asas")
        asas = tuple(_asa(donde, a) for a in asas)
        extras["asa"] = asas if isinstance(campo["handle"], list) else asas[0]
    seleccion = sdk.tipos_seleccion(tipo)
    _exigir(not seleccion or "default" not in campo, f"{donde}: un campo de selección empieza vacío (sin «default»)")
    _exigir(seleccion or "default" in campo, f"{donde}: falta «default»")
    defecto = "" if tipo == "cuerpo" else ([] if seleccion[1] else None) if seleccion else campo["default"]
    return (clave, campo["label"], tipo, extras) if extras else (clave, campo["label"], tipo), defecto


def _clase(plugin_id, clave, comando):
    """(clase de operación, campos de la tarjeta) de un comando del manifiesto."""
    from . import sdk
    donde = f"Comando «{clave}»"
    _claves(comando, _CLAVE_COMANDO, _OPCIONALES_COMANDO, donde)
    _exigir(sdk._id_valido(clave) and _texto(comando["title"], 60) and _texto(comando["help"], 300)
            and isinstance(comando["task"], str), f"{donde}: «title», «help» y «task» son textos")
    campos, params = [], {}
    _exigir(isinstance(comando["fields"], list) and 1 <= len(comando["fields"]) <= _TOPE_CAMPOS * 4,
            f"{donde}: lleva de 1 a {_TOPE_CAMPOS} campos (hasta {_TOPE_CAMPOS * 4} en pasos con «step»)")
    _exigir(isinstance(comando.get("next", ""), str), f"{donde}: «next» es la clave de otro comando del paquete")
    for campo in comando["fields"]:
        _exigir(isinstance(campo, dict), f"{donde}: cada campo es un objeto")
        declarado, defecto = _campo(f"{donde}, campo «{campo.get('key')}»", campo, campos)
        _exigir(declarado[0] not in params, f"{donde}: campo «{declarado[0]}» repetido")
        campos.append(declarado)
        params[declarado[0]] = defecto
    previa = comando.get("approximate_preview", False)
    _exigir(type(previa) is bool, f"{donde}: «approximate_preview» es true o false")
    expresiones = tuple(c[0] for c in campos if c[2] in sdk._TIPOS_EXPRESION)
    clase = type(clave, (sdk.OperacionMotor,), {
        "__doc__": comando["help"], "TIPO": f"plugin_{plugin_id}__{clave}", "ETIQUETA": comando["title"].strip(),
        "ICONO": comando["title"].strip()[0].upper(), "PARAMS": params, "EXPRESIONES": expresiones,
        "MOTOR": (plugin_id, comando["task"]), "PREVIA_APROXIMADA": previa})
    return clase, tuple(campos)


def plugin_de(plugin_id, manifiesto):
    """El `sdk.Plugin` que declara el manifiesto: una operación con motor y su tarjeta por cada comando."""
    from . import sdk
    comandos = manifiesto["commands"]
    plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.30", descripcion=f"Plugin nativo {plugin_id}.")
    for clave, comando in comandos.items():
        clase, campos = _clase(plugin_id, clave, comando)
        plugin.operacion(clase)
        plugin.comando(clase, campos, icono=comando.get("icon", "caja"), ayuda=comando["help"],
                       pestana=comando.get("tab"), grupo=comando.get("group"),
                       contexto=_tupla(comando["context"]) if "context" in comando else None,
                       siguiente=comando.get("next"))
    return plugin


def validar(datos, tareas, id_valido):
    """Al instalar: la forma de «commands», la tarea que corre cada uno y todo lo que valida el cargador de plugins
    (tipos, valores por defecto, asas, ubicación en la cinta). Lanza ValueError con qué corregir."""
    from . import sdk
    comandos = datos["commands"]
    _exigir(isinstance(comandos, dict) and 1 <= len(comandos) <= TOPE_COMANDOS and all(map(id_valido, comandos)),
            f"Comandos inválidos: de 1 a {TOPE_COMANDOS}, con nombres válidos")
    _exigir("aplicar_resultados" in datos["permissions"], "Los comandos piden el permiso «aplicar_resultados»")
    for clave, comando in comandos.items():
        tarea = tareas.get(comando.get("task")) if isinstance(comando, dict) else None
        _exigir(tarea is not None, f"Comando «{clave}»: su «task» no está entre las tareas del paquete")
        entrada = tarea.get("inputs", {}).get("pedido", {})
        salida = tarea.get("outputs", {}).get("resultado", {})
        _exigir(entrada.get("format") == "json" and entrada.get("source") == "file"
                and salida.get("format") in _FORMATOS_RESULTADO,
                f"Comando «{clave}»: su tarea lleva la entrada «pedido» (json, source «file») y la salida «resultado» "
                f"({', '.join(_FORMATOS_RESULTADO)})")
    plugin = plugin_de(datos["id"], datos)
    from .timeline.operaciones import Operacion
    # Un registro vacío: al instalar se valida, no se registra nada (ni choca con una versión ya cargada).
    sdk._registrar_operaciones(plugin, datos["id"], SimpleNamespace(Operacion=Operacion, TIPOS_OPERACION={}))
    sdk._validar_comandos(plugin)
    sdk._validar_ubicaciones(plugin)
    sdk._validar_siguientes(plugin, datos["id"], {c.TIPO: None for c in plugin._comandos})


def activos():
    """{id: manifiesto} de los plugins nativos instalados y autorizados que traen «commands». Nunca lanza."""
    try:
        from . import sdk_gestor_nativo as gestor
        if not gestor.disponible():
            return {}
        return {n: r["manifest"] for n, r in gestor.instalados().items()
                if r["manifest"].get("commands") and gestor.concedido(n)}
    except Exception:
        _LOG.exception("No se pudieron leer los plugins nativos con comandos")
        return {}
