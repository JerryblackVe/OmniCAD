"""Tarjeta nativa de Sólido › Modificar › Voronoi 3D."""
import math

from PySide6.QtCore import QEvent, QObject, Qt

from ...nucleo import voronoi

from ...timeline.ops_voronoi import OpVoronoi, OpVoronoiOrganico
from ...timeline.parametros import ESCALAR
from ..comando import (Comando, Deslizador, Entero, ErrorComando, ErrorSeleccion, Expresion,
                       Opciones, Seleccion, Texto, hits_cuerpos)
from . import registrar


class _EditorPuntos(QObject):
    """Captura clics solamente en los modos explícitos Agregar y Quitar."""

    def __init__(self, comando, panel):
        super().__init__(panel)
        self.comando, self.panel = comando, panel
        self._capturado = False

    def eventFilter(self, objeto, evento):
        if objeto is not self.panel.visor or self.panel.cerrando:
            return False
        tipo = evento.type()
        if tipo == QEvent.MouseButtonRelease and self._capturado and evento.button() == Qt.LeftButton:
            self._capturado = False
            return True
        if tipo != QEvent.MouseButtonPress or evento.button() != Qt.LeftButton:
            return False
        v = self.panel.valores
        modo = v.get("editar_puntos", "mover")
        if v.get("modo") != "manual" or modo == "mover" or not v.get("cuerpo"):
            return False
        self._capturado = True
        self.comando.editar_en_vista(self.panel, modo, evento.position())
        return True


class Voronoi3D(Comando):
    CLAVE, TITULO, ICONO = "voronoi_3d", "Voronoi 3D", "voronoi"
    CLASE_OP = OpVoronoi
    ACEPTAR_A_LA_DERECHA = True
    AYUDA = "Convierte un sólido en una red de barras. Arrastrá los puntos o escribí sus coordenadas."

    def verificar(self, ctx):
        if not any(getattr(c, "tipo", "solido") == "solido" for c in ctx.estado.cuerpos.values()):
            return "Seleccioná un sólido."
        return None

    def campos(self, ctx):
        return [Opciones("modo", "Puntos", {"automatico": "Automáticos", "manual": "Manuales"}),
                Seleccion("cuerpo", "Sólido", {"cuerpo"}),
                Deslizador("cantidad", "Cantidad de puntos", 5, 3, 200,
                           visible_si=lambda v: v.get("modo") == "automatico"),
                Texto("puntos", "Coordenadas (mm)", "", visible_si=lambda v: v.get("modo") == "manual",
                      ayuda="Cada punto: X Y Z; separá puntos con punto y coma."),
                Expresion("espesor", "Espesor", "0.8 mm", validar=voronoi._validar_espesor),
                Deslizador("regularidad", "Regularidad (%)", 65, 0, 100,
                           visible_si=lambda v: v.get("modo") == "automatico"),
                Opciones("editar_puntos", "Editar puntos", {"mover": "Mover", "agregar": "Agregar", "quitar": "Quitar"},
                         avanzado=True, visible_si=lambda v: v.get("modo") == "manual",
                         ayuda="Elegí Agregar o Quitar y hacé clic en el sólido o un punto."),
                Entero("semilla", "Variación", 42, 0, 2**31-1, avanzado=True,
                       visible_si=lambda v: v.get("modo") == "automatico")]

    @staticmethod
    def _leer_puntos(texto):
        try:
            puntos = [[float(x.replace(",", ".")) for x in fila.split()] for fila in texto.split(";") if fila.strip()]
            if not 3 <= len(puntos) <= 200 or any(len(p) != 3 or not all(map(math.isfinite, p)) for p in puntos):
                raise ValueError
        except ValueError as err:
            raise ErrorComando("Ingresá de 3 a 200 puntos XYZ.") from err
        return puntos

    @staticmethod
    def _texto_puntos(puntos):
        return "; ".join(" ".join(f"{x:.17g}" for x in punto) for punto in puntos)

    @staticmethod
    def _firma_auto(v):
        cuerpo = v.get("cuerpo") or []
        if v.get("modo") != "automatico" or not cuerpo:
            return None
        return cuerpo[0]["ref"]["cuerpo"], v["cantidad"], v["regularidad"], v["semilla"]

    def manipuladores(self, ctx, v):
        from .. import manipuladores as mp
        if v.get("modo") == "manual" and v.get("editar_puntos", "mover") != "mover":
            return []
        sel = v.get("cuerpo") or []
        if not sel:
            return []
        cuerpo = ctx.estado.cuerpos[sel[0]["ref"]["cuerpo"]]
        if getattr(cuerpo, "tipo", "solido") != "solido":
            return []
        if v.get("modo") == "manual":
            try:
                puntos = self._leer_puntos(v["puntos"])
            except ErrorComando:
                return []
        elif self._firma_auto(v) == getattr(self, "_firma_generados", None):
            puntos = getattr(self, "_generados", [])
        else:
            return []

        class AsaPunto(mp.Posicion):
            def empezar(self, g, pos, sub):
                # Arrastre en el plano perpendicular a la vista al agarrar el punto.
                self.normal = mp.unitario(g.rayo(pos)[1])
                return super().empezar(g, pos, sub)

        asas = []
        for i, punto in enumerate(puntos):
            def mover(destino, i=i):
                nuevos = voronoi._mover_punto(cuerpo.forma, puntos, i, destino)
                if nuevos is None:
                    return {}
                # Primero se guarda la lista completa, luego se pasa a manual.
                return {"puntos": self._texto_puntos(nuevos), "modo": "manual"}
            asas.append(AsaPunto(f"voronoi:{i}", punto, (0., 0., 1.), mover, radio_px=5.))
        return asas

    def previa_lista(self, panel, estado):
        datos = getattr(estado, "_voronoi_previa", None)
        firma = self._firma_auto(panel.valores)
        if datos is not None and firma is not None and panel._previa_ok:
            self._firma_generados, self._generados = firma, datos["puntos"]
            if panel.manipuladores is not None:
                panel.manipuladores.actualizar()

    def al_cambiar(self, panel, clave):
        if clave == "modo" and panel.valores.get("modo") == "manual" and not panel.valores.get("puntos"):
            firma = self._firma_auto(dict(panel.valores, modo="automatico"))
            if firma is not None and firma == getattr(self, "_firma_generados", None):
                panel.set_valor("puntos", self._texto_puntos(self._generados))

    def construir(self, v, ctx):
        if not v.get("cuerpo"):
            raise ErrorSeleccion("cuerpo", "Seleccioná un sólido.")
        cuerpo = v["cuerpo"][0]["ref"]["cuerpo"]
        if getattr(ctx.estado.cuerpos[cuerpo], "tipo", "solido") != "solido":
            raise ErrorComando("Voronoi necesita un sólido.")
        if ctx.evaluar(v["espesor"]) <= 0:
            raise ErrorComando("El espesor debe ser positivo.")
        puntos = self._leer_puntos(v["puntos"]) if v["modo"] == "manual" else []
        return self.crear_op(OpVoronoi, v, ctx, cuerpo=cuerpo, modo=v["modo"], puntos=puntos,
                             cantidad=v["cantidad"], espesor=v["espesor"], regularidad=str(v["regularidad"]), semilla=v["semilla"])

    def editar_en_vista(self, panel, modo, pos):
        v = panel.valores
        try:
            puntos = self._leer_puntos(v["puntos"])
        except ErrorComando as err:
            panel._mostrar(str(err), tipo="invalido")
            return
        cuerpo = panel.ctx.estado.cuerpos[v["cuerpo"][0]["ref"]["cuerpo"]]
        if modo == "agregar":
            if len(puntos) >= 200:
                panel._mostrar("Máximo de 200 puntos.", tipo="aviso")
                return
            origen, direccion = panel.visor.rayo(pos)
            nuevos = voronoi.agregar_punto(cuerpo.forma, puntos, origen, direccion)
        else:
            if len(puntos) <= 3:
                panel._mostrar("Conservá al menos 3 puntos.", tipo="aviso")
                return
            proyectados, visibles = panel.visor.puntos_pantalla(puntos)
            nuevos = voronoi.quitar_punto(puntos, proyectados, visibles, (pos.x(), pos.y()))
        if nuevos is None:
            panel._mostrar("No se pudo editar ese punto.", tipo="aviso")
            return
        panel.set_valor("puntos", self._texto_puntos(nuevos))

    def preparar_panel(self, panel):
        self._visor = panel.visor
        self._editor_puntos = _EditorPuntos(self, panel)
        self._visor.installEventFilter(self._editor_puntos)
        panel.previa.connect(self._limpiar_previa)

    def _limpiar_previa(self, estado=None):
        if getattr(self, "_visor", None) is not None:
            self._visor.set_capa("voronoi_previa", None)

    def al_cerrar(self, ctx):
        self._limpiar_previa()
        if getattr(self, "_editor_puntos", None) is not None:
            self._visor.removeEventFilter(self._editor_puntos)
            self._editor_puntos = None
        self._visor = None
        self._firma_generados, self._generados = None, []

    def oculta_seleccion(self, valores):
        return bool(valores.get("cuerpo"))

    def analizar_previa(self, v, ctx, estado, visor):
        from .. import estilo_asas
        datos = getattr(estado, "_voronoi_previa", None)
        if datos is not None:
            visor.set_capa("voronoi_previa", [
                ("puntos", datos["puntos"], estilo_asas.rgb("seleccion"), 6.0)])

    def desde_op(self, op, ctx):
        p = op.p
        regularidad = round(ctx.evaluar(p["regularidad"], ESCALAR))
        return dict(p, cuerpo=hits_cuerpos([p["cuerpo"]], ctx.estado), regularidad=regularidad,
                    puntos=self._texto_puntos(p["puntos"]))


registrar(Voronoi3D)


class VoronoiOrganico(Comando):
    """Sólido › Modificar › Voronoi orgánico (P-262): cáscara hueca con un agujero redondeado por celda."""
    CLAVE, TITULO, ICONO = "voronoi_organico", "Voronoi orgánico", "voronoi_organico"
    CLASE_OP = OpVoronoiOrganico
    ACEPTAR_A_LA_DERECHA = True
    AYUDA = "Vacía el sólido, redondea sus aristas y le abre un agujero redondeado por celda. Queda una malla lista para imprimir."

    def verificar(self, ctx):
        return Voronoi3D.verificar(self, ctx)

    def campos(self, ctx):
        return [Seleccion("cuerpo", "Sólido", {"cuerpo"}),
                Deslizador("celdas", "Celdas", 120, 2, 500),
                Expresion("espesor", "Espesor de pared", "2 mm"),
                Deslizador("agujero", "Tamaño de agujero (%)", 85, 10, 90),
                Deslizador("suavidad", "Suavidad (%)", 50, 0, 100),
                Expresion("espesor_min", "Espesor mínimo", f"{self._pared_minima(ctx):g} mm", avanzado=True,
                          ayuda="Pared más fina que se puede imprimir: los nervios no bajan de ahí."),
                Entero("semilla", "Variación", 42, 0, 2**31-1, avanzado=True)]

    @staticmethod
    def _pared_minima(ctx):
        """La de Preferencias › Impresión 3D (P-262b)."""
        if getattr(ctx, "ventana", None) is not None:
            return ctx.ventana.prefs["impresion/pared_min_mm"]
        from ..preferencias import DEFECTOS
        return DEFECTOS["impresion/pared_min_mm"]

    def construir(self, v, ctx):
        if not v.get("cuerpo"):
            raise ErrorSeleccion("cuerpo", "Seleccioná un sólido.")
        cuerpo = v["cuerpo"][0]["ref"]["cuerpo"]
        if getattr(ctx.estado.cuerpos[cuerpo], "tipo", "solido") != "solido":
            raise ErrorComando("Voronoi orgánico necesita un sólido.")
        if ctx.evaluar(v["espesor"]) <= 0:
            raise ErrorComando("El espesor debe ser positivo.")
        if ctx.evaluar(v["espesor_min"]) < 0:
            raise ErrorComando("El espesor mínimo no puede ser negativo.")
        return self.crear_op(OpVoronoiOrganico, v, ctx, cuerpo=cuerpo, celdas=v["celdas"], espesor=v["espesor"],
                             agujero=str(v["agujero"]), suavidad=str(v["suavidad"]), semilla=v["semilla"],
                             espesor_min=v["espesor_min"])

    oculta_seleccion = Voronoi3D.oculta_seleccion      # B-1047: la previa reemplaza al sólido elegido

    def desde_op(self, op, ctx):
        p = op.p
        return dict(p, cuerpo=hits_cuerpos([p["cuerpo"]], ctx.estado),
                    agujero=round(ctx.evaluar(p["agujero"], ESCALAR)), suavidad=round(ctx.evaluar(p["suavidad"], ESCALAR)))


registrar(VoronoiOrganico)
