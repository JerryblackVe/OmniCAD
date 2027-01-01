# -*- coding: utf-8 -*-
"""P-669: el 3MF exportado lleva una miniatura; si no sale a tiempo o falla, se exporta igual."""
import io
import zipfile

import numpy as np
import pytest
from PIL import Image

from omnicad import api
from omnicad.io_archivos import exportar as ex
from omnicad.nucleo import malla
from omnicad.nucleo import render_cpu as rc


def _exportar(tmp_path):
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 30, "width": 20, "height": 10})["ok"]
    ruta = tmp_path / "caja.3mf"
    r = api.llamar(s, "export_mesh", {"path": str(ruta), "format": "3mf"})
    assert r["ok"], r
    assert malla.leer_3mf(ruta).caras.shape[0] == r["result"]["triangles"]
    return zipfile.ZipFile(ruta)


def test_el_3mf_lleva_miniatura_del_paquete(tmp_path):
    with _exportar(tmp_path) as z:
        rels = z.read("_rels/.rels").decode()
        assert "relationships/metadata/thumbnail" in rels and "/Metadata/thumbnail.png" in rels
        assert 'Extension="png"' in z.read("[Content_Types].xml").decode()
        with Image.open(io.BytesIO(z.read("Metadata/thumbnail.png"))) as im:
            assert im.size == (256, 256)
            alfa = np.asarray(im.convert("RGBA"))[..., 3]
    assert 0.2 < (alfa > 0).mean() < 0.9 and alfa[0, 0] == 0         # la pieza encuadrada, fondo transparente


@pytest.mark.parametrize("motivo", ["tarda", "falla", "enorme"])
def test_sin_miniatura_el_3mf_se_exporta_igual(tmp_path, monkeypatch, motivo):
    if motivo == "tarda":
        monkeypatch.setattr(ex, "TOPE_MINIATURA_S", -1.0)
    elif motivo == "enorme":
        monkeypatch.setattr(ex, "TOPE_MINIATURA_TRIANGULOS", 1)
    else:
        def romper(*_a, **_k):
            raise MemoryError
        monkeypatch.setattr(rc, "renderizar", romper)
    with _exportar(tmp_path) as z:
        assert "Metadata/thumbnail.png" not in z.namelist()
        assert "thumbnail" not in z.read("_rels/.rels").decode()
