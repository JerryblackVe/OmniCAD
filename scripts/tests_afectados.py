"""Selecciona tests y piezas por imports estáticos y referencias a archivos (plan_velocidad, paquete C).

Uso: python scripts/tests_afectados.py [--desde REF] [--hasta REF] [--correr]
Sin --hasta compara contra el árbol de trabajo, incluidos los archivos sin seguimiento.
El grafo describe el código actual: no ejecuta imports ni reconstruye versiones históricas.
Los imports dinámicos no se pueden deducir con AST; la suite completa sigue siendo el cierre.
"""

import argparse
import ast
import json
import math
import subprocess
import sys
import tokenize
from collections import Counter, defaultdict, deque
from pathlib import Path

# Una estimación prudente deja margen al tope de turno.py cuando faltan mediciones.
SEGUNDOS_SIN_MEDIR = 30
TOPE_GRUPO = 400
SOLOS = tuple(Path(__file__).with_name("tests_solos.txt").read_text(encoding="utf-8").splitlines())


def _git(raiz, *argumentos):
    proceso = subprocess.run(["git", *argumentos], cwd=raiz, capture_output=True)
    if proceso.returncode:
        raise ValueError("Git: " + proceso.stderr.decode("utf-8", errors="replace").strip())
    return proceso.stdout.decode("utf-8", errors="surrogateescape")


def archivos_tocados(raiz, desde="HEAD", hasta=None):
    """Devuelve rutas relativas al repo; incluye cambios preparados, sin preparar y nuevos si no hay hasta."""
    referencias = [desde] + ([hasta] if hasta is not None else [])
    salida = _git(raiz, "diff", "--name-only", "--no-renames", "-z", *referencias, "--")
    tocados = set(salida.split("\0")) - {""}
    if hasta is None:
        tocados.update(_git(raiz, "ls-files", "--others", "--exclude-standard", "-z").split("\0"))
    return sorted(tocados - {""})


def _modulo(ruta):
    partes = list(Path(ruta).with_suffix("").parts)
    if partes[:1] == ["clon"]:
        partes = partes[1:]
    if partes[-1] == "__init__":
        partes.pop()
    return ".".join(partes)


def _imports(arbol, modulo, es_paquete, conocidos):
    paquete = modulo if es_paquete else modulo.rpartition(".")[0]
    dependencias = set()
    pendientes = [arbol]
    while pendientes:
        nodo = pendientes.pop()
        # Un import solo puede estar en un bloque de sentencias, no dentro de expresiones o constantes.
        pendientes.extend(hijo for hijo in ast.iter_child_nodes(nodo)
                          if isinstance(hijo, (ast.stmt, ast.ExceptHandler, ast.match_case)))
        nombres = []
        if isinstance(nodo, ast.Import):
            nombres = [alias.name for alias in nodo.names]
        elif isinstance(nodo, ast.ImportFrom):
            base = nodo.module or ""
            if nodo.level:
                partes = paquete.split(".")
                base = ".".join(partes[:len(partes) - nodo.level + 1] + ([base] if base else []))
            nombres = [base] + [f"{base}.{alias.name}" for alias in nodo.names if alias.name != "*"]
        for nombre in nombres:
            # Las piezas y los tests también importan auxiliares hermanos sin prefijo de paquete.
            local = f"{paquete}.{nombre}"
            if local in conocidos:
                nombre = local
            partes = nombre.split(".")
            for i in range(1, len(partes) + 1):
                prefijo = ".".join(partes[:i])
                if prefijo in conocidos:
                    dependencias.add(prefijo)
    return dependencias


def _piezas(arbol):
    """Lee PIEZAS y sus append literales en todo.py, sin ejecutar el arnés de ventana."""
    nombres = []
    for nodo in arbol.body:
        if isinstance(nodo, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "PIEZAS" for t in nodo.targets):
            nombres = list(ast.literal_eval(nodo.value))
        elif (isinstance(nodo, ast.Expr) and isinstance(nodo.value, ast.Call)
              and isinstance(nodo.value.func, ast.Attribute) and nodo.value.func.attr == "append"
              and isinstance(nodo.value.func.value, ast.Name) and nodo.value.func.value.id == "PIEZAS"):
            nombres.append(ast.literal_eval(nodo.value.args[0]))
    return {f"scripts/prueba_ui/{nombre}.py" for nombre in nombres}


def _referencia(ruta, texto, repetidos):
    archivo = Path(ruta)
    # El nombre solo vale si es único en el repo (README.md no), y las carpetas de docs/ no valen: los tests las
    # nombran en comentarios y un cambio solo en docs elegía 19 tests.
    pistas = [ruta, ruta.removeprefix("clon/")] + ([archivo.name] if archivo.name not in repetidos else []) + [
        p.as_posix() for p in archivo.parents if len(p.parts) >= 2 and p.parts[0] != "docs"]
    return next((pista for pista in pistas if pista in texto), None)


def seleccionar(raiz, desde="HEAD", hasta=None):
    """Devuelve (tests, piezas, causas de suite completa); cada diccionario ruta→motivo está ordenado."""
    raiz = Path(raiz)
    tocados = archivos_tocados(raiz, desde, hasta)
    rutas = sorted({p.relative_to(raiz).as_posix() for carpeta in ("clon/omnicad", "clon/tests", "scripts/prueba_ui")
                    for p in (raiz / carpeta).rglob("*.py")})
    modulos = {_modulo(ruta): ruta for ruta in rutas}
    conocidos = set(modulos) | {_modulo(r) for r in tocados if r.startswith("clon/omnicad/") and r.endswith(".py")}
    tests = {ruta for ruta in rutas if ruta.startswith("clon/tests/") and Path(ruta).name.startswith("test_")}
    piezas, textos = set(), {}
    inverso = defaultdict(set)
    for modulo, ruta in modulos.items():
        with tokenize.open(raiz / ruta) as archivo:
            texto = archivo.read()
        textos[ruta] = texto
        arbol = ast.parse(texto, filename=ruta)
        if ruta == "scripts/prueba_ui/todo.py":
            piezas = _piezas(arbol)
        for dependencia in _imports(arbol, modulo, Path(ruta).name == "__init__.py", conocidos):
            inverso[dependencia].add(modulo)

    globales = [r for r in tocados if r in ("clon/tests/conftest.py", "clon/pyproject.toml")
                or Path(r).name.startswith("requirements")]
    motivos = {r: "suite completa: " + ", ".join(globales) for r in tests} if globales else {}
    nombres = Counter(Path(r).name for r in _git(raiz, "ls-files", "-z").split("\0") if r)
    repetidos = {n for n, veces in nombres.items() if veces > 1}
    elegidas = {}
    pendientes = deque()
    vistos = set()
    for ruta in tocados:
        if ruta in tests:
            motivos[ruta] = "test tocado"
        if ruta in piezas:
            elegidas[ruta] = "pieza tocada"
        if ruta.startswith("clon/omnicad/") and ruta.endswith(".py"):
            modulo = _modulo(ruta)
            pendientes.append((modulo, ruta))
            vistos.add(modulo)
        elif ruta not in tests:
            for test in sorted(tests):
                pista = _referencia(ruta, textos[test], repetidos)
                if pista:
                    motivos.setdefault(test, f"nombra {pista} (cambió {ruta})")
            # test_seguimiento revisa la sección «Prompt para el agente» de todo docs/*.md sin nombrarlos.
            seguimiento = "clon/tests/test_seguimiento.py"
            if Path(ruta).parent.as_posix() == "docs" and ruta.endswith(".md") and seguimiento in tests:
                motivos.setdefault(seguimiento, f"revisa los prompts de docs/*.md (cambió {ruta})")
            # Un auxiliar de prueba tocado también afecta a las piezas/tests que lo importan.
            if ruta in rutas:
                modulo = _modulo(ruta)
                pendientes.append((modulo, ruta))
                vistos.add(modulo)
    while pendientes:
        modulo, origen = pendientes.popleft()
        ruta = modulos.get(modulo)
        if ruta in tests:
            motivos.setdefault(ruta, f"depende por imports de {origen}")
        if ruta in piezas:
            elegidas.setdefault(ruta, f"depende por imports de {origen}")
        for consumidor in sorted(inverso[modulo] - vistos):
            vistos.add(consumidor)
            pendientes.append((consumidor, origen))
    return ({r.removeprefix("clon/"): motivos[r] for r in sorted(motivos)},
            {r: elegidas[r] for r in sorted(elegidas)}, globales)


def agrupar(tests, tiempos):
    """Agrupa por tiempos; los archivos de SOLOS van en su propio proceso (B-865)."""
    grupos, solos, grupo, total = [], [], [], 0.0
    for test in sorted(tests):
        segundos = float(tiempos.get(test, SEGUNDOS_SIN_MEDIR))
        if not math.isfinite(segundos) or segundos < 0:
            raise ValueError(f"Tiempo inválido para {test}: {segundos}")
        if Path(test).name in SOLOS:
            solos.append([test])
            continue
        if grupo and total + segundos >= TOPE_GRUPO:
            grupos.append(grupo)
            grupo, total = [], 0.0
        grupo.append(test)
        total += segundos
    if grupo:
        grupos.append(grupo)
    return grupos + solos


def _correr_grupo(raiz, grupo, numero, rapido=False):
    """Corre con turno.py y repite en mitades si vence el plazo, salvo que quede un solo archivo. `rapido`: corta en el
    primer fallo (-x; los tests del ítem, «Protocolo de tests rápidos» en docs/coordinacion.md)."""
    comando = [sys.executable, "../scripts/turno.py", "--plazo", "900", "--", sys.executable,
               "-m", "pytest", *grupo, "-q", *(["-x"] if rapido else []), "-W", "error", "-p", "no:cacheprovider"]
    codigo = subprocess.run(comando, cwd=raiz / "clon").returncode
    if codigo == 124 and len(grupo) > 1:
        print(f"Grupo {numero}: cortado por el plazo de 900 s (124); lo repito en dos mitades", flush=True)
        mitad = len(grupo) // 2
        primera = _correr_grupo(raiz, grupo[:mitad], numero, rapido)
        segunda = _correr_grupo(raiz, grupo[mitad:], numero, rapido)
        return primera or segunda
    return codigo


MAX_GRUPOS = 15  # CLAUDE.md, regla 4 (tests/test_reglas_coherentes.py comprueba que coincidan)


def main(argumentos=None):
    """Lista la selección o ejecuta sus grupos con turno.py; devuelve 1 si falla algún grupo, 2 ante errores."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--desde", default="HEAD", help="referencia inicial (por defecto HEAD)")
    parser.add_argument("--hasta", help="referencia final (por defecto árbol de trabajo y archivos nuevos)")
    parser.add_argument("--correr", action="store_true", help="ejecutar solo los tests elegidos, con turno.py")
    parser.add_argument("--raiz", type=Path, default=Path(__file__).resolve().parents[1], help="raíz del repo")
    args = parser.parse_args(argumentos)
    try:
        tests, piezas, globales = seleccionar(args.raiz, args.desde, args.hasta)
        if globales:
            print("SUITE COMPLETA por cambio en: " + ", ".join(globales), flush=True)
        print(f"Tests elegidos: {len(tests)}", flush=True)
        for ruta, motivo in tests.items():
            print(f"  {ruta} — {motivo}")
        print(f"Piezas elegidas (solo se listan): {len(piezas)}", flush=True)
        for ruta, motivo in piezas.items():
            print(f"  {ruta} — {motivo}")
        if piezas:
            print("Desde clon/: ../scripts/prueba_ui/todo.py " + " ".join(Path(p).stem for p in piezas), flush=True)
        if not args.correr or not tests:
            return 0
        archivo_tiempos = args.raiz / "evidencias" / "tiempos.json"
        if not archivo_tiempos.exists():
            comun = Path(_git(args.raiz, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())
            archivo_tiempos = comun.parent / "evidencias" / "tiempos.json"
        tiempos = json.loads(archivo_tiempos.read_text(encoding="utf-8"))["archivos"] if archivo_tiempos.exists() else {}
        # Primero los tests del ítem (los tocados), con -x: si fallan, no se espera al resto.
        del_item = [t for t, motivo in tests.items() if motivo == "test tocado"]
        grupos = agrupar(del_item, tiempos)
        primeros = len(grupos)
        grupos += agrupar([t for t in tests if t not in del_item], tiempos)
        if len(grupos) > MAX_GRUPOS:
            print(f"AVISO: {len(grupos)} grupos (más de {MAX_GRUPOS}, cambio en el núcleo): corré solo los tests de tu ítem y los que "
                  "importan directo lo que tocaste; la suite va de noche (CLAUDE.md, regla 4).", flush=True)
        fallos = 0
        for i, grupo in enumerate(grupos, 1):
            estimado = sum(float(tiempos.get(t, SEGUNDOS_SIN_MEDIR)) for t in grupo)
            print(f"Grupo {i}/{len(grupos)}: {len(grupo)} archivos, {estimado:.1f} s estimados", flush=True)
            if estimado >= TOPE_GRUPO:
                print(f"Aviso: un archivo solo alcanza los {TOPE_GRUPO} s; no se puede dividir por archivo.", flush=True)
            codigo = _correr_grupo(args.raiz, grupo, i, rapido=i <= primeros)
            fallos += codigo != 0
            print(f"Grupo {i}: salida {codigo}", flush=True)
            if codigo != 0 and i <= primeros:
                print("Falla un test del ítem: corto acá (arreglalo y volvé a correr).", flush=True)
                break
        print(f"Resultado: {len(grupos)} grupos, {fallos} fallidos", flush=True)
        return int(fallos > 0)
    except (OSError, ValueError, SyntaxError, KeyError) as error:
        print(f"No se pudo seleccionar o correr los tests: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
