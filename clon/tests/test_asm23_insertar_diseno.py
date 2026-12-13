# -*- coding: utf-8 -*-
"""ASM-23: insertar un diseño .omnicad conserva subcomponentes, uniones, nombres y aspectos, y respeta el componente activo."""
import numpy as np
import pytest

from omnicad.nucleo import geometria as g
from omnicad.nucleo import referencias as refs
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpPrimitiva
from omnicad.timeline.ops_ensamblar import OpComponente, OpInsertarDiseno, OpUnion


def _cara(doc, cid, centro):
    f = doc.estado_final.cuerpos[cid].forma
    sub = next(s for s in refs.subformas(f, "cara") if np.allclose(refs.firma_cara(s)["centro"], centro))
    return refs.referencia(cid, sub, f)


def _ensamble():
    """Base 40×40×10 (fija) y Bloque 10×10×10 apoyado encima con una unión rígida; el bloque en rojo."""
    doc = Documento()
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="40", largo="40", alto="10"))
    doc.agregar(OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="10", largo="10", alto="10", x="100", y="50"))
    doc.agregar(OpComponente(doc.nuevo_id(), "Base", cuerpos=["op1.c1"], fijo=True))
    doc.agregar(OpComponente(doc.nuevo_id(), "Bloque", cuerpos=["op2.c1"]))
    doc.agregar(OpUnion(doc.nuevo_id(), "Unión1", tipo="rigida", origen1=_cara(doc, "op2.c1", (105, 55, 0)),
                        origen2=_cara(doc, "op1.c1", (20, 20, 10))))
    doc.set_propiedad(["op2.c1"], "apariencia", [1.0, 0.0, 0.0])
    return doc


def _insertar(destino, otro):
    res = destino.agregar(OpInsertarDiseno(destino.nuevo_id(), "Insertar ensamble", archivo="ensamble", receta=otro.a_dict()))
    assert res.estado != "error", res.mensaje
    return destino.operaciones[-1].id


def _por_nombre(estado, nombre):
    return next(k for k, d in estado.componentes.items() if d["nombre"] == nombre)


def test_insertar_conserva_subcomponentes_uniones_nombres_y_aspecto():
    destino = Documento()
    op = _insertar(destino, _ensamble())
    e = destino.estado_final
    base, bloque = _por_nombre(e, "Base"), _por_nombre(e, "Bloque")
    assert e.componentes[op]["nombre"] == "ensamble"
    assert e.componentes[base]["padre"] == e.componentes[bloque]["padre"] == op          # cuelgan de la raíz insertada
    assert e.componentes[base]["fijo"] and not e.componentes[bloque]["fijo"]
    cuerpos = {c.componente: c for c in e.cuerpos.values()}
    assert (g.caja_envolvente(cuerpos[bloque].forma)[0] == pytest.approx((15, 15, 10)))   # sigue apoyado sobre la base
    assert cuerpos[bloque].apariencia == [1.0, 0.0, 0.0]
    (u,) = e.uniones.values()
    assert (u["tipo"], u["comp1"], u["comp2"], u["componentes"]) == ("rigida", bloque, base, [bloque])


def test_insertar_respeta_el_componente_activo():
    destino = Documento()
    destino.agregar(OpPrimitiva(destino.nuevo_id(), forma="caja", ancho="5", largo="5", alto="5"))
    destino.agregar(OpComponente(destino.nuevo_id(), "Madre", cuerpos=["op1.c1"]))
    destino.activar_componente("Madre")
    op = _insertar(destino, _ensamble())
    e = destino.estado_final
    assert e.componentes[op]["padre"] == "op2"
    assert e.componentes[_por_nombre(e, "Bloque")]["padre"] == op


def test_insertar_dos_veces_no_pisa_ids_y_sobrevive_a_guardar():
    destino = Documento()
    a, b = _insertar(destino, _ensamble()), _insertar(destino, _ensamble())
    e = destino.estado_final
    assert len({k for k, d in e.componentes.items() if d["nombre"] == "Bloque"}) == 2
    assert len(e.uniones) == 2 and {u["comp1"] for u in e.uniones.values()} <= set(e.componentes)
    assert e.componentes[b]["nombre"] == "ensamble:2" and e.componentes[a]["nombre"] == "ensamble"
    otro = Documento.desde_dict(destino.a_dict()).estado_final
    assert sorted(otro.uniones) == sorted(e.uniones)


def test_insertar_trae_acabado_aspecto_del_diseno_y_aspectos_por_cara():
    from omnicad.timeline import aspectos_doc as ad
    otro = _ensamble()
    otro.agregar(OpPrimitiva(otro.nuevo_id(), forma="caja", ancho="10", largo="10", alto="10", x="300"))
    cid = "op6.c1"
    ad.asignar(otro, {"nombre": "Rojo brillante", "color": [1.0, 0.0, 0.0], "metal": 0.0, "aspereza": 0.1}, cuerpos=["op2.c1"])
    ad.asignar(otro, {"nombre": "Azul", "color": [0.0, 0.0, 1.0]}, caras=[(cid, _cara(otro, cid, (305, 5, 10)))])
    destino = Documento()
    ad.asignar(destino, {"nombre": "Otro", "color": [0.2, 0.2, 0.2]}, cuerpos=[])        # el destino ya tiene un aspecto
    op = _insertar(destino, otro)
    e = destino.estado_final
    nuevo = {c.nombre: c.id for c in e.cuerpos.values() if c.op_id == op}
    assert all(i.startswith(op + ".c") for i in nuevo.values())
    rojo = ad.buscar(destino, destino.propiedad(next(i for i, c in e.cuerpos.items() if c.apariencia == [1.0, 0.0, 0.0]), "aspecto"))
    assert rojo["nombre"] == "Rojo brillante"
    bloque = next(i for i, c in e.cuerpos.items() if c.apariencia == [1.0, 0.0, 0.0])
    assert destino.propiedad(bloque, "acabado")["rugosidad"] == pytest.approx(0.1)
    (con_caras,) = [i for i in e.cuerpos if destino.propiedades.get(i, {}).get("caras")]
    (cara,) = destino.propiedades[con_caras]["caras"]
    assert cara["ref"]["cuerpo"] == con_caras and cara["apariencia"] == [0.0, 0.0, 1.0]
    assert ad.buscar(destino, cara["aspecto"])["nombre"] == "Azul"
    assert ad.cara_de(e, cara["ref"]) is not None                     # la cara sigue resolviendo en el cuerpo nuevo
    destino.deshacer()
    assert [a["nombre"] for a in ad.lista(destino)] == ["Otro"] and set(destino.propiedades) == {ad.CLAVE}   # un solo deshacer
