"""Una operación de celosía y los dos formatos de paso que ya estaban en uso."""
from .. import deshabilitado
from ..nucleo import celosias, geometria as geo, voronoi
from .operaciones import ErrorOperacion, Operacion, _deps_objetivo, registrar_operacion
from .parametros import ANGULO, ESCALAR

TIPOS_CELOSIA = {"lamina": "Lámina", "red": "Red"}
PATRONES_LEGADOS = {"voronoi_3d": "voronoi", "voronoi_organico": "voronoi_organico"}
PATRONES_CON_CELDA = (*celosias.TPMS, "spinodoid", "honeycomb")
PATRONES_CON_SEMILLA = ("voronoi", "voronoi_organico", "delaunay", "spinodoid")
ANGULOS_CONO = ("cono_x", "cono_y", "cono_z")

_BARRAS = {"cantidad": 5, "regularidad": "65", "modo": "automatico", "puntos": []}
_ORGANICO = {"celdas": 120, "agujero": "85"}


class OpCelosia(Operacion):
    TIPO, ETIQUETA, ICONO = "celosia", "Celosía", "▦"
    PARAMS = {"cuerpo": "", "patron": "gyroid", "celda": "10 mm", "espesor": "1.2 mm", "piel": "0 mm",
              "tipo": "lamina", "densidad": "30", **dict.fromkeys(ANGULOS_CONO, "90 deg"),
              "puntos_delaunay": celosias.PUNTOS_DELAUNAY, "amplitud": "1.5 mm", "onda": "20 mm",
              "semilla": 42, "suavidad": "0", "espesor_min": "0.8 mm", **_BARRAS, **_ORGANICO}
    EXPRESIONES = ("celda", "espesor", "piel", "densidad", *ANGULOS_CONO, "amplitud", "onda",
                   "suavidad", "espesor_min", "regularidad", "agujero")
    OPCIONES = {"patron": celosias.PATRONES, "tipo": TIPOS_CELOSIA, "modo": ("automatico", "manual")}

    @property
    def patron(self):
        return PATRONES_LEGADOS.get(self.TIPO, self.p.get("patron"))

    @property
    def previa_barras(self):
        return self.patron == "voronoi" and self.p.get("piel", 0) in (0, "0", "0.0", "0 mm")

    def dependencias(self):
        return _deps_objetivo(self.p["cuerpo"]) - {self.id}

    def _cuerpo(self, estado):
        if not self.p["cuerpo"]:
            raise ErrorOperacion("Seleccioná un cuerpo sólido.")
        cuerpo = estado.cuerpo(self.p["cuerpo"])
        if cuerpo.tipo != "solido":
            raise ErrorOperacion("La celosía necesita un cuerpo sólido.")
        return cuerpo

    def _sitios(self, forma, ctx):
        p = self.p
        if p["modo"] == "manual":
            return p["puntos"]
        return voronoi.generar_puntos(forma, p["cantidad"], p["semilla"], ctx.evaluar(p["regularidad"], ESCALAR) / 100)

    def datos_previa(self, estado, ctx):
        cuerpo = self._cuerpo(estado)
        try:
            return voronoi.datos_previa(cuerpo.forma, self._sitios(cuerpo.forma, ctx), ctx.evaluar(self.p["espesor"]))
        except geo.ErrorGeometria as err:
            raise ErrorOperacion(str(err)) from err

    def _relleno(self, forma, ctx, patron):
        p, evaluar = self.p, ctx.evaluar
        opciones = {}
        if patron in PATRONES_CON_CELDA:
            opciones["celda"] = evaluar(p["celda"])
        if patron in PATRONES_CON_SEMILLA:
            opciones["semilla"] = p["semilla"]
        if patron in celosias.TPMS:
            opciones["tipo"] = p["tipo"]
        elif patron == "spinodoid":
            opciones.update(densidad=evaluar(p["densidad"], ESCALAR), angulos=[evaluar(p[k], ANGULO) for k in ANGULOS_CONO])
        elif patron == "honeycomb":
            opciones.update(amplitud=evaluar(p["amplitud"]), onda=evaluar(p["onda"]))
        elif patron == "delaunay":
            opciones["puntos_delaunay"] = p["puntos_delaunay"]
        elif patron == "voronoi":
            opciones["puntos"] = self._sitios(forma, ctx)
        elif patron == "voronoi_organico":
            opciones.update(celdas=p["celdas"], agujero=evaluar(p["agujero"], ESCALAR))
        if patron != "spinodoid":
            opciones["espesor"] = evaluar(p["espesor"])
        return celosias.relleno_celosia(forma, patron, piel=evaluar(p.get("piel", "0 mm")),
                                       suavidad=evaluar(p["suavidad"], ESCALAR), espesor_min=evaluar(p["espesor_min"]),
                                       avisar=ctx.aviso, **opciones)

    def ejecutar(self, estado, ctx):
        cuerpo, patron = self._cuerpo(estado), self.patron
        if motivo := deshabilitado.motivo(f"celosia.patron.{patron}"):
            raise ErrorOperacion(motivo)
        try:
            if self.TIPO == "voronoi_3d":    # H-120: este paso anterior conserva cuerpo, tipo sólido y referencias.
                cuerpo.forma = voronoi.estructura(cuerpo.forma, self._sitios(cuerpo.forma, ctx), ctx.evaluar(self.p["espesor"]))
                return
            malla = self._relleno(cuerpo.forma, ctx, patron)
        except geo.ErrorGeometria as err:
            raise ErrorOperacion(str(err)) from err
        estado.nuevo_cuerpo(self.id, malla, "malla", nombre=cuerpo.nombre, apariencia=cuerpo.apariencia,
                            material=cuerpo.material, componente=cuerpo.componente)
        del estado.cuerpos[cuerpo.id]


class OpVoronoi(OpCelosia):
    TIPO, ETIQUETA = "voronoi_3d", "Voronoi 3D"
    PARAMS = {"cuerpo": "", "espesor": "0.8 mm", "semilla": 42, **_BARRAS}
    EXPRESIONES = ("espesor", "regularidad")
    OPCIONES = {"modo": OpCelosia.OPCIONES["modo"]}


class OpVoronoiOrganico(OpCelosia):
    TIPO, ETIQUETA = "voronoi_organico", "Voronoi orgánico"
    PARAMS = {"cuerpo": "", "espesor": "2 mm", "suavidad": "50", "semilla": 42, "espesor_min": "0.8 mm", **_ORGANICO}
    EXPRESIONES = ("espesor", "agujero", "suavidad", "espesor_min")
    OPCIONES = {}


registrar_operacion(OpCelosia, OpVoronoi, OpVoronoiOrganico)
