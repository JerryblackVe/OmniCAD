# -*- coding: utf-8 -*-
"""Mide Extruir › Unir como lo hace una persona (ventana real): previa, Aceptar y las trabas de la ventana (B-1045, B-972).

    clon/.venv/Scripts/python.exe scripts/medir_unir.py "ruta/paleta lucia.omnicad" [--boceto Boceto4] [--mm 2]
    clon/.venv/bin/python scripts/medir_unir.py --sintetico          # sin proyecto: placa agujereada

Trabaja sobre una copia: el proyecto no se toca. Imprime el informe y lo deja en `medir_unir_<fecha>.txt` en la carpeta temporal.
Las trabas se miden con un pulso de 10 ms; si la ventana no late en `TRABA_S`, `faulthandler` (un hilo de C: funciona
aunque otro hilo retenga el GIL) escribe la pila de todos los hilos."""
import argparse
import faulthandler
import gc
import os
import shutil
import sys
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clon"))

TRABA_S = 0.35            # desde acá se vuelca la pila
ANOTAR_MS = 100           # trabas que se listan


def argumentos():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("proyecto", nargs="?")
    p.add_argument("--boceto", default="Boceto4")
    p.add_argument("--mm", default="2")
    p.add_argument("--sintetico", action="store_true", help="arma una placa agujereada y la usa en vez de un proyecto")
    a = p.parse_args()
    if not a.proyecto and not a.sintetico:
        p.error("falta el proyecto (o --sintetico)")
    return a


def sintetico(ruta, agujeros=22):
    """Placa 120 × 90 × 3 con `agujeros`² agujeros (cara de arriba de miles de aristas) y «Boceto4» encima."""
    from omnicad.io_archivos import proyecto
    from omnicad.nucleo import geometria as geo
    from omnicad.nucleo import intercambio
    from omnicad.restricciones.boceto import Boceto
    from omnicad.timeline.documento import Documento
    from omnicad.timeline.operaciones import OpBoceto, OpImportarSTEP

    nx, ny = agujeros, agujeros
    herramienta = geo.compuesto([geo.cilindro(1.2, 5, (5 + 110 * i / (nx - 1), 5 + 80 * j / (ny - 1), -1))
                                 for i in range(nx) for j in range(ny)])
    placa = geo.booleano(geo.caja(120, 90, 3), herramienta, "cortar")
    doc = Documento()
    step = Path(ruta).with_suffix(".step")
    intercambio.escribir_step(placa, str(step))
    doc.agregar(OpImportarSTEP(doc.nuevo_id(), contenido=step.read_text(encoding="utf-8", errors="replace")))
    boceto = Boceto()
    boceto.agregar_rectangulo((2, 2), (118, 88))
    doc.agregar(OpBoceto(doc.nuevo_id(), "Boceto4", desplazamiento="3 mm", boceto=boceto))
    proyecto.guardar(doc, ruta)


def main():
    a = argumentos()
    informe = Path(tempfile.gettempdir()) / f"medir_unir_{time.strftime('%Y%m%d_%H%M%S')}.txt"
    pilas = informe.with_suffix(".pilas.txt")
    os.environ.setdefault("OMNICAD_SIN_ANIMACION", "1")

    from PySide6.QtCore import QSettings, Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    carpeta = tempfile.mkdtemp(prefix="medir_unir_")
    ruta = str(Path(carpeta) / (Path(a.proyecto).name if a.proyecto else "sintetico.omnicad"))
    if a.sintetico:
        sintetico(ruta)
    else:
        shutil.copyfile(a.proyecto, ruta)       # el autoguardado y la recuperación quedan en la copia

    from omnicad.timeline import calculo_aislado
    from omnicad.timeline.documento import Documento
    from omnicad.timeline.operaciones import OpExtrusion
    from omnicad.ui.comando import hit_desde_ref
    from omnicad.ui.comandos.solido import Extruir
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    from omnicad.ui.visor3d import Visor3D

    tiempos, etapa = defaultdict(list), ["abrir"]

    def cronometrar(objeto, nombre):
        original = getattr(objeto, nombre)

        def medido(*args, **kwargs):
            t = time.perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                hilo = "" if threading.current_thread() is threading.main_thread() else " (otro hilo)"
                tiempos[etapa[0], nombre + hilo].append((time.perf_counter() - t) * 1000)

        setattr(objeto, nombre, medido)

    for objeto, nombre in ((Documento, "calcular_aparte"), (Documento, "_aplicar_calculo"), (Documento, "agregar"),
                           (calculo_aislado, "_leer_calculo"), (calculo_aislado, "_decodificar"),
                           (VentanaPrincipal, "_actualizar"), (VentanaPrincipal, "_refrescar_visibilidad"),
                           (Visor3D, "precargar"), (Visor3D, "datos_cuerpo"), (Visor3D, "paintGL")):
        cronometrar(objeto, nombre)

    def recoleccion(fase, info, desde=[0.0]):
        if fase == "start":
            desde[0] = time.perf_counter()
        elif (ms := (time.perf_counter() - desde[0]) * 1000) > 20:
            tiempos[etapa[0], f"gc generación {info['generation']}"].append(ms)

    gc.callbacks.append(recoleccion)

    archivo_pilas = open(pilas, "w", encoding="utf-8")
    trabas, ultimo = [], [time.perf_counter()]
    pulso = QTimer(interval=10, timerType=Qt.PreciseTimer)

    def latir():
        ahora = time.perf_counter()
        if (ms := (ahora - ultimo[0]) * 1000) > ANOTAR_MS:
            trabas.append((etapa[0], round(ms)))
        ultimo[0] = ahora
        if ms > TRABA_S * 1000:
            archivo_pilas.write(f"# la ventana volvió tras {ms:.0f} ms ({etapa[0]})\n")
            archivo_pilas.flush()
        faulthandler.dump_traceback_later(TRABA_S, file=archivo_pilas)

    pulso.timeout.connect(latir)

    def esperar(condicion, segundos, que):
        fin = time.monotonic() + segundos
        while not condicion():
            if time.monotonic() > fin:
                raise SystemExit(f"No terminó en {segundos} s: {que}")
            QTest.qWait(5)

    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(Path(carpeta) / "p.ini"), QSettings.IniFormat)))
    v.showMaximized()
    app.processEvents()
    t = time.perf_counter()
    v.abrir_ruta(str(ruta), preguntar=False, aparte=True)
    esperar(lambda: v.doc.operaciones and not v.timeline.espera.isVisible(), 300, "abrir")
    abrir_s = time.perf_counter() - t
    QTest.qWait(3000)                       # como la persona: mira la pieza y el trabajador se calienta

    estado = v.doc.estado_final
    boceto = next((o for o in v.doc.operaciones if o.nombre == a.boceto), None)
    if boceto is None or boceto.id not in estado.bocetos:
        raise SystemExit(f"No hay un boceto «{a.boceto}». Hay: {[o.nombre for o in v.doc.operaciones]}")
    perfil = max(estado.bocetos[boceto.id].perfiles, key=lambda p: p.area)

    ultimo[0] = time.perf_counter()
    pulso.start()
    etapa[0] = "previa"
    panel = v.ejecutar_comando(Extruir())
    br = estado.bocetos[boceto.id]
    panel._elegida(hit_desde_ref({"tipo": "perfil", "boceto": boceto.id,
                                  **OpExtrusion.referencia_perfil(perfil, br)}, panel.ctx.estado))
    t = time.perf_counter()
    panel.set_valor("distancia", f"{a.mm} mm")
    panel.set_valor("operacion", "unir")

    def previa_lista():
        return not panel._t_previa.isActive() and panel._hijo_previa is None and panel._pendiente_hijo is None

    QTest.qWait(30)
    esperar(previa_lista, 180, "previa")
    previa_s = time.perf_counter() - t
    error_previa = "" if panel._previa_ok else f"   ⚠ {panel.mensaje.text()}"
    QTest.qWait(500)

    etapa[0] = "aceptar"
    pasos = len(v.doc.operaciones)
    t = time.perf_counter()
    QTest.mouseClick(panel.boton_ok, Qt.LeftButton)
    libre_s = time.perf_counter() - t
    esperar(lambda: not v.timeline.espera.isVisible() and (len(v.doc.operaciones) > pasos or v.panel is panel), 300,
            "Aceptar")
    if len(v.doc.operaciones) == pasos:
        raise SystemExit(f"Aceptar no creó el paso: {panel.mensaje.text()}")
    listo_s = time.perf_counter() - t
    etapa[0] = "después"
    QTest.qWait(3000)                       # el primer cuadro y lo que quede diferido
    pulso.stop()
    faulthandler.cancel_dump_traceback_later()
    archivo_pilas.close()

    from omnicad.nucleo import geometria as geo

    cuerpos = v.doc.estado_final.cuerpos
    volumen = sum(geo.volumen(c.forma) for c in cuerpos.values() if not hasattr(c.forma, "vertices"))
    lineas = [f"proyecto: {ruta}   boceto: {a.boceto} (perfil {perfil.area:.0f} mm²)   distancia: {a.mm} mm",
              f"abrir {abrir_s:.1f} s · previa {previa_s:.2f} s{error_previa}",
              f"Aceptar: el clic vuelve en {libre_s:.2f} s · cuerpo listo a los {listo_s:.2f} s",
              f"resultado: {v.doc.resultados[-1].estado} · {len(cuerpos)} cuerpos · volumen {volumen:.1f} mm³",
              "", f"trabas de la ventana (> {ANOTAR_MS} ms): " + (", ".join(f"{e} {ms} ms" for e, ms in trabas) or "ninguna"),
              "", "por etapa (ms: veces, suma, la peor):"]
    for (e, nombre), ms in sorted(tiempos.items(), key=lambda x: (x[0][0], -sum(x[1]))):
        if e != "abrir" and sum(ms) >= 5:
            lineas.append(f"  {e:8} {nombre:36} {len(ms):4} {sum(ms):9.0f} {max(ms):8.0f}")
    texto = "\n".join(lineas)
    informe.write_text(texto + "\n", encoding="utf-8")
    print(texto)
    print(f"\ninforme: {informe}\npilas de las trabas > {TRABA_S * 1000:.0f} ms: {pilas}")
    v.doc.modificado = False
    v.close()
    from omnicad.nucleo import aislado

    aislado.cerrar_trabajador()


if __name__ == "__main__":
    main()
