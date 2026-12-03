"""Adapta declaraciones del SDK a las tarjetas nativas, sin duplicar la geometría."""
from copy import deepcopy

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage

from ...sdk import CAMPOS_VISIBLES, REFERENCIAS_VISUALES, SELECCIONES_MULTIPLES, _Panel, partes_campo, texto_panel
from ...timeline import entidades as ent
from ...timeline.parametros import ANGULO, ESCALAR, LONGITUD
from ..comando import (Casilla, Comando, Entero, ErrorComando, Expresion, Info, Opciones, Seleccion, Texto, hits,
                       hits_cuerpos)
from ..formulario import recordar_en_experto
from ..iconos import DIBUJOS


class _ComandoPlugin(Comando):
    ACEPTAR_A_LA_DERECHA = True
    GRIS_SIN_DATOS = True
    CAMPOS_SDK = ()

    def preparar_panel(self, panel):
        super().preparar_panel(panel)
        recordar_en_experto(panel.seccion, getattr(panel.ctx.ventana, "prefs", None), self.CLAVE)

    def campos(self, ctx):
        campos = []
        for i, campo in enumerate(self.CAMPOS_SDK):
            clave, etiqueta, tipo, extras = partes_campo(campo)
            defecto = self.CLASE_OP.PARAMS[clave]
            kw = {"ayuda": extras.get("ayuda", ""), "avanzado": i >= CAMPOS_VISIBLES}
            if tipo == "cuerpo" or tipo in REFERENCIAS_VISUALES:
                campo = Seleccion(clave, etiqueta, {tipo}, **kw)
            elif tipo in SELECCIONES_MULTIPLES:
                campo = Seleccion(clave, etiqueta, {SELECCIONES_MULTIPLES[tipo]}, maximo=None, **kw)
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
            clave, etiqueta, tipo, _extras = partes_campo(campo)
            valor = v[clave]
            if tipo == "cuerpo":
                if len(valor) != 1 or valor[0]["ref"].get("cuerpo") not in ctx.estado.cuerpos:
                    raise ErrorComando("Elegí un cuerpo válido")
                valor = valor[0]["ref"]["cuerpo"]
            elif tipo == "cuerpos":
                ids = [h["ref"].get("cuerpo") for h in valor]
                if not ids or any(c not in ctx.estado.cuerpos for c in ids):
                    raise ErrorComando(f"Elegí al menos un cuerpo: {etiqueta}")
                valor = ids
            elif tipo in REFERENCIAS_VISUALES:
                valor = _referencia(valor[0].get("ref") if len(valor) == 1 else None, tipo, ctx)
            elif tipo in SELECCIONES_MULTIPLES:
                if not valor:
                    raise ErrorComando(f"Elegí: {_nombre_referencia(SELECCIONES_MULTIPLES[tipo])}")
                valor = [_referencia(h.get("ref"), SELECCIONES_MULTIPLES[tipo], ctx) for h in valor]
            params[clave] = valor
        return self.crear_op(self.CLASE_OP, v, ctx, **params)

    def desde_op(self, op, ctx):
        valores = deepcopy(op.p)
        for campo in self.CAMPOS_SDK:
            clave, _etiqueta, tipo, _extras = partes_campo(campo)
            if tipo in ("cuerpo", "cuerpos"):
                valores[clave] = hits_cuerpos(valores[clave], ctx.estado)
            elif tipo in REFERENCIAS_VISUALES or tipo in SELECCIONES_MULTIPLES:
                buscado = SELECCIONES_MULTIPLES.get(tipo, tipo)
                refs = valores[clave] if isinstance(valores[clave], list) else [valores[clave]]
                valores[clave] = hits([r for r in refs if isinstance(r, dict) and r.get("tipo") == buscado], ctx.estado)
        return valores


def _referencia(ref, tipo, ctx):
    """La referencia persistente nativa de lo elegido, comprobada contra el estado actual."""
    if not isinstance(ref, dict) or ref.get("tipo") != tipo:
        raise ErrorComando(f"Elegí: {_nombre_referencia(tipo)}")
    try:
        ent.resolver(ref, ctx.estado)
    except ent.ErrorReferencia as exc:
        raise ErrorComando(f"Volvé a elegir: {_nombre_referencia(tipo)}") from exc
    return deepcopy(ref)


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


def _nombre_referencia(tipo):
    return {"cara": "una cara", "arista": "una arista", "vertice": "un vértice", "cuerpo": "un cuerpo"}[tipo]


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
