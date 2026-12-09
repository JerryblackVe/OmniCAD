"""P-270: regresiones del contrato de reutilización."""
from copy import deepcopy
from threading import Event

import pytest
from test_sdk_cache_integracion import preparar, publicar
from test_sdk_cache_nativa import registro

from omnicad import sdk_cache_nativa as cache
from omnicad import sdk_datos_nativos as datos
from omnicad import sdk_historial_nativo as historial
from omnicad import sdk_paquetes_nativos as paquetes


def test_version_sdk(monkeypatch):
    r = registro()
    original = cache.clave(r)
    monkeypatch.setattr(paquetes, "VERSION_SDK", "otra")
    assert cache.clave(r) != original


def test_elegibilidad():
    tarea = {"inputs": {}, "outputs": {"report": {"format": "json", "label": "Informe"}}}
    m = {"format": 5, "tasks": {"normal": tarea, "prueba": tarea, "sin": {"inputs": {}, "outputs": {}}},
         "self_tests": {"motor": "prueba"}}
    assert cache.permitida(m, "normal")
    for nombre in ("prueba", "sin", "ausente"):
        assert not cache.permitida(m, nombre)
    assert not cache.permitida({**m, "format": 7}, "normal")
    assert not cache.permitida({**m, "tasks": {"normal": {**tarea, "gpu": True}}}, "normal")


@pytest.mark.parametrize("caso", ["entrada", "incompleto", "duro", "simbolico", "opcional", "clave"])
def test_candidato_invalido(tmp_path, caso):
    origen = publicar(tmp_path)
    if caso == "entrada":
        (origen / "entrada/tabla.csv").write_bytes(b"a\n9\n")
    elif caso == "incompleto":
        historial._guardar(origen, {**historial.recuperar(origen), "inputs_complete": False})
    elif caso in ("duro", "simbolico"):
        ruta = origen / "salida/informe.json"
        externo = tmp_path / "externo.json"
        externo.write_bytes(ruta.read_bytes())
        ruta.unlink()
        try:
            if caso == "duro":
                ruta.hardlink_to(externo)
            else:
                ruta.symlink_to(externo)
        except OSError:
            pytest.skip("Sistema sin enlaces")
    elif caso == "opcional":
        (origen / "salida/extra.csv").write_bytes(b"a\n1\n")
    else:
        r = historial.recuperar(origen)
        r["args"]["falso"] = 1
        historial._guardar(origen, r)
    trabajo, archivo = preparar(tmp_path, "abcdef012346")
    try:
        assert historial.reutilizar(archivo, trabajo, datos.leer_datos) is None
        assert not list((trabajo / "salida").iterdir())
        assert "cache_source" not in archivo.registro
    finally:
        archivo.cerrar()


def test_salidas_multiples_y_lectura(tmp_path, monkeypatch):
    trabajo, archivo = preparar(tmp_path, "abcdef012345")
    try:
        assert historial.reutilizar(archivo, trabajo, datos.leer_datos) is None
        (trabajo / "salida/informe.json").write_bytes(b'{"media":5}')
        (trabajo / "salida/extra.csv").write_bytes(b"a\n5\n")
        archivo.copiar_salidas(trabajo)
        archivo.finalizar("listo", "", "")
    finally:
        archivo.cerrar()
    origen = archivo.carpeta
    segundo, nuevo = preparar(tmp_path, "abcdef012346")
    try:
        original = historial._copiar

        def copiar(a, b, cantidad, cancelacion=None):
            resultado = original(a, b, cantidad, cancelacion)
            if b.name == "extra.csv":
                b.write_bytes(b"a\n9\n")
            return resultado

        with monkeypatch.context() as m:
            m.setattr(historial, "_copiar", copiar)
            assert historial.reutilizar(nuevo, segundo, datos.leer_datos) is None
            assert not list((segundo / "salida").iterdir())
        e = historial.reutilizar(nuevo, segundo, datos.leer_datos)
        assert e is not None
        nuevo.copiar_salidas(segundo)
        nuevo.finalizar("listo", e.mensaje, "")
        inventario = deepcopy(historial.recuperar(origen)["outputs"])
        assert nuevo.registro["outputs"] == inventario
        e.descartar()
        (origen / "salida/extra.csv").unlink()
        rutas = historial.verificar(nuevo.carpeta, historial.recuperar(nuevo.carpeta), 1)
        assert rutas["extra"].read_bytes() == b"a\n5\n"
        assert rutas["informe"].read_bytes() == b'{"media":5}'
    finally:
        nuevo.cerrar()


def test_cancelar_verificacion(tmp_path, monkeypatch):
    origen = publicar(tmp_path)
    trabajo, archivo = preparar(tmp_path, "abcdef012346")
    cancelar = Event()
    original = historial.verificar

    def verificar(carpeta, registro, indice, cancelacion=None):
        if carpeta == origen and indice == 0:
            cancelar.set()
        return original(carpeta, registro, indice, cancelacion)

    monkeypatch.setattr(historial, "verificar", verificar)
    try:
        with pytest.raises(InterruptedError):
            historial.reutilizar(archivo, trabajo, datos.leer_datos, cancelar)
        assert not list((trabajo / "salida").iterdir())
    finally:
        archivo.cerrar()


def test_argumentos_float_efectivos():
    r = registro()
    r["declaration"]["args"] = {"pasos": {"type": "float"}}
    otro = deepcopy(r)
    otro["args"]["pasos"] = 5.0
    assert cache.clave(r) == cache.clave(otro)
    otro["args"]["pasos"] = 5.1
    assert cache.clave(r) != cache.clave(otro)
