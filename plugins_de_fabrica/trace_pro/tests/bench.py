"""Banco sintético de Trace PRO contra la línea de base `trace_image` del núcleo.

Genera ~30 imágenes con la verdad conocida (en mm), vectoriza con el motor del plugin
(calidad alta, salvo 2 casos ultra) y con `vectorizar_imagen(..., curvas=True)` del núcleo,
mide el error de contorno (máximo/P95/medio, verdad -> vector) y escribe la tabla.
Uso:  python tests/bench.py [--salida resultado.md]
"""
import itertools
import math
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, r"D:\PROGRAMA\clon")
from _cargar import cargar_motor
from omnicad.io_archivos.vectorizar import vectorizar_imagen

motor = cargar_motor()

ANCHO_MM, ALTO_MM = 60.0, 45.0
SS = 3


def circulo(cx, cy, r, n=360):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def arco(cx, cy, r, a0, a1, n=90):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def poligono_regular(cx, cy, r_out, r_in, puntas=5):
    pts = []
    for i in range(2 * puntas):
        r = r_out if i % 2 == 0 else r_in
        a = -math.pi / 2 + i * math.pi / puntas
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def blob(cx, cy):
    pts = []
    for i in range(360):
        t = 2 * math.pi * i / 360
        r = 10 + 2.5 * math.sin(3 * t) + 1.2 * math.cos(2 * t)
        pts.append((cx + r * math.cos(t), cy + r * math.sin(t)))
    return pts


def estadio(cx, cy, largo_lineal, r):
    la = largo_lineal / 2
    pts = [(cx - la, cy + r)]
    pts += arco(cx + la, cy, r, 90, -90)
    pts += [(cx - la, cy - r)]
    pts += arco(cx - la, cy, r, -90, -270)
    return pts


RECT = [(10, 10), (50, 10), (50, 35), (10, 35)]
FORMAS = {
    "rectangulo": {"laazos": [(RECT, True)], "agujeros": 0, "circulos": []},
    "rect_con_agujero": {"laazos": [(RECT, True), (circulo(30, 22.5, 7), False)],
                         "agujeros": 1, "circulos": [(30, 22.5, 7)]},
    "circulo": {"laazos": [(circulo(30, 22.5, 12), True)], "agujeros": 0, "circulos": [(30, 22.5, 12)]},
    "anillo": {"laazos": [(circulo(30, 22.5, 14), True), (circulo(30, 22.5, 6), False)],
               "agujeros": 1, "circulos": [(30, 22.5, 14), (30, 22.5, 6)]},
    "rect_isla": {"laazos": [(RECT, True), (circulo(30, 22.5, 10), False), (circulo(30, 22.5, 4), True)],
                  "agujeros": 1, "circulos": [(30, 22.5, 10), (30, 22.5, 4)]},
    "triangulo": {"laazos": [([(10, 10), (50, 12), (28, 36)], True)], "agujeros": 0, "circulos": []},
    "ele": {"laazos": [([(12, 10), (48, 10), (48, 20), (24, 20), (24, 35), (12, 35)], True)],
            "agujeros": 0, "circulos": []},
    "equis_recta": {"laazos": [([(26, 8), (34, 8), (34, 19), (45, 19), (45, 26), (34, 26), (34, 37),
                                (26, 37), (26, 26), (15, 26), (15, 19), (26, 19)], True)],
                     "agujeros": 0, "circulos": []},
    "estrella": {"laazos": [(poligono_regular(30, 22.5, 13, 5.5), True)], "agujeros": 0, "circulos": []},
    "estadio": {"laazos": [(estadio(30, 22.5, 20, 8), True)], "agujeros": 0, "circulos": []},
    "blob": {"laazos": [(blob(30, 22.5), True)], "agujeros": 0, "circulos": []},
    "placa_chicos": {"laazos": [(RECT, True)] + [(circulo(x, 22.5, 0.8), False) for x in (20, 30, 40)],
                     "agujeros": 3, "circulos": [(x, 22.5, 0.8) for x in (20, 30, 40)]},
    "letra_h": {"laazos": [([(12, 10), (20, 10), (20, 19), (40, 19), (40, 10), (48, 10), (48, 35),
                            (40, 35), (40, 26), (20, 26), (20, 35), (12, 35)], True)],
                "agujeros": 0, "circulos": []},
}

CASOS = []
for nombre in FORMAS:
    CASOS.append((nombre, nombre, 800, "png", "alta"))
for nombre in ("rect_con_agujero", "circulo", "estrella", "estadio", "placa_chicos", "blob"):
    CASOS.append((nombre + "_jpeg", nombre, 800, "jpg", "alta"))
for nombre in ("rect_con_agujero", "anillo", "letra_h", "triangulo", "blob", "estrella"):
    CASOS.append((nombre + "_ruido", nombre, 800, "ruido", "alta"))
for nombre in ("circulo", "rect_con_agujero", "placa_chicos", "estadio"):
    CASOS.append((nombre + "_1600", nombre, 1600, "png", "alta"))
for nombre in ("rectangulo", "circulo"):
    CASOS.append((nombre + "_400", nombre, 400, "png", "alta"))
CASOS.append(("circulo_ultra1600", "circulo", 1600, "png", "ultra"))
CASOS.append(("rect_agujero_ultra1600", "rect_con_agujero", 1600, "png", "ultra"))


def render(forma, ancho_px, variante, destino, semilla=7):
    lazos = FORMAS[forma]["laazos"]
    alto_px = round(ancho_px * ALTO_MM / ANCHO_MM)
    img = Image.new("L", (ancho_px * SS, alto_px * SS), 255)
    dr = ImageDraw.Draw(img)

    def px(pts):
        return [(x / ANCHO_MM * ancho_px * SS, (ALTO_MM - y) / ALTO_MM * alto_px * SS) for x, y in pts]

    for pts, tinta in lazos:
        dr.polygon(px(pts), fill=0 if tinta else 255)
    img = img.resize((ancho_px, alto_px), Image.LANCZOS)
    if variante == "ruido":
        rng = np.random.default_rng(semilla)
        arr = np.clip(np.asarray(img, dtype=float) + rng.normal(0, 18, (alto_px, ancho_px)), 0, 255)
        img = Image.fromarray(arr.astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.7))
        img.save(destino)
    elif variante == "jpg":
        img.save(destino, quality=68)
    else:
        img.save(destino)
    return destino


def _densificar(pts, cerrado=True, paso=0.2):
    pts = list(pts) + ([pts[0]] if cerrado and len(pts) > 2 else [])
    salida = []
    for a, b in itertools.pairwise(pts):
        largo = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, int(largo / paso))
        salida += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
    salida.append(pts[-1])
    return salida


def puntos_base(prims, escala):
    salida = []
    for prim in prims:
        if prim[0] == "linea":
            salida += _densificar([(prim[1][0] * escala, prim[1][1] * escala),
                                   (prim[2][0] * escala, prim[2][1] * escala)], cerrado=False, paso=0.04)
        else:
            salida += _densificar([(x * escala, y * escala) for x, y in prim[1]], cerrado=prim[2], paso=0.04)
    return np.array(salida)


def error_contorno(verdad, puntos):
    if len(puntos) == 0:
        return (float("inf"),) * 3
    dist = np.empty(len(verdad))
    for i in range(0, len(verdad), 512):
        bloque = verdad[i:i + 512]
        d = np.hypot(bloque[:, None, 0] - puntos[None, :, 0], bloque[:, None, 1] - puntos[None, :, 1])
        dist[i:i + 512] = d.min(axis=1)
    return float(dist.max()), float(np.percentile(dist, 95)), float(dist.mean())


def circulos_detectados(modelo, forma):
    hallados = []
    for contorno in modelo["contornos"]:
        for s in contorno["segmentos"]:
            if s["tipo"] == "circulo":
                hallados.append(s)
    ok = 0
    for cx, cy, r in FORMAS[forma]["circulos"]:
        if any(math.hypot(s["centro"][0] - cx, s["centro"][1] - cy) <= 0.3
               and abs(s["radio"] - r) <= 0.3 for s in hallados):
            ok += 1
    return ok, len(FORMAS[forma]["circulos"])


def fidelidad(modelo, ruta):
    """% de píxeles dibujados cuyo color trazado (regiones pintadas con su relleno) difiere más de 32
    (distancia RGB) del original; el fondo que el plugin no dibuja no cuenta."""
    from omnicad_plugin_trace_pro.ajuste import invertir
    from omnicad_plugin_trace_pro.cruces import _polilinea
    rgba, ancho, alto = motor.cargar_imagen(ruta)
    a = rgba[:, :, 3:] / 255.0
    orig = rgba[:, :, :3] * a + 255.0 * (1 - a)
    esc = modelo["ancho_mm"] / ancho
    bordes = {c["id"]: c["segmentos"] for c in modelo["contornos"]}
    if "regiones" in modelo:
        grupos = [(r["relleno"], [[s for k, ad in lz for s in (bordes[k] if ad else invertir(bordes[k]))]
                                  for lz in r["lazos"]]) for r in modelo["regiones"]]
    else:
        grupos = [("#000000", [c["segmentos"]] + [h["segmentos"] for h in modelo["contornos"] if h["padre"] == c["id"]])
                  for c in modelo["contornos"] if c["padre"] is None]
    pintado, dibujado = np.zeros((alto, ancho, 3)), np.zeros((alto, ancho), bool)
    for relleno, lazos in grupos:
        masc = np.zeros((alto, ancho), bool)
        for segs in lazos:       # evenodd: cada lazo invierte la máscara
            pts = np.vstack([_polilinea(s)[0] for s in segs])
            lazo = Image.new("L", (ancho, alto), 0)
            ImageDraw.Draw(lazo).polygon([(x / esc - 0.5, (modelo["alto_mm"] - y) / esc - 0.5) for x, y in pts], fill=1)
            masc ^= np.asarray(lazo, bool)
        pintado[masc] = [int(relleno[i:i + 2], 16) for i in (1, 3, 5)]
        dibujado |= masc
    lejos = np.linalg.norm(pintado - orig, axis=2) > 32
    return 100.0 * float((lejos & dibujado).sum()) / max(1, int(dibujado.sum()))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    salida = Path(sys.argv[sys.argv.index("--salida") + 1]) if "--salida" in sys.argv else None
    filas = []
    tmp = Path(tempfile.mkdtemp(prefix="trace_pro_bench_"))
    for nombre, forma, ancho_px, variante, calidad in CASOS:
        ruta = tmp / f"{nombre}.{'jpg' if variante == 'jpg' else 'png'}"
        render(forma, ancho_px, variante, ruta)
        verdad = np.array([p for pts, _t in FORMAS[forma]["laazos"] for p in _densificar(pts, True, 0.25)])
        t0 = time.monotonic()
        # «Ancho final» es el ancho del DIBUJO (1.4.1): se pide el de la verdad para medir el error en sus mismos mm
        modelo = motor.vectorizar(str(ruta), float(np.ptp(verdad[:, 0])), calidad=calidad)
        t_motor = time.monotonic() - t0
        err_m = error_contorno(verdad, motor.muestrear_modelo(modelo))
        prims = vectorizar_imagen(str(ruta), curvas=True, angulo_esquina=60.0, tolerancia=0.5, suavizado=1.0)
        err_b = error_contorno(verdad, puntos_base(prims, ANCHO_MM / ancho_px))
        ent_m = sum(len(c["segmentos"]) for c in modelo["contornos"])
        circ_ok, circ_tot = circulos_detectados(modelo, forma)
        filas.append({"caso": nombre, "calidad": calidad, "err_m": err_m, "err_b": err_b,
                      "ent_m": ent_m, "ent_b": len(prims), "t": t_motor, "fid": fidelidad(modelo, str(ruta)),
                      "agujeros": f"{modelo['diagnostico']['agujeros']}/{FORMAS[forma]['agujeros']}",
                      "circulos": f"{circ_ok}/{circ_tot}"})
        print(f"{nombre:28s} P95 motor {err_m[1]:7.3f}  base {err_b[1]:7.3f}  ent {ent_m:3d}/{len(prims):3d}")
    lineas = ["| Caso | Cal. | Motor máx/P95/medio (mm) | Base máx/P95/medio (mm) | Ent. motor/base | Agujeros | Círculos | Difiere >32 % | s |",
              "|---|---|---|---|---|---|---|---|---|"]
    for f in filas:
        e_m = "/".join(f"{v:.3f}" for v in f["err_m"])
        e_b = "/".join(f"{v:.3f}" for v in f["err_b"])
        lineas.append(f"| {f['caso']} | {f['calidad']} | {e_m} | {e_b} | {f['ent_m']}/{f['ent_b']} "
                      f"| {f['agujeros']} | {f['circulos']} | {f['fid']:.2f} | {f['t']:.2f} |")
    altas = [f for f in filas if f["calidad"] == "alta"]
    ultras = [f for f in filas if f["calidad"] == "ultra"]
    lineas.append("")
    lineas.append(f"- Alta: P95 ≤ 0,10 mm en {sum(1 for f in altas if f['err_m'][1] <= 0.10)}/{len(altas)} casos; "
                  f"máximo {max(f['err_m'][0] for f in altas):.3f} mm.")
    lineas.append(f"- Ultra: P95 ≤ 0,05 mm en {sum(1 for f in ultras if f['err_m'][1] <= 0.05)}/{len(ultras)} casos; "
                  f"máximo {max(f['err_m'][0] for f in ultras):.3f} mm.")
    aguj_ok = sum(int(f["agujeros"].split("/")[0]) for f in filas)
    aguj_tot = sum(int(f["agujeros"].split("/")[1]) for f in filas)
    circ_ok = sum(int(f["circulos"].split("/")[0]) for f in filas)
    circ_tot = sum(int(f["circulos"].split("/")[1]) for f in filas)
    lineas.append(f"- Agujeros conservados: {aguj_ok}/{aguj_tot}. Círculos detectados como círculos: {circ_ok}/{circ_tot}.")
    lineas.append(f"- Entidades totales: motor {sum(f['ent_m'] for f in filas)} vs base {sum(f['ent_b'] for f in filas)} "
                  f"en {len(filas)} casos.")
    texto = "\n".join(lineas) + "\n"
    print("\n" + texto)
    if salida:
        salida.write_text(texto, encoding="utf-8")
        print(f"Tabla guardada en {salida}")


if __name__ == "__main__":
    main()
