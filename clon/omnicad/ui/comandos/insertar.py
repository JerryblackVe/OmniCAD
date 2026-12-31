# -*- coding: utf-8 -*-
"""INSERTAR: archivos DXF y SVG como bocetos sobre un plano o una cara (Fusion: SLD-INS-DXF, SLD-INS-SVG)."""
import io
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QPushButton

from ...nucleo.calcomanias import cubrir, superficie, texto_mm
from ...timeline.operaciones import ErrorOperacion, OpBoceto
from ...timeline.ops_insertar import OpLienzo
from ...timeline.parametros import ANGULO, ESCALAR, ErrorExpresion
from ..calibrar import CapaCalibrar
from ..comando import (Casilla, Comando, Deslizador, Entero, ErrorArchivo, ErrorComando, Expresion, Info, Opciones,
                       Personalizado, Porcentaje, Seleccion, Texto, exigir)
from ..visor3d import AVISO_IMAGEN, IMAGEN_GRANDE
from . import registrar


def _plano_de_hit(hit):
    """Parámetros `plano`/`marco`/`cara` de OpBoceto según lo elegido (en una cara, su referencia persistente)."""
    ref = hit["ref"]
    if ref["tipo"] == "plano":
        return {"plano": ref["id"], "marco": None, "cara": None}
    if ref["tipo"] == "cara" and hit.get("plano") is not None:
        return {"plano": "cara", "marco": hit["plano"].marco(), "cara": ref}
    raise ErrorComando("Elegí un plano o una cara plana.")


class _InsertarArchivo2D(Comando):
    EXTENSIONES = ()

    def campos(self, ctx):
        return [Seleccion("plano", "Plano o cara", {"plano", "cara_plana"}),
                Texto("archivo", "Archivo", ""), Expresion("escala", "Escala", "1", ESCALAR, rango=(0, 1e6)),
                Expresion("dx", "Desplazamiento X", "0 mm", avanzado=True), Expresion("dy", "Desplazamiento Y", "0 mm", avanzado=True),
                Expresion("angulo", "Ángulo", "0 deg", ANGULO, avanzado=True),
                Casilla("voltear_h", "Volteo horizontal", avanzado=True),
                Casilla("voltear_v", "Volteo vertical", avanzado=True)]

    def manipuladores(self, ctx, v):
        """Gizmo del dibujo sobre el plano: mover, girar, escalar (si tiene «escala») y voltear."""
        from .. import manipuladores as mp
        from ...timeline import entidades
        from .comunes import evaluar_o_cero
        sel = v.get("plano") or []
        if not sel or sel[0].get("plano") is None:
            return []
        return mp.asas_imagen(entidades.como_plano(entidades.resolver(sel[0]["ref"], ctx.estado)),
                              evaluar_o_cero(ctx, v.get("dx")), evaluar_o_cero(ctx, v.get("dy")),
                              escala="escala" in v, volteo=("voltear_h", "voltear_v"))

    def leer(self, ruta, v=None):
        raise NotImplementedError

    def clave_filtro(self, v):
        """Lo que, además del archivo, cambia las primitivas leídas (para no leer de nuevo en cada vista previa)."""
        return ()

    def transformacion(self, v, ctx):
        """Argumentos de `boceto_desde_primitivas` según el diálogo."""
        return {"escala": ctx.evaluar(v["escala"], ESCALAR),
                "desplazamiento": (ctx.evaluar(v["dx"]), ctx.evaluar(v["dy"])),
                "angulo": ctx.evaluar(v["angulo"], ANGULO),
                "voltear_h": bool(v.get("voltear_h")), "voltear_v": bool(v.get("voltear_v"))}

    def primitivas(self, v):
        """Lo que trae el archivo elegido, leído una sola vez mientras no cambien el archivo ni el filtro, también si
        lo que trae está mal (B-1693). Un error del sistema (otro programa lo tiene tomado) se reintenta."""
        ruta = (v.get("archivo") or "").strip()
        if not ruta or not Path(ruta).is_file():
            raise ErrorComando("Elegí el archivo (Archivo › ruta completa).")
        clave = (ruta, Path(ruta).stat().st_mtime, self.clave_filtro(v))
        if getattr(self, "_clave", None) != clave:
            self._prims, self._fallo = None, ""
            try:
                self._prims = self.leer(ruta, v)
            except (ValueError, OSError) as e:
                self._fallo = f"No se pudo leer el archivo: {e}"
                # Al soltarse no cambian ruta ni fecha: no se guarda. Con errno es del sistema (Pillow da OSError sin
                # errno si la imagen está rota); SVG e imagen lo traen envuelto, en la causa.
                if getattr(e, "errno", None) or getattr(e.__cause__, "errno", None):
                    clave = None
            self._clave = clave
        if self._fallo:
            raise ErrorArchivo(self._fallo)
        return self._prims

    def construir(self, v, ctx):
        from ...io_archivos.boceto_archivos import boceto_desde_primitivas
        plano = _plano_de_hit(exigir(v, "plano", "Elegí el plano o la cara donde va el dibujo.")[0])
        prims = self.primitivas(v)
        try:
            boceto = boceto_desde_primitivas(prims, **self.transformacion(v, ctx))
        except ValueError as e:
            raise ErrorArchivo(str(e)) from e
        if ctx.op is not None:
            return OpBoceto(ctx.op.id, ctx.op.nombre, ctx.op.suprimida, boceto=boceto, **plano)
        return OpBoceto(ctx.doc.nuevo_id(), self.nombre_nuevo(ctx), boceto=boceto, **plano)

    def previa_lista(self, panel, estado):
        """H11: lo que el archivo trae y no entra se dice en la tarjeta, no solo en la API."""
        if aviso := getattr(getattr(self, "_prims", None), "aviso", ""):
            panel._mostrar(aviso, tipo="aviso")

    def nombre_nuevo(self, ctx):
        usados = {o.nombre for o in ctx.doc.operaciones}
        n = 1
        while f"Boceto{n}" in usados:
            n += 1
        return f"Boceto{n}"


class InsertarDXF(_InsertarArchivo2D):
    CLAVE, TITULO, ICONO = "insertar_dxf", "Insertar DXF", "insertar_dxf"
    AYUDA = "Trae la geometría 2D de un archivo DXF a un boceto nuevo sobre un plano o una cara."
    EXTENSIONES = ("dxf",)

    def leer(self, ruta, v=None):
        from ...io_archivos.dxf import leer_dxf
        return leer_dxf(ruta)


def _lista(texto):
    return [t.strip() for t in str(texto or "").replace(";", ",").split(",") if t.strip()]


class InsertarSVG(_InsertarArchivo2D):
    CLAVE, TITULO, ICONO = "insertar_svg", "Insertar SVG", "insertar_svg"
    AYUDA = ("Trae un dibujo SVG a un boceto nuevo (las curvas pasan a splines). Con Capas o Colores se importa "
             "solo esa parte del archivo.")
    EXTENSIONES = ("svg",)

    def campos(self, ctx):
        return super().campos(ctx) + [
            Texto("capas", "Capas", "", avanzado=True, ayuda="Nombres separados por coma. Vacío: todas las capas."),
            Texto("colores", "Colores", "", avanzado=True,
                  ayuda="Colores #rrggbb separados por coma. Vacío: todos los colores.")]

    def clave_filtro(self, v):
        return (tuple(_lista(v.get("capas"))), tuple(_lista(v.get("colores"))))

    def leer(self, ruta, v=None):
        from ...io_archivos.svg import leer_svg
        v = v or {}
        return leer_svg(ruta, capas=_lista(v.get("capas")) or None, colores=_lista(v.get("colores")) or None)


# «Canal» del diálogo: las claves son las de `vectorizar.CANALES` (un test lo exige).
_CANALES = {"auto": "Automático", "luminosidad": "Luminosidad", "alfa": "Alfa"}


class VectorizarImagen(_InsertarArchivo2D):
    """INSERTAR › Vectorizar imagen: PNG/JPG a contornos cerrados en un boceto (no existe en Fusion)."""
    CLAVE, TITULO, ICONO = "vectorizar_imagen", "Vectorizar imagen", "vectorizar_imagen"
    AYUDA = ("Convierte una imagen (logo, silueta, dibujo en blanco y negro) en contornos cerrados de un boceto. "
             "Umbral 0 = automático.")
    EXTENSIONES = ("png", "jpg", "jpeg", "bmp", "gif", "webp")

    def campos(self, ctx):
        return [Seleccion("plano", "Plano o cara", {"plano", "cara_plana"}, grupo="Imagen"),
                Texto("archivo", "Imagen", "", grupo="Imagen"),
                Expresion("ancho", "Ancho final", "100 mm", grupo="Imagen"),
                Casilla("invertir", "Tinta clara", grupo="Trazado", ayuda="Invierte el trazado: la tinta es más clara "
                                                                          "que el fondo."),
                Casilla("curvas", "Curvas suaves", grupo="Trazado", ayuda="Ajusta splines en vez de segmentos."),
                Expresion("dx", "Desplazamiento X", "0 mm", avanzado=True),
                Expresion("dy", "Desplazamiento Y", "0 mm", avanzado=True),
                Expresion("angulo", "Ángulo", "0 deg", ANGULO, avanzado=True),
                # Más opciones (sin grupo: ver el comentario de Engranaje.campos)
                Entero("umbral", "Umbral (0 = auto)", 0, 0, 254, avanzado=True),
                Entero("suavizado", "Suavizado (px)", 1, 0, 10, avanzado=True),
                Entero("area_minima", "Ignorar manchas (px²)", 4, 0, avanzado=True),
                Deslizador("tolerancia", "Tolerancia (px)", 0.5, 0, 10, 2, avanzado=True),
                Opciones("canal", "Canal", _CANALES, defecto="auto", avanzado=True),
                Deslizador("angulo_esquina", "Ángulo de esquina (°)", 0, 0, 180, 1, avanzado=True,
                           visible_si=lambda v: bool(v.get("curvas")),
                           ayuda="Las puntas del dibujo que doblen más que este ángulo quedan vivas (0 = sin "
                                 "detección). El doble se mide en el contorno ya simplificado (Tolerancia)."),
                Casilla("voltear_h", "Volteo horizontal", avanzado=True),
                Casilla("voltear_v", "Volteo vertical", avanzado=True)]

    def clave_filtro(self, v):
        return (v.get("umbral"), bool(v.get("invertir")), v.get("suavizado"), bool(v.get("curvas")),
                v.get("area_minima"), v.get("tolerancia"), v.get("canal"), v.get("angulo_esquina"))

    def leer(self, ruta, v=None):
        from ...io_archivos.vectorizar import vectorizar_imagen
        v = v or {}
        return vectorizar_imagen(ruta, umbral=(v.get("umbral") or None), invertir=bool(v.get("invertir")),
                                 tolerancia=float(v.get("tolerancia", 0.5)),
                                 area_minima=float(v.get("area_minima", 4)),
                                 suavizado=float(v.get("suavizado", 1)), canal=v.get("canal", "auto"),
                                 curvas=bool(v.get("curvas")),
                                 angulo_esquina=float(v.get("angulo_esquina", 0)))

    def transformacion(self, v, ctx):
        return {"ancho": ctx.evaluar(v["ancho"]), "desplazamiento": (ctx.evaluar(v["dx"]), ctx.evaluar(v["dy"])),
                "angulo": ctx.evaluar(v["angulo"], ANGULO),
                "voltear_h": bool(v.get("voltear_h")), "voltear_v": bool(v.get("voltear_v"))}


def _proporcion_sin_decodificar(datos):
    """(alto / ancho, píxeles) leyendo la cabecera: decodificar una imagen grande frena la ventana (B-2365). `verify`
    revisa la integridad de un PNG sin decodificarlo. None si Pillow no puede: decide Qt."""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(datos)) as img:
            ancho, alto = img.size
            img.verify()
        return alto / ancho, ancho * alto
    except Image.DecompressionBombError:
        raise ErrorComando("La imagen tiene demasiados píxeles.") from None
    except Exception:
        return None


def _calibrando(v):
    return bool(v.get("calibrar"))


def _normal(v):
    return not _calibrando(v)


AYUDA_CALIBRAR = "Marcá dos puntos de la imagen que sepas cuánto miden y escribí esa medida."


def _paso_de_calibracion(v, ctx):
    if not v.get("ax"):
        return "1. Hacé clic en el primer punto"
    return "2. Hacé clic en el segundo punto" if not v.get("bx") else "3. Escribí cuánto miden de verdad"



class Lienzo(Comando):
    """INSERTAR › Lienzo [SLD-INSERT-CANVAS]: imagen de referencia sobre un plano o una cara. El ancho es la
    medida real (lo que en Fusion se ajusta con «Calibrar»)."""
    CLAVE, TITULO, ICONO = "lienzo", "Lienzo", "lienzo"
    CLASE_OP = OpLienzo
    AYUDA = "Pone una imagen de referencia sobre un plano o una cara (para dibujar encima)."
    EXTENSIONES = ("png", "jpg", "jpeg", "bmp")
    CALCOMANIA = False
    OFRECE_PLANOS = True
    ESCALA_AL_ACEPTAR = True    # la tarjeta rehace la operación con `aceptando` al pulsar Aceptar (ver `Panel.aceptar`)
    aceptando = False

    def campos(self, ctx):
        nuevo = ctx.op is None
        return [Info("paso", "", _paso_de_calibracion, visible_si=_calibrando),
                Expresion("distancia_real", "Medida real", "", vacio_ok=True, visible_si=_calibrando),
                Personalizado("recta", "", self._casilla_recta, False, ancho_completo=True, visible_si=_calibrando),
                Personalizado("otra", "", self._boton_otra, ancho_completo=True, es_accion=True, visible_si=_calibrando),
                Seleccion("plano", "Plano o cara", {"plano", "cara_plana"}, grupo="Imagen", solo_contorno=True,
                          visible_si=_normal),
                Texto("archivo", "Imagen", "", grupo="Imagen", visible_si=_normal),
                Entero("opacidad", "Opacidad (%)", 50, 0, 100, grupo="Imagen", visible_si=_normal),
                Expresion("ancho", "Ancho real", "100 mm", grupo="Tamaño", visible_si=_normal),
                Expresion("alto", "Altura", "0 mm", grupo="Tamaño", visible_si=_normal),
                Casilla("mantener_proporcion", "Mantener proporción", True, avanzado=True, visible_si=_normal),
                Expresion("dx", "Desplazamiento X", "0 mm", avanzado=True, visible_si=_normal),
                Expresion("dy", "Desplazamiento Y", "0 mm", avanzado=True, visible_si=_normal),
                Expresion("angulo", "Ángulo", "0 deg", ANGULO, avanzado=True, visible_si=_normal),
                # Más opciones (sin grupo: ver el comentario de Engranaje.campos)
                Expresion("escala", "Factor de escala", "1.00", ESCALAR, avanzado=True, visible_si=_normal),
                Casilla("voltear", "Voltear horizontal", avanzado=True, visible_si=_normal),
                Casilla("voltear_v", "Voltear vertical", avanzado=True, visible_si=_normal),
                Casilla("a_traves", "Mostrar a través", avanzado=True, visible_si=_normal,
                        ayuda="La imagen se ve aunque un cuerpo la tape."),
                # al insertar, queda a la vista para volver atrás; al editar, la tarjeta es solo la de calibrar
                Casilla("calibrar", "Calibrar con dos puntos", avanzado=True, visible_si=lambda v: nuevo or _normal(v),
                        motivo_si=lambda v: "Elegí antes la imagen y el plano." if nuevo and not v.get("calibrar")
                        and not (v.get("plano") and v.get("archivo")) else None,
                        ayuda="Hacé clic en dos puntos de la imagen y escribí cuánto miden de verdad."),
                # A y B los pone `CapaCalibrar` con el mouse: se guardan acá sin fila a la vista
                *(Expresion(k, k, "", vacio_ok=True, visible_si=lambda v: False) for k in ("ax", "ay", "bx", "by"))]

    def _casilla_recta(self, panel):
        casilla = QCheckBox("Línea recta (Mayús)")
        casilla.setToolTip("También con la tecla Mayús")
        casilla.setChecked(bool(panel.valores.get("recta")))
        casilla.toggled.connect(lambda b: panel._cambiar("recta", b))
        casilla.poner = casilla.setChecked
        return casilla

    def _boton_otra(self, panel):
        boton = QPushButton("Marcar de nuevo")
        boton.setToolTip("Borra A y B para marcarlos otra vez.")
        boton.clicked.connect(lambda: self._capa.marcar_de_nuevo() if self._capa else None)
        return boton

    def titulo_icono(self, valores):
        return ("Calibrar lienzo", self.ICONO) if valores.get("calibrar") else (self.TITULO, self.ICONO)

    def titulo_de_edicion(self, titulo, valores):
        return titulo.upper() if valores.get("calibrar") else super().titulo_de_edicion(titulo, valores)

    def al_cambiar(self, panel, clave):
        if clave == "recta" and self._capa:
            self._capa.al_recta()
        elif clave == "distancia_real" and self._capa:
            self._capa.update()

    def _al_calibrar(self, activa):
        """Al marcar «Calibrar» no hay puntos ni medida: el primer clic pone A y el segundo, B."""
        p = self._panel
        if self._capa:
            self._capa.cerrar()
            self._capa = None
        self.falta = None
        texto = AYUDA_CALIBRAR if activa else self.AYUDA
        p.ayuda.setText(texto)
        p.boton_ayuda.setToolTip(texto if activa else "Qué hace este comando")
        if not activa:
            return
        p.set_valores({"ax": "", "ay": "", "bx": "", "by": "", "distancia_real": ""})
        paso = p.widgets["paso"]
        paso.setStyleSheet("font-weight: 600;")
        paso.ensurePolished()           # con letra grande ocupa dos renglones: sin reservarlos la tarjeta se desplaza
        paso.setMinimumHeight(paso.fontMetrics().boundingRect(0, 0, p.ancho_panel - 20, 1000, Qt.TextWordWrap,
                                                              "3. Escribí cuánto miden de verdad").height())
        p.widgets["distancia_real"].setPlaceholderText("80 mm")
        self._capa = CapaCalibrar(p, self)
        p.visor.setFocus()

    def al_cerrar(self, ctx):
        if self._capa:
            self._capa.cerrar()
            self._capa = None

    def _cargar(self, ruta):
        """Lee la imagen y la deja lista para guardar en el paso (tal cual está en el disco)."""
        import base64

        from PySide6.QtGui import QImage
        if not Path(ruta).is_file():
            raise ErrorComando("No encuentro la imagen.")
        if Path(ruta).stat().st_size > 32 * 1024 * 1024:
            raise ErrorComando("La imagen supera 32 MB.")
        datos = Path(ruta).read_bytes()
        cabecera = _proporcion_sin_decodificar(datos)
        if cabecera and (len(datos) > IMAGEN_GRANDE or cabecera[1] > 4_000_000):
            prop = cabecera[0]
        else:
            img = QImage.fromData(datos)
            if img.isNull():
                raise ErrorComando("No se pudo leer la imagen (PNG, JPG o BMP).")
            prop = img.height() / img.width()
        self._ruta, self._b64, self._prop = ruta, base64.b64encode(datos).decode("ascii"), prop

    def _precargar(self, texto):
        """Al elegir el archivo, antes de la previa: leer y previsualizar de un tirón frenaba la ventana (B-2365)."""
        ruta = texto.strip()
        if ruta and getattr(self, "_ruta", None) != ruta and Path(ruta).is_file():
            anterior = getattr(self, "_prop", None)
            try:
                self._cargar(ruta)
            except (ErrorComando, OSError):
                return          # el error lo muestra `construir`
            if self._prop != anterior:
                self._proporcion("ancho")

    def preparar_panel(self, panel):
        """Ancho y altura se corrigen entre sí mientras se mantiene la relación de aspecto."""
        self._panel = panel
        self._sincronizando = False
        self._capa = None
        if panel.ctx.op is not None:
            panel.widgets["archivo"].setPlaceholderText(panel.ctx.op.p["archivo"])
            panel.widgets["archivo"].setToolTip("Imagen embebida; escribí una ruta para reemplazarla.")
        panel.widgets["archivo"].textChanged.connect(self._precargar)
        for clave in ("ancho", "alto"):
            panel.widgets[clave].textChanged.connect(lambda _t, k=clave: self._proporcion(k))
        panel.widgets["mantener_proporcion"].toggled.connect(lambda activa: self._proporcion("ancho") if activa else None)
        if "calibrar" in panel.widgets:
            panel.widgets["calibrar"].toggled.connect(self._al_calibrar)
            if panel.valores.get("calibrar"):
                self._al_calibrar(True)

    def _proporcion(self, clave):
        p = self._panel
        if self._sincronizando or not p.valores.get("mantener_proporcion") or not getattr(self, "_prop", None):
            return
        try:
            valor = p.ctx.evaluar(p.valores[clave])
        except ValueError:
            return
        self._sincronizando = True
        try:
            p.set_valor("alto" if clave == "ancho" else "ancho",
                        texto_mm(valor * self._prop) if clave == "ancho" else texto_mm(valor / self._prop, 4))
        finally:
            self._sincronizando = False

    def _factor(self, v, ctx):
        """Por cuánto se multiplica la imagen; lanza con lo que falta o está mal."""
        import math

        from ...timeline.ops_insertar import factor_de_calibracion, lado_mayor_lienzo
        if not (v.get("ax") and v.get("bx")):
            raise ErrorComando("")                          # el paso de la tarjeta ya dice qué hacer
        medida = math.dist((ctx.evaluar(v["ax"]), ctx.evaluar(v["ay"])), (ctx.evaluar(v["bx"]), ctx.evaluar(v["by"])))
        if medida <= 1e-9:
            raise ErrorExpresion("A y B están en el mismo lugar.")
        if not str(v.get("distancia_real") or "").strip():
            raise ErrorComando("Escribí la medida real para aceptar.")
        real = ctx.evaluar(v["distancia_real"])
        if real <= 0:
            raise ErrorExpresion("La medida tiene que ser mayor que 0.")
        lado = lado_mayor_lienzo({"ancho": v["ancho"], "alto": v["alto"], "escala": v["escala"],
                                  "mantener_proporcion": v["mantener_proporcion"], "proporcion": self._prop}, ctx)
        return factor_de_calibracion(medida, real, lado)

    def construir(self, v, ctx):
        from ...timeline.ops_insertar import OpLienzo
        hit = exigir(v, "plano", "Elegí el plano o la cara.")[0]
        proporcion_anterior = getattr(self, "_prop", None)
        ruta = (v.get("archivo") or "").strip()
        if ruta and getattr(self, "_ruta", None) != ruta:
            self._cargar(ruta)
        if not getattr(self, "_b64", None):
            if ctx.op is not None:
                self._b64, self._prop = ctx.op.p["imagen"], ctx.op.p["proporcion"]
            else:
                raise ErrorComando("Elegí la imagen.")
        panel = getattr(self, "_panel", None)
        if panel is not None and panel.visor.imagen_fallida(self._b64):
            raise ErrorComando(AVISO_IMAGEN)        # B-2381: sin poder verla no se acepta
        ctx.evaluar(v["ancho"])
        escala = v["escala"]
        self.falta = None
        if v.get("calibrar"):           # Fusion «Calibrar»: el tamaño crece o se achica hasta que A y B midan lo real
            try:
                factor = self._factor(v, ctx)
            except ErrorComando as e:
                self.falta = str(e), "instruccion"
            except (ErrorOperacion, ErrorExpresion) as e:
                self.falta = str(e), "invalido"
            if self.aceptando:          # la previa NO reescala (A y B se ponen sobre la imagen que se ve); recién Aceptar
                if self.falta:
                    raise ErrorComando(self.falta[0])
                escala = f"{ctx.evaluar(escala, ESCALAR) * factor:.12g}"
        params = {"plano": hit["ref"], "archivo": Path(ruta).name if ruta else (ctx.op.p["archivo"] if ctx.op else ""),
                  "imagen": self._b64, "proporcion": self._prop, "calcomania": self.CALCOMANIA,
                  **{k: v[k] for k in ("ancho", "alto", "dx", "dy", "angulo", "opacidad", "voltear",
                                       "voltear_v", "mantener_proporcion")},
                  "escala": escala, "a_traves": bool(v.get("a_traves"))}
        op = self.crear_op(OpLienzo, v, ctx, **params)
        if self._prop != proporcion_anterior and getattr(self, "_panel", None) is not None:
            self._proporcion("ancho")
        return op

    def desde_op(self, op, ctx):
        from ..comando import hit_desde_ref
        self._b64, self._prop = op.p["imagen"], op.p["proporcion"]
        alto = texto_mm(ctx.evaluar(op.p['ancho']) * self._prop) if op.p["mantener_proporcion"] else op.p["alto"]
        return dict(op.p, plano=[hit_desde_ref(op.p["plano"], ctx.estado)] if op.p.get("plano") else [], archivo="",
                    alto=alto)

    def plano_gizmo(self, v, ctx):
        """Plano de la imagen y centro de su giro: el plano o la cara elegidos."""
        from ...timeline import entidades
        return entidades.como_plano(entidades.resolver(v["plano"][0]["ref"], ctx.estado))

    def manipuladores(self, ctx, v):
        """Gizmo de Fusion «Insert Canvas»: cuadrado central (mover), flechas X/Y, arco (girar), codo (escala) y
        moños (voltear). Escriben en los campos del panel y los campos mueven las asas."""
        from .. import manipuladores as mp
        if not v.get("plano"):
            return []
        if v.get("calibrar"):           # sin asas: estorbarían para señalar la imagen (A y B son de `CapaCalibrar`)
            return []
        return mp.asas_imagen(self.plano_gizmo(v, ctx), ctx.evaluar(v["dx"]), ctx.evaluar(v["dy"]))

    def nombre_nuevo(self, ctx):
        base = "Calcomanía" if self.CALCOMANIA else "Lienzo"
        usados = {o.nombre for o in ctx.doc.operaciones}
        propio = Path(getattr(self, "_ruta", None) or "").stem
        if self.CALCOMANIA and propio:                  # como Fusion: la calcomanía se llama como su imagen
            candidato, n = propio, 2
            while candidato in usados:
                candidato, n = f"{propio} ({n})", n + 1
            return candidato
        n = 1
        while f"{base}{n}" in usados:
            n += 1
        return f"{base}{n}"


class Calcomania(Lienzo):
    CLAVE, TITULO, ICONO = "calcomania", "Calcomanía", "calcomania"
    AYUDA = "Pega una imagen sobre una cara plana o curva, con tamaño, giro, opacidad y volteos."
    CALCOMANIA = True
    OFRECE_PLANOS = False       # va sobre una cara
    VARIANTE = ("calcomania", True)

    def campos(self, ctx):
        return [Texto("archivo", "Imagen", grupo="Imagen"), Seleccion("plano", "Cara", {"cara"}, grupo="Imagen"),
                Casilla("encadenar", "Encadenar caras", True, avanzado=True),
                Porcentaje("opacidad", "Opacidad", grupo="Imagen"),
                Expresion("ancho", "Anchura", "0 mm", grupo="Tamaño"),
                Expresion("alto", "Altura", "0 mm", grupo="Tamaño"),
                Personalizado("cubrir", "", self._boton_cubrir, grupo="Tamaño", es_accion=True),
                Casilla("mantener_proporcion", "Mantener proporción", True, avanzado=True),
                Expresion("dx", "Distancia X", "0 mm", avanzado=True),
                Expresion("dy", "Distancia Y", "0 mm", avanzado=True),
                Expresion("angulo", "Ángulo Z", "0 deg", ANGULO, avanzado=True),
                # Más opciones (sin grupo: ver el comentario de Engranaje.campos)
                Expresion("escala", "Factor de escala", "1.00", ESCALAR, avanzado=True),
                Casilla("voltear", "Volteo horizontal", avanzado=True),
                Casilla("voltear_v", "Volteo vertical", avanzado=True)]

    def preparar_panel(self, panel):
        super().preparar_panel(panel)
        panel.valores["plano"] = [dict(h, dibujo=[]) for h in panel.valores.get("plano", [])]
        panel._refrescar_seleccion()

    def ajustar_hit(self, campo, hit, ctx, visor):
        return dict(hit, dibujo=[])

    def _boton_cubrir(self, panel):
        boton = QPushButton("Cubrir toda la cara")
        boton.setToolTip("La imagen tapa toda la cara, centrada y sin deformarse.")
        boton.clicked.connect(lambda: self._cubrir(panel))
        return boton

    def _cubrir(self, panel):
        """Calcula tamaño y posición para tapar la cara con el giro puesto; la escala vuelve a 1."""
        from ...timeline import entidades
        v, ctx = panel.valores, panel.ctx
        try:
            ruta = (v.get("archivo") or "").strip()
            if ruta and getattr(self, "_ruta", None) != ruta:
                self._cargar(ruta)              # sin previa todavía
            if not v.get("plano") or not getattr(self, "_prop", None):
                raise ErrorComando("Elegí la imagen y la cara.")
            e = entidades.resolver(v["plano"][0]["ref"], ctx.estado)
            cuerpo = ctx.estado.cuerpos.get(e.cuerpo)
            malla = superficie(e.forma, cuerpo.forma if cuerpo else None, v["encadenar"],
                               ctx.op.p.get("centrada", False) if ctx.op else True)
            ancho, dx, dy = cubrir(malla["coordenadas"], self._prop, ctx.evaluar(v["angulo"], ANGULO))
        except ValueError as error:
            panel._mostrar(str(error), tipo="invalido")
            return
        panel.set_valores({"escala": "1.00", "ancho": texto_mm(ancho), "alto": texto_mm(ancho * self._prop),
                           "dx": texto_mm(dx, 4), "dy": texto_mm(dy, 4)})

    def manipuladores(self, ctx, v):
        from .. import manipuladores as mp
        asas = super().manipuladores(ctx, v)
        for asa in asas:
            if isinstance(asa, mp.EscalaCalcomania):
                asa.en_medidas = True     # B-2377: agrandar con el asa cambia Anchura y Altura, no el factor
        return asas

    def construir(self, v, ctx):
        from ...timeline import entidades
        op = super().construir(v, ctx)
        e = entidades.resolver(op.p["plano"], ctx.estado)
        malla = superficie(e.forma, centrada=ctx.op.p.get("centrada", False) if ctx.op else True)
        ancho = ctx.evaluar(v["ancho"])
        if ancho == 0:
            ancho = min(malla["tamano"][0], malla["tamano"][1] / self._prop) * 0.9
            op.p["ancho"] = texto_mm(ancho)      # lo escrito por el usuario queda como está; lo calculado, corto
            if getattr(self, "_panel", None) is not None:
                self._panel.set_valor("ancho", op.p["ancho"])
        op.p.update( alto=v["alto"], encadenar=v["encadenar"],
                    escala=v["escala"],
                    mantener_proporcion=v["mantener_proporcion"], voltear_v=v["voltear_v"],
                    usar_opacidad=v.get("usar_opacidad", True),
                    centrada=ctx.op.p.get("centrada", False) if ctx.op else True)
        return op

    def plano_gizmo(self, v, ctx):
        from ...timeline import entidades
        e = entidades.resolver(v["plano"][0]["ref"], ctx.estado)
        return superficie(e.forma, centrada=ctx.op.p.get("centrada", False) if ctx.op else True)["plano"]


registrar(InsertarDXF, InsertarSVG, VectorizarImagen, Lienzo, Calcomania)
