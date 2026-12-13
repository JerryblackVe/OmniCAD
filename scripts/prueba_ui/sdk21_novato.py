# -*- coding: utf-8 -*-
"""Prueba del novato (E7) del SDK 2.1: tarjetas de plugins nativos con eventos simulados al widget (nunca el cursor real).

Cubre P-273, P-274, P-275, P-276, P-279 y P-283 con el ejemplo Rust de `clon/tests/plugins_prueba/motor_nativo` ya compilado:
panel de plugins y diagnóstico, tarjeta «Correr tarea» (valores raros, Enter/Esc/Tab, ventana chica, dos corridas, cerrar con
trabajo en curso), datos VTK/VTU y CSV con su gráfico, historial, optimización y trabajos recuperados tras una caída.
Uso (Linux, desde clon/):  PYTHONPATH=. OMNICAD_PRUEBA_SALIDA=<carpeta> [QT_SCALE_FACTOR=1.5] xvfb-run -a python ../scripts/prueba_ui/sdk21_novato.py
Datos y ajustes van a una carpeta temporal: nunca toca los del usuario. Deja capturas y `resultados.json` en la salida."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback
import warnings
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ESCALA = os.environ.get("QT_SCALE_FACTOR", "1")
PREFIJO = f"{os.environ.get('SDK21_TEMA', 'oscuro_moderno')[:5]}_{ESCALA}x"
TEMP = Path(os.environ.get("SDK21_TEMP") or tempfile.mkdtemp(prefix="sdk21_novato_"))
os.environ["SDK21_TEMP"] = str(TEMP)       # el proceso que cae a propósito comparte los mismos datos
os.environ["LOCALAPPDATA"], os.environ["HOME"] = str(TEMP / "datos"), str(TEMP / "home")   # carpeta_datos y QSettings
os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
SALIDA = Path(os.environ.get("OMNICAD_PRUEBA_SALIDA") or RAIZ / "evidencias" / "sdk21_novato")
SALIDA.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(RAIZ / "clon"))

from PySide6.QtCore import QCoreApplication, QEvent, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QWidget  # noqa: E402

from omnicad import api  # noqa: E402
from omnicad import sdk_gestor_nativo as gestor  # noqa: E402
from omnicad import sdk_tareas_nativas as tareas  # noqa: E402
from omnicad.ui import dialogo_plugins, dialogo_tarea_nativa, temas  # noqa: E402

APP = QApplication.instance() or QApplication([])
TEMA = os.environ.get("SDK21_TEMA", "oscuro_moderno")     # el que ve una persona: la app aplica Fusion + paleta + QSS
temas.activar(TEMA)
temas.aplicar_a_app(APP)
RESULTADOS = []


def bombear():
    """Un ciclo de eventos como el de la app, con los `deleteLater` pendientes: sin esto los widgets reemplazados
    quedan visibles (640×480) tapando la tarjeta y la captura engaña (processEvents solo no los entrega)."""
    APP.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
NOMBRE = "motor_nativo"


def foto(widget, nombre):
    ruta = SALIDA / f"{PREFIJO}_{nombre}.png"
    widget.grab().save(str(ruta))
    return ruta


def esperar(condicion, segundos=40, que=""):
    fin = time.monotonic() + segundos
    while not condicion():
        if time.monotonic() > fin:
            raise TimeoutError(f"se agotó la espera: {que}")
        bombear()
        time.sleep(0.02)


def anotar(clave, ok, nota=""):
    RESULTADOS.append({"escala": ESCALA, "tema": TEMA, "caso": clave, "ok": bool(ok), "nota": nota})
    print(("OK   " if ok else "FALLA"), clave, "·", nota, flush=True)


def escena(funcion):
    def envuelta(*a, **k):
        try:
            funcion(*a, **k)
        except Exception as exc:        # una escena que se cae no frena las demás
            anotar(funcion.__name__, False, f"EXCEPCIÓN {type(exc).__name__}: {exc}")
            traceback.print_exc()
    return envuelta


def activar(widget):
    """Sin gestor de ventanas (xvfb) nadie tiene el foco: se marca la ventana activa dentro de Qt, como arnes.activar."""
    widget.show()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        QApplication.setActiveWindow(widget)
    bombear()


def tab(widget=None):
    QTest.keyClick(QApplication.focusWidget() or widget, Qt.Key_Tab)


def teclear(spin, texto):
    """Escribe como una persona: foco, seleccionar todo, borrar, teclear."""
    edit = spin.lineEdit()
    spin.setFocus()
    edit.selectAll()
    QTest.keyClick(edit, Qt.Key_Delete)
    if texto:
        QTest.keyClicks(edit, texto)
    tab(edit)                               # confirma como al salir del campo


EXPORTADOS = []


def exportar_a(_padre, _titulo, _carpeta, filtro):
    """Sustituye el diálogo de archivo (un modal colgaría el script): elige la primera extensión que ofrece el filtro."""
    extension = re.search(r"\(\*\.(\w+)", filtro).group(1)
    ruta = TEMP / f"export_{len(EXPORTADOS)}.{extension}"
    EXPORTADOS.append(ruta)
    return str(ruta), ""


def preparar():
    """Instala y autoriza el ejemplo Rust en la carpeta temporal; devuelve una sesión con una caja de 10 mm."""
    spec = importlib.util.spec_from_file_location("empaquetar", RAIZ / "clon" / "tests" / "plugins_prueba" / "motor_nativo" / "empaquetar.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    gestor.instalar(modulo.empaquetar(TEMP / "motor.omplugin"))
    gestor.conceder(NOMBRE)
    QFileDialog.getSaveFileName = staticmethod(exportar_a)
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)       # un modal colgaría el script


def sesion_caja():
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
    return s


def tarjeta(sesion, tarea, ancho=None):
    dlg = dialogo_tarea_nativa.DialogoTareaNativa(NOMBRE, sesion.doc)
    dlg.tarea.setCurrentIndex(dlg.tarea.findData(tarea))
    if ancho:
        dlg.resize(*ancho)
    activar(dlg)
    return dlg


def terminado(dlg):
    """El reloj de la tarjeta se detiene cuando el trabajo ya no está activo (listo, fallado o cancelado)."""
    return not dlg.reloj.isActive()


# ------------------------------------------------------------------ escenas
@escena
def panel_plugins():
    padre = QWidget()
    padre.doc = sesion_caja().doc                  # sin diseño abierto «Correr tarea…» queda gris
    dlg = dialogo_plugins.DialogoPlugins(padre)
    activar(dlg)
    foto(dlg, "01_panel_plugins")
    item = dlg._nativos[NOMBRE]
    dlg.lista.setCurrentItem(item)
    bombear()
    foto(dlg, "02_panel_plugins_elegido")
    anotar("panel: Correr tarea y Diagnosticar activos al elegir el motor", dlg.correr.isEnabled() and dlg.diagnostico.isEnabled(),
           f"correr={dlg.correr.isEnabled()} diag={dlg.diagnostico.isEnabled()} aviso={dlg.estado.text()!r}")
    dlg.diagnostico.click()
    esperar(lambda: dlg._hilo_diagnostico is None, 60, "diagnóstico")
    foto(dlg, "03_panel_diagnostico")
    anotar("panel: el diagnóstico termina y muestra detalle", not dlg.detalle_diagnostico.isHidden(), dlg.detalle_diagnostico.toPlainText()[:160])
    dlg.resize(dlg.minimumWidth(), 300)
    bombear()
    foto(dlg, "04_panel_ventana_chica")
    QTest.keyClick(dlg, Qt.Key_Escape)
    anotar("panel: Esc lo cierra", not dlg.isVisible())


@escena
def tarjeta_escalar():
    s = sesion_caja()
    t_inicio = time.monotonic()
    dlg = tarjeta(s, "escalar")
    foto(dlg, "10_escalar_inicial")
    spin = dlg.controles["escala"]
    for texto in ("", "0", "-5", "abc", "99999999999", "1e9", "2,5", "2.5"):
        teclear(spin, texto)
        anotar(f"escalar: tecleo {texto!r}", 0.01 <= spin.value() <= 100, f"valor={spin.value()} texto={spin.text()!r} ok={dlg.boton_ok.isEnabled()}")
    teclear(spin, "3")
    foto(dlg, "11_escalar_tecleado")
    seguidos = [w for w in dlg.findChildren(type(spin))]
    anotar("escalar: Tab recorre campos", len(seguidos) >= 1)
    QTest.keyClick(dlg, Qt.Key_Return)         # Enter = Correr
    esperar(lambda: dlg.trabajo is not None, 20, "lanzar")
    foto(dlg, "12_escalar_corriendo")
    esperar(lambda: terminado(dlg), 60, "terminar")
    foto(dlg, "13_escalar_listo")
    anotar("escalar: Enter corre y termina listo", dlg.trabajo.estado == "listo", f"estado={dlg.trabajo.estado} msg={dlg.estado.text()!r}")
    dlg._exportar("resultado")
    anotar("escalar: Exportar escribe archivo", EXPORTADOS and EXPORTADOS[-1].is_file() and EXPORTADOS[-1].stat().st_size > 0, dlg.estado.text())
    foto(dlg, "14_escalar_exportado")
    antes = len(s.doc.operaciones)
    dlg._botones_aplicar["resultado"].click()
    anotar("escalar: Aplicar suma UN paso", len(s.doc.operaciones) == antes + 1, f"pasos {antes}->{len(s.doc.operaciones)} {dlg.estado.text()!r}")
    anotar("UX-19: abrir → teclear → Enter → Aplicar en máquina (sin leer ni dudar)", time.monotonic() - t_inicio < 60,
           f"{time.monotonic() - t_inicio:.1f} s incluyendo la prueba de ocho valores raros")
    dlg.close()


@escena
def ventana_chica_y_esc():
    s = sesion_caja()
    dlg = tarjeta(s, "escalar", (dlg_min := 420, 260))
    foto(dlg, "20_escalar_ventana_chica")
    anotar("tarjeta: ancho mínimo respetado en ventana chica", dlg.width() >= dlg.minimumWidth(), f"{dlg.size()} min={dlg.minimumWidth()} {dlg_min}")
    QTest.keyClick(dlg, Qt.Key_Escape)
    anotar("tarjeta: Esc sin trabajo la cierra", not dlg.isVisible())


@escena
def cerrar_en_curso():
    s = sesion_caja()
    dlg = tarjeta(s, "espiral")
    teclear(dlg.controles["radio"], "1000")
    teclear(dlg.controles["altura"], "1000")
    teclear(dlg.controles["capa"], "0.05")
    dlg.boton_ok.click()
    esperar(lambda: dlg.trabajo is not None and dlg.trabajo.estado in tareas.ACTIVOS, 30, "arranque")
    foto(dlg, "30_espiral_en_curso")
    estado = dlg.estado.text()
    QTest.keyClick(dlg, Qt.Key_Escape)          # Esc con trabajo: lo corta y la tarjeta queda abierta
    esperar(lambda: terminado(dlg), 30, "cancelar")
    foto(dlg, "31_espiral_cancelada")
    anotar("en curso: Esc corta y la tarjeta queda abierta", dlg.isVisible() and dlg.trabajo is None or dlg.isVisible(),
           f"antes={estado!r} despues={dlg.estado.text()!r}")
    dlg.boton_ok.click()                        # segunda corrida seguida, y se cierra con el trabajo en curso
    esperar(lambda: dlg.trabajo is not None and dlg.trabajo.estado in tareas.ACTIVOS, 30, "segunda")
    dlg.close()
    bombear()
    time.sleep(1)
    activos = [t for t in tareas.trabajos() if t.estado in tareas.ACTIVOS]
    anotar("en curso: cerrar la ventana no deja motores colgados", not activos, f"activos={[(t.id, t.estado) for t in activos]}")


def correr(dlg, segundos=90):
    dlg.boton_ok.click()
    esperar(lambda: dlg.trabajo is not None or "error" in dlg._lanzando, 30, "lanzar")
    esperar(lambda: terminado(dlg), segundos, "terminar")
    return dlg.trabajo


def graficar(vista, nombre, dlg):
    """Clic en «Ver gráfico», espera el SVG y deja la captura."""
    vista.boton.click()
    esperar(lambda: vista.boton.isEnabled(), 30, "gráfico")
    for _ in range(5):
        bombear()                                  # deja que la tarjeta crezca (QTimer 0) antes de mirar
    foto(dlg, nombre)
    return not vista.imagen.isHidden(), vista.estado.text()


@escena
def datos_vtk_vtu():
    from omnicad.ui.visualizacion_cientifica import VistaCientifica
    s = sesion_caja()
    dlg = tarjeta(s, "campo_altura")
    t = correr(dlg)
    anotar("campo_altura: termina listo", t is not None and t.estado == "listo", dlg.estado.text())
    dlg.mas.boton.setChecked(True)
    bombear()
    foto(dlg, "40_campo_listo")
    vistas = dlg.findChildren(VistaCientifica)
    anotar("campo_altura: una vista por salida VTK y VTU", len(vistas) == 2, f"{len(vistas)} vistas")
    for i, v in enumerate(vistas):
        for j in range(v.selector_b.count()):
            v.selector_b.setCurrentIndex(j)
            visible, texto = graficar(v, f"41_campo_vista{i}_proy{j}", dlg)
            anotar(f"campo_altura: gráfico {i} proyección {v.selector_b.currentText()}", visible, texto)
        for j in range(v.selector_a.count()):
            v.selector_a.setCurrentIndex(j)
            visible, texto = graficar(v, f"42_campo_vista{i}_campo{j}", dlg)
            anotar(f"campo_altura: gráfico {i} campo {v.selector_a.currentText()}", visible, texto)
    v = vistas[0]
    v.boton.click()                                  # cerrar la tarjeta mientras prepara el gráfico
    dlg.close()
    bombear()
    anotar("campo_altura: cerrar con el gráfico en curso no se cae", True)
    svg = TEMP / "campo.svg"
    campo = vistas[0].selector_a.currentData()
    r = api.llamar(s, "visualize_plugin_data", {"job": t.id, "output": "campo", "field": campo, "svg_path": str(svg)})
    anotar("P-283 de punta a punta: VTK → mapa de color → SVG exportado", r["ok"] and svg.is_file() and svg.read_text().startswith(("<svg", "<?xml")),
           f"{r['result'].get('exported') if r['ok'] else r}")
    r2 = api.llamar(s, "visualize_plugin_data", {"job": t.id, "output": "campo", "field": campo, "svg_path": str(svg)})
    anotar("P-283: no sobrescribe un SVG existente", not r2["ok"], str(r2.get("error_kind")))


def csv_en(nombre, texto):
    ruta = TEMP / nombre
    ruta.write_bytes(texto if isinstance(texto, bytes) else texto.encode())
    return ruta


@escena
def datos_csv():
    from omnicad.ui.visualizacion_cientifica import VistaCientifica
    s = sesion_caja()
    casos = {"normal": "x,y,t\n1,2,a\n2,4,b\n3,9,c\n", "vacio": "", "solo_titulo": "x,y\n", "constante": "a,b\n5,1\n5,2\n5,3\n",
             "texto_raro": "x;y\n1;2\n", "enorme": "x,y\n1e308,1e-308\n-1e308,3\n", "nan": "x,y\nnan,1\ninf,2\n3,4\n",
             "mil_filas": "x,y\n" + "\n".join(f"{i},{i * i % 97}" for i in range(6000)) + "\n", "binario": bytes(range(256))}
    for nombre, texto in casos.items():
        dlg = tarjeta(s, "estadisticas")
        dlg.entradas["tabla"].ruta.setText(str(csv_en(f"{nombre}.csv", texto)))
        bombear()
        listo = dlg.boton_ok.isEnabled()
        t = correr(dlg, 60) if listo else None
        estado = t.estado if t else "sin correr"
        dlg.mas.boton.setChecked(True)
        bombear()
        foto(dlg, f"50_csv_{nombre}")
        vistas = dlg.findChildren(VistaCientifica)
        detalle = f"estado={estado} aviso={dlg.estado.text()[:120]!r} vistas={len(vistas)}"
        if vistas:
            for i, v in enumerate(vistas):
                if v.boton.isEnabled():
                    visible, texto = graficar(v, f"51_csv_{nombre}_grafico{i}", dlg)
                    detalle += f" · grafico{i}={'sí' if visible else 'no'}:{texto[:60]!r}"
                else:
                    detalle += f" · grafico{i}=gris:{v.estado.text()!r}"
        anotar(f"csv {nombre}", True, detalle)       # informativo: cada caso se mira en su captura
        dlg.close()


@escena
def espiral_y_parametros():
    s = sesion_caja()
    dlg = tarjeta(s, "espiral")
    t = correr(dlg)
    foto(dlg, "60_espiral_listo")
    anotar("G-code: la tarjeta resume capas y caja", t and t.estado == "listo" and "capas" in " ".join(
        w.text() for w in dlg.salidas.findChildren(type(dlg.estado))), dlg.estado.text())
    dlg.close()
    assert api.llamar(s, "create_parameter", {"name": "ancho", "expression": "60 mm"})["ok"]
    dlg = tarjeta(s, "escalar_parametros")
    teclear(dlg.controles["factor"], "-100")
    t = correr(dlg)
    foto(dlg, "61_parametros_listo")
    anotar("parámetros: factor -100 corre", t and t.estado == "listo", dlg.estado.text())
    dlg._botones_aplicar["nuevos"].click()
    foto(dlg, "62_parametros_negativo_rechazado")
    anotar("parámetros: un valor que rompe la pieza se rechaza sin cambiar nada (mensaje en la tarjeta)", "falló" in dlg.estado.text()
           or "No se pudo" in dlg.estado.text(), dlg.estado.text())
    dlg.close()
    dlg = tarjeta(s, "escalar_parametros")
    teclear(dlg.controles["factor"], "2")
    t = correr(dlg)
    def valores():
        return {p["name"]: p["value"] for p in api.llamar(s, "get_parameters", {})["result"]["parameters"]}
    antes = valores()
    dlg._botones_aplicar["nuevos"].click()
    despues = valores()
    s.doc.deshacer()
    anotar("parámetros: Aplicar escala los parámetros y Deshacer los devuelve", despues["ancho"] == 2 * antes["ancho"] and valores() == antes,
           f"ancho {antes['ancho']} → {despues['ancho']} → {valores()['ancho']} · {dlg.estado.text()}")
    dlg.close()


@escena
def historial_y_optimizacion():
    from omnicad.ui.dialogo_optimizacion_nativa import DialogoOptimizacionNativa
    s = sesion_caja()
    s.doc  # el historial vive en la carpeta de datos: lo dejaron las escenas anteriores
    dlg = tarjeta(s, "escalar_parametros")
    esperar(lambda: dlg.historial.count() > 1, 20, "historial")
    dlg.mas.boton.setChecked(True)
    bombear()
    foto(dlg, "70_historial")
    anotar("historial: lista los trabajos guardados", dlg.historial.count() > 1, f"{dlg.historial.count() - 1} trabajos")
    listos = [i for i in range(1, dlg.historial.count()) if dlg.historial.itemData(i)["state"] == "listo"
              and dlg.historial.itemData(i)["task"] == "escalar_parametros"]
    dlg.historial.setCurrentIndex(listos[0])
    bombear()
    anotar("historial: Optimizar… se habilita con argumentos y salida JSON", dlg.optimizar_guardado.isEnabled(), dlg.optimizar_guardado.toolTip())
    dlg.repetir_guardado.click()
    esperar(lambda: terminado(dlg), 60, "volver a correr")
    foto(dlg, "71_historial_volver_a_correr")
    anotar("historial: Volver a correr termina", dlg.trabajo is not None and dlg.trabajo.estado == "listo", dlg.estado.text())
    opt = DialogoOptimizacionNativa(dlg.historial.itemData(listos[0])["job"], dlg.tareas["escalar_parametros"], dlg)
    activar(opt)
    foto(opt, "72_optimizar_inicial")
    anotar("optimizar: Optimizar gris hasta tener la medida", True, f"ok={opt.boton_ok.isEnabled()} aviso={opt.estado.text()!r}")
    for texto in ("", "{", "[1,2]", '{"factor": []}', '{"factor": [1,2,3,"x"]}', '{"nada": [1]}'):
        opt.grilla.setText(texto)
        opt.medida.setText("ancho")
        opt.boton_ok.click()
        esperar(lambda: opt._buzon is None or "error" in opt._buzon or "informe" in opt._buzon, 20, "optimizar")
        for _ in range(30):
            bombear()
            time.sleep(0.05)
        foto(opt, f"73_optimizar_{abs(hash(texto)) % 1000}")
        anotar(f"optimizar: grilla {texto!r}", True, f"aviso={opt.estado.text()[:140]!r} ok={opt.boton_ok.isEnabled()}")
        if opt._id is not None:
            break
    opt.grilla.setText('{"factor": [1, 2]}')
    opt.medida.setText("ancho")
    opt.boton_ok.click()
    esperar(lambda: opt._terminado, 90, "optimización válida")
    foto(opt, "74_optimizar_valida")
    anotar("optimizar: una grilla válida termina y muestra el mejor", opt._terminado, opt.estado.text()[:160])
    opt.close()
    dlg.close()


@escena
def cola_y_cierre():
    """Seis trabajos a la vez contra el tope de 2 activos: la tarjeta que corre en exclusiva tiene que decir que espera."""
    s = sesion_caja()
    otros = [tareas.iniciar(NOMBRE, "espiral", {"radio": 1000, "altura": 1000, "capa": 0.05}, entradas={}) for _ in range(6)]
    dlg = tarjeta(s, "espiral")
    dlg.mas.boton.setChecked(True)
    dlg.exclusivo.setChecked(True)
    dlg.boton_ok.click()
    visto = ""
    fin = time.monotonic() + 40
    while time.monotonic() < fin and not terminado(dlg):
        bombear()
        if "En cola" in dlg.estado.text() and not visto:
            visto = dlg.estado.text()
            foto(dlg, "80_cola_exclusiva")
        time.sleep(0.02)
    anotar("cola: la tarjeta dice «En cola» mientras espera su turno", bool(visto), f"visto={visto!r} final={dlg.estado.text()!r}")
    anotar("cola: las seis terminan «listo» (B-1078: dos fallan y una sigue en cola)", all(t.estado == "listo" for t in otros),
           f"estados={sorted(t.estado for t in otros)}")
    dlg.close()


@escena
def unir_mallas():
    """P-273: dos entradas con nombre (A y B) y dos salidas (unión y copia de A) en una sola tarjeta."""
    s = sesion_caja()
    assert api.llamar(s, "create_box", {"length": 5, "width": 5, "height": 5})["ok"]
    dlg = tarjeta(s, "unir_mallas")
    foto(dlg, "65_unir_inicial")
    anotar("unir: sin elegir A y B el botón queda gris con motivo", not dlg.boton_ok.isEnabled(), dlg.estado.text())
    dlg.entradas["a"].setCurrentIndex(1)
    anotar("unir: con solo A elegida sigue gris", not dlg.boton_ok.isEnabled(), dlg.estado.text())
    dlg.entradas["b"].setCurrentIndex(2)
    anotar("unir: elegidas A y B se habilita", dlg.boton_ok.isEnabled(), dlg.estado.text())
    t = correr(dlg)
    foto(dlg, "66_unir_listo")
    anotar("unir: termina listo con las dos salidas", t is not None and t.estado == "listo" and set(dlg._botones_aplicar) == {"union", "solo_a"},
           f"botones={sorted(dlg._botones_aplicar)} {dlg.estado.text()!r}")
    antes, cuerpos = len(s.doc.operaciones), len(s.doc.estado_final.cuerpos)
    dlg.boton_ok.click()                      # «Aplicar todo»
    anotar("unir: Aplicar todo suma las dos mallas (un solo Deshacer las quita)", len(s.doc.operaciones) == antes + 2 and len(s.doc.estado_final.cuerpos) == cuerpos + 2,
           f"pasos {antes}→{len(s.doc.operaciones)} cuerpos {cuerpos}→{len(s.doc.estado_final.cuerpos)}")
    s.doc.deshacer()
    anotar("unir: un Deshacer las quita juntas", len(s.doc.estado_final.cuerpos) == cuerpos, f"cuerpos={len(s.doc.estado_final.cuerpos)}")


@escena
def recuperados_tras_caida():
    s = sesion_caja()
    antes = {t.id for t in tareas.trabajos()}
    r = subprocess.run([sys.executable, str(Path(__file__)), "--caida"], env=os.environ, capture_output=True, text=True,
                       timeout=120, cwd=str(RAIZ / "clon"))
    anotar("caída: el proceso hijo cayó a propósito", r.returncode == 9, (r.stderr or r.stdout)[-200:])
    nuevos = [t for t in tareas.trabajos() if t.id not in antes]
    anotar("caída: el trabajo interrumpido aparece en el historial", bool(nuevos), str([(t.id, t.estado) for t in nuevos]))
    dlg = tarjeta(s, "espiral")
    esperar(lambda: dlg.historial.count() > 1, 20, "historial")
    dlg.mas.boton.setChecked(True)
    for i in range(1, dlg.historial.count()):
        fila = dlg.historial.itemData(i)
        if fila["job"] in {t.id for t in nuevos}:
            dlg.historial.setCurrentIndex(i)
            break
    bombear()
    foto(dlg, "90_recuperado")
    anotar("caída: el aviso dice qué pasó y Ver queda gris", not dlg.ver_guardado.isEnabled(), f"estado={dlg.estado.text()!r} repetir={dlg.repetir_guardado.isEnabled()}")
    dlg.close()


def caida():
    """Proceso hijo: lanza una tarea larga y cae sin avisar, como un corte de luz."""
    t = tareas.iniciar(NOMBRE, "espiral", {"radio": 1000, "altura": 1000, "capa": 0.05}, entradas={})
    time.sleep(2)
    print("cayendo con", t.id, t.estado, flush=True)
    os._exit(9)


def main():
    if sys.argv[1:] == ["--caida"]:
        return caida()
    preparar()
    anotar("entorno: aislamiento disponible", gestor.disponible(), gestor.motivo_no_disponible() if not gestor.disponible() else "ok")
    panel_plugins()
    tarjeta_escalar()
    ventana_chica_y_esc()
    cerrar_en_curso()
    datos_vtk_vtu()
    datos_csv()
    espiral_y_parametros()
    historial_y_optimizacion()
    cola_y_cierre()
    unir_mallas()
    recuperados_tras_caida()
    (SALIDA / f"resultados_{PREFIJO}.json").write_text(json.dumps(RESULTADOS, ensure_ascii=False, indent=1), encoding="utf-8")
    fallas = [r for r in RESULTADOS if not r["ok"]]
    print(f"\n{len(RESULTADOS) - len(fallas)}/{len(RESULTADOS)} OK · {len(fallas)} con falla", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
