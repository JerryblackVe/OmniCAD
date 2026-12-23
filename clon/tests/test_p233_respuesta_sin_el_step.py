# -*- coding: utf-8 -*-
"""P-233: la respuesta del proceso aparte no devuelve el texto del STEP importado. Con un STEP de 62 MB era la mayor
parte de 121–147 MB, y el `json.loads` del padre retiene el GIL: la ventana quedaba 0,2–0,44 s sin pulso."""
import json

import pytest

from omnicad.nucleo import aislado, geometria as geo, intercambio
from omnicad.timeline.calculo_aislado import _empaquetar, _leer_calculo
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpImportarSTEP


def test_la_respuesta_no_lleva_el_texto_del_step_y_el_documento_queda_igual(tmp_path):
    ruta = tmp_path / "caja.step"
    intercambio.escribir_step(geo.caja(10, 20, 30), ruta)
    relleno = "/* relleno, como los 48 MB de Extrusor */\n" * 30_000      # pasa de un millón de letras
    texto = ruta.read_text().replace("DATA;", "DATA;\n" + relleno.rstrip(), 1)
    hijo = Documento()
    hijo.agregar(OpImportarSTEP(hijo.nuevo_id(), archivo="caja.step", contenido=texto))
    padre = Documento.desde_dict(hijo.a_dict())

    respuesta = json.dumps(_empaquetar(hijo), default=aislado._a_json)

    assert len(texto) > aislado.TEXTO_GRANDE > len(respuesta)
    padre._aplicar_calculo(_leer_calculo(json.loads(respuesta)))
    assert padre.a_dict() == hijo.a_dict()                              # el texto sigue en el documento del padre
    assert [geo.volumen(c.forma) for c in padre.estado_final.cuerpos.values()] == pytest.approx([6000])
