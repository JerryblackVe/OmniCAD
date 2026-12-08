"""P-282: grilla finita, objetivo escalar y control cooperativo de presupuesto."""
import itertools
import math
import threading
import time

TOPE_CORRIDAS = 50
TOPE_SEGUNDOS = 3600
TOPE_ARGUMENTOS = 8
ACTIVOS = ("preparando", "en_cola", "corriendo", "revisando")


def planificar(declarados, efectivos, grilla, max_corridas, max_segundos, validar):
    if type(max_corridas) is not int or not 1 <= max_corridas <= TOPE_CORRIDAS:
        raise ValueError("Máximo de corridas: 1 a 50")
    if type(max_segundos) is not int or not 1 <= max_segundos <= TOPE_SEGUNDOS:
        raise ValueError("Tiempo máximo: 1 a 3600 segundos")
    if not isinstance(grilla, dict) or not 1 <= len(grilla) <= TOPE_ARGUMENTOS or not grilla.keys() <= declarados.keys():
        raise ValueError("Elegí de 1 a 8 argumentos declarados")
    if efectivos.keys() != declarados.keys():
        raise ValueError("Argumentos base incompletos")
    for n, v in efectivos.items():
        validar(n, declarados[n], v)
    total = 1
    for nombre, valores in grilla.items():
        if not isinstance(valores, list) or not valores:
            raise ValueError("Cada argumento requiere una lista de valores")
        total *= len(valores)
        if total > max_corridas:
            raise ValueError("La grilla supera el máximo de corridas")
        vistos = set()
        for valor in valores:
            if type(valor) not in (str, int, float, bool):
                raise ValueError("Valor de argumento inválido")
            texto = validar(nombre, declarados[nombre], valor)
            if texto in vistos:
                raise ValueError("Valor repetido en la grilla")
            vistos.add(texto)
    return [{**efectivos, **dict(zip(grilla, valores, strict=True))}
            for valores in itertools.product(*grilla.values())]


def valor_objetivo(contenido, clave):
    valor = contenido.get(clave) if isinstance(contenido, dict) else None
    if type(valor) not in (int, float):
        raise ValueError("La medida no es un número finito")
    try:
        finito = math.isfinite(valor)
    except OverflowError:
        finito = False
    if not finito:
        raise ValueError("La medida no es un número finito")
    return valor


def mejor(filas, direccion):
    if direccion not in ("min", "max"):
        raise ValueError("Dirección inválida")
    validas = [f for f in filas if f["state"] == "listo" and f["value"] is not None]
    elegir = min if direccion == "min" else max
    return elegir(validas, key=lambda f: f["value"], default=None)


class Control:
    def __init__(self, segundos, reloj=time.monotonic):
        self._reloj = reloj
        self._fin = reloj() + segundos
        self._evento = threading.Event()

    def set(self):
        self._evento.set()

    def estado(self):
        if self._evento.is_set():
            return "cancelado"
        return "tiempo" if self._reloj() >= self._fin else None

    def is_set(self):
        return self.estado() is not None


def recorrer(combinaciones, control, lanzar, medir, publicar):
    """Publica cada intento antes y después del motor. Conserva los éxitos anteriores."""
    for argumentos in combinaciones:
        if control.is_set():
            return control.estado()
        fila = {"args": argumentos, "job": None, "state": "preparando", "value": None, "message": ""}
        publicar(fila, True)
        trabajo = None
        try:
            trabajo = lanzar(argumentos, control)
            fila.update(job=trabajo.id, state=trabajo.estado)
            publicar(fila, False)
            while trabajo.estado in ACTIVOS:
                if control.is_set():
                    trabajo.cancelar()
                trabajo.esperar(0.1)
            fila.update(state=trabajo.estado, message=trabajo.mensaje)
            if trabajo.estado == "listo":
                try:
                    fila["value"] = medir(trabajo)
                except Exception as exc:
                    fila.update(state="sin_medida", message=str(exc) or type(exc).__name__)
        except Exception as exc:
            if trabajo is not None and trabajo.estado in ACTIVOS:
                trabajo.cancelar()
                while trabajo.estado in ACTIVOS:
                    trabajo.esperar(0.1)
            fila.update(state=control.estado() or "fallido", message=str(exc) or type(exc).__name__)
            publicar(fila, False)
            return control.estado() or "fallido"
        publicar(fila, False)
        if control.is_set():
            return control.estado()
    return control.estado() or "listo"
