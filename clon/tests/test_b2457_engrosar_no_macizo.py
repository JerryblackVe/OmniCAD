"""B-2457: Engrosar todas las caras de una pieza roscada devolvía el eje macizo (5299 mm³ por 477) o la tuerca con el
agujero tapado, «ok». El caso real tarda más de un minuto: acá el kernel devuelve el macizo a la fuerza."""
import pytest
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import superficies as sf


def test_un_solido_macizo_se_rechaza_y_un_paso_guardado_abre_con_aviso(monkeypatch):
    caras = sf._coser_caras(geo.caras(geo.cilindro(10, 20)))
    monkeypatch.setattr(sf, "_offset_del_kernel", lambda *a: geo.cilindro(10, 20))
    with pytest.raises(geo.ErrorGeometria, match="Sale macizo"):
        sf.engrosar_superficie(caras, -0.2)
    avisos = []
    r = sf.engrosar_superficie(caras, -0.2, avisos=avisos)
    assert geo.volumen(r) == pytest.approx(geo.volumen(geo.cilindro(10, 20)))
    assert avisos == ["⚠ El engrosado sale macizo: revisalo"]


def test_paredes_sanas_no_se_rechazan():
    # pared fina, cilindro agujereado y un espesor mucho más grande que la pieza
    tubo = geo.booleano(geo.cilindro(10, 20), geo.cilindro(8, 20), "cortar")
    for forma, d in ((geo.cilindro(10, 20), 0.2), (tubo, -0.2), (tubo, 0.5), (geo.caja(1, 1, 1), 20)):
        caras = sf._coser_caras(geo.caras(forma))
        assert geo.es_valida(sf.engrosar_superficie(caras, d, tipo="redondeado"))


def test_receta_sin_version_no_es_estricta():
    from omnicad.timeline.ops_superficie import OpEngrosar
    assert OpEngrosar.migrar_receta({"params": {}})["params"] == {"version_engrosar": 1}
    assert OpEngrosar.PARAMS["version_engrosar"] == 2
