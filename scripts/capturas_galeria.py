# -*- coding: utf-8 -*-
"""P-464: la `captura.png` de cada ejemplo de la galería de plugins, sacada de su tarjeta en la ventana real.

Instala el ejemplo en una carpeta de datos temporal (no toca tus plugins), abre su primera tarjeta con el cargador real
y guarda la imagen en `ejemplos/plugins/<ejemplo>/captura.png`. Un proceso por ejemplo: cada plugin parte limpio. Con la plataforma real de Windows (offscreen no trae
tipografías: la captura sale con cuadraditos).
Uso: python scripts/capturas_galeria.py [carpeta ...]   (sin argumentos: todos los que tienen tarjeta)
Un ejemplo sin tarjeta (solo herramientas, formatos o eventos) no lleva captura: la galería muestra el ícono."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "clon"))
ALTO = 300          # px: lo justo para leer la tarjeta sin engordar el repositorio


def _uno(carpeta):
    """Dentro del proceso hijo: instala el ejemplo, abre su tarjeta y la guarda. Sale con 0 si guardó la captura."""
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtWidgets import QApplication, QMessageBox

    from omnicad import sdk, sdk_galeria
    from omnicad.api import registro
    from omnicad.timeline import operaciones
    from omnicad.ui import comando as ui_comando
    from omnicad.ui import comandos as ui_comandos
    from omnicad.ui.comandos.plugins import crear_comando
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    base = RAIZ / "ejemplos" / "plugins"
    tarjeta = next(t for t in sdk_galeria.listar(base) if t["folder"] == carpeta)
    sdk_galeria.instalar(tarjeta["id"], carpeta_ejemplos=base)
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    if sdk.ERRORES_CARGA:
        sys.exit(f"{carpeta}: no cargó: {sdk.ERRORES_CARGA}")
    clases = {t: crear_comando(t, d) for t, d in sdk.COMANDOS_VISUALES.items()}
    tipo = next((t for t, c in clases.items() if getattr(c, "BARRA", None) is None), None)    # una barra no abre tarjeta
    if tipo is None:
        print(f"{carpeta}: sin tarjeta, queda el ícono")
        return 2
    ui_comando.PREVIA_APARTE = False                     # la previa en este proceso: termina antes de la foto
    QMessageBox.information = lambda *a, **k: None       # un aviso de «falta algo» no frena el script
    app = QApplication.instance() or QApplication([])
    ventana = VentanaPrincipal(prefs=Preferencias(QSettings(str(Path(os.environ["LOCALAPPDATA"]) / "p.ini"), QSettings.IniFormat)))
    ventana.resize(1280, 800)
    ventana.setAttribute(Qt.WA_ShowWithoutActivating)      # sin robar el foco ni mover el cursor
    ventana.show()
    clase = clases[tipo]
    ui_comandos.CATALOGO[tipo] = ui_comandos.POR_TIPO[tipo] = clase
    ventana.ejecutar_comando(clase())
    for _ in range(20):                                  # deja terminar la vista previa: sin «Calculando…» en la captura
        app.processEvents()
        time.sleep(0.05)
    panel = ventana.panel
    if panel is None:
        print(f"{carpeta}: «{tipo}» no abre una tarjeta, queda el ícono")
        return 2
    imagen = panel.grab().scaledToHeight(ALTO, Qt.SmoothTransformation)
    destino = base / carpeta / sdk_galeria.CAPTURA
    imagen.save(str(destino))
    panel.cancelar()
    ventana.doc.modificado = False
    print(f"{carpeta}: {destino.name} {imagen.width()}x{imagen.height()} ({destino.stat().st_size // 1024} KB)")
    return 0


def main(argv):
    if argv[:1] == ["--uno"]:
        sys.exit(_uno(argv[1]))
    from omnicad import sdk_galeria
    carpetas = argv or [t["folder"] for t in sdk_galeria.listar(RAIZ / "ejemplos" / "plugins")]
    malos = 0
    for carpeta in carpetas:
        with tempfile.TemporaryDirectory() as datos:
            entorno = {**os.environ, "LOCALAPPDATA": datos}
            entorno.pop("OMNICAD_PLUGINS", None)
            fin = subprocess.run([sys.executable, __file__, "--uno", carpeta], env=entorno, check=False, timeout=300)
        malos += fin.returncode not in (0, 2)
    sys.exit(1 if malos else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
