# -*- coding: utf-8 -*-
"""Tarjeta de Empalme: «Otros conjuntos» (una tabla que arranca vacía) y su editor van en «Más opciones»; así no queda una
caja vacía bajo Radio que empuja «Cadena tangente» al pie. Lo que trae el diálogo de Fusion sigue a la vista (P-141)."""
from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.ui.comando import ContextoComando
from omnicad.ui.comandos import CATALOGO


def test_los_conjuntos_del_empalme_van_en_mas_opciones():
    ctx = ContextoComando(crear_documento_ejemplo(), None)
    campos = {c.clave: c for c in CATALOGO["empalme_3d"]().campos(ctx)}
    editor = {"conjuntos", "c_aristas", "c_tipo_radio", "c_radio", "c_radio_fin", "c_cuerda"}
    assert editor <= {k for k, c in campos.items() if c.avanzado}
    assert not any(campos[k].avanzado for k in ("aristas", "radio", "continuidad", "cadena_tangente", "esquina"))
