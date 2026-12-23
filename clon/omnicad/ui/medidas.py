# -*- coding: utf-8 -*-
"""Texto de medidas de lo elegido para la barra de abajo a la derecha, como Fusion:
"1 Cara | Área: 3892.358 mm^2", "1 Arista | Longitud: 100.000 mm", "1 Perfil | Área: 1341.141 mm^2"."""
from ..nucleo import geometria as geo
from . import formato

NOMBRES = {"cara": ("Cara", "Caras"), "arista": ("Arista", "Aristas"), "vertice": ("Vértice", "Vértices"),
           "cuerpo": ("Cuerpo", "Cuerpos"), "perfil": ("Perfil", "Perfiles"),
           "curva_boceto": ("Curva de boceto", "Curvas de boceto"), "punto_boceto": ("Punto de boceto", "Puntos de boceto"),
           "plano": ("Plano", "Planos"), "eje": ("Eje", "Ejes"), "punto": ("Punto", "Puntos"),
           "boceto": ("Boceto", "Bocetos"), "componente": ("Componente", "Componentes")}


def _forma(hit, estado):
    if hit.get("forma") is not None:
        return hit["forma"]
    if hit["tipo"] == "cuerpo" and estado is not None:
        cuerpo = estado.cuerpos.get(hit["ref"].get("cuerpo"))
        return cuerpo.forma if cuerpo is not None else None
    return None


def texto_medidas(hits, estado=None):
    """Resumen de la selección; "" si no hay nada elegido."""
    if not hits:
        return ""
    tipos = {h["tipo"] for h in hits}
    n = len(hits)
    if len(tipos) > 1:
        return f"{n} objetos"
    tipo = tipos.pop()
    singular, plural = NOMBRES.get(tipo, (tipo, tipo))
    cabecera = f"{n} {singular if n == 1 else plural}"
    formas = [_forma(h, estado) for h in hits]
    if any(f is None for f in formas):
        return cabecera
    try:
        if tipo == "cuerpo" and estado is not None:
            tipos_cuerpos = {estado.cuerpos[h["ref"]["cuerpo"]].tipo for h in hits}
            if "superficie" in tipos_cuerpos:
                if len(tipos_cuerpos) > 1:
                    return cabecera
                tipo = "superficie"
        if tipo in ("cara", "perfil", "superficie", "cuerpo") and any(geo.medida_lenta(f) for f in formas):
            # tardaría segundos en el hilo de la ventana: se mide solo si se pide
            return f"{cabecera} | Volumen: en Propiedades" if tipo == "cuerpo" else cabecera
        if tipo in ("cara", "perfil", "superficie"):
            return f"{cabecera} | Área: {formato.longitud(sum(geo.area(f) for f in formas), 2):.3f} {formato.sufijo(2, True)}"
        if tipo in ("arista", "curva_boceto"):
            return f"{cabecera} | Longitud: {formato.longitud(sum(geo.longitud(f) for f in formas)):.3f} {formato.sufijo()}"
        if tipo == "cuerpo":
            return f"{cabecera} | Volumen: {formato.longitud(sum(geo.volumen(f) for f in formas), 3):.3f} {formato.sufijo(3, True)}"
    except Exception:  # noqa: BLE001 — una medida que no se puede calcular no debe romper la selección
        return cabecera
    if tipo in ("vertice", "punto") and n == 1 and hits[0].get("punto") is not None:
        x, y, z = (formato.longitud(float(c)) for c in hits[0]["punto"])
        return f"{cabecera} | Posición: {x:.3f}, {y:.3f}, {z:.3f} {formato.sufijo()}"
    return cabecera
