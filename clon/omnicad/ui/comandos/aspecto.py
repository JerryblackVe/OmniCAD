# -*- coding: utf-8 -*-
"""
MODIFICAR › Aspecto (tecla A), como el panel de Fusion: «Aplicar a» cuerpos o caras, «En este diseño» (miniaturas con su
menú), la biblioteca con buscador, familias y pestañas, el selector rápido y el Editor de materiales.

Lo que se elige se ve en el modelo al instante (`ventana._previa_aspecto`, sin tocar el documento); «Cancelar» lo
descarta y «Aceptar» lo escribe con las mismas funciones que las herramientas `set_appearance`, `edit_appearance` y
`manage_appearance` (`timeline/aspectos_doc.py`), en UN paso de deshacer.
"""
import copy
import json

from PySide6.QtCore import QEvent, QObject, Qt

from ... import api
from ...api.herramientas_aspecto import muestrear_aspecto
from ...nucleo import geometria as geo
from ...timeline import aspectos_doc as ad
from ..aspectos_ui import MIME_ASPECTO, PanelAspectos, RadiosAplicarA
from ..comando import Comando, ErrorComando, Personalizado, Seleccion, Texto, hit_desde_ref


def _rgb_de(texto):
    texto = (texto or "").strip().lstrip("#")
    if not texto:
        return None
    try:
        if len(texto) != 6:
            raise ValueError(texto)
        return [int(texto[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    except ValueError as e:
        raise ErrorComando("El color tiene que tener el formato #rrggbb.") from e


class _GestosAspecto(QObject):
    def __init__(self, panel, muestras):
        super().__init__(panel)
        self.panel, self.muestras = panel, muestras
        self.visores = [(v, v.acceptDrops()) for v in panel.ctx.ventana.area.visores]
        self.pulsado = False
        for visor, _ in self.visores:
            visor.setAcceptDrops(True)
            visor.installEventFilter(self)

    def cerrar(self):
        for visor, recibia in self.visores:
            visor.removeEventFilter(self)
            visor.setAcceptDrops(recibia)

    def _marcar_destino(self, caras, mensaje=""):
        boton = self.panel.filas_sel["caras" if caras else "cuerpos"].boton
        boton.setProperty("error_aspecto", bool(mensaje))
        boton.style().unpolish(boton)
        boton.style().polish(boton)
        if mensaje:
            self.panel._mostrar(mensaje, tipo="invalido")

    def eventFilter(self, visor, e):
        tipo = e.type()
        panel, muestras = self.panel, self.muestras
        if tipo == QEvent.MouseButtonPress and muestras.gotero.isChecked() and e.button() == Qt.LeftButton:
            self.pulsado = True
            return True
        if tipo == QEvent.MouseButtonRelease and self.pulsado and e.button() == Qt.LeftButton:
            self.pulsado = False
            caras = panel.valores.get("aplicar_a") == "caras"
            hit = visor.elegir_entidad(e.position(), {"cara"} if caras else {"cuerpo"})
            if hit is None:
                self._marcar_destino(caras, "Tocá una cara." if caras else "Tocá un cuerpo.")
            else:
                self._marcar_destino(caras)
                cid = hit["ref"]["cuerpo"]
                malla = next((m for m in visor._mallas if m["id"] == cid), None)
                base = None if malla is None else malla["color"] or visor._color(malla["indice"])
                ref = hit["ref"] if caras else None
                a = next((a for a, c, r in reversed(panel.valores.get("pintadas", ())) if c == cid
                          and (r is None or r == ref)), None)
                if a is None:
                    a, _ = muestrear_aspecto(panel.ctx.doc, panel.ctx.estado.cuerpos[cid], ref, base)
                muestras.gotero.setChecked(False)
                muestras.elegir(muestras.entrada(a.get("id")) or a)
            return True
        if tipo not in (QEvent.DragEnter, QEvent.DragMove, QEvent.Drop):
            return False
        if muestras.arrastrado is None or not e.mimeData().hasFormat(MIME_ASPECTO):
            return False
        if tipo == QEvent.Drop:
            caras = panel.valores.get("aplicar_a") == "caras"
            hit = visor.elegir_entidad(e.position(), {"cara"} if caras else {"cuerpo"})
            if hit is None:
                self._marcar_destino(caras, "Soltá sobre una cara." if caras else "Soltá sobre un cuerpo.")
                e.ignore()
                return True
            self._marcar_destino(caras)
            cid = hit["ref"]["cuerpo"]
            ref = hit["ref"] if caras else None
            pintadas = [(a, c, r) for a, c, r in panel.valores.get("pintadas", ())
                        if c != cid or (ref is not None and r != ref)]
            clave = "caras" if caras else "cuerpos"
            seleccion = panel.valores.get(clave) or []
            resto = [h for h in seleccion if h["ref"] != hit["ref"]]
            if len(resto) != len(seleccion):
                panel.set_valor(clave, resto)
            panel._cambiar("pintadas", [*pintadas, (copy.deepcopy(muestras.arrastrado), cid, ref)])
        e.acceptProposedAction()
        return True


class Aspecto(Comando):
    CLAVE, TITULO, ICONO, ATAJO = "aspecto", "Aspecto", "aspecto", "A"
    AYUDA = ("Elegí o arrastrá una muestra sobre el modelo; el gotero copia el aspecto de una cara o un cuerpo. "
             "Aceptá para guardar los cambios de aspecto sin cambiar el material físico.")
    SIN_OP, PREVIA = True, False
    ACEPTAR_A_LA_DERECHA = True
    MODIFICADORES = {}
    ANCHO_PANEL = "ancho"          # la biblioteca con buscador, pestañas y miniaturas necesita el panel ancho

    @staticmethod
    def verificar(ctx):
        from .modificar import _con_cuerpos
        return _con_cuerpos(ctx)

    def campos(self, ctx):
        return [Personalizado("aplicar_a", "", self._radios, "cuerpos", ancho_completo=True),
                Seleccion("cuerpos", "", {"cuerpo"}, maximo=None, texto_boton="Elegir cuerpos",
                          visible_si=lambda v: v.get("aplicar_a") != "caras"),
                Seleccion("caras", "", {"cara"}, maximo=None, texto_boton="Elegir caras",
                          visible_si=lambda v: v.get("aplicar_a") == "caras"),
                Personalizado("aspecto", "", self._panel, None, ancho_completo=True),
                Texto("hex", "Color personalizado (#rrggbb)", "", visible_si=lambda v: False)]

    # ------------------------------------------------------------ widgets
    def _radios(self, panel):
        if panel.valores.get("caras") and not panel.valores.get("cuerpos"):
            panel.valores["aplicar_a"] = "caras"      # caras elegidas antes de abrir: se ven y se pintan
        w = RadiosAplicarA(panel.valores.get("aplicar_a") or "cuerpos", horizontal=True)
        w.cambiado.connect(lambda valor: (self._cambiar_foco(panel, valor), panel._cambiar("aplicar_a", valor)))
        return w

    @staticmethod
    def _cambiar_foco(panel, valor):
        """Al cambiar entre cuerpos y caras, la selección activa pasa al campo que corresponde."""
        panel.valores["aplicar_a"] = valor
        panel._actualizar_visibles()
        panel._activar(next((c for c in panel.campos if c.clave == ("caras" if valor == "caras" else "cuerpos")), None))

    def _panel(self, panel):
        ajustes = panel.ctx.ventana.prefs.q if panel.ctx.ventana is not None else None
        experto = ajustes is not None and ajustes.value("interfaz/modo") == "experto"
        w = PanelAspectos(ad.lista(panel.ctx.doc), visor=True,
                          experto=experto and ajustes.value("aspecto/mas_opciones", True, type=bool))
        if experto:
            w.opciones.plegada.connect(lambda abierta: ajustes.setValue("aspecto/mas_opciones", abierta))
        w.usados = {a["id"] for a in w.diseno if any(ad.usos(panel.ctx.doc, a["id"]))}
        w.elegir_usos.connect(lambda aid: self._elegir_usos(panel, aid))
        w.cambiado.connect(lambda: self._avisar(panel, w))
        w.sobre_muestra.connect(lambda a: panel._cambiar("muestra_sobre", a))
        self._widget_panel = w
        return w

    @staticmethod
    def _avisar(panel, w):
        panel.valores["aspecto"] = copy.deepcopy(w.elegido)
        panel.valores["quitar_usos"] = sorted(w.quitar_usos)
        if panel.valores.get("diseno") != w.diseno:
            panel._cambiar("diseno", copy.deepcopy(w.diseno))
        else:
            panel._cambiar("aspecto", panel.valores["aspecto"])

    # ------------------------------------------------------------ vista previa (sin tocar el documento)
    @staticmethod
    def _objetivos(v):
        """([ids de cuerpos], [(id de cuerpo, referencia de cara)]) de lo elegido según «Aplicar a»."""
        if v.get("aplicar_a") == "caras":
            return [], [(h["ref"]["cuerpo"], h["ref"]) for h in v.get("caras") or []]
        return list(dict.fromkeys(h["ref"]["cuerpo"] for h in v.get("cuerpos") or [])), []

    def _previa(self, v, doc):
        previa = {"cuerpos": {}, "caras": [], "opacidad": {}, "opacidad_caras": {}}
        sin_caras, sin_apariencia, quitar_caras = set(), set(), set()
        caras_rgb = {}

        def pintar(a, cuerpos, caras, reemplazar_caras=True):
            for cid in cuerpos:
                previa["cuerpos"][cid] = a["color"]
                previa["opacidad"][cid] = 1 - a.get("transparencia", 0)
                if reemplazar_caras:
                    sin_caras.add(cid)
                    for k in [k for k in caras_rgb if k[0] == cid]:
                        del caras_rgb[k]
                        del previa["opacidad_caras"][k]
                sin_apariencia.discard(cid)
            for cid, r in caras:
                k = (cid, _clave_ref(r))
                caras_rgb[k] = (cid, r, a["color"])
                previa["opacidad_caras"][k] = 1 - a.get("transparencia", 0)

        originales = {a["id"]: a for a in ad.lista(doc)}
        for a in v.get("diseno") or []:           # un aspecto del diseño editado: quienes lo usan ya lo muestran
            o = originales.get(a["id"])
            if o is not None and o != a:
                cuerpos, caras = ad.usos_seleccionables(doc, a["id"])
                pintar(a, cuerpos, caras, reemplazar_caras=False)
        for aid in v.get("quitar_usos") or []:    # «Quitar y suprimir»: la vista los deja como estaban
            cuerpos, caras = ad.usos(doc, aid)
            previa["cuerpos"] = {c: rgb for c, rgb in previa["cuerpos"].items() if c not in cuerpos}
            for c, r in caras:
                k = (c, _clave_ref(r))
                quitar_caras.add(k)
                caras_rgb.pop(k, None)
                previa["opacidad_caras"].pop(k, None)
            for c in cuerpos:
                previa["opacidad"][c] = 1.0
            sin_apariencia.update(cuerpos)
        for a, cid, ref in v.get("pintadas", ()):
            pintar(a, [cid] if ref is None else [], [(cid, ref)] if ref is not None else [])
        rgb = _rgb_de(v.get("hex"))
        a = v.get("muestra_sobre") or ({"color": rgb} if rgb is not None else v.get("aspecto"))
        if a is not None:
            cuerpos, caras = self._objetivos(v)
            pintar(a, cuerpos, caras)
        previa["caras"] = list(caras_rgb.values())
        previa["sin_caras"] = sin_caras
        previa["quitar_caras"] = quitar_caras
        previa["sin_apariencia"] = sin_apariencia
        return previa

    def preparar_panel(self, panel):
        panel.visor.set_resalte_contorno(True)       # lo elegido se marca con el contorno: el color real se ve entero
        self._panel_comando = panel
        self._gestos = _GestosAspecto(panel, self._widget_panel) if panel.ctx.ventana is not None else None
        self._actualizar_muestra(panel)
        self._widget_panel.gotero.toggled.connect(
            lambda activo: panel._mostrar("Tocá una cara o un cuerpo para copiar su aspecto." if activo else "",
                                            tipo="instruccion"))

    def al_cambiar(self, panel, clave):
        if clave in ("cuerpos", "caras", "aplicar_a", "pintadas", "diseno"):
            self._actualizar_muestra(panel)

    def _actualizar_muestra(self, panel):
        v, doc, estado = panel.valores, panel.ctx.doc, panel.ctx.estado
        cuerpos, caras = self._objetivos(v)
        mallas = {m["id"]: m for m in panel.visor._mallas}
        aspectos = []
        for cid, ref in [*((c, None) for c in cuerpos), *caras]:
            if cid not in estado.cuerpos:
                continue
            m = mallas.get(cid)
            base = None if m is None else m["color"] or panel.visor._color(m["indice"])
            a = next((a for a, c, r in reversed(v.get("pintadas", ())) if c == cid and (r is None or r == ref)), None)
            if a is None:
                a, origen = muestrear_aspecto(doc, estado.cuerpos[cid], ref, base)
                if a.get("id") in self._widget_panel.quitar_usos:
                    a, _ = muestrear_aspecto(doc, estado.cuerpos[cid], None,
                                            ignorar_apariencia=origen == "body")
                a = self._widget_panel.entrada(a.get("id")) or a
            aspectos.append(a)
        self._widget_panel.mostrar_actuales(aspectos)

    @staticmethod
    def _elegir_usos(panel, aid):
        cuerpos, caras = ad.usos_seleccionables(panel.ctx.doc, aid)
        estado = panel.ctx.estado
        mallas = {m["id"]: m["v"] for m in panel.visor._mallas}
        seleccion = {
            "cuerpos": [hit_desde_ref({"tipo": "cuerpo", "cuerpo": c}, estado, mallas) for c in cuerpos],
            "caras": [hit_desde_ref(ref, estado, mallas) for _, ref in caras],
        }
        modo = panel.valores["aplicar_a"]
        panel.set_valores(seleccion)
        if not seleccion[modo]:
            panel.widgets["aplicar_a"].set_valor("caras" if caras else "cuerpos")
        else:
            panel.comando._actualizar_muestra(panel)

    def mostrar(self, v, ctx):
        ventana = ctx.ventana
        if ventana is None:
            return
        ventana._previa_aspecto = self._previa(v, ctx.doc)
        ventana._refrescar_previa_aspecto()
        motivo = self._falta(v, ctx.doc)
        self._panel_comando.boton_ok.setEnabled(not motivo)
        self._panel_comando.boton_ok.setToolTip(motivo or "Aceptar (Intro)")

    def al_cerrar(self, ctx):
        if getattr(self, "_gestos", None) is not None:
            self._gestos.cerrar()
        ventana = ctx.ventana
        if ventana is not None:
            ventana.visor.set_resalte_contorno(False)
        if ventana is not None and ventana._previa_aspecto:
            ventana._previa_aspecto = {}
            ventana._refrescar_previa_aspecto()

    def _falta(self, v, doc):
        elegido = v.get("aspecto") is not None or bool(v.get("hex"))
        hay_edicion = v.get("diseno") is not None and v["diseno"] != ad.lista(doc)
        if elegido and not any(self._objetivos(v)) and not v.get("pintadas") and not hay_edicion:
            return "Seleccioná las caras." if v.get("aplicar_a") == "caras" else "Seleccioná los cuerpos."
        if not elegido and not v.get("pintadas") and not hay_edicion:
            return "Elegí un aspecto o «En este diseño»."
        return ""

    # ------------------------------------------------------------ Aceptar
    def aplicar(self, v, ctx):
        doc = ctx.doc
        cuerpos, caras = self._objetivos(v)
        rgb = _rgb_de(v.get("hex"))
        elegido = v.get("aspecto")
        diseno = v.get("diseno")
        hay_cambios = diseno is not None and diseno != ad.lista(doc)
        if motivo := self._falta(v, doc):
            raise ErrorComando(motivo)
        with api.Sesion(doc).transaccion():          # un solo paso de deshacer para todo lo que hace Aceptar
            try:
                if hay_cambios:
                    ad.reemplazar_lista(doc, diseno, v.get("quitar_usos") or ())
                for a, cid, ref in v.get("pintadas", ()):
                    ad.aplicar_panel(doc, None, a, [cid] if ref is None else [], [(cid, ref)] if ref is not None else [])
                if cuerpos or caras:
                    ad.aplicar_panel(doc, None, elegido, cuerpos, caras, rgb)
            except geo.ErrorGeometria as e:
                raise ErrorComando(str(e)) from e


def _clave_ref(ref):
    return json.dumps(ref, sort_keys=True, default=str)
