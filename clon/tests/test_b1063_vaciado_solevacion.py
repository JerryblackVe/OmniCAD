"""B-1063: el vaciado de un cuerpo cerrado (sin caras quitadas) de una solevación de secciones desfasadas no terminaba: el
desfase del kernel (`BRepOffsetAPI_MakeOffsetShape`) pasa de 280 s, y Aceptar esperaba 900 s. Ahora un cuerpo libre se
desfasa en un proceso aparte con tope (`TOPE_DESFASE`) y sale un error de 1 renglón."""
import json
import time
from pathlib import Path

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm
from omnicad.timeline.documento import Documento

RECETA = json.loads((Path(__file__).parent / "datos" / "b1063_receta.json").read_text(encoding="utf-8"))   # reporte del 6/12


def test_el_vaciado_que_el_kernel_no_termina_se_corta_con_un_error_corto(monkeypatch):
    (forma,) = (c.forma for c in Documento.desde_dict(RECETA).estado_final.cuerpos.values())
    assert geo.es_forma_libre(forma)
    monkeypatch.setattr(sm, "TOPE_DESFASE", 3.0)
    t = time.monotonic()
    with pytest.raises(geo.ErrorGeometria, match="No se pudo vaciar") as e:
        sm.vaciado(forma, [], espesor_interior=1.0)
    assert time.monotonic() - t < 15          # sin el tope: más de 280 s
    assert "\n" not in str(e.value) and len(str(e.value)) < 90


def test_el_vaciado_con_cara_quitada_que_el_kernel_no_termina_se_corta_igual(monkeypatch):
    """Gemelo visto en la ventana: con una cara quitada el kernel (`MakeThickSolid`) tampoco termina en esa solevación."""
    (forma,) = (c.forma for c in Documento.desde_dict(RECETA).estado_final.cuerpos.values())
    monkeypatch.setattr(sm, "TOPE_DESFASE", 3.0)
    t = time.monotonic()
    with pytest.raises(geo.ErrorGeometria, match="No se pudo vaciar") as e:
        sm.vaciado(forma, [geo.caras(forma)[3]], espesor_interior=1.0)
    assert time.monotonic() - t < 3.0 + 4.0     # un solo tope: el respaldo en el origen no repite la espera
    assert "\n" not in str(e.value) and len(str(e.value)) < 90


def test_la_cascara_de_un_cuerpo_libre_sano_sale_del_proceso_aparte():
    """Sin regresión: una caja pasada a B-spline vaciada con una cara quitada da la caja hueca."""
    forma = BRepBuilderAPI_NurbsConvert(geo.caja(40, 30, 20), True).Shape()
    assert geo.es_forma_libre(forma)
    hueco = sm._cascara_acotada(forma, [geo.caras(forma)[0]], -2.0, sm.GeomAbs_Arc)
    assert geo.es_valida(hueco) and 0 < geo.volumen_exacto(hueco) < geo.volumen_exacto(forma)


def test_un_cuerpo_con_caras_libres_sano_se_desfasa_en_el_proceso_aparte():
    """Sin regresión: el camino aparte devuelve el hueco de un cuerpo libre sano (una caja pasada a B-spline)."""
    forma = BRepBuilderAPI_NurbsConvert(geo.caja(40, 30, 20), True).Shape()
    assert geo.es_forma_libre(forma)
    hueco = sm._desfase_acotado(forma, -1.0, sm.GeomAbs_Arc)
    assert geo.es_valida(hueco) and 0 < geo.volumen_exacto(hueco) < geo.volumen_exacto(forma)


def test_solevar_no_revisa_la_segunda_variante_si_la_primera_esta_sana(monkeypatch):
    """B-1066: armar esa receta pagaba 3 revisiones de autointersecciones en proceso aparte (~2 s cada una); la de la
    variante «sin ajuste» solo importa si la primera se pliega, así que sobra: quedan 2 (la del paso la exige B-462)."""
    from omnicad.nucleo import aislado
    tareas = []
    real = aislado.correr

    def contar(tarea, *a, **k):
        tareas.append(tarea)
        return real(tarea, *a, **k)
    monkeypatch.setattr(aislado, "correr", contar)
    (forma,) = (c.forma for c in Documento.desde_dict(RECETA).estado_final.cuerpos.values())
    assert geo.es_valida(forma) and geo.volumen_exacto(forma) > 0
    assert tareas.count("autointersecciones") == 2, tareas


def test_la_holgura_que_el_kernel_no_puede_no_habla_de_vaciar(monkeypatch):
    for error in (sm._DesfaseNoTermina("No se pudo vaciar: x"), geo.ErrorGeometria("El vaciado falló: y")):
        def falla(*_a, error=error):
            raise error
        monkeypatch.setattr(sm, "_desfase_cuerpo", falla)
        with pytest.raises(geo.ErrorGeometria, match="holgura") as e:
            sm.agrandar_con_holgura(BRepBuilderAPI_NurbsConvert(geo.caja(10, 10, 10), True).Shape(), 1.0)
        assert "vaci" not in str(e.value) and "\n" not in str(e.value)


def _kernel_que_tarda(monkeypatch, segundos):
    """B-1076: el kernel sano de la tina círculo → ranura tarda 18–21 s en esta PC (pared B-spline de grado 14 y 4527
    polos): un `aislado.correr` que se corta cuando el tope es menor que lo que 'tardaría'."""
    from omnicad.nucleo import aislado
    real = aislado.correr
    topes = []

    def correr(tarea, forma, plazo, **kw):
        topes.append(plazo)
        if segundos > plazo:
            raise aislado.TiempoAgotado(f"simulado: {segundos} s > {plazo} s")
        return real(tarea, forma, plazo, **kw)

    monkeypatch.setattr(aislado, "correr", correr)
    return topes


def test_un_vaciado_sano_que_tarda_30_s_con_la_pc_cargada_no_se_corta(monkeypatch):
    """B-1076: con el tope de 25 s, el kernel de la tina (≈ 20 s) pasaba de largo en cuanto la PC se cargaba: un
    resultado sano se rechazaba con «el kernel no termina». Con 60 s entra con 3× de margen."""
    forma = BRepBuilderAPI_NurbsConvert(geo.caja(40, 30, 20), True).Shape()
    topes = _kernel_que_tarda(monkeypatch, 30.0)
    hueco = sm._cascara_acotada(forma, [geo.caras(forma)[0]], -2.0, sm.GeomAbs_Arc)
    assert topes and geo.es_valida(hueco) and 0 < geo.volumen_exacto(hueco) < geo.volumen_exacto(forma)


def test_un_vaciado_que_tarda_80_s_sigue_cortandose(monkeypatch):
    """B-1076: el tope más alto no vuelve a esperar lo que B-1063 cortó (más de 75 s: el kernel no termina)."""
    forma = BRepBuilderAPI_NurbsConvert(geo.caja(40, 30, 20), True).Shape()
    _kernel_que_tarda(monkeypatch, 80.0)
    with pytest.raises(sm._DesfaseNoTermina, match="No se pudo vaciar"):
        sm._cascara_acotada(forma, [geo.caras(forma)[0]], -2.0, sm.GeomAbs_Arc)
