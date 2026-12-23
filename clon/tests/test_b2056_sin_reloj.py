# -*- coding: utf-8 -*-
"""B-2056: con la PC cargada el resultado no cambia: esperar CPU no gasta el presupuesto de reintentos de una booleana."""
import itertools
import time

import pytest
from test_b1014_vaciado_solevacion_ancha import _solevacion_ancha
from test_solevacion_lisa import ALTO, _circulo, _ranura

from omnicad.nucleo import aislado
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import solidos_modificar as sm
from omnicad.nucleo import superficies as sf


def test_los_reintentos_de_una_booleana_no_se_cortan_por_esperar_cpu(monkeypatch):
    reloj = itertools.count(0.0, 10.0)                    # cada mirada: 10 s de pared…
    monkeypatch.setattr(geo.time, "monotonic", lambda: next(reloj))
    monkeypatch.setattr(geo.time, "process_time", lambda: 0.0)      # …sin que el proceso haya trabajado nada
    pasadas = []
    monkeypatch.setattr(geo, "_booleana", lambda *a, **k: pasadas.append(1) or (geo.caja(1, 1, 1), ()))
    monkeypatch.setattr(geo, "_problema_booleana",
                        lambda *a, **k: None if len(pasadas) == 8 else (1, "2 libres", 2))
    a, b = geo.caja(10, 10, 10), geo.caja(5, 5, 5)
    assert geo._booleana_verificada(a, b, "unir", None, None) is not None
    assert len(pasadas) == 8             # con el reloj solo, se cortaba tras la primera


def _cortar(error):
    def correr(tarea, forma, tope, **args):
        raise error
    return correr


@pytest.mark.parametrize("error, dice", [(aislado.TiempoAgotado("x"), "se cortó por tiempo"),
                                         (aislado.SinMemoria("x"), "faltó memoria")])
def test_un_corte_al_engrosar_o_vaciar_dice_que_fue_el_corte(monkeypatch, error, dice):
    """Antes: «probá menos» (engrosar) y el plan B del vaciado se rendía en silencio."""
    lamina = sc.solevar([_circulo(30, 0), _ranura(ALTO)], solido=False)
    pieza = _solevacion_ancha()
    base = min(geo.caras(pieza), key=lambda c: abs(geo.centro_masa(c, True)[2]))
    monkeypatch.setattr(aislado, "correr", _cortar(error))
    with pytest.raises(geo.ErrorRecursos, match=dice):
        sf.engrosar_superficie(lamina, 0.5)
    with pytest.raises(geo.ErrorRecursos, match=dice):
        sm._cascara_por_desfase(pieza, [base], 1.0)


def test_el_hijo_matado_por_memoria_se_reconoce():
    assert isinstance(aislado._caida(0xC0000017, b""), aislado.SinMemoria)
    assert isinstance(aislado._caida(1, b"MemoryError: \n"), aislado.SinMemoria)
    assert aislado._caida(1, b"ValueError: x").motivo is None


def test_el_tope_del_trabajador_no_cuenta_su_arranque(tmp_path):
    """B-1697: el proceso tarda 0,4 s en despertar (arranque) y 0,05 s en calcularse, con tope de 0,2 s."""
    t = aislado._Trabajador.__new__(aislado._Trabajador)
    t.carpeta, inicio = tmp_path, time.monotonic()

    def termino():
        paso = time.monotonic() - inicio
        if paso > 0.4:
            (tmp_path / "despierto").touch()
        return paso > 0.45

    t.enviar, t.perdido, t.termino, t.recoger = lambda *a: None, lambda: False, termino, lambda: {"ok": 1}
    t.cerrar = lambda: None
    assert t.pedir("con_forma", {}, 0.2, None) == {"ok": 1}


def test_una_booleana_que_falla_en_el_kernel_se_repite_en_serie(monkeypatch):
    modos = []

    def pasada(a, b, operacion, **k):
        modos.append(k.get("paralelo", True))
        if modos[-1]:
            raise geo.ErrorGeometria("La operación 'unir' falló en el kernel.")
        return geo.caja(1, 1, 1), ()

    monkeypatch.setattr(geo, "_booleana", pasada)
    monkeypatch.setattr(geo, "_problema_booleana", lambda *a, **k: None)
    assert geo._booleana_verificada(geo.caja(10, 10, 10), geo.caja(5, 5, 5), "unir", None, None) is not None
    assert modos == [True, False]


@pytest.mark.parametrize("llamar, texto", [
    (lambda: sm.agrandar_con_holgura(geo.caja(10, 10, 10), 0.2), "Holgura de 0.2 mm: se cortó por tiempo."),
    (lambda: sm._desfase_en_su_lugar(geo.caja(10, 10, 10), -1.0, sm.GeomAbs_Arc), sm._NO_TERMINA_DESFASE),
])
def test_un_corte_por_recursos_no_se_reintenta_ni_se_reemplaza(monkeypatch, llamar, texto):
    veces = []

    def cortado(*_a, **_k):
        veces.append(1)
        raise geo.ErrorRecursos(sm._NO_TERMINA_DESFASE)
    monkeypatch.setattr(sm, "_prisma_agrandado", lambda *a: None)
    monkeypatch.setattr(sm, "_desfase_intento", cortado)
    with pytest.raises(geo.ErrorRecursos) as caido:
        llamar()
    assert str(caido.value) == texto and len(texto) <= 45 and len(veces) == 1
