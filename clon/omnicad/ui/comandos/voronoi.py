"""Edición en el dibujo de los puntos de Voronoi (barras) dentro de Celosía."""
import math

from PySide6.QtCore import QEvent, QObject, Qt

from ...nucleo import voronoi

from ..comando import ErrorComando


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
        if v.get("patron") != "voronoi" or v.get("modo") != "manual" or modo == "mover" or not v.get("cuerpo"):
            return False
        self._capturado = True
        self.comando.editar_en_vista(self.panel, modo, evento.position())
        return True


class EditorPuntosVoronoi:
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
        if v.get("patron") != "voronoi" or v.get("modo") != "automatico" or not cuerpo:
            return None
        return cuerpo[0]["ref"]["cuerpo"], v["cantidad"], v["regularidad"], v["semilla"]

    def manipuladores(self, ctx, v):
        from .. import manipuladores as mp
        if v.get("patron") != "voronoi":
            return []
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
        if (clave == "modo" and panel.valores.get("patron") == "voronoi"
                and panel.valores.get("modo") == "manual" and not panel.valores.get("puntos")):
            firma = self._firma_auto(dict(panel.valores, modo="automatico"))
            if firma is not None and firma == getattr(self, "_firma_generados", None):
                panel.set_valor("puntos", self._texto_puntos(self._generados))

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
