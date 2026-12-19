"""P-529: `sdk.geo.caja_envolvente`, `sdk.geo.booleano` (SDK 1.47) y `desfasar_cara`, `solevar` y `texto_a_caras` (SDK 1.50), directo y desde un plugin empaquetado."""
import math

import pytest

from omnicad import api, sdk
from omnicad.nucleo import fuentes, geometria as nucleo
from test_sdk_ejemplos import activar  # noqa: F401  (fixture)

# Los volúmenes del texto son los de Arial; con otra fuente (en Linux, DejaVu) dan otro valor con sólido válido (B-1265).
hay_arial = pytest.mark.skipif(fuentes.buscar_fuente("Arial") is None, reason="No hay Arial instalada")


def test_geo_publica_caja_envolvente_y_booleano_son_las_del_nucleo():
    assert sdk.geo.caja_envolvente is nucleo.caja_envolvente and sdk.geo.booleano is nucleo.booleano
    assert (sdk.geo.desfasar_cara, sdk.geo.solevar, sdk.geo.texto_a_caras) == (
        nucleo.desfasar_cara, nucleo.solevar, nucleo.texto_a_caras)
    assert sdk._version(sdk.VERSION_SDK) >= sdk._version("1.50")


def test_caja_envolvente_y_booleanas():
    a, b = sdk.geo.caja(20, 20, 20), sdk.geo.caja(20, 20, 20, (10, 0, 0))
    assert sdk.geo.caja_envolvente(a) == ((0, 0, 0), (20, 20, 20))
    for operacion, volumen in (("unir", 12000), ("cortar", 4000), ("intersecar", 4000)):
        r = sdk.geo.booleano(a, b, operacion)
        assert sdk.geo.es_valida(r) and sdk.geo.volumen(r) == pytest.approx(volumen)
    caja = sdk.geo.caja_envolvente(sdk.geo.booleano(a, b, "unir"))
    assert caja[1][0] == pytest.approx(30) and caja[0][0] == pytest.approx(0)
    with pytest.raises(nucleo.ErrorGeometria, match="desconocida"):
        sdk.geo.booleano(a, b, "mezclar")


def test_ejemplo_empaquetado(activar):  # noqa: F811
    activar("geo_ampliada")
    sesion = api.Sesion()
    r = api.llamar(sesion, "plugin_geoamp__combinar", {"operacion": "unir", "desplazamiento": 10})
    assert r["ok"], r
    assert r["result"]["volume_mm3"] == pytest.approx(12000) and r["result"]["max"][0] == pytest.approx(30)
    r = api.llamar(sesion, "plugin_geoamp__combinar", {"operacion": "intersecar", "desplazamiento": 15})
    assert r["result"]["volume_mm3"] == pytest.approx(2000) and r["result"]["min"][0] == pytest.approx(15)


def _plana(caja):
    return [x for punta in caja for x in punta]


def _cara_con_agujero():
    placa = nucleo.booleano(nucleo.caja(20, 10, 4), nucleo.cilindro(2, 6, (10, 5, -1)), "cortar")
    arriba = [c for c in nucleo.caras(placa) if nucleo.plano_de_cara(c) is not None
              and abs(nucleo.plano_de_cara(c).normal[2]) > 0.9 and nucleo.centro_masa(c, True)[2] > 3]
    assert len(arriba) == 1
    return arriba[0]


def test_desfasar_cara_agranda_y_achica_con_agujeros():
    cara = _cara_con_agujero()
    afuera = sdk.geo.desfasar_cara(cara, 2)       # el agujero de radio 2 desaparece; 24 × 14 con 4 esquinas redondas
    assert sdk.geo.es_valida(afuera) and nucleo.area(afuera) == pytest.approx(24 * 14 - (4 - math.pi) * 4)
    assert _plana(nucleo.caja_envolvente(afuera)) == pytest.approx([-2, -2, 4, 22, 12, 4])
    adentro = sdk.geo.desfasar_cara(cara, -1)     # 18 × 8 con el agujero ahora de radio 3
    assert sdk.geo.es_valida(adentro) and nucleo.area(adentro) == pytest.approx(18 * 8 - math.pi * 9)
    vivas = sdk.geo.desfasar_cara(cara, 2, "vivas")
    assert nucleo.area(vivas) == pytest.approx(24 * 14)


def test_desfasar_cara_errores_claros():
    cara = _cara_con_agujero()
    for distancia, esquinas, texto in ((0, "redondas", "cero"), (-50, "redondas", "nada"), (1, "picudas", "desconocidas")):
        with pytest.raises(nucleo.ErrorGeometria, match=texto):
            sdk.geo.desfasar_cara(cara, distancia, esquinas)
    with pytest.raises(nucleo.ErrorGeometria, match="plana"):
        sdk.geo.desfasar_cara(nucleo.caras(nucleo.cilindro(3, 5))[0], 1)


def test_ejemplo_perfil_con_margen(activar):  # noqa: F811
    activar("geo_ampliada")
    sesion = api.Sesion()
    api.llamar(sesion, "create_sketch", {"plane": "XY"})
    assert api.llamar(sesion, "draw_rectangle", {"x1": 0, "y1": 0, "x2": 20, "y2": 10})["ok"]
    perfil = [{"sketch": "Boceto1", "profile": "largest"}]
    r = api.llamar(sesion, "run_operation", {"type": "plugin_geoamp__perfil_margen_v1",
                                             "params": {"perfiles": perfil, "margen": "2 mm", "distancia": "5 mm"}})
    assert r["ok"], r
    cuerpo = next(iter(sesion.doc.estado_final.cuerpos.values()))
    assert sdk.geo.es_valida(cuerpo.forma)
    assert sdk.geo.volumen(cuerpo.forma) == pytest.approx((24 * 14 - (4 - math.pi) * 4) * 5)


def _cara_en(forma, z):
    return next(c for c in nucleo.caras(forma) if nucleo.plano_de_cara(c) is not None
                and abs(nucleo.plano_de_cara(c).normal[2]) > 0.9 and abs(nucleo.centro_masa(c, True)[2] - z) < 1e-6)


def test_solevar_une_dos_secciones_y_dice_que_falta_una():
    base = _cara_en(nucleo.caja(10, 10, 1), 1)
    tope = nucleo.trasladar(_cara_en(nucleo.caja(4, 4, 1, (3, 3, 0)), 1), (0, 0, 9))
    for reglada in (True, False):
        s = sdk.geo.solevar([base, tope], reglada=reglada)       # tronco de 9 mm entre 10 × 10 y 4 × 4
        assert sdk.geo.es_valida(s) and sdk.geo.volumen(s) == pytest.approx(9 / 3 * (100 + 16 + 40))
    assert _plana(nucleo.caja_envolvente(s)) == pytest.approx([0, 0, 1, 10, 10, 10])
    with pytest.raises(nucleo.ErrorGeometria, match="al menos dos"):
        sdk.geo.solevar([base])


@hay_arial
def test_texto_a_caras_y_extrusion():
    caras = sdk.geo.texto_a_caras("OK 8", "Arial", 10)
    assert len(caras) == 3 and all(nucleo.plano_de_cara(c).normal[2] != 0 for c in caras)
    s = sdk.geo.extruir(caras, (0, 0, 1), 2)
    assert sdk.geo.es_valida(s) and sdk.geo.volumen(s) == pytest.approx(100.58, abs=0.5)
    alto = nucleo.caja_envolvente(s)[1][1]
    assert 6.5 < alto < 8        # las mayúsculas de una fuente de 10 mm miden ~7,2 mm
    with pytest.raises(nucleo.ErrorGeometria, match="ninguna letra"):
        sdk.geo.texto_a_caras("   ")


@hay_arial
def test_ejemplo_letrero(activar):  # noqa: F811
    activar("geo_ampliada")
    r = api.llamar(api.Sesion(), "plugin_geoamp__letrero", {"texto": "A", "altura": 10, "espesor": 2})
    assert r["ok"], r
    assert r["result"]["volume_mm3"] == pytest.approx(30.81, abs=0.2) and r["result"]["max"][2] == pytest.approx(2)
