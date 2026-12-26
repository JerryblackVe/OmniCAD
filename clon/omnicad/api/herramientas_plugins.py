# -*- coding: utf-8 -*-
"""Herramientas para hacer y revisar plugins (guía: docs/plugins/README.md).

Ruedas `.whl`: instalar, actualizar, eliminar y autorizar siguen siendo decisiones locales de la persona (Archivo ›
Plugins). Paquetes nativos `.omplugin`: un agente puede instalarlos, actualizarlos y quitarlos, pero quedan inactivos
hasta que la persona los autoriza en la ventana; ninguna herramienta de acá concede (test_sdk_gestor_nativo)."""
import json
import math
import os
import subprocess
import sys
from pathlib import Path

from .. import sdk, sdk_aislamiento_nativo, sdk_entrada, sdk_gestor_nativo, sdk_paquetes, sdk_paquetes_nativos, sdk_permisos
from .. import sdk_aprobaciones, sdk_descarga, sdk_fabrica, sdk_firmas_whl, sdk_iconos, sdk_recarga, sdk_vista, sdk_vitrina
from .. import sdk_datos_nativos as datos_nativos
from .. import sdk_dependencias_nativas as dependencias
from .. import sdk_diagnostico_nativo as diagnostico
from ..sdk_ejecutor_nativo import ControlesNoDisponibles
from ..timeline.parametros import ANGULO, ESCALAR, LONGITUD
from .. import sdk_firmas_nativas as firmas
from .. import sdk_enlaces_nativos as enlaces
from .. import sdk_gpu_nativa as gpu
from .. import sdk_optimizacion_nativa as optimizacion
from .. import sdk_puertos_nativos as puertos
from .. import sdk_python_nativo as python
from .. import sdk_tareas_nativas as tareas
from .. import sdk_trabajos as trabajos_py
from .errores import error
from .registro import herramienta


def _plugin(nombre):
    try:
        return sdk._cargado(nombre)
    except ValueError as exc:
        raise error("PLUGIN_NOT_LOADED", str(exc)) from None


def _nativo(funcion, *args):
    """Errores del gestor nativo como fallas de la herramienta (el documento no cambia)."""
    try:
        return funcion(*args)
    except FileNotFoundError as exc:
        raise error("FILE_NOT_FOUND", str(exc)) from None
    except sdk_gestor_nativo.PluginOcupado as exc:
        raise error("PLUGIN_BUSY", str(exc)) from None
    except sdk_gestor_nativo.HashDistinto as exc:
        raise error("PACKAGE_CHANGED", str(exc)) from None
    except (ValueError, OSError) as exc:
        raise error("INVALID_PLUGIN_PACKAGE", str(exc) or type(exc).__name__) from None


def _sha256(valor):
    """El hash tiene que estar y ser un sha256: sin él no hay instalación (P-518)."""
    texto = str(valor).strip().lower()
    if len(texto) != 64 or any(c not in "0123456789abcdef" for c in texto):
        raise error("INVALID_ARGUMENTS", "sha256 tiene que tener 64 caracteres hexadecimales.",
                    "check_plugin_package devuelve el sha256 del archivo.")
    return texto


_TIPOS_PREFERENCIA = {"secreto": "secret", "lista": "list", "carpeta": "folder"}


def _preferencias_nativas(nombre):
    valores = _nativo(sdk_gestor_nativo.config, nombre)
    defectos = sdk_gestor_nativo.instalados()[nombre]["manifest"].get("config", {})
    return {"plugin": nombre, "settings": [{"key": clave, "label": clave, "value": valor, "default": defectos[clave],
                                            "type": type(defectos[clave]).__name__, "help": ""}
                                           for clave, valor in valores.items()]}


def _preferencias(nombre):
    if nombre in sdk_gestor_nativo.instalados():
        return _preferencias_nativas(nombre)
    plugin, valores = _plugin(nombre), sdk.preferencias_de(nombre)
    ajustes = []
    for clave, (etiqueta, defecto, ayuda) in plugin._preferencias.items():
        tipo, valor = sdk.tipo_preferencia(plugin, clave), valores[clave]
        if tipo == "secreto":     # nunca sale el secreto: solo si hay uno guardado (set_plugin_settings acepta esta máscara y lo deja igual)
            valor, defecto = (sdk.MASCARA_SECRETO if valor else ""), (sdk.MASCARA_SECRETO if defecto else "")
        ajuste = {"key": clave, "label": etiqueta, "value": valor, "default": defecto, "type": _TIPOS_PREFERENCIA.get(tipo, tipo),
                  "help": ayuda}
        if tipo == "lista":
            ajuste["choices"] = list(plugin._pref_tipos[clave]["opciones"])
        ajustes.append(ajuste)
    return {"plugin": nombre, "settings": ajustes}


@herramienta("list_plugins", "avanzado", "Lista los plugins instalados o autorizados: si cargaron, el motivo si no "
             "cargaron, si viene de fábrica (`factory`; `factory_update_needs`: los permisos de más por los que su versión nueva no se puso sola), su versión, descripción e ícono propio (`icon`: formato y tamaño, null = genérico; también sin cargar), los plugins que necesita (`requires`) y sus herramientas, operaciones, paneles, formatos de archivo, eventos y preferencias; más la versión del SDK y los "
             "plugins nativos (.omplugin) con sus tareas, permisos, licencias y si la persona los autorizó.")
def list_plugins(sesion):
    """Sin parámetros."""
    try:
        instalados = sdk.plugins_instalados()
    except Exception as exc:      # un paquete roto no impide ver el resto del estado
        instalados = {}
        sesion.avisar(f"No se pudieron listar los paquetes instalados: {exc}")
    autorizados = sdk.autorizados()
    detalles = sdk.detalles_plugins() if instalados else {}     # lo que dice el paquete, sin cargarlo (P-492)
    plugins = []
    for nombre in sorted(set(instalados) | set(autorizados) | set(sdk.CARGADOS) | set(sdk.ERRORES_CARGA)):
        plugin = sdk.CARGADOS.get(nombre)
        paquete = detalles.get(nombre, {})
        prefijo = f"plugin_{nombre}__"
        plugins.append({
            "id": nombre, "installed": instalados.get(nombre, 0), "authorized": nombre in autorizados,
            "factory": sdk_fabrica.instalada_es_de_fabrica(nombre),
            "factory_update_needs": sdk_fabrica.pide_permisos(nombre),     # P-571: versión nueva sin poner
            "signature": _firma_instalada(nombre),
            "loaded": plugin is not None, "error": sdk.ERRORES_CARGA.get(nombre),
            "description": plugin.descripcion if plugin else paquete.get("descripcion", ""),
            "version": plugin.version if plugin else paquete.get("version"),
            "icon": sdk_iconos.resumen(paquete.get("icono")),     # P-494: None = ícono genérico
            "requires": [{"plugin": otro, "tools": list(herramientas), "min_version": minima}
                         for otro, (herramientas, minima) in plugin._requiere.items()] if plugin else [],
            "tools": [prefijo + clave for clave in plugin._herramientas] if plugin else [],
            "operations": [clase.TIPO for clase in plugin._operaciones] if plugin else [],
            "panels": [prefijo + clave for clave in plugin._paneles] if plugin else [],
            "actions": [prefijo + clave for clave in plugin._acciones] if plugin else [],
            "formats": [{"extension": ext, "label": etiqueta, "import": importar is not None,
                         "export": exportar is not None, "export_options": opciones}
                        for ext, etiqueta, importar, exportar, opciones in plugin._formatos.values()] if plugin else [],
            "sketch_tools": [prefijo + clave for clave in plugin._bocetos] if plugin else [],
            "events": sorted({evento for evento, _f in plugin._eventos}) if plugin else [],
            "settings": list(plugin._preferencias) if plugin else [],
        })
    return {"api_version": sdk.VERSION_API, "sdk_version": sdk.VERSION_SDK, "field_types": list(sdk.TIPOS_CAMPO),
            "events": list(sdk.EVENTOS), "controlled_by_env": "OMNICAD_PLUGINS" in os.environ, "plugins": plugins,
            "native_plugins": [sdk_gestor_nativo.resumen(r) for r in sdk_gestor_nativo.instalados().values()]}


@herramienta("design_plugins", "avanzado", "Los plugins que usa el diseño abierto con la versión con que se guardó, y "
             "cuáles faltan (sus pasos quedan congelados): `state` es active, error (no cargó), off (instalado, sin "
             "activar) o missing. Solo informa: instalar y activar un .whl lo decide la persona en Archivo › Administrar plugins.")
def design_plugins(sesion):
    """Sin parámetros."""
    doc, instalados = sesion.doc, sdk.plugins_instalados()
    faltan = {nombre for nombre, _version in doc.plugins_faltantes()}
    plugins = []
    for nombre, datos in sorted(doc.plugins_usados().items()):
        estado = ("active" if nombre in sdk.CARGADOS else "error" if nombre in sdk.ERRORES_CARGA
                  else "off" if nombre in instalados or nombre in sdk_gestor_nativo.ids() else "missing")
        plugins.append({"id": nombre, "version": datos.get("version"), "state": estado, "frozen": nombre in faltan,
                        "error": sdk.ERRORES_CARGA.get(nombre)})
    return {"plugins": plugins, "missing": [p["id"] for p in plugins if p["frozen"]]}


@herramienta("get_plugin_overlays", "avanzado", "Lo que los plugins dejaron dibujado en la vista del documento abierto "
             "(Plugin.mostrar): cada capa con sus líneas, marcas, rellenos, medidas y rótulos en milímetros, fantasmas y siluetas "
             "(solo la cantidad de triángulos), mallas de campo (cantidades y rango) y lo dibujado en la pantalla («pantalla», en píxeles).")
def get_plugin_overlays(sesion):
    """Sin parámetros."""
    return {"layers": [{"name": nombre, "drawings": [d.a_dict() for d in dibujos]}
                       for nombre, dibujos in sdk_vista.capas(sesion.doc).items()]}


@herramienta("ray_hit_bodies", "avanzado", "Dónde toca un rayo (origen y dirección en mm, como get_cursor_ray) el primer cuerpo "
             "del diseño: el punto, el cuerpo, la distancia y la normal de la cara tocada (SDK 1.85); "
             "hit=false si no toca ninguno. Es lo que hace "
             "sdk.rayo_contra_cuerpos en un plugin para apoyar un trazo del mouse sobre el cuerpo que hay bajo el cursor. "
             "No cambia el diseño.")
def ray_hit_bodies(sesion, origin: list[float], direction: list[float]):
    """
    origin: [x, y, z] del origen del rayo en mm.
    direction: [x, y, z] de su dirección (no hace falta que mida 1).
    """
    try:
        golpe = sdk_vista.rayo_contra_cuerpos(sesion.doc, [origin, direction])
    except ValueError as e:
        raise error("INVALID_ARGUMENTS", str(e)) from e
    return {"hit": False} if golpe is None else {"hit": True, "point": golpe["punto"], "body": golpe["cuerpo"],
                                                 "distance": golpe["distancia"], "normal": golpe["normal"]}


@herramienta("simplify_stroke", "avanzado", "Quita los puntos que sobran de un trazo (Douglas-Peucker): deja el primero, el "
             "último y los que se apartan más de la tolerancia de la recta entre sus vecinos. Es lo que hace "
             "sdk.simplificar_trazo en un plugin con los puntos del mouse. No cambia el diseño.")
def simplify_stroke(sesion, points: list[list[float]], tolerance: float):
    """
    points: puntos [x, y] o [x, y, z] del trazo (hasta 10 000).
    tolerance: distancia máxima que se admite entre el trazo y su versión simple, en las unidades de los puntos (0 o más).
    """
    try:
        puntos = sdk_vista.simplificar_trazo(points, tolerance)
    except ValueError as e:
        raise error("INVALID_ARGUMENTS", str(e)) from e
    return {"points": [list(p) for p in puntos], "before": len(points), "after": len(puntos)}


@herramienta("show_field_mesh", "avanzado", "Dibuja sobre el modelo una malla de triángulos pintada con un campo escalar "
             "(tensiones, temperaturas…): un valor por vértice, color continuo de azul (mínimo) a rojo (máximo) y una "
             "leyenda con el rango. Queda como capa «field_mesh_<layer>» (no se guarda con el diseño; se quita con "
             "clear_plugin_overlays). Es lo que hace sdk.MallaDeCampo en un plugin.", modifica=True, transaccion=False)
def show_field_mesh(sesion, vertices: list[list[float]], triangles: list[list[int]], field: list[float],
                    layer: str = "main", min_value: float | None = None, max_value: float | None = None,
                    title: str = "", unit: str = "", alpha: float = 1.0):
    """
    vertices: puntos [x, y, z] en mm.
    triangles: tríos de índices a `vertices` (desde 0).
    field: un número por vértice.
    layer: nombre de la capa; ponerla de nuevo la reemplaza.
    min_value: valor que se pinta de azul; omitido, el menor del campo.
    max_value: valor que se pinta de rojo; omitido, el mayor del campo.
    title: nombre del campo en la leyenda (hasta 30 letras).
    unit: unidad en la leyenda (hasta 12 letras).
    alpha: opacidad, de 0 (sin incluir) a 1.
    """
    if not layer.replace("_", "").isalnum():
        raise error("INVALID_ARGUMENTS", "layer lleva letras, números y guiones bajos.")
    malla = sdk_vista.MallaDeCampo(vertices, triangles, field, min_value, max_value, title, unit, alpha)
    nombre = f"field_mesh_{layer}"
    if len({n for n in sdk_vista.capas(sesion.doc) if n.startswith("field_mesh_")} | {nombre}) > sdk._TOPE_CAPAS:
        raise error("INVALID_ARGUMENTS", f"Hasta {sdk._TOPE_CAPAS} capas de malla de campo por documento: quitá alguna con clear_plugin_overlays.")
    try:
        sdk_vista.poner_capa(sesion.doc, f"field_mesh_{layer}", (malla,))
    except ValueError as e:
        raise error("INVALID_ARGUMENTS", str(e)) from e
    minimo, maximo = sdk_vista.rango_de_campo(malla)
    return {"layer": f"field_mesh_{layer}", "triangles": len(triangles), "min": minimo, "max": maximo}


@herramienta("clear_plugin_overlays", "avanzado", "Borra los dibujos que los plugins dejaron en la vista (todos o los "
             "de uno). No cambia el diseño ni entra en deshacer.", modifica=True, transaccion=False)
def clear_plugin_overlays(sesion, plugin: str | None = None):
    """plugin: ID del plugin; omitido borra los de todos."""
    if not plugin:
        return {"removed": sdk_vista.quitar_capas(sesion.doc)}
    return {"removed": sdk_vista.quitar_capas_de(sesion.doc, plugin)}


@herramienta("drag_plugin_handle", "avanzado", "Lo que escribiría arrastrar un asa propia de un plugin (sdk.AsaPropia) "
             "hasta una medida, sin ventana: devuelve los valores de campo para run_operation o edit_feature. No cambia "
             "el diseño.")
def drag_plugin_handle(sesion, operation: str, field: str, measure: list[float], values: dict | None = None):
    """
    operation: tipo de la operación del plugin (plugin_<id>__<nombre>).
    field: campo de la tarjeta que lleva el asa.
    measure: hasta dónde se arrastra: [mm] sobre una guía «recta», [x, y] mm en una «plano», [grados] en una «giro».
    values: valores de la tarjeta, {campo: valor o expresión}; lo que no se pase usa su valor de fábrica.
    """
    declaracion = sdk.COMANDOS_VISUALES.get(operation)
    if declaracion is None:
        raise error("INVALID_ARGUMENTS", f"No hay una operación de plugin con tarjeta «{operation}».")
    clase, campos = declaracion[:2]
    asa = next((a for k, a in sdk.asas_de(campos) if k == field and isinstance(a, sdk.AsaPropia)), None)
    if asa is None:
        raise error("INVALID_ARGUMENTS", f"«{field}» no tiene un asa propia: su valor se escribe directo.")
    if len(measure) != (2 if asa.guia == "plano" else 1):
        raise error("INVALID_ARGUMENTS", f"En la guía «{asa.guia}», measure lleva {2 if asa.guia == 'plano' else 1}.")
    if sobran := set(values or {}) - {c[0] for c in campos}:
        raise error("INVALID_ARGUMENTS", f"No hay campo «{sorted(sobran)[0]}» en la tarjeta.")
    pedidos = {**clase.PARAMS, **(values or {})}
    tipos = {c[0]: c[2] for c in campos}
    unidades = {"longitud": LONGITUD, "angulo": ANGULO, "escalar": ESCALAR}
    try:
        for clave, tipo in tipos.items():
            if tipo in unidades:
                pedidos[clave] = sesion.doc.parametros.evaluar(str(pedidos[clave]), unidades[tipo])
        escritos = sdk.escrituras_de_asa(asa, field, measure if asa.guia == "plano" else measure[0], pedidos, campos)
    except Exception as exc:          # incluye lo que falle en el código del plugin
        raise error("INVALID_ARGUMENTS", f"No se pudo arrastrar el asa: {exc}") from exc
    sufijos = {"longitud": " mm", "angulo": " deg"}
    return {"writes": {k: x if tipos[k] in ("entero", "deslizador", "rango", "texto", "celdas")
                       else str(round(x, 6)).removesuffix(".0") + sufijos.get(tipos[k], "")
                       for k, x in escritos.items()}}


# claves de un evento sintético y cuántos números lleva cada una (las de la ventana: docs/plugins/README.md)
_NUMEROS_EVENTO = {"pixel": 2, "xy": 2, "punto": 3, "mm_por_pixel": 0, "pasos": 0}
_BOTONES = ("izquierdo", "derecho", "medio")
TIMEOUT_PRUEBA = 300     # segundos que puede tardar `test_plugin` (carga el plugin y corre todos sus casos)


def _detalle_de_entrada(evento, arrastro):
    """El detalle como lo manda la ventana, comprobado: (nombre del evento, detalle)."""
    def malo(motivo):
        return error("INVALID_ARGUMENTS", f"Evento {evento!r}: {motivo}")

    def numeros(valor, n):
        lista = [valor] if n == 0 else valor
        return (isinstance(lista, list) and len(lista) == (n or 1)
                and all(type(x) in (int, float) and math.isfinite(x) for x in lista))

    if not isinstance(evento, dict):
        raise malo("cada evento es un objeto")
    d = {"donde": "vista", "mods": [], **evento}
    if d["donde"] not in ("vista", "boceto") or not isinstance(d["mods"], list):
        raise malo("donde es «vista» o «boceto» y mods una lista")
    if "tecla" in d:
        if not isinstance(d["tecla"], str) or set(d) - {"tecla", "texto", "mods", "repetida", "donde"}:
            raise malo("una tecla lleva tecla («Esc», «A», «Left»…), texto, mods y repetida")
        return "tecla", {"texto": "", "repetida": False, **d}
    if d.get("tipo") not in sdk_entrada.TIPOS:
        raise malo(f"falta tecla o tipo ({', '.join(sdk_entrada.TIPOS)})")
    if sobran := set(d) - {"tipo", "donde", "boton", "mods", "rayo", "clic", "camara", *_NUMEROS_EVENTO}:
        raise malo(f"no hay clave «{sorted(sobran)[0]}»")
    if not all(numeros(d[k], n) for k, n in _NUMEROS_EVENTO.items() if k in d):
        raise malo("pixel, xy y punto son listas de números; mm_por_pixel y pasos, un número")
    if "camara" in d:
        try:
            sdk_vista._camara(d["camara"])
        except ValueError as exc:
            raise malo(str(exc)) from None
    rayo = d.get("rayo")
    if rayo is not None and not (isinstance(rayo, list) and len(rayo) == 2 and all(numeros(v, 3) for v in rayo)):
        raise malo("rayo es [[x, y, z] de origen, [x, y, z] de dirección]")
    sin_boton = d["tipo"] in ("mover", "rueda")
    d = {"boton": None if sin_boton else "izquierdo", "pixel": [0, 0], "mm_por_pixel": 1.0, **d}
    if d["boton"] not in (None, *_BOTONES):
        raise malo(f"boton es {', '.join(_BOTONES)}")
    if d["tipo"] == "soltar":
        d.setdefault("clic", not arrastro)
    return "puntero", d


def _tarjeta_de(sesion, card):
    """La tarjeta que abre `send_plugin_input`: los valores de fábrica más los pedidos, y escribirla los comprueba."""
    from ..sdk_tarjeta import Tarjeta
    if not isinstance(card, dict) or not isinstance(card.get("command"), str) or set(card) - {"command", "values", "accept"} or type(card.get("accept", False)) is not bool:
        raise error("INVALID_ARGUMENTS", "card es {\"command\": ..., \"values\": {...}, \"accept\": true|false}.")
    declaracion = sdk.COMANDOS_VISUALES.get(card["command"])
    if declaracion is None or not hasattr(declaracion[0], "PARAMS") or not declaracion[1]:
        raise error("INVALID_ARGUMENTS", f"No hay una operación o acción de plugin con tarjeta «{card['command']}».")
    clase, campos = declaracion[:2]
    valores = dict(clase.PARAMS)
    tarjeta = Tarjeta(card["command"], campos, clase.PARAMS, valores, sesion.doc, lambda cambios: None)
    try:
        tarjeta.escribir(**(card.get("values") or {}))
    except ValueError as exc:
        raise error("INVALID_ARGUMENTS", str(exc)) from None
    return tarjeta


def _aceptar_tarjeta(sesion, tarjeta):
    """Aceptar la tarjeta: la operación o la acción con sus valores finales, como un solo paso de deshacer."""
    from ..sdk_acciones import Accion
    from . import registro
    clase = sdk.COMANDOS_VISUALES[tarjeta.comando][0]
    pedido = ({"values": tarjeta.valores} if isinstance(clase, Accion)
              else {"type": tarjeta.comando, "params": tarjeta.valores})
    r = registro.llamar(sesion, tarjeta.comando if isinstance(clase, Accion) else "run_operation", pedido)
    if not r["ok"]:
        raise error(r["error_kind"], r["mensaje"], *r["pistas"])
    return r["result"]


@herramienta("send_plugin_input", "avanzado", "Manda a los plugins eventos de puntero o teclado como los de la vista y el "
             "boceto, para probar sin mouse sus manejadores. Con un «presionar» que un plugin se queda, el gesto es suyo "
             "hasta «soltar» y la tecla Esc lo cancela; si queda abierto al final, se cancela. Con `card` abre una tarjeta de "
             "plugin sin ventana: los manejadores la reciben en detalle[\"tarjeta\"] y pueden escribirla.", modifica=True,
             transaccion=False)
def send_plugin_input(sesion, events: list[dict], card: dict | None = None):
    """
    events: en orden; puntero {"tipo": "mover|presionar|arrastrar|soltar|doble_clic|rueda", "donde": "vista|boceto",
        "boton", "mods", "rayo": [origen, dirección], "xy", "punto", "mm_por_pixel", "pasos"} o tecla {"tecla": "Esc"}.
    card: tarjeta abierta para los eventos (SDK 1.42): {"command": operación o acción de plugin con tarjeta
        (plugin_<id>__<nombre>), "values": {campo: valor} sobre los de fábrica, "accept": true la acepta al final (un
        solo paso de deshacer)}. La respuesta trae los valores finales de la tarjeta y su `preview` (SDK 1.72): los
        dibujos y botones flotantes (SDK 1.77) que la `vista` del plugin pintaría con esos valores, o el error de esa función.
    """
    if not 1 <= len(events) <= 500:
        raise error("INVALID_ARGUMENTS", "events lleva de 1 a 500 eventos.")
    arrastro, detalles = False, []
    for evento in events:                   # todos válidos antes de repartir ninguno
        nombre, d = _detalle_de_entrada(evento, arrastro)
        arrastro = (arrastro or d.get("tipo") == "arrastrar") and d.get("tipo") not in ("presionar", "soltar")
        detalles.append((nombre, d))
    tarjeta = _tarjeta_de(sesion, card) if card is not None else None
    reparto = sdk_entrada.Entrada(lambda: tarjeta)
    respuestas = []
    for nombre, d in detalles:
        reclamado = getattr(reparto, nombre)(sesion.doc, d)
        respuestas.append({"claimed": reclamado, "captured_by": reparto.duenio})
    resultado = {"events": respuestas, "cancelled_at_end": reparto.cancelar(sesion.doc),
                 "layers": sorted(sdk_vista.capas(sesion.doc))}
    if tarjeta is not None:
        resultado["card"] = {"command": tarjeta.comando, "values": tarjeta.valores,
                             "next": sdk.SIGUIENTES.get(tarjeta.comando)}
        try:                    # P-544: la previa dibujada que la ventana mostraría con estos valores
            botones, dibujos = tarjeta.vista()
            resultado["card"]["preview"] = {"drawings": [d.a_dict() for d in dibujos], "error": None,
                                            "buttons": [{"text": b.texto, "anchor": list(b.ancla), "set": b.poner} for b in botones]}
        except ValueError as exc:
            resultado["card"]["preview"] = {"drawings": [], "buttons": [], "error": str(exc)}
        if card.get("accept"):
            resultado["accepted"] = _aceptar_tarjeta(sesion, tarjeta)
    return resultado


@herramienta("describe_plugin_card", "avanzado", "Cómo es la tarjeta de un comando de plugin: sus campos con tipo y paso (SDK "
             "1.55: las tarjetas con muchos campos se arman en pasos, de 1 a 4) y el comando que se abre al aceptarla "
             "(`next`, encadenado). Los pasos y el encadenado ordenan la ventana: por MCP y CLI se manda cada comando con "
             "todos sus campos juntos. Cada campo trae `initial_from`: la preferencia del plugin con la que arranca al crear la tarjeta "
             "(SDK 1.84), o null. No cambia el diseño.")
def describe_plugin_card(sesion, command: str):
    """command: operación o acción de plugin con tarjeta (plugin_<id>__<nombre>)."""
    declaracion = sdk.COMANDOS_VISUALES.get(command)
    if declaracion is None or not hasattr(declaracion[0], "PARAMS") or not declaracion[1]:
        raise error("INVALID_ARGUMENTS", f"No hay una operación o acción de plugin con tarjeta «{command}».")
    clase, campos = declaracion[:2]
    pasos = sdk.pasos_de(campos)
    return {"command": command, "title": clase.ETIQUETA, "visible_per_step": sdk.CAMPOS_VISIBLES,
            "fields": [{"key": c[0], "label": c[1], "type": c[2], "step": sdk.partes_campo(c)[3].get("paso"),
                        "initial_from": sdk.partes_campo(c)[3].get("inicial_de")}
                       for c in campos],
            "steps": [{"name": nombre, "fields": claves} for nombre, claves in pasos],
            "next": sdk.SIGUIENTES.get(command)}


@herramienta("answer_plugin_questions", "avanzado", "Deja las respuestas a las preguntas que un plugin le hace a la persona "
             "(sdk.preguntar): cuando el plugin pregunta ese texto, esta sesión contesta sola. Sin esto, una pregunta sin "
             "valor por defecto falla con NEEDS_ANSWER diciendo qué se preguntó. Reemplaza las anteriores; sin answers, las borra.",
             modifica=False)
def answer_plugin_questions(sesion, answers: dict | None = None):
    """answers: {texto de la pregunta: la opción que se contesta}; vacío o ausente borra las respuestas."""
    answers = answers or {}
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in answers.items()):
        raise error("INVALID_ARGUMENTS", "answers es {pregunta: opción}, las dos en texto.")
    sesion.respuestas_plugins = dict(answers)
    return {"answers": dict(sesion.respuestas_plugins)}


@herramienta("get_plugin_settings", "avanzado", "Lee las preferencias de un plugin activo o la configuración de "
             "un plugin nativo: clave, etiqueta, valor, valor por defecto, tipo (bool, int, float, str, secret, list o "
             "folder) y ayuda; una lista trae además `choices`. Un secreto nunca se muestra: el valor es «********» "
             "si hay uno guardado.")
def get_plugin_settings(sesion, plugin: str):
    """plugin: ID del plugin (p. ej. 'mediciones'); list_plugins lo muestra."""
    return _preferencias(plugin)


@herramienta("set_plugin_settings", "avanzado", "Cambia preferencias de un plugin activo o la configuración de un "
             "plugin nativo. Cada valor debe tener el tipo de su valor por defecto (una lista, una de sus opciones; una "
             "carpeta, una que exista o vacío); se guardan para los próximos usos. Mandar «********» a un secreto lo deja igual.")
def set_plugin_settings(sesion, plugin: str, values: dict):
    """plugin: ID del plugin activo o nativo.
    values: {clave: valor}, p. ej. {"margen": 2.5, "avisar": true}."""
    if plugin in sdk_gestor_nativo.instalados():
        try:
            sdk_gestor_nativo.guardar_config(plugin, values)
        except ValueError as exc:
            raise error("INVALID_ARGUMENTS", str(exc)) from None
        return _preferencias_nativas(plugin)
    _plugin(plugin)
    try:
        sdk.guardar_preferencias(plugin, values)
    except ValueError as exc:
        raise error("INVALID_ARGUMENTS", str(exc)) from None
    return _preferencias(plugin)


def _id_de_plugin(plugin):
    if not sdk._id_valido(plugin):
        raise error("INVALID_ARGUMENTS", f"«{plugin}» no es un id de plugin.", "list_plugins muestra los ids.")


@herramienta("get_plugin_data", "avanzado", "Lee lo que un plugin guardó dentro del archivo, en el documento o en un "
             "cuerpo, y el número de formato de esos datos (`version`; 1 si el archivo no trae número). Anda aunque el "
             "plugin no esté instalado.")
def get_plugin_data(sesion, plugin: str = "", body: str | None = None):
    """
    plugin: id del plugin; vacío devuelve solo qué plugins tienen datos guardados (con body, en ese cuerpo).
    body: id o nombre del cuerpo; sin él, los datos del documento.
    """
    doc = sesion.doc
    cid = None if body is None else sesion.cuerpo(body).id
    if not plugin:
        return {"plugins": sorted(p for p, de in doc.datos_plugins.items() if cid is None or cid in de.get("cuerpos", {}))}
    _id_de_plugin(plugin)
    cargado = sdk.CARGADOS.get(plugin)
    return {"plugin": plugin, "body": cid, "data": doc.datos_de_plugin(plugin, cid),
            "bodies_with_data": sorted(doc.datos_plugins.get(plugin, {}).get("cuerpos", {})),
            "version": doc.formato_de_datos_de_plugin(plugin),
            "current_version": None if cargado is None else cargado._datos_version}


@herramienta("set_plugin_data", "avanzado", "Guarda datos de un plugin dentro del archivo, en el documento o en un "
             "cuerpo: reemplaza los que había y {} los borra. Es un paso de deshacer.", modifica=True)
def set_plugin_data(sesion, plugin: str, data: dict, body: str | None = None):
    """
    plugin: id del plugin dueño de los datos (no hace falta que esté instalado).
    data: objeto JSON de hasta 1 MiB; {} borra lo guardado.
    body: id o nombre del cuerpo; sin él, los datos van en el documento.
    """
    _id_de_plugin(plugin)
    cid = None if body is None else sesion.cuerpo(body).id
    sdk.fijar_datos(sesion.doc, plugin, data, cid)
    return {"plugin": plugin, "body": cid, "data": sesion.doc.datos_de_plugin(plugin, cid),
            "version": sesion.doc.formato_de_datos_de_plugin(plugin)}


@herramienta("migrate_plugin_data", "avanzado", "Pasa los datos que un plugin cargado guardó en el archivo al formato "
             "actual del plugin (sus @migrar_datos encadenadas), en un solo paso de deshacer. Al abrir un archivo ya "
             "se hace solo; sirve si el plugin se activó después. Lo que ya está al día no figura en `plugins`.",
             modifica=True)
def migrate_plugin_data(sesion, plugin: str = ""):
    """
    plugin: id del plugin; vacío revisa todos los que tienen datos en el archivo.
    """
    if plugin:
        _id_de_plugin(plugin)
    hechos = sdk.migrar_datos_del_documento(sesion.doc, solo=plugin or None)
    for nombre, info in hechos.items():
        if info["state"] != "migrated":
            sesion.avisar(info["message"])
    return {"plugins": hechos, "migrated": sorted(n for n, i in hechos.items() if i["state"] == "migrated")}


@herramienta("check_plugin_package", "avanzado", "Revisa un paquete de plugin (.whl o .omplugin) sin importar ni "
             "ejecutar su código: dice su ID y su punto de entrada o sus tareas, o por qué Archivo › Administrar plugins lo rechazaría. "
             "En un .whl, `touches` dice qué toca (lee, cambia el diseño, archivos, internet, otros programas): "
             "sale de leer su código, no es un límite. Devuelve `sha256` del archivo: `install_native_plugin` y "
             "`update_native_plugin` lo exigen, así se instala justo lo que se revisó.")
def check_plugin_package(sesion, path: str):
    """path: ruta del archivo .whl o .omplugin."""
    ruta = Path(path)
    if not ruta.is_file():
        raise error("FILE_NOT_FOUND", f"No existe el archivo {path}")
    huella = sdk_aprobaciones.huella(ruta)
    if ruta.suffix.lower() == ".omplugin":
        datos = _nativo(sdk_paquetes_nativos.inspeccionar, ruta, sdk._id_valido)
        return {"id": datos["id"], "version": datos["version"], "kind": "native", "sha256": huella,
                "tasks": sorted(datos.get("tasks", {})), "permissions": sorted(datos["permissions"]), "valid": True,
                "publisher": firmas.estado_firma(datos),
                **({"self_tests": datos["self_tests"]} if "self_tests" in datos else {}),
                **({"python_engines": datos["python_engines"]} if "python_engines" in datos else {}),
                **({"dependencies": datos["dependencies"]} if "dependencies" in datos else {})}
    try:
        punto = sdk_paquetes.inspeccionar(ruta, sdk.GRUPO_ENTRADA, sdk._id_valido,
                                          avisar=lambda aviso: sesion.avisar(" — ".join(aviso)))
    except Exception as exc:
        raise error("INVALID_PLUGIN_PACKAGE", str(exc) or type(exc).__name__) from None
    return {"id": punto.name, "entry_point": punto.value, "valid": True, "sha256": huella,
            "touches": sdk_permisos.permisos_paquete(ruta)}


@herramienta("test_plugin", "avanzado", "Prueba un plugin .whl (o su carpeta) con casos de un archivo JSON: entrada, resultado "
             "esperado, volumen o caja envolvente. Lo carga en una carpeta de datos temporal (no toca lo instalado) y aprueba "
             "solo lee, cambia, datos y eventos: nunca archivos, red ni programas. Con strict falla si algo que el plugin "
             "ofrece no tiene caso. Formato en docs/plugins/README.md › «Probar un plugin».")
def test_plugin(sesion, path: str, cases: str, strict: bool = False):
    """
    path: ruta del .whl, o de la carpeta del plugin (con pyproject.toml).
    cases: ruta del archivo JSON con los casos.
    strict: si es true, falla cuando una herramienta, acción u operación del plugin no tiene caso.
    """
    path, cases = os.path.abspath(path), os.path.abspath(cases)     # B-2119: la prueba se lanza en otra carpeta
    for ruta in (path, cases):
        if not Path(ruta).exists():
            raise error("FILE_NOT_FOUND", f"No existe {ruta}")
    # En otro proceso: probar cambia el estado global de `sdk` y no debe tocar el de esta sesión.
    pedido = ["--cli"] if getattr(sys, "frozen", False) else ["-m", "omnicad.cli"]
    try:
        corrida = subprocess.run([sys.executable, *pedido, "plugin-test", str(path), str(cases), "--json",
                                  *(["--strict"] if strict else [])], capture_output=True, timeout=TIMEOUT_PRUEBA,
                                 cwd=Path(__file__).resolve().parents[2], env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired:
        raise error("OPERATION_FAILED", f"La prueba pasó de {TIMEOUT_PRUEBA} s y se cortó.") from None
    except OSError as exc:
        raise error("OPERATION_FAILED", f"No se pudo lanzar la prueba: {exc}") from None
    try:
        return json.loads(corrida.stdout.decode("utf-8"))["result"]
    except (ValueError, KeyError):
        motivo = corrida.stderr.decode("utf-8", errors="replace").strip().splitlines()
        raise error("INVALID_ARGUMENTS", motivo[-1] if motivo else "La prueba no devolvió un informe.") from None


@herramienta("get_plugin_capabilities", "avanzado", "Qué ofrece esta OmniCAD a los plugins: la versión del SDK y cada capacidad "
             "opcional (paneles vivos, trabajos largos, macros…) con true o false. Un plugin la consulta con "
             "`sdk.ofrece(\"nombre\")` para degradarse en vez de exigir una versión y no cargar.")
def get_plugin_capabilities(sesion):
    return {"sdk_version": sdk.VERSION_SDK, "capabilities": sdk.capacidades()}


@herramienta("list_plugin_showcase", "avanzado", "La vitrina de plugins: los oficiales de ejemplo (con el enlace de su release "
             "cuando ya está publicada), el tema de GitHub «omnicad-plugin» donde se encuentran los de la comunidad y "
             "los pasos para publicar uno propio. Solo informa: no usa la red ni instala nada.")
def list_plugin_showcase(sesion):
    return sdk_vitrina.vitrina()


@herramienta("download_plugin", "avanzado", "Baja un plugin (.whl o .omplugin) de una release de GitHub a una carpeta temporal y "
             "lo revisa sin ejecutarlo, como `check_plugin_package`. Solo https y solo github.com, con tope de tamaño. "
             "NO lo instala ni lo activa: la persona lo instala en Archivo › Administrar plugins (con su diálogo de permisos y firma) o "
             "con `install_native_plugin` y el `sha256` que devuelve acá.")
def download_plugin(sesion, url: str):
    """url: enlace https://github.com/<dueño>/<repo>/releases/download/<etiqueta>/<archivo>.whl (o .omplugin)."""
    try:
        ruta = sdk_descarga.descargar(url)
    except sdk_descarga.ErrorDescarga as exc:
        raise error("DOWNLOAD_FAILED", str(exc)) from None
    return {"path": str(ruta), **check_plugin_package(sesion, str(ruta)),
            "next": "La persona lo instala en Archivo › Administrar plugins; no se instaló ni se activó"}


def _firma_instalada(nombre):
    """P-516: estado de la firma de la rueda instalada (None si no es una rueda local: un paquete de pip no se firma así)."""
    rueda = sdk.carpeta_datos() / "plugins" / f"{nombre}.whl"
    return sdk_firmas_whl.estado_de(rueda) if rueda.is_file() else None


def _rueda_de(path):
    rueda = Path(path)
    if not rueda.is_file() or not rueda.name.endswith("-py3-none-any.whl"):
        raise error("FILE_NOT_FOUND", f"No hay un paquete .whl en {path}")
    return rueda


@herramienta("create_plugin_signing_key", "avanzado", "Crea la clave privada con la que se firman los plugins .whl "
             "(Ed25519, archivo .pem solo para su dueño) y devuelve la clave pública para compartir. Guardala FUERA del "
             "repositorio del plugin; no pisa un archivo que ya exista. La firma es opcional.")
def create_plugin_signing_key(sesion, output: str):
    """output: ruta del archivo .pem de la clave privada, p. ej. ~/.omnicad/firma_plugins.pem."""
    try:
        publica = sdk_firmas_whl.generar_clave(Path(output).expanduser())
    except FileExistsError:
        raise error("INVALID_ARGUMENTS", f"Ya existe {output}: no se pisa una clave.") from None
    except (OSError, ImportError) as exc:
        raise error("INVALID_ARGUMENTS", f"No se pudo crear la clave: {exc}") from None
    return {"path": output, "public_key": publica, "fingerprint": sdk_firmas_whl.huella(publica)}


@herramienta("sign_plugin", "avanzado", "Firma un paquete .whl: escribe «<paquete>.whl.sig» al lado, con la firma de su "
             "sha256. Quien instala el paquete (con su .sig al lado) ve si lo firmó una clave de confianza; cambiar el "
             ".whl después de firmarlo invalida la firma y no se instala. La firma es opcional.")
def sign_plugin(sesion, path: str, key: str, publisher: str):
    """
    path: el paquete .whl a firmar (lo que arma pack_plugin).
    key: archivo .pem de la clave privada (create_plugin_signing_key).
    publisher: nombre con el que se presenta quien firma (hasta 100 letras); no se verifica.
    """
    rueda = _rueda_de(path)
    try:
        resultado = sdk_firmas_whl.firmar(rueda, Path(key).expanduser(), publisher)
    except (ValueError, OSError, ImportError) as exc:
        raise error("INVALID_ARGUMENTS", f"No se pudo firmar: {exc}") from None
    return {**resultado, "publisher": publisher}


@herramienta("verify_plugin_signature", "avanzado", "Dice si un paquete .whl está firmado y si la firma cierra: sin firma "
             "(unsigned), de un firmante de confianza (trusted), de uno desconocido (untrusted) o rota (invalid). No instala nada.")
def verify_plugin_signature(sesion, path: str):
    """path: el paquete .whl; su «.whl.sig» tiene que estar al lado."""
    return sdk_firmas_whl.estado_de(_rueda_de(path))


@herramienta("list_plugin_signers", "avanzado", "Lista los firmantes de confianza de esta PC: de quién se acepta la firma de "
             "un plugin como «de confianza». No cambia qué plugins corren ni sus permisos.")
def list_plugin_signers(sesion):
    """Sin parámetros."""
    return {"signers": sdk_firmas_whl.claves_confiables()}


@herramienta("trust_plugin_signer", "avanzado", "NO suma nada: confiar en un firmante lo decide la persona en Preferencias › "
             "Firmantes de confianza (o Archivo › Administrar plugins › Firmantes…), no un agente. list_plugin_signers muestra la lista.")
def trust_plugin_signer(sesion, public_key: str, name: str):
    """
    public_key: la clave pública del firmante (64 letras hexadecimales).
    name: cómo se llamaría el firmante en la lista.
    """
    raise error("USER_ACTION_REQUIRED", "La persona lo hace en Preferencias › Firmantes de confianza.",
                "Pasale la clave pública y el nombre; verify_plugin_signature dice qué clave firmó un paquete.")


@herramienta("untrust_plugin_signer", "avanzado", "NO quita nada: sacar a un firmante de la lista lo decide la persona en "
             "Preferencias › Firmantes de confianza. list_plugin_signers muestra la lista.")
def untrust_plugin_signer(sesion, fingerprint: str):
    """fingerprint: la huella del firmante (la que muestra list_plugin_signers)."""
    raise error("USER_ACTION_REQUIRED", "La persona lo hace en Preferencias › Firmantes de confianza.")


@herramienta("pack_plugin", "avanzado", "Arma el paquete .whl instalable de un plugin desde su carpeta con "
             "pyproject.toml, sin pip ni red, y lo valida como al instalarlo.")
def pack_plugin(sesion, folder: str, output: str | None = None):
    """folder: carpeta del plugin, con pyproject.toml y el módulo omnicad_plugin_<id>.
    output: carpeta donde dejar el .whl; por defecto, <folder>/dist."""
    carpeta = Path(folder)
    if not carpeta.is_dir():
        raise error("FILE_NOT_FOUND", f"No existe la carpeta {folder}")
    try:
        ruta = sdk_paquetes.empaquetar(carpeta, Path(output) if output else carpeta / "dist", sdk.GRUPO_ENTRADA,
                                       sdk._id_valido)
    except (ValueError, OSError) as exc:
        raise error("INVALID_PLUGIN_PACKAGE", str(exc) or type(exc).__name__) from None
    punto = sdk_paquetes.inspeccionar(ruta, sdk.GRUPO_ENTRADA, sdk._id_valido)
    return {"path": str(ruta), "id": punto.name, "next": "Archivo › Administrar plugins › Instalar plugin y marcarlo (si ya estaba activado: Actualizar)"}


@herramienta("reload_plugin", "avanzado", "Vuelve a cargar un plugin ya activado (.whl, o .omplugin con tarjeta) sin cerrar OmniCAD, para probar un "
             "cambio de su código, y recalcula sus pasos. Si el código nuevo no carga, queda la versión de antes. No "
             "instala ni autoriza.", modifica=True, transaccion=False)
def reload_plugin(sesion, plugin: str):
    """plugin: ID del plugin activado (list_plugins)."""
    if sesion.doc._transacciones:
        raise error("INVALID_ARGUMENTS", "«reload_plugin» no se puede usar dentro de execute_code ni de una acción.")
    try:
        if sesion.recargar_plugin is not None:       # con ventana: también pone al día menús, cinta y pestañas
            return sesion.recargar_plugin(plugin)
        resultado = sdk_recarga.recargar(plugin, {op.TIPO for op in sesion.doc.operaciones})
    except (ValueError, OSError) as exc:
        raise error("PLUGIN_RELOAD_FAILED", str(exc)) from None
    sesion.doc.recargar_plugin(plugin)
    return resultado


@herramienta("fire_plugin_timers", "avanzado", "Corre los temporizadores de los plugins (@plugin.temporizador) que ya les "
             "toca, o todos con force=true: la ventana los dispara sola cada segundo; sin ventana (MCP, CLI) un agente "
             "los llama acá. El primer llamado arranca el reloj de cada uno. Devuelve cuántos corrieron.",
             modifica=True)
def fire_plugin_timers(sesion, force: bool = False):
    """force: corre todos ahora, sin esperar su intervalo."""
    return {"fired": sdk.latido(sesion.doc, forzar=force)}


@herramienta("install_native_plugin", "avanzado", "Instala un plugin nativo .omplugin (motores de Windows o Linux "
             "fuera de proceso) sin ejecutarlo. Hace falta el `sha256` que dio `check_plugin_package` (o `download_plugin`) "
             "sobre ese mismo archivo: si el archivo cambió, no instala nada. Queda inactivo hasta que la persona lo "
             "autorice en Archivo › Administrar plugins.")
def install_native_plugin(sesion, path: str, sha256: str):
    """path: ruta del archivo .omplugin.
    sha256: hash que devolvió check_plugin_package sobre este archivo (64 caracteres hexadecimales)."""
    resultado = _nativo(sdk_gestor_nativo.instalar, path, _sha256(sha256))
    return {**resultado, "granted": False, "next": "La persona lo autoriza en Archivo › Administrar plugins"}


@herramienta("update_native_plugin", "avanzado", "Reemplaza la versión de un plugin nativo instalado, con el `sha256` "
             "que dio `check_plugin_package` sobre el archivo nuevo (si cambió, no toca nada). Si algo falla "
             "queda la anterior entera; la versión nueva vuelve a pedir la autorización de la persona.")
def update_native_plugin(sesion, plugin: str, path: str, sha256: str):
    """plugin: ID del plugin nativo instalado; list_plugins lo muestra en native_plugins.
    path: ruta del .omplugin nuevo, con el mismo ID.
    sha256: hash que devolvió check_plugin_package sobre el archivo nuevo (64 caracteres hexadecimales)."""
    resultado = _nativo(sdk_gestor_nativo.actualizar, plugin, path, _sha256(sha256))
    return {**resultado, "granted": False, "next": "La persona lo autoriza en Archivo › Administrar plugins"}


@herramienta("uninstall_native_plugin", "avanzado", "Quita un plugin nativo: borra su paquete, sus archivos y su "
             "autorización. No toca proyectos ni otros plugins.")
def uninstall_native_plugin(sesion, plugin: str):
    """plugin: ID del plugin nativo instalado."""
    _nativo(sdk_gestor_nativo.desinstalar, plugin)
    sdk_vista.quitar_capas_de(sesion.doc, plugin)      # B-2153: sin el plugin, sus dibujos no quedan
    return {"id": plugin, "removed": True}


# --- P-268 etapa 3b: tareas de plugins nativos. Las mismas para el Asistente, el MCP, la CLI y la tarjeta de la ventana
# (todas usan `sdk_tareas_nativas`). Ninguna concede: sin la autorización de la persona, la tarea no arranca.
def _tarea(funcion, *args, **kwargs):
    try:
        return funcion(*args, **kwargs)
    except ControlesNoDisponibles:
        raise error("NATIVE_UNAVAILABLE", sdk_aislamiento_nativo.SIN_LINUX) from None
    except LookupError as exc:
        raise error("NOT_FOUND", str(exc), "get_plugin_task sin job lista los trabajos guardados.") from None
    except PermissionError as exc:
        raise error("PLUGIN_NOT_GRANTED", str(exc)) from None
    except RuntimeError as exc:
        raise error("TASK_NOT_READY", str(exc)) from None
    except datos_nativos.SalidaDemasiadoGrande as exc:
        raise error("OUTPUT_TOO_LARGE", str(exc), "Exportalo con get_plugin_task_result.") from None
    except ValueError as exc:
        if str(exc).startswith("No disponible:"):
            raise error("NATIVE_UNAVAILABLE", str(exc)) from None
        raise error("INVALID_ARGUMENTS", str(exc), "list_plugin_tasks muestra los puertos y argumentos.") from None
    except OSError as exc:
        raise error("OPERATION_FAILED", str(exc) or type(exc).__name__) from None


@herramienta("list_plugin_tasks", "avanzado", "Lista las tareas de los plugins nativos instalados: sus puertos "
             "de entrada y salida, argumentos, límites y si se pueden correr y aplicar.")
def list_plugin_tasks(sesion, plugin: str | None = None):
    """plugin: ID de un plugin nativo para ver solo sus tareas; vacío, todas."""
    instalados = sdk_gestor_nativo.instalados()
    if plugin is not None and plugin not in instalados:
        raise error("NOT_FOUND", f"El plugin nativo {plugin} no está instalado", "list_plugins muestra los instalados.")
    lista = []
    for nombre, registro in instalados.items():
        if plugin not in (None, nombre):
            continue
        manifiesto, concedido = registro["manifest"], sdk_gestor_nativo.concedido(nombre)
        for clave, tarea in manifiesto.get("tasks", {}).items():
            entradas, salidas = puertos.puertos(tarea)
            lista.append({"plugin": nombre, "task": clave, "title": tarea["title"], "input": tarea.get("input"),
                          "output": tarea.get("output"), "inputs": entradas, "outputs": salidas,
                          "args": tarea.get("args", {}),
                          **({"gpu": tarea["gpu"]} if "gpu" in tarea else {}),
                          "limits": sdk_paquetes_nativos.limites_efectivos(tarea), "granted": concedido,
                          "can_run": concedido and sdk_gestor_nativo.disponible(),
                          "can_apply": concedido and any(
                              sdk_paquetes_nativos.REGISTRO_FORMATOS[s["format"]]["aplicable"]
                              and "aplicar_resultados" in manifiesto["permissions"]
                              or s.get("apply") == "parameters" and "parametros" in manifiesto["permissions"]
                              for s in salidas.values()),
                          "unavailable_reason": None if sdk_gestor_nativo.disponible() else
                          sdk_gestor_nativo.motivo_no_disponible(), **python.metadatos(manifiesto, tarea.get("engine")),
                          **dependencias.metadatos(manifiesto, tarea.get("engine"))})
    return {"tasks": lista}


@herramienta("start_plugin_task", "avanzado", "Lanza una tarea de un plugin nativo autorizado sobre una copia de los "
             "cuerpos o datos elegidos y devuelve con el id del trabajo; get_plugin_task dice cómo va. El motor corre "
             "fuera de OmniCAD con límites de tiempo, memoria y disco. En la CLI usá `omnicad plugin-task`, que espera.")
def start_plugin_task(sesion, plugin: str, task: str, bodies: list[str] | None = None, args: dict | None = None,
                      inputs: dict[str, list[str] | dict] | None = None, sequential: bool = False,
                      use_cache: bool = False):
    """plugin: ID del plugin nativo (list_plugin_tasks).
    task: ID de la tarea dentro del plugin.
    bodies: cuerpos (id o nombre) para una tarea de un solo puerto de entrada.
    args: valores de los argumentos de la tarea ({nombre: valor}); los que faltan van con su valor por defecto.
    inputs: mapa puerto → lista de cuerpos, {"file": "ruta"}, {"parameters": true} o {"job": "ID", "output": "puerto"} para enlazar una salida lista del mismo formato; no se combina con bodies.
    sequential: esperar turno exclusivo, sin otros motores simultáneos.
    use_cache: reusar resultado idéntico solo si determinista y sin efectos externos."""
    if type(sequential) is not bool:
        raise error("INVALID_ARGUMENTS", "Sequential debe ser booleano")
    if type(use_cache) is not bool:
        raise error("INVALID_ARGUMENTS", "Use_cache debe ser booleano")
    tarea = ((sdk_gestor_nativo.instalados().get(plugin) or {}).get("manifest", {}).get("tasks", {}).get(task))
    if tarea is None:
        raise error("INVALID_ARGUMENTS", "No existe la tarea del plugin", "Consultá list_plugin_tasks.")
    if inputs is not None and bodies is not None:
        raise error("INVALID_ARGUMENTS", "Elegí bodies o inputs, no ambos", "Consultá list_plugin_tasks.")
    # `al_deshacer` solo lo arma el puente en vivo: ahí la herramienta corre en el hilo de la ventana (B-1081).
    iniciar = tareas.iniciar_sin_esperar if getattr(sesion, "al_deshacer", None) else tareas.iniciar
    if inputs is not None or "inputs" in tarea:
        declarados, _ = puertos.puertos(tarea)
        try:
            elegidos = puertos.validar_seleccion(declarados, bodies, inputs)
        except ValueError as exc:
            raise error("INVALID_ARGUMENTS", str(exc), f"Puertos válidos: {', '.join(declarados) or 'ninguno'}") from None
        entradas = {n: valor if declarados[n].get("source") or enlaces.es_enlace(valor)
                    else [sesion.cuerpo(ref) for ref in valor] for n, valor in elegidos.items()}
        opciones = {"entradas": entradas, **({"exclusivo": True} if sequential else {}),
                    **({"usar_cache": True} if use_cache else {})}
        if any(declarados[n].get("source") == "parameters" for n in entradas):
            opciones["documento"] = sesion.doc
        t = _tarea(iniciar, plugin, task, args, **opciones)
    else:
        cuerpos = [sesion.cuerpo(ref) for ref in bodies or []]
        t = _tarea(iniciar, plugin, task, args, cuerpos,
                   **({"exclusivo": True} if sequential else {}), **({"usar_cache": True} if use_cache else {}))
    return t.datos()


@herramienta("get_plugin_task", "avanzado", "Estado de un trabajo de plugin nativo: en_cola, corriendo, revisando, listo, "
             "fallido, cancelado, interrumpido, no_recuperable o el tope que pasó, incluidos los trabajos guardados.")
def get_plugin_task(sesion, job: str | None = None):
    """job: id que devolvió start_plugin_task; vacío, trabajos activos y guardados."""
    if job is None:
        return {"jobs": [t.datos() for t in tareas.trabajos()]}
    return _tarea(tareas.trabajo, job).datos()


@herramienta("retry_plugin_task", "avanzado", "Vuelve a correr un trabajo guardado con sus entradas originales, "
             "si conserva la versión y configuración autorizadas. Crea otro ID; no modifica el documento.")
def retry_plugin_task(sesion, job: str):
    """job: ID del trabajo guardado."""
    # En vivo corre en el hilo de la ventana: no esperar el arranque (B-1082).
    repetir = tareas.repetir_sin_esperar if getattr(sesion, "al_deshacer", None) else tareas.repetir
    return _tarea(repetir, job).datos()


@herramienta("cancel_plugin_task", "avanzado", "Cancela un trabajo de plugin nativo: corta el motor de esta sesión y todos sus "
             "procesos; conserva las entradas guardadas. El documento no cambia.")
def cancel_plugin_task(sesion, job: str, wait: bool = True):
    """job: id del trabajo.
    wait: esperar (hasta 10 s) a que el motor quede cortado antes de volver."""
    t = _tarea(tareas.cancelar, job)
    if wait:
        t.esperar(10)
    return t.datos()


@herramienta("get_plugin_job", "avanzado", "Cómo va un trabajo largo de un plugin Python (`@plugin.trabajo`, SDK 1.43): "
             "running, done, cancelled o failed, con el avance de 0 a 1, un texto corto y, si terminó, su resultado. "
             "Sin job, lista los trabajos de esta sesión de la app. No modifica el documento.")
def get_plugin_job(sesion, job: str | None = None):
    """job: id que devolvió la herramienta del trabajo («plugin:3»); vacío, todos."""
    if job is None:
        return {"jobs": trabajos_py.consultar("lista")}
    return _trabajo_py("estado", job)


@herramienta("cancel_plugin_job", "avanzado", "Cancela un trabajo largo de un plugin Python: el trabajo corta en su "
             "próximo aviso de avance. El documento no cambia.")
def cancel_plugin_job(sesion, job: str, wait: bool = True):
    """job: id del trabajo («plugin:3»).
    wait: esperar (hasta 5 s) a que el trabajo corte antes de volver."""
    return _trabajo_py("cancelar", job, 5.0 if wait else 0.0)


def _trabajo_py(accion, job, espera=0.0):
    try:
        return trabajos_py.consultar(accion, job, espera)
    except KeyError:
        raise error("NOT_FOUND", f"No hay un trabajo «{job}».", "get_plugin_job sin job lista los trabajos.") from None


def _resumen_salida(salida):
    resultado = salida["resultado"]
    if isinstance(resultado, datos_nativos.Datos):
        return dict(resultado.resumen)
    malla = isinstance(resultado, tareas.ml.Malla)
    caja = resultado.caja() if malla else tareas.geo.caja_envolvente(resultado)
    solidos = [] if malla else tareas.geo.solidos(resultado)
    datos = {"kind": "mesh" if malla else "solid" if solidos else "surface",
             "bbox": [list(caja[0]), list(caja[1])] if caja else None, "bytes": salida["bytes"]}
    if malla:
        datos["triangles"] = len(resultado.caras)
        if salida["format"] == "3mf":
            import numpy as np

            datos["objects"] = int(np.unique(resultado.grupos).size)
    else:
        datos.update(bodies=len(solidos) or 1, faces=len(tareas.geo.caras(resultado)))
    return datos


@herramienta("get_plugin_task_result", "avanzado", "Describe las salidas revisadas de una tarea lista, exporta una "
             "(.step, .stl, .3mf, .brep, .json, .csv, .gcode, .vtk o .vtu) y/o aplica las elegidas en UN paso de deshacer según sus permisos.", modifica=True)
def get_plugin_task_result(sesion, job: str, apply: bool = False, export_path: str | None = None,
                           name: str | None = None, outputs: list[str] | None = None, output: str | None = None):
    """job: id del trabajo, en estado listo.
    apply: agregar las salidas al documento.
    export_path: ruta .step/.stl/.3mf/.brep/.json/.csv/.gcode/.vtk/.vtu para exportar.
    name: nombre del paso al aplicar; si falta, título de la tarea.
    outputs: puertos a aplicar; si falta, todos los resultados aplicables.
    output: puerto a exportar; obligatorio con export_path si hay varias salidas."""
    t = _tarea(tareas.trabajo, job)
    salidas = _tarea(tareas.resultados_listos, t)
    datos = {"job": job, "outputs": {n: {"format": s["format"], "label": s["label"], "summary": _resumen_salida(s)}
                                      for n, s in salidas.items()},
             **gpu.datos_dispositivo(getattr(t, "ejecucion", None))}
    estado = t.datos() if hasattr(t, "datos") else {}
    if estado.get("cache_hit"):
        datos.update(cache_hit=True, cache_source=estado["cache_source"])
    if len(salidas) == 1:
        resumen = next(iter(datos["outputs"].values()))["summary"]
        if "kind" in resumen:
            datos.update(kind=resumen["kind"], bbox=resumen["bbox"])
    if outputs is not None and not apply:
        raise error("INVALID_ARGUMENTS", "Outputs requiere apply")
    aplicables = {n for n, s in salidas.items() if sdk_paquetes_nativos.REGISTRO_FORMATOS[s["format"]]["aplicable"]
                  or s["format"] == "json" and tareas.aplicacion_salida(t, n) == "parameters"}
    elegidas = [n for n in salidas if n in aplicables] if outputs is None else outputs
    if apply and (not elegidas or len(set(elegidas)) != len(elegidas) or set(elegidas) - aplicables):
        raise error("INVALID_ARGUMENTS", "Salidas a aplicar inválidas", f"Puertos válidos: {', '.join(salidas)}")
    if output is not None and export_path is None:
        raise error("INVALID_ARGUMENTS", "Output requiere export_path")
    if export_path is not None:
        _tarea(tareas.resultado_listo, t, output)
        datos["exported"] = str(_tarea(tareas.exportar_resultado, job, export_path, output))
    if apply:
        datos["steps"] = {}
        for n in elegidas:
            aplicado = _tarea(tareas.aplicar_trabajo, sesion.doc, job,
                              name or (t.titulo if len(salidas) == 1 else salidas[n]["label"]), n)
            if isinstance(aplicado, dict):
                datos.setdefault("parameters", {})[n] = aplicado["parameters"]
            else:
                datos["steps"][n] = aplicado.id
        if len(elegidas) == 1 and elegidas[0] in datos["steps"]:
            datos["step"] = datos["steps"][elegidas[0]]
    return datos


@herramienta("read_plugin_task_output", "avanzado", "Lee datos validados de un trabajo listo: JSON de hasta 1 MiB "
             "o páginas de CSV, G-code, VTK y VTU. Los datos mayores se pueden exportar.")
def read_plugin_task_output(sesion, job: str, output: str, offset: int = 0, limit: int = 100,
                            field: str | None = None):
    """job: id del trabajo listo.
    output: nombre del puerto JSON, CSV, G-code, VTK o VTU.
    offset: índice de la primera fila o renglón (desde 0; en CSV no cuenta el encabezado).
    limit: cantidad máxima de filas (1 a 1000). En JSON no se usa paginación.
    field: campo de VTK/VTU; si falta, devuelve los puntos [x,y,z]."""
    t = _tarea(tareas.trabajo, job)
    resultado = _tarea(tareas.resultado_listo, t, output)
    if not isinstance(resultado, datos_nativos.Datos):
        raise error("INVALID_ARGUMENTS", "La salida no es de datos")
    es_rejilla = resultado.formato in ("vtk", "vtu")
    if field is not None:
        if not es_rejilla:
            raise error("INVALID_ARGUMENTS", "Field requiere una rejilla")
        if field not in resultado.rejilla().campos:
            nombres = list(resultado.rejilla().campos)
            raise error("INVALID_ARGUMENTS", "Campo desconocido", f"Campos válidos: {', '.join(nombres)}")
    valor = _tarea(resultado.leer, offset, limit, field)
    datos = {"job": job, "output": output, "format": resultado.formato,
             **gpu.datos_dispositivo(getattr(t, "ejecucion", None))}
    if resultado.formato == "json":
        datos["value"] = valor
    elif resultado.formato == "gcode":
        datos.update(offset=offset, lines=valor, total=resultado.resumen["lines"])
    elif es_rejilla:
        rejilla = resultado.rejilla()
        asociacion = "point" if field is None else rejilla.campos[field].asociacion
        total = len(rejilla.puntos) if asociacion == "point" else len(rejilla.tipos)
        datos.update(offset=offset, rows=valor, total=total, association=asociacion)
        if field is not None:
            datos["field"] = field
    else:
        datos.update(offset=offset, rows=valor, total=resultado.resumen["rows"], header=resultado.resumen["header"])
    return datos


@herramienta("get_native_isolation_status", "avanzado", "Comprueba si se pueden ejecutar motores nativos aislados. "
             "No ejecuta código de plugins ni modifica el documento.")
def get_native_isolation_status(sesion):
    return sdk_aislamiento_nativo.estado_aislamiento()


@herramienta("diagnose_native_plugin", "avanzado", "Comprueba los archivos de un plugin nativo instalado y, si está "
             "autorizado, ejecuta sus autopruebas declaradas. No cambia el documento ni autoriza plugins.")
def diagnose_native_plugin(sesion, plugin: str, engine: str | None = None, run: bool = True):
    """plugin: ID de un plugin nativo instalado.
    engine: motor a comprobar; si falta, todos.
    run: false revisa solo los archivos; true también ejecuta las pruebas autorizadas."""
    return _tarea(diagnostico.diagnosticar, plugin, engine, ejecutar=run)


@herramienta("visualize_plugin_data", "avanzado", "Prepara un mapa de color VTK/VTU o gráfico CSV sin modificar el "
             "documento. Lee un puerto de un trabajo listo o un archivo de datos. Puede guardar una vista SVG nueva.")
def visualize_plugin_data(sesion, job: str | None = None, output: str | None = None, path: str | None = None,
                          field: str | None = None, projection: str = "iso", x_column: int | None = None,
                          y_column: int | None = None, limit: int = 2000, svg_path: str | None = None):
    """job: ID de un trabajo listo; se usa junto con output (alternativa a path).
    output: nombre del puerto de salida del trabajo que se visualiza.
    path: archivo CSV, VTK o VTU a visualizar (alternativa a job y output).
    field: nombre exacto del escalar a colorear en un VTK o VTU.
    projection: vista del mapa de color: iso, xy, xz o yz.
    x_column: índice de la columna X de un CSV, desde cero; si falta, se usa el número de fila.
    y_column: índice de la columna Y de un CSV, desde cero; si falta, se usa la primera columna.
    limit: máximo de muestras a dibujar, de 1 a 5000.
    svg_path: ruta de un archivo .svg nuevo donde guardar la vista; no sobrescribe uno existente."""
    from .. import sdk_visualizacion_nativa as visualizacion

    if path is not None and job is None and output is None:
        ruta = Path(path)
        formato = ruta.suffix.lower()[1:]
        if formato not in ("csv", "vtk", "vtu"):
            raise error("INVALID_ARGUMENTS", "Elegí CSV, VTK o VTU")
        resultado = _tarea(datos_nativos.leer_datos, ruta, formato)
    elif path is None and job is not None and output is not None:
        resultado = _tarea(tareas.resultado_listo, _tarea(tareas.trabajo, job), output)
    else:
        raise error("INVALID_ARGUMENTS", "Elegí archivo o trabajo y puerto")
    modelo = _tarea(visualizacion.visualizar, resultado, field=field, projection=projection,
                    x_column=x_column, y_column=y_column, limit=limit)
    if svg_path is not None:
        if Path(svg_path).exists():
            raise error("FILE_EXISTS", f"Ya existe el archivo: {svg_path}", "Elegí otro nombre para la vista.",
                        "La vista no sobrescribe archivos existentes.", "Para regenerarla, borrá el .svg anterior.")
        modelo["exported"] = str(_tarea(visualizacion.exportar_svg, modelo, svg_path))
    return modelo


@herramienta("get_native_publisher_status", "avanzado", "Muestra la firma y huella del publicador declarado de un "
             "plugin instalado. Una firma válida no certifica la identidad ni autoriza el plugin.")
def get_native_publisher_status(sesion, plugin: str):
    """plugin: ID del plugin nativo instalado."""
    if plugin not in sdk_gestor_nativo.instalados():
        raise error("NOT_FOUND", "Plugin nativo no instalado")
    return _nativo(sdk_gestor_nativo.estado_publicador, plugin)



@herramienta("start_plugin_optimization", "avanzado",
             "Optimiza argumentos de una tarea nativa usando las entradas de un trabajo guardado. "
             "Devuelve un ID; las corridas conservan sus resultados sin modificar el documento.")
def start_plugin_optimization(sesion, job: str, grid: dict, output: str, metric: str,
                              direction: str = "min", max_runs: int = 20, max_seconds: int = 300,
                              use_cache: bool = False):
    """job: ID de un trabajo base repetible.
    grid: mapa argumento a lista de valores; producto cartesiano acotado.
    output: puerto de salida JSON.
    metric: clave numérica de primer nivel del JSON.
    direction: min o max.
    max_runs: máximo de corridas, de 1 a 50.
    max_seconds: tiempo total, de 1 a 3600 segundos, incluida la cola.
    use_cache: reusar resultados solo si determinista y sin efectos externos."""
    return _tarea(optimizacion.iniciar, job, grid, output, metric, direction, max_runs, max_seconds, use_cache)


@herramienta("get_plugin_optimization", "avanzado",
             "Consulta el informe de optimización, filas parciales y mejor candidato. Vacío lista los informes.")
def get_plugin_optimization(sesion, optimization: str | None = None):
    """optimization: ID de optimización; vacío, todos los informes guardados."""
    if optimization is None:
        return {"optimizations": _tarea(optimizacion.listar)}
    return _tarea(optimizacion.consultar, optimization)


@herramienta("cancel_plugin_optimization", "avanzado",
             "Solicita cancelar una optimización de esta sesión; conserva corridas y resultados anteriores.")
def cancel_plugin_optimization(sesion, optimization: str):
    """optimization: ID de optimización."""
    return _tarea(optimizacion.cancelar, optimization)

@herramienta("get_plugin_python_runtimes", "avanzado",
             "Consulta los intérpretes Python incluidos en un plugin nativo, sin ejecutar ni conceder permisos.")
def get_plugin_python_runtimes(sesion, plugin: str):
    """plugin: ID del plugin nativo instalado (list_plugins)."""
    registro = sdk_gestor_nativo.instalados().get(plugin)
    if registro is None:
        raise error("NOT_FOUND", f"El plugin nativo {plugin} no está instalado")
    manifiesto = registro["manifest"]
    return {"plugin": plugin, "platform": manifiesto["platform"],
            "python_engines": manifiesto.get("python_engines", {}),
            "granted": sdk_gestor_nativo.concedido(plugin), "executed": False}



@herramienta("get_plugin_dependencies", "avanzado",
             "Consulta bibliotecas y dependencias científicas declaradas por motor de un plugin, sin ejecutar.")
def get_plugin_dependencies(sesion, plugin: str):
    """plugin: ID del plugin nativo instalado (list_plugins)."""
    registro = sdk_gestor_nativo.instalados().get(plugin)
    if registro is None:
        raise error("NOT_FOUND", f"El plugin nativo {plugin} no está instalado")
    manifiesto = registro["manifest"]
    return {"plugin": plugin, "platform": manifiesto["platform"],
            "dependencies": manifiesto.get("dependencies", {}),
            "granted": sdk_gestor_nativo.concedido(plugin), "executed": False}
