"""SOLIDO-32 (B-2038, B-2009): Tangente y Suave entre círculos que no salen por el camino coaxial (corrido, cono, tapa
con agujero, Suave con tres secciones). Muestreadas quedaban 27 a 48 caras al unir y no se vaciaban."""
import pytest

from omnicad.api import llamar
from omnicad.api.sesion import Sesion
from omnicad.nucleo import geometria as geo
from omnicad.timeline.documento import Documento
from test_solido23_solevacion_receta_vieja import _ok
from test_solido28_tangente_a_cilindro import _forma


def _unida(tipo, peso=1, corrido=1, medio=None):
    """Cilindro r10 × 20 y solevación unida hasta un círculo r5 en z = 50, corrido `corrido` del eje."""
    sesion = Sesion()
    _ok(sesion, "create_cylinder", radius=10, height=20)
    bocetos = []
    for i, (z, r, x) in enumerate([*([medio] if medio else []), (50, 5, corrido)]):
        _ok(sesion, "create_construction_plane", plane="XY", offset=z, name=f"P{i}")
        _ok(sesion, "sketch_from_spec", plane=f"P{i}", name=f"S{i}",
            entities=[{"type": "circle", "center": [x, 0], "radius": r}])
        bocetos.append({"sketch": f"S{i}", "profile": 0})
    cara = _ok(sesion, "find_faces", body="Cuerpo1", selector="%CYLINDER")["faces"][0]["id"]
    respuesta = llamar(sesion, "loft", {"sections": [">Z", *bocetos], "operation": "join", "body": "Cuerpo1",
                                        "start_condition": {"type": tipo, "face": cara, "weight": peso}})
    assert respuesta["ok"], respuesta
    return sesion, respuesta


def _se_vacia(sesion):
    respuesta = llamar(sesion, "shell", {"body": "Cuerpo1", "faces": "<Z", "thickness": 1})
    assert respuesta["ok"], respuesta


@pytest.mark.parametrize("tipo,corrido,medio,volumen", [
    ("tangent", 1, None, 13037.6),      # el mismo que sin correr (Fusion, coaxial: 13001,7)
    ("smooth", 1, None, 13310.6),
    ("smooth", 0, (35, 12, 0), 16235.4),
])
def test_b2038_sin_astillas_y_se_vacia(tipo, corrido, medio, volumen):
    sesion, _ = _unida(tipo, corrido=corrido, medio=medio)
    forma = _forma(sesion.doc)
    assert len(geo.caras(forma)) == 4
    assert geo.volumen_exacto(forma) == pytest.approx(volumen, rel=1e-3)
    _se_vacia(sesion)


def test_b2038_peso_alto_no_se_pasa_y_avisa():
    sesion, respuesta = _unida("smooth", 5)
    assert geo.caja_envolvente(_forma(sesion.doc))[1][2] == pytest.approx(50, abs=1e-3)
    assert "hacía volver la pared" in " ".join(respuesta["avisos"])


def test_b2038_con_el_numero_anterior_conserva_su_forma():
    receta = _unida("tangent")[0].doc.a_dict()
    receta["operaciones"][-1]["params"]["version_solevacion"] = 2
    forma = _forma(Documento.desde_dict(receta))
    # Linux 27 caras, Windows 31 (también antes del cambio): se compara el volumen
    assert geo.es_valida(forma) and geo.volumen(forma) == pytest.approx(12432.1, rel=1e-4)
