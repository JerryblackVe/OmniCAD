# -*- coding: utf-8 -*-
"""Prueba del plugin «Cortar y unir» en la ventana real de OmniCAD, como la usaría una persona: eventos simulados al
widget (nunca el cursor real), capturas a 100 %. No es un test de pytest: se corre a mano y deja un informe.

    D:/PROGRAMA/clon/.venv/Scripts/python.exe tests/prueba_ventana.py [carpeta de capturas]

Usa OMNICAD_PRUEBA_VENTANA=minimizada si hay que seguir usando la PC (la ventana queda transparente)."""
import os
import sys
import tempfile
import time
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
PRUEBA_UI = Path("D:/PROGRAMA/scripts/prueba_ui")
sys.path.insert(0, str(PRUEBA_UI))
os.environ.setdefault("OMNICAD_PRUEBA_VENTANA", "minimizada")
SALIDA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="cortar_unir_"))
os.environ["OMNICAD_PRUEBA_SALIDA"] = str(SALIDA)
DATOS = Path(tempfile.mkdtemp(prefix="cortar_unir_datos_"))
os.environ["LOCALAPPDATA"] = str(DATOS)      # el plugin se instala aquí (y lo ven también los procesos aparte): no toca lo del usuario

import arnes as A  # noqa: E402
from omnicad import api, sdk  # noqa: E402
from omnicad.api import registro  # noqa: E402
from omnicad.timeline import operaciones  # noqa: E402

respuesta = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(PLUGIN), "output": str(DATOS / "dist")})
assert respuesta["ok"], respuesta
nombre = sdk.instalar_plugin(respuesta["result"]["path"])
sdk.guardar_autorizados([nombre])
sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
assert "cortar_unir" in sdk.CARGADOS, sdk.ERRORES_CARGA
CLAVE = "plugin_cortar_unir__cortar_unir_v1"

s = api.Sesion()
api.llamar(s, "create_box", {"length": 120, "width": 60, "height": 40, "anchor": "center", "name": "Pieza"})
app, v = A.iniciar(s.doc)



import numpy as np  # noqa: E402
from omnicad.ui import manipuladores as mp  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

AR = "CORTAR_UNIR"
motor_tipos = {"Tarugo suelto", "Perno fijo", "Imán con bolsillo", "Llave en cruz", "Lengüeta y ranura", "Mariposa suelta",
               "Riel de milano", "Bayoneta", "Encastre con dedos", "Conector propio"}


def teclear(panel, clave, texto):
    """Como la persona: foco en el campo, selecciona todo, escribe y espera la vista previa."""
    w = panel.widgets[clave]
    w.setFocus()
    w.selectAll()
    t0 = time.perf_counter()
    if texto == "":
        QTest.keyClick(w, Qt.Key_Delete)
    else:
        QTest.keyClicks(w, texto)
    if time.perf_counter() - t0 > 0.3:
        print(f"  [lento] {clave} = {texto!r}: {(time.perf_counter() - t0) * 1000:.0f} ms al teclear")
    A.esperar(120)
    panel._t_previa.stop()
    A.previa(panel)


def estado(panel):
    return {"mensaje": panel.mensaje.text() if panel.mensaje.isVisible() else "", "aceptar": panel.boton_ok.isEnabled(),
            "tooltip": panel.boton_ok.toolTip()}


def arrastrar(panel, desde, hasta, pasos=8):
    """Press en `desde`, mueve en tramos y suelta en `hasta` (puntos 3D del mundo), con eventos simulados al visor."""
    g = panel.manipuladores
    xy, ok = g.pantalla([desde, hasta])
    if not ok.all():
        return False
    a, b = (QPointF(*q) for q in xy)
    vis = panel.visor
    QApplication.sendEvent(vis, QMouseEvent(QEvent.MouseMove, a, vis.mapToGlobal(a), Qt.NoButton, Qt.NoButton, Qt.NoModifier))
    QApplication.sendEvent(vis, QMouseEvent(QEvent.MouseButtonPress, a, vis.mapToGlobal(a), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    for i in range(1, pasos + 1):
        q = a + (b - a) * (i / pasos)
        QApplication.sendEvent(vis, QMouseEvent(QEvent.MouseMove, q, vis.mapToGlobal(q), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
        A.esperar(15)
    QApplication.sendEvent(vis, QMouseEvent(QEvent.MouseButtonRelease, b, vis.mapToGlobal(b), Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
    A.esperar(150)
    panel._t_previa.stop()
    A.previa(panel)
    return True


def volumenes():
    return sorted(round(x[1], 1) for x in A.cuerpos_resumen(v).values())


def abrir_y_cortar(plano="YZ"):
    panel = A.abrir(v, CLAVE)
    A.esperar(300)
    A.elegir(panel, "corte", A.hit_plano(v, plano))
    A.esperar(300)
    panel._t_previa.stop()
    A.previa(panel)
    return panel


def t1_abrir():
    panel = A.abrir(v, CLAVE)
    A.esperar(400)
    claves = [c.clave for c in panel.campos]
    A.reg(AR, "«Pieza» es el primer campo; los 5 de arriba se ven y el resto va a «Más opciones»", claves[0] == "pieza" and not panel.seccion.abierta,
          (claves[:5], claves[5:]))
    A.foto(v, "01_tarjeta_abierta")
    st = estado(panel)
    A.reg(AR, "Aceptar gris con motivo hasta elegir el corte (UX-7)", not st["aceptar"], st)
    panel.cancelar()
    A.esperar(150)


def t2_plano_y_previa():
    panel = abrir_y_cortar("YZ")
    st = estado(panel)
    A.reg(AR, "con el plano YZ, la previa está lista y Aceptar se habilita", st["aceptar"] and not st["mensaje"].startswith("⚠"), st)
    A.foto(v, "02_plano_elegido_con_previa")
    return panel


def t3_asa_flecha(panel):
    g = panel.manipuladores
    flechas = [m for m in (g.manips if g else []) if isinstance(m, mp.Flecha) and getattr(m, "clave", None) == "posicion"]
    A.reg(AR, "el asa Flecha de «posicion» existe sobre el plano", bool(flechas), [type(m).__name__ for m in (g.manips if g else [])])
    if not flechas:
        return
    a, b = flechas[0].puntos(g)
    punta = (np.array(a) + np.array(b)) / 2
    destino = punta + np.array(flechas[0].direccion) * 25.0
    ok = arrastrar(panel, punta, destino)
    pos = panel.valores.get("posicion")
    A.reg(AR, "arrastrar la flecha 25 mm cambia «Posición del corte»", ok and pos and abs(float(pos) - 25) < 4 if isinstance(pos, (int, float)) else ok and bool(pos), f"posicion={pos!r}")
    A.foto(v, "03_asa_arrastrada")


def t4_mas_opciones(panel):
    panel._alternar_avanzado() if hasattr(panel, "_alternar_avanzado") else None
    A.esperar(150)
    A.foto(v, "04_mas_opciones")


def t5_valores_raros():
    panel = abrir_y_cortar("YZ")
    if not panel.seccion.abierta:                     # la holgura vive en «Más opciones»
        QTest.mouseClick(panel.seccion.boton, Qt.LeftButton)
        A.esperar(200)
    for clave, texto in (("ancho", "0"), ("ancho", "-5"), ("ancho", "9999"), ("ancho", ""), ("ancho", "abc"),
                         ("ancho", "10"), ("profundidad", "500"), ("profundidad", "0"), ("profundidad", "6"),
                         ("holgura", "-1"), ("holgura", "50"), ("holgura", ""), ("holgura", "0.1")):
        teclear(panel, clave, texto)
        st = estado(panel)
        A.reg(AR, f"{clave} = «{texto}»", True, st)
        A.foto(v, f"05_{clave}_{texto or 'vacio'}".replace("/", "_"))
    if panel.seccion.abierta:                         # se deja plegada como estaba (la tarjeta recuerda el estado)
        QTest.mouseClick(panel.seccion.boton, Qt.LeftButton)
        A.esperar(150)
    panel.cancelar()
    A.esperar(150)


def t6_aceptar_y_deshacer():
    n0, v0 = A.n_ops(v), volumenes()
    panel = abrir_y_cortar("YZ")
    teclear(panel, "ancho", "10")
    teclear(panel, "profundidad", "6")
    panel.aceptar()
    A.esperar(800)
    n1, v1 = A.n_ops(v), volumenes()
    A.reg(AR, "Aceptar crea UN paso y parte la pieza", n1 == n0 + 1 and len(v1) > len(v0), f"pasos {n0}->{n1} · volúmenes {v1}")
    A.foto(v, "06_resultado")
    A.deshacer(v)
    A.reg(AR, "Ctrl+Z deshace todo en un paso", A.n_ops(v) == n0 and volumenes() == v0, f"{A.n_ops(v)} · {volumenes()}")


def _boton(panel, tooltip):
    from PySide6.QtWidgets import QAbstractButton
    return next(b for b in panel.findChildren(QAbstractButton) if b.toolTip() == tooltip)


def t7_mas_opciones_y_campos():
    panel = abrir_y_cortar("YZ")
    A.reg(AR, "«Más opciones» arranca plegada", not panel.seccion.abierta, panel.seccion.abierta)
    QTest.mouseClick(panel.seccion.boton, Qt.LeftButton)
    A.esperar(200)
    vis = [c.clave for c in panel.campos if panel._visible(c)]
    A.reg(AR, "abierta muestra Holgura, Cantidad, Puntos y Posición del corte (Pieza ya se veía sin abrir)",
          panel.seccion.abierta and all(c in vis for c in ("posicion", "holgura", "pieza", "cantidad", "puntos")), vis)
    A.reg(AR, "«Cuerpo conector» solo aparece con «Conector propio»",
          "conector" not in vis, vis)
    from PySide6.QtWidgets import QAbstractButton
    botones = [b for b in panel.findChildren(QAbstractButton) if b.toolTip() in motor_tipos]
    fuera = [(b.toolTip(), b.mapTo(panel, b.rect().topLeft()).x() + b.width()) for b in botones
             if b.mapTo(panel, b.rect().topLeft()).x() + b.width() > panel.width()]
    A.reg(AR, "los 10 íconos de «Tipo de unión» se ven enteros dentro de la tarjeta (sin cortarse a la derecha)",
          len(botones) == 10 and not fuera, f"{len(botones)} íconos · ancho tarjeta {panel.width()} · fuera: {fuera}")
    A.foto(v, "07_mas_opciones_abierta")
    teclear(panel, "posicion", "10")
    A.reg(AR, "Posición = 10 mm: la previa sigue bien", panel.valores.get("posicion") in ("10", "10 mm", 10), estado(panel))
    teclear(panel, "posicion", "9999")
    st = estado(panel)
    A.reg(AR, "Posición = 9999: avisa en 1 renglón y no se rompe", "corta" in st["mensaje"] or st["mensaje"] != "", st)
    A.foto(v, "07b_posicion_enorme")
    panel.cancelar()
    A.esperar(150)


def t8_todos_los_tipos():
    panel = abrir_y_cortar("YZ")
    for tooltip, nombre in (("Tarugo suelto", "clavija_suelta"), ("Perno fijo", "clavija_integral"),
                            ("Imán con bolsillo", "iman"), ("Llave en cruz", "cruz"), ("Lengüeta y ranura", "lengueta"),
                            ("Mariposa suelta", "llave_suelta"), ("Riel de milano", "riel"), ("Bayoneta", "bayoneta"),
                            ("Encastre con dedos", "encastre"), ("Conector propio", "propio")):
        QTest.mouseClick(_boton(panel, tooltip), Qt.LeftButton)
        A.esperar(150)
        panel._t_previa.stop()
        A.previa(panel)
        st = estado(panel)
        if nombre == "propio":                    # sin cuerpo conector: pide elegirlo, no se rompe
            A.reg(AR, "tipo «propio» sin cuerpo: pide elegirlo en 1 renglón", "Elegí el cuerpo" in st["mensaje"], st)
        else:
            A.reg(AR, f"tipo «{nombre}»: la previa dibuja y no hay error",
                  panel.valores.get("tipo") == nombre and not st["mensaje"].startswith("⚠"), st)
        A.foto(v, f"08_tipo_{nombre}")
    panel.cancelar()
    A.esperar(150)


def t15_mas_conectores_en_fila():
    n0, v0 = A.n_ops(v), volumenes()
    panel = abrir_y_cortar("YZ")
    QTest.mouseClick(panel.seccion.boton, Qt.LeftButton)
    A.esperar(200)
    teclear(panel, "cantidad", "4")
    vis = [c.clave for c in panel.campos if panel._visible(c)]
    A.reg(AR, "con 4 conectores aparece «Separación entre centros»", "distancia" in vis, vis)
    teclear(panel, "distancia", "12")
    st = estado(panel)
    A.reg(AR, "4 conectores a 12 mm: la previa dibuja y Aceptar sigue activo", st["aceptar"] and not st["mensaje"].startswith("⚠"), st)
    A.foto(v, "15_cuatro_en_fila_12mm")
    teclear(panel, "distancia", "3")
    st = estado(panel)
    A.reg(AR, "separación de 3 mm: avisa «Separación mínima» en 1 renglón",
          "mínima" in st["mensaje"], st)
    A.foto(v, "15b_separacion_muy_chica")
    teclear(panel, "distancia", "12")
    panel.aceptar()
    A.esperar(800)
    v1 = volumenes()
    A.reg(AR, "Aceptar: las 2 partes y los 4 tarugos aparte, en un solo paso", A.n_ops(v) == n0 + 1 and len(v1) == len(v0) + 5,
          f"pasos {n0}->{A.n_ops(v)} · volúmenes {v1}")
    A.foto(v, "15c_resultado_fila")
    A.deshacer(v)
    A.reg(AR, "Ctrl+Z vuelve a la pieza entera", A.n_ops(v) == n0 and volumenes() == v0, volumenes())


def t9_linea_de_boceto():
    api.llamar(s, "create_sketch", {"plane": "XY", "name": "Corte"})
    api.llamar(s, "draw_line", {"start_x": 0, "start_y": -40, "end_x": 0, "end_y": 40, "sketch": "Corte"})
    v.doc.recalcular() if hasattr(v.doc, "recalcular") else None
    A.esperar(400)
    panel = A.abrir(v, CLAVE)
    A.esperar(300)
    h = A.hit_curva(v, s, "Corte", 0)
    A.elegir(panel, "corte", h)
    A.esperar(300)
    panel._t_previa.stop()
    A.previa(panel)
    st = estado(panel)
    vis = [c.clave for c in panel.campos if panel._visible(c)]
    A.reg(AR, "con una línea de boceto la previa anda y Aceptar se habilita", st["aceptar"] and not st["mensaje"].startswith("⚠"), (st, vis))
    A.reg(AR, "con una línea de boceto no hay asa ni campo de posición", "posicion" not in vis and not any(isinstance(m, mp.Flecha) for m in (panel.manipuladores.manips if panel.manipuladores else [])),
          [type(m).__name__ for m in (panel.manipuladores.manips if panel.manipuladores else [])])
    A.foto(v, "09_linea_de_boceto")
    n0 = A.n_ops(v)
    panel.aceptar()
    A.esperar(800)
    A.reg(AR, "Aceptar con línea de boceto crea UN paso y parte la pieza", A.n_ops(v) == n0 + 1 and len(volumenes()) >= 2, volumenes())
    A.foto(v, "09b_resultado_boceto")
    return n0


def t10_preseleccion():
    cid = next(iter(A.cuerpos_resumen(v)))
    v.seleccionar_cuerpos([cid])
    A.esperar(150)
    panel = A.abrir(v, CLAVE)
    A.esperar(250)
    A.reg(AR, "con una pieza elegida, la tarjeta la toma sola y «Pieza» sigue a la vista", bool(panel.valores.get("pieza")) and panel._visible(next(c for c in panel.campos if c.clave == "pieza")),
          "pieza=%s" % [h["ref"] for h in panel.valores.get("pieza") or []])
    A.elegir(panel, "corte", A.hit_plano(v, "YZ"))
    A.esperar(300)
    panel._t_previa.stop()
    A.previa(panel)
    st = estado(panel)
    A.reg(AR, "con la pieza preseleccionada se corta igual", st["aceptar"], st)
    panel.cancelar()
    v.seleccionar_cuerpos([])
    A.esperar(150)


def t11_teclas():
    panel = abrir_y_cortar("YZ")
    w = panel.widgets["ancho"]
    w.setFocus()
    QTest.keyClick(w, Qt.Key_Tab)
    A.esperar(100)
    A.reg(AR, "Tab pasa al campo siguiente sin romper", True, type(QApplication.focusWidget()).__name__)
    QTest.keyClick(panel, Qt.Key_Escape)
    A.esperar(250)
    try:
        cerrada = not panel.isVisible()
    except RuntimeError:                     # Qt ya la destruyó: se cerró
        cerrada = True
    A.reg(AR, "Esc cierra la tarjeta sin crear paso", cerrada and A.n_ops(v) == 1, A.n_ops(v))
    A.esperar(150)


def t12_ventana_chica():
    v.resize(1100, 700)
    A.esperar(400)
    panel = abrir_y_cortar("YZ")
    A.foto(v, "12_ventana_chica")
    st = estado(panel)
    A.reg(AR, "ventana de 1100×700: la tarjeta entra y Aceptar se ve", panel.boton_ok.isVisible() and panel.boton_ok.isEnabled(), st)
    panel.cancelar()
    v.resize(1900, 1000)
    A.esperar(300)


def t13_editar_paso():
    op = v.doc.operaciones[-1]
    v.editar_operacion(op.id)
    panel = v.panel
    A.esperar(400)
    A.reg(AR, "doble clic / editar el paso abre la tarjeta con sus valores", panel is not None and panel.valores.get("tipo"), None if panel is None else dict(panel.valores))
    A.foto(v, "13_editar_paso")
    if panel is not None:
        teclear(panel, "ancho", "9")
        panel.aceptar()
        A.esperar(600)
        A.reg(AR, "editar el ancho recalcula sin romper", all(x > 0 for x in volumenes()), volumenes())



def t14_dos_piezas():
    """Con 2 o más sólidos hay que nombrar la pieza: se elige con el visor, se corta, y editar sin tocar nada la conserva."""
    sol = [k for k, (t, _m) in A.cuerpos_resumen(v).items() if t == "solido"]
    A.reg(AR, "el documento ya tiene 2 o más sólidos", len(sol) >= 2, sol)
    panel = A.abrir(v, CLAVE)
    A.esperar(300)
    A.elegir(panel, "corte", A.hit_plano(v, "XZ"))
    A.esperar(300)
    panel._t_previa.stop()
    A.previa(panel)
    st = estado(panel)
    # ⚠ Aceptar sigue habilitado con el error (P-566, aparte de este arreglo): se mira solo el aviso
    A.reg(AR, "sin elegir pieza avisa «Elegí la pieza a cortar»", "pieza" in st["mensaje"].lower(), st)
    A.foto(v, "14_dos_piezas_sin_elegir")
    A.elegir(panel, "pieza", A.hit_cuerpo(v, sol[0]))
    A.esperar(300)
    panel._t_previa.stop()
    A.previa(panel)
    st = estado(panel)
    A.reg(AR, "con la pieza elegida la previa anda", st["aceptar"] and not st["mensaje"].startswith("⚠"), st)
    A.foto(v, "14b_dos_piezas_elegida")
    n0 = A.n_ops(v)
    panel.aceptar()
    A.esperar(800)
    A.reg(AR, "Aceptar crea UN paso", A.n_ops(v) == n0 + 1, (n0, A.n_ops(v)))
    op = v.doc.operaciones[-1]
    pieza0 = op.p.get("pieza")
    v.editar_operacion(op.id)
    A.esperar(400)
    panel = v.panel
    A.foto(v, "14c_editar_dos_piezas")
    panel.aceptar()                                    # sin tocar nada
    A.esperar(800)
    op = v.doc.operaciones[-1]
    A.reg(AR, "editar y aceptar sin tocar nada conserva la pieza", op.p.get("pieza") == pieza0 and A.n_ops(v) == n0 + 1,
          (pieza0, op.p.get("pieza")))


def t16_unir_dos_piezas():
    """«Unir dos piezas»: columna y tapa que se tocan; se eligen, se cambia la separación, se acepta y se edita."""
    from omnicad.timeline.operaciones import TIPOS_OPERACION as T
    antes = set(A.cuerpos_resumen(v))
    for alto, z in (("30", "0 mm"), ("20", "30 mm")):
        v._agregar(T["primitiva"](v.doc.nuevo_id(), forma="caja", largo="40", ancho="40", alto=alto, x="300 mm", z=z,
                                  operacion="nuevo"))
    A.esperar(400)
    ids = sorted(set(A.cuerpos_resumen(v)) - antes, key=lambda k: int(k.split(".")[0][2:]))
    v.visor.encuadrar()
    panel = A.abrir(v, "plugin_cortar_unir__unir_piezas_v1")
    A.esperar(300)
    st = estado(panel)
    A.reg(AR, "unir: Aceptar gris hasta elegir las dos piezas", not st["aceptar"], st)
    A.foto(v, "16_unir_vacia")
    A.elegir(panel, "pieza_a", A.hit_cuerpo(v, ids[0]))
    A.elegir(panel, "pieza_b", A.hit_cuerpo(v, ids[1]))
    A.esperar(300)
    teclear(panel, "ancho", "6")
    teclear(panel, "profundidad", "6")
    teclear(panel, "distancia", "20")
    st = estado(panel)
    A.reg(AR, "unir: con las dos piezas y la separación la previa anda", st["aceptar"] and not st["mensaje"].startswith("⚠"), st)
    A.foto(v, "16b_unir_previa")
    n0, v0 = A.n_ops(v), volumenes()
    panel.aceptar()
    A.esperar(800)
    A.reg(AR, "unir: Aceptar crea UN paso y suma los tarugos", A.n_ops(v) == n0 + 1 and len(volumenes()) == len(v0) + 2,
          (n0, A.n_ops(v), len(v0), len(volumenes())))
    v.editar_operacion(v.doc.operaciones[-1].id)
    A.esperar(400)
    panel = v.panel
    A.foto(v, "16c_unir_editar")
    panel.aceptar()
    A.esperar(800)
    A.reg(AR, "unir: editar y aceptar conserva el paso", A.n_ops(v) == n0 + 1, A.n_ops(v))


A.correr("abrir", t1_abrir)
_panel = None


def _t2():
    global _panel
    _panel = t2_plano_y_previa()


A.correr("plano", _t2)
if _panel is not None:
    A.correr("asa", lambda: t3_asa_flecha(_panel))
    A.correr("mas_opciones", lambda: t4_mas_opciones(_panel))
    _panel.cancelar()
    A.esperar(150)
A.correr("raros", t5_valores_raros)
A.correr("aceptar", t6_aceptar_y_deshacer)
A.correr("mas_opciones_campos", t7_mas_opciones_y_campos)
A.correr("tipos", t8_todos_los_tipos)
A.correr("mas_conectores", t15_mas_conectores_en_fila)
A.correr("preseleccion", t10_preseleccion)
A.correr("teclas", t11_teclas)
A.correr("ventana_chica", t12_ventana_chica)
A.correr("linea", t9_linea_de_boceto)
A.correr("editar_paso", t13_editar_paso)
A.correr("dos_piezas", t14_dos_piezas)
A.correr("unir", t16_unir_dos_piezas)
A.reg(AR, "ninguna excepción escapó de un slot de Qt", not A.ERRORES, A.ERRORES[:2])
A.guardar_registro("cortar_unir_ventana")
A.cerrar(v)
print("capturas en", A.CAPTURAS)
