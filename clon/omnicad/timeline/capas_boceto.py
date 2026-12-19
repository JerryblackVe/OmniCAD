# -*- coding: utf-8 -*-
"""Capas de un boceto terminado en el visor general (P-23e2): perfil, cotas, geometrías proyectadas y de construcción.

Fusion las deja como opciones del menú del boceto en el navegador («Ocultar perfil», «Mostrar cota»…) y las guarda en
el archivo. Acá viven en las `propiedades` del documento, bajo el id del boceto, solo lo que la persona cambió; lo que no
está sigue la regla de siempre (perfil y construcción se ven si ningún paso usa el boceto; las cotas, ocultas; lo
proyectado, visible). Sin Qt.
"""
CAPAS = ("perfil", "cotas", "proyectadas", "construccion")
CLAVE = "capas_boceto"


def elegidas(doc, op_id):
    """{capa: bool} de lo que la persona cambió en el boceto `op_id` (vacío = nada)."""
    guardado = doc.propiedad(op_id, CLAVE, {})
    return {c: bool(v) for c, v in guardado.items() if c in CAPAS} if isinstance(guardado, dict) else {}


def libres(doc, estado):
    """Ids de los bocetos que ningún paso usa (P-38: muestran su perfil y su construcción)."""
    usados = set().union(*(o.dependencias() for o in doc.operaciones))
    return frozenset(k for k in estado.bocetos if k not in usados)


def visible(doc, estado, op_id, capa):
    """Si la capa `capa` del boceto `op_id` se ve ahora (lo elegido, o la regla de siempre)."""
    capa_elegida = elegidas(doc, op_id).get(capa)
    if capa_elegida is not None:
        return capa_elegida
    return {"cotas": False, "proyectadas": True}.get(capa, op_id in libres(doc, estado))


def fijar(doc, op_id, capa, mostrar):
    """Guarda la capa en el documento (un paso de deshacer, como cualquier propiedad). Devuelve el valor guardado."""
    if capa not in CAPAS:
        raise ValueError(f"Capa desconocida: {capa}")
    nuevas = {**elegidas(doc, op_id), capa: bool(mostrar)}
    doc.set_propiedad([op_id], CLAVE, nuevas)
    return nuevas[capa]
