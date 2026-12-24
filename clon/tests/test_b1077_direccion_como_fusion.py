"""B-1077: con «Dirección» entre dos círculos coaxiales la pared de la Solevación es la de Fusion (no gira el meridiano: las
derivadas de borde van por cuartos). Volúmenes medidos en Fusion (2026-12-24) y la fórmula que dan sus cortes."""
import math

import numpy as np
import pytest
from test_solido23_solevacion_receta_vieja import _circulos, _ok, _perfil, _volumen

from omnicad.api import llamar
from omnicad.api.sesion import Sesion
from omnicad.nucleo import geometria as geo
from omnicad.timeline.documento import Documento

# r0, r1, alto, (ángulo, peso) en el inicio y en el final (None = libre), mm³ en Fusion
CASOS = [
    (10, 10, 30, (30, .5), None, 12994.10), (10, 10, 30, (30, 1), None, 14174.94), (10, 10, 30, (30, 2), None, 18911.46),
    (10, 10, 30, None, (30, .5), 6506.61), (10, 10, 30, None, (30, 1), 5798.58), (10, 10, 30, None, (30, 2), 3697.49),
    (10, 10, 30, (30, 1), (30, 1), 9524.17), (10, 8, 30, (30, 1), None, 12474.87),
    (10, 16, 40, (45, 1), None, 34467.59), (10, 16, 40, None, (45, 1), 11900.63), (10, 16, 40, (60, 1), None, 36671.87),
    (10, 16, 40, (15, 1), (15, 1), 21513.11), (10, 16, 40, (0, 1), None, 18604.61), (10, 5, 30, None, (20, 1), 2949.36)]


def _condiciones(inicio, fin):
    return {clave: {"type": "direction", "angle": c[0], "weight": c[1]}
            for clave, c in (("start_condition", inicio), ("end_condition", fin)) if c}


def _solevacion(r0, r1, alto, inicio, fin, herramienta="loft"):
    sesion = Sesion()
    bocetos = [_circulos(sesion, 0, r0), _circulos(sesion, alto, r1)]
    secciones = [{"sketch": b, "profile": 0} for b in bocetos]
    _ok(sesion, herramienta, **{"sections" if herramienta == "loft" else "profiles": secciones}, **_condiciones(inicio, fin))
    return sesion


def _forma(sesion):
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma)
    return cuerpo.forma


def _fusion(r0, r1, alto, inicio, fin):
    """(xy, z) del primer cuarto según la fórmula comprobada contra los cortes de Fusion: xy[v, t, 2], z[v]."""
    t, v = np.linspace(0, 1, 181), np.linspace(0, 1, 1201)
    arco = np.stack([np.cos(t * math.pi / 2), np.sin(t * math.pi / 2)], -1)

    def campo(m):
        h01 = 3 * t**2 - 2 * t**3
        return np.stack([1 - h01 - m * (t**3 - t**2), m * (t**3 - 2 * t**2 + t) + h01], -1)
    cuerda = np.array([r1 - r0, float(alto)])

    def guia(c):
        a = math.radians(c[0])
        return c[1] * alto * math.sin(a) * campo(math.pi / 2), c[1] * alto * math.cos(a)

    def libre(otro):
        a, peso = math.radians(otro[0]), max(otro[1], 1.0)
        u = np.array([math.sin(a), math.cos(a)])
        d = 2 * cuerda + (1 - peso) * alto * u - (cuerda @ u) / peso * u
        return cuerda[0] * campo(math.pi / 2) + (d[0] - cuerda[0]) * campo(1.0), d[1]
    d0, z0 = guia(inicio) if inicio else libre(fin)
    d1, z1 = guia(fin) if fin else libre(inicio)
    s = v[:, None, None]
    h01, h10, h11 = 3 * s**2 - 2 * s**3, s**3 - 2 * s**2 + s, s**3 - s**2
    xy = (1 - h01) * r0 * arco + h10 * d0 + h01 * r1 * arco + h11 * d1
    z = h10 * z0 + h01 * alto + h11 * z1
    return xy, z[:, 0, 0]


@pytest.mark.parametrize("r0,r1,alto,inicio,fin,volumen", CASOS)
def test_b1077_volumen_y_pared_de_fusion(r0, r1, alto, inicio, fin, volumen):
    forma = _forma(_solevacion(r0, r1, alto, inicio, fin))
    assert geo.volumen(forma) == pytest.approx(volumen, rel=1e-3)
    assert len(geo.caras(forma)) == 3
    (pared,) = [c for c in geo.caras(forma) if geo.BRep_Tool.Surface_s(c).IsKind("Geom_BSplineSurface")]
    superficie = geo.BRep_Tool.Surface_s(pared)
    u0, u1, v0, v1 = superficie.Bounds()
    xy, z = _fusion(r0, r1, alto, inicio, fin)
    cortes = {}
    for u in np.linspace(u0, u1, 33):                 # las cuatro vueltas, también entre los meridianos
        for v in np.linspace(v0, v1, 23):
            p = superficie.Value(float(u), float(v))
            if v not in cortes:
                q = np.array([[np.interp(p.Z(), z, xy[:, j, k]) for k in (0, 1)] for j in range(xy.shape[1])])
                cortes[v] = np.degrees(np.arctan2(q[:, 1], q[:, 0])), np.hypot(*q.T)
            angulo = math.degrees(math.atan2(p.Y(), p.X())) % 90
            radio = math.hypot(p.X(), p.Y())
            assert radio == pytest.approx(float(np.interp(angulo, *cortes[v])), abs=0.02), (u, v)
    for v, radio in ((v0, r0), (v1, r1)):             # los bordes son los círculos mismos
        for u in np.linspace(u0, u1, 41):
            p = superficie.Value(float(u), float(v))
            assert math.hypot(p.X(), p.Y()) == pytest.approx(radio, abs=1e-6)


def test_b1077_la_de_superficie_es_la_misma_pared():
    solido = _forma(_solevacion(10, 10, 30, (30, 1), None))
    lamina = _forma(_solevacion(10, 10, 30, (30, 1), None, "create_surface_loft"))
    assert len(geo.caras(lamina)) == 1
    assert geo.area(lamina) == pytest.approx(geo.area(solido) - 2 * math.pi * 100, rel=1e-6)


def test_b1077_unida_a_un_cilindro_no_deja_astillas_y_se_vacia():
    """B-1955 sobre un cuerpo ya modificado: el borde de la pared es el círculo de la cara."""
    sesion = Sesion()
    _ok(sesion, "create_cylinder", radius=10, height=20)
    arriba = _circulos(sesion, 50, 5)
    _ok(sesion, "loft", sections=[">Z", {"sketch": arriba, "profile": 0}], operation="join", body="Cuerpo1",
        end_condition={"type": "direction", "angle": 20, "weight": 1})
    assert len(geo.caras(_forma(sesion))) == 4        # base, cilindro, pared y tapa
    lleno = _volumen(sesion.doc)
    _ok(sesion, "shell", body="Cuerpo1", faces=">Z", thickness=1)
    assert 0 < _volumen(sesion.doc) < 0.6 * lleno


def test_b1077_un_anillo_lleva_la_misma_pared_y_conserva_su_agujero():
    sesion = Sesion()
    _ok(sesion, "run_operation", type="solevacion", params={
        "secciones": [_perfil(sesion, _circulos(sesion, z, 10, 6)) for z in (0, 30)], "condicion_exacta": True,
        "condicion_inicio": {"tipo": "direccion", "angulo": "30 deg", "peso": "1"}})
    forma = _forma(sesion)
    assert len(geo.caras(forma)) == 4
    assert geo.volumen(forma) == pytest.approx(14174.94 - math.pi * 36 * 30, rel=1e-3)


def test_b1077_un_diseno_guardado_abre_igual_y_al_editar_pasa_a_fusion():
    sesion = Sesion()
    secciones = [_perfil(sesion, _circulos(sesion, z, 10)) for z in (0, 30)]
    receta = sesion.doc.a_dict()
    receta["operaciones"].append({"tipo": "solevacion", "id": "guardado", "nombre": "Guardada", "params": {
        "secciones": secciones, "condicion_inicio": {"tipo": "direccion", "angulo": "30 deg", "peso": "1"},
        "condicion_exacta": True, "version_angulo": 2, "version_tope": 2, "version_solevacion": 5}})
    receta["marcador"] = len(receta["operaciones"])
    sesion.doc = Documento.desde_dict(receta)
    resultado = sesion.doc.resultados[-1]
    assert resultado.estado == "aviso" and "«Dirección» como en la versión anterior." in resultado.mensaje
    assert _volumen(sesion.doc) == pytest.approx(GUARDADO, rel=1e-4)
    editado = llamar(sesion, "edit_feature", {"feature": "guardado", "params": {"cadena": True}})
    assert editado["ok"] and "La pieza cambió" in str(editado["avisos"]), editado
    assert _volumen(sesion.doc) == pytest.approx(14174.94, rel=1e-3)


GUARDADO = 14361.52      # mm³ que daba la versión 5 (meridiano girado)
