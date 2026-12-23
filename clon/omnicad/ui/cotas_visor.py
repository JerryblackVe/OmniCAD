# -*- coding: utf-8 -*-
"""Las cotas de un boceto terminado, para dibujarlas en el visor 3D (P-23e2: «Mostrar cota» fuera del editor).

Lo mismo que el lienzo del editor pero reducido a líneas y un rótulo: línea de cota con sus auxiliares, radio o diámetro,
arco del ángulo y la línea entre lo que mide. Todo en mm del plano del boceto (u, v); `a_3d` lo lleva al espacio.
"""
import math

from ..restricciones.boceto import ErrorBoceto
from . import formato


def texto(c, valor):
    """El valor con su prefijo y su unidad; entre paréntesis si es de referencia (como el editor)."""
    angular = c.tipo == "angulo"
    unidad = "°" if angular else f" {formato.sufijo()}"
    prefijo = {"radio": "R", "diametro": "⌀"}.get(c.tipo, "⌀" if c.datos.get("diametral") else "")
    t = f"{prefijo}{formato.numero(valor if angular else formato.longitud(valor), angular=angular)}{unidad}"
    return f"({t})" if c.referencia else t


def _marca(b, c, desfase, centroide):
    """([(a, b), …] en uv, ancla uv) de la cota `c`, o None si no se puede ubicar."""
    marco = b.ejes_cota(c)
    if marco is not None:
        a, p, u, n, s0 = marco
        off = c.datos.get("desfase")
        if off is None:
            off = desfase
            if c.tipo == "distancia" and ((a[0] + p[0]) / 2 - centroide[0]) * n[0] + ((a[1] + p[1]) / 2 - centroide[1]) * n[1] < 0:
                off = -off
        s = s0 + off
        ua, ub = a[0] * u[0] + a[1] * u[1], p[0] * u[0] + p[1] * u[1]
        da, db = (u[0] * ua + n[0] * s, u[1] * ua + n[1] * s), (u[0] * ub + n[0] * s, u[1] * ub + n[1] * s)
        um = (ua + ub) / 2 + c.datos.get("texto", 0.0)
        return [(a, da), (p, db), (da, db)], (u[0] * um + n[0] * s, u[1] * um + n[1] * s)
    if c.tipo in ("radio", "diametro"):
        cent, r = b.coords(b.curvas[c.entidades[0]].centro), b.radio(c.entidades[0])
        ubic = c.datos.get("ubic")
        ang = math.atan2(ubic[1] - cent[1], ubic[0] - cent[0]) if ubic else math.pi / 4
        borde = (cent[0] + r * math.cos(ang), cent[1] + r * math.sin(ang))
        ini = cent if c.tipo == "radio" else (cent[0] - r * math.cos(ang), cent[1] - r * math.sin(ang))
        fin = tuple(ubic) if ubic else (borde[0] + desfase * math.cos(ang), borde[1] + desfase * math.sin(ang))
        return [(ini, borde), (borde, fin)], fin
    if c.tipo == "angulo":
        arco = b.arco_angulo(c)
        if arco is None:
            return None
        o, t0, t1 = arco
        ubic = c.datos.get("ubic")
        r = max(math.dist(o, ubic), 1e-6) if ubic else desfase * 1.8
        pasos = max(4, int(abs(t1 - t0) / 0.08))
        pts = [(o[0] + r * math.cos(t0 + (t1 - t0) * i / pasos), o[1] + r * math.sin(t0 + (t1 - t0) * i / pasos))
               for i in range(pasos + 1)]
        tm = (t0 + t1) / 2
        segmentos = list(zip(pts, pts[1:], strict=False))
        if (te := b.rayo_angulo(c, o, t0, t1)) is not None:                  # B-2025: el eje, corrido hasta el arco
            segmentos.append((o, (o[0] + r * math.cos(te), o[1] + r * math.sin(te))))
        return segmentos, (o[0] + r * math.cos(tm), o[1] + r * math.sin(tm))
    seg = b.segmento_cota(c)
    if seg is None:
        return None
    ancla = tuple(c.datos["ubic"]) if "ubic" in c.datos else ((seg[0][0] + seg[1][0]) / 2, (seg[0][1] + seg[1][1]) / 2)
    return [tuple(seg)], ancla


def marcas(b):
    """[(segmentos uv, ancla uv, texto)] de todas las cotas del boceto `b`. Una cota que no se puede medir o ubicar
    se salta: dibujar nunca debe fallar."""
    pts = [b.coords(k) for k in b.puntos]
    if not pts:
        return []
    centroide = (sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts))
    ancho = max(x for x, _ in pts) - min(x for x, _ in pts)
    alto = max(y for _, y in pts) - min(y for _, y in pts)
    desfase = max(math.hypot(ancho, alto) * 0.08, 1e-3)
    salida = []
    for c in b.cotas.values():
        try:
            valor = b.medir(c)
            marca = _marca(b, c, desfase, centroide)
        except (ErrorBoceto, KeyError, IndexError, ValueError, ZeroDivisionError):
            continue
        if marca is not None:
            salida.append((marca[0], marca[1], texto(c, valor)))
    return salida
