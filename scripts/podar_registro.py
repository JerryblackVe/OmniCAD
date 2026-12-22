"""Deja un solo Registro y una sola sección de Lecciones en PROJECT_LOG.md, sin entradas repetidas.
Lo anterior a DESDE va a docs/historial/registro_AAAA-MM.md (se agrega al final, sin repetir lo que ya está ahí).
Uso, desde la raíz del repo: python scripts/podar_registro.py AAAA-MM-DD [--escribir]"""
import collections
import pathlib
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")
desde, escribir = sys.argv[1], "--escribir" in sys.argv
log = pathlib.Path("PROJECT_LOG.md")
seccion, bloques, otros = "", {"Registro": [], "Lecciones aprendidas": []}, []
actual = None
for linea in log.read_text(encoding="utf-8").splitlines():
    if linea.startswith("## "):
        seccion, actual = linea[3:].strip(), None
        if seccion not in bloques:
            otros.append(linea)
    elif linea.startswith("- ") and seccion in bloques:
        actual = [linea]
        bloques[seccion].append(actual)
    elif actual is not None and linea.strip():
        actual.append(linea)
    elif linea.strip():
        otros.append(linea)
unicos = {s: list(dict.fromkeys("\n".join(b) for b in bs)) for s, bs in bloques.items()}
quedan, viejos = [], collections.defaultdict(list)
for b in unicos["Registro"]:
    m = re.match(r"- \*\*(\d{4}-\d{2})-(\d{2})", b)
    if m and f"{m[1]}-{m[2]}" < desde:
        viejos[m[1]].append(b)
    else:
        quedan.append(b)
nuevo = "## Registro\n" + "\n".join(quedan) + "\n\n## Lecciones aprendidas\n" + "\n".join(unicos["Lecciones aprendidas"]) + "\n"
print({s: (len(bloques[s]), len(unicos[s])) for s in bloques}, "quedan", len(quedan), "a historial", {k: len(v) for k, v in viejos.items()})
print("bytes", log.stat().st_size, "->", len(nuevo.encode()), "| líneas fuera de sección:", len(otros), otros[:5])
if escribir:
    if otros:
        sys.exit("hay líneas fuera de las dos secciones: miralas antes de escribir")
    for mes, bs in viejos.items():
        h = pathlib.Path(f"docs/historial/registro_{mes}.md")
        previo = h.read_text(encoding="utf-8") if h.exists() else f"# Registro de {mes}\n\n"
        faltan = [b for b in bs if b not in previo]
        h.write_text(previo.rstrip("\n") + "\n" + "\n".join(faltan) + "\n", encoding="utf-8", newline="\n")
    log.write_text(nuevo, encoding="utf-8", newline="\n")
