# -*- coding: utf-8 -*-
"""VEL-8: el texto de un STEP importado no pasa por `json.dumps` en la ventana (con 57 MB retenía el GIL ~0,25 s y la
ventana se quedaba quieta): va en un archivo aparte, por cualquiera de los tres caminos de envío."""
import json
import time
from types import SimpleNamespace

import pytest
from test_p225_texto_step_una_vez import TOPE, sesion  # noqa: F401 — la fixture: caja empalmada + STEP grande

from omnicad.nucleo import aislado


@pytest.fixture
def mayor_json(monkeypatch):
    """[largo del JSON más grande que armó `aislado` en este proceso]."""
    mayor = [0]

    def dumps(*args, **kwargs):
        texto = json.dumps(*args, **kwargs)
        mayor[0] = max(mayor[0], len(texto))
        return texto

    monkeypatch.setattr(aislado, "json", SimpleNamespace(dumps=dumps, loads=json.loads))
    aislado.cerrar_trabajador()
    yield mayor
    aislado.cerrar_trabajador()


@pytest.mark.parametrize("trabajador", [True, False], ids=["trabajador", "una_tarea"])
@pytest.mark.parametrize("previa", [False, True], ids=["calculo", "previa"])
def test_el_step_no_pasa_por_json(mayor_json, monkeypatch, sesion, trabajador, previa):  # noqa: F811
    monkeypatch.setattr(aislado, "TRABAJADOR", trabajador)
    datos = {"receta": sesion.doc.a_dict()}
    if previa:
        calculo, fin = aislado.CalculoPendiente("recalcular_documento", datos, TOPE), time.time() + TOPE
        while (salida := calculo.sondear()) is None and time.time() < fin:
            time.sleep(0.02)
    else:
        salida = aislado.correr_json("recalcular_documento", datos, TOPE)
    assert salida["errores"] == 0 and salida["cuerpos"] == 3        # el otro proceso recibió el STEP entero
    assert 0 < mayor_json[0] < aislado.TEXTO_GRANDE / 50


def test_los_textos_llegan_iguales_y_la_receta_no_hace_leer_archivos(tmp_path):
    texto = "ISO-10303-21;\r\nñ 'comillas' \\ barra \ud800 suelto\n" * 30000      # fines de línea y un sustituto suelto
    assert len(texto) > aislado.TEXTO_GRANDE
    ajeno = {"__texto_en__": "../secreto.txt"}          # lo que podría traer un archivo de otro: no se lee nada por él
    datos = {"receta": {"operaciones": [{"params": {"a": texto, "n": 1, "x": ajeno}},
                                        {"params": {"b": texto + "2"}}]}}
    aislado._escribir_args(tmp_path, datos)
    assert (tmp_path / "args.json").stat().st_size < 1000
    assert aislado._leer_args(tmp_path) == datos
    assert datos["receta"]["operaciones"][0]["params"]["a"] is texto      # los datos de quien pide no se tocan


def test_si_el_archivo_del_texto_queda_trabado_calcula_igual(mayor_json, monkeypatch, sesion):  # noqa: F811
    """Vía rápida: con el texto trabado en la carpeta del trabajador (antivirus), lo hace un hijo de una sola tarea."""
    monkeypatch.setattr(aislado, "TRABAJADOR", True)
    real, trabados = aislado._escribir_texto, []

    def escribir(ruta, texto):
        if ruta.parent.name.startswith("omnicad_trabajador_"):
            trabados.append(ruta)
            raise PermissionError("trabado")
        real(ruta, texto)

    monkeypatch.setattr(aislado, "_escribir_texto", escribir)
    salida = aislado.correr_json("recalcular_documento", {"receta": sesion.doc.a_dict()}, TOPE)
    assert trabados and salida["errores"] == 0 and salida["cuerpos"] == 3
