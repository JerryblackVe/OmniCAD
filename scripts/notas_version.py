"""Notas de la Release de GitHub sacadas del CHANGELOG (única fuente; Gerardo, 2026-12-05).

Uso: python scripts/notas_version.py 0.4.0 > notas.md
Imprime la sección `## [0.4.0]` de CHANGELOG.md y la forma de instalar (es y en).
Sale con error si la versión no tiene sección: la CI no publica una Release sin notas.
"""

import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parents[1] / "CHANGELOG.md"

INSTALAR = """
**Instalar / Install**
- Windows 10/11: `OmniCAD-{v}-windows-instalador.exe` (no pide administrador / no admin needed).
- Linux x86_64: `OmniCAD-{v}-x86_64.AppImage` (permiso de ejecución / make it executable).

English: see [README.en.md](https://github.com/JerryblackVe/OmniCAD/blob/main/README.en.md).
"""


def notas(version, texto=None):
    texto = CHANGELOG.read_text(encoding="utf-8") if texto is None else texto
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", texto, re.S | re.M)
    if not m or not m.group(1).strip():
        raise SystemExit(f"CHANGELOG.md no tiene la sección [{version}]: escribila antes de publicar.")
    return m.group(1).strip() + "\n" + INSTALAR.format(v=version)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(notas(sys.argv[1].removeprefix("v")))
