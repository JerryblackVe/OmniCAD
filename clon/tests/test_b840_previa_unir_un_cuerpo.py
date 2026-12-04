# -*- coding: utf-8 -*-
"""B-840: la previa aproximada de Extruir › Unir dibuja solo la herramienta; para el aviso de «No tocó» basta un cuerpo
que la toque, así que no mide los demás (en el logo, un cuerpo cerca que no tocaba pagaba `se_tocan` entero)."""
import pytest

from omnicad.nucleo import geometria as geo
from omnicad.restricciones.boceto import Boceto
from omnicad.timeline import operaciones as ops
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva


def _documento(alto_boceto):
    """Placa ya modificada por un paso anterior (un agujero) y una esfera aparte cuya caja envuelve a la herramienta
    sin tocarla; la herramienta, un cilindro de 5 mm que nace en el boceto a `alto_boceto`."""
    doc = Documento()
    doc.agregar(OpPrimitiva("op1", forma="caja", ancho="100", largo="100", alto="10"))
    doc.agregar(OpPrimitiva("op2", forma="caja", ancho="20", largo="20", alto="30", x="40", y="40", z="-10",
                            operacion="cortar"))
    doc.agregar(OpPrimitiva("op3", forma="esfera", radio="10", x="80", y="80", z="21"))
    boceto = Boceto()
    boceto.agregar_circulo((72, 72), 1)
    doc.agregar(ops.OpBoceto("op4", desplazamiento=alto_boceto, boceto=boceto))
    perfiles = [ops.OpExtrusion.referencia_perfil(p) for p in doc.estado_final.bocetos["op4"].perfiles]
    return doc, ops.OpExtrusion("op90", boceto="op4", perfiles=perfiles, distancia="5 mm", operacion="unir")


def test_previa_aproximada_no_mide_los_cuerpos_que_siguen_al_que_toca(monkeypatch):
    doc, op = _documento("10 mm")
    placa, esfera = (doc.estado_final.cuerpos[c] for c in doc.estado_final.cuerpos)
    herramienta_caja = ((71, 71, 10), (73, 73, 15))
    assert geo.cajas_se_tocan(geo.caja_envolvente(esfera.forma), herramienta_caja)   # la esfera no se descarta por caja
    medidos = []
    se_tocan = geo.se_tocan
    monkeypatch.setattr(geo, "se_tocan", lambda a, b: (medidos.append(a), se_tocan(a, b))[1])

    estado, avisos = doc.previsualizar(op, en_vivo=True, aproximada=True)
    nuevos = [c for c in estado.cuerpos if c not in doc.estado_final.cuerpos]
    assert not avisos and len(nuevos) == 1
    assert geo.volumen_exacto(estado.cuerpos[nuevos[0]].forma) == pytest.approx(3.14159265 * 5, rel=1e-4)
    assert not any(f is esfera.forma for f in medidos)          # la placa ya tocaba: la esfera no se midió

    medidos.clear()
    estado, avisos = doc.previsualizar(op, en_vivo=True)       # la exacta (Aceptar, agentes) mide todos, como siempre
    assert any(f is esfera.forma for f in medidos) and estado.cuerpos[esfera.id].forma is esfera.forma   # no la toca
    assert geo.volumen_exacto(estado.cuerpos[placa.id].forma) > geo.volumen_exacto(placa.forma)
    assert geo.es_valida(estado.cuerpos[placa.id].forma)


def test_previa_aproximada_avisa_si_no_toca_ninguno():
    doc, op = _documento("60 mm")                              # el boceto flota sobre todo
    estado, avisos = doc.previsualizar(op, en_vivo=True, aproximada=True)
    assert avisos == ["No tocó ningún cuerpo: se creó un cuerpo nuevo."]
    assert len(estado.cuerpos) == len(doc.estado_final.cuerpos) + 1
