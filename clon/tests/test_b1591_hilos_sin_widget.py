"""B-1591: un hilo de `ui/` no guarda `self` (un widget): si el hilo es el último en soltarlo, el widget se destruye fuera del
hilo de la ventana y Qt se cae (B-1057). Pasan solo los datos que usan, o la señal ya tomada (`self.senal.emit`: si el
widget murió, lanza RuntimeError y no lo mantiene vivo). Esta prueba recorre `threading.Thread(target=...)` de `ui/`."""
import ast
import builtins
import pathlib

import omnicad.ui as ui

# Hilos que usan la ventana principal o su visor, que viven hasta cerrar la app (nadie los destruye con el hilo vivo);
# pasarlos a datos sueltos pide sacar `Visor3D.datos_cuerpo` de la clase (B-1592).
PERMITIDOS = {
    ("ventana.py", "trabajo"), ("ventana.py", "armar_previa"), ("puente.py", "trabajo"),
    ("asistente.py", "self.trabajo.correr"), ("registro_uso.py", "self._vigia"),   # QObject de trabajo / vigía de la app
}


def _hilos():
    for ruta in sorted(pathlib.Path(ui.__file__).parent.glob("*.py")):
        arbol = ast.parse(ruta.read_text(encoding="utf-8"))
        modulo = {a.asname or a.name.split(".")[0] for n in arbol.body if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        modulo |= {n.name for n in arbol.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        for fn in ast.walk(arbol):
            if not isinstance(fn, ast.FunctionDef):
                continue
            locales = {n.name: n for n in ast.walk(fn) if isinstance(n, ast.FunctionDef) and n is not fn}
            for c in ast.walk(fn):
                if not (isinstance(c, ast.Call) and getattr(c.func, "attr", "") == "Thread"):
                    continue
                destino = {k.arg: k.value for k in c.keywords}.get("target")
                if isinstance(destino, ast.Name) and destino.id in locales:
                    f = locales[destino.id]
                    propios = {a.arg for n in ast.walk(f) if isinstance(n, (ast.FunctionDef, ast.Lambda)) for a in n.args.args}
                    propios |= {n.id for n in ast.walk(f) if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del))}
                    propios |= {n.name for n in ast.walk(f) if isinstance(n, (ast.FunctionDef, ast.ExceptHandler)) and n.name}
                    propios |= {a.asname or a.name.split(".")[0] for n in ast.walk(f) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
                    libres = {n.id for n in ast.walk(f) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)} - propios - modulo - set(dir(builtins))
                    yield ruta.name, destino.id, c.lineno, libres
                else:
                    yield ruta.name, ast.unparse(destino), c.lineno, {n.id for n in ast.walk(destino) if isinstance(n, ast.Name)}


def test_ningun_hilo_de_la_interfaz_guarda_self():
    hilos = list(_hilos())
    assert len(hilos) >= 20, "el recorrido no encontró los hilos de ui/"
    malos = [f"{a}:{n} {d}" for a, d, n, libres in hilos
             if (a, d) not in PERMITIDOS and ("self" in libres or d.startswith("self."))]
    assert not malos, f"hilos que guardan self: {malos}"
