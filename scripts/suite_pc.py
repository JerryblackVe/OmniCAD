#!/usr/bin/env python3
"""Suite completa en la PC (13 GB) gastando poca memoria: sin modelo, de a un lote por vez.

Uso, desde clon/ con el Python del venv:
  ../scripts/suite_pc.py [--lote 20] [--juntos 1]

Un pytest largo acumula memoria (Qt y OCC no la devuelven); acá cada lote de archivos es un proceso nuevo, con
turno.py (de a uno) y pantalla offscreen. Deja evidencias/suite_pc_<fecha>/parteN.txt y resumen.txt (solo los rojos).
"""
import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

CLON = Path(__file__).resolve().parent.parent / "clon"
SALIDA = CLON.parent / "evidencias" / f"suite_pc_{date.today():%Y%m%d}"
# Lanzan la app entera como hijo: dentro de un lote el tope de memoria de turno.py (job object, suma a todos los
# procesos) los mata en silencio (B-272). Cada uno corre en su propio pytest.
SOLOS = tuple(Path(__file__).with_name("tests_solos.txt").read_text(encoding="utf-8").splitlines())


def armar_lotes(archivos, n, solos=SOLOS):
    """Lotes de `n` archivos; los de `solos` van cada uno en su propio lote. Cada archivo aparece una sola vez."""
    comunes = [a for a in archivos if Path(a).name not in solos]
    lotes = [comunes[i:i + n] for i in range(0, len(comunes), n)]
    return lotes + [[a] for a in archivos if Path(a).name in solos]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lote", type=int, default=20, help="archivos de test por proceso")
    ap.add_argument("--juntos", type=int, default=1, help="lotes a la vez (en la PC, 1; en la VM de Windows, 4)")
    args = ap.parse_args()
    archivos = sorted(p.as_posix() for p in (CLON / "tests").glob("test_*.py"))
    archivos = [str(Path(a).relative_to(CLON.as_posix())) for a in archivos]
    SALIDA.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    if args.juntos > 1:
        env["OMNICAD_TURNOS"] = str(args.juntos)

    def correr(i, lote):
        parte = SALIDA / f"parte{i:02d}.txt"
        cmd = [sys.executable, "../scripts/turno.py", "--", sys.executable, "-m", "pytest", "-q",
               "-p", "no:cacheprovider", "--tb=short", *lote]
        with open(parte, "w", encoding="utf-8") as f:
            rc = subprocess.run(cmd, cwd=CLON, stdout=f, stderr=subprocess.STDOUT, env=env).returncode
        texto = parte.read_text(encoding="utf-8", errors="replace")
        print(f"{parte.name}: rc={rc}", flush=True)
        return [l for l in texto.splitlines() if l.startswith(("FAILED ", "ERROR "))]

    with ThreadPoolExecutor(args.juntos) as ej:
        rojos = sum(ej.map(correr, *zip(*enumerate(armar_lotes(archivos, args.lote)), strict=True)), [])
    (SALIDA / "resumen.txt").write_text("\n".join(rojos) + "\n", encoding="utf-8")
    print(f"{len(rojos)} rojos en {SALIDA / 'resumen.txt'}")


if __name__ == "__main__":
    main()
