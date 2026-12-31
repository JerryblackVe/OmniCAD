"""Control de una pieza de OmniCAD: PASS/FAIL con números. No guarda ni toca el archivo.

    python control.py pieza.omnicad [control.json]        (Python 3.10 o más nuevo; en Windows, `py control.py …`)

control.json (todo opcional; si no se da, busca <pieza>.control.json al lado de la pieza):
    {"prueba": {"alto": 125, "pared": 5},        parámetros a cambiar, de a uno y acumulados
     "min_pared": 1.2,
     "pared_exceptuada": ["Marca*"],             cuerpos finos a propósito (acepta * y ?)
     "choques_permitidos": [["Esfera", "Marca12"]],
     "medidas": [{"cuerpo": "Marca12", "eje": "z", "parametro": "numero_alto", "tol": 0.5}],
     "angosto_y_ancho": [["Uno", "Dos"]],        Uno tiene que seguir más angosto que Dos (en un "12": el 1 y el 2)
     "cama": [256, 256, 256]}

Salida: una línea por control. Código 1 si hay algún FAIL. Copia en control_resultado.txt.
"""
import fnmatch
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Lo que corre DENTRO de OmniCAD. CFG se antepone como texto.
ADENTRO = r'''
def pedir(nombre, args=None):
    r = llamar(nombre, args or {})
    if not r.get("ok"):
        raise RuntimeError(nombre + ": " + str(r.get("mensaje") or r)[:300])
    return r["result"]

def medir():
    pasos = pedir("get_timeline")["steps"]
    escena = pedir("get_scene_info")
    geo = pedir("check_geometry")["bodies"] if escena["bodies"] else []
    return {
        "pasos": len(pasos),
        "malos": [[p["name"], p.get("status"), p.get("message", "")[:160]] for p in pasos
                  if p.get("status") != "ok" and not p.get("suppressed")],
        "cuerpos": [{"id": b["id"], "nombre": b["name"], "tipo": b["type"], "volumen": b.get("volume"),
                     "caja": b["bounding_box"]} for b in escena["bodies"]],
        "geo": [{k: g.get(k) for k in ("name", "valid", "closed", "solids", "free_edges")} for g in geo],
        "choques": pedir("check_interference")["pairs"] if len(escena["bodies"]) > 1 else [],
        "param": {p["name"]: p.get("value") for p in pedir("get_parameters")["parameters"]},
    }

parametros = pedir("get_parameters")["parameters"]
salida = {"base": medir(), "pruebas": [], "literales": [], "bocetos": [], "stl": {}}
for p in parametros:
    e = str(p.get("expression", "")).split()
    if p.get("source") == "sketch" and e:
        try:
            if float(e[0]) != 0 and len(e) <= 2:
                salida["literales"].append([p["name"], p["expression"], p.get("used_by")])
        except ValueError:
            pass
for s in pedir("get_scene_info")["sketches"]:
    d = pedir("get_sketch", {"sketch": s["id"]})
    texto = any("text" in str(c.get("type", "")).lower() for c in (d.get("curves") or d.get("entities") or []))
    salida["bocetos"].append({"nombre": s["name"], "dof": d.get("dof"), "texto": texto})
salida["impresion"] = pedir("check_printability", {"min_thickness": CFG.get("min_pared", 1.2) - 0.01, "max_issues": 1})["bodies"]
for i, b in enumerate(salida["base"]["cuerpos"]):
    ruta = CFG["tmp"] + "/c%d.stl" % i
    r = llamar("export", {"path": ruta, "bodies": [b["id"]], "include_hidden": True})
    salida["stl"][b["nombre"]] = ruta if r.get("ok") else None
for nombre, valor in CFG.get("prueba", {}).items():
    r = llamar("set_parameter", {"name": nombre, "expression": str(valor)})
    paso = {"parametro": nombre, "valor": valor, "error": None}
    if r.get("ok"):
        paso.update(medir())
    else:
        paso["error"] = str(r.get("mensaje") or r)[:200]
    salida["pruebas"].append(paso)
result = salida
'''


def cli_omnicad():
    """La orden que abre la CLI: OMNICAD_CLI, la del PATH o la de la app instalada en Windows."""
    instaladas = [Path(os.environ[v], *resto, "OmniCAD", "omnicad-cli.exe")
                  for v, resto in (("LOCALAPPDATA", ["Programs"]), ("PROGRAMFILES", [])) if v in os.environ]
    for c in (os.environ.get("OMNICAD_CLI"), shutil.which("omnicad"), shutil.which("omnicad-cli"), *instaladas):
        if c and Path(c).is_file():
            return [str(c), "cli"] if str(c).endswith(".AppImage") else [str(c)]
    sys.exit("FAIL no encuentro la CLI de OmniCAD: poné su ruta (omnicad, omnicad-cli o el .AppImage) en la variable OMNICAD_CLI")


def geometria(medida, cfg, etiqueta, ver):
    """Controles que se repiten en la base y después de cada cambio de parámetro."""
    ver("C1 pasos", not medida["malos"], f"{etiqueta}: {medida['pasos']} pasos, con aviso o error: {medida['malos'] or 0}")
    rotos = [f"{g['name']} (sólidos={g['solids']}, estanco={g['closed']}, válido={g['valid']})"
             for g in medida["geo"] if g["solids"] not in (None, 1) or g["valid"] is False or g["closed"] is False]
    ver("C2 un sólido", not rotos, f"{etiqueta}: {len(medida['geo'])} cuerpos, rotos: {rotos or 0}")
    permitidos = [set(p) for p in cfg.get("choques_permitidos", [])]
    ids = {c["id"]: c["nombre"] for c in medida["cuerpos"]}
    malos = []
    for par in medida["choques"]:
        textos = [v for v in (par.values() if isinstance(par, dict) else par) if isinstance(v, str)]
        nombres = {ids.get(t, t) for t in textos if t in ids or t in ids.values()}
        if not any(nombres == p for p in permitidos):
            malos.append(sorted(nombres) or par)
    ver("C3 choques", not malos, f"{etiqueta}: {len(malos)} choques {malos[:5] if malos else ''}")
    cajas = {c["nombre"]: c["caja"] for c in medida["cuerpos"]}
    for m in cfg.get("medidas", []):
        caja, esperado = cajas.get(m["cuerpo"]), medida["param"].get(m["parametro"])
        if caja is None or esperado is None:
            ver("C4 medidas", False, f"{etiqueta}: no existe el cuerpo «{m['cuerpo']}» o el parámetro «{m['parametro']}»")
            continue
        real = caja["size"]["xyz".index(m["eje"])]
        ver("C4 medidas", abs(real - esperado) <= m.get("tol", 0.5),
            f"{etiqueta}: {m['cuerpo']} eje {m['eje']} = {real:.2f}, {m['parametro']} = {esperado:.2f}")
    for a, b in cfg.get("angosto_y_ancho", []):
        ok = a in cajas and b in cajas and cajas[a]["size"][0] < cajas[b]["size"][0]
        anchos = f"{cajas[a]['size'][0]:.2f} < {cajas[b]['size'][0]:.2f}" if a in cajas and b in cajas else "falta un cuerpo"
        ver("C5 texto al revés", ok, f"{etiqueta}: «{a}» más angosto que «{b}» ({anchos})")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    pieza = Path(sys.argv[1]).resolve()
    if not pieza.exists():
        sys.exit(f"FAIL no existe {pieza}")
    ruta_cfg = Path(sys.argv[2]) if len(sys.argv) > 2 else pieza.with_suffix(".control.json")
    cfg = json.loads(ruta_cfg.read_text(encoding="utf-8")) if ruta_cfg.exists() else {}
    cli = cli_omnicad()
    lineas, fallas = [], []

    def ver(control, ok, detalle):
        lineas.append(f"{'PASS' if ok else 'FAIL'} {control} | {detalle}")
        if not ok:
            fallas.append(control)

    def aviso(texto):
        lineas.append(f"AVISO {texto}")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        copia = Path(tmp) / "pieza.omnicad"
        shutil.copy(pieza, copia)
        cfg_adentro = dict(cfg, tmp=Path(tmp).as_posix())
        guion = Path(tmp) / "adentro.py"
        guion.write_text(f"CFG = {cfg_adentro!r}\n" + ADENTRO, encoding="utf-8")
        r = subprocess.run([*cli, "run", str(guion), "--doc", str(copia), "--json"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
        try:
            datos = json.loads(r.stdout)
            assert datos["ok"]
            d = datos["result"]["result"]
        except (ValueError, AssertionError, KeyError, TypeError):
            sys.exit("FAIL el control no pudo correr:\n" + (r.stdout + r.stderr)[-1500:])

        geometria(d["base"], cfg, "base", ver)

        anterior = d["base"]
        for p in d["pruebas"]:
            etiqueta = f"con {p['parametro']}={p['valor']}"
            if p["error"]:
                ver("C6 paramétrico", False, f"{etiqueta}: {p['error']}")
                continue
            huella = lambda m: [(c["volumen"], c["caja"]["min"], c["caja"]["size"]) for c in m["cuerpos"]]
            ver("C6 paramétrico", huella(p) != huella(anterior), f"{etiqueta}: la pieza cambió")
            geometria(p, cfg, etiqueta, ver)
            anterior = p
        if not cfg.get("prueba"):
            ver("C6 paramétrico", False, "no hay «prueba» en el control.json: no se probó cambiar ninguna medida")

        sueltos = [b["nombre"] for b in d["bocetos"] if b["dof"] not in (None, 0) and not b["texto"]]
        if sueltos:
            aviso(f"bocetos sin restringir del todo: {sueltos}")
        if d["literales"]:
            aviso(f"cotas con número suelto (deberían ser parámetros): {d['literales'][:12]}")

        cama = cfg.get("cama", [256, 256, 256])
        finos_ok = cfg.get("pared_exceptuada", [])
        finos, voladizos = [], []
        for b in d["impresion"]:
            caja = b.get("bounding_box", {}).get("size")
            if b.get("thin_regions") and not any(fnmatch.fnmatchcase(b["name"], p) for p in finos_ok):
                finos.append(f"{b['name']} ({b.get('min_thickness_measured')})")
            if caja and any(s > c for s, c in zip(sorted(caja), sorted(cama), strict=True)):
                ver("C8 cama", False, f"{b['name']}: {caja} no entra en {cama}")
            if b.get("overhang_area", 0) > 50:
                voladizos.append(f"{b['name']} {b['overhang_area']:.0f} mm²")
        ver("C7 pared", not finos, f"{len(d['impresion'])} cuerpos, más finos que el mínimo: {', '.join(finos) or 0}")
        if voladizos:
            aviso(f"voladizos (decilos en el reporte): {', '.join(voladizos)}")

        try:
            import trimesh
            abiertos = [n for n, ruta in d["stl"].items() if not ruta or not trimesh.load(ruta).is_watertight]
            ver("C9 STL estanco", not abiertos, f"{len(d['stl'])} STL, abiertos: {abiertos or 0}")
        except ImportError:
            aviso("STL no revisado: falta trimesh (python -m pip install trimesh, con permiso del usuario)")

        vistas = pieza.parent / "control_vistas"
        vistas.mkdir(exist_ok=True)
        rutas = {v: vistas / f"{pieza.stem}_{v}.png" for v in ("front", "top", "iso", "back")}
        dibujando = []
        for v, png in rutas.items():            # las cuatro a la vez: cada una abre su proceso
            png.unlink(missing_ok=True)
            dibujando.append(subprocess.Popen([*cli, "render", str(copia), str(png), "--view", v],
                                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        for proceso in dibujando:
            try:
                proceso.wait(300)
            except subprocess.TimeoutExpired:
                proceso.kill()
                proceso.wait()
        hechas = [str(png) for png in rutas.values() if png.exists()]
        ver("C10 vistas", len(hechas) == 4, "MIRALAS: " + " ; ".join(hechas))

    lineas.append(f"RESULTADO: {'TODO PASS' if not fallas else f'{len(fallas)} FAIL — la pieza NO está lista'}")
    texto = "\n".join(lineas)
    (pieza.parent / "control_resultado.txt").write_text(texto, encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(texto)
    sys.exit(1 if fallas else 0)


if __name__ == "__main__":
    main()
