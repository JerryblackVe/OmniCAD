"""P-447 · Macros (SDK 1.36): grabás lo que hacés en el timeline y queda como un botón propio, sin escribir código. Sin Qt.

Una macro es DATO, no código: una copia de los pasos que creaste (`Operacion.a_dict`), con algunas medidas elegidas
como campos de la tarjeta. Vive en `macros.json` (carpeta de datos de la app) y se carga como un plugin interno de ID
`macros`: cada macro es una acción `plugin_macros__<nombre>` (cinta UTILIDADES › COMPLEMENTOS, MCP y CLI). Al correrla
se agregan los mismos pasos al timeline (con ids nuevos y las referencias entre ellos reapuntadas) en UN paso de deshacer.

Límite honesto: lo que un paso recibió de afuera de la grabación (un cuerpo o una cara que ya existía) se vuelve a usar tal
cual; si ya no está, la macro falla con el motivo y no deja nada a medias. Las macros no ejecutan código: solo repiten pasos
nativos o de plugins que ya están instalados."""
import copy
import json
import logging
import re

from . import carpeta_datos

_LOG = logging.getLogger(__name__)
ID = "macros"                        # ID del plugin interno (las herramientas se llaman plugin_macros__<nombre>)
ARCHIVO = "macros.json"
TOPE_MACROS = 50
TOPE_PASOS = 40
TOPE_CAMPOS = 15
TOPE_BYTES = 1 << 20
_CLAVES_PASO = ("tipo", "id", "nombre", "suprimida", "params", "boceto")
_TIPOS_CAMPO = ("longitud", "angulo", "escalar")
_ID_PASO = re.compile(r"(?<![A-Za-z0-9_])op(\d+)(?![0-9])")
_UNIDAD_ANGULO = re.compile(r"deg|°|rad", re.I)
_UNIDAD_LONGITUD = re.compile(r"\d\s*[A-Za-z]")   # «10 mm»: un número con su unidad; «ancho» o «3» van como escalar


def ruta():
    return carpeta_datos() / ARCHIVO


def _exigir(condicion, mensaje):
    if not condicion:
        raise ValueError(mensaje)


def _valido_json(valor, profundidad=0):
    """Solo JSON puro (dict, list, str, número, bool, None) y poco profundo: es un archivo que puede venir de otro."""
    if profundidad > 40:
        return False
    if isinstance(valor, dict):
        return all(isinstance(k, str) and _valido_json(v, profundidad + 1) for k, v in valor.items())
    if isinstance(valor, list):
        return all(_valido_json(v, profundidad + 1) for v in valor)
    return valor is None or isinstance(valor, (str, int, float, bool))


def validar(nombre, macro):
    """Lanza ValueError con qué corregir si la macro no sirve; devuelve la macro limpia (solo las claves conocidas)."""
    from . import sdk
    _exigir(sdk._id_valido(nombre), f"Nombre de macro inválido «{nombre}»: minúsculas, números y _, hasta 24 letras")
    _exigir(isinstance(macro, dict), f"Macro «{nombre}»: tiene que ser un objeto")
    titulo, icono = macro.get("titulo"), macro.get("icono", "caja")
    _exigir(isinstance(titulo, str) and 1 <= len(titulo.strip()) <= 60, f"Macro «{nombre}»: el título lleva de 1 a 60 letras")
    _exigir(sdk._icono_valido(icono), f"Macro «{nombre}»: icono inválido")
    pasos = macro.get("pasos")
    _exigir(isinstance(pasos, list) and 1 <= len(pasos) <= TOPE_PASOS, f"Macro «{nombre}»: de 1 a {TOPE_PASOS} pasos")
    limpios = []
    for n, paso in enumerate(pasos, 1):
        _exigir(isinstance(paso, dict) and isinstance(paso.get("tipo"), str) and isinstance(paso.get("id"), str)
                and isinstance(paso.get("params"), dict), f"Macro «{nombre}», paso {n}: le falta tipo, id o params")
        limpio = {k: copy.deepcopy(paso[k]) for k in _CLAVES_PASO if k in paso}
        _exigir(_valido_json(limpio), f"Macro «{nombre}», paso {n}: datos que no son JSON")
        limpios.append(limpio)
    _exigir(len({p["id"] for p in limpios}) == len(limpios), f"Macro «{nombre}»: pasos con el mismo id")
    campos = macro.get("campos", [])
    _exigir(isinstance(campos, list) and len(campos) <= TOPE_CAMPOS, f"Macro «{nombre}»: hasta {TOPE_CAMPOS} medidas")
    claves, listos = set(), []
    for c in campos:
        _exigir(isinstance(c, dict) and isinstance(c.get("clave"), str) and c["clave"] not in claves
                and isinstance(c.get("etiqueta"), str) and c["etiqueta"].strip() and c.get("tipo") in _TIPOS_CAMPO
                and type(c.get("paso")) is int and 0 <= c["paso"] < len(limpios) and isinstance(c.get("param"), str)
                and _hoja(limpios[c["paso"]]["params"], c["param"])[0] is not None and type(c.get("defecto")) in (str, int, float),
                f"Macro «{nombre}»: una medida está mal armada ({c.get('clave') if isinstance(c, dict) else c!r})")
        claves.add(c["clave"])
        listos.append({k: c[k] for k in ("clave", "etiqueta", "tipo", "paso", "param", "defecto")})
    return {"titulo": titulo.strip(), "icono": icono, "pasos": limpios, "campos": listos}


def leer():
    """{nombre: macro} de lo guardado; lo que no sirve se ignora (con el motivo en el log). Nunca lanza."""
    try:
        with ruta().open(encoding="utf-8") as archivo:
            datos = json.loads(archivo.read(TOPE_BYTES + 1))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        _LOG.exception("No se pudieron leer las macros")
        return {}
    macros = datos.get("macros") if isinstance(datos, dict) else None
    if not isinstance(macros, dict):
        return {}
    salida = {}
    for nombre, macro in list(macros.items())[:TOPE_MACROS]:
        try:
            salida[nombre] = validar(nombre, macro)
        except ValueError as e:
            _LOG.warning("Se ignora una macro: %s", e)
    return salida


def guardar(macros):
    """Reemplaza el archivo de macros (atómico). ValueError si alguna no sirve o son demasiadas."""
    from . import sdk
    _exigir(len(macros) <= TOPE_MACROS, f"Hasta {TOPE_MACROS} macros")
    limpias = {n: validar(n, m) for n, m in macros.items()}
    texto = json.dumps({"version": 1, "macros": limpias}, ensure_ascii=False)
    _exigir(len(texto.encode("utf-8")) <= TOPE_BYTES, "Las macros pesan demasiado (tope 1 MiB)")
    sdk._escribir_json(ruta(), {"version": 1, "macros": limpias})


def activas():
    """{ID: macros} si hay alguna guardada (el plugin interno se carga solo entonces); si no, {}."""
    macros = leer()
    return {ID: macros} if macros else {}


# ------------------------------------------------------------------ grabar
def iniciar(doc):
    """Empieza a grabar en `doc`: lo que se agregue al timeline desde ahora va a la macro."""
    doc._macro_inicio = {o.id for o in doc.operaciones}


def grabando(doc):
    return getattr(doc, "_macro_inicio", None) is not None


def cancelar(doc):
    doc._macro_inicio = None


def pasos_grabados(doc):
    """Ids de los pasos creados desde `iniciar`, en orden del timeline."""
    inicio = getattr(doc, "_macro_inicio", None)
    if inicio is None:
        raise ValueError("No se está grabando: empezá con «Grabar macro»")
    return [o.id for o in doc.operaciones if o.id not in inicio]


def _hoja(params, ruta):
    """(contenedor, clave) de la ruta «tramos.1.largo» dentro de `params` (lista o dict); (None, None) si no existe."""
    *camino, ultima = ruta.split(".")
    actual = params
    for parte in camino:
        try:
            actual = actual[int(parte)] if isinstance(actual, list) else actual[parte]
        except (KeyError, IndexError, ValueError, TypeError):
            return None, None
    try:
        clave = int(ultima) if isinstance(actual, list) else ultima
        actual[clave]                                   # noqa: B018 (solo comprueba que existe)
    except (KeyError, IndexError, ValueError, TypeError):
        return None, None
    return actual, clave


def _tipo_campo(valor):
    texto = str(valor)
    if _UNIDAD_ANGULO.search(texto):
        return "angulo"
    return "longitud" if _UNIDAD_LONGITUD.search(texto) else "escalar"


def desde_pasos(doc, ids, titulo, icono="caja"):
    """La macro (sin guardar) que repite los pasos `ids` del timeline; las medidas de cada paso quedan como campos."""
    from .timeline.operaciones import OpCongelada
    _exigir(ids, "No hay nada que grabar: hacé algo en el timeline primero")
    por_id = {o.id: o for o in doc.operaciones}
    pasos, campos = [], []
    for n, i in enumerate(ids):
        _exigir(i in por_id, f"No existe el paso «{i}»")
        op = por_id[i]
        _exigir(not isinstance(op, OpCongelada), f"«{op.nombre}» está congelado (falta su plugin): no se puede grabar")
        d = op.a_dict()
        paso = {k: d[k] for k in _CLAVES_PASO if k in d}
        pasos.append(paso)
        quien = getattr(op, "ETIQUETAS", {}).get(paso["params"].get("forma"), op.ETIQUETA)   # «Cilindro», no «Primitiva»
        for k in op.claves_macro():        # las medidas del paso (una primitiva las declara aquí, no en EXPRESIONES)
            contenedor, clave = _hoja(paso["params"], k)
            valor = None if contenedor is None else contenedor[clave]
            if type(valor) in (str, int, float) and str(valor).strip() and len(campos) < TOPE_CAMPOS:
                etiqueta = f"{quien}: {op.rotulo_macro(k)}"
                if any(c["etiqueta"] == etiqueta for c in campos):          # dos cajas: se distinguen por su paso
                    etiqueta += f" (paso {n + 1})"
                campos.append({"clave": f"p{n + 1}_{k}", "etiqueta": etiqueta, "tipo": _tipo_campo(valor),
                               "paso": n, "param": k, "defecto": valor})
    return {"titulo": titulo, "icono": icono, "pasos": pasos, "campos": campos}


def terminar(doc, nombre, titulo, icono="caja"):
    """Cierra la grabación, guarda la macro `nombre` (reemplaza una igual) y la devuelve."""
    macro = desde_pasos(doc, pasos_grabados(doc), titulo, icono)
    macros = leer()
    macros[nombre] = macro
    guardar(macros)
    cancelar(doc)
    return validar(nombre, macro)


def nombre_libre(titulo, existentes):
    """Un nombre de macro válido sacado del título («Caja alta» → «caja_alta»), sin repetir los `existentes`."""
    import unicodedata
    base = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "_", base.lower()).strip("_")
    base = (base if base[:1].isalpha() else f"m_{base}") if base else "macro"
    base = base[:20].rstrip("_")
    nombre, n = base, 1
    while nombre in existentes:
        n += 1
        nombre = f"{base}_{n}"
    return nombre


# ------------------------------------------------------------------ correr
def _reapuntar(paso, nuevos):
    """Copia del paso con los ids de los pasos de la macro cambiados por los nuevos, también dentro de las referencias
    («op5.c1», «op5_f2»…). Los ids que no son de la macro (algo que ya existía) quedan igual."""
    texto = json.dumps(paso, ensure_ascii=False)
    return json.loads(_ID_PASO.sub(lambda m: nuevos.get(m.group(0), m.group(0)), texto))


def correr(macro, sesion, valores, nombre=""):
    """Agrega al timeline de `sesion` los pasos de la macro con las medidas de `valores`. Quien llama lo envuelve en una
    transacción: si un paso falla no queda nada. Devuelve {"steps": [ids nuevos]}."""
    from .api.errores import error
    from .timeline.documento import ErrorDocumento
    from .timeline.operaciones import ErrorOperacion, operacion_desde_dict
    doc = sesion.doc
    nuevos = {p["id"]: doc.nuevo_id() for p in macro["pasos"]}
    creados = []
    for n, original in enumerate(macro["pasos"]):
        paso = _reapuntar(original, nuevos)
        paso["id"] = nuevos[original["id"]]
        for c in macro["campos"]:
            if c["paso"] == n and c["clave"] in valores:
                contenedor, clave = _hoja(paso["params"], c["param"])
                if contenedor is not None:
                    contenedor[clave] = valores[c["clave"]]
        try:
            doc.agregar(operacion_desde_dict(paso))
        except (ErrorDocumento, ErrorOperacion) as e:
            raise error("OPERATION_FAILED", f"Macro «{nombre or macro['titulo']}», paso {n + 1} ({original.get('nombre')}): "
                        f"{getattr(e, 'mensaje', e)}") from e
        creados.append(paso["id"])
    return {"steps": creados}


# ------------------------------------------------------------------ plugin interno
def plugin_de(macros):
    """El `sdk.Plugin` interno `macros`: una acción (botón con tarjeta) por macro."""
    from . import sdk
    plugin = sdk.Plugin(sdk.VERSION_API, sdk_minimo="1.36", descripcion="Tus macros: pasos grabados como botones.")
    for nombre, macro in macros.items():
        campos = tuple((c["clave"], c["etiqueta"], c["tipo"]) for c in macro["campos"])
        defectos = {c["clave"]: c["defecto"] for c in macro["campos"]}
        ayuda = f"Macro grabada: repite {len(macro['pasos'])} paso(s) del timeline."

        def funcion(sesion, valores, macro=macro, nombre=nombre):
            return correr(macro, sesion, valores, nombre)

        plugin.accion(nombre, macro["titulo"], campos, icono=macro["icono"], ayuda=ayuda, valores=defectos)(funcion)
    return plugin
