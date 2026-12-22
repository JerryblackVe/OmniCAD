"""P-263: espesor en mm, sólidos cerrados y corte contra el cuerpo."""
import time
from pathlib import Path

import numpy as np
import pytest
from manifold3d import Error, Manifold, Mesh64

from omnicad.nucleo import celosias
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import malla as ml


def _manifold(malla):
    sol = Manifold(Mesh64(malla.vertices, malla.caras.astype(np.uint64)))
    assert sol.status() == Error.NoError and malla.es_cerrada()
    assert sum(p.volume() > 0 for p in sol.decompose()) == 1
    return sol


def test_formula_gyroid():
    assert celosias.campo_tpms("gyroid", [[0, 0, 0], [2.5, 0, 0]], 10) == pytest.approx([0, 1])


@pytest.mark.parametrize(("patron", "punto", "valor"), [
    ("schwarz_p", [5, 5, 2.5], -2), ("diamond", [2.5, 2.5, 2.5], 1),
])
def test_otras_formulas_tpms(patron, punto, valor):
    assert celosias.campo_tpms(patron, [punto], 10) == pytest.approx([valor])


@pytest.fixture(scope="module")
def cubo():
    return geo.caja(40, 40, 40)


@pytest.fixture(scope="module", params=(*celosias.TPMS, "delaunay", "honeycomb", "spinodoid"))
def lamina(cubo, request):
    patron = request.param
    return patron, celosias.relleno_celosia(cubo, patron, celda=16, espesor=1.2)


def test_espesor_de_pared_medido_con_rayos(cubo):
    # En y = z = 12,5 la pared de Schwarz P cruza el eje X en diagonal: ancho = espesor · √3.
    for espesor in (0.8, 1.2):
        sol = _manifold(celosias.relleno_celosia(cubo, "schwarz_p", celda=10, espesor=espesor))
        xs = sorted(h.position[0] for h in sol.ray_cast([0.01, 12.5, 12.5], [39.99, 12.5, 12.5]))
        anchos = np.subtract(xs[1::2], xs[0::2])
        assert len(anchos) == 8 and anchos == pytest.approx(espesor * 3**.5, rel=.1)


def test_lamina_cubo(lamina):
    _, m = lamina
    assert 0.10 < _manifold(m).volume() / 40**3 < 0.35
    for eje in range(3):
        assert (abs(m.vertices[:, eje]) < .25).sum() > 4
        assert (abs(m.vertices[:, eje] - 40) < .25).sum() > 4


def _caras_cerradas(sol):
    for eje in range(3):
        for cara, signo in [(0, 1), (40, -1)]:
            for u in (3.4, 19.3, 36.4):
                for v in (4.7, 21.1, 35.9):
                    afuera, adentro = [u, v], [u, v]
                    afuera.insert(eje, cara - signo * .4)
                    adentro.insert(eje, cara + signo * .5)
                    assert len(sol.ray_cast(afuera, adentro)) == 1, (eje, cara, u, v)


def test_piel_cierra_caras_y_aumenta_el_volumen(lamina, cubo):
    patron, abierta = lamina
    con_piel = _manifold(celosias.relleno_celosia(cubo, patron, celda=16, piel=1.2))
    assert abierta.volumen() < con_piel.volume() < 40**3
    _caras_cerradas(con_piel)


def test_delaunay_aristas_unicas_y_distancia_a_la_capsula():
    from itertools import combinations

    from scipy.spatial import Delaunay

    sitios = np.random.default_rng(36).uniform(0, 20, (30, 3))
    esperadas = {tuple(sorted((a, b))) for t in Delaunay(sitios).simplices for a, b in combinations(t, 2)}
    assert {tuple(a) for a in celosias.aristas_delaunay(sitios)} == esperadas
    # La barra larga es la más cercana aunque su punto medio quede lejísimos.
    barras = np.array([[[0, 0, 0], [30, 0, 0]], [[0, 2, 0], [1, 2, 0]]])
    assert celosias.campo_delaunay(np.array([[.5, .1, 0], [31, 0, 0]]), barras, 1.2) == pytest.approx([-.5, .4])


def test_honeycomb_distancia_y_deformacion_en_xy():
    p = [[0, 0, 0], [5, 0, 10], [5, 0, -10]]
    assert celosias.campo_honeycomb(p, 10, 1.2, amplitud=0) == pytest.approx([4.4, -.6, -.6])
    x = 5 - np.sin(2 * np.pi / 20)
    assert celosias.campo_honeycomb([[x, 1, 0]], 10, 1.2, amplitud=1, onda=20)[0] == pytest.approx(-.6)


@pytest.mark.parametrize("lamina", ["spinodoid"], indirect=True)
def test_densidad_y_semilla_spinodoid(cubo, lamina):
    patron, malla = lamina
    volumen = malla.volumen()
    assert .25 < volumen / 40**3 < .35
    otra = celosias.relleno_celosia(cubo, patron, celda=16, densidad=30, semilla=42)
    assert otra.volumen() == pytest.approx(volumen, rel=1e-8)


def test_spinodoid_apaga_los_conos_de_angulo_cero():
    f = celosias.campo_spinodoid([[2, 0, 0], [2, 10, 0]], 10, angulos=(.001, 0, 0))
    assert abs(f[0] - f[1]) < .001
    with pytest.raises(geo.ErrorGeometria, match="cono activo"):
        celosias.campo_spinodoid([[0, 0, 0]], 10, angulos=(0, 0, 0))


@pytest.mark.parametrize("forma", [lambda: geo.esfera(20), lambda: geo.cilindro(15, 40)], ids=["esfera", "cilindro"])
def test_gyroid_en_cuerpos_curvos(forma):
    assert _manifold(celosias.relleno_celosia(forma())).volume() > 0


def test_cubo_40_por_defecto():
    inicio = time.perf_counter()
    m = celosias.relleno_celosia(geo.caja(40, 40, 40))
    segundos = time.perf_counter() - inicio
    assert _manifold(m).volume() > 0
    assert segundos <= 3., f"Gyroid: {segundos:.2f} s"


def test_grilla_rechaza_la_celda_subresuelta(cubo):
    with pytest.raises(geo.ErrorGeometria, match="tamaño de celda"):
        celosias.relleno_celosia(cubo, celda=1e-200)


def test_red_respeta_un_hueco_cerrado():
    hueca = geo.booleano(geo.caja(16, 16, 16), geo.esfera(4, (8, 8, 8)), "cortar")
    malla = celosias.relleno_celosia(hueca, "schwarz_p", celda=7, tipo="red", piel=1.2)
    sol = _manifold(malla)
    assert sol.volume() < 16**3
    assert not sol.ray_cast((6, 8, 8), (10, 8, 8))
    assert sol.ray_cast((8, 8, 8), (8, 8, 13))


@pytest.mark.parametrize("patron", ["voronoi", "voronoi_organico"])
def test_piel_en_los_voronoi(cubo, patron):
    opts = {"espesor": 2, "suavidad": 50} if patron == "voronoi_organico" else {"espesor": 1.2}
    cerrada = _manifold(celosias.relleno_celosia(cubo, patron, piel=2, **opts))
    assert .1 * 40**3 < cerrada.volume() < .35 * 40**3
    _caras_cerradas(cerrada)


def _llamar(sesion, nombre, **args):
    from omnicad import api

    r = api.llamar(sesion, nombre, args)
    assert r["ok"], r
    return r["result"]


def test_api_celosia_una_accion_en_el_componente_del_cuerpo(monkeypatch):
    from omnicad import api
    from omnicad.api import herramientas_preferencias

    monkeypatch.setattr(herramientas_preferencias, "pared_minima", lambda: .95)
    s = api.Sesion()
    _llamar(s, "create_box", length=12, width=12, height=12, name="Caja")
    _llamar(s, "create_component", bodies=["Caja"], name="Pieza")
    _llamar(s, "activate_component")
    previo = s.cuerpo("Caja")
    r = _llamar(s, "create_lattice_infill", body=previo.id, thickness="0.8 mm + 0.4 mm", cell_size=6)
    paso = s.doc.operaciones[-1]
    assert r["feature"]["type"] == paso.TIPO == "celosia" and paso.p["espesor_min"] == "0.95 mm"
    nuevo = s.cuerpo("Caja")
    assert nuevo.tipo == "malla" and nuevo.componente == previo.componente
    assert 0 < _manifold(nuevo.forma).volume() < 12**3
    _llamar(s, "undo")
    assert s.cuerpo("Caja").id == previo.id and s.cuerpo("Caja").tipo == "solido"


def test_api_rechaza_patron_desconocido_en_espanol():
    from omnicad import api

    s = api.Sesion()
    r = api.llamar(s, "create_lattice_infill", {"body": "Caja", "pattern": "cualquiera"})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS"
    assert r["mensaje"] == "Patrón de celosía no válido."
    assert not s.doc.operaciones


def test_una_tarjeta_con_campos_segun_patron():
    from omnicad.ui.comandos import CATALOGO, POR_TIPO

    clase = CATALOGO["celosia"]
    assert POR_TIPO["voronoi_3d"] is POR_TIPO["voronoi_organico"] is clase
    assert "voronoi_3d" not in CATALOGO and "voronoi_organico" not in CATALOGO
    campos = clase().campos(None)
    patrones = next(c for c in campos if c.clave == "patron")
    assert patrones.defecto == "gyroid" and patrones.opciones == celosias.PATRONES
    limites = {"spinodoid": "densidad", "delaunay": "puntos_delaunay", "honeycomb": "amplitud",
               "voronoi": "regularidad", "voronoi_organico": "celdas"}
    for patron in patrones.opciones:
        v = {c.clave: c.defecto for c in campos} | {"patron": patron}
        visibles = [c for c in campos if c.visible_si is None or c.visible_si(v)]
        assert len([c for c in visibles if not c.avanzado]) <= 5
        avanzados = {c.clave for c in visibles if c.avanzado}
        assert ("tipo" in avanzados) == (patron in celosias.TPMS)
        for p, campo in limites.items():
            assert (campo in avanzados) == (p == patron)


def test_celosia_permite_anclar_y_cambiar_atajo(monkeypatch, tmp_path):
    from omnicad import api

    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "ajustes.ini"))
    s = api.Sesion()
    assert _llamar(s, "set_shortcut", command="celosia", keys="Ctrl+Alt+9")["current"] == "Ctrl+Alt+9"
    seccion = "SÓLIDO/CREAR"
    _llamar(s, "set_ribbon_section", section=seccion, tools=["celosia", "extruir"])
    crear = next(f for f in _llamar(s, "get_ribbon", tab="SÓLIDO")["sections"] if f["section"] == seccion)
    assert (crear["tools"][0]["command"], crear["tools"][0]["title"]) == ("celosia", "Celosía")
    assert _llamar(s, "reset_ribbon", section=seccion)["changed"] == 0


def test_voronoi_guardado_por_040_se_reedita_con_el_mismo_tipo_e_ids():
    from omnicad.io_archivos import proyecto
    from omnicad.ui.comando import ContextoComando
    from omnicad.ui.comandos import comando_para

    # Guardado sin caché en el corte 0.4.0 (962ee576), con un Voronoi de cinco puntos.
    doc = proyecto.abrir(Path(__file__).parent / "datos" / "voronoi-0.4.0.omnicad")
    viejo = doc.operaciones[-1]
    cid = viejo.p["cuerpo"]
    antes = doc.estado_final.cuerpos[cid].forma
    assert viejo.TIPO == "voronoi_3d" and geo.es_valida(antes)
    ctx = ContextoComando(doc, op=viejo)
    comando = comando_para(viejo)()
    v = comando.desde_op(viejo, ctx)
    assert v["patron"] == "voronoi" and v["cantidad"] == 5 and v["espesor"] == "0.8"
    editado = comando.construir(v, ctx)
    assert editado.a_dict() == viejo.a_dict()
    doc.reemplazar(viejo.id, editado)
    despues = doc.estado_final.cuerpos[cid].forma
    assert geo.volumen(despues) == pytest.approx(geo.volumen(antes), rel=1e-8)
    doc.reemplazar(viejo.id, comando.construir({**v, "espesor": "1 mm"}, ctx))
    assert geo.volumen(doc.estado_final.cuerpos[cid].forma) > geo.volumen(antes)


@pytest.mark.parametrize("patron", ["voronoi_organico", "gyroid"])
def test_b1803_mover_la_pieza_no_cambia_la_celosia(patron):
    """Cilindro: su teselado redondeado elige otras diagonales según dónde está la pieza."""
    a = geo.cilindro(10, 15)
    d = np.array([13.7, -7.3, 5.1])
    antes, despues = (celosias.relleno_celosia(f, patron, celdas=30, celda=8) for f in (a, geo.trasladar(a, d)))
    assert len(despues.caras) == len(antes.caras)
    np.testing.assert_allclose(despues.vertices - d, antes.vertices, atol=1e-6)


def test_b1803_los_puntos_a_mano_se_mueven_con_la_pieza(cubo):
    d = np.array([100.0, -40.0, 7.0])
    puntos = np.array([[10, 10, 10], [30, 12, 15], [15, 30, 25], [28, 27, 8], [20, 20, 30]], float)
    lo = np.array(geo.caja_envolvente(cubo)[0])
    antes = celosias.relleno_celosia(cubo, "voronoi", espesor=3, puntos=lo + puntos)
    despues = celosias.relleno_celosia(geo.trasladar(cubo, d), "voronoi", espesor=3, puntos=lo + puntos + d)
    assert despues.volumen() == pytest.approx(antes.volumen(), rel=1e-6)
    np.testing.assert_allclose(np.ptp(despues.vertices, axis=0), np.ptp(antes.vertices, axis=0), atol=1e-6)
    np.testing.assert_allclose(despues.vertices.min(0) - antes.vertices.min(0), d, atol=1e-6)
    with pytest.raises(geo.ErrorGeometria):                                # vacía: el aviso de siempre, no uno de numpy
        celosias.relleno_celosia(cubo, "voronoi", espesor=3, puntos=[])


def test_b1803_el_sorteo_no_depende_del_orden_ni_de_la_diagonal_del_teselador():
    from omnicad.nucleo.voronoi_organico import _triangulos_fijos

    cuadrado = [[0, 0, 0], [2, 0, 0], [2, 1, 0], [0, 1, 0]]
    una = ml.Malla(cuadrado, [[0, 1, 2], [0, 2, 3]])
    otra = ml.Malla(cuadrado, [[3, 1, 2], [1, 3, 0]])          # la otra diagonal, en otro orden
    np.testing.assert_array_equal(_triangulos_fijos(una), _triangulos_fijos(otra))
    np.testing.assert_allclose(np.cross(*np.diff(_triangulos_fijos(otra), axis=1).transpose(1, 0, 2))[:, 2], 2)
