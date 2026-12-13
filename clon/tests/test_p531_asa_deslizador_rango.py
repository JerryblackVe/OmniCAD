"""P-531 (SDK): un asa propia también va en un campo «deslizador» o «rango», y su `mover` los escribe (sin Qt)."""
import pytest

from omnicad import api, sdk

DESLIZADOR = ("nivel", "Nivel", "deslizador", {"minimo": 0, "maximo": 10})
ENTERO_DECIMAL = ("fino", "Fino", "deslizador", {"minimo": 0, "maximo": 1, "decimales": 2})
RANGO = ("banda", "Banda", "rango", {"minimo": 0, "maximo": 100})


def _con_asa(campo, asa):
    return (*campo[:3], {**campo[3], "asa": asa})


def _banda(medida, valores):
    return {"banda": [valores["banda"][0], medida]}


def test_el_asa_propia_carga_en_un_deslizador_y_en_un_rango():
    campos = (DESLIZADOR, RANGO)
    sdk._validar_asa("d", sdk.AsaPropia((0, 0, 0), direccion=(0, 0, 1)), "deslizador", campos)
    sdk._validar_asa("r", sdk.AsaPropia((0, 0, 0), direccion=(0, 0, 1), donde=lambda v: v["banda"][1], mover=_banda), "rango", campos)


def test_un_rango_pide_donde_y_mover_y_las_otras_asas_siguen_sin_ir():
    campos = (DESLIZADOR, RANGO)
    with pytest.raises(ValueError, match="rango"):
        sdk._validar_asa("r", sdk.AsaPropia((0, 0, 0), direccion=(0, 0, 1)), "rango", campos)
    with pytest.raises(ValueError, match="Flecha va en un campo"):
        sdk._validar_asa("d", sdk.Flecha((0, 0, 0), direccion=(0, 0, 1)), "deslizador", campos)


def test_mover_escribe_un_deslizador_dentro_de_sus_topes_y_decimales():
    campos = (DESLIZADOR, ENTERO_DECIMAL)
    asa = sdk.AsaPropia((0, 0, 0), direccion=(0, 0, 1), mover=lambda m, v: {"nivel": m * 3, "fino": m / 7})
    assert sdk.escrituras_de_asa(asa, "nivel", 1.6, {}, campos) == {"nivel": 5, "fino": 0.23}
    assert sdk.escrituras_de_asa(asa, "nivel", 50, {}, campos) == {"nivel": 10, "fino": 1}      # tope de cada campo
    assert type(sdk.escrituras_de_asa(asa, "nivel", 1.6, {}, campos)["nivel"]) is int


def test_mover_escribe_un_rango_y_rechaza_lo_que_no_es_un_par_ordenado():
    asa = sdk.AsaPropia((0, 0, 0), direccion=(0, 0, 1), donde=lambda v: v["banda"][1], mover=_banda)
    assert sdk.escrituras_de_asa(asa, "banda", 70.4, {"banda": [20, 90]}, (RANGO,)) == {"banda": [20, 70]}
    assert sdk.escrituras_de_asa(asa, "banda", 500, {"banda": [20, 90]}, (RANGO,)) == {"banda": [20, 100]}
    with pytest.raises(ValueError, match="no pasa de"):
        sdk.escrituras_de_asa(asa, "banda", 5, {"banda": [20, 90]}, (RANGO,))
    por_numero = sdk.AsaPropia((0, 0, 0), direccion=(0, 0, 1), donde=lambda v: 1, mover=lambda m, v: {"banda": m})
    with pytest.raises(ValueError, match=r"\[desde, hasta\]"):
        sdk.escrituras_de_asa(por_numero, "banda", 5, {}, (RANGO,))


def test_la_herramienta_para_agentes_devuelve_el_deslizador_y_el_rango(monkeypatch):
    class Prueba:
        PARAMS = {"nivel": 2, "banda": [10, 40]}

    asa_d = sdk.AsaPropia((0, 0, 0), direccion=(0, 0, 1), mover=lambda m, v: {"nivel": m, "banda": [v["banda"][0], v["banda"][1] + m]})
    campos = (_con_asa(DESLIZADOR, asa_d), RANGO)
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, "plugin_p531__prueba", (Prueba, campos))
    r = api.llamar(api.Sesion(), "drag_plugin_handle", {"operation": "plugin_p531__prueba", "field": "nivel",
                                                         "measure": [3]})
    assert r["ok"], r
    assert r["result"]["writes"] == {"nivel": 3, "banda": [10, 43]}


# ---------------------------------------------------------------- en la ventana
import test_sdk_asas as base  # noqa: E402
from test_manipuladores import _arrastrar  # noqa: E402
from test_sdk_asas import abrir  # noqa: E402,F401,F811  (la fixture, para pytest)


class _PiezaNivel(base._Pieza):
    PARAMS = {"zonas": [], "medida": "10 mm", "nivel": 3, "banda": [2, 6]}


def _tarjeta(asa_nivel, asa_banda):
    campos = (("zonas", "Perfil", "perfiles"), ("medida", "Medida", "longitud"),
              ("nivel", "Nivel", "deslizador", {"minimo": 0, "maximo": 20, "asa": asa_nivel}),
              ("banda", "Banda", "rango", {"minimo": 0, "maximo": 20, "asa": asa_banda}))
    return _PiezaNivel, campos, "caja", "Prueba de asas."


def test_el_asa_propia_arrastra_un_deslizador_y_un_rango_en_la_ventana(abrir, monkeypatch):  # noqa: F811
    nivel = sdk.AsaPropia("zonas", direccion="normal")
    banda = sdk.AsaPropia("zonas", direccion="normal", donde=lambda v: v["banda"][1],
                          mover=lambda m, v: {"banda": [v["banda"][0], m]})
    monkeypatch.setattr(base, "_declaracion", lambda asa, clase=None: _tarjeta(nivel, banda))
    v, panel = abrir(None, _PiezaNivel)
    g = panel.manipuladores
    asas = {m.clave: m for m in g.manips if hasattr(m, "asa")}
    assert set(asas) == {"nivel", "banda"}
    assert not any(m.con_caja for m in asas.values())            # un deslizador y un rango no llevan caja de medida
    for clave, destino in (("nivel", 12), ("banda", 15)):
        m = asas[clave]
        _valores, medida, punto = m._donde(g)
        s, ok = g.pantalla([punto, punto + (0, 0, destino - medida)])
        assert ok.all()
        _arrastrar(v.visor, s[0], s[1])
    assert panel.valores["nivel"] == pytest.approx(12, abs=1) and isinstance(panel.valores["nivel"], int)
    assert panel.valores["banda"][0] == 2 and panel.valores["banda"][1] == pytest.approx(15, abs=1)
    assert panel.valores["banda"][1] > panel.valores["banda"][0]
