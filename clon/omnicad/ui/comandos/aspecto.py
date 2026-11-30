# -*- coding: utf-8 -*-
"""
MODIFICAR › Aspecto (tecla A). A diferencia de Fusion, Diseño elige cuerpos y caras en el mismo campo
(P-212, «App para todos», regla 14). Repintar un cuerpo quita los colores propios de sus caras (B-916).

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
from ...nucleo.render_cpu import COLOR_MALLA, COLOR_SUPERFICIE
from ...timeline import aspectos_doc as ad
from ..aspectos_ui import MIME_ASPECTO, PanelAspectos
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

    def _marcar_destino(self, mensaje=""):
        boton = self.panel.filas_sel["objetos"].boton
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
            hit = self._destino(visor, e)
            if hit is None:
                self._marcar_destino("Tocá una cara o un cuerpo.")
            else:
                self._marcar_destino()
                cid = hit["ref"]["cuerpo"]
                malla = next((m for m in visor._mallas if m["id"] == cid), None)
                ref = hit["ref"] if hit["tipo"] == "cara" else None
                a = panel.comando._muestrear(panel, cid, ref, malla)
                muestras.gotero.setChecked(False)
                muestras.elegir(a)
            return True
        if tipo not in (QEvent.DragEnter, QEvent.DragMove, QEvent.Drop):
            return False
        if muestras.arrastrado is None or not e.mimeData().hasFormat(MIME_ASPECTO):
            return False
        if tipo == QEvent.Drop:
            hit = self._destino(visor, e)
            if hit is None:
                self._marcar_destino("Soltá sobre una cara o un cuerpo.")
                e.ignore()
                return True
            self._marcar_destino()
            cid = hit["ref"]["cuerpo"]
            ref = ad.ref_cara_propia(panel.ctx.doc, cid, hit["ref"]) if hit["tipo"] == "cara" else None
            clave = "objetos"
            seleccion = panel.valores.get(clave) or []
            resto = [h for h in seleccion if h["ref"] != hit["ref"]]
            if len(resto) != len(seleccion):
                panel.set_valor(clave, resto)
            panel.comando._anotar(panel, [(copy.deepcopy(muestras.arrastrado), cid, ref)])
        e.acceptProposedAction()
        return True

    @staticmethod
    def _destino(visor, e):
        if e.modifiers() & Qt.ShiftModifier:
            return visor.elegir_entidad(e.position(), {"cuerpo"})
        return (visor.elegir_entidad(e.position(), {"cara", "cuerpo"})
                or visor.elegir_entidad(e.position(), {"cuerpo"}))


class Aspecto(Comando):
    CLAVE, TITULO, ICONO, ATAJO = "aspecto", "Aspecto", "aspecto", "A"
    AYUDA = ("Tocá caras en el modelo y cuerpos en el navegador para elegirlos juntos. "
             "Al usar el gotero o arrastrar una muestra, mantené Mayús para apuntar a un cuerpo.")
    SIN_OP, PREVIA = True, False
    ACEPTAR_A_LA_DERECHA = True
    MODIFICADORES = {}
    ANCHO_PANEL = "ancho"          # la biblioteca con buscador, pestañas y miniaturas necesita el panel ancho

    @staticmethod
    def verificar(ctx):
        from .modificar import _con_cuerpos
        return _con_cuerpos(ctx)

    def campos(self, ctx):
        return [Seleccion("objetos", "", {"cuerpo", "cara"}, maximo=None, texto_boton="Elegir cuerpos y caras"),
                Personalizado("aspecto", "", self._panel, None, ancho_completo=True),
                Texto("hex", "Color personalizado (#rrggbb)", "", visible_si=lambda v: False)]

    # ------------------------------------------------------------ widgets
    def _panel(self, panel):
        ajustes = panel.ctx.ventana.prefs.q if panel.ctx.ventana is not None else None
        experto = ajustes is not None and ajustes.value("interfaz/modo") == "experto"
        w = PanelAspectos(ad.lista(panel.ctx.doc), visor=True,
                          experto=experto and ajustes.value("aspecto/mas_opciones", True, type=bool))
        if experto:
            w.opciones.plegada.connect(lambda abierta: ajustes.setValue("aspecto/mas_opciones", abierta))
        w.usados = {a["id"] for a in w.diseno if any(ad.usos(panel.ctx.doc, a["id"]))}
        w.elegir_usos.connect(lambda aid: self._elegir_usos(panel, aid))
        w.quitar_color.clicked.connect(lambda: self.quitar_color(panel))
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
    def _objetivos(v, doc):
        """([ids de cuerpos], [(id de cuerpo, referencia de cara)]) del único campo de selección."""
        objetos = v.get("objetos") or []
        cuerpos = list(dict.fromkeys(h["ref"]["cuerpo"] for h in objetos if h["tipo"] == "cuerpo"))
        return cuerpos, [(h["ref"]["cuerpo"], ad.ref_cara_propia(doc, h["ref"]["cuerpo"], h["ref"]))
                         for h in objetos if h["tipo"] == "cara"]

    @staticmethod
    def _anotar(panel, cambios):
        pintadas = {(cid, _clave_ref(ref)): (a, cid, ref) for a, cid, ref in panel.valores.get("pintadas", ())}
        for a, cid, ref in cambios:
            if ref is None:
                pintadas = {k: cambio for k, cambio in pintadas.items() if k[0] != cid}
            pintadas[cid, _clave_ref(ref)] = (a, cid, ref)
        panel._cambiar("pintadas", list(pintadas.values()))

    def _destino_quitar(self, panel, hit):
        seleccion = panel.valores.get("objetos") or []
        if hit is not None and all(h["ref"] != hit["ref"] for h in seleccion):
            seleccion = [hit]
        return self._objetivos({"objetos": seleccion}, panel.ctx.doc)

    def _hay_color_propio(self, panel, cuerpos, caras):
        if caras:
            return True
        pintadas = panel.valores.get("pintadas", ())
        quitados = self._widget_panel.quitar_usos
        for cid in cuerpos:
            cambios = {_clave_ref(ref): a for a, c, ref in pintadas if c == cid}
            if any(a is not None for a in cambios.values()):
                return True
            if _clave_ref(None) in cambios:
                continue
            props = panel.ctx.doc.propiedades.get(cid, {})
            if props.get("apariencia") is not None and props.get("aspecto") not in quitados:
                return True
            if any(p.get("aspecto") not in quitados and _clave_ref(ref) not in cambios
                   for ref, p in ad.caras_propias(props)):
                return True
        return False

    def puede_quitar_color(self, panel, hit=None):
        return self._hay_color_propio(panel, *self._destino_quitar(panel, hit))

    def quitar_color(self, panel, hit=None):
        cuerpos, caras = self._destino_quitar(panel, hit)
        if self._hay_color_propio(panel, cuerpos, caras):
            self._widget_panel.elegido = panel.valores["aspecto"] = None
            panel.valores["hex"] = ""
            self._anotar(panel, [(None, cid, ref) for cid, ref in [*((c, None) for c in cuerpos), *caras]])

    def _previa(self, v, doc):
        previa = {"cuerpos": {}, "caras": [], "opacidad": {}, "opacidad_caras": {}}
        sin_apariencia, quitar_caras = set(), set()
        caras_rgb = {}

        def pintar(a, cuerpos, caras):
            for cid in cuerpos:
                previa["cuerpos"][cid] = a["color"]
                previa["opacidad"][cid] = 1 - a.get("transparencia", 0)
                sin_apariencia.discard(cid)
            for cid, r in caras:
                k = (cid, _clave_ref(r))
                caras_rgb[k] = (cid, r, a["color"])
                previa["opacidad_caras"][k] = 1 - a.get("transparencia", 0)

        def quitar(cuerpos, caras):
            for cid in cuerpos:
                previa["cuerpos"].pop(cid, None)
                previa["opacidad"].pop(cid, None)
                sin_apariencia.add(cid)
            for cid, ref in caras:
                k = (cid, _clave_ref(ref))
                quitar_caras.add(k)
                caras_rgb.pop(k, None)
                previa["opacidad_caras"].pop(k, None)

        def quitar_caras_de(cuerpos):
            if cuerpos:
                quitar([], [(cid, ref) for cid in cuerpos
                            for ref, _ in ad.caras_propias(doc.propiedades.get(cid, {}))])
                quitar([], [(cid, ref) for cid, ref, _ in caras_rgb.values() if cid in cuerpos])

        originales = {a["id"]: a for a in ad.lista(doc)}
        for a in v.get("diseno") or []:           # un aspecto del diseño editado: quienes lo usan ya lo muestran
            o = originales.get(a["id"])
            if o is not None and o != a:
                cuerpos, caras = ad.usos_seleccionables(doc, a["id"])
                pintar(a, cuerpos, caras)
        for aid in v.get("quitar_usos") or []:
            quitar(*ad.usos(doc, aid))
        for a, cid, ref in v.get("pintadas", ()):
            destino = ([cid], []) if ref is None else ([], [(cid, ref)])
            quitar_caras_de(destino[0])
            if a is None:
                quitar(*destino)
            else:
                pintar(a, *destino)
        rgb = _rgb_de(v.get("hex"))
        a = v.get("muestra_sobre") or ({"color": rgb} if rgb is not None else v.get("aspecto"))
        if a is not None:
            cuerpos, caras = self._objetivos(v, doc)
            quitar_caras_de(cuerpos)
            pintar(a, cuerpos, caras)
        previa["caras"] = list(caras_rgb.values())
        previa["quitar_caras"] = quitar_caras
        previa["propiedades"] = ad.sin_aspecto_propio(doc.propiedades, sin_apariencia)
        return previa

    def preparar_panel(self, panel):
        panel.visor.set_resalte_contorno(True)       # lo elegido se marca con el contorno: el color real se ve entero
        self._panel_comando = panel
        self._gestos = _GestosAspecto(panel, self._widget_panel) if panel.ctx.ventana is not None else None
        self._actualizar_muestra(panel)
        self._widget_panel.gotero.toggled.connect(
            lambda activo: panel._mostrar("Tocá una cara (Mayús para un cuerpo)." if activo else "",
                                            tipo="instruccion"))

    def al_cambiar(self, panel, clave):
        if clave in ("objetos", "pintadas", "diseno"):
            self._actualizar_muestra(panel)

    def _actualizar_muestra(self, panel):
        cuerpos, caras = self._objetivos(panel.valores, panel.ctx.doc)
        mallas = {m["id"]: m for m in panel.visor._mallas}
        self._widget_panel.quitar_color.setEnabled(self._hay_color_propio(panel, cuerpos, caras))
        self._widget_panel.mostrar_actuales([
            self._muestrear(panel, cid, ref, mallas.get(cid))
            for cid, ref in [*((c, None) for c in cuerpos), *caras] if cid in panel.ctx.estado.cuerpos])

    def _muestrear(self, panel, cid, ref, malla):
        doc, cuerpo = panel.ctx.doc, panel.ctx.estado.cuerpos[cid]
        w = self._widget_panel
        pintadas = {None if r is None else _clave_ref(r): a
                    for a, c, r in panel.valores.get("pintadas", ()) if c == cid}
        base = cuerpo.apariencia or {"malla": COLOR_MALLA, "superficie": COLOR_SUPERFICIE}.get(cuerpo.tipo)
        if base is None and malla is not None:
            base = panel.visor._color(malla["indice"])
        if ref is not None:
            ref = ad.ref_cara_propia(doc, cid, ref)
            clave = _clave_ref(ref)
            if clave in pintadas:
                if pintadas[clave] is not None:
                    return pintadas[clave]
            elif None not in pintadas:
                a, origen = muestrear_aspecto(doc, cuerpo, ref, base)
                if origen == "face" and a.get("id") not in w.quitar_usos:
                    return w.entrada(a.get("id")) or a
        if (a := pintadas.get(None)) is not None:
            return a
        sin_aspecto = {c for a, c, r in panel.valores.get("pintadas", ()) if a is None and r is None}
        for aid in w.quitar_usos:
            sin_aspecto.update(ad.usos(doc, aid)[0])
        a, _ = muestrear_aspecto(doc, cuerpo, color_base=base, sin_aspecto=sin_aspecto)
        return w.entrada(a.get("id")) or a

    @staticmethod
    def _elegir_usos(panel, aid):
        cuerpos, caras = ad.usos_seleccionables(panel.ctx.doc, aid)
        estado = panel.ctx.estado
        mallas = {m["id"]: m["v"] for m in panel.visor._mallas}
        refs = [{"tipo": "cuerpo", "cuerpo": c} for c in cuerpos] + [ref for _, ref in caras]
        panel.set_valor("objetos", [hit_desde_ref(ref, estado, mallas) for ref in refs])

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
        if elegido and not v.get("objetos") and not v.get("pintadas") and not hay_edicion:
            return "Elegí los cuerpos o caras que querés pintar."
        if not elegido and not v.get("pintadas") and not hay_edicion:
            return "Elegí un aspecto o «En este diseño»."
        return ""

    # ------------------------------------------------------------ Aceptar
    def aplicar(self, v, ctx):
        doc = ctx.doc
        cuerpos, caras = self._objetivos(v, doc)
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
                    destino = ([cid], []) if ref is None else ([], [(cid, ref)])
                    if a is None:
                        ad.quitar(doc, *destino, quitar_caras=True)
                    else:
                        ad.aplicar_panel(doc, None, a, *destino)
                ad.aplicar_panel(doc, None, elegido, cuerpos, caras, rgb)
            except geo.ErrorGeometria as e:
                raise ErrorComando(str(e)) from e


def _clave_ref(ref):
    return json.dumps(ref, sort_keys=True, default=str)
