"""P-274: trabajo con resultados de datos (el motor se sustituye, el lector no)."""
import shutil

import pytest

from omnicad import sdk_puertos_nativos as puertos
from omnicad import sdk_tareas_nativas as tareas


class _Ejecucion:
    progreso = 1.0
    mensaje = salida_motor = ""

    def __init__(self, carpeta):
        self.carpeta = carpeta

    def esperar(self):
        return "terminado"

    def descartar(self):
        shutil.rmtree(self.carpeta)


def _trabajo(tmp_path, monkeypatch, contenido=b'{"media":2.5}'):
    carpeta = tmp_path / "trabajo"
    (carpeta / "salida").mkdir(parents=True)
    (carpeta / "salida/resumen.json").write_bytes(contenido)
    (carpeta / "salida/tabla.csv").write_bytes(b"a,b\n1,2\n3,4\n")
    tarea = {"title": "Datos", "inputs": {}, "outputs": {
        "resumen": {"format": "json", "label": "Resumen", "apply": "parameters"},
        "tabla": {"format": "csv", "label": "Tabla"}}}
    t = tareas.Trabajo("motor", "datos", tarea, _Ejecucion(carpeta))
    t.esperar(5)
    monkeypatch.setattr(tareas, "_TRABAJOS", {t.id: t})
    return t


def test_resultados_datos_sin_carpeta(tmp_path, monkeypatch):
    t = _trabajo(tmp_path, monkeypatch)
    assert t.estado == "listo" and not t.ejecucion.carpeta.exists()
    assert t.vistas_datos == {"resumen": '{\n  "media": 2.5\n}', "tabla": "a | b\n1 | 2\n3 | 4"}
    assert tareas.resultado_listo(t, "resumen").leer() == {"media": 2.5}
    assert tareas.resultado_listo(t, "tabla").leer(1) == [["3", "4"]]
    assert tareas.exportar_resultado(t.id, tmp_path / "r.csv", "tabla").read_bytes() == b"a,b\n1,2\n3,4\n"
    assert tareas.aplicacion_salida(t, "resumen") == "parameters"
    assert tareas.aplicacion_salida(t, "tabla") is None
    with pytest.raises(ValueError, match="no se aplica"):
        tareas.aplicar_trabajo(None, t.id, puerto="tabla")


def test_resultado_invalido_no_publica(tmp_path, monkeypatch):
    t = _trabajo(tmp_path, monkeypatch, b'{"x":NaN}')
    assert t.estado == "fallido" and not t.resultados
    assert "resumen:" in t.mensaje and "no finito" in t.mensaje
    assert not t.ejecucion.carpeta.exists()


def test_fuentes_datos(tmp_path, monkeypatch):
    declarados = {"caso": {"format": "json", "source": "parameters", "required": True},
                  "tabla": {"format": "csv", "source": "file", "required": True}}
    seleccion = {"caso": {"parameters": True}, "tabla": {"file": str(tmp_path / "medición.csv")}}
    doc = object()
    instantanea = {"largo": {"value": 10.0, "unit": "mm", "expression": "10 mm"}}

    def parametros(documento):
        assert documento is doc
        return instantanea

    monkeypatch.setattr(tareas, "instantanea_parametros", parametros)
    fuentes = tareas.fuentes_entrada(declarados, seleccion, doc)
    instantanea.clear()  # la función de escritura ya tiene una copia de los valores
    assert fuentes["tabla"] == tmp_path / "medición.csv"
    fuentes["caso"](tmp_path / "caso.json")
    assert tareas.leer_resultado(tmp_path / "caso.json", "json").leer() == {
        "largo": {"value": 10.0, "unit": "mm", "expression": "10 mm"}}


def test_iniciar_con_fuentes_datos(tmp_path, monkeypatch):
    declaracion = {"engine": "motor", "title": "Datos", "inputs": {"tabla": {
        "format": "csv", "source": "file", "label": "Tabla"}}, "outputs": {}, "command": ["{tabla}"]}
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: {"motor": {"sha256": "a" * 64, "manifest": {"tasks": {"datos": declaracion}}}})
    origen = tmp_path / "medición.csv"
    origen.write_bytes(b"a\n3\n")
    carpeta = tmp_path / "trabajos" / "123456abcdef"
    carpeta.mkdir(parents=True)

    def iniciar(plugin, tarea_id, valores, *, entradas, preparado, sha_esperado, cancelacion):
        assert (plugin, tarea_id, valores) == ("motor", "datos", None)
        argv, _ = puertos.preparar_archivos(carpeta, declaracion, {"csv": "csv"}, entradas, {})
        assert argv == [str(carpeta / "entrada/tabla.csv")]
        assert (carpeta / "entrada/tabla.csv").read_bytes() == origen.read_bytes()
        preparado(carpeta, declaracion, sha_esperado, {}, {})
        return _Ejecucion(carpeta)

    monkeypatch.setattr(tareas.ejecutor, "iniciar_tarea", iniciar)
    monkeypatch.setattr(tareas, "_TRABAJOS", {})
    t = tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(origen)}})
    assert t.esperar(5) == "listo"
    assert tareas.trabajo(t.id) is t and not carpeta.exists()
