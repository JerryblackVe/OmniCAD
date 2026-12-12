# -*- coding: utf-8 -*-
"""ENSAMBLAR › Posición [Capture or revert position of components]: arrastrar un componente lo mueve sin tocar el
timeline. Lo movido queda en `doc.posicion_pendiente` hasta Capturar posición o Revertir; cualquier otro cambio del
documento lo descarta. Con una unión el arrastre sigue sus grados de libertad y sus límites (y mantiene cerrados los
lazos); sin unión el componente se traslada o gira libre; varios componentes se arrastran a la vez. Sin Qt: lo comparten
la ventana y la API."""
from dataclasses import dataclass

import numpy as np
from scipy.optimize import least_squares

from ..nucleo import geometria as geo
from .operaciones import Contexto, ErrorOperacion
from .ops_ensamblar import (MOVIMIENTOS, _camino_lazo, _matriz_de, _tras, delta_libre, error_cierre, es_fijo, escala_lazo,
                            grupo_rigido, poses_de_componentes, poses_de_estudio, valores_de_estudio)
from .parametros import ErrorExpresion

ITERACIONES = 12
ITERACIONES_LAZO = 30
PESO_CIERRE = 100.0         # un lazo abierto pesa más que el punto agarrado: si no cierra, el punto no llega
TOLERANCIA_CIERRE = 1e-3    # mm que puede quedar abierto el lazo
PASO_DERIVADA = 0.05        # grados o mm
GIRO_POR_ITERACION = 30.0   # grados: un paso mayor saltaría a la otra rama de la solución


class PosicionPendiente:
    """Lo movido sin capturar sobre `estado`. `valores` = {unión: {movimiento: valor}}; `libres` = {componente:
    desplazamiento [x, y, z]} de los que ninguna unión mueve; `historia`, cómo estaba antes de cada arrastre."""

    def __init__(self, estado):
        self.estado = estado
        self.valores, self.libres, self.historia = {}, {}, []

    def foto(self):
        return {k: dict(v) for k, v in self.valores.items()}, {k: list(v) for k, v in self.libres.items()}

    def volver(self, foto):
        self.valores, self.libres = foto

    def poses(self):
        return poses_de_estudio(self.estado, self.valores, self.libres)


def pendiente_de(doc):
    """Lo que está sin capturar, o None. Si el documento cambió desde el arrastre, ya no vale y se descarta."""
    p = doc.posicion_pendiente
    if p is not None and p.estado is not doc.estado_final:
        p = doc.posicion_pendiente = None
    return p


def centro_visto(doc, cuerpo):
    """El centro de la caja de `cuerpo` tal como se ve ahora (con lo arrastrado sin capturar): dónde se lo agarra si no se
    dice otro punto."""
    c, p = doc.estado_final.cuerpo(cuerpo), pendiente_de(doc)
    caja = geo.caja_envolvente(c.forma) if getattr(c, "tipo", "solido") != "malla" else c.forma.caja()
    pose = p.poses().get(cuerpo, np.identity(4)) if p is not None else np.identity(4)
    return (pose @ np.r_[np.mean(caja, axis=0), 1.0])[:3]


def deshacer_arrastre(doc):
    """Deshace el último arrastre sin capturar. Devuelve si había alguno."""
    p = pendiente_de(doc)
    if p is None or not p.historia:
        return False
    p.volver(p.historia.pop())
    if not p.historia:
        doc.posicion_pendiente = None
    return True


def _variables(estado, uid):
    """Los movimientos que se pueden arrastrar, como (unión, movimiento). El que sigue a un vínculo se mueve desde la
    otra unión."""
    u, salida = estado.uniones[uid], []
    v = u.get("vinculo")
    for clave in sum(MOVIMIENTOS[u["tipo"]], []):
        par = (v["union1"], v["clave1"]) if v and v["clave2"] == clave and v["union1"] != uid else (uid, clave)
        if par not in salida:
            salida.append(par)
    return salida


def que_arrastra(estado, comp):
    """(variables, componentes libres) que mueve arrastrar `comp`. Una unión rígida pasa el arrastre al componente al
    que está sujeto. ErrorOperacion si nada se puede mover."""
    vistos = set()
    while comp and comp not in vistos:
        vistos.add(comp)
        nombre = estado.componentes[comp].get("nombre") or comp
        # shortcut: un subcomponente creado antes de la unión de su padre arrastra esa unión (Fusion lo deja libre dentro
        # del subensamblaje).
        # La unión que cierra un lazo no manda: la cumplen las demás (`_lazos_de`).
        uid = next((k for k, u in reversed(estado.uniones.items())
                    if comp in u["componentes"] and not u.get("cierra_lazo")), None)
        grupo = grupo_rigido(estado, comp) if uid is None else {comp}
        if any(es_fijo(estado, k) for k in grupo):
            raise ErrorOperacion(f"«{nombre}» fijo o anclado: no se puede mover.")
        if uid is None:
            return [], sorted(grupo)
        variables = _variables(estado, uid)
        if variables:
            return variables, []
        comp = estado.uniones[uid]["comp2"]
    raise ErrorOperacion("Unión rígida lo sujeta: no se puede mover.")


def _lazos_de(estado, variables):
    """Los lazos cerrados que pasan por las uniones de `variables`: [(id, unión que lo cierra, escala)] y los movimientos
    de todas las uniones del lazo, que se mueven juntos para que siga cerrado."""
    tocadas = {u for u, _ in variables}
    cierres, movimientos = [], []
    for cid, c in estado.uniones.items():
        if not c.get("cierra_lazo"):
            continue
        ciclo = [*_camino_lazo(estado, c["comp1"], c["comp2"], sin_cierres=True), cid]
        if tocadas & set(ciclo):
            cierres.append((cid, c, escala_lazo([c])))
            movimientos += [v for k in ciclo for v in _variables(estado, k) if v not in movimientos]
    return cierres, movimientos


def _limites(doc, uid, clave):
    try:
        mn, mx = doc.operacion(uid).limites(Contexto(doc.parametros.valores()), clave)
    except (ErrorExpresion, ErrorOperacion):         # un límite que no se puede calcular no frena el arrastre
        mn = mx = None
    return -np.inf if mn is None else mn, np.inf if mx is None else mx


@dataclass
class _Agarre:
    """Un componente agarrado: su cuerpo y el punto agarrado (mundo, tal como se ve), lo que mueve arrastrarlo y el punto en
    el sistema de su cuerpo."""
    cuerpo: str
    punto: np.ndarray
    comp: str
    variables: list
    libres: list
    local: np.ndarray


def _giro_en(centro, rotvec):
    """Matriz 4x4 que gira `rotvec` (vector, en rad, ejes del mundo) alrededor de `centro`."""
    from scipy.spatial.transform import Rotation
    m = np.identity(4)
    m[:3, :3] = Rotation.from_rotvec(rotvec).as_matrix()
    return _tras(centro) @ m @ _tras(-np.asarray(centro, float))


class Arrastre:
    """Se agarra `cuerpo` en `punto` (mundo, tal como se ve ahora) y `mover` lleva ese punto hacia el objetivo. `otros` =
    [(cuerpo, punto)] de los demás componentes elegidos: van con él, el mismo desplazamiento (el que no se puede mover se
    queda). Con `girar`, además de trasladar se pueden girar los libres (`mover(..., giro=)`)."""

    def __init__(self, doc, cuerpo, punto, otros=(), girar=False):
        self.doc = doc
        self.p = pendiente_de(doc) or PosicionPendiente(doc.estado_final)
        estado, poses = self.p.estado, self.p.poses()
        self.cuerpo, self.punto = cuerpo, np.asarray(punto, float)
        self.agarres = []
        for i, (c, pt) in enumerate([(cuerpo, punto), *otros]):
            comp, pt = estado.cuerpo(c).componente or "", np.asarray(pt, float)
            try:
                variables, libres = que_arrastra(estado, comp)
            except ErrorOperacion:
                if i == 0:
                    raise
                continue
            if i == 0 and girar and variables:
                raise ErrorOperacion(f"«{estado.componentes[comp].get('nombre') or comp}» tiene una unión: arrastralo sin "
                                     "Ctrl para mover la unión.")
            local = np.linalg.inv(poses.get(c, np.identity(4))) @ np.r_[pt, 1.0]
            self.agarres.append(_Agarre(c, pt, comp, variables, libres, local))
        self.variables = list(dict.fromkeys(v for a in self.agarres for v in a.variables))
        self.lazos, extra = _lazos_de(estado, self.variables)
        self.variables += [v for v in extra if v not in self.variables]
        self.limites = [_limites(doc, *v) for v in self.variables]
        self.libres = sorted({k for a in self.agarres for k in a.libres})
        self.antes = self.p.foto()

    def mover(self, objetivo, direccion=None, giro=None):
        """`objetivo`: punto de destino; con `direccion` (unitaria), la recta que pasa por él (el rayo del cursor), y
        el punto agarrado se acerca a esa recta. `giro`: vector (rad, ejes del mundo) que además gira los componentes
        libres alrededor del punto agarrado."""
        delta = np.asarray(objetivo, float) - self.punto
        for k in self.libres:
            nuevo = _tras(delta) @ delta_libre(self.antes[1].get(k, (0.0, 0.0, 0.0)))
            if giro is not None:
                nuevo = _giro_en(self.punto + delta, giro) @ nuevo
            self.p.libres[k] = nuevo[:3, 3].tolist() if np.allclose(nuevo[:3, :3], np.identity(3)) else nuevo.tolist()
        if self.variables:
            self._resolver(delta, direccion)
        self.doc.posicion_pendiente = self.p

    def _resolver(self, delta, direccion):
        """Levenberg-Marquardt sobre los valores de las uniones: sirve para cualquier tipo y sigue vínculos y cadenas. Los
        lazos cerrados entran como más ecuaciones (con más peso que el punto agarrado): el mecanismo no se abre."""
        p, variables, estado = self.p, self.variables, self.p.estado
        actuales = valores_de_estudio(estado, p.valores)
        x = np.array([actuales[u][c] for u, c in variables], float)
        bajo, alto = np.array(self.limites, float).T
        tope = np.array([GIRO_POR_ITERACION if c.startswith("giro") else np.inf for _u, c in variables])
        moviendo = [a for a in self.agarres if a.variables]
        yo = np.identity(4)

        def residuo(x):
            pedidos = {k: dict(v) for k, v in p.valores.items()}
            for (u, c), v in zip(variables, x, strict=True):
                pedidos.setdefault(u, {})[c] = float(v)
            comps = poses_de_componentes(estado, pedidos, p.libres)
            filas = []
            for a in moviendo:
                r = (comps.get(a.comp, yo) @ a.local)[:3] - (a.punto + delta)
                filas.append(r if direccion is None else r - (r @ direccion) * direccion)
            if self.lazos:
                efectivos = valores_de_estudio(estado, pedidos)
                for cid, c, escala in self.lazos:
                    m1, m2 = (comps.get(k, yo) @ _matriz_de(estado, k) for k in (c["comp1"], c["comp2"]))
                    filas.append(PESO_CIERRE * error_cierre(c, m1, m2, efectivos[cid], escala))
            return np.concatenate(filas)

        abierto = lambda r: np.linalg.norm(r[3 * len(moviendo):]) / PESO_CIERRE        # noqa: E731
        inicial = abierto(residuo(x)) if self.lazos else 0.0
        if self.lazos:          # el amortiguado de abajo frena el avance a lo largo del lazo (el peso del cierre domina): región de confianza
            x = least_squares(residuo, np.clip(x, bajo, alto), bounds=(bajo, alto), max_nfev=ITERACIONES_LAZO * 4).x
        for _ in range(0 if self.lazos else ITERACIONES):
            r = residuo(x)
            J = np.column_stack([(residuo(x + PASO_DERIVADA * e) - r) / PASO_DERIVADA for e in np.identity(len(x))])
            A = J.T @ J
            paso = np.clip(np.linalg.solve(A + np.diag(1e-3 * np.diag(A) + 1e-9), -J.T @ r), -tope, tope)
            x = np.clip(x + paso, bajo, alto)
            if np.linalg.norm(paso) < 1e-5:
                break
        if self.lazos and abierto(residuo(x)) > max(TOLERANCIA_CIERRE, inicial):
            return                  # no hay forma de seguir con el lazo cerrado: se queda donde estaba
        for (u, c), v in zip(variables, x, strict=True):
            p.valores.setdefault(u, {})[c] = float(v)

    def soltar(self):
        if self.p.foto() != self.antes:
            self.p.historia.append(self.antes)
        elif not self.p.historia:
            self.doc.posicion_pendiente = None

    def cancelar(self):
        self.p.volver(self.antes)
        self.soltar()
