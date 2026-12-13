"""Motor del ejemplo 11 en Python (solo biblioteca estándar). Lee el pedido de OmniCAD y escribe un STL binario.

Uso: motor.py calcular <pedido.json> <resultado.stl>. La versión en Rust (../rust) hace las mismas cuentas."""
import json
import math
import struct
import sys
from pathlib import Path

PASO = 5.0          # grados de giro por capa
CAPAS_MAXIMAS = 360


def normalizado(v):
    largo = math.sqrt(sum(x * x for x in v))
    if largo == 0:
        raise ValueError("la normal de la cara es nula")
    return [x / largo for x in v]


def cruz(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def torcer(cara, altura, angulo, capas):
    """Los triángulos (tríos de puntos) de la cara extruida `altura` mm y girada `angulo` radianes."""
    v, t, n = cara["vertices"], cara["triangulos"], normalizado(cara["plano"]["normal"])
    areas, centro = 0.0, [0.0, 0.0, 0.0]
    for a, b, c in t:
        area = math.hypot(*cruz([v[b][i] - v[a][i] for i in range(3)], [v[c][i] - v[a][i] for i in range(3)]))
        areas += area
        for i in range(3):
            centro[i] += area * (v[a][i] + v[b][i] + v[c][i]) / 3
    if areas == 0:
        raise ValueError("una cara no tiene área")
    centro = [x / areas for x in centro]

    niveles = []
    for k in range(capas + 1):
        f = k / capas
        seno, coseno = math.sin(angulo * f), math.cos(angulo * f)
        nivel = []
        for p in v:
            d = [p[i] - centro[i] for i in range(3)]
            lado, eje = cruz(n, d), sum(n[i] * d[i] for i in range(3))
            nivel.append(tuple(centro[i] + d[i] * coseno + lado[i] * seno + n[i] * (eje * (1 - coseno) + altura * f)
                               for i in range(3)))
        niveles.append(nivel)

    base, punta = niveles[0], niveles[-1]
    salida = [(base[a], base[c], base[b]) for a, b, c in t] + [(punta[a], punta[b], punta[c]) for a, b, c in t]
    aristas = {(x, y) for a, b, c in t for x, y in ((a, b), (b, c), (c, a))}
    for x, y in sorted(aristas):
        if (y, x) not in aristas:       # borde: una sola vez en la cara
            for abajo, arriba in zip(niveles, niveles[1:], strict=False):
                # Pared en 4 triángulos desde su centro: partida en 2 por una diagonal, al girar pierde volumen.
                esquinas = (abajo[x], abajo[y], arriba[y], arriba[x])
                medio = tuple(sum(p[i] for p in esquinas) / 4 for i in range(3))
                salida += [(p, q, medio) for p, q in zip(esquinas, esquinas[1:] + esquinas[:1], strict=True)]
    return salida if altura > 0 else [(a, c, b) for a, b, c in salida]


def calcular(pedido, destino):
    if pedido.get("protocolo") != 1:
        raise ValueError("versión de protocolo desconocida")
    valores = pedido["valores"]
    altura, giro = valores["altura"], valores["giro"]
    if abs(altura) < 1e-6:
        raise ValueError("la altura no puede ser cero")
    capas = max(1, math.ceil(abs(giro) / PASO))
    if capas > CAPAS_MAXIMAS:
        capas = CAPAS_MAXIMAS
        print("AVISO Giro muy grande: la superficie sale facetada")
    triangulos = [tri for cara in valores["caras"] for tri in torcer(cara, altura, math.radians(giro), capas)]
    with Path(destino).open("wb") as f:
        f.write(bytes(80) + struct.pack("<I", len(triangulos)))
        for tri in triangulos:
            f.write(struct.pack("<12fH", 0, 0, 0, *(x for p in tri for x in p), 0))


def main():
    modo, *rutas = sys.argv[1:]
    try:
        if modo == "autoprueba":
            Path(rutas[0]).write_text(json.dumps({"ok": True, "checks": [
                {"name": "motor", "ok": True, "message": "Motor listo"}]}), encoding="utf-8")
        elif modo == "calcular":
            calcular(json.loads(Path(rutas[0]).read_text(encoding="utf-8")), rutas[1])
        else:
            raise ValueError("modo desconocido")
    except (ValueError, KeyError, TypeError, IndexError, OSError) as exc:
        print(f"ERROR {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
