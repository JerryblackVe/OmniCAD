# -*- coding: utf-8 -*-
"""
Lo que se ve y se arrastra de «Mover fácil», con la pieza limpia: arrastrarla la mueve entera, con una línea de medida
desde donde se la agarró; al soltar queda abierto el número, que se puede escribir. Tocar un lado, un borde, una esquina
o un agujero muestra su punto de giro y su disco. En diagonal, una flecha vertical la sube y la baja. Arrastrar solo
cambia el dibujo (`visor.transformaciones`); el modelo se recalcula recién al aceptar (ver `comandos/mover_facil.py`).
Los valores viven en los campos de la tarjeta.
"""
import math
import re
import time
from collections.abc import Sequence

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, QTimer, Qt
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QApplication, QFrame, QGridLayout, QLabel, QLineEdit, QMenu, QToolButton, QWidget

from ..nucleo import consultas
from ..nucleo import geometria as geo
from ..nucleo import mover_facil as mf
from ..nucleo import mover_facil_juntar as mj
from ..timeline.operaciones import OpBoceto
from ..timeline.ops_ensamblar import familia
from ..timeline.parametros import ANGULO, LONGITUD, ErrorExpresion
from . import temas
from .comando import hits
from .visor3d import primer_rayo_triangulos

TOPE_MM = 100000.0
# UX-9: lo que está mal, en un renglón entero de la tarjeta (45 letras como mucho)
MUY_GRANDE = "Número muy grande (hasta 100.000)"
BAJO_LA_CAMA = "No puede quedar debajo de la cama"
ALTO_FLECHA, RADIO_PUNTO, IMAN_PX = 56, 10, 10   # la de subir y bajar, sin sus puntas
DERECHO, DERECHO_PX = 0.14, 24   # unos 8° (y a lo sumo 24 px) de un eje: el arrastre se endereza solo
# el nombre de cada medida cuando son dos: por eje, (para el lado positivo, para el negativo)
RUMBOS = (("→ Derecha", "← Izquierda"), ("↗ Atrás", "↙ Adelante"), ("↑ Arriba", "↓ Abajo"))
RADIO_DISCO = 60         # el disco de girar, en píxeles
SEP_DISCO = 12           # del disco al número que va a su lado
DE_FRENTE = 0.94         # |componente de la mirada| desde la que se está «de frente» (unos 20°): la esquina gira en lo que se ve
RASANTE = 0.2          # |componente Z del rayo| menor que esto: el plano se ve de canto y se arrastra por la pantalla
CLAVES = ("dx", "dy", "altura", "giro", "rx", "ry")
EJES = np.identity(3)
# sin números negativos: la etiqueta dice el lado. clave: (en cero, positivo, negativo)
LADOS = {"dx": ("A la derecha", "A la derecha", "A la izquierda"),
         "dy": ("Hacia atrás", "Hacia atrás", "Hacia adelante"),
         "giro": ("Giro", "Giro a la izquierda", "Giro a la derecha"),
         "rx": ("Inclinada hacia adelante", "Inclinada hacia adelante", "Inclinada hacia atrás"),
         "ry": ("Inclinada a la derecha", "Inclinada a la derecha", "Inclinada a la izquierda")}
UNIDAD = {"dx": "mm", "dy": "mm", "altura": "mm", "giro": "deg", "rx": "deg", "ry": "deg"}
GUIA = ("1 de 2: tocá tu parte", "2 de 2: tocá adónde va (esquina, borde, lado, agujero o la cama)")
NOMBRE_DE_PARTE = {"Esta esquina": "esquina", "El medio de este borde": "medio de borde", "Este borde": "borde",
                   "Esta cara": "lado", "El centro de esta cara": "centro de lado", "Este círculo": "círculo",
                   "El centro de este círculo": "centro de círculo", "Este redondo": "redondo"}
IMAN_PUNTO_PX, IMAN_LINEA_PX = 12, 8
LADO_CHICO = 48        # una pieza que se ve más chica que esto: solo se tocan los lados de su caja
LADO_UTIL = 24         # una cara plana que se ve más angosta que esto (o una curva) vale como el lado de su caja
PUNTOS_CON_ASA = ("Esta esquina", "El centro del agujero")
CARAS_DE_A_RATOS = 100   # una pieza con más caras se prepara de a ratos al abrir (B-2645)
TOPE_PUNTEADO = 400    # bordes que se puntean en el fantasma antes de usar los de su caja
AYUDA_TOQUE = "Tocá un lado, un borde o una esquina"


def signado(grados):
    """El mismo ángulo, de −180 a 180."""
    return 180 - (180 - grados) % 360


def _nombre_de(r):
    """La parte, en una palabra: para el cartel de «qué con qué»."""
    if r.get("agujero") or "agujero" in r["texto"]:
        return "agujero"
    return NOMBRE_DE_PARTE.get(r["texto"], "punto")


def _con_que(a, b):
    if b["texto"] == "La cama":
        return f"{_nombre_de(a).capitalize()} sobre la cama"
    return f"{_nombre_de(a).capitalize()} con {_nombre_de(b)}"


def _puesta(r, m):
    """La parte `r` llevada por la matriz `m` (None: donde está)."""
    if m is None:
        return r
    mover = lambda x: x @ m[:3, :3].T + m[:3, 3]  # noqa: E731
    r = r | {"p": mover(r["p"]), "d": None if r["d"] is None else m[:3, :3] @ r["d"], "dibujo": mover(r["dibujo"])}
    if "toque" in r:
        r["toque"] = mover(r["toque"])
    if "eje" in r:
        r["eje"] = m[:3, :3] @ r["eje"]
    if "pared" in r:
        r["pared"] = _puesta(r["pared"], m)
    return r | {"cara": mover(r["cara"])} if "cara" in r else r


def _cerca_de(partes, puntos):
    """Para cada parte, si su punto coincide con alguno de `puntos` (de una vez: con cientos de bordes no se nota)."""
    from scipy.spatial import cKDTree      # al usarlo: pesa en el arranque
    if not partes or not len(puntos):
        return [False] * len(partes)
    return cKDTree(puntos).query([r["p"] for r in partes], distance_upper_bound=1e-3)[0] < 1e-3


def _poner_ejes(puntos, redondas):
    """El eje de cada centro de agujero: el de la primera línea redonda con su mismo centro (como `np.allclose`), o el
    suyo. Con un árbol: comparando todos contra todos, 200 agujeros eran 2 s y 800, 20 s."""
    from scipy.spatial import cKDTree      # al usarlo: pesa en el arranque
    if not puntos:
        return
    p = np.array([r["p"] for r in puntos])
    centros = np.array([x["p"] for x in redondas]).reshape(-1, 3)
    tol = 1e-8 + 1e-5 * np.abs(p)
    cerca = cKDTree(centros).query_ball_point(p, tol.max(1), p=np.inf) if len(centros) else [[]] * len(p)
    for r, punto, margen, hallados in zip(puntos, p, tol, cerca, strict=True):
        cual = next((i for i in sorted(hallados) if (np.abs(centros[i] - punto) <= margen).all()), None)
        r["eje"] = r["d"] if cual is None else redondas[cual]["d"]


class _Caras(Sequence):
    """Las caras de un sólido como se las junta, calculadas recién cuando se piden: medirlas todas trababa."""

    def __init__(self, ident, caras, tris, indice):
        orden = np.argsort(indice, kind="stable")           # los triángulos de cada cara, sin recorrer todos por cara
        cortes = np.searchsorted(indice[orden], np.arange(len(caras) + 1))
        self._datos, self._hechas = (ident, caras, tris, orden, cortes), {}

    def __len__(self):
        return len(self._datos[1])

    def __getitem__(self, i):
        if not 0 <= i < len(self):
            raise IndexError(i)
        if i not in self._hechas:
            ident, caras, tris, orden, cortes = self._datos
            self._hechas[i] = mj.de_cara(caras[i], tris[orden[cortes[i]:cortes[i + 1]]]) | {"cara_de": (ident, i)}
        return self._hechas[i]


def _base_de(u):
    """Dos ejes a 90° entre sí y con `u`, en el sentido en que se giran alrededor de él."""
    e1 = np.cross(u, EJES[int(np.argmin(np.abs(u)))])
    e1 = e1 / np.linalg.norm(e1)
    return e1, np.cross(u, e1)

def _caja_de(forma):
    """La caja de un cuerpo (sólido, superficie o malla), o None."""
    if hasattr(forma, "TShape"):
        return geo.caja_envolvente(forma)
    return forma.caja() if hasattr(forma, "caja") else None


def _contorno(puntos):
    """Los lados de afuera (pares de índices) de una cara dada como triángulos sueltos."""
    n = len(puntos) // 3 * 3
    _v, i = np.unique(np.round(puntos[:n], 4), axis=0, return_inverse=True)
    i = i.reshape(-1, 3)
    de = np.arange(n).reshape(-1, 3)
    pares = np.concatenate([np.sort(i[:, c], axis=1) for c in ([0, 1], [1, 2], [2, 0])])
    donde = np.concatenate([de[:, c] for c in ([0, 1], [1, 2], [2, 0])])
    _u, cual, veces = np.unique(pares, axis=0, return_index=True, return_counts=True)
    return donde[cual[veces == 1]]


def sin_mm_de_mas(texto):
    """Al escribir sobre el número marcado queda la unidad de la ventanita: en «1 cm mm» manda la que se escribió."""
    t = re.sub(r"(?<=[^\d\s.,)])\s*mm\s*$", "", texto.strip())
    return "" if t == "mm" else t           # borrado el número queda la unidad sola: eso no es «1 mm»


def numero(x, decimales=3):
    t = f"{round(float(x), decimales):.{decimales}f}".rstrip("0").rstrip(".")
    return "0" if t in ("-0", "") else t


class ErrorValor(ValueError):
    """Lo escrito en un campo de la tarjeta no sirve; `campo` es el que hay que marcar."""

    def __init__(self, campo, mensaje):
        super().__init__(mensaje)
        self.campo = campo


class _Dibujo(QWidget):
    """Lo tocado, su asa y los carteles, encima del visor; no recibe el mouse (lo atiende el control)."""

    def __init__(self, control):
        super().__init__(control.visor)
        self.control = control
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, _e):
        c = self.control
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        aviso, blanco = QColor(temas.color("aviso")), QColor(temas.color("texto"))
        if c.parte is not None and c.juntando is None:
            self._parte(p, c.parte["r"], c.matriz_de_la_vista())
        if c.juntando is not None and c.juntando["a"] is not None:
            self._parte(p, c.juntando["a"], None)
        if c.resalte is not None:
            self._parte(p, c.resalte, c.matriz_resalte)
        if c.fantasma is not None:
            q = [c.visor.proyectar(x) for x in c.fantasma]
            p.setPen(QPen(blanco, 1.5, Qt.DashLine))
            for a, b in zip(q[::2], q[1::2], strict=False):
                if a is not None and b is not None:
                    p.drawLine(a, b)
        asa = c.asas
        if asa:
            anillo = asa["arco"]
            if anillo:
                fondo = QColor(aviso)
                fondo.setAlpha(55)
                p.setPen(Qt.NoPen)
                p.setBrush(fondo)
                p.drawPolygon(QPolygonF(anillo))
            if asa["eje_linea"]:
                self._trazo(p, asa["eje_linea"], puntas=False, ancho=3)
            if anillo:
                self._trazo(p, anillo, puntas=False, ancho=4)
                for fin, antes in asa["puntas"]:
                    self._punta(p, fin, antes, 4)
            if asa["punto"] is not None:
                p.setPen(QPen(blanco, 3))
                p.setBrush(aviso)
                p.drawEllipse(asa["punto"], RADIO_PUNTO, RADIO_PUNTO)
        if c.flecha:
            self._trazo(p, list(c.flecha), punta_inicial=True, ancho=8)
        if c.linea:
            self._medida(p, c.linea)
        marcas = [] if c.juntando is None or c.juntando["a"] is None else [c.juntando["a"]["p"], c.marca]
        donde = [None if x is None else c.visor.proyectar(x) for x in marcas]
        if len(donde) == 2 and all(q is not None for q in donde):
            p.setPen(QPen(aviso, 3, Qt.DashLine))
            p.drawLine(*donde)
        for n, q in enumerate(donde, 1):       # 1: tu parte; 2: adónde va
            if q is None:
                continue
            p.setPen(QPen(blanco, 3))
            p.setBrush(aviso)
            p.drawEllipse(q, RADIO_PUNTO + 2, RADIO_PUNTO + 2)
            p.drawText(QRectF(q.x() - 12, q.y() - 12, 24, 24), Qt.AlignCenter, str(n))
        for texto, donde in c.carteles:
            fm = p.fontMetrics()
            caja = QRectF(donde.x(), donde.y(), fm.horizontalAdvance(texto) + 20, fm.height() + 10)
            p.setPen(QPen(QColor(temas.color("borde")), 1))
            p.setBrush(QColor(temas.color("flotante")))
            p.drawRoundedRect(caja, temas.RADIO_MEDIANO, temas.RADIO_MEDIANO)
            p.setPen(blanco)
            p.drawText(caja, Qt.AlignCenter, texto)

    def _parte(self, p, rasgo, m):
        """El punto naranja de una esquina o de un centro (lados y bordes los pinta la vista, como capas)."""
        if len(rasgo["dibujo"]) != 1:
            return
        x = rasgo["dibujo"][0]
        q = self.control.visor.proyectar(x if m is None else m[:3, :3] @ x + m[:3, 3])
        if q is not None:
            p.setPen(QPen(QColor(temas.color("texto")), 2))
            p.setBrush(QColor(temas.color("aviso")))
            p.drawEllipse(q, RADIO_PUNTO, RADIO_PUNTO)

    def _medida(self, p, puntos):
        """De donde se agarró (hueco, con su rayita) a donde está ahora ese punto (lleno)."""
        aviso, blanco = QColor(temas.color("aviso")), QColor(temas.color("texto"))
        p.setBrush(Qt.NoBrush)
        pespunte = QPen(aviso, 3, Qt.CustomDashLine, Qt.FlatCap)
        pespunte.setDashPattern([3, 2])      # en anchos de la línea: rayas de 9 px con 6 de hueco
        p.setPen(pespunte)
        p.drawPolyline(QPolygonF(puntos))
        p.setPen(QPen(aviso, 3))
        p.drawLine(puntos[0] - QPointF(0, 11), puntos[0] + QPointF(0, 11))
        p.setBrush(blanco)
        p.drawEllipse(puntos[0], 5, 5)
        p.setBrush(aviso)
        p.setPen(QPen(blanco, 2))
        for q in puntos[1:-1]:
            p.drawEllipse(q, 4, 4)
        p.drawEllipse(puntos[-1], 7, 7)

    def _trazo(self, p, puntos, punta_inicial=False, ancho=5, puntas=True):
        """Una línea naranja con borde blanco y punta de flecha (en las dos puntas: va y viene)."""
        aviso, blanco = QColor(temas.color("aviso")), QColor(temas.color("texto"))
        p.setBrush(Qt.NoBrush)
        for color, grosor in ((blanco, ancho + 3), (aviso, ancho)):
            p.setPen(QPen(color, grosor, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline(QPolygonF(puntos))
        if puntas:
            self._punta(p, puntos[-1], puntos[-2], ancho)
            if punta_inicial:
                self._punta(p, puntos[0], puntos[1], ancho)

    def _punta(self, p, fin, antes, ancho):
        d = fin - antes
        largo = math.hypot(d.x(), d.y()) or 1.0
        u = d / largo
        t = QPointF(-u.y(), u.x())
        p.setPen(QPen(QColor(temas.color("texto")), 2))
        p.setBrush(QColor(temas.color("aviso")))
        p.drawPolygon(QPolygonF([fin + u * 13, fin - u * 4 + t * (ancho + 4), fin - u * 4 - t * (ancho + 4)]))


class ControlMoverFacil(QObject):
    def __init__(self, panel, ids=(), comp=None):
        super().__init__(panel)
        self.panel, self.visor, self.ctx = panel, panel.visor, panel.ctx
        self.estado = self.pieza = None
        self.grupo, self.comp = [], None       # los cuerpos a la vista que se mueven y el componente, si es uno entero
        self.todos = []                        # esos y los ocultos que van con ellos: los que guarda el paso
        self.tocado_grupo = self.a_mano = False   # ya se tocó el componente una vez / se eligió en el menú
        self.piezas = {}
        self.pos = np.zeros(6)                 # (dx, dy, dz, rx, ry, rz)
        self.lados = dict.fromkeys(LADOS, 0)   # el lado que dice la etiqueta de cada campo: 1, −1 o 0 (en cero)
        self.parte = None                      # lo tocado y con asa: {"tipo", "r", "lugar", "eje"} (coordenadas del modelo)
        self.eje_giro, self.girado = 2, 0.0    # el último eje del mundo con que se giró y cuánto va del giro en curso
        self._eje_en_curso = None
        self.juntando = self.previa = self.marca = None   # el paso de «Llevar a…», cómo quedaría y dónde va el «2»
        self.union = None                      # (punto, eje, clase[, cuánto se subió]) de lo último que se juntó
        self._ancla = None                     # del último giro: (pose que quedó, de la que se partió, clavo, eje, total)
        self.girada_en = None                  # la pose que dejó el último giro: mientras siga ahí, vale su aviso
        self._cama = (None, "")                # el aviso ya calculado, por pieza y pose
        self._recorrido = (None, None)         # hasta dónde entra en el agujero lo que se está mirando con «Llevar a…»
        self.aviso_cama = ""                   # «Pasa la cama» o «Quedó en el aire», con «Apoyar» al lado
        self.fija = None                       # al editar un paso, su pieza
        self.resalte, self.matriz_resalte = None, None    # la parte que se va a tocar y dónde está
        self._rasgos, self._indices, self._tablas, self._contornos = {}, {}, {}, {}
        self.direccion = np.array([1.0, 0.0])  # hacia dónde se corrió por última vez (la medida escrita va para ahí)
        self.modo = "plano"                    # qué muestra la medida: plano | altura | giro | lado
        self.copiar, self._corrido_copia = False, None
        self.cartel, self.carteles, self.guias, self.asas = "", [], [], None
        self.tocado = False                    # ya se tocó algo: el renglón de ayuda se va
        self.historia = []                     # cómo estaba antes de cada gesto, para «↶» y Ctrl+Z
        self.fantasma = None                   # puntas de los bordes punteados de adónde va (o de donde estaba)
        self.medida = None                     # del último arrastre: {"inicio", "punto", "ejes": [[eje, lado]], "quedo"}
        self.linea = self.flecha = None        # en pantalla: la línea de la medida y la flecha de subir
        self._drag = self._original = None
        self.olvidar = QTimer(self, singleShot=True, interval=4000)    # lo que se dijo de un gesto no queda suelto
        self.olvidar.timeout.connect(self._olvidar)
        self.preparador = QTimer(self, interval=0)
        self.preparador.timeout.connect(self._preparar_un_rato)
        self.dibujo = _Dibujo(self)
        self.dibujo.show()
        self._tarjeta_vista = None
        self.lugar_barra = None        # se elige al tomar la pieza y no se mueve entre clics ni al arrastrar
        self._armar_barra()
        self.boton_otro = QToolButton(self.visor, objectName="boton_otro_eje", text="Otro eje", focusPolicy=Qt.NoFocus,
                                      toolTip="Girar sobre otro eje por el mismo punto")
        self.boton_otro.setAccessibleName(self.boton_otro.toolTip())
        self.boton_otro.clicked.connect(lambda _=False: self.otro_eje())
        self.boton_apoyar_aviso = QToolButton(self.visor, objectName="boton_apoyar_aviso", text="Apoyar",
                                              focusPolicy=Qt.NoFocus, toolTip="Apoyar: llevarla a la cama")
        self.boton_apoyar_aviso.setAccessibleName(self.boton_apoyar_aviso.toolTip())
        self.boton_apoyar_aviso.clicked.connect(lambda _=False: self.gesto(self.apoyar))
        self.boton_otro.hide()
        self.boton_apoyar_aviso.hide()
        self.visor.installEventFilter(self)
        panel.installEventFilter(self)         # la tarjeta se acomoda después de abrir: los botones se corren con ella
        self.visor.camara_cambiada.connect(self.refrescar)
        self.visor.set_filtro(None)            # los clics son del control: sin resaltes en el lugar viejo
        for clave in CLAVES:
            panel.widgets[clave].editingFinished.connect(self.completar)
        self.cargar()
        # al editar un paso, sus piezas ocultas siguen siendo del paso
        ids = [i for i in ids if i in (self.estado.cuerpos if self.ctx.op else self.piezas)]
        if not any(i in self.piezas for i in ids):
            ids = []
        if comp in self.estado.componentes and any(i in self.piezas for i in self._del_componente(comp)):
            self.elegir(None, comp=comp)
        elif len(ids) > 1:
            self.elegir(ids[0], ids=ids)
        elif ids:
            self.elegir(ids[0])
        else:
            self.refrescar()

    # ------------------------------------------------------------ piezas
    def cargar(self):
        """Las piezas a la vista, con la malla que ya dibuja el visor (sin volver a teselar)."""
        self.estado, self.piezas, self._rasgos, self._indices = self.ctx.estado, {}, {}, {}
        self._contornos = {}
        self._tablas, self.parte, self.resalte = {}, None, None
        self._a_medias, self._por_preparar, self._mirada = {}, [], None
        self._mallas = {m["id"]: m["v"] for m in self.visor._mallas if len(m["v"])}
        self._aristas = {m["id"]: m["seg"] for m in self.visor._mallas if len(m["seg"])}
        for ident in self._mallas:
            self.piezas[ident] = None          # se preparan cuando hacen falta
        # B-2645: las de muchas caras se preparan de a ratos apenas se abre, así la primera mirada no frena la ventana
        formas = {i: getattr(self.estado.cuerpos.get(i), "forma", None) for i in self._mallas}
        self._por_preparar = [i for i, f in formas.items() if hasattr(f, "TShape") and len(geo.caras(f)) > CARAS_DE_A_RATOS]
        if self._por_preparar:
            self.preparador.start()
        if self.pieza:
            if any(i in self._mallas for i in self.todos):
                self._armar_grupo(self.todos, self.comp)
            else:
                self.pieza = None

    def preparar(self, ident):
        if self.piezas[ident] is None:
            c = self.estado.cuerpos[ident]
            self.piezas[ident] = mf.Pieza(ident, c.nombre, self._mallas[ident], _caja_de(c.forma),
                                          getattr(c, "tipo", "solido") != "superficie")
            if hasattr(c.forma, "TShape"):
                self.piezas[ident].poner_cilindros(mj.cilindros(c.forma))
        return self.piezas[ident]

    def _pasos_de_preparar(self, ident):
        """Lo caro de mirar una pieza por primera vez, en partes: cada `yield` deja atender la ventana."""
        v = self.visor
        self.preparar(ident)
        yield
        tris = v._datos_pick(ident)[1]
        yield
        if len(tris):             # el árbol de rayos se arma con el primer rayo
            primer_rayo_triangulos(np.zeros(3), np.array((0.0, 0, 1)), tris, v._pick, ("bvh", id(v._formas[ident])))
            yield
        yield from v.armar_aristas(ident)
        yield from self._armar_rasgos(ident)

    def _preparar_un_rato(self):
        """Unos milisegundos de preparación por vuelta. Vía rápida (B-453): si algo falla, se deja esa pieza y se arma
        al mirarla, como siempre."""
        fin = time.perf_counter() + 0.03
        while self._por_preparar and time.perf_counter() < fin:
            ident = self._por_preparar[0]
            if ident not in self._a_medias:
                self._a_medias[ident] = self._pasos_de_preparar(ident)
            try:
                next(self._a_medias[ident])
            except Exception:  # noqa: BLE001 — terminó, o falló y queda para el camino normal
                del self._por_preparar[0], self._a_medias[ident]
        if not self._por_preparar:
            self.preparador.stop()
            if self._mirada is not None and self._drag is None:
                pos, self._mirada = self._mirada, None
                self.pasar(pos)

    # ------------------------------------------------------------ qué se mueve
    def componente_de(self, ident):
        """El componente de ese cuerpo, o None si está suelto."""
        comp = self.estado.cuerpos[ident].componente
        return comp if comp in self.estado.componentes else None

    def _del_componente(self, comp):
        """Los cuerpos que se mueven con el componente (él y los de adentro), también los ocultos."""
        comps = familia(self.estado, comp)
        return [i for i, c in self.estado.cuerpos.items() if c.componente in comps]

    def _armar_grupo(self, ids, comp=None):
        """Lo que se mueve: una pieza, varias elegidas o un componente, como si fuera una sola."""
        self.todos, self.comp = self._del_componente(comp) if comp else [i for i in ids if i in self.estado.cuerpos], comp
        self.grupo = [i for i in ids if i in self._mallas]
        if comp is None and len(self.todos) == 1:
            self.pieza = self.preparar(self.grupo[0])
            return
        cajas = [_caja_de(self.estado.cuerpos[i].forma) for i in self.todos]
        cajas = [(np.array(c[0]), np.array(c[1])) for c in cajas if c is not None]
        propias = [self.preparar(i) for i in self.grupo]
        mn, mx = np.min([p.mn for p in propias], axis=0), np.max([p.mx for p in propias], axis=0)
        nombre = self.estado.componentes[comp]["nombre"] if comp else f"{len(self.grupo)} piezas"
        self.pieza = mf.Pieza(self.grupo[0], nombre, tuple(self._mallas[i] for i in self.grupo), (mn, mx),
                              all(p.cerrada for p in propias))
        self.pieza.poner_cilindros([(c["p"], c["u"], c["r"], c["hueco"], *c["t"]) for p in propias for c in p.cilindros])
        # «Mover» gira alrededor del promedio de los centros de las cajas: con el mismo, lo visto es lo que se guarda
        self.pieza.centro = np.mean([(a + b) / 2 for a, b in cajas], axis=0)

    def otras(self):
        """Contra qué se frena e imanta: las demás piezas y, al copiar, la original."""
        r = [self.preparar(i) for i in self.piezas if i not in self.grupo]
        return [*r, self.pieza] if self.copiar else r

    def editar(self, op):
        """Doble clic en el historial: lo que movió ese paso, donde lo había dejado. No se cambia de pieza."""
        self.fija = op.p["componentes"][0] if op.p["componentes"] else op.p["cuerpos"][0]    # aunque esté oculta
        if self.pieza is None:
            return
        pos = np.array([self.ctx.evaluar(op.p[k]) for k in ("dx", "dy", "dz")]
                       + [self.ctx.evaluar(op.p[k], ANGULO) % 360 for k in ("rx", "ry", "rz")], float)
        self.copiar = bool(op.p["copiar"])
        self.boton_copiar.setChecked(self.copiar)
        self.boton_copiar.setEnabled(False)
        self.escribir(pos)
        self.inicio = self._foto()

    def elegir(self, ident, solo=False, comp=None, ids=None):
        """Toma `ident`: si está en un componente, se mueve el componente entero (salvo `solo`). `comp` o `ids` dicen
        derecho qué grupo."""
        if comp is None and ids is None and not solo:
            comp = self.componente_de(ident)
        if comp is not None:
            ids = [i for i in self._del_componente(comp) if i in self._mallas]
        self._armar_grupo(ids or [ident], comp)
        self.tocado_grupo = False
        self.pos, self.direccion, self.modo = np.zeros(6), np.array([1.0, 0.0]), "plano"
        self.eje_giro, self.girado, self._eje_en_curso = 2, 0.0, None
        self.parte = self.union = self._ancla = self.girada_en = self.medida = None
        self.salir_de_juntar()
        self.copiar, self._corrido_copia, self.cartel, self.guias = False, None, "", []
        self.boton_copiar.setChecked(False)
        self.historia, self.inicio = [], self._foto()
        self.escribir(self.pos)

    def texto_mover(self):
        """Lo que dice el botón «Mover: …»."""
        if self.comp is not None:
            nombre = self.estado.componentes[self.comp]["nombre"]
            que = nombre if len(nombre) <= 14 else "El conjunto"        # el nombre real, si entra
        else:
            que = f"{len(self.grupo)} piezas" if len(self.grupo) > 1 else "La pieza"
        return f"Mover: {que} ▾"

    def abrir_que(self):
        """El menú «Mover: …»: qué se mueve y las dos puertas a otras herramientas."""
        if not self.aplicar_lo_escrito():
            return
        self.armar_menu_que()
        self.menu_que.popup(self.boton_que.mapToGlobal(QPoint(0, -self.menu_que.sizeHint().height())))

    def armar_menu_que(self):
        quieta = self.fija is None and not self.pendiente()
        primero = self.grupo[0]
        comp = self.componente_de(primero)
        movido = "estás editando un paso" if self.fija is not None else "primero aceptá o deshacé lo movido"
        cara = self._cara_tocada()
        boceto = self._boceto_de(primero)
        self.menu_que.clear()
        if not quieta and self.fija is None:        # todo gris sin explicación parecía roto
            self.menu_que.addAction("No disponible: aceptá o deshacé lo movido").setEnabled(False)
        elif not quieta:
            self.menu_que.addAction("No disponible: estás editando un paso").setEnabled(False)
        for texto, ayuda, motivo, hacer in (
                ("La pieza", "Mover solo esta pieza", "" if quieta else movido,
                 lambda: self.elegir(primero, solo=True)),
                ("El conjunto", "Mover todas las piezas que van juntas",
                 "esta pieza no está en un conjunto" if comp is None else "" if quieta else movido,
                 lambda: self._elegir_conjunto(primero, comp)),
                ("Solo este lado", "Abre Pulsar/tirar con el lado tocado: la pieza se estira",
                 "primero tocá un lado plano" if cara is None else "" if quieta else movido,
                 lambda: self._abrir_pulsar(cara)),
                ("El dibujo", "Abre el dibujo de esta pieza con su herramienta de mover",
                 "esta pieza no salió de un dibujo" if boceto is None else "" if quieta else movido,
                 lambda: self._abrir_dibujo(boceto))):
            a = self.menu_que.addAction(texto)
            a.setEnabled(not motivo)
            a.setToolTip(f"No disponible: {motivo}" if motivo else ayuda)
            a.triggered.connect(lambda _=False, h=hacer: h())

    def _elegir_conjunto(self, ident, comp):
        self.elegir(ident, comp=comp)
        self.tocado_grupo = False
        self.a_mano = True                     # elegido en el menú: tocar otra vez ya no lo achica

    def _cara_tocada(self):
        """(cuerpo, cara) del lado tocado, si es una cara plana de verdad (no de la caja ni de una malla)."""
        if self.parte is None or self.parte["tipo"] != "lado":
            return None
        return self.parte["r"].get("cara_de")

    def _abrir_pulsar(self, cara_de):
        """«Solo este lado» es otra herramienta: se cierra esta (sin nada pendiente) y se abre Pulsar/tirar."""
        ident, i = cara_de
        ref = self.visor._referencia(ident, self.visor._datos_pick(ident)[0][i])
        ventana, panel, estado = self.ctx.ventana, self.panel, self.estado

        from .comandos import CATALOGO        # acá: los comandos importan este módulo

        def abrir():
            panel.cancelar()
            ventana.ejecutar_comando(CATALOGO["pulsar_tirar"](), valores={"objetos": hits([ref], estado)})
        QTimer.singleShot(0, abrir)            # después de que el menú se cierre: esto destruye la barra

    def _boceto_de(self, ident):
        """El id del dibujo del que salió la pieza, siguiendo de qué pasos depende; None si no salió de ninguno."""
        pasos = {o.id: o for o in self.ctx.doc.operaciones}
        cola, vistos = [self.estado.cuerpos[ident].op_id], set()
        while cola:
            op = pasos.get(cola.pop(0))
            if op is None or op.id in vistos:
                continue
            if isinstance(op, OpBoceto):
                return op.id
            vistos.add(op.id)
            cola += sorted(op.dependencias())
        return None

    def _abrir_dibujo(self, boceto):
        ventana, panel = self.ctx.ventana, self.panel

        def abrir():
            panel.cancelar()
            ventana.editar_operacion(boceto)
            ventana.modo_boceto.herramienta("mover")
        QTimer.singleShot(0, abrir)

    def movida(self):
        return bool(np.any(np.abs(self.pos[:3]) > 1e-6) or np.any(np.abs((self.pos[3:] + 180) % 360 - 180) > 1e-6))

    def _olvidar(self):
        if self.visor is None or self._drag is not None or self.juntando is not None:
            return
        self.cartel, self.guias = "", []
        self.refrescar()

    def _reacomodar(self):
        """Cambió el tamaño de la vista: la barra vuelve a elegir lugar."""
        self.lugar_barra = None
        self.refrescar()

    def pendiente(self):
        return self.pieza is not None and (self.copiar or self.movida())

    def altura(self, pos):
        """De la cama a lo más bajo de la pieza puesta en `pos`."""
        return float(mf.caja(self.pieza, pos)[0][2])

    def piso(self):
        """Lo más abajo que puede quedar: la cama, o donde ya estaba si venía más abajo."""
        return min(0.0, float(self.pieza.mn[2]))

    def suelo(self):
        """El piso al arrastrar o escribir una distancia: la que un giro dejó pasando la cama no salta sola."""
        return min(self.piso(), self.altura(self.pos))

    # ------------------------------------------------------------ valores ↔ tarjeta
    def escribir(self, pos):
        """Pone la posición en los campos de la tarjeta y redibuja."""
        for caja in self.cajas:
            caja.setModified(False)
        self.pos = np.array(pos, float)
        self.pos[3:] %= 360
        if self.juntando is None:
            self.resalte = None          # lo resaltado quedaba pintado en el lugar viejo
        if self.pieza is None:
            return
        self.panel.set_valores(self.textos(self.pos, CLAVES))
        self.refrescar()

    def textos(self, pos, claves):
        """Lo que va en esos campos para `pos`; de paso anota el lado de cada etiqueta."""
        rx, ry, rz = signado(pos[3:])
        valores = {"dx": pos[0], "dy": pos[1], "altura": self.altura(pos), "giro": rz, "rx": rx, "ry": ry}
        r = {}
        for k in claves:
            texto = numero(valores[k], 1 if UNIDAD[k] == "deg" else 3)
            if k in LADOS:
                self.lados[k] = 0 if texto == "0" else -1 if texto.startswith("-") else 1
                texto = texto.lstrip("-")
            r[k] = f"{texto} {UNIDAD[k]}"
        return r

    def etiqueta(self, clave):
        return LADOS[clave][self.lados[clave]]

    def leer(self, v):
        """Posición que dicen los campos. Lanza ErrorExpresion, o ErrorValor con el campo y el motivo."""
        # lo que no se tocó vale exacto (la tarjeta muestra redondeado): al girar desde la tarjeta, el centro no se mueve
        dx, dy, altura = (None if v.get(k) == f"{numero(abs(x) if k in LADOS else x, 3)} mm"
                          else self.ctx.evaluar(v.get(k) or "", LONGITUD)
                          for k, x in zip(CLAVES[:3], (*self.pos[:2], self.altura(self.pos)), strict=True))
        rz, rx, ry = (self.ctx.evaluar(v.get(k) or "", ANGULO) for k in CLAVES[3:])
        lado = {k: self.lados[k] or 1 for k in LADOS}      # «29» con «a la izquierda» es −29
        dx, dy = (float(self.pos[i]) if x is None else x * lado[k] for i, (k, x) in enumerate((("dx", dx), ("dy", dy))))
        rz, rx, ry = rz * lado["giro"], rx * lado["rx"], ry * lado["ry"]
        # la tarjeta muestra un decimal: si el texto es el que puso ella, vale el ángulo entero
        rz, rx, ry = (actual if v.get(k) == f"{numero(abs(signado(actual)), 1)} deg" else escrito
                      for k, escrito, actual in zip(CLAVES[3:], (rz, rx, ry), self.pos[[5, 3, 4]], strict=True))
        for k, x in zip(CLAVES, (dx, dy, altura or 0.0, rz, rx, ry), strict=True):
            if not (math.isfinite(x) and abs(x) <= TOPE_MM):
                raise ErrorValor(k, MUY_GRANDE)
        if altura is not None and altura < self.suelo() - 2e-3:
            raise ErrorValor("altura", BAJO_LA_CAMA)
        pos = np.array([dx, dy, 0.0, rx % 360, ry % 360, rz % 360])
        pos[2] = self.pos[2] if altura is None else altura - self.altura(pos)
        return pos

    def giro_cambiado(self, pos):
        """El eje cuyo giro difiere del actual, o None."""
        dif = np.abs((pos[3:] - self.pos[3:] + 180) % 360 - 180)
        return int(np.argmax(dif)) if dif.max() > 0.006 else None

    def completar(self):
        """Al salir de un campo (o con Enter) se aplica lo escrito y queda con su unidad («20» → «20 mm»). Si está mal,
        no se toca."""
        if self.pieza is None or self.visor is None or self.panel.cerrando:
            return
        for clave in CLAVES:
            self.panel.widgets[clave].setModified(False)
        self.panel._calcular_previa()
        try:
            pos = self.leer(self.panel.valores)
        except (ValueError, ErrorExpresion):
            return
        if np.allclose(pos, self.pos, atol=0.01):
            self.escribir(self.pos)

    # ------------------------------------------------------------ choques
    def choca_con(self, pos, ignorar=()):
        """La primera pieza en la que quedaría metida, o None."""
        for o in self.otras():
            if o.id not in ignorar and mf.chocan(self.pieza, pos, o):
                return o
        return None

    def _encimadas(self):
        """En las que ya está metida: de esas se puede salir sin que frenen."""
        return {o.id for o in self.otras() if mf.chocan(self.pieza, self.pos, o)}

    def _frenar(self, meta, ignorar):
        if not self.boton_frenar.isChecked():
            return meta, None
        return mf.frenar(self.pieza, self.pos, meta, [o for o in self.otras() if o.id not in ignorar])

    def mover_a(self, meta, ejes, iman=True, ignorar=(), bajar=False):
        """Lleva la pieza hacia `meta`, con imanes en `ejes` y freno al tocar. `bajar`: la cama la sostiene como un imán y,
        tirando más, pasa."""
        meta, hallados, self.union = np.array(meta, float), [], None
        if iman:
            umbral = IMAN_PX / self.visor.px_por_mm()
            mn, mx = mf.caja(self.pieza, meta)
            corr, hallados = mf.imanes(mn, mx, [(o.nombre, o.mn, o.mx) for o in self.otras()], umbral, ejes)
            agujero = mf.iman_de_agujero(self.pieza, meta, self.otras(), umbral, ejes)
            if agujero:             # el eje de un agujero donde entra gana a los bordes y las caras de las cajas
                falta, cruzan, nombre = agujero
                hallados = [h for h in hallados if h[0] not in cruzan]
                corr[cruzan] = falta[cruzan]
                hallados += [(e, None, f"centro de {nombre}", nombre) for e in cruzan]
            meta[:3] += corr
        falta = self.piso() - self.altura(meta)
        if not bajar:
            meta[2] += max(0.0, self.suelo() - self.altura(meta))
        elif iman and abs(falta) <= 2 * IMAN_PX / self.visor.px_por_mm():
            meta[2] += falta
        pos, freno = self._frenar(meta, ignorar)
        if bajar and self.altura(pos) < self.piso() - 1e-3:
            self.girada_en = pos.copy()                    # «Pasa la cama» y «Apoyar», como al girar
        self.cartel = self._que_quedo(pos, [(t, n) for eje, _c, t, n in hallados if abs(pos[eje] - meta[eje]) < 1e-3], freno)
        # de lo que el arrastre no movió no hay guía: caía justo encima de la línea de medida
        quieto = self._drag["inicio"] if self._drag else None
        self.guias = [(eje, c, n) for eje, c, _t, n in hallados if c is not None and abs(pos[eje] - meta[eje]) < 1e-3
                      and (quieto is None or abs(pos[eje] - quieto[eje]) > 1e-6)]
        self.escribir(pos)

    def _que_quedo(self, pos, hallados, freno):
        """El cartel del imán: «Pegada a» es solo lo que de verdad toca; dos lados al ras son «Parejas» y lo demás queda
        «Alineada con»."""
        toca = {o.nombre for o in self.otras() if mf.se_tocan(self.pieza, pos, o)}
        pegada = [t for t, n in hallados if t == "la cama" or n in toca and t.startswith("cara")]
        parejas = [t for t, _n in hallados if t not in pegada and t.startswith("borde de ")]
        alineada = [t for t, _n in hallados if t not in pegada and t not in parejas]
        if freno is not None and not any(freno.nombre in t for t in pegada):
            pegada.insert(0, f"cara de {freno.nombre}")
        partes = [f"{verbo} {' y '.join(dict.fromkeys(t))}" for verbo, t in (
            ("Pegada a:", pegada), ("Parejas:", parejas), ("Alineada con:", alineada)) if t]
        return " · ".join(partes)

    # ------------------------------------------------------------ botones
    def centro(self):
        """El centro de giro, en el mundo: un punto fijo de la pieza (`mf.matriz` lleva `pieza.centro` ahí). No el medio
        de su caja, que en una pieza despareja se corre al girar y arrastraba el eje."""
        return self.pieza.centro + self.pos[:3]

    def girar(self, grados, punto=None, u=None, ignorar=None, frenar=True):
        """Gira `grados` sobre el eje (`punto`, `u`) del mundo. Sin ellos: el de lo tocado; sin nada tocado, recién
        juntada gira sobre la unión y, si no, sobre el vertical que pasa por su centro. Es solo un giro: la pieza no
        sube ni baja sola, aunque pase la cama. False si no hay lugar."""
        if self.pieza is None:
            return False
        if u is None and self.parte is not None:
            punto, u = self.eje_de_la_parte()
        if u is None and self.union is not None:
            punto, u = self.union[:2]
        elif u is None:
            punto, u = self.centro(), EJES[self.eje_giro]
        else:
            self.union = None
        punto, u = np.array(punto, float), np.array(u, float)
        self.empezar_giro(u)
        self.eje_giro = int(np.argmax(np.abs(u)))
        # mientras solo se gire sobre lo mismo se cuenta desde donde se empezó: volver a 0° la deja exacta
        base, total = self.pos.copy(), grados
        if self._ancla is not None:
            quedo, de, clavo, eje, antes = self._ancla
            if np.allclose(quedo, self.pos, atol=1e-6) and np.allclose(clavo, punto, atol=1e-4) and np.allclose(eje, u):
                base, total = de, antes + grados
        girado = total % 360
        meta = base.copy() if min(girado, 360 - girado) < 1e-9 else mf.girar_sobre(self.pieza, base, punto, u, girado)
        ignorar = self._encimadas() if ignorar is None else ignorar
        otras = [o for o in self.otras() if o.id not in ignorar]
        otra = (mf.giro_libre(self.pieza, self.pos, punto, u, grados, otras)
                or next((o for o in otras if mf.chocan(self.pieza, meta, o)), None))
        if otra is not None and frenar and self.boton_frenar.isChecked():
            self.cartel = f"No hay lugar para girar: chocaría con {otra.nombre}. Correla un poco."
            self.refrescar()
            return False
        self.girado = girado
        self.cartel = f"Quedó metida en {otra.nombre}" if otra is not None else ""
        self._ancla = (meta.copy(), base, punto, u, total)
        self.guias = []
        self.girada_en = meta.copy()
        self.escribir(meta)
        return True

    def _aviso_de_la_cama(self):
        """«Pasa la cama» o «Quedó en el aire» si así la dejó el último giro; si no, nada."""
        if self.girada_en is None or not np.allclose((self.pos - self.girada_en + 180) % 360 - 180, 0, atol=1e-4):
            return ""
        clave = (self.pieza.id, self.pos.tobytes())
        if self._cama[0] != clave:      # mirar si algo la sostiene cuesta: no en cada redibujado
            self._cama = clave, self._que_le_pasa()
        return self._cama[1]

    def _que_le_pasa(self):
        altura = self.altura(self.pos)
        if altura < min(0.0, float(self.pieza.mn[2])) - 1e-3:
            return "Pasa la cama"
        abajo = self.pos - (0, 0, 0.05, 0, 0, 0)
        if altura > mf.CERCA and not any(mf.chocan(self.pieza, abajo, o) for o in self.otras()):
            return "Quedó en el aire"
        return ""

    def otro_eje(self):
        """La esquina tocada gira sobre el eje que sigue."""
        if not self.aplicar_lo_escrito():
            return
        if self.parte is None or not self.parte.get("otro"):
            return
        self.parte["eje"] = EJES[(int(np.argmax(np.abs(self.parte["eje"]))) + 1) % 3]
        self.girado, self._ancla, self._eje_en_curso, self.cartel = 0.0, None, None, ""
        self.refrescar()

    def girar_90(self):
        """El botón: sin nada tocado ni unión, sobre la cama (no sobre el último eje usado)."""
        if self.parte is None and self.union is None:
            self.eje_giro = 2
        return self.girar(90)

    def empezar_giro(self, u):
        """La medida pasa a contar lo girado alrededor de `u`; después de otra cosa (arrastrar, subir, otro eje) la
        cuenta empieza de cero."""
        clave = tuple(np.round(u, 3) + 0.0)
        if self.modo != "giro" or self._eje_en_curso != clave:
            self.girado = 0.0
        self.modo, self._eje_en_curso = "giro", clave

    def apoyar(self):
        if self.pieza is None:
            return
        meta = self.pos.copy()
        antes = self.altura(self.pos)
        meta[2] -= antes
        pos, freno = self._frenar(meta, self._encimadas())
        self.modo, self.guias, self.union, self.parte = "altura", [], None, None
        self.cartel = (f"Quedó apoyada sobre {freno.nombre}" if freno is not None
                       else "Ya estaba apoyada en la cama" if abs(antes) < 1e-6 else "Apoyada en la cama")
        self.escribir(pos)

    def poner_copia(self, si):
        if self.pieza is None or si == self.copiar:
            return
        self.copiar, self.cartel, self.guias, self.modo = si, "", [], "plano"
        self.boton_copiar.setChecked(si)
        if si and (not self.movida() or mf.chocan(self.pieza, self.pos, self.pieza, -mf.CERCA)):
            # la copia sale al lado, a 5 mm: nunca encima de la original ni pegada
            mn, mx = mf.caja(self.pieza, self.pos)
            lados = [(0, self.pieza.mx[0] + 5 - mn[0]), (0, self.pieza.mn[0] - 5 - mx[0]),
                     (1, self.pieza.mx[1] + 5 - mn[1]), (1, self.pieza.mn[1] - 5 - mx[1])]
            metas = []
            for eje, corre in lados:
                meta = self.pos.copy()
                meta[eje] += corre
                metas.append(meta)
            libre = min(metas, key=lambda p: (self.choca_con(p) is not None, self._tapada(p)))
            self._corrido_copia = (libre, self.pos.copy())
            self.cartel = "Copia hecha: arrastrala"
            self.escribir(libre)
            return
        if not si and self._corrido_copia is not None and np.allclose(self.pos, self._corrido_copia[0]):
            self.escribir(self._corrido_copia[1])
        self.refrescar()

    def _tapada(self, pos):
        """Cuánto quedaría sin verse (fuera de la vista o bajo algo flotante) puesta en `pos`, en píxeles."""
        mn, mx = mf.caja(self.pieza, pos)
        r = self._en_pantalla([(x, y, z) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])],
                              self.visor.matriz_mvp())
        if r is None:
            return math.inf
        area = lambda c: 0 if c.isEmpty() else c.width() * c.height()  # noqa: E731
        return area(r) - area(r.intersected(self.visor.rect())) + sum(area(r.intersected(c)) for c in self._cubierto())

    def para_unir(self):
        """(id de la pieza que toca, "") o (None, motivo)."""
        if self.fija is not None:
            return None, "estás editando un paso"
        if self.pieza is None:
            return None, "tocá una pieza primero"
        if len(self.grupo) > 1 or self.comp is not None:
            return None, "se une de a una pieza suelta"
        solido = lambda i: getattr(self.estado.cuerpos[i], "tipo", "solido") == "solido"  # noqa: E731
        for o in self.otras():
            if mf.se_tocan(self.pieza, self.pos, o):
                if not (solido(o.id) and solido(self.pieza.id)):
                    return None, "solo se unen piezas sólidas"
                return o.id, ""
        return None, "no toca ninguna otra pieza"

    def unir(self):
        if not self.aplicar_lo_escrito():
            return
        otra, _motivo = self.para_unir()
        if otra is None:
            return
        if self.pieza.es_caja or self.piezas[otra].es_caja:      # las cajas se tocan; las formas de verdad, quizá no
            forma = geo.transformar(self.estado.cuerpos[self.pieza.id].forma, mf.matriz(self.pieza, self.pos))
            if consultas.distancia(forma, self.estado.cuerpos[otra].forma) > mf.CERCA:
                self.cartel = "No se pueden unir: no llegan a tocarse"
                self.refrescar()
                return
        self.panel.valores["unir"] = otra
        self.panel.aceptar()
        if not self.panel.cerrando:
            self.panel.valores.pop("unir", None)

    # ------------------------------------------------------------ juntar
    def juntar(self, si=True):
        """Entra (o sale) de «Llevar a…»: dos toques, primero en tu pieza y después en el destino. Con algo ya tocado,
        esa es tu parte y falta solo el destino."""
        if not si or self.pieza is None:
            return self.salir_de_juntar()
        if not self.aplicar_lo_escrito():
            return self.boton_juntar.setChecked(False)
        a = None if self.parte is None else _puesta(self.parte["r"], mf.matriz(self.pieza, self.pos))
        self.tocar_parte(None)
        self.juntando, self.previa, self.marca = {"a": a}, None, None
        self.tocado, self.cartel, self.guias = True, "", []
        self.boton_juntar.setChecked(True)
        self.visor.setFocus()
        self.refrescar()

    def salir_de_juntar(self):
        self._recorrido = (None, None)
        activo, self.juntando, self.previa, self.resalte, self.marca = self.juntando, None, None, None, None
        if hasattr(self, "boton_juntar"):
            self.boton_juntar.setChecked(False)
        if activo is not None:
            self.cartel = ""
            self.refrescar()

    def rasgos_de(self, ident):
        """(puntos, [(línea)], caras) de una pieza donde está en el modelo; de una malla, los de su caja."""
        if ident not in self._rasgos:
            for _ in self._armar_rasgos(ident):
                pass
        return self._rasgos[ident]

    def _armar_rasgos(self, ident):
        if ident not in self._rasgos:
            forma = self.estado.cuerpos[ident].forma
            if not hasattr(forma, "TShape"):
                p = self.preparar(ident)
                self._rasgos[ident] = mj.de_caja(p.mn, p.mx)
            else:
                aristas, polis, _vertices, pts = self.visor._datos_aristas(ident)
                puntos, lineas = [mj.de_vertice(p) for p in pts], []
                for k, (arista, poli) in enumerate(zip(aristas, polis, strict=True)):
                    if k % 500 == 499:
                        yield
                    if len(poli) < 2:
                        continue
                    nuevos, linea = mj.de_arista(arista, poli)
                    puntos += nuevos
                    lineas += [linea] if linea else []
                caras, tris, indice = self.visor._datos_pick(ident)
                planas = _Caras(ident, caras, tris, indice)
                for i, cara in enumerate(caras):
                    if i % 200 == 199:
                        yield
                    if mj.es_plana(cara):
                        c = planas[i]
                        puntos.append(mj.rasgo("punto", c["p"], c["d"], "El centro de esta cara") | {"cara": c["dibujo"]})
                yield
                # el vértice donde un círculo cierra sobre sí mismo no es una esquina
                cierres = [r["dibujo"][0] for r in lineas
                           if r["redondo"] and np.linalg.norm(r["dibujo"][0] - r["dibujo"][-1]) < 1e-3]
                for r, si in zip(puntos, _cerca_de(puntos, cierres), strict=True):
                    if si and r["texto"] == "Esta esquina":
                        r["costura"] = True
                partes = [*puntos, *lineas]
                de_agujero = []
                centros = mj.centros_de_agujeros(caras)
                yield
                for r, si in zip(partes, _cerca_de(partes, centros), strict=True):
                    if si and r["texto"] in ("El centro de este círculo", "Este círculo"):
                        r["agujero"] = True
                        if r["clase"] == "punto":
                            r["texto"] = "El centro del agujero"
                            de_agujero.append(r)
                _poner_ejes(de_agujero, [x for x in lineas if x["redondo"]])
                self._rasgos[ident] = (puntos, lineas, planas)

    def _agujero_bajo(self, pos, pieza):
        """El centro del agujero dentro de cuyo borde está el cursor (aunque ahí no haya pieza que tocar), o None."""
        ident, m = pieza
        m = np.identity(4) if m is None else m
        huecos = [r for r in self.rasgos_de(ident)[1] if r.get("agujero")]
        if not huecos:
            return None
        # todos los bordes proyectados de una vez, y solo se mira de cerca el que tiene el cursor dentro de su caja: de a
        # un punto, con cientos de agujeros cada movimiento del mouse tardaba segundos
        largos = [len(r["dibujo"]) for r in huecos]
        inicio = np.cumsum([0, *largos[:-1]])
        x3 = np.concatenate([r["dibujo"] for r in huecos]) @ m[:3, :3].T + m[:3, 3]
        h = np.c_[x3, np.ones(len(x3))] @ self.visor.matriz_mvp().T
        atras = h[:, 3] <= 1e-9
        w = np.where(atras, 1.0, h[:, 3])
        xy = np.c_[(h[:, 0] / w + 1) / 2 * self.visor.width(), (1 - h[:, 1] / w) / 2 * self.visor.height()]
        q = np.array([pos.x(), pos.y()])
        en_caja = ((np.minimum.reduceat(xy, inicio) - 1 <= q).all(1) & (q <= np.maximum.reduceat(xy, inicio) + 1).all(1)
                   & ~np.logical_or.reduceat(atras, inicio))
        for k in np.nonzero(en_caja)[0]:
            r = huecos[k]
            borde = [QPointF(float(x), float(y)) for x, y in xy[inicio[k]:inicio[k] + largos[k]]]
            if QPolygonF(borde).containsPoint(pos, Qt.OddEvenFill):
                centro = mj.rasgo("punto", m[:3, :3] @ r["p"] + m[:3, 3], None, "El centro del agujero")
                return centro | {"eje": m[:3, :3] @ r["d"]}
        return None

    def _tabla(self, ident, grupo):
        """(puntas A, puntas B, de qué parte es cada tramo) de los puntos (grupo 0) o líneas (1): se arma una vez, así
        buscar lo que hay bajo el mouse es una sola cuenta aunque la pieza tenga cientos de bordes."""
        clave = (ident, grupo)
        if clave not in self._tablas:
            lista = self.rasgos_de(ident)[grupo]
            tramos = [(r["dibujo"], r["dibujo"]) if len(r["dibujo"]) == 1 else (r["dibujo"][:-1], r["dibujo"][1:])
                      for r in lista]
            vacio = np.zeros((0, 3))
            self._tablas[clave] = (np.concatenate([a for a, _b in tramos] or [vacio]),
                                   np.concatenate([b for _a, b in tramos] or [vacio]),
                                   np.repeat(np.arange(len(lista)), [len(a) for a, _b in tramos]))
        return self._tablas[clave]

    def rasgo_bajo(self, pos, piezas, cama=False, para_tocar=False, solo_cara=False):
        """La parte de `piezas` [(id, matriz o None)] bajo el cursor, ya puesta en el mundo: primero esquinas y centros,
        después bordes, después la cara y, si se admite, la cama. None si no hay nada. `para_tocar`: lo que se puede
        tocar para tener un asa (de los puntos, solo esquinas y centros de agujero)."""
        v, q = self.visor, np.array([pos.x(), pos.y()])
        mvp = v.matriz_mvp()
        o, d = v.rayo(pos)
        tol = 14 / v.px_por_mm()

        # la cara que tapa: lo que está detrás de ella no se puede tocar
        hondo, cara = math.inf, None
        for ident, m in piezas:
            inv = np.identity(4) if m is None else np.linalg.inv(m)
            golpe = v._choque_dibujado(ident, inv[:3, :3] @ o + inv[:3, 3], inv[:3, :3] @ d, hondo, [], 0.0)
            if golpe is not None and golpe[0] < hondo:
                hondo = golpe[0]
                cara = (ident, m, golpe[1])

        def en_pantalla(pts):
            h = np.c_[pts, np.ones(len(pts))] @ mvp.T
            w = np.where(np.abs(h[:, 3]) < 1e-9, 1e-9, h[:, 3])
            return np.c_[(h[:, 0] / w + 1) / 2 * v.width(), (1 - h[:, 1] / w) / 2 * v.height()]

        for grupo, limite in () if solo_cara else ((0, IMAN_PUNTO_PX), (1, IMAN_LINEA_PX)):
            mejor, hallado = limite, None
            for ident, m in piezas:
                a3, b3, de = self._tabla(ident, grupo)
                if not len(de):
                    continue
                if m is not None:
                    a3, b3 = a3 @ m[:3, :3].T + m[:3, 3], b3 @ m[:3, :3].T + m[:3, 3]
                a, b = en_pantalla(a3), en_pantalla(b3)
                t = np.clip(((q - a) * (b - a)).sum(1) / np.maximum(((b - a) ** 2).sum(1), 1e-9), 0, 1)
                dist = np.linalg.norm(a + (b - a) * t[:, None] - q, axis=1)
                cerca = np.nonzero(dist <= mejor)[0]
                lista = self.rasgos_de(ident)[grupo]
                for k in cerca[np.argsort(dist[cerca], kind="stable")]:
                    r = lista[de[k]]
                    if para_tocar and grupo == 0 and (r["texto"] not in PUNTOS_CON_ASA or r.get("costura")):
                        continue
                    if float((a3[k] + (b3[k] - a3[k]) * t[k] - o) @ d) <= hondo + tol:
                        mejor, hallado = float(dist[k]), _puesta(r, m)
                        break
            if hallado is not None:
                return hallado
        if cara is not None:
            ident, m, triangulo = cara
            forma = self.estado.cuerpos[ident].forma
            punto = o + d * hondo
            if hasattr(forma, "TShape"):
                _caras, _tris, indice = self.visor._datos_pick(ident)
                return _puesta(self.rasgos_de(ident)[2][int(indice[triangulo])], m) | {"toque": punto}
            r = min((_puesta(r, m) for r in self.rasgos_de(ident)[2]),           # malla: la cara de su caja más cercana
                    key=lambda r: abs(float((punto - r["p"]) @ r["d"])))
            return r | {"toque": punto + r["d"] * float((r["p"] - punto) @ r["d"])}       # sobre la cara de la caja
        if cama and abs(d[2]) > 1e-6 and -o[2] / d[2] > 0:
            x = o + d * (-o[2] / d[2])
            lado = 12 / v.px_por_mm()
            cama = x + lado * np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, -1, 0), (1, 1, 0), (-1, 1, 0)])
            return mj.rasgo("plano", x, (0, 0, 1), "La cama", cama) | {"toque": x}
        return None

    def matriz_de_la_vista(self):
        """La matriz con que se ve la pieza (al arrastrar un asa, la original queda quieta y se ve adónde va)."""
        return mf.matriz(self.pieza, self.pos_vista())

    def pos_vista(self):
        return self._drag["inicio"] if self._drag and self._drag["tipo"] == "arco" else self.pos

    def parte_bajo(self, pos, pieza, ids, m):
        """Lo que se tocaría con un clic en `pieza` (sus cuerpos `ids`, llevados por `m`): esquina, agujero, borde o
        lado; None si el cursor no está sobre ella. Nunca queda sin nada que tocar: de una cara curva o muy chica vale
        el lado de su caja."""
        mn, mx = mf.caja(pieza, np.zeros(6) if m is None else mf.posicion(pieza, m))
        r_caja = self._en_pantalla([(x, y, z) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])],
                                   self.visor.matriz_mvp())
        # de una malla, igual que de una pieza chica: solo los lados de su caja (sus bordes y esquinas no se ven)
        chica = (r_caja is not None and min(r_caja.width(), r_caja.height()) < LADO_CHICO
                 or all(self._es_malla(i) for i in ids))
        piezas = [(i, m) for i in ids]
        agujero = lambda: None if chica else next((h for h in (self._agujero_bajo(pos, p) for p in piezas) if h), None)  # noqa: E731
        r = self.rasgo_bajo(pos, piezas, para_tocar=True, solo_cara=chica)
        if r is None:
            return agujero()
        if r["clase"] == "punto" and r["texto"] in PUNTOS_CON_ASA:
            return r
        if r["clase"] == "linea" and r["texto"] != "Este redondo":
            return r
        hueco = agujero()
        if hueco is not None:
            return hueco
        toque = r.get("toque")
        if r["clase"] == "plano" and not chica:
            r_cara = self._en_pantalla(r["dibujo"], self.visor.matriz_mvp())
            if r_cara is not None and min(r_cara.width(), r_cara.height()) >= LADO_UTIL:
                return r
        if toque is None:
            return r
        inversa = np.identity(4) if m is None else np.linalg.inv(m)
        local = inversa[:3, :3] @ toque + inversa[:3, 3]
        lados = mj.de_caja(pieza.mn, pieza.mx)[2]
        lado = min(lados, key=lambda f: abs(float((local - f["p"]) @ f["d"])))
        # tocando una cara redonda se recuerda cuál era: contra un agujero, la pieza entra por ahí
        return _puesta(lado, m) | {"toque": toque} | ({"pared": r} if r["texto"] == "Este redondo" else {})

    def tocar_parte(self, r):
        """Le pone el asa a la parte `r` (ya puesta en el mundo), o la saca si es None."""
        sin_girar = self.parte is not None and not self.girado
        self.parte, self.resalte, self.girado, self._eje_en_curso = None, None, 0.0, None
        self._ancla = self.medida = None
        if r is not None:
            inversa = np.linalg.inv(mf.matriz(self.pieza, self.pos))
            local = _puesta(r, inversa)
            tipo = ("lado" if r["clase"] == "plano" else "punto" if r["clase"] == "punto"
                    else "circulo" if r["redondo"] else "borde")
            self.parte = {"tipo": tipo, "r": local, "lugar": None}
            if tipo == "punto":      # el eje se decide acá y no cambia con la cámara
                if "eje" in r:                       # un agujero, el suyo
                    self.parte["eje"] = r["eje"]
                else:                                # una esquina: de frente, en lo que se ve; en diagonal, sobre la cama
                    mirada = self.visor.rayo(QPointF(self.visor.width() / 2, self.visor.height() / 2))[1]
                    i = int(np.argmax(np.abs(mirada)))
                    self.parte["eje"], self.parte["otro"] = EJES[i if abs(mirada[i]) >= DE_FRENTE else 2], True
            self.modo = "giro"                   # «0°» a la vista: lo tocado es para girar
        elif sin_girar:
            self.modo = "plano"
        self.union, self.cartel, self.guias = None, "", []
        self.refrescar()

    def eje_de_la_parte(self, pos=None):
        """(clavo, eje) del mundo sobre los que gira lo tocado: un lado, sobre su perpendicular por el medio del lado;
        un borde o un redondo, sobre sí mismo; un agujero, sobre su eje; una esquina, sobre el que se eligió."""
        m, r = mf.matriz(self.pieza, self.pos if pos is None else pos), self.parte["r"]
        p = m[:3, :3] @ r["p"] + m[:3, 3]
        return p, self.parte["eje"] if self.parte["tipo"] == "punto" else m[:3, :3] @ r["d"]

    def destino(self, pos):
        """Lo que hay bajo el cursor para el paso en que está «Llevar a…». En el paso 2, sobre tu pieza es otra parte
        tuya ("propia"): nunca la cama ni lo que quede detrás."""
        m = mf.matriz(self.pieza, self.pos)
        propias = [(i, m) for i in self.grupo]
        propia = (self.rasgo_bajo(pos, propias)
                  or next((h for h in (self._agujero_bajo(pos, p) for p in propias) if h), None))
        if self.juntando["a"] is None:
            return propia
        golpe = self.visor.cuerpo_bajo_cursor(pos)
        encima = golpe is not None and golpe[0] in self.grupo
        if encima and propia is not None:
            return propia | {"propia": True}
        otras = [(i, None) for i in self.piezas if i not in self.grupo or self.copiar]
        r = self.rasgo_bajo(pos, otras, cama=True)
        if r is None or r["clase"] == "plano":        # el medio de un agujero: ahí no hay cara que tocar
            r = next((h for h in (self._agujero_bajo(pos, o) for o in otras) if h is not None), r)
        if propia is not None and (r is None or r["texto"] == "La cama"):      # al borde de tu pieza
            return propia | {"propia": True}
        return r

    def resultado_de_juntar(self, a, b):
        """(posición, unión, aviso o "") o (None, None, motivo)."""
        adentro = self._en_agujero(a, b)
        if adentro is not None:
            return adentro
        b = mj.como_destino(b)
        try:
            matrices, eje = mj.juntar(a, b)
        except ValueError as e:
            return None, None, str(e)
        base = mf.matriz(self.pieza, self.pos)
        holgura = 0.15 if a["redondo"] and b["redondo"] else mf.HOLGURA       # un perno en su agujero entra justo
        otras, libre, choque, buenas, bajas = self.otras(), None, None, [], []
        sobre_cara = b["clase"] == "plano" and b["texto"] != "La cama"
        for m in matrices:
            union = (m[:3, :3] @ a["p"] + m[:3, 3], eje, b["clase"])
            pos = mf.posicion(self.pieza, m @ base)
            if b["clase"] == "plano":              # una esquina o un borde pueden dejar media pieza del otro lado: se saca
                pos = self._afuera(pos, eje, float(b.get("toque", b["p"]) @ eje), otras, holgura)
            if self.altura(pos) < self.piso() - 1e-3:
                if eje[2] > -0.5 and b["p"][2] >= -mf.CERCA:       # debajo de la cama no hay lugar; al costado, subida
                    pos, union = self._subir(pos, union)
                    bajas.append((pos, union))
                continue
            buenas.append((pos, union))
            metida = next((o for o in otras if mf.chocan(self.pieza, pos, o, holgura)), None)
            if metida is not None:
                choque = choque or metida
                continue
            if self.tocando(pos, otras) or b["texto"] == "La cama":
                return pos, union, ""
            libre = (pos, union) if libre is None else libre
        for pos, union in bajas:                    # ninguna entraba sin levantarla de la cama
            if (not any(mf.chocan(self.pieza, pos, o, holgura) for o in otras)
                    and (self.tocando(pos, otras) or b["texto"] == "La cama")):
                return pos, union, "La subí para que no atraviese la cama" if len(matrices) == 1 else ""
        buenas += bajas
        if b["clase"] == "plano":                   # el lugar está ocupado: el libre más cercano sobre esa misma cara
            hallado = self._lugar_libre(buenas or [(mf.posicion(self.pieza, matrices[0] @ base), union)], eje, b, otras,
                                        holgura)
            if hallado is not None:
                return *hallado, ""
            if sobre_cara:
                return None, None, "No hay lugar libre en esa cara: no la moví"
        if libre is not None:
            return *libre, ""
        hallado = self._apartar(buenas, otras)
        if hallado is not None:
            return *hallado, "La corrí lo justo para que no se metan"
        return None, None, (f"No entra ahí: chocaría con {choque.nombre}" if choque is not None
                            else "Ahí quedaría debajo de la cama")

    def _en_agujero(self, a, b):
        """La punta de un redondo tuyo contra un agujero: va adentro, centrada, con esa punta al ras de la boca; si no
        llega, apoyada en lo primero que frene. None si lo tocado no es eso."""
        base = mf.matriz(self.pieza, self.pos)
        pared = mj.por_la_pared(a, self.pieza, base)
        punta = None if pared else mj.punta_redonda(a, self.pieza.cilindros, base)
        otras = self.otras()
        dueno, hueco = next(((o, h) for o in otras for h in [mj.agujero_tocado(b, o.cilindros)] if h), (None, None))
        if (punta or pared) is None or hueco is None:
            return None
        redondo = (punta or pared)[0]
        if redondo["r"] > hueco["r"] + mf.JUEGO:
            return None, None, "No entra: es más ancho que el agujero"
        bocas = [(hueco["p"] + hueco["u"] * t, hueco["u"] * s) for t, s in zip(hueco["t"], (-1, 1), strict=True)]
        # la que se tocó; tocando la pared, la que mira a la cámara. Nunca el fondo de un agujero ciego
        boca, n = min(bocas, key=lambda x: (mf._adentro(x[0] + x[1] * 0.05, dueno.tris),
                                            np.linalg.norm(x[0] - b["p"]) > 1e-3, -float(x[1] @ self.visor.R[2])))
        if pared:      # por la punta que ya mira para ahí (sin darla vuelta); acostada, la más cercana a lo tocado
            tocado = a.get("toque", a["p"])
            centro, salida = min(pared[1], key=lambda x: (-round(float(x[1] @ n), 6), np.linalg.norm(x[0] - tocado)))
        else:
            centro, salida = a["p"], punta[1]
        pos = mf.posicion(self.pieza, mj.al_ras(centro, salida, boca, n) @ base)
        falta, donde = self.piso() - self.altura(pos), None
        if falta > 1e-3:
            if n[2] < 0.999:
                return None, None, "Ahí quedaría debajo de la cama"
            pos[2] += falta
            donde = "la cama"
        hondo = self._vertices(pos) @ n
        largo = float(hondo.max() - hondo.min()) + 0.1
        lejos = pos.copy()
        lejos[:3] += n * largo                         # toda afuera, para entrar derecho como con la mano
        clave = (self.pieza.id, self.copiar, pos.tobytes(), lejos.tobytes())
        if self._recorrido[0] != clave:                # con el mouse encima se pregunta en cada movimiento
            self._recorrido = clave, mf.avance(self.pieza, lejos, pos, otras)
        t, frena = self._recorrido[1]
        if (1 - t) * largo > 0.01:
            if t * largo < 0.15:
                return None, None, f"No entra ahí: chocaría con {frena.nombre}"
            pos = lejos + (pos - lejos) * t
            # «el fondo» solo si el agujero de verdad está tapado del otro lado
            ciego = frena is dueno and any(mf._adentro(x + a_ * 0.05, dueno.tris) for x, a_ in bocas if a_ @ n < 0)
            donde = "el fondo" if ciego else frena.nombre
        m = mf.matriz(self.pieza, pos) @ np.linalg.inv(base)
        union = (m[:3, :3] @ centro + m[:3, 3], n, "linea")
        return pos, union, f"No llega al ras: quedó apoyada en {donde}" if donde else ""

    def _apartar(self, buenas, otras):
        """Una esquina o un borde sin lado libre (la pieza quedaría metida): se corre derecho lo menos posible hasta
        que no se meta. (posición, unión) o None."""
        mejor, corto = None, math.inf
        for pos, union in buenas[:4]:
            mn, mx = mf.caja(self.pieza, pos)
            for eje, signo in ((2, 1), (0, 1), (0, -1), (1, 1), (1, -1), (2, -1)):
                pasos = {float(o.mx[eje] - mn[eje] if signo > 0 else mx[eje] - o.mn[eje]) for o in otras}
                for t in sorted(p for p in pasos if 0 < p < corto):
                    meta = pos.copy()
                    meta[eje] += signo * t
                    if self.altura(meta) >= self.piso() - 1e-3 and not any(mf.chocan(self.pieza, meta, o) for o in otras):
                        corre = np.zeros(3)
                        corre[eje] = signo * t
                        mejor, corto = (meta, (union[0] + corre, *union[1:])), t
                        break
        return mejor

    def tocando(self, pos, otras=None):
        """¿Toca alguna pieza de verdad (medido sobre las mallas, a 0,05 mm)?"""
        return any(mf.chocan(self.pieza, pos, o, -mf.CERCA) for o in (self.otras() if otras is None else otras))

    def _vertices(self, pos):
        m = mf.matriz(self.pieza, pos)
        return self.pieza.v @ m[:3, :3].T + m[:3, 3]

    def _afuera(self, pos, eje, nivel, otras, holgura):
        """Si quedó metida del otro lado de la cara tocada, la saca hacia afuera lo justo."""
        falta = nivel - float((self._vertices(pos) @ eje).min())
        if falta > 1e-3 and any(mf.chocan(self.pieza, pos, o, holgura) for o in otras):
            pos = pos.copy()
            pos[:3] += eje * falta
        return pos

    def _lugar_libre(self, buenas, eje, b, otras, holgura):
        """(posición, unión) en el lugar libre más cercano donde toca, sin salirse de la cara; None si no hay."""
        cara = None if b["texto"] == "La cama" else b["dibujo"]
        nivel = float(b.get("toque", b["p"]) @ eje)
        for pos, union in buenas[:4]:                   # la preferida y, si no, girada
            pos = pos.copy()
            pos[:3] += eje * (nivel - float((self._vertices(pos) @ eje).min()))       # apoyada en la cara
            if (self.altura(pos) >= self.piso() - 1e-3 and self.tocando(pos, otras)       # ahí mismo, ya apoyada
                    and not any(mf.chocan(self.pieza, pos, o, holgura) for o in otras)):
                return pos, union
            for corre in mj.lugares(eje, self._vertices(pos), [o.v for o in otras], cara):
                meta = pos.copy()
                meta[:3] += corre
                if (self.altura(meta) >= self.piso() - 1e-3
                        and not any(mf.chocan(self.pieza, meta, o, holgura) for o in otras)
                        and (cara is None or self.tocando(meta, otras))):
                    return meta, (union[0] + corre, *union[1:])
        return None

    def sobre(self, pos):
        """«Llevar a…» con el mouse encima: resalta lo que se va a tocar y, en el paso 2, muestra cómo queda."""
        r = self.destino(pos)
        self.resalte, self.matriz_resalte, self.previa, self.marca = r, None, None, None
        self.cartel = "" if r is None else r["texto"]
        if r is not None and r.get("propia"):
            self.cartel = f"Cambiar tu parte: {_nombre_de(r)}"
        elif r is not None and self.juntando["a"] is not None:
            previa, union, motivo = self.resultado_de_juntar(self.juntando["a"], r)
            self.previa, self.cartel = previa, motivo or _con_que(self.juntando["a"], r)
            self.marca = None if union is None else union[0]
        self.refrescar()

    def tocar(self, pos):
        """Un clic de «Llevar a…»."""
        r = self.destino(pos)
        if r is None:
            return
        if self.juntando["a"] is None or r.get("propia"):
            self.juntando["a"], self.resalte, self.cartel = r, None, ""
            self.previa = self.marca = None
            self.refrescar()
            return
        meta, union, motivo = self.resultado_de_juntar(self.juntando["a"], r)
        if meta is None:
            self.previa, self.resalte, self.cartel, self.marca = None, r, motivo, None
            self.refrescar()
            return
        hecho = _con_que(self.juntando["a"], r)
        adentro = self._en_agujero(self.juntando["a"], r) is not None
        self.salir_de_juntar()
        antes = self._foto()
        toca = self.tocando(meta) or (r["texto"] == "La cama" and abs(self.altura(meta)) < mf.CERCA)
        self._quedar_en_la_union(union)
        self.olvidar.start()
        if adentro:
            hecho, toca = "Quedó adentro del agujero", True       # entra aunque sobre juego y no toque
        self.cartel = motivo or (hecho if toca else f"{hecho}: quedaron alineadas, sin tocarse")
        self.escribir(meta)
        self.anotar(antes)
        self.refrescar()

    def _quedar_en_la_union(self, union):
        """Recién juntada (o dada vuelta), el número que se escribe gira sobre la unión: no corre la pieza."""
        self.union, self.girado, self._eje_en_curso = union, 0.0, None
        self.modo = "giro" if union else "plano"

    def _subir(self, pos, union):
        """(posición, unión) sin atravesar la cama. La unión anota cuánto se subió: «Dar vuelta» gira sobre el lugar
        adonde se llevó, no sobre donde quedó al subirla."""
        falta = max(0.0, self.piso() - self.altura(pos))
        pos = pos.copy()
        pos[2] += falta
        return pos, (union[0] + (0, 0, falta), *union[1:3], falta)

    def dar_vuelta(self):
        if self.union is None:
            return
        punto, u, clase, *subida = self.union
        pos = self.pos.copy()
        if subida:                              # se vuelve primero a donde se la llevó, antes de subirla
            pos[2] -= subida[0]
            punto = punto - (0, 0, subida[0])
        m = mf.matriz(self.pieza, pos)
        meta = mf.posicion(self.pieza, mj.dar_vuelta((punto, u), clase, self.pieza.v @ m[:3, :3].T + m[:3, 3]) @ m)
        union = (punto, u, clase)
        if subida:
            meta, union = self._subir(meta, union)
        ignorar = self._encimadas()
        otra = self.choca_con(meta, ignorar)
        if otra is not None and self.boton_frenar.isChecked() or self.altura(meta) < self.piso() - 1e-3:
            self.cartel = f"No hay lugar para darla vuelta: chocaría con {otra.nombre if otra and self.boton_frenar.isChecked() else 'la cama'}"
            self.refrescar()
            return
        self._quedar_en_la_union(union)
        self.cartel = (f"Quedó metida en {otra.nombre}" if otra is not None
                       else "La subí para que no atraviese la cama" if len(union) > 3 and union[3] > 1e-3 else "")
        self.escribir(meta)

    # ------------------------------------------------------------ medida y barra
    def _armar_barra(self):
        """La barra de botones y, suelto junto al asa, el número que se puede escribir."""
        self.barra = QFrame(self.visor, objectName="barra_facil")
        fila = self.fila_barra = QGridLayout(self.barra)       # un renglón; dos si no entra (letra grande, ventana chica)
        fila.setContentsMargins(6, 5, 5, 5)
        fila.setSpacing(4)
        self.cajas, self._puesto = [], ["", "", ""]       # una por dirección en que se movió (y la del giro)
        for _n in range(3):
            caja = QLineEdit(self.visor, objectName="numero_facil", alignment=Qt.AlignCenter)
            caja.setAccessibleName("Medida")
            caja.nombre = QLabel(caja)                    # «↔», «→ Derecha»: qué es el número
            caja.nombre.setAttribute(Qt.WA_TransparentForMouseEvents)
            caja.installEventFilter(self)
            caja.hide()
            self.cajas.append(caja)
        self.caja_medida = self.cajas[0]
        self.boton_que = QToolButton(objectName="boton_que", focusPolicy=Qt.NoFocus,
                                     toolTip="Qué se mueve: la pieza, el conjunto, un lado o el dibujo")
        self.boton_que.clicked.connect(lambda _=False: self.abrir_que())
        fila.addWidget(self.boton_que, 0, 0)
        self.menu_que = QMenu(self.barra)
        self.menu_que.setToolTipsVisible(True)
        botones = []
        for texto, ayuda, hacer, marcable in (
                ("Girar 90°", "Girar un cuarto de vuelta (lo tocado o, sin nada tocado, sobre la cama)",
                 lambda _=False: self.gesto(self.girar_90), False),
                ("Llevar a…", "Llevar a…: tocá una parte de tu pieza y después adónde va", self.juntar, True),
                ("Copiar", "Copiar: deja la original y mueve una igual", lambda si: self.gesto(self.poner_copia, si), True),
                ("↶", "Deshacer el último movimiento (Ctrl+Z)", lambda _=False: self.deshacer(), False),
                ("Más…", "Apoyar, unir, dar vuelta y más", lambda _=False: self.abrir_mas(), False)):
            b = QToolButton(text=texto, toolTip=ayuda, checkable=marcable, focusPolicy=Qt.NoFocus)
            b.setAccessibleName(ayuda if texto == "↶" else texto)
            b.clicked.connect(hacer)
            fila.addWidget(b, 0, fila.count())
            botones.append(b)
        (self.boton_girar, self.boton_juntar, self.boton_copiar, self.boton_deshacer, self.boton_mas) = botones
        self.boton_juntar.setObjectName("boton_juntar")      # prendido va en el color del acento
        self.mas = QMenu(self.barra)
        self.mas.setToolTipsVisible(True)
        acciones = []
        for texto, ayuda, hacer in (
                ("Apoyar", "Apoyar: bajar hasta tocar la cama", lambda: self.gesto(self.apoyar)),
                ("Dar vuelta", "Dar vuelta sobre la unión", lambda: self.gesto(self.dar_vuelta)),
                ("Unir", "Unir con la pieza que toca", self.unir),
                ("Girar desde el centro", "Saca el asa: se gira desde el centro de la pieza", self.desde_el_centro),
                ("Frenar al tocar", "La pieza se frena contra las otras en vez de meterse", None),
                ("Como estaba", "Volver a como estaba al empezar", lambda: self.gesto(self.como_estaba))):
            a = self.mas.addAction(texto)
            a.setToolTip(ayuda)
            if hacer is None:
                a.setCheckable(True)
                prefs = self.ctx.ventana.prefs
                a.setChecked(prefs["mover_facil/frenar"])
                a.toggled.connect(lambda si, p=prefs: p.__setitem__("mover_facil/frenar", si))
            else:
                a.triggered.connect(lambda _=False, h=hacer: h())
            acciones.append(a)
        (self.boton_apoyar, self.boton_vuelta, self.boton_unir, self.boton_centro, self.boton_frenar,
         self.boton_inicio) = acciones
        self.barra.hide()

    def _barra_en(self, filas):
        botones = (self.boton_que, self.boton_girar, self.boton_juntar, self.boton_copiar, self.boton_deshacer,
                   self.boton_mas)
        for i, b in enumerate(botones):
            self.fila_barra.addWidget(b, *divmod(i, len(botones) // filas))
        self.barra.adjustSize()

    def _entra(self, r):
        """¿La barra puesta en `r` queda entera en la vista y sin nada flotante encima?"""
        return self.visor.rect().contains(r) and not any(r.intersects(q) for q in self._cubierto())

    def abrir_mas(self):
        self.mas.popup(self.boton_mas.mapToGlobal(QPoint(0, -self.mas.sizeHint().height())))

    # ------------------------------------------------------------ deshacer por gesto
    def _foto(self):
        return {"pos": self.pos.copy(), "copiar": self.copiar, "union": self.union, "corrido": self._corrido_copia,
                "giro": (self.girado, self._ancla, self._eje_en_curso, self.girada_en)}

    def anotar(self, antes, clave=None):
        """Guarda cómo estaba antes de un gesto, si el gesto cambió algo. Con `clave`, lo seguido de la misma cosa (cada
        tecla de un campo) es un solo gesto."""
        if self.copiar == antes["copiar"] and np.allclose(self.pos, antes["pos"], atol=1e-6):
            return
        if clave is None or not self.historia or self.historia[-1].get("clave") != clave:
            self.historia.append(antes | {"clave": clave})

    def aplicar_lo_escrito(self):
        """Un número a medio escribir vale aunque no se apriete Enter: antes de otro gesto o de aceptar se aplica. False
        si no sirve (ya lo dice el cartel): ahí no se sigue."""
        if not any(c.isModified() for c in self.cajas):
            return True
        return self._enter_en_la_medida()

    def _descartar_lo_escrito(self):
        """Volver atrás se lleva también el número a medio escribir: no reaparece en el gesto que sigue."""
        for c in self.cajas:
            c.setModified(False)
            c.setStyleSheet("")

    def gesto(self, hacer, *a):
        if hacer not in (self.escribir_medida, self.como_estaba) and not self.aplicar_lo_escrito():
            self.boton_copiar.setChecked(self.copiar)
            return False
        antes = self._foto()
        self.olvidar.start()
        r = hacer(*a)
        self.anotar(antes)
        self.refrescar()
        return r

    def deshacer(self):
        """Vuelve un gesto atrás sin cerrar la herramienta. False si no hay nada que deshacer."""
        if not self.historia or self._drag is not None:
            return False
        foto = self.historia.pop()
        self._descartar_lo_escrito()
        self.salir_de_juntar()
        self.copiar, self.union, self._corrido_copia = foto["copiar"], foto["union"], foto["corrido"]
        self.boton_copiar.setChecked(self.copiar)
        self.cartel, self.guias = "", []
        self.girado, self._ancla, self._eje_en_curso, self.girada_en = foto["giro"]      # el número vuelve con la pieza
        girada = self._ancla is not None and np.allclose(self._ancla[0], foto["pos"], atol=1e-6)
        self.modo = "giro" if girada or self.parte or self.union else "plano"
        self.medida = None
        self.escribir(foto["pos"])
        return True

    def como_estaba(self):
        self._descartar_lo_escrito()
        self.tocar_parte(None)
        self.copiar, self._corrido_copia, self.union, self.guias = self.inicio["copiar"], None, None, []
        self.boton_copiar.setChecked(self.copiar)
        self.modo, self.cartel = "plano", "Como estaba"
        self.escribir(self.inicio["pos"])

    def desde_el_centro(self):
        if not self.aplicar_lo_escrito():
            return
        self.tocar_parte(None)
        self.union, self.eje_giro, self.cartel = None, 2, "Gira desde el centro"
        self.refrescar()

    def medida_vale(self):
        """La medida del último arrastre, mientras la pieza siga donde la dejó; si no, None."""
        d = self.medida
        if d is None or self.juntando is not None or not np.allclose(self.pos, d["quedo"], atol=1e-6):
            return None
        return d

    def _medir(self, inicio, punto):
        """La medida de lo movido desde `inicio`: una por dirección en que de verdad se corrió."""
        corr = self.pos[:3] - inicio[:3]
        ejes = [[i, 1 if corr[i] > 0 else -1] for i in range(3) if abs(corr[i]) > 0.005]
        self.medida = {"inicio": inicio, "punto": punto, "ejes": ejes, "quedo": self.pos.copy()} if ejes else None

    def medidas(self):
        """(qué es, dibujito, texto) de cada ventanita; sin negativos."""
        d = self.medida_vale()
        if d is not None:
            corr, solo = self.pos[:3] - d["inicio"][:3], len(d["ejes"]) == 1
            return [(f"Cuánto se corrió desde donde tocaste ({RUMBOS[i][lado < 0][2:].lower()})",
                     ("↕" if i == 2 else "↔") if solo else RUMBOS[i][lado < 0], f"{numero(abs(corr[i]), 2)} mm")
                    for i, lado in d["ejes"]]
        if self.modo == "giro":
            return [("Cuánto giró", "↻", f"{numero(round(self.girado, 1) % 360, 1)}°")]
        if self.modo == "altura":
            return [("Altura sobre la cama", "↕", f"{numero(self.altura(self.pos), 2)} mm")]
        return [("Cuánto se corrió", "↔", f"{numero(math.hypot(*self.pos[:2]), 2)} mm")]

    def _leer_numero(self, texto):
        texto = sin_mm_de_mas(texto.replace("°", " deg"))
        tipo = ANGULO if self.modo == "giro" and not self.medida_vale() else LONGITUD
        try:
            x = self.ctx.evaluar(texto, tipo)
        except ErrorExpresion:
            if not texto.endswith("mm"):
                raise
            x = self.ctx.evaluar(texto[:-2], tipo)          # «10/3» sobre el número marcado: «10/3 mm» no es una medida
        if not math.isfinite(x) or abs(x) > TOPE_MM:
            raise ValueError(MUY_GRANDE)
        return x

    def escribir_medida(self, *textos):
        """Lo tecleado en las ventanitas (None: esa no se tocó). Después de arrastrar, cada número es el total desde
        donde estaba antes del arrastre; si no, giro, altura o distancia según lo último que se hizo."""
        if self.pieza is None:
            return False
        d, meta, lados = self.medida_vale(), self.pos.copy(), {}
        cual = 0
        try:
            if d is not None:
                for cual, texto in enumerate(textos):
                    if texto is None:
                        continue
                    i, lado = d["ejes"][cual]         # va para el lado al que ya iba; con «-», para el otro
                    meta[i] = d["inicio"][i] + lado * self._leer_numero(texto)
                    if abs(meta[i] - d["inicio"][i]) > 0.005:
                        lados[cual] = 1 if meta[i] > d["inicio"][i] else -1
            elif textos[0] is not None:
                x = self._leer_numero(textos[0])
                if self.modo == "altura":
                    meta[2] += x - self.altura(self.pos)
                elif self.modo != "giro":
                    meta[:2] = self.direccion * x
            if (d is not None or self.modo != "giro") and self.altura(meta) < self.suelo() - 1e-6:
                raise ValueError(BAJO_LA_CAMA)
        except ErrorExpresion as e:
            nombre = re.match(r"Nombre desconocido: '(.{,24})", str(e))
            self._medida_mal(f"Escribí un número: no conozco «{nombre[1].rstrip(chr(39) + '.')}»" if nombre
                             else "Escribí un número, por ejemplo 20", cual)
            return False
        except ValueError as e:
            self._medida_mal(str(e), cual)
            return False
        for caja in self.cajas:
            caja.setStyleSheet("")
        if d is None and self.modo == "giro":          # el número dice en cuántos grados queda, de 0 a 360
            if textos[0] is not None:
                self.girar(signado(x - self.girado), frenar=False)
            return True
        self.avisar_metida(meta)
        if d is not None:
            for k, lado in lados.items():
                d["ejes"][k][1] = lado
            d["quedo"] = meta.copy()
        self.escribir(meta)
        return True

    def _enter_en_la_medida(self):
        """Enter: se aplica lo escrito (lo que no se tocó queda exacto, sin redondear)."""
        if not self.medida_vale():
            return self.gesto(self.escribir_medida, self.caja_medida.text())
        textos = [c.text() if c.isModified() or c.text() != self._puesto[k] else None
                  for k, c in enumerate(self.cajas[:len(self.medida["ejes"])])]
        return self.gesto(self.escribir_medida, *textos)

    def avisar_metida(self, meta):
        """Un número escrito se respeta aunque deje la pieza metida en otra; se avisa."""
        otra = self.choca_con(meta, self._encimadas())
        self.cartel, self.guias = (f"Quedó metida en {otra.nombre}" if otra is not None else ""), []

    def _medida_mal(self, motivo, cual=0):
        self.cajas[cual].setStyleSheet(f"background: {temas.color('campo_error')};")
        self.cartel = motivo
        self.refrescar()

    # ------------------------------------------------------------ dibujo
    def _resaltar(self, m):
        """La pieza elegida se ve sólida: teñida por las caras que miran a la cámara y con el borde de esas caras."""
        v, pieza = self.visor, self.pieza
        verde = temas.rgb_f(temas.color("acento"))
        if pieza.es_caja or any(self._es_malla(i) for i in self.grupo):
            self._resaltar_contorno(m, verde)
            return
        vertices = pieza.v @ m[:3, :3].T + m[:3, 3]
        tris = vertices[pieza.t]
        mirada = v.rayo(QPointF(v.width() / 2, v.height() / 2))[1]
        de_frente = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]) @ mirada < -1e-9
        if not pieza.cerrada:                        # una superficie se ve de los dos lados
            de_frente[:] = True
        v.set_capa("mover_facil_tinte", [("tris", tris[de_frente].reshape(-1, 3), verde, 0.35)])
        clave, crudas = tuple(self.grupo), self._aristas_del_grupo()
        if clave not in self._indices:      # qué vértice de la malla es cada punta de arista (se busca una vez)
            donde = {tuple(p): i for i, p in enumerate(np.round(pieza.v, 3))}
            puntas = np.round(crudas, 3)
            self._indices[clave] = np.array([donde.get(tuple(p), -1) for p in puntas], int).reshape(-1, 2)
        par = self._indices[clave]
        visto = np.zeros(len(vertices) + 1, bool)
        visto[pieza.t[de_frente]] = True
        visto[-1] = True                        # una punta que no está en la malla no esconde su arista
        segmentos = crudas.reshape(-1, 2, 3)[visto[par].all(1)].reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
        v.set_capa("mover_facil_elegida", [("lineas", segmentos, verde, 2.5)])

    def _es_malla(self, ident):
        return not hasattr(self.estado.cuerpos[ident].forma, "TShape")

    def _resaltar_contorno(self, m, verde):
        """Una malla o una pieza de muchos triángulos: se marca con su silueta y sus quiebres (dibujar todos sus
        triángulos la volvía un disco verde y trababa el arrastre)."""
        v, clave = self.visor, tuple(self.grupo)
        if clave not in self._contornos:
            sopa = np.concatenate([self._mallas[i] for i in clave])
            # shortcut: pasados los 60 000 triángulos, los bordes de su caja; para más haría falta hacerlo en Rust
            self._contornos[clave] = mf.Contorno(sopa) if len(sopa) <= 180_000 else None
        contorno = self._contornos[clave]
        if contorno is None:
            lineas = mj.de_caja(self.pieza.mn, self.pieza.mx)[1]
            segmentos = np.concatenate([r["dibujo"] for r in lineas]) @ m[:3, :3].T + m[:3, 3]
            tris = self.pieza.tris.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
        else:
            mirada = v.rayo(QPointF(v.width() / 2, v.height() / 2))[1]
            frente, segmentos, todos = contorno.visibles(m, mirada)
            tris = (todos[frente] if self.pieza.cerrada else todos).reshape(-1, 3)
        v.set_capa("mover_facil_tinte", [("tris", tris, verde, 0.35)])
        v.set_capa("mover_facil_elegida", [("lineas", segmentos, verde, 2.5)])

    def _prender_deshacer(self):
        """Deshacer de la ventana (Ctrl+Z y su botón) sirve mientras haya un gesto que volver, aunque el documento no
        tenga nada: si no, queda como lo deja el documento."""
        if self.historia:
            self.ctx.ventana.acciones["deshacer"].setEnabled(True)
        else:
            self.ctx.ventana._actualizar_deshacer()

    def refrescar(self):
        """Mueve la malla dibujada y acomoda el asa, el número, la barra, los carteles y las guías."""
        if self.visor is None:
            return
        v = self.visor
        self._prender_deshacer()
        self.dibujo.setGeometry(v.rect())
        self.dibujo.raise_()
        if self.pieza is None:
            self._esconder()
            texto = self.cartel or "Tocá una pieza y arrastrala"
            self.carteles = [(texto, QPointF((v.width() - self.dibujo.fontMetrics().horizontalAdvance(texto)) / 2, 12))]
            self.dibujo.update()
            return
        # al arrastrar un asa la pieza queda quieta y un fantasma muestra adónde va
        visto = self.pos_vista()
        fantasma = self.previa if self.previa is not None else self.pos if visto is not self.pos else None
        quieta = bool(np.allclose(visto, 0))
        for ident in [i for i in v.transformaciones if quieta or i not in self.grupo]:
            v.transformaciones.pop(ident)
        if not quieta:
            v.transformaciones.update(dict.fromkeys(self.grupo, mf.matriz(self.pieza, visto)))
        original = tuple(self.grupo) if self.copiar and not quieta else None
        if original != self._original:          # no se mueve: se sube a la placa una sola vez (una malla pesada tarda)
            self._original = original
            v.set_capa("mover_facil_original", original and [("tris", np.concatenate([self._mallas[i] for i in original]),
                                                              temas.rgb_f(temas.color("texto_tenue")), 0.45)])
        self._poner_guias()
        m = mf.matriz(self.pieza, visto)
        self._resaltar(m)
        self._poner_fantasma(None if fantasma is None or np.allclose(fantasma, visto) else mf.matriz(self.pieza, fantasma))
        d = self.medida_vale()
        if d is not None and not self.copiar:          # las rayitas: donde estaba (al copiar ya se ve la original)
            self.fantasma = self._punteado(mf.matriz(self.pieza, d["inicio"]))
        self._pintar_partes()
        v.update()
        mvp = v.matriz_mvp()
        mn, mx = mf.caja(self.pieza, visto)
        dibujo = self._en_pantalla([(x, y, z) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])], mvp)
        if dibujo is None:
            self._esconder()
            self.carteles = []
            self.dibujo.update()
            return
        self.asas = self._armar_asas(mvp) if self.parte is not None and self.juntando is None else None
        self.linea = self._linea_de_medida(mvp)
        self._ubicar_widgets(dibujo)
        self.dibujo.update()
        self._correr_tarjeta(dibujo)

    def _esconder(self):
        self.asas = self.linea = self.flecha = None
        for w in (self.barra, self.boton_otro, self.boton_apoyar_aviso, *self.cajas):
            w.hide()

    def _linea_de_medida(self, mvp):
        """En pantalla: el punto donde se tocó, y de ahí, derecho por cada dirección, hasta donde está ahora."""
        d = self.medida_vale()
        if d is None:
            return None
        puntos = [d["punto"]]
        for i, _lado in d["ejes"]:
            puntos.append(puntos[-1] + EJES[i] * (self.pos[i] - d["inicio"][i]))
        r = [self.visor.proyectar(x, mvp) for x in puntos]
        return r if all(r) else None

    def _correr_tarjeta(self, dibujo):
        """Si la tarjeta quedó encima de la pieza (ventana chica), vuelve a elegir lado, aunque estuviera en el lugar que
        la persona le había dado otra vez (recordado, no se pisa). Nunca a mitad de un arrastre."""
        area = self.panel.parentWidget()
        if self._drag is not None or not hasattr(area, "reubicar") or not self.panel.isVisible():
            return
        clave = (self.panel.size(), self.visor.size(), dibujo)
        tarjeta = QRect(self.visor.mapFromGlobal(self.panel.mapToGlobal(QPoint(0, 0))), self.panel.size())
        if clave != self._tarjeta_vista and tarjeta.intersects(dibujo):
            self._tarjeta_vista = clave          # una vez por pose: reubicar vuelve a entrar acá
            if not getattr(self.panel, "puesta_a_mano", False):      # recién puesta ahí por la persona: manda ella
                self.panel.se_corrio = True
            self.panel._lado_libre = None
            area.reubicar()

    def _poner_fantasma(self, m):
        """Adónde va (al arrastrar un asa o antes del segundo toque de «Llevar»): una sombra con el borde punteado."""
        v = self.visor
        if m is None:
            self.fantasma = None
            v.set_capa("mover_facil_fantasma", None)
            return
        tris = self.pieza.tris.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
        v.set_capa("mover_facil_fantasma", [("tris", tris, temas.rgb_f(temas.color("acento")), 0.3)])
        self.fantasma = self._punteado(m)

    def _punteado(self, m):
        """Las puntas, de a pares, de los bordes punteados de la pieza llevada por `m`."""
        aristas = self._aristas_del_grupo()
        if not 0 < len(aristas) <= 2 * TOPE_PUNTEADO:      # muchos bordes: el punteado es el de su caja
            aristas = np.concatenate([r["dibujo"] for r in mj.de_caja(self.pieza.mn, self.pieza.mx)[1]])
        return aristas @ m[:3, :3].T + m[:3, 3]

    def _aristas_del_grupo(self):
        """Puntas de los bordes dibujados de todo lo que se mueve, de a pares."""
        vacio = np.zeros((0, 3))
        return np.concatenate([np.asarray(self._aristas.get(i, vacio), float).reshape(-1, 3) for i in self.grupo])

    def _armar_asas(self, mvp):
        """El asa de girar de lo tocado, en pantalla: {"arco": el anillo, "puntas": [(fin, antes)], "punto": el clavo,
        "eje_linea": [a, b], "radio": px}."""
        v, tipo = self.visor, self.parte["tipo"]
        punto, u = self.eje_de_la_parte(self.pos_vista())      # punto, disco y pieza se dibujan en el mismo lugar
        ppm = v.px_por_mm()
        m, r = self.matriz_de_la_vista(), self.parte["r"]
        clavo = v.proyectar(punto, mvp)
        if clavo is None:
            return None
        asas = {"arco": None, "puntas": [], "punto": clavo, "eje_linea": None}
        radio = RADIO_DISCO
        if tipo == "circulo":
            radio = float(np.clip(np.linalg.norm(r["dibujo"] - r["p"], axis=1).max() * ppm + 18, 40, 110))
        elif tipo == "lado":
            lado = np.ptp(r["dibujo"] @ m[:3, :3].T, axis=0)
            radio = float(np.clip(np.sort(lado)[-2] / 2 * ppm, 45, 80))
        asas["radio"] = radio
        largo_eje = u * (1.5 * radio / ppm)
        eje = [v.proyectar(punto - largo_eje, mvp), v.proyectar(punto + largo_eje, mvp)]
        asas["eje_linea"] = eje if all(eje) else None
        e1, e2 = _base_de(u)
        anillo = [v.proyectar(punto + radio / ppm * (math.cos(a) * e1 + math.sin(a) * e2), mvp)
                  for a in np.linspace(0, 2 * math.pi, 49)]
        if not all(anillo):
            return asas
        asas["arco"] = anillo                 # el anillo entero, como de verdad se ve: de canto, una raya
        raya = self._de_canto(punto, u, radio, mvp)
        if raya is None:
            asas["puntas"] = [(anillo[i], anillo[i - 1]) for i in (18, 42)]
        else:
            asas["puntas"] = [(clavo + raya * radio * s, clavo) for s in (1, -1)]
        return asas

    def _z_en_pantalla(self):
        """Lo que se corre en la pantalla (en píxeles) un milímetro de altura: derecho para arriba, salvo vista rodada."""
        v = self.visor
        return QPointF(float(v.R[0][2]), -float(v.R[1][2])) * v.px_por_mm()

    def _armar_flecha(self, dibujo, asas, zonas):
        """La flecha de subir y bajar, o None: solo en diagonal (de frente y de costado ya se hace arrastrando la pieza;
        desde arriba apuntaría a la cámara). Para donde la pieza sube, arriba de ella y lejos del punto de giro; sin lugar
        ahí, al costado."""
        if self.juntando is not None or not RASANTE <= abs(float(self.visor.R[2][2])) < DE_FRENTE:
            return None
        d = self._drag
        if d is not None and d["tipo"] == "flecha":        # la que se agarró sigue a la mano
            sube = self._z_en_pantalla() * float(self.pos[2] - d["inicio"][2])
            return d["flecha"][0] + sube, d["flecha"][1] + sube
        if d is not None:
            return None
        z = self._z_en_pantalla()
        medio_largo = z / math.hypot(z.x(), z.y()) * (ALTO_FLECHA / 2)
        ancho = int(2 * abs(medio_largo.x())) + 30                  # con las dos puntas, que sobresalen 13 px
        alto = int(2 * abs(medio_largo.y())) + 26
        techo = min([dibujo.top(), *(r.top() for r in asas)])
        x, y = dibujo.center().x() - ancho // 2, dibujo.center().y() - alto // 2
        if self.asas:          # nunca en fila con el clavo: parecería que la flecha entra en el punto de giro
            clavo = int(self.asas["punto"].x())
            if abs(x + ancho // 2 - clavo) < 48:
                x = clavo - ancho // 2 + (48 if dibujo.center().x() >= clavo else -48)
        sitios = [QRect(x, techo - alto - 18, ancho, alto),      # agarrarla no le roba el toque a la pieza
                  QRect(max([dibujo.right(), *(r.right() for r in asas)]) + 16, y, ancho, alto),
                  QRect(min([dibujo.left(), *(r.left() for r in asas)]) - 16 - ancho, y, ancho, alto)]
        r = next((r for r in sitios if self.visor.rect().contains(r)
                  and not any(r.intersects(q) for q, peso in zonas if peso >= 100)), None)
        r = r or self._colocar(ancho, alto, dibujo, [*zonas, (dibujo, 20)])
        medio = QPointF(r.x() + ancho / 2, r.y() + alto / 2)
        return medio - medio_largo, medio + medio_largo

    def _de_canto(self, punto, u, radio_px, mvp):
        """Si el disco se ve de canto, la dirección de pantalla en la que girar suma grados; si no, None."""
        v = self.visor
        mirada = v.rayo(QPointF(v.width() / 2, v.height() / 2))[1]
        if abs(float(mirada @ u)) >= RASANTE:
            return None
        delante = np.cross(u, -mirada)          # hacia dónde va el borde del disco que está más cerca
        return self._direccion_en_pantalla(punto, punto + delante * (radio_px / v.px_por_mm()), mvp)

    def _direccion_en_pantalla(self, a, b, mvp):
        p, q = self.visor.proyectar(a, mvp), self.visor.proyectar(b, mvp)
        if p is None or q is None:
            return None
        d = q - p
        largo = math.hypot(d.x(), d.y())
        return d / largo if largo > 2 else None

    def _cubierto(self):
        """Lo que flota sobre el dibujo (tarjeta, barra de vista, paneles), en coordenadas del visor."""
        v, area = self.visor, getattr(self.ctx.ventana, "area", None)
        flotantes = [self.panel]
        if area is not None:
            flotantes += [w for w in area.findChildren(QWidget, options=Qt.FindDirectChildrenOnly) if w is not v]
        r = []
        for w in flotantes:
            if w.isVisible() and w.width() * w.height() < v.width() * v.height() / 2:
                r.append(QRect(v.mapFromGlobal(w.mapToGlobal(QPointF(0, 0).toPoint())), w.size()))
        return r

    def _colocar(self, ancho, alto, junto, zonas):
        """El lugar de un cartel de `ancho`×`alto` lo más pegado posible a `junto`, sin salirse del visor y tapando lo
        menos posible de `zonas` [(rectángulo, peso)]."""
        v = self.visor
        cx, cy = junto.center().x() - ancho // 2, junto.center().y() - alto // 2
        lugares = []
        for sep in (10, 40, 80, 130):
            der, izq = junto.right() + sep, junto.left() - sep - ancho
            arr, aba = junto.top() - sep - alto, junto.bottom() + sep
            lugares += [(der, cy), (izq, cy), (cx, aba), (cx, arr), (der, arr), (der, aba), (izq, arr), (izq, aba),
                        (der, junto.top()), (izq, junto.top())]
        r = np.clip(np.array(lugares, float), 4, np.maximum((v.width() - ancho - 4, v.height() - alto - 4), 4))
        z = np.array([(q.x(), q.y(), q.x() + q.width(), q.y() + q.height(), peso)
                      for q, peso in (*zonas, (junto, 20))], float)
        tapa = np.clip(np.minimum(r[:, None] + (ancho, alto), z[None, :, 2:4]) - np.maximum(r[:, None], z[None, :, :2]),
                       0, None).prod(2) @ z[:, 4]
        lejos = np.hypot(*(r + (ancho / 2, alto / 2) - (junto.center().x(), junto.center().y())).T)
        x, y = r[int(np.argmin(tapa + 4 * lejos))]
        return QRect(int(x), int(y), ancho, alto)

    def _tapa_la_pieza(self, caja, pos=None):
        """¿`caja` tapa de verdad la pieza (como se ve, o puesta en `pos`)? Más que un roce con su silueta (la de las
        esquinas de su caja)."""
        from scipy.spatial import ConvexHull, QhullError      # al usarlo: pesa en el arranque
        mn, mx = mf.caja(self.pieza, self.pos_vista() if pos is None else pos)
        mvp = self.visor.matriz_mvp()
        q = [self.visor.proyectar((x, y, z), mvp) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])]
        if not all(q):
            return False
        xy = np.array([(p.x(), p.y()) for p in q])
        try:
            silueta = QPolygonF([q[i] for i in ConvexHull(xy).vertices])
        except QhullError:                       # de canto, una raya
            return False
        comun = silueta.intersected(QPolygonF(QRectF(caja))).boundingRect()
        area = silueta.boundingRect()
        return comun.width() * comun.height() > 0.15 * min(area.width() * area.height(), caja.width() * caja.height())

    def _lugar_de_la_barra(self, ancho, alto, pieza):
        """Abajo al medio, sobre la barra de vista, o arriba si ahí taparía la pieza. Elegido el lugar, se queda: solo
        se cambia si algo flotante queda encima o si tapa la pieza de verdad y en el otro se tapa menos."""
        v, cubierto = self.visor, self._cubierto()

        def en(arriba):
            x = max((v.width() - ancho) // 2, 4)
            y = 60 if arriba else v.height() - alto - 8
            for r in sorted(cubierto, key=lambda r: r.top(), reverse=not arriba):
                caja = QRect(x, y, ancho, alto)
                if r.intersects(caja):
                    alta = r.height() > 3 * alto                          # la tarjeta o el Navegador
                    if not alta and (r.center().y() > v.height() / 2) != arriba:    # la barra de vista o la de explorar
                        y = r.bottom() + 8 if arriba else r.top() - alto - 8
                    else:                                                 # al costado, del lado que quede libre
                        x = r.right() + 8 if r.center().x() < v.width() / 2 else max(r.left() - ancho - 8, 4)
            return QRect(x, y, ancho, alto)

        sitios = [en(False), en(True)]
        con_asas = pieza.adjusted(-14, -14, 14, 14)

        def tapa(r):
            c = r.intersected(con_asas)
            return 0 if c.isEmpty() else c.width() * c.height()

        nuevo = min(sitios, key=lambda r: (not self._entra(r), tapa(r)))        # a igual tapado, el primero: abajo
        if self.lugar_barra is None:
            return nuevo
        actual = QRect(self.lugar_barra.x(), self.lugar_barra.y(), ancho, alto)
        if not v.rect().contains(actual) or any(r.intersects(actual) for r in cubierto):
            return nuevo
        return nuevo if self._tapa_la_pieza(actual) and tapa(nuevo) < tapa(actual) else actual

    def _ubicar_widgets(self, dibujo):
        v = self.visor
        mvp = v.matriz_mvp()
        zonas = [(r, 100) for r in self._cubierto()]
        for o in self.otras():
            r = self._en_pantalla([(x, y, z) for x in (o.mn[0], o.mx[0]) for y in (o.mn[1], o.mx[1])
                                   for z in (o.mn[2], o.mx[2])], mvp)
            if o.id != self.pieza.id and r is not None:
                zonas.append((r, 6))
        asas = []
        if self.asas and self.asas["arco"]:
            xs, ys = [q.x() for q in self.asas["arco"]], [q.y() for q in self.asas["arco"]]
            asas.append(QRect(int(min(xs)) - 14, int(min(ys)) - 14, int(max(xs) - min(xs)) + 28,
                              int(max(ys) - min(ys)) + 28))
        zonas += [(r, 40) for r in asas]
        self.boton_que.setText(self.texto_mover())
        self.boton_deshacer.setEnabled(bool(self.historia))
        boton = self.boton_vuelta
        boton.setEnabled(self.union is not None)
        boton.setToolTip("Dar vuelta sobre la unión" if self.union is not None
                         else "No disponible: primero usá «Llevar a…»")
        if self._drag is None:
            otra, motivo = self.para_unir()
            self.boton_unir.setEnabled(otra is not None)
            self.boton_unir.setToolTip("Unir con la pieza que toca" if otra is not None else f"No disponible: {motivo}")
        if self.lugar_barra is None or self._drag is None:             # mientras se arrastra no se mueve
            antes = self.lugar_barra
            for filas in (1, 2):
                self._barra_en(filas)
                self.lugar_barra = antes
                self.lugar_barra = self._lugar_de_la_barra(self.barra.width(), self.barra.height(), dibujo)
                if self._entra(QRect(self.lugar_barra.topLeft(), self.barra.size())):
                    break
        self.barra.setGeometry(QRect(self.lugar_barra.topLeft(), self.barra.size()))
        self.barra.show()
        self.barra.raise_()
        zonas.append((self.barra.geometry(), 100))
        caja, d = self.caja_medida, self.medida_vale()
        hay = (self.parte is not None or self.movida() or d is not None
               or any(c.isModified() for c in self.cajas)) and self.juntando is None
        # el número va con el asa; sin asa dura lo que el cartel del gesto: no queda suelto sobre el dibujo
        a_la_vista = hay and (self.parte is not None or self._drag is not None or d is not None
                              or self.olvidar.isActive() and self.union is None          # tras «Llevar a…», no
                              or caja.hasFocus() or caja.isModified())
        valores = self.medidas() if hay else []
        for k, c in enumerate(self.cajas):
            if k >= len(valores) or not a_la_vista:
                c.hide()
            if k >= len(valores):
                continue
            nombre, dibujito, texto = valores[k]
            c.setToolTip(f"{nombre}: escribí un número y apretá Enter")
            c.setAccessibleName(nombre)
            c.nombre.setText(dibujito)
            if not c.isModified():                           # lo a medio escribir se respeta
                self._puesto[k] = texto
                if texto != c.text():
                    c.setText(texto)
                    if c.hasFocus():          # lo que se escriba reemplaza el número, no se le pega atrás
                        self._marcar(c)
                c.setStyleSheet("")
        # la línea de la medida no se tapa: sus puntos y, cada tanto, sus tramos
        marcas = [QRect(int(q.x()) - 12, int(q.y()) - 12, 24, 24) for q in self.linea or ()]
        for a, b in zip((self.linea or [])[:-1], (self.linea or [])[1:], strict=True):
            n = int(math.hypot((b - a).x(), (b - a).y()) // 8)
            marcas += [QRect((a + (b - a) * (t / n)).toPoint() - QPoint(3, 3), QSize(6, 6)) for t in range(1, n)]
        zonas += [(r, 100) for r in marcas]
        sobre_la_linea = []
        if d is not None and self.linea and a_la_vista:      # cada número, junto a su tramo
            for k, c in enumerate(self.cajas[:len(valores)]):
                sobre_la_linea.append(self._junto_al_tramo(self.linea[k], self.linea[k + 1],
                                                           self._medidas_de_caja(c), zonas))
                zonas.append((sobre_la_linea[-1], 100))
        self.flecha = self._armar_flecha(dibujo, asas + marcas + sobre_la_linea, zonas)
        if self.flecha:
            zonas.append((QRectF(*self.flecha).normalized().toRect().adjusted(-15, -13, 15, 13), 100))
        self.carteles = []
        fm = self.dibujo.fontMetrics()
        alto = fm.height() + 10
        self.aviso_cama = self._aviso_de_la_cama() if self.juntando is None and self._drag is None else ""
        otro = self.asas is not None and self.parte is not None and bool(self.parte.get("otro"))
        clavo = None
        if self.asas:       # el ancho de lo que va junto al clavo: el número y, en una esquina, «Otro eje»
            ancho_junto = self._medidas_de_caja(caja).width()
            if otro:
                self.boton_otro.adjustSize()
                ancho_junto += 6 + self.boton_otro.width()
            disco = self._disco_en_pantalla()
            clavo = self._lugar_junto_al_disco(disco, zonas, QSize(ancho_junto, self._medidas_de_caja(caja).height()))
            zonas.append((disco, 100))                 # y el aviso de abajo tampoco lo tapa
        for k, c in enumerate(self.cajas[:len(valores) if a_la_vista else 0]):
            tam = self._medidas_de_caja(c)
            if sobre_la_linea:
                r = sobre_la_linea[k]
            elif clavo is not None:                 # siempre en el mismo lugar junto al clavo
                r = QRect(clavo, tam)
            else:
                r = self._colocar(tam.width(), tam.height(), dibujo, [*zonas, (dibujo, 20)])
            c.setGeometry(r)
            c.nombre.setGeometry(9, 0, c.nombre.sizeHint().width(), r.height())
            c.show()
            c.raise_()
            zonas.append((r, 100))
        if otro:
            self.boton_otro.adjustSize()
            donde = (caja.geometry().topRight() + QPoint(6, 0)) if a_la_vista else clavo
            self.boton_otro.setGeometry(QRect(donde, QSize(self.boton_otro.width(), max(caja.height(), alto))))
            self.boton_otro.show()
            self.boton_otro.raise_()
            zonas.append((self.boton_otro.geometry(), 100))
        else:
            self.boton_otro.hide()
        if self.aviso_cama:
            boton = self.boton_apoyar_aviso
            boton.adjustSize()
            ancho = fm.horizontalAdvance(self.aviso_cama) + 20
            total = QSize(ancho + 6 + boton.width(), max(alto, boton.height()))
            if clavo is not None:
                r = QRect(clavo + QPoint(0, caja.height() + 6), total)
                r.moveLeft(max(4, min(r.left(), v.width() - total.width() - 4)))
                r.moveTop(max(4, min(r.top(), v.height() - total.height() - 4)))
                if any(r.intersects(q) for q, p in zonas if p >= 100):   # «Apoyar» no queda debajo de una barra
                    r = self._colocar(total.width(), total.height(), caja.geometry(), zonas)
            else:
                r = self._colocar(total.width(), total.height(), dibujo, [*zonas, (dibujo, 20)])
            self.carteles.append((self.aviso_cama, QPointF(r.topLeft())))
            boton.setGeometry(QRect(r.left() + ancho + 6, r.top(), boton.width(), total.height()))
            boton.show()
            boton.raise_()
            zonas.append((r, 100))
        else:
            self.boton_apoyar_aviso.hide()
        if self.juntando is not None:
            guia = GUIA[self.juntando["a"] is not None]
            self.carteles.append((guia, QPointF((v.width() - fm.horizontalAdvance(guia) - 20) / 2, 12)))
        elif not self.tocado and self.fija is None:      # un renglón de ayuda hasta el primer toque
            ancho = fm.horizontalAdvance(AYUDA_TOQUE) + 20
            x = (v.width() - ancho) / 2
            barra = self.barra.geometry()
            y = barra.top() - alto - 6 if barra.top() > v.height() / 2 else barra.bottom() + 6
            self.carteles.append((AYUDA_TOQUE, QPointF(x, y)))
        aviso = self.aviso_conjunto()
        if aviso and self.juntando is None:
            self.carteles.append((aviso, QPointF((v.width() - fm.horizontalAdvance(aviso) - 20) / 2, 12)))
        if self.cartel:
            junto = dibujo                              # el cartel, pegado a la pieza
            if self.resalte is not None and self.juntando is not None:     # el nombre, al lado de lo que se va a tocar
                junto = (self._en_pantalla([self.marca], mvp) if self.marca is not None
                         else self._en_pantalla(self.resalte["dibujo"], mvp)) or junto
            r = self._colocar(fm.horizontalAdvance(self.cartel) + 20, alto, junto, [*zonas, (dibujo, 20)])
            self.carteles.append((self.cartel, QPointF(r.topLeft())))

    def _junto_al_tramo(self, a, b, tam, zonas):
        """El lugar del número de un tramo: arriba de su medio; si taparía algo (la línea también), a un costado o
        abajo."""
        medio, w, h = (a + b) / 2, tam.width(), tam.height()
        for sep in (12, 34, 60):
            for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
                r = QRect((medio + QPointF(dx * (w / 2 + sep) - w / 2, dy * (h / 2 + sep) - h / 2)).toPoint(), tam)
                if self.visor.rect().contains(r) and not any(r.intersects(q) for q, p in zonas if p >= 100):
                    return r
        return self._colocar(w, h, QRect(medio.toPoint() - QPoint(4, 4), QSize(8, 8)), zonas)

    def _medidas_de_caja(self, c):
        """El tamaño de una ventanita (y le hace lugar al dibujito de la izquierda)."""
        c.ensurePolished()
        c.nombre.ensurePolished()
        fm = c.fontMetrics()
        nombre = c.nombre.sizeHint().width() if c.nombre.text() else fm.horizontalAdvance("↻")
        c.setTextMargins(nombre + 6, 0, 0, 0)
        return QSize(fm.horizontalAdvance(max(c.text(), "000 mm", key=len)) + 28 + nombre + 6, fm.height() + 14)

    def _marcar(self, c):
        """Deja marcado el número (la unidad se queda): lo que se escriba lo reemplaza."""
        t = c.text()
        if t.endswith(" mm"):
            c.setSelection(0, len(t) - 3)
        else:
            c.selectAll()

    def _disco_en_pantalla(self):
        """El rectángulo que ocupa el disco de girar, con sus puntas de flecha (sobresalen 13 px)."""
        clavo, radio = self.asas["punto"], self.asas["radio"]
        q = list(self.asas["arco"] or (clavo - QPointF(radio, radio), clavo + QPointF(radio, radio)))
        for fin, antes in self.asas["puntas"]:
            d = fin - antes
            q.append(fin + d * (13 / (math.hypot(d.x(), d.y()) or 1.0)))
        return QRectF(QPolygonF(q).boundingRect()).toAlignedRect()

    def _lugar_junto_al_disco(self, disco, zonas, tam):
        """La esquina del número pegado al disco: a la derecha; si no entra o taparía algo (la flecha de subir, una
        tarjeta), a la izquierda, abajo o arriba. Mientras se gira se queda del lado en que estaba."""
        v, clavo = self.visor, self.asas["punto"].toPoint()
        w, h = tam.width(), tam.height()
        x, y = clavo.x() - w // 2, int(np.clip(clavo.y() - h // 2, 4, max(v.height() - h - 4, 4)))
        lados = [QRect(QPoint(a, b), tam) for a, b in (
            (disco.right() + SEP_DISCO, y), (disco.left() - SEP_DISCO - w, y),
            (x, disco.bottom() + SEP_DISCO), (x, disco.top() - SEP_DISCO - h))]
        orden = range(len(lados))
        if self._drag is not None and self.parte["lugar"] is not None:
            orden = (self.parte["lugar"], *orden)
        for k in orden:
            if v.rect().contains(lados[k]) and not any(lados[k].intersects(q) for q, p in zonas if p >= 100):
                self.parte["lugar"] = k
                return lados[k].topLeft()
        return self._colocar(w, h, disco, zonas).topLeft()

    def _en_pantalla(self, puntos, mvp):
        """El rectángulo de pantalla que ocupan esos puntos del mundo, o None si alguno queda detrás de la cámara."""
        h = np.c_[np.asarray(puntos, float), np.ones(len(puntos))] @ mvp.T      # todos de una vez
        if (h[:, 3] <= 1e-9).any():
            return None
        xs = (h[:, 0] / h[:, 3] + 1) / 2 * self.visor.width()
        ys = (1 - h[:, 1] / h[:, 3]) / 2 * self.visor.height()
        xs, ys = (xs.min(), xs.max()), (ys.min(), ys.max())
        return QRect(int(min(xs)), int(min(ys)), int(max(xs) - min(xs)) + 1, int(max(ys) - min(ys)) + 1)

    def _poner_guias(self):
        """Las líneas amarillas del imán: a lo largo de la coordenada pegada, abarcando las dos piezas."""
        if not self.guias:
            self.visor.set_capa("mover_facil_guias", None)
            return
        mn, mx = mf.caja(self.pieza, self.pos)
        segmentos = []
        for eje, c, nombre in self.guias:
            otra = next((o for o in self.otras() if o.nombre == nombre), None)
            a, b = (mn, mx) if otra is None else (np.minimum(mn, otra.mn), np.maximum(mx, otra.mx))
            largo = 1 if eje == 0 else 0
            p, q = np.array([0.0, 0.0, mn[2]]), np.array([0.0, 0.0, mn[2]])
            p[eje] = q[eje] = c
            if eje == 2:
                p[1] = q[1] = (mn[1] + mx[1]) / 2
            p[largo], q[largo] = a[largo] - 10, b[largo] + 10
            segmentos += [p, q]
        self.visor.set_capa("mover_facil_guias",
                            [("lineas", np.array(segmentos), temas.rgb_f(temas.color("aviso")), 2.5)])

    # ------------------------------------------------------------ mouse y teclado
    def que_hay(self, pos):
        """("flecha" | "arco", None), ("pieza", (id, parte tocada o None, punto)) o (None, None) bajo el cursor."""
        q = np.array([pos.x(), pos.y()])
        flecha = None
        if self.flecha:                                        # con sus puntas, que sobresalen
            base, punta = self.flecha
            u = (punta - base) / (math.hypot((punta - base).x(), (punta - base).y()) or 1.0)
            flecha = (base - u * 14, punta + u * 14)
        for tipo, puntos in (("flecha", flecha), ("arco", self.asas and self.asas["arco"])):
            if not puntos:
                continue
            xy = np.array([(p.x(), p.y()) for p in puntos])
            a, b = xy[:-1], xy[1:]
            t = np.clip(((q - a) * (b - a)).sum(1) / np.maximum(((b - a) ** 2).sum(1), 1e-9), 0, 1)
            if np.linalg.norm(a + (b - a) * t[:, None] - q, axis=1).min() <= 12:
                return tipo, None
        golpe = self.visor.cuerpo_bajo_cursor(pos)
        golpe = golpe if golpe is not None and golpe[0] in self.piezas else None
        if self.pieza is not None:
            parte = self.parte_bajo(pos, self.pieza, self.grupo, mf.matriz(self.pieza, self.pos))
            if parte is not None:
                punto = parte.get("toque", parte["p"])
                propia = golpe is None or golpe[0] in self.grupo
                if not propia:                  # otra pieza tapa lo tocado: es de ella
                    d = self.visor.rayo(pos)[1]
                    propia = float((punto - golpe[1]) @ d) <= 14 / self.visor.px_por_mm()
                if propia:
                    return "pieza", (golpe[0] if golpe and golpe[0] in self.grupo else self.pieza.id, parte, punto)
        if golpe is None:
            return None, None
        if self.pieza is not None and golpe[0] in self.grupo:
            return "pieza", (golpe[0], None, golpe[1])
        return "pieza", (golpe[0], self.parte_bajo(pos, self.preparar(golpe[0]), [golpe[0]], None), golpe[1])

    def apretar(self, pos, mods=Qt.NoModifier):
        if not self.aplicar_lo_escrito():
            return True
        self.medida = None                  # otro gesto: la medida de antes se va
        for caja in self.cajas:
            caja.setModified(False)
        if self.juntando is not None:
            self.tocar(pos)
            return True
        tipo, golpe = self.que_hay(pos)
        if tipo is None:                                # tocar afuera: se va el asa y todo lo dicho
            self._soltar_cajas()
            self.olvidar.stop()
            if self.parte is not None:
                self.tocar_parte(None)
            self.cartel, self.guias = "", []          # la unión queda: «Dar vuelta» sigue
            self.refrescar()
            return False
        sumar = mods & (Qt.ControlModifier | Qt.ShiftModifier)
        if tipo == "pieza" and (self.pieza is None or golpe[0] not in self.grupo or sumar):
            if self.pendiente():
                self.cartel = "Apretá Enter (o Esc) antes de mover otra pieza"
                self.refrescar()
                return True
            if self.fija is not None:
                self.cartel = "Estás editando un paso: es para esta pieza"
                self.refrescar()
                return True
            if sumar and self.pieza is not None:      # Ctrl o Mayús: suma o saca una pieza de lo que se mueve
                juntas = [i for i in self.grupo if i != golpe[0]] + ([] if golpe[0] in self.grupo else [golpe[0]])
                if juntas:
                    self.elegir(juntas[0], ids=juntas)
                return True
            self.elegir(golpe[0])
            self.a_mano = False
        self.olvidar.stop()
        self._soltar_cajas()
        self.visor.setFocus()
        self.tocado = True
        d = {"tipo": tipo, "pos": pos, "inicio": self.pos.copy(), "foto": self._foto(), "ignorar": self._encimadas(),
             "movido": False}
        if tipo == "pieza":
            rayo = self.visor.rayo(pos)[1]
            d["ident"], d["parte"] = golpe[0], golpe[1]
            d["z"] = float(golpe[2][2])
            d["rasante"] = abs(float(rayo[2])) < RASANTE
            d["punto"] = None if d["rasante"] else self._en_plano(pos, d["z"])
            d["de_pie"] = self._de_pie(golpe[2])
            # desde dónde se mide: la esquina o el centro tocados; de un borde o un lado, justo donde se apretó
            parte, bajo = golpe[1], self.visor.cuerpo_bajo_cursor(pos)
            d["tocado"] = np.array(parte["p"] if parte and parte["clase"] == "punto"
                                   else bajo[1] if bajo and bajo[0] == golpe[0] else golpe[2], float)
        elif tipo == "arco":
            punto, u = self.eje_de_la_parte()
            self.empezar_giro(u)
            d["centro"], d["eje"] = punto, u
            d["raya"] = self._de_canto(punto, u, self.asas["radio"], self.visor.matriz_mvp())      # se decide al apretar
            d["radio"] = self.asas["radio"]
            d["angulo"], d["girado"] = 0.0 if d["raya"] is not None else self._angulo(pos, punto, u), self.girado
        else:
            mn, mx = mf.caja(self.pieza, self.pos)
            d["tocado"] = (np.array(self.eje_de_la_parte()[0]) if self.parte
                           else np.array([(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mx[2]]))
            d["flecha"] = self.flecha
        self._drag = d
        return True

    def _soltar_cajas(self):
        for caja in self.cajas:
            caja.clearFocus()

    def _enderezar(self, corr, paso):
        """Lo casi derecho en un eje queda derecho (con Alt, que es a mano, no)."""
        if paso < 1:
            return corr
        lejos = np.abs(corr).max()
        return np.where(np.abs(corr) <= min(DERECHO * lejos, DERECHO_PX / self.visor.px_por_mm()), 0.0, corr)

    def _en_plano(self, pos, z):
        o, r = self.visor.rayo(pos)
        if abs(r[2]) < 1e-9:
            return None
        return o + r * ((z - o[2]) / r[2])

    def _corrimiento(self, pos):
        """(x, y) que corresponde a mover el cursor desde donde se apretó, con tope: nunca sale disparada."""
        d, v = self._drag, self.visor
        px = v.px_por_mm()
        dx, dy = pos.x() - d["pos"].x(), pos.y() - d["pos"].y()
        tope = 1.5 * max(v.width(), v.height()) / px
        if not d["rasante"]:
            q = self._en_plano(pos, d["z"])
            if q is not None and d["punto"] is not None:
                corr = (q - d["punto"])[:2]
                if np.linalg.norm(corr) <= tope and abs(float(v.rayo(pos)[1][2])) >= RASANTE / 2:
                    return corr
        derecha = v.R[0][:2] / (np.linalg.norm(v.R[0][:2]) or 1.0)
        atras = -v.R[2][:2]          # hacia donde mira la cámara, sobre la cama
        atras = atras / np.linalg.norm(atras) if np.linalg.norm(atras) > 1e-6 else v.R[1][:2]
        return np.clip((derecha * dx - atras * dy) / px, -tope, tope)

    def _de_pie(self, punto):
        """(normal, punto) del plano parado por donde se agarró, si la cámara mira acostada (de frente o de costado)."""
        mirada = self.visor.R[2]
        if abs(float(mirada[2])) >= RASANTE:
            return None
        n = np.array([mirada[0], mirada[1], 0.0])
        return n / np.linalg.norm(n), np.asarray(punto, float)

    def _en_la_pantalla(self, pos):
        """(x, y, z) que se corrió el cursor sobre ese plano parado, con el mismo tope que sobre la cama."""
        v, (n, punto) = self.visor, self._drag["de_pie"]

        def en_el_plano(q):
            o, r = v.rayo(q)
            return o + r * float((punto - o) @ n / (r @ n))

        tope = 1.5 * max(v.width(), v.height()) / v.px_por_mm()
        return np.clip(en_el_plano(pos) - en_el_plano(self._drag["pos"]), -tope, tope)

    def _angulo(self, pos, centro, u):
        """Ángulo del cursor alrededor del eje (`centro`, `u`)."""
        o, rayo = self.visor.rayo(pos)
        cruce = float(rayo @ u)
        if abs(cruce) < 1e-6:
            return 0.0
        q = o + rayo * float((centro - o) @ u) / cruce - centro
        e1, e2 = _base_de(u)
        return math.degrees(math.atan2(float(q @ e2), float(q @ e1)))

    def arrastrar(self, pos, mods):
        d = self._drag
        if not d["movido"] and (pos - d["pos"]).manhattanLength() <= 3:
            return
        d["movido"], self.resalte = True, None
        paso = 0.1 if mods & Qt.AltModifier else 1.0
        meta = self.pos.copy()
        if d["tipo"] != "arco" and self.parte is not None:      # arrastrar la pieza mueve todo: el asa se va
            self.parte = None
        if d["tipo"] == "pieza":
            self.modo = "plano"
            if d["de_pie"] is None:
                corr = self._enderezar(self._corrimiento(pos), paso)
                meta[:2] = d["inicio"][:2] + np.round(corr / paso) * paso
                self.mover_a(meta, (0, 1), iman=paso == 1.0, ignorar=d["ignorar"])     # con Alt, a mano: sin imán
            else:                  # mirando de frente o de costado: la pieza sigue al mouse, para arriba y para abajo
                corr = self._enderezar(self._en_la_pantalla(pos), paso)
                meta[:2] = d["inicio"][:2] + np.round(corr[:2] / paso) * paso
                if corr[2]:
                    altura = self.altura(d["inicio"])
                    meta[2] = d["inicio"][2] + round((altura + corr[2]) / paso) * paso - altura
                else:
                    meta[2] = d["inicio"][2]
                ejes = (*(i for i in (0, 1) if abs(self.visor.R[0][i]) > 0.05), 2)     # el imán no la mueve en hondo
                if abs(corr[2]) > np.linalg.norm(corr[:2]):
                    self.modo = "altura"
                self.mover_a(meta, ejes, iman=paso == 1.0, ignorar=d["ignorar"], bajar=True)
            if np.linalg.norm(self.pos[:2]) > 1e-6:
                self.direccion = self.pos[:2] / np.linalg.norm(self.pos[:2])
        elif d["tipo"] == "flecha":
            self.modo = "altura"
            altura = self.altura(d["inicio"])
            z = self._z_en_pantalla()
            mm = QPointF.dotProduct(pos - d["pos"], z) / QPointF.dotProduct(z, z)
            meta[:3] = d["inicio"][:3]
            meta[2] += round((altura + mm) / paso) * paso - altura
            self.mover_a(meta, (2,), iman=paso == 1.0, ignorar=d["ignorar"], bajar=True)
        else:
            if d["raya"] is not None:      # de canto: a lo largo de la raya, y un radio recorrido son 57°
                a = math.degrees(QPointF.dotProduct(pos - d["pos"], d["raya"]) / d["radio"])
            else:
                a = (self._angulo(pos, d["centro"], d["eje"]) - d["angulo"] + 180) % 360 - 180
            paso = 1.0 if mods & Qt.ShiftModifier else 15.0
            falta = signado(round(a / paso) * paso - (self.girado - d["girado"]))
            if falta:
                self.girar(falta, ignorar=d["ignorar"])
            return
        self._medir(d["inicio"], d["tocado"])
        self.refrescar()

    def soltar(self):
        d, self._drag = self._drag, None
        if d and d["tipo"] != "pieza" and not d["movido"] and self.tocado_grupo:
            # «tocá otra vez» también vale si el asa quedó justo ahí
            golpe = self.visor.cuerpo_bajo_cursor(d["pos"])
            if golpe is not None and golpe[0] in self.grupo and len(self.grupo) > 1:
                d = d | {"tipo": "pieza", "ident": golpe[0], "parte": None}
        if d and d["tipo"] == "pieza" and not d["movido"]:      # un toque sin arrastrar: el asa de esa parte
            self.tocar_pieza(d["ident"], d["parte"], d["pos"])
        else:
            if d:
                self.anotar(d["foto"])
                self.olvidar.start()
            self.refrescar()
            if d and self.medida_vale():          # queda abierta, lista para teclear
                self.caja_medida.setFocus(Qt.ShortcutFocusReason)
                self._marcar(self.caja_medida)

    def tocar_pieza(self, ident, parte, pos):
        """Un toque. En un componente, el primero es para todas sus piezas y el segundo, solo para la tocada."""
        if self.comp is not None and len(self.grupo) > 1 and self.fija is None and not self.a_mano and not self.pendiente():
            if self.tocado_grupo:
                self.elegir(ident, solo=True)
                parte = self.parte_bajo(pos, self.pieza, self.grupo, None)
            else:
                self.tocado_grupo = True
        self.tocar_parte(parte)

    def aviso_conjunto(self):
        if self.comp is None or len(self.grupo) < 2 or self.a_mano or self.fija is not None:
            return ""
        return f"Se mueven las {len(self.grupo)} piezas. Tocá otra vez para mover solo esta."

    def subir(self, mm):
        if self.pieza is None:
            return
        meta = self.pos.copy()
        meta[2] += mm
        self.modo, self.parte, self.medida = "altura", None, None
        self.mover_a(meta, (2,), iman=False, ignorar=self._encimadas())

    def _tecla_en_la_medida(self, caja, e):
        t = e.type()
        if t in (QEvent.KeyPress, QEvent.ShortcutOverride):
            tecla, ctrl = e.key(), e.modifiers() & Qt.ControlModifier
            if tecla in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
                if t == QEvent.ShortcutOverride:
                    e.accept()
                elif tecla == Qt.Key_Escape:          # cierra la ventanita y deja el último valor bueno
                    for c in self.cajas:
                        c.setModified(False)
                        c.setStyleSheet("")
                    self.cartel, self.medida = "", None
                    self.olvidar.stop()
                    self._soltar_cajas()
                    self.visor.setFocus()
                    self.refrescar()
                elif self._enter_en_la_medida():
                    self.visor.setFocus()
                    self.refrescar()
                return True                 # Enter en la medida aplica el número; no sigue hasta la tarjeta
            if tecla in (Qt.Key_Tab, Qt.Key_Backtab):
                if t == QEvent.KeyPress:
                    a_la_vista = [c for c in self.cajas if c.isVisible()]
                    otra = a_la_vista[(a_la_vista.index(caja) + 1) % len(a_la_vista)]
                    otra.setFocus(Qt.TabFocusReason)
                    self._marcar(otra)
                return True
            if not any(c.isModified() for c in self.cajas):      # sin nada a medio escribir, las teclas de siempre
                if e.matches(QKeySequence.Undo) and self.historia:
                    if t == QEvent.KeyPress:
                        self.deshacer()
                    e.accept()
                    return True
                if tecla in (Qt.Key_Up, Qt.Key_Down) and ctrl:
                    if t == QEvent.KeyPress:
                        self._ctrl_flecha(e)
                    e.accept()
                    return True
        # se va a escribir en la tarjeta: lo de acá vale (la tarjeta se lee entera y lo pisaba)
        if (t == QEvent.FocusOut and self.visor is not None and isinstance(destino := QApplication.focusWidget(), QLineEdit)
                and self.panel.isAncestorOf(destino)):
            self.aplicar_lo_escrito()
        if t in (QEvent.FocusIn, QEvent.MouseButtonRelease):
            # después del clic, que si no deja el cursor en el medio y lo escrito se pega al número que había
            QTimer.singleShot(0, lambda: self._marcar(caja) if self.visor is not None and not caja.isModified() else None)
        return False

    def _ctrl_flecha(self, e):
        paso = 0.1 if e.modifiers() & Qt.AltModifier else 1.0
        self.gesto(self.subir, paso if e.key() == Qt.Key_Up else -paso)

    def eventFilter(self, obj, e):
        t = e.type()
        if obj in self.cajas:
            return self._tecla_en_la_medida(obj, e)
        if obj is self.panel:
            if t in (QEvent.Move, QEvent.Resize, QEvent.Show) and self.visor is not None:
                self.refrescar()
            return False
        if (t in (QEvent.KeyPress, QEvent.ShortcutOverride) and self.pieza is not None and self.juntando is None
                and e.text() and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier)
                # un número va a la medida aunque esté cerrada; con la ventanita a la vista, también las letras y signos
                # (un parámetro, «cm»): si no, abrían la herramienta del atajo (B-2646)
                and (e.text() in "0123456789-.," or not self.caja_medida.isHidden()
                     and e.text().isprintable() and not e.text().isspace())):
            if t == QEvent.KeyPress:           # lo tecleado sobre el dibujo va a la medida, no se pierde
                self.caja_medida.show()        # si no estaba, antes de darle el foco
                self.caja_medida.setFocus(Qt.ShortcutFocusReason)
                self.caja_medida.setText(e.text())
                self.caja_medida.setModified(True)
                self.refrescar()
                self.caja_medida.deselect()
                QTimer.singleShot(0, self.caja_medida.deselect)
            e.accept()
            return True
        if t == QEvent.Resize:
            self._reacomodar()
        elif t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            return self.apretar(e.position(), e.modifiers())
        elif t == QEvent.MouseButtonDblClick and e.button() == Qt.LeftButton:
            if self.juntando is not None or self.que_hay(e.position())[0] is None:
                return self.juntando is not None
            return self.apretar(e.position(), e.modifiers())           # el segundo toque de un doble clic vale como otro toque
        elif t in (QEvent.KeyPress, QEvent.ShortcutOverride) and e.key() == Qt.Key_Escape and self.juntando is not None:
            if t == QEvent.KeyPress:
                self.salir_de_juntar()         # Esc sale de «Llevar a…»; otro Esc deshace todo
            e.accept()
            return True
        elif t == QEvent.MouseMove:
            if self.juntando is not None:
                if not e.buttons():
                    self.sobre(e.position())
                    self.visor.setCursor(Qt.PointingHandCursor)
                    return True
                return False
            if self._drag is not None:
                if e.buttons() & Qt.LeftButton:
                    self.arrastrar(e.position(), e.modifiers())
                else:
                    self.soltar()
                return True
            if not e.buttons():
                self.pasar(e.position())
        elif t == QEvent.MouseButtonRelease and e.button() == Qt.LeftButton and self._drag is not None:
            self.soltar()
            return True
        elif (t in (QEvent.KeyPress, QEvent.ShortcutOverride) and e.key() in (Qt.Key_Up, Qt.Key_Down)
              and e.modifiers() & Qt.ControlModifier):
            if t == QEvent.KeyPress:
                self._ctrl_flecha(e)
            e.accept()
            return True
        return False

    def pasar(self, pos):
        """El mouse encima, sin apretar: resalta la parte que se tocaría."""
        if self._por_preparar:            # todavía preparando: se mira al terminar, sin frenar la ventana
            self._mirada = pos
            return
        tipo, golpe = self.que_hay(pos)
        parte = golpe[1] if tipo == "pieza" else None
        if parte is not None and self.pieza is not None and golpe[0] not in self.grupo and self.pendiente():
            parte = None
        antes = self.resalte
        self.resalte, self.matriz_resalte = parte, None
        if parte is not None or antes is not None:
            self._pintar_partes()
            self.dibujo.update()
        if tipo == "flecha":
            self.visor.setCursor(Qt.SizeVerCursor)
        elif tipo is not None:
            self.visor.setCursor(Qt.OpenHandCursor)
        else:
            self.visor.unsetCursor()

    def _pintar_partes(self):
        """Lo tocado, tu parte de «Llevar a…» y lo que se va a tocar, en naranja sobre el modelo."""
        aviso = temas.rgb_f(temas.color("aviso"))
        parte = self.parte if self.juntando is None else None
        for capa, r, m, alfa, ancho in (
                ("parte", parte and parte["r"], parte and self.matriz_de_la_vista(), 0.45, 5),
                ("origen", self.juntando and self.juntando["a"], None, 0.3, 3),
                ("resalte", self.resalte, self.matriz_resalte, 0.3, 3)):
            prims = None
            if r is not None and len(r["dibujo"]) > 1:
                x = r["dibujo"] if m is None else r["dibujo"] @ m[:3, :3].T + m[:3, 3]
                if r["clase"] == "linea" and not r["redondo"] or r["texto"] == "Este círculo":
                    prims = [("lineas", np.repeat(x, 2, axis=0)[1:-1], aviso, ancho + 1)]
                else:
                    if "contorno" not in r:
                        r["contorno"] = _contorno(x)
                    prims = [("tris", x, aviso, alfa), ("lineas", x[r["contorno"]].reshape(-1, 3), aviso, ancho - 1)]
            self.visor.set_capa(f"mover_facil_{capa}_parte", prims)

    def cerrar(self):
        self.olvidar.stop()
        self.preparador.stop()
        self.ctx.ventana._actualizar_deshacer()
        v, self.visor = self.visor, None
        v.removeEventFilter(self)
        self.panel.removeEventFilter(self)
        v.camara_cambiada.disconnect(self.refrescar)
        for ident in self.grupo:
            v.transformaciones.pop(ident, None)
        for capa in ("original", "elegida", "tinte", "guias", "fantasma", "parte_parte", "origen_parte", "resalte_parte"):
            v.set_capa(f"mover_facil_{capa}", None)
        v.unsetCursor()
        for w in (self.dibujo, self.barra, *self.cajas, self.boton_otro, self.boton_apoyar_aviso):
            w.hide()
            w.deleteLater()
        v.update()
