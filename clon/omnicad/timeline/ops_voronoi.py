"""Operación paramétrica de Voronoi volumétrico."""
from ..nucleo import geometria as geo
from ..nucleo import voronoi, voronoi_organico
from .operaciones import ErrorOperacion, Operacion, _deps_objetivo, registrar_operacion
from .parametros import ESCALAR


class OpVoronoi(Operacion):
    TIPO, ETIQUETA, ICONO = "voronoi_3d", "Voronoi 3D", "▦"
    PARAMS = {"cuerpo": "", "cantidad": 5, "espesor": "0.8 mm", "regularidad": "65",
              "semilla": 42, "modo": "automatico", "puntos": []}
    EXPRESIONES = ("espesor", "regularidad")
    OPCIONES = {"modo": ("automatico", "manual")}

    def dependencias(self):
        return _deps_objetivo(self.p["cuerpo"]) - {self.id}

    def _entrada(self, estado, ctx):
        p = self.p
        if not p["cuerpo"]:
            raise ErrorOperacion("Seleccioná un sólido.")
        cuerpo = estado.cuerpo(p["cuerpo"])
        if getattr(cuerpo, "tipo", "solido") != "solido":
            raise ErrorOperacion("Voronoi necesita un sólido.")
        try:
            puntos = p["puntos"] if p["modo"] == "manual" else voronoi.generar_puntos(
                cuerpo.forma, p["cantidad"], p["semilla"], ctx.evaluar(p["regularidad"], ESCALAR) / 100)
            espesor = ctx.evaluar(p["espesor"])
        except geo.ErrorGeometria as err:
            raise ErrorOperacion(str(err)) from err
        return cuerpo, puntos, espesor

    def datos_previa(self, estado, ctx):
        cuerpo, puntos, espesor = self._entrada(estado, ctx)
        try:
            return voronoi.datos_previa(cuerpo.forma, puntos, espesor)
        except geo.ErrorGeometria as err:
            raise ErrorOperacion(str(err)) from err

    def ejecutar(self, estado, ctx):
        cuerpo, puntos, espesor = self._entrada(estado, ctx)
        try:
            resultado = voronoi.estructura(cuerpo.forma, puntos, espesor)
        except geo.ErrorGeometria as err:
            raise ErrorOperacion(str(err)) from err
        cuerpo.forma = resultado


class OpVoronoiOrganico(Operacion):
    """Voronoi orgánico (P-262): el sólido pasa a ser una malla hueca con un agujero redondeado por celda."""
    TIPO, ETIQUETA, ICONO = "voronoi_organico", "Voronoi orgánico", "▦"
    PARAMS = {"cuerpo": "", "celdas": 120, "espesor": "2 mm", "agujero": "85", "suavidad": "50", "semilla": 42,
              "espesor_min": "0.8 mm"}
    EXPRESIONES = ("espesor", "agujero", "suavidad", "espesor_min")

    def dependencias(self):
        return _deps_objetivo(self.p["cuerpo"]) - {self.id}

    def ejecutar(self, estado, ctx):
        p = self.p
        if not p["cuerpo"]:
            raise ErrorOperacion("Seleccioná un sólido.")
        cuerpo = estado.cuerpo(p["cuerpo"])
        if getattr(cuerpo, "tipo", "solido") != "solido":
            raise ErrorOperacion("Voronoi orgánico necesita un sólido.")
        try:
            malla = voronoi_organico.cascara_organica(
                cuerpo.forma, p["celdas"], ctx.evaluar(p["espesor"]), ctx.evaluar(p["agujero"], ESCALAR),
                ctx.evaluar(p["suavidad"], ESCALAR), p["semilla"], ctx.evaluar(p["espesor_min"]), avisar=ctx.aviso)
        except geo.ErrorGeometria as err:
            raise ErrorOperacion(str(err)) from err
        estado.nuevo_cuerpo(self.id, malla, "malla", nombre=cuerpo.nombre, apariencia=cuerpo.apariencia,
                            componente=cuerpo.componente)
        del estado.cuerpos[cuerpo.id]


registrar_operacion(OpVoronoi, OpVoronoiOrganico)
