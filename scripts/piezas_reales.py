"""Prueba fija con piezas reales de Gerardo: las abre, las recalcula enteras y compara cuerpos y volumen con lo medido.

Nunca toca el original: trabaja sobre una copia en una carpeta temporal y la borra al terminar. Los nombres y las medidas
quedan en `evidencias/piezas_reales.json` (fuera de git: el repo es público). Corre en la PC, una pieza por vez.
Uso, desde la raíz del repo, con el Python del venv:
    scripts/piezas_reales.py medir "D:/DISEÑOS OMNICAD/pieza.omnicad" ...   guarda la medida de hoy como la buena
    scripts/piezas_reales.py comprobar                                      sale con 1 si alguna da distinto
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BASE = Path(os.environ.get("OMNICAD_PIEZAS_REALES", RAIZ / "evidencias" / "piezas_reales.json"))
TOPE = 600          # s por pieza
TOLERANCIA = 1e-3   # 0,1 % del volumen


def _hija(ruta):
    """En el proceso aparte: abre la copia, recalcula todo y escribe la medida en una línea JSON."""
    sys.path.insert(0, str(RAIZ / "clon"))
    from omnicad import api
    from omnicad.api.sesion import Sesion

    def llamar(nombre, **k):
        r = api.llamar(sesion, nombre, k)
        if not r["ok"]:
            raise SystemExit(f"{nombre}: {r['mensaje']}")
        return r["result"]
    sesion = Sesion()
    llamar("open_document", path=ruta, summary=True)
    r = llamar("recompute_all")
    cuerpos = llamar("get_scene_info")["bodies"]
    print("MEDIDA " + json.dumps({"pasos": r["steps"], "fallan": sorted(f["id"] for f in r["failed_steps"]),
                                  "volumenes": sorted(round(c.get("volume") or 0, 3) for c in cuerpos)}))


def medir(original):
    """(medida, segundos) de una copia de `original`; la copia se borra siempre."""
    with tempfile.TemporaryDirectory(prefix="omnicad_pieza_", ignore_cleanup_errors=True) as carpeta:
        copia = Path(carpeta) / Path(original).name
        shutil.copyfile(original, copia)
        entorno = {**os.environ, "OMNICAD_PLUGINS": ",", "OMNICAD_SIN_FABRICA": "1", "PYTHONIOENCODING": "utf-8",
                   "OMNICAD_AJUSTES_INI": str(Path(carpeta) / "ajustes.ini"), "OMNICAD_REGISTRO_DIR": carpeta}
        inicio = time.monotonic()
        r = subprocess.run([sys.executable, str(RAIZ / "scripts/turno.py"), "--plazo", str(TOPE), "--", sys.executable,
                            __file__, "_hija", str(copia)], env=entorno, capture_output=True, text=True, encoding="utf-8")
        linea = next((x for x in r.stdout.splitlines() if x.startswith("MEDIDA ")), None)
        if linea is None:
            return {"error": (r.stderr.strip().splitlines() or ["sin respuesta"])[-1][:200]}, time.monotonic() - inicio
        return json.loads(linea[7:]), time.monotonic() - inicio


def diferencias(buena, hoy):
    """Lista de diferencias en palabras; vacía si la pieza da lo mismo."""
    if "error" in hoy:
        return [hoy["error"]]
    d = []
    if hoy["fallan"] != buena["fallan"]:
        d.append(f"pasos con error: {buena['fallan']} → {hoy['fallan']}")
    a, b = buena["volumenes"], hoy["volumenes"]
    if len(a) != len(b):
        d.append(f"cuerpos: {len(a)} → {len(b)}")
    else:
        d += [f"volumen {x:.1f} → {y:.1f} mm³" for x, y in zip(a, b, strict=True) if abs(x - y) > max(TOLERANCIA * abs(x), 0.01)]
    return d


def main(args):
    sys.stdout.reconfigure(encoding="utf-8")
    base = json.loads(BASE.read_text(encoding="utf-8")) if BASE.exists() else {}
    if args[:1] == ["_hija"]:
        return _hija(args[1])
    if args[:1] == ["medir"] and args[1:]:
        for ruta in args[1:]:
            m, s = medir(ruta)
            print(f"{Path(ruta).name}: {s:.0f} s · {m}", flush=True)
            if "error" not in m:
                base[ruta] = {**m, "sha256": hashlib.sha256(Path(ruta).read_bytes()).hexdigest()}
        BASE.parent.mkdir(exist_ok=True)
        BASE.write_text(json.dumps(base, ensure_ascii=False, indent=1), encoding="utf-8")
        return 0
    if args != ["comprobar"] or not base:
        sys.exit(__doc__)
    mal = 0
    for ruta, buena in base.items():
        nombre = Path(ruta).name
        if not Path(ruta).exists() or hashlib.sha256(Path(ruta).read_bytes()).hexdigest() != buena["sha256"]:
            print(f"- {nombre}: el archivo cambió o no está; volver a medirla si está bien", flush=True)
            continue
        m, s = medir(ruta)
        d = diferencias(buena, m)
        mal += bool(d)
        print(f"{'✗' if d else '✓'} {nombre} ({s:.0f} s)" + "".join(f"\n    {x}" for x in d[:5]), flush=True)
    return 1 if mal else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
