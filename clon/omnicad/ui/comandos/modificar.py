# -*- coding: utf-8 -*-
"""Comandos de SÓLIDO › MODIFICAR con diálogo al estilo Fusion."""
import logging
from itertools import product

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QTableWidget, QTableWidgetItem,
                               QToolButton, QVBoxLayout, QWidget)

from ...nucleo.analisis import TABLA_MATERIALES as MATERIALES
from ...nucleo import impresion
from ...nucleo import referencias as refs_n
from ...nucleo import solidos_modificar as sm
from ...timeline import enganche, entidades as ent
from ...timeline.operaciones import OPERACIONES_COMBINAR, OpCombinar, espesor_plastico
from ...timeline.ops_modificar import (TIPOS_MOVIMIENTO, _por_cuerpo, OpAlinear, OpApoyar, OpBorrarCaras, OpChaflan, OpDesfaseAristas,
                                       OpDesfaseCara, OpEliminarOperaciones,
                                       OpQuitar, OpQuitarEmpalmes,
                                       OpDesmoldeo, OpDivisionSilueta, OpDividirCara, OpDividirCuerpo, OpEmpalme,
                                       OpEscala, OpMover, OpReemplazarCara, OpVaciado)
from ...timeline.ops_distribuir import MODOS as MODOS_REPARTIR
from ...timeline.ops_distribuir import OpDistribuir
from ...timeline.ops_solido import OpReticulaVolumetrica, OpSolidoEnvolvente
from ...timeline.parametros import ANGULO, ESCALAR, LONGITUD, ErrorExpresion
from ..comando import (Alternar, Botones, Casilla, Comando, Entero, ErrorComando, Expresion, Info, Opciones, Personalizado, Seleccion, Texto, exigir,
                       hit_desde_ref, hits, hits_cuerpos as _hits_cuerpos, ref1, refs)
from . import registrar
from .aspecto import Aspecto  # noqa: F401  (el comando vive en aspecto.py; se sigue pudiendo importar desde acá)
from .comunes import OPCIONES_OPERACION, evaluar_o_cero
from .crear import EJE_GIRO, _campo_holgura, _holgura_3d, _holgura_paso

log = logging.getLogger(__name__)

# B-1197: un clic en una cara o arista toma su punto con sentido más cercano («punto_cara»), no la cara entera
PUNTO_MOVER = {"vertice", "punto", "cara", "arista", "forzado", "punto_cara"}
TIPOS_DESPLAZAMIENTO = {"libre": ("Desplazamiento libre", "mov_libre"), "traslacion": ("Trasladar", "mov_trasladar"),
                        "rotacion": ("Rotar", "mov_rotar"), "punto_a_punto": ("De punto a punto", "mov_punto_punto"),
                        "punto_a_posicion": ("De punto a posición", "mov_punto_posicion")}
assert set(TIPOS_DESPLAZAMIENTO) == set(TIPOS_MOVIMIENTO)


def _cuerpos(v, clave="cuerpos"):
    """Ids de los cuerpos elegidos (`v` es el dict de valores o directamente la lista de selección)."""
    lista = v if isinstance(v, list) else (v.get(clave) or [])
    return [h["ref"]["cuerpo"] for h in lista if h["ref"].get("tipo") == "cuerpo"]


def _duenos(estado, v):
    """Componente de cada selección de «cuerpos» en modo «Componentes»: la del componente mismo o la de su cuerpo."""
    return [h["ref"].get("componente") or getattr(estado.cuerpos.get(h["ref"].get("cuerpo")), "componente", None)
            for h in v.get("cuerpos") or []]


def _hit1(ref, estado):
    return [hit_desde_ref(ref, estado)] if ref else []


def _con_cuerpos(ctx):
    return None if ctx.estado.cuerpos else "Este comando necesita al menos un cuerpo."


# ---------------------------------------------------------------- manipuladores en la vista
def _flecha_arista(ctx, seleccion, clave, chaflan=False):
    """Asa de radio/distancia como la de Fusion (P-143): en la última arista elegida (salta a cada una nueva), en el
    punto donde se hizo clic (sin clic, en el medio); señala dónde queda la superficie del empalme (o del chaflán) y
    apunta hacia donde crece."""
    import math

    from .. import manipuladores as mp
    arista = next((h for h in reversed(seleccion or []) if h["ref"].get("tipo") == "arista"), None)   # la última, como Fusion
    e = mp.entidad(arista, ctx.estado) if arista is not None else None
    if e is None or e.cuerpo not in ctx.estado.cuerpos:
        return []
    punto, hacia, fi = mp.datos_arista(e.forma, ctx.estado.cuerpos[e.cuerpo].forma, punto=arista.get("punto"))
    factor = math.sin(fi / 2) if chaflan else 1 / max(math.cos(fi / 2), 1e-3) - 1
    return [mp.FlechaPuntero(clave, punto, hacia, factor=max(factor, 0.15), minimo=0.0)]


def _cara_y_normal(ctx, seleccion):
    """(punto, normal hacia afuera) de la primera cara elegida o, si se eligió un cuerpo, de su cara más grande."""
    from ...nucleo import geometria as geo
    from .. import manipuladores as mp
    for h in seleccion or []:
        e = mp.entidad(h, ctx.estado)
        if e is None or e.forma is None:
            continue
        if e.tipo == "cara":
            return mp.punto_normal_cara(e.forma)
        if e.tipo == "cuerpo":
            caras = geo.caras(e.forma)
            if caras:
                return mp.punto_normal_cara(max(caras, key=geo.area))
    return None


class Empalme(Comando):
    CLAVE, TITULO, ICONO, ATAJO = "empalme_3d", "Empalme", "empalme_3d", "F"
    ANCHO_PANEL = "ancho"          # la tabla de conjuntos y su editor necesitan el panel ancho
    AYUDA = "Redondea aristas (quita material en las exteriores y agrega en las interiores)."
    CLASE_OP = OpEmpalme
    TITULOS_MODO = ("tipo", {"empalme": ("Empalme", "empalme_3d"), "reglas": ("Empalme de reglas", "empalme_3d"),
                             "completo": ("Redondeo completo", "empalme_3d")})
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        empalme = lambda v: v.get("tipo") not in ("reglas", "completo")  # noqa: E731
        reglas = lambda v: v.get("tipo") == "reglas"  # noqa: E731
        completo = lambda v: v.get("tipo") == "completo"  # noqa: E731
        return [
            Opciones("tipo", "Modo", {"empalme": "Empalme", "reglas": "Empalme de reglas",
                                      "completo": "Redondeo completo"}),
            Seleccion("central", "Cara central", {"cara_plana"}, visible_si=completo,
                      ayuda="La cara que se vuelve una media caña entre las dos laterales."),
            Seleccion("laterales", "Caras laterales", {"cara_plana"}, minimo=2, maximo=2, visible_si=completo,
                      ayuda="Dos caras planas, paralelas y perpendiculares a la central."),
            Seleccion("aristas", "Aristas", {"arista"}, maximo=None, visible_si=empalme),
            Seleccion("caras_a", "Caras/operaciones", {"cara"}, maximo=None, visible_si=reglas),
            Opciones("regla", "Regla", {"todas": "Todas las aristas", "entre": "Entre caras/operaciones"},
                     visible_si=reglas),
            Seleccion("caras_b", "Caras/operaciones 2", {"cara"}, maximo=None,
                      visible_si=lambda v: reglas(v) and v.get("regla") == "entre"),
            Opciones("redondeos", "Topología", {"ambos": "Redondeos y empalmes", "redondeos": "Solo redondeos",
                                                "empalmes": "Solo empalmes"}, visible_si=reglas),
            Opciones("tipo_radio", "Tipo de radio", {"constante": "Constante", "cuerda": "Longitud de cuerda",
                                                     "variable": "Variable", "asimetrico": "Asimétrico"}, visible_si=empalme),
            Expresion("radio", "Radio", "1 mm", visible_si=lambda v: not completo(v) and (
                v.get("tipo_radio") != "cuerda" or v.get("tipo") == "reglas"), validar=sm.exigir_radio_empalme),
            Expresion("radio2", "Radio en la 2.ª cara", "1 mm",
                      visible_si=lambda v: empalme(v) and v.get("tipo_radio") == "asimetrico"),
            Expresion("radio_fin", "Radio final", "2 mm",
                       visible_si=lambda v: empalme(v) and v.get("tipo_radio") == "variable",
                       validar=lambda r: sm.exigir_radio_empalme(r, "Radio final")),
            Expresion("cuerda", "Longitud de cuerda", "1 mm",
                      visible_si=lambda v: empalme(v) and v.get("tipo_radio") == "cuerda"),
            Personalizado("conjuntos", "Otros conjuntos", self._crear_conjuntos, ancho_completo=True, visible_si=empalme,
                          ayuda="Una fila por conjunto de aristas con su propio radio: «+» agrega, «−» quita la elegida.", avanzado=True),
            Seleccion("c_aristas", "Aristas del conjunto", {"arista"}, minimo=0, maximo=None,
                      visible_si=lambda v: empalme(v) and bool(v.get("_conjuntos")), avanzado=True),
            Opciones("c_tipo_radio", "Tipo de radio", {"constante": "Constante", "cuerda": "Longitud de cuerda",
                                                       "variable": "Variable"},
                     visible_si=lambda v: empalme(v) and bool(v.get("_conjuntos")), avanzado=True),
            Expresion("c_radio", "Radio", "1 mm",
                       visible_si=lambda v: empalme(v) and bool(v.get("_conjuntos")) and v.get("c_tipo_radio") != "cuerda",
                       validar=sm.exigir_radio_empalme, avanzado=True),
            Expresion("c_radio_fin", "Radio final", "2 mm",
                       visible_si=lambda v: empalme(v) and bool(v.get("_conjuntos")) and v.get("c_tipo_radio") == "variable",
                       validar=lambda r: sm.exigir_radio_empalme(r, "Radio final"), avanzado=True),
            Expresion("c_cuerda", "Longitud de cuerda", "1 mm",
                      visible_si=lambda v: empalme(v) and bool(v.get("_conjuntos")) and v.get("c_tipo_radio") == "cuerda", avanzado=True),
            Texto("puntos_radio", "Puntos intermedios", "",
                  visible_si=lambda v: empalme(v) and v.get("tipo_radio") == "variable",
                  ayuda="Posición (0 a 1) y radio separados por «:», uno por punto y separados por «;», p. ej. 0.5:3 mm; 0.8:2 mm."),
            Opciones("continuidad", "Continuidad", {"g1": "Tangente (G1)", "g2": "Curvatura (G2)"},
                     visible_si=lambda v: empalme(v) and v.get("tipo_radio") in ("constante", "asimetrico"),
                     ayuda="G2 y el radio asimétrico solo se hacen en aristas rectas entre dos caras planas."),
            Casilla("cadena_tangente", "Cadena tangente", True, visible_si=empalme),
            Expresion("peso_tangencia", "Grosor de tangencia", "1", tipo=ESCALAR, rango=(0, float("inf")),
                      visible_si=lambda v: empalme(v) and v.get("tipo_radio") in ("constante", "asimetrico")
                      and v.get("esquina") != "setback",
                      ayuda="1 conserva el empalme habitual. Otro peso ajusta el perfil G1/G2 en aristas rectas entre "
                      "caras planas, sin cadena tangente; se aplica a todos los conjuntos."),
            Opciones("esquina", "Esquina", {"bola": "Bola rodante", "setback": "Setback"},
                     visible_si=lambda v: empalme(v) and v.get("tipo_radio") == "constante",
                     ayuda="Setback: el radio crece hacia las esquinas donde se juntan tres aristas (aproximado)."),
            Expresion("setback", "Distancia de setback", "2 mm",
                      visible_si=lambda v: empalme(v) and v.get("tipo_radio") == "constante" and v.get("esquina") == "setback"),
        ]

    @staticmethod
    def _puntos_radio(texto, ctx):
        """«0.5:3 mm; 0.8:2 mm» → [{"posicion": "0.5", "radio": "3 mm"}…] (las expresiones se validan acá, en rojo)."""
        puntos = []
        for parte in (texto or "").split(";"):
            if not parte.strip():
                continue
            if parte.count(":") != 1:
                raise ErrorComando(f"Usá posición:radio (0.5:3), no «{parte.strip()}».")
            pos, rad = (x.strip() for x in parte.split(":"))
            if not 0 < ctx.evaluar(pos, ESCALAR) < 1:
                raise ErrorComando("La posición va entre 0 y 1 (sin incluirlos).")
            ctx.evaluar(rad)
            puntos.append({"posicion": pos, "radio": rad})
        return puntos

    def oculta_seleccion(self, valores):
        """P-150, como Fusion: la previa se come las aristas elegidas (eran líneas gruesas encima de todo que quedaban
        flotando fuera del redondeo); sin previa vuelven. Las caras de los modos por reglas y completo siguen."""
        return valores.get("tipo", "empalme") == "empalme"

    def construir(self, v, ctx):
        if v.get("tipo") == "completo":
            exigir(v, "central", "Seleccioná la cara central.")
            exigir(v, "laterales", "Seleccioná las dos caras laterales.")
            if len(v["laterales"]) != 2:
                raise ErrorComando("Hacen falta exactamente dos caras laterales.")
            return self.crear_op(OpEmpalme, v, ctx, tipo="completo", central=ref1(v, "central"),
                                 laterales=refs(v, "laterales"))
        if v.get("tipo") == "reglas":
            exigir(v, "caras_a", "Seleccioná las caras para la regla.")
        else:
            exigir(v, "aristas", "Seleccioná las aristas a empalmar.")
        ctx.evaluar(v["radio"])
        if v.get("tipo_radio") == "asimetrico":
            ctx.evaluar(v["radio2"])
        setback = v.get("esquina") == "setback" and v.get("tipo_radio") == "constante"
        if setback:
            ctx.evaluar(v["setback"])
        puntos = self._puntos_radio(v.get("puntos_radio"), ctx) if v.get("tipo_radio") == "variable" else []
        conjuntos = self._conjuntos_de_valores(v, ctx)
        return self.crear_op(OpEmpalme, v, ctx, tipo=v["tipo"], aristas=refs(v, "aristas"), tipo_radio=v["tipo_radio"],
                             radio=v["radio"], radio_fin=v["radio_fin"], cuerda=v["cuerda"], radio2=v["radio2"],
                             esquina="setback" if setback else "bola", setback=v["setback"],
                             continuidad=v["continuidad"] if v.get("tipo_radio") in ("constante", "asimetrico") else "g1",
                             peso_tangencia=v.get("peso_tangencia", "1") if v["tipo"] == "empalme"
                             and v.get("tipo_radio") in ("constante", "asimetrico") and not setback else "1",
                             cadena_tangente=v["cadena_tangente"], caras_a=refs(v, "caras_a"),
                             caras_b=refs(v, "caras_b"), regla=v["regla"], redondeos=v["redondeos"],
                             puntos_radio=puntos, conjuntos=conjuntos)

    def previa_lista(self, panel, estado):
        v = panel.valores
        if v.get("tipo") != "empalme" or panel.mensaje.text():
            return
        conjuntos = v.get("_conjuntos") or []
        elegidas = [v.get("aristas"), *(c.get("aristas") for c in conjuntos), v.get("c_aristas") if conjuntos else None]
        try:
            en_la_cama = any(
                impresion.apoya_en_la_cama(panel.ctx.estado.cuerpos[h["ref"]["cuerpo"]].forma,
                                           [ent.resolver(h["ref"], panel.ctx.estado).forma])
                for lista in elegidas for h in lista or [])
        except ent.ErrorReferencia:      # editando: la arista ya no está en la pieza de antes
            return
        if en_la_cama:      # P-733
            # con más conjuntos no se ofrece el cambio: el chaflán llevaría solo las aristas del primero
            cambiar = (lambda: _pasar_a_chaflan(panel)) if panel.ctx.op is None and not conjuntos else None
            panel.avisar_con_detalle("Apoya en la cama: redondo se imprime mal.",
                                     "Cambiar a chaflán" if cambiar else "Mejor un chaflán en ese borde", cambiar)

    def manipuladores(self, ctx, v):
        if v.get("tipo") == "reglas":
            return []
        return _flecha_arista(ctx, v.get("aristas"), "cuerda" if v.get("tipo_radio") == "cuerda" else "radio")

    def desde_op(self, op, ctx):
        v = dict(op.p)
        for k in ("aristas", "caras_a", "caras_b", "laterales"):
            v[k] = hits(op.p.get(k) or [], ctx.estado)
        v["central"] = _hit1(op.p["central"], ctx.estado) if op.p.get("central") else []
        v["puntos_radio"] = "; ".join(f"{q['posicion']}: {q['radio']}" for q in op.p.get("puntos_radio") or [])
        v["_conjuntos"] = [dict(c, aristas=hits(c.get("aristas") or [], ctx.estado))
                            for c in op.p.get("conjuntos") or []]
        v["_conj_sel"] = 0
        return v

    # ------------------------------------------------ tabla de conjuntos (la tabla de grupos de Fusion)

    @staticmethod
    def _fila_nueva():
        return {"aristas": [], "tipo_radio": "constante", "radio": "1 mm", "radio_fin": "2 mm", "cuerda": "1 mm"}

    @staticmethod
    def _sel_fila(v):
        filas = v.get("_conjuntos") or []
        return -1 if not filas else min(max(int(v.get("_conj_sel", 0)), 0), len(filas) - 1)

    def _crear_conjuntos(self, panel):
        w = QWidget()
        col = QVBoxLayout(w)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        w.tabla = QTableWidget(0, 2, objectName="tabla_conjuntos", showGrid=False,
                               selectionBehavior=QAbstractItemView.SelectRows,
                               selectionMode=QAbstractItemView.SingleSelection,
                               editTriggers=QAbstractItemView.NoEditTriggers)
        w.tabla.setMaximumHeight(92)
        w.tabla.horizontalHeader().hide()
        w.tabla.verticalHeader().hide()
        w.tabla.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        w.tabla.itemSelectionChanged.connect(lambda: self._ir_a(panel, w.tabla.currentRow()))
        col.addWidget(w.tabla)
        pie = QHBoxLayout()
        pie.setSpacing(2)
        w.agregar = QToolButton(text="+", toolTip="Agregar un conjunto", objectName="agregar_conjunto")
        w.agregar.clicked.connect(lambda: self._agregar_conjunto(panel))
        w.quitar = QToolButton(text="−", toolTip="Quitar el conjunto elegido", objectName="quitar_conjunto")
        w.quitar.clicked.connect(lambda: self._quitar_conjunto(panel))
        for b in (w.agregar, w.quitar):
            pie.addWidget(b)
        pie.addStretch(1)
        col.addLayout(pie)
        return w

    def preparar_panel(self, panel):
        if "_conjuntos" not in panel.valores:
            panel.valores["_conjuntos"], panel.valores["_conj_sel"] = [], 0
        self._refrescar_conjuntos(panel)
        if panel.valores["_conjuntos"]:
            self._cargar_fila(panel)

    def al_cambiar(self, panel, clave):
        if clave in ("c_aristas", "c_tipo_radio", "c_radio", "c_radio_fin", "c_cuerda"):
            self._guardar_fila(panel.valores)    # la fila elegida se ve mientras se teclea
            self._refrescar_conjuntos(panel)

    def _cargar_fila(self, panel):
        """Muestra en el editor el conjunto elegido (lo que la fila no guarda queda por defecto)."""
        v = panel.valores
        i = self._sel_fila(v)
        fila = v["_conjuntos"][i] if i >= 0 else self._fila_nueva()
        panel.set_valores({"c_aristas": list(fila.get("aristas") or []),
                           "c_tipo_radio": fila.get("tipo_radio", "constante"), "c_radio": fila.get("radio", "1 mm"),
                           "c_radio_fin": fila.get("radio_fin", "2 mm"), "c_cuerda": fila.get("cuerda", "1 mm")})
        v["_conj_editor"] = True

    def _guardar_fila(self, v):
        """Lo que muestra el editor va a la fila elegida, sin exigir nada (se puede saltar a otra a medio escribir)."""
        i = self._sel_fila(v)
        if i < 0:
            return
        (v.get("_conjuntos") or [])[i].update(
            aristas=list(v.get("c_aristas") or []), tipo_radio=v.get("c_tipo_radio", "constante"),
            radio=v.get("c_radio", "1 mm"), radio_fin=v.get("c_radio_fin", "2 mm"), cuerda=v.get("c_cuerda", "1 mm"))

    def _refrescar_conjuntos(self, panel):
        """La tabla: una fila por conjunto, con cuántas aristas tiene y su radio."""
        w = panel.widgets.get("conjuntos")
        if w is None:
            return
        v = panel.valores
        filas = v.get("_conjuntos") or []
        sel = self._sel_fila(v)
        w.tabla.blockSignals(True)
        w.tabla.setRowCount(len(filas))
        for i, f in enumerate(filas):
            n = len(f.get("aristas") or [])
            tipo = f.get("tipo_radio", "constante")
            medida = str(f.get("cuerda", "1 mm") if tipo == "cuerda" else f.get("radio", "1 mm"))
            w.tabla.setItem(i, 0, QTableWidgetItem(f"{n} aristas" if n else "Elegir aristas"))
            w.tabla.setItem(i, 1, QTableWidgetItem(medida))
        if sel >= 0:
            w.tabla.selectRow(sel)
        w.tabla.blockSignals(False)

    def _ir_a(self, panel, i):
        v = panel.valores
        if not 0 <= i < len(v.get("_conjuntos") or []) or i == self._sel_fila(v):
            return
        self._guardar_fila(v)
        v["_conj_sel"] = i
        self._cargar_fila(panel)
        self._refrescar_conjuntos(panel)

    def _agregar_conjunto(self, panel):
        v = panel.valores
        self._guardar_fila(v)
        v.setdefault("_conjuntos", []).append(self._fila_nueva())
        v["_conj_sel"] = len(v["_conjuntos"]) - 1
        self._cargar_fila(panel)
        self._refrescar_conjuntos(panel)
        panel._cambiar("_conjuntos", v["_conjuntos"])
        panel._activar(next(c for c in panel.campos if c.clave == "c_aristas"))   # como Fusion: espera aristas

    def _quitar_conjunto(self, panel):
        v = panel.valores
        filas = v.get("_conjuntos") or []
        if not filas:
            return
        del filas[self._sel_fila(v)]
        v["_conj_sel"] = min(self._sel_fila(v), len(filas) - 1)
        self._cargar_fila(panel)
        self._refrescar_conjuntos(panel)
        panel._cambiar("_conjuntos", filas)

    def _conjuntos_de_valores(self, v, ctx):
        """Las filas de la tabla → OpEmpalme.conjuntos: sin aristas no hay conjunto; el radio de cada fila se valida acá."""
        filas = list(v.get("_conjuntos") or [])
        # El editor manda sobre la fila elegida solo si se cargó (_conj_editor: la pone _cargar_fila); así un construir
        # sin panel no pisa el paso, y los tipos que el combo no muestra, como asimétrico, sobreviven a la ida y vuelta.
        if (filas and v.get("tipo") == "empalme" and v.get("_conj_editor")
                and v.get("c_aristas") is not None):
            filas[self._sel_fila(v)] = dict(filas[self._sel_fila(v)],
                aristas=list(v.get("c_aristas") or []), tipo_radio=v.get("c_tipo_radio", "constante"),
                radio=v.get("c_radio", "1 mm"), radio_fin=v.get("c_radio_fin", "2 mm"), cuerda=v.get("c_cuerda", "1 mm"))
        conjuntos = []
        for f in filas:
            if not f.get("aristas"):
                continue                          # vaciar la selección de una fila la quita
            tipo = f.get("tipo_radio", "constante")
            for clave in ("cuerda" if tipo == "cuerda" else "radio", *(("radio_fin",) if tipo == "variable" else ())):
                ctx.evaluar(f.get(clave, "1 mm"))
            conjuntos.append({**f, "aristas": [h["ref"] for h in f["aristas"]]})
        return conjuntos


def _pasar_a_chaflan(panel):
    """P-733: cierra el Empalme y abre Chaflán con las mismas aristas y la misma medida."""
    v, aristas, medida = panel.ctx.ventana, list(panel.valores["aristas"]), panel.valores.get("radio")
    panel.cancelar()
    nuevo = v.ejecutar_comando(Chaflan())
    if nuevo is not None:
        nuevo.set_valor("aristas", aristas)
        nuevo.set_valor("distancia", medida)
        nuevo._programar()


class Chaflan(Comando):
    CLAVE, TITULO, ICONO, ATAJO = "chaflan_3d", "Chaflán", "chaflan_3d", "Ctrl+\\"
    AYUDA = "Bisela aristas con una distancia, dos distancias o distancia y ángulo."
    CLASE_OP = OpChaflan
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        return [
            Seleccion("aristas", "Aristas", {"arista"}, maximo=None),
            Opciones("tipo", "Tipo de chaflán", {"distancia_igual": "Distancia igual", "dos_distancias": "Dos distancias",
                                                 "distancia_angulo": "Distancia y ángulo"}),
            Expresion("distancia", "Distancia", "1 mm"),
            Expresion("distancia2", "Distancia 2", "1 mm", visible_si=lambda v: v.get("tipo") == "dos_distancias"),
            Expresion("angulo", "Ángulo", "45 deg", ANGULO, visible_si=lambda v: v.get("tipo") == "distancia_angulo"),
            Casilla("voltear", "Voltear", visible_si=lambda v: v.get("tipo") != "distancia_igual"),
            Casilla("cadena_tangente", "Cadena tangente", True),
            Opciones("esquina", "Esquina", {"chaflan": "Chaflán", "inglete": "Inglete", "mezcla": "Mezcla"}),
        ]

    def oculta_seleccion(self, valores):
        return True      # P-150: la previa se come las aristas elegidas (como Fusion); sin previa vuelven

    def construir(self, v, ctx):
        exigir(v, "aristas", "Seleccioná las aristas.")
        ctx.evaluar(v["distancia"])
        return self.crear_op(OpChaflan, v, ctx, aristas=refs(v, "aristas"),
                             **{k: v[k] for k in ("tipo", "distancia", "distancia2", "angulo", "voltear",
                                                  "cadena_tangente", "esquina")})

    def manipuladores(self, ctx, v):
        return _flecha_arista(ctx, v.get("aristas"), "distancia", chaflan=True)

    def desde_op(self, op, ctx):
        return dict(op.p, aristas=hits(op.p["aristas"], ctx.estado))


class Vaciado(Comando):
    CLAVE, TITULO, ICONO = "vaciado", "Vaciado", "vaciado"
    AYUDA = "Ahueca un cuerpo dejando paredes de espesor constante; las caras elegidas quedan abiertas."
    CLASE_OP = OpVaciado
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        return [
            Seleccion("caras", "Caras/cuerpo", {"cara", "cuerpo"}, maximo=None),
            Casilla("tangente", "Cadena tangente", True),
            Botones("tipo", "Tipo de vaciado", {"afilado": ("Vaciado agudo", "esq_viva"),
                                                "redondeado": ("Vaciado redondeado", "esq_redonda")}),
            Opciones("direccion", "Dirección", {"interior": ("Interior", "pos_interior"), "exterior": ("Exterior", "pos_exterior"),
                                                "ambos": ("Ambos", "pos_centro")}),
            Expresion("espesor_interior", "Espesor interior", espesor_plastico(ctx.estado, (), "1 mm"), vacio_ok=True,
                      visible_si=lambda v: v.get("direccion") != "exterior"),
            Expresion("espesor_exterior", "Espesor exterior", espesor_plastico(ctx.estado, (), "1 mm"), vacio_ok=True,
                      visible_si=lambda v: v.get("direccion") != "interior"),
        ]

    def construir(self, v, ctx):
        sel = exigir(v, "caras", "Seleccioná las caras a quitar o un cuerpo.")
        return self.crear_op(OpVaciado, v, ctx, caras=[h["ref"] for h in sel if h["ref"]["tipo"] == "cara"],
                             cuerpos=[h["ref"]["cuerpo"] for h in sel if h["ref"]["tipo"] == "cuerpo"],
                             **{k: v[k] for k in ("espesor_interior", "espesor_exterior", "direccion", "tangente",
                                                  "tipo")})

    def previa_lista(self, panel, estado):
        v = panel.valores
        claves = [k for k, no in (("espesor_interior", "exterior"), ("espesor_exterior", "interior")) if v.get("direccion") != no]
        escritos = [panel.ctx.evaluar(v[k]) for k in claves if str(v.get(k) or "").strip()]
        aviso = impresion.aviso_pared(min(escritos)) if escritos and not panel.mensaje.text() else None
        if aviso:      # P-732
            doble = impresion.BOQUILLA * impresion.PASADAS
            panel.avisar_con_detalle(aviso, f"Usar {doble:g} mm (2 pasadas)".replace(".", ","),
                                     lambda: [panel.set_valor(k, f"{doble:g} mm") for k in claves])

    def manipuladores(self, ctx, v):
        """Flecha de espesor sobre la cara elegida: hacia adentro (interior) y/o hacia afuera (exterior)."""
        from .. import manipuladores as mp
        base = _cara_y_normal(ctx, v.get("caras"))
        if base is None:
            return []
        punto, n = base
        salida = []
        if v.get("direccion") != "exterior":
            salida.append(mp.Flecha("espesor_interior", punto, -n, minimo=0.0))
        if v.get("direccion") != "interior":
            salida.append(mp.Flecha("espesor_exterior", punto, n, minimo=0.0))
        return salida

    def desde_op(self, op, ctx):
        return dict(op.p, caras=hits(op.p["caras"], ctx.estado) + _hits_cuerpos(op.p["cuerpos"], ctx.estado))


class Desmoldeo(Comando):
    CLAVE, TITULO, ICONO = "desmoldeo", "Desmoldeo", "desmoldeo"
    AYUDA = "Inclina caras un ángulo respecto de la dirección de extracción del molde."
    CLASE_OP = OpDesmoldeo
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        particion = lambda v: v.get("tipo") == "linea_particion"  # noqa: E731
        return [
            Botones("tipo", "Tipo", {"plano_fijo": ("Plano fijo", "des_plano"), "linea_particion": ("Línea de partición", "des_particion")}),
            Seleccion("plano", "Dirección de desmoldeo", {"cara_plana", "plano", "eje", "arista_lineal"},
                      ayuda="Plano fijo o dirección de extracción. Con «Línea de partición» define la dirección de extracción."),
            # P-141: el orden del diálogo de Fusion (Pull Direction, Angle Mode, Faces, Tangent Chain, Flip Pull Direction)
            Opciones("modo_angulo", "Modo de ángulo", {"relativo": "Relativo", "absoluto": "Absoluto"}, "relativo",
                     ayuda="Relativo suma el ángulo al desmoldeo que la cara ya tiene; absoluto lo mide desde la dirección.", avanzado=True),
            Seleccion("herramienta_particion", "Herramienta de partición", {"cara_plana", "plano", "arista", "curva_boceto"},
                      visible_si=particion, ayuda="Plano, cara plana o curva plana por donde pasa la línea de partición."),
            Seleccion("caras", "Caras", {"cara"}, maximo=None),
            Casilla("cadena_tangente", "Cadena tangente", True, avanzado=True),
            Casilla("voltear", "Invertir dirección de extracción"),
            Opciones("linea", "Tipo de línea de partición", {"fija": "Fijar línea de partición", "mover": "Mover línea de partición"},
                     visible_si=particion, grupo="Línea de partición",
                     ayuda="Mover: cada cara gira entera alrededor de su borde del lado contrario.", avanzado=True),
            Opciones("lado_mover", "Sentido del ángulo", {"arriba": "Ángulo arriba", "ambos": "Ambos", "abajo": "Ángulo abajo"},
                     visible_si=lambda v: particion(v) and v.get("linea") == "mover", grupo="Línea de partición", avanzado=True),
            Seleccion("aristas_fijas", "Aristas fijas", {"arista"}, minimo=0, maximo=None, grupo="Línea de partición",
                      visible_si=lambda v: particion(v) and v.get("linea") == "mover",
                      ayuda="Arista que no se deforma: la bisagra del desmoldeo."),
            Opciones("lados", "Lados del dibujo", {"uno": ("Un lado", "lado_uno"), "dos": ("Dos lados", "lado_dos"),
                                                   "simetrico": ("Simétrico", "lado_simetrico")}, grupo="Ángulo", avanzado=True),
            Expresion("angulo", "Ángulo", "3 deg", ANGULO, grupo="Ángulo"),
            Expresion("angulo2", "Ángulo 2", "3 deg", ANGULO, visible_si=lambda v: v.get("lados") == "dos", grupo="Ángulo", avanzado=True),
        ]

    def construir(self, v, ctx):
        particion = v.get("tipo") == "linea_particion"
        exigir(v, "plano", "Seleccioná la dirección de extracción." if particion else "Seleccioná el plano fijo.")
        if particion:
            exigir(v, "herramienta_particion", "Seleccioná la herramienta de partición.")
        exigir(v, "caras", "Seleccioná las caras a inclinar.")
        return self.crear_op(OpDesmoldeo, v, ctx, plano=ref1(v, "plano"), caras=refs(v, "caras"),
                             herramienta_particion=ref1(v, "herramienta_particion") if particion else None,
                             linea=v["linea"] if particion else "fija", lado_mover=v["lado_mover"],
                             aristas_fijas=refs(v, "aristas_fijas") if particion and v["linea"] == "mover" else [],
                             cadena_tangente=bool(v.get("cadena_tangente")),
                             **{k: v[k] for k in ("angulo", "lados", "angulo2", "voltear", "tipo", "modo_angulo")})

    def desde_op(self, op, ctx):
        herramienta = op.p.get("herramienta_particion")
        return dict(op.p, plano=_hit1(op.p["plano"], ctx.estado), caras=hits(op.p["caras"], ctx.estado),
                    aristas_fijas=hits(op.p.get("aristas_fijas") or [], ctx.estado),
                    herramienta_particion=_hit1(herramienta, ctx.estado) if herramienta else [])


class ReticulaVolumetrica(Comando):
    CLAVE, TITULO, ICONO = "reticula_volumetrica", "Entramado volumétrico", "reticula_volumetrica"
    AYUDA = ("Llena un sólido o una malla cerrada con una estructura interna por celdas: barras (cruz, celda X, celda X "
             "2.5D, a medida) o superficies mínimas (gyroid, Schwarz P y D, que quedan como cuerpo de malla). La solidez "
             "es el porcentaje de material; puede ir en gradiente por una ruta y cambiar cerca de las paredes (desfase).")
    CLASE_OP = OpReticulaVolumetrica
    verificar = staticmethod(_con_cuerpos)
    MOVER = ("mover_x", "mover_y", "mover_z", "girar_x", "girar_y", "girar_z")

    def campos(self, ctx):
        no_uniforme = lambda v: bool(v.get("no_uniforme"))  # noqa: E731
        gradiente = lambda v: v.get("distribucion") == "gradiente"  # noqa: E731
        desfase = lambda v: bool(v.get("con_desfase"))  # noqa: E731
        mover = lambda v: bool(v.get("mover_celdas"))  # noqa: E731
        return [Seleccion("cuerpo", "Cuerpo a rellenar", {"cuerpo"}, ayuda="Un sólido o una malla cerrada."),
                Opciones("forma_celda", "Forma de la celda", {"gyroid": "Gyroid", "cross": "Cruz", "x_cell": "Celda X",
                                                              "x_cell_25d": "Celda X 2.5D", "schwarz_p": "Schwarz P",
                                                              "schwarz_d": "Schwarz D", "custom": "A medida"}, grupo="Celda"),
                Texto("barras", "Barras", "0 0 0 1 1 1; 1 0 0 0 1 1", grupo="Celda",
                      visible_si=lambda v: v.get("forma_celda") == "custom",
                      ayuda="Cada barra: x1 y1 z1 x2 y2 z2 (de 0 a 1), separadas con «;»."),
                Expresion("tamano", "Tamaño de celda", "5 mm", grupo="Celda",
                          etiqueta_si=lambda v: "Tamaño en X" if no_uniforme(v) else "Tamaño de celda"),
                Casilla("no_uniforme", "Proporciones no uniformes", avanzado=True),
                Expresion("tamano_y", "Tamaño en Y", "5 mm", visible_si=no_uniforme, avanzado=True),
                Expresion("tamano_z", "Tamaño en Z", "5 mm", visible_si=no_uniforme, avanzado=True),
                Opciones("distribucion", "Distribución", {"uniforme": "Uniforme", "gradiente": "Gradiente por una ruta"},
                         grupo="Solidez"),
                Expresion("solidez", "Solidez (%)", "30", ESCALAR, grupo="Solidez"),
                Expresion("solidez_final", "Solidez al final (%)", "60", ESCALAR, visible_si=gradiente, grupo="Solidez"),
                Seleccion("ruta", "Ruta", {"arista", "curva_boceto", "vertice", "punto", "punto_boceto"}, maximo=None,
                          visible_si=gradiente, grupo="Solidez"),
                Casilla("con_desfase", "Zona de desfase", avanzado=True),
                Seleccion("zonas", "Zona", {"cara", "arista", "vertice", "punto"}, minimo=0, maximo=None,
                          visible_si=desfase, avanzado=True, ayuda="Vacío = todas las caras."),
                Expresion("desfase", "Desfase", "1 mm", visible_si=desfase, avanzado=True),
                Expresion("solidez_desfase", "Solidez del desfase (%)", "100", ESCALAR, visible_si=desfase,
                          avanzado=True),
                Expresion("mezcla", "Distancia de mezcla", "1 mm", visible_si=desfase, avanzado=True),
                Casilla("mover_celdas", "Mover / girar las celdas", avanzado=True),
                *(Expresion(k, f"{'Mover' if k[0] == 'm' else 'Girar'} en {k[-1].upper()}",
                            "0 mm" if k[0] == "m" else "0 deg", visible_si=mover, avanzado=True,
                            **({} if k[0] == "m" else {"tipo": ANGULO}))
                  for k in self.MOVER),
                Entero("resolucion", "Muestras por celda", 8, 4, 40, avanzado=True,
                       visible_si=lambda v: v.get("forma_celda") in ("gyroid", "schwarz_p", "schwarz_d"))]

    @staticmethod
    def _barras(texto):
        try:
            barras = [[float(x) for x in b.replace(",", ".").split()] for b in texto.split(";") if b.strip()]
        except ValueError:
            barras = []
        if not barras or any(len(b) != 6 or not all(0 <= x <= 1 for x in b) for b in barras):
            raise ErrorComando("Barra: 6 números de 0 a 1, separados con «;».")
        return barras

    def construir(self, v, ctx):
        exigir(v, "cuerpo", "Seleccioná el sólido o la malla que se llena.")
        gradiente, desfase, mover = v.get("distribucion") == "gradiente", bool(v.get("con_desfase")), bool(v.get("mover_celdas"))
        for k in ("tamano", "tamano_y", "tamano_z") if v.get("no_uniforme") else ("tamano",):
            ctx.evaluar(v[k])
        for k in ("solidez",) + (("solidez_final",) if gradiente else ()) + (("solidez_desfase",) if desfase else ()):
            ctx.evaluar(v[k], ESCALAR)
        for k in (("desfase", "mezcla") if desfase else ()) + (self.MOVER[:3] if mover else ()):
            ctx.evaluar(v[k])
        for k in self.MOVER[3:] if mover else ():
            ctx.evaluar(v[k], ANGULO)
        if gradiente:
            exigir(v, "ruta", "Elegí la ruta del gradiente: una arista o curva, o dos puntos.")
        extra = {k: v[k] if mover else ("0 mm" if k[0] == "m" else "0 deg") for k in self.MOVER}
        return self.crear_op(OpReticulaVolumetrica, v, ctx, cuerpo=v["cuerpo"][0]["ref"]["cuerpo"],
                             tamano_y=v["tamano_y"] if v.get("no_uniforme") else "",
                             tamano_z=v["tamano_z"] if v.get("no_uniforme") else "",
                             barras=self._barras(v["barras"]) if v["forma_celda"] == "custom" else [],
                             solidez_final=v["solidez_final"] if gradiente else "",
                             ruta=refs(v, "ruta") if gradiente else [], zonas=refs(v, "zonas") if desfase else [],
                             desfase=v["desfase"] if desfase else "0 mm", mezcla=v["mezcla"] if desfase else "0 mm",
                             solidez_desfase=v["solidez_desfase"], **extra,
                             **{k: v[k] for k in ("forma_celda", "tamano", "solidez", "resolucion")})

    def desde_op(self, op, ctx):
        p = op.p
        v = dict(p, cuerpo=_hits_cuerpos([p["cuerpo"]], ctx.estado), no_uniforme=bool(p.get("tamano_y") or p.get("tamano_z")))
        v["tamano_y"], v["tamano_z"] = p.get("tamano_y") or p["tamano"], p.get("tamano_z") or p["tamano"]
        v["barras"] = "; ".join(" ".join(f"{x:g}" for x in b) for b in p.get("barras") or []) or "0 0 0 1 1 1"
        v["distribucion"] = "gradiente" if p.get("solidez_final") else "uniforme"
        v["solidez_final"] = p.get("solidez_final") or "60"
        v["ruta"], v["zonas"] = hits(p.get("ruta") or [], ctx.estado), hits(p.get("zonas") or [], ctx.estado)
        v["con_desfase"] = any(str(p.get(k) or "0").split()[0] not in ("0", "0.0") for k in ("desfase", "mezcla"))
        v["mover_celdas"] = any(str(p.get(k) or "0").split()[0] not in ("0", "0.0") for k in self.MOVER)
        for k in self.MOVER:
            v[k] = p.get(k) or ("0 mm" if k[0] == "m" else "0 deg")
        return v


class Escala(Comando):
    CLAVE, TITULO, ICONO = "escala_3d", "Escala", "escala_3d"
    AYUDA = "Agranda o achica cuerpos respecto de un punto (uniforme o con un factor por eje)."
    CLASE_OP = OpEscala
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        no_uniforme = lambda v: v.get("tipo") == "no_uniforme"  # noqa: E731
        return [
            Seleccion("entidades", "Entidades", {"cuerpo", "curva_boceto"}, maximo=None,
                      ayuda="Cuerpos o curvas de boceto. Una curva elige el boceto entero: solo con escala uniforme, y el "
                            "boceto queda como derivado (sin edición a mano)."),
            Seleccion("punto", "Punto", {"vertice", "punto"}, minimo=0,
                      ayuda="Punto base. Sin selección: el origen."),
            Opciones("tipo", "Tipo de escala", {"uniforme": "Uniforme", "no_uniforme": "No uniforme"}),
            Expresion("factor", "Factor de escala", "1", ESCALAR, visible_si=lambda v: not no_uniforme(v)),
            Expresion("fx", "Escala X", "1", ESCALAR, visible_si=no_uniforme),
            Expresion("fy", "Escala Y", "1", ESCALAR, visible_si=no_uniforme),
            Expresion("fz", "Escala Z", "1", ESCALAR, visible_si=no_uniforme),
        ]

    def construir(self, v, ctx):
        exigir(v, "entidades", "Seleccioná los cuerpos o curvas a escalar.")
        return self.crear_op(OpEscala, v, ctx, cuerpos=_cuerpos(v, "entidades"), bocetos=_bocetos(v, "entidades"), punto=ref1(v, "punto"),
                             **{k: v[k] for k in ("tipo", "factor", "fx", "fy", "fz")})

    def desde_op(self, op, ctx):
        return dict(op.p, punto=_hit1(op.p["punto"], ctx.estado),
                    entidades=_hits_cuerpos(op.p["cuerpos"], ctx.estado) + _hits_bocetos(op.p.get("bocetos"), ctx.estado))


def _nota_toda_la_rosca(ctx, clave):
    """B-2461: renglón gris cuando se eligió parte de una rosca modelada. Se recuerda por selección: mirar la rosca mide
    el sólido y no se repite en cada tecla."""
    vistas = {}

    def texto(v, _ctx=None):
        elegidas = [h["ref"] for h in v.get(clave) or [] if h["ref"].get("tipo") == "cara"]
        if not elegidas:
            return ""
        llave = repr(elegidas)
        if llave not in vistas:
            try:
                toda = any(sm.se_desfasa_toda_la_rosca(ctx.estado.cuerpo(cid).forma, caras)
                           for cid, caras in _por_cuerpo(elegidas, ctx.estado, "caras").items())
            except Exception:  # noqa: BLE001 — una referencia rota la informa la vista previa
                toda = False
            vistas[llave] = "Se desfasa toda la rosca" if toda else ""
        return vistas[llave]

    return Info("toda_rosca", "", texto, tenue=True, visible_si=lambda v: bool(texto(v)))


class CaraDesfase(Comando):
    CLAVE, TITULO, ICONO, ATAJO = "desfase_cara", "Cara de desfase", "desfase_cara", "Shift+D"
    AYUDA = "Mueve caras del cuerpo a lo largo de su normal (agrega o quita material)."
    CLASE_OP = OpDesfaseCara
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        return [Seleccion("caras", "Caras", {"cara"}, maximo=None), Expresion("distancia", "Distancia", "0 mm"),
                Casilla("tangente", "Cadena tangente", True), _nota_toda_la_rosca(ctx, "caras")]

    def construir(self, v, ctx):
        exigir(v, "caras", "Seleccioná las caras.")
        if ctx.evaluar(v["distancia"]) == 0:
            raise ErrorComando("La distancia de desfase no puede ser cero.")
        return self.crear_op(OpDesfaseCara, v, ctx, caras=refs(v, "caras"), distancia=v["distancia"],
                             tangente=v["tangente"])

    def manipuladores(self, ctx, v):
        from .. import manipuladores as mp
        base = _cara_y_normal(ctx, v.get("caras"))
        return [mp.Flecha("distancia", base[0], base[1], hacia_afuera=True)] if base is not None else []

    def desde_op(self, op, ctx):
        return dict(op.p, caras=hits(op.p["caras"], ctx.estado))


class PulsarTirar(Comando):
    """Pulsar/tirar (Q): sobre una cara hace un desfase de cara; sobre una arista, un empalme."""
    CLAVE, TITULO, ICONO, ATAJO = "pulsar_tirar", "Pulsar/tirar", "pulsar_tirar", "Q"
    AYUDA = "Clic en una cara para desplazarla, o en una arista para redondearla."
    CLASE_OP = OpDesfaseCara                 # el paso de cara se vuelve a abrir con este mismo diálogo (ver VARIANTE)
    VARIANTE = ("origen", "pulsar_tirar")
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        etiqueta = lambda v: {frozenset({"cara"}): "Distancia", frozenset({"arista"}): "Radio"}.get(  # noqa: E731
            frozenset(_tipos_elegidos(v)), "Distancia / radio")
        return [Seleccion("objetos", "Cara o arista", {"cara", "arista"}, maximo=None),
                Expresion("distancia", "Distancia / radio", "0 mm", etiqueta_si=etiqueta),
                _nota_toda_la_rosca(ctx, "objetos")]

    def preparar_panel(self, panel):
        from .. import manipuladores as mp

        def validar(distancia):
            if _tipos_elegidos(panel.valores) == {"arista"}:
                sm.exigir_radio_empalme(distancia)
            else:
                for hit in panel.valores.get("objetos") or []:
                    entidad = mp.entidad(hit, panel.ctx.estado)
                    if entidad is not None and entidad.tipo == "cara":
                        sm.exigir_distancia_desfase(panel.ctx.estado.cuerpos[entidad.cuerpo].forma,
                                                    [entidad.forma], distancia)

        panel._por_clave["distancia"].validar = validar

    def construir(self, v, ctx):
        sel = exigir(v, "objetos", "Seleccioná una cara o una arista.")
        tipos = {h["ref"]["tipo"] for h in sel}
        if len(tipos) > 1:
            raise ErrorComando("Elegí solo caras o solo aristas.")
        if ctx.evaluar(v["distancia"]) == 0:
            raise ErrorComando("La distancia o el radio no puede ser cero.")
        if tipos == {"cara"}:
            op = self.crear_op(OpDesfaseCara, v, ctx, caras=refs(v, "objetos"), distancia=v["distancia"],
                               origen="pulsar_tirar")
            base = "Pulsar/tirar"
        else:
            op = self.crear_op(OpEmpalme, v, ctx, aristas=refs(v, "objetos"), radio=v["distancia"])
            base = "Empalme"
        if ctx.op is None:
            op.nombre = _siguiente(ctx, base)
        return op

    def desde_op(self, op, ctx):
        return {"objetos": hits(op.p["caras"], ctx.estado), "distancia": op.p["distancia"]}

    def manipuladores(self, ctx, v):
        """Sobre una cara: flecha de desfase por su normal (negativo = quita material); sobre una arista:
        la flecha del radio del empalme."""
        from .. import manipuladores as mp
        sel = v.get("objetos") or []
        if not sel:
            return []
        if sel[0]["ref"].get("tipo") == "arista":
            return _flecha_arista(ctx, sel, "distancia")
        base = _cara_y_normal(ctx, sel)
        return [mp.Flecha("distancia", base[0], base[1], hacia_afuera=True)] if base is not None else []


def _tipos_elegidos(v):
    return {h["ref"].get("tipo") for h in v.get("objetos") or []}


def _con_caras(v):
    return "cara" in _tipos_elegidos(v)


def _con_aristas(v):
    return bool(_tipos_elegidos(v) & {"arista", "curva_boceto"})


class Desfase(Comando):
    """Desfase (PL1, «un comando según lo elegido» de Plasticity): con caras las mueve a lo largo de su normal (el
    desfase de cara de siempre); con aristas o curvas de boceto crea curvas nuevas a esa distancia (PL7)."""
    CLAVE, TITULO, ICONO = "desfase", "Desfase", "desfase_aristas"
    AYUDA = ("Un solo comando para desfasar. Con caras: las mueve a lo largo de su normal (agrega o quita material). "
             "Con aristas o curvas de un boceto: crea un boceto nuevo con curvas a esa distancia, sin cortar el cuerpo.")
    CLASE_OP = OpDesfaseAristas          # al editar un paso «Desfase de aristas»; el de cara lo edita «Cara de desfase»

    def verificar(self, ctx):
        return None if ctx.estado.cuerpos or ctx.estado.bocetos else "Este comando necesita un cuerpo o un boceto."

    def campos(self, ctx):
        return [Seleccion("objetos", "Caras, aristas o curvas", {"cara", "arista", "curva_boceto"}, maximo=None),
                Seleccion("plano", "Plano (opcional)", {"cara", "plano"}, minimo=0, visible_si=_con_aristas,
                          ayuda="Dónde se hace el desfase; sin elegir, el plano que contiene a todas las aristas."),
                Expresion("distancia", "Distancia", "0 mm"),
                Casilla("tangente", "Cadena tangente", True, visible_si=_con_caras),
                Casilla("simetrico", "Simétrico", False, visible_si=_con_aristas),
                Opciones("esquinas", "Esquinas", {"redondas": "Redondas", "vivas": "Vivas"}, visible_si=_con_aristas),
                Info("modo", "Qué hace", self._modo), _nota_toda_la_rosca(ctx, "objetos")]

    @staticmethod
    def _modo(v, ctx):
        if _con_caras(v):
            return "Desfase de cara: mueve las caras elegidas a lo largo de su normal."
        if _con_aristas(v):
            return "Desfase de aristas: crea un boceto nuevo con curvas a esa distancia; no corta el cuerpo."
        return "Elegí caras (las mueve), aristas o curvas de un boceto (crea curvas nuevas)."

    def construir(self, v, ctx):
        exigir(v, "objetos", "Seleccioná caras, aristas o curvas.")
        if _con_caras(v) and _con_aristas(v):
            raise ErrorComando("Elegí solo caras o solo aristas y curvas.")
        if ctx.evaluar(v["distancia"]) == 0:
            raise ErrorComando("La distancia de desfase no puede ser cero.")
        if _con_caras(v):
            op = self.crear_op(OpDesfaseCara, v, ctx, caras=refs(v, "objetos"), distancia=v["distancia"],
                               tangente=v["tangente"])
            base = "Desfase de cara"
        else:
            op = self.crear_op(OpDesfaseAristas, v, ctx, referencias=refs(v, "objetos"), plano=ref1(v, "plano"),
                               distancia=v["distancia"], simetrico=v["simetrico"], esquinas=v["esquinas"])
            base = "Desfase de aristas"
        if ctx.op is None or ctx.op.TIPO != op.TIPO:          # al editar y pasar de aristas a caras cambia el paso
            op.nombre = _siguiente(ctx, base)
        return op

    def manipuladores(self, ctx, v):
        from .. import manipuladores as mp
        if not _con_caras(v):
            return []
        base = _cara_y_normal(ctx, v.get("objetos"))
        return [mp.Flecha("distancia", base[0], base[1])] if base is not None else []

    def desde_op(self, op, ctx):
        return dict(op.p, objetos=hits(op.p.get("referencias") or op.p.get("caras") or [], ctx.estado),
                    plano=_hit1(op.p.get("plano"), ctx.estado))


class ReemplazarCara(Comando):
    CLAVE, TITULO, ICONO = "reemplazar_cara", "Reemplazar cara", "reemplazar_cara"
    AYUDA = "Lleva caras del cuerpo hasta otra cara o un plano."
    CLASE_OP = OpReemplazarCara
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        return [Seleccion("caras", "Caras de origen", {"cara"}, maximo=None), Casilla("cadena_tangente", "Cadena tangente"),
                Seleccion("destino", "Caras de destino", {"cara", "plano"})]

    def construir(self, v, ctx):
        exigir(v, "caras", "Seleccioná las caras de origen.")
        exigir(v, "destino", "Seleccioná la cara o el plano de destino.")
        return self.crear_op(OpReemplazarCara, v, ctx, caras=refs(v, "caras"), destino=ref1(v, "destino"),
                             cadena_tangente=bool(v.get("cadena_tangente")))

    def desde_op(self, op, ctx):
        return dict(op.p, caras=hits(op.p["caras"], ctx.estado), destino=_hit1(op.p["destino"], ctx.estado))


class DividirCara(Comando):
    CLAVE, TITULO, ICONO = "dividir_cara", "Dividir cara", "dividir_cara"
    AYUDA = "Parte caras con una cara, un plano o curvas: con la superficie, según un vector o al punto más cercano."
    CLASE_OP = OpDividirCara
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        proyecta = lambda v: v.get("tipo") in ("vector", "cercano")  # noqa: E731
        return [Seleccion("caras", "Caras para dividir", {"cara"}, maximo=None),
                Seleccion("herramienta", "Herramienta de división", {"cara", "plano", "arista", "curva_boceto"}),
                Casilla("cadena", "Selección de cadena", True),
                Opciones("tipo", "Tipo de división", {"superficie": "Dividir con la superficie", "vector": "Según vector",
                                                      "cercano": "Punto más cercano"}),
                Seleccion("direccion", "Dirección de proyección", {"plano", "cara_plana", "eje", "arista_lineal"},
                          visible_si=lambda v: v.get("tipo") == "vector"),
                Casilla("extender", "Alargar herramienta de división", True, visible_si=lambda v: not proyecta(v),
                        ayuda="Si la herramienta no llega hasta el borde, la prolonga para que corte de lado a lado.")]

    def construir(self, v, ctx):
        exigir(v, "caras", "Seleccioná las caras a dividir.")
        exigir(v, "herramienta", "Seleccioná la herramienta.")
        if v.get("tipo") == "vector":
            exigir(v, "direccion", "Seleccioná la dirección de proyección.")
        return self.crear_op(OpDividirCara, v, ctx, caras=refs(v, "caras"), herramienta=ref1(v, "herramienta"),
                             extender=v["extender"], tipo=v.get("tipo", "superficie"), cadena=bool(v.get("cadena")),
                             direccion=ref1(v, "direccion") if v.get("tipo") == "vector" else None)

    def desde_op(self, op, ctx):
        return dict(op.p, caras=hits(op.p["caras"], ctx.estado), herramienta=_hit1(op.p["herramienta"], ctx.estado),
                    direccion=_hit1(op.p.get("direccion"), ctx.estado))


class DividirCuerpo(Comando):
    CLAVE, TITULO, ICONO = "dividir_cuerpo", "Dividir cuerpo", "dividir_cuerpo"
    AYUDA = "Parte un cuerpo en varios con planos, caras, otros cuerpos o líneas y curvas de un boceto."
    CLASE_OP = OpDividirCuerpo
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        return [Seleccion("cuerpo", "Cuerpo para dividir", {"cuerpo"}),
                Seleccion("herramienta", "Herramientas de división", {"cara", "plano", "cuerpo", "curva_boceto"},
                          maximo=None),
                Casilla("extender", "Extender las herramientas de división", True,
                        ayuda="Si la herramienta no llega hasta el borde, la prolonga para que corte de lado a lado.")]

    def previa_lista(self, panel, estado):
        elegido = {h["ref"]["cuerpo"] for h in panel.valores.get("cuerpo") or []}
        formas = [x.forma for i, x in estado.cuerpos.items()
                  if x.tipo == "solido" and (i in elegido or i not in panel.ctx.estado.cuerpos)]
        if len(formas) < 2 or panel.mensaje.text():
            return
        piezas, mayor, entran = impresion.resumen_piezas(formas)      # P-734
        panel.avisar_con_detalle(f"Quedan {piezas} piezas · la mayor {impresion.texto_medidas(mayor)}",
                                 f"{'Entra' if entran else 'No entra'} en una impresora de {impresion.CAMA[0]:g} mm",
                                 tipo="instruccion" if entran else "aviso")

    def al_elegir(self, panel, clave):
        falta = panel._seleccion_faltante()
        if clave == "herramienta" and falta is not None:      # B-623: la fila admite varias y se quedaría con el cuerpo
            panel._activar(falta)

    def construir(self, v, ctx):
        exigir(v, "cuerpo", "Seleccioná el cuerpo.")
        exigir(v, "herramienta", "Seleccioná la herramienta.")
        herramientas = refs(v, "herramienta")
        return self.crear_op(OpDividirCuerpo, v, ctx, cuerpo=_cuerpos(v, "cuerpo")[0],      # una sola: receta de siempre
                             herramienta=herramientas[0] if len(herramientas) == 1 else herramientas, extender=v["extender"])

    def desde_op(self, op, ctx):
        h = op.p["herramienta"]
        return dict(op.p, cuerpo=_hits_cuerpos(op.p["cuerpo"], ctx.estado),
                    herramienta=hits(h if isinstance(h, list) else [h], ctx.estado))


class DivisionSilueta(Comando):
    CLAVE, TITULO, ICONO = "division_silueta", "División de silueta", "division_silueta"
    AYUDA = "Parte las caras de un cuerpo por su silueta vista desde una dirección."
    CLASE_OP = OpDivisionSilueta
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        return [Seleccion("direccion", "Dirección de vista", {"plano", "cara_plana", "eje", "arista_lineal"}),
                Seleccion("cuerpo", "Cuerpo de destino", {"cuerpo"}),
                Opciones("operacion", "Operación", {"caras": ("Dividir solo caras", "dividir_cara"),
                                                    "vaciado": ("Dividir cuerpo vaciado", "vaciado"),
                                                    "solido": ("Dividir cuerpo sólido", "caja")}, defecto="vaciado")]

    def construir(self, v, ctx):
        exigir(v, "direccion", "Seleccioná la dirección.")
        exigir(v, "cuerpo", "Seleccioná el cuerpo.")
        return self.crear_op(OpDivisionSilueta, v, ctx, cuerpo=_cuerpos(v, "cuerpo")[0], direccion=ref1(v, "direccion"),
                             operacion=v.get("operacion", "caras"))

    def desde_op(self, op, ctx):
        return dict(op.p, cuerpo=_hits_cuerpos(op.p["cuerpo"], ctx.estado),
                    direccion=_hit1(op.p["direccion"], ctx.estado))


def _bocetos(v, clave="bocetos"):
    """Ids de los bocetos de las curvas elegidas (una curva elige el boceto entero), sin repetir."""
    salida = []
    for h in v.get(clave) or []:
        if h["ref"].get("tipo") == "curva_boceto" and h["ref"]["boceto"] not in salida:
            salida.append(h["ref"]["boceto"])
    return salida


def _hits_bocetos(ids, estado):
    """La selección (una curva por boceto) que representa a esos bocetos al editar el paso."""
    return [hit_desde_ref({"tipo": "curva_boceto", "boceto": b, "curva": next(iter(estado.bocetos[b].boceto.curvas), 0)}, estado)
            for b in ids or [] if b in estado.bocetos]


def _giro_anillo(i, E, ry, rz):
    """B-1117: matriz 3×3 que lleva el anillo `i` (0 X, 1 Y, 2 Z) al eje en que su ángulo gira de verdad. La receta compone
    Rz·Ry·Rx sobre los ejes fijos del marco `E`: Rx gira sobre Rz·Ry·X, Ry sobre Rz·Y y Rz sobre Z."""
    import numpy as np
    from ...timeline.ops_modificar import _matriz_rotacion
    cero = np.zeros(3)
    Rz = _matriz_rotacion(cero, E[2], rz)[:3, :3]
    Ry = _matriz_rotacion(cero, E[1], ry)[:3, :3]
    return (Rz @ Ry, Rz, np.identity(3))[i]


def _punto_clic(v):
    """Pivote que se arrastró con «Definir punto de giro» (P-459) o el guardado en el paso; None si no hay: la tríada
    nace en el centro de la caja de lo elegido (B-1189; antes iba al punto del clic, B-559)."""
    return [float(x) for x in v["pivote_xyz"]] if v.get("pivote_xyz") is not None else None


def _pose_libre(ctx, v, E):
    """(R, t) del movimiento libre de la tarjeta, como lo calcula `OpMover`: un punto x del original se ve en
    R·(x - pivote) + pivote + t."""
    import numpy as np

    from ...timeline.ops_modificar import _matriz_rotacion
    R = np.identity(3)
    for i, k in enumerate(("rx", "ry", "rz")):
        R = _matriz_rotacion(np.zeros(3), E[i], evaluar_o_cero(ctx, v.get(k), ANGULO))[:3, :3] @ R
    return R, E.T @ np.array([evaluar_o_cero(ctx, v.get(k)) for k in ("dx", "dy", "dz")])


def _compensar_pivote(panel, E, antes, despues):
    """Al cambiar el punto de giro (coordenadas del original) con la pieza girada, corrige la distancia para que la
    pieza no salte. Sin giro no toca nada."""
    import numpy as np
    R, t = _pose_libre(panel.ctx, panel.valores, E)
    salto = (np.identity(3) - R) @ (antes - despues)
    if float(np.linalg.norm(salto)) > 1e-7:
        d = E @ (t + salto)
        panel.set_valores({k: f"{round(float(x), 6) + 0.0:.12g} mm" for k, x in zip(("dx", "dy", "dz"), d, strict=True)})


def _clase_pivote_arrastrable():
    """Asa del pivote de «Definir punto de giro» (P-459): se arrastra sobre el plano de la vista y se engancha a las
    esquinas, puntos medios y centros de cara de los cuerpos cercanos (los de Agujero)."""
    import numpy as np

    from .. import manipuladores as mp

    class PivoteArrastrable(mp.Posicion):
        sigue_mouse = False       # P-487: sin fijar, el punto sigue al mouse (como Fusion) hasta el primer clic

        def seguir(self, g, pos):
            """Lleva el punto al candidato cercano de cualquier cuerpo; si no hay, a la arista o cara bajo el cursor
            (la arista se resalta); si no hay nada, al plano de la vista que pasa por el punto."""
            q, resalte = self._candidato_cerca(g, pos), []
            if q is None:
                hit = g.visor.elegir_entidad(pos, {"vertice", "arista", "cara"})
                if hit is not None and hit.get("punto") is not None:
                    q = np.asarray(hit["punto"], float)
                    if hit["tipo"] in ("vertice", "arista"):
                        resalte = [(k, d, mp.AMARILLO_ACTIVO if c is None else c, w) for k, d, c, w in hit["dibujo"]]
            if q is None:
                o, r = g.rayo(pos)
                q = mp.plano_rayo(o, r, self.punto, np.asarray(g.visor.R[2], float))
            if q is None:
                return
            if float(np.linalg.norm(q - self.punto)) > 1e-6 or len(resalte) != len(getattr(g, "_resalte_pivote", [])):
                self.punto = np.asarray(q, float)
                g._resalte_pivote = resalte
                self.al_punto(g.panel, self.punto)
                g.panel._programar()
                g.redibujar()

        def fijar(self, g):
            self.sigue_mouse = False
            g.panel.valores["pivote_fijo"] = True
            g._resalte_pivote = []
            g.redibujar()

        def dibujar(self, g, activo):
            return super().dibujar(g, activo) + list(getattr(g, "_resalte_pivote", []) if self.sigue_mouse else [])

        def empezar(self, g, pos, sub):
            n = np.asarray(g.visor.R[2], float)
            o, r = g.rayo(pos)
            p = mp.plano_rayo(o, r, self.punto, n)
            return None if p is None else {"desde": self.punto - p, "origen": self.punto, "normal": n}

        def mover(self, g, estado, pos):
            nuevos = super().mover(g, estado, pos)
            q = nuevos.get("pivote_xyz")
            if q is not None:
                self.punto = np.asarray(q, float)
                self.al_punto(g.panel, self.punto)       # sin campo propio: no hay nada que mostrar
                g.panel._programar()
            return {}

    return PivoteArrastrable


def _imanes_otros_cuerpos(ctx, ids, mp, geo):
    """P-453: puntos de enganche (esquinas, medios y centros de cara) de los cuerpos que NO se mueven."""
    puntos = []
    for cid, cuerpo in ctx.estado.cuerpos.items():
        if cid in ids or len(puntos) > 600:
            continue
        try:
            for cara in geo.caras(cuerpo.forma)[:40]:
                puntos += [p for p, _t in mp.puntos_enganche_cara(cara)]
        except Exception:  # noqa: BLE001 — un cuerpo sin enganches no frena a los demás
            continue
    try:        # B7: lo mismo que ve el cursor del boceto (`timeline/enganche.py`): vértices, medios y centros de aristas, bocetos, puntos
        puntos += [*enganche.modelo_de(ctx.estado, None, ids).xyz[:600]]
    except Exception:  # noqa: BLE001 — sin modelo de enganche quedan los de las caras
        pass
    return puntos


def _cajas_otros_cuerpos(ctx, ids, geo):
    """P-706: cajas de los cuerpos a la vista que NO se mueven. shortcut: 50 cuerpos, un árbol de cajas si falta."""
    cajas = []
    for cid, cuerpo in ctx.estado.cuerpos.items():
        if cid in ids or not getattr(cuerpo, "visible", True) or len(cajas) >= 50:
            continue
        try:
            if (caja := geo.caja_envolvente(cuerpo.forma)) is not None:
                cajas.append((caja[0], caja[1]))
        except Exception:  # noqa: BLE001 — un cuerpo de malla sin caja exacta no frena
            continue
    return cajas


_PUNTOS_GIRO = {}


def _puntos_giro_cuerpo(forma):
    """B-1190/B-1192: `consultas.puntos_giro` de un cuerpo, una vez por forma (la tríada se redibuja a cada tecla)."""
    from ...nucleo.consultas import puntos_giro
    if id(forma) not in _PUNTOS_GIRO:
        if len(_PUNTOS_GIRO) >= 8:
            _PUNTOS_GIRO.clear()
        _PUNTOS_GIRO[id(forma)] = (forma, puntos_giro(forma))      # la forma queda guardada: su id no se reusa
    return _PUNTOS_GIRO[id(forma)][1]


_EJES_PRINCIPALES = {}


def _ejes_principales(forma):
    """P-437: ejes principales de inercia de un sólido (filas X, Y, Z). Se calculan una vez por forma: la tríada se
    redibuja a cada tecla y la inercia cuesta."""
    import numpy as np

    from ...nucleo.analisis import ejes_de_pieza
    if id(forma) not in _EJES_PRINCIPALES:
        if len(_EJES_PRINCIPALES) >= 8:
            _EJES_PRINCIPALES.clear()
        _EJES_PRINCIPALES[id(forma)] = (forma, np.array(ejes_de_pieza(forma, con_simetrias=False)["ejes"], float))   # la forma queda guardada: su id no se reusa
    return _EJES_PRINCIPALES[id(forma)][1]


def _ejes_principales_validos(v):
    """¿La tarjeta pide los ejes principales del primer cuerpo? Solo con Libre o Trasladar sin dirección ni marco."""
    return (bool(v.get("ejes_principales")) and v.get("objeto") not in ("caras", "bocetos", "componentes") and not v.get("marco")
            and v.get("tipo") in ("libre", "traslacion") and not (v.get("tipo") == "traslacion" and v.get("direccion")))


class MoverCopiar(Comando):
    CLAVE, TITULO, ICONO, ATAJO = "mover_copiar", "Mover/copiar", "mover_copiar", "M"
    AYUDA = ("Mueve, gira o copia cuerpos, componentes o caras planas: libre, trasladar, girar, punto a punto o punto a "
             "posición. Con la tarjeta abierta, las flechas mueven (Mayús ×10, Alt ÷10, Ctrl gira).")
    CLASE_OP = OpMover
    ERROR_EN_UN_RENGLON = True   # B-1195: un valor enorme no estira la tarjeta con un error de 3 renglones
    AVISO_CHOQUE = True          # P-460
    SALTOS = (1.0, 15.0)         # P-707: mm y grados; solo acá, el ajuste general viene apagado
    TARJETA_SIN_TAPAR = True     # B-1200: en una ventana chica la tarjeta no nace sobre la pieza que se mueve
    verificar = staticmethod(_con_cuerpos)

    def adaptar_seleccion(self, ctx, seleccion):
        """Auditoría de Mover M2: una cara, arista o vértice ya elegido vale por su pieza, como al tocarla con la
        tarjeta abierta."""
        piezas = [h["ref"].get("cuerpo") for h in seleccion if h.get("tipo") in ("cara", "arista", "vertice")]
        ya = {h["ref"].get("cuerpo") for h in seleccion if h.get("tipo") == "cuerpo"}
        resto = [h for h in seleccion if h.get("tipo") not in ("cara", "arista", "vertice")]
        return resto + _hits_cuerpos([c for c in dict.fromkeys(piezas) if c in ctx.estado.cuerpos and c not in ya], ctx.estado)

    def antes_de_cambiar(self, panel, otro):
        """B-2650: pasar a «Mover fácil» acepta lo movido, igual que al revés. False: un valor que no sirve (ya lo dice
        la tarjeta) o un cálculo aparte (la ventana abre lo pedido al terminar). Sin nada que mover, se cambia sin más."""
        if otro.CLAVE != "mover_facil":
            return True
        try:
            op = self.construir(panel.valores, panel.ctx)
        except ErrorComando:          # todavía no hay movimiento: nada que perder
            return True
        except ErrorExpresion:
            return False
        if panel.ctx.op is not None and op.a_dict() == panel.ctx.op.a_dict():      # editando, sin cambios
            return True
        v = panel.ctx.ventana
        panel.aceptar()
        return v.panel is not panel

    def al_cambiar(self, panel, clave):
        if clave == "objeto":
            panel._pintar_filas()          # el botón vacío dice qué se elige en ese modo («Elegir componente»)
        if clave in ("definir_pivote", "tipo"):
            panel._refrescar_seleccion()
        # P-709: con la pieza ya elegida, en «Trasladar» el clic siguiente da la dirección (como el eje en «Rotar»),
        # no suma otro cuerpo
        if clave == "tipo" and panel.valores.get("tipo") == "traslacion" and panel.valores.get("cuerpos"):
            panel._activar(next(c for c in panel.campos if c.clave == "direccion"))

    def al_elegir(self, panel, clave):
        """P-709: en «Punto a posición» la posición nace donde está el punto elegido, no en 0, 0, 0 (se iba al origen)."""
        v = panel.valores
        puesta = getattr(panel, "_posicion_puesta", None)      # otro punto la vuelve a poner, salvo que se haya escrito
        if clave != "origen" or v.get("tipo") != "punto_a_posicion" or not v.get("origen") or not (
                [v.get(k) for k in "xyz"] == puesta or all(str(v.get(k) or "0 mm").strip() in ("0", "0 mm") for k in "xyz")):
            return
        try:
            punto = ent.como_punto(ent.resolver(v["origen"][0]["ref"], panel.ctx.estado))
        except ent.ErrorReferencia:
            return
        for k, x in zip("xyz", punto, strict=True):
            panel.set_valor(k, f"{round(float(x), 4) + 0.0:g} mm")
        panel._posicion_puesta = [v.get(k) for k in "xyz"]

    def sin_resalte_de(self, v, clave):
        """Eligiendo el punto de giro no se pinta lo elegido en su lugar original: la pieza está en otro."""
        return clave == "cuerpos" and v.get("tipo") == "libre" and bool(v.get("definir_pivote"))

    def al_reordenar(self, panel, clave, nueva):
        """Cambiar el «Punto de giro» con la pieza girada no la hace saltar."""
        if clave != "pivote" or panel.valores.get("tipo") != "libre":
            return
        try:
            antes, despues = (self._pivote_de(panel.ctx, dict(panel.valores, pivote=h))
                              for h in (panel.valores.get("pivote"), nueva))
            _compensar_pivote(panel, self._ejes_de(panel.ctx, panel.valores), antes, despues)
        except Exception:  # noqa: BLE001 — una referencia rota la dice el paso al calcularse
            log.debug("punto de giro de Mover", exc_info=True)

    def dibujo_ayuda(self, v):
        return v.get("tipo") or "libre"      # P-462: el «?» muestra el dibujito del tipo elegido

    def campos(self, ctx):
        t = lambda *tipos: (lambda v: v.get("tipo") in tipos)  # noqa: E731
        caras = lambda v: v.get("objeto") == "caras"  # noqa: E731
        bocetos = lambda v: v.get("objeto") == "bocetos"  # noqa: E731
        return [
            Opciones("objeto", "Mover objeto", {"cuerpos": ("Cuerpos", "cuerpo"), "caras": ("Caras", "dividir_cara"),
                                                "bocetos": ("Objetos del boceto", "boceto"), "componentes": ("Componentes", "componente")}),
            Seleccion("cuerpos", "Selección", {"cuerpo"}, maximo=None, visible_si=lambda v: not caras(v) and not bocetos(v)),
            Seleccion("bocetos", "Selección", {"curva_boceto"}, maximo=None, visible_si=bocetos,
                      ayuda="Las curvas elegidas se mueven dentro del plano de su boceto. Para mover un boceto entero, usá la "
                            "herramienta move_body con sketches."),
            Seleccion("caras", "Selección", {"cara"}, maximo=None, visible_si=caras,
                      ayuda="Caras planas: las vecinas se extienden o se recortan. «Crear copia» deja superficies."),
            Botones("tipo", "Tipo de desplazamiento", TIPOS_DESPLAZAMIENTO),
            Alternar("definir_pivote", "Definir punto de giro", "mov_pivote", icono_marcado="terminar", visible_si=t("libre"),
                     ayuda="Entrá al modo, elegí el punto y cerralo con Terminado."),
            Seleccion("pivote", "Punto de giro", {"vertice", "punto", "cara", "arista"}, minimo=0,
                      visible_si=lambda v: v.get("tipo") == "libre" and bool(v.get("definir_pivote")),
                      ayuda="Centro de giro: un punto o el centro de una cara o de un círculo. Sin selección: el centro de los cuerpos."),
            Seleccion("direccion", "Dirección", {"eje", "arista_lineal", "cara_plana", "plano"}, minimo=0,
                      visible_si=t("traslacion"), ayuda="Sin selección: ejes X, Y, Z del diseño."),
            Seleccion("marco", "Alinear a", {"plano", "cara_plana"}, minimo=0,
                      visible_si=lambda v: v.get("tipo") == "libre" or (v.get("tipo") == "traslacion" and not v.get("direccion")),
                      ayuda="Plano o cara plana: la tríada y las distancias X, Y, Z siguen sus ejes. Sin selección: los del diseño."),
            Casilla("ejes_pieza", "Ejes del componente", avanzado=True,
                    visible_si=lambda v: v.get("objeto") == "componentes" and not v.get("marco") and (
                        v.get("tipo") == "libre" or (v.get("tipo") == "traslacion" and not v.get("direccion"))),
                    ayuda="La tríada y las distancias X, Y, Z siguen los ejes del componente, "
                          "no los del diseño. Un componente sin mover tiene los del diseño."),
            Casilla("ejes_principales", "Ejes principales de la pieza", avanzado=True,
                    visible_si=lambda v: v.get("objeto") not in ("caras", "bocetos", "componentes") and not v.get("marco") and (
                        v.get("tipo") == "libre" or (v.get("tipo") == "traslacion" and not v.get("direccion"))),
                    ayuda="Sugerencia: la tríada y las distancias X, Y, Z siguen los ejes principales del primer cuerpo "
                          "(los de su forma: el lado largo, el ancho y el alto), no los del diseño."),
            Expresion("distancia", "Distancia", "0 mm", visible_si=lambda v: v.get("tipo") == "traslacion"
                      and bool(v.get("direccion")), avanzado=True),
            Expresion("dx", "Distancia X", "0 mm", grupo="Traslación", visible_si=lambda v: v.get("tipo") == "libre" or (
                v.get("tipo") == "traslacion" and not v.get("direccion")), avanzado=True),
            Expresion("dy", "Distancia Y", "0 mm", grupo="Traslación", visible_si=lambda v: v.get("tipo") == "libre" or (
                v.get("tipo") == "traslacion" and not v.get("direccion")), avanzado=True),
            Expresion("dz", "Distancia Z", "0 mm", grupo="Traslación", visible_si=lambda v: v.get("tipo") == "libre" or (
                v.get("tipo") == "traslacion" and not v.get("direccion")), avanzado=True),
            Expresion("rx", "Ángulo X", "0 deg", ANGULO, visible_si=t("libre"), grupo="Rotación", avanzado=True),
            Expresion("ry", "Ángulo Y", "0 deg", ANGULO, visible_si=t("libre"), grupo="Rotación", avanzado=True),
            Expresion("rz", "Ángulo Z", "0 deg", ANGULO, visible_si=t("libre"), grupo="Rotación", avanzado=True),
            Seleccion("eje", "Eje", EJE_GIRO, visible_si=t("rotacion")),
            Expresion("angulo", "Ángulo", "90 deg", ANGULO, visible_si=t("rotacion"), avanzado=True),
            Seleccion("origen", "Origen", PUNTO_MOVER, visible_si=t("punto_a_punto", "punto_a_posicion")),
            Seleccion("destino", "Destino", PUNTO_MOVER, visible_si=t("punto_a_punto")),
            Expresion("x", "Posición X", "0 mm", visible_si=t("punto_a_posicion"), grupo="Posición", avanzado=True),
            Expresion("y", "Posición Y", "0 mm", visible_si=t("punto_a_posicion"), grupo="Posición", avanzado=True),
            Expresion("z", "Posición Z", "0 mm", visible_si=t("punto_a_posicion"), grupo="Posición", avanzado=True),
            Casilla("copiar", "Crear copia", avanzado=True),
            Casilla("ligera", "Copia ligera", avanzado=True,
                    visible_si=lambda v: bool(v.get("copiar")) and not caras(v) and v.get("objeto") != "componentes",
                    ayuda="La copia es la MISMA geometría con otra ubicación: editar el original la cambia también."),
        ]

    # P-455: flechas del teclado con el foco en la vista (como Enter y Esc, solo valen con la tarjeta abierta).
    # P-478: las combinaciones se cambian en Preferencias › Atajos (claves de `api.atajos.TARJETA`).
    _EJES = {"mover_x_mas": ("x", 1), "mover_x_menos": ("x", -1), "mover_y_mas": ("y", 1), "mover_y_menos": ("y", -1),
             "mover_z_mas": ("z", 1), "mover_z_menos": ("z", -1)}

    @classmethod
    def _eje_de(cls, e, prefs):
        """(eje, signo, modificadores de paso) de la tecla `e` según los atajos vigentes, o None."""
        from PySide6.QtGui import QKeySequence
        from ...api import atajos as at
        teclas = at.efectivos(at.leer(prefs["atajos/teclas"] if prefs is not None else ""))
        for clave, eje in cls._EJES.items():
            if not teclas.get(clave):
                continue
            comb = QKeySequence(teclas[clave])[0]
            propios = comb.keyboardModifiers()
            if comb.key() == e.key() and (e.modifiers() & propios) == propios:
                return eje, Qt.KeyboardModifier(e.modifiers().value & ~propios.value)
        return None

    def tecla(self, panel, e):
        """Flechas (o las teclas elegidas en Atajos): X, Y, Z; 1 mm por toque, Mayús ×10, Alt ÷10; con Ctrl giran 1° (×10, ÷10)."""
        hallada = self._eje_de(e, getattr(panel.ctx.ventana, "prefs", None))
        v = panel.valores
        if hallada is None or v.get("tipo") not in ("libre", "traslacion") or (v.get("tipo") == "traslacion" and v.get("direccion")):
            return False
        eje, m = hallada
        paso = eje[1] * (10 if m & Qt.ShiftModifier else 0.1 if m & Qt.AltModifier else 1)
        giro = bool(m & Qt.ControlModifier) and v.get("tipo") == "libre"
        clave = ("r" if giro else "d") + eje[0]
        try:
            actual = panel.ctx.evaluar(v.get(clave) or "0", ANGULO if giro else LONGITUD)
        except Exception:                                  # texto a medias en el campo: no se pisa
            return True
        panel.set_valor(clave, f"{format(round(actual + paso, 6) + 0.0, 'f').rstrip('0').rstrip('.') or '0'} {'deg' if giro else 'mm'}")
        return True

    # B-1205: en «Componentes» lo elegido son componentes (uno padre puede no tener cuerpos propios)
    def fila_seleccion(self, panel, clave, texto, detalle, vacio, items, iconos):
        if clave != "cuerpos" or panel.valores.get("objeto") != "componentes":
            return texto, detalle, vacio, items, iconos
        comps = panel.ctx.estado.componentes
        nombres = [comps[d]["nombre"] if d in comps else "Sin componente" for d in _duenos(panel.ctx.estado, panel.valores)]
        unicos = list(dict.fromkeys(nombres))
        texto = "" if not unicos else unicos[0] if len(unicos) == 1 else f"{len(unicos)} componentes"
        return texto, ", ".join(unicos), "Elegir componente", nombres, ["componente"] * len(nombres)

    def ref_del_navegador(self, panel, ident):
        if panel.valores.get("objeto") != "componentes" or ident not in panel.ctx.estado.componentes:
            return None
        return {"tipo": "componente", "componente": ident}

    def ajustar_hit(self, campo, hit, ctx, visor):
        """En «Componentes», tocar un cuerpo en la vista elige su componente."""
        panel = getattr(ctx.ventana, "panel", None)
        if campo.clave in ("pivote", "origen", "destino", "eje", "marco", "direccion") and panel is not None:
            return self._hit_del_original(hit, ctx, visor, self._ids_objetivo(ctx, panel.valores))
        if campo.clave != "cuerpos" or panel is None or panel.valores.get("objeto") != "componentes":
            return hit
        cuerpo = ctx.estado.cuerpos.get(hit["ref"].get("cuerpo"))
        if cuerpo is None or cuerpo.componente not in ctx.estado.componentes:
            return hit
        return hit_desde_ref({"tipo": "componente", "componente": cuerpo.componente}, ctx.estado)

    @staticmethod
    def _hit_del_original(hit, ctx, visor, movidos):
        """Tocar la pieza que la vista previa corrió da una referencia armada donde se ve; el paso la busca en el
        original. El movimiento no reordena la topología: vale la del mismo número en el original."""
        ref = hit.get("ref") or {}
        cid = ref.get("cuerpo")
        if cid not in movidos or "indice" not in ref:
            return None
        forma = ctx.estado.cuerpos[cid].forma
        subs = refs_n.subformas(forma, ref["tipo"])
        if visor._formas.get(cid) is forma or len(subs) != ref["de"]:
            return None
        return dict(hit, ref=refs_n.referencia(cid, subs[ref["indice"]], forma))

    @staticmethod
    def _ejes_de(ctx, v):
        """Ejes X, Y, Z (filas) sobre los que se miden distancias y giros: los mismos que `OpMover._ejes_marco`."""
        import numpy as np

        from ...timeline import entidades as ent
        from .. import manipuladores as mp
        tipo = v.get("tipo")
        if v.get("marco") and tipo in ("libre", "traslacion") and not v.get("direccion"):
            try:
                pl = ent.como_plano(mp.entidad(v["marco"][0], ctx.estado))
                return np.array([pl.u, pl.v, pl.normal], float)
            except Exception:  # noqa: BLE001 — marco inválido: la tríada sigue en los ejes del diseño
                pass
        elif v.get("ejes_pieza") and v.get("objeto") == "componentes" and tipo in ("libre", "traslacion") and not v.get("direccion"):
            from ...timeline.ops_modificar import ejes_de_componente        # B8: ejes del componente elegido
            return ejes_de_componente(ctx.estado, next(iter(_duenos(ctx.estado, v)), None))
        elif _ejes_principales_validos(v) and _cuerpos(v):        # P-437: ejes principales de la pieza
            try:
                return _ejes_principales(ctx.estado.cuerpos[_cuerpos(v)[0]].forma)
            except Exception:  # noqa: BLE001 — malla o sin masa: la tríada sigue en los ejes del diseño
                pass
        return np.identity(3)

    def _formas_elegidas(self, ctx, v):
        """Lo que se mueve: los cuerpos enteros o, con «Caras» y «Objetos del boceto», lo elegido."""
        if v.get("objeto") in ("caras", "bocetos"):
            return [h["forma"] for h in v.get(v.get("objeto")) or [] if h.get("forma") is not None]
        return [ctx.estado.cuerpos[c].forma for c in self._ids_objetivo(ctx, v)]

    def _centro_de(self, ctx, v):
        """B-1189: centro de la caja de todo lo elegido, en su lugar original."""
        import numpy as np

        from ...nucleo import geometria as geo
        cajas = []
        for forma in self._formas_elegidas(ctx, v):
            try:
                caja = geo.caja_envolvente(forma)
            except Exception:  # noqa: BLE001 — cuerpos de malla: sin caja exacta
                caja = None
            if caja:
                cajas.append(np.array(caja, float))
        if not cajas:
            return np.zeros(3), cajas
        return (np.min([c[0] for c in cajas], axis=0) + np.max([c[1] for c in cajas], axis=0)) / 2, cajas

    def _pivote_de(self, ctx, v):
        """El punto de giro vigente, en coordenadas del original: el elegido, el arrastrado o el centro."""
        import numpy as np

        from ...timeline import entidades as ent
        from .. import manipuladores as mp
        if v.get("pivote"):
            return np.asarray(ent.como_punto_centro(mp.entidad(v["pivote"][0], ctx.estado), ctx.estado), float)
        arrastrado = _punto_clic(v)
        return np.asarray(arrastrado, float) if arrastrado is not None else self._centro_de(ctx, v)[0]

    def _asa_pivote(self, ctx, v, E, pivote, R, t):
        """El asa del punto de giro (P-459), con todo donde se ve la pieza AHORA: el punto, los enganches de lo que se
        mueve (con «Crear copia», también los del original, que sigue ahí) y lo que se guarda, en el original."""
        import numpy as np
        movidas = self._formas_elegidas(ctx, v)
        quietas = [c.forma for c in ctx.estado.cuerpos.values() if v.get("copiar") or all(c.forma is not f for f in movidas)]

        def puntos(formas):
            for forma in formas[:12]:      # P-487: de cualquier cuerpo; shortcut: 12 por grupo, subir si falta
                try:
                    yield from _puntos_giro_cuerpo(forma)
                except Exception:  # noqa: BLE001 — un cuerpo sin enganches no frena a los demás
                    continue
        cands = [*puntos(quietas), *((R @ (p - pivote) + pivote + t, tp, None if n is None else [R @ x for x in n])
                                     for p, tp, n in puntos(movidas))]

        def al_punto(panel, q):
            vals = panel.valores
            antes = self._pivote_de(panel.ctx, vals)
            giro, corre = _pose_libre(panel.ctx, vals, E)
            nuevo = giro.T @ (np.asarray(q, float) - antes - corre) + antes
            vals["pivote_xyz"] = [float(x) for x in nuevo]
            _compensar_pivote(panel, E, antes, nuevo)
        asa = _clase_pivote_arrastrable()("pivote", pivote + t, (0.0, 0.0, 1.0), lambda q: {"pivote_xyz": q},
                                          candidatos=[(p, tp) for p, tp, _n in cands], normales=[n for _p, _t, n in cands])
        asa.al_punto, asa.sigue_mouse = al_punto, not v.get("pivote_fijo")
        return asa

    def construir(self, v, ctx):
        por_caras, por_bocetos = v.get("objeto") == "caras", v.get("objeto") == "bocetos"
        enteros = list(ctx.op.p.get("bocetos") or []) if ctx.op is not None and por_bocetos else []    # receta de antes: boceto entero
        por_comps = v.get("objeto") == "componentes"
        exigir({"bocetos": enteros} if enteros else v, "caras" if por_caras else "bocetos" if por_bocetos else "cuerpos",
               "Seleccioná las caras a mover." if por_caras else "Seleccioná las curvas de los bocetos a mover."
               if por_bocetos else "Seleccioná los componentes a mover." if por_comps else "Seleccioná los cuerpos a mover.")
        for tipo, clave, texto in (("punto_a_punto", "origen", "Elegí el punto de origen."),
                                   ("punto_a_punto", "destino", "Elegí el punto de destino."),
                                   ("punto_a_posicion", "origen", "Elegí el punto de origen."),
                                   ("rotacion", "eje", "Elegí el eje de giro.")):
            if v.get("tipo") == tipo:
                exigir(v, clave, texto)     # B-1154: sin datos, instrucción y Aceptar gris (como Fusion), no error rojo
        if v.get("tipo") == "traslacion" and not v.get("copiar"):     # una copia en el lugar es válida, como en Libre
            claves = ("distancia",) if v.get("direccion") else ("dx", "dy", "dz")
            if all(ctx.evaluar(v.get(k) or "0") == 0 for k in claves):
                raise ErrorComando("La traslación no puede ser cero.")
        elif v.get("tipo") == "rotacion" and not v.get("copiar"):      # B-1196: 0° no mueve nada: Aceptar y Enter se frenan igual que en traslación
            if ctx.evaluar(v.get("angulo") or "0", ANGULO) == 0:
                raise ErrorComando("El ángulo no puede ser cero.")
        elif v.get("tipo") == "libre" and not v.get("copiar"):
            if (all(ctx.evaluar(v.get(k) or "0") == 0 for k in ("dx", "dy", "dz"))
                    and all(ctx.evaluar(v.get(k) or "0", ANGULO) == 0 for k in ("rx", "ry", "rz"))):
                raise ErrorComando("Indicá una distancia o un ángulo, no cero.")
        p = {k: v.get(k) for k in ("tipo", "dx", "dy", "dz", "rx", "ry", "rz", "distancia", "angulo", "x", "y", "z",
                                    "copiar", "ligera")}
        p["pivote_xyz"] = _punto_clic(v) if v.get("tipo") == "libre" and not v.get("pivote") else None
        p.update(cuerpos=[] if por_caras or por_bocetos else _cuerpos(v), caras=refs(v, "caras") if por_caras else [],
                 bocetos=enteros, curvas_boceto=refs(v, "bocetos") if por_bocetos and not enteros else [],
                 ligera=bool(v.get("ligera")) and not por_caras, pivote=ref1(v, "pivote"), direccion=ref1(v, "direccion"), eje=ref1(v, "eje"),
                 origen=ref1(v, "origen"), destino=ref1(v, "destino"),
                 marco=ref1(v, "marco") if v.get("tipo") in ("libre", "traslacion") and not v.get("direccion") else None)
        if v.get("objeto") == "componentes":
            comps = list(dict.fromkeys(_duenos(ctx.estado, v)))
            if not comps or any(c not in ctx.estado.componentes for c in comps):
                raise ErrorComando("Elegí cuerpos de un componente.")
            p.update(componentes=comps, cuerpos=[], ligera=False,
                     ejes_pieza=bool(v.get("ejes_pieza")) and not p["marco"] and v.get("tipo") in ("libre", "traslacion"))
        if _ejes_principales_validos(v):
            primero = _cuerpos(v)[0]
            if getattr(ctx.estado.cuerpos[primero], "tipo", "solido") != "solido":
                raise ErrorComando("Los ejes piden un sólido, no una malla.")
            p["marco_pieza"] = primero
        op = self.crear_op(OpMover, v, ctx, **p)
        if v.get("tipo") in ("punto_a_punto", "punto_a_posicion") and not v.get("copiar"):
            import numpy as np
            try:
                quieto = abs(op.matriz(ctx.estado, ctx, []) - np.identity(4)).max() < 1e-3
            except Exception:  # noqa: BLE001 — una referencia o un valor malo lo dice el paso al calcularse
                quieto = False
            if quieto:
                raise ErrorComando("El punto ya está ahí: no hay nada que mover.")
        return op

    def _base(self, visor, cid, forma):
        """La malla del original de `cid`, hecha una sola vez por tarjeta: la sombra y el arrastre la reusan."""
        bases = self.__dict__.setdefault("_bases", {})
        datos = bases.get(cid)
        if datos is None or datos[0] is not forma:
            datos = bases[cid] = visor._cache.get(id(forma)) or visor.datos_cuerpo(forma)
        return datos

    def previa_arrastre(self, panel, op):
        """G1: mover no cambia la forma: con el asa agarrada se corre la malla que ya está. False = no se puede (copia,
        caras, bocetos, componentes, algo pegado al cuerpo o cualquier falla) y va la vista previa de siempre."""
        p, estado = op.p, panel.ctx.estado
        if p.get("copiar") or p.get("caras") or p.get("curvas_boceto") or p.get("bocetos") or p.get("componentes") \
                or not p.get("cuerpos") or any("ancla" in d for d in estado.lienzos.values()):
            return False
        ids = set(p["cuerpos"])
        visores = getattr(getattr(panel.ctx.ventana, "area", None), "visores", None) or [panel.visor]
        # «Separar» o una pose de unión ya corren el dibujo: pisarlo lo perdía al soltar
        if any(set(v.transformaciones) - set(v._movidos) for v in visores) \
                or any(r["cuerpo"] in ids for r in estado.roscas.values()) \
                or any(c[0] in ids for v in visores for c in getattr(v, "caras_pintadas", ())):
            return False
        try:
            formas = {i: estado.cuerpos[i].forma for i in p["cuerpos"]}
            matriz = op.matriz(estado, panel.ctx, list(formas.values()))
            for visor in visores:
                visor.mover_dibujo({i: self._base(visor, i, f) for i, f in formas.items()}, matriz)
        except Exception:  # noqa: BLE001 — vía rápida (B-453): ante cualquier falla va el camino normal, que dice el error
            log.debug("arrastre rápido de Mover", exc_info=True)
            return False
        return True

    def manipuladores(self, ctx, v):
        """Las asas de `_asas` más el fantasma del original y la regla en vivo (P-454)."""
        asas = self._asas(ctx, v)
        if not asas or v.get("tipo") not in ("libre", "traslacion", "rotacion") or self.sin_resalte_de(v, "cuerpos"):
            return asas
        import numpy as np

        from ...nucleo import geometria as geo
        from .. import manipuladores as mp
        ids = self._ids_objetivo(ctx, v)
        cajas = []
        for c in ids:
            try:
                cajas.append(geo.caja_envolvente(ctx.estado.cuerpos[c].forma))
            except Exception:  # noqa: BLE001 — cuerpos de malla: sin caja exacta, sin fantasma
                return asas
        if not cajas:
            return asas
        caja = (np.min([c[0] for c in cajas], axis=0), np.max([c[1] for c in cajas], axis=0))
        tipo = v.get("tipo")

        def valores(g):
            if tipo == "rotacion":
                return np.zeros(3), g.valor("angulo")
            E = np.identity(3)
            if (v.get("marco") or v.get("ejes_pieza") or _ejes_principales_validos(v)) and tipo in ("libre", "traslacion") and not v.get("direccion"):
                E = next((m.ejes for m in asas if hasattr(m, "ejes")), E)       # la tríada ya lleva los del marco (P-458) o del componente (B8)
            if tipo == "traslacion" and v.get("direccion"):
                from ...timeline import entidades as ent
                return g.valor("distancia") * mp.unitario(ent.direccion(mp.entidad(v["direccion"][0], ctx.estado))), 0.0
            d = np.array([g.valor("dx"), g.valor("dy"), g.valor("dz")]) @ E
            ang = float(np.linalg.norm([g.valor("rx"), g.valor("ry"), g.valor("rz")])) if tipo == "libre" else 0.0
            return d, ang
        tris, visor = [], getattr(ctx.ventana, "visor", None)
        for c in ids:
            try:
                tris.append(self._base(visor, c, ctx.estado.cuerpos[c].forma)[1])
            except Exception:  # noqa: BLE001 — un cuerpo que no se tesela no frena la sombra de los demás
                continue
        return [*asas, mp.FantasmaMover(caja, valores, np.concatenate(tris) if tris else None)]

    @staticmethod
    def _ids_objetivo(ctx, v):
        """Cuerpos que se mueven: los elegidos o, con «Componentes» (SOL-39), todos los del componente y sus subcomponentes."""
        if v.get("objeto") in ("caras", "bocetos"):      # no se mueve ningún cuerpo entero (lo que hubiera quedado elegido)
            return []
        if v.get("objeto") == "componentes":
            from ...timeline.ops_ensamblar import familia
            comps = set().union(*(familia(ctx.estado, d) for d in _duenos(ctx.estado, v) if d in ctx.estado.componentes))
            return [c.id for c in ctx.estado.cuerpos.values() if c.componente in comps]
        return [c for c in _cuerpos(v) if c in ctx.estado.cuerpos]

    def puntos_a_no_tapar(self, ctx, v):
        """B-1200: las esquinas de la caja de lo que se mueve; la tarjeta nace donde no las tape."""
        from ...nucleo import geometria as geo
        esquinas = []
        for i in self._ids_objetivo(ctx, v):
            try:
                caja = geo.caja_envolvente(ctx.estado.cuerpos[i].forma)
            except Exception:  # noqa: BLE001 — un cuerpo sin caja (malla) no frena a los demás
                continue
            if caja is not None:
                esquinas += [tuple(c) for c in product(*zip(*caja, strict=True))]
        return esquinas

    def puntos_a_respetar(self, ctx, v):
        """B-2584: las esquinas de las piezas contra las que se puede arrimar (las que no se mueven)."""
        movidos = self._ids_objetivo(ctx, v)
        if not movidos:
            return []
        from ...nucleo import geometria as geo
        cajas = _cajas_otros_cuerpos(ctx, movidos, geo)
        return [tuple(e) for caja in cajas for e in product(*zip(*caja, strict=True))]

    def _asas(self, ctx, v):
        """La tríada de Fusion en el pivote (libre: flechas, planos, esfera y un anillo de giro por eje), la flecha de
        «Trasladar» con dirección, el arco de «Girar» y la tríada de «Punto a posición»."""
        import numpy as np

        from ...nucleo import geometria as geo
        from ...timeline import entidades as ent
        from .. import manipuladores as mp
        ids = self._ids_objetivo(ctx, v)
        # Auditoría de Mover M3: caras y curvas de boceto también tienen asas, en el centro de lo elegido
        sueltas = [h["forma"] for h in v.get(v.get("objeto")) or [] if h.get("forma") is not None] \
            if v.get("objeto") in ("caras", "bocetos") else []
        if not ids and not sueltas:
            return []
        L = lambda k: evaluar_o_cero(ctx, v.get(k))  # noqa: E731
        centro, cajas = self._centro_de(ctx, v)
        if (arrastrado := _punto_clic(v)) is not None:        # P-459: el punto de giro arrastrado
            centro = np.asarray(arrastrado, float)
        tipo = v.get("tipo")
        # sin imán ni freno para caras y curvas: engancharían contra el cuerpo del que salen
        imanes = _imanes_otros_cuerpos(ctx, ids, mp, geo) if ids and tipo in ("libre", "traslacion") else []
        E = self._ejes_de(ctx, v)           # P-458: ejes de la selección, como la tríada de Fusion
        freno = None          # P-706: las piezas se frenan al tocarse (solo corridas, sin giro)
        if imanes and cajas and np.allclose(E, np.identity(3)) and not any(L(k) for k in ("rx", "ry", "rz")):
            freno = ((np.min([x[0] for x in cajas], axis=0), np.max([x[1] for x in cajas], axis=0)),
                     _cajas_otros_cuerpos(ctx, ids, geo))

        def triada(centro, **kw):
            t = mp.Triada(centro, giros=None, compacta=True, imanes=imanes, ejes=E, **kw)
            t.freno = freno
            return t
        if tipo == "libre":
            e = mp.entidad(v["pivote"][0], ctx.estado) if v.get("pivote") else None
            pivote = ent.como_punto_centro(e, ctx.estado) if e is not None else centro
            c = np.asarray(pivote, float) + [L("dx"), L("dy"), L("dz")] @ E
            # P-139m: los giros son el anillo de Fusion (arco corto con asa oval; al agarrarlo, el anillo entero y la caja
            # «326.0 deg»). P-151: en 0° el asa del giro en X queda sobre la flecha Y, la de Y sobre Z y la de Z sobre X,
            # del lado de la cámara, como en Fusion: los tres arcos rodean la tríada.
            ejes = E
            anillos = [mp.AnilloAngulo(clave, c, ejes[i], ejes[(i + 1) % 3], hacia_camara=True,
                                       giro=lambda g, i=i: _giro_anillo(i, E, g.valor("ry"), g.valor("rz")),   # B-1117
                                       de_frente=(E, i))
                       for i, clave in enumerate(("rx", "ry", "rz"))]
            for a in anillos:
                a.ayuda = ""          # el cartel del anillo es el de la inclinación de Extruir
            asas = [triada(c), *anillos]      # P-151: flechas chicas y grises, anillos afuera
            if v.get("definir_pivote") and e is None:      # P-459: el punto de giro se arrastra con imán
                for a in asas:
                    a.inerte = True       # B-1193: mientras se define el giro, solo se mueve el punto de giro
                asa = self._asa_pivote(ctx, v, E, np.asarray(pivote, float), *_pose_libre(ctx, v, E))     # primero: gana el empate con la esfera
                asas.insert(0, asa)
            else:
                v.pop("pivote_fijo", None)      # al salir de «Definir punto de giro», la próxima vez el punto vuelve a seguir al mouse
            return asas
        if tipo == "traslacion":
            if v.get("direccion"):
                try:
                    d = ent.direccion(mp.entidad(v["direccion"][0], ctx.estado))
                except Exception:  # noqa: BLE001
                    return []
                return [mp.Flecha("distancia", centro, d)]
            return [triada(centro + [L("dx"), L("dy"), L("dz")] @ E)]   # B-1207: la misma tríada que Libre
        if tipo == "rotacion" and v.get("eje"):
            try:
                punto, d = ent.como_eje(mp.entidad(v["eje"][0], ctx.estado))
            except Exception:  # noqa: BLE001
                return []
            d = mp.unitario(d)
            pie = np.asarray(punto, float) + d * float((centro - punto) @ d)
            # P-488: como Fusion, una sola manija sobre un círculo punteado con marcas cada 90° y el cartel con los grados
            return [mp.AnilloAngulo("angulo", pie, d, centro - pie, caja_siempre=True)]
        if tipo == "punto_a_posicion":
            # B-1189: con la posición sin tocar («0 mm» en los tres) la tríada nace en el centro del sólido, como en los demás tipos
            intacta = all(str(v.get(k) or "0 mm").strip() in ("0", "0 mm") for k in "xyz")
            return [mp.Triada(centro if intacta else [L(k) for k in "xyz"], claves=("x", "y", "z"), giros=None, compacta=True)]
        return []

    def desde_op(self, op, ctx):
        v = dict(op.p, cuerpos=_hits_cuerpos(op.p["cuerpos"], ctx.estado), caras=hits(op.p.get("caras") or [], ctx.estado),
                 objeto="caras" if op.p.get("caras") else "bocetos" if op.p.get("bocetos") or op.p.get("curvas_boceto") else "cuerpos",
                 bocetos=_hits_bocetos(op.p.get("bocetos"), ctx.estado) + hits(op.p.get("curvas_boceto") or [], ctx.estado),
                 definir_pivote=bool(op.p.get("pivote")), ejes_principales=bool(op.p.get("marco_pieza")))
        if op.p.get("componentes"):
            v["objeto"] = "componentes"
            v["cuerpos"] = hits([{"tipo": "componente", "componente": d} for d in op.p["componentes"]], ctx.estado)
        for k in ("pivote", "direccion", "eje", "origen", "destino", "marco"):
            v[k] = _hit1(op.p.get(k), ctx.estado)
        return v


class ApoyarEnPlano(Comando):
    CLAVE, TITULO, ICONO = "apoyar", "Apoyar en el plano", "apoyar"
    AYUDA = ("Baja o sube los cuerpos hasta que lo más bajo toque el plano Z = 0, o el plano o la cara plana que "
             "elijas. Sin selección: todos.")
    CLASE_OP = OpApoyar
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        return [Seleccion("cuerpos", "Cuerpos (vacío = todos)", {"cuerpo"}, minimo=0, maximo=None),
                Seleccion("plano", "Plano de apoyo", {"plano", "cara_plana"}, minimo=0,
                          ayuda="Plano de construcción o cara plana. Sin selección: el piso (Z = 0)."),
                Casilla("juntos", "Mantener posición relativa", True)]

    def construir(self, v, ctx):
        if ctx.op is None and not _cuerpos(v) and not ref1(v, "plano"):
            # B-2583: «todos juntos» con una pieza ya en el piso no mueve nada y dejaba un paso vacío
            zs = [z for z in map(OpApoyar._z_min, ctx.estado.cuerpos.values()) if z is not None]
            if zs and abs(min(zs) if v.get("juntos", True) else max(zs, key=abs)) < 1e-6:
                flota = any(z > 1e-6 for z in zs)
                raise ErrorComando("Elegí la pieza que querés bajar al piso." if flota
                                   else "Las piezas ya están apoyadas en el piso.")
        return self.crear_op(OpApoyar, v, ctx, cuerpos=_cuerpos(v), juntos=bool(v.get("juntos", True)),
                             plano=ref1(v, "plano"))

    def desde_op(self, op, ctx):
        return dict(op.p, cuerpos=_hits_cuerpos(op.p["cuerpos"], ctx.estado), plano=_hit1(op.p.get("plano"), ctx.estado))


class Alinear(Comando):
    CLAVE, TITULO, ICONO, ATAJO = "alinear", "Alinear", "alinear", "Alt+Shift+A"
    AYUDA = "Lleva un punto, plano o eje de los cuerpos sobre otro (las caras quedan enfrentadas)."
    CLASE_OP = OpAlinear
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        geom = {"vertice", "punto", "cara", "plano", "eje", "arista_lineal"}
        giros = {"0": "0°", "90": "90°", "180": "180°", "270": "270°"}
        if ctx.op is not None:                  # un paso hecho por la API puede girar cualquier ángulo: no se pierde al reabrir
            actual = f"{float(ctx.op.p.get('angulo') or 0):g}"
            giros.setdefault(actual, f"{actual}°")
        return [Opciones("objeto", "Objeto", {"cuerpos": ("Cuerpos", "cuerpo"), "componentes": "Componentes"}, avanzado=True),
                Seleccion("origen", "Desde", geom),
                Seleccion("destino", "A", geom), Casilla("voltear", "Voltear"),
                Casilla("centrar", "Centrar en la otra cara", False, avanzado=True,
                        ayuda="Marcado, la pieza queda centrada sobre el destino. Sin marcar, solo se arrima hasta tocarlo."),
                Opciones("angulo", "Girar", giros), Casilla("copiar", "Crear copia", avanzado=True),
                Seleccion("cuerpos", "Otros cuerpos", {"cuerpo"}, minimo=0, maximo=None,
                          ayuda="Se alinean junto con el cuerpo de «Desde». Sin selección: solo ese.")]

    def construir(self, v, ctx):
        exigir(v, "origen", "Seleccioná la geometría de origen.")
        exigir(v, "destino", "Seleccioná la geometría de destino.")
        origen, otros = ref1(v, "origen"), _cuerpos(v)
        duena = origen.get("cuerpo")              # Fusion toma el objeto de lo elegido en «Desde»
        cuerpos = list(dict.fromkeys(([duena] if duena else []) + otros))
        componentes = []
        if v.get("objeto") == "componentes":
            componentes = list(dict.fromkeys(ctx.estado.cuerpos[c].componente for c in cuerpos if c in ctx.estado.cuerpos))
            if not componentes or "" in componentes:
                raise ErrorComando("Elegí cuerpos de un componente.")
            cuerpos = [c.id for c in ctx.estado.cuerpos.values() if c.componente in componentes]
        if not cuerpos:
            raise ErrorComando("«Desde» no es un cuerpo: usá «Otros cuerpos».")
        return self.crear_op(OpAlinear, v, ctx, cuerpos=cuerpos, otros_cuerpos=otros, componentes=componentes,
                             origen=origen, destino=ref1(v, "destino"), voltear=v["voltear"], centrar=bool(v.get("centrar")),
                             copiar=v["copiar"], angulo=a if (a := float(v["angulo"])) % 1 else int(a))

    def desde_op(self, op, ctx):
        origen, otros, componentes = op.p["origen"], op.p.get("otros_cuerpos"), op.p["componentes"]
        if not isinstance(otros, (list, tuple)):   # la receta anterior solo guardaba los objetivos ya expandidos
            duena = (origen or {}).get("cuerpo")
            if componentes:
                cuerpos = ctx.estado.cuerpos
                comp_origen = cuerpos[duena].componente if duena in cuerpos else None
                representantes = {}
                for cuerpo in cuerpos.values():
                    if cuerpo.componente != comp_origen:
                        representantes.setdefault(cuerpo.componente, cuerpo.id)
                otros = [representantes[c] for c in componentes if c in representantes]
            else:
                otros = [c for c in op.p["cuerpos"] if c != duena]
        return dict(op.p, cuerpos=_hits_cuerpos(otros, ctx.estado), centrar=op.p.get("centrar", True),
                    objeto="componentes" if componentes else "cuerpos",
                    origen=_hit1(origen, ctx.estado), destino=_hit1(op.p["destino"], ctx.estado),
                    angulo=f"{float(op.p.get('angulo') or 0):g}")


class Combinar(Comando):
    CLAVE, TITULO, ICONO = "combinar", "Combinar", "combinar"
    AYUDA = "Une, corta o interseca cuerpos (operaciones booleanas)."
    CLASE_OP = OpCombinar

    def verificar(self, ctx):
        return None if len(ctx.estado.cuerpos) >= 2 else "Hacen falta al menos dos cuerpos para combinar."

    def campos(self, ctx):
        return [Seleccion("objetivo", "Cuerpo de destino", {"cuerpo"}),
                Seleccion("herramientas", "Cuerpos de herramienta", {"cuerpo"}, maximo=None),
                Botones("operacion", "Operación", {k: OPCIONES_OPERACION[k] for k in OPERACIONES_COMBINAR}),
                Casilla("mantener", "Conservar herramientas"),
                *_campo_holgura(ctx, lambda v: v.get("operacion") == "cortar" and bool(v.get("mantener")), "holgura",
                               "dejar_holgura", "Dejar holgura",
                               "Agranda el hueco que deja la herramienta, para que la pieza impresa entre (molde).")]

    def construir(self, v, ctx):
        exigir(v, "objetivo", "Seleccioná el cuerpo de destino.")
        exigir(v, "herramientas", "Seleccioná los cuerpos de herramienta.")
        obj, herr = _cuerpos(v, "objetivo")[0], _cuerpos(v, "herramientas")
        if obj in herr:
            raise ErrorComando("El cuerpo destino no puede ser herramienta.")
        con_holgura = v["operacion"] == "cortar" and v.get("mantener")      # la casilla escondida no cuenta
        holgura = _holgura_3d(v, ctx, "holgura", "dejar_holgura") if con_holgura else "0 mm"
        return self.crear_op(OpCombinar, v, ctx, objetivo=obj, herramientas=herr, operacion=v["operacion"],
                             mantener=v["mantener"], holgura=holgura, otra_pieza=v.get("otra_pieza") or "impresa")

    def desde_op(self, op, ctx):
        return dict(op.p, objetivo=_hits_cuerpos(op.p["objetivo"], ctx.estado),
                    herramientas=_hits_cuerpos(op.p["herramientas"], ctx.estado),
                    dejar_holgura=_holgura_paso(ctx, "holgura") is not None)


class Quitar(Comando):
    CLAVE, TITULO, ICONO = "quitar", "Quitar", "quitar"
    AYUDA = "Saca cuerpos del diseño dejando el paso en el timeline."
    CLASE_OP = OpQuitar
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        return [Seleccion("cuerpos", "Objetos", {"cuerpo"}, maximo=None)]

    def construir(self, v, ctx):
        exigir(v, "cuerpos", "Seleccioná los cuerpos a quitar.")
        return self.crear_op(OpQuitar, v, ctx, cuerpos=_cuerpos(v))

    def desde_op(self, op, ctx):
        return dict(op.p, cuerpos=_hits_cuerpos(op.p["cuerpos"], ctx.estado))


class Suprimir(Comando):
    """Suprimir (Supr) de Fusion: borra lo elegido. Caras → «Borrar caras» en el timeline. Un cuerpo
    cuyo paso creador no lo usa nadie más se borra junto con ese paso; si no, se quita con un paso
    «Quitar» (así el resto del timeline sigue funcionando)."""
    CLAVE, TITULO, ICONO, ATAJO = "suprimir", "Suprimir", "suprimir", "Del"
    AYUDA = "Borra cuerpos o caras elegidos."
    SIN_OP = True
    PREVIA = False

    def campos(self, ctx):
        return [Seleccion("objetos", "Objetos", {"cuerpo", "cara"}, maximo=None)]

    def construir(self, v, ctx):
        exigir(v, "objetos", "Seleccioná lo que querés borrar.")
        return None

    def aplicar(self, v, ctx):
        sel = exigir(v, "objetos", "Seleccioná lo que querés borrar.")
        doc, ventana = ctx.doc, ctx.ventana
        caras = [h["ref"] for h in sel if h["ref"]["tipo"] == "cara"]
        cuerpos = [h["ref"]["cuerpo"] for h in sel if h["ref"]["tipo"] == "cuerpo"]
        if caras:
            op = OpBorrarCaras(doc.nuevo_id(), _siguiente(ctx, "Borrar caras"), caras=caras)
            (ventana._agregar if ventana else doc.agregar)(op)
        solos, quitar = [], []
        for cid in cuerpos:
            op_id = cid.split(".c")[0]
            hermanos = [c for c in doc.estado_final.cuerpos if c.split(".c")[0] == op_id]
            try:
                creador = doc.operacion(op_id)
            except ValueError:
                creador = None
            if creador is not None and len(hermanos) == 1 and not doc.dependientes(op_id):
                solos.append(op_id)
            else:
                quitar.append(cid)
        if solos:
            doc.eliminar_varios(solos)      # B-894: un solo cambio, así el cálculo aparte (FL-3b) lo lleva entero a otro hilo
        if quitar:
            op = OpQuitar(doc.nuevo_id(), _siguiente(ctx, "Quitar"), cuerpos=quitar)
            (ventana._agregar if ventana else doc.agregar)(op)


class EliminarCaras(Comando):
    CLAVE, TITULO, ICONO = "eliminar_caras", "Eliminar caras", "eliminar_caras"
    AYUDA = "Quita las caras elegidas y cierra el hueco prolongando las vecinas (simplifica el modelo)."
    CLASE_OP = OpBorrarCaras
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        return [Seleccion("caras", "Caras", {"cara"}, maximo=None)]

    def construir(self, v, ctx):
        exigir(v, "caras", "Seleccioná las caras a eliminar.")
        return self.crear_op(OpBorrarCaras, v, ctx, caras=refs(v, "caras"))

    def desde_op(self, op, ctx):
        return dict(op.p, caras=hits(op.p["caras"], ctx.estado))


def _siguiente(ctx, base):
    usados = {o.nombre for o in ctx.doc.operaciones}
    n = 1
    while f"{base}{n}" in usados:
        n += 1
    return f"{base}{n}"


# ---------------------------------------------------------------- propiedades (no son pasos del timeline)
class MaterialFisico(Comando):
    CLAVE, TITULO, ICONO = "material_fisico", "Material físico", "material_fisico"
    AYUDA = "Asigna el material (densidad para la masa y su aspecto) a los cuerpos."
    SIN_OP, PREVIA = True, False
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        return [Seleccion("cuerpos", "Aplicar a", {"cuerpo"}, maximo=None),
                Opciones("material", "Material", {k: f"{k} ({m['densidad']:g} g/cm³)" for k, m in MATERIALES.items()},
                         "Acero")]

    def construir(self, v, ctx):
        return None

    def aplicar(self, v, ctx):
        ids = _cuerpos(exigir(v, "cuerpos", "Seleccioná los cuerpos."))
        ctx.doc.set_propiedad(ids, "material", v["material"])


class QuitarEmpalmes(Comando):
    """PL6 (Remove Fillets de Plasticity): quita de una vez todos los redondeos de los cuerpos
    elegidos, con filtro por radio máximo; las caras que se van a quitar se resaltan en la vista."""
    CLAVE, TITULO, ICONO = "quitar_empalmes", "Quitar empalmes", "quitar_empalmes"
    AYUDA = ("Saca todos los redondeos (radio <= Radio máximo) de los cuerpos elegidos y une la "
             "topología que queda. Los agujeros taladrados no se tocan.")
    CLASE_OP = OpQuitarEmpalmes
    verificar = staticmethod(_con_cuerpos)
    MODIFICADORES = {}          # el pie del panel muestra Enter/Esc (PL2)

    def campos(self, ctx):
        return [Seleccion("cuerpos", "Cuerpos", {"cuerpo"}, maximo=None),
                Expresion("radio_max", "Radio máximo", "5 mm")]

    def previa_vista(self, ctx, v, op):
        """PL6: en la vista se resaltan las caras de empalme que el radio actual detecta."""
        from ...nucleo import geometria as geo
        from ...nucleo.solidos_modificar import caras_de_empalme
        prims = []
        try:
            radio = ctx.evaluar(v["radio_max"])
        except Exception:                       # noqa: BLE001 — expresión a medias: sin resaltado
            return None
        for h in v["cuerpos"]:
            try:
                forma = ctx.estado.cuerpos[h["ref"]["cuerpo"]].forma
            except KeyError:
                continue
            for cara, _radio in caras_de_empalme(forma, radio):
                tris, _norm = geo.teselar(cara)
                prims.append(("tris", tris, None, 0.6))
        return prims or None

    def construir(self, v, ctx):
        exigir(v, "cuerpos", "Seleccioná los cuerpos con empalmes a quitar.")
        return self.crear_op(OpQuitarEmpalmes, v, ctx, cuerpos=_cuerpos(v))

    def desde_op(self, op, ctx):
        return dict(op.p, cuerpos=_hits_cuerpos(op.p["cuerpos"], ctx.estado))


class EliminarOperaciones(Comando):
    """PLA-9 (Remove Features de Fusion › Simplify): quita de una vez empalmes, chaflanes y agujeros chicos con
    filtro por tamaño; las caras que se van a quitar se resaltan en la vista."""
    CLAVE, TITULO, ICONO = "eliminar_operaciones", "Eliminar operaciones", "eliminar_operaciones"
    AYUDA = ("Saca los empalmes, chaflanes y agujeros de medida hasta Tamaño de los cuerpos elegidos y une la "
             "topología que queda. Un agujero se mide por su diámetro.")
    CLASE_OP = OpEliminarOperaciones
    verificar = staticmethod(_con_cuerpos)
    MODIFICADORES = {}

    def campos(self, ctx):
        return [Seleccion("cuerpos", "Cuerpos", {"cuerpo"}, maximo=None),
                Casilla("empalme", "Empalmes", True),
                Casilla("chaflan", "Chaflanes", True),
                Casilla("agujero", "Agujeros", True),
                Expresion("tamano", "Tamaño máximo", "5 mm")]

    @staticmethod
    def _tipos(v):
        return [t for t in ("empalme", "chaflan", "agujero") if v.get(t)]

    def previa_vista(self, ctx, v, op):
        """Las caras que el tamaño actual detecta se resaltan en la vista."""
        from ...nucleo import geometria as geo
        from ...nucleo.simplificar import detectar
        prims = []
        tipos = self._tipos(v)
        try:
            tamano = ctx.evaluar(v["tamano"])
            if not tipos:
                return None
            for h in v["cuerpos"]:
                try:
                    forma = ctx.estado.cuerpos[h["ref"]["cuerpo"]].forma
                except KeyError:
                    continue
                for grupos in detectar(forma, tamano, tipos).values():
                    for grupo in grupos:
                        for cara in grupo:
                            tris, _norm = geo.teselar(cara)
                            prims.append(("tris", tris, None, 0.6))
        except Exception:                       # noqa: BLE001 — expresión a medias o nada que detectar: sin resaltado
            return None
        return prims or None

    def construir(self, v, ctx):
        exigir(v, "cuerpos", "Seleccioná los cuerpos a simplificar.")
        tipos = self._tipos(v)
        if not tipos:
            raise ErrorComando("Elegí empalmes, chaflanes o agujeros.")
        return self.crear_op(OpEliminarOperaciones, v, ctx, cuerpos=_cuerpos(v), tipos=tipos)

    def desde_op(self, op, ctx):
        return dict(op.p, cuerpos=_hits_cuerpos(op.p["cuerpos"], ctx.estado), **dict.fromkeys(op.p["tipos"], True))


class ReemplazarPrimitivas(Comando):
    """«Reemplazar con primitivas» de Fusion › Simplificar: una caja, un cilindro o una esfera que envuelve los
    cuerpos elegidos, en lugar de ellos (una primitiva por componente)."""
    CLAVE, TITULO, ICONO = "reemplazar_primitivas", "Reemplazar con primitivas", "reemplazar_primitivas"
    VARIANTE = ("reemplazar", True)         # doble clic en el timeline: edita con este diálogo, no con el de Sólido delimitador
    AYUDA = ("Cambia los cuerpos elegidos por una forma simple que los envuelve: una caja, un cilindro en X, Y o Z, "
             "o una esfera (la mínima). Queda un solo paso editable.")
    CLASE_OP = OpSolidoEnvolvente
    verificar = staticmethod(_con_cuerpos)

    def campos(self, ctx):
        return [Seleccion("cuerpos", "Cuerpos", {"cuerpo"}, maximo=None),
                Opciones("tipo", "Forma", {"caja": "Caja", "cilindro": "Cilindro", "esfera": "Esfera"}),
                Opciones("eje", "Eje del cilindro", {"z": "Z", "x": "X", "y": "Y"},
                         visible_si=lambda v: v.get("tipo") == "cilindro"),
                Expresion("margen", "Desfase", "0 mm")]

    def previa_vista(self, ctx, v, op):
        """La primitiva translúcida encima de los cuerpos: lo que quedaría al aceptar."""
        from ...nucleo import geometria as geo
        from ...nucleo import solidos_crear as sc
        try:
            formas = [ctx.estado.cuerpos[c].forma for c in _cuerpos(v)]
            if not formas:
                return None
            forma = sc.solido_envolvente(formas, tipo=v["tipo"], eje=v["eje"], margen=ctx.evaluar(v["margen"]))
        except Exception:                       # noqa: BLE001 — expresión a medias: sin primitiva
            return None
        return [("tris", geo.teselar(forma)[0], None, 0.35)]

    def construir(self, v, ctx):
        exigir(v, "cuerpos", "Seleccioná los cuerpos a reemplazar.")
        return self.crear_op(OpSolidoEnvolvente, v, ctx, cuerpos=_cuerpos(v), tipo=v["tipo"], eje=v["eje"],
                             margen=v["margen"], operacion="nuevo", reemplazar=True)

    def desde_op(self, op, ctx):
        return dict(op.p, cuerpos=_hits_cuerpos(op.p["cuerpos"], ctx.estado))


class Repartir(Comando):
    """P-438: reparte cuerpos a lo largo de un eje con separación pareja (pedido «Smart Gizmo»; no es un comando de Fusion)."""
    CLAVE, TITULO, ICONO = "repartir", "Repartir", "repartir"
    AYUDA = ("Reparte los cuerpos a lo largo de un eje con la misma separación. El primero y el último quedan donde "
             "están (en «Separación fija» solo el primero).")
    CLASE_OP = OpDistribuir
    verificar = staticmethod(lambda ctx: None if len(ctx.estado.cuerpos) >= 2 else "Repartir necesita al menos dos cuerpos.")

    def campos(self, ctx):
        return [Seleccion("cuerpos", "Cuerpos a repartir", {"cuerpo"}, minimo=2, maximo=None),
                Opciones("eje", "Eje", {"x": "X", "y": "Y", "z": "Z"}),
                Opciones("modo", "Cómo repartir", MODOS_REPARTIR),
                Expresion("separacion", "Separación", "0 mm", visible_si=lambda v: v.get("modo") == "separacion"),
                Seleccion("eje_ref", "Otro eje", {"eje", "arista_lineal"}, minimo=0,
                          ayuda="Un eje de construcción o una arista recta en lugar de X, Y o Z.")]

    def construir(self, v, ctx):
        if len(set(_cuerpos(v))) < 2:
            raise ErrorComando("Elegí al menos dos cuerpos para repartir.")
        return self.crear_op(OpDistribuir, v, ctx, cuerpos=_cuerpos(v), eje=ref1(v, "eje_ref") or v.get("eje") or "x",
                             modo=v.get("modo") or "huecos", separacion=v.get("separacion") or "0 mm")

    def desde_op(self, op, ctx):
        eje = op.p["eje"]
        return dict(op.p, cuerpos=_hits_cuerpos(op.p["cuerpos"], ctx.estado), eje=eje if isinstance(eje, str) else "x",
                    eje_ref=[] if isinstance(eje, str) else _hit1(eje, ctx.estado))


registrar(ReticulaVolumetrica, CaraDesfase, PulsarTirar, Desfase, Empalme, Chaflan, Vaciado, Desmoldeo, Escala, Combinar, ReemplazarCara,
          DividirCara, DividirCuerpo, DivisionSilueta, MoverCopiar, Alinear, ApoyarEnPlano, Repartir, Suprimir, Quitar, Aspecto,
          MaterialFisico, QuitarEmpalmes, EliminarOperaciones, EliminarCaras, ReemplazarPrimitivas)
