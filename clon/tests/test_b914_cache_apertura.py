# -*- coding: utf-8 -*-
"""B-914: una caché recalculada al abrir no requiere volver a guardar el proyecto, y uno guardado con otra versión se ve
enseguida con sus cuerpos finales guardados, sin ejecutar ningún paso, mientras se verifica."""
import json
import os
import zipfile

import pytest

from omnicad import api
from omnicad.io_archivos import proyecto
from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.timeline import documento, operaciones


def _cambiar_miembro(ruta, nombre, cambiar):
    with zipfile.ZipFile(ruta) as z:
        miembros = {n: z.read(n) for n in z.namelist()}
    datos = json.loads(miembros[nombre])
    cambiar(datos)
    miembros[nombre] = json.dumps(datos).encode()
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        for n, contenido in miembros.items():
            z.writestr(n, contenido)


@pytest.fixture
def pieza(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    monkeypatch.setattr(documento, "_SEGUNDOS_CACHE", 0)
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_parameter", {"name": "largo", "expression": "30"})["ok"]
    assert api.llamar(sesion, "create_box", {"length": "largo", "width": 20, "height": 10})["ok"]
    assert api.llamar(sesion, "set_parameter", {"name": "largo", "expression": "35"})["ok"]
    ruta = tmp_path / "pieza.omnicad"
    proyecto.guardar(sesion.doc, ruta)
    _cambiar_miembro(ruta, "cache/pasos.json", lambda meta: meta.update(codigo="código anterior"))
    return ruta, tmp_path / "datos" / "OmniCAD" / "cache" / "apertura"


def _volumen(doc):
    return geo.volumen(next(iter(doc.estado_final.cuerpos.values())).forma)


def test_reabre_proyecto_modificado_sin_recalcular_y_sin_guardarlo(pieza, monkeypatch):
    ruta, carpeta = pieza
    original, fecha = ruta.read_bytes(), ruta.stat().st_mtime_ns
    calculado = proyecto.abrir(ruta)
    assert _volumen(calculado) == pytest.approx(7000)
    assert len(list(carpeta.glob("*.zip"))) == 1
    assert proyecto.abrir_sin_verificar(ruta) is None

    def recalculo(*args, **kwargs):
        pytest.fail("La segunda apertura volvió a ejecutar la caja.")

    with monkeypatch.context() as m:
        m.setattr(type(calculado.operaciones[0]), "ejecutar", recalculo)
        abierto = proyecto.abrir(ruta)
    assert _volumen(abierto) == pytest.approx(7000)
    assert not abierto.modificado
    assert ruta.read_bytes() == original and ruta.stat().st_mtime_ns == fecha
    assert api.llamar(api.Sesion(abierto), "set_parameter", {"name": "largo", "expression": "40"})["ok"]
    assert _volumen(abierto) == pytest.approx(8000)


@pytest.mark.parametrize("caso", ["archivo", "codigo", "rota", "grande", "descomprimida", "sin_permiso"])
def test_cache_local_no_valida_no_impide_abrir(pieza, monkeypatch, caso):
    ruta, carpeta = pieza
    proyecto.abrir(ruta)
    (entrada,) = carpeta.glob("*.zip")
    if caso == "archivo":
        # Mismos bytes de receta, distinto ZIP: la clave identifica todo el archivo.
        with zipfile.ZipFile(ruta, "a") as z:
            z.comment = b"otro archivo"
    elif caso == "codigo":
        monkeypatch.setattr(proyecto, "_huella_codigo", lambda: "código nuevo")
    elif caso == "rota":
        entrada.write_bytes(b"no es un ZIP")
    elif caso == "grande":
        monkeypatch.setattr(proyecto, "TOPE_CACHE_LOCAL", 1)
    elif caso == "descomprimida":
        with zipfile.ZipFile(entrada, "a", zipfile.ZIP_DEFLATED) as z:
            z.writestr("relleno", b"x" * 8192)
        assert entrada.stat().st_size < 8192
        monkeypatch.setattr(proyecto, "TOPE_CACHE_LOCAL", entrada.stat().st_size)
    else:
        monkeypatch.setattr(proyecto, "carpeta_datos", lambda: ruta)

    desde_dict = documento.Documento.desde_dict

    def sin_cache(receta, cache=None, **opciones):
        assert cache is None
        return desde_dict(receta, cache, **opciones)

    monkeypatch.setattr(documento.Documento, "desde_dict", sin_cache)
    assert _volumen(proyecto.abrir(ruta)) == pytest.approx(7000)
    if caso in ("archivo", "codigo"):
        assert len(list(carpeta.glob("*.zip"))) == 2
    if caso == "rota":
        assert zipfile.is_zipfile(entrada)


def test_cache_local_limpia_vencidas_y_limita_el_total(pieza, monkeypatch):
    ruta, carpeta = pieza
    carpeta.mkdir(parents=True)
    vencida, anterior = (carpeta / (letra * 64 + ".zip") for letra in "ab")
    for entrada in (vencida, anterior):
        entrada.write_bytes(b"x" * 4096)
    os.utime(vencida, (1, 1))
    monkeypatch.setattr(proyecto, "TOPE_TOTAL_CACHE_LOCAL", 4096)
    assert _volumen(proyecto.abrir(ruta)) == pytest.approx(7000)
    assert not vencida.exists() and not anterior.exists()
    (entrada,) = carpeta.glob("*.zip")
    assert entrada.stat().st_size <= 4096


def _pieza_de_otra_version(tmp_path, monkeypatch):
    """Caja con empalme guardada con otra versión: su cuerpo final ya lo modificó un paso posterior al que lo creó."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 30, "width": 20, "height": 10})["ok"]
    assert api.llamar(sesion, "fillet", {"edges": ">Z", "radius": 3})["ok"]
    ruta = tmp_path / "pieza.omnicad"
    with monkeypatch.context() as m:
        m.setattr(proyecto, "VERSION", "0.0.0-otra")
        m.setattr(documento, "_SEGUNDOS_CACHE", 0)
        proyecto.guardar(sesion.doc, ruta)
    return ruta, _volumen(sesion.doc)


def test_vista_de_otra_version_sale_de_los_cuerpos_guardados_sin_ejecutar_pasos(tmp_path, monkeypatch):
    ruta, volumen = _pieza_de_otra_version(tmp_path, monkeypatch)
    assert volumen < 30 * 20 * 10

    def ejecutar(*args, **kwargs):
        pytest.fail("La vista guardada ejecutó un paso.")

    with monkeypatch.context() as m:
        for clase in operaciones.TIPOS_OPERACION.values():
            m.setattr(clase, "ejecutar", ejecutar)
        estado = proyecto.estado_guardado(ruta)
    (cuerpo,) = estado.cuerpos.values()
    assert geo.es_valida(cuerpo.forma) and geo.volumen(cuerpo.forma) == pytest.approx(volumen)
    assert cuerpo.tipo == "solido"


def test_el_proceso_aparte_tampoco_ejecuta_pasos(tmp_path, monkeypatch):
    """En el hijo no se puede espiar `ejecutar`: un paso que esta versión no conoce haría fallar cualquier recálculo."""
    ruta, volumen = _pieza_de_otra_version(tmp_path, monkeypatch)
    with zipfile.ZipFile(ruta) as z:
        receta = json.loads(z.read("receta.json"))
    receta["operaciones"].append({"tipo": "op_de_una_version_nueva", "id": "op99", "p": {}})
    _cambiar_miembro(ruta, "receta.json", lambda datos: datos.update(receta))
    with zipfile.ZipFile(ruta) as z:
        huella = proyecto._huella(z.read("receta.json"), "0.0.0-otra")
    _cambiar_miembro(ruta, "cache/pasos.json", lambda meta: meta.update(huella=huella))
    monkeypatch.setattr(aislado, "MALLAR", (None, 0.5))     # el detalle del visor, como lo fija la ventana
    try:
        estado = proyecto.abrir_sin_verificar(ruta)
    finally:
        aislado.cerrar_trabajador()
    (cuerpo,) = estado.cuerpos.values()
    assert geo.volumen(cuerpo.forma) == pytest.approx(volumen)
    assert set(estado._mallas_hijo) == {cuerpo.id}          # las mallas las hizo el hijo


@pytest.mark.parametrize("caso", ["otra_receta", "otro_motor", "incompleta", "sin_finales", "danada"])
def test_cuerpos_guardados_que_no_sirven_esperan_la_verificacion(tmp_path, monkeypatch, caso):
    ruta, _ = _pieza_de_otra_version(tmp_path, monkeypatch)
    cambios = {"otra_receta": lambda meta: meta.update(huella="otra"), "otro_motor": lambda meta: meta.update(motor="omnikernel"),
               "incompleta": lambda meta: meta.update(finales=99), "sin_finales": lambda meta: meta.pop("finales"),
               "danada": lambda meta: None}
    _cambiar_miembro(ruta, "cache/pasos.json", cambios[caso])
    if caso == "danada":
        with zipfile.ZipFile(ruta) as z:
            miembros = {n: z.read(n) for n in z.namelist()}
        with zipfile.ZipFile(ruta, "w") as z:
            for n, contenido in miembros.items():
                z.writestr(n, b"no es un brep" if n == "cache/cuerpos.brep" else contenido)
    with pytest.raises(proyecto.ErrorProyecto):
        proyecto.estado_guardado(ruta)
    try:
        assert proyecto.abrir_sin_verificar(ruta) is None
    finally:
        aislado.cerrar_trabajador()
