"""Lote 44 de Boceto: filas de nivel 2 que quedaban abiertas."""
import math

import pytest

from omnicad.restricciones import resolver
import test_boceto_cola_37b as cola
from test_boceto_cola_37b import _seguir_con

app_qt, ventana_del_modulo, ventana = cola.app_qt, cola.ventana_del_modulo, cola.ventana      # las mismas fixtures


# ------------------------------------------------------------ B-2250: ángulo por parámetro al seguir una línea
@pytest.mark.parametrize("inicial", [210, 100, -30, 500])
def test_b2250_el_angulo_por_parametro_vale_para_cualquier_valor(ventana, inicial):
    ventana.doc.parametros.agregar("giro", f"{inicial} deg", "angulo")
    lz, _ = _seguir_con(ventana, "giro", (15, 8))
    (cota,) = [c for c in lz.b.cotas.values() if c.tipo == "angulo"]
    for grados in (100, 210, -30, 400, inicial):
        r = resolver(lz.b, {cota.id: lz.evaluar(cota.expresion.replace("giro", f"({grados} deg)"), "angulo")})
        desvio = math.degrees(math.acos(math.cos(math.radians(grados))))
        assert r.ok, (grados, cota.expresion, r.mensaje)
        assert lz.b.medir_cota("angulo", cota.entidades) == pytest.approx(desvio, abs=1e-4) or \
            lz.b.medir_cota("angulo", cota.entidades) == pytest.approx(180 - desvio, abs=1e-4)
