"""P-270: archivos reales y reutilización del historial, sin proceso de motor."""
from threading import Event

import pytest

from omnicad import sdk_cache_nativa as cache
from omnicad import sdk_datos_nativos as datos
from omnicad import sdk_historial_nativo as historial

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


@pytest.mark.parametrize("caso", ["entrada", "config", "contenido", "ausente", "sin_opt_in"])
def test_fallo_de_cache(tmp_path, caso):
    origen = publicar(tmp_path)
    if caso == "contenido":
        (origen / "salida/informe.json").write_bytes(b'{"media":9}')
    elif caso == "ausente":
        (origen / "salida/informe.json").unlink()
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
