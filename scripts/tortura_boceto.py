# -*- coding: utf-8 -*-
"""Tortura del boceto por la API (sin ventana): valores raros en cotas, restricciones, recorte/extensión/empalme y patrones, y
secuencias al azar con semilla (deshacer y rehacer paso a paso, guardar y reabrir). Busca INTERNAL_ERROR, bocetos que cambian
cuando la llamada falla, llamadas de más de 5 s y estados que deshacer no devuelve.

    python scripts/tortura_boceto.py valores          # matriz de valores raros
    python scripts/tortura_boceto.py azar 0 40        # semillas 0..39 (cada una, 25 pasos)

Desde `clon/` con el Python del venv. No toca el repo: trabaja sobre sesiones en memoria y un archivo temporal."""
import itertools
import json
import os
import random
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "clon"))
from omnicad import api  # noqa: E402

RAROS = [0, -1, -5, 1e-9, 1e6, 1e7, 1e12, float("nan"), float("inf"), "", "  ", "abc", "0", "-3", "1e400", "2*", "(1+", "1/0",
         "sqrt(-1)", "10 mm", "45 deg", "5,5", "d1", "d999", "-d1", "9" * 400, None, True, [1], {"a": 1}]
HALLAZGOS, TIEMPOS = [], []


def nueva():
    s = api.Sesion()
    for n, a in (("create_sketch", {"name": "S", "plane": "XY"}), ("draw_rectangle", {"sketch": "S", "x1": 0, "y1": 0, "x2": 40, "y2": 30}),
                 ("draw_circle", {"sketch": "S", "center_x": 60, "center_y": 10, "radius": 5}),
                 ("draw_line", {"sketch": "S", "start_x": -10, "start_y": 15, "end_x": 50, "end_y": 15})):
        assert api.llamar(s, n, a)["ok"], n
    return s


def croquis(s):
    return api.llamar(s, "get_sketch", {"sketch": "S"})["result"]


def ids(s):
    r = croquis(s)
    return ([e["id"] for e in r["entities"] if e["type"] == "line"], [e["id"] for e in r["entities"] if e["type"] == "circle"], r)


def foto(s):
    return json.dumps(croquis(s), sort_keys=True, default=str)


def probar(etiqueta, s, nombre, **a):
    """Llama y anota lo que no debe pasar. Devuelve la respuesta."""
    antes, pasos = foto(s), len(s.doc.operaciones)
    t = time.time()
    r = api.llamar(s, nombre, {"sketch": "S", **a})
    dt = time.time() - t
    TIEMPOS.append((dt, nombre, json.dumps(a, default=str)[:90]))
    texto = str(r.get("mensaje"))
    if "desconocidos" in texto:
        HALLAZGOS.append((etiqueta, nombre, a, "GUION: " + texto[:120]))
    if dt > 5:
        HALLAZGOS.append((etiqueta, nombre, a, f"LENTO {dt:.1f} s"))
    if not r.get("ok"):
        if r.get("error_kind") == "INTERNAL_ERROR":
            HALLAZGOS.append((etiqueta, nombre, a, "INTERNAL_ERROR " + texto[:120]))
        if foto(s) != antes or len(s.doc.operaciones) != pasos:
            HALLAZGOS.append((etiqueta, nombre, a, "FALLÓ PERO CAMBIÓ EL DOCUMENTO"))
    return r


def valores():
    for v in RAROS:
        s = nueva()
        ln, ci, _ = ids(s)
        for t, e in (("distance", [ln[0]]), ("horizontal", [ln[0]]), ("radius", [ci[0]]), ("diameter", [ci[0]]), ("angle", [ln[0], ln[-1]])):
            probar("cota", s, "add_dimension", type=t, entities=e, value=v)
        probar("cota offset", s, "add_dimension", type="distance", entities=[ln[0]], value=20, offset=v, text_offset=v, position=[v, v])
        d = ((api.llamar(s, "add_dimension", {"sketch": "S", "type": "horizontal", "entities": [ln[1]], "value": 30}).get("result") or {}).get("dimension"))
        probar("edit cota", s, "edit_dimension", dimension=d if isinstance(d, int) else 1, value=v)
        for modo in ("trim", "extend", "break"):
            probar(modo, s, "trim_sketch_curve", entity=ln[-1], x=v, y=v, mode=modo)
        probar("extender", s, "extend_sketch_curve", curve=ln[-1], point=[v, v])
        probar("empalme", s, "sketch_fillet", entity1=ln[0], entity2=ln[1], radius=v)
        probar("empalme vértice", s, "sketch_fillet", vertex=2, radius=v)
        probar("chaflán", s, "sketch_chamfer", line1=ln[0], line2=ln[1], distance=v)
        probar("chaflán ángulo", s, "sketch_chamfer", line1=ln[2], line2=ln[3], distance=5, angle=v)
        probar("desfase", s, "offset_sketch_curves", entity=ln[0], distance=v, side_x=1, side_y=1)
        probar("radio", s, "set_circle_radius", curve=ci[0], radius=v)
        probar("spline", s, "draw_spline", points=[[0, 0], [v, v], [5, 5]])
        probar("círculo", s, "draw_circle", center_x=v, center_y=v, radius=v)
        probar("arco", s, "draw_arc", start_x=v, start_y=0, center_x=0, center_y=0, sweep_angle=v)
        probar("óvalo", s, "draw_slot", points=[[0, 0], [v, v]], width=v)
        probar("polígono", s, "create_polygon", center_x=0, center_y=0, radius=v, sides=v)
        for c in (v, 2):
            probar("patrón rect", s, "sketch_rectangular_pattern", entities=[ci[0]], count1=c, distance1=20, count2=2, distance2=v, angle=v)
            probar("patrón circ", s, "sketch_circular_pattern", entities=[ci[0]], count=c, total_angle=v, center_x=v, center_y=v)
    for c in (1000, 1001):                   # el tope de copias (1000): lento; cada una en un boceto limpio (dos seguidas pasan de 30 s)
        s = nueva()
        probar("tope patrón", s, "sketch_circular_pattern", entities=[ids(s)[1][0]], count=c)
    for e in (0, -1, -2, 999, -9, None, "x", [1]):
        s = nueva()
        ln, ci, _ = ids(s)
        probar("recorte", s, "trim_sketch_curve", entity=e, x=1, y=1)
        probar("empalme", s, "sketch_fillet", entity1=e, entity2=e, radius=3)
        probar("empalme igual", s, "sketch_fillet", entity1=ln[0], entity2=ln[0], radius=3)
        probar("empalme paralelas", s, "sketch_fillet", entity1=ln[0], entity2=ln[2], radius=3)
        probar("patrón", s, "sketch_rectangular_pattern", entities=[e], count1=3, distance1=20)
        probar("simetría", s, "mirror_sketch", entities=[e], axis=ln[0])
    s = nueva()
    ln, ci, r = ids(s)
    pool = [ln[0], ln[1], ln[-1], ci[0], r["points"][0]["id"], r["points"][1]["id"], 0, -1, -2, 999, None]
    for t in ("coincident", "horizontal", "vertical", "parallel", "perpendicular", "equal", "tangent", "concentric", "midpoint", "fix",
              "collinear", "symmetry", "curvature", "polygon"):
        for n in (0, 1, 2, 3):
            for combo in itertools.islice(itertools.product(pool, repeat=n), 0, 300):
                probar("restricción " + t, s, "add_constraint", type=t, entities=list(combo))


def azar(desde, hasta):
    mal = []
    for semilla in range(desde, hasta):
        rnd = random.Random(semilla)
        s = nueva()
        fotos = [foto(s)]
        for paso in range(25):
            ln, ci, r = ids(s)
            curvas = ln + ci
            v = rnd.choice([1, 3, 7.5, 12, 40, 100, 0.01, -3, 0])
            op = rnd.choice(["dim", "res", "emp", "cha", "rec", "pat", "patc", "rad", "lin", "cir", "des", "edit"])
            if op == "dim":
                a = ("add_dimension", dict(type=rnd.choice(["distance", "horizontal", "vertical", "radius", "diameter", "angle"]),
                                           entities=[rnd.choice(curvas), rnd.choice(curvas)][:rnd.choice([1, 2])], value=v))
            elif op == "res":
                a = ("add_constraint", dict(type=rnd.choice(["horizontal", "vertical", "parallel", "perpendicular", "equal", "tangent",
                                                             "concentric", "coincident", "collinear", "fix"]),
                                            entities=[rnd.choice(curvas), rnd.choice(curvas)][:rnd.choice([1, 2])]))
            elif op == "emp":
                a = ("sketch_fillet", dict(entity1=rnd.choice(curvas), entity2=rnd.choice(curvas), radius=v))
            elif op == "cha":
                a = ("sketch_chamfer", dict(line1=rnd.choice(curvas), line2=rnd.choice(curvas), distance=v))
            elif op == "rec":
                a = ("trim_sketch_curve", dict(entity=rnd.choice(curvas), x=rnd.uniform(-20, 70), y=rnd.uniform(-5, 35), mode=rnd.choice(["trim", "extend", "break"])))
            elif op == "pat":
                a = ("sketch_rectangular_pattern", dict(entities=[rnd.choice(curvas)], count1=rnd.choice([2, 3, 5]), distance1=rnd.choice([10, 25])))
            elif op == "patc":
                a = ("sketch_circular_pattern", dict(entities=[rnd.choice(curvas)], count=rnd.choice([2, 3, 6])))
            elif op == "rad":
                a = ("set_circle_radius", dict(curve=rnd.choice(curvas), radius=v))
            elif op == "lin":
                a = ("draw_line", dict(start_x=rnd.uniform(-20, 60), start_y=rnd.uniform(-20, 40), end_x=rnd.uniform(-20, 60), end_y=rnd.uniform(-20, 40)))
            elif op == "cir":
                a = ("draw_circle", dict(center_x=rnd.uniform(0, 60), center_y=rnd.uniform(0, 30), radius=rnd.choice([1, 4, 9])))
            elif op == "des":
                a = ("offset_sketch_curves", dict(entity=rnd.choice(curvas), distance=v, side_x=rnd.uniform(0, 40), side_y=rnd.uniform(0, 30)))
            else:
                if not r["dimensions"]:
                    continue
                a = ("edit_dimension", dict(dimension=rnd.choice(r["dimensions"])["id"], value=v))
            res = probar(f"azar {semilla}.{paso}", s, a[0], **a[1])
            if res.get("ok"):
                fotos.append(foto(s))             # cada llamada que sale bien deja un paso de deshacer, cambie o no el dibujo
        for i in range(len(fotos) - 1, 0, -1):
            if not api.llamar(s, "undo", {}).get("ok") or foto(s) != fotos[i - 1]:
                mal.append((semilla, "deshacer", i))
                break
        for i in range(1, len(fotos)):
            if not api.llamar(s, "redo", {}).get("ok") or foto(s) != fotos[i]:
                mal.append((semilla, "rehacer", i))
                break
        ruta = os.path.join(tempfile.mkdtemp(), "t.omnicad")
        if not api.llamar(s, "save_document", {"path": ruta}).get("ok"):
            mal.append((semilla, "guardar", 0))
        else:
            s2 = api.Sesion()
            if not api.llamar(s2, "open_document", {"path": ruta}).get("ok") or foto(s2) != foto(s):
                mal.append((semilla, "reabrir", 0))
    return mal


if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else "valores"
    problemas = azar(int(sys.argv[2]), int(sys.argv[3])) if modo == "azar" else []
    if modo != "azar":
        valores()
    for h in HALLAZGOS:
        print("HALLAZGO", h[0], h[1], str(h[2])[:120], h[3])
    for p in problemas:
        print("DESHACER/GUARDAR", p)
    print("más lentas:", [(round(t, 1), n) for t, n, _ in sorted(TIEMPOS, reverse=True)[:5]])
    print(f"=== {len(TIEMPOS)} llamadas, {len(HALLAZGOS)} hallazgos, {len(problemas)} fallas de deshacer o guardar")
    sys.exit(1 if HALLAZGOS or problemas else 0)
