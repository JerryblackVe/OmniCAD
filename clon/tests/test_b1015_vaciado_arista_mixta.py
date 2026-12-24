"""B-1015: el vaciado afilado de la solevación ancha de B-1014 esperaba 65 + 50 s a que el kernel fallara antes del plan B.
Una arista entre dos caras curvas que es tangente en una parte y viva en otra (círculo → polígono) hace fallar siempre la
unión afilada del kernel: con una así se va directo al plan B."""
import pytest
from OCP.GeomAbs import GeomAbs_Arc

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm
from test_b1014_vaciado_solevacion_ancha import _solevacion_ancha
from test_solevacion_lisa import ALTO, _circulo, _ranura, sc


def test_con_arista_mixta_va_al_plan_b_sin_esperar_al_kernel(monkeypatch):
    forma = _solevacion_ancha()
    base = min(geo.caras(forma), key=lambda c: abs(geo.centro_masa(c, True)[2]))
    original = sm._cascara_una_vez

    def sin_la_afilada(f, caras, espesor, union):      # la redondeada falla en ~2 s (B-2205) y sí se prueba
        if union != GeomAbs_Arc:
            pytest.fail("esperó al kernel (~2 min en la VPS)")
        return original(f, caras, espesor, union)

    monkeypatch.setattr(sm, "_cascara_una_vez", sin_la_afilada)
    resultado = sm.vaciado(forma, [base], espesor_interior=1.0)
    assert geo.es_valida(resultado) and abs(geo.volumen_exacto(resultado) - 61654) < 100


def test_la_tina_lisa_sigue_yendo_al_kernel():
    """Una sola pared lateral: el kernel la vacía (el plan B no puede con 0,5 ni 2 mm)."""
    assert not sm._arista_mixta(sc.solevar([_circulo(30, 0), _ranura(ALTO)]))


def test_la_arista_mixta_se_ve_en_un_cuerpo_ya_cortado():
    """B-453: la vía rápida se prueba sobre un cuerpo modificado por un paso anterior."""
    cortada = geo.booleano(_solevacion_ancha(), geo.caja(20, 20, 20, (100, 20, 40)), "cortar")
    assert geo.es_valida(cortada) and sm._arista_mixta(cortada)


def test_si_no_se_puede_medir_decide_el_kernel(monkeypatch):
    monkeypatch.setattr(sm, "_normal_en_arista", lambda *a: 1 / 0)
    assert not sm._arista_mixta(_solevacion_ancha())
