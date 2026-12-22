"""Estado de la PC y del servidor, sin modelo: imprime solo lo que pasa un tope y sale con 1; si todo está bien, 1 línea.
Uso, desde la raíz del repo en la PC: clon/.venv/Scripts/python.exe scripts/estado.py [--todo]
El cupo semanal no se puede leer desde un script: lo mira el chat maestro con get_usage al cerrar cada tanda."""
import ctypes
import shutil
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")
REMOTO = r"""cd ~/OmniCAD
echo carga $(cut -d' ' -f2 /proc/loadavg)
echo ram $(awk '/MemAvailable/{printf "%d", $2/1048576}' /proc/meminfo)
echo disco $(df --output=pcent / | tail -1 | tr -dc 0-9)
echo huerfanos $(ps -eo ppid,args | awk '$1==1 && /aislado trabajador/' | wc -l)
echo esperando $(git for-each-ref --no-merged main --format='%(refname:short)' --sort=-committerdate refs/heads/item | wc -l)
echo rama $(git branch --show-current)
echo nocturna $(( ($(date +%s) - $(stat -c %Y ~/coordinador/suite_noche/ultima.txt)) / 3600 ))"""


class Memoria(ctypes.Structure):
    _fields_ = [("largo", ctypes.c_ulong), ("uso", ctypes.c_ulong)] + [
        (n, ctypes.c_ulonglong) for n in ("total", "libre", "tp", "lp", "tv", "lv", "le")]


m = Memoria()
m.largo = ctypes.sizeof(m)
ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
filas = [("PC · memoria libre (GB)", m.libre / 2**30, m.libre < 2 * 2**30, "archivar sesiones quietas")]
for d in "CD":
    libre = shutil.disk_usage(f"{d}:/").free / 2**30
    filas.append((f"PC · disco {d}: libre (GB)", libre, libre < 15, "limpiar worktrees fusionados (pide OK)"))
try:
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "omnicad-oracle", REMOTO],
                       capture_output=True, text=True, timeout=60)
    salida, error = r.stdout, r.stderr.strip()
except subprocess.TimeoutExpired:
    salida, error = "", "ssh no contestó en 60 s"
v = dict(linea.split(maxsplit=1) for linea in salida.splitlines() if " " in linea)
if len(v) < 7:
    filas.append(("Servidor", "sin respuesta completa", True, error[:120]))
else:
    filas += [("Servidor · carga (5 min)", float(v["carga"]), float(v["carga"]) > 12, "no lanzar más tests"),
              ("Servidor · memoria libre (GB)", int(v["ram"]), int(v["ram"]) < 10, "mirar qué proceso creció"),
              ("Servidor · disco usado (%)", int(v["disco"]), int(v["disco"]) > 80, "limpiar /tmp y worktrees (pide OK)"),
              ("Servidor · procesos huérfanos", int(v["huerfanos"]), int(v["huerfanos"]) > 0, "cortar por PID"),
              ("Servidor · ramas sin integrar", int(v["esperando"]), int(v["esperando"]) >= 15, "integrar antes de repartir"),
              ("Servidor · rama del repo", v["rama"], v["rama"] != "main", "ponerlo en main (ORG-1)"),
              ("Servidor · horas desde la nocturna", int(v["nocturna"]), int(v["nocturna"]) > 30, "ver el cron")]
mal = [f for f in filas if f[2]]
for nombre, valor, pasa, que in filas if "--todo" in sys.argv else mal:
    texto = f"{valor:.1f}" if isinstance(valor, float) else valor
    print(f"{'⚠' if pasa else ' '} {nombre}: {texto}" + (f" → {que}" if pasa else ""))
if not mal:
    print("Todo dentro de los topes.")
sys.exit(1 if mal else 0)
