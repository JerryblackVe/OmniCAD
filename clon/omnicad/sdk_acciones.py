"""P-400 · Acciones de plugin: una tarjeta sin paso de timeline que usa las herramientas de la app. Sin Qt.

Lo que hace una acción es UN paso de deshacer y, si una llamada falla, no queda nada a medias."""
import os
import sys
from contextlib import suppress
from copy import deepcopy

# Cambian de documento o manejan ellas el deshacer: dentro de una acción romperían el «un solo deshacer».
NO_EN_TRANSACCION = frozenset({"undo", "redo", "new_document", "open_document", "open_example", "recover_document",
                               "open_document_tab", "switch_document_tab", "close_document_tab"})
_EXPRESIONES = ("longitud", "angulo", "escalar")


class Accion:
    """Lo que la tarjeta y los catálogos necesitan de una acción (ocupa el lugar de la clase de operación)."""

    viva, botones = False, ()      # SDK 1.89

    def __init__(self, titulo, funcion, campos, valores):
        self.ETIQUETA, self.funcion, self.campos = titulo, funcion, campos
        self.PARAMS = dict(valores)
        self.EXPRESIONES = tuple(c[0] for c in campos if c[2] in _EXPRESIONES)


def llamar(sesion, nombre, args=None):
    """Llama una herramienta de la app (las del MCP y la CLI) desde un plugin y devuelve su resultado; si falla,
    lanza `omnicad.api.errores.ErrorAPI`. `sdk.llamar(sesion, "create_sketch", {"plane": "XY"})`."""
    from .api import registro
    from .api.errores import ErrorAPI, error
    from .timeline.documento import CalculoDiferido
    if nombre in NO_EN_TRANSACCION and sesion.doc._transacciones:
        raise error("INVALID_ARGUMENTS", f"«{nombre}» no se puede usar dentro de una acción: cambia de documento o "
                    "mueve el deshacer.")
    try:
        r = registro.llamar(sesion, nombre, args)
    except CalculoDiferido as pendiente:       # la ventana lo calcula aparte y repite la acción entera
        sesion.diferido = pendiente
        raise
    if not r["ok"]:
        raise ErrorAPI(r["error_kind"], r["mensaje"], r["pistas"])
    return r["result"]


def ejecutar(accion, sesion, valores):
    """Corre la función de la acción. Quien llama la envuelve en una transacción."""
    from .sdk import _abrir_elegidos
    from .sdk_aislamiento_nativo import olvidar_archivos
    sesion.diferido = None
    creados = _abrir_elegidos(accion.campos, valores, getattr(accion, "plugin", None))       # B-1220: ya con todos los valores comprobados
    try:
        return accion.funcion(sesion, valores)
    except BaseException:
        for ruta in creados:                       # el archivo vacío que se creó para que el plugin lo escribiera
            with suppress(OSError):
                if os.path.getsize(ruta) == 0:
                    os.remove(ruta)
                    if sys.platform == "linux":        # B-2109: en Windows el permiso se va con el archivo
                        olvidar_archivos(accion.plugin, ruta)
        raise
    finally:
        if sesion.diferido is not None:        # aunque el plugin lo haya atrapado: sin esto quedaría a medias
            raise sesion.diferido


def valores_de(accion, pedidos, estado):
    """Los valores con los que corre una acción llamada por MCP o CLI: los de fábrica más los pedidos, comprobados
    campo por campo (la tarjeta ya los comprueba al elegirlos)."""
    from .api.errores import error
    from .sdk import _COLOR, _campos_visibles, _texto_condicion, celdas_validas, repetible_valido, _permitir_archivo, _ruta_de_archivo, _rutas_de_archivos, motivos_deshabilitado, partes_campo, resolver_seleccion
    pedidos = dict(pedidos or {})
    boton = pedidos.pop("boton", "") if getattr(accion, "viva", False) else ""
    validos = [clave for clave, _texto in getattr(accion, "botones", ()) if clave != "deshacer"]
    if boton not in ("", *validos):
        raise error("INVALID_ARGUMENTS", f"Botón desconocido: {boton!r}.",
                    f"Botones: {', '.join(validos) or 'ninguno'}. Para deshacer está la herramienta «undo».")
    if sobran := set(pedidos) - set(accion.PARAMS):
        raise error("INVALID_ARGUMENTS", f"La acción no tiene el campo «{sorted(sobran)[0]}».",
                    f"Campos: {', '.join(accion.PARAMS)}.")
    valores = {**deepcopy(accion.PARAMS), **deepcopy(pedidos)}
    visibles = _campos_visibles(accion.campos, valores)
    grises = motivos_deshabilitado(accion.campos, valores)
    for campo in accion.campos:
        clave, etiqueta, tipo, extras = partes_campo(campo)
        if tipo == "calculado":
            continue
        x = valores[clave]
        if clave not in visibles:     # como en la tarjeta: lo que no se ve corre con su valor de fábrica
            if x != accion.PARAMS[clave]:
                raise error("INVALID_ARGUMENTS", f"«{etiqueta}» ({clave}) no se usa con estos valores: va solo si "
                            f"{_texto_condicion(extras['visible_si'])}.")
            continue
        if clave in grises:           # en gris en la tarjeta: tampoco se puede cambiar por acá
            if x != accion.PARAMS[clave]:
                raise error("INVALID_ARGUMENTS", f"«{etiqueta}» ({clave}) está deshabilitado: {grises[clave]}.")
            continue
        if tipo == "casilla":
            ok = type(x) is bool
        elif tipo == "texto":
            ok = isinstance(x, str)
        elif tipo == "entero":
            ok = type(x) is int and extras.get("minimo", 0) <= x <= extras.get("maximo", 100000)
        elif tipo == "opciones":
            ok = isinstance(x, str) and x in extras["opciones"]
        elif tipo in _EXPRESIONES:
            ok = type(x) in (str, int, float)
        elif tipo == "color":
            ok = isinstance(x, str) and bool(_COLOR.fullmatch(x))
        elif tipo == "deslizador":
            tipos = (int, float) if extras.get("decimales") else (int,)
            ok = type(x) in tipos and extras["minimo"] <= x <= extras["maximo"]
        elif tipo == "rango":
            tipos = (int, float) if extras.get("decimales") else (int,)
            ok = (isinstance(x, (tuple, list)) and len(x) == 2 and all(type(n) in tipos for n in x)
                  and extras["minimo"] <= x[0] <= x[1] <= extras["maximo"])
        elif tipo == "repetible":
            try:
                valores[clave], ok = repetible_valido(x, extras), True
            except ValueError as exc:
                raise error("INVALID_ARGUMENTS", f"{exc} ({clave}).") from exc
        elif tipo == "celdas":
            try:
                valores[clave], ok = celdas_validas(x, extras["columnas"], extras["filas"]), True
            except ValueError as exc:
                raise error("INVALID_ARGUMENTS", f"{exc} ({clave}).") from exc
        elif tipo == "archivo" and extras.get("modo") == "varios":
            ok = isinstance(x, list) and (x != [] or extras.get("opcional", False))
            if ok and x:
                try:
                    valores[clave] = _rutas_de_archivos(x, etiqueta)
                except ValueError as exc:
                    raise error("INVALID_ARGUMENTS", f"{exc} ({clave}).") from exc
                for ruta in valores[clave]:
                    _permitir_archivo(ruta)
        elif tipo == "archivo":
            ok = isinstance(x, str) and (x != "" or extras.get("opcional", False))
            if ok and x:
                try:
                    valores[clave] = _ruta_de_archivo(x, extras.get("modo", "abrir"), etiqueta)
                except ValueError as exc:
                    raise error("INVALID_ARGUMENTS", f"{exc} ({clave}).") from exc
                _permitir_archivo(valores[clave])     # P-424: los pasos que cree la acción pueden leerlo
        elif not x:
            ok = extras.get("opcional", False)
        elif tipo == "cuerpo":
            ok = isinstance(x, str) and x in estado.cuerpos
        elif tipo == "cuerpos":
            ok = isinstance(x, list) and all(isinstance(c, str) and c in estado.cuerpos for c in x)
        else:
            resolver_seleccion(x, estado, tipo)      # lanza si la referencia no existe o no es de ese tipo
            ok = True
        if not ok:
            raise error("INVALID_ARGUMENTS", f"Valor inválido o sin elegir en «{etiqueta}» ({clave}): {x!r}.")
    if getattr(accion, "viva", False):
        valores["boton"] = boton
    return valores


def descripcion(accion, ayuda):
    """Lo que ve un agente: la ayuda y cada campo con su tipo y su valor de fábrica."""
    from .sdk import _nota_campo, partes_campo
    campos = [f"{clave} ({_nota_campo(tipo, extras)}, {accion.PARAMS[clave]!r})"
              for clave, _etiqueta, tipo, extras in map(partes_campo, accion.campos) if tipo != "calculado"]
    texto = f"{ayuda.strip().rstrip('.')}. Un solo paso de deshacer."
    if botones := [clave for clave, _texto in accion.botones if clave != "deshacer"]:
        campos.append(f"boton ({' | '.join(botones)}; vacío = solo aplicar los campos)")
    return f"{texto} Campos de values: {'; '.join(campos)}." if campos else texto


def herramienta_de_accion(accion):
    """La función que se registra en el catálogo MCP/CLI."""
    def accion_plugin(sesion, values: dict | None = None):
        """
        values: valores de la tarjeta, {campo: valor}; lo que no se pase usa su valor de fábrica. En un campo de cara o
            arista vale el id de find_faces / find_edges.
        """
        values = _ids_a_referencias(accion, sesion, values)
        return {"result": ejecutar(accion, sesion, valores_de(accion, values, sesion.doc.estado_final))}
    accion_plugin.accion = accion      # B-1320: el anfitrión mira sus campos «archivo» antes de dejar pasar la llamada
    return accion_plugin


def _ids_a_referencias(accion, sesion, pedidos):
    """SDK 1.23: cambia «Cuerpo1/F6» por la referencia que guarda la tarjeta (el tipo lo comprueba `valores_de`)."""
    from .api import selectores as sl
    from .sdk import partes_campo, tipos_seleccion
    pedidos = dict(pedidos or {})
    for clave, _etiqueta, tipo, _extras in map(partes_campo, accion.campos):
        seleccion, x = tipos_seleccion(tipo), pedidos.get(clave)
        textos = [x] if isinstance(x, str) else x
        if seleccion and isinstance(textos, list) and textos and all(isinstance(t, str) and sl.es_id(t)
                                                                     for t in textos):
            refs = [sl.referencia(*sl.resolver_id(sesion, t)) for t in textos]
            pedidos[clave] = refs if seleccion[1] else refs[0]
    return pedidos
