# -*- coding: utf-8 -*-
"""B-1056: dónde se engancha el cursor de un boceto en el MODELO (Fusion: la Línea y las demás herramientas de dibujo
toman cualquier punto de referencia visible, del boceto que sea, y en un boceto 2D lo proyectan solo: «Auto project
geometry on active sketch plane», Preferencias › Diseño).

`Modelo(estado)` junta una vez, en coordenadas del mundo, lo que se puede tocar:
  - puntos: los de otros bocetos (sueltos, extremos, centros, puntos de spline, del Boceto 3D) y los medios de sus
    líneas y arcos; vértices de cuerpos, medios de aristas y centros de aristas circulares cerradas (agujeros, bordes);
    el origen y los puntos de construcción;
  - lugares SOBRE algo: una curva de otro boceto, una arista, un eje de construcción o una cara. Un plano de
    construcción no: la ayuda de Fusion no lo nombra y se comía los clics en el espacio del Boceto 3D.
`Modelo.buscar(o, d, tol)` da los que quedan a menos de `tol` mm del rayo del cursor, los puntos primero; cada uno trae la
referencia de `timeline.entidades` que lo vuelve a calcular (`ent.resolver(ref, estado).punto`), así lo dibujado sigue al
modelo. Lo que queda detrás de la primera cara que toca el rayo no se ofrece. Puro: sin Qt."""
import json
from dataclasses import dataclass

import numpy as np

from ..nucleo import construccion as cs
from ..nucleo import curvas3d
from ..nucleo import geometria as geo
from ..nucleo import referencias as refs
from ..restricciones import boceto3d as b3
from ..restricciones.boceto import CON_CENTRO, dominio, evaluar_primitiva
from . import entidades as ent

MUESTRAS = 32              # puntos por curva para buscarla cerca del rayo (después se afina sobre la curva exacta)
LARGO_EJE = 1e4            # shortcut: un eje de construcción se busca en ±10 m de su punto; subir si hace falta más
CLASE_PUNTO, CLASE_CURVA, CLASE_CARA = 0, 3, 9       # como `inferencia`: menor gana; la cara, después de todo
ETIQUETAS = {"centro": "Centro", "extremo": "Extremo", "punto": "Punto", "punto_medio": "Punto medio",
             "vertice": "Vértice", "origen": "Origen", "construccion": "Punto de construcción",
             "sobre_curva": "Sobre la curva", "sobre_arista": "Sobre la arista", "sobre_eje": "Sobre el eje",
             "sobre_cara": "Sobre la cara"}


@dataclass
class Enganche:
    """Un lugar del modelo bajo el cursor (mundo), con su referencia persistente."""
    punto: np.ndarray
    tipo: str
    ref: dict
    distancia: float           # del punto al rayo del cursor, mm
    clase: int

    @property
    def etiqueta(self):
        return ETIQUETAS[self.tipo]

    def clave(self):
        return json.dumps(self.ref, sort_keys=True)


def _dist_rayo(o, d, q):
    v = np.asarray(q, float) - o
    return np.linalg.norm(v - np.outer(v @ d, d), axis=1) if v.ndim == 2 else float(np.linalg.norm(v - (v @ d) * d))


def _segmentos_al_rayo(o, d, a, b):
    """Para cada segmento a→b (Nx3): (distancia al rayo, parámetro s en [0, 1] del punto más cercano)."""
    u = b - a
    w = a - o
    uu, ud, wd, wu = (u * u).sum(1), u @ d, w @ d, (w * u).sum(1)
    den = uu - ud * ud
    s = np.where(den > 1e-12, (ud * wd - wu) / np.where(den > 1e-12, den, 1.0), 0.0)
    s = np.clip(s, 0.0, 1.0)
    return _dist_rayo(o, d, a + u * s[:, None]), s


class Modelo:
    """Lo que el cursor de un boceto puede tocar en el `estado` del modelo (el de ANTES del boceto: lo que hay después
    no se ve mientras se lo edita). `ocultos`: ids de cuerpos, bocetos, planos, ejes o puntos que no se ven; `excluir`:
    el boceto que se edita. `origen`: qué del origen se ve (o = el punto; x, y, z = los ejes)."""

    def __init__(self, estado, excluir=None, ocultos=(), origen=("o",)):
        self.estado = estado
        ocultos = set(ocultos) | ({excluir} if excluir else set())
        pts, self.puntos = [], []                 # self.puntos[i] = (tipo, fábrica de la referencia)
        curvas = []                               # (polilínea Nx3, tipo, base de la referencia)
        self.ejes = [(np.zeros(3), np.identity(3)[k], {"tipo": "eje", "id": n}) for k, n in enumerate("XYZ")
                     if n.lower() in origen]
        self.ejes += [(np.asarray(p, float), np.asarray(d, float) / np.linalg.norm(d), {"tipo": "eje", "id": i})
                      for i, (p, d, _n) in estado.ejes.items() if i not in ocultos]
        for br in estado.bocetos.values():
            if br.op_id not in ocultos and br.op_id.split(".", 1)[0] not in ocultos:
                self._boceto(br, pts, curvas)
        self.cuerpos = []                         # (id, forma) con caras que tapan y se pueden tocar
        for cid, c in estado.cuerpos.items():
            if cid in ocultos or getattr(c, "tipo", "solido") == "malla" or c.forma is None:
                continue
            self.cuerpos.append((cid, c.forma))
            self._cuerpo(cid, c.forma, pts, curvas)
        # al final: en el mismo lugar que un centro o un vértice gana lo del boceto o del cuerpo (`buscar` es estable)
        for i, (p, _nombre) in estado.puntos.items():
            if i not in ocultos:
                pts.append(np.asarray(p, float))
                self.puntos.append(("construccion", lambda i=i: {"tipo": "punto", "id": i}))
        if "o" in origen:
            pts.append(np.zeros(3))
            self.puntos.append(("origen", lambda: {"tipo": "punto", "id": "O"}))
        self.xyz = np.array(pts, float).reshape(-1, 3)
        a, b, quien = [], [], []
        for k, (poli, _t, _base) in enumerate(curvas):
            poli = np.asarray(poli, float)
            a.append(poli[:-1])
            b.append(poli[1:])
            quien += [k] * (len(poli) - 1)
        self.curvas = curvas
        self.seg_a = np.concatenate(a) if a else np.zeros((0, 3))
        self.seg_b = np.concatenate(b) if b else np.zeros((0, 3))
        self.seg_curva = np.array(quien, int)
        self._choques = None
        self._mapas = {}

    # ------------------------------------------------------------ armado
    def _boceto(self, br, pts, curvas):
        bo, pl, bid = br.boceto, br.plano, br.op_id
        from ..restricciones import objetos
        internos = {p for cid in objetos.indice(bo) for p in bo.curvas[cid].puntos()}
        centros = {c.centro for c in bo.curvas.values() if c.tipo in CON_CENTRO}
        extremos = {p for c in bo.curvas.values() for p in c.extremos() or ()} - centros
        for pid, p in bo.puntos.items():
            if pid in internos:
                continue
            pts.append(pl.a_3d(p.x, p.y))
            tipo = "centro" if pid in centros else "extremo" if pid in extremos else "punto"
            self.puntos.append((tipo, lambda pid=pid: {"tipo": "punto_boceto", "boceto": bid, "punto": pid}))
        for cid, c in bo.curvas.items():
            if c.tipo == "texto" or cid in objetos.indice(bo):
                continue
            base = {"tipo": "curva_boceto", "boceto": bid, "curva": cid}
            prims = bo.primitivas(cid)
            if c.tipo in ("linea", "arco") and prims:
                pts.append(pl.a_3d(*evaluar_primitiva(prims[0], dominio(prims[0])[1] / 2)[0]))
                self.puntos.append(("punto_medio", lambda base=base: {"tipo": "forzado", "modo": "centro_arista",
                                                                       "base": base}))
            for prim in prims:
                ts = np.linspace(0.0, dominio(prim)[1], 2 if prim[0] == "linea" else MUESTRAS + 1)
                curvas.append((np.array([pl.a_3d(*evaluar_primitiva(prim, t)[0]) for t in ts]), "sobre_curva", base))
        g = b3.datos(bo)
        if not any(g.values()):
            return
        centros3d = {c["puntos"][0] for c in g["curvas"].values() if c["tipo"] in ("circulo", "elipse")}
        extremos3d = {p for c in g["curvas"].values() if c["tipo"] in ("linea", "arco", "spline", "conica")
                      and not c.get("cerrada") for p in (c["puntos"][0], c["puntos"][-1])} - centros3d
        for pid, p in g["puntos"].items():
            pts.append(b3.a_mundo(pl, p))
            tipo = "centro" if pid in centros3d else "extremo" if pid in extremos3d else "punto"
            self.puntos.append((tipo, lambda pid=pid: {"tipo": "punto_boceto", "boceto": bid, "punto": pid}))
        for cid, c in g["curvas"].items():
            if c["tipo"] == "texto":
                continue
            base = {"tipo": "curva_boceto", "boceto": bid, "curva": cid}
            if c["tipo"] in ("linea", "arco"):
                medio = b3.curva_parametrica(bo, cid)
                pts.append(b3.a_mundo(pl, medio.f((medio.t0 + medio.t1) / 2)[0]))
                self.puntos.append(("punto_medio", lambda base=base: {"tipo": "forzado", "modo": "centro_arista",
                                                                       "base": base}))
            for poli in b3.polilineas_de(bo, cid, pl, MUESTRAS):
                curvas.append((poli, "sobre_curva", base))

    def _cuerpo(self, cid, forma, pts, curvas):
        for v in refs.subformas(forma, "vertice"):
            pts.append(np.asarray(refs.firma_vertice(v)["punto"], float))
            self.puntos.append(("vertice", lambda v=v: self._ref(cid, v)))
        for e in refs.subformas(forma, "arista"):
            try:
                centro = cs.centro_arista(e)
                poli = curvas3d.muestrear(e, MUESTRAS)
            except geo.ErrorGeometria:
                continue                             # una arista degenerada no ofrece nada
            cerrada = float(np.linalg.norm(poli[0] - poli[-1])) < 1e-7
            firma = refs.firma_arista(e)
            if not cerrada or firma["geom"] == "circulo":    # el «medio» de una curva cerrada que no es un círculo no se ve
                pts.append(np.asarray(centro, float))
                self.puntos.append(("centro" if cerrada else "punto_medio",
                                    lambda e=e: {"tipo": "forzado", "modo": "centro_arista", "base": self._ref(cid, e)}))
            if not cerrada and firma["geom"] == "circulo":   # un arco (empalme, ranura): también su centro
                pts.append(np.asarray(firma["centro"], float))
                self.puntos.append(("centro", lambda e=e: {"tipo": "forzado", "modo": "centro_circulo",
                                                           "base": self._ref(cid, e)}))
            curvas.append((poli, "sobre_arista", (cid, e)))

    def _ref(self, cid, sub):
        """Referencia persistente de una subforma del cuerpo `cid`, con el mapa de subformas armado una vez por cuerpo."""
        forma, tipo = dict(self.cuerpos)[cid], refs.tipo_topologico(sub)
        if (cid, tipo) not in self._mapas:
            self._mapas[cid, tipo] = refs.mapa_de_subformas(forma, tipo)
        return refs.referencia(cid, sub, forma, mapa=self._mapas[cid, tipo])

    # ------------------------------------------------------------ consulta
    def _primer_choque(self, o, d):
        """(t, id del cuerpo, cara) de la primera cara que toca el rayo hacia adelante, o None."""
        if self._choques is None:                # shortcut: un cortador por cuerpo; con miles de cuerpos, un BVH común
            self._choques = [(cid, cs.cortador_de_rayos(forma)) for cid, forma in self.cuerpos]
        cortes = [(c[0], cid, c[1]) for cid, x in self._choques if (c := cs.primer_corte(x, o, d)) is not None]
        return min(cortes, key=lambda c: c[0]) if cortes else None

    def buscar(self, o, d, tol, solo_puntos=False):
        """Lo que queda a menos de `tol` mm del rayo (o, d) y delante de `o` (el ojo), ordenado: puntos, después curvas,
        ejes y la cara que toca el rayo (con `solo_puntos`, solo los puntos). Nada de lo que está detrás de esa cara."""
        o = np.asarray(o, float)
        d = np.asarray(d, float) / np.linalg.norm(d)
        choque = self._primer_choque(o, d) if self.cuerpos else None
        limite = np.inf if choque is None else choque[0] + max(tol, 1e-6)
        delante = lambda q: 0.0 <= float((q - o) @ d) <= limite  # noqa: E731
        salida = []
        if len(self.xyz):
            ds = _dist_rayo(o, d, self.xyz)
            for i in np.nonzero(ds <= tol)[0]:
                if delante(self.xyz[i]):
                    tipo, ref = self.puntos[i]
                    salida.append(Enganche(self.xyz[i].copy(), tipo, ref(), float(ds[i]), CLASE_PUNTO))
        vistas = set()
        if len(self.seg_a) and not solo_puntos:
            ds, s = _segmentos_al_rayo(o, d, self.seg_a, self.seg_b)
            for j in np.argsort(ds):
                if ds[j] > tol:
                    break
                k = int(self.seg_curva[j])
                if k in vistas:
                    continue
                vistas.add(k)
                q = self.seg_a[j] + (self.seg_b[j] - self.seg_a[j]) * s[j]
                e = self._sobre(k, q)
                if e is not None and delante(e.punto):
                    e.distancia = _dist_rayo(o, d, e.punto)
                    if e.distancia <= tol * 1.5:      # la polilínea aproxima: la curva exacta puede quedar un poco más
                        salida.append(e)
        for p, de, ref in () if solo_puntos else self.ejes:
            w, c = p - o, float(de @ d)
            den = 1.0 - c * c
            if den < 1e-12:
                continue
            t = (c * float(w @ d) - float(w @ de)) / den
            if abs(t) > LARGO_EJE:
                continue
            q = p + de * t
            dist = _dist_rayo(o, d, q)
            if dist <= tol and delante(q):
                salida.append(Enganche(q, "sobre_eje", {"tipo": "forzado", "modo": "en_eje", "base": ref,
                                                        "distancia": float(t)}, dist, CLASE_CURVA))
        if not solo_puntos and choque is not None:
            t, cid, cara = choque
            q = o + d * t
            try:
                uv = [float(x) for x in cs.lugar_en_cara(cara, q)]
                ref = {"tipo": "forzado", "modo": "lugar_cara", "base": self._ref(cid, cara), "uv": uv}
                salida.append(Enganche(np.asarray(cs.punto_lugar(cara, uv), float), "sobre_cara", ref, 0.0, CLASE_CARA))
            except geo.ErrorGeometria:
                pass
        salida.sort(key=lambda e: (e.clase, round(e.distancia, 9), float((e.punto - o) @ d)))   # empate: el de adelante
        return salida

    def _sobre(self, k, q):
        """El punto de la curva `k` más cercano a `q` (de su polilínea) con su referencia «en_arista»."""
        _poli, tipo, base = self.curvas[k]
        try:
            if tipo == "sobre_arista":
                cid, arista = base
                base = self._ref(cid, arista)
                forma = arista
            else:
                forma = ent.resolver(base, self.estado).forma
            largo = cs.largo_ruta(forma)
            f = cs.distancia_en_ruta(forma, q) / largo if largo > 1e-9 else 0.0
            p = np.asarray(cs.punto_en_ruta(forma, f), float)
        except (geo.ErrorGeometria, ent.ErrorReferencia):
            return None
        return Enganche(p, tipo, {"tipo": "forzado", "modo": "en_arista", "base": base, "fraccion": float(f)}, 0.0,
                        CLASE_CURVA)


def modelo_de(estado, excluir=None, ocultos=(), origen=("o",)):
    """`Modelo` del estado, guardado en el propio estado (se arma una vez por recálculo y por lo que se ve)."""
    clave = (excluir, frozenset(ocultos), tuple(origen))
    cache = getattr(estado, "_enganche", None)
    if cache is None or cache[0] != clave:
        cache = (clave, Modelo(estado, excluir, ocultos, origen))
        estado._enganche = cache
    return cache[1]
