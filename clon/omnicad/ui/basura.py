# -*- coding: utf-8 -*-
"""Quién junta la basura cíclica cuando hay Qt en el proceso (B-1373, B-1057).

El recolector de Python corre en el hilo que está creando objetos en ese momento. En un hilo de trabajo (precarga de
scipy, diagnóstico del boceto, autoguardado) destruye ahí objetos de Qt que eran basura (sus temporizadores quedan
vivos y caen más tarde sobre un objeto muerto) o los recorre mientras el hilo de la ventana los cambia sin el GIL:
«Segmentation fault». Por eso la recolección automática queda apagada desde la primera ventana y la hace un reloj del
hilo de Qt. No se vuelve a encender al cerrar una ventana: los hilos que arrancó pueden seguir vivos."""
import gc

from PySide6.QtCore import QCoreApplication, QTimer
from shiboken6 import isValid

reloj = None


def recoger_solo_en_el_hilo_de_qt():
    """Se llama desde el hilo de Qt, ya con la QApplication. Repetirlo no cambia nada."""
    global reloj
    gc.disable()
    if reloj is None or not isValid(reloj):
        reloj = QTimer(QCoreApplication.instance(), interval=1000)
        reloj.timeout.connect(lambda: gc.collect(1))
        reloj.start()
