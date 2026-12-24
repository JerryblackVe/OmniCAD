# -*- coding: utf-8 -*-
"""Reparación de Boceto, carril API (H4 y H132): las herramientas trabajan sobre la geometría que se ve.

El boceto de base es el del reporte: un rectángulo de 40×20 con una cota de 80 en el lado de abajo, o sea que la
geometría guardada (40 de ancho) ya no es la resuelta (80). Cada familia de herramientas tiene un caso acá."""
import math
import time

import pytest

from omnicad import api


def _rectangulo():
    """(llamar, id de la cota, ids de los lados abajo, derecha, arriba, izquierda)."""
    s = api.Sesion()

    def ok(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], r
        return r["result"]
    ok("create_sketch", name="S", plane="XY")
    lados = [e["id"] for e in ok("draw_rectangle", sketch="S", x1=0, y1=0, x2=40, y2=20)["entities"]]
    ok("add_dimension", sketch="S", type="distance", entities=[lados[0]], value=80)
    return ok, _boceto(ok)["dimensions"][0]["id"], lados


def _boceto(ok):
    return ok("get_sketch", sketch="S")


def _curva(ok, cid):
    return next(e for e in _boceto(ok)["entities"] if e["id"] == cid)


def _punta(ok, cid, cual="end"):
    return pytest.approx(_curva(ok, cid)[cual], abs=1e-6)


def _largos(ok, lados):
    return [_curva(ok, c)["length"] for c in lados]


def test_la_geometria_de_base_es_la_resuelta():
    ok, _cota, lados = _rectangulo()
    assert _largos(ok, lados) == pytest.approx([80, 20, 80, 20], abs=1e-6)


# ---------------------------------------------------------------- dibujar
def test_h4_dibujar_desde_una_esquina_arranca_donde_se_pide():
    ok, _cota, lados = _rectangulo()
    (linea,) = ok("draw_line", sketch="S", start_x=40, start_y=0, end_x=40, end_y=-10)["entities"]
    assert _curva(ok, linea["id"])["start"] == pytest.approx([40, 0], abs=1e-6)
    assert _curva(ok, linea["id"])["length"] == pytest.approx(10, abs=1e-6)
    assert _largos(ok, lados) == pytest.approx([80, 20, 80, 20], abs=1e-6)


# ---------------------------------------------------------------- transformar
def test_h4_girar_conserva_la_forma_y_la_cota():
    ok, _cota, lados = _rectangulo()
    ok("transform_sketch", sketch="S", entities=lados, angle=90, center_x=0, center_y=0)
    assert _largos(ok, lados) == pytest.approx([80, 20, 80, 20], abs=1e-6)
    assert _curva(ok, lados[0])["end"] == pytest.approx([0, 80], abs=1e-6)
    assert [c["value"] for c in _boceto(ok)["dimensions"]] == pytest.approx([80], abs=1e-6)


def test_mover_un_punto_parte_de_lo_que_se_ve():
    ok, _cota, lados = _rectangulo()
    esquina = _curva(ok, lados[2])["points"][0]                    # (80, 20)
    ok("move_sketch_point", sketch="S", point=esquina, x=80, y=35)
    assert _largos(ok, lados) == pytest.approx([80, 35, 80, 35], abs=1e-6)


# ---------------------------------------------------------------- borrar
def test_h4_borrar_la_cota_deja_la_medida_que_se_veia():
    ok, cota, lados = _rectangulo()
    ok("delete_sketch_entities", sketch="S", entities=[cota])
    assert not _boceto(ok)["dimensions"]
    assert _largos(ok, lados) == pytest.approx([80, 20, 80, 20], abs=1e-6)


# ---------------------------------------------------------------- modificar
def test_empalmar_la_esquina_que_movio_la_cota():
    ok, _cota, lados = _rectangulo()
    ok("sketch_fillet", sketch="S", radius=5, entity1=lados[0], entity2=lados[1])
    assert _largos(ok, lados[:2]) == pytest.approx([75, 15], abs=1e-6)


# ---------------------------------------------------------------- patrones
def test_patron_copia_el_lado_con_su_largo_resuelto():
    ok, _cota, lados = _rectangulo()
    r = ok("sketch_rectangular_pattern", sketch="S", entities=[lados[0]], count1=2, distance1=30, angle=90)
    (copia,) = [e["id"] for e in r["entities"] if e["type"] == "line"]
    assert _curva(ok, copia)["length"] == pytest.approx(80, abs=1e-6)


# ---------------------------------------------------------------- cotas
def _texto_de_cota(ok):
    """(distancia del texto a la línea, corrimiento desde el medio) de la única cota."""
    (c,) = _boceto(ok)["dimensions"]
    return abs(c["offset"]), c["text_offset"]


def test_h132_la_posicion_del_texto_de_la_cota_queda_donde_se_pide():
    ok, cota, _lados = _rectangulo()
    ok("edit_dimension", sketch="S", dimension=cota, position=[60, -15])
    assert _texto_de_cota(ok) == pytest.approx((15, 20), abs=1e-6)         # x = 60 en un lado de 80: 20 desde el medio


def test_cambiar_el_valor_y_la_posicion_a_la_vez():
    ok, cota, lados = _rectangulo()
    ok("edit_dimension", sketch="S", dimension=cota, value=100, position=[60, -15])
    assert _largos(ok, lados) == pytest.approx([100, 20, 100, 20], abs=1e-6)
    assert _texto_de_cota(ok) == pytest.approx((15, 10), abs=1e-6)         # x = 60 en un lado de 100


def test_un_desfase_negativo_no_se_da_vuelta_con_cada_edicion():
    ok, _cota, lados = _rectangulo()
    (linea,) = ok("draw_line", sketch="S", start_x=0, start_y=50, end_x=30, end_y=50)["entities"]
    r = ok("offset_sketch_curves", sketch="S", entity=linea["id"], distance=10, side_x=5, side_y=55)
    copia = r["entities"][0]["id"]
    ok("edit_dimension", sketch="S", dimension=r["dimensions"][0]["id"], value=-5)
    for i in range(3):
        ok("draw_line", sketch="S", start_x=100, start_y=10 * i, end_x=110, end_y=10 * i)
        assert _curva(ok, copia)["start"][1] == pytest.approx(45, abs=1e-6)


# ---------------------------------------------------------------- vectores e importar
def test_una_operacion_vectorial_que_borra_la_cota_no_devuelve_atras_lo_demas():
    ok, _cota, lados = _rectangulo()
    (suelta,) = ok("draw_line", sketch="S", start_x=100, start_y=30, end_x=120, end_y=30)["entities"]
    ok("add_dimension", sketch="S", type="distance", entities=[lados[0], suelta["id"]], value=60)
    antes = _curva(ok, suelta["id"])
    ok("offset_profiles", sketch="S", profiles=[0], distance=2, keep_original=False)       # borra el rectángulo y la cota
    ahora = _curva(ok, suelta["id"])
    assert (ahora["start"], ahora["end"]) == (pytest.approx(antes["start"], abs=1e-6), pytest.approx(antes["end"], abs=1e-6))


# ---------------------------------------------------------------- un boceto en conflicto no empeora
def test_en_conflicto_se_trabaja_como_antes_sin_perder_geometria():
    ok, _cota, _lados = _rectangulo()
    ok("create_parameter", name="c", expression="30 mm")
    tri = [ok("draw_line", sketch="S", start_x=a, start_y=b, end_x=d, end_y=e)["entities"][0]["id"]
           for a, b, d, e in ((0, 100, 30, 100), (30, 100, 15, 126), (15, 126, 0, 100))]
    for lado, valor in zip(tri, (30, 30, "c"), strict=True):
        ok("add_dimension", sketch="S", type="distance", entities=[lado], value=valor)
    antes = [(e["id"], e["start"], e["end"]) for e in _boceto(ok)["entities"]]
    ok("set_parameter", name="c", expression="100 mm")             # 30, 30 y 100 no cierran un triángulo
    assert _boceto(ok)["status"] == "over_constrained"
    ok("draw_line", sketch="S", start_x=0, start_y=50, end_x=10, end_y=50)
    ahora = {e["id"]: (e["start"], e["end"]) for e in _boceto(ok)["entities"]}
    assert all(ahora[i][0] == pytest.approx(a, abs=1e-6) and ahora[i][1] == pytest.approx(b, abs=1e-6) for i, a, b in antes[:4])
    assert {i for i, _a, _b in antes} <= set(ahora)


# ---------------------------------------------------------------- H10: un archivo chiquito no cuelga la app
def _dxf(entidades="", bloques="", cabecera=""):
    partes = [("HEADER", cabecera), ("BLOCKS", bloques), ("ENTITIES", entidades)]
    return "".join(f"0\nSECTION\n2\n{n}\n{c}0\nENDSEC\n" for n, c in partes) + "0\nEOF\n"


def _ent(tipo, *pares):
    return f"0\n{tipo}\n" + "".join(f"{c}\n{v}\n" for c, v in pares)


def _bloque(nombre, *entidades, banderas=0):
    return _ent("BLOCK", (2, nombre), (70, banderas), (10, 0), (20, 0)) + "".join(entidades) + _ent("ENDBLK")


def _cascada_dxf(hoja, niveles=9, veces=10):
    """B0 tiene `hoja`; cada bloque siguiente inserta `veces` al anterior: veces**niveles copias en pocos KB."""
    bloques = _bloque("B0", hoja)
    for k in range(1, niveles + 1):
        bloques += _bloque(f"B{k}", *[_ent("INSERT", (2, f"B{k - 1}"))] * veces)
    return _dxf(_ent("INSERT", (2, f"B{niveles}")), bloques)


def _cascada_svg(hoja, niveles=9, veces=10):
    cuerpo = f'<g id="a0">{hoja}</g>'
    for k in range(1, niveles + 1):
        cuerpo += f'<g id="a{k}">' + f'<use href="#a{k - 1}"/>' * veces + "</g>"
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="10mm" height="10mm" viewBox="0 0 10 10">{cuerpo}</svg>'


def _rechazo(tmp_path, nombre, contenido, parte):
    """Lo inserta por la API: tiene que fallar con un renglón que diga `parte` y sin tocar el documento."""
    ruta = tmp_path / nombre
    ruta.write_text(contenido, encoding="utf-8")
    s = api.Sesion()
    inicio = time.perf_counter()
    r = api.llamar(s, f"insert_{ruta.suffix[1:]}", {"path": str(ruta), "plane": "XY"})
    assert not r["ok"] and parte in r["mensaje"] and "\n" not in r["mensaje"], r
    assert not s.doc.operaciones
    assert time.perf_counter() - inicio < 30            # "pocos segundos" con margen para el servidor cargado


_LINEA = _ent("LINE", (10, 0), (20, 0), (11, 1), (21, 0))
_NADA = _ent("LINE_QUE_NO_EXISTE", (10, 0))


@pytest.mark.parametrize("contenido, parte", [
    (_dxf(_ent("INSERT", (2, "A")), _bloque("A", _LINEA, *[_ent("INSERT", (2, "A"))] * 10)), "se incluye a sí mismo"),
    (_dxf(_ent("INSERT", (2, "A")), _bloque("A", _ent("INSERT", (2, "B"))) + _bloque("B", _ent("INSERT", (2, "A")))),
     "se incluye a sí mismo"),
    (_cascada_dxf(_LINEA), "tramos"),
    (_cascada_dxf(_NADA), "se multiplica"),
    (_cascada_dxf(_LINEA, niveles=40, veces=1), "32 niveles"),
    (_dxf(_ent("SPLINE", (71, 4000), *[(40, k) for k in range(8001)], *[(10, k) for k in range(4000)],
               *[(20, k) for k in range(4000)])), "grado 4000"),
    (_dxf(_ent("SPLINE", (71, 3), *[(40, k) for k in range(20004)], *[(10, k) for k in range(20000)],
               *[(20, k) for k in range(20000)])), "tramos"),
    (_dxf(_ent("LWPOLYLINE", *[p for k in range(100_002) for p in ((10, k), (20, k % 2), (42, 1))])), "tramos"),
], ids=["a_si_mismo", "a_b_a", "cascada", "cascada_vacia", "40_niveles", "spline_grado", "spline_larga",
        "polilinea_de_arcos"])
def test_h10_dxf_que_se_multiplica_da_error(tmp_path, contenido, parte):
    _rechazo(tmp_path, "bomba.dxf", contenido, parte)


@pytest.mark.parametrize("contenido, parte", [
    (_cascada_svg('<path d="M0 0 L1 1"/>'), "se multiplica"),
    ('<svg xmlns="http://www.w3.org/2000/svg"><path d="' + "M0 0 " + "L1 1 " * 100_001 + '"/></svg>', "tramos"),
    (_cascada_svg(""), "se multiplica"),
    (_cascada_svg('<path d="' + "M0 0 " * 20000 + '"/>', niveles=4), "se multiplica"),
    (_cascada_svg('<g><g id="x"><use href="#x"/></g></g>'), "niveles"),
], ids=["use", "trazado_enorme", "use_vacio", "path_sin_trazos", "a_si_mismo"])
def test_h10_svg_que_se_multiplica_da_error(tmp_path, contenido, parte):
    _rechazo(tmp_path, "bomba.svg", contenido, parte)


def test_h10_lo_que_se_repite_y_no_se_lee_tambien_cuenta(tmp_path):
    vacios = _ent("HATCH", *[(5, "")] * 20_000)                  # pares vacíos: sin caracteres, igual cuestan
    _rechazo(tmp_path, "v.dxf", _cascada_dxf(vacios, niveles=3), "se multiplica")
    _rechazo(tmp_path, "x.svg", _cascada_svg(f'<rect x="{"0" * 200_000}" width="0"/>', niveles=3), "se multiplica")


def test_h10_el_dxf_tiene_tope_de_tamano(tmp_path, monkeypatch):
    from omnicad.io_archivos import dxf
    monkeypatch.setattr(dxf, "TOPE_DXF", 100)
    _rechazo(tmp_path, "grande.dxf", _dxf(_LINEA * 20), "límite")


def test_h10_miles_de_piezas_repetidas_entran(tmp_path):
    from omnicad.io_archivos.dxf import leer_dxf
    from omnicad.io_archivos.svg import leer_svg
    (tmp_path / "a.dxf").write_text(_cascada_dxf(_LINEA, niveles=4, veces=10), encoding="utf-8")
    (tmp_path / "a.svg").write_text(_cascada_svg('<line x2="1"/>', niveles=4, veces=10), encoding="utf-8")
    assert len(leer_dxf(tmp_path / "a.dxf")) == 10_000
    assert len(leer_svg(tmp_path / "a.svg")) == 11_111         # a0…a4 también se dibujan donde están


def test_h10_textos_y_atributos_tramposos_no_cuelgan(tmp_path):
    from omnicad.io_archivos.dxf import leer_dxf_texto
    from omnicad.io_archivos.svg import leer_svg
    inicio = time.perf_counter()
    assert leer_dxf_texto(_dxf(_ent("MTEXT", (10, 0), (20, 0), (40, 2), (1, "\\S" * 100_000))))
    assert leer_dxf_texto(_dxf(_ent("MTEXT", (10, 0), (20, 0), (40, 2), (1, "\\H" * 100_000))))
    (elipse,) = leer_dxf_texto(_dxf(_ent("ELLIPSE", (11, 5), (21, 0), (40, 0.5), (41, 0), (42, 1e12))))
    assert elipse[0] == "arco_elipse" and 0 <= elipse[5] < 2 * math.pi and 0 < elipse[6] - elipse[5] <= 2 * math.pi
    for atributo in ("a(" * 100_000, "a" * 200_000):
        (tmp_path / "t.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg"><line x2="1" transform="{atributo}"/>'
                                        "</svg>", encoding="utf-8")
        assert len(leer_svg(tmp_path / "t.svg")) == 1
    assert time.perf_counter() - inicio < 10


# ---------------------------------------------------------------- H11: el DXF entra entero o dice qué quedó afuera
def _leer(tmp_path, contenido):
    from omnicad.io_archivos.dxf import leer_dxf
    ruta = tmp_path / "d.dxf"
    ruta.write_text(contenido, encoding="utf-8")
    return leer_dxf(ruta)


def _insertar_dxf(tmp_path, contenido):
    """Por la API: (respuesta, sesión)."""
    ruta = tmp_path / "d.dxf"
    ruta.write_text(contenido, encoding="utf-8")
    s = api.Sesion()
    return api.llamar(s, "insert_dxf", {"path": str(ruta), "plane": "XY"}), s


_CIRCULO = _ent("CIRCLE", (10, 0), (20, 0), (40, 1))


def test_h11_un_bloque_en_filas_y_columnas_entra_completo(tmp_path):
    bloque = _bloque("A", _CIRCULO)
    matriz = (2, "A"), (10, 100), (20, 0), (70, 4), (71, 3), (44, 10), (45, 20)
    centros = [p[1] for p in _leer(tmp_path, _dxf(_ent("INSERT", *matriz), bloque))]
    assert sorted(centros) == sorted((100 + 10.0 * i, 20.0 * j) for i in range(4) for j in range(3))
    # la separación gira con el bloque (90°) y no se escala (2x)
    girado = _leer(tmp_path, _dxf(_ent("INSERT", (2, "A"), (41, 2), (42, 2), (50, 90), (70, 2), (71, 1), (44, 10)),
                                  bloque))
    assert [p[2] for p in girado] == [2, 2]
    assert girado[1][1] == pytest.approx((0, 10), abs=1e-6)


def test_h11_demasiadas_filas_y_columnas_da_error(tmp_path):
    matriz = (2, "A"), (70, 1_000_000), (71, 1_000_000), (44, 1), (45, 1)
    _rechazo(tmp_path, "m.dxf", _dxf(_ent("INSERT", *matriz), _bloque("A", _LINEA)), "tramos")


def test_h11_el_texto_girado_entra_girado(tmp_path):
    texto = _ent("TEXT", (10, 1), (20, 2), (40, 3), (1, "Hola"), (50, 90))
    (t,) = _leer(tmp_path, _dxf(texto))
    assert t == ("texto", (1.0, 2.0), 3.0, "Hola", 90.0)
    assert len(_leer(tmp_path, _dxf(texto.replace("50\n90\n", "")))[0]) == 4          # derecho: como siempre
    mtexto = _ent("MTEXT", (10, 0), (20, 0), (40, 2), (1, "M"), (11, 0), (21, 1))
    assert _leer(tmp_path, _dxf(mtexto))[0][4] == pytest.approx(90)
    # dentro de un bloque girado 90° y con escala desigual: el giro se suma y el alto sigue a la escala vertical
    (t,) = _leer(tmp_path, _dxf(_ent("INSERT", (2, "A"), (41, 2), (42, 5), (50, 90)),
                                _bloque("A", _ent("TEXT", (10, 0), (20, 0), (40, 2), (1, "x")))))
    assert t[2] == pytest.approx(10) and t[4] == pytest.approx(90)
    for escala in (41, 42):                                   # espejado en horizontal o en vertical: no al revés
        (t,) = _leer(tmp_path, _dxf(_ent("INSERT", (2, "A"), (escala, -1)),
                                    _bloque("A", _ent("TEXT", (10, 0), (20, 0), (40, 2), (1, "x")))))
        assert len(t) == 4, t


def test_h11_el_boceto_recibe_el_giro_del_texto(tmp_path):
    r, s = _insertar_dxf(tmp_path, _dxf(_ent("TEXT", (10, 1), (20, 2), (40, 3), (1, "Hola"), (50, 90))))
    assert r["ok"], r
    (t,) = [c for c in s.doc.operaciones[0].boceto.curvas.values() if c.tipo == "texto"]
    assert t.angulo == pytest.approx(90)


@pytest.mark.parametrize("codigo, mm", [(1, 25.4), (4, 1), (11, 1e-7), (12, 1e-6), (13, 0.001), (15, 1e4),
                                        (21, 304.8006096012192)])
def test_h11_las_unidades_del_archivo(tmp_path, codigo, mm):
    (linea,) = _leer(tmp_path, _dxf(_LINEA, cabecera=f"9\n$INSUNITS\n70\n{codigo}\n"))
    assert linea[2][0] == pytest.approx(mm, rel=1e-12)


def test_h11_lo_que_no_entra_se_avisa_en_un_renglon(tmp_path):
    bloques = _bloque("H", _ent("HATCH", (10, 0))) + _bloque("X", banderas=4)
    entidades = (_LINEA + _ent("HATCH", (10, 0)) + _ent("POINT", (10, 0), (20, 0)) * 3
                 + _ent("INSERT", (2, "H"), (70, 4), (71, 3)) + _ent("INSERT", (2, "X"))
                 + _ent("INSERT", (2, "NO_ESTA")) + _ent("CIRCLE", (10, 0), (20, 0), (40, 1), (67, 1))
                 + _ent("VIEWPORT", (67, 1)) + _ent("SEQEND"))
    r, _s = _insertar_dxf(tmp_path, _dxf(entidades, bloques))
    assert r["ok"], r
    assert r["avisos"] == ["No se pudo traer del DXF: 13 sombreados, 3 puntos, 1 referencia externa, "
                           "1 bloque que no está en el archivo, 1 en el espacio papel."]


def test_h11_el_aviso_junta_nombres_iguales_y_es_corto(tmp_path):
    tipos = ["LEADER", "MULTILEADER", "HATCH", "IMAGE", "POINT", "REGION", "MLINE", "RAY", "RARO"]
    r, _s = _insertar_dxf(tmp_path, _dxf(_LINEA + "".join(_ent(t, (10, 0)) for t in tipos)))
    (aviso,) = r["avisos"]
    assert aviso.count("directrices") == 1 and "2 directrices" in aviso and "otras cosas de 3 clases" in aviso
    assert len(aviso) < 200 and "\n" not in aviso


def test_h11_los_puntos_de_las_cotas_no_son_ruido(tmp_path):
    bloque = _bloque("*D1", _LINEA, _ent("POINT", (8, "Defpoints"), (10, 0)))
    r, _s = _insertar_dxf(tmp_path, _dxf(_ent("DIMENSION", (2, "*D1")), bloque))
    assert r["ok"] and r["avisos"] == [], r


def test_h11_una_referencia_externa_con_sus_piezas_adentro_entra(tmp_path):
    r, _s = _insertar_dxf(tmp_path, _dxf(_ent("INSERT", (2, "X")), _bloque("X", _LINEA, banderas=4)))
    assert r["ok"] and r["result"]["entities_added"] == 1 and r["avisos"] == [], r
    (linea,) = _leer(tmp_path, _dxf(_ent("INSERT", (2, "X")), _bloque("X", _LINEA, banderas="inf")))
    assert linea[0] == "linea"                                    # bandera ilegible: se toma como 0, sin reventar


def test_h11_un_dxf_entero_no_avisa(tmp_path):
    r, _s = _insertar_dxf(tmp_path, _dxf(_LINEA + _CIRCULO))
    assert r["ok"] and r["avisos"] == []


def test_h11_si_no_queda_nada_el_error_dice_por_que(tmp_path):
    r, s = _insertar_dxf(tmp_path, _dxf(_ent("HATCH", (10, 0)), cabecera="9\n$INSUNITS\n70\n99\n"))
    assert not r["ok"] and "1 sombreado" in r["mensaje"] and "código 99" in r["mensaje"], r
    assert not s.doc.operaciones
    from omnicad.io_archivos.abrir_externo import ErrorAbrir, documento_desde_archivo
    with pytest.raises(ErrorAbrir, match="1 sombreado"):
        documento_desde_archivo(tmp_path / "d.dxf")


def test_h11_abrir_un_dxf_como_documento_tambien_avisa(tmp_path):
    from omnicad.io_archivos.abrir_externo import documento_desde_archivo
    (tmp_path / "d.dxf").write_text(_dxf(_LINEA + _ent("HATCH", (10, 0))), encoding="utf-8")
    _doc, avisos = documento_desde_archivo(tmp_path / "d.dxf")
    assert any("1 sombreado" in a for a in avisos), avisos


# ---------------------------------------------------------------- H12: el rect redondeado entra con sus arcos
def _svg_rect(atributos, tmp_path):
    ruta = tmp_path / "r.svg"
    ruta.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">'
                    f'<rect x="10" y="10" width="40" height="20" {atributos}/></svg>', encoding="utf-8")
    s = api.Sesion()
    r = api.llamar(s, "insert_svg", {"path": str(ruta), "plane": "XY"})
    assert r["ok"], r
    boceto = api.llamar(s, "get_sketch", {"sketch": r["result"]["sketch"]["id"]})["result"]
    return r["result"], boceto["entities"]


def _de(curvas, tipo):
    return [c for c in curvas if c["type"] == tipo]


@pytest.mark.parametrize("atributos, radio", [('rx="5"', 5), ('ry="5"', 5), ('rx="5" ry="5"', 5), ('rx="10%"', 10)])
def test_h12_rect_redondeado_da_cuatro_lineas_y_cuatro_arcos(tmp_path, atributos, radio):
    r, curvas = _svg_rect(atributos, tmp_path)
    if atributos == 'rx="10%"':                       # ry copia el valor ya resuelto del ancho (10), tope 10
        assert (len(_de(curvas, "line")), len(_de(curvas, "arc"))) == (2, 4)
    else:
        assert (len(_de(curvas, "line")), len(_de(curvas, "arc"))) == (4, 4)
    assert [a["radius"] for a in _de(curvas, "arc")] == pytest.approx([radio] * 4, abs=1e-6)
    assert r["profiles"] == 1                          # contorno cerrado
    assert r["source_size_mm"] == pytest.approx([40, 20], abs=1e-4)


def test_h12_radios_distintos_dan_arcos_de_elipse(tmp_path):
    r, curvas = _svg_rect('rx="8" ry="4"', tmp_path)
    assert (len(_de(curvas, "line")), len(_de(curvas, "elliptical_arc"))) == (4, 4)
    assert r["profiles"] == 1 and r["source_size_mm"] == pytest.approx([40, 20], abs=1e-4)


@pytest.mark.parametrize("atributos, lineas", [('rx="999"', 0),                # 20 × 10: la elipse entera
                                               ('rx="999" ry="3"', 2), ('rx="3" ry="999"', 2),
                                               ('rx="15"', 2)])                  # 15 × 10
def test_h12_un_radio_mayor_que_medio_lado_se_recorta(tmp_path, atributos, lineas):
    r, curvas = _svg_rect(atributos, tmp_path)
    assert (len(_de(curvas, "line")), len(_de(curvas, "elliptical_arc"))) == (lineas, 4)
    assert r["profiles"] == 1 and r["source_size_mm"] == pytest.approx([40, 20], abs=1e-4)


@pytest.mark.parametrize("atributos", ['', 'rx="0"', 'rx="0" ry="5"', 'rx="-5"', 'rx="auto"'])
def test_h12_sin_radio_sigue_con_esquinas_vivas(tmp_path, atributos):
    _r, curvas = _svg_rect(atributos, tmp_path)
    assert len(_de(curvas, "line")) == len(curvas) == 4


# ---------------------------------------------------------------- H44: el spec no ignora claves y cita el origen
def _spec(entidades, **mas):
    return api.llamar(api.Sesion(), "sketch_from_spec", {"entities": entidades, **mas})


@pytest.mark.parametrize("entidad, clave", [
    ({"type": "rectangle", "width": 10, "height": 5, "angle": 30}, "angle"),
    ({"type": "rectangle", "corner1": [0, 0], "corner2": [5, 5], "width": 10}, "width"),
    ({"type": "rectangle", "width": 10, "height": 5, "center": [0, 0], "origin": [1, 1]}, "origin"),
    ({"type": "circle", "center": [0, 0], "radius": 2, "diameter": 4}, "diameter"),
    ({"type": "arc", "start": [0, 0], "mid": [1, 1], "end": [2, 0], "sweep": 90}, "sweep"),
    ({"type": "polygon", "kind": "edge", "sides": 6, "start": [0, 0], "end": [5, 0], "rotation": 30}, "rotation"),
    ({"type": "slot", "kind": "center_to_center", "points": [[0, 0], [10, 0]], "width": 2, "radius": 1}, "radius"),
])
def test_h44_el_spec_rechaza_una_clave_que_no_usa(entidad, clave):
    r = _spec([entidad])
    assert r["ok"] is False and r["error_kind"] == "INVALID_SPEC"
    assert f"la clave '{clave}' no se usa acá. Se espera:" in r["mensaje"]


def test_h44_tambien_en_restricciones_y_cotas():
    linea = {"type": "line", "id": "l", "start": [1, 1], "end": [9, 2]}
    r = _spec([linea], constraints=[{"type": "horizontal", "entities": ["l"], "value": 3}])
    assert r["ok"] is False and "Restricción 0: la clave 'value'" in r["mensaje"]
    r = _spec([linea], dimensions=[{"type": "distance", "entities": ["l"], "valor": 3}])
    assert r["ok"] is False and "Cota 0: la clave 'valor'" in r["mensaje"] and "value" in " ".join(r["pistas"])


def test_h44_el_spec_cita_el_origen_y_los_ejes():
    s = api.Sesion()
    r = api.llamar(s, "sketch_from_spec", {
        "entities": [{"type": "circle", "id": "c", "center": [5, 5], "radius": 2},
                     {"type": "point", "id": "p", "at": [3, 4]}],
        "constraints": [{"type": "coincident", "entities": ["c.center", 0]},
                        {"type": "coincident", "entities": ["p", -1]}]})
    assert r["ok"] is True, r
    g = api.llamar(s, "get_sketch")["result"]
    centro = next(e for e in g["entities"] if e["id"] == r["result"]["handles"]["c"])["center"]
    assert centro == pytest.approx([0, 0], abs=1e-6)
    assert r["result"]["entities"] == 1                      # el eje citado no cuenta como entidad dibujada
    assert _spec([{"type": "circle", "center": [1, 1], "radius": 2, "diameter": None}])["ok"]


# ---------------------------------------------------------------- H45: vale un punto redondeado como los que da la API
def _curva_inclinada(entidad):
    s = api.Sesion()
    r = api.llamar(s, "sketch_from_spec", {"entities": [dict(entidad, id="c")]})
    cid = r["result"]["handles"]["c"]
    g = api.llamar(s, "get_sketch")["result"]
    return s, cid, next(e for e in g["entities"] if e["id"] == cid)


@pytest.mark.parametrize("herramienta, mas", [("trim_sketch_curve", {}), ("trim_sketch_curve", {"mode": "break"}),
                                              ("split_sketch_curve", {})])
def test_h45_recortar_y_partir_aceptan_un_punto_redondeado(herramienta, mas):
    for tipo in ("linea", "arco"):
        if tipo == "linea":
            s, cid, e = _curva_inclinada({"type": "line", "start": [0, 0], "end": [97.0001234, 71.3333333]})
            p = [round(e["start"][i] + (e["end"][i] - e["start"][i]) / 3, 4) for i in (0, 1)]
            corte = [{"type": "line", "start": [10, -5], "end": [10, 90]}, {"type": "line", "start": [60, -5], "end": [60, 90]}]
        else:
            s, cid, e = _curva_inclinada({"type": "arc", "center": [0.00004, 0.00004], "start": [70.00006, 0.00004],
                                          "sweep": 170})
            a = math.radians(77.7)
            p = [round(e["center"][0] + e["radius"] * math.cos(a), 4), round(e["center"][1] + e["radius"] * math.sin(a), 4)]
            corte = [{"type": "line", "start": [50, -5], "end": [50, 90]}, {"type": "line", "start": [-30, -5], "end": [-30, 90]}]
        for linea in corte:
            assert api.llamar(s, "draw_line", dict(zip(("start_x", "start_y", "end_x", "end_y"),
                                                       linea["start"] + linea["end"], strict=True)))["ok"]
        punto = {"x": p[0], "y": p[1]} if herramienta == "trim_sketch_curve" else {"point": p}
        clave = "entity" if herramienta == "trim_sketch_curve" else "curve"
        lejos = {"x": p[0], "y": p[1] + 0.01} if herramienta == "trim_sketch_curve" else {"point": [p[0], p[1] + 0.01]}
        r = api.llamar(s, herramienta, {clave: cid, **lejos, **mas})
        assert r["ok"] is False and "no está sobre la curva" in r["mensaje"], (tipo, r)
        r = api.llamar(s, herramienta, {clave: cid, **punto, **mas})
        assert r["ok"] is True, (tipo, p, r)


def test_h45_el_arco_tangente_arranca_en_el_extremo_redondeado():
    s, cid, e = _curva_inclinada({"type": "line", "start": [0, 0], "end": [10.000049, 7.333349]})
    r = api.llamar(s, "draw_arc", {"tangent_to": cid, "start_x": e["end"][0], "start_y": e["end"][1], "end_x": 20, "end_y": 0})
    assert r["ok"] is True, r


# ---------------------------------------------------------------- H46: importar no pasa del kilómetro
@pytest.mark.parametrize("entidad, mas", [
    (_ent("LINE", (10, 900000), (20, 0), (11, 900000), (21, 10)), {"scale": 10}),        # lejos del origen, escalado
    (_ent("LINE", (10, 900000), (20, 0), (11, 900000), (21, 10)), {"x": 200000}),        # movido
    (_ent("LINE", (10, 0), (20, 0), (11, 10), (21, 10)), {"width": 2000000}),           # ajustado a un ancho enorme
    (_ent("ARC", (10, 0), (20, 500000), (40, 500000), (50, 269), (51, 271)), {"scale": 3}),     # el centro, lejos
    (_ent("CIRCLE", (10, 0), (20, 0), (40, 10)), {"scale": 200000}),
])
def test_h46_importar_no_pasa_de_un_kilometro(tmp_path, entidad, mas):
    ruta = tmp_path / "l.dxf"
    ruta.write_text(_dxf(entidad), encoding="utf-8")
    s = api.Sesion()
    r = api.llamar(s, "insert_dxf", {"path": str(ruta), "plane": "XY", **mas})
    assert r["ok"] is False and "1.000.000 mm del origen (1 km)" in r["mensaje"], r
    assert not s.doc.operaciones


def test_h46_dentro_del_tope_sigue_entrando(tmp_path):
    ruta = tmp_path / "l.dxf"
    ruta.write_text(_dxf(_ent("LINE", (10, 900000), (20, 0), (11, 900000), (21, 10))), encoding="utf-8")
    s = api.Sesion()
    assert api.llamar(s, "insert_dxf", {"path": str(ruta), "plane": "XY"})["ok"]
    assert api.llamar(s, "insert_dxf", {"path": str(ruta), "plane": "XY", "scale": 0.5, "x": 100000})["ok"]


# ---------------------------------------------------------------- H47: el SVG compactado se lee como el escrito largo
@pytest.mark.parametrize("compacto, largo", [
    ("M10 10a2 2 0 012 2", "M 10 10 a 2 2 0 0 1 2 2"),                        # banderas pegadas entre sí y a x
    ("M10 10a5 5 0 10-4-4", "M 10 10 a 5 5 0 1 0 -4 -4"),
    ("M10 10a.5.5 0 01.5.5", "M 10 10 a 0.5 0.5 0 0 1 0.5 0.5"),
    ("M10 10a5 5 0 0010 0 5 5 0 0110 0", "M 10 10 a 5 5 0 0 0 10 0 a 5 5 0 0 1 10 0"),   # comando repetido
    ("M10 10A5,5,0,1,1,20,10", "M 10 10 A 5 5 0 1 1 20 10"),
    ("M10 10A5 5 0 1.0 1.0 20 10", "M 10 10 A 5 5 0 1 1 20 10"),             # indicadores escritos con decimales
    ("m.5.5 1-2 .5-.5h.5v-.5z", "m 0.5 0.5 l 1 -2 l 0.5 -0.5 h 0.5 v -0.5 z"),
    ("M1 1c1-1 2.5-.5 3 0s1 1 2 0q1 1 2 0t2 0", "M 1 1 c 1 -1 2.5 -0.5 3 0 s 1 1 2 0 q 1 1 2 0 t 2 0"),
])
def test_h47_trazado_compactado(compacto, largo):
    from omnicad.io_archivos.svg import _path
    assert _path(compacto) == _path(largo)


def test_h47_abre_por_la_api_y_un_indicador_invalido_se_rechaza(tmp_path):
    ruta = tmp_path / "c.svg"
    for d, ok in (("M10 10a2 2 0 012 2", True), ("M10 10a2 2 0 212 2", False), ("M10 10a2 2 0 01", False)):
        ruta.write_text(f'<svg xmlns="http://www.w3.org/2000/svg"><path d="{d}"/></svg>', encoding="utf-8")
        assert api.llamar(api.Sesion(), "insert_svg", {"path": str(ruta), "plane": "XY"})["ok"] is ok, d


# ---------------------------------------------------------------- H48: lo que el SVG no trae se avisa
_SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">{}</svg>'
_TEXTO = '<text x="1" y="1">ho<tspan>la</tspan></text>'


def _insertar_svg(tmp_path, cuerpo, **mas):
    ruta = tmp_path / "t.svg"
    ruta.write_text(_SVG.format(cuerpo), encoding="utf-8")
    return api.llamar(api.Sesion(), "insert_svg", {"path": str(ruta), "plane": "XY", **mas})


def test_h48_el_svg_avisa_los_textos_que_no_trae(tmp_path):
    r = _insertar_svg(tmp_path, '<line x2="5" y2="5"/>' + _TEXTO * 2 + '<g display="none">' + _TEXTO + '</g>')
    assert r["ok"] and any("2 textos" in a for a in r["avisos"]), r
    r = _insertar_svg(tmp_path, '<g id="a"><line x2="5" y2="5"/></g><g id="b">' + _TEXTO + '</g>', layers=["a"])
    assert r["ok"] and not r.get("avisos"), r                        # el texto era de una capa que no se pidió
    r = _insertar_svg(tmp_path, _TEXTO)
    assert r["ok"] is False and "1 texto " in r["mensaje"], r


def test_h48_el_svg_avisa_los_estilos_por_clase(tmp_path):
    r = _insertar_svg(tmp_path, '<style>.a{display:none}</style><line class="a" x2="5" y2="5"/>')
    assert r["ok"] and any("clase (CSS)" in a for a in r["avisos"]), r
    r = _insertar_svg(tmp_path, '<line x2="5" y2="5"/>')
    assert r["ok"] and not r.get("avisos"), r


# ---------------------------------------------------------------- H49: los arcos de polilínea entran como arcos
def _lw(vertices, cerrada=True, tipo="LWPOLYLINE"):
    pares = [(70, int(cerrada))]
    for x, y, bulge in vertices:
        pares += [(10, x), (20, y), (42, bulge)]
    return _ent(tipo, *pares)


def _boceto_de(tmp_path, entidades, **mas):
    ruta = tmp_path / "p.dxf"
    ruta.write_text(_dxf(entidades), encoding="utf-8")
    s = api.Sesion()
    r = api.llamar(s, "insert_dxf", {"path": str(ruta), "plane": "XY", **mas})
    assert r["ok"], r
    g = api.llamar(s, "get_sketch")["result"]
    return r["result"], [e for e in g["entities"] if e["type"] != "point"]


def test_h49_dos_arcos_hacen_un_circulo_de_radio_50(tmp_path):
    r, curvas = _boceto_de(tmp_path, _lw([(0, 0, 1), (100, 0, 1)]))
    assert [c["type"] for c in curvas] == ["arc", "arc"] and r["profiles"] == 1
    assert all(c["radius"] == pytest.approx(50) and c["center"] == pytest.approx([50, 0]) for c in curvas)


@pytest.mark.parametrize("mas", [{}, {"scale": 3, "angle": 33.3, "x": 7.1}, {"flip_h": True}, {"flip_v": True}])
def test_h49_rectas_y_arcos_cierran_el_perfil(tmp_path, mas):
    # pista: dos rectas y dos medias vueltas; con bulge negativo, la punta muerde hacia adentro
    for bulge in (1, -0.4):
        r, curvas = _boceto_de(tmp_path, _lw([(0, 0, 0), (40, 0, bulge), (40, 20, 0), (0, 20, bulge)]), **mas)
        assert sorted(c["type"] for c in curvas) == ["arc", "arc", "line", "line"] and r["profiles"] == 1, (bulge, mas)


def test_h49_el_arco_queda_del_lado_de_su_bulge():
    from omnicad.io_archivos.dxf import leer_dxf_texto
    for bulge, signo in ((0.5, -1), (-0.5, 1), (2.0, -1)):
        (arco,) = leer_dxf_texto(_dxf(_lw([(0, 0, bulge), (10, 0, 0)], cerrada=False)))
        medio = (arco[3] + arco[4]) / 2
        assert arco[1][1] + arco[2] * math.sin(medio) == pytest.approx(signo * abs(bulge) * 5)   # la flecha


def test_h49_un_arco_casi_recto_o_gigante_no_pasa_a_arco():
    from omnicad.io_archivos.dxf import leer_dxf_texto
    (recta,) = leer_dxf_texto(_dxf(_lw([(0, 0, 1e-9), (10, 0, 0)], cerrada=False)))
    assert recta[0] == "polilinea" and recta[1][0] == (0, 0) and recta[1][-1] == (10, 0)
    (grande,) = leer_dxf_texto(_dxf(_lw([(0, 0, 1e-6), (100, 0, 0)], cerrada=False)))       # radio de 25.000 km
    assert grande[0] == "polilinea"


@pytest.mark.parametrize("sx, sy, tipos", [(-1, 1, ["arc", "arc", "line", "line"]), (2, 2, ["arc", "arc", "line", "line"]),
                                           (2, 1, ["line"])])       # escala desigual: el arco sigue entrando en tramitos
def test_h49_en_un_bloque_escalado_o_espejado_el_perfil_cierra(tmp_path, sx, sy, tipos):
    bloque = _bloque("P", _lw([(0, 0, 0), (40, 0, 1), (40, 20, 0), (0, 20, 1)]))
    ruta = tmp_path / "b.dxf"
    ruta.write_text(_dxf(_ent("INSERT", (2, "P"), (10, 100), (20, 50), (41, sx), (42, sy), (50, 30)), bloque), encoding="utf-8")
    s = api.Sesion()
    r = api.llamar(s, "insert_dxf", {"path": str(ruta), "plane": "XY"})
    assert r["ok"] and r["result"]["profiles"] == 1, r
    curvas = [e["type"] for e in api.llamar(s, "get_sketch")["result"]["entities"] if e["type"] != "point"]
    assert sorted(set(curvas)) == sorted(set(tipos))


# ---------------------------------------------------------------- H50: la elipse sale como ELLIPSE y vuelve como elipse
def _curva_de(s, sketch=None):
    op = next(o for o in s.doc.operaciones if sketch is None or o.nombre == sketch)
    b = op.boceto
    return b, [p for p in b.geometria(incluir_construccion=False)]


def _muestras_2d(prims):
    from omnicad.restricciones.boceto import puntos_primitiva
    return [q for p in prims for q in puntos_primitiva(p, 64)]


def _ida_y_vuelta(tmp_path, s):
    """Exporta el último boceto a DXF, lo inserta en un documento nuevo y devuelve (texto del DXF, ida, vuelta)."""
    ruta = tmp_path / "e.dxf"
    assert api.llamar(s, "export_sketch", {"path": str(ruta), "overwrite": True})["ok"]
    otro = api.Sesion()
    r = api.llamar(otro, "insert_dxf", {"path": str(ruta), "plane": "XY"})
    assert r["ok"], r
    return ruta.read_text(encoding="cp1252"), _curva_de(s)[1], _curva_de(otro)[1]


def _mismos_puntos(a, b):
    """Cada punto muestreado de un dibujo cae sobre el otro."""
    from omnicad.restricciones.boceto import mas_cercano
    for q in _muestras_2d(a):
        assert min(mas_cercano(p, q)[1] for p in b) < 1e-4, q
    for q in _muestras_2d(b):
        assert min(mas_cercano(p, q)[1] for p in a) < 1e-4, q


@pytest.mark.parametrize("mayor, menor, angulo", [(50, 20, 0), (50, 20, 33), (20, 50, 10)])       # la última, invertida
def test_h50_la_elipse_va_y_vuelve(tmp_path, mayor, menor, angulo):
    s = api.Sesion()
    assert api.llamar(s, "sketch_from_spec", {"entities": [
        {"type": "ellipse", "center": [7, 3], "major_radius": mayor, "minor_radius": menor, "angle": angulo}]})["ok"]
    texto, ida, vuelta = _ida_y_vuelta(tmp_path, s)
    assert texto.count("\nELLIPSE\n") == 1 and "LWPOLYLINE" not in texto
    assert [p[0] for p in vuelta] == ["elipse"]
    _mismos_puntos(ida, vuelta)


@pytest.mark.parametrize("mayor, menor, corte", [(40, 25, [30, -40, 30, 40]), (40, 25, [-50, 5, 50, 5]),
                                                  (25, 40, [15, -60, 15, 60])])          # el último, invertida
def test_h50_el_arco_de_elipse_va_y_vuelve(tmp_path, mayor, menor, corte):
    s = api.Sesion()
    r = api.llamar(s, "sketch_from_spec", {"entities": [
        {"type": "ellipse", "id": "e", "major_radius": mayor, "minor_radius": menor, "angle": 15},
        {"type": "line", "start": corte[:2], "end": corte[2:]}]})
    eid = r["result"]["handles"]["e"]
    assert api.llamar(s, "trim_sketch_curve", {"entity": eid, "x": -mayor * math.cos(math.radians(15)),
                                               "y": -mayor * math.sin(math.radians(15))})["ok"]
    texto, ida, vuelta = _ida_y_vuelta(tmp_path, s)
    assert texto.count("\nELLIPSE\n") == 1 and "arco_elipse" in [p[0] for p in vuelta]
    _mismos_puntos(ida, vuelta)


@pytest.mark.parametrize("nz", [1, -1])
def test_h50_la_elipse_dxf_en_un_bloque_o_con_extrusion_negativa(nz):
    from omnicad.io_archivos.dxf import _puntos_elipse, leer_dxf_texto
    from omnicad.restricciones.boceto import mas_cercano
    arco = _ent("ELLIPSE", (10, 4), (20, 2), (11, 10), (21, 5), (40, 0.4), (41, 0.5), (42, 2.5), (230, nz))
    bloque = _bloque("E", arco)
    for sx, sy in ((1, 1), (2, 1), (-1, 1)):
        (p,) = leer_dxf_texto(_dxf(_ent("INSERT", (2, "E"), (10, 100), (20, 0), (41, sx), (42, sy)), bloque))
        assert p[0] == "arco_elipse"
        esperado = [(100 + sx * x, sy * y) for x, y in _puntos_elipse((4, 2), (10, 5), 0.4, 0.5, 2.5, nz)]
        for q in esperado:
            assert mas_cercano((p[0], None, *p[1:]), q)[1] < 1e-4, (sx, sy, q)


def test_h50_la_vista_previa_dibuja_la_elipse():
    from omnicad.asistente.adjuntos import _muestras
    assert len(_muestras(("elipse", (0.0, 0.0), 5.0, 2.0, 0.0))) > 8
    assert len(_muestras(("arco_elipse", (0.0, 0.0), 5.0, 2.0, 0.0, 0.0, 1.0))) > 2


# ---------------------------------------------------------------- paso I3
# ---------------------------------------------------------------- paso I3
def _sesion(boceto=True):
    """(ok, falla, sesión): `falla` devuelve el error y exige que la llamada no salga bien."""
    s = api.Sesion()
    s.avisos_de_la_ultima = []

    def ok(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], r
        s.avisos_de_la_ultima = r.get("avisos", [])
        return r["result"]

    def falla(nombre, esperado="INVALID_ARGUMENTS", /, **a):
        r = api.llamar(s, nombre, a)
        assert not r["ok"] and r["error_kind"] == esperado, r
        return r["mensaje"]
    if boceto:
        ok("create_sketch", name="S", plane="XY")
    return ok, falla, s


def _linea(ok, x1, y1, x2, y2, **a):
    return ok("draw_line", sketch="S", start_x=x1, start_y=y1, end_x=x2, end_y=y2, **a)["entities"][0]["id"]


@pytest.mark.parametrize("valor", [True, False, [10], {"mm": 10}])
def test_h77_una_cota_no_acepta_lo_que_no_es_numero_ni_expresion(valor):
    _ok, falla, s = _sesion(boceto=False)
    falla("sketch_from_spec", entities=[{"type": "line", "start": [0, 0], "end": [10, 0]}],
          dimensions=[{"type": "distance", "entities": ["e0"], "value": valor}])
    assert not s.doc.operaciones


@pytest.mark.parametrize("herramienta, args", [
    ("offset_sketch_curves", {"distance": 2, "profile": 0}),
    ("intersect_curves", {"references": ["XZ", "YZ"]}),
    ("include_3d_geometry", {"vertices": [[95, -5, 0]]}),
    ("include_3d_geometry", {"edges": "|Z"}),
])
def test_h104_un_boceto_suprimido_dice_que_no_esta_disponible(herramienta, args):
    ok, falla, _s = _sesion()
    ok("draw_rectangle", sketch="S", x1=10, y1=10, x2=40, y2=30)
    ok("create_box", length=10, width=10, height=10, x=100)
    ok("suppress_feature", feature="S")
    falla(herramienta, "SKETCH_NOT_FOUND", sketch="S", **args)


def test_h105_borrar_informa_tambien_los_puntos():
    ok, _falla, _s = _sesion()
    r = ok("draw_line", sketch="S", start_x=1, start_y=1, end_x=10, end_y=1)
    borrado = ok("delete_sketch_entities", sketch="S", entities=[r["entities"][0]["id"]])
    assert borrado["points_deleted"] == sorted(r["points"])


def test_h105_coincidir_con_el_origen_dice_que_quito_el_fijo():
    ok, _falla, _s = _sesion()
    r = ok("draw_line", sketch="S", start_x=0, start_y=0, end_x=10, end_y=0)
    (fijo,) = [c["id"] for c in r["constraints"] if c["type"] == "fix"]
    puesta = ok("add_constraint", sketch="S", type="coincident", entities=[r["points"][0], 0])
    assert puesta["constraints_deleted"] == [fijo]


@pytest.mark.parametrize("herramienta, args, nombra", [
    ("offset_sketch_curves", {"entity": "L", "distance": 2, "distance2": 3}, "direction=two"),
    ("offset_sketch_curves", {"distance": 2, "profile": 0, "chain": False}, "chain"),
    ("offset_sketch_curves", {"distance": 2, "profile": 0, "ellipse_result": "ellipse"}, "ellipse_result"),
    ("draw_circle", {"kind": "two_points", "points": [[0, 0], [10, 0]], "center_x": 5}, "center_x"),
    ("create_polygon", {"kind": "edge", "edge_points": [[0, 0], [10, 0], [5, 5]], "radius": 8}, "radius"),
    ("create_polygon", {"kind": "edge", "edge_points": [[0, 0], [10, 0], [5, 5]], "rotation": 30}, "rotation"),
    ("create_polygon", {"radius": 8, "edge_points": [[0, 0], [10, 0], [5, 5]]}, "kind=edge"),
    ("draw_rectangle", {"center_x": 0, "origin_x": 5, "width": 4, "height": 4}, "origin_x"),
    ("draw_spline", {"points": [[0, 0], [5, 5], [10, 0]], "tangent_end": "start"}, "tangent_to"),
    ("edit_sketch_spline", {"entity": "P", "action": "close", "angle": 30}, "angle"),
    ("edit_sketch_spline", {"entity": "P", "action": "insert_point", "x": 5, "y": 5, "degree": 3}, "degree"),
    ("sketch_circular_pattern", {"entities": ["L"], "count": 3, "center_point": 1, "center_x": 5}, "center_x"),
    ("sketch_rectangular_pattern", {"entities": ["P"], "count1": 2, "distance1": 30, "direction1_line": "L",
                                    "angle": 45}, "angle"),
    ("manage_lost_projections", {"action": "delete", "edges": "|X"}, "relink"),
    ("create_sketch", {"plane": "XZ", "face_point": [0, 0, 0]}, "face_point"),
    ("add_text", {"text": "a", "path_offset": 2}, "path_entity"),
    ("add_text", {"text": "a", "frame_height": 8}, "frame"),
])
def test_h106_un_argumento_que_no_se_usa_se_rechaza(herramienta, args, nombra):
    ok, falla, _s = _sesion()
    linea = _linea(ok, 1, 1, 20, 1)
    spline = ok("draw_spline", sketch="S", points=[[1, 10], [8, 15], [20, 10]])["entities"][0]["id"]
    ids = {"L": linea, "P": spline}
    args = {k: ids.get(v, v) if isinstance(v, str) else [ids.get(e, e) if isinstance(e, str) else e for e in v]
            if k == "entities" else v for k, v in args.items()}
    if herramienta != "create_sketch":
        args["sketch"] = "S"
    antes = ok("get_sketch", sketch="S")
    assert nombra in falla(herramienta, **args)
    assert ok("get_sketch", sketch="S") == antes


def test_h106_lo_que_la_ayuda_dice_que_se_ignora_avisa():
    ok, _falla, s = _sesion()
    ok("draw_spline", sketch="S", points=[[0, 0], [5, 5], [10, 0]], degree=3)
    assert any("control_points" in a for a in s.avisos_de_la_ultima)
    r = ok("add_dimension", sketch="S", type="distance", entities=[_linea(ok, 1, 1, 10, 1)], value=99, reference=True)
    assert r["dimension"]["value"] == 9 and any("reference=true" in a for a in s.avisos_de_la_ultima)


def test_h106_un_argumento_vacio_es_como_no_pasarlo(tmp_path):
    ok, falla, _s = _sesion()
    svg = tmp_path / "a.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0 L10 0"/></svg>', encoding="utf-8")
    ok("insert_svg", path=str(svg), plane="XY", sketch="")
    ok("insert_svg", path=str(svg), sketch="S", name="", body="")
    assert "perdidas" in falla("manage_lost_projections", sketch="S", action="delete", edges=[], body="")


def test_h106_los_de_3d_y_de_archivo_tambien(tmp_path):
    ok, falla, _s = _sesion()
    linea = ok("draw_line_3d", sketch="S", start=[0, 0, 0], end=[10, 0, 0])["entity"]
    assert "type=axis" in falla("add_constraint_3d", sketch="S", type="fix", entities=[linea], axis="x")
    assert "start_reference" in falla("draw_line_3d", sketch="S", start=[0, 0, 0], end=[5, 0, 0],
                                      start_reference={"vertex": [0, 0, 0]})
    ok("create_box", length=10, width=10, height=10)
    assert "mode=vector" in falla("project_to_surface", sketch="S", faces=">Z", curves=[linea], direction="Z")
    svg = tmp_path / "a.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0 L10 0"/></svg>', encoding="utf-8")
    assert "plane" in falla("insert_svg", path=str(svg), plane="XY", sketch="S")
    assert "plane" in falla("insert_svg", path=str(svg), name="Otro")
    assert "width" in falla("insert_svg", path=str(svg), width=20, scale=2)
    a, b = (ok("create_vector_object", sketch="S", entities=[_linea(ok, 0, y, 5, y)])["object_id"] for y in (20, 30))
    assert "reference=object" in falla("align_vector_objects", sketch="S", objects=[a, b], mode="left",
                                       reference_object=a)
    assert "distribute" in falla("align_vector_objects", sketch="S", objects=[a, b], mode="left", gap=3)


def _proyectado(ok):
    ok("create_box", length=20, width=20, height=10)
    ok("create_sketch", name="S", plane="XY")
    return ok("project_to_sketch", sketch="S", edges="|X")["projection"]


def test_h108_no_borra_una_proyeccion_que_no_esta_perdida():
    ok, falla, _s = _sesion(boceto=False)
    pid = _proyectado(ok)
    antes = ok("get_sketch", sketch="S")
    for accion in ("delete", "break"):
        assert "break_projection_link" in falla("manage_lost_projections", sketch="S", action=accion, projection=pid)
    assert ok("get_sketch", sketch="S") == antes


def test_h109_compute_sketch_no_promete_el_estado_de_cada_entidad():
    (ficha,) = [h for h in api.registro.catalogo("boceto") if h["nombre"] == "compute_sketch"]
    assert "de cada entidad" not in ficha["descripcion"] and "get_sketch" in ficha["descripcion"]


def test_h109_con_un_conflicto_compute_sketch_no_cuenta():
    ok, _falla, s = _sesion()
    linea = _linea(ok, 1, 1, 10, 1)
    ok("add_dimension", sketch="S", type="distance", entities=[linea], value=9)
    _sobre_definir(s, linea, "50")
    r = ok("compute_sketch", sketch="S")
    assert (r["status"], r["constrained"], r["free"]) == ("over_constrained", None, None)


def _sobre_definir(s, linea, valor):
    """Mete por debajo una segunda cota que choca (las herramientas no dejan crearla)."""
    op = s.doc.operaciones[0]
    nueva = op.copia()
    nueva.boceto.agregar_cota("distancia", [linea], valor)
    s.doc.reemplazar(op.id, nueva)


def test_resto_find_underconstrained_con_un_conflicto_no_lista_todo_como_libre():
    ok, falla, s = _sesion()
    linea = _linea(ok, 1, 1, 10, 1)
    ok("add_dimension", sketch="S", type="distance", entities=[linea], value=9)
    _sobre_definir(s, linea, "50")
    assert "conflicto" in falla("find_underconstrained", "SKETCH_OVERCONSTRAINED", sketch="S")


def test_h110_mover_un_punto_determinado_no_deja_paso_de_deshacer():
    ok, _falla, s = _sesion()
    r = ok("draw_line", sketch="S", start_x=0, start_y=0, end_x=10, end_y=0)
    ok("add_constraint", sketch="S", type="horizontal", entities=[r["entities"][0]["id"]])
    ok("add_dimension", sketch="S", type="horizontal", entities=[r["entities"][0]["id"]], value=10)
    pasos = len(s.doc._deshacer)
    movido = ok("move_sketch_point", sketch="S", point=r["points"][1], x=20, y=5)
    assert len(s.doc._deshacer) == pasos
    assert movido["reached"] is False and movido["point"] == {"id": r["points"][1], "x": 10.0, "y": 0.0}
    assert any("restringido" in a for a in s.avisos_de_la_ultima)


@pytest.mark.parametrize("herramienta, args", [
    ("set_line_type", {"entities": [-1], "line_type": "normal"}),
    ("set_sketch_curve", {"curve": -1, "in_profiles": True}),
])
def test_h111_los_ejes_del_origen_no_cambian(herramienta, args):
    ok, falla, _s = _sesion()
    linea = _linea(ok, 1, 1, 10, 5)
    ok("add_constraint", sketch="S", type="parallel", entities=[linea, -1])       # recién ahí existe el eje en el boceto
    antes = ok("get_sketch", sketch="S")
    assert "eje" in falla(herramienta, "INVALID_GEOMETRY", sketch="S", **args)
    assert ok("get_sketch", sketch="S") == antes


def test_h112_la_cota_3d_tambien_corta_en_1_km():
    ok, _falla, s = _sesion()
    linea = ok("draw_line_3d", sketch="S", start=[0, 0, 0], end=[10, 0, 0])["entity"]
    antes = ok("get_sketch", sketch="S")
    r = api.llamar(s, "add_dimension_3d", {"sketch": "S", "entities": [linea], "value": 2e6})
    assert not r["ok"] and "1.000.000" in r["mensaje"]
    assert ok("get_sketch", sketch="S") == antes


@pytest.mark.parametrize("borde", [10 + 0.5e-6, 10.0])             # borde de la grilla vieja y de la casilla nueva
@pytest.mark.parametrize("importar", ["boceto_desde_primitivas", "agregar_geometria"])
def test_h113_dos_puntos_casi_iguales_se_unen_aunque_caigan_en_casillas_distintas(importar, borde):
    from omnicad.io_archivos import boceto_archivos as ba
    from omnicad.restricciones.boceto import Boceto
    a, c = (borde - 1e-9, 0.0), (borde + 1e-9, 0.0)                    # a 2e-9 mm, a un lado y otro del borde
    lados = [((0.0, 0.0), a), (c, (10.0, 10.0)), ((10.0, 10.0), (0.0, 0.0))]
    b = Boceto()
    if importar == "boceto_desde_primitivas":
        ba.boceto_desde_primitivas([("linea", p, q) for p, q in lados], destino=b)
    else:
        ba.agregar_geometria(b, [("linea", None, p, q) for p, q in lados])
    assert len(b.puntos) == 3


def test_h114_lejos_del_origen_una_curva_abierta_sale_abierta():
    from omnicad.io_archivos.boceto_archivos import primitivas_dxf_de_boceto
    from omnicad.restricciones.boceto import Boceto
    b = Boceto()
    ids = [b.agregar_punto(*p) for p in ((100000, 0), (100000.5, 0.5), (100001, 0))]
    b.agregar_spline(ids, modo="ajuste", grado=3, cerrada=False)
    ((_capa, (_tipo, pts, cerrada)),) = primitivas_dxf_de_boceto(b)
    assert not cerrada and pts[-1] == pytest.approx([100001, 0], abs=1e-6)


def test_h119_pasar_de_cara_curva_a_plana_limpia_el_ancla():
    ok, _falla, _s = _sesion(boceto=False)
    ok("create_cylinder", height=20, radius=10)
    ok("create_box", length=20, width=20, height=10, x=60, y=30)
    ok("create_sketch", name="S", plane="%CYLINDER", body="Cuerpo1")
    plano = ok("create_sketch", name="N", plane=">Z", body="Cuerpo2")["plane_frame"]
    movido = ok("redefine_sketch_plane", sketch="S", plane=">Z", body="Cuerpo2")["sketch"]
    assert movido["available"] and movido["plane_frame"] == plano


@pytest.mark.parametrize("despues", [{"x": 100}, {"x": 3, "y": 3, "operation": "join", "height": 30}])
def test_h120_proyectar_algo_posterior_al_boceto_se_rechaza(despues):
    ok, falla, s = _sesion()
    if "operation" in despues:                                   # el cuerpo está antes y cambia después del boceto
        ok("delete_feature", feature="S")
        ok("create_box", length=10, width=10, height=10)
        ok("create_sketch", name="S", plane="XY")
    ok("create_box", **{"length": 10, "width": 10, "height": 10, **despues})
    antes, pasos = ok("get_sketch", sketch="S"), len(s.doc._deshacer)
    assert "link=false" in falla("project_to_sketch", sketch="S", edges="|X" if "operation" not in despues else "all")
    assert ok("get_sketch", sketch="S") == antes and len(s.doc._deshacer) == pasos
    assert ok("project_to_sketch", sketch="S", edges="|X", link=False)["result"] == "created"


def test_h120_la_curva_de_fusion_con_una_arista_posterior_tambien_se_rechaza():
    ok, falla, s = _sesion()
    linea = _linea(ok, 30, 0, 40, 0)
    ok("create_box", length=10, width=10, height=10)
    arista = ok("find_edges", selector="|X and <Z")["edges"][0]["id"]
    pasos = len(s.doc._deshacer)
    assert "link=false" in falla("draw_blend_curve", sketch="S", entity1=linea, entity2=arista)
    assert len(s.doc._deshacer) == pasos

def test_resto_importar_muchos_textos_no_es_cuadratico():
    from omnicad.io_archivos.boceto_archivos import boceto_desde_primitivas

    class Objetos(dict):
        leidos = 0

        def items(self):
            Objetos.leidos += len(self)
            return super().items()

    from omnicad.restricciones.boceto import Boceto
    prims = _Prims(("texto", (float(i) * 20, 0.0), 5.0, "A") for i in range(200))
    b = Boceto()
    b.objetos = Objetos()
    boceto_desde_primitivas(prims, destino=b)
    assert len(b.objetos) == 201 and Objetos.leidos < 200 * 20
    grupo = next(o for o in b.objetos.values() if "texto_automatico" not in o)
    assert len(grupo["entidades"]) == 200 and all("texto_automatico" in b.objetos[i] for i in grupo["entidades"])


class _Prims(list):
    """Lo mínimo de unas primitivas de DXF que se agrupan como objeto."""
    como_objeto, grupos, formas, nombre, tipo_origen, aviso = True, None, None, "D", "DXF", ""


def test_h131_una_cota_que_no_se_puede_leer_avisa():
    ok, _falla, s = _sesion()
    ok("add_dimension", sketch="S", type="distance", entities=[_linea(ok, 1, 1, 10, 1)], value=9)
    (cota,) = s.doc.operaciones[0].boceto.cotas.values()
    cota.expresion = "noexiste"                                  # como una receta escrita a mano
    s.doc.recalcular()
    assert ok("get_sketch", sketch="S")["dimensions"][0]["value"] is None
    assert any(cota.nombre in a for a in s.avisos_de_la_ultima)


def test_resto_la_ayuda_de_las_manijas_habla_de_la_simetria():
    (ficha,) = [h for h in api.registro.catalogo("boceto") if h["nombre"] == "edit_sketch_spline"]
    assert "Simetría" in ficha["descripcion"] and "las dos" in ficha["descripcion"]


def test_resto_exportar_dxf_avisa_las_curvas_que_salen_como_polilineas(tmp_path):
    ok, _falla, s = _sesion()
    ok("draw_spline", sketch="S", points=[[1, 1], [8, 5], [20, 1]])
    ok("draw_conic", sketch="S", start_x=1, start_y=10, end_x=20, end_y=10, vertex_x=10, vertex_y=20)
    ok("export_sketch", sketch="S", path=str(tmp_path / "a.dxf"))
    assert any("2 " in a and "polil" in a for a in s.avisos_de_la_ultima)
    ok("export_sketch", sketch="S", path=str(tmp_path / "a.svg"))
    assert not s.avisos_de_la_ultima


def test_resto_insertar_svg_avisa_las_imagenes(tmp_path):
    ok, _falla, s = _sesion()
    svg = tmp_path / "a.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0 L10 0"/>'
                   '<image href="foto.png" width="10" height="10"/></svg>', encoding="utf-8")
    ok("insert_svg", sketch="S", path=str(svg))
    assert any("1 imagen" in a for a in s.avisos_de_la_ultima)


def test_b1981_get_sketch_da_el_mismo_angulo_a_los_dos_lados_del_corte():
    """−180° y 180° son el mismo ángulo y de qué lado cae lo decide un ruido de 1e-15: tras Deshacer cambiaba."""
    s = api.Sesion()
    assert api.llamar(s, "create_sketch", {"name": "S", "plane": "XY"})["ok"]
    r = api.llamar(s, "draw_arc", {"sketch": "S", "center_x": 0, "center_y": 0, "start_x": -10, "start_y": -1e-12,
                                   "sweep_angle": 90})
    assert r["ok"], r
    arco = next(e for e in api.llamar(s, "get_sketch", {"sketch": "S"})["result"]["entities"] if e["type"] == "arc")
    assert 180.0 in (arco["start_angle"], arco["end_angle"]) and -180.0 not in (arco["start_angle"], arco["end_angle"])


def test_b1691_con_restricciones_que_chocan_find_underconstrained_avisa_y_no_da_vacio():
    """Como la ventana («Primero resolvé el conflicto»): horizontal y vertical en una línea con largo acotado."""
    ok, falla, s = _sesion()
    linea = _linea(ok, 1, 1, 10, 1)
    ok("add_dimension", sketch="S", type="distance", entities=[linea], value=9)
    ok("add_constraint", sketch="S", type="horizontal", entities=[linea])
    op = s.doc.operaciones[0]
    nueva = op.copia()
    nueva.boceto.agregar_restriccion("vertical", [linea])
    s.doc.reemplazar(op.id, nueva)
    assert "resolvé el conflicto" in falla("find_underconstrained", "SKETCH_OVERCONSTRAINED", sketch="S")
