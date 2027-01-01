# -*- coding: utf-8 -*-
"""
OmniCAD — punto de entrada.

    python OmniCAD.py                    abre la aplicación
    python OmniCAD.py proyecto.omnicad    abre un proyecto
    python OmniCAD.py --ejemplo          abre con el modelo de ejemplo cargado
    python OmniCAD.py --prueba-humo      prueba automática de la interfaz completa (sale con 0 si pasa)
    python OmniCAD.py --puente           enciende el puente para agentes IA (MCP en vivo) en esta sesión
"""
import argparse
import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


def _manejador_log():
    """Adónde va el registro: a la consola si hay; en la app sin consola (OmniCAD.exe, sys.stderr = None) a
    omnicad.log en la carpeta de datos. Sin esto cada aviso imprimía «--- Logging error ---». El archivo se
    ENROULA (2 MB, una copia) en vez de pisarse: el registro de la sesión anterior sobrevive a un crasheo
    (B-21, incidente de la madrugada del 13/10 sin rastro)."""
    if sys.stderr is not None:
        return logging.StreamHandler()
    try:
        from omnicad import carpeta_datos
        carpeta = carpeta_datos()
        carpeta.mkdir(parents=True, exist_ok=True)
        return RotatingFileHandler(carpeta / "omnicad.log", mode="a", maxBytes=2_000_000, backupCount=1,
                                   encoding="utf-8", delay=True)
    except OSError:
        return logging.NullHandler()


def _abrir_issue(ruta):
    """Abre el navegador en la página de «nuevo issue» de GitHub con el informe ya cargado (sin rutas
    de la casa ni datos personales: se recortan a «~»). Nada se manda solo: la persona revisa y envía
    (pendiente 20 del PROJECT_LOG)."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    from omnicad import informes_error
    QDesktopServices.openUrl(QUrl(informes_error.url_issue(ruta.name, ruta.parent)))


def _avisar_error(ruta):
    """Cartel después de un error no capturado (pendiente 20): el detalle quedó en el informe y se puede
    abrir la carpeta de errores o reportarlo en GitHub."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QMessageBox

    caja = QMessageBox()
    caja.setIcon(QMessageBox.Icon.Critical)
    caja.setWindowTitle("OmniCAD tuvo un problema")
    caja.setText("Se produjo un error y el detalle quedó guardado en el informe de esta sesión:\n"
                 f"{ruta}")
    b_carpeta = caja.addButton("Abrir carpeta de errores", QMessageBox.ButtonRole.ActionRole)
    b_reporte = caja.addButton("Reportar problema", QMessageBox.ButtonRole.ActionRole)
    caja.addButton("Cerrar", QMessageBox.ButtonRole.RejectRole)
    caja.exec()
    if caja.clickedButton() is b_carpeta:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(ruta.parent)))
    elif caja.clickedButton() is b_reporte:
        _abrir_issue(ruta)


def _verificar_dependencias():
    """Avisa si falta algún paquete. Solo los BUSCA (find_spec), sin importarlos: scipy, p. ej., se carga recién al
    usar una malla o el solver de bocetos (arranque rápido)."""
    from importlib.util import find_spec
    faltan = [paquete for modulo, paquete in (("PySide6", "PySide6"), ("OpenGL", "PyOpenGL"), ("OCP", "cadquery-ocp"),
                                               ("numpy", "numpy"), ("scipy", "scipy"))
              if find_spec(modulo) is None]
    if faltan:
        sys.exit("Faltan dependencias: " + ", ".join(faltan) +
                 "\nInstalalas con:  python -m pip install -r requirements.txt")


def _booleanas_en_serie():
    """B-48: las dos caídas nativas reproducidas (AG-8, B-293) fueron booleanas en paralelo de OpenCascade dentro de la
    ventana. Lo pesado se calcula en procesos aparte, que siguen en paralelo; en la ventana, en serie (~8 % más lento)."""
    from omnicad.nucleo import geometria as geo
    geo.PARALELO = False


def main(argv=None):
    argumentos = sys.argv[1:] if argv is None else argv
    if argumentos[:1] == ["--lanzador-aislado"]:   # dentro de los namespaces de Linux (app instalada)
        from omnicad import sdk_aislamiento_linux
        sys.argv[1:] = argumentos[1:]
        return sdk_aislamiento_linux.principal()
    if argumentos[:1] == ["--custodia-nativa"]:
        from omnicad import sdk_custodia_nativa
        return sdk_custodia_nativa.principal(argumentos[1:])
    if argumentos[:1] == ["--anfitrion-plugin"]:   # P-516: un plugin Python en su proceso (app instalada)
        from omnicad import sdk_anfitrion
        return sdk_anfitrion.principal(argumentos[1:])
    if argumentos[:1] == ["--sondeo-anfitrion"]:   # B-1328: la app instalada no entiende `-c`; el sondeo del aislamiento usa esto
        from omnicad import sdk_anfitrion  # noqa: F401 — importar es todo el sondeo
        return 0
    if argumentos[:1] == ["--cli"]:     # P-517: la CLI `omnicad` desde la app instalada (la usa la herramienta test_plugin)
        from omnicad import cli
        return cli.main(argumentos[1:])
    if argumentos[:1] == ["--tarea-aislada"]:
        from omnicad.nucleo import aislado      # hijo de `aislado.correr` en la app instalada (sin ventana ni Qt)
        if argv is None:                        # proceso de verdad, no una prueba que llama `main`
            aislado.atarse_al_padre()
        return aislado.principal((sys.argv[2:] if argv is None else argv[1:]))
    ap = argparse.ArgumentParser(description="OmniCAD — CAD 3D paramétrico minimalista")
    ap.add_argument("proyecto", nargs="?", help="archivo .omnicad a abrir")
    ap.add_argument("--ejemplo", action="store_true", help="cargar el modelo de ejemplo")
    ap.add_argument("--registro", action="store_true", help="activar el registro local de uso en esta sesión")
    ap.add_argument("--prueba-humo", action="store_true", help="prueba automática de la interfaz completa")
    ap.add_argument("--puente", action="store_true",
                    help="permitir que agentes IA controlen esta sesión (MCP en vivo, solo 127.0.0.1)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=[_manejador_log()])
    logging.getLogger("omnicad").info("=== Arranque %s (pid %s) ===",
                                      time.strftime("%Y-%m-%d %H:%M:%S"), os.getpid())   # marca de sesión
    from omnicad import informes_error
    informes_error.instalar()          # informes/ de la carpeta de datos: un archivo por sesión (P20)
    _verificar_dependencias()

    import omnicad.ui  # noqa: F401 — en Linux elige la plataforma de Qt y la de OpenGL ANTES de crear la aplicación
    from omnicad.ui import sin_placa
    sin_la_placa = not args.prueba_humo and sin_placa.preparar()      # B-488: antes de la QApplication y de OpenGL
    from PySide6.QtCore import QLibraryInfo, QTimer, QTranslator
    from PySide6.QtGui import QSurfaceFormat
    from PySide6.QtWidgets import QApplication

    formato = QSurfaceFormat()
    formato.setDepthBufferSize(24)
    formato.setStencilBufferSize(8)      # sombra en el suelo sin manchas dobles
    formato.setSamples(4)                # el anti-aliasing se prende y apaga en vivo (Efectos)
    QSurfaceFormat.setDefaultFormat(formato)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("OmniCAD")
    traductor = QTranslator(app)            # botones estándar de Qt en español (Guardar, Cancelar, …)
    if traductor.load("qtbase_es", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(traductor)
    from omnicad.ui import arranque
    arranque.desactivar_efectos_menu(app)
    arranque.poner_icono(app)

    if args.prueba_humo:
        sin_placa.revisar()                                      # B-2136: antes de importar OpenGL
        os.environ.setdefault("OMNICAD_SIN_ANIMACION", "1")      # la humo espera cada vista al instante
        _booleanas_en_serie()
        from omnicad.prueba_humo import ejecutar
        return ejecutar()
    informes_error.instalar(avisar=_avisar_error)   # el cartel con «Abrir carpeta de errores», solo en la app

    portada = arranque.mostrar_portada(app)      # mientras se importa lo pesado (OCP, OpenGL…), como Fusion
    sin_la_placa = sin_placa.revisar() or sin_la_placa          # B-2136: antes de importar OpenGL
    _booleanas_en_serie()
    from omnicad import sdk
    # B-2155: la portada no espera a los plugins que todavía no se prepararon. Con un agente (`--puente`) o la lista fijada
    # a mano se espera como siempre: nadie puede encontrarse con una herramienta que falta.
    sdk.DIFERIR_SIN_MANIFIESTO = not args.puente and "OMNICAD_PLUGINS" not in os.environ
    from omnicad.ui import comando
    if comando.PREVIA_APARTE:                    # FL-9: el trabajador de las previas importa a la par de la ventana
        from omnicad.nucleo import aislado
        aislado.precalentar()
    from omnicad.ui.ventana import VentanaPrincipal
    ventana = VentanaPrincipal()
    # B-2103: los diálogos de archivo abren en la carpeta actual, que desde el acceso directo es la del programa
    from omnicad.ui.guardar_archivo import carpeta_de_trabajo
    carpeta_inicial = os.getcwd()
    if args.proyecto:
        args.proyecto = os.path.abspath(args.proyecto)
    os.chdir(os.path.dirname(args.proyecto) if args.proyecto and os.path.isdir(os.path.dirname(args.proyecto))
             else carpeta_de_trabajo(ventana.prefs))
    ventana._proyecto_registro = args.proyecto
    from omnicad.ui import recarga_plugins
    recarga_plugins.cargar_pendientes(ventana)      # antes de mostrarla: sus botones ya están, en gris
    ventana.showMaximized()
    if args.registro or ventana.prefs["general/registro_uso"]:
        ventana.registro_uso.configurar(True)
    if portada:
        portada.finish(ventana)
    app.processEvents()    # B-2077: el tamaño maximizado y el primer pintado, antes de cualquier diálogo del arranque
    if args.puente and not ventana.encender_puente():
        logging.getLogger("omnicad").warning("No se pudo encender el puente para agentes IA.")
    if args.proyecto:
        ventana.abrir_ruta(args.proyecto, preguntar=not args.puente, aparte=not args.puente)   # con el puente, un diálogo modal lo bloquearía
    elif args.ejemplo:
        ventana.cargar_ejemplo()
    else:
        if not args.puente:                      # con el puente, la persona mira como el agente arma el modelo
            ventana.mostrar_inicio()             # B-1042: sin archivo se arranca en Inicio
        ventana.verificar_autoguardado_huerfano(solo_avisar=args.puente)    # con el puente, un diálogo modal lo bloquearía
    ventana.avisar_plugins()      # después de elegir qué página se ve
    # P-731: con la ventana ya pintada y en otro hilo. No con un agente (`--puente`) ni sin ventana.
    if not args.puente and app.platformName() not in ("offscreen", "minimal"):
        QTimer.singleShot(3000, ventana, ventana.aviso_version.buscar)
    if sys.platform == "win32" and not sin_la_placa:
        sin_placa.vigilar(ventana)
    elif os.environ.pop(sin_placa.AVISO, None):
        ventana.aviso_flotante("Tu placa de video no mostraba la ventana. Ahora dibuja el procesador.", detalle=(
            "Se arregla actualizando el driver de la placa de video: OmniCAD vuelve a usarla solo.\n"
            "Para probarla antes: Preferencias › Gráficos › Dibujar sin la placa de video."))
    codigo = app.exec()
    if sin_placa.reabrir:
        os.chdir(carpeta_inicial)      # la copia nueva recibe los mismos argumentos, relativos a donde se abrió
        sin_placa.abrir_de_nuevo(str(RAIZ / "OmniCAD.py"), sys.argv[1:] if argv is None else list(argv))
    return codigo


if __name__ == "__main__":
    sys.exit(main())
