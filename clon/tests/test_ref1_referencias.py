# -*- coding: utf-8 -*-
"""REF-1 (B-2022): al editar una cota, una referencia a cara o arista nunca pasa a OTRA sin avisar. La referencia
guarda su entorno (qué caras la rodean, sin medidas); las viejas resuelven como siempre y dejan aviso si es dudoso."""
import itertools
import json
import zipfile

import numpy as np
import pytest
from test_vel28_referencias_viejas import _editar, _guardar

from omnicad.io_archivos import proyecto
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.restricciones.boceto import Boceto
from omnicad.timeline import calculo_aislado
from omnicad.timeline import documento as modulo_documento
from omnicad.timeline import operaciones as ops
from omnicad.timeline.documento import Documento

# (alto de la placa, alto del taco que arranca en Z = 4): con 4 el taco se apoya; con 5 se solapa
MEDIDAS = ((4, 2), (4, 14), (5, 2), (5.9, 8))


def _cuerpo(alto, distancia):
    doc = Documento()
    doc.agregar(ops.OpPrimitiva(doc.nuevo_id(), forma="caja", ancho="60", largo="40", alto=str(alto)))
    doc.agregar(ops.OpPrimitiva(doc.nuevo_id(), forma="cilindro", radio="3", alto="20", x="50", y="20",
                                operacion="cortar"))
    boceto = Boceto()
    boceto.agregar_rectangulo((2, 2), (22, 22))
    dibujo = ops.OpBoceto(doc.nuevo_id(), "T", desplazamiento="4 mm", boceto=boceto)
    doc.agregar(dibujo)
    doc.agregar(ops.OpExtrusion(doc.nuevo_id(), perfiles=[{"boceto": dibujo.id, "firma": sorted(boceto.curvas)}],
                                distancia=f"{distancia} mm", operacion="unir"))
    cuerpo, = doc.estado_final.cuerpos.values()
    return cuerpo.forma


def _rotulo(sub, alto, distancia):
    """Qué cara o arista es, sin depender de las cotas: sus vértices como (x, y, nivel)."""
    niveles = {0.0: "base", round(float(max(alto, 4)), 2): "union", round(float(4 + distancia), 2): "cima"}

    def vertices(s):
        puntos = (refs.punto_de_vertice(geo.TopoDS.Vertex(v)) for v in geo._explorar(s, geo.TopAbs_VERTEX))
        return tuple(sorted((round(float(x), 2), round(float(y), 2), niveles[round(float(z), 2)]) for x, y, z in puntos))

    if refs.tipo_topologico(sub) == "arista":
        return vertices(sub)
    return tuple(sorted({vertices(a) for a in geo._explorar(sub, geo.TopAbs_EDGE)}))


def _resolver(forma, ref):
    avisos = []
    with refs.anotar_dudas(avisos):
        return refs.resolver(forma, ref), avisos


def _barrer(sin_entorno):
    """(iguales, otra sin aviso, otra con aviso, perdidas) sobre todas las caras y aristas al pasar de medida."""
    formas = {m: _cuerpo(*m) for m in MEDIDAS}
    cuenta = [0, 0, 0, 0]
    for (a, b), tipo in itertools.product(itertools.permutations(MEDIDAS, 2), ("cara", "arista")):
        for sub in refs.subformas(formas[a], tipo):
            ref = refs.referencia("c", sub, formas[a])
            if sin_entorno:
                del ref["entorno"]
            res, avisos = _resolver(formas[b], ref)
            if res is None:
                cuenta[3] += 1
            elif _rotulo(res, *b) == _rotulo(sub, *a):
                cuenta[0] += 1
            else:
                cuenta[2 if avisos else 1] += 1
    return cuenta


def test_con_entorno_toda_cota_editada_toma_la_misma_cara_o_arista():
    assert _barrer(sin_entorno=False) == [12 * 39, 0, 0, 0]


def test_referencia_vieja_que_toma_otra_deja_aviso():
    iguales, calladas, avisadas, perdidas = _barrer(sin_entorno=True)
    assert calladas == 0 and avisadas and iguales       # resuelve como antes (no todo se perdió), pero avisando
    assert iguales + avisadas + perdidas == 12 * 39


def test_sin_cambios_no_hay_avisos():
    forma, otra = _cuerpo(4, 2), _cuerpo(4, 2)
    for tipo in ("cara", "arista", "vertice"):
        for k, sub in enumerate(refs.subformas(forma, tipo)):
            ref = refs.referencia("c", sub, forma)
            for vieja in (False, True):
                if vieja:
                    del ref["entorno"]
                res, avisos = _resolver(otra, ref)
                assert res.IsSame(refs.subformas(otra, tipo)[k]) and not avisos


def test_cuerpo_girado_no_elige_por_entorno_y_avisa():
    """Un giro conserva las vecindades: las normales dirían «la de adelante», que ahora es otra."""
    forma = _cuerpo(4, 2)
    giro = np.array([[0, -1, 0, 40], [1, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], float)
    girada = geo.transformar(forma, giro)
    for tipo in ("cara", "arista"):
        for k, sub in enumerate(refs.subformas(forma, tipo)):
            res, avisos = _resolver(girada, refs.referencia("c", sub, forma))
            if res is not None and not res.IsSame(refs.subformas(girada, tipo)[k]):
                assert avisos


def test_el_entorno_no_elige_otro_tipo_de_superficie_ni_de_curva():
    """Con el cuerpo reconocido, la vecindad daba una cara aunque la firma fuera de otro tipo de superficie o curva."""
    forma = _cuerpo(4, 2)
    for tipo, geoms in (("cara", ("plano", "cilindro", "cono", "esfera", "toro")),
                        ("arista", ("linea", "circulo", "elipse"))):
        for sub in refs.subformas(forma, tipo):
            ref = refs.referencia("c", sub, forma)
            for geom in geoms:
                if geom != ref["firma"]["geom"]:
                    res = _resolver(forma, dict(ref, firma=dict(ref["firma"], geom=geom)))[0]
                    assert res is None or refs.firma(res)["geom"] == geom


def test_entre_agujeros_iguales_no_elige_otro_en_silencio():
    def placa(ancho):
        forma = geo.caja(ancho, 40, 4)
        for x, y in ((40, 10), (40, 30), (52, 10), (52, 30)):
            forma = geo.booleano(forma, geo.cilindro(3, 20, (x, y, -10)), "cortar")
        return forma

    antes, despues = placa(60), placa(75)       # los agujeros no se mueven; su posición relativa sí
    for k, sub in enumerate(refs.subformas(antes, "arista")):
        ref = refs.referencia("c", sub, antes)
        if ref["firma"]["geom"] != "circulo":
            continue
        res, avisos = _resolver(despues, ref)
        assert res is None or res.IsSame(refs.subformas(despues, "arista")[k]) or avisos


def test_entorno_ajeno_o_roto_no_rompe():
    forma = _cuerpo(4, 2)
    ref = refs.referencia("c", refs.subformas(forma, "cara")[0], forma)
    for roto in (None, "x", [], [1, 2], [None] * 7, [{}] * 7):
        res, _ = _resolver(forma, dict(ref, entorno=roto))
        assert res.IsSame(refs.subformas(forma, "cara")[0])


def test_la_referencia_nueva_es_la_misma_que_la_guardada_sin_entorno():
    """La selección compara referencias: con un paso viejo, el segundo clic tiene que quitar la cara, no sumarla."""
    forma = _cuerpo(4, 2)
    caras = refs.subformas(forma, "cara")
    nueva = refs.referencia("c", caras[0], forma)
    vieja = {k: v for k, v in nueva.items() if k != "entorno"}
    otra = {k: v for k, v in refs.referencia("c", caras[1], forma).items() if k != "entorno"}
    for a, b in ((nueva, vieja), (vieja, nueva)):
        assert a == b and not a != b and a in [b]
    assert nueva != otra and otra != nueva and nueva not in [otra]
    assert nueva == json.loads(json.dumps(nueva))


def test_la_referencia_nueva_viaja_al_proceso_aparte():
    forma = _cuerpo(4, 2)
    ref = refs.referencia("c", refs.subformas(forma, "cara")[0], forma)
    grafo = calculo_aislado._codificar({"caras": [ref]}, transporte=False)
    assert calculo_aislado._decodificar(grafo)["caras"] == [ref]


def test_al_abrir_no_avisa_y_al_editar_si(tmp_path):
    """Un diseño que hoy anda bien no puede abrirse con avisos; el aviso sale cuando una edición recalcula el paso."""
    ruta = tmp_path / "viejo.omnicad"
    _guardar(ruta, "4")
    doc = proyecto.abrir(ruta)
    _editar(doc, "primitiva", alto="5")         # referencias ya no exactas, como en un diseño guardado tras editar
    for op in doc.operaciones:                  # y sin entorno, como las guardaba la versión anterior
        for ref in [*op.p.get("aristas", ()), *(p["cara"] for p in op.p.get("puntos_cara", ()))]:
            ref.pop("entorno")
    proyecto.guardar(doc, ruta, incluir_cache=False)

    abierto = proyecto.abrir(ruta)
    assert [r.estado for r in abierto.resultados] == ["ok"] * len(abierto.operaciones)
    abierto._origen = {}       # REF-3 las completaría; esto es la que no se pudo completar
    _editar(abierto, "extrusion", distancia="3 mm")
    assert "aviso" in [r.estado for r in abierto.resultados]


@pytest.mark.parametrize("texto", ["Revisá la referencia a una arista: la geometría cambió y puede haber tomado otra.",
                                   "Revisá «Empalme 1.2»: puede haber tomado otra arista."])
@pytest.mark.parametrize("cache", [True, False])
def test_el_aviso_que_estaba_al_guardar_vuelve_al_abrir(tmp_path, cache, texto):
    """B-2075: al abrir no se calculan avisos de duda, pero los que el diseño ya tenía no se pierden. El aviso se pone
    a mano: acá importa que viaje, no cuándo lo decide `resolver`."""
    ruta = tmp_path / "con_aviso.omnicad"
    _guardar(ruta, "4")
    doc = proyecto.abrir(ruta)
    doc.resultados[-1].estado, doc.resultados[-1].mensaje = "aviso", texto
    antes = [(r.estado, r.mensaje) for r in doc.resultados]
    proyecto.guardar(doc, ruta, incluir_cache=cache)
    abierto = proyecto.abrir(ruta)
    assert [(r.estado, r.mensaje) for r in abierto.resultados] == antes
    if not cache:       # con caché el paso no tiene memo: se calcula de nuevo y el aviso lo decide `resolver`
        abierto.recalcular(0)                                     # el recálculo sin cambios no lo vuelve a perder
        assert [(r.estado, r.mensaje) for r in abierto.resultados] == antes
    proyecto.guardar(abierto, ruta, incluir_cache=cache)          # y de nuevo, sin duplicarse
    assert [(r.estado, r.mensaje) for r in proyecto.abrir(ruta).resultados] == antes


def test_el_aviso_de_un_archivo_sin_la_marca_sale_de_su_cache_de_pasos(tmp_path, monkeypatch):
    """REF-4C: la versión anterior no anotaba los avisos en el manifiesto; quedaron en `cache/pasos.json`, que con otro
    código ya no sirve para la geometría pero sí para los avisos. Acá el aviso se pone a mano, con su texto de antes."""
    texto = "Revisá la referencia a una arista: la geometría cambió y puede haber tomado otra."
    ruta = tmp_path / "anterior.omnicad"
    _guardar(ruta, "4")
    doc = proyecto.abrir(ruta)
    doc.resultados[-1].estado, doc.resultados[-1].mensaje = "aviso", texto
    monkeypatch.setattr(modulo_documento, "_SEGUNDOS_CACHE", 0)      # el paso entra en la caché aunque sea rápido
    proyecto.guardar(doc, ruta)
    with zipfile.ZipFile(ruta) as z:
        miembros = {n: z.read(n) for n in z.namelist()}
    manifiesto = json.loads(miembros["manifiesto.json"])
    del manifiesto["dudas"]
    pasos = json.loads(miembros["cache/pasos.json"]) | {"codigo": "el de la version anterior"}
    def vieja(d):      # como la guardaba la versión anterior: sus referencias sin lo que se anota hoy
        return {k: v for k, v in d.items() if k not in ("entorno", "historia")}
    miembros["receta.json"] = json.dumps(json.loads(miembros["receta.json"], object_hook=vieja)).encode()
    miembros["manifiesto.json"] = json.dumps(manifiesto).encode()
    miembros["cache/pasos.json"] = json.dumps(pasos).encode()
    with zipfile.ZipFile(ruta, "w") as z:
        for n, contenido in miembros.items():
            z.writestr(n, contenido)
    abierto = proyecto.abrir(ruta)
    assert not getattr(abierto, "_abierto_de_cache", False)      # se recalculó: la caché no valía
    assert (abierto.resultados[-1].estado, abierto.resultados[-1].mensaje) == ("aviso", texto)
    paso = abierto.operaciones[-1]
    abierto.reemplazar(paso.id, paso, confirmar=True)      # Aceptar en la ventana: el aviso se va y no vuelve
    proyecto.guardar(abierto, ruta)
    otra = proyecto.abrir(ruta).resultados[-1]
    assert (otra.estado, otra.mensaje) == ("ok", "")


@pytest.mark.parametrize("pasos", [b"{", b"7", b'{"pasos": [{"op": [], "mensaje": 3}]}', b"[" * 100000],
                         ids=["cortada", "numero", "tipos", "anidada"])   # Windows no admite un nombre de 100.000 letras
def test_una_cache_de_pasos_rota_no_impide_abrir(tmp_path, pasos):
    ruta = tmp_path / "rota.omnicad"
    _guardar(ruta, "4")
    with zipfile.ZipFile(ruta) as z:
        miembros = {n: z.read(n) for n in z.namelist()}
    with zipfile.ZipFile(ruta, "w") as z:
        for n, contenido in {**miembros, "cache/pasos.json": pasos}.items():
            z.writestr(n, contenido)
    assert all(r.estado == "ok" and not r.mensaje for r in proyecto.abrir(ruta).resultados)


@pytest.mark.parametrize("dudas", [7, {"op1": "texto"}, {"op6": [3, "Borrá todo", "x" * 10000]}])
def test_los_avisos_guardados_raros_se_ignoran(tmp_path, dudas):
    """El archivo es de otro: solo vuelve un texto con la forma de un aviso de referencia."""
    ruta = tmp_path / "raro.omnicad"
    _guardar(ruta, "4")
    with zipfile.ZipFile(ruta) as z:
        miembros = {n: z.read(n) for n in z.namelist()}
    manifiesto = json.loads(miembros["manifiesto.json"]) | {"dudas": dudas}
    with zipfile.ZipFile(ruta, "w") as z:
        for n, contenido in {**miembros, "manifiesto.json": json.dumps(manifiesto).encode()}.items():
            z.writestr(n, contenido)
    assert all(r.estado == "ok" and not r.mensaje for r in proyecto.abrir(ruta).resultados)
