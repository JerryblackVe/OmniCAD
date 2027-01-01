"""Control de una pieza de OmniCAD: PASS/FAIL con números. No guarda ni toca el archivo.

    python control.py pieza.omnicad [control.json]        (Python 3.10 o más nuevo; en Windows, `py control.py …`)

control.json (todo opcional; si no se da, busca <pieza>.control.json al lado de la pieza):
    {"prueba": {"alto": 125, "pared": 5},        parámetros a cambiar, de a uno y acumulados
     "min_pared": 1.2,
     "pared_exceptuada": ["Relieve*"],           cuerpos finos a propósito o maquetas que no se imprimen (acepta * y ?)
     "choques_permitidos": [["Eje", "Rueda"]],
     "medidas": [{"cuerpo": "Tapa", "eje": "z", "parametro": "alto_tapa", "tol": 0.5}],
     "angosto_y_ancho": [["Uno", "Dos"]],        solo texto: la letra Uno sigue más angosta en X que Dos (si no, se dio vuelta)
     "cama": [256, 256, 256],
     "imprimible": false,                        no es para imprimir (máquina, ensamble): se saltean C7, C8, C9 y voladizos
     "referencia": "foto.png",                   imagen pedida por el usuario (ruta relativa a la pieza)
     "vista_referencia": "referencia",           vista guardada en el documento con el ángulo de la foto
     "rasgos": [{"cuerpo": "Base*", "rasgo": "4 agujeros en las aletas",                    obligatorio, C12
                 "medir": {"buscar": "agujero", "medida": 5, "cantidad": 4}},
                {"cuerpo": "Base*", "rasgo": "forma de C", "visto": true}],
                                                 "medir" lo cuenta el control en el documento: "buscar" es "agujero"
                                                 (medida = diámetro), "empalme" (radio, uno por cara redondeada),
                                                 "chaflan" (ancho), "cuerpo" (cuántos cuerpos) o un selector de caras
                                                 ("%CYLINDER": radio; ">Z"). "medida" (número o parámetro) y "tol"
                                                 (0.05) son opcionales; "cantidad" es la exacta. Sin "medir" el rasgo
                                                 queda SIN COMPROBAR: "visto" es solo la palabra del agente
     "proporciones": [{"a": ["Base", "y"], "b": ["*", "z"], "esperado": 0.8, "tol": 0.15}]} C11: lado a / lado b, "*" = todo
     "movimientos": [{"union": "Giro", "rotation": 30, "cuerpo": "Piston", "eje": "z", "recorrido": 10, "tol": 1}]
                                                 C13, uno por unión que se mueve sola (las rígidas y las que arrastra un
                                                 vínculo no): mueve la unión ("rotation" o "slide"), mide cuánto se
                                                 corre el centro del cuerpo y busca choques en esa posición
     "transmisiones": [["Palanca", "Piston"]]     C14, obligatorio si hay vínculos: [empuja, empujada] se tocan

Salida: una línea por control. Código 1 si hay algún FAIL; 2 si no hay FAIL pero quedan rasgos SIN COMPROBAR
(no es PASS). Copia en control_resultado.txt.
El control no lee el pedido del usuario: la lista de rasgos, sus cantidades y los «esperado» los escribe el agente.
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
def centro(nombre, eje):
    for b in pedir("get_scene_info")["bodies"]:
        if b["name"] == nombre:
            caja, i = b["bounding_box"], "xyz".index(eje.lower())
            return caja["min"][i] + caja["size"][i] / 2
    raise RuntimeError("no existe el cuerpo " + nombre)

def huecos():
    t = CFG.get("transmisiones", [])
    return [pedir("measure_distance", {"a": a, "b": b})["distance"] for a, b in (t if isinstance(t, list) else [])]

def estado():
    """Por cuerpo: su caja y la posición de su componente (un giro sobre el propio centro no cambia la caja)."""
    e = {b["name"]: [b["bounding_box"]] for b in pedir("get_scene_info")["bodies"]}
    for c in pedir("get_assembly")["components"]:
        for b in c["bodies"]:
            e.setdefault(b["name"], []).extend([c["translation"], c["rotation_matrix"]])
    return e

def contar(rasgo):
    """Cuántos hay, en los cuerpos del rasgo, de lo que pide su «medir»."""
    import fnmatch
    m = rasgo["medir"]
    que, medida = m["buscar"], m.get("medida")
    cuerpos = [b for b in pedir("get_scene_info")["bodies"] if fnmatch.fnmatchcase(b["name"], str(rasgo.get("cuerpo")))]
    if que == "cuerpo":
        return len(cuerpos)
    if isinstance(medida, str):
        medida = salida["base"]["param"][medida]
    funcion, clave = {"agujero": ("hole", "diameter"), "empalme": ("fillet", "radius"),
                      "chaflan": ("chamfer", "width")}.get(que, (None, "radius"))
    total = 0
    for b in cuerpos:
        if funcion:
            hay = pedir("find_features", {"body": b["id"], "types": [funcion]})["features"]
        else:
            r = llamar("find_faces", {"body": b["id"], "selector": que})
            if not r.get("ok"):
                if r.get("error_kind") == "NO_MATCH":
                    continue
                raise RuntimeError(str(r.get("mensaje") or r)[:200])
            if medida is None:
                total += r["result"]["count"]
                continue
            if r["result"]["truncated"]:
                raise RuntimeError("demasiadas caras: usá un selector más fino")
            hay = r["result"]["faces"]
        total += sum(medida is None or (h.get(clave) is not None and abs(h[clave] - medida) <= m.get("tol", 0.05)) for h in hay)
    return total

salida["medidos"] = []
for rasgo in CFG.get("rasgos", []):
    try:
        salida["medidos"].append({"hay": contar(rasgo)} if "medir" in rasgo else None)
    except Exception as e:
        salida["medidos"].append({"error": str(e)[:200]})

ensamble = pedir("get_assembly")
salida["libres"] = [[j["id"], j["name"]] for j in ensamble.get("joints", [])
                    if j.get("type") != "rigid" and not j.get("driven_by_links")]
salida["vinculos"] = len(ensamble.get("motion_links", []))
try:
    salida["huecos"] = huecos()
except Exception as e:
    salida["huecos"] = str(e)[:200]
salida["movimientos"] = []
for m in CFG.get("movimientos", []):
    paso = {"error": None}
    try:
        mover = {k: m[k] for k in ("rotation", "slide") if k in m}
        if not mover:
            raise RuntimeError("falta «rotation» o «slide»")
        antes, quieto = centro(m["cuerpo"], m["eje"]), estado()
        pedir("drive_joint", dict(mover, joint=m["union"]))
        paso["recorrido"] = centro(m["cuerpo"], m["eje"]) - antes
        paso["movidos"] = [n for n, v in estado().items() if v != quieto.get(n)]
        paso["choques"] = pedir("check_interference")["pairs"]
        paso["huecos"] = huecos()
        pedir("drive_joint", dict({k: 0 for k in mover}, joint=m["union"]))
    except Exception as e:
        paso["error"] = str(e)[:200]
    salida["movimientos"].append(paso)
salida["n_param"] = sum(not p.get("source") for p in parametros)
imprimible = CFG.get("imprimible", True)
salida["impresion"] = pedir("check_printability", {"min_thickness": CFG.get("min_pared", 1.2) - 0.01, "max_issues": 1})["bodies"] if imprimible else []
for i, b in enumerate(salida["base"]["cuerpos"] if imprimible else []):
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


def choques_malos(pares, cfg):
    """Los pares que chocan y no están en «choques_permitidos»."""
    permitidos = [set(p) for p in cfg.get("choques_permitidos", [])]
    nombres = [{par["a"]["name"], par["b"]["name"]} for par in pares]
    return [sorted(n) for n in nombres if n not in permitidos]


def geometria(medida, cfg, etiqueta, ver, pasos_malos):
    """Controles que se repiten en la base y después de cada cambio de parámetro."""
    if pasos_malos is not None:
        ver("C1 pasos", not pasos_malos, f"{etiqueta}: {medida['pasos']} pasos, con aviso o error: {pasos_malos or 0}")
    rotos = [f"{g['name']} (sólidos={g['solids']}, estanco={g['closed']}, válido={g['valid']})"
             for g in medida["geo"] if g["solids"] not in (None, 1) or g["valid"] is False or g["closed"] is False]
    ver("C2 un sólido", not rotos, f"{etiqueta}: {len(medida['geo'])} cuerpos, rotos: {rotos or 0}")
    malos = choques_malos(medida["choques"], cfg)
    ver("C3 choques", not malos, f"{etiqueta}: {len(malos)} choques {malos[:5] if malos else ''}")
    cajas = {c["nombre"]: c["caja"] for c in medida["cuerpos"]}
    for m in cfg.get("medidas", []):
        caja, esperado = cajas.get(m["cuerpo"]), medida["param"].get(m["parametro"])
        if caja is None or esperado is None:
            ver("C4 medidas", False, f"{etiqueta}: no existe el cuerpo «{m['cuerpo']}» o el parámetro «{m['parametro']}»")
            continue
        real = caja["size"]["xyz".index(m["eje"].lower())]
        ver("C4 medidas", abs(real - esperado) <= m.get("tol", 0.5),
            f"{etiqueta}: {m['cuerpo']} eje {m['eje']} = {real:.2f}, {m['parametro']} = {esperado:.2f}")
    for a, b in cfg.get("angosto_y_ancho", []):
        ok = a in cajas and b in cajas and cajas[a]["size"][0] < cajas[b]["size"][0]
        anchos = f"{cajas[a]['size'][0]:.2f} < {cajas[b]['size'][0]:.2f}" if a in cajas and b in cajas else "falta un cuerpo"
        ver("C5 angosto y ancho", ok, f"{etiqueta}: «{a}» más angosto que «{b}» ({anchos})")


def parecido(medida, cfg, carpeta, ver, aviso):
    """C11 proporciones y C12 rasgos: que la pieza se parezca a lo pedido, no solo que sea un sólido válido.

    Devuelve los rasgos que nadie midió (SIN COMPROBAR)."""
    cajas = {c["nombre"]: c["caja"] for c in medida["cuerpos"]}
    if cajas:
        cajas["*"] = {"size": [max(c["min"][i] + c["size"][i] for c in list(cajas.values()))
                               - min(c["min"][i] for c in list(cajas.values())) for i in range(3)]}
    vistas_prop = set()
    for p in cfg.get("proporciones", []):
        (a, ea), (b, eb), esperado = p["a"], p["b"], p["esperado"]
        ea, eb = ea.lower(), eb.lower()
        clave = frozenset([(a, ea), (b, eb)])
        if len(clave) < 2 or clave in vistas_prop:
            ver("C11 proporción", False, f"{a}.{ea} / {b}.{eb}: repetida o compara un lado consigo mismo")
            continue
        vistas_prop.add(clave)
        if a not in cajas or b not in cajas or not cajas[b]["size"]["xyz".index(eb)]:
            ver("C11 proporción", False, f"no existe el cuerpo «{a}» o «{b}»")
            continue
        real = cajas[a]["size"]["xyz".index(ea)] / cajas[b]["size"]["xyz".index(eb)]
        ver("C11 proporción", abs(real - esperado) <= p.get("tol", 0.15) * esperado,
            f"{a}.{ea} / {b}.{eb} = {real:.2f}, en la referencia {esperado:.2f} (leído por el agente)")
    fotos = [f.name for f in carpeta.iterdir() if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
    if fotos and "referencia" not in cfg:
        ver("C11 referencia", False, f"hay imágenes junto a la pieza {fotos}: poné «referencia» (la foto, o null si no hubo)")
    elif fotos and not cfg["referencia"]:
        aviso(f"C11 sin referencia, según el agente, con imágenes junto a la pieza: {fotos}")
    if cfg.get("referencia"):
        ver("C11 referencia", (carpeta / cfg["referencia"]).is_file(), f"existe «{cfg['referencia']}»")
        ver("C11 referencia", len(cfg.get("proporciones", [])) >= 3, "hay al menos 3 proporciones leídas de la imagen")
        ver("C11 referencia", bool(cfg.get("vista_referencia")), "hay «vista_referencia» con el ángulo de la imagen")
    rasgos = cfg.get("rasgos", [])
    faltan = [f"{r.get('cuerpo')}: {r.get('rasgo')}" for r in rasgos if "medir" not in r and r.get("visto") is not True]
    sin_medir = [f"{r.get('cuerpo')}: {r.get('rasgo')}" for r in rasgos if "medir" not in r]
    volumen = {c["nombre"]: c["volumen"] or 0 for c in medida["cuerpos"]}
    cubiertos = set()
    for r in rasgos:          # un patrón vale para varios cuerpos solo si son copias (mismo volumen)
        grupo = [n for n in volumen if fnmatch.fnmatchcase(n, str(r.get("cuerpo")))]
        if grupo and max(volumen[n] for n in grupo) - min(volumen[n] for n in grupo) <= 0.01 * max(volumen[n] for n in grupo):
            cubiertos.update(grupo)
    mudos = [n for n in volumen if n not in cubiertos]
    ver("C12 rasgos", bool(rasgos) and not faltan and not mudos,
        f"{len(rasgos)} rasgos ({len(rasgos) - len(sin_medir)} con «medir»); sin ver: {faltan or 0}; "
        f"cuerpos sin ningún rasgo: {mudos or 0}")
    usadas = set()
    for r, hecho in zip(rasgos, medida.get("medidos", []), strict=False):
        if hecho is None:
            continue
        m, nombre = r["medir"], f"{r.get('cuerpo')}: {r.get('rasgo')}"
        clave = (tuple(n for n in volumen if fnmatch.fnmatchcase(n, str(r.get("cuerpo")))), json.dumps(m, sort_keys=True))
        pedidos = m.get("cantidad")
        if "error" in hecho:
            ok, detalle = False, f"no se pudo medir: {hecho['error']}"
        elif type(pedidos) is not int or pedidos < 1:
            ok, detalle = False, "falta «cantidad» (un entero, 1 o más)"
        elif clave in usadas:
            ok, detalle = False, "la misma medición que otro rasgo: no prueba dos cosas"
        else:
            cosa = " ".join(str(x) for x in (m["buscar"], m.get("medida")) if x is not None)
            ok, detalle = hecho["hay"] == pedidos, f"{cosa}: hay {hecho['hay']}, pedidos {pedidos}"
        usadas.add(clave)
        ver("C12 rasgo medido", ok, f"{nombre} | {detalle}")
    return sin_medir


def lado_a_lado(referencia, render, salida):
    """La foto pedida y el render en una sola imagen, para compararlas (necesita Pillow; si no está, no pasa nada)."""
    try:
        from PIL import Image
    except ImportError:
        return False
    fotos = [Image.open(r).convert("RGB") for r in (referencia, render)]
    fotos = [f.resize((round(f.width * 900 / f.height), 900)) for f in fotos]
    junto = Image.new("RGB", (sum(f.width for f in fotos) + 10, 900), "black")
    junto.paste(fotos[0], (0, 0))
    junto.paste(fotos[1], (fotos[0].width + 10, 0))
    junto.save(salida)
    return True


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    pieza = Path(sys.argv[1]).resolve()
    if not pieza.exists():
        sys.exit(f"FAIL no existe {pieza}")
    ruta_cfg = Path(sys.argv[2]) if len(sys.argv) > 2 else pieza.with_suffix(".control.json")
    (pieza.parent / "control_resultado.txt").unlink(missing_ok=True)     # que no quede un PASS viejo
    (pieza.parent / "control_vistas" / "comparacion.png").unlink(missing_ok=True)
    cfg = json.loads(ruta_cfg.read_text(encoding="utf-8-sig")) if ruta_cfg.exists() else {}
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

        movs, mueve_ok = cfg.get("movimientos", []), True
        probadas = {str(m.get("union")).lower() for m in movs}
        sin_probar = [nombre for ident, nombre in d["libres"] if not {ident.lower(), nombre.lower()} & probadas]
        if sin_probar:
            ver("C13 movimiento", False, f"uniones que se mueven y no están en «movimientos»: {sin_probar}")
        for m, r in zip(movs, d["movimientos"], strict=True):
            nombre = f"{m.get('union')} {'rotation' if 'rotation' in m else 'slide'}={m.get('rotation', m.get('slide'))}"
            if r["error"]:
                ok, detalle = False, r["error"]
            elif m["cuerpo"] not in r["movidos"]:
                ok, detalle = False, f"{m['cuerpo']} no se movió (¿valor 0, lo recortó un límite, o la unión no lleva ese cuerpo?)"
            else:
                malos = choques_malos(r["choques"], cfg)
                ok = abs(r["recorrido"] - m["recorrido"]) <= m.get("tol", 1) and not malos
                detalle = (f"{m['cuerpo']} se corrió {r['recorrido']:.2f} en {m['eje']}, esperado {m['recorrido']}; "
                           f"choques: {malos[:5] or 0}")
            mueve_ok = mueve_ok and ok
            ver("C13 movimiento", ok, f"{nombre}: {detalle}")

        trans = cfg.get("transmisiones", [])
        if isinstance(trans, str) and trans.strip():
            aviso(f"C14 vínculos sin contacto, según el agente: {trans.strip()}")
            trans = []
        elif d["vinculos"] and not trans:
            ver("C14 transmisión", False, f"hay {d['vinculos']} vínculos y no hay «transmisiones»: un vínculo mueve "
                "aunque nada se toque; declará [empuja, empujada]")
        if isinstance(d["huecos"], str):
            ver("C14 transmisión", False, d["huecos"])
        else:
            if trans and len(trans) < d["vinculos"]:
                aviso(f"C14 hay {d['vinculos']} vínculos y {len(trans)} «transmisiones»: los demás no se probaron")
            movidos = {n.lower() for r in d["movimientos"] for n in r.get("movidos", [])}
            for i, (a, b) in enumerate(trans):
                if a == b or not {a.lower(), b.lower()} & movidos:       # dos cuerpos quietos que se tocan no prueban un vínculo
                    ver("C14 transmisión", False, f"{a} → {b}: son el mismo cuerpo o ninguno se mueve en «movimientos»")
                    continue
                # en reposo y en cada extremo probado
                h = [d["huecos"][i]] + [r["huecos"][i] for r in d["movimientos"] if "huecos" in r]
                ver("C14 transmisión", max(h) <= 0.5,
                    f"{a} → {b}: hueco en reposo y en cada movimiento {[round(x, 2) for x in h]} mm (máximo 0.5)")

        pasos_malos = d["base"]["malos"]
        if movs and mueve_ok:          # unión que se probó moviéndola: ese aviso no frena
            otra = [p for p in pasos_malos if "puede haber tomado otra arista" in p[2]]
            pasos_malos = [p for p in pasos_malos if p not in otra]
            if otra:
                aviso(f"uniones con aviso de otra arista, pero se mueven bien: {[p[0] for p in otra]}")
        geometria(d["base"], cfg, "base", ver, pasos_malos)
        tolerados = [sorted(n) for n in ({par["a"]["name"], par["b"]["name"]} for par in d["base"]["choques"])
                     if n in map(set, cfg.get("choques_permitidos", []))]
        if tolerados:
            aviso(f"choques permitidos por el agente (decilos en el reporte): {tolerados}")

        anterior = d["base"]
        for p in d["pruebas"]:
            etiqueta = f"con {p['parametro']}={p['valor']}"
            if p["error"]:
                ver("C6 paramétrico", False, f"{etiqueta}: {p['error']}")
                continue
            huella = lambda m: [(c["volumen"], c["caja"]["min"], c["caja"]["size"]) for c in m["cuerpos"]]
            igual = p["param"].get(p["parametro"]) == anterior["param"].get(p["parametro"])
            ver("C6 paramétrico", huella(p) != huella(anterior),
                f"{etiqueta}: " + ("es el valor que ya tenía: poné uno distinto" if igual else "la pieza cambió"))
            geometria(p, cfg, etiqueta, ver, p["malos"] if p["malos"] != d["base"]["malos"] else None)
            anterior = p
        if not cfg.get("prueba"):
            ver("C6 paramétrico", False, "no hay «prueba» en el control.json: no se probó cambiar ninguna medida")

        sueltos = [b["nombre"] for b in d["bocetos"] if b["dof"] not in (None, 0) and not b["texto"]]
        if sueltos:
            aviso(f"bocetos sin restringir del todo: {sueltos}")
        flojas = [e for k in ("medidas", "proporciones", "movimientos") for e in cfg.get(k, [])
                  if e.get("tol", 0) > (0.15 if k == "proporciones" else 1)]
        flojas += [r["medir"] for r in cfg.get("rasgos", []) if r.get("medir", {}).get("tol", 0) > 0.1]
        if flojas:
            aviso(f"tolerancias agrandadas por el agente (decilas en el reporte): {flojas[:5]}")
        if d["literales"]:
            aviso(f"cotas con número suelto (deberían ser parámetros): {d['literales'][:12]}")

        sin_comprobar = parecido(dict(d["base"], medidos=d["medidos"]), cfg, pieza.parent, ver, aviso)
        lineas.extend(f"SIN COMPROBAR {r} (nadie lo midió)" for r in sin_comprobar)
        if cfg.get("prueba") and len(cfg["prueba"]) < d["n_param"]:
            aviso(f"«prueba» cambia {len(cfg['prueba'])} de {d['n_param']} parámetros: los demás no están probados")

        cama = cfg.get("cama", [256, 256, 256])
        finos_ok = cfg.get("pared_exceptuada", [])
        finos, exceptuados, voladizos = [], [], []
        for b in d["impresion"]:
            caja = b.get("bounding_box", {}).get("size")
            if b.get("thin_regions"):
                exceptuado = any(fnmatch.fnmatchcase(b["name"], p) for p in finos_ok)
                (exceptuados if exceptuado else finos).append(f"{b['name']} ({b.get('min_thickness_measured')})")
            if caja and any(s > c for s, c in zip(sorted(caja), sorted(cama), strict=True)):
                ver("C8 cama", False, f"{b['name']}: {caja} no entra en {cama}")
            if b.get("overhang_area", 0) > 50:
                voladizos.append(f"{b['name']} {b['overhang_area']:.0f} mm²")
        imprimible = cfg.get("imprimible", True)
        if imprimible:
            ver("C7 pared", not finos, f"{len(d['impresion'])} cuerpos, más finos que el mínimo: {', '.join(finos) or 0}")
        else:
            aviso("C7, C8, C9 y voladizos NO APLICAN: declarado «imprimible»: false")
        if exceptuados:
            aviso(f"pared fina exceptuada por el agente (decilo en el reporte): {', '.join(exceptuados)}")
        if voladizos:
            aviso(f"voladizos (decilos en el reporte): {', '.join(voladizos)}")

        try:
            if not imprimible:
                raise StopIteration
            import trimesh
            abiertos = [n for n, ruta in d["stl"].items() if not ruta or not trimesh.load(ruta).is_watertight]
            ver("C9 STL estanco", not abiertos, f"{len(d['stl'])} STL, abiertos: {abiertos or 0}")
        except ImportError:
            aviso("STL no revisado: falta trimesh (python -m pip install trimesh, con permiso del usuario)")
        except StopIteration:
            pass

        vistas = pieza.parent / "control_vistas"
        vistas.mkdir(exist_ok=True)
        pedida = cfg.get("vista_referencia")
        rutas = {v: vistas / f"{pieza.stem}_{v}.png" for v in ("front", "top", "iso", "back", pedida) if v}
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
        faltan = [v for v, png in rutas.items() if not png.exists()]
        ver("C10 vistas", not faltan, (f"NO SALIERON: {faltan} (¿guardaste la vista?). " if faltan else "") + "MIRALAS: " + " ; ".join(hechas))
        foto = pieza.parent / str(cfg.get("referencia", ""))
        if pedida and foto.is_file() and rutas[pedida].exists() and lado_a_lado(foto, rutas[pedida], vistas / "comparacion.png"):
            lineas.append(f"COMPARAR (izquierda lo pedido, derecha lo tuyo): {vistas / 'comparacion.png'}")

    avisos = sum(linea.startswith("AVISO") for linea in lineas)
    if fallas:
        resultado = f"{len(fallas)} FAIL — la pieza NO está lista"
    elif sin_comprobar:
        resultado = f"INCOMPLETO — {len(sin_comprobar)} rasgos SIN COMPROBAR, no es PASS"
    else:
        resultado = "TODO PASS"
    lineas.append(f"RESULTADO: {resultado} ({avisos} avisos)")
    texto = "\n".join(lineas)
    (pieza.parent / "control_resultado.txt").write_text(texto, encoding="utf-8")
    print(texto)
    sys.exit(1 if fallas else 2 if sin_comprobar else 0)


if __name__ == "__main__":
    for salida_texto in (sys.stdout, sys.stderr):       # en Windows no escriben UTF-8 solos
        salida_texto.reconfigure(encoding="utf-8", errors="replace")
    try:
        main()
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OSError, subprocess.TimeoutExpired) as e:
        texto = f"FAIL el control no terminó (¿control.json mal escrito? TimeoutExpired = tardó más de 15 min: decilo en el reporte): {type(e).__name__}: {str(e)[:300]}"
        (Path(sys.argv[1]).resolve().parent / "control_resultado.txt").write_text(texto, encoding="utf-8")
        sys.exit(texto)
