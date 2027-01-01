"""Pruebas del motor de Trace PRO (puro, sin OmniCAD salvo la relectura de SVG del núcleo)."""
import collections
import importlib
import itertools
import math
import re
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

RAIZ = Path(__file__).resolve().parent.parent
SINTETICA = RAIZ / "tests" / "fixtures" / "sintetica.png"


def _sintetica(tmp_path):
    """Rectángulo con agujero circular y una recta suelta (el caso de viabilidad P0)."""
    if SINTETICA.exists():
        return SINTETICA
    img = Image.new("RGB", (800, 600), "white")
    dr = ImageDraw.Draw(img)
    dr.rectangle([100, 100, 700, 500], fill="black")
    dr.ellipse([300, 200, 500, 400], fill="white")
    dr.rectangle([80, 530, 720, 550], fill="black")
    ruta = tmp_path / "sintetica.png"
    img.save(ruta)
    return ruta


def _vieja(m, ruta, ancho_imagen, tipo="automatico", calidad="alta", detalle=50, sombras=0, solo_trazo=False):
    """El trazado de 1.4.0 y anteriores: `ancho_imagen` es el ancho de la IMAGEN entera, sin escalar al dibujo
    (`_trazar_validado`, justo debajo de lo que 1.4.1 agrega). Los tests de geometría, de regiones y los hashes de oro
    de versiones viejas lo usan para seguir midiendo lo mismo sin depender de cuánto ocupa el dibujo en la imagen."""
    rgba, ancho_px, alto_px = m.cargar_imagen(ruta)
    return m._trazar_validado(rgba, ancho_px, alto_px, ancho_imagen, tipo, calidad, detalle, None, True, False,
                              sombras, solo_trazo)


# El dibujo de la sintética (la recta de abajo, de 80 a 720 px de 800) mide 48 mm si la imagen entera mide 60:
# «Ancho final» es el ancho del DIBUJO (1.4.1), así que 48 deja todo a la escala de siempre.
ANCHO_SINTETICA = 48


def test_sintetica_rectangulo_agujero_y_recta(m, tmp_path):
    modelo = m.vectorizar(str(_sintetica(tmp_path)), ANCHO_SINTETICA)
    d = modelo["diagnostico"]
    assert d["contornos"] == 3 and d["agujeros"] == 1 and d["regiones"] == 2
    tipos = [s["tipo"] for c in modelo["contornos"] for s in c["segmentos"]]
    assert tipos.count("circulo") == 1 and tipos.count("linea") == 8
    circulo = next(s for c in modelo["contornos"] for s in c["segmentos"] if s["tipo"] == "circulo")
    assert abs(circulo["centro"][0] - 30.0) < 0.2 and abs(circulo["centro"][1] - 22.5) < 0.2
    assert abs(circulo["radio"] - 7.54) < 0.2
    entidades = m.entidades_boceto(modelo)
    assert len(entidades) == 9
    assert {e["type"] for e in entidades} == {"line", "circle"}
    assert modelo["ancho_dibujo_mm"] == ANCHO_SINTETICA and m._ancho_del_dibujo(modelo) == pytest.approx(48, abs=1e-3)
    assert modelo["ancho_mm"] == pytest.approx(60, abs=0.2) and modelo["alto_mm"] == pytest.approx(45, abs=0.2)


def test_svg_se_relee_y_coincide_con_el_modelo(m, tmp_path):
    modelo = m.vectorizar(str(_sintetica(tmp_path)), ANCHO_SINTETICA)
    destino = tmp_path / "salida.svg"
    info = m.guardar_svg(modelo, str(destino))
    assert info["regiones"] == 2 and info["contornos"] == 3
    texto = destino.read_text(encoding="utf-8")
    ancho, alto = info["hoja_ancho_mm"], info["hoja_alto_mm"]      # la hoja es la caja del dibujo, sin el margen de la imagen
    assert ancho == pytest.approx(ANCHO_SINTETICA, abs=1e-3) and alto < modelo["alto_mm"]
    assert f'width="{ancho:.4f}mm"' in texto and f'viewBox="0 0 {ancho:.4f} {alto:.4f}"' in texto
    assert 'fill-rule="evenodd"' in texto and "<image" not in texto and "<script" not in texto
    assert "<!DOCTYPE" not in texto and texto.count("http") == 1 and "href" not in texto
    clon = Path(r"D:\PROGRAMA\clon")
    if clon.exists():                      # mismo lector que usa insert_svg en el núcleo
        sys.path.insert(0, str(clon))
        from omnicad.io_archivos.svg import leer_svg
        prims = leer_svg(str(destino))

        def _puntos(prim):
            salida = []
            items = prim[1] if prim[0] in ("polilinea", "curva") else prim[1:]
            for it in items:
                if isinstance(it, (list, tuple)) and len(it) == 2 and all(isinstance(v, (int, float)) for v in it):
                    salida.append(it)
            return salida

        todos = [p for prim in prims for p in _puntos(prim)]
        xs = [p[0] for p in todos]
        ys = [p[1] for p in todos]
        assert min(xs) >= 0 and max(xs) <= ancho + 0.001 and min(ys) >= 0 and max(ys) <= alto + 0.001
        assert max(xs) - min(xs) == pytest.approx(ANCHO_SINTETICA, abs=0.01)      # lo trazado mide lo pedido
        assert prims, "el SVG releído no trajo primitivas"


def _paquete_real():
    """Ejecuta el __init__ del plugin en el paquete stub de conftest (importa omnicad.sdk)."""
    import importlib.util
    paquete = sys.modules["omnicad_plugin_trace_pro"]
    ruta = RAIZ / "omnicad_plugin_trace_pro" / "__init__.py"
    spec = importlib.util.spec_from_file_location("omnicad_plugin_trace_pro", ruta)
    spec.loader.exec_module(paquete)
    return paquete


def test_ancho_en_pulgadas_segun_documento():
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    from omnicad import api
    pkg = _paquete_real()
    sesion = api.Sesion()
    assert api.llamar(sesion, "set_document_units", {"length": "in"})["ok"]
    assert pkg._ancho_mm_accion(sesion, {"ancho_final": "2 in"}) == pytest.approx(50.8)
    assert pkg._ancho_mm_accion(sesion, {"ancho_final": "2"}) == pytest.approx(2.0)   # pelado = mm, siempre
    assert pkg._ancho_mm_accion(sesion, {"ancho_final": "25.4 mm"}) == pytest.approx(25.4)
    with pytest.raises(ValueError, match="no es una medida válida") as exc:
        pkg._ancho_mm_accion(sesion, {"ancho_final": "mucho"})
    assert "\n" not in str(exc.value) and "mucho" in exc.value.detalle


def test_vista_previa_cachea_y_dibuja(m, tmp_path):
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    pkg = _paquete_real()
    ruta = _sintetica(tmp_path)
    valores = {"imagen": str(ruta), "tipo": "automatico", "calidad": "alta", "detalle": 50,
               "ancho_final": "60 mm"}
    dibujos = pkg._vista(valores, None)
    assert len(dibujos) == 3
    assert all(d.__class__.__name__ == "Polilinea" for d in dibujos)
    assert pkg._vista(valores, None) is dibujos          # segunda vez: caché, mismo objeto
    assert pkg._vista({"imagen": ""}, None) == ()


def test_vista_no_ajusta_arcos_y_contesta_dentro_del_tope(m, tmp_path, monkeypatch):
    """El anfitrión detiene el plugin si la vista tarda más de TOPE_VISTA (0,25 s): la previa
    dibuja los contornos simplificados, sin el ajuste de arcos (con anillo.png tardaba 0,35–0,9 s)."""
    import time

    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    from omnicad.sdk_proceso import TOPE_VISTA
    pkg = _paquete_real()

    def prohibido(*_a, **_k):
        raise AssertionError("la vista no debe ajustar arcos")

    monkeypatch.setattr(pkg.motor, "_segmentos", prohibido)
    img = Image.new("RGB", (1448, 1086), "white")       # mismo tamaño que la imagen que tumbaba la vista
    dr = ImageDraw.Draw(img)
    for k in range(12):
        dr.ellipse([60 + 110 * k, 300, 150 + 110 * k, 700], outline="black", width=14)
    ruta = tmp_path / "anillos.png"
    img.save(ruta)
    pkg._CACHE_VISTA.clear()
    t = time.perf_counter()
    dibujos = pkg._vista({"imagen": str(ruta), "tipo": "automatico", "calidad": "ultra", "detalle": 67,
                          "ancho_final": 60.0}, None)
    assert time.perf_counter() - t < TOPE_VISTA / 2
    assert len(dibujos) >= 12 and all(d.__class__.__name__ == "Polilinea" for d in dibujos)


def test_curva_libre_con_puntas_sale_suave_y_cierra(m, tmp_path):
    """Una media luna (curva libre entre dos puntas finas, como los anillos que se cruzan): antes el
    ajuste voraz la partía en rectas y arcos con quiebres de 3–30°. Cada unión tiene que ser suave
    (< 3°) o una punta de verdad (> 30°), y el boceto real cerrar UN perfil del área de la imagen."""
    import math

    from omnicad_plugin_trace_pro.ajuste import muestrear_segmento

    img = Image.new("L", (900, 700), 255)
    dr = ImageDraw.Draw(img)
    dr.ellipse([100, 80, 760, 640], fill=0)
    dr.ellipse([230, 40, 830, 560], fill=255)
    ruta = tmp_path / "media_luna.png"
    img.save(ruta)
    modelo = m.vectorizar(str(ruta), 90.0, calidad="ultra", detalle=100)
    (contorno,) = modelo["contornos"]
    segs = contorno["segmentos"]
    assert any(s["tipo"] == "spline" for s in segs)

    def rumbo(a, b):
        return math.atan2(b[1] - a[1], b[0] - a[0])

    muestras = [muestrear_segmento(s, 0.01) for s in segs]
    for k in range(len(segs)):
        p, s = muestras[k - 1], muestras[k]
        giro = abs(math.degrees((rumbo(s[0], s[1]) - rumbo(p[-2], p[-1]) + math.pi) % (2 * math.pi) - math.pi))
        assert giro < 3 or giro > 30, f"quiebre de {giro:.1f}° entre {segs[k - 1]['tipo']} y {segs[k]['tipo']}"

    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    from omnicad import api
    sesion = api.Sesion()
    assert api.llamar(sesion, "sketch_from_spec", {"plane": "XY", "entities": m.entidades_boceto(modelo),
                                                    "name": "Luna"})["ok"]
    perfiles = api.llamar(sesion, "get_sketch", {"sketch": "Luna"})["result"]["profiles"]
    assert len(perfiles) == 1, [p["area"] for p in perfiles]
    import numpy as np
    negro = int((np.asarray(img) < 128).sum()) * (modelo["ancho_mm"] / 900) ** 2      # mm por píxel de la imagen escalada
    assert perfiles[0]["area"] == pytest.approx(negro, rel=0.01)


def test_avisos_de_la_vista_entran_en_el_rotulo(tmp_path):
    """El SDK rechaza rótulos de más de 60 letras y entonces la tarjeta no muestra NADA: todo aviso
    de la vista (imagen rota, sin abrir, ancho sin evaluar) tiene que pasar `primitivas`."""
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    from omnicad.sdk_vista import primitivas
    pkg = _paquete_real()
    rota = tmp_path / "rota.png"
    rota.write_bytes(b"no es una imagen" * 20)
    base = {"tipo": "automatico", "calidad": "alta", "detalle": 50, "ancho_final": None}
    for imagen in (rota, tmp_path / "no_existe.png", _sintetica(tmp_path)):
        dibujos = pkg._vista({**base, "imagen": str(imagen)}, None)
        assert dibujos
        primitivas(dibujos)
    assert len(pkg._no_disponible("x" * 300)[0].texto) <= 60


def test_vista_respeta_ancho_del_documento_en_pulgadas(tmp_path):
    """La tarjeta entrega el ancho en mm ya evaluado (o None); sin unidad explícita hay aviso."""
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    from omnicad import api
    pkg = _paquete_real()
    sesion = api.Sesion()
    assert api.llamar(sesion, "set_document_units", {"length": "in"})["ok"]
    base = {"imagen": str(_sintetica(tmp_path)), "tipo": "automatico", "calidad": "alta",
            "detalle": 50, "plano": "XY"}

    def ancho_dibujado(dibujos):       # «Ancho final» es el ancho de lo dibujado (1.4.1), no el de la imagen
        xs = [p[0] for d in dibujos if hasattr(d, "puntos") for p in d.puntos]
        return max(xs) - min(xs)

    def textos(dibujos):
        return [d.texto for d in dibujos if hasattr(d, "texto")]

    d_float = pkg._vista({**base, "ancho_final": 1524.0}, None)      # «60» tecleado en pulgadas, ya evaluado
    assert ancho_dibujado(d_float) == pytest.approx(1524.0, rel=0.01) and not textos(d_float)
    d_in = pkg._vista({**base, "ancho_final": "60 in"}, None)
    assert ancho_dibujado(d_in) == pytest.approx(1524.0, rel=0.01) and not textos(d_in)
    d_pelado = pkg._vista({**base, "ancho_final": "60"}, None)
    assert any("sin unidad el ancho es en mm" in t for t in textos(d_pelado))
    d_none = pkg._vista({**base, "ancho_final": None}, None)
    assert any("no se pudo evaluar" in t for t in textos(d_none)) and ancho_dibujado(d_none) == pytest.approx(60.0, rel=0.01)


def test_vista_sobre_cara_plana_y_plano_de_construccion(tmp_path):
    """La previa cae sobre la cara elegida (z=10) y sobre el plano de construcción (z=5)."""
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    from omnicad import api
    from omnicad.api import selectores as sl
    pkg = _paquete_real()
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 10, "width": 10, "height": 10, "name": "Caja"})["ok"]
    base = {"imagen": str(_sintetica(tmp_path)), "tipo": "automatico", "calidad": "alta",
            "detalle": 50, "ancho_final": "60 mm"}

    def zs(dibujos):
        assert not [d for d in dibujos if hasattr(d, "texto") and "XY" in d.texto], "la previa cayó a XY con un aviso"
        return {round(p[2], 3) for d in dibujos if hasattr(d, "puntos") for p in d.puntos}

    ref_cara = sl.referencia(*sl.resolver_id(sesion, "Caja/F6"))     # tapa superior, z=10
    assert zs(pkg._vista({**base, "plano": ref_cara}, sesion.doc.estado_final)) == {10.0}
    r = api.llamar(sesion, "create_construction_plane",
                   {"plane": "XY", "offset": "5 mm", "name": "MiPlano"})
    assert r["ok"], r
    ref_plano = {"tipo": "plano", "id": r["result"]["plane"]["id"]}
    estado = sesion.doc.estado_final      # recién ahora existe el plano de construcción
    assert zs(pkg._vista({**base, "plano": ref_plano}, estado)) == {5.0}
    assert zs(pkg._vista({**base, "plano": None}, estado)) == {0.0}
    plane_arg, body_arg = pkg._plano_para_spec(ref_cara, sesion)
    assert plane_arg == "Caja/F6" and body_arg == "op1.c1"
    plane_arg2, body_arg2 = pkg._plano_para_spec(ref_plano, sesion)
    assert plane_arg2 == ref_plano["id"] and body_arg2 is None
    assert pkg._plano_para_spec(None, sesion) == ("XY", None)
    assert pkg._plano_para_spec({"tipo": "plano", "id": "XZ"}, sesion) == ("XZ", None)
    # la acción de verdad: el boceto nace sobre la cara (z=10) o sobre el plano (z=5), y sin elegir en XY (z=0)
    for ref, z in ((ref_cara, 10.0), (ref_plano, 5.0), (None, 0.0)):
        r = pkg.trace_pro(sesion, {**base, "salida": "boceto", "plano": ref})
        origen = sesion.doc.estado_final.bocetos[r["boceto"]["id"]].plano.origen
        assert round(float(origen[2]), 3) == z, (ref, origen)
    # la misma referencia con la cara movida no puede devolver la previa vieja (caché por marco, no por referencia)
    r = api.llamar(sesion, "edit_feature", {"feature": "op1", "params": {"height": "15 mm"}})
    assert r["ok"], r
    assert zs(pkg._vista({**base, "plano": ref_cara}, sesion.doc.estado_final)) == {15.0}
    # un plano que ya no existe: la previa avisa y cae a XY, no tumba la tarjeta
    rota = pkg._vista({**base, "plano": {"tipo": "plano", "id": "op99"}}, estado)
    assert any("se muestra en XY" in d.texto for d in rota if hasattr(d, "texto"))


def test_icono_de_la_tarjeta_y_del_plugin():
    """La cara elegida por la persona (128 px) es el ícono del botón y el de la tarjeta del plugin."""
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    from omnicad import sdk, sdk_iconos
    pkg = _paquete_real()
    datos = (RAIZ / "omnicad_plugin_trace_pro" / "icono.png").read_bytes()
    assert sdk._icono_valido(datos) and len(datos) <= sdk._TOPE_ICONO
    assert int.from_bytes(datos[16:20], "big") == int.from_bytes(datos[20:24], "big") == 128
    assert pkg._ICONO == datos and pkg.plugin._acciones["trace_pro"][3] == datos   # botón de la cinta
    assert sdk_iconos.validar(datos) == ("png", datos)                              # tarjeta del plugin
    assert len(pkg.plugin._acciones) == 1


def test_errores_de_un_renglon(m, tmp_path):
    corrupta = tmp_path / "corrupta.png"
    corrupta.write_text("esto no es una imagen", encoding="utf-8")
    with pytest.raises(m.ErrorTrazado) as exc:
        m.vectorizar(str(corrupta), 60)
    assert "\n" not in str(exc.value)

    vacia = tmp_path / "vacia.png"
    Image.new("RGBA", (100, 80), (0, 0, 0, 0)).save(vacia)
    with pytest.raises(m.ErrorTrazado, match="visible"):
        m.vectorizar(str(vacia), 60)

    with pytest.raises(m.ErrorTrazado, match="ancho"):
        m.vectorizar(str(_sintetica(tmp_path)), 0)
    with pytest.raises(m.ErrorTrazado, match="Unidad"):
        m.parsear_longitud_mm("3 km")


def test_unidades_equivalentes_mismo_tamano(m, tmp_path):
    ruta = str(_sintetica(tmp_path))
    assert m.vectorizar(ruta, "60 mm")["ancho_dibujo_mm"] == m.vectorizar(ruta, "6 cm")["ancho_dibujo_mm"] == 60.0
    assert m.vectorizar(ruta, "60 mm")["ancho_mm"] == m.vectorizar(ruta, "6 cm")["ancho_mm"]
    assert abs(m.parsear_longitud_mm("1 in") - 25.4) < 1e-9


def test_imagen_enorme_rechazada(m, tmp_path, monkeypatch):
    monkeypatch.setattr(m, "_PIXELES_MAX", 1000)
    ruta = tmp_path / "grande.png"
    Image.new("RGB", (100, 100), "white").save(ruta)
    with pytest.raises(m.ErrorTrazado, match="enorme"):
        m.vectorizar(str(ruta), 60)


def test_cancelacion_por_progreso(m, tmp_path):
    class Corte(Exception):
        pass

    def progreso(frac, _texto):
        if frac > 0.1:
            raise Corte()

    with pytest.raises(Corte):
        m.vectorizar(str(_sintetica(tmp_path)), 60, progreso=progreso)


def test_estadio_arcos_y_tangentes(m, tmp_path):
    img = Image.new("RGB", (800, 600), "white")
    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle([100, 200, 700, 400], radius=100, fill="black")
    ruta = tmp_path / "estadio.png"
    img.save(ruta)
    modelo = m.vectorizar(str(ruta), 60)
    tipos = [s["tipo"] for c in modelo["contornos"] for s in c["segmentos"]]
    assert tipos.count("linea") == 2 and tipos.count("arco") == 2
    for s in modelo["contornos"][0]["segmentos"]:
        if s["tipo"] == "arco":
            assert abs(abs(s["barrido"]) - 180) < 3


def test_svg_arcos_se_releen_del_lado_correcto(m, tmp_path):
    """El barrido SVG tiene que releerse (con el lector del núcleo) bulbiendo hacia afuera."""
    import math
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD para releer el SVG")
    sys.path.insert(0, str(clon))
    from omnicad.io_archivos.svg import leer_svg
    img = Image.new("RGB", (800, 600), "white")
    ImageDraw.Draw(img).rounded_rectangle([100, 200, 700, 400], radius=100, fill="black")
    ruta = tmp_path / "estadio.png"
    img.save(ruta)
    modelo = m.vectorizar(str(ruta), 60)
    destino = tmp_path / "estadio.svg"
    m.guardar_svg(modelo, str(destino))
    arcos = [p for p in leer_svg(str(destino)) if p[0] == "arco"]
    assert len(arcos) == 2
    for _tipo, (cx, cy), radio, a0, a1 in arcos:
        # El lector devuelve arcos antihorarios (a0 -> a1 creciente, módulo 2π).
        medio = float(a0) + ((float(a1) - float(a0)) % (2 * math.pi)) / 2
        mx = float(cx) + float(radio) * math.cos(medio)
        if cx > 30:
            assert mx > cx + radio * 0.9, "el arco derecho bulbe hacia adentro"
        else:
            assert mx < cx - radio * 0.9, "el arco izquierdo bulbe hacia adentro"


def _hoja_de_dos_colores(tmp_path):
    """Placa roja con un agujero y una nervadura marrón oscuro que la cruza (antialias real: 3x y se achica)."""
    grande = Image.new("RGB", (1200, 900), "white")
    dr = ImageDraw.Draw(grande)
    dr.rectangle([150, 150, 1050, 750], fill=(200, 55, 50))
    dr.ellipse([850, 200, 1000, 350], fill="white")
    dr.polygon([(240, 600), (240, 580), (900, 380), (900, 404)], fill=(70, 35, 10))
    ruta = tmp_path / "hoja.png"
    grande.resize((400, 300), Image.LANCZOS).save(ruta)
    return ruta


def test_placa_con_hueco_y_nervadura_son_tres_regiones_con_su_color(m, tmp_path):
    ruta = _hoja_de_dos_colores(tmp_path)
    modelo = _vieja(m, str(ruta), 60)
    d = modelo["diagnostico"]
    assert d["regiones"] == 3 and d["colores"] == 3 and d["contornos"] == 3
    por_color = {r["relleno"]: r for r in modelo["regiones"]}
    placa = por_color["#c83732"]
    assert len(placa["lazos"]) == 3                           # borde de afuera, el hueco y la nervadura
    assert 1250 < placa["area_mm2"] < 1290 and 30 < por_color["#4a240b"]["area_mm2"] < 45
    destino = tmp_path / "hoja.svg"
    info = m.guardar_svg(modelo, str(destino))
    assert info["regiones"] == 3 and info["contornos"] == 5      # 5 subrutas: placa con 3 lazos, hueco y nervadura
    rellenos = re.findall(r'fill="(#[0-9a-f]{6})"', destino.read_text(encoding="utf-8"))
    assert set(rellenos) == set(por_color)                    # cada región, con su color medio
    modelo_uno = m.vectorizar(str(_sintetica(tmp_path)), 60)           # un solo color: el modelo no cambia
    assert "regiones" not in modelo_uno and "colores" not in modelo_uno["diagnostico"]
    assert all("nivel" not in c for c in modelo_uno["contornos"])


def test_vista_dibuja_tambien_la_nervadura(tmp_path):
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    pkg = _paquete_real()
    ruta = _hoja_de_dos_colores(tmp_path)
    dibujos = pkg._vista({"imagen": str(ruta), "tipo": "automatico", "calidad": "alta", "detalle": 50,
                          "ancho_final": "60 mm"}, None)
    assert len(dibujos) == 3          # los tres bordes: afuera de la placa, hueco y nervadura


def _bandera(tmp_path):
    """Tres franjas (rojo, amarillo, verde) con un triángulo azul y un círculo negro encima, sobre blanco
    (antialias real: 3x y se achica). Cinco zonas de color que comparten bordes."""
    grande = Image.new("RGB", (1200, 900), "white")
    dr = ImageDraw.Draw(grande)
    dr.rectangle([150, 150, 1049, 349], fill=(215, 40, 40))
    dr.rectangle([150, 350, 1049, 549], fill=(250, 200, 20))
    dr.rectangle([150, 550, 1049, 749], fill=(30, 150, 60))
    dr.polygon([(150, 150), (150, 749), (500, 450)], fill=(30, 70, 200))
    dr.ellipse([720, 370, 880, 530], fill=(10, 10, 10))
    ruta = tmp_path / "bandera.png"
    grande.resize((400, 300), Image.LANCZOS).save(ruta)
    return ruta


def test_bandera_cinco_colores_cinco_perfiles_reales(m, tmp_path, monkeypatch):
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    sys.path.insert(0, str(clon))
    from omnicad import api
    from omnicad.api.sesion import Sesion
    modelo = _vieja(m, str(_bandera(tmp_path)), 60)
    assert modelo["diagnostico"]["regiones"] == 5
    s = Sesion()
    r = api.llamar(s, "sketch_from_spec", {"plane": "XY", "entities": m.entidades_boceto(modelo), "name": "B"})
    assert r["ok"], r
    perfiles = api.llamar(s, "get_sketch", {"sketch": "B"})["result"]["profiles"]
    areas = sorted(float(p["area"]) for p in perfiles)
    assert len(areas) == 5                                    # un perfil por zona de color, ni de más ni de menos
    assert areas[0] > 0.5                                     # ninguna astilla
    assert abs(sum(areas) - 45.0 * 30.0) < 0.01 * 45.0 * 30.0     # la suma es la silueta de la bandera (±1 %)
    assert min(r_["area_mm2"] for r_ in modelo["regiones"]) > 0.5


def test_bordes_compartidos_van_una_sola_vez(m, tmp_path):
    modelo = m.vectorizar(str(_bandera(tmp_path)), 60)
    # cada borde lo recorren dos regiones (o una y el afuera): ninguno se repite ni se parte en dos curvas iguales
    usos = {}
    for r in modelo["regiones"]:
        for k, _adelante in (lazo for lazo_lista in r["lazos"] for lazo in lazo_lista):
            usos[k] = usos.get(k, 0) + 1
    assert all(v in (1, 2) for v in usos.values())
    assert sum(1 for v in usos.values() if v == 2) >= 4       # franjas entre sí, triángulo y círculo con su fondo
    assert set(usos) == {b["id"] for b in modelo["contornos"]}


@pytest.mark.parametrize("ruta_rel", ["roto.png", "vacio.png", "uno.png", "blanco.png", "negro.png"])
def test_imagenes_raras_dan_error_de_un_renglon_o_resultado(m, tmp_path, ruta_rel):
    ruta = tmp_path / ruta_rel
    if ruta_rel == "roto.png":
        ruta.write_bytes(b"\x89PNG\r\n\x1a\nbasura")
    elif ruta_rel == "vacio.png":
        ruta.write_bytes(b"")
    else:
        color = {"uno.png": "black", "blanco.png": "white", "negro.png": "black"}[ruta_rel]
        Image.new("RGB", (1 if ruta_rel == "uno.png" else 50, 1 if ruta_rel == "uno.png" else 50), color).save(ruta)
    with pytest.raises(m.ErrorTrazado) as exc:
        m.vectorizar(str(ruta), 60)
    assert str(exc.value) and "\n" not in str(exc.value)


def _estrella_de_puntas_finas(tmp_path):
    """Estrella roja de 40 puntas sobre un disco amarillo con un centro azul: tres colores, y las puntas
    de la estrella salen casi a la orilla del disco (puntas muy agudas pegadas a otra curva)."""
    lado, ss = 900, 3
    grande = lado * ss
    img = Image.new("RGB", (grande, grande), "white")
    dr = ImageDraw.Draw(img)
    c = grande / 2
    dr.ellipse([c - 0.46 * grande, c - 0.46 * grande, c + 0.46 * grande, c + 0.46 * grande], fill=(240, 200, 40))
    puntas = [(c + (0.46 if k % 2 == 0 else 0.35) * grande * math.cos(math.pi * k / 40),
               c + (0.46 if k % 2 == 0 else 0.35) * grande * math.sin(math.pi * k / 40)) for k in range(80)]
    dr.polygon(puntas, fill=(200, 30, 40))
    dr.ellipse([c - 0.1 * grande, c - 0.1 * grande, c + 0.1 * grande, c + 0.1 * grande], fill=(30, 60, 160))
    ruta = tmp_path / "estrella.png"
    img.resize((lado, lado), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.6)).save(ruta)
    return ruta


def test_puntas_agudas_no_dejan_astillas_en_el_boceto_real(m, tmp_path):
    """Con la 1.3.4 esta imagen daba 19 perfiles para 3 regiones, 10 de menos de 0,5 mm²: las curvas vecinas
    se cruzaban cerca de cada punta. El boceto real tiene que tener un perfil por región y ninguna astilla."""
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    from omnicad import api
    modelo = m.vectorizar(str(_estrella_de_puntas_finas(tmp_path)), 60.0)
    assert len(modelo["regiones"]) == 3
    sesion = api.Sesion()
    assert api.llamar(sesion, "sketch_from_spec", {"plane": "XY", "entities": m.entidades_boceto(modelo),
                                                    "name": "Estrella"})["ok"]
    perfiles = api.llamar(sesion, "get_sketch", {"sketch": "Estrella"})["result"]["profiles"]
    assert len(perfiles) == len(modelo["regiones"]), sorted(p["area"] for p in perfiles)[:12]
    assert min(p["area"] for p in perfiles) >= 0.5


def test_area_de_region_suma_el_lazo_de_afuera_y_resta_los_agujeros():
    from omnicad_plugin_trace_pro.cruces import area_de_region

    def cuadrado(x0, y0, lado, antihorario=True):
        p = [[x0, y0], [x0 + lado, y0], [x0 + lado, y0 + lado], [x0, y0 + lado], [x0, y0]]
        p = p if antihorario else p[::-1]
        return {"segmentos": [{"tipo": "linea", "p1": a, "p2": b} for a, b in itertools.pairwise(p)]}

    bordes = [cuadrado(0, 0, 10), cuadrado(2, 2, 3, antihorario=False)]
    assert area_de_region(bordes, [[[0, 1]]]) == pytest.approx(100.0)
    assert area_de_region(bordes, [[[0, 1]], [[1, 1]]]) == pytest.approx(100.0 - 9.0)


def test_fundir_zonas_deja_la_zona_chica_en_la_vecina():
    import numpy as np

    from omnicad_plugin_trace_pro.red import fundir_zonas
    zonas = np.zeros((20, 20), int)
    zonas[1:-1, 1:-1] = 1
    zonas[8:11, 8:11] = 2                                              # una zona chica adentro de la 1
    sin = fundir_zonas(zonas, [2])
    assert set(np.unique(sin)) == {0, 1} and (sin[8:11, 8:11] == 1).all()
    assert (fundir_zonas(zonas, [])[8:11, 8:11] == 2).all()


def test_cruce_cerca_de_la_union_de_dos_arcos_se_ve():
    """Dos arcos que salen del mismo punto con casi el mismo rumbo se cortan unas centésimas de mm más allá:
    con piezas de 0,4 mm ese cruce se perdía."""
    from omnicad_plugin_trace_pro.cruces import analizar
    corto = {"tipo": "arco", "centro": [30.57538, 91.90096], "radio": 0.32174, "p1": [30.48913, 91.54891],
             "p2": [30.37354, 92.17584], "barrido": -129.9454}
    largo = {"tipo": "arco", "centro": [30.70196, 89.0585], "radio": 2.52247, "p1": [30.48913, 91.54891],
             "p2": [30.25093, 91.37528], "barrido": 6.1319}
    _rectas, cruces = analizar([[corto], [largo]])
    assert cruces == {(0, 1)}


def test_cruces_con_anchos_enormes_no_se_vuelven_millones_de_piezas():
    """Dos rectas de 1400 km (ancho final «1e6 mm») se cruzan: se ve el cruce y no se arman millones de piezas de 0,4 mm."""
    import time

    from omnicad_plugin_trace_pro.cruces import analizar
    a = {"tipo": "linea", "p1": [0.0, 0.0], "p2": [1e6, 1e6]}
    b = {"tipo": "linea", "p1": [0.0, 1e6], "p2": [1e6, 0.0]}
    t = time.perf_counter()
    _rectas, cruces = analizar([[a], [b]])
    assert cruces == {(0, 1)}
    assert time.perf_counter() - t < 1.0


def test_equilibrar_reparte_la_cuerda_larga_junto_a_una_corta():
    import numpy as np

    from omnicad_plugin_trace_pro.ajuste import equilibrar
    crudo = np.column_stack([np.linspace(0, 3, 301), np.linspace(0, 0.5, 301)])
    parejo = [[0.0, 0.0], [1.0, 0.17], [2.0, 0.33], [3.0, 0.5]]
    assert equilibrar(parejo, crudo) == parejo                         # ya parejo: no cambia
    puntos = [[0.0, 0.0], [0.5, 0.083], [0.51, 0.085], [3.0, 0.5]]    # una cuerda de 0,01 junto a una de 2,5
    salida = equilibrar(puntos, crudo)
    assert salida[0] == puntos[0] and salida[-1] == puntos[-1]        # los extremos no se mueven
    assert len(salida) > len(puntos)
    largos = [math.dist(a, b) for a, b in itertools.pairwise(salida)]
    assert all(largos[k] * 8 >= max(largos[max(0, k - 1):k + 2]) for k in range(1, len(largos) - 1))


# --- bordes de color sin escalera (1.3.6) -------------------------------------------------------------

def _uniforme(pts, paso=1.0):
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    t = np.arange(0.0, s[-1], paso)
    return np.column_stack([np.interp(t, s, pts[:, 0]), np.interp(t, s, pts[:, 1])])


def _cambios_de_curvatura(pts, eps=2e-3):
    """Veces que cambia el signo del giro de la curva (puntos cada 1 px; los giros de menos de `eps` rad no cuentan)."""
    d = np.diff(_uniforme(pts), axis=0)
    giro = np.arcsin(np.clip((d[:-1, 0] * d[1:, 1] - d[:-1, 1] * d[1:, 0])
                             / (np.hypot(*d[:-1].T) * np.hypot(*d[1:].T)), -1, 1))
    giro = giro[np.abs(giro) > eps]
    return int((np.sign(giro[1:]) != np.sign(giro[:-1])).sum())


def _contornos_en_px(m, modelo, ancho_px, alto_px):
    """Cada borde del modelo muestreado cada medio píxel, en píxeles de la imagen (fila hacia abajo)."""
    esc = modelo["ancho_mm"] / ancho_px
    salida = []
    for c in modelo["contornos"]:
        pts = np.array(m.muestrear_contorno(c, 0.5 * esc)) / esc
        pts[:, 1] = alto_px - pts[:, 1]
        salida.append(pts)
    return salida


def _imagen_suave(tmp_path, dibujar, ancho=800, alto=600, ss=4):
    """Imagen con antialias (se dibuja al cuádruple y se reduce): como la de un logotipo o una ilustración."""
    img = Image.new("RGB", (ancho * ss, alto * ss), "white")
    dibujar(ImageDraw.Draw(img), ss)
    ruta = tmp_path / "suave.png"
    img.resize((ancho, alto), Image.BOX).save(ruta)
    return ruta


def test_bordes_rectos_inclinados_salen_rectos_y_a_menos_de_un_cuarto_de_pixel(m, tmp_path):
    pendientes = [(1 / 3, (200, 50, 40)), (-1 / 7, (40, 90, 200)), (1 / 15, (40, 160, 70)), (-1 / 30, (230, 170, 30))]
    bordes = []

    def dibujar(dr, ss):
        for k, (s, color) in enumerate(pendientes):
            cx, cy = (k % 2) * 400, (k // 2) * 300
            tope = cy + 30.37 + 7.3 * k
            y0 = tope if s > 0 else tope - s * 340
            pol = [(cx + 40.0, y0), (cx + 380.0, y0 + s * 340), (cx + 380.0, cy + 280.0), (cx + 40.0, cy + 280.0)]
            dr.polygon([(x * ss, y * ss) for x, y in pol], fill=color)
            bordes.append(pol[:2])

    modelo = m.vectorizar(str(_imagen_suave(tmp_path, dibujar)), 60)
    curvas = _contornos_en_px(m, modelo, 800, 600)
    for (a, b), (s, _color) in zip(bordes, pendientes):
        largo = math.hypot(b[0] - a[0], b[1] - a[1])
        u = np.array([b[0] - a[0], b[1] - a[1]]) / largo
        tramos = []
        for pts in curvas:
            rel = pts - np.array(a)
            t, dist = rel @ u, rel @ np.array([-u[1], u[0]])
            dentro = np.flatnonzero((np.abs(dist) < 3) & (t > 12) & (t < largo - 12))     # sin las esquinas
            tramos += [pts[g] for g in np.split(dentro, np.flatnonzero(np.diff(dentro) > 1) + 1) if len(g) > 8]
        assert tramos, f"no hay borde con pendiente 1/{round(1 / abs(s))}"
        for pts in tramos:
            rel = pts - np.array(a)
            assert np.abs(rel @ np.array([-u[1], u[0]])).max() < 0.25, f"pendiente 1/{round(1 / abs(s))}"
            assert _cambios_de_curvatura(pts) == 0, f"pendiente 1/{round(1 / abs(s))}"


def test_borde_casi_vertical_apenas_curvo_sin_escalones(m, tmp_path):
    """Dos arcos de radio enorme (casi rectos: un escalón de 1 px cada 5 a 50 px): la escalera de los lados de
    píxel sobrevivía al suavizado y el ajuste la copiaba (1.3.5: 26 ondas y hasta 0,46 px de error)."""
    from scipy.spatial import cKDTree
    radio, ys = 2500.0, np.linspace(30, 570, 6000)
    centro = np.array([200.0 + radio, 300.0])
    arcos = [np.column_stack([centro[0] - np.sqrt(r ** 2 - (ys - 300.0) ** 2), ys]) for r in (radio - 150.0, radio)]

    def dibujar(dr, ss):
        for arco, color in zip(arcos, ((200, 50, 40), (40, 90, 200))):
            pol = [(40.0, 30.0), *map(tuple, arco[::10]), (40.0, 570.0)]
            dr.polygon([(x * ss, y * ss) for x, y in pol], fill=color)

    modelo = m.vectorizar(str(_imagen_suave(tmp_path, dibujar)), 60, calidad="ultra")
    assert modelo["diagnostico"]["regiones"] == 2
    # El borde color|color arrastra el sesgo de `colores._asignar` (~0,4 px): ahí solo se exige que no haya ondas.
    for arco, tope in zip(arcos, (0.25, 0.5)):
        arbol, vistos = cKDTree(arco), 0
        for pts in _contornos_en_px(m, modelo, 800, 600):
            dist = arbol.query(pts)[0]
            dentro = np.flatnonzero((dist < 2.5) & (pts[:, 1] > 110) & (pts[:, 1] < 490))      # lejos de las puntas
            for g in np.split(dentro, np.flatnonzero(np.diff(dentro) > 1) + 1):
                if len(g) > 30:
                    vistos += 1
                    assert dist[g].max() < tope
                    assert _cambios_de_curvatura(pts[g]) == 0
        assert vistos == 1


def test_elipse_de_dos_colores_sin_ondas(m, tmp_path):
    from scipy.spatial import cKDTree
    centro, ang = np.array([400.3, 300.2]), math.radians(25)
    elipses = [((330, 230), (30, 90, 160)), ((180, 110), (240, 200, 60))]
    verdad = []
    for (a, b), _color in elipses:
        q = np.linspace(0, 2 * math.pi, 60000, endpoint=False)
        verdad.append(cKDTree(np.column_stack([
            centro[0] + a * np.cos(q) * math.cos(ang) - b * np.sin(q) * math.sin(ang),
            centro[1] + a * np.cos(q) * math.sin(ang) + b * np.sin(q) * math.cos(ang)])))

    def dibujar(dr, ss):
        for (a, b), color in elipses:
            q = np.linspace(0, 2 * math.pi, 4000, endpoint=False)
            x = centro[0] + a * np.cos(q) * math.cos(ang) - b * np.sin(q) * math.sin(ang)
            y = centro[1] + a * np.cos(q) * math.sin(ang) + b * np.sin(q) * math.cos(ang)
            dr.polygon([(px * ss, py * ss) for px, py in zip(x, y)], fill=color)

    modelo = m.vectorizar(str(_imagen_suave(tmp_path, dibujar)), 60)
    assert modelo["diagnostico"]["regiones"] == 2 and len(modelo["contornos"]) == 2
    for pts, arbol in zip(_contornos_en_px(m, modelo, 800, 600), verdad):
        dist = arbol.query(pts)[0]
        assert np.median(dist) < 2 and dist.max() < 0.65 and np.sqrt((dist ** 2).mean()) < 0.2   # el píxel limita el máximo
        assert _cambios_de_curvatura(pts) == 0                                 # convexa de punta a punta: sin ondas


def test_sin_escalera_deja_la_recta_en_su_sitio_y_las_esquinas_reales_donde_estaban():
    from omnicad_plugin_trace_pro.red import sin_escalera
    # pendiente 1/10: corridas de 10 lados y un escalón de 1; los dos extremos quedan exactos
    camino = [(0, 0)]
    for _ in range(8):
        camino += [(camino[-1][0] + i, camino[-1][1]) for i in range(1, 11)]
        camino.append((camino[-1][0], camino[-1][1] + 1))
    pts, fijos = sin_escalera(np.array(camino), False)
    assert fijos == [] and (pts[0] == camino[0]).all() and (pts[-1] == camino[-1]).all()
    medio = pts[8:-8]                                        # lejos de los extremos
    assert np.abs(medio[:, 1] - (medio[:, 0] - 5) / 10).max() < 0.05
    # rectángulo de 20 x 12 (pixel art): los cuatro vértices siguen siendo esquinas exactas
    lazo = ([(i, 0) for i in range(20)] + [(20, j) for j in range(12)] + [(20 - i, 12) for i in range(20)]
            + [(0, 12 - j) for j in range(12)])
    pts, fijos = sin_escalera(np.array(lazo), True)
    assert len(fijos) == 4
    assert {tuple(pts[i]) for i in fijos} == {(0, 0), (20, 0), (20, 12), (0, 12)}
    # y el suavizado no las redondea: siguen exactas, y ningún punto se mueve más que el tope
    from omnicad_plugin_trace_pro.red import suavizar
    sal = suavizar(pts, 2.0, True, fijos, 0.35)
    assert len(sal) == len(pts) and {tuple(sal[i]) for i in fijos} == {tuple(pts[i]) for i in fijos}
    assert np.hypot(*(sal - pts).T).max() <= 0.35 + 1e-9


# ---- 1.3.7: partes finas y grano limpio --------------------------------------------------------------
def _escena_fina(tmp_path, ruido=0.0, mosaico=False):
    """Hoja naranja con un tallo negro de 2 px, 5 puntos negros de 5 px y una 'H' de trazos de 3 px sobre crema.
    Con `ruido` suma grano tipo JPEG (±ruido) al cielo gris y al naranja."""
    rng = np.random.default_rng(7)
    a = np.empty((400, 600, 3), np.uint8)
    a[:] = (245, 238, 215)
    a[60:200, 60:200] = (230, 120, 30)                       # hoja naranja
    a[200:320, 128:130] = (20, 20, 20)                       # tallo de 2 px
    yy, xx = np.mgrid[:400, :600]
    for k in range(5):                                        # puntos redondos de 4 px de diámetro
        a[(yy - 41.5) ** 2 + (xx - 301.5 - 30 * k) ** 2 <= 2.1 ** 2] = (20, 20, 20)
    a[100:140, 400:403] = (20, 20, 20)                        # H: dos palos y el travesaño
    a[100:140, 425:428] = (20, 20, 20)
    a[118:121, 400:428] = (20, 20, 20)
    a[250:380, 300:560] = (150, 150, 150)                     # zona gris que lleva el grano
    if mosaico:                                               # textura: parches de 6 px de un gris algo más claro
        for _ in range(60):
            y, x = rng.integers(255, 372), rng.integers(305, 552)
            a[y:y + 6, x:x + 6] = (190, 190, 190)
    if ruido:
        r = rng.normal(0, ruido, a.shape)
        a = np.clip(a.astype(float) + r, 0, 255).astype(np.uint8)
    ruta = tmp_path / "fina.png"
    Image.fromarray(a).save(ruta)
    return ruta


def _perfiles_reales(m, modelo, nombre):
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    from omnicad import api
    sesion = api.Sesion()
    assert api.llamar(sesion, "sketch_from_spec", {"plane": "XY", "entities": m.entidades_boceto(modelo),
                                                    "name": nombre})["ok"]
    return api.llamar(sesion, "get_sketch", {"sketch": nombre})["result"]["profiles"]


def test_partes_finas_sobreviven_como_regiones_propias_y_el_boceto_cierra(m, tmp_path):
    """Tallo de 2 px y una 'H' de trazos de 3 px: con la 1.3.6 se perdían (la apertura los borraba o
    `_asignar` los pintaba del color del vecino). Ahora cada uno es una región negra propia y el boceto
    real tiene un perfil por región. Los 5 puntos de 4 px (0,12 mm² cada uno) NO salen: un perfil de menos
    de 0,5 mm² no sirve en CAD y era la astilla que el boceto no cerraba."""
    modelo = m.vectorizar(str(_escena_fina(tmp_path)), 60.0)
    negras = sorted(r["area_mm2"] for r in modelo["regiones"] if r["relleno"] == "#141414")
    assert len(negras) == 2, negras                       # el tallo (2,4 mm²) y la H (3,1 mm²)
    assert negras[0] > 2.0, negras
    perfiles = _perfiles_reales(m, modelo, "Fina")
    assert len(perfiles) == len(modelo["regiones"])
    assert min(p["area"] for p in perfiles) >= 0.5


def test_grano_de_jpeg_no_crea_regiones_manchas(m, tmp_path):
    """Grano de ±14 niveles sobre zonas lisas: las zonas chicas aisladas y de color parecido al vecino se
    absorben. La escena con grano no puede tener más regiones que la misma escena limpia más un margen chico."""
    limpia = m.vectorizar(str(_escena_fina(tmp_path)), 60.0)
    sucia = m.vectorizar(str(_escena_fina(tmp_path, ruido=14.0, mosaico=True)), 60.0)
    assert len(sucia["regiones"]) <= len(limpia["regiones"]) + 3, (len(limpia["regiones"]), len(sucia["regiones"]))
    assert len(_perfiles_reales(m, sucia, "Grano")) == len(sucia["regiones"])


def test_cresta_devuelve_el_color_de_tinta_a_una_linea_fina():
    """Una línea de 2 px negra sobre crema: los píxeles de la línea que `_asignar` dejó con el color del
    vecino vuelven a su color crudo (hay mismo color a ambos lados del píxel a 2 px)."""
    from omnicad_plugin_trace_pro import colores
    et = np.zeros((14, 14), np.int64)           # todo crema (etiqueta 0)
    crudo = et.copy(); crudo[:, 6:8] = 1        # el color crudo dice «tinta» en una línea de 2 px
    centros = np.array([[245.0, 238.0, 215.0], [20.0, 20.0, 20.0]])
    sal = colores._cresta(et, crudo, centros)
    assert (sal[:, 6:8] == 1).all()
    assert (sal[:, :6] == 0).all() and (sal[:, 8:] == 0).all()


def test_cresta_ignora_los_pixeles_sueltos_que_romperian_la_apertura():
    """Píxeles de «tinta» sueltos dentro de una hoja (grano, una vena cortada): pintados, la apertura de la
    hoja ya no encuentra su cuadrado y la zona entera se perdía (la hoja blanca de `brave_QiPFM814`)."""
    from omnicad_plugin_trace_pro import colores
    et = np.zeros((20, 20), np.int64)
    crudo = et.copy(); crudo[3, 3] = crudo[9, 12] = crudo[15, 5] = 1      # tres píxeles sin vecinos
    centros = np.array([[245.0, 238.0, 215.0], [20.0, 20.0, 20.0]])
    assert (colores._cresta(et, crudo, centros) == 0).all()


def test_engrosar_solo_crece_sobre_el_color_que_tapaba_y_no_pisa_a_otra_parte_fina():
    """Dos trazos a 2 px uno del otro: al engrosar el primero, el segundo (otro color) no se toca, y el
    crecimiento se queda en el crema que lo tapaba (así no cierra los huecos de una 'H' ni se come regiones)."""
    from omnicad_plugin_trace_pro.red import _engrosar
    lab = np.zeros((9, 21), np.uint8)
    lab[:, 10] = 1                       # trazo A (etiqueta 1)
    lab[:, 12] = 2                       # trazo B (etiqueta 2), pegado a lo que alcanza A
    lab[:, 15:] = 3                      # una región de otro color al lado: tampoco se pisa
    fina = (lab == 1) | (lab == 2)
    radio = np.where(lab == 1, 2, 0).astype(np.int8)
    tapo = np.zeros(lab.shape, np.int16)
    sal, _fina = _engrosar(lab, fina, radio, tapo)
    assert (sal[:, 12] == 2).all() and (sal[:, 15:] == 3).all()
    assert (sal[:, 8:10] == 1).all() and (sal[:, 11] == 1).all()


def test_partes_finas_acepta_una_linea_que_no_llega_a_su_tinta_en_un_papel_con_textura():
    """Una línea de 3 px de lapicera (nunca llega al negro puro: el borde la mezcla) larga de 80 px sobre un papel
    rosa con textura (el fondo no es liso). Con las pruebas de la 1.3.7 a medias se perdía (boca del gato `51df`)."""
    from omnicad_plugin_trace_pro import red
    rng = np.random.default_rng(3)
    rgb = np.empty((120, 120, 3))
    rgb[:] = (250, 100, 155)
    rgb += rng.uniform(-30, 30, rgb.shape)                     # textura: el fondo está lejos de ser liso
    lab = np.zeros((120, 120), np.uint8)
    lab[20:100, 60:63] = 1
    rgb[20:100, 60:63] = (50, 30, 40)                          # a 57 del negro (9, 9, 6): no es «puro»
    centros = np.array([[250.0, 100.0, 155.0], [9.0, 9.0, 6.0]])
    abierta = red._abrir(lab, 5)
    fina, _radio, tapo = red.partes_finas(lab, abierta, centros, rgb, 5, 100)
    assert fina[30:90, 60:63].all() and (tapo[fina] == 0).all()


def test_partes_finas_descarta_lo_que_engrosado_no_llega_al_area_minima_y_respeta_el_presupuesto(monkeypatch):
    """Un punto de 3 px engrosado sigue siendo menos de 40 px: no es perfil. Y con muchos trazos el área fina
    total no pasa del presupuesto (en una lámina con cientos de trazos el trazado se duplicaba)."""
    from omnicad_plugin_trace_pro import red
    rgb = np.empty((400, 400, 3)); rgb[:] = (240, 240, 240)
    centros = np.array([[240.0, 240.0, 240.0], [10.0, 10.0, 10.0]])
    punto = np.zeros((400, 400), np.uint8)
    punto[200:203, 200:203] = 1
    trazos = np.zeros((400, 400), np.uint8)
    for k in range(40):                                        # 80 trazos de 2 px x 100 px
        trazos[8 + 9 * k:10 + 9 * k, 100:200] = 1
        trazos[8 + 9 * k:10 + 9 * k, 250:350] = 1

    def finas(lab, piso):
        rgb2 = rgb.copy(); rgb2[lab == 1] = (10, 10, 10)
        return red.partes_finas(lab, red._abrir(lab, 5), centros, rgb2, 5, piso)[0]
    assert finas(punto, 0).any()                               # sin piso de área, el punto entra
    assert not finas(punto, 40).any()
    tope = red.PRESUPUESTO_FINAS_PX
    con_tope = finas(trazos, 40).sum()
    monkeypatch.setattr(red, "PRESUPUESTO_FINAS_PX", 10 ** 9)
    sin_tope = finas(trazos, 40).sum()
    assert 0 < con_tope <= tope * 1.2 and con_tope < sin_tope, (con_tope, sin_tope)


def test_zonas_cruzadas_elige_la_region_mas_chica_que_usa_el_borde_que_se_cruza():
    """Un borde que sigue cortándose tras `reparar` deja un perfil de más (ef10: 140 perfiles, 139 regiones):
    se funde la zona más chica que lo usa."""
    from omnicad_plugin_trace_pro import motor
    moño = [{"tipo": "linea", "p1": [0, 0], "p2": [100, 100]}, {"tipo": "linea", "p1": [100, 100], "p2": [100, 0]},
            {"tipo": "linea", "p1": [100, 0], "p2": [0, 100]}, {"tipo": "linea", "p1": [0, 100], "p2": [0, 0]}]
    cuadro = [{"tipo": "linea", "p1": [500, 500], "p2": [900, 500]}, {"tipo": "linea", "p1": [900, 500], "p2": [900, 900]},
              {"tipo": "linea", "p1": [900, 900], "p2": [500, 900]}, {"tipo": "linea", "p1": [500, 900], "p2": [500, 500]}]
    bordes = [{"id": 0, "segmentos": moño}, {"id": 1, "segmentos": cuadro}]
    regiones = [{"zona": 7, "lazos": [[[0, True]]]}, {"zona": 8, "lazos": [[[1, True]]]}]
    assert motor._zonas_cruzadas(bordes, regiones) == [7]
    assert motor._zonas_cruzadas(bordes[1:], [{"zona": 8, "lazos": [[[0, True]]]}]) == []


def _mosaico_con_lineas(tmp_path):
    """Mosaico de 5 colores (celdas de 168 px) con líneas finas de tinta: de 1, 2 y 3 px sobre la unión de dos
    columnas, cruzando varias, dentro de una celda y tres rayas de 3 x 6 px (menos de 0,5 mm²: tienen que desaparecer)."""
    colores = [(240, 230, 200), (200, 40, 40), (40, 90, 190), (60, 160, 80), (240, 190, 40)]
    a = np.empty((672, 840, 3), np.uint8)
    for f in range(4):
        for c in range(5):
            a[f * 168:(f + 1) * 168, c * 168:(c + 1) * 168] = colores[(f * 2 + c * 3) % 5]
    tinta = (25, 25, 30)
    a[60:600, 335:337] = tinta                  # 2 px justo sobre la unión de dos columnas
    a[300:303, 30:810] = tinta                  # 3 px que cruza las columnas por dentro de una fila
    for y, x in ((80, 450), (400, 100), (560, 700)):
        a[y:y + 6, x:x + 3] = tinta             # rayas de 3 x 6 px: engrosadas siguen siendo menos de 0,5 mm²
    a[420:600, 570:571] = tinta                 # 1 px: no llega al ancho mínimo, se funde
    a[510:512, 60:300] = tinta                  # 2 px dentro de una celda
    ruta = tmp_path / "mosaico.png"
    Image.fromarray(a).save(ruta)
    return ruta


def test_mosaico_de_colores_con_lineas_finas_un_perfil_por_region_y_ninguno_chico(m, tmp_path):
    """Con las partes finas engrosadas pisando regiones vecinas y a medio cerrar, el boceto real tenía menos perfiles
    que regiones (10 de las 21 imágenes del banco). Un perfil por región, y ninguno de menos de 0,5 mm²."""
    modelo = m.vectorizar(str(_mosaico_con_lineas(tmp_path)), 60.0)
    perfiles = _perfiles_reales(m, modelo, "Mosaico")
    assert len(perfiles) == len(modelo["regiones"]), (len(perfiles), len(modelo["regiones"]))
    assert min(p["area"] for p in perfiles) >= 0.5
    assert len({r["relleno"] for r in modelo["regiones"]}) >= 5

# ----------------------------------------------------------------- 1.3.8 (revisión de código de la 1.3.7)

def _clon_o_salta():
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))


def _tamanos_de_la_previa(pkg, monkeypatch):
    """Tamaños de las imágenes que la previa le pasa al motor (para saber a cuánto la achicó)."""
    vistos = []
    original = pkg.motor.vectorizar_pil

    def espia(imagen, *a, **k):
        vistos.append(imagen.size)
        return original(imagen, *a, **k)

    monkeypatch.setattr(pkg.motor, "vectorizar_pil", espia)
    return vistos


def _vista_lista(pkg, valores):
    """La vista, esperando a que termine el hilo que decodifica una imagen grande que no es JPEG."""
    import time

    hasta = time.monotonic() + 20
    while True:
        dibujos = pkg._vista(valores, None)
        esperando = len(dibujos) == 1 and "imagen grande" in getattr(dibujos[0], "texto", "")
        if not esperando or time.monotonic() > hasta:
            return dibujos
        time.sleep(0.05)


def test_vista_png_grande_decodifica_una_vez(tmp_path):
    """Un PNG de 4000×3000 no se relee, ni se hashea, ni se decodifica en cada cambio de «Detalle»: la primera
    vista no pasa el tope del anfitrión (0,25 s) y las siguientes, con la miniatura ya hecha, tardan < 0,1 s."""
    import time

    _clon_o_salta()
    from omnicad.sdk_proceso import TOPE_VISTA
    pkg = _paquete_real()
    y, x = np.mgrid[0:3000, 0:4000]                          # degradé con grano: un PNG de ~20 MB, como una foto
    gris = 200 + 40 * np.sin(x / 300.0) + 30 * np.cos(y / 200.0) + np.random.default_rng(1).integers(-6, 7, (3000, 4000))
    img = Image.fromarray(np.dstack([np.clip(gris, 0, 255).astype(np.uint8)] * 3))
    dr = ImageDraw.Draw(img)
    for k in range(10):
        dr.ellipse([200 + 330 * k, 600, 450 + 330 * k, 2400], outline=(20, 20, 20), width=30)
    ruta = tmp_path / "grande.png"
    img.save(ruta, compress_level=1)
    base = {"imagen": str(ruta), "tipo": "automatico", "calidad": "alta", "ancho_final": "60 mm"}

    def hay_trazo(dibujos):
        return any(d.__class__.__name__ == "Polilinea" for d in dibujos)

    t = time.perf_counter()
    primera = pkg._vista({**base, "detalle": 50}, None)
    primera_s = time.perf_counter() - t
    assert primera_s < TOPE_VISTA, f"la primera vista tardó {primera_s:.3f} s"
    assert primera, "la primera vista no puede quedar vacía: o dibuja o dice «No disponible»"
    assert hay_trazo(_vista_lista(pkg, {**base, "detalle": 50})), "la miniatura nunca estuvo lista"
    for detalle in (10, 30, 70, 90):
        t = time.perf_counter()
        dibujos = pkg._vista({**base, "detalle": detalle}, None)
        siguiente_s = time.perf_counter() - t
        assert hay_trazo(dibujos)
        assert siguiente_s < 0.1, f"detalle {detalle}: {siguiente_s:.3f} s"


def test_vista_imagen_cambiada_se_vuelve_a_leer(tmp_path):
    """La clave de la caché es (ruta, fecha, tamaño): si se reemplaza el archivo, la previa cambia."""
    import os

    _clon_o_salta()
    pkg = _paquete_real()
    ruta = tmp_path / "cambia.png"
    lisa = Image.new("RGB", (200, 100), "white")
    lisa.save(ruta)
    base = {"imagen": str(ruta), "tipo": "automatico", "calidad": "alta", "detalle": 50, "ancho_final": 60.0}
    vacia = _vista_lista(pkg, base)
    ImageDraw.Draw(lisa).rectangle([20, 20, 120, 80], fill="black")
    lisa.save(ruta)
    os.utime(ruta, ns=(1_000_000_000_000_000_000, 1_000_000_000_000_000_000))
    llena = _vista_lista(pkg, base)
    assert not any(d.__class__.__name__ == "Polilinea" for d in vacia)
    assert any(d.__class__.__name__ == "Polilinea" for d in llena)


@pytest.mark.parametrize("colores", [("transparente", (0, 0, 0, 0), (0, 0, 0, 255)),
                                     ("rojo_verde", (0, 129, 0, 255), (255, 0, 0, 255))])
def test_vista_presupuesto_de_bordes_cuenta_alfa_y_color(tmp_path, monkeypatch, colores):
    """Líneas finas sobre transparente (convert("L") tiraba el alfa: 0 bordes) o rojo sobre verde de igual
    luminancia: la previa tiene que achicar la imagen igual que con negro sobre blanco."""
    _clon_o_salta()
    pkg = _paquete_real()
    nombre, fondo, tinta = colores
    img = Image.new("RGBA", (800, 600), fondo)
    dr = ImageDraw.Draw(img)
    for x in range(0, 800, 8):
        dr.line([(x, 0), (x, 600)], fill=tinta, width=2)
    for y in range(0, 600, 8):
        dr.line([(0, y), (800, y)], fill=tinta, width=2)
    ruta = tmp_path / f"{nombre}.png"
    img.save(ruta)
    vistos = _tamanos_de_la_previa(pkg, monkeypatch)
    _vista_lista(pkg, {"imagen": str(ruta), "tipo": "automatico", "calidad": "rapida", "detalle": 50,
                       "ancho_final": 60.0})
    assert vistos and max(vistos[0]) < 400, vistos


def test_logo_blanco_sobre_transparente_se_traza(m, tmp_path):
    """Luminancia plana (todo blanco) pero el alfa dibuja el logo: la tinta es la opacidad."""
    img = Image.new("RGBA", (400, 300), (255, 255, 255, 0))
    ImageDraw.Draw(img).ellipse([100, 50, 300, 250], fill=(255, 255, 255, 255))
    ruta = tmp_path / "logo_blanco.png"
    img.save(ruta)
    modelo = _vieja(m, str(ruta), 40.0)
    (contorno,) = modelo["contornos"]
    esperado = math.pi * (100 * 40.0 / 400) ** 2
    assert contorno["area_mm2"] == pytest.approx(esperado, rel=0.03)


def test_rojo_sobre_verde_de_igual_luminancia_se_traza(m, tmp_path):
    """Rojo (255,0,0) sobre verde (0,128,0): misma luminancia (76), distinto color: la tinta es la distancia al borde."""
    img = Image.new("RGB", (400, 300), (0, 128, 0))
    ImageDraw.Draw(img).ellipse([100, 50, 300, 250], fill=(255, 0, 0))
    ruta = tmp_path / "rojo_verde.png"
    img.save(ruta)
    modelo = _vieja(m, str(ruta), 40.0)
    (contorno,) = modelo["contornos"]
    assert contorno["area_mm2"] == pytest.approx(math.pi * (100 * 40.0 / 400) ** 2, rel=0.03)


def test_tres_colores_de_igual_luminancia_no_son_nada_visible(m, tmp_path):
    """El chequeo de «nada visible» es del camino de tinta: con 3 colores manda el mapa de colores."""
    img = Image.new("RGB", (400, 300), (255, 0, 0))
    dr = ImageDraw.Draw(img)
    dr.rectangle([0, 100, 399, 199], fill=(0, 130, 0))
    dr.rectangle([0, 200, 399, 299], fill=(0, 80, 255))
    ruta = tmp_path / "tres.png"
    img.save(ruta)
    modelo = m.vectorizar(str(ruta), 40.0)
    assert modelo["diagnostico"]["regiones"] >= 2


def test_imagen_sin_nada_visible_sigue_rechazada(m, tmp_path):
    ruta = tmp_path / "lisa.png"
    Image.new("RGB", (100, 80), (0, 128, 0)).save(ruta)
    with pytest.raises(m.ErrorTrazado, match="visible"):
        m.vectorizar(str(ruta), 60)


def test_foto_con_orientacion_exif_se_endereza(m, tmp_path, monkeypatch):
    """Una foto de celular guarda los píxeles de costado y lo dice el EXIF (Orientation 6): se traza derecha."""
    _clon_o_salta()
    pkg = _paquete_real()
    img = Image.new("RGB", (300, 200), "white")
    ImageDraw.Draw(img).rectangle([20, 20, 140, 80], fill="black")
    exif = Image.Exif()
    exif[0x0112] = 6
    ruta = tmp_path / "foto.jpg"
    img.save(ruta, quality=95, exif=exif.tobytes())
    assert m.vectorizar(str(ruta), 60.0)["imagen_px"] == [200, 300]
    vistos = _tamanos_de_la_previa(pkg, monkeypatch)
    pkg._vista({"imagen": str(ruta), "tipo": "automatico", "calidad": "alta", "detalle": 50,
                "ancho_final": 60.0}, None)
    assert vistos == [(200, 300)]


def test_manchas_con_mas_de_46340_zonas_no_desborda():
    """`a * n + b` en int32 se pasa de 2**31 con 46 341 zonas o más: los vecinos salían cambiados."""
    from omnicad_plugin_trace_pro.red import _manchas

    n = 50_000
    zonas = np.arange(n, dtype=np.int32).reshape(1, n)
    lab = np.zeros((1, n), dtype=np.int32)
    chica = _manchas(zonas, lab, np.zeros((1, 3)), 2)         # todas de 1 píxel y del mismo color que su vecina
    assert chica.shape == (n,) and chica.all()


def test_gota_con_una_sola_punta_la_conserva(m, tmp_path):
    """Un contorno cerrado con UNA esquina (la punta de una gota) se quedaba sin esquinas y se redondeaba
    en una spline cerrada: ahora son rectas que se encuentran en la punta y un arco."""
    S, W, r = 4, 800, 150
    cx, cy, ty = 400 * S, 520 * S, 120 * S
    th = math.acos(r * S / (cy - ty))
    pts = [(cx, ty)] + [(cx + r * S * math.sin(a), cy - r * S * math.cos(a))
                        for a in np.linspace(th, 2 * math.pi - th, 600)]
    img = Image.new("L", (W * S, W * S), 255)
    ImageDraw.Draw(img).polygon(pts, fill=0)
    ruta = tmp_path / "gota.png"
    img.resize((W, W), Image.LANCZOS).save(ruta)
    modelo = _vieja(m, str(ruta), 80.0, calidad="ultra", detalle=60)
    (contorno,) = modelo["contornos"]
    segs = contorno["segmentos"]
    assert "spline_cerrada" not in {s["tipo"] for s in segs}, [s["tipo"] for s in segs]
    punta = (40.0, (W - 120) * 80.0 / W)
    rectas_en_la_punta = [s for s in segs if s["tipo"] == "linea"
                          and min(math.dist(s["p1"], punta), math.dist(s["p2"], punta)) < 0.4]
    assert len(rectas_en_la_punta) >= 2, segs


def test_archivo_png_que_por_dentro_es_eps_no_se_abre(m, tmp_path):
    """Pillow abriría un EPS (y pediría Ghostscript) aunque se llame .png: solo se abren los formatos de la lista."""
    ruta = tmp_path / "falso.png"
    ruta.write_bytes(b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 100 100\n0 0 100 100 rectfill\nshowpage\n")
    with pytest.raises(m.ErrorTrazado, match="Formato no reconocido") as exc:
        m.vectorizar(str(ruta), 60)
    assert "\n" not in str(exc.value) and "PNG" in exc.value.detalle


def test_vista_de_formato_no_admitido_avisa_en_un_renglon(tmp_path):
    _clon_o_salta()
    from omnicad.sdk_vista import primitivas
    pkg = _paquete_real()
    ruta = tmp_path / "falso.png"
    ruta.write_bytes(b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 100 100\n0 0 100 100 rectfill\nshowpage\n")
    dibujos = _vista_lista(pkg, {"imagen": str(ruta), "tipo": "automatico", "calidad": "alta", "detalle": 50,
                                 "ancho_final": 60.0})
    primitivas(dibujos)
    assert "formato no admitido" in dibujos[0].texto


# ----------------------------------------------------------------- 1.3.9 (trazos finos y texto chico)
_CREMA, _NARANJA, _NEGRO = (245.0, 222.0, 180.0), (229.0, 155.0, 31.0), (8.0, 6.0, 6.0)


def _con_ruido_de_degrade(lab, centros, sucio):
    """RGB de `lab` con el color de su paleta; en las etiquetas `sucio` la mitad de los píxeles (damero) se
    corre 30 niveles por canal (un degradé, el grano de un JPEG): quedan a más de 24 de su centro."""
    yy, xx = np.indices(lab.shape)
    rgb = centros[lab].astype(np.float32)
    rgb[np.isin(lab, sucio) & ((yy + xx) % 2 == 0)] += 30.0
    return rgb


def test_trazo_curvo_largo_se_rescata_aunque_el_fondo_no_sea_liso():
    """El contorno negro de 3 px de una estrella sobre un naranja con degradé: la apertura lo quita entero y
    el «fondo limpio» lo rechazaba porque medía el trazo por su caja (41 px, menos de 50) y no por su
    recorrido (un aro de 120 px). Ahora el aro vuelve como zona propia."""
    from omnicad_plugin_trace_pro import red
    yy, xx = np.indices((64, 64))
    r = np.hypot(yy - 31.5, xx - 31.5)
    lab = np.zeros((64, 64), np.uint8)
    lab[r <= 20] = 2
    lab[r <= 17] = 1
    centros = np.array([_CREMA, _NARANJA, _NEGRO], np.float32)
    rgb = _con_ruido_de_degrade(lab, centros, [0, 1])
    zonas, _afuera = red.zonas_conexas(lab, 0, True, 75.0, 5, centros, rgb)
    z = zonas[1:-1, 1:-1]
    aro = z[(r > 17.5) & (r <= 19.5)]
    assert len(set(aro.tolist())) == 1, "el aro tiene que ser UNA zona"
    assert aro[0] not in (z[0, 0], z[32, 32]), "y distinta del afuera y del disco"


def test_trazo_pegado_a_una_zona_de_su_color_no_se_mide_como_perfil_suelto():
    """Un hilo negro de 3 px pegado a un rectángulo negro: ya engrosado da 115 px² (menos del mínimo de 150),
    pero no es un perfil nuevo: se suma a la zona negra a la que está pegado. La 1.3.8 lo perdía por área."""
    from omnicad_plugin_trace_pro import red
    lab = np.zeros((70, 90), np.uint8)
    lab[20:41, 10:41] = 1                     # rectángulo negro de 21 × 31
    lab[29:32, 41:63] = 1                     # el hilo: 3 × 22 px
    lab[2:8, 70:84] = 2                       # un tercer color, lejos
    centros = np.array([_CREMA, _NEGRO, _NARANJA], np.float32)
    rgb = centros[lab].astype(np.float32)
    zonas, _afuera = red.zonas_conexas(lab, 0, True, 150.0, 5, centros, rgb)
    z = zonas[1:-1, 1:-1]
    assert (z == z[30, 20]).sum() >= 651 + 30, (z == z[30, 20]).sum()      # el rectángulo (651) más buena parte del hilo


def _barras(ancho, hueco, n=8):
    """Barras negras de `ancho` px, `hueco` px entre ellas, 24 de alto, sobre crema, más un bloque naranja:
    las letras de un texto chico a 736 px de ancho (0,08 mm por píxel)."""
    img = Image.new("RGB", (736, 200), (245, 222, 180))
    dr = ImageDraw.Draw(img)
    dr.rectangle([40, 20, 160, 80], fill=(229, 155, 31))
    x = 200
    for _ in range(n):
        dr.rectangle([x, 100, x + ancho - 1, 124], fill=(8, 6, 6))
        x += ancho + hueco
    return img.filter(ImageFilter.GaussianBlur(0.7))


def test_letras_de_5_px_con_huecos_de_3_px_quedan_separadas(m, tmp_path):
    """Con la apertura de 5 px las barras de 5 px y sus huecos de 3 px se fundían en un solo bloque gris: el
    ancho mínimo era 2 tolerancias MÁS un píxel, y 2 tolerancias (0,2 mm = 2,5 px) ya alcanzan."""
    ruta = tmp_path / "barras.png"
    _barras(5, 3).save(ruta)
    modelo = m.vectorizar(str(ruta), 60.0)
    oscuras = [r for r in modelo["regiones"] if sum(int(r["relleno"][i:i + 2], 16) for i in (1, 3, 5)) < 150]
    assert len(oscuras) == 8, [r["relleno"] for r in modelo["regiones"]]


def test_relleno_de_una_zona_ignora_los_pixeles_que_la_apertura_le_fundio():
    """Una zona negra a la que la apertura le fundió 4 píxeles de crema no se pinta de gris: el relleno es el
    promedio de los píxeles que de origen son de su color (el texto salía marrón grisáceo, #453d38)."""
    from omnicad_plugin_trace_pro import red
    zonas = np.zeros((12, 12), np.int32)
    zonas[2:10, 2:10] = 1
    rgb = np.zeros((10, 10, 3), np.float32)
    rgb[:] = _NEGRO
    etiquetas = np.ones((10, 10), np.int16)
    rgb[0, :4] = _CREMA                        # 4 píxeles de crema dentro de la zona negra
    etiquetas[0, :4] = 0
    cadenas = red.cadenas_de_bordes(zonas, 1.0, 12)
    (reg,) = red.armar_regiones(cadenas, zonas, rgb, 0, etiquetas)
    assert reg["relleno"] == "#080606", reg["relleno"]


def _union_de_trazo_fino(tipo_anterior):
    """Un segmento largo y otro de 0,4 mm que parte de su final: el crudo del corto apunta a otra parte, de modo que
    la unión «ajustada» (intersección o tangente) cae a 0,4–0,5 mm de donde estaba."""
    from omnicad_plugin_trace_pro import ajuste
    from omnicad_plugin_trace_pro.base import Umbrales
    umb = Umbrales.desde_tol(0.1)
    if tipo_anterior == "linea":
        largo = {"tipo": "linea", "p1": [0.0, 0.0], "p2": [10.0, 0.0]}
        crudo_largo = np.column_stack([np.linspace(0.0, 10.0, 11), np.zeros(11)])
        corto = {"tipo": "linea", "p1": [10.0, 0.0], "p2": [10.4, 0.04]}
        crudo_corto = np.array([[10.0, 0.02], [10.2, 0.03], [10.4, 0.04]])
    else:
        largo = {"tipo": "arco", "centro": [0.0, 0.0], "radio": 10.0, "p1": [9.8, -2.0], "p2": [10.0, 0.0], "barrido": 11.5}
        crudo_largo = None
        corto = {"tipo": "linea", "p1": [10.0, 0.0], "p2": [10.05, 0.4]}
        crudo_corto = np.array([[10.0, 0.0], [10.025, 0.2], [10.05, 0.4]])
    ajuste._rectificar([(largo, crudo_largo), (corto, crudo_corto)], umb, cerrado=False)
    return largo, corto


@pytest.mark.parametrize("tipo_anterior", ["linea", "arco"])
def test_union_de_un_trazo_fino_no_se_corre_mas_de_la_mitad_de_su_segmento_corto(m, tipo_anterior):
    """La espina de `c98e` (1.3.9): la intersección de dos rectas casi paralelas, o la tangente de un arco, cae lejos
    de los datos en la punta de un trazo fino y la alarga hasta 1,4 mm (el tope era de 1,5 y 3 mm). Una unión no se
    corre más que la mitad del más corto de sus dos segmentos."""
    largo, corto = _union_de_trazo_fino(tipo_anterior)
    assert largo["p2"] == [10.0, 0.0] and corto["p1"] == [10.0, 0.0], (largo["p2"], corto["p1"])


def test_hendija_de_8_px_entre_letras_vuelve_como_trazo():
    """La rendija de 2 px × 8 px entre dos letras (la 'l' y la 'c' de «@valcarriart») la cierra la apertura; en la 1.3.9
    solo volvía si medía 10 px o más y 3 veces su ancho, y las letras salían fundidas en una masa."""
    from omnicad_plugin_trace_pro import red
    lab = np.zeros((60, 60), np.uint8)
    lab[20:50, 15:45] = 1                                      # el bloque negro
    lab[20:28, 29:31] = 0                                      # la rendija: 8 px de hondo, 2 de ancho, abierta arriba
    centros = np.array([[240.0, 240.0, 240.0], [10.0, 10.0, 10.0]])
    rgb = centros[lab].astype(float)
    fina = red.partes_finas(lab, red._abrir(lab, 5), centros, rgb, 5, 20)[0]
    assert fina[20:28, 29:31].all(), int(fina.sum())


def test_circ_ok_descarta_por_desvio_antes_de_medir_el_barrido(monkeypatch):
    """El crecimiento voraz prueba miles de arcos por imagen y casi todos se pasan de tolerancia: lo caro (barrido,
    ángulos, huecos) se calcula solo para el que ya entró. Sin esto la 1.3.9 tardaba 1,2 veces lo que la 1.3.8."""
    from omnicad_plugin_trace_pro import ajuste
    from omnicad_plugin_trace_pro.base import Umbrales
    umb = Umbrales.desde_tol(0.1)
    t = np.linspace(0.0, math.pi, 40)
    ondulada = np.column_stack([10 * np.cos(t), 10 * np.sin(t) + 0.8 * np.sin(5 * t)])
    sano = np.column_stack([10 * np.cos(t), 10 * np.sin(t)])

    def no_debe(*_a, **_k):
        raise AssertionError("se midió el barrido de un ajuste que ya se pasó de tolerancia")
    arco = ajuste._circ_ok(sano, umb)
    assert arco and abs(arco["radio"] - 10.0) < 1e-6 and abs(arco["barrido"] - 180.0) < 1e-3
    monkeypatch.setattr(ajuste, "_barrido", no_debe)
    assert ajuste._circ_ok(ondulada, umb) is None


def test_ajustar_circulo_sin_cobertura_da_el_mismo_ajuste_y_no_la_calcula():
    from omnicad_plugin_trace_pro import ajuste
    t = np.linspace(0.0, 4.0, 60)
    pts = np.column_stack([3 + 7 * np.cos(t), -2 + 7 * np.sin(t)])
    completo = ajuste._ajustar_circulo(pts)
    parcial = ajuste._ajustar_circulo(pts, cobertura=False)
    assert completo[:3] == parcial[:3] and parcial[3] == 0.0 and 200 < completo[3] < 260, (completo, parcial)


# ----------------------------------------------------------------- 1.3.11 (revisión de código de la 1.3.10)

def test_equilibrar_no_inserta_dos_veces_el_mismo_punto():
    """a0e9 (1.3.10): el punto de la cadena se comparaba SIN redondear contra vecinos ya redondeados a 5 decimales, el
    corte de 1e-6 no saltaba y se insertaban 40 copias; el boceto real perdía el perfil de esa región (90 y 89)."""
    from omnicad_plugin_trace_pro import ajuste
    crudo = np.array([[0.50500349, 0.0]])            # redondeado a 5 decimales cae a 3,5e-6 de sí mismo
    sal = ajuste.equilibrar([[0.0, 0.0], [0.01, 0.0], [1.0, 0.0]], crudo)
    assert all(math.dist(a, b) > 1e-6 for a, b in itertools.pairwise(sal)), sal
    assert len(sal) <= 4, sal


def test_regiones_bajo_minimo_es_cero_en_el_banco_chico(m, tmp_path):
    """La última ronda de `_vectorizar_color` deja pasar lo que quedó bajo el área mínima: el diagnóstico lo cuenta y en
    las imágenes chicas del banco tiene que ser 0."""
    for ruta in (_bandera(tmp_path), _estrella_de_puntas_finas(tmp_path), _mosaico_con_lineas(tmp_path)):
        diag = m.vectorizar(str(ruta), 60.0)["diagnostico"]
        assert diag["regiones_bajo_minimo"] == 0, (ruta.name, diag["regiones_bajo_minimo"])


def test_suavizar_false_llega_a_la_ruta_de_color(m, tmp_path, monkeypatch):
    """La previa pide `suavizar=False`: con 3 o más colores tampoco tiene que suavizar los bordes (sigma 0)."""
    from omnicad_plugin_trace_pro import motor
    sigmas = []
    original = motor.suavizar

    def espia(pts, sigma, *a, **k):
        sigmas.append(sigma)
        return original(pts, sigma, *a, **k)

    monkeypatch.setattr(motor, "suavizar", espia)
    img = Image.open(_bandera(tmp_path))
    m.vectorizar_pil(img, 60.0, suavizar=False, solo_contornos=True)
    assert sigmas and set(sigmas) == {0.0}, set(sigmas)
    sigmas.clear()
    m.vectorizar_pil(img, 60.0, suavizar=True, solo_contornos=True)
    assert sigmas and min(sigmas) > 0, set(sigmas)


def test_vista_un_lazo_que_no_entra_en_el_presupuesto_no_corta_a_los_siguientes(tmp_path, monkeypatch):
    """Pasados los 19 000 puntos, el `break` tiraba también los lazos chicos que sí entraban."""
    _clon_o_salta()
    pkg = _paquete_real()
    t = np.linspace(0.0, 2 * math.pi, 2000)
    grande = np.column_stack([10 * np.cos(t), 10 * np.sin(t)])
    chico = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 0.0]])
    monkeypatch.setattr(pkg.motor, "vectorizar_pil", lambda *a, **k: [grande] * 10 + [chico])
    ruta = tmp_path / "a.png"
    Image.new("RGB", (40, 40), "white").save(ruta)
    pkg._CACHE_VISTA.clear()
    dibujos = pkg._vista({"imagen": str(ruta), "ancho_final": "60 mm"}, None)
    assert len(dibujos) == 10, len(dibujos)          # 9 grandes (18 000 puntos) + el chico; el décimo grande no entra


def test_guardar_svg_exige_la_extension_svg(m, tmp_path):
    modelo = m.vectorizar(str(_sintetica(tmp_path)), 60)
    for nombre in ("dibujo", "dibujo.txt", "dibujo.png"):
        with pytest.raises(m.ErrorTrazado, match=r"\.svg") as exc:
            m.guardar_svg(modelo, str(tmp_path / nombre))
        assert "\n" not in str(exc.value)
        assert not (tmp_path / nombre).exists()          # no escribió nada
    assert m.guardar_svg(modelo, str(tmp_path / "ok.SVG"))["regiones"] >= 1


def test_zonas_conexas_con_todo_chico_deja_el_marco_y_no_indices_sin_definir():
    """Si cada zona del interior es chica no queda adónde fundirla: el EDT no define índices (daba -1 y 0, según la
    versión de scipy). Queda todo del color del marco."""
    from omnicad_plugin_trace_pro import red
    zonas, afuera = red.zonas_conexas(np.ones((3, 3), np.int32), 0, False, 12.0)
    assert len(np.unique(zonas)) == 1 and zonas[0, 0] == afuera


def test_progreso_del_camino_de_tinta_avisa_dentro_del_trabajo(m, tmp_path):
    avisos = []
    modelo = m.vectorizar(str(_sintetica(tmp_path)), 60, progreso=lambda f, t: avisos.append((f, t)))
    contornos = [t for _f, t in avisos if t.startswith("Trazando contorno")]
    assert len(contornos) == len(modelo["contornos"]) and contornos[-1].startswith(f"Trazando contorno {len(contornos)} de")
    assert [f for f, _t in avisos] == sorted(f for f, _t in avisos) and avisos[-1][0] == 1.0


def test_rectificar_si_corre_una_union_chica_dentro_del_tope():
    """Contrapartida de la prueba de la espina: dos rectas largas cuyo cruce ajustado cae a 0,05 mm de la unión SÍ la
    mueven (si `_rectificar` dejara de mover uniones, la prueba de la espina pasaría igual)."""
    from omnicad_plugin_trace_pro import ajuste
    from omnicad_plugin_trace_pro.base import Umbrales
    umb = Umbrales.desde_tol(0.1)
    a = {"tipo": "linea", "p1": [0.0, 0.0], "p2": [10.0, 0.0]}
    b = {"tipo": "linea", "p1": [10.0, 0.0], "p2": [10.0, 10.0]}
    crudo_a = np.column_stack([np.linspace(0.0, 10.0, 11), np.zeros(11)])
    crudo_b = np.column_stack([np.full(11, 10.05), np.linspace(0.0, 10.0, 11)])
    ajuste._rectificar([(a, crudo_a), (b, crudo_b)], umb, cerrado=False)
    assert a["p2"] == b["p1"] and a["p2"] == pytest.approx([10.05, 0.0], abs=1e-3), (a["p2"], b["p1"])


def test_circ_ok_rechaza_un_arco_con_un_hueco_de_mas_de_50_grados():
    """`hueco_arco` está en grados pero se comparaba con radianes (siempre menor): un arco con un salto de 80° entre dos
    puntos seguidos, que un círculo ajusta perfecto, entraba igual. Con el hueco parejo sigue entrando."""
    from omnicad_plugin_trace_pro import ajuste
    from omnicad_plugin_trace_pro.base import Umbrales
    umb = Umbrales.desde_tol(0.1)

    def sobre_circulo(grados):
        a = np.radians(grados)
        return np.column_stack([10 * np.cos(a), 10 * np.sin(a)])
    con_hueco = sobre_circulo([0, 10, 20, 100, 110, 120])
    parejo = sobre_circulo([0, 20, 40, 60, 80, 100, 120])
    assert ajuste._circ_ok(con_hueco, umb) is None
    arco = ajuste._circ_ok(parejo, umb)
    assert arco and abs(arco["radio"] - 10.0) < 1e-6 and abs(arco["barrido"] - 120.0) < 1e-3


def test_ambos_con_destino_sin_svg_falla_antes_de_crear_el_boceto():
    """Con «ambos» el boceto se creaba y recién después `guardar_svg` rechazaba la extensión: quedaba un boceto sin
    SVG y un error. Ahora el chequeo va con el del destino vacío, antes de trazar (la sesión ni se toca)."""
    pkg = _paquete_real()
    for salida in ("svg", "ambos"):
        with pytest.raises(ValueError, match=r"\.svg"):
            pkg.trace_pro(None, {"salida": salida, "destino": "dibujo.txt", "imagen": "no_importa.png"})


def test_partes_finas_engrosa_hasta_el_ancho_fino_que_pide_el_motor():
    """`ancho_min` se fuerza impar y `ancho_min - 1` quedaba una unidad corto de las 2 tolerancias cuando su techo ya era
    impar (c98e: 2,45 px pedidos, 2 de ancho). Con `ancho_fino` el motor pide el techo exacto; sin él rige `ancho_min - 1`."""
    from omnicad_plugin_trace_pro import red
    rgb = np.empty((120, 120, 3))
    rgb[:] = (250, 240, 220)
    lab = np.zeros((120, 120), np.uint8)
    lab[20:100, 60:63] = 1
    rgb[20:100, 60:63] = (9, 9, 6)
    centros = np.array([[250.0, 240.0, 220.0], [9.0, 9.0, 6.0]])
    abierta = red._abrir(lab, 5)
    _f, radio_viejo, _t = red.partes_finas(lab, abierta, centros, rgb, 5, 20)
    _f, radio_nuevo, _t = red.partes_finas(lab, abierta, centros, rgb, 5, 20, ancho_fino=5)
    assert radio_viejo[50, 60] == 0 and radio_nuevo[50, 60] == 1, (radio_viejo[50, 60], radio_nuevo[50, 60])


def test_el_motor_pide_el_techo_de_dos_tolerancias_sin_forzar_impar(m, monkeypatch, tmp_path):
    """Con 2*tol/escala = 2,45 el techo es 3 (impar: la apertura usa 3 y el engrosado ya pedía 2): tiene que pedir 3."""
    visto = []
    original = m.zonas_conexas

    def espia(*a, **k):
        visto.append((a[4], k.get("ancho_fino", a[8] if len(a) > 8 else None)))
        return original(*a, **k)
    monkeypatch.setattr(m, "zonas_conexas", espia)
    m.vectorizar(str(_bandera(tmp_path)), 60.0)
    assert visto, "no pasó por zonas_conexas"
    ancho_min, ancho_fino = visto[0]
    assert ancho_fino is not None and ancho_fino >= 1, visto
    assert ancho_min % 2 == 1 and ancho_min - ancho_fino in (0, 1), visto   # la apertura sigue impar: techo o techo + 1



def _tinta_y_fondo():
    """Paleta de prueba: crema (el fondo), negro y naranja, y una escena de color plano para cada etiqueta."""
    centros = np.array([[244.0, 221.0, 180.0], [8.0, 6.0, 6.0], [229.0, 155.0, 31.0]])

    def escena(lab):
        rgb = np.empty(lab.shape + (3,))
        for i, color in enumerate(centros):
            rgb[lab == i] = color
        return rgb
    return centros, escena


def test_cercanos_pasa_a_tinta_el_pixel_de_cruce_que_el_reparto_dejo_en_el_fondo():
    """Un trazo de 2 px no tiene pixeles planos de su tinta: donde dos trazos se cruzan el reparto por anillos dejaba
    el hueco en crema y el contorno negro de una estrella chica quedaba en pedazos (c98e). Un pixel casi negro que
    tiene tinta a 2 px o menos es negro; uno sin tinta cerca, no; y nunca se aclara un pixel de tinta."""
    from omnicad_plugin_trace_pro import colores
    centros, escena = _tinta_y_fondo()
    et = np.zeros((12, 12), np.int64)
    et[3:5, 0:3] = 1                                    # un trazo negro que llega hasta la columna 2
    crudo = et.copy()
    rgb = escena(et)
    crudo[3, 3] = 1                                     # el de al lado del trazo: casi negro, pero quedo crema
    rgb[3, 3] = (30, 25, 10)
    crudo[9, 9] = 1                                     # el suelto, sin tinta a 2 px: es grano
    rgb[9, 9] = (30, 25, 10)
    et2 = et.copy()
    et2[3:5, 6:9] = 1                                   # tinta que el crudo dice que es crema (se aclararia)
    crudo[3:5, 6:9] = 0
    rgb[3:5, 6:9] = centros[0]
    sal = colores._cercanos(et2, crudo, rgb, centros)
    assert sal[3, 3] == 1, "el pixel de cruce tenia que pasar a tinta"
    assert sal[9, 9] == 0, "un pixel suelto sin tinta cerca no se toca"
    assert (sal[3:5, 6:9] == 1).all(), "nunca se aclara un pixel de tinta"


def test_un_puente_diagonal_de_2_px_entre_dos_manchas_queda_unido():
    """La apertura 3x3 corta un trazo diagonal de 2 px en piezas de 3 a 12 px que `partes_finas` descartaba una a
    una (area o ancho bajo el minimo): el contorno de la estrella chica quedaba abierto. Una pieza que une dos zonas
    de su mismo color es un puente y se rescata."""
    from omnicad_plugin_trace_pro import red
    centros, escena = _tinta_y_fondo()
    lab = np.zeros((80, 80), np.uint8)
    lab[20:40, 10:30] = 1
    lab[44:64, 34:54] = 1
    for k in range(5):                                  # diagonal de 2 px de grueso entre (39,29) y (44,34)
        lab[39 + k:41 + k, 29 + k:30 + k + 1] = 1
    zonas, afuera = red.zonas_conexas(lab.astype(np.int32), 0, True, 75, 3, centros, escena(lab), 0, 3)
    tinta = set(zonas[1:-1, 1:-1][lab == 1].tolist()) - {afuera}
    assert len(tinta) == 1, f"el puente tenia que unir las dos manchas, quedaron {len(tinta)} zonas"


def test_un_punto_chico_dentro_de_una_mancha_oscura_queda_como_agujero():
    """El punto rosa de un aro negro (3 o 4 elipses de menos de 0,5 mm2 en el hongo de c98e) se fundia con el negro y
    salia una mancha llena. Un claro encerrado por una sola zona mas oscura, chico pero con cuerpo, queda como
    agujero (se junta con el afuera); uno mas oscuro que lo que lo rodea, o cuya zona quedaria bajo el minimo sin el
    agujero, se funde como siempre."""
    from omnicad_plugin_trace_pro import red
    centros, escena = _tinta_y_fondo()
    lab = np.zeros((80, 80), np.uint8)
    lab[10:70, 10:70] = 1
    lab[36:42, 36:43] = 2                               # 42 px de naranja dentro del negro (minimo 75 px)
    zonas, afuera = red.zonas_conexas(lab.astype(np.int32), 0, True, 75, 3, centros, escena(lab), 0, 3)
    assert zonas[1 + 38, 1 + 38] == afuera and zonas[1 + 20, 1 + 20] != afuera
    lab2 = np.zeros((80, 80), np.uint8)                 # al reves: un punto negro (mas oscuro) dentro del naranja
    lab2[10:70, 10:70] = 2
    lab2[36:42, 36:43] = 1
    zonas, afuera = red.zonas_conexas(lab2.astype(np.int32), 0, True, 75, 3, centros, escena(lab2), 0, 3)
    assert zonas[1 + 38, 1 + 38] == zonas[1 + 20, 1 + 20] != afuera, "lo mas oscuro que lo que lo rodea se funde"
    lab3 = np.zeros((80, 80), np.uint8)                 # 91 px de negro alrededor: no alcanza al minimo con margen
    lab3[10:20, 10:20] = 1
    lab3[13:16, 13:16] = 2
    zonas, afuera = red.zonas_conexas(lab3.astype(np.int32), 0, True, 75, 3, centros, escena(lab3), 0, 3)
    assert zonas[1 + 14, 1 + 14] == zonas[1 + 11, 1 + 11], "sin cuerpo en la zona que lo rodea no hay agujero"


def test_el_punto_chico_de_un_aro_sale_como_agujero_del_aro_en_el_motor(m, tmp_path):
    """De punta a punta (el hongo de c98e): una mancha negra con un punto rosa de 0,4 mm2 adentro, sobre un disco
    celeste. El aro negro tiene que traer el agujero (2 lazos) y no salir como mancha llena."""
    img = Image.new("RGB", (600, 600), (244, 221, 180))
    dr = ImageDraw.Draw(img)
    dr.ellipse([100, 100, 500, 500], fill=(78, 188, 187), outline=(8, 6, 6), width=6)
    dr.ellipse([280, 280, 326, 320], fill=(8, 6, 6))
    dr.ellipse([299, 296, 306, 302], fill=(239, 142, 167))
    ruta = tmp_path / "hongo.png"
    img.save(ruta)
    modelo = _vieja(m, str(ruta), 60.0)
    chica = [r for r in modelo["regiones"] if r["relleno"] == "#080606" and r["area_mm2"] < 30]
    assert len(chica) == 1 and len(chica[0]["lazos"]) == 2, [(r["relleno"], r["area_mm2"], len(r["lazos"])) for r in modelo["regiones"]]
    assert not any(r["relleno"] == "#ef8ea7" for r in modelo["regiones"]), "el punto no llega a 0,5 mm2: no es una region"


def test_la_estrella_chica_conserva_su_contorno_completo(m):
    """Recorte de la estrella chica de c98e (contorno negro de 2 px). Antes el reparto por anillos lo dejaba en
    pedazos y el naranja asomaba por donde faltaba: salian 3 trozos negros sueltos y ningun anillo. Ahora el
    contorno es UNA region oscura con el hueco de la estrella (2 lazos) y el naranja queda adentro."""
    ruta = RAIZ / "tests" / "fixtures" / "estrella_chica.png"
    ancho = Image.open(ruta).size[0]
    modelo = m.vectorizar(str(ruta), ancho * 60.0 / 736, calidad="alta", detalle=50)

    def _luz(hexa):
        return sum(int(hexa[i:i + 2], 16) * k for i, k in ((1, 0.299), (3, 0.587), (5, 0.114)))
    anillos = [r for r in modelo["regiones"] if _luz(r["relleno"]) < 80 and len(r["lazos"]) == 2 and r["area_mm2"] > 4]
    assert len(anillos) == 1, [(r["relleno"], r["area_mm2"], len(r["lazos"])) for r in modelo["regiones"]]


# --- Sombras (1.3.13): matices dentro de cada color, con los bordes de hoy congelados ---

# sha256 del SVG que daba 1.3.12 (tomado del paquete 1.3.12, no del código nuevo): con sombras = 0 no cambia un byte.
_ORO_1312 = {
    "estrella_chica": "72bbf9e8a5149564cbc1dd1af87f6730cfb9c62ec49fa7cd89aacd88301bbefd",
    "paneles": "11e53c714dc58b5fc01dfa7b350ab0f7d6feceb9abebcd5988aec5619868c370",
    "paneles_ruido": "5db5a4fe63c3d3d1b1b1030978739175b5370faad2bc65d8bb0a304fafff65ce",
}


def _paneles(tmp_path, matiz=True, ruido=0.0):
    """Dos paneles de color liso (rojo y azul); con `matiz`, un disco de rojo un poco más oscuro (a 25 de distancia:
    el piso de 32 de la paleta lo funde con el rojo), y con `ruido` un grano gaussiano de esa desviación."""
    img = Image.new("RGB", (300, 200), (255, 255, 255))
    dr = ImageDraw.Draw(img)
    dr.rectangle([20, 20, 140, 180], fill=(200, 40, 40))
    dr.rectangle([160, 20, 280, 180], fill=(40, 60, 200))
    if matiz:
        dr.ellipse([45, 60, 115, 140], fill=(178, 40, 52))
    a = np.asarray(img, float)
    if ruido:
        a = a + np.random.default_rng(3).normal(0, ruido, a.shape)
    ruta = tmp_path / f"paneles_{int(matiz)}_{int(ruido)}.png"
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(ruta)
    return ruta


def _sha_svg(m, modelo):
    """sha256 del SVG con la hoja de 1.3.x (la imagen entera): los hashes de oro vienen de antes de recortar la hoja."""
    import hashlib
    salida = sys.modules[m.texto_svg.__module__]
    original = salida.caja_del_dibujo
    salida.caja_del_dibujo = lambda mod: (0.0, 0.0, mod["ancho_mm"], mod["alto_mm"])
    try:
        return hashlib.sha256(m.texto_svg(modelo).encode()).hexdigest()
    finally:
        salida.caja_del_dibujo = original


def test_sombras_cero_deja_el_resultado_identico_a_1_3_12(m, tmp_path):
    estrella = RAIZ / "tests" / "fixtures" / "estrella_chica.png"
    casos = [("estrella_chica", estrella), ("paneles", _paneles(tmp_path)), ("paneles_ruido", _paneles(tmp_path, ruido=6.0))]
    for nombre, ruta in casos:
        for kw in ({}, {"sombras": 0}):
            modelo = _vieja(m, str(ruta), 60.0, calidad="alta", **kw)
            assert "regiones" in modelo and "sombras" not in modelo["diagnostico"], nombre
            assert _sha_svg(m, modelo) == _ORO_1312[nombre], (nombre, kw)


def test_sombras_separa_un_matiz_suave_y_no_mueve_los_bordes_de_hoy(m, tmp_path):
    ruta = _paneles(tmp_path)
    base = m.vectorizar(str(ruta), 60.0, calidad="alta")
    for s in (100, 50):
        con = m.vectorizar(str(ruta), 60.0, calidad="alta", sombras=s)
        assert base["diagnostico"]["regiones"] == 2 and con["diagnostico"]["regiones"] == 3, s
        assert con["diagnostico"]["sombras"] == s and con["diagnostico"]["matices"] == 1
        n = len(base["contornos"])
        assert con["contornos"][:n] == base["contornos"], "los bordes de los colores de hoy quedan congelados"
        nuevo = min(con["regiones"], key=lambda r: r["area_mm2"])
        assert 150 < nuevo["area_mm2"] < 250 and len(nuevo["lazos"]) == 1       # el disco: ~ pi * 7 mm * 8 mm
    assert m.vectorizar(str(ruta), 60.0, calidad="alta", sombras=1)["diagnostico"]["regiones"] == 2   # 1 = piso 30: no alcanza


def test_sombras_no_inventa_matices_en_un_color_liso_con_ruido(m, tmp_path):
    ruta = _paneles(tmp_path, matiz=False, ruido=6.0)
    base = m.vectorizar(str(ruta), 60.0, calidad="alta")
    con = m.vectorizar(str(ruta), 60.0, calidad="alta", sombras=100)
    assert con["diagnostico"]["matices"] == 0 and con["diagnostico"]["regiones"] == base["diagnostico"]["regiones"]
    assert _sha_svg(m, con) == _sha_svg(m, base)


def test_sombras_acota_la_cantidad_de_regiones(m):
    ruta = RAIZ / "tests" / "fixtures" / "estrella_chica.png"
    base = m.vectorizar(str(ruta), 60.0, calidad="alta")
    con = m.vectorizar(str(ruta), 60.0, calidad="alta", sombras=100)
    assert con["diagnostico"]["regiones"] <= 2 * base["diagnostico"]["regiones"]


def test_sombras_se_valida_y_se_acota(m, tmp_path):
    ruta = _paneles(tmp_path)
    with pytest.raises(m.ErrorTrazado, match="sombras"):
        m.vectorizar(str(ruta), 60.0, sombras="mucho")
    assert _sha_svg(m, m.vectorizar(str(ruta), 60.0, sombras=-5)) == _sha_svg(m, m.vectorizar(str(ruta), 60.0))
    assert _sha_svg(m, m.vectorizar(str(ruta), 60.0, sombras=900)) == _sha_svg(m, m.vectorizar(str(ruta), 60.0, sombras=100))
    modelo = m.vectorizar_pil(Image.open(ruta).convert("RGB"), 60.0, sombras=100)
    assert modelo["diagnostico"]["matices"] == 1


def test_sombras_umbral_acotar_y_aplicar():
    mat = sys.modules["omnicad_plugin_trace_pro.matices"]
    assert mat.umbral(100) == pytest.approx(12.0) and mat.umbral(1) == pytest.approx(30.0)
    assert 19.0 < mat.umbral(50) < 22.0 and mat.umbral(80) < mat.umbral(20)       # más sombras, piso más bajo
    cands = [{"zona": 1, "area": a} for a in (5, 90, 40, 7)]
    assert [c["area"] for c in mat.acotar(cands, 2)] == [90, 40]
    zonas = np.zeros((12, 12), int)
    zonas[1:11, 1:11] = 1
    mascara = np.zeros((4, 4), bool)
    mascara[:] = True
    sl = (slice(3, 7), slice(3, 7))
    z2 = mat.aplicar(zonas, [{"zona": 1, "sl": sl, "mascara": mascara, "area": 16}])
    assert (z2[4:8, 4:8] == 2).all() and (z2 == 1).sum() == 100 - 16 and (z2[0] == 0).all()


def test_cadenas_de_bordes_solo_deja_los_bordes_de_las_zonas_pedidas():
    red = sys.modules["omnicad_plugin_trace_pro.red"]
    zonas = np.zeros((12, 12), int)
    zonas[1:11, 1:11] = 1
    zonas[4:8, 4:8] = 2
    todas = red.cadenas_de_bordes(zonas, 1.0, 12)
    solo = red.cadenas_de_bordes(zonas, 1.0, 12, solo=np.array([False, False, True]))
    assert len(todas) == 2 and len(solo) == 1
    assert {solo[0]["izq"], solo[0]["der"]} == {1, 2} and solo[0]["cerrada"]


def test_la_tarjeta_tiene_sombras_solo_con_svg_y_la_vista_previa_no_la_usa(tmp_path):
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    pkg = _paquete_real()
    campo = next(c for c in pkg._CAMPOS if c[0] == "sombras")
    assert campo[2] == "deslizador" and campo[3]["visible_si"] == {"salida": ["svg", "ambos"]}
    assert (campo[3]["minimo"], campo[3]["maximo"]) == (0, 100) and pkg._VALORES["sombras"] == 0
    assert "vista previa" in campo[3]["ayuda"]
    valores = {"imagen": str(_paneles(tmp_path)), "tipo": "automatico", "calidad": "alta", "detalle": 50,
               "ancho_final": "60 mm"}
    assert pkg._vista({**valores, "sombras": 100}, None) is pkg._vista(valores, None)   # misma previa: no la mira
    with pytest.raises(ValueError, match="sombras") as exc:
        pkg.trace_pro(None, {"salida": "svg", "destino": str(tmp_path / "x.svg"), "imagen": str(_paneles(tmp_path)),
                             "sombras": "mucho"})
    assert "\n" not in str(exc.value)


# --- Solo trazo (1.4.0): una línea central por trazo grueso, con los bordes de hoy congelados ---

LAMPARA = RAIZ / "tests" / "fixtures" / "lampara.png"
# sha256 del SVG que daba 1.3.13 (tomado del paquete 1.3.13, no del código nuevo): sin «Solo trazo» no cambia un byte.
_ORO_1313 = {
    **_ORO_1312,
    "estadio": "a9ce6b7868307709feb1f589a82415c7e2cfffe7396943370db64aa53fef54ee",
    "sintetica": "5441aaf057e43c93c0535bdc212bc853af8c3a659c3f051e37edb10ba023f481",
    "lampara": "dc9f7c3094c63cbc752e2ca3d98be86f2d18d115040b98d52150bd34253a7219",
}


def _largo_entidad(e):
    if e["type"] == "circle":
        return 2.0 * math.pi * e["radius"]
    if e["type"] == "line":
        return math.dist(e["start"], e["end"])
    if e["type"] == "arc":
        return math.dist(e["start"], e["end"])        # la cuerda: alcanza para saber si es un pelo
    return sum(math.dist(a, b) for a, b in itertools.pairwise(e["points"]))


def _extremos_de(m, modelo):
    """[(punto, punto)] de cada segmento no circular del modelo."""
    return [m.extremos(s) for c in modelo["contornos"] for s in c["segmentos"] if s["tipo"] != "circulo"]


def _dibujo(tmp_path, nombre, ancho, alto, dibujar):
    img = Image.new("RGB", (ancho, alto), "white")
    dibujar(ImageDraw.Draw(img))
    ruta = tmp_path / nombre
    img.save(ruta)
    return ruta


def test_sin_solo_trazo_el_resultado_es_identico_a_1_3_13(m, tmp_path):
    casos = [(n, RAIZ / "tests" / "fixtures" / f"{n}.png") for n in ("estadio", "estrella_chica", "sintetica")]
    casos += [("lampara", LAMPARA), ("paneles", _paneles(tmp_path)), ("paneles_ruido", _paneles(tmp_path, ruido=6.0))]
    for nombre, ruta in casos:
        for kw in ({}, {"solo_trazo": False}):
            modelo = _vieja(m, str(ruta), 60.0, calidad="alta", **kw)
            assert "modo" not in modelo and "solo_trazo" not in modelo["diagnostico"], nombre
            assert _sha_svg(m, modelo) == _ORO_1313[nombre], (nombre, kw)


def test_solo_trazo_la_lampara_sale_con_una_linea_por_trazo(m):
    modelo = m.vectorizar(str(LAMPARA), 60.0, calidad="alta", solo_trazo=True)
    d = modelo["diagnostico"]
    assert modelo["modo"] == "trazo" and d["solo_trazo"] is True and d["regiones"] == 0 and d["agujeros"] == 0
    # 22 trazos dibujados con línea gruesa (antes: dos contornos por cada uno)
    assert 18 <= len(modelo["contornos"]) <= 28 and d["contornos"] == len(modelo["contornos"])
    assert all("abierto" in c and c["padre"] is None for c in modelo["contornos"])
    entidades = m.entidades_boceto(modelo)
    assert 20 <= len(entidades) <= 45
    assert min(_largo_entidad(e) for e in entidades) >= 0.3, "sin pelos ni entidades de menos de 0,3 mm"
    tipos = d["entidades_por_tipo"]
    assert tipos.get("linea", 0) >= 10 and tipos.get("arco", 0) >= 2 and tipos.get("spline", 0) <= 8
    for c in modelo["contornos"]:
        for s in c["segmentos"]:
            if s["tipo"] == "spline":
                assert 3 <= len(s["puntos"]) <= 20, "splines de pocos puntos, sin ondular"


def _piezas_de_circulo(modelo, cx, cy, r, tol):
    """Círculos y arcos (de uno o varios trazos) que son la misma circunferencia: mismo centro y radio."""
    return [s for c in modelo["contornos"] for s in c["segmentos"]
            if s["tipo"] in ("circulo", "arco") and abs(s["radio"] - r) <= tol and math.dist(s["centro"], (cx, cy)) <= tol]


def _vuelta(pieza):
    return 360.0 if pieza["tipo"] == "circulo" else abs(pieza["barrido"])


def test_solo_trazo_la_perilla_de_la_lampara_es_un_circulo(m):
    modelo = _vieja(m, str(LAMPARA), 60.0, calidad="alta", solo_trazo=True)
    piezas = _piezas_de_circulo(modelo, 30.0, 86.45, 2.5, 0.4)
    assert piezas and sum(_vuelta(s) for s in piezas) == pytest.approx(360.0, abs=2.0)


LAMPARA_REAL = RAIZ / "tests" / "fixtures" / "lampara_grande.png"      # 1024 x 1536, para 414 mm de ancho (tamaño real)


def _lampara_en(tmp_path, nombre):
    """La lámpara real tal cual, achicada a 600 px de alto, o achicada y agrandada 1,5 veces: la misma dibujo."""
    img = Image.open(LAMPARA_REAL).convert("L")
    if nombre == "real":
        return LAMPARA_REAL
    chica = img.resize((400, 600), Image.LANCZOS)
    ruta = tmp_path / f"{nombre}.png"
    (chica if nombre == "chica" else chica.resize((600, 900), Image.BICUBIC)).save(ruta)
    return ruta


def _grados(m, modelo):
    """{punto redondeado: cuántas puntas de segmento caen ahí} (los puntos compartidos suman más de 1)."""
    return collections.Counter(tuple(round(v, 3) for v in p) for par in _extremos_de(m, modelo) for p in par)


@pytest.mark.parametrize("nombre", ["real", "chica", "agrandada"])
def test_solo_trazo_la_lampara_de_tamano_real_en_cualquier_resolucion(m, tmp_path, nombre):
    modelo = _vieja(m, str(_lampara_en(tmp_path, nombre)), 414.0, calidad="alta", solo_trazo=True)
    # la perilla (Ø34,6 mm) es una circunferencia: sus tramos entre los cruces comparten centro y radio
    piezas = _piezas_de_circulo(modelo, 206.94, 596.48, 17.3, 0.6)
    assert piezas and sum(_vuelta(s) for s in piezas) == pytest.approx(360.0, abs=3.0), nombre
    grados = _grados(m, modelo)
    assert [p for p, n in grados.items() if n == 1] == [], f"{nombre}: ningún extremo suelto"
    cercanos = [(p, q) for p, q in itertools.combinations(grados, 2) if math.dist(p, q) < 3.0]
    assert cercanos == [], f"{nombre}: dos puntos distintos a menos de 3 mm (un hueco en una T o una L): {cercanos[:3]}"
    splines = [s for c in modelo["contornos"] for s in c["segmentos"] if s["tipo"] == "spline"]
    assert len(splines) <= 10 and all(3 <= len(s["puntos"]) <= 16 for s in splines), nombre
    arcos = [s for c in modelo["contornos"] for s in c["segmentos"] if s["tipo"] == "arco"]
    assert len(arcos) >= 6, f"{nombre}: las puntas redondeadas son arcos, no splines"


def test_solo_trazo_la_lampara_real_tiene_la_base_recta_y_las_esquinas_redondas(m):
    modelo = m.vectorizar(str(LAMPARA_REAL), 414.0, calidad="alta", solo_trazo=True)
    segs = [s for c in modelo["contornos"] for s in c["segmentos"]]
    rectas = [s for s in segs if s["tipo"] == "linea"]
    fondo = [s for s in rectas if s["p1"][1] == s["p2"][1] < 15.0]
    assert fondo and max(math.dist(s["p1"], s["p2"]) for s in fondo) > 180.0, "el borde de abajo de la base es UNA recta"
    esquinas = [s for s in segs if s["tipo"] == "arco" and 5.0 < s["radio"] < 20.0]
    assert len(esquinas) >= 6, "esquinas de la base y puntas de las bandas: arcos"


def test_solo_trazo_avisa_de_los_rellenos_y_de_los_muchos_trazos(m, tmp_path, monkeypatch):
    def dibujo(dr):
        dr.ellipse([20, 20, 140, 140], fill="black")                       # un relleno: no es una línea
        for k in range(6):
            dr.line([(180 + 40 * k, 30), (180 + 40 * k, 160)], fill="black", width=5)
    ruta = _dibujo(tmp_path, "relleno.png", 460, 180, dibujo)
    avisos = m.vectorizar(str(ruta), 100.0, solo_trazo=True)["diagnostico"].get("avisos", [])
    assert any("rellena" in a for a in avisos) and all("\n" not in a for a in avisos)
    lin = importlib.import_module(m.__package__ + ".lineas")
    monkeypatch.setattr(lin, "TRAZOS_LENTOS", 3)
    assert any("tardar" in a for a in m.vectorizar(str(ruta), 100.0, solo_trazo=True)["diagnostico"]["avisos"])
    monkeypatch.setattr(lin, "MAX_TRAZOS", 3)
    with pytest.raises(m.ErrorTrazado, match="trazos"):
        m.vectorizar(str(ruta), 100.0, solo_trazo=True)
    monkeypatch.undo()
    assert "avisos" not in m.vectorizar(str(LAMPARA), 60.0, solo_trazo=True)["diagnostico"]


def test_solo_trazo_las_horizontales_quedan_exactas_y_los_cruces_comparten_el_punto(m):
    modelo = m.vectorizar(str(LAMPARA), 60.0, calidad="alta", solo_trazo=True)
    rectas = [s for c in modelo["contornos"] for s in c["segmentos"] if s["tipo"] == "linea"]
    largas = [s for s in rectas if s["p1"][1] == s["p2"][1] and math.dist(s["p1"], s["p2"]) > 10]
    assert len(largas) >= 6, "los bordes de la pantalla y de la base son exactamente horizontales"
    for s in rectas:         # ninguna recta «casi» horizontal o vertical
        largo = math.dist(s["p1"], s["p2"])
        resto = min(abs(s["p1"][0] - s["p2"][0]), abs(s["p1"][1] - s["p2"][1])) / largo
        assert resto == 0 or resto > 0.02, s
    puntas = [p for par in _extremos_de(m, modelo) for p in par]
    iguales = sum(1 for p, q in itertools.combinations(puntas, 2) if p == q)
    assert iguales >= 8, "los trazos que se cruzan comparten exactamente el mismo punto"
    assert not [1 for p, q in itertools.combinations(puntas, 2) if p != q and math.dist(p, q) < 0.3]


def test_solo_trazo_una_cruz_son_cuatro_trazos_con_el_mismo_punto_central(m, tmp_path):
    def cruz(dr):
        dr.line((40, 150, 360, 150), fill="black", width=9)
        dr.line((200, 30, 200, 270), fill="black", width=9)
    modelo = m.vectorizar(str(_dibujo(tmp_path, "cruz.png", 400, 300, cruz)), 60.0, solo_trazo=True)
    assert len(modelo["contornos"]) == 4 and all(c["abierto"] for c in modelo["contornos"])
    segs = [c["segmentos"][0] for c in modelo["contornos"]]
    assert all(s["tipo"] == "linea" for s in segs)
    centros = [p for s in segs for p in (tuple(s["p1"]), tuple(s["p2"])) if sum(p in (tuple(t["p1"]), tuple(t["p2"])) for t in segs) == 4]
    assert len(set(centros)) == 1, "las cuatro puntas se juntan en un solo punto"
    for s in segs:
        assert s["p1"][0] == s["p2"][0] or s["p1"][1] == s["p2"][1]


def test_solo_trazo_un_trazo_fino_es_una_sola_linea_no_un_lazo(m, tmp_path):
    def fino(dr):
        dr.line((40, 60, 360, 60), fill="black", width=2)
        dr.arc((100, 80, 300, 260), 200, 340, fill="black", width=2)
    modelo = m.vectorizar(str(_dibujo(tmp_path, "fina.png", 400, 200, fino)), 60.0, solo_trazo=True)
    assert [c["segmentos"][0]["tipo"] for c in modelo["contornos"]] == ["linea", "arco"] or \
        sorted(c["segmentos"][0]["tipo"] for c in modelo["contornos"]) == ["arco", "linea"]
    assert len(modelo["contornos"]) == 2 and all(c["abierto"] and len(c["segmentos"]) == 1 for c in modelo["contornos"])


def test_solo_trazo_circulo_y_rectangulo_redondeado_gruesos(m, tmp_path):
    def formas(dr):
        dr.ellipse((60, 60, 300, 300), outline="black", width=10)
        dr.rounded_rectangle((350, 60, 740, 300), radius=40, outline="black", width=10)
    modelo = _vieja(m, str(_dibujo(tmp_path, "formas.png", 800, 400, formas)), 60.0, solo_trazo=True)
    circulos = [s for c in modelo["contornos"] for s in c["segmentos"] if s["tipo"] == "circulo"]
    assert len(circulos) == 1 and circulos[0]["radio"] == pytest.approx(230 / 2 * 0.075, abs=0.15)   # radio de la línea central
    resto = [c for c in modelo["contornos"] if c["segmentos"][0]["tipo"] != "circulo"]
    assert 1 <= len(resto) <= 8
    assert sum(1 for c in resto for s in c["segmentos"] if s["tipo"] == "arco") >= 3     # las esquinas redondeadas


def test_solo_trazo_la_vista_previa_no_lo_usa_y_la_tarjeta_lo_dice_corto(tmp_path):
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    pkg = _paquete_real()
    nombres = [c[0] for c in pkg._CAMPOS]
    campo = next(c for c in pkg._CAMPOS if c[0] == "solo_trazo")
    assert campo[1] == "Solo trazo" and campo[2] == "casilla" and pkg._VALORES["solo_trazo"] is False
    assert len(campo[3]["ayuda"]) <= 60 and "vista previa" in campo[3]["ayuda"]
    assert nombres.index("solo_trazo") >= 5, "queda en «Más opciones»: a la vista solo los primeros cinco campos"
    valores = {"imagen": str(LAMPARA), "tipo": "automatico", "calidad": "alta", "detalle": 50, "ancho_final": "60 mm"}
    assert pkg._vista({**valores, "solo_trazo": True}, None) is pkg._vista(valores, None)
    ruta = str(LAMPARA)
    img = Image.open(ruta).convert("RGB")
    previa = pkg.motor.vectorizar_pil(img, 60.0, suavizar=False, solo_contornos=True)
    assert len(pkg.motor.vectorizar_pil(img, 60.0, suavizar=False, solo_contornos=True, solo_trazo=True)) == len(previa)


def test_solo_trazo_la_accion_del_plugin_lo_acepta_y_lo_valida(tmp_path):
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    from omnicad import api
    pkg = _paquete_real()
    valores = {"salida": "boceto", "imagen": str(LAMPARA), "ancho_final": "60 mm", "solo_trazo": True}
    res = pkg.trace_pro(api.Sesion(), valores)
    assert res["solo_trazo"] is True and res["regiones"] == 0 and 20 <= res["entidades_total"] <= 45
    assert "solo_trazo" not in pkg.trace_pro(api.Sesion(), {**valores, "solo_trazo": False})
    with pytest.raises(ValueError, match="Solo trazo") as exc:
        pkg.trace_pro(None, {**valores, "solo_trazo": "si"})
    assert "\n" not in str(exc.value)


def test_solo_trazo_la_accion_pasa_los_avisos_a_la_sesion(tmp_path):
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    from omnicad import api
    pkg = _paquete_real()

    def dibujo(dr):
        dr.ellipse([20, 20, 140, 140], fill="black")
        dr.line([(180, 30), (180, 160)], fill="black", width=5)
        dr.line([(150, 95), (210, 95)], fill="black", width=5)          # sin ancho no se puede medir el dibujo
    ruta = _dibujo(tmp_path, "relleno_accion.png", 220, 180, dibujo)
    sesion = api.Sesion()
    pkg.trace_pro(sesion, {"salida": "boceto", "imagen": str(ruta), "ancho_final": "60 mm", "solo_trazo": True})
    assert any("rellena" in a for a in sesion.avisos)


def test_solo_trazo_se_valida_y_no_usa_sombras_ni_colores(m, tmp_path):
    with pytest.raises(m.ErrorTrazado, match="Solo trazo"):
        m.vectorizar(str(LAMPARA), 60.0, solo_trazo="si")
    with pytest.raises(m.ErrorTrazado, match="nada para trazar") as exc:      # paneles de color liso: no hay trazos
        m.vectorizar(str(_paneles(tmp_path)), 60.0, solo_trazo=True, sombras=100)
    assert "\n" not in str(exc.value)
    assert _sha_svg(m, m.vectorizar(str(LAMPARA), 60.0, solo_trazo=True, sombras=100)) == \
        _sha_svg(m, m.vectorizar(str(LAMPARA), 60.0, solo_trazo=True))


def test_solo_trazo_el_svg_son_caminos_sin_relleno_y_se_relee(m, tmp_path):
    modelo = m.vectorizar(str(LAMPARA), 60.0, calidad="alta", solo_trazo=True)
    texto = m.texto_svg(modelo)
    assert texto.count("<path") == len(modelo["contornos"]) and "fill-rule" not in texto
    assert 'fill="none" stroke="#000000"' in texto
    abiertos = sum(1 for c in modelo["contornos"] if c["abierto"])
    assert sum(1 for linea in texto.splitlines() if linea.startswith("<path") and not linea.endswith(' Z"/>')) >= abiertos
    info = m.guardar_svg(modelo, tmp_path / "trazo.svg")
    assert info["regiones"] == len(modelo["contornos"]) == info["contornos"]


_DIAGONALES = {                       # B-2564: una diagonal que toca otra figura (cruces que quedan como 2x2)
    "rectangulo": (7, lambda d: d.rectangle((60, 60, 540, 540), outline="black", width=6)),
    "circulo": (5, lambda d: d.ellipse((150, 150, 450, 450), outline="black", width=6)),
    "ambos": (11, lambda d: (d.rectangle((60, 60, 540, 540), outline="black", width=6),
                             d.ellipse((150, 150, 450, 450), outline="black", width=6))),
}


@pytest.mark.parametrize("nombre", sorted(_DIAGONALES))
def test_solo_trazo_una_diagonal_que_toca_otra_figura_sale_limpia(m, tmp_path, nombre):
    tope, figura = _DIAGONALES[nombre]

    def dibujo(dr):
        figura(dr)
        dr.line((60, 60, 540, 540), fill="black", width=6)
    ruta = _dibujo(tmp_path, f"diagonal_{nombre}.png", 600, 600, dibujo)
    modelo = m.vectorizar(str(ruta), 60.0, solo_trazo=True)
    assert len(m.entidades_boceto(modelo)) <= tope
    assert modelo["diagnostico"]["tiempo_s"] < 3.0
    # todo lo trazado cae sobre la tinta, y toda la tinta queda trazada
    muestras = np.array([q for c in modelo["contornos"] for s in c["segmentos"]
                         for q in (np.linspace(s["p1"], s["p2"], 2000) if s["tipo"] == "linea"
                                   else m.muestrear_segmento(s, 0.03))])
    tinta = np.argwhere(np.asarray(Image.open(ruta).convert("L")) < 128)[:, ::-1] + 0.5
    px = (muestras - muestras.min(axis=0)) / np.ptp(muestras, axis=0) * np.ptp(tinta, axis=0)
    px[:, 1] = np.ptp(tinta, axis=0)[1] - px[:, 1]
    px += tinta.min(axis=0)
    from scipy.spatial import cKDTree
    assert cKDTree(tinta).query(px)[0].max() < 5.0
    assert cKDTree(px).query(tinta)[0].max() < 12.0


def test_solo_trazo_si_no_puede_separar_los_trazos_avisa_y_no_guarda_nada(m, tmp_path, monkeypatch):
    lin = importlib.import_module(m.__package__ + ".lineas")
    monkeypatch.setattr(lin, "_SALTO_MAX", 0.5)        # todo recorrido «salta»: como una pieza con ramas
    with pytest.raises(m.ErrorTrazado, match="separar"):
        m.vectorizar(str(LAMPARA), 60.0, solo_trazo=True)


# --- 1.4.1: la licencia viaja dentro de la rueda ---
def test_la_licencia_esta_dentro_del_paquete_y_en_el_pyproject():
    """El empaquetador del SDK solo copia la carpeta `omnicad_plugin_trace_pro/`: sin un LICENSE ahí, la rueda sale sin licencia."""
    dentro = RAIZ / "omnicad_plugin_trace_pro" / "LICENSE"
    assert dentro.read_text("utf-8").lstrip().startswith("GNU GENERAL PUBLIC LICENSE") and "Version 3" in dentro.read_text("utf-8")
    assert dentro.read_bytes() == (RAIZ / "LICENSE").read_bytes()      # una sola licencia: la de la raíz y la de adentro son la misma
    assert re.search(r'^license = \{ text = "GPL-3.0-or-later" \}\r?$', (RAIZ / "pyproject.toml").read_text("utf-8"), re.MULTILINE)


def test_la_rueda_armada_trae_el_license(tmp_path):
    clon = Path(r"D:\PROGRAMA\clon")
    if not clon.exists():
        pytest.skip("sin el núcleo de OmniCAD")
    sys.path.insert(0, str(clon))
    import zipfile

    from omnicad import sdk, sdk_paquetes
    rueda = sdk_paquetes.empaquetar(RAIZ, tmp_path, sdk.GRUPO_ENTRADA, sdk._id_valido)
    with zipfile.ZipFile(rueda) as z:
        assert "omnicad_plugin_trace_pro/LICENSE" in z.namelist()
        assert not any("__pycache__" in n for n in z.namelist())


# --- 1.4.1: mensajes claros de una línea (ancho enorme, falta de memoria, formato) ---
def _linea_de_la_vista(pkg, valores):
    """Texto del rótulo de una vista que no pudo dibujar, tal como lo ve la tarjeta (el SDK lo corta a 60)."""
    from omnicad.sdk_vista import primitivas
    dibujos = _vista_lista(pkg, valores)
    primitivas(dibujos)
    return dibujos[0].texto


def test_ancho_enorme_da_un_mensaje_claro_y_no_pide_memoria(m):
    for ancho in (1e9, 999999, 100001, float("inf"), "1000 m", "1000000 mm"):
        with pytest.raises(m.ErrorTrazado, match="ancho máximo es 100 m") as exc:
            m.vectorizar(str(SINTETICA), ancho)
        assert "\n" not in str(exc.value) and len(str(exc.value)) <= 45      # con «No disponible: » entra en los 60 de la vista
    for ancho in (0, -5, float("nan")):                                     # lo de siempre sigue igual
        with pytest.raises(m.ErrorTrazado, match="mayor que cero"):
            m.vectorizar(str(SINTETICA), ancho)
    modelo = m.vectorizar(str(SINTETICA), m.ANCHO_MAX_MM)       # justo el tope: se acepta
    assert modelo["ancho_dibujo_mm"] == m.ANCHO_MAX_MM


def test_ancho_enorme_en_la_tarjeta_se_lee_entero():
    _clon_o_salta()
    pkg = _paquete_real()
    base = {"imagen": str(SINTETICA), "tipo": "automatico", "calidad": "alta", "detalle": 50}
    for ancho in (1e9, 999999.0):
        texto = _linea_de_la_vista(pkg, {**base, "ancho_final": ancho})
        assert texto == "No disponible: El ancho máximo es 100 m (100000 mm)." and "…" not in texto


def test_sin_memoria_dice_que_la_imagen_tiene_demasiado_detalle(m, monkeypatch, tmp_path):
    def sin_memoria(*_a, **_k):
        raise MemoryError("Unable to allocate 48.9 GiB for an array")
    monkeypatch.setattr(m, "_trazar_validado", sin_memoria)
    with pytest.raises(m.ErrorTrazado, match="demasiado detalle") as exc:
        m.vectorizar(str(_sintetica(tmp_path)), 60)
    assert str(exc.value) == "La imagen tiene demasiado detalle: achicala." and "Unable" not in str(exc.value)
    img = Image.open(_sintetica(tmp_path))
    with pytest.raises(m.ErrorTrazado, match="demasiado detalle"):
        m.vectorizar_pil(img, 60)
    monkeypatch.undo()
    monkeypatch.setattr(Image.Image, "load", sin_memoria)                  # la imagen ni siquiera se puede decodificar
    with pytest.raises(m.ErrorTrazado, match="demasiado detalle"):
        m.cargar_imagen(str(_sintetica(tmp_path)))


def test_sin_memoria_en_la_tarjeta_se_lee_entero(monkeypatch):
    _clon_o_salta()
    pkg = _paquete_real()

    def sin_memoria(*_a, **_k):
        raise MemoryError("Unable to allocate 2.0 GiB")
    monkeypatch.setattr(pkg.motor, "_trazar_validado", sin_memoria)
    valores = {"imagen": str(SINTETICA), "tipo": "automatico", "calidad": "rapida", "detalle": 51,
               "ancho_final": 60.0}
    texto = _linea_de_la_vista(pkg, valores)
    assert texto == "No disponible: La imagen tiene demasiado detalle: achicala." and "…" not in texto


def test_el_formato_no_reconocido_entra_entero_en_la_tarjeta(m, tmp_path):
    ruta = tmp_path / "falso.png"
    ruta.write_bytes(b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 100 100\n0 0 100 100 rectfill\nshowpage\n")
    with pytest.raises(m.ErrorTrazado) as exc:
        m.vectorizar(str(ruta), 60)
    mensaje = str(exc.value)
    assert mensaje == "Formato no reconocido."
    assert len(mensaje) <= 45          # entra con «No disponible: » en las 60 letras de la tarjeta; antes salía «…usá PNG, JPG, B…»
    assert exc.value.detalle == "Usá PNG, JPG, BMP, GIF, WEBP o TIFF."      # lo largo va aparte, a MCP/CLI


# --- 1.4.1: un SVG que ya existe no se pisa sin «Reemplazar si existe» ---
def test_un_svg_existente_no_se_pisa_salvo_que_se_pida(tmp_path):
    _clon_o_salta()
    from omnicad import api
    pkg = _paquete_real()
    ErrorAPI = pkg.ErrorAPI
    destino = tmp_path / "ya_esta.svg"
    destino.write_text("lo de antes", encoding="utf-8")
    for salida in ("svg", "ambos"):                # «ambos»: el error llega antes de crear el boceto
        valores = {"salida": salida, "imagen": str(SINTETICA), "ancho_final": "48 mm", "destino": str(destino)}
        with pytest.raises(ErrorAPI, match="Ese SVG ya existe") as exc:
            pkg.trace_pro(api.Sesion(), valores)
        assert "\n" not in str(exc.value) and len(str(exc.value)) <= 45
        assert "reemplazar=true" in exc.value.pistas[0]      # el detalle viaja en las pistas de MCP/CLI
        assert destino.read_text(encoding="utf-8") == "lo de antes"
    pkg.trace_pro(api.Sesion(), {"salida": "svg", "imagen": str(SINTETICA), "ancho_final": "48 mm",
                                 "destino": str(destino), "reemplazar": True})
    assert "<svg" in destino.read_text(encoding="utf-8")
    nuevo = tmp_path / "nuevo.svg"                 # uno que no existe se crea sin pedir nada
    pkg.trace_pro(api.Sesion(), {"salida": "svg", "imagen": str(SINTETICA), "ancho_final": "48 mm", "destino": str(nuevo)})
    assert nuevo.exists()
    with pytest.raises(ValueError, match="sí o no"):
        pkg.trace_pro(None, {"salida": "svg", "imagen": str(SINTETICA), "destino": str(nuevo), "reemplazar": "si"})


def test_reemplazar_es_una_casilla_apagada_que_solo_se_ve_con_svg():
    _clon_o_salta()
    pkg = _paquete_real()
    campo = next(c for c in pkg._CAMPOS if c[0] == "reemplazar")
    assert campo[2] == "casilla" and campo[3]["visible_si"] == {"salida": ["svg", "ambos"]}
    assert pkg._VALORES["reemplazar"] is False
    assert [c[0] for c in pkg._CAMPOS].index("reemplazar") >= 5       # en «Más opciones», no entre los 5 a la vista


# --- 1.4.1: «Ancho final» es el ancho del DIBUJO, no el de la imagen entera ---
def _caja_x(m, modelo):
    """Ancho de lo trazado, medido con el muestreo del modelo (independiente de lo que usa el motor)."""
    xs = [p[0] for p in m.muestrear_modelo(modelo)]
    return max(xs) - min(xs)


def _imagenes_de_ancho():
    return [SINTETICA, RAIZ / "tests" / "fixtures" / "estadio.png", RAIZ / "tests" / "fixtures" / "estrella_chica.png", LAMPARA]


@pytest.mark.parametrize("ancho", [60.0, 25.0, 300.0])
def test_el_dibujo_mide_el_ancho_pedido_en_el_modelo_el_svg_y_el_boceto(m, tmp_path, ancho):
    for ruta in _imagenes_de_ancho():
        for kw in ({}, {"solo_trazo": True} if ruta == LAMPARA else {}):
            modelo = m.vectorizar(str(ruta), ancho, **kw)
            assert modelo["ancho_dibujo_mm"] == ancho
            assert _caja_x(m, modelo) == pytest.approx(ancho, abs=0.01 * ancho / 60 + 0.005), ruta.name
            xs = []
            for e in m.entidades_boceto(modelo):          # lo que recibe el boceto: rectas, arcos, círculos y splines
                if e["type"] == "circle":
                    xs += [e["center"][0] - e["radius"], e["center"][0] + e["radius"]]
                else:
                    xs += [p[0] for p in (e["points"] if e["type"] == "spline" else [e["start"], e.get("mid", e["end"]), e["end"]])]
            assert xs and max(xs) - min(xs) <= ancho + 0.01          # ningún trazo del boceto se sale de lo pedido
    _clon_o_salta()
    from omnicad.io_archivos.svg import leer_svg
    destino = tmp_path / "ancho.svg"
    m.guardar_svg(m.vectorizar(str(SINTETICA), ancho), str(destino))
    todos = [p[0] for prim in leer_svg(str(destino)) for it in (prim[1] if prim[0] in ("polilinea", "curva") else prim[1:])
             if isinstance(it, (list, tuple)) and len(it) == 2 for p in [it]]
    assert max(todos) - min(todos) == pytest.approx(ancho, abs=0.02 * ancho / 60 + 0.01)


def test_pedir_otro_ancho_solo_cambia_la_escala(m):
    """Mismas entidades (cantidad, tipo y orden) y las coordenadas del trazado de antes, multiplicadas por una sola constante."""
    for ruta in _imagenes_de_ancho():
        for kw in ({}, {"calidad": "ultra", "detalle": 70}):
            viejo = _vieja(m, str(ruta), 60.0, **kw)
            nuevo = m.vectorizar(str(ruta), 60.0, **kw)
            k = nuevo["ancho_mm"] / viejo["ancho_mm"]
            assert nuevo["diagnostico"]["entidades_por_tipo"] == viejo["diagnostico"]["entidades_por_tipo"], ruta.name
            assert [[s["tipo"] for s in c["segmentos"]] for c in nuevo["contornos"]] == \
                [[s["tipo"] for s in c["segmentos"]] for c in viejo["contornos"]]
            for cn, cv in zip(nuevo["contornos"], viejo["contornos"], strict=True):
                for sn, sv in zip(cn["segmentos"], cv["segmentos"], strict=True):
                    if sv["tipo"] == "arco":
                        assert sn["barrido"] == sv["barrido"]
                    esperado = {c: np.array(sv[c]) * k for c in ("p1", "p2", "centro", "puntos") if c in sv}
                    for c, valor in esperado.items():
                        assert np.allclose(sn[c], valor, atol=2e-4), (ruta.name, c)
                    if "radio" in sv:
                        assert sn["radio"] == pytest.approx(sv["radio"] * k, abs=2e-4)
            assert nuevo["alto_mm"] == pytest.approx(viejo["alto_mm"] * k, abs=1e-3)


def test_la_vista_previa_dibuja_el_dibujo_al_ancho_pedido():
    img = Image.open(SINTETICA).convert("RGB")
    from omnicad_plugin_trace_pro import motor
    for ancho in (60.0, 500.0):
        lazos = motor.vectorizar_pil(img, ancho, suavizar=False, solo_contornos=True)
        xs = np.concatenate([lazo[:, 0] for lazo in lazos])
        assert xs.max() - xs.min() == pytest.approx(ancho, rel=1e-6)


def test_un_dibujo_sin_ancho_da_un_mensaje_claro(m, tmp_path):
    def vertical(dr):
        dr.line([(100, 20), (100, 180)], fill="black", width=6)
    ruta = _dibujo(tmp_path, "vertical.png", 200, 200, vertical)
    with pytest.raises(m.ErrorTrazado, match="no tiene ancho") as exc:
        m.vectorizar(str(ruta), 60.0, solo_trazo=True)         # la línea central es una recta vertical: ancho cero
    assert "\n" not in str(exc.value) and len(str(exc.value)) <= 45
    m.vectorizar(str(ruta), 60.0)                              # con sus dos bordes sí tiene ancho (el del trazo)
    horizontal = _dibujo(tmp_path, "horizontal.png", 200, 200, lambda dr: dr.line([(20, 100), (180, 100)], fill="black", width=6))
    modelo = m.vectorizar(str(horizontal), 60.0, solo_trazo=True)        # una recta suelta alineada con los ejes también se traza
    assert [s["tipo"] for c in modelo["contornos"] for s in c["segmentos"]] == ["linea"]
    assert _caja_x(m, modelo) == pytest.approx(60.0, abs=0.01)
    vacia = tmp_path / "vacia.png"
    Image.new("RGB", (50, 50), "white").save(vacia)
    with pytest.raises(m.ErrorTrazado, match="nada visible|nada para trazar"):
        m.vectorizar(str(vacia), 60.0)


def test_la_accion_informa_el_ancho_del_dibujo():
    _clon_o_salta()
    from omnicad import api
    pkg = _paquete_real()
    res = pkg.trace_pro(api.Sesion(), {"salida": "boceto", "imagen": str(SINTETICA), "ancho_final": "60 mm"})
    assert res["ancho_dibujo_mm"] == 60.0 and res["ancho_mm"] > 60.0


# --- 1.4.2: la hoja del SVG es la caja del dibujo ---
def test_la_hoja_del_svg_mide_el_ancho_pedido_aunque_la_imagen_sea_enorme(m, tmp_path):
    ruta = tmp_path / "mota.png"
    im = Image.new("RGB", (1500, 1500), "white")
    ImageDraw.Draw(im).ellipse((700, 700, 706, 706), fill="black")      # una mota de 7 px en una imagen grande
    im.save(ruta)
    modelo = m.vectorizar(str(ruta), 60.0)
    info = m.guardar_svg(modelo, str(tmp_path / "mota.svg"))
    texto = (tmp_path / "mota.svg").read_text(encoding="utf-8")
    assert info["hoja_ancho_mm"] == pytest.approx(60.0, abs=1e-3)
    assert info["hoja_alto_mm"] == pytest.approx(60.0, abs=1e-3)           # la mota es redonda
    assert 'width="60.0000mm"' in texto and 'viewBox="0 0 60.0000 60.0000"' in texto
    assert modelo["ancho_mm"] > 1000                                       # el modelo (y el boceto) siguen a la escala de la imagen entera


@pytest.mark.parametrize("ruta", [SINTETICA, RAIZ / "tests" / "fixtures" / "estadio.png", LAMPARA])
def test_todo_lo_trazado_cae_dentro_de_la_hoja(m, tmp_path, ruta):
    for kw in ({}, {"solo_trazo": True}):
        modelo = m.vectorizar(str(ruta), 60.0, **kw)
        info = m.guardar_svg(modelo, str(tmp_path / "hoja.svg"))
        assert info["hoja_ancho_mm"] == pytest.approx(60.0, abs=1e-3)
        x0, y0, x1, y1 = m.caja_del_dibujo(modelo)
        assert (x1 - x0, y1 - y0) == pytest.approx((info["hoja_ancho_mm"], info["hoja_alto_mm"]), abs=1e-3)
        d = " ".join(re.findall(r' d="([^"]+)"', (tmp_path / "hoja.svg").read_text(encoding="utf-8")))
        numeros = [float(v) for v in re.findall(r"-?\d+\.\d+", d)]
        assert min(numeros) >= -1e-3 and max(numeros) <= max(info["hoja_ancho_mm"], info["hoja_alto_mm"]) + 5.0   # (los radios de arco no pasan de ahí)


def test_el_boceto_no_cambia_con_la_hoja_recortada(m, tmp_path):
    modelo = m.vectorizar(str(SINTETICA), 48.0)
    antes = m.entidades_boceto(modelo)
    m.guardar_svg(modelo, str(tmp_path / "x.svg"))
    assert m.entidades_boceto(modelo) == antes and modelo["ancho_mm"] == pytest.approx(59.9025, abs=0.01)


# --- 1.4.2: los mensajes de error entran en la tarjeta (45 letras) y el detalle va aparte ---
def test_todo_error_de_trazado_entra_en_45_letras():
    """Revisa cada `ErrorTrazado("…")` del paquete: el mensaje (con 9999 en cada {dato}) no pasa de 45 letras."""
    import ast
    revisados = 0
    for archivo in (RAIZ / "omnicad_plugin_trace_pro").glob("*.py"):
        for nodo in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
            if not (isinstance(nodo, ast.Call) and getattr(nodo.func, "attr", getattr(nodo.func, "id", "")) == "ErrorTrazado"
                    and nodo.args):
                continue
            arg = nodo.args[0]
            if isinstance(arg, ast.JoinedStr):
                texto = "".join(v.value if isinstance(v, ast.Constant) else "9999" for v in arg.values)
            elif isinstance(arg, ast.Constant):
                texto = arg.value
            else:
                continue                 # una constante del módulo: la revisan los tests de _FORMATO_NO_ADMITIDO y _SIN_MEMORIA
            revisados += 1
            assert len(texto) <= 45, (archivo.name, nodo.lineno, texto)
    assert revisados >= 30


def test_el_detalle_viaja_en_las_pistas_y_no_en_el_mensaje(tmp_path):
    _clon_o_salta()
    from omnicad import api
    pkg = _paquete_real()
    falso = tmp_path / "falso.png"
    falso.write_bytes(b"%!PS-Adobe-3.0 EPSF-3.0\nshowpage\n")
    with pytest.raises(pkg.ErrorAPI) as exc:
        pkg.trace_pro(api.Sesion(), {"salida": "boceto", "imagen": str(falso), "ancho_final": "60 mm"})
    assert str(exc.value) == "Formato no reconocido." and exc.value.pistas == ["Usá PNG, JPG, BMP, GIF, WEBP o TIFF."]
    assert exc.value.error_kind == "INVALID_ARGUMENTS" and type(exc.value).__name__ == "ErrorAPI"   # el nombre es lo que lee el anfitrión
    with pytest.raises(pkg.ErrorAPI) as exc:
        pkg.trace_pro(api.Sesion(), {"salida": "boceto", "imagen": str(SINTETICA), "ancho_final": "3 furlong"})
    assert str(exc.value) == "El ancho final no es una medida válida." and "furlong" in exc.value.pistas[0]


def test_la_vista_previa_recorta_el_motivo_a_45_letras(tmp_path):
    _clon_o_salta()
    pkg = _paquete_real()
    largo = pkg._no_disponible("x" * 100)[0]
    assert len(largo.texto) <= 60 and largo.texto.startswith("No disponible: ") and largo.texto.endswith("…")


def _puntos_del_boceto_en_el_mundo(sesion, id_boceto):
    b = sesion.doc.estado_final.bocetos[id_boceto]
    return [tuple(float(c) for c in b.plano.a_3d(p.x, p.y)) for p in b.boceto.puntos.values()]


def _caja_del_boceto_en_el_mundo(sesion, id_boceto):
    """(mínimo, máximo) en el mundo de todo lo dibujado: los puntos y la caja de cada arco o círculo (entero, por las dudas)."""
    b = sesion.doc.estado_final.bocetos[id_boceto]
    pt = b.boceto.puntos
    locales = [(p.x, p.y) for p in pt.values()]
    for c in b.boceto.curvas.values():
        if c.tipo in ("arco", "circulo"):
            cen = pt[c.centro]
            r = c.radio if c.tipo == "circulo" else math.dist((cen.x, cen.y), (pt[c.inicio].x, pt[c.inicio].y))
            locales += [(cen.x + sx * r, cen.y + sy * r) for sx in (-1, 1) for sy in (-1, 1)]
    mundo = np.array([b.plano.a_3d(u, v) for u, v in locales], float)
    return mundo.min(0), mundo.max(0)


def _caja_de_la_cara(pkg, sesion, ref):
    """Caja envolvente en el mundo de la cara elegida (para una cara plana rectangular es exactamente la cara) y su centro."""
    ent = pkg._resolver_plano(ref, sesion.doc.estado_final)
    lo, hi = pkg.sdk.geo.caja_envolvente(ent.forma)
    return np.array(lo), np.array(hi), np.array(pkg.sdk.geo.centro_masa(ent.forma, superficie=True))


def _caja_con_chaflan(sesion):
    """Caja 80x40x20 lejos del origen (x=200, y=-50) con la arista de arriba y adelante achaflanada (cara inclinada)."""
    from omnicad import api
    assert api.llamar(sesion, "create_box", {"length": 80, "width": 40, "height": 20, "x": 200, "y": -50,
                                             "name": "Caja"})["ok"]
    r = api.llamar(sesion, "chamfer", {"edges": ">Z and <Y", "distance": "15 mm", "body": "Caja"})
    assert r["ok"], r


@pytest.mark.parametrize("cara", ["superior", "lateral", "inclinada"])
def test_el_dibujo_cae_entero_y_centrado_en_la_cara_elegida(cara):
    """Caja lejos del origen: en la cara de arriba, una lateral y una inclinada (el origen local de una cara es la
    proyección del origen del mundo, no su centro) el dibujo queda entero dentro de la cara y centrado en ella."""
    _clon_o_salta()
    from omnicad import api
    from omnicad.api import selectores as sl
    pkg = _paquete_real()
    sesion = api.Sesion()
    _caja_con_chaflan(sesion)
    caras = api.llamar(sesion, "find_faces", {"body": "Caja"})["result"]["faces"]
    elegida = {"superior": lambda f: f["normal"][2] > 0.99,
               "lateral": lambda f: f["normal"][0] > 0.99,
               "inclinada": lambda f: abs(f["normal"][2]) > 0.3 and abs(f["normal"][1]) > 0.3}[cara]
    cara_id = next(f["id"] for f in caras if elegida(f))
    ref = sl.referencia(*sl.resolver_id(sesion, cara_id))
    valores = {**pkg._VALORES, "imagen": str(RAIZ / "tests" / "fixtures" / "estadio.png"), "salida": "boceto",
               "ancho_final": "12 mm", "plano": ref}      # 12 x 4 mm: entra hasta en la cara inclinada (21 mm de alto)
    r = pkg.trace_pro(sesion, valores)
    lo, hi = _caja_del_boceto_en_el_mundo(sesion, r["boceto"]["id"])
    c_lo, c_hi, c_cara = _caja_de_la_cara(pkg, sesion, ref)
    assert np.all(lo >= c_lo - 0.05) and np.all(hi <= c_hi + 0.05), (cara, lo, hi, c_lo, c_hi)
    assert np.allclose((lo + hi) / 2, c_cara, atol=0.6), (cara, (lo + hi) / 2, c_cara)
    assert not [a for a in r.get("avisos", []) if "cara" in a]

def test_aviso_si_el_dibujo_no_entra_en_la_cara_y_la_escala_no_cambia():
    """Un dibujo más grande que la cara se centra igual, mantiene su ancho y avisa en un renglón (≤45 letras)."""
    _clon_o_salta()
    from omnicad import api
    from omnicad.api import selectores as sl
    pkg = _paquete_real()
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 80, "width": 40, "height": 20, "name": "Caja"})["ok"]
    ref = sl.referencia(*sl.resolver_id(sesion, "Caja/F2"))          # +X: 40 x 20 mm
    valores = {**pkg._VALORES, "imagen": str(RAIZ / "tests" / "fixtures" / "estadio.png"), "salida": "boceto",
               "ancho_final": "60 mm", "plano": ref}
    suelto = np.array(_puntos_del_boceto_en_el_mundo(
        sesion, pkg.trace_pro(sesion, {**valores, "plano": None})["boceto"]["id"]))
    r = pkg.trace_pro(sesion, valores)
    pts = np.array(_puntos_del_boceto_en_el_mundo(sesion, r["boceto"]["id"]))
    assert pts[:, 1].max() - pts[:, 1].min() == pytest.approx(suelto[:, 0].max() - suelto[:, 0].min(), abs=0.01)
    assert pts[:, 1].max() - pts[:, 1].min() > 39.0       # el ancho no se achicó para entrar en los 40 mm de la cara
    avisos = [a for a in sesion.avisos if "más grande que la cara" in a]
    assert avisos and all(len(a) <= 45 for a in avisos), sesion.avisos
    vista = pkg._vista(valores, sesion.doc.estado_final)
    assert any(getattr(d, "texto", "").endswith("más grande que la cara.") for d in vista)


def test_el_dibujo_queda_centrado_en_un_plano_de_construccion_y_en_una_cara_lejos_del_origen():
    """Plano de construcción: centrado en su origen. Cara de una caja a 200 mm del origen: centrado en la cara."""
    _clon_o_salta()
    from omnicad import api
    from omnicad.api import selectores as sl
    pkg = _paquete_real()
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 80, "width": 40, "height": 20, "x": 200, "name": "Caja"})["ok"]
    r = api.llamar(sesion, "create_construction_plane", {"plane": "XY", "offset": "5 mm", "name": "MiPlano"})
    assert r["ok"], r
    ref_plano = {"tipo": "plano", "id": r["result"]["plane"]["id"]}
    ref_cara = sl.referencia(*sl.resolver_id(sesion, "Caja/F6"))      # tapa, centro (200, 0, 20)
    valores = {**pkg._VALORES, "imagen": str(RAIZ / "tests" / "fixtures" / "estadio.png"), "salida": "boceto",
               "ancho_final": "30 mm"}
    for ref, centro in ((ref_plano, (0.0, 0.0)), (ref_cara, (200.0, 0.0))):
        r = pkg.trace_pro(sesion, {**valores, "plano": ref})
        pts = np.array(_puntos_del_boceto_en_el_mundo(sesion, r["boceto"]["id"]))
        medio = (pts.min(0) + pts.max(0)) / 2
        assert np.allclose(medio[:2], centro, atol=0.6), (ref, medio)


def test_la_vista_cae_a_xy_con_aviso_si_no_se_puede_centrar_en_la_cara(monkeypatch, tmp_path):
    """Si centrar en la cara falla, la previa se muestra en XY (como dice su aviso), no a medias sobre la cara."""
    _clon_o_salta()
    from omnicad import api
    from omnicad.api import selectores as sl
    pkg = _paquete_real()
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 10, "width": 10, "height": 10, "name": "Caja"})["ok"]
    ref = sl.referencia(*sl.resolver_id(sesion, "Caja/F6"))

    def falla(*_a):
        raise RuntimeError("cara rara")

    monkeypatch.setattr(pkg, "_hueco_del_dibujo", falla)
    vista = pkg._vista({**pkg._VALORES, "imagen": str(_sintetica(tmp_path)), "plano": ref}, sesion.doc.estado_final)
    assert any("se muestra en XY" in d.texto for d in vista if hasattr(d, "texto"))
    assert {round(p[2], 3) for d in vista if hasattr(d, "puntos") for p in d.puntos} == {0.0}


def test_un_svg_vacio_cuenta_como_nuevo_porque_la_app_lo_crea_antes_de_llamar_al_plugin(tmp_path):
    """La app crea vacío el archivo a guardar (sdk._abrir_elegidos): 0 bytes se escribe sin pedir «Reemplazar»;
    uno con contenido sigue protegido, y con «Reemplazar» se pisa."""
    _clon_o_salta()
    from omnicad import api
    pkg = _paquete_real()
    base = {"imagen": str(SINTETICA), "ancho_final": "48 mm"}
    for salida in ("svg", "ambos"):
        vacio = tmp_path / f"vacio_{salida}.svg"
        vacio.touch()
        assert vacio.stat().st_size == 0
        pkg.trace_pro(api.Sesion(), {**base, "salida": salida, "destino": str(vacio)})
        assert "<svg" in vacio.read_text(encoding="utf-8")
    ocupado = tmp_path / "ocupado.svg"
    ocupado.write_text("lo de antes", encoding="utf-8")
    with pytest.raises(pkg.ErrorAPI, match="Ese SVG ya existe"):
        pkg.trace_pro(api.Sesion(), {**base, "salida": "svg", "destino": str(ocupado)})
    assert ocupado.read_text(encoding="utf-8") == "lo de antes"
    pkg.trace_pro(api.Sesion(), {**base, "salida": "svg", "destino": str(ocupado), "reemplazar": True})
    assert "<svg" in ocupado.read_text(encoding="utf-8")


def test_svg_vacio_o_con_contenido_con_el_plugin_aislado(tmp_path):
    """Lo mismo que la app: el plugin corre en su proceso aislado (`plugin-test` lo carga de la rueda) y un SVG de 0 bytes
    (el que la app crea antes de llamarlo) se escribe sin «Reemplazar»; uno con contenido se protege y con «Reemplazar» se pisa."""
    import json
    import os
    import subprocess
    _clon_o_salta()
    from omnicad import api
    r = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(RAIZ), "output": str(tmp_path / "dist")})
    assert r["ok"], r
    vacio, ocupado, pisado = (tmp_path / n for n in ("vacio.svg", "ocupado.svg", "pisado.svg"))
    vacio.touch()
    ocupado.write_text("lo de antes", encoding="utf-8")
    pisado.write_text("lo de antes", encoding="utf-8")

    def caso(nombre, destino, esperado, **extra):
        valores = {"imagen": str(SINTETICA), "salida": "svg", "ancho_final": "48 mm", "destino": str(destino), **extra}
        return {"name": nombre, "tool": "trace_pro", "args": {"values": valores}, "expect": esperado}

    casos = {"cases": [
        caso("vacio sin reemplazar", vacio, {"result": {"result": {"salida": "svg"}}}),
        caso("con contenido sin reemplazar", ocupado, {"ok": False, "error_kind": "INVALID_ARGUMENTS"}),
        caso("con contenido y reemplazar", pisado, {"result": {"result": {"salida": "svg"}}}, reemplazar=True)]}
    (tmp_path / "casos.json").write_text(json.dumps(casos), encoding="utf-8")
    entorno = {**os.environ, "LOCALAPPDATA": str(tmp_path / "datos")}
    p = subprocess.run([sys.executable, "-m", "omnicad.cli", "plugin-test", r["result"]["path"], str(tmp_path / "casos.json"),
                        "--allow", "archivos"], cwd=r"D:\PROGRAMA\clon", env=entorno, capture_output=True, text=True, timeout=240, check=False)
    assert p.returncode == 0 and "3 de 3 casos bien" in p.stdout, p.stdout[-600:] + p.stderr[-300:]
    assert "<svg" in vacio.read_text(encoding="utf-8") and "<svg" in pisado.read_text(encoding="utf-8")
    assert ocupado.read_text(encoding="utf-8") == "lo de antes"


@pytest.mark.parametrize("detalle", [0, 50])
def test_b2565_el_boceto_mide_el_ancho_pedido_con_curvas(m, detalle):
    """B-2565: la curva del boceto pasa por los puntos y se sale de la poligonal: un corazón de 60 daba 60,06."""
    from omnicad import api
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib

    from omnicad_plugin_trace_pro.salida import ajustar_entidades_al_ancho
    n = 600
    y, x = np.mgrid[0:n, 0:n]
    u, v = (x - n / 2) / (n * 0.4), (n / 2 - y) / (n * 0.4)
    imagen = np.full((n, n, 4), 255, np.uint8)
    imagen[(u * u + v * v - 1) ** 3 - u * u * v ** 3 <= 0, :3] = 0
    modelo = m._vectorizar_validado(imagen, n, n, "60 mm", "automatico", "alta", detalle, None)
    s = api.Sesion()
    entidades = ajustar_entidades_al_ancho(m.entidades_boceto(modelo), 60.0)
    boceto = api.llamar(s, "sketch_from_spec", {"plane": "XY", "entities": entidades})["result"]["sketch"]
    assert api.llamar(s, "extrude", {"sketch": boceto["id"], "profile": "largest", "distance": 2})["ok"]
    caja = Bnd_Box()
    BRepBndLib.AddOptimal_s(next(iter(s.doc.estado_final.cuerpos.values())).forma, caja, False, False)
    assert caja.CornerMax().X() - caja.CornerMin().X() == pytest.approx(60.0, abs=0.01)


def test_b2567_los_errores_de_datos_no_son_falla_del_plugin():
    from omnicad import api
    from omnicad_plugin_trace_pro.base import ErrorAPI
    pkg = _paquete_real()
    for valores in ({"imagen": str(SINTETICA), "ancho_final": "0 mm"},
                    {"imagen": str(SINTETICA), "salida": "svg", "destino": "/tmp/sin_extension"}):
        with pytest.raises(ErrorAPI) as e:
            pkg.trace_pro(api.Sesion(), {**pkg._VALORES, **valores})
        assert e.value.error_kind == "INVALID_ARGUMENTS"
    assert pkg._ancho_mm_accion(api.Sesion(), {"ancho_final": "60 MM"}) == pytest.approx(60.0)


# ------------------------------------------------- B-2581: con puro ruido avisa antes de Aceptar
@pytest.mark.parametrize("forma", ["color", "gris", "blanco_y_negro"])
def test_la_vista_avisa_con_puro_ruido(tmp_path, forma):
    pkg = _paquete_real()
    rng = np.random.default_rng(1)
    tam = (600, 600, 3) if forma == "color" else (600, 600)
    datos = rng.integers(0, 2, tam) * 255 if forma == "blanco_y_negro" else rng.integers(0, 256, tam)
    ruta = tmp_path / "ruido.png"
    Image.fromarray(datos.astype(np.uint8)).save(ruta)
    for _ in range(50):
        dibujos = pkg._vista({"imagen": str(ruta)}, None)
        if not any("imagen grande" in getattr(d, "texto", "") for d in dibujos):
            break
    assert any("puro ruido" in getattr(d, "texto", "") for d in dibujos)


def test_la_vista_no_llama_ruido_a_una_cuadricula_fina(tmp_path):
    datos = np.full((400, 400), 255, np.uint8)
    datos[:, ::4] = datos[::4, :] = 0
    ruta = tmp_path / "grilla.png"
    Image.fromarray(datos).save(ruta)
    for _ in range(50):
        dibujos = _paquete_real()._vista({"imagen": str(ruta)}, None)
        if not any("imagen grande" in getattr(d, "texto", "") for d in dibujos):
            break
    assert not any("ruido" in getattr(d, "texto", "") for d in dibujos)
