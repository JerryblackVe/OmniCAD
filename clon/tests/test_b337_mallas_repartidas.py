# -*- coding: utf-8 -*-
"""B-337: al abrir un STEP grande, procesos ayudantes mallan los cuerpos en paralelo y dejan la misma malla que el
trabajador; si un ayudante falla, lo suyo queda para el camino de siempre y no quedan procesos ni carpetas."""
import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import motor
from omnicad.timeline import calculo_aislado

MALLAR = (0.05, 0.3)


@pytest.fixture(autouse=True)
def opencascade(monkeypatch):
    monkeypatch.setattr(calculo_aislado, "AYUDANTES", 2)
    with motor.fijar_motor("opencascade"):
        yield
    calculo_aislado.soltar_ayudantes()


def _formas():
    """Una caja ya modificada por un empalme (paso anterior), un cilindro y una copia movida de la caja."""
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20, "name": "Caja"})["ok"]
    assert api.llamar(s, "fillet", {"edges": "|Z", "radius": 3, "body": "Caja"})["ok"]
    caja = s.doc.estado_final.cuerpos[next(iter(s.doc.estado_final.cuerpos))].forma
    return {"caja": caja, "cilindro": geo.cilindro(5, 30, base=(50, 0, 0)), "copia": geo.trasladar(caja, (0, 60, 0))}


def _iguales(a, b):
    for x, y in zip(a, b, strict=True):
        assert x.dtype == y.dtype and np.array_equal(x, y)


def test_los_ayudantes_dejan_la_misma_malla_que_el_trabajador():
    formas = _formas()
    calculo_aislado.preparar_ayudantes()
    carpetas = [c for _, c in calculo_aislado._ayudantes]
    hechas = calculo_aislado._mallas_repartidas(formas, MALLAR)
    assert set(hechas) == set(formas)
    for cid, forma in formas.items():
        _iguales(hechas[cid], calculo_aislado._malla(forma, *MALLAR))
    assert not calculo_aislado._ayudantes and not any(c.exists() for c in carpetas)


def test_si_un_ayudante_falla_lo_suyo_queda_para_el_trabajador():
    formas = _formas()
    calculo_aislado.preparar_ayudantes()
    muerto, carpeta = calculo_aislado._ayudantes[0]
    muerto.kill()
    muerto.wait()
    hechas = calculo_aislado._mallas_repartidas(formas, MALLAR)
    assert hechas and set(hechas) < set(formas)
    assert not calculo_aislado._ayudantes and not carpeta.exists()


def test_sin_ayudantes_preparados_no_reparte():
    assert calculo_aislado._mallas_repartidas(_formas(), MALLAR) == {}


@pytest.mark.parametrize("enviadas, arranca", [(None, True), ({"op1.c1": 1}, False)])
def test_solo_arrancan_al_abrir_el_step(monkeypatch, enviadas, arranca):
    """Un recálculo posterior del mismo documento (ya mandó cuerpos a la ventana) no paga el arranque de los ayudantes."""
    from omnicad.nucleo import aislado
    llamadas = []
    monkeypatch.setattr(aislado, "formas_enviadas", enviadas)
    monkeypatch.setattr(calculo_aislado, "preparar_ayudantes", lambda: llamadas.append(1))
    monkeypatch.setattr(aislado, "_documento", lambda receta: (_ for _ in ()).throw(RuntimeError("alto")))
    receta = {"operaciones": [{"params": {"contenido": "x" * (aislado.TEXTO_GRANDE + 1)}}]}
    with pytest.raises(RuntimeError, match="alto"):
        aislado._recalcular_documento(receta, mallar=MALLAR)
    assert bool(llamadas) is arranca
