"""Chequeo nocturno del kernel geométrico (P-422; Gerardo, 2026-12-10: «hay que buscar la forma de que el kernel
siempre esté actualizado»).

Uso: python scripts/chequeo_kernel.py
Compara la versión fijada en `clon/requirements.txt` (cadquery-ocp) con la última de PyPI y con la última de
OpenCascade (etiquetas de su repositorio) y escribe UNA línea que `suite_noche.sh` deja en `ultima.txt`.
Solo lee metadatos (JSON): no descarga ni instala nada, y NUNCA actualiza solo: la versión nueva se prueba en una rama
con la suite y la humo antes de cambiar el número.
Siempre sale con 0: un chequeo que no pudo consultar lo dice, pero no hace fallar el cierre nocturno.
"""
import json
import re
import sys
from pathlib import Path
from urllib.request import Request, urlopen

RAIZ = Path(__file__).resolve().parent.parent
PAQUETE = "cadquery-ocp"
URL_PYPI = f"https://pypi.org/pypi/{PAQUETE}/json"
# shortcut: una sola página de etiquetas (las V8_x salen primero); si OCCT llega a V10, pasar a paginar o a usar /releases/latest.
URL_OCCT = "https://api.github.com/repos/Open-Cascade-SAS/OCCT/tags?per_page=100"
UA = "OmniCAD chequeo del kernel (+https://github.com/JerryblackVe/OmniCAD)"


def _nums(texto):
    """«8.0.1.1.0» → (8, 0, 1, 1, 0) para comparar; None si no es un número de versión."""
    return tuple(map(int, texto.split("."))) if re.fullmatch(r"\d+(\.\d+)*", texto) else None


def fijada(requisitos=None):
    """La versión de `cadquery-ocp` que fija `clon/requirements.txt`."""
    texto = (RAIZ / "clon" / "requirements.txt").read_text(encoding="utf-8") if requisitos is None else requisitos
    m = re.search(rf"^{re.escape(PAQUETE)}==(\S+)", texto, re.M)
    if not m:
        raise ValueError(f"requirements.txt no fija {PAQUETE}")
    return m.group(1)


def ultima_occt(etiquetas):
    """La etiqueta estable más alta («V8_0_2» → «8.0.2») de la lista de etiquetas de OCCT; sin rc ni beta."""
    versiones = [m.group(1).replace("_", ".") for t in etiquetas if (m := re.fullmatch(r"V(\d+_\d+_\d+)", t.get("name", "")))]
    return max(versiones, key=_nums, default=None)


def analizar(pin, pypi, occt):
    """(¿hay algo nuevo?, la línea del informe). `occt` es None si no se pudo consultar. El paquete de PyPI lleva la
    versión de OCCT en sus tres primeros números (cadquery-ocp 8.0.1.1.0 = OCCT 8.0.1)."""
    base = ".".join(pin.split(".")[:3])
    if _nums(pin) is None or _nums(pypi) is None:
        return True, f"KERNEL ⚠ no entiendo las versiones (fijada {pin}, PyPI {pypi}): mirar a mano."
    if _nums(pypi) > _nums(pin):
        return True, (f"KERNEL ⚠ hay {PAQUETE} {pypi} en PyPI (fijada {pin}): probarla en una rama con la suite y la humo "
                      "antes de cambiar clon/requirements.txt.")
    if occt and _nums(occt) > _nums(base):
        return True, (f"KERNEL ⚠ OpenCascade {occt} ya salió (la fijada usa {base}) y {PAQUETE} todavía no lo trae: "
                      "esperar el paquete.")
    return False, f"KERNEL ok: {PAQUETE} {pin} es la última de PyPI" + (f" y OpenCascade {base} la última." if occt else ".")


def _json(url):
    with urlopen(Request(url, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=20) as r:
        return json.load(r)


def chequear(leer=_json):
    """Consulta PyPI y OCCT con `leer(url)` y devuelve la línea del informe; una consulta que falla se dice, no se esconde."""
    try:
        pin = fijada()
        pypi = leer(URL_PYPI)["info"]["version"]
    except Exception as e:                      # red caída, JSON raro, archivo sin la fila: no se afirma «al día»
        return f"KERNEL ⚠ no se pudo consultar PyPI ({type(e).__name__}: {e}): no sé si hay versión nueva."
    try:
        occt = ultima_occt(leer(URL_OCCT))
    except Exception:                           # GitHub limita sin cuenta: PyPI solo ya dice lo principal
        occt = None
    return analizar(pin, pypi, occt)[1]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(chequear())
