"""B-592: una excepción de un oyente durante `agregar` no deja el paso dos veces; el archivo guardado vuelve a abrir."""
import json

import pytest

from omnicad.ejemplo import boceto_perfil_revolucion, crear_documento_ejemplo
from omnicad.io_archivos import proyecto
from omnicad.timeline.documento import Documento, ErrorDocumento
from omnicad.timeline.operaciones import OpBoceto, OpExtrusion


def test_excepcion_al_notificar_no_repite_el_paso(tmp_path):
    doc = Documento()
    falla = [True]

    def oyente():                       # como el menú de Qt ya borrado de B-591
        if falla.pop() if falla else False:
            raise RuntimeError("objeto borrado")
    doc.suscribir(oyente)
    sk = OpBoceto(doc.nuevo_id(), "Boceto2", plano="XY", boceto=boceto_perfil_revolucion())
    doc.agregar(sk)                     # B-950: el oyente roto va al log, no hace fallar el paso
    with pytest.raises(ErrorDocumento, match="ya está"):      # reintentar el mismo paso no lo duplica
        doc.agregar(sk)
    perfil = doc.estado_final.bocetos[sk.id].perfiles[0]
    ext = OpExtrusion(doc.nuevo_id(), "Extrusión", boceto=sk.id, perfiles=[OpExtrusion.referencia_perfil(perfil)],
                      distancia="5 mm")
    assert doc.agregar(ext).estado == "ok"
    ids = [o.id for o in doc.operaciones]
    assert ids == [sk.id, ext.id] and len(set(ids)) == 2
    ruta = tmp_path / "pieza.omnicad"
    proyecto.guardar(doc, ruta)
    abierto = proyecto.abrir(ruta)
    assert [o.id for o in abierto.operaciones] == ids and not abierto.avisos_apertura


def test_quitar_el_repetido_deja_el_marcador_en_su_paso():
    datos = json.loads(json.dumps(crear_documento_ejemplo().a_dict()))
    ops = datos["operaciones"]
    ops.insert(2, dict(ops[1]))                     # el paso 2 dos veces, y el marcador justo después del repetido
    datos["marcador"] = 3
    doc = Documento.desde_dict(datos)
    assert doc.marcador == 2 and doc.operaciones[doc.marcador - 1].id == ops[1]["id"]
    assert doc.avisos_apertura == ["⚠ El archivo tenía un paso repetido: se quitó. Guardalo para que quede arreglado."]
