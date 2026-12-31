# -*- coding: utf-8 -*-
"""
INSERTAR › Lienzo y Calcomanía de Fusion [SLD-INSERT-CANVAS, SLD-SCALE-CANVAS, SLD-INS-DECAL]: una imagen
(guardada dentro de la receta) apoyada sobre un plano o una cara plana, con posición, giro, ancho real
(calibración) y opacidad. El lienzo es una referencia para dibujar encima; la calcomanía se pega a la
cara del cuerpo y se ve opaca.

También Importar IGES (Archivo › Abrir de un .iges/.igs): como Importar STEP, el archivo va dentro de la receta.
"""
import logging
import math

import numpy as np

from ..nucleo import geometria as geo
from ..nucleo import intercambio
from ..nucleo import referencias as refs
from . import entidades as ent
from .operaciones import (ANGULO, Contexto, ErrorOperacion, Operacion, _migrador, _resolver, _version_de, aplicar_resultado,
                          registrar_operacion)
from .parametros import ESCALAR

log = logging.getLogger(__name__)


class OpLienzo(Operacion):
    """Lienzo de Fusion (INSERTAR): imagen de referencia sobre un plano, con tamaño, desplazamiento, giro y
    opacidad; no crea geometría."""
    TIPO, ETIQUETA, ICONO = "lienzo", "Lienzo", "🖼"
    PARAMS = {"plano": None, "archivo": "", "imagen": "", "proporcion": 1.0, "ancho": "100 mm", "dx": "0 mm",
              "dy": "0 mm", "angulo": "0 deg", "opacidad": 50, "calcomania": False, "voltear": False,
              "alto": "100 mm", "mantener_proporcion": True, "voltear_v": False, "encadenar": False,
              "usar_opacidad": True, "centrada": False, "escala": "1", "a_traves": False,
              # B-2368, B-2369 y B-2383. 2: la calcomanía queda donde se puso, se mueve con el cuerpo y crece con él si se
              # escala parejo. 1: cada cambio posterior la vuelve a poner sobre la cara con los ejes del mundo (lo guardado
              # hasta la 0.4.0 sigue igual).
              "version_calcomania": 2}
    EXPRESIONES = ("ancho", "alto", "dx", "dy", "angulo", "escala")
    migrar_receta = _migrador("version_calcomania")

    def dependencias(self):
        return ent.dependencias_de(self.p["plano"]) - {self.id}

    def ejecutar(self, estado, ctx):
        if not self.p["imagen"]:
            raise ErrorOperacion("El lienzo no tiene imagen.")
        if not self.p["plano"]:
            raise ErrorOperacion("Elegí el plano o la cara del lienzo.")
        ancla = getattr(ctx, "ancla", None)      # (plano, pose) de cuando se pegó: lo pone `_recalculada`
        puesta = self._donde_quedo(estado, ancla) if ancla else None
        factor = 1.0      # B-2383: lo que creció la pieza desde que se pegó (escala pareja): la imagen crece igual
        if puesta:
            cara, cuerpo, ancla, espejada, factor = puesta
        else:
            entidad = _resolver(self.p["plano"], estado)
            cara, ancla, espejada = entidad.forma, None, False
            cuerpo = estado.cuerpos.get(entidad.cuerpo) if self.p["calcomania"] else None
        malla = None
        if self.p["calcomania"] and cara is not None:
            from ..nucleo.calcomanias import superficie
            malla = superficie(cara, cuerpo.forma if cuerpo else None, self.p["encadenar"], self.p["centrada"], ancla)
            plano = malla["plano"]
        else:
            plano = ent.como_plano(entidad)
        ancho = ctx.evaluar(self.p["ancho"])
        if ancho <= 0:
            raise ErrorOperacion("El ancho del lienzo tiene que ser positivo.")
        alto = (ancho * float(self.p.get("proporcion") or 1.0) if self.p["mantener_proporcion"]
                else ctx.evaluar(self.p["alto"]))
        if alto <= 0:
            raise ErrorOperacion("La altura de la imagen debe ser positiva.")
        escala = ctx.evaluar(self.p["escala"], ESCALAR)
        if escala <= 0:
            raise ErrorOperacion("El factor de escala debe ser positivo.")
        ancho, alto = ancho * escala * factor, alto * escala * factor
        dx, angulo = ctx.evaluar(self.p["dx"]) * factor, ctx.evaluar(self.p["angulo"], ANGULO)
        dy = ctx.evaluar(self.p["dy"]) * factor
        if espejada:        # en el lugar reflejado, pero legible: la imagen no sale al revés
            dx, angulo = -dx, -angulo
        estado.lienzos[self.id] = {"nombre": self.nombre, "plano": plano, "ancho": ancho,
                                   "alto": alto, "malla": malla,
                                   "dx": dx, "dy": dy, "angulo": angulo,
                                   "opacidad": (max(0, min(100, int(self.p["opacidad"]))) / 100.0
                                                if self.p["usar_opacidad"] else 1.0),
                                   "calcomania": bool(self.p["calcomania"]), "voltear": bool(self.p["voltear"]),
                                   "voltear_v": bool(self.p["voltear_v"]), "imagen": self.p["imagen"],
                                   # el cuerpo al que está pegada y su forma en este paso: la calcomanía se va con
                                   # él y, si el cuerpo cambia de lugar después, se vuelve a calcular (`vigentes`)
                                   "cuerpo": cuerpo.id if cuerpo is not None else None,
                                   "forma": cuerpo.forma if cuerpo is not None else None,
                                   "archivo": self.p["archivo"],
                                   "a_traves": bool(self.p.get("a_traves"))}      # Fusion «Display Through»
        if malla is not None:
            from ..nucleo.calcomanias import textura
            d = estado.lienzos[self.id]
            malla["uv"] = textura(malla["coordenadas"], ancho, alto, d["dx"], d["dy"], d["angulo"],
                                  d["voltear"], d["voltear_v"])
            if cuerpo is not None and _version_de(self.p, "version_calcomania") == 2:
                d["ancla"] = (plano, cuerpo.pose)

    def _donde_quedo(self, estado, ancla):
        """(cara, cuerpo, plano, espejada, factor de escala) de la calcomanía que se pegó en `ancla` = (plano, pose): deshace lo que se movió
        el cuerpo desde entonces, busca la cara donde estaba al pegarla (con el cuerpo girado, la referencia tomaba la que
        quedó en su lugar) y lleva el plano con el movimiento. None si no hay un movimiento que conserve la forma (una
        escala despareja): la calcomanía se vuelve a poner sobre la cara como la 1."""
        from ..nucleo import solidos_crear
        plano, pose = ancla
        cuerpo = estado.cuerpos.get(self.p["plano"].get("cuerpo"))
        if cuerpo is None:
            return None
        antes = np.identity(4) if pose is None else np.reshape(pose, (4, 4))
        ahora = np.identity(4) if cuerpo.pose is None else np.reshape(cuerpo.pose, (4, 4))
        m = ahora @ np.linalg.inv(antes)
        a, t = m[:3, :3], m[:3, 3]
        g = a.T @ a
        if not np.allclose(g, g[0, 0] * np.eye(3), rtol=1e-6, atol=1e-9):
            return None
        quieto = cuerpo.forma
        if not np.allclose(m, np.identity(4), rtol=0, atol=1e-9):
            quieto = solidos_crear.instanciar(cuerpo.forma, np.linalg.inv(m))     # misma geometría, otro lugar
        antiguo = estado.copia()
        antiguo.cuerpos[cuerpo.id].forma = quieto
        componente = antiguo.componentes.get(cuerpo.componente)
        if componente and componente.get("matriz") is not None:
            componente["matriz"] = (np.linalg.inv(m) @ np.asarray(componente["matriz"], float)).tolist()
        sub = _resolver(self.p["plano"], antiguo).forma
        i = next(k for k, s in enumerate(refs.subformas(quieto, "cara")) if s.IsSame(sub))
        espejada = np.linalg.det(a) < 0
        u, normal = a @ plano.u * (-1 if espejada else 1), a @ plano.normal
        movido = geo.Plano.desde_marco(a @ plano.origen + t, normal / np.linalg.norm(normal), u / np.linalg.norm(u))
        return refs.subformas(cuerpo.forma, "cara")[i], cuerpo, movido, espejada, float(np.sqrt(g[0, 0]))


LADO_MIN_LIENZO, LADO_MAX_LIENZO = 0.001, 1_000_000.0      # mm: el lado mayor de un lienzo calibrado queda en este rango


def lado_mayor_lienzo(p, ctx):
    """El lado mayor (mm, ya con su escala) de un lienzo con parámetros `p` (los de `OpLienzo.PARAMS`)."""
    ancho = ctx.evaluar(p["ancho"])
    alto = ancho * float(p.get("proporcion") or 1.0) if p["mantener_proporcion"] else ctx.evaluar(p["alto"])
    return max(ancho, alto) * ctx.evaluar(p["escala"], ESCALAR)


def enderezar_en_imagen(a, b, angulo):
    """«Línea recta» de Calibrar: `b` puesto horizontal o vertical respecto de `a` según los ejes de una imagen girada
    `angulo` grados, en el eje en que más se alejó. Puntos [x, y] del plano del lienzo."""
    c, s = math.cos(math.radians(angulo)), math.sin(math.radians(angulo))
    dx, dy = b[0] - a[0], b[1] - a[1]
    x, y = c * dx + s * dy, -s * dx + c * dy
    if abs(x) >= abs(y):
        y = 0.0
    else:
        x = 0.0
    return a[0] + c * x - s * y, a[1] + s * x + c * y


def factor_de_calibracion(medida, real, lado=None):
    """Fusion «Calibrate canvas»: por cuánto hay que multiplicar el tamaño de la imagen para que dos puntos suyos que hoy
    miden `medida` (mm) midan `real` (mm). Con `lado` (el lado mayor actual del lienzo, mm) rechaza una calibración que lo
    dejaría fuera de LADO_MIN_LIENZO..LADO_MAX_LIENZO (NaN, inf, 4e12 mm o 4e-300 mm)."""
    if not (math.isfinite(medida) and math.isfinite(real)):
        raise ErrorOperacion("Las medidas de A y B tienen que ser finitas.")
    if medida <= 1e-9:
        raise ErrorOperacion("A y B están en el mismo lugar: separalos.")
    if real <= 0:
        raise ErrorOperacion("La medida real tiene que ser positiva.")
    factor = real / medida
    if lado is not None and not LADO_MIN_LIENZO <= lado * factor <= LADO_MAX_LIENZO:
        raise ErrorOperacion(f"Lienzo de {lado * factor:.3g} mm: va de {LADO_MIN_LIENZO:g} a {LADO_MAX_LIENZO:,.0f}.")
    return factor


_VIGENTES = {}      # (id del dato del paso, id de la forma del cuerpo) → (dato, forma, dato recalculado o None)
# B-2391: topes por refresco para no congelar la ventana (medido en el servidor: mover lo ya calculado, ~0,2 ms por copia;
# volver a poner la imagen sobre la cara de una copia distinta, 2 a 4 ms)
MIN_COPIAS = 24             # las primeras de cada calcomanía la llevan siempre, como antes de B-2391
MAX_COPIAS = 1000           # las que dan los patrones (el tope de Patrones PRO)
MAX_RECALCULADAS = 40       # de ellas, las que no son el original movido tal cual (espejo, copia recortada, hecha antes de pegarla)


def _recalculada(doc, estado, ident, d, cuerpo, op):
    """Lo que `op` (el paso de la calcomanía) da sobre `cuerpo` tal como está en `estado`, o None si su cara ya no se
    encuentra. Se guarda por (dato del paso, forma del cuerpo): el visor lo pide en cada refresco."""
    clave = (id(d), id(cuerpo.forma))
    if clave not in _VIGENTES:
        try:
            trabajo = estado.copia()
            ctx = Contexto(doc.parametros.valores())
            anteriores = {o.id for o in doc.operaciones[:doc.indice(ident)]}
            # una copia hecha antes de pegarla no tiene de dónde seguirla: se pone sobre su cara, como al pegarla
            if cuerpo.id == d["cuerpo"] or cuerpo.op_id not in anteriores:
                ctx.ancla = d.get("ancla")
            op.ejecutar(trabajo, ctx)
            nuevo = trabajo.lienzos[ident]
        except Exception as e:  # noqa: BLE001 — una calcomanía que no se pudo volver a poner no tumba el refresco
            log.info("La calcomanía %s no se encuentra sobre %s: %s", ident, cuerpo.id, e)
            nuevo = None
        _guardar(clave, d, cuerpo.forma, nuevo)
    return _VIGENTES[clave][2]


def _guardar(clave, d, forma, nuevo):
    if len(_VIGENTES) > 2 * MAX_COPIAS:      # que entre un refresco entero: si no, cada uno recalcula todo
        _VIGENTES.clear()
    _VIGENTES[clave] = (d, forma, nuevo)     # retiene `d` y la forma: su id no se recicla mientras estén


def _marca(forma):
    """(cantidad de caras, vértices): con eso se sabe si una forma es otra movida."""
    puntos = [refs.punto_de_vertice(v) for v in refs.subformas(forma, "vertice")]
    return len(refs.subformas(forma, "cara")), np.array(puntos, float).reshape(-1, 3)


def _movida(base, original, copia, marca):
    """La calcomanía de `original` (`base`, ya ubicada) llevada a `copia`, o None si la copia no es el original movido tal
    cual: entonces hay que volver a ponerla sobre su cara. `marca`: la `_marca` de la forma del original."""
    if not base or base.get("malla") is None:
        return None
    clave = ("movida", id(base), id(copia.forma))      # aparte de `_recalculada`: si no, sus copias dejan de contar para el tope
    if clave in _VIGENTES:
        return _VIGENTES[clave][2]
    antes = np.identity(4) if original.pose is None else np.reshape(original.pose, (4, 4))
    ahora = np.identity(4) if copia.pose is None else np.reshape(copia.pose, (4, 4))
    m = ahora @ np.linalg.inv(antes)
    a, t = m[:3, :3], m[:3, 3]
    if not (np.allclose(a.T @ a, np.identity(3), rtol=0, atol=1e-6) and np.linalg.det(a) > 0):      # espejo o escala
        return None
    caras, puntos = _marca(copia.forma)
    if caras != marca[0] or puntos.shape != marca[1].shape:
        return None
    if original.pose is None and copia.pose is None:
        # lo pegado hasta la 0.4.0 no anota la pose: solo vale un corrimiento puro, y con vértices alineados (cilindro,
        # esfera) no se distingue de un giro; girada o en duda se vuelve a poner sobre su cara, como antes
        if len(puntos) < 3 or np.linalg.matrix_rank(marca[1] - marca[1][0], tol=1e-5) < 2:
            return None
        t = puntos[0] - marca[1][0]
    # shortcut: caras y vértices; una copia cambiada sin moverlos (solo la curva de una cara) se vería como el original
    if not np.allclose(puntos, marca[1] @ a.T + t, rtol=0, atol=1e-5):
        return None
    malla, plano = base["malla"], base["plano"]
    movido = geo.Plano.desde_marco(a @ plano.origen + t, a @ plano.normal, a @ plano.u)
    nuevo = dict(base, cuerpo=copia.id, forma=copia.forma, plano=movido,
                 malla=dict(malla, plano=movido, vertices=malla["vertices"] @ a.T + t, normales=malla["normales"] @ a.T))
    _guardar(clave, base, copia.forma, nuevo)
    return nuevo


def calcomanias_vigentes(doc, estado, avisos=None):
    """[(id, datos)] de lo que se dibuja de INSERTAR › Lienzo / Calcomanía con `estado`. Los lienzos, tal cual. Cada
    calcomanía va con su cuerpo, como la de Fusion: si el cuerpo ya no existe (borrado, unido a otro) se va con él; si
    cambió de lugar o de forma después del paso, se vuelve a poner sobre su cara (la referencia persistente la
    encuentra); y las copias del cuerpo (patrón, simetría, mover › copiar) llevan la suya (`id@copia`) cuando su
    cara se encuentra en la copia. En `avisos` (una lista) queda un renglón si, por los topes, alguna quedó sin ella."""
    hechas = getattr(estado, "_calcomanias_previa", None)
    if hechas is not None:      # B-2382: previa del proceso aparte, ya ubicadas allá (`calculo_aislado.previa_visual`)
        # con el documento cambiado y la tarjeta abierta (agente en vivo) puede venir una que este estado no tiene
        return [(k, dict(d, **cambios)) for k, cambios in hechas if (d := estado.lienzos.get(k.split("@")[0]))]
    salida, llevan, recalculadas, sin = [], 0, 0, set()     # sin: ids de las copias que quedaron sin alguna imagen
    for ident, d in list(estado.lienzos.items()):
        cuerpo = estado.cuerpos.get(d.get("cuerpo")) if d.get("calcomania") else None
        if cuerpo is None:
            if not d.get("calcomania") or d.get("cuerpo") is None:
                salida.append((ident, d))          # lienzo, o calcomanía sobre algo que no es un cuerpo
            continue                               # calcomanía cuyo cuerpo ya no existe
        try:
            op = doc.operacion(ident)
        except Exception:  # noqa: BLE001 — vista previa de un paso que todavía no está en el documento
            op = None
        base = d if op is None or cuerpo.forma is d.get("forma") else _recalculada(doc, estado, ident, d, cuerpo, op)
        if base is not None:
            salida.append((ident, base))
        copias = [c for c in estado.cuerpos.values() if op is not None and d["cuerpo"] in getattr(c, "origen", ())]
        marca = _marca(cuerpo.forma) if copias else None
        for n, copia in enumerate(copias):
            if n >= MIN_COPIAS and llevan >= MAX_COPIAS:
                sin.add(copia.id)
                continue
            nuevo = _movida(base, cuerpo, copia, marca)
            if nuevo is None:
                if n >= MIN_COPIAS and recalculadas >= MAX_RECALCULADAS:
                    sin.add(copia.id)
                    continue
                recalculadas += 1
                ref = dict(op.p["plano"], cuerpo=copia.id)
                otra = OpLienzo(ident, op.nombre, False, **dict(op.p, plano=ref))
                nuevo = _recalculada(doc, estado, ident, d, copia, otra)
            if nuevo is not None:
                llevan += 1
                salida.append((f"{ident}@{copia.id}", nuevo))
    if sin and avisos is not None:
        avisos.append("1 copia sin calcomanía." if len(sin) == 1 else f"{len(sin)} copias sin calcomanía.")
    return salida


class OpImportarIGES(Operacion):
    """Importa un IGES como cuerpo(s) (Fusion lo abre con Abrir › Abrir desde mi equipo). El contenido se embebe
    en la receta para que el proyecto sea autónomo."""
    TIPO, ETIQUETA, ICONO = "importar_iges", "Importar IGES", "⇩"
    PARAMS = {"archivo": "", "contenido": ""}

    def ejecutar(self, estado, ctx):
        if not self.p["contenido"]:
            raise ErrorOperacion("La importación no tiene contenido IGES.")
        aplicar_resultado(estado, ctx, self.id, intercambio.leer_iges_texto(self.p["contenido"]), "nuevo")


registrar_operacion(OpLienzo, OpImportarIGES)
