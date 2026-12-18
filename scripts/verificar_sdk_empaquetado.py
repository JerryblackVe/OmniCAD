"""P-268, criterios 1 y 2: el SDK en la app CONGELADA (la que entra al instalador), como en una PC limpia y sin red.

Usa `omnicad-cli.exe` de `instalador/dist/OmniCAD` con datos vacíos (LOCALAPPDATA nuevo), sin Python ni Rust en el PATH
y con un proxy muerto: instala el `.omplugin` de `clon/tests/plugins_prueba/motor_nativo`, comprueba que queda inactivo, que sin
autorización no corre, lo autoriza como lo hace la ventana (`sdk_gestor_nativo.conceder`), corre un EXE que carga su DLL y
lee sus recursos, actualiza, desinstala y revisa que no queden procesos ni temporales.
Uso (desde la raíz del repo): clon/.venv/Scripts/python.exe scripts/verificar_sdk_empaquetado.py [carpeta_congelada]
La carpeta puede ser la congelada o una instalada con el `.exe` de Inno Setup (misma estructura; probado con /CURRENTUSER y otro AppId para no pisar una instalación real).
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PAQUETE = REPO / "clon" / "tests" / "plugins_prueba" / "motor_nativo" / "target" / "motor_nativo.omplugin"
RESULTADOS = []


def paso(nombre, ok, detalle=""):
    RESULTADOS.append(ok)
    print(("OK   " if ok else "FALLA"), nombre, ("— " + str(detalle)[:300]) if detalle else "", flush=True)


def entorno_limpio(datos):
    """PC limpia: sin Python ni Rust en el PATH, datos vacíos y red apuntada a un puerto muerto."""
    sistema = os.environ.get("SystemRoot", r"C:\Windows")
    muerto = "http://127.0.0.1:9"
    return {"SystemRoot": sistema, "PATH": rf"{sistema}\System32;{sistema}", "LOCALAPPDATA": str(datos),
            "APPDATA": str(datos), "USERPROFILE": str(datos), "TEMP": str(datos / "tmp"), "TMP": str(datos / "tmp"),
            "HTTP_PROXY": muerto, "HTTPS_PROXY": muerto, "ALL_PROXY": muerto, "NO_PROXY": "", "PIP_NO_INDEX": "1"}


def correr(cli, env, *args, tiempo=180):
    r = subprocess.run([str(cli), *args], env=env, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=tiempo, cwd=env["TEMP"])
    return r.returncode, r.stdout, r.stderr


def llamar(cli, env, herramienta, **kw):
    codigo, salida, err = correr(cli, env, "call", herramienta, "--json", *[f"{k}={v}" for k, v in kw.items()])
    try:
        return codigo, json.loads(salida)
    except ValueError:
        return codigo, {"ok": False, "raw": (salida + err)[-400:]}


def main():
    congelada = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "instalador" / "dist" / "OmniCAD"
    cli = congelada / "omnicad-cli.exe"
    if not cli.exists() or not PAQUETE.exists():
        sys.exit(f"Falta {cli} o {PAQUETE} (armá la app con PyInstaller y el ejemplo con cargo + empaquetar.py).")
    # P268_DATOS fija la carpeta de datos (no debe existir; el script la crea y la borra): así una regla de firewall puede nombrar el motor.exe.
    fija = os.environ.get("P268_DATOS")
    datos = Path(fija) if fija else Path(tempfile.mkdtemp(prefix="p268_pc_limpia_", dir=REPO.drive + "\\"))
    if fija:
        datos.mkdir()
    (datos / "tmp").mkdir()
    env = entorno_limpio(datos)
    try:
        _verificar(cli, env, datos)
    finally:
        shutil.rmtree(datos, ignore_errors=True)
    print(f"\n{sum(RESULTADOS)}/{len(RESULTADOS)} pasos en verde")
    sys.exit(0 if all(RESULTADOS) else 1)


def _verificar(cli, env, datos):
    c, r = llamar(cli, env, "list_plugins")
    paso("app congelada arranca sin Python ni red y lista plugins", c == 0 and r.get("ok"), r.get("raw", ""))
    # P-570: en datos vacíos, los plugins de fábrica ya están instalados, activos y cargados.
    de_fabrica = [p for p in r.get("result", {}).get("plugins", []) if p.get("factory")]
    paso("plugins de fábrica instalados, activos y cargados desde el primer arranque",
         bool(de_fabrica) and all(p["installed"] == 1 and p["authorized"] and p["loaded"] and not p["error"] for p in de_fabrica),
         [(p["id"], p["loaded"], p["error"]) for p in de_fabrica])
    c, r = llamar(cli, env, "install_native_plugin", path=str(PAQUETE), sha256=hashlib.sha256(PAQUETE.read_bytes()).hexdigest())
    paso("instala el .omplugin e inactivo hasta autorizar", c == 0 and r.get("ok") and r["result"].get("granted") is False, r)
    instalado = datos / "OmniCAD" / "plugins_nativos" / "motor_nativo"
    paso("extraído una vez en la carpeta de datos", instalado.exists(), list(instalado.glob("*"))[:3] if instalado.exists() else "")
    c, o, e = correr(cli, env, "plugin-task", "motor_nativo", "autoprueba")
    paso("sin autorización no corre el motor", c != 0, (o + e)[-200:])
    codigo = "from omnicad import sdk_gestor_nativo as g; g.conceder('motor_nativo'); print(g.concedido('motor_nativo'))"
    c, r = llamar(cli, env, "execute_code", code=codigo)
    paso("autorización local (lo que hace la ventana)", c == 0 and r.get("ok"), r)
    c, o, e = correr(cli, env, "plugin-task", "motor_nativo", "autoprueba")
    paso("EXE carga su DLL y devuelve [2,4,6] (autoprueba)", c == 0, (o + e)[-300:])
    c, o, e = correr(cli, env, "plugin-task", "motor_nativo", "autoprueba", "--read", "report")
    paso("la DLL calculó [2,4,6]", c == 0 and "Punto [2,4,6]" in o, o[-200:])
    pieza = (datos / "pieza.omnicad").as_posix()
    c, r = llamar(cli, env, "execute_code", code=f"llamar('create_box',{{'length':10,'width':20,'height':30,'name':'Caja'}}); print(llamar('save_document',{{'path':'{pieza}'}})['ok'])")
    c, o, e = correr(cli, env, "plugin-task", "motor_nativo", "escalar", "escala=2", "--doc", pieza, "--bodies", "Caja", "--apply", "--name", "Escalado")
    paso("escala una caja real y la aplica como un paso (bbox 20x40x60)", c == 0 and "[[-10.0,-20.0,-15.0],[10.0,20.0,45.0]]" in o.replace(" ", ""), (o + e)[-250:])
    malo = datos / "malo.omplugin"
    datos_zip = bytearray(PAQUETE.read_bytes())
    datos_zip[len(datos_zip) // 2] ^= 0xFF
    malo.write_bytes(bytes(datos_zip))
    c, r = llamar(cli, env, "update_native_plugin", plugin="motor_nativo", path=str(malo), sha256=hashlib.sha256(malo.read_bytes()).hexdigest())
    paso("actualización con paquete manipulado se rechaza", not r.get("ok"), r.get("mensaje"))
    c, o, e = correr(cli, env, "plugin-task", "motor_nativo", "autoprueba")
    paso("tras la actualización fallida sigue instalado y autorizado", c == 0, (o + e)[-150:])
    c, r = llamar(cli, env, "diagnose_native_plugin", plugin="motor_nativo")
    paso("diagnóstico de archivos del plugin", c == 0 and r.get("ok"), r)
    c, r = llamar(cli, env, "uninstall_native_plugin", plugin="motor_nativo")
    paso("desinstala y borra su carpeta", c == 0 and r.get("ok") and not instalado.exists(), r)
    c, o, e = correr(cli, env, "plugin-task", "motor_nativo", "autoprueba")
    paso("desinstalado ya no corre", c != 0, (o + e)[-200:])
    huerfanos = subprocess.run(["tasklist", "/FI", "IMAGENAME eq motor.exe"], capture_output=True, text=True).stdout
    paso("sin procesos motor.exe", "motor.exe" not in huerfanos)
    sobras = [p for p in (datos / "tmp").rglob("*") if p.is_file()]
    paso("sin temporales", not sobras, sobras[:3])


if __name__ == "__main__":
    main()
