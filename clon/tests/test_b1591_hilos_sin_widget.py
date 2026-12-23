"""B-1591 / B-1592: un hilo de `ui/` no es el último en soltar un widget: si lo es, el widget se destruye fuera del hilo de la
ventana y Qt se cae (B-1057). Con `threading.Thread` pasan solo los datos que usan, o la señal ya tomada
(`self.senal.emit`: si el widget murió, lanza RuntimeError y no lo mantiene vivo). El que necesita la ventana o el
documento se arma con `basura.hilo`, que suelta su función en el hilo de Qt."""
import ast
import builtins
import os
import pathlib
import threading
import weakref

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import omnicad.ui as ui  # noqa: E402
from omnicad.io_archivos import proyecto  # noqa: E402
from omnicad.ui import basura  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402

# Nombres que llevan widgets consigo: la ventana, el comando o panel, el documento (sus oyentes son la ventana).
CON_WIDGETS = {"self", "v", "ventana", "panel", "doc", "ctx"}


def _hilos():
    for ruta in sorted(pathlib.Path(ui.__file__).parent.rglob("*.py")):
        arbol = ast.parse(ruta.read_text(encoding="utf-8"))
        modulo = {a.asname or a.name.split(".")[0] for n in arbol.body if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        modulo |= {n.name for n in arbol.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        for fn in ast.walk(arbol):
            if not isinstance(fn, ast.FunctionDef):
                continue
            locales = {n.name: n for n in ast.walk(fn) if isinstance(n, ast.FunctionDef) and n is not fn}
            for c in ast.walk(fn):
                if not isinstance(c, ast.Call):
                    continue
                if ast.unparse(c.func) == "basura.hilo":        # puede capturar lo que sea: lo suelta el hilo de Qt
                    yield ruta.name, "basura.hilo", c.lineno, set()
                    continue
                if getattr(c.func, "attr", "") != "Thread":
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


def test_ningun_hilo_de_la_interfaz_guarda_un_widget():
    hilos = list(_hilos())
    assert len(hilos) >= 20, "el recorrido no encontró los hilos de ui/"
    malos = [f"{a}:{n} {d}" for a, d, n, libres in hilos if libres & CON_WIDGETS or d.startswith("self.")]
    assert not malos, f"hilos que guardan widgets: {malos}"


def _ventana(tmp_path):
    QApplication.instance() or QApplication([])
    return VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))


def test_lo_que_captura_un_hilo_de_la_ventana_se_suelta_en_el_hilo_de_qt(tmp_path):
    v = _ventana(tmp_path)
    seguir, soltado_en = threading.Event(), []

    class Centinela:        # hace de widget: solo lo sostiene `fabricar`, que solo sostiene el hilo
        pass

    def arrancar():
        centinela = Centinela()
        weakref.finalize(centinela, lambda: soltado_en.append(threading.current_thread()))

        def fabricar(cortar):
            seguir.wait(30)
            return centinela and None, None

        v._trabajar_aparte("x", "x", fabricar, lambda _valor: None, ())

    antes = set(threading.enumerate())
    arrancar()
    (hilo,) = set(threading.enumerate()) - antes
    seguir.set()
    hilo.join(30)
    assert not hilo.is_alive()
    assert soltado_en == []                                 # al terminar, el hilo no soltó nada
    basura.soltar()
    assert soltado_en == [threading.main_thread()]
    v.close()


def test_el_autoguardado_no_le_da_la_ventana_a_su_hilo(tmp_path, monkeypatch):
    v = _ventana(tmp_path)
    avisos = []
    monkeypatch.setattr(proyecto, "autoguardar_en_hilo", lambda doc, al_terminar, miniatura=None: avisos.append(al_terminar))
    v.doc.modificado = True
    try:
        v.autoguardar()
    finally:
        v.doc.modificado = False        # si falla, cerrar no queda esperando el «¿Guardar?»
    (aviso,) = avisos
    assert all(c.cell_contents is not v for c in getattr(aviso, "__closure__", None) or ())
    v.close()
