# -*- coding: utf-8 -*-
"""P-225: el texto de un STEP importado (48 MB en el Extrusor) viaja una sola vez al trabajador: en los pedidos
siguientes (precalentar, la primera previa, cada edición) va como referencia y el trabajador lo repone. Precalentar
el documento que el trabajador ya armó no le arma la caché ni le deja la del documento anterior."""
import json
import re

import pytest
from test_abrir_externo import _step_con_estructura

from omnicad import api
from omnicad.io_archivos.abrir_externo import operacion_para_insertar
from omnicad.nucleo import aislado

TOPE = aislado.TOPE_PREVUELO_PARAMETROS


def bytes_mandados(carpeta):
    """Lo que pesa un pedido: args.json más los textos grandes que van aparte (VEL-8)."""
    args = carpeta / "args.json"
    aparte = len(json.loads(args.read_text(encoding="utf-8")).get("_textos", ()))
    return args.stat().st_size + sum((carpeta / f"texto_{n}.txt").stat().st_size for n in range(aparte))


@pytest.fixture
def envios(monkeypatch):
    """(tarea, bytes mandados: args.json y los textos que van aparte) de cada pedido al trabajador."""
    monkeypatch.setattr(aislado, "TRABAJADOR", True)
    hechos, original = [], aislado._Trabajador.enviar

    def enviar(self, tarea, datos):
        original(self, tarea, datos)
        hechos.append((tarea, bytes_mandados(self.carpeta)))

    monkeypatch.setattr(aislado._Trabajador, "enviar", enviar)
    aislado.cerrar_trabajador()
    yield hechos
    aislado.cerrar_trabajador()


@pytest.fixture
def sesion(tmp_path):
    """Una caja con empalme (cuerpo ya modificado por un paso anterior) y un STEP de más de TEXTO_GRANDE."""
    ruta = _step_con_estructura(tmp_path / "grande.step")
    relleno = ("/* relleno para pasar de TEXTO_GRANDE */\n" * (aislado.TEXTO_GRANDE // 40 + 1)).rstrip()
    ruta.write_text(re.sub(r"DATA;", lambda m: "DATA;\n" + relleno, ruta.read_text(), count=1))
    s = api.Sesion()
    assert api.llamar(s, "create_parameter", {"name": "r", "expression": "3"})["ok"]
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20, "name": "Caja"})["ok"]
    assert api.llamar(s, "fillet", {"edges": "|Z", "radius": "r", "body": "Caja"})["ok"]
    s.doc.agregar(operacion_para_insertar(ruta, s.doc.nuevo_id()))
    assert [r.estado for r in s.doc.resultados] == ["ok"] * 3 and len(s.doc.estado_final.cuerpos) == 3
    return s


def _recalcular(s):
    salida = aislado.correr_json("recalcular_documento", {"receta": s.doc.a_dict()}, TOPE)
    assert salida["errores"] == 0 and salida["cuerpos"] == 3       # el trabajador repuso el STEP
    return salida


def _bytes(envios):
    return [b for tarea, b in envios if tarea == "recalcular_documento"]


def test_el_texto_del_step_viaja_una_vez(envios, sesion):
    _recalcular(sesion)
    assert api.llamar(sesion, "set_parameter", {"name": "r", "expression": "4"})["ok"]     # edita el cuerpo empalmado
    _recalcular(sesion)
    primero, *siguientes = _bytes(envios)
    assert primero > aislado.TEXTO_GRANDE and siguientes and all(50 * b < aislado.TEXTO_GRANDE for b in siguientes)


def test_precalentar_lo_ya_armado_no_arma_cache_ni_deja_la_anterior(envios, sesion, monkeypatch):
    _recalcular(sesion)
    t = aislado._trabajador
    t.con_cache, t.ahorro_cache = False, 99.0           # lo que dejó el documento anterior
    monkeypatch.setattr(aislado, "_cache_para_trabajador", lambda doc: pytest.fail("armó la caché de lo ya armado"))
    aislado.precalentar(sesion.doc.a_dict(), sesion.doc)
    assert envios[-1][0] == "calentar" and envios[-1][1] < aislado.TEXTO_GRANDE / 50
    assert t.con_cache and t.ahorro_cache is None       # armó al abrir: no se sabe lo que costaría otro (no se corta)


def test_si_el_trabajador_no_tiene_el_texto_se_manda_entero(envios, sesion):
    _recalcular(sesion)
    aislado._trabajador.textos = {(7, "contenido"): t for t in aislado._trabajador.textos.values()}   # desparejo
    _recalcular(sesion)
    assert [b > aislado.TEXTO_GRANDE for b in _bytes(envios)] == [True, False, True]
