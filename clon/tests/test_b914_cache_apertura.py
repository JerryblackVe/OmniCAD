# -*- coding: utf-8 -*-
"""B-914: una caché recalculada al abrir no requiere volver a guardar el proyecto, y uno guardado con otra versión se ve
enseguida con sus cuerpos finales guardados, sin ejecutar ningún paso, mientras se verifica."""
import json
import math
import os
import time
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
    _inservible(ruta)
    return ruta, tmp_path / "datos" / "OmniCAD" / "cache" / "apertura"


def _inservible(ruta):
    """La caché del proyecto no se puede usar (otro formato): se recalcula al abrir. Una de otra versión sí se usa (B-2470)."""
    _cambiar_miembro(ruta, "cache/pasos.json", lambda meta: meta.update(version=0))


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
    os.utime(anterior, (time.time() + 100, time.time() + 100))      # B-1070: más nueva que la recién guardada
    monkeypatch.setattr(proyecto, "TOPE_TOTAL_CACHE_LOCAL", 4096)
    assert _volumen(proyecto.abrir(ruta)) == pytest.approx(7000)
    assert not vencida.exists() and not anterior.exists()
    (entrada,) = carpeta.glob("*.zip")
    assert entrada.stat().st_size <= 4096


@pytest.mark.parametrize("danada", [False, True])
def test_cache_local_trae_los_pasos_rapidos_en_binario(tmp_path, monkeypatch, danada):
    """B-914: la caché local guarda también los pasos que el proyecto no guarda por rápidos (el Brazo rehacía 327 al
    reabrir, 0,45 s), en BREP binario; si el binario está dañado se recalcula, sin error."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    monkeypatch.setattr(documento, "_SEGUNDOS_CACHE", 1e9)       # ningún paso es «lento»
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 30, "width": 20, "height": 10})["ok"]
    assert api.llamar(sesion, "fillet", {"edges": "|Z", "body": "Cuerpo1", "radius": 2})["ok"]
    ruta = tmp_path / "pieza.omnicad"
    proyecto.guardar(sesion.doc, ruta)
    volumen = _volumen(proyecto.abrir(ruta))
    assert volumen == pytest.approx(6000 - 40 * (4 - math.pi))
    (entrada,) = (tmp_path / "datos" / "OmniCAD" / "cache" / "apertura").glob("*.zip")
    with zipfile.ZipFile(entrada) as z:
        assert "cache/cuerpos.bin" in z.namelist() and "cache/cuerpos.brep" not in z.namelist()
        assert len(json.loads(z.read("cache/pasos.json"))["pasos"]) == 2
        miembros = {n: z.read(n) for n in z.namelist()}
    if danada:
        miembros["cache/cuerpos.bin"] = b"no soy un BREP"
        with zipfile.ZipFile(entrada, "w", zipfile.ZIP_DEFLATED) as z:
            for n, contenido in miembros.items():
                z.writestr(n, contenido)
    else:
        for op in sesion.doc.operaciones:
            monkeypatch.setattr(type(op), "ejecutar", lambda *a, **k: pytest.fail("Reabrir ejecutó un paso."))
    assert _volumen(proyecto.abrir(ruta)) == pytest.approx(volumen)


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


@pytest.mark.parametrize("caso", ["otra_receta", "incompleta", "sin_finales", "danada"])
def test_cuerpos_guardados_que_no_sirven_esperan_la_verificacion(tmp_path, monkeypatch, caso):
    ruta, _ = _pieza_de_otra_version(tmp_path, monkeypatch)
    cambios = {"otra_receta": lambda meta: meta.update(huella="otra"),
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


def test_reapertura_toma_las_mallas_del_visor_de_la_cache_local(tmp_path, monkeypatch):
    """B-914: el trabajador guarda las mallas del visor al abrir y la reapertura las toma sin mallar (cuerpo con empalme:
    lo modificó un paso posterior). Una caché rota o de otro cuerpo se ignora y se malla como siempre."""
    import numpy as np
    from omnicad.timeline import calculo_aislado

    ruta, _ = _pieza_de_otra_version(tmp_path, monkeypatch)
    for nombre, valor in (("formas_enviadas", {}), ("estados_enviados", []), ("documento_vivo", None)):
        monkeypatch.setattr(aislado, nombre, valor)                       # como en el trabajador
    monkeypatch.setattr(calculo_aislado, "_codificar", lambda datos, *a, **k: datos)
    mallar = [None, 0.5]
    destino = proyecto.ruta_mallas_local(ruta, mallar)

    def mallas():
        return aislado._prevuelo_abrir(str(ruta), mallar)["calculo"]["mallas"]

    primera = mallas()
    calculo_aislado.guardar_mallas()
    assert destino.is_file()
    with monkeypatch.context() as m:
        m.setattr(calculo_aislado, "_malla", lambda *a, **k: pytest.fail("La reapertura volvió a mallar."))
        segunda = mallas()
    assert calculo_aislado._mallas_por_guardar is None              # no faltó ninguna: no se reescribe
    (cid,) = primera
    assert all(np.array_equal(x, y) for x, y in zip(primera[cid], segunda[cid], strict=True))
    destino.write_bytes(b"no es un npz")
    assert all(np.array_equal(x, y) for x, y in zip(primera[cid], mallas()[cid], strict=True))
    calculo_aislado.guardar_mallas()
    forma = aislado.documento_vivo.estado_final.cuerpos[cid].forma
    assert set(proyecto.leer_mallas_local(destino, {cid: forma})) == {cid}
    # una caja sin empalme (otra cantidad de caras) no toma la malla guardada del cuerpo con empalme
    assert proyecto.leer_mallas_local(destino, {cid: geo.caja(30, 20, 10)}) == {}


def test_interpolar_spline_larga_resuelve_dispersa_igual_que_densa(monkeypatch):
    """B-914: con más de 64 puntos la matriz de banda se resuelve dispersa (las 11 splines del Brazo tardaban 1,2 s
    al abrir); da lo mismo que la densa, y una singular cae a mínimos cuadrados."""
    import math

    import numpy as np

    from omnicad.restricciones import boceto_geometria as bg
    puntos = [(i * 0.7, 10 * math.sin(i * 0.05)) for i in range(300)]
    for cerrada in (False, True):
        dispersa = bg.interpolar_spline(puntos, cerrada=cerrada)[0]
        with monkeypatch.context() as m:
            m.setattr(bg, "_resolver_lineal", lambda A, B: np.linalg.solve(A, B))
            densa = bg.interpolar_spline(puntos, cerrada=cerrada)[0]
        assert np.allclose(dispersa, densa, atol=1e-9)
    singular = bg._resolver_lineal(np.ones((100, 100)), np.ones((100, 2)))
    assert singular.shape == (100, 2) and np.allclose(singular, 0.01)


def test_proyecto_grande_reabre_en_la_ventana_desde_la_cache_local(tmp_path, monkeypatch):
    """B-914: la caché local de un proyecto grande la dejó el proceso aparte al abrirlo (ya pasó el ensayo): la reapertura
    arma el documento en la ventana con las mallas guardadas, y el trabajador lo arma de esa misma caché (cuerpo con
    empalme: lo modificó un paso posterior). Con la caché rota vuelve al proceso aparte."""
    import numpy as np
    from omnicad.timeline import calculo_aislado

    class Aparte(Exception):
        pass

    ruta, volumen = _pieza_de_otra_version(tmp_path, monkeypatch)
    monkeypatch.setattr(documento, "_SEGUNDOS_CACHE", 0)
    monkeypatch.setattr(aislado, "UMBRAL_PREVUELO_PARAMETROS", 1)
    _inservible(ruta)
    mallar = (None, 0.5)
    with monkeypatch.context() as m:                     # la primera apertura, como en el proceso aparte
        m.setattr(aislado, "EN_HIJO", True)
        primera = proyecto.abrir(ruta)
    ((cid, cuerpo),) = primera.estado_final.cuerpos.items()
    malla = calculo_aislado._malla(cuerpo.forma, *mallar)
    proyecto.guardar_mallas_local(proyecto.ruta_mallas_local(ruta, mallar), {cid: malla}, {cid: cuerpo})

    def aparte(*a, **k):
        raise Aparte

    monkeypatch.setattr(aislado, "MALLAR", mallar)
    monkeypatch.setattr(aislado, "correr_json", aparte)
    abierto = proyecto.abrir(ruta, aparte=True)
    assert _volumen(abierto) == pytest.approx(volumen) and abierto._abierto_de_cache_local
    assert all(np.array_equal(x, y) for x, y in zip(malla, abierto.estado_final._mallas_hijo[cid], strict=True))
    # el trabajador: la misma caché, sin ejecutar el empalme
    for nombre, valor in (("formas_enviadas", {}), ("estados_enviados", []), ("documento_vivo", None)):
        monkeypatch.setattr(aislado, nombre, valor)
    with monkeypatch.context() as m:
        m.setattr(type(abierto.operaciones[-1]), "ejecutar", lambda *a, **k: pytest.fail("El trabajador rehízo el empalme."))
        aislado._calentar(abierto.a_dict(), ruta=str(ruta))
    assert _volumen(aislado.documento_vivo) == pytest.approx(volumen)
    for local in (tmp_path / "datos").rglob("*.zip"):
        local.write_bytes(b"no es un zip")
    with pytest.raises(Aparte):
        proyecto.abrir(ruta, aparte=True)
