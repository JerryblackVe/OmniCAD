"""Fallas de la auditoría de plugins (2026-12-31): cada una con su prueba."""
import pytest
from conftest import cargar_motor
from omnicad import api
from omnicad.timeline import documento
from test_integracion import _caja, _llamar, activo  # noqa: F401  (`activo`: el plugin instalado)
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Pnt

m = cargar_motor()


def caja(lx, ly, lz, x=0.0, y=0.0, z=0.0):
    return BRepPrimAPI_MakeBox(gp_Pnt(x - lx / 2, y - ly / 2, z), gp_Pnt(x + lx / 2, y + ly / 2, z + lz)).Shape()


def distancia(a, b):
    d = BRepExtrema_DistShapeShape(a, b)
    d.Perform()
    return d.Value()


@pytest.mark.parametrize("base", [(10, 6), (20, 2), (10, 10)])
def test_b2560_la_holgura_del_conector_propio_no_depende_de_su_proporcion(base):
    pieza = caja(120, 60, 40)
    r = m.dividir(pieza, (0, 0, 20), (0, 0, 1), "propio", 12, 6, 0.3, 1, conector=caja(*base, 20, x=300))
    assert distancia(r.sueltas[0][1], r.B) == pytest.approx(0.3, abs=1e-3)


def test_b2560_un_paso_de_antes_se_calcula_igual():
    pieza, placa = caja(120, 60, 40), caja(20, 2, 20, x=300)
    r = m.dividir(pieza, (0, 0, 20), (0, 0, 1), "propio", 12, 6, 0.3, 1, conector=placa, version=1)
    assert distancia(r.sueltas[0][1], r.B) == pytest.approx(0.03, abs=1e-3)


def test_un_paso_guardado_sin_version_se_abre_como_antes(activo):  # noqa: F811
    s = api.Sesion()
    _caja(s)
    _llamar(s, "plugin_cortar_unir__split_and_connect", cut="YZ")
    receta = s.doc.operaciones[-1].a_dict()
    assert receta["params"].pop("version_calculo") == 2
    assert documento._migrar(receta)["params"]["version_calculo"] == 1


def _hueca(ciego=True):
    """Caja 120×60×40 con dos agujeros pasantes a lo largo de X y uno ciego vertical a 3,5 mm del corte en x = 0."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir
    pieza = caja(120, 60, 40)
    agujeros = [((-100, y, 20), (1, 0, 0), 6, 200) for y in (-15, 15)] + ([((8.5, 0, 10), (0, 0, 1), 5, 30)] if ciego else [])
    for p, d, r, h in agujeros:
        pieza = BRepAlgoAPI_Cut(pieza, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*p), gp_Dir(*d)), r, h).Shape()).Shape()
    return pieza


@pytest.mark.parametrize("cantidad", [1, 2])
def test_b2562_si_el_lugar_automatico_no_sirve_prueba_otro(cantidad):
    r = m.dividir(_hueca(), (0, 0, 0), (1, 0, 0), "clavija_suelta", 8, 6, 0.1, cantidad)
    assert len(r.centros) == cantidad
    assert not any("se salía" in a or "omiti" in a for a in r.avisos) and m.es_valida(r.A) and m.es_valida(r.B)


def test_b2562_si_no_hay_lugar_dice_por_que():
    pieza = caja(40, 20, 20)
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    hueco = caja(10, 18, 18, x=7, z=1)
    with pytest.raises(m.ErrorMotor, match="hueco o pared"):
        m.dividir(BRepAlgoAPI_Cut(pieza, hueco).Shape(), (0, 0, 0), (1, 0, 0), "clavija_suelta", 8, 6, 0.1, 2)


def _pesa():
    """Ancho en las puntas y fino en el medio: no puede entrar en su bolsillo y deja techo plano."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    pesa = caja(10, 10, 20, x=300)
    for dx in (-3.5, 3.5):
        pesa = BRepAlgoAPI_Cut(pesa, caja(3, 10, 10, x=300 + dx, z=5)).Shape()
    return pesa


def test_b2563_un_conector_propio_que_pide_soporte_se_rechaza():
    with pytest.raises(m.ErrorMotor, match="soporte"):
        m.dividir(caja(120, 60, 40), (0, 0, 20), (0, 0, 1), "propio", 10, 6, 0.1, 1, conector=_pesa())
    r = m.dividir(caja(120, 60, 40), (0, 0, 20), (0, 0, 1), "propio", 10, 6, 0.1, 1, conector=_pesa(), version=1)
    assert any("soporte" in a for a in r.avisos)        # un paso de antes se calcula igual


def test_b2559_llega_la_holgura_calibrada(activo, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "ajustes.ini"))
    s = api.Sesion()
    _caja(s)
    _llamar(s, "set_preference", key="impresion/holgura_mm", value=0.25)
    _llamar(s, "plugin_cortar_unir__split_and_connect", cut="YZ")
    assert s.doc.operaciones[-1].p["holgura"] == 0.25


def test_b2570_el_renglon_del_iman_entiende_los_campos_de_la_tarjeta(activo):  # noqa: F811
    from omnicad import sdk
    campos = sdk.COMANDOS_VISUALES["plugin_cortar_unir__cortar_unir_v1"][1]
    hint = next(c for c in campos if c[0] == "tipo")[3]["grupo_hint"]
    assert hint({"tipo": "iman", "ancho": "8 mm", "profundidad": "3", "holgura": "0,1 mm"}) == "Bolsillo: 8,2 × 3,1 mm"
    assert hint({"tipo": "iman", "ancho": "a*2", "profundidad": "3 mm", "holgura": "0.1 mm"}) == "Imán con bolsillo: bolsillos para imanes"


def test_b2571_el_conector_propio_se_elige_a_la_vista(activo):  # noqa: F811
    from omnicad import sdk
    campos = sdk.COMANDOS_VISUALES["plugin_cortar_unir__cortar_unir_v1"][1]
    assert next(c for c in campos if c[0] == "conector")[3]["a_la_vista"]


def test_p688_la_bayoneta_deja_la_holgura_pedida():
    r = m.dividir(caja(120, 60, 40), (0, 0, 20), (0, 0, 1), "bayoneta", 10, 8, 0.1, 1)
    assert distancia(r.unir_A, r.B) == pytest.approx(0.1, abs=0.003)


def test_p688_dice_el_ancho_que_si_entra():
    with pytest.raises(m.ErrorMotor, match=r"ancho de hasta \d+ mm") as e:
        m.dividir(caja(40, 20, 20), (0, 0, 0), (1, 0, 0), "clavija_suelta", 19, 6, 0.1, 1)
    hasta = int(str(e.value).split("hasta ")[1].split()[0])
    assert m.dividir(caja(40, 20, 20), (0, 0, 0), (1, 0, 0), "clavija_suelta", hasta, 6, 0.1, 1).centros


def test_p688_un_texto_en_una_medida_dice_cual(activo):  # noqa: F811
    s = api.Sesion()
    _caja(s)
    r = api.llamar(s, "plugin_cortar_unir__split_and_connect", {"cut": "YZ", "spacing": "abc", "count": 3})
    assert not r["ok"] and "Separación: escribí un número" in r["mensaje"]


def test_p697_una_cara_de_la_pieza_dice_que_hacer():
    with pytest.raises(m.ErrorMotor, match="Es una cara de la pieza"):
        m.dividir(caja(120, 60, 40), (60, 0, 20), (1, 0, 0), "clavija_suelta", 8, 8, 0.1)


@pytest.mark.parametrize("cantidad", [1, 2, 4])
def test_p687_los_conectores_quedan_centrados_y_simetricos(cantidad):
    r = m.dividir(caja(120, 60, 40), (0, 0, 0), (1, 0, 0), "clavija_suelta", 8, 6, 0.1, cantidad)
    assert len(r.centros) == cantidad
    assert [sum(c[k] for c in r.centros) / cantidad for k in (1, 2)] == pytest.approx([0, 20], abs=1e-6)


def _cilindro_acostado():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(-60, 0, 20), gp_Dir(1, 0, 0)), 20, 120).Shape()


@pytest.mark.parametrize("tipo", ["riel", "llave_suelta"])
def test_p686_si_el_riel_no_entra_por_el_lado_corto_va_por_el_largo(tipo):
    r = m.dividir(_cilindro_acostado(), (0, 0, 20), (0, 0, 1), tipo, 8, 5, 0.1)
    assert r.centros and m.es_valida(r.A) and m.es_valida(r.B)
    with pytest.raises(m.ErrorMotor):
        m.dividir(_cilindro_acostado(), (0, 0, 20), (0, 0, 1), tipo, 8, 5, 0.1, version=1)


def test_p686_el_segundo_sentido_no_convierte_una_ranura_omitida_en_error(monkeypatch):
    """Si por el lado de siempre la ranura se sale (se omite) y por el otro no entra, la cara se sigue omitiendo."""
    vistos = []

    def riel_en(*a):
        vistos.append(1)
        if len(vistos) % 2:
            return None
        raise m.ErrorMotor("No entra: hay 3 mm y piden 20.")
    monkeypatch.setattr(m, "_riel_en", riel_en)
    with pytest.raises(m.ErrorMotor, match="Sección muy chica"):
        m.dividir(_cilindro_acostado(), (0, 0, 0), (1, 0, 0), "riel", 8, 5, 0.1)


def test_p687_muestra_dice_una_vez_y_como_dato_que_la_cantidad_es_por_parte():
    import importlib.util
    import sys
    from pathlib import Path
    carpeta = Path(__file__).parent.parent / "omnicad_plugin_cortar_unir"
    spec = importlib.util.spec_from_file_location("cu_p687", carpeta / "__init__.py", submodule_search_locations=[str(carpeta)])
    modulo = sys.modules["cu_p687"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 90, "width": 60, "height": 60})["ok"]
    assert api.llamar(s, "create_box", {"length": 30, "width": 60, "height": 40, "z": 20, "operation": "cut"})["ok"]
    valores = {"pieza": "", "corte": {"tipo": "plano", "id": "XY"}, "tipo": "clavija_suelta", "ancho": 8.0, "profundidad": 8.0,
               "holgura": 0.1, "cantidad": 2, "puntos": [], "conector": "", "invertir": False, "distancia": 0.0,
               "posicion": 40.0}
    dibujos = modulo.vista(valores, s.doc.estado_final.copia())
    textos = [(d.texto, d.color) for d in dibujos if hasattr(d, "texto")]
    assert [c for t, c in textos if "por parte" in t] == ["guia"], textos
    assert not any(c == "aviso" for _t, c in textos), textos
