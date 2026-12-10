"""Adapta declaraciones del SDK a las tarjetas nativas, sin duplicar la geometría."""
from copy import deepcopy

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage

from ...sdk import (CAMPOS_VISIBLES, _Panel, curvas_para_editar, nombre_seleccion, partes_campo,
                    resolver_seleccion, sellar_curvas, texto_panel, tipos_seleccion)
from ...timeline.operaciones import ErrorOperacion
from ...timeline.parametros import ANGULO, ESCALAR, LONGITUD
from ..comando import (Casilla, Comando, Entero, ErrorComando, Expresion, Info, Opciones, Seleccion, Texto, hits,
                       hits_cuerpos)
from ..iconos import DIBUJOS


class _ComandoPlugin(Comando):
    ACEPTAR_A_LA_DERECHA = True
    GRIS_SIN_DATOS = True
    CAMPOS_SDK = ()

    def campos(self, ctx):
        campos = []
        for i, campo in enumerate(self.CAMPOS_SDK):
            clave, etiqueta, tipo, extras = partes_campo(campo)
            defecto = self.CLASE_OP.PARAMS[clave]
            kw = {"ayuda": extras.get("ayuda", ""), "avanzado": i >= CAMPOS_VISIBLES}
            if seleccion := tipos_seleccion(tipo):
                campo = Seleccion(clave, etiqueta, set(seleccion[0]), maximo=None if seleccion[1] else 1, **kw)
            elif tipo == "casilla":
                campo = Casilla(clave, etiqueta, defecto, **kw)
            elif tipo == "texto":
                campo = Texto(clave, etiqueta, defecto, **kw)
            elif tipo == "entero":
                campo = Entero(clave, etiqueta, defecto, extras.get("minimo", 0), extras.get("maximo", 100000), **kw)
            elif tipo == "opciones":
                campo = Opciones(clave, etiqueta, extras["opciones"], defecto, **kw)
            else:
                unidad = {"longitud": LONGITUD, "angulo": ANGULO, "escalar": ESCALAR}[tipo]
                campo = Expresion(clave, etiqueta, defecto, tipo=unidad, **kw)
            campos.append(campo)
        return campos

    def construir(self, v, ctx):
        params = deepcopy(ctx.op.p if ctx.op is not None else self.CLASE_OP.PARAMS)
        for campo in self.CAMPOS_SDK:
            clave, etiqueta, tipo, extras = partes_campo(campo)
            valor = v[clave]
            if extras.get("opcional") and not valor:      # sin elegir: queda el vacío de PARAMS
                params[clave] = deepcopy(self.CLASE_OP.PARAMS[clave])
                continue
            if tipo == "cuerpo":
                if len(valor) != 1 or valor[0]["ref"].get("cuerpo") not in ctx.estado.cuerpos:
                    raise ErrorComando("Elegí un cuerpo válido")
                valor = valor[0]["ref"]["cuerpo"]
            elif tipo == "cuerpos":
                ids = [h["ref"].get("cuerpo") for h in valor]
                if not ids or any(c not in ctx.estado.cuerpos for c in ids):
                    raise ErrorComando(f"Elegí al menos un cuerpo: {etiqueta}")
                valor = ids
            elif seleccion := tipos_seleccion(tipo):
                refs = _referencias([h.get("ref") for h in valor], tipo, seleccion, ctx)
                valor = refs if seleccion[1] else refs[0]
            params[clave] = valor
        return self.crear_op(self.CLASE_OP, v, ctx, **params)

    def desde_op(self, op, ctx):
        valores = deepcopy(op.p)
        for campo in self.CAMPOS_SDK:
            clave, _etiqueta, tipo, _extras = partes_campo(campo)
            if tipo in ("cuerpo", "cuerpos"):
                valores[clave] = hits_cuerpos(valores[clave], ctx.estado)
            elif tipos_seleccion(tipo):
                refs = valores[clave] if isinstance(valores[clave], list) else [valores[clave]]
                valores[clave] = hits(curvas_para_editar([r for r in refs if isinstance(r, dict)], ctx.estado),
                                      ctx.estado)
        return valores


def _referencias(refs, tipo, seleccion, ctx):
    """Las referencias persistentes nativas de lo elegido, comprobadas con la misma regla que usará el paso."""
    tipos, varios = seleccion
    if not refs or not all(isinstance(r, dict) for r in refs) or not varios and len(refs) > 1:
        raise ErrorComando(f"Elegí: {nombre_seleccion(tipos)}")
    refs = sellar_curvas(deepcopy(refs), ctx.estado)
    try:
        resolver_seleccion(refs, ctx.estado, tipo)
    except ErrorOperacion as exc:
        raise ErrorComando(f"Volvé a elegir: {nombre_seleccion(tipos)}") from exc
    return refs


class _PanelPlugin(Comando):
    """Panel de texto de un plugin: muestra lo que devuelve su función y no agrega pasos."""
    SIN_OP = True
    PREVIA = False
    ACEPTAR_A_LA_DERECHA = True
    TEXTO_ACEPTAR = "Cerrar"
    PANEL_SDK = None

    def campos(self, ctx):
        return [Info("texto", "", self._texto)]

    def _texto(self, _valores, ctx):
        from ...api import Sesion
        try:
            return texto_panel(self.PANEL_SDK, Sesion(ctx.doc))
        except Exception as exc:     # el error del plugin, en un renglón dentro del panel
            texto = " ".join(f"⚠ No disponible: {exc}".split())     # UX-9: un renglón de 60 letras
            return texto if len(texto) <= 60 else texto[:59] + "…"

    def aplicar(self, v, ctx):
        """Cerrar no cambia el diseño."""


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
    if isinstance(clase, _Panel):
        return type(f"Panel_{tipo}", (_PanelPlugin,), {
            "CLAVE": tipo, "TITULO": clase.ETIQUETA, "ICONO": _icono_comando(tipo, icono),
            "AYUDA": ayuda, "PANEL_SDK": clase,
        })
    return type(f"Comando_{tipo}", (_ComandoPlugin,), {
        "CLAVE": tipo, "TITULO": clase.ETIQUETA, "ICONO": _icono_comando(tipo, icono),
        "AYUDA": ayuda, "CLASE_OP": clase, "CAMPOS_SDK": campos,
    })
