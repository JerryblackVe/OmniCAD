"""`scripts/chequeo_kernel.py`: el aviso nocturno de versión del kernel (sin red: las consultas se inyectan)."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "chequeo_kernel", Path(__file__).resolve().parents[2] / "scripts" / "chequeo_kernel.py")
ck = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ck)

ETIQUETAS = [{"name": n} for n in ("V8_0_1", "V8_0_2", "V8_0_0_rc1", "V7_9_3", "V8_1_0_beta")]


def _red(pypi, etiquetas=ETIQUETAS, falla=None):
    def leer(url):
        if falla and falla in url:
            raise OSError("sin red")
        return {"info": {"version": pypi}} if "pypi.org" in url else etiquetas
    return leer


def test_el_pin_sale_del_requirements_real():
    pin = ck.fijada()
    assert pin[0].isdigit() and pin.count(".") >= 2


def test_ultima_occt_ignora_rc_y_beta():
    assert ck.ultima_occt(ETIQUETAS) == "8.0.2"
    assert ck.ultima_occt([{"name": "V8_0_0_rc1"}]) is None


def test_al_dia_dice_ok():
    nuevo, linea = ck.analizar("8.0.1.1.0", "8.0.1.1.0", "8.0.1")
    assert not nuevo and linea.startswith("KERNEL ok")


def test_paquete_nuevo_en_pypi_avisa_y_no_actualiza():
    nuevo, linea = ck.analizar("8.0.1.1.0", "8.0.2.1.0", "8.0.2")
    assert nuevo and "8.0.2.1.0" in linea and "rama" in linea


def test_occt_nueva_sin_paquete_avisa_que_se_espere():
    nuevo, linea = ck.analizar("8.0.1.1.0", "8.0.1.1.0", "8.0.2")
    assert nuevo and "8.0.2" in linea and "todavía no lo trae" in linea


def test_sin_occt_no_inventa_aviso():
    assert ck.analizar("8.0.1.1.0", "8.0.1.1.0", None)[0] is False


def test_chequear_con_red_simulada_usa_el_pin_real():
    pin = ck.fijada()
    assert ck.chequear(_red(pin, [{"name": "V1_0_0"}])).startswith("KERNEL ok")
    assert "KERNEL ⚠" in ck.chequear(_red("999.0.0.0.0"))


def test_sin_pypi_lo_dice_y_no_afirma_que_esta_al_dia():
    linea = ck.chequear(_red("8.0.1.1.0", falla="pypi.org"))
    assert "no se pudo consultar" in linea and "ok" not in linea


def test_github_caido_no_tapa_lo_de_pypi():
    assert "KERNEL ⚠" in ck.chequear(_red("999.0.0.0.0", falla="github"))
