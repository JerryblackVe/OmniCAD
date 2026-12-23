# -*- coding: utf-8 -*-
"""Quién junta la basura cíclica cuando hay Qt en el proceso (B-1373, B-1057).

El recolector de Python corre en el hilo que está creando objetos en ese momento. En un hilo de trabajo (precarga de
scipy, diagnóstico del boceto, autoguardado) destruye ahí objetos de Qt que eran basura (sus temporizadores quedan
vivos y caen más tarde sobre un objeto muerto) o los recorre mientras el hilo de la ventana los cambia sin el GIL:
«Segmentation fault». Por eso la recolección automática queda apagada desde la primera ventana y la hace un reloj del
hilo de Qt. No se vuelve a encender al cerrar una ventana: los hilos que arrancó pueden seguir vivos.

Lo mismo sin recolector (B-1592): un `Thread` suelta su función en su propio hilo al terminar. Si ahí iba la última
referencia a la ventana, al documento o a un panel, se destruye fuera del hilo de Qt. Los hilos que capturan algo así se
arman con `hilo`, que guarda la función y la suelta `soltar` en el hilo de Qt."""
import gc
import threading

from PySide6.QtCore import QCoreApplication, QTimer
from shiboken6 import isValid

reloj = None
_hilos = []     # (hilo, (función, args)) de lo que arrancó con `hilo` y todavía no se soltó


def hilo(funcion, args=(), name=None):
    """Un `threading.Thread` daemon (sin arrancar) que no es el último en soltar `funcion` ni `args`."""
    llamada = (funcion, args)
    nuevo = threading.Thread(target=_correr, args=(llamada,), name=name, daemon=True)
    _hilos.append((nuevo, llamada))
    return nuevo


def _correr(llamada):
    funcion, args = llamada
    funcion(*args)


def soltar():
    """Suelta lo de los hilos ya terminados. Se llama desde el hilo de Qt (lo hace el reloj, cada segundo)."""
    for par in _hilos[:]:
        if par[0].ident is not None and not par[0].is_alive():
            _hilos.remove(par)      # de a uno: otro hilo puede estar sumando


def _juntar():
    soltar()
    gc.collect(1)


def recoger_solo_en_el_hilo_de_qt():
    """Se llama desde el hilo de Qt, ya con la QApplication. Repetirlo no cambia nada."""
    global reloj
    gc.disable()
    if reloj is None or not isValid(reloj):
        reloj = QTimer(QCoreApplication.instance(), interval=1000)
        reloj.timeout.connect(_juntar)
        reloj.start()
