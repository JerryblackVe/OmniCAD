"""Sólido › Crear › Celosía: tarjeta común de los ocho patrones."""
from ...nucleo.celosias import PATRONES, TPMS
from ...nucleo.geometria import ErrorGeometria
from ...timeline.ops_celosia import (ANGULOS_CONO, PATRONES_CON_CELDA, PATRONES_CON_SEMILLA,
                                     PATRONES_LEGADOS, TIPOS_CELOSIA, OpCelosia, OpVoronoiOrganico)
from ...timeline.parametros import ANGULO, ESCALAR
from ..comando import Comando, Entero, ErrorSeleccion, Expresion, Opciones, Seleccion, Texto, hits_cuerpos
from . import POR_TIPO, registrar
from .voronoi import EditorPuntosVoronoi


def _solo(*patrones):
    return lambda v: v.get("patron") in patrones


def _limite(minimo, maximo, mensaje):
    def validar(valor):
        if not minimo <= valor <= maximo:
            raise ErrorGeometria(mensaje)
    return validar


def _positivo(valor):
    if valor <= 0:
        raise ErrorGeometria("Ingresá un valor mayor que cero.")


def _pared_minima(ctx):
    from ..preferencias import DEFECTOS

    if getattr(ctx, "ventana", None) is not None and "impresion/pared_min_mm" in DEFECTOS:
        return ctx.ventana.prefs["impresion/pared_min_mm"]
    return DEFECTOS.get("impresion/pared_min_mm", .8)


class Celosia(EditorPuntosVoronoi, Comando):
    CLAVE, TITULO, ICONO = "celosia", "Celosía", "celosia"
    CLASE_OP = OpCelosia
    ACEPTAR_A_LA_DERECHA = True
    GRIS_SIN_DATOS = True
    AYUDA = "Elegí un cuerpo sólido y el dibujo de su relleno. Agregá una piel exterior si querés cerrar sus caras."

    def verificar(self, ctx):
        if not any(c.tipo == "solido" for c in ctx.estado.cuerpos.values()):
            return "Creá un cuerpo sólido primero."
        return None

    def campos(self, ctx):
        op = getattr(ctx, "op", None)
        legado = op is not None and op.TIPO in PATRONES_LEGADOS
        patron = op.patron if legado else "gyroid"
        patrones = {patron: PATRONES[patron]} if legado else PATRONES
        p = OpCelosia.PARAMS
        avanzado = {"avanzado": True}
        barras = _solo("voronoi")
        organico = _solo("voronoi_organico")
        spin = _solo("spinodoid")
        panal = _solo("honeycomb")
        no_negativo = _limite(0, float("inf"), "Ingresá un valor de cero o más.")
        de_0_a_100 = _limite(0, 100, "Ingresá un porcentaje de 0 a 100.")
        automatico = lambda v: barras(v) and v.get("modo") == "automatico"  # noqa: E731
        manual = lambda v: barras(v) and v.get("modo") == "manual"  # noqa: E731
        return [
            Seleccion("cuerpo", "Cuerpo", {"cuerpo"}, texto_boton="Elegir"),
            Opciones("patron", "Patrón", patrones, patron),
            Expresion("celda", "Tamaño de celda", p["celda"], validar=_positivo, visible_si=_solo(*PATRONES_CON_CELDA)),
            Expresion("espesor", "Espesor", p["espesor"], validar=_positivo, visible_si=lambda v: not spin(v)),
            Expresion("piel", "Piel exterior", p["piel"], validar=no_negativo, visible_si=lambda v: not legado,
                      ayuda="Cero deja la celosía a la vista."),
            Opciones("tipo", "Tipo", TIPOS_CELOSIA, p["tipo"], visible_si=_solo(*TPMS), **avanzado),
            Expresion("densidad", "Densidad (%)", p["densidad"], tipo=ESCALAR, rango=(0, 100), visible_si=spin, **avanzado),
            *(Expresion(k, f"Cono {eje} (°)", p[k], tipo=ANGULO, visible_si=spin,
                        validar=_limite(0, 90, "El ángulo debe estar entre 0 y 90°."),
                        ayuda="Cero apaga el cono de este eje.", **avanzado)
              for k, eje in zip(ANGULOS_CONO, "XYZ", strict=True)),
            Entero("puntos_delaunay", "Puntos", p["puntos_delaunay"], 4, 200, visible_si=_solo("delaunay"), **avanzado),
            Expresion("amplitud", "Amplitud (mm)", p["amplitud"], validar=no_negativo, visible_si=panal, **avanzado),
            Expresion("onda", "Largo de onda (mm)", p["onda"], validar=_positivo, visible_si=panal, **avanzado),
            Opciones("modo", "Puntos", {"automatico": "Automáticos", "manual": "Manuales"}, visible_si=barras, **avanzado),
            Entero("cantidad", "Cantidad de puntos", p["cantidad"], 3, 200, visible_si=automatico, **avanzado),
            Expresion("regularidad", "Regularidad (%)", p["regularidad"], tipo=ESCALAR, validar=de_0_a_100,
                      visible_si=automatico, **avanzado),
            Texto("puntos", "Coordenadas (mm)", "", visible_si=manual,
                  ayuda="Escribí X Y Z para cada punto y separá los puntos con punto y coma.", **avanzado),
            Opciones("editar_puntos", "Editar puntos", {"mover": "Mover", "agregar": "Agregar", "quitar": "Quitar"},
                     visible_si=manual, ayuda="Elegí Agregar o Quitar y hacé clic en el dibujo.", **avanzado),
            Entero("celdas", "Celdas", p["celdas"], 2, 500, visible_si=organico, **avanzado),
            Expresion("agujero", "Tamaño de agujero (%)", p["agujero"], tipo=ESCALAR, visible_si=organico,
                      validar=_limite(10, 90, "Tamaño de agujero: entre 10 y 90 %."), **avanzado),
            Entero("semilla", "Semilla", p["semilla"], 0, 2**31 - 1,
                   visible_si=lambda v: _solo(*PATRONES_CON_SEMILLA)(v) and not manual(v),
                   ayuda="El mismo número repite la distribución de puntos u ondas.", **avanzado),
            Expresion("suavidad", "Suavidad (%)", p["suavidad"], tipo=ESCALAR, validar=de_0_a_100,
                      visible_si=lambda v: not organico(v) and not legado, **avanzado),
            Expresion("suavidad_organica", "Suavidad (%)", OpVoronoiOrganico.PARAMS["suavidad"], tipo=ESCALAR,
                      validar=de_0_a_100, visible_si=organico, **avanzado),
            Expresion("espesor_min", "Pared mínima (mm)", f"{_pared_minima(ctx):g} mm", validar=no_negativo,
                      visible_si=lambda v: not legado or organico(v),
                      ayuda="Avisa si el espesor es menor que el mínimo para imprimir.", **avanzado),
        ]

    def construir(self, v, ctx):
        if not v.get("cuerpo"):
            raise ErrorSeleccion("cuerpo", "Seleccioná un cuerpo sólido.")
        cuerpo = v["cuerpo"][0]["ref"]["cuerpo"]
        if ctx.estado.cuerpos[cuerpo].tipo != "solido":
            raise ErrorSeleccion("cuerpo", "Elegí un cuerpo sólido.")
        clase = type(ctx.op) if ctx.op is not None else OpCelosia
        params = {k: v[k] for k in clase.PARAMS if k in v}
        params["cuerpo"] = cuerpo
        if v["patron"] == "voronoi":
            params["puntos"] = self._leer_puntos(v["puntos"]) if v["modo"] == "manual" else []
        elif "puntos" in params:
            params["puntos"] = []
        if v["patron"] == "voronoi_organico":
            params["suavidad"] = v["suavidad_organica"]
        return self.crear_op(clase, v, ctx, **params)

    def desde_op(self, op, ctx):
        valores = dict(op.p, patron=op.patron, cuerpo=hits_cuerpos([op.p["cuerpo"]], ctx.estado))
        valores["puntos"] = self._texto_puntos(op.p.get("puntos", []))
        if op.patron == "voronoi_organico":
            valores["suavidad_organica"] = valores.pop("suavidad")
        return valores


registrar(Celosia)
POR_TIPO.update(dict.fromkeys(PATRONES_LEGADOS, Celosia))
