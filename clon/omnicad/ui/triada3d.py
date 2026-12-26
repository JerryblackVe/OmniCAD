# -*- coding: utf-8 -*-
"""
Tríada del Boceto 3D (3D Sketch Manipulator de Fusion [SKT-CREATE-3D-SKETCH, SKT-3D-SKETCH]) y el dibujo con el
ratón en la vista 3D. La tríada tiene tres ejes (rojo X, verde Y, azul Z), tres planos y tres asas de giro:
  - clic en un plano lo vuelve el plano activo (también Alt, que los recorre);
  - arrastrar un eje mueve la tríada a lo largo de él; arrastrar un asa de giro la rota alrededor de ese eje
    («Restablecer orientación» la vuelve a los ejes del boceto);
  - cada clic de una herramienta pone un punto en el plano activo (o sobre un punto 3D cercano) y la tríada se muda
    al último punto, como en Fusion; también sobre un eje o un asa de giro: esos solo se activan al arrastrar.
Herramientas: seleccionar (arrastra puntos y curvas 3D en el plano activo, con el solver 3D detrás), línea (encadena),
spline (Intro o doble clic la termina), punto, arco de 3 puntos (inicio, fin, paso), círculo (centro y radio),
rectángulo (2 esquinas), elipse (centro, eje mayor, punto del menor), cónica (inicio, fin, vértice) y texto (un clic).
`Triada` es la geometría pura; `Interaccion3D` filtra los eventos del lienzo del boceto mientras la casilla
«Boceto 3D» está activa (el botón izquierdo; el medio y el derecho siguen navegando).
"""
import math

import numpy as np
from PySide6.QtCore import QEvent, QObject, Qt

from ..restricciones import ErrorBoceto
from ..restricciones import boceto3d as b3
from ..restricciones import inferencia3d as inf3
from ..restricciones.boceto import validar_cota_pedida
from ..timeline.parametros import ANGULO, LONGITUD, ErrorExpresion
from . import formato
from .editor_boceto_comun import TOL_PX

PLANOS = {"xy": (0, 1, 2), "yz": (1, 2, 0), "zx": (2, 0, 1)}       # (eje u, eje v, normal) como filas de R
COLORES = ((0.9, 0.2, 0.2), (0.2, 0.75, 0.25), (0.2, 0.4, 1.0))
PUNTOS_HERRAMIENTA = {"linea": 2, "punto": 1, "arco": 3, "circulo": 2, "rectangulo": 2, "elipse": 3, "conica": 3,
                      "texto": 1}
_ASA_PX, _LARGO_PX = 10, 90
_AREA_ASA_PX2 = 120            # un asa de plano más chata que esto se ve de canto (una raya sobre un eje): no toma el clic
_CLIC_PX = 4                   # hasta cuántos px de temblor un clic sobre un asa sigue siendo un clic
_AYUDA_PX = 10                 # a cuántos px del cursor se engancha una ayuda de dibujo (BOC-47)
_COLOR_AYUDA = (0.2, 0.85, 0.95)


def _giro(eje, angulo):
    k = np.asarray(eje, float) / np.linalg.norm(eje)
    kx = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.identity(3) + math.sin(angulo) * kx + (1 - math.cos(angulo)) * kx @ kx


def _rayo_plano(o, d, origen, normal):
    den = float(d @ normal)
    if abs(den) < 1e-9:
        return None
    return o + d * float((origen - o) @ normal) / den


class Triada:
    """Tríada en coordenadas del boceto: `origen`, `R` (filas = ejes x, y, z de la tríada) y `plano` activo."""

    def __init__(self):
        self.origen, self.R, self.plano = np.zeros(3), np.identity(3), "xy"

    def reiniciar_orientacion(self):
        self.R = np.identity(3)

    def base(self):
        """(u, v, normal) del plano activo."""
        i, j, k = PLANOS[self.plano]
        return self.R[i], self.R[j], self.R[k]

    def ciclar_plano(self):
        orden = list(PLANOS)
        self.plano = orden[(orden.index(self.plano) + 1) % 3]

    def punto_en_plano(self, o, d, por=None):
        """Donde el rayo (o, d) corta el plano activo que pasa por `por` (la tríada si no se da)."""
        return _rayo_plano(o, d, self.origen if por is None else np.asarray(por, float), self.base()[2])

    def parametro_en_eje(self, k, o, d):
        """Parámetro a lo largo del eje k (desde el origen) del punto del eje más cercano al rayo."""
        a = self.R[k]
        w = self.origen - o
        b = float(a @ d)
        den = 1 - b * b
        if den < 1e-9:
            return None
        return (b * float(d @ w) - float(a @ w)) / den

    def angulo_en_giro(self, k, o, d):
        """Ángulo (rad) del punto del rayo sobre el plano perpendicular al eje k, medido desde el eje siguiente."""
        p = _rayo_plano(o, d, self.origen, self.R[k])
        if p is None:
            return None
        w = p - self.origen
        return math.atan2(float(w @ self.R[(k + 2) % 3]), float(w @ self.R[(k + 1) % 3]))

    def girar(self, k, angulo):
        self.R = self.R @ _giro(self.R[k], angulo).T

    def asas(self, largo):
        """Geometría de las asas (coordenadas del boceto) para un eje de `largo` mm: {("eje", k): (origen, punta),
        ("plano", nombre): esquinas 4x3, ("giro", k): (arco Nx3, punto del asa)}."""
        o, salida = self.origen, {}
        for k in range(3):
            salida[("eje", k)] = (o, o + self.R[k] * largo)
            a, b = self.R[(k + 1) % 3], self.R[(k + 2) % 3]
            arco = np.array([o + 0.8 * largo * (math.cos(t) * a + math.sin(t) * b) for t in np.linspace(0.3, 1.27, 12)])
            salida[("giro", k)] = (arco, arco[6])
        for nombre, (i, j, _k) in PLANOS.items():
            u, v = self.R[i] * largo, self.R[j] * largo
            salida[("plano", nombre)] = np.array([o + 0.15 * u + 0.15 * v, o + 0.4 * u + 0.15 * v,
                                                  o + 0.4 * u + 0.4 * v, o + 0.15 * u + 0.4 * v])
        return salida


def modelo_de_la_vista(vis, lienzo):
    """B-1056: lo que se ve del modelo (otros bocetos, cuerpos, construcción) donde se engancha el cursor del boceto que
    edita `lienzo` (`timeline.enganche.Modelo`), o None sin documento."""
    estado = lienzo.estado_referencias()
    if estado is None:
        return None
    from ..timeline.enganche import modelo_de
    ocultos = set(vis._ocultos) | set(vis._excluir_bocetos)
    if not vis.config.visibilidad.get("bocetos", True):
        ocultos |= set(estado.bocetos)
    return modelo_de(estado, lienzo.op_boceto, ocultos, tuple(k for k, si in vis.config.origen.items() if si))


def _dist_segmento(q, a, b):
    ab = b - a
    t = max(0.0, min(1.0, float((q - a) @ ab) / max(float(ab @ ab), 1e-12)))
    return float(np.linalg.norm(q - (a + t * ab))), t


def _dentro(q, esquinas):
    """¿`q` está sobre el cuadrado de un asa de plano (4 esquinas en px) que se ve como tal?"""
    d1, d2 = esquinas[2] - esquinas[0], esquinas[3] - esquinas[1]
    if abs(float(d1[0] * d2[1] - d1[1] * d2[0])) / 2 < _AREA_ASA_PX2:
        return False
    lados = [float((b - a)[0] * (q - a)[1] - (b - a)[1] * (q - a)[0])
             for a, b in zip(esquinas, esquinas[1:] + esquinas[:1], strict=True)]
    return all(c >= 0 for c in lados) or all(c <= 0 for c in lados)


# B-2002: herramienta del boceto (cinta, menús, atajos, Esc) → la del Boceto 3D. Las que no están acá no existen en 3D.
EN_3D = {"linea": "linea", "spline_ajuste": "spline", "punto": "punto", "seleccionar": "seleccionar", "arco": "arco",
         "circulo": "circulo", "rectangulo": "rectangulo", "elipse": "elipse", "conica": "conica", "texto": "texto",
         "cota": "cota"}
A_2D = {en_3d: en_2d for en_2d, en_3d in EN_3D.items()}


def _medir(boceto, entidades, angulo, cota=None):
    """(punto donde va el rótulo, medida actual) de una cota 3D, en coordenadas del boceto: mm o grados. `cota`: la
    guardada; sin ella, lo que mediría una nueva."""
    g = b3.datos(boceto)
    tramos = [np.array([g["puntos"][p] for p in (g["curvas"][e]["puntos"] if e in g["curvas"] else (e,))], float)
              for e in entidades]
    ancla = np.mean([t.mean(axis=0) for t in tramos], axis=0)
    if angulo:
        reves = b3.al_reves(g, *entidades) if cota is None else cota.get("al_reves", False)
        P = {p: np.array(x, float) for p, x in g["puntos"].items()}
        return ancla, math.degrees(b3.medir_angulo(g, P, *entidades, reves))
    puntos = np.concatenate(tramos)
    return ancla, float(np.linalg.norm(puntos[-1] - puntos[0]))


def rotulos_cotas(boceto, plano):
    """[(punto en el mundo, texto)] de las cotas 3D, en el orden de `datos(boceto)["cotas"]`."""
    salida = []
    for cota in b3.datos(boceto)["cotas"].values():
        angulo = cota.get("tipo") == "angulo"
        ancla, medida = _medir(boceto, cota["entidades"], angulo, cota)
        texto = f"{formato.numero(medida)}°" if angulo else f"{formato.numero(formato.longitud(medida))} {formato.sufijo()}"
        salida.append((b3.a_mundo(plano, ancla), texto))
    return salida


class Interaccion3D(QObject):
    """Dibujo y edición del Boceto 3D con el ratón y la tríada (filtro de eventos del lienzo del boceto)."""

    def __init__(self, modo):
        super().__init__()
        self.modo, self.triada = modo, Triada()
        self.picks, self.seleccion, self.arrastre, self.cursor = [], [], None, None
        self._clic_asa = None              # dónde se presionó un asa con una herramienta de dibujo, hasta que haya arrastre
        self.activo = False
        self.ayuda = None                  # `Ayuda3D` bajo el cursor: alineación, punto medio, intersección, tangente…
        self._proy = None                  # (clave, `Proyeccion`): el boceto 3D visto desde el plano activo
        self.uniones = {}                  # punto del clic (redondeado) → restricciones 3D que deja su ayuda (BOC-74)
        self.refs_clic = {}                # punto del clic (redondeado) → referencia del modelo que sigue (B-1056)
        self._ayuda_clic = None

    # ------------------------------------------------------------ atajos al modo boceto
    @property
    def visor(self):
        return self.modo.v.visor

    @property
    def herramienta(self):
        """La que está en la mano en el boceto (la paleta del Boceto 3D la refleja); None: no hace nada en 3D."""
        return EN_3D.get(self.modo.lienzo.herramienta) if self.modo.lienzo is not None else None

    def activar(self, valor):
        self.activo, self.arrastre = bool(valor), None
        self.cambiar_herramienta()

    def cambiar_herramienta(self, *_):
        """H23: la figura a medias se descarta (como en 2D), y la nueva nace donde se hace clic."""
        self.picks, self.uniones, self.refs_clic, self._clic_asa = [], {}, {}, None
        self._sin_ayuda()
        self.dibujar()

    def reiniciar(self):
        """«Restablecer orientación de la tríada» de Fusion: vuelve a los ejes del boceto."""
        self.triada.reiniciar_orientacion()
        self.dibujar()

    def a_pantalla(self, p):
        """Punto del boceto [x, y, z] → posición en el lienzo (QPointF) o None."""
        return self.visor.proyectar(b3.a_mundo(self.modo.plano, p))

    def _rayo(self, pos):
        o, d = self.visor.rayo(pos)
        pl = self.modo.plano
        return np.array(b3.a_boceto(pl, o)), np.array(b3.a_boceto(pl, d, vector=True))

    def _largo(self):
        return _LARGO_PX / max(self.visor.px_por_mm(), 1e-9)

    def _px(self, p):
        q = self.a_pantalla(p)
        return None if q is None else np.array([q.x(), q.y()])

    # ------------------------------------------------------------ elegir
    def asa_en(self, pos):
        q = np.array([pos.x(), pos.y()])
        mejor = None
        for clave, geo in self.triada.asas(self._largo()).items():
            if clave[0] == "eje":
                a, b = self._px(geo[0]), self._px(geo[1])
                if a is None or b is None:
                    continue
                d, t = _dist_segmento(q, a, b)
                if t < 0.45:                   # cerca del origen mandan los planos
                    continue
            elif clave[0] == "giro":
                p = self._px(geo[1])
                if p is None:
                    continue
                d = float(np.linalg.norm(q - p))
            else:
                esquinas = [self._px(p) for p in geo]
                if any(e is None for e in esquinas) or not _dentro(q, esquinas):
                    continue
                d = 0.0                         # H58: solo apuntándolo de verdad; al lado, se dibuja
            if d <= _ASA_PX and (mejor is None or d < mejor[0]):
                mejor = (d, clave)
        return None if mejor is None else mejor[1]

    def punto_en(self, pos, radio=8):
        """Id del punto 3D más cercano al cursor (a menos de `radio` px) o None."""
        q = np.array([pos.x(), pos.y()])
        mejor = None
        for pid, p in b3.datos(self.modo.boceto)["puntos"].items():
            s = self._px(p)
            if s is not None and np.linalg.norm(s - q) <= radio and (mejor is None or np.linalg.norm(s - q) < mejor[0]):
                mejor = (float(np.linalg.norm(s - q)), pid)
        return None if mejor is None else mejor[1]

    def curva_en(self, pos, radio=6):
        q = np.array([pos.x(), pos.y()])
        b, pl = self.modo.boceto, self.modo.plano
        for cid in b3.datos(b)["curvas"]:
            try:
                poli = b3.polilineas_de(b, cid, pl)
            except ErrorBoceto:
                continue
            for linea in poli:
                pts = [self.visor.proyectar(p) for p in linea]
                pts = [np.array([p.x(), p.y()]) for p in pts if p is not None]
                if any(_dist_segmento(q, a, c)[0] <= radio for a, c in zip(pts, pts[1:], strict=False)):
                    return cid
        return None

    def _punto_cursor(self, pos):
        """Punto del boceto bajo el cursor: un punto 3D existente si está cerca; si no, el del plano activo, ajustado a la
        ayuda de dibujo que haya (medio, intersección, tangente, alineación)."""
        self._ayuda_clic = None
        pid = self.punto_en(pos)
        if pid is not None:
            return np.array(b3.datos(self.modo.boceto)["puntos"][pid], float)
        p = self.triada.punto_en_plano(*self._rayo(pos))
        self._ayuda_clic = ayuda = self._ayuda_en(p, pos)
        return ayuda.punto if ayuda is not None else p

    # ------------------------------------------------------------ ayudas de dibujo (BOC-47)
    def _proyeccion(self):
        """El boceto 3D visto desde el plano activo (ver `restricciones/inferencia3d.py`): se rehace solo si cambió la
        tríada o la geometría."""
        u, v, _n = self.triada.base()
        g = b3.datos(self.modo.boceto)
        clave = (tuple(np.round(self.triada.origen, 9)), tuple(np.round(u, 9)), tuple(np.round(v, 9)),
                 tuple((k, tuple(p)) for k, p in g["puntos"].items()),
                 tuple((k, c["tipo"], tuple(c["puntos"]), c.get("radio"), tuple(c.get("normal", ())),
                        tuple(c.get("eje_mayor", ())), c.get("radio_menor")) for k, c in g["curvas"].items()))
        if self._proy is None or self._proy[0] != clave:
            self._proy = (clave, inf3.proyectar(self.modo.boceto, self.modo.plano, self.triada.origen, u, v))
        return self._proy[1]

    def _ayuda_en(self, p, pos):
        """La mejor ayuda de dibujo del cursor en `pos` (`p`: su punto en el plano activo), solo con una herramienta de
        dibujo. shortcut: la tolerancia en mm es la del objetivo de la vista; en perspectiva varía con la profundidad."""
        if self.herramienta in (None, "seleccionar"):
            return None
        tol = _AYUDA_PX / max(self.visor.px_por_mm(), 1e-9)
        lista = inf3.ayudas(self._proyeccion(), p, tol, self.picks[-1] if self.picks else None, previa=self.ayuda,
                            rayo=self._rayo(pos), modelo=modelo_de_la_vista(self.visor, self.modo.lienzo),
                            plano=self.modo.plano)
        return lista[0] if lista else None

    def _asa_que_manda(self, pos):
        """El asa de la tríada bajo el cursor; sobre el plano de una de sus asas gana un punto (del boceto o del modelo)
        que esté ahí: B-1056, el centro de un círculo en el origen, donde arranca la tríada. Con el punto de partida puesto,
        «Horizontal» y «Alineado con el eje Y» ganan a un asa de plano o de eje (B-1420: el asa es para empezar, no para seguir)."""
        asa = self.asa_en(pos)
        if asa is None or asa[0] not in ("plano", "eje") or self.herramienta in (None, "seleccionar"):
            return asa
        if asa == ("plano", self.triada.plano):
            return None                         # H58: elegir el plano que ya está activo no hace nada: se dibuja
        if asa[0] == "plano" and self.punto_en(pos) is not None:
            return None
        a = self._ayuda_en(self.triada.punto_en_plano(*self._rayo(pos)), pos)
        if a is None:
            return asa
        alineado = bool(self.picks) and a.tipo in ("horizontal", "vertical")
        return None if alineado or (asa[0] == "plano" and a.ref is not None and a.inferencia.clase == 0) else asa

    def _sin_ayuda(self):
        self.ayuda = None
        lz = self.modo.lienzo
        if lz is not None and lz.ayuda_3d is not None:
            lz.ayuda_3d = None
            lz.update()

    def _actualizar_ayuda(self, pos):
        """Con el ratón quieto sobre el plano activo: busca la ayuda y le avisa al lienzo (marcador y etiqueta)."""
        nueva = None
        if self.herramienta != "cota" and self.punto_en(pos) is None and self._asa_que_manda(pos) is None:   # acotar no engancha
            nueva = self._ayuda_en(self.triada.punto_en_plano(*self._rayo(pos)), pos)
        q = None if nueva is None else self.a_pantalla(nueva.punto)
        if q is None:
            nueva = None
        cambio = (nueva is None) != (self.ayuda is None) or (nueva is not None and (
            nueva.tipo != self.ayuda.tipo or not np.allclose(nueva.punto, self.ayuda.punto)))
        self.ayuda = nueva
        lz = self.modo.lienzo
        lz.ayuda_3d = None if nueva is None else (q, nueva.tipo, nueva.etiqueta)
        if cambio:
            lz.update()
        return cambio

    # ------------------------------------------------------------ eventos
    def eventFilter(self, obj, ev):
        if not self.activo or self.modo.paleta is None:
            return False
        t = ev.type()
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) and ev.button() == Qt.LeftButton:
            return self.presionar(ev.position(), t == QEvent.MouseButtonDblClick)
        if t == QEvent.MouseMove:
            return self.mover(ev.position())
        if t == QEvent.MouseButtonRelease and ev.button() == Qt.LeftButton:
            return self.soltar()
        if t == QEvent.KeyPress:
            return self.modo.atajo_en_gris(ev) or self.tecla(ev.key())
        return False

    # ------------------------------------------------------------ cotas (BOC-86)
    def _cota_en(self, pos):
        """Id de la cota 3D cuyo rótulo está bajo el cursor, o None."""
        rotulos = self.visor._etiquetas.get("cotas3d", [])
        for kid, (_p, etiqueta) in zip(b3.datos(self.modo.boceto)["cotas"], rotulos, strict=False):
            if etiqueta.isVisibleTo(self.visor) and etiqueta.geometry().contains(pos.toPoint()):
                return kid
        return None

    def _acotar(self, pos):
        """Clic con «Cota»: una línea (su largo), dos puntos (su distancia), dos líneas (su ángulo) o una cota puesta."""
        kid = self._cota_en(pos)
        g = b3.datos(self.modo.boceto)
        if kid is not None:
            cota = g["cotas"][kid]
            self._pedir_cota(cota["entidades"], pos, cota.get("tipo") == "angulo")
            return
        pid = self.punto_en(pos)
        objetivo = pid if pid is not None else self.curva_en(pos)
        if objetivo is None:
            return
        lz = self.modo.lienzo
        tipo = b3.tipo_de(self.modo.boceto, objetivo)
        antes = self.seleccion[0] if len(self.seleccion) == 1 and self.seleccion[0] != objetivo else None
        antes_tipo = None if antes is None else b3.tipo_de(self.modo.boceto, antes)
        if tipo == "punto" and antes_tipo == "punto":
            self._pedir_cota([antes, objetivo], pos)
        elif tipo == "punto":
            lz._cerrar_entrada()
            self.seleccion = [objetivo]
            lz.mensaje.emit("Cota 3D: clic en el segundo punto.")
        elif tipo == "linea":
            angulo = antes_tipo == "linea" and lz.entrada is not None
            self._pedir_cota([antes, objetivo] if angulo else [objetivo], pos, angulo)
        else:
            lz.mensaje.emit("Cota 3D: una línea, dos puntos o dos líneas.")

    def _pedir_cota(self, entidades, pos, angulo=False):
        """La caja del valor. Si eso ya está acotado, se cambia esa cota."""
        lz = self.modo.lienzo
        cotas = b3.datos(self.modo.boceto)["cotas"]
        kid = next((k for k, c in cotas.items()
                    if set(c["entidades"]) == set(entidades) and (c.get("tipo") == "angulo") == angulo), None)
        if kid is not None:
            texto = cotas[kid]["expresion"]
        else:                                           # en mm: la caja la muestra en la unidad del documento
            texto = f"{_medir(self.modo.boceto, entidades, angulo)[1]:.3f}".rstrip("0").rstrip(".")
        self.seleccion = list(entidades)

        def poner_valor(nuevo):
            valor = lz.evaluar(nuevo, ANGULO if angulo else LONGITUD)
            validar_cota_pedida("angulo" if angulo else "distancia", valor)
            if angulo and not 0 < valor < 180:
                raise ErrorBoceto("El ángulo va entre 0° y 180°, sin incluirlos.")

            def poner(b):
                if kid is None:
                    b3.agregar_cota(b, entidades, nuevo, "angulo" if angulo else "distancia")
                else:
                    b3.datos(b)["cotas"][kid]["expresion"] = nuevo
                medidas = self._valores_cotas()
                if medidas is None:
                    raise ErrorBoceto("Hay otra cota rota: corregila primero.")
                resultado = b3.resolver(b, medidas)
                if not resultado.ok:
                    raise ErrorBoceto(resultado.mensaje or "La cota choca con lo que ya está fijado.")
            if not self._aplicar(poner):
                return False
            self.seleccion = []
            self.dibujar()
            return True

        def aceptar(valores):
            try:
                return poner_valor(valores[0].strip())
            except (ErrorExpresion, ValueError, ErrorBoceto) as e:
                raise ErrorBoceto(f"⚠ {e}") from e             # UX-9
        lz._abrir_entrada(["Cota (°)" if angulo else "Cota"], [texto], pos, aceptar, medidas=() if angulo else (0,))

    def presionar(self, pos, doble=False):
        if self.herramienta in ("cota", "seleccionar"):
            kid = self._cota_en(pos)
            if self.herramienta == "cota" or (kid is not None and doble):
                self._acotar(pos)
                self.dibujar()
                return True
            if kid is not None:
                self.seleccion = [kid]                  # Supr la borra
                self.dibujar()
                return True
        if doble:
            cid = self.curva_en(pos) if self.herramienta == "seleccionar" else None
            if cid is None or not self.editar_isoparametrica(cid):
                self._terminar_spline()
            return True
        asa, inicio = self._asa_que_manda(pos), None
        tri = self.triada
        if asa is not None and asa[0] != "plano":
            o, d = self._rayo(pos)
            inicio = tri.parametro_en_eje(asa[1], o, d) if asa[0] == "eje" else tri.angulo_en_giro(asa[1], o, d)
        if asa is not None and asa[0] == "plano":
            tri.plano = asa[1]
        elif inicio is not None:
            self.arrastre = (asa, inicio, tri.origen.copy(), tri.R.copy())
            self._clic_asa = pos if self.herramienta not in (None, "seleccionar") else None
        elif self.herramienta == "seleccionar":
            self._elegir(pos)
        elif self.herramienta:
            self._poner_punto(pos)
        self.dibujar()
        return True

    def _poner_punto(self, pos):
        p = self._punto_cursor(pos)
        h = self.herramienta
        if (p is None or self.picks and (h == "spline" or h in ("linea", "conica") and len(self.picks) == 1)
                and np.linalg.norm(np.subtract(p, self.picks[-1])) * self.visor.px_por_mm() < TOL_PX):
            return          # B-2268: como en el plano, un clic pegado al anterior (doble clic lento) no suma un punto
        u = inf3.uniones(self._proyeccion(), self._ayuda_clic)
        if u["punto"] or u["curva"]:
            self.uniones[self._clave(p)] = u
        else:
            self.uniones.pop(self._clave(p), None)         # un clic sin ayuda no hereda la de uno anterior en ese lugar
        ref = getattr(self._ayuda_clic, "ref", None)
        if ref is not None:
            self.refs_clic[self._clave(p)] = ref
        else:
            self.refs_clic.pop(self._clave(p), None)
        self.picks.append(p)
        self.triada.origen = np.array(p, float)
        self._crear()

    def _elegir(self, pos):
        lz = self.modo.lienzo
        if lz.seleccion:                        # H24: un clic elige esto y suelta lo 2D, como en el boceto plano
            lz.seleccion = []
            lz._notificar_seleccion()
            lz.update()
        pid = self.punto_en(pos)
        objetivo = pid if pid is not None else self.curva_en(pos)
        self.seleccion = [] if objetivo is None else [objetivo]
        if objetivo is None:
            return
        g = b3.datos(self.modo.boceto)
        puntos = [objetivo] if pid is not None else g["curvas"][objetivo]["puntos"]
        base = np.array(g["puntos"][puntos[0]], float)
        agarre = self.triada.punto_en_plano(*self._rayo(pos), por=base)
        if agarre is not None:
            if self._valores_cotas() is None:       # H128: arrastrar sin solver rompería las restricciones
                self.modo.lienzo.mensaje.emit("Hay una cota rota: corregila para poder arrastrar.")
                return
            self.modo.lienzo._instantanea()
            self.arrastre = ("geometria", agarre, {p: np.array(g["puntos"][p], float) for p in puntos}, base)

    def mover(self, pos):
        self.cursor = pos
        if self.arrastre is None:
            if self._actualizar_ayuda(pos) or self.picks:
                self.dibujar()
            return False                     # sin arrastre, el lienzo sigue viendo el ratón (navegación, hover)
        if self._clic_asa is not None:
            if (pos - self._clic_asa).manhattanLength() <= _CLIC_PX:
                return True
            self._clic_asa = None
        o, d = self._rayo(pos)
        tri = self.triada
        if self.arrastre[0] == "geometria":
            _, agarre, originales, base = self.arrastre
            p = tri.punto_en_plano(o, d, por=base)
            if p is not None:
                g = b3.datos(self.modo.boceto)
                for pid, xyz in originales.items():
                    g["puntos"][pid] = [float(c) for c in xyz + (p - agarre)]
                self._resolver()
                self.modo._capa3d()
        else:
            (tipo, k), inicio, origen, rot = self.arrastre
            tri.origen, tri.R = origen.copy(), rot.copy()      # se mide contra la tríada del momento de presionar
            if tipo == "eje":
                t = tri.parametro_en_eje(k, o, d)
                if t is not None:
                    tri.origen = origen + rot[k] * (t - inicio)
            else:
                a = tri.angulo_en_giro(k, o, d)
                if a is not None:
                    tri.R = rot.copy()
                    tri.girar(k, a - inicio)
        self.dibujar()
        return True

    def soltar(self):
        if self.arrastre is None:
            return False
        geometria = self.arrastre[0] == "geometria"
        movidos = self.arrastre[2] if geometria else ()
        clic, self._clic_asa = self._clic_asa, None
        self.arrastre = None
        if clic is not None:
            self._poner_punto(clic)
        elif geometria:
            lz = self.modo.lienzo
            if lz.historial and lz.historial[-1] == lz.b.a_dict():
                lz.historial.pop()              # un clic sin mover no deja un paso vacío de deshacer
            else:
                b3.soltar_del_modelo(self.modo.boceto, movidos)     # arrastrado a mano: ya no sigue al modelo
                lz.pila_rehacer.clear()
                self.modo._cambio()
        self.dibujar()
        return True

    def tecla(self, k):
        if k == Qt.Key_Escape and self.arrastre is not None and self.arrastre[0] == "geometria":      # H86
            self.arrastre = None
            self.modo.lienzo._restaurar(self.modo.lienzo.historial.pop())
            self.modo._capa3d()
        elif k == Qt.Key_Escape and (self.picks or self.seleccion or self._clic_asa is not None):
            self.picks, self.seleccion, self._clic_asa = [], [], None      # Esc con el botón sobre un asa: al soltar no se pone el punto
        elif k in (Qt.Key_Return, Qt.Key_Enter) and self.herramienta == "spline":
            self._terminar_spline()
        elif k in (Qt.Key_Delete, Qt.Key_Backspace) and self._borrar_elegido():
            lz = self.modo.lienzo
            if lz.seleccion:                            # lo 2D que también se ve elegido: con lo 3D, un solo Deshacer
                foto = lz.historial[-1]                 # la que tomó el borrado 3D
                lz.borrar_seleccion()
                if lz.historial[-1] is not foto:
                    lz.historial.pop()
        elif k == Qt.Key_Alt:
            self.triada.ciclar_plano()
        else:
            return False
        self.dibujar()
        return True

    def _borrar_elegido(self):
        """H24: Supr borra lo 3D elegido. False si no hay nada 3D elegido (o ya no existe): la tecla sigue su camino."""
        g = b3.datos(self.modo.boceto)
        ids = [i for i in self.seleccion if i in g["puntos"] or i in g["curvas"] or i in g["cotas"]]
        self.seleccion = []
        return bool(ids) and self._aplicar(lambda b: b3.borrar(b, ids))

    # ------------------------------------------------------------ crear geometría
    def _valores_cotas(self):
        """{id: medida} de las cotas 3D con los parámetros de ahora, o None si una expresión no se puede evaluar."""
        b = self.modo.boceto
        try:
            return {k: float(self.modo.lienzo.evaluar(c["expresion"], ANGULO if c.get("tipo") == "angulo" else LONGITUD))
                    for k, c in b3.datos(b)["cotas"].items()}
        except Exception:  # noqa: BLE001 — una expresión rota no frena el arrastre; el paso la avisará
            return None

    def _resolver(self):
        """Solver 3D con las cotas actuales (lo mismo que hará el paso del boceto)."""
        valores = self._valores_cotas()
        if valores is not None:
            b3.resolver(self.modo.boceto, valores)

    @staticmethod
    def _clave(p):
        return tuple(np.round(np.asarray(p, float), 6) + 0.0)

    def _dejar_uniones(self, picks, nuevo):
        """Las restricciones que dejaron las ayudas en los clics de lo recién creado (`nuevo`: id de la línea o del punto):
        al punto de cada clic y, con la línea, las de su último clic (perpendicular, eje). Solo las que ya se cumplen."""
        b = self.modo.boceto
        g, valores = b3.datos(b), self._valores_cotas()
        for p in picks:                     # B-1056: el punto enganchado al modelo lo sigue (como Incluir geometría 3D)
            ref = self.refs_clic.get(self._clave(p))
            pid = next((k for k, q in g["puntos"].items() if math.dist(q, p) < 1e-6), None) if ref else None
            if pid is not None:
                b3.vincular_punto(b, pid, {"tool": "snap", "refs": [ref]})
        if valores is None:
            return
        nuevo = None if isinstance(nuevo, list) else nuevo        # un rectángulo: sus clics se unen por posición
        for i, p in enumerate(picks):
            u = self.uniones.get(self._clave(p))
            if not u:
                continue
            pid = nuevo if nuevo in g["puntos"] else next((k for k, q in g["puntos"].items() if math.dist(q, p) < 1e-6), None)
            linea = nuevo if i == len(picks) - 1 and g["curvas"].get(nuevo, {}).get("tipo") == "linea" else None
            b3.aplicar_uniones(b, u, pid, linea, valores)

    def _aplicar(self, funcion, picks=()):
        lz = self.modo.lienzo
        lz._instantanea()                   # Ctrl+Z del boceto también deshace lo 3D
        try:
            self._dejar_uniones(picks, funcion(self.modo.boceto))
        except ErrorBoceto as e:
            lz._restaurar(lz.historial.pop())
            self.modo.v.mensaje(f"⚠ Boceto 3D: {e}", 7000)
            return False
        lz.pila_rehacer.clear()
        self.modo._cambio()
        return True

    def editar_isoparametrica(self, cid):
        """BOC-76: doble clic en una curva isoparamétrica con vínculo abre su dirección y su reparto; al aceptar se rehacen
        todas las curvas de esa llamada sobre la misma cara y el mismo punto (Ctrl+Z las vuelve). False si `cid` no es
        una."""
        b = self.modo.boceto
        origen = b3.datos(b)["curvas"][cid].get("origen", {})
        if origen.get("tool") != "isoparametric_curve":
            return False
        nuevo = _dialogo_iso(self.modo.lienzo, origen)
        if nuevo is None:
            return True
        from ..nucleo import geometria as geo
        from ..timeline import entidades as ent
        from ..timeline.operaciones import aristas_de_origen
        origen = {**b3.sin_indice(origen), **nuevo}
        try:
            curvas = aristas_de_origen(origen, self.modo.lienzo.estado_referencias())
        except geo.ErrorGeometria as e:
            curvas, motivo = [], str(e)
        except (ent.ErrorReferencia, ent.ReferenciaMalFormada):
            curvas, motivo = [], "la cara de las curvas ya no está en el modelo"
        else:
            motivo = "no queda ninguna curva sobre la cara"
        if not curvas:
            self.modo.v.mensaje(f"Curva isoparamétrica: {motivo}; queda como estaba.", 7000)
            return True
        ids = b3.grupo_de(b, cid)
        if self._aplicar(lambda b: b3.reemplazar_grupo(b, ids, curvas, self.modo.plano, origen)):
            self.seleccion = []
            self.modo.v.mensaje(f"Curva isoparamétrica: {len(curvas)} curva(s).", 4000)
        self.dibujar()
        return True

    def _crear(self):
        h, p = self.herramienta, self.picks
        if h == "spline" or len(p) < PUNTOS_HERRAMIENTA.get(h, 99):
            return
        u, v, n = self.triada.base()
        if h == "linea":
            self._aplicar(lambda b: b3.agregar_linea(b, p[0], p[1]), p)
            self.picks = [p[1]]               # la línea sigue desde el último punto (Esc corta)
            return
        self._aplicar(self.figura(h, p, u, v, n), p)
        self.picks = []

    def figura(self, h, p, u, v, n):
        """La acción que crea la figura de `h` con sus puntos `p` (clics, o tecleados en el panel) sobre el plano u, v, n."""
        if h == "punto":
            accion = lambda b: b3.agregar_punto(b, p[0], unir=False)  # noqa: E731
        elif h == "arco":
            accion = lambda b: b3.agregar_arco(b, p[0], p[2], p[1])  # noqa: E731
        elif h == "circulo":
            accion = lambda b: b3.agregar_circulo(b, p[0], np.linalg.norm(p[1] - p[0]), n)  # noqa: E731
        elif h == "rectangulo":
            accion = lambda b: b3.agregar_rectangulo(b, p[0], p[1], u, v)  # noqa: E731
        elif h == "elipse":
            eje = (p[1] - p[0]) - float((p[1] - p[0]) @ n) * n
            w = p[2] - p[0]
            menor = np.linalg.norm(np.cross(eje / max(np.linalg.norm(eje), 1e-12), w - float(w @ n) * n))
            accion = lambda b: b3.agregar_elipse(b, p[0], eje, menor, n)  # noqa: E731
        elif h == "conica":
            accion = lambda b: b3.agregar_conica(b, p[0], p[2], p[1], 0.5)  # noqa: E731
        else:
            pal = self.modo.paleta
            accion = lambda b: b3.agregar_texto(b, p[0], pal.texto3d.text(), pal.altura3d.value(), u, v)  # noqa: E731
        return accion

    def _terminar_spline(self):
        if self.herramienta != "spline" or len(self.picks) < 2:
            return False
        pts = list(self.picks)
        self.picks = []
        self._aplicar(lambda b: b3.agregar_spline(b, pts), pts)
        self.dibujar()
        return True

    # ------------------------------------------------------------ dibujo
    def dibujar(self):
        visor = self.visor
        if not self.activo:
            visor.set_capa("triada3d", None)
            return
        pl, tri = self.modo.plano, self.triada
        w = lambda p: b3.a_mundo(pl, p)  # noqa: E731
        prims = []
        for clave, geo in tri.asas(self._largo()).items():
            if clave[0] == "eje":
                prims.append(("lineas", np.array([w(geo[0]), w(geo[1])], np.float32), COLORES[clave[1]], 3.0))
            elif clave[0] == "giro":
                arco = np.array([w(p) for p in geo[0]], np.float32)
                segs = np.repeat(arco, 2, axis=0)[1:-1]
                prims.append(("lineas", segs, (0.55, 0.55, 0.55), 2.0))
                prims.append(("puntos", np.array([w(geo[1])], np.float32), COLORES[clave[1]], 9))
            else:
                e = [w(p) for p in geo]
                activo = clave[1] == tri.plano
                prims.append(("tris", np.array([e[0], e[1], e[2], e[0], e[2], e[3]], np.float32),
                              (0.25, 0.55, 1.0) if activo else (0.95, 0.75, 0.45), 0.6 if activo else 0.3))
        prims.append(("puntos", np.array([w(tri.origen)], np.float32), (0.9, 0.9, 0.9), 8))
        guia = list(self.picks)
        if self.picks and self.cursor is not None:
            c = self.ayuda.punto if self.ayuda is not None else self.triada.punto_en_plano(*self._rayo(self.cursor))
            if c is not None:
                guia.append(c)
        if self.ayuda is not None:                    # las guías de la ayuda (alineación, tangente…) y el punto al que engancha
            for a, c in self.ayuda.guias:
                prims.append(("lineas", np.array([w(a), w(c)], np.float32), _COLOR_AYUDA, 1.5))
            prims.append(("puntos", np.array([w(self.ayuda.punto)], np.float32), _COLOR_AYUDA, 9))
        if len(guia) >= 2:
            pts = np.array([w(p) for p in guia], np.float32)
            prims.append(("lineas", np.repeat(pts, 2, axis=0)[1:-1], (1.0, 0.6, 0.1), 1.5))
        g = b3.datos(self.modo.boceto)
        marcados = [w(g["puntos"][i]) for i in self.seleccion if i in g["puntos"]]
        for cid in self.seleccion:
            if cid in g["curvas"]:
                marcados += [w(g["puntos"][p]) for p in g["curvas"][cid]["puntos"]]
        rotulos = dict(zip(g["cotas"], rotulos_cotas(self.modo.boceto, pl), strict=True))
        marcados += [rotulos[i][0] for i in self.seleccion if i in rotulos]
        if marcados:
            prims.append(("puntos", np.array(marcados, np.float32), (1.0, 0.85, 0.1), 10))
        visor.set_capa("triada3d", prims)


def _dialogo_iso(padre, origen):
    """Diálogo «Editar curva isoparamétrica» (las opciones de la paleta, cargadas con las de `origen`): {"direction",
    "type", "distance", "quantity"} para el «origen» al aceptar, None al cancelar."""
    from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QSpinBox

    from .formulario import NumeroDecimal
    from .modo_boceto import ENTEROS_HERRAMIENTA, NUMEROS_HERRAMIENTA, OPCIONES_HERRAMIENTA
    d = QDialog(padre, objectName="editar_isoparametrica", windowTitle="Editar curva isoparamétrica")
    form = QFormLayout(d)
    combos = []
    for clave, etiqueta, opciones in OPCIONES_HERRAMIENTA["isoparametrica"]:
        combo = QComboBox(objectName=clave)
        for valor, texto in opciones:
            combo.addItem(texto, valor)
        form.addRow(etiqueta, combo)
        combos.append(combo)
    direccion, tipo = combos
    ((clave, etiqueta, minimo, maximo, paso, sufijo),) = NUMEROS_HERRAMIENTA["isoparametrica"]
    distancia = NumeroDecimal(objectName=clave, decimals=3, minimum=minimo, maximum=maximo, singleStep=paso, suffix=sufijo)
    form.addRow(etiqueta, distancia)
    ((clave, etiqueta, minimo, maximo),) = ENTEROS_HERRAMIENTA["isoparametrica"]
    cantidad = QSpinBox(objectName=clave, minimum=minimo, maximum=maximo)
    form.addRow(etiqueta, cantidad)
    botones = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    botones.button(QDialogButtonBox.Ok).setText("Aceptar")
    botones.button(QDialogButtonBox.Cancel).setText("Cancelar")
    botones.accepted.connect(d.accept)
    botones.rejected.connect(d.reject)
    form.addRow(botones)
    opciones = getattr(padre, "opciones", {})
    direccion.setCurrentIndex(direccion.findData(origen["direction"]))
    tipo.setCurrentIndex(tipo.findData("unica" if origen["type"] == "single" else
                                       "distancia" if origen.get("distance") is not None else "cantidad"))
    distancia.setValue(float(origen.get("distance") or opciones.get("iso_distancia", 10.0)))
    cantidad.setValue(int(origen.get("quantity") or opciones.get("iso_cantidad", 5)))

    def mostrar():
        form.setRowVisible(distancia, tipo.currentData() == "distancia")
        form.setRowVisible(cantidad, tipo.currentData() == "cantidad")
    tipo.currentIndexChanged.connect(mostrar)
    mostrar()
    aceptado, t = d.exec() == QDialog.Accepted, tipo.currentData()
    valores = {"direction": direccion.currentData(), "type": "single" if t == "unica" else "distributed",
               "distance": float(distancia.value()) if t == "distancia" else None,
               "quantity": int(cantidad.value()) if t == "cantidad" else None}
    d.deleteLater()                                   # uno nuevo por doble clic: no se acumulan en el lienzo
    return valores if aceptado else None
