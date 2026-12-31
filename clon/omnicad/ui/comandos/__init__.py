# -*- coding: utf-8 -*-
"""
Catálogo de comandos con diálogo al estilo Fusion (ver `ui/comando.py`).

`CATALOGO`: clave de acción → clase de comando (la ventana crea una QAction por cada uno).
`POR_TIPO`: tipo de operación del timeline → clase de comando que la edita (doble clic en el timeline).
"""
CATALOGO = {}
POR_TIPO = {}


def registrar(*clases):
    for c in clases:
        CATALOGO[c.CLAVE] = c
        if c.CLASE_OP is not None:
            POR_TIPO.setdefault(c.CLASE_OP.TIPO, c)
    return clases


from . import construir, crear, editar_cara, engranaje, ensamblar, fijacion, insertar, inspeccionar, malla, modificar, solido, superficie  # noqa: E402,F401  (cada módulo se registra al importarse)
from . import revision  # noqa: E402,F401  (INSPECCIONAR › Revisar geometría y Reparar cuerpo)
from . import derivacion  # noqa: E402,F401  (INSERTAR › Insertar derivación asociativa)
from . import primitivas  # noqa: E402,F401  (Prisma rectangular, Cilindro, Esfera y Toroide con panel)
from . import patrones  # noqa: E402,F401  (SÓLIDO › CREAR › Patrón en puntos y Multitransformación)
from . import malla_seccion  # noqa: E402,F401  (MALLA › CREAR › Crear boceto de sección de malla)
from . import desviacion  # noqa: E402,F401  (INSPECCIONAR › Mapa de desviación)
from . import plastico  # noqa: E402,F401  (PLÁSTICO › Asignar regla y Administrar reglas)
from . import proyectar_boceto  # noqa: E402,F401  (BOCETO › Proyectar/Incluir: curvas 3D)
from . import mover_facil  # noqa: E402,F401  (MODIFICAR › Mover fácil)
from . import asas_extra  # noqa: E402,F401  (engancha asas en la vista a comandos ya registrados)

# La API registra solo los plugins autorizados; las tarjetas se arman acá, nunca en el núcleo.
from ... import api as _api  # noqa: E402,F401
from ...sdk import COMANDOS_VISUALES  # noqa: E402
from .plugins import crear_comando  # noqa: E402

for _tipo, _declaracion in COMANDOS_VISUALES.items():
    registrar(crear_comando(_tipo, _declaracion))


def comando_para(op):
    """Clase de comando que edita esa operación. Si varios comandos crean el mismo tipo de operación
    (planos, ejes, puntos, patrones), manda la VARIANTE: (parámetro, valor) que distingue a cada uno."""
    clase = construir.POR_TIPO_CONSTRUCCION.get((op.TIPO, op.p.get("tipo", "desfase")))
    if clase is not None:
        return clase
    if op.TIPO == "mover" and mover_facil.MoverFacil.puede_editar(op):
        return mover_facil.MoverFacil
    for c in CATALOGO.values():
        variante = getattr(c, "VARIANTE", None)
        if c.CLASE_OP is not None and c.CLASE_OP.TIPO == op.TIPO and variante and op.p.get(variante[0]) == variante[1]:
            return c
    return POR_TIPO.get(op.TIPO)

from . import celosia  # noqa: E402,F401
