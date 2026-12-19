# -*- coding: utf-8 -*-
"""H-125: el protocolo UX (regla 14) se comprueba solo: cada regla UX-n tiene su punto en la lista de control o una
exclusión escrita, y todo test que el protocolo cita existe (UX-20)."""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
TEXTO = (RAIZ / "docs/protocolo_ux.md").read_text(encoding="utf-8")


def test_cada_regla_ux_esta_en_la_lista_de_control_o_excluida():
    reglas, lista = TEXTO.split("### Lista de control", 1)
    definidas = set(re.findall(r"^- \*\*(UX-\d+) ", reglas, re.M))
    assert len(definidas) >= 23
    citadas = set(re.findall(r"UX-\d+", lista))
    assert not definidas - citadas, sorted(definidas - citadas)
    assert not citadas - definidas, sorted(citadas - definidas)


def test_los_tests_que_cita_el_protocolo_existen():
    citados = set(re.findall(r"tests/(test_\w+\.py)", TEXTO))
    assert "test_ux_protocolo.py" in citados and "test_p158_mensajes_cortos.py" in citados
    faltan = [t for t in sorted(citados) if not (RAIZ / "clon/tests" / t).exists()]
    assert not faltan, faltan
