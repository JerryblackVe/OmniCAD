"""SDK 1.42 (P-499) · La tarjeta abierta de un comando de plugin, para que un evento la lea y la escriba. Sin Qt.

Un manejador de puntero o de teclado (`@plugin.evento("puntero")`) la recibe en `detalle["tarjeta"]` (None si no hay una
tarjeta de plugin abierta). `tarjeta.escribir(campo=valor)` comprueba el valor igual que una llamada por MCP o CLI y
lo pone en la tarjeta, que recalcula su previa; Aceptar, Esc y deshacer siguen siendo los de siempre."""
from copy import deepcopy

from . import sdk_acciones


def _sin_hits(valor):
    """B-2547: en la ventana lo elegido son hits (forma del núcleo y dibujo, que no se copian): el plugin ve la
    referencia, lo mismo que se manda por MCP o CLI."""
    if isinstance(valor, list):
        return [_sin_hits(v) for v in valor]
    if isinstance(valor, dict):
        if "ref" in valor and "dibujo" in valor:
            return valor["ref"]
        return {k: _sin_hits(v) for k, v in valor.items()}
    return valor


class Tarjeta:
    """`comando`: el tipo de operación de la tarjeta; `valores`: una copia de lo que tiene cada campo ahora."""

    def __init__(self, comando, campos, params, valores, doc, aplicar, indice=None):
        self.comando = comando
        self._campos = tuple(tuple(c) for c in campos)
        valores = {k: _sin_hits(v) for k, v in valores.items()}
        self._params = {**params, **valores}
        self._defectos = params
        self._valores = valores
        self._doc, self._aplicar = doc, aplicar
        self._indice = indice      # cuántos pasos van antes del que abre la tarjeta (None: los que hay hasta el marcador)

    @property
    def valores(self):
        return deepcopy(self._valores)

    @property
    def estado_previo(self):
        """P-541: el modelo ANTES del paso de esta tarjeta. Al editar un paso que ya existe, `doc.estado_final` ya trae su
        resultado: contar desde ahí corre lo que el plugin mide (centros, bordes). Esto no."""
        return self._doc.estado_en(self._doc.marcador if self._indice is None else self._indice)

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

    def vista(self):
        """P-544: lo que dibujaría la `vista` del plugin con lo que tiene la tarjeta ahora (los mismos valores que le llegan
        en la ventana: las expresiones ya en mm y grados, y lo que no se ve o está en gris con su valor de fábrica).
        Devuelve `(botones, dibujos)` (SDK 1.77: los `BotonVista` que la vista crea y lo demás), vacíos si el comando no
        declaró `vista`. Un fallo de la función o un dibujo inválido es `ValueError`."""
        from . import sdk, sdk_vista
        from .timeline.operaciones import Contexto
        from .timeline.parametros import ANGULO, ESCALAR, LONGITUD, ErrorExpresion
        funcion = sdk.VISTAS.get(self.comando)
        if funcion is None:
            return (), ()
        unidades, ctx, valores = {"longitud": LONGITUD, "angulo": ANGULO, "escalar": ESCALAR}, Contexto(
            self._doc.parametros.valores()), {}

        def evaluar(valor, tipo):
            try:
                return ctx.evaluar(valor, unidades[tipo])
            except ErrorExpresion:
                return None

        activos = sdk._campos_activos(self._campos, self._valores)
        for campo in self._campos:
            clave, _etiqueta, tipo, _extras = sdk.partes_campo(campo)
            if tipo == "calculado":
                continue
            valor = self._valores[clave] if clave in activos else self._defectos[clave]
            if tipo in unidades:
                valor = evaluar(valor, tipo)
            elif tipo == "repetible":
                valor = sdk.repetible_evaluado(valor, sdk.partes_campo(campo)[3], evaluar)
            valores[clave] = deepcopy(valor)
        try:
            botones, dibujos = sdk_vista.separar_botones(funcion(valores, self._doc.estado_final.copia()))
            return botones, sdk_vista.validar(dibujos)
        except Exception as exc:
            raise ValueError(f"La vista del plugin falló: {exc}") from None
