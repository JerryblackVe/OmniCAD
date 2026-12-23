# -*- coding: utf-8 -*-
"""Arnés para manejar la ventana REAL de OmniCAD (prueba omnicad-test, vía «usuario»). No toca el código del programa.

Abre VentanaPrincipal con un documento armado por la API, y deja ejecutar comandos como los ejecuta una persona:
v.ejecutar_comando(...) → PanelComando → elegir con el visor → cambiar valores → aceptar / cancelar / editar / deshacer.
Corre con QT_QPA_PLATFORM=windows en Windows y xcb en Linux (con xvfb-run); fuentes reales.

Modo de ventana, variable de entorno OMNICAD_PRUEBA_VENTANA (la lee `modo_ventana()` en cada llamada):
  visible    (por defecto) la ventana se ve y toma el foco: no usar el ratón ni el teclado mientras corre.
  minimizada sin ventana a la vista (queda transparente, no minimizada de verdad: el GL no pinta minimizado) y sin
             robar el foco ni los clics: se puede usar la PC. El GL sigue pintando y los atajos andan
             (`activar` marca la ventana como activa dentro de Qt, sin tocar el foco de Windows). Lo que dependa del foco REAL de Windows
             (PIEZAS_CON_FOCO_REAL en todo.py) se corre en `visible`.
Mediciones de tiempo: la A/B de medir_ui_boceto (20 splines, 3 corridas por modo) dio p95 0,046 s visible vs 0,049 s
minimizada (+6 %, dentro del ruido), así que los `medir_*` que usan `iniciar` también valen minimizados.
Un script con su propia ventana (medir_previa_comandos) no usa el arnés y sigue visible."""
import faulthandler
import json
import os
import sys
import tempfile
import time
import traceback
import warnings
from datetime import date
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "xcb")
os.environ.setdefault("OMNICAD_SIN_ANIMACION", "1")      # las pruebas esperan cada vista al instante
# Los chats del Asistente que guardan las piezas van a una carpeta temporal, nunca al historial del usuario.
os.environ.setdefault("OMNICAD_ASISTENTE_DIR", tempfile.mkdtemp(prefix="omnicad_ui_chats_"))
faulthandler.enable()          # un cierre brusco del programa deja el rastro nativo en el log
RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, os.environ.get("OMNICAD_CODIGO") or str(RAIZ / "clon"))      # OMNICAD_CODIGO: otra copia de clon/ (comparar antes y después)
# Carpeta de evidencia (fuera de git): OMNICAD_PRUEBA_SALIDA o evidencias/ui_<hoy>.
SALIDA = Path(os.environ.get("OMNICAD_PRUEBA_SALIDA") or RAIZ / "evidencias" / f"ui_{date.today().isoformat()}")
CAPTURAS = SALIDA / "capturas"
CAPTURAS.mkdir(parents=True, exist_ok=True)

import numpy as np  # noqa: E402
from PySide6.QtCore import QEvent, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QSurfaceFormat  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMenu, QMessageBox, QProgressDialog  # noqa: E402

from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.nucleo import referencias as refs  # noqa: E402
import sonda  # noqa: E402  (FL-0: mide cuánto deja la app sin responder cada acción)

REGISTRO = []
MODALES = []
MENUS = []              # menús emergentes que se «abrieron» (QMenu.exec bloquearía): el último es MENUS[-1]
ERRORES = []            # excepciones que se escaparon dentro de un slot de Qt (la persona vería la app fallar)


def _gancho_excepciones(tipo, valor, tb):
    ERRORES.append("".join(traceback.format_exception(tipo, valor, tb))[-900:])
    sys.__excepthook__(tipo, valor, tb)


sys.excepthook = _gancho_excepciones


def reg(area, que, ok, detalle=""):
    REGISTRO.append({"area": area, "que": que, "ok": bool(ok), "detalle": str(detalle)})
    print(f"[{'OK ' if ok else 'XX '}] {area} · {que}" + (f" — {detalle}" if detalle else ""), flush=True)


def guardar_registro(nombre):
    if sonda._INSTALADA:                       # FL-0: toda pieza falla si la ventana se queda sin responder más de 1 s
        texto, ok = sonda.resumen()
        reg("FLUIDEZ", "ninguna acción dejó la ventana sin responder más de 1 s", ok, texto)
    (SALIDA / f"{nombre}.json").write_text(json.dumps(REGISTRO, ensure_ascii=False, indent=1), encoding="utf-8")


def _modal(tipo):
    def f(*a, **k):
        MODALES.append((tipo, " | ".join(str(x) for x in a[1:3])))
        return QMessageBox.Ok
    return staticmethod(f)


_ORIGINALES_MODALES = []     # (objeto, nombre, valor original): `restaurar_modales` los devuelve (B-874)


def _parchar(objeto, nombre, valor):
    if not any(o is objeto and n == nombre for o, n, _ in _ORIGINALES_MODALES):
        _ORIGINALES_MODALES.append((objeto, nombre, objeto.__dict__.get(nombre, getattr(objeto, nombre))))
    setattr(objeto, nombre, valor)


def restaurar_modales():
    """Deshace `parchar_modales`: en pytest el parche (`QDialog.exec` que vuelve enseguida) sobrevive a la prueba que
    llamó a `iniciar` y rompe a las siguientes del mismo proceso, que sí abren diálogos de verdad (B-874)."""
    while _ORIGINALES_MODALES:
        objeto, nombre, valor = _ORIGINALES_MODALES.pop()
        setattr(objeto, nombre, valor)


def parchar_modales():
    """Un diálogo modal cuelga el script: se anota y se devuelve enseguida."""
    for nombre in ("information", "warning", "critical", "question"):
        _parchar(QMessageBox, nombre, _modal(nombre))
    _parchar(QDialog, "exec", lambda self: (MODALES.append(("exec", type(self).__name__)), 0)[1])
    # QMenu.exec bloquea: los módulos de la app (que se importan DESPUÉS) reciben una subclase que deja el menú a mano.
    import PySide6.QtWidgets as _qw

    class MenuPrueba(QMenu):
        def exec(self, *a, **k):
            MENUS.append(self)
            return None

    _parchar(_qw, "QMenu", MenuPrueba)
    for nombre in ("getOpenFileName", "getSaveFileName", "getExistingDirectory", "getOpenFileNames"):
        _parchar(QFileDialog, nombre, staticmethod(lambda *a, **k: ("", "")))


def modo_ventana():
    """«visible» (por defecto) o «minimizada», según OMNICAD_PRUEBA_VENTANA."""
    modo = os.environ.get("OMNICAD_PRUEBA_VENTANA", "visible").strip().lower() or "visible"
    if modo not in ("visible", "minimizada"):
        raise ValueError(f"OMNICAD_PRUEBA_VENTANA debe ser «visible» o «minimizada», no «{modo}»")
    return modo


def mostrar(widget):
    """Muestra una ventana de prueba. Minimizada (en realidad transparente): no se ve ni roba el foco."""
    if modo_ventana() == "minimizada":
        widget.setAttribute(Qt.WA_ShowWithoutActivating)
        # Minimizar de verdad (showMinimized) frena el GL (1 cuadro en 1,5 s): en su lugar, ventana transparente que no
        # toma el foco ni los clics y no sale en la barra de tareas. El GL sigue pintando (~60 cuadros/s) y los atajos andan.
        widget.setWindowFlags(widget.windowFlags() | Qt.Tool | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        widget.setWindowOpacity(0.0)
    widget.show()


def _activar_dentro_de_qt(widget):
    with warnings.catch_warnings():             # obsoleto pero es la única vía sin foco real (probado: los atajos andan)
        warnings.simplefilter("ignore", DeprecationWarning)
        QApplication.setActiveWindow(widget)


def activar(widget):
    """Deja la ventana como la activa para los atajos. Visible: foco real de Windows; minimizada: solo dentro de Qt.
    B-1383: en Linux sin gestor de ventanas (xvfb) el foco real nunca llega y los atajos de ventana (F5, Ctrl+…) no
    disparan: si la ventana no quedó activa, se la activa dentro de Qt."""
    if modo_ventana() == "minimizada":
        _activar_dentro_de_qt(widget)
    else:
        widget.activateWindow()
        widget.raise_()
        QTest.qWait(100)
        if QApplication.activeWindow() is None:
            _activar_dentro_de_qt(widget)


def iniciar(doc, ancho=1900, alto=1000):
    fmt = QSurfaceFormat()
    fmt.setDepthBufferSize(24)
    fmt.setStencilBufferSize(8)
    fmt.setSamples(4)
    QSurfaceFormat.setDefaultFormat(fmt)
    app = QApplication.instance() or QApplication([])
    parchar_modales()
    sonda.instalar()
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    prefs = Preferencias(QSettings(str(Path(tempfile.mkdtemp(prefix="omnicad_ui_")) / "prefs.ini"), QSettings.IniFormat))
    v = VentanaPrincipal(doc, prefs=prefs)
    v.resize(ancho, alto)
    print(f"[arnés] ventana: {modo_ventana()}", flush=True)
    mostrar(v)
    activar(v)
    QTest.qWait(700)
    v.visor.encuadrar()
    QTest.qWait(250)
    return app, v


def cerrar(v):
    """Cierra la ventana de un script que no ejecuta el bucle principal de Qt."""
    if v.close():
        QApplication.processEvents()
        # Sin exec(), processEvents() no despacha los deleteLater() del boceto (B-871).
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def esperar(ms=350):
    QTest.qWait(ms)
    # FL-3b: Aceptar, deshacer y rehacer con el cálculo aparte siguen en otro hilo, con la barra de abajo (P-173); abrir,
    # con una barra modal: se espera su cierre
    fin = time.monotonic() + 120
    while time.monotonic() < fin and any(isinstance(w, QProgressDialog) and w.isVisible()
                                         or getattr(getattr(w, "timeline", None), "espera", None) is not None
                                         and w.timeline.espera.isVisible() for w in QApplication.topLevelWidgets()):
        QTest.qWait(50)


def foto(v, nombre):
    # Prefijo de la pieza (el script que corre): con todo.py --paralelo dos piezas a la vez no pisan la misma captura.
    ruta = CAPTURAS / f"{Path(sys.argv[0]).stem}_{nombre}.png"
    v.grab().save(str(ruta))
    return ruta


# ------------------------------------------------------------------ elegir como lo haría el clic
def _clic_en(v, punto3d, filtros):
    q = v.visor.proyectar(np.array(punto3d, float))
    if q is None:
        return None
    return v.visor.elegir_entidad(q, filtros)


def hit_cara(v, cid, normal=None, cerca=None):
    """Cara del cuerpo elegida con el visor (el clic en su centro). `normal`: la que mira hacia allá."""
    forma = v.doc.estado_final.cuerpos[cid].forma
    mejor = None
    for c in refs.subformas(forma, "cara"):
        f = refs.firma_cara(c)
        if normal is not None and not ("normal" in f and np.dot(f["normal"], normal) > 0.99):
            continue
        if cerca is not None and np.linalg.norm(np.array(f["centro"]) - np.array(cerca)) > 1e-6 and normal is None:
            continue
        hit = _clic_en(v, f["centro"], {"cara"})
        if hit and hit["ref"].get("cuerpo") == cid:
            if mejor is None or f["area"] > mejor[0]:
                mejor = (f["area"], hit)
    return mejor[1] if mejor else None


def hit_arista(v, cid, lineal=True, orden=0, paralela=None, cerca=None):
    """Arista del cuerpo elegida con el visor. `cerca`: la que tiene su punto medio a menos de 0.5 mm de ese punto."""
    forma = v.doc.estado_final.cuerpos[cid].forma
    cands = []
    for a in sorted(refs.subformas(forma, "arista"), key=lambda a: -refs.firma_arista(a)["largo"]):
        f = refs.firma_arista(a)
        if lineal and f["geom"] != "linea":
            continue
        if cerca is not None and np.linalg.norm(np.array(f["medio"]) - np.array(cerca)) > 0.5:
            continue
        if paralela is not None:
            d = np.array(f["direccion"]) if "direccion" in f else None
            if d is None or abs(np.dot(d, paralela)) < 0.99:
                continue
        hit = _clic_en(v, f["medio"], {"arista"})
        if hit and hit["ref"].get("cuerpo") == cid:
            cands.append(hit)
    return cands[orden] if len(cands) > orden else None


def hit_cuerpo(v, cid):
    from omnicad.ui.comando import hit_desde_ref
    mallas = {m["id"]: m["v"] for m in v.visor._mallas}      # como un clic: sin ellas rehacía la malla y falseaba la medida
    return hit_desde_ref({"tipo": "cuerpo", "cuerpo": cid}, v.doc.estado_final, mallas)


def hit_plano(v, ident):
    """Plano de origen («XY») o de construcción por su NOMBRE («PM»): el id del paso se busca solo."""
    from omnicad.ui.comando import hit_desde_ref
    if ident not in geo.Plano.DEFINICIONES:
        op = next((o for o in v.doc.operaciones if o.nombre == ident), None)
        ident = op.id if op else ident
    return hit_desde_ref({"tipo": "plano", "id": ident}, v.doc.estado_final)


def hit_eje(v, ident):
    from omnicad.ui.comando import hit_desde_ref
    return hit_desde_ref({"tipo": "eje", "id": ident}, v.doc.estado_final)


def hit_curva(v, sesion, boceto, indice=0):
    """Curva de un boceto elegida con el visor (el clic en su punto medio)."""
    op = sesion.paso(boceto)
    br = v.doc.estado_final.bocetos[op.id]
    curvas = list(br.boceto.curvas)
    cid = curvas[indice]
    from omnicad.ui.comando import hit_desde_ref
    h = hit_desde_ref({"tipo": "curva_boceto", "boceto": op.id, "curva": cid}, v.doc.estado_final)
    if h.get("forma") is not None:
        pts = geo.polilinea_arista(h["forma"])
        medio = pts[len(pts) // 2]
        clic = _clic_en(v, medio, {"curva_boceto"})
        if clic and clic["ref"].get("curva") == cid and clic["ref"].get("boceto") == op.id:
            return clic
    return h


def hit_perfil(v, sesion, boceto, indice=0):
    """Perfil de un boceto elegido con el visor (el clic en su centroide)."""
    from omnicad.timeline.operaciones import OpExtrusion
    from omnicad.api.herramientas_boceto import boceto_activo, seleccionar_perfiles
    op = sesion.paso(boceto)
    sop, br = boceto_activo(sesion, op.id)
    p = seleccionar_perfiles(br, sop, indice)[0]
    ref = OpExtrusion.referencia_perfil(p)
    u, w = ref["centroide"]
    punto = br.plano.a_3d(u, w)
    hit = _clic_en(v, punto, {"perfil"})
    if hit is None:
        from omnicad.ui.comando import hit_desde_ref
        hit = hit_desde_ref({"tipo": "perfil", "boceto": op.id, **ref}, v.doc.estado_final)
    return hit


# ------------------------------------------------------------------ un comando de punta a punta
def abrir(v, clave):
    from omnicad.ui.comandos import CATALOGO
    panel = v.ejecutar_comando(CATALOGO[clave]())
    esperar(150)
    return panel


def pulsar_cinta(v, accion):
    """Clic en el botón de la cinta; si su grupo quedó compactado (B-423/B-495), el ítem del menú del título, como hace la
    persona. Falla si la acción no está ni a la vista ni en ese menú."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QToolButton
    b = next((b for b in v.cinta.findChildren(QToolButton) if b.defaultAction() is accion and b.isVisible()), None)
    if b is not None:
        QTest.mouseClick(b, Qt.LeftButton)
    else:
        menus = [t.menu() for t in v.cinta.findChildren(QToolButton, "titulo_grupo") if t.isVisible() and t.menu()]
        items = [a for m in menus for a in m.actions()]
        if not any(a is accion or (a.menu() and accion in a.menu().actions()) for a in items):
            raise LookupError(f"«{accion.text()}» no está en la cinta ni en el menú de su grupo")
        accion.trigger()
    esperar(120)


def elegir(panel, campo, *hits):
    """Como la persona: activa el campo y hace clic en cada entidad."""
    c = next(c for c in panel.campos if c.clave == campo)
    panel._activar(c)
    for h in hits:
        if h is None:
            raise RuntimeError(f"no hay entidad para elegir en «{campo}»")
        panel._elegida(h)


def estado_panel(panel):
    return {"mensaje": panel.mensaje.text() if panel.mensaje.isVisible() else "", "op": panel.ultima_op is not None,
            "previa_ok": panel._previa_ok}


def etiquetas(panel):
    return [(c.clave, type(c).__name__, c.etiqueta, panel._visible(c)) for c in panel.campos]


def n_ops(v):
    return len(v.doc.operaciones)


def deshacer(v):
    v.acciones["deshacer"].trigger()
    esperar(250)


def _medida(c):
    """Volumen del sólido, área de la superficie o cantidad de caras de la malla (no es una forma OCC)."""
    if c.tipo == "solido":
        return round(geo.volumen(c.forma), 3)
    return len(c.forma.caras) if c.tipo == "malla" else round(geo.area(c.forma), 3)


def cuerpos_resumen(v):
    return {c.id: (c.tipo, _medida(c)) for c in v.doc.estado_final.cuerpos.values()}


def correr(nombre, funcion):
    """Ejecuta una prueba y anota la excepción si la hay (una falla no corta las demás)."""
    try:
        funcion()
    except Exception as e:  # noqa: BLE001
        reg(nombre, "EXCEPCIÓN", False, f"{type(e).__name__}: {e} | {traceback.format_exc().splitlines()[-3:]}")


def clic_derecho(widget, pos):
    """Clic derecho como lo ve la app: el botón y, aparte, el evento de menú contextual (QTest no lo genera solo)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QContextMenuEvent
    QTest.mouseClick(widget, Qt.RightButton, Qt.NoModifier, pos)
    QApplication.sendEvent(widget, QContextMenuEvent(QContextMenuEvent.Mouse, pos, widget.mapToGlobal(pos)))
    QTest.qWait(80)


def previa(p, tope=60):
    """La previa como la pide el temporizador del panel, esperando la del proceso aparte (FL-1: es la de casi todo)."""
    p._calcular_previa()
    limite = time.monotonic() + tope
    while getattr(p, "_hijo_previa", None) is not None and time.monotonic() < limite:     # algunas piezas pasan un panel falso
        QTest.qWait(20)
