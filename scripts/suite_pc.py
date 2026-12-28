#!/usr/bin/env python3
"""Suite completa en la PC (13 GB) gastando poca memoria: sin modelo, de a un lote por vez.

Uso, desde clon/ con el Python del venv:
  ../scripts/suite_pc.py [--lote 20] [--juntos 1]

Un pytest largo acumula memoria (Qt y OCC no la devuelven); acá cada lote de archivos es un proceso nuevo, con
turno.py (900 s como mucho) y pantalla offscreen. Lo que falla se repite solo al final: las que miden tiempo fallan
de mentira con la máquina cargada. Deja evidencias/suite_pc_<fecha>/parteN.txt, avance.txt («lote X de N», con la
hora: 20 minutos sin cambiar es que se trabó) y resumen.txt (solo lo que también falla solo).
"""
import argparse
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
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


def a_repetir(lote, rc, texto):
    """Archivos del lote que hay que repetir solos: los que tienen un rojo, o todos si el lote se cortó o se cayó."""
    if rc in (0, 5):
        return []
    rojos = {m.replace("\\", "/") for m in re.findall(r"^(?:FAILED|ERROR) (tests[\\/]\w+\.py)", texto, re.M)}
    return [a for a in lote if rc != 1 or not rojos or a.replace("\\", "/") in rojos]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lote", type=int, default=20, help="archivos de test por proceso")
    ap.add_argument("--juntos", type=int, default=1, help="lotes a la vez (en la PC, 1; en la VM de Windows, 4)")
    args = ap.parse_args()
    archivos = sorted(p.as_posix() for p in (CLON / "tests").glob("test_*.py"))
    archivos = [str(Path(a).relative_to(CLON.as_posix())) for a in archivos]
    SALIDA.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")

    def avisar(texto):
        linea = f"{datetime.now():%H:%M} · {texto}"
        print(linea, flush=True)
        with open(SALIDA / "avance.txt", "a", encoding="utf-8") as f:
            f.write(linea + "\n")

    def correr(parte, lote, juntos):
        cmd = [sys.executable, "../scripts/turno.py", "--lugares", str(juntos), "--", sys.executable, "-m", "pytest",
               "-q", "-p", "no:cacheprovider", "--tb=short", *lote]
        with open(parte, "w", encoding="utf-8") as f:
            rc = subprocess.run(cmd, cwd=CLON, stdout=f, stderr=subprocess.STDOUT, env=env).returncode
        return rc, parte.read_text(encoding="utf-8", errors="replace")

    lotes, repetir, rojos = armar_lotes(archivos, args.lote), [], []
    (SALIDA / "avance.txt").unlink(missing_ok=True)
    avisar(f"empieza: {len(lotes)} lotes, {args.juntos} a la vez")
    with ThreadPoolExecutor(args.juntos) as ej:
        pedidos = {ej.submit(correr, SALIDA / f"parte{i:02d}.txt", lote, args.juntos): lote
                   for i, lote in enumerate(lotes)}
        for n, hecho in enumerate(as_completed(pedidos), 1):
            repetir += a_repetir(pedidos[hecho], *hecho.result())
            avisar(f"lote {n} de {len(lotes)} · {len(repetir)} archivos para repetir")
    for n, archivo in enumerate(repetir, 1):
        rc, texto = correr(SALIDA / f"solo_{Path(archivo).stem}.txt", [archivo], 1)
        avisar(f"solo {n} de {len(repetir)} · {archivo} rc={rc}")
        if rc not in (0, 5):
            rojos += [l for l in texto.splitlines() if l.startswith(("FAILED ", "ERROR "))] or [
                f"CORTADO {archivo} rc={rc}"]
    (SALIDA / "resumen.txt").write_text("\n".join(rojos) + "\n", encoding="utf-8")
    print(f"{len(rojos)} rojos en {SALIDA / 'resumen.txt'}")


if __name__ == "__main__":
    main()
