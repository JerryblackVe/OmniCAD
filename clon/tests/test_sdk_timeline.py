"""Integración real del SDK con receta, API y reconstrucción sin ventana."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from omnicad import api, sdk
from omnicad.nucleo import geometria as geo
from omnicad.timeline import operaciones

TIPO = "plugin_prueba_timeline__caja_v1"
CODIGO = '''from omnicad.sdk import Plugin
from omnicad.timeline.operaciones import Operacion
from omnicad.nucleo import geometria as geo

plugin = Plugin(1)

@plugin.operacion
class Caja(Operacion):
    """Crea una caja cúbica de prueba."""
    TIPO = "plugin_prueba_timeline__caja_v1"
    ETIQUETA = "Caja de prueba"
    ICONO = "C"
    PARAMS = {"lado": "10 mm"}
    EXPRESIONES = ("lado",)

    def ejecutar(self, estado, ctx):
        lado = ctx.evaluar(self.p["lado"])
        estado.nuevo_cuerpo(self.id, geo.caja(lado, lado, lado))
'''


@pytest.fixture
def plugin_timeline(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setenv("OMNICAD_PLUGINS", "prueba_timeline")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("PYTHONPATH", str(tmp_path), prepend=os.pathsep)
    (tmp_path / "omnicad_prueba_timeline.py").write_text(CODIGO, encoding="utf-8")
    metadatos = tmp_path / "omnicad_prueba_timeline-1.0.dist-info"
    metadatos.mkdir()
    (metadatos / "METADATA").write_text("Name: omnicad-prueba-timeline\nVersion: 1.0\n", encoding="utf-8")
    (metadatos / "entry_points.txt").write_text(
        "[omnicad.plugins]\nprueba_timeline = omnicad_prueba_timeline:plugin\n", encoding="utf-8")
    from omnicad.api import registro
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    try:
        assert TIPO in operaciones.TIPOS_OPERACION
        yield tmp_path
    finally:
        operaciones.TIPOS_OPERACION.pop(TIPO, None)
        sys.modules.pop("omnicad_prueba_timeline", None)


def _llamar(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _volumen(sesion, esperado):
    cuerpos = list(sesion.doc.estado_final.cuerpos.values())
    assert len(cuerpos) == 1
    assert geo.es_valida(cuerpos[0].forma)
    assert geo.volumen(cuerpos[0].forma) == pytest.approx(esperado)


def test_timeline_plugin_crear_editar_deshacer_y_guardar(plugin_timeline):
    sesion = api.Sesion()
    assert TIPO in {t["type"] for t in _llamar(sesion, "list_operation_types")["types"]}
    info = _llamar(sesion, "describe_operation", type=TIPO)
    assert "lado" in info["expressions"]
    paso = _llamar(sesion, "run_operation", type=TIPO)["id"]
    _volumen(sesion, 1000)
    _llamar(sesion, "edit_feature", feature=paso, params={"lado": "20 mm"})
    _volumen(sesion, 8000)
    _llamar(sesion, "undo")
    _volumen(sesion, 1000)
    _llamar(sesion, "redo")
    _volumen(sesion, 8000)
    ruta = plugin_timeline / "caja.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))

    # Un trabajador nuevo no pasa por el arranque de la API antes de reconstruir.
    entorno = dict(os.environ, PYTHONPATH=os.pathsep.join((str(plugin_timeline),
                   str(Path(__file__).resolve().parents[1]))))
    codigo = '''import sys
from omnicad.io_archivos import proyecto
from omnicad.nucleo import geometria as geo

doc = proyecto.abrir(sys.argv[1])
assert doc.operaciones[0].TIPO == "plugin_prueba_timeline__caja_v1"
forma = next(iter(doc.estado_final.cuerpos.values())).forma
assert geo.es_valida(forma)
assert abs(geo.volumen(forma) - 8000) < 1e-6
'''
    resultado = subprocess.run([sys.executable, "-c", codigo, str(ruta)], env=entorno,
                               capture_output=True, text=True, timeout=90)
    assert resultado.returncode == 0, resultado.stderr
    entorno["OMNICAD_PLUGINS"] = ""
    codigo = '''import sys
from omnicad.io_archivos import proyecto
try:
    proyecto.abrir(sys.argv[1])
except proyecto.ErrorProyecto as e:
    assert "Falta activar el plugin" in str(e) and "Archivo › Plugins" in str(e), str(e)   # P-243
    assert "dañada" not in str(e), str(e)
else:
    raise AssertionError("Abrió una receta sin el plugin autorizado")
'''
    resultado = subprocess.run([sys.executable, "-c", codigo, str(ruta)], env=entorno,
                               capture_output=True, text=True, timeout=90)
    assert resultado.returncode == 0, resultado.stderr


def test_cache_guardada_no_reutiliza_codigo_anterior(plugin_timeline, monkeypatch):
    from omnicad.timeline.documento import Documento

    sesion = api.Sesion()
    _llamar(sesion, "run_operation", type=TIPO)
    cache = {datos["indice"]: (datos, formas) for datos, formas in sesion.doc.pasos_para_cache(minimo=0)}
    assert cache, "La prueba necesita un paso cacheado"

    def ejecutar_nuevo(self, estado, ctx):
        lado = 2 * ctx.evaluar(self.p["lado"])
        estado.nuevo_cuerpo(self.id, geo.caja(lado, lado, lado))

    monkeypatch.setattr(operaciones.TIPOS_OPERACION[TIPO], "ejecutar", ejecutar_nuevo)
    sesion.doc = Documento.desde_dict(sesion.doc.a_dict(), cache)
    _volumen(sesion, 8000)
