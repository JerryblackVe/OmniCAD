# -*- coding: utf-8 -*-
"""H29: las cajas de longitud del boceto en un documento que no está en mm.

El modelo y las expresiones guardadas van en mm (un número pelado son mm). La caja es la frontera: muestra lo propuesto
en la unidad del documento y lo tecleado sin unidad sale de ella con la unidad explícita («2» → «2 in»). Quien escribe
o lee la caja no cambia. En un documento en mm no toca nada."""
import re
from itertools import combinations

from PySide6.QtGui import QValidator
from PySide6.QtWidgets import QLineEdit

from ..timeline.parametros import LONGITUD, ErrorExpresion
from . import formato
from .formulario import NumeroDecimal

_LITERAL = re.compile(r"\s*([+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+))(?:\s*(mm|cm|m|in|ft))?\s*")
# Un número sin unidad detrás (tampoco parte de un nombre como «d1»).
_SUELTO = re.compile(r"(?<![\w.,])(?:\d+(?:[.,]\d+)?|[.,]\d+)(?![\w.,]|\s*[^\s\d+\-*/^()%;,<>=!])")


def literal(texto):
    """(número, « unidad» o «») si `texto` es un número, con o sin unidad de largo; None si es una expresión. En un
    documento en mm solo cuenta el número pelado (como siempre)."""
    m = _LITERAL.fullmatch(str(texto))
    if not m or (m[2] and formato.unidad_longitud() == "mm"):
        return None
    return float(m[1].replace(",", ".")), f" {m[2]}" if m[2] else ""


def en_pantalla(texto, sufijo=True):
    """Lo que la caja muestra para `texto` (mm si es un número pelado). `sufijo` False: la unidad ya está al lado."""
    u, partes = formato.unidad_longitud(), literal(texto)
    if u == "mm" or partes is None:
        return texto
    valor, unidad = partes
    if unidad:
        return texto if sufijo or unidad != f" {u}" else str(texto).strip().removesuffix(u).strip()
    numero = _corto(formato.longitud(valor))
    return f"{numero} {u}" if sufijo else numero


def _corto(valor):
    return f"{valor:.6f}".rstrip("0").rstrip(".")


def en_unidad(texto, evaluar):
    """Lo tecleado, con la unidad del documento en los números que no la tienen («10 mm + 2» → «10 mm + 2 in»; en
    «ancho/2» ninguno). `evaluar(texto, tipo, estricto, unidad)` es el del boceto."""
    u, t = formato.unidad_longitud(), texto.strip()
    if u == "mm" or not t:
        return texto
    try:
        pedido = evaluar(t, LONGITUD, True, u)         # lo que vale leyendo los números pelados en la del documento
    except ErrorExpresion:
        return texto                                   # el error lo da quien la lea
    fines = [m.end() for m in _SUELTO.finditer(t)][:8]
    for n in range(len(fines) + 1):                    # la unidad en los menos números posibles que den lo mismo
        for elegidos in combinations(fines, n):
            candidata = t
            for i in reversed(elegidos):
                candidata = f"{candidata[:i]} {u}{candidata[i:]}"
            try:
                if abs(evaluar(candidata, LONGITUD, True) - pedido) <= 1e-9 * max(1.0, abs(pedido)):
                    return candidata
            except ErrorExpresion:
                continue
    return f"{formato.longitud(pedido):.12g} {u}"      # no hay dónde escribirla (p. ej. «2^2»): queda el valor


class CampoMedida(QLineEdit):
    """`text()` devuelve lo que se guarda: lo propuesto tal cual si nadie lo tocó; lo tecleado, con su unidad. Sin
    `evaluar` es un campo común."""
    evaluar = None
    sufijo = True                          # la unidad va dentro del texto (False: tiene un rótulo al lado)
    _propuesto = _mostrado = None

    def setText(self, texto):
        mostrado = en_pantalla(texto, self.sufijo) if self.evaluar else texto
        self._propuesto, self._mostrado = texto, mostrado
        super().setText(mostrado)

    def text(self):
        crudo = super().text()
        if self.evaluar is None:
            return crudo
        return self._propuesto if crudo == self._mostrado else en_unidad(crudo, self.evaluar)


class NumeroLargo(NumeroDecimal):
    """B-1688: un número de largo de una tarjeta o un panel. `value()` y los límites van en mm, como el modelo; la caja
    muestra y lee la unidad del documento. En mm, o con `largo` False, es un NumeroDecimal de siempre.
    `refrescar_unidad` se llama al terminar de armarlo y cuando el documento cambia de unidad."""
    largo = True
    _en_mm = None                                  # (decimales, paso) con los que se armó

    def _otra(self):
        return self.largo and formato.unidad_longitud() != "mm"

    def refrescar_unidad(self):
        if not self.largo:
            return
        if self._en_mm is None:
            self._en_mm = self.decimals(), self.singleStep()
        decimales, paso = self._en_mm
        if self._otra():       # más decimales: 0.125 in son 3.175 mm. Paso redondo en la unidad (0.5 mm → 0.02 in)
            decimales, paso = 8, formato.a_mm(float(f"{formato.longitud(paso):.0e}"))
        self.setDecimals(decimales)
        self.setSingleStep(paso)
        self.setSuffix(f" {formato.sufijo()}")

    def _tecleado(self, texto):
        return texto.removesuffix(self.suffix()).strip().replace(",", ".")

    def _mm(self, limpio):
        """El número tecleado, en mm. El que ya se mostraba es el valor de antes: releído, el redondeo lo correría."""
        mostrado = self._tecleado(self.textFromValue(self.value()))
        return self.value() if limpio == mostrado else formato.a_mm(float(limpio))

    def textFromValue(self, valor):
        if not self._otra():
            return super().textFromValue(valor)
        return _corto(formato.longitud(valor)).replace(".", self.locale().decimalPoint())     # el de la caja en mm

    def valueFromText(self, texto):
        if not self._otra():
            return super().valueFromText(texto)
        try:
            return self._mm(self._tecleado(texto))
        except ValueError:
            return self.value()

    def validate(self, texto, pos):            # Qt compara lo tecleado con los límites en mm: en otra unidad, a mano
        if not self._otra():
            return super().validate(texto, pos)
        limpio = self._tecleado(texto)
        if texto == self.specialValueText():
            return QValidator.Acceptable, texto, pos
        if not re.fullmatch(r"[+-]?\d*\.?\d*", limpio):
            return QValidator.Invalid, texto, pos
        if "-" in limpio and self.minimum() >= 0:
            self.insuficiente.emit(self.minimum())
            return QValidator.Invalid, texto, pos
        try:
            valor = self._mm(limpio)
        except ValueError:
            return QValidator.Intermediate, texto, pos
        if valor > self.maximum():
            self.excedido.emit(self.maximum())
            return QValidator.Invalid, texto, pos
        return (QValidator.Acceptable if valor >= self.minimum() else QValidator.Intermediate), texto, pos
