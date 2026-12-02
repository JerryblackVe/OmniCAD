"""Adapta declaraciones del SDK a las tarjetas nativas, sin duplicar la geometría."""
from copy import deepcopy

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage

from ...sdk import REFERENCIAS_VISUALES
from ...timeline import entidades as ent
from ...timeline.parametros import ANGULO, ESCALAR, LONGITUD
from ..comando import Casilla, Comando, ErrorComando, Expresion, Seleccion, Texto, hits, hits_cuerpos
from ..iconos import DIBUJOS


class _ComandoPlugin(Comando):
    ACEPTAR_A_LA_DERECHA = True
    CAMPOS_SDK = ()

    def campos(self, ctx):
        campos = []
        for clave, etiqueta, tipo in self.CAMPOS_SDK:
            defecto = self.CLASE_OP.PARAMS[clave]
            if tipo == "cuerpo" or tipo in REFERENCIAS_VISUALES:
                campo = Seleccion(clave, etiqueta, {tipo})
            elif tipo == "casilla":
                campo = Casilla(clave, etiqueta, defecto)
            elif tipo == "texto":
                campo = Texto(clave, etiqueta, defecto)
            else:
                unidad = {"longitud": LONGITUD, "angulo": ANGULO, "escalar": ESCALAR}[tipo]
                campo = Expresion(clave, etiqueta, defecto, tipo=unidad)
            campos.append(campo)
        return campos

    def construir(self, v, ctx):
        params = deepcopy(ctx.op.p if ctx.op is not None else self.CLASE_OP.PARAMS)
        for clave, _etiqueta, tipo in self.CAMPOS_SDK:
            valor = v[clave]
            if tipo == "cuerpo":
                if len(valor) != 1 or valor[0]["ref"].get("cuerpo") not in ctx.estado.cuerpos:
                    raise ErrorComando("Elegí un cuerpo válido")
                valor = valor[0]["ref"]["cuerpo"]
            elif tipo in REFERENCIAS_VISUALES:
                ref = valor[0].get("ref") if len(valor) == 1 else None
                if not isinstance(ref, dict) or ref.get("tipo") != tipo:
                    raise ErrorComando(f"Elegí: {_nombre_referencia(tipo)}")
                try:
                    ent.resolver(ref, ctx.estado)
                except ent.ErrorReferencia as exc:
                    raise ErrorComando(f"Volvé a elegir: {_nombre_referencia(tipo)}") from exc
                valor = deepcopy(ref)
            params[clave] = valor
        return self.crear_op(self.CLASE_OP, v, ctx, **params)

    def desde_op(self, op, ctx):
        valores = deepcopy(op.p)
        for clave, _etiqueta, tipo in self.CAMPOS_SDK:
            if tipo == "cuerpo":
                valores[clave] = hits_cuerpos(valores[clave], ctx.estado)
            elif tipo in REFERENCIAS_VISUALES:
                ref = valores[clave]
                valores[clave] = hits([ref], ctx.estado) if isinstance(ref, dict) and ref.get("tipo") == tipo else []
        return valores


def _nombre_referencia(tipo):
    return {"cara": "una cara", "arista": "una arista", "vertice": "un vértice"}[tipo]


def _icono_comando(tipo, icono):
    if isinstance(icono, str):
        return icono if icono in DIBUJOS else "caja"
    imagen = QImage.fromData(icono)
    if imagen.isNull():
        return "caja"

    def dibujar(pintor):
        pintor.drawImage(QRectF(2, 2, 28, 28), imagen)

    # El tipo ya está prefijado con el ID del plugin y es único en el catálogo.
    DIBUJOS[tipo] = dibujar
    return tipo


def crear_comando(tipo, declaracion):
    """Un comando por tipo: se usa tanto al crear como al editar el paso."""
    clase, campos, icono, ayuda = declaracion
    return type(f"Comando_{tipo}", (_ComandoPlugin,), {
        "CLAVE": tipo, "TITULO": clase.ETIQUETA, "ICONO": _icono_comando(tipo, icono),
        "AYUDA": ayuda, "CLASE_OP": clase, "CAMPOS_SDK": campos,
    })
