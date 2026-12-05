# -*- coding: utf-8 -*-
"""La lista de claves de comandos que usa la API (sin Qt) tiene que ser la del catálogo de la ventana."""
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[2]


def test_claves_comandos_al_dia():
    ruta = RAIZ / "scripts" / "claves_comandos.py"
    espec = importlib.util.spec_from_file_location("claves_comandos_script", ruta)
    modulo = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(modulo)
    actual = modulo.DESTINO.read_text(encoding="utf-8")
    assert actual == modulo.contenido(), "Falta regenerar: clon/.venv/Scripts/python.exe scripts/claves_comandos.py"


def test_generador_ignora_plugin_autorizado(tmp_path):
    (tmp_path / "omnicad_prueba_claves.py").write_text('''from omnicad.sdk import Plugin
plugin = Plugin(1)
@plugin.panel("panel", "Panel de prueba", ayuda="Muestra un texto.")
def panel(sesion):
    return "prueba"
''', encoding="utf-8")
    metadatos = tmp_path / "omnicad_prueba_claves-1.0.dist-info"
    metadatos.mkdir()
    (metadatos / "entry_points.txt").write_text(
        "[omnicad.plugins]\nprueba_claves = omnicad_prueba_claves:plugin\n", encoding="utf-8")

    # Ejecutar el generador real en otro proceso; su salida queda en la carpeta temporal.
    script = tmp_path / "scripts" / "claves_comandos.py"
    script.parent.mkdir()
    shutil.copyfile(RAIZ / "scripts" / script.name, script)
    destino = tmp_path / "clon" / "omnicad" / "api" / script.name
    destino.parent.mkdir(parents=True)
    entorno = dict(os.environ, OMNICAD_PLUGINS="prueba_claves", LOCALAPPDATA=str(tmp_path),
                   PYTHONPATH=os.pathsep.join((str(tmp_path), str(RAIZ / "clon"))))
    resultado = subprocess.run([sys.executable, str(script)], env=entorno, capture_output=True, timeout=60)
    assert resultado.returncode == 0, resultado.stderr
    assert '"plugin_' not in destino.read_text(encoding="utf-8")
