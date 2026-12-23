# -*- coding: utf-8 -*-
"""«Guardar como» sin pisar un archivo sin preguntar (B-947). El diálogo del sistema confirma el nombre tal como se
escribió: si después se le completa la extensión, es otro archivo y hay que preguntar por él."""
import re
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

_EXTENSIONES = re.compile(r"\*(\.[^\s;)*]+)")     # las de un filtro: «STEP (*.step *.stp)» → .step, .stp


def con_extension(ruta, filtro, elegido=""):
    """`ruta` con la extensión que le falte: la del filtro `elegido` (o la primera de `filtro`). Se agrega, nunca
    reemplaza lo escrito tras un punto («pieza v1.2» no es «pieza v1»)."""
    validas = _EXTENSIONES.findall(filtro)
    if not validas or ruta.lower().endswith(tuple(e.lower() for e in validas)):
        return ruta
    return ruta + (_EXTENSIONES.findall(elegido) or validas)[0]


def confirmar_reemplazo(padre, existentes):
    mas = f" y {len(existentes) - 1} más" if len(existentes) > 1 else ""
    return QMessageBox.question(padre, "Reemplazar archivos", f"Ya existe «{existentes[0].name}»{mas}. ¿Reemplazar?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes


def pedir_ruta(padre, titulo, sugerida, filtro):
    """«Guardar como»: (ruta con su extensión, filtro elegido), o ("", "") si se cancela. Si al completar la extensión
    el archivo ya existe y no se quiere reemplazar, vuelve al diálogo."""
    while True:
        ruta, elegido = QFileDialog.getSaveFileName(padre, titulo, sugerida, filtro)
        if not ruta:
            return "", ""
        completa = con_extension(ruta, filtro, elegido)
        if completa == ruta or not Path(completa).exists() or confirmar_reemplazo(padre, [Path(completa)]):
            return completa, elegido
        sugerida = completa
