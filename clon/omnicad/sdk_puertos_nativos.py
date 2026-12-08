"""P-273: contrato de puertos y rutas de las tareas nativas, sin Qt ni geometría."""
import re
import stat
from pathlib import Path

from . import sdk_enlaces_nativos as enlaces

TOPE_PUERTOS = 8
RESERVADOS = ("entrada", "salida")
_TOPE_TEXTO = 1000
_NOMBRE = re.compile(r"[a-z][a-z0-9_]{0,31}\Z")
_DISPOSITIVOS = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
                 *(f"lpt{i}" for i in range(1, 10))}
_MARCADOR = re.compile(r"\{([a-z][a-z0-9_]*)\}\Z")


def _exigir(condicion, mensaje):
    if not condicion:
        raise ValueError(mensaje)


def _claves(objeto, obligatorias, opcionales=(), que="manifiesto"):
    """Claves exactas: una desconocida es rechazo, en cualquier nivel."""
    _exigir(isinstance(objeto, dict) and set(obligatorias) <= set(objeto) <= {*obligatorias, *opcionales},
            f"Claves inválidas en {que}")


def _texto(valor, tope=_TOPE_TEXTO):
    return isinstance(valor, str) and 0 < len(valor) <= tope and "\x00" not in valor


def puertos(tarea):
    """Forma interna común. Los puertos antiguos conservan varios cuerpos por archivo."""
    if "inputs" in tarea or "outputs" in tarea:
        return ({n: {"required": True, "multiple": False, **p} for n, p in tarea["inputs"].items()},
                {n: {"required": True, **p} for n, p in tarea["outputs"].items()})
    entrada, salida = tarea["input"], tarea["output"]
    return ({"entrada": {"format": entrada, "label": "Cuerpos", "required": True, "multiple": True}} if entrada else {},
            {"salida": {"format": salida, "label": "Resultado", "required": True}} if salida else {})


def validar_puertos(tarea, permisos, formatos, formato_manifiesto=2):
    """Valida el contrato de formato 2; formatos es {formato: permiso}. No modifica el manifiesto."""
    usados = set(RESERVADOS) | set(tarea.get("args", {}))
    for direccion in ("inputs", "outputs"):
        grupo = tarea.get(direccion)
        _exigir(isinstance(grupo, dict) and len(grupo) <= TOPE_PUERTOS, "Cantidad de puertos inválida")
        for nombre, puerto in grupo.items():
            _exigir(isinstance(nombre, str) and _NOMBRE.fullmatch(nombre) and nombre not in usados | _DISPOSITIVOS,
                    "Nombre de puerto inválido o repetido")
            usados.add(nombre)
            opcionales = ("required", "multiple") if direccion == "inputs" else ("required",)
            formato = puerto.get("format") if isinstance(puerto, dict) else None
            _exigir(isinstance(formato, str) and formato in formatos, "Formato de puerto desconocido")
            es_dato = formato_manifiesto >= 3 and formatos[formato] == "datos"
            obligatorias = ("format", "label")
            extras = ()
            if es_dato and direccion == "inputs":
                obligatorias += ("source",)
                opcionales = ("required",)
            elif es_dato and direccion == "outputs" and formato == "json":
                extras = ("apply",)
            _claves(puerto, obligatorias, opcionales + extras, "un puerto")
            if es_dato and direccion == "inputs":
                fuentes = ("file", "parameters") if formato == "json" else ("file",)
                _exigir(puerto["source"] in fuentes, f"Fuente inválida: {nombre}")
            if "apply" in puerto:
                _exigir(puerto["apply"] == "parameters", f"Aplicación inválida: {nombre}")
            _exigir(formatos[formato] in permisos, "Falta permiso para el formato del puerto")
            _exigir(_texto(puerto["label"], 60), "Etiqueta de puerto inválida")
            _exigir(all(type(puerto[k]) is bool for k in opcionales if k in puerto), "Opción de puerto inválida")
    return puertos(tarea)


def validar_seleccion(entradas, cuerpos=None, seleccion=None):
    """Resuelve el atajo de un puerto y comprueba cardinalidad antes de exportar."""
    if seleccion is not None and cuerpos is not None:
        raise ValueError("Elegí bodies o inputs, no ambos")
    if cuerpos is not None:
        if len(entradas) != 1:
            raise ValueError("Bodies requiere un único puerto de entrada")
        seleccion = {next(iter(entradas)): cuerpos}
    if seleccion is None:
        seleccion = {}
    _exigir(isinstance(seleccion, dict), "Entradas inválidas")
    _exigir(set(seleccion) <= entradas.keys(), "Puerto de entrada desconocido")
    elegidos = {}
    for nombre, puerto in entradas.items():
        valor = seleccion.get(nombre)
        if enlaces.es_enlace(valor):
            elegidos[nombre] = enlaces.validar(valor, puerto)
            continue
        fuente = puerto.get("source")
        if fuente is not None:
            if nombre not in seleccion:
                _exigir(not puerto["required"], f"Falta entrada: {nombre}")
                continue
            valor = seleccion[nombre]
            if fuente == "file":
                _exigir(isinstance(valor, dict) and set(valor) == {"file"}
                        and isinstance(valor["file"], str) and bool(valor["file"].strip())
                        and "\x00" not in valor["file"], f"Archivo inválido: {nombre}")
            else:
                _exigir(isinstance(valor, dict) and set(valor) == {"parameters"}
                        and valor["parameters"] is True, f"Parámetros inválidos: {nombre}")
            elegidos[nombre] = valor
            continue
        valores = seleccion.get(nombre, [])
        _exigir(isinstance(valores, list), "Los cuerpos deben ser una lista")
        _exigir(not puerto["required"] or valores, "Falta una entrada obligatoria")
        _exigir(puerto["multiple"] or len(valores) <= 1, "El puerto admite un solo cuerpo")
        if valores:
            elegidos[nombre] = valores
    return elegidos


def rutas(trabajo, tarea, extensiones):
    """Rutas de puertos declarados. El formato 1 conserva exactamente sus nombres de archivo."""
    trabajo = Path(trabajo).absolute()
    entradas, salidas = puertos(tarea)
    antigua = "inputs" not in tarea

    def grupo(puertos_grupo, direccion):
        return {n: trabajo / (f"{n}.{extensiones[p['format']]}" if antigua else
                              f"{direccion}/{n}.{extensiones[p['format']]}")
                for n, p in puertos_grupo.items()}

    return grupo(entradas, "entrada"), grupo(salidas, "salida")


def resolver_comando(comando, valores, opcionales=()):
    """Solo sustituye tokens completos; omite un puerto opcional ausente, nunca un argumento desconocido."""
    resultado = []
    for token in comando:
        marcador = _MARCADOR.fullmatch(token)
        if marcador:
            nombre = marcador[1]
            if nombre not in valores and nombre in opcionales:
                continue
            _exigir(nombre in valores, "Marcador no declarado o sin valor")
            resultado.append(str(valores[nombre]))
        else:
            _exigir(not re.search(r"[{}]", token), "Marcador inválido")
            resultado.append(token)
    return resultado


def _es_enlace(estado):
    return stat.S_ISLNK(estado.st_mode) or bool(getattr(estado, "st_file_attributes", 0) & 0x400)


def comprobar_salida(trabajo, ruta, puerto, tope):
    """Después de terminar el motor, comprueba existencia exacta, tipo y tamaño antes de leer.

    Rechaza enlaces, reparse points y enlaces duros; no sustituye el aislamiento del motor.
    La raíz es privada del gestor y la ruta la construye rutas(), no el paquete.
    """
    trabajo, ruta = Path(trabajo).absolute(), Path(ruta).absolute()
    partes = ruta.relative_to(trabajo).parts
    _exigir(len(partes) in (1, 2) and ".." not in partes, "Ruta de salida inválida")
    actual = trabajo
    estado = actual.lstat()
    _exigir(not _es_enlace(estado) and stat.S_ISDIR(estado.st_mode), "Carpeta de trabajo insegura")
    for parte in partes[:-1]:
        actual /= parte
        try:
            estado = actual.lstat()
        except FileNotFoundError:
            if puerto["required"]:
                raise ValueError(f"La tarea no devolvió «{puerto['label']}»") from None
            return None
        _exigir(not _es_enlace(estado) and stat.S_ISDIR(estado.st_mode), "Carpeta de salida insegura")
    # iterdir conserva la caja real del nombre incluso en un sistema insensible a mayúsculas.
    if not any(p.name == partes[-1] for p in actual.iterdir()):
        if puerto["required"]:
            raise ValueError(f"La tarea no devolvió «{puerto['label']}»")
        return None
    estado = ruta.lstat()
    _exigir(not _es_enlace(estado) and stat.S_ISREG(estado.st_mode) and estado.st_nlink == 1,
            "Archivo de salida inseguro")
    _exigir(estado.st_size <= tope, "Resultado supera el tamaño permitido")
    return estado.st_size


def preparar_archivos(trabajo, tarea, extensiones, fuentes, valores, cancelacion=None):
    """Crea copias de las entradas y reserva las rutas de salida antes de lanzar.

    fuentes contiene rutas o funciones de escritura del SDK, nunca del manifiesto.
    El llamador elimina toda la carpeta si falla alguna copia.
    """
    import shutil

    entradas, _ = puertos(tarea)
    _exigir(isinstance(fuentes, dict) and fuentes.keys() <= entradas.keys(), "Puerto de entrada desconocido")
    for nombre, puerto in entradas.items():
        _exigir(not puerto["required"] or fuentes.get(nombre) is not None, "Falta una entrada obligatoria")
    rutas_entrada, rutas_salida = rutas(trabajo, tarea, extensiones)
    textos = dict(valores)
    ausentes = set()
    for nombre, ruta in rutas_entrada.items():
        if cancelacion is not None and cancelacion.is_set():
            raise InterruptedError("Tarea cancelada")
        fuente = fuentes.get(nombre)
        if fuente is None:
            ausentes.add(nombre)
            continue
        ruta.parent.mkdir(parents=True, exist_ok=True)
        formato = entradas[nombre]["format"]
        if entradas[nombre].get("source"):
            from .sdk_datos_nativos import copiar_datos, leer_datos

            try:
                if callable(fuente):
                    fuente(ruta)
                    leer_datos(ruta, formato)
                else:
                    copiar_datos(fuente, ruta, formato)
            except InterruptedError:
                raise
            except (ValueError, OSError) as exc:
                raise ValueError(f"{nombre}: {exc}") from exc
        elif callable(fuente):
            fuente(ruta)
        else:
            shutil.copyfile(fuente, ruta)
        textos[nombre] = str(ruta)
    if cancelacion is not None and cancelacion.is_set():
        raise InterruptedError("Tarea cancelada")
    for nombre, ruta in rutas_salida.items():
        ruta.parent.mkdir(parents=True, exist_ok=True)
        textos[nombre] = str(ruta)
    return resolver_comando(tarea["command"], textos, ausentes), rutas_salida


def leer_salidas(trabajo, tarea, extensiones, topes, lector):
    """Devuelve todas las salidas válidas juntas, o falla sin entregar ninguna."""
    _, salidas = puertos(tarea)
    _, caminos = rutas(trabajo, tarea, extensiones)
    resultados = {}
    for nombre, puerto in salidas.items():
        formato = puerto["format"]
        ruta = caminos[nombre]
        try:
            cantidad = comprobar_salida(trabajo, ruta, puerto, topes[formato])
            if cantidad is not None:
                resultados[nombre] = {"format": formato, "label": puerto["label"], "bytes": cantidad,
                                      "resultado": lector(ruta, formato)}
        except (ValueError, OSError) as exc:
            if formato in ("json", "csv", "gcode", "vtk", "vtu"):
                raise ValueError(f"{nombre}: {exc}") from exc
            raise
    return resultados
