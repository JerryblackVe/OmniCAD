# -*- coding: utf-8 -*-
"""B-1033: tiempo de Engrosar y Desfasar «agudo» de superficies en las solevaciones donde la unión afilada del kernel
tardaba (la de B-1014: círculo r 28,7 → rectángulo 245 × 65, y una reglada círculo → círculo). Cada caso corre en un
proceso aparte con tope de tiempo (el kernel llegó a tardar 2 min en fallar). Informa tiempo y volumen/área.

Uso (desde `clon/`):  .venv/bin/python ../scripts/bench_engrosar.py [--tope 150] [caso ...]
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clon"))


def _laminas():
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
                                    BRepBuilderAPI_MakeWire)
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo.solidos_crear_solevacion import solevar

    def circulo(cx, cy, z, r):
        return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(
            gp_Circ(gp_Ax2(gp_Pnt(cx, cy, z), gp_Dir(0, 0, 1)), r)).Edge()).Wire()
    c0 = BRepBuilderAPI_MakeFace(circulo(0, 0, 0, 28.7)).Face()
    pol = BRepBuilderAPI_MakePolygon()
    for x, y in ((0, 0), (245, 0), (245, 65), (0, 65)):
        pol.Add(gp_Pnt(x, y, 100))
    pol.Close()
    ancha = solevar([c0, BRepBuilderAPI_MakeFace(pol.Wire()).Face()])
    s = BRepOffsetAPI_ThruSections(True, True)
    s.AddWire(circulo(0, 0, 0, 30))
    s.AddWire(circulo(8, 3, 40, 20))
    s.Build()
    reglada = s.Shape()

    def lateral(cuerpo):                       # sin las tapas planas: la lámina que se engrosa
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        from OCP.GeomAbs import GeomAbs_Plane
        return [c for c in geo.caras(cuerpo) if BRepAdaptor_Surface(c).GetType() != GeomAbs_Plane]
    return {"ancha": (ancha, lateral(ancha)), "reglada": (reglada, lateral(reglada))}


def _caso(nombre, forma):
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import solidos_crear_volumenes as vol
    from omnicad.nucleo import superficies as sf
    cuerpo, caras = _laminas()[forma]
    cascaron = sf._coser_caras(caras)
    hechos = {
        "engrosar_agudo": lambda: sf.engrosar_superficie(cascaron, 1.0),
        "engrosar_simetrico": lambda: sf.engrosar_superficie(cascaron, 1.0, simetrica=True),
        "desfasar_agudo": lambda: sf.desfasar_superficie(cascaron, 1.0),
        "desfasar_agudo_menos": lambda: sf.desfasar_superficie(cascaron, -1.0),
        "volumen_un_lado": lambda: vol.engrosar(caras, 1.0),
        "volumen_simetrico": lambda: vol.engrosar(caras, 1.0, direccion="simetrica"),
    }
    t = time.perf_counter()
    try:
        r = hechos[nombre]()
        med = f"vol {geo.volumen_exacto(r):.1f}" if geo.solidos(r) else f"area {geo.area(r):.1f}"
        print(f"{time.perf_counter() - t:7.2f} s  valida={geo.es_valida(r)}  {med}")
    except Exception as e:  # noqa: BLE001 — se informa el mensaje
        print(f"{time.perf_counter() - t:7.2f} s  ERROR {str(e).splitlines()[0][:70]}")


CASOS = ("engrosar_agudo", "engrosar_simetrico", "desfasar_agudo", "desfasar_agudo_menos", "volumen_un_lado",
         "volumen_simetrico")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tope", type=float, default=150)
    ap.add_argument("--hijo", nargs=2)
    ap.add_argument("casos", nargs="*")
    a = ap.parse_args()
    if a.hijo:
        _caso(*a.hijo)
        sys.exit(0)
    for forma in ("ancha", "reglada"):
        for caso in (a.casos or CASOS):
            try:
                out = subprocess.run([sys.executable, __file__, "--hijo", caso, forma], capture_output=True,
                                     text=True, timeout=a.tope).stdout.strip().splitlines()
                print(f"{forma:8s} {caso:22s}", out[-1] if out else "sin salida (se cerró)", flush=True)
            except subprocess.TimeoutExpired:
                print(f"{forma:8s} {caso:22s} TOPE > {a.tope:g} s", flush=True)
