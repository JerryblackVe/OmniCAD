# -*- coding: utf-8 -*-
"""ASM-19: el Modo de origen de la Unión (y de Origen de la unión) son tres botones con ícono, como en Fusion."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad.timeline.ops_ensamblar import MODOS_POSICION  # noqa: E402
from omnicad.ui import iconos  # noqa: E402
from omnicad.ui.comando import Botones  # noqa: E402
from omnicad.ui.comandos.ensamblar import OrigenUnion, Union, UnionComoEsta  # noqa: E402


def test_el_modo_de_origen_son_tres_botones_con_icono():
    campos = [next(c for c in Union().campos(None) if c.clave == k) for k in ("modo1", "modo2")]
    campos.append(next(c for c in UnionComoEsta().campos(None) if c.clave == "modo1"))
    campos.append(next(c for c in OrigenUnion().campos(None) if c.clave == "modo"))
    for c in campos:
        assert isinstance(c, Botones) and list(c.opciones) == list(MODOS_POSICION) and len(c.opciones) == 3
        assert c.defecto == "simple"
        for texto, icono in c.opciones.values():
            assert texto and icono in iconos.DIBUJOS
