# -*- coding: utf-8 -*-
"""B-1932: el margen de los íconos se mide con la imagen todavía viva (`constBits()` no la retiene)."""
import weakref

from test_iconos_unicos import hoja_iconos  # noqa: F401  (fixture: carga Qt offscreen)


def test_la_imagen_sigue_viva_mientras_se_lee_su_alfa(hoja_iconos, monkeypatch):  # noqa: F811
    from omnicad.ui import iconos

    imagenes, vivas = [], []
    convertir, donde = iconos.QImage.convertToFormat, iconos.np.where

    def convertir_y_anotar(img, *a):
        salida = convertir(img, *a)
        imagenes.append(weakref.ref(salida))
        return salida

    def donde_y_mirar(*a):
        vivas.append(imagenes[-1]() is not None)
        return donde(*a)

    monkeypatch.setattr(iconos.QImage, "convertToFormat", convertir_y_anotar)
    monkeypatch.setattr(iconos.np, "where", donde_y_mirar)
    nombre = next(n for n in iconos.DIBUJOS if n not in iconos.SIN_AJUSTE)
    iconos._escala_de_margen.__wrapped__(nombre)
    assert vivas == [True]
