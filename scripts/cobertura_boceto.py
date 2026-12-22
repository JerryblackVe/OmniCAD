# -*- coding: utf-8 -*-
"""Tabla de cobertura de los comandos de la cinta del boceto (plan_boceto_perfecto.md). Uso, desde clon/:
.venv/bin/python ../scripts/cobertura_boceto.py salida.md. Un comando «tiene test» si una prueba (test_*, con los
helpers y datos de su archivo) nombra su clave Y compara un resultado; nombrarlo no alcanza (H122).
shortcut: es un chequeo del texto, no prueba que lo comparado sea de ese comando; para eso hay que leer la prueba."""
import ast
import glob
import os
import re
import subprocess
import sys

_COMPARA = (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn)
_CHEQUEOS = ("isclose", "allclose", "array_equal", "issubset", "issuperset", "raises")


def _mide(nodo):
    """True si el nodo compara un resultado: un assert con comparación (no `assert r["ok"]` ni `is not None`), un
    `pytest.raises` o un `assert_…` de numpy."""
    for n in ast.walk(nodo):
        if isinstance(n, ast.Call):
            nombre = getattr(n.func, "attr", getattr(n.func, "id", ""))
            if nombre == "raises" or nombre.startswith("assert_"):
                return True
        if isinstance(n, ast.Assert):
            for m in ast.walk(n.test):
                if isinstance(m, ast.Compare) and any(isinstance(o, _COMPARA) for o in m.ops):
                    return True
                if isinstance(m, ast.Call) and getattr(m.func, "attr", getattr(m.func, "id", "")) in _CHEQUEOS:
                    return True
    return False


def pruebas_que_miden(codigo):
    """El texto de cada prueba de `codigo` que compara un resultado, con lo de su archivo que usa (helpers y datos)."""
    arbol = ast.parse(codigo)
    lineas = codigo.splitlines()

    def texto(nodo):
        desde = min([nodo.lineno] + [d.lineno for d in getattr(nodo, "decorator_list", [])])
        return "\n".join(lineas[desde - 1:nodo.end_lineno])
    propios, pruebas = {}, []
    for nodo in arbol.body:
        for n in (nodo.body if isinstance(nodo, ast.ClassDef) else [nodo]):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                (pruebas.append(n) if n.name.startswith("test") else propios.__setitem__(n.name, n))
            elif isinstance(n, ast.Assign):
                propios.update({t.id: n for t in n.targets if isinstance(t, ast.Name)})
    salida = []
    for prueba in pruebas:
        usados, pila = [prueba], [prueba]
        while pila:
            for n in ast.walk(pila.pop()):
                nombre = n.id if isinstance(n, ast.Name) else n.arg if isinstance(n, ast.arg) else None
                if nombre in propios and propios[nombre] not in usados:
                    usados.append(propios[nombre])
                    pila.append(propios[nombre])
        if any(map(_mide, usados)):
            salida.append("\n".join(map(texto, usados)))
    return salida


def main(destino):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, ".")
    from omnicad.ui import cinta

    def planos(items, ruta):
        for it in items:
            if it == "-" or not isinstance(it, tuple):
                continue
            if it[0] == "item" and it[2]:
                yield ruta, it[1], it[2]
            elif it[0] == "sub":
                yield from planos(it[2], ruta + " › " + it[1])
    claves = {}
    for grupo in cinta.BOCETO:
        nombre, _iconos, items = grupo[0], grupo[1], grupo[2]
        for g, txt, k in planos(items, nombre):
            claves.setdefault(k, (g, txt))

    def patron(k):
        base = k[3:] if k.startswith("sk_") else k
        return re.compile(r"""(?:(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])|["']%s["'])""" % (re.escape(k), re.escape(base)))
    pats = {k: patron(k) for k in claves}

    def nombradas(texto):
        return {k for k, p in pats.items() if p.search(texto)}

    def por_archivo(patrones_glob, textos):
        return {f: nombradas("\n".join(textos(open(f, encoding="utf-8", errors="ignore").read())))
                for f in glob.glob(patrones_glob)}
    pt = por_archivo("tests/*.py", pruebas_que_miden)
    genericos = {f for f in pt if f.endswith(("test_cobertura_ui_api.py", "test_iconos_extra.py", "test_cinta.py",
                                              "test_iconos_interfaz.py"))}   # catálogos: no prueban un comando
    print("genéricos:", sorted(genericos))
    pu = por_archivo("../scripts/prueba_ui/*.py", lambda t: [t])
    guiu = {f for f, ks in pu.items() if len(ks) > 25}
    tests = {k: sum(1 for f, ks in pt.items() if k in ks and f not in genericos) for k in claves}
    ui = {k: sum(1 for f, ks in pu.items() if k in ks and f not in guiu) for k in claves}
    seg = subprocess.run(["bash", "-c", "cat ../docs/seguimiento/bugs.md ../docs/seguimiento/faltantes.md "
                          "../docs/seguimiento/mejoras.md 2>/dev/null"], capture_output=True, text=True).stdout
    filas = []
    for k, (g, txt) in claves.items():
        abiertas = sorted(set(re.findall(r"^\| ([BPFH]-[0-9a-z]+) \|[^\n]*" + re.escape(k), seg, re.M)))
        filas.append((g, txt or k, k, tests[k], ui[k], ",".join(abiertas) or "—"))
    tot = len(filas)
    sin_t = sum(1 for f in filas if f[3] == 0)
    sin_u = sum(1 for f in filas if f[4] == 0)
    ninguna = sum(1 for f in filas if f[3] == 0 and f[4] == 0)
    out = ["| Grupo | Comando | Clave | Test que mide | Nombrado en prueba de ventana | Fila abierta |",
           "|---|---|---|---|---|---|"]
    for g, txt, k, t, u, a in sorted(filas):
        out.append(f"| {g} | {txt} | `{k}` | {'sí (' + str(t) + ')' if t else '**no**'} | "
                   f"{'sí (' + str(u) + ')' if u else '**no**'} | {a} |")
    with open(destino, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print(tot, sin_t, sin_u, ninguna)
    for f in sorted(filas):
        if f[3] == 0:
            print("SIN TEST QUE MIDA", f[0], f[2], "(y sin prueba de ventana)" if f[4] == 0 else "")


if __name__ == "__main__":
    main(sys.argv[1])
