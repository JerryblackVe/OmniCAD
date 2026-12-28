"""Repartir cuerpos a lo largo de un eje con separación pareja (pedido «Smart Gizmo»; no es un comando de Fusion)."""
import numpy as np

from ..nucleo import geometria as geo
from . import entidades as ent
from .operaciones import ErrorOperacion, Operacion, _deps_objetivo, _resolver, anotar_movimiento, registrar_operacion
from .ops_modificar import OpApoyar, _matriz_traslacion

EJES_DISENO = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}
MODOS = {"huecos": "Huecos iguales", "centros": "Centros parejos", "separacion": "Separación fija"}


class OpDistribuir(Operacion):
    """Repartir cuerpos a lo largo de un eje (el del diseño «x», «y», «z», o una arista o eje de construcción).
    Se ordenan por su posición sobre el eje y solo se mueven a lo largo de él. `huecos`: el primero y el último quedan
    y el espacio libre entre vecinos es el mismo; `centros`: el primero y el último quedan y los centros quedan
    parejos; `separacion`: el primero queda y cada uno sigue al anterior a `separacion` mm (puede ser 0 o negativa)."""
    TIPO, ETIQUETA, ICONO = "distribuir", "Repartir", "⇹"
    PARAMS = {"cuerpos": [], "eje": "x", "modo": "huecos", "separacion": "0 mm"}
    EXPRESIONES = ("separacion",)
    OPCIONES = {"modo": MODOS}

    def dependencias(self):
        e = self.p["eje"]
        return (_deps_objetivo(self.p["cuerpos"]) | (set() if isinstance(e, str) else ent.dependencias_de(e))) - {self.id}

    def _direccion(self, estado):
        e = self.p["eje"]
        if isinstance(e, str):
            if e.lower() not in EJES_DISENO:
                raise ErrorOperacion("El eje de repartir es x, y, z o una arista o eje de construcción.")
            return np.array(EJES_DISENO[e.lower()])
        d = np.asarray(ent.como_eje(_resolver(e, estado))[1], float)
        return d / np.linalg.norm(d)

    def ejecutar(self, estado, ctx):
        p = self.p
        if p["modo"] not in MODOS:
            raise ErrorOperacion(f"Modo de repartir desconocido: {p['modo']}.")
        ids = list(dict.fromkeys(estado.cuerpo(c).id for c in p["cuerpos"]))
        if len(ids) < 2:
            raise ErrorOperacion("Elegí al menos dos cuerpos para repartir.")
        n, cero = self._direccion(estado), np.zeros(3)
        tramos = {}
        for i in ids:
            c = estado.cuerpos[i]
            lo, hi = OpApoyar.distancia_minima(c, cero, n), OpApoyar.distancia_minima(c, cero, -n)
            if lo is None or hi is None:
                raise ErrorOperacion(f"«{c.nombre}» está vacío: no tiene posición que repartir.")
            tramos[i] = (lo, -hi)
        orden = sorted(ids, key=lambda i: sum(tramos[i]))
        ancho = {i: tramos[i][1] - tramos[i][0] for i in orden}
        primero, ultimo = orden[0], orden[-1]
        nuevo_lo, k = {primero: tramos[primero][0]}, len(orden) - 1
        if p["modo"] == "separacion":
            paso = ctx.evaluar(p["separacion"])
            for a, b in zip(orden, orden[1:], strict=False):
                nuevo_lo[b] = nuevo_lo[a] + ancho[a] + paso
        elif p["modo"] == "huecos":
            paso = (tramos[ultimo][1] - tramos[primero][0] - sum(ancho.values())) / k
            for a, b in zip(orden, orden[1:], strict=False):
                nuevo_lo[b] = nuevo_lo[a] + ancho[a] + paso
        else:
            c0, c1 = sum(tramos[primero]) / 2, sum(tramos[ultimo]) / 2
            for j, i in enumerate(orden):
                nuevo_lo[i] = c0 + (c1 - c0) * j / k - ancho[i] / 2
        if p["modo"] != "separacion" and any(nuevo_lo[b] - nuevo_lo[a] - ancho[a] < -1e-9
                                              for a, b in zip(orden, orden[1:], strict=False)):
            ctx.aviso("Los cuerpos quedan encimados: no hay lugar entre el primero y el último para repartirlos.")
        for i in orden:
            d = nuevo_lo[i] - tramos[i][0]
            if abs(d) < 1e-9:
                continue
            c, m = estado.cuerpos[i], _matriz_traslacion(d * n)
            if getattr(c, "tipo", "solido") == "malla":
                nueva = c.forma.copia()
                nueva.vertices = (np.c_[nueva.vertices, np.ones(len(nueva.vertices))] @ m.T)[:, :3]
            else:
                nueva = geo.transformar(c.forma, m)
            c.forma = nueva
            anotar_movimiento(estado, c, m)


registrar_operacion(OpDistribuir)
