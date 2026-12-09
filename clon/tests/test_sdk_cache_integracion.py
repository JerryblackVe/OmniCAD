"""P-270: archivos reales y reutilización del historial, sin proceso de motor."""
import hashlib
import os
from threading import Event

import pytest

from omnicad import sdk_cache_nativa as cache
from omnicad import sdk_datos_nativos as datos
from omnicad import sdk_historial_nativo as historial
from omnicad import sdk_tareas_nativas as tareas

TAREA = {"engine": "motor", "title": "Datos", "inputs": {"tabla": {"format": "csv", "label": "Tabla",
         "source": "file"}}, "outputs": {"informe": {"format": "json", "label": "Informe"},
         "extra": {"format": "csv", "label": "Extra", "required": False}}, "command": ["{tabla}", "{informe}"]}


def preparar(tmp_path, job, entrada=b"a\n5\n", config=None):
    carpeta = tmp_path / "trabajos" / job
    (carpeta / "entrada").mkdir(parents=True)
    (carpeta / "salida").mkdir()
    (carpeta / "entrada/tabla.csv").write_bytes(entrada)
    archivo = historial.Archivo(carpeta, "motor", "datos", TAREA, "a" * 64, {}, config or {})
    return carpeta, archivo


def publicar(tmp_path):
    carpeta, archivo = preparar(tmp_path, "abcdef012345")
    try:
        assert historial.reutilizar(archivo, carpeta, datos.leer_datos) is None
        (carpeta / "salida/informe.json").write_bytes(b'{"media":5}')
        archivo.copiar_salidas(carpeta)
        archivo.finalizar("listo", "", "")
    finally:
        archivo.cerrar()
    return archivo.carpeta


def test_acierto_persistente(tmp_path):
    origen = publicar(tmp_path)
    carpeta, archivo = preparar(tmp_path, "abcdef012346")
    try:
        e = historial.reutilizar(archivo, carpeta, datos.leer_datos)
        assert isinstance(e, cache.EjecucionReutilizada)
        assert (carpeta / "salida/informe.json").read_bytes() == b'{"media":5}'
        assert not (carpeta / "salida/extra.csv").exists()
        archivo.copiar_salidas(carpeta)
        archivo.finalizar("listo", e.mensaje, "")
    finally:
        archivo.cerrar()
    e.descartar()
    r = historial.recuperar(archivo.carpeta)
    assert cache.datos(r) == {"cache_hit": True, "cache_source": origen.name}
    assert historial.verificar(archivo.carpeta, r, 1)["informe"].read_bytes() == b'{"media":5}'
    assert (origen / "salida/informe.json").read_bytes() == b'{"media":5}'


@pytest.mark.parametrize("caso", ["entrada", "config", "contenido", "ausente", "sin_opt_in", "tamano",
                                  "json_malformado", "enlace", "carpeta"])
def test_fallo_de_cache(tmp_path, caso):
    origen = publicar(tmp_path)
    salida = origen / "salida/informe.json"
    if caso == "contenido":
        salida.write_bytes(b'{"media":9}')
    elif caso == "json_malformado":
        contenido = b'{"media":'
        salida.write_bytes(contenido)
        r = historial.recuperar(origen)
        r["outputs"]["informe"] = [len(contenido), hashlib.sha256(contenido).hexdigest()]
        historial._guardar(origen, r)
    elif caso == "ausente":
        salida.unlink()
    elif caso == "tamano":
        r = historial.recuperar(origen)
        r["outputs"]["informe"][0] += 1
        historial._guardar(origen, r)
    elif caso in ("enlace", "carpeta"):
        salida.unlink()
        if caso == "carpeta":
            salida.mkdir()
        else:
            externo = tmp_path / "externo.json"
            externo.write_bytes(b'{"media":5}')
            os.link(externo, salida)  # enlaces duros también se rechazan
    elif caso == "sin_opt_in":
        r = historial.recuperar(origen)
        del r["cache_key"]
        historial._guardar(origen, r)
    carpeta, archivo = preparar(tmp_path, "abcdef012346", b"a\n9\n" if caso == "entrada" else b"a\n5\n",
                                 {"precision": 8} if caso == "config" else {})
    try:
        assert historial.reutilizar(archivo, carpeta, datos.leer_datos) is None
        assert not (carpeta / "salida/informe.json").exists()
        assert "cache_source" not in archivo.registro
    finally:
        archivo.cerrar()


def test_cache_salida_enorme_y_disco_lleno_vuelven_al_motor(tmp_path, monkeypatch):
    origen = publicar(tmp_path)
    monkeypatch.setitem(historial.paquetes.REGISTRO_FORMATOS["json"], "tope_bytes", 4)
    carpeta, archivo = preparar(tmp_path, "abcdef012346")
    try:
        assert historial.reutilizar(archivo, carpeta, datos.leer_datos) is None
        assert not (carpeta / "salida/informe.json").exists()
    finally:
        archivo.cerrar()
    monkeypatch.setitem(historial.paquetes.REGISTRO_FORMATOS["json"], "tope_bytes", 64 * 2**20)
    carpeta, archivo = preparar(tmp_path, "abcdef012347")
    copiar = historial._copiar

    def disco_lleno(ruta, *args, **kwargs):
        if ruta == origen / "salida/informe.json":
            raise OSError("disco lleno")
        return copiar(ruta, *args, **kwargs)

    monkeypatch.setattr(historial, "_copiar", disco_lleno)
    try:
        assert historial.reutilizar(archivo, carpeta, datos.leer_datos) is None
        assert not (carpeta / "salida/informe.json").exists()
        assert (origen / "salida/informe.json").read_bytes() == b'{"media":5}'
    finally:
        archivo.cerrar()


@pytest.mark.parametrize("salidas,autopruebas,esperado", [
    ({"report": {"format": "json", "label": "Informe"}}, {}, True),
    ({}, {}, False),
    ({"report": {"format": "json", "label": "Informe"}}, {"motor": "prueba"}, False),
])
def test_cache_no_aplica_sin_salidas_ni_autopruebas(monkeypatch, salidas, autopruebas, esperado):
    tarea = {"engine": "motor", "title": "Prueba", "inputs": {}, "outputs": salidas, "command": []}
    manifiesto = {"tasks": {"prueba": tarea}, "self_tests": autopruebas}
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: {"motor": {"sha256": "a" * 64, "manifest": manifiesto}})
    captura = {}

    def lanzar(*args, **kwargs):
        captura.update(kwargs)
        return object()

    monkeypatch.setattr(tareas, "_lanzar", lanzar)
    tareas.iniciar("motor", "prueba", usar_cache=True)
    assert captura.get("usar_cache", False) is esperado


def test_cache_opcion_booleana(monkeypatch):
    tarea = {"engine": "motor", "title": "Prueba", "inputs": {}, "outputs": {}, "command": []}
    manifiesto = {"tasks": {"prueba": tarea}}
    monkeypatch.setattr(tareas.gestor, "instalados", lambda: {"motor": {"sha256": "a" * 64, "manifest": manifiesto}})
    with pytest.raises(ValueError, match="booleana"):
        tareas.iniciar("motor", "prueba", usar_cache=1)


def test_cancelacion(tmp_path):
    publicar(tmp_path)
    carpeta, archivo = preparar(tmp_path, "abcdef012346")
    cancelar = Event()
    cancelar.set()
    try:
        with pytest.raises(InterruptedError):
            historial.reutilizar(archivo, carpeta, datos.leer_datos, cancelar)
        assert not (carpeta / "salida/informe.json").exists()
    finally:
        archivo.cerrar()
