# -*- coding: utf-8 -*-
"""Sonda de fluidez (FL-0): mide cuánto deja la app sin responder cada acción simulada de una prueba.

Una prueba de ventana despacha eventos con `QTest.mouseClick`, `keyClicks`, `QApplication.sendEvent`…: el manejador de
la app corre ADENTRO de esa llamada, en el hilo de la ventana, así que lo que tarda la llamada es lo que la persona vería
congelado. `QTest.qWait(ms)` solo espera: lo que pasa de `ms` es una demora del bucle de eventos. Lo que el guion de la
prueba hace entre llamadas (armar la escena con la API, leer resultados) NO se mide: no lo causa la ventana.
Umbral del evento: 100 ms (como `registro_uso`); una prueba falla con una acción de más de 1 s (`TOPE_MS`).
`OMNICAD_FLUIDEZ=aviso` solo informa; `=apagado` no instala nada. Se instala sola desde `arnes.iniciar`."""
import os
import time

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

UMBRAL_MS = 100.0           # lo que se anota (el umbral del evento `bloqueo_ui` de la app)
TOPE_MS = 1000.0            # lo que hace fallar a la pieza
BLOQUEOS = []               # (nombre, ms, instante)
_INSTALADA = False
_ORIGINALES = {}
_PROFUNDIDAD = 0            # una acción dentro de otra (un click que dispara sendEvent) se cuenta una sola vez
_PAUSA = 0.0                # segundos que pasó dentro de un diálogo modal (B-1382: ahí la persona decide, la ventana responde)
_EN_LAZO = 0
LATIDO_MS = 25              # un diálogo modal se vigila con un latido: lo que lo retrasa sí es un congelamiento


def modo():
    return os.environ.get("OMNICAD_FLUIDEZ", "falla")


def _medir(nombre, funcion, es_espera=False):
    def envoltura(*a, **k):
        global _PROFUNDIDAD
        if _PROFUNDIDAD:
            return funcion(*a, **k)
        _PROFUNDIDAD += 1
        t, pausa = time.perf_counter(), _PAUSA
        try:
            return funcion(*a, **k)
        finally:
            _PROFUNDIDAD -= 1
            ms = (time.perf_counter() - t - (_PAUSA - pausa)) * 1000.0
            if es_espera and a:
                ms -= float(a[0] if not hasattr(a[0], "isVisible") else a[1])     # qWait(ms) / qWait(widget, ms)
            if ms > UMBRAL_MS:
                BLOQUEOS.append((nombre, round(ms), time.time()))
    return envoltura


def _en_dialogo(nombre, funcion):
    """`QDialog.exec` y `QEventLoop.exec` corren un bucle propio DENTRO del click que abre el diálogo: lo que dura abierto
    no es un congelamiento. Se descuenta de la acción y se vigila con un latido: solo cuenta lo que lo retrasa."""
    def envoltura(*a, **k):
        global _EN_LAZO, _PAUSA
        if _EN_LAZO:
            return funcion(*a, **k)
        _EN_LAZO += 1
        t0 = ultimo = time.perf_counter()
        peor = 0.0

        def latido():
            nonlocal ultimo, peor
            ahora = time.perf_counter()
            peor, ultimo = max(peor, (ahora - ultimo) * 1000.0 - LATIDO_MS), ahora
        reloj = QTimer()
        reloj.timeout.connect(latido)
        reloj.start(LATIDO_MS)
        try:
            return funcion(*a, **k)
        finally:
            reloj.stop()
            _EN_LAZO -= 1
            _PAUSA += time.perf_counter() - t0
            if peor > UMBRAL_MS:
                BLOQUEOS.append((nombre, round(peor), time.time()))
    return envoltura


def instalar():
    global _INSTALADA
    if _INSTALADA or modo() == "apagado":
        return
    for nombre in ("mouseClick", "mouseDClick", "mousePress", "mouseRelease", "mouseMove", "keyClick", "keyClicks",
                   "keyPress", "keyRelease", "keyEvent"):
        if hasattr(QTest, nombre):
            _ORIGINALES[("QTest", nombre)] = getattr(QTest, nombre)
            setattr(QTest, nombre, _medir(f"QTest.{nombre}", getattr(QTest, nombre)))
    _ORIGINALES[("QTest", "qWait")] = QTest.qWait
    QTest.qWait = _medir("QTest.qWait", QTest.qWait, es_espera=True)
    _ORIGINALES[("QApplication", "sendEvent")] = QApplication.sendEvent
    QApplication.sendEvent = staticmethod(_medir("QApplication.sendEvent", QApplication.sendEvent))
    for clase in (QDialog, QEventLoop):
        _ORIGINALES[(clase.__name__, "exec")] = clase.exec
        clase.exec = _en_dialogo(f"{clase.__name__}.exec (latido)", clase.exec)
    _INSTALADA = True


def graves():
    return [b for b in BLOQUEOS if b[1] > TOPE_MS]


def resumen():
    """(texto, ok): cuántas acciones pasaron de 100 ms y de 1 s, y las peores; `ok` es False con alguna de más de 1 s."""
    peores = sorted(BLOQUEOS, key=lambda b: -b[1])[:5]
    detalle = "; ".join(f"{n} {ms} ms" for n, ms, _ in peores)
    texto = f"{len(BLOQUEOS)} de más de {UMBRAL_MS:g} ms, {len(graves())} de más de {TOPE_MS:g} ms" + (f" · peores: {detalle}" if detalle else "")
    return texto, not graves() or modo() == "aviso"
