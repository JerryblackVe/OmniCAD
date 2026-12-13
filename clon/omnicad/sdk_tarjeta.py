"""SDK 1.42 (P-499) · La tarjeta abierta de un comando de plugin, para que un evento la lea y la escriba. Sin Qt.

Un manejador de puntero o de teclado (`@plugin.evento("puntero")`) la recibe en `detalle["tarjeta"]` (None si no hay una
tarjeta de plugin abierta). `tarjeta.escribir(campo=valor)` comprueba el valor igual que una llamada por MCP o CLI y
lo pone en la tarjeta, que recalcula su previa; Aceptar, Esc y deshacer siguen siendo los de siempre."""
from copy import deepcopy

from . import sdk_acciones


class Tarjeta:
    """`comando`: el tipo de operación de la tarjeta; `valores`: una copia de lo que tiene cada campo ahora."""

    def __init__(self, comando, campos, params, valores, doc, aplicar):
        self.comando = comando
        self._campos = tuple(tuple(c) for c in campos)
        self._params = {**params, **valores}
        self._valores = valores
        self._doc, self._aplicar = doc, aplicar

    @property
    def valores(self):
        return deepcopy(self._valores)

    def escribir(self, **campos):
        """Cambia esos campos. Lanza ValueError con el motivo si alguno no existe, es de solo lectura, está oculto o en
        gris, o el valor no corresponde a su tipo (para un manejador de evento, eso queda anotado y no cambia nada)."""
        from .api.errores import ErrorAPI
        from .sdk import partes_campo
        if not campos:
            return
        tipos = {c[0]: partes_campo(c)[2] for c in self._campos}
        if falta := next((k for k in campos if k not in tipos), None):
            raise ValueError(f"La tarjeta no tiene el campo «{falta}»; campos: {', '.join(tipos)}.")
        if solo := next((k for k in campos if tipos[k] == "calculado"), None):
            raise ValueError(f"El campo «{solo}» es de solo lectura.")
        pedido = type("Pedido", (), {"PARAMS": self._params,
                                    "campos": tuple(c for c in self._campos if c[0] in campos)})
        try:
            validos = sdk_acciones.valores_de(pedido, {**self._valores, **campos}, self._doc.estado_final)
        except ErrorAPI as exc:
            raise ValueError(str(exc)) from None
        cambios = {k: validos[k] for k in campos}
        self._aplicar(cambios)
        self._valores.update(cambios)
