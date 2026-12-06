"""Abrir y cerrar una tarea de OpenCode en la VPS sin mezclar trabajos (P-267).

Desde la PC, en la raíz del repo:
    clon/.venv/Scripts/python.exe scripts/vps.py abrir <ID>    copia limpia de main y OpenCode adentro
    clon/.venv/Scripts/python.exe scripts/vps.py cerrar <ID>   trae parche e informes a evidencias/vps/
    clon/.venv/Scripts/python.exe scripts/vps.py estado        qué tareas hay en la VPS

`abrir <ID>` de una tarea sin cerrar sigue en la misma carpeta (no la actualiza: no se pisa trabajo). Con otra
tarea abierta se niega (`--ademas` para abrir una segunda a propósito). `-- <args>` pasa a opencode (p. ej.
`-- -s <sesión>`). La dirección sale de `git config omnicad.vps` (usuario@host), que no se publica; si no está,
del alias de SSH `omnicad-vps`. Este mismo archivo se manda por SSH y corre allá: solo biblioteca estándar.
Regla: docs/coordinacion.md, «VPS».
"""

import datetime
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

REF = "refs/remotes/pc/main"
MARCA = "vps-tarea.json"  # solo las carpetas con esta marca cuentan como tareas
PAQUETE = "omnicad-main.bundle"
# Lo que git no versiona y una carpeta nueva necesita: se enlaza desde ~/OmniCAD.
# shortcut: `_rs*.so` es el ya compilado en la VPS; si cambia el código Rust hay que recompilarlo a mano.
ENLACES = ("clon/.venv", "clon/omnicad/_rs*.so", "docs/fusion_docs", "analisis", "analisis auto", "privado")


class Fallo(Exception):
    pass


def correr(orden, **kw):
    r = subprocess.run(orden, capture_output=True, **kw)
    if r.returncode:
        raise Fallo(r.stderr.decode("utf-8", "replace").strip() or f"falló: {orden[0]}")
    return r.stdout


def git(carpeta, *args, env=None):
    return correr(["git", "-C", str(carpeta), *args], env=env).decode("utf-8", "replace").strip()


def validar(tarea):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", tarea):
        raise Fallo(f"ID no válido: {tarea!r} (letras, números y guiones; p. ej. P-231)")
    return tarea


# --- lado VPS ---------------------------------------------------------------------------------------------------

def tareas(repo):
    """(marca, datos) de cada carpeta que abrió este script y sigue en el disco."""
    comun = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    for marca in comun.glob(f"worktrees/*/{MARCA}"):
        datos = json.loads(marca.read_text(encoding="utf-8"))
        if Path(datos["carpeta"]).is_dir():
            yield marca, datos


def enlazar(repo, carpeta):
    # Las reglas de .gitignore terminadas en «/» no tapan un enlace: se excluyen acá para que no entren al parche.
    excluir = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")) / "info" / "exclude"
    lineas = excluir.read_text(encoding="utf-8").splitlines() if excluir.exists() else []
    nuevas = [x for x in (".worktrees/", "/docs/fusion_docs", "/analisis", "/analisis auto", "/privado")
              if x not in lineas]
    if nuevas:
        excluir.parent.mkdir(exist_ok=True)
        excluir.write_text("\n".join(lineas + nuevas) + "\n", encoding="utf-8")
    for patron in ENLACES:
        for origen in repo.glob(patron):
            destino = carpeta / origen.relative_to(repo)
            if not destino.exists():
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.symlink_to(origen)


def comprobar(carpeta):
    """El venv tiene OmniCAD instalado apuntando a ~/OmniCAD: confirma que acá se importa ESTA copia."""
    python = carpeta / "clon" / ".venv" / "bin" / "python"
    if not python.exists():
        return ["sin venv: no se comprobó qué código importa Python"]
    env = {**os.environ, "PYTHONPATH": str(carpeta / "clon")}
    ruta = correr([str(python), "-c", "import omnicad; print(omnicad.__file__)"], env=env, cwd="/").decode().strip()
    if not Path(ruta).resolve().is_relative_to(carpeta.resolve()):
        raise Fallo(f"Python importa OmniCAD desde {ruta}, no desde {carpeta}")
    rust = subprocess.run([str(python), "-c", "import omnicad._rs"], env=env, cwd="/", capture_output=True)
    return ["falta el módulo Rust (omnicad._rs): las medidas de velocidad no valen"] if rust.returncode else []


def abrir_vps(repo, paquete, tarea, ademas=False):
    git(repo, "fetch", "-q", str(paquete), f"+main:{REF}")
    abiertas = [d for _, d in tareas(repo) if d["estado"] == "abierta"]
    propia = next((d for d in abiertas if d["id"] == tarea), None)
    if propia:
        atraso = int(git(repo, "rev-list", "--count", f"{propia['base']}..{REF}"))
        return {**propia, "seguida": True, "atraso": atraso, "avisos": comprobar(Path(propia["carpeta"]))}
    if abiertas and not ademas:
        otras = ", ".join(d["id"] for d in abiertas)
        raise Fallo(f"Hay otra tarea sin cerrar en la VPS: {otras}. Cerrala primero (vps.py cerrar <ID>) "
                    "o, si querés dos a la vez a propósito, agregá --ademas.")
    base = git(repo, "rev-parse", REF)
    carpeta, n = repo / ".worktrees" / tarea, 1
    while carpeta.exists():
        n += 1
        carpeta = repo / ".worktrees" / f"{tarea}-{n}"
    git(repo, "worktree", "add", "-q", "--detach", str(carpeta), base)
    enlazar(repo, carpeta)
    avisos = comprobar(carpeta)
    datos = {"id": tarea, "base": base, "carpeta": str(carpeta), "estado": "abierta",
             "abierta_el": datetime.datetime.now().isoformat()}
    marca = Path(git(carpeta, "rev-parse", "--path-format=absolute", "--git-dir")) / MARCA
    marca.write_text(json.dumps(datos), encoding="utf-8")
    return {**datos, "seguida": False, "atraso": 0, "avisos": avisos}


def buscar(repo, tarea):
    mias = [(m, d) for m, d in tareas(repo) if d["id"] == tarea]
    if not mias:
        raise Fallo(f"No hay ninguna tarea {tarea} abierta con vps.py")
    return max(mias, key=lambda x: (x[1]["estado"] == "abierta", x[1]["abierta_el"]))


def empaquetar(repo, tarea):
    """tar.gz con el parche contra la base (archivos nuevos incluidos), los datos y evidencias/."""
    datos = buscar(repo, tarea)[1]
    carpeta = Path(datos["carpeta"])
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "indice")}  # no toca el índice de la tarea
        git(carpeta, "read-tree", datos["base"], env=env)
        git(carpeta, "add", "-A", env=env)
        parche = correr(["git", "-C", str(carpeta), "diff", "--cached", "--binary", datos["base"]], env=env)
    salida = io.BytesIO()
    with tarfile.open(fileobj=salida, mode="w:gz", dereference=True) as tar:
        for nombre, contenido in ((f"{tarea}.patch", parche), ("tarea.json", json.dumps(datos).encode())):
            info = tarfile.TarInfo(nombre)
            info.size = len(contenido)
            tar.addfile(info, io.BytesIO(contenido))
        if (carpeta / "evidencias").is_dir():
            tar.add(carpeta / "evidencias", arcname="evidencias")
    return salida.getvalue()


def marcar_cerrada(repo, tarea):
    marca, datos = buscar(repo, tarea)
    marca.write_text(json.dumps({**datos, "estado": "cerrada"}), encoding="utf-8")


def en_la_vps(orden, *args):
    repo = Path.home() / "OmniCAD"
    if orden == "abrir":
        paquete = Path.home() / PAQUETE
        datos = abrir_vps(repo, paquete, validar(args[0]), ademas="--ademas" in args)
        paquete.unlink()
        print(json.dumps(datos))
    elif orden == "empaquetar":
        sys.stdout.buffer.write(empaquetar(repo, validar(args[0])))
    elif orden == "marcar":
        marcar_cerrada(repo, validar(args[0]))
    else:
        print(json.dumps([d for _, d in tareas(repo)]))


# --- lado PC ----------------------------------------------------------------------------------------------------

def principal():
    """Raíz del repo principal, aunque se llame desde un worktree."""
    aca = Path(__file__).resolve().parent
    return Path(git(aca, "rev-parse", "--path-format=absolute", "--git-common-dir")).parent


def host():
    r = subprocess.run(["git", "-C", str(principal()), "config", "omnicad.vps"], capture_output=True, text=True)
    return r.stdout.strip() or "omnicad-vps"


def pedir(*orden):
    """Corre este archivo en la VPS y devuelve su salida."""
    return correr(["ssh", "-o", "BatchMode=yes", host(), "python3", "-", "_vps", *orden],
                  input=Path(__file__).read_bytes())


def abrir(tarea, ademas, args_opencode, con_opencode=True):
    raiz = principal()
    if git(raiz, "status", "--porcelain", "--untracked-files=no"):
        print("⚠ Hay cambios sin commit en la PC: a la VPS solo va lo que está en main.")
    with tempfile.TemporaryDirectory() as tmp:
        paquete = Path(tmp) / PAQUETE
        # shortcut: manda main entero cada vez (~35 MB); si molesta, mandar solo lo que falta.
        git(raiz, "bundle", "create", str(paquete), "main")
        correr(["scp", "-q", "-o", "BatchMode=yes", str(paquete), f"{host()}:{PAQUETE}"])
    datos = json.loads(pedir("abrir", tarea, *(["--ademas"] if ademas else [])))
    for aviso in datos["avisos"]:
        print(f"⚠ {aviso}")
    if datos["seguida"]:
        print(f"Sigo la tarea {tarea} (main avanzó {datos['atraso']} commits desde que se abrió).")
    else:
        print(f"Copia limpia para {tarea}, de main {datos['base'][:8]}.")
    print(f"Carpeta: {datos['carpeta']}")
    if not con_opencode:
        return 0
    carpeta = shlex.quote(datos["carpeta"])
    orden = f"cd {carpeta} && PYTHONPATH={carpeta}/clon ~/.opencode/bin/opencode {shlex.join(args_opencode)}"
    # -lic: un `ssh host orden` a secas arranca sin cargo ni pip en el PATH (no lee .profile ni .bashrc entero).
    return subprocess.call(["ssh", "-t", host(), f"bash -lic {shlex.quote(orden)}"])


def cerrar(tarea):
    paquete = pedir("empaquetar", tarea)
    destino = principal() / "evidencias" / "vps" / f"{tarea}_{datetime.datetime.now():%Y-%m-%d_%H%M%S}"
    destino.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(paquete), mode="r:gz") as tar:
        tar.extractall(destino, filter="data")
    pedir("marcar", tarea)  # recién cuando ya está en la PC
    parche = destino / f"{tarea}.patch"
    archivos = parche.read_bytes().count(b"\ndiff --git ") + parche.read_bytes().startswith(b"diff --git ")
    print(f"Tarea {tarea} cerrada: {archivos} archivos cambiados.\nTraído a: {destino}")
    return 0


def main(argv):
    if argv[:1] == ["_vps"]:
        en_la_vps(*argv[1:])
        return 0
    corte = argv.index("--") if "--" in argv else len(argv)
    args, extra = argv[:corte], argv[corte + 1:]
    banderas = {a for a in args if a.startswith("--")}
    args = [a for a in args if a not in banderas]
    if banderas - {"--ademas", "--sin-opencode"}:
        raise Fallo(f"Opción desconocida: {', '.join(banderas - {'--ademas', '--sin-opencode'})}")
    if args == ["estado"]:
        for d in json.loads(pedir("estado")):
            print(f"{d['id']}: {d['estado']} · {d['carpeta']} · base {d['base'][:8]}")
        return 0
    if len(args) != 2 or args[0] not in ("abrir", "cerrar"):
        print(__doc__)
        return 2
    tarea = validar(args[1])
    if args[0] == "cerrar":
        return cerrar(tarea)
    return abrir(tarea, "--ademas" in banderas, extra, con_opencode="--sin-opencode" not in banderas)


if __name__ == "__main__":
    for salida in (sys.stdout, sys.stderr):  # redirigida en Windows es cp1252 y «⚠» la rompe
        salida.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(main(sys.argv[1:]))
    except Fallo as e:
        sys.exit(str(e))
