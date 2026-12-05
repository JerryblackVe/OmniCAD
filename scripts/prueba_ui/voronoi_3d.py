# -*- coding: utf-8 -*-
"""H-120 · Voronoi de barras en la ventana real: Sólido › Crear › Celosía › Voronoi (barras), elegir el
cuerpo en el visor, teclear cada campo (vacío, 0, negativo, enorme, unidades, expresiones), Esc, Enter, deshacer y
rehacer, guardar y reabrir, y la tarjeta en una ventana chica."""
import sys
import tempfile
import time
from pathlib import Path

import arnes as A
from omnicad import api
from omnicad.nucleo import geometria as geo
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QFileDialog
from teclado import teclear

AR = "VORONOI·3D"
LADO = 20.0
TOPE_S = 8.0            # 5 puntos en una caja de 20 mm: ~0,3 s en la VPS; holgado para la PC

s = api.Sesion()
r = api.llamar(s, "create_box", {"length": LADO, "width": LADO, "height": LADO})
assert r["ok"], r
app, v = A.iniciar(s.doc)
cid = next(iter(v.doc.estado_final.cuerpos))
VOL_CAJA = geo.volumen(v.doc.estado_final.cuerpos[cid].forma)


def volumen():
    (cuerpo,) = v.doc.estado_final.cuerpos.values()
    return cuerpo.forma.volumen() if cuerpo.tipo == "malla" else geo.volumen(cuerpo.forma)


def abrir_por_cinta():
    """El menú CREAR y el selector de patrón de Celosía."""
    A.MODALES.clear()
    A.pulsar_cinta(v, v.acciones["celosia"])
    A.esperar(200)
    if v.panel is not None:
        QTest.keyClick(v.panel.widgets["patron"], Qt.Key_Home)
        if not v.panel.seccion.abierta:
            QTest.mouseClick(v.panel.seccion.boton, Qt.LeftButton)
    return v.panel


def esperar_previa(p):
    p._t_previa.stop()
    A.previa(p)
    for _ in range(400):            # la previa puede ir al proceso aparte
        if p._hijo_previa is None:
            break
        A.esperar(50)
    A.esperar(100)
    return A.estado_panel(p)


def boton(panel, texto):
    return next(b for b in panel.findChildren(QAbstractButton) if b.text() == texto and b.isVisible())


def cerrar_si_abierto():
    try:
        if v.panel is not None:
            v.panel.cancelar()
    except RuntimeError:
        pass
    A.esperar(150)


def abrir_y_elegir():
    p = abrir_por_cinta()
    A.reg(AR, "la cinta abre Celosía con Voronoi (barras)", p is not None and p.valores["patron"] == "voronoi",
          f"modales={A.MODALES[-1:]}")
    if p is None:
        return None
    A.elegir(p, "cuerpo", A.hit_cuerpo(v, cid))
    return p


def teclear_espesor():
    """Cada entrada en el campo Espesor: lo que entiende, si se pone rojo y qué dice."""
    p = abrir_y_elegir()
    if p is None:
        return
    st = esperar_previa(p)
    A.reg(AR, "al elegir el cuerpo hay vista previa con los valores por defecto", st["op"] and st["previa_ok"],
          f"mensaje=«{st['mensaje']}»")
    casos = [("1 mm", 1.0), ("1,5 mm", 1.5), ("0.1 cm", 1.0), ("0.5 mm + 0.5 mm", 1.0), ("1", 1.0),
             ("", None), ("0", None), ("0 mm", None), ("-1 mm", None), ("abc", None), ("1 deg", None),
             ("1e6 mm", "llenan")]
    for entrada, esperado in casos:
        t = time.perf_counter()
        w = teclear(p, "espesor", entrada)
        st = esperar_previa(p)
        dt = time.perf_counter() - t
        rojo = bool(w.styleSheet())
        guardado = p.valores.get("espesor")
        if esperado == "llenan":       # la expresión es válida: el aviso lo da la previa, no el campo
            bien = not st["previa_ok"] and "llenan todo el cuerpo" in st["mensaje"] and guardado == entrada.strip()
        elif esperado is None:
            bien = rojo and not st["previa_ok"] and bool(st["mensaje"]) and guardado == entrada.strip()
        else:
            try:
                valor = float(p.ctx.evaluar(w.text().strip()))
            except Exception:  # noqa: BLE001
                valor = None
            bien = (valor is not None and abs(valor - esperado) < 1e-9 and not rojo and st["previa_ok"])
        A.reg(AR, f"espesor «{entrada}»", bien and dt < TOPE_S,
              f"rojo={rojo}; previa_ok={st['previa_ok']}; mensaje=«{st['mensaje']}»; {dt:.2f} s")
        if not isinstance(esperado, float):          # Aceptar con un valor malo no crea el paso
            n0 = A.n_ops(v)
            p.aceptar()
            A.esperar(200)
            A.reg(AR, f"espesor «{entrada}»: Aceptar no crea el paso y la tarjeta sigue abierta",
                  A.n_ops(v) == n0 and v.panel is p, f"pasos {n0} → {A.n_ops(v)}")
    # Cantidad de puntos: el número de Qt descarta lo que sale de 3 a 200 (vuelve al valor anterior)
    for entrada, esperado in (("7", 7), ("0", 7), ("2", 7), ("999", 99), ("-4", 4), ("200", 200)):
        w = p.widgets["cantidad"]
        QTest.mouseClick(w, Qt.LeftButton)
        QTest.keyClick(w, Qt.Key_A, Qt.ControlModifier)
        QTest.keyClicks(w, entrada)
        QTest.keyClick(w, Qt.Key_Tab)
        A.esperar(80)
        A.reg(AR, f"cantidad «{entrada}» queda entre 3 y 200", p.valores["cantidad"] == esperado == w.value(),
              f"valor={p.valores['cantidad']}; esperado={esperado}")
    QTest.keyClick(p.widgets["espesor"], Qt.Key_Escape)
    A.esperar(200)
    A.reg(AR, "Esc cierra la tarjeta sin cambiar la pieza", v.panel is None and abs(volumen() - VOL_CAJA) < 1e-6,
          f"panel={v.panel}; volumen={volumen():.1f}")


def puntos_manuales():
    p = abrir_y_elegir()
    if p is None:
        return
    QTest.keyClick(p.widgets["modo"], Qt.Key_End)
    A.esperar(100)
    for entrada, ok in (("abc", False), ("1 2 3; 4 5 6", False), ("1 2; 3 4 5; 6 7 8", False),
                        ("-5 -5 5; 5 -5 5; 0 5 5; 0 0 15", True), ("-5,5 -5 5; 5 -5 5; 0 5 5", True)):
        teclear(p, "puntos", entrada)
        st = esperar_previa(p)
        A.reg(AR, f"puntos manuales «{entrada}»", st["previa_ok"] == ok and (ok or bool(st["mensaje"])),
              f"previa_ok={st['previa_ok']}; mensaje=«{st['mensaje']}»")
    cerrar_si_abierto()


def enter_deshacer_rehacer():
    p = abrir_y_elegir()
    if p is None:
        return None
    teclear(p, "espesor", "1 mm")
    st = esperar_previa(p)
    n0 = A.n_ops(v)
    t = time.perf_counter()
    QTest.keyClick(p.widgets["espesor"], Qt.Key_Return)
    A.esperar(400)
    for _ in range(200):
        if A.n_ops(v) > n0:
            break
        A.esperar(50)
    dt = time.perf_counter() - t
    vol = volumen()
    (cuerpo,) = v.doc.estado_final.cuerpos.values()
    A.reg(AR, "Enter en el campo acepta: un paso nuevo", A.n_ops(v) == n0 + 1 and st["previa_ok"],
          f"pasos {n0} → {A.n_ops(v)}; {dt:.2f} s")
    A.reg(AR, f"Aceptar tarda menos de {TOPE_S:.0f} s", dt < TOPE_S, f"{dt:.2f} s")
    A.reg(AR, "la red es una malla cerrada y más liviana que la caja",
          cuerpo.tipo == "malla" and cuerpo.forma.es_cerrada() and 0 < vol < VOL_CAJA,
          f"volumen {vol:.1f} de {VOL_CAJA:.1f}")
    A.deshacer(v)
    A.reg(AR, "deshacer vuelve a la caja", A.n_ops(v) == n0 and abs(volumen() - VOL_CAJA) < 1e-6, f"volumen={volumen():.1f}")
    v.acciones["rehacer"].trigger()
    A.esperar(400)
    A.reg(AR, "rehacer vuelve a la red con el mismo volumen", A.n_ops(v) == n0 + 1 and abs(volumen() - vol) < 1e-6 * vol,
          f"volumen={volumen():.1f}; antes {vol:.1f}")
    return vol


def guardar_reabrir(vol):
    ruta = Path(tempfile.mkdtemp(prefix="voronoi_3d_", dir=A.SALIDA)) / "red.omnicad"
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(ruta), ""))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(ruta), ""))
    v.acciones["guardar"].trigger()
    A.esperar(500)
    A.reg(AR, "Guardar crea el .omnicad", ruta.exists() and ruta.stat().st_size > 0, ruta)
    v.acciones["nuevo"].trigger()
    A.esperar(400)
    v.acciones["abrir"].trigger()
    A.esperar(900)
    cuerpos = list(v.doc.estado_final.cuerpos.values())
    vol2 = volumen() if len(cuerpos) == 1 else None
    A.reg(AR, "reabrir recalcula la misma red", vol2 is not None and abs(vol2 - vol) < 1e-6 * vol,
          f"cuerpos={len(cuerpos)}; volumen={vol2}; antes {vol:.1f}")
    return next((op for op in v.doc.operaciones if op.TIPO == "celosia" and op.patron == "voronoi"), None)


def ventana_chica(op):
    if op is None:
        A.reg(AR, "800×520: hay un paso de Voronoi para editar", False)
        return
    v.resize(800, 520)
    A.esperar(400)
    antes = A.cuerpos_resumen(v)
    v.editar_operacion(op.id)
    A.esperar(300)
    p = v.panel
    A.reg(AR, "800×520: editar el paso abre la tarjeta con sus valores",
          p is not None and p.valores.get("espesor") == op.p["espesor"], f"panel={p}")
    if p is None:
        return
    esperar_previa(p)
    marco = v.area.rect()
    for texto in ("Aceptar", "Cancelar"):
        b = boton(p, texto)
        rect = QRect(b.mapTo(v.area, QPoint(0, 0)), b.size())
        A.reg(AR, f"800×520: {texto} visible y dentro del lienzo", marco.contains(rect) and b.visibleRegion().contains(b.rect()),
              f"lienzo={marco}; botón={rect}")
    A.foto(v, "voronoi_3d_800")
    QTest.mouseClick(boton(p, "Cancelar"), Qt.LeftButton)
    A.esperar(300)
    A.reg(AR, "800×520: Cancelar cierra sin cambiar la pieza", v.panel is None and A.cuerpos_resumen(v) == antes)
    v.resize(1900, 1000)


def todo():
    teclear_espesor()
    cerrar_si_abierto()
    puntos_manuales()
    vol = enter_deshacer_rehacer()
    cerrar_si_abierto()
    if vol is not None:
        A.foto(v, "voronoi_3d")
        ventana_chica(guardar_reabrir(vol))


fallas = []
try:
    A.correr(AR, todo)
finally:
    A.reg("GENERAL", "ninguna excepción escapó de un slot de Qt", not A.ERRORES, f"{len(A.ERRORES)}: {A.ERRORES[:1]}")
    A.guardar_registro("voronoi_3d")
    fallas = [r for r in A.REGISTRO if not r["ok"]]
    print(f"\n=== {len(A.REGISTRO)} comprobaciones, {len(fallas)} con ✗ ===", flush=True)
    v.doc.modificado = False
    v.close()
sys.exit(1 if fallas else 0)
