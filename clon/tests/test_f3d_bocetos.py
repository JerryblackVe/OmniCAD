# -*- coding: utf-8 -*-
"""Bocetos de un .f3d: los perfiles planos que Fusion guarda en `Breps.BlobParts/BREP.*.smb` pasan a pasos Boceto.

Los bloques se arman acá mismo en SAB (como en test_f3d_nativo): un cuadrado de 1 cm, un círculo de 0,25 cm y un
semicírculo, todos sobre el mismo plano. La prueba con un archivo real (BINCHA.f3d, 10 bocetos) está en test_f3d_reales."""
import math

import pytest
from test_f3d_nativo import _CARPETA, _caras, _cuerpo_vacio, _Modelo, _sab, _sab_cilindro, _sab_cubo, _vertice, _zip_f3d

from omnicad import api
from omnicad.io_archivos import f3d_bocetos, f3d_nativo
from omnicad.io_archivos.abrir_externo import documento_desde_archivo
from omnicad.nucleo import geometria as geo


def _sab_perfiles(z=0.0, normal=(0.0, 0.0, 1.0), m=None, dx=0.0):
    """Un cuerpo de hoja con tres caras en el plano z: un cuadrado de 1 cm, un disco de 0,25 cm y un semidisco (con `m`,
    un cuerpo más en ese modelo, corrido `dx` cm en X)."""
    m = _Modelo() if m is None else m
    _, shell = _cuerpo_vacio(m, con_marca=False)
    u = (1.0, 0.0, 0.0)

    def plano():
        return m.nuevo("plane-surface", (0.0, 0.0, z), normal, u, False, False, False, False, False)

    def recta(a, b):
        va, vb = _vertice(m, a), _vertice(m, b)
        curva = m.nuevo("straight-curve", a, tuple(q - p for p, q in zip(a, b, strict=True)), False, False)
        e = m.nuevo("edge", va, 0.0, vb, math.dist(a, b), m.N, curva, False, "unknown")
        m.poner(va, 3, e)
        m.poner(vb, 3, e)
        return e

    esquinas = [(dx, 0.0, z), (dx + 1.0, 0.0, z), (dx + 1.0, 1.0, z), (dx, 1.0, z)]
    cuadrado = [(recta(esquinas[i], esquinas[(i + 1) % 4]), False) for i in range(4)]
    v = _vertice(m, (dx + 3.25, 3.0, z))
    curva = m.nuevo("ellipse-curve", (dx + 3.0, 3.0, z), (0.0, 0.0, 1.0), (0.25, 0.0, 0.0), 1.0, False, False)
    circulo = m.nuevo("edge", v, 0.0, v, 2 * math.pi, m.N, curva, False, "unknown")
    m.poner(v, 3, circulo)
    va, vb = _vertice(m, (dx + 5.25, 0.5, z)), _vertice(m, (dx + 4.75, 0.5, z))
    curva = m.nuevo("ellipse-curve", (dx + 5.0, 0.5, z), (0.0, 0.0, 1.0), (0.25, 0.0, 0.0), 1.0, False, False)
    arco = m.nuevo("edge", va, 0.0, vb, math.pi, m.N, curva, False, "unknown")
    m.poner(va, 3, arco)
    m.poner(vb, 3, arco)
    base = recta((dx + 4.75, 0.5, z), (dx + 5.25, 0.5, z))
    _caras(m, shell, [(plano(), False, [cuadrado]), (plano(), False, [[(circulo, False)]]),
                      (plano(), False, [[(arco, False), (base, False)]])])
    return m


def _curvas(boceto):
    cuenta = {}
    for c in boceto.curvas.values():
        cuenta[c.tipo] = cuenta.get(c.tipo, 0) + 1
    return cuenta


def test_los_perfiles_planos_salen_como_un_boceto_en_mm():
    bocetos, avisos = f3d_bocetos.leer_bocetos(_sab(_sab_perfiles().r))
    assert avisos == [] and len(bocetos) == 1
    b = bocetos[0]
    assert b["marco"] == {"origen": [0.0, 0.0, 0.0], "normal": [0.0, 0.0, 1.0], "u": [1.0, 0.0, 0.0]}
    assert _curvas(b["boceto"]) == {"linea": 5, "circulo": 1, "arco": 1} and b["caras"] == 3
    boceto = b["boceto"]
    largos = sum(math.dist(boceto.coords(c.p1), boceto.coords(c.p2)) for c in boceto.curvas.values() if c.tipo == "linea")
    assert largos == pytest.approx(4 * 10.0 + 5.0)                                  # el cuadrado de 1 cm y la base del semidisco
    circulo, = [c for c in boceto.curvas.values() if c.tipo == "circulo"]
    assert circulo.radio == pytest.approx(2.5) and boceto.coords(circulo.centro) == pytest.approx((30.0, 30.0))
    arco, = [c for c in boceto.curvas.values() if c.tipo == "arco"]
    assert boceto.coords(arco.centro) == pytest.approx((50.0, 5.0))
    assert boceto.coords(arco.inicio) == pytest.approx((52.5, 5.0)) and boceto.coords(arco.fin) == pytest.approx((47.5, 5.0))
    # las esquinas del cuadrado son puntos compartidos: 4 + circulo (centro) + arco (centro, 2 extremos, 1 compartido) …
    assert len(boceto.puntos) == 4 + 1 + 3


def test_las_caras_con_la_normal_al_reves_dan_el_mismo_boceto():
    """Un perfil mirando hacia abajo se dibuja en el marco XY de siempre: las coordenadas no se espejan."""
    b = f3d_bocetos.leer_bocetos(_sab(_sab_perfiles(normal=(0.0, 0.0, -1.0)).r))[0][0]
    assert b["marco"]["normal"] == [0.0, 0.0, 1.0] and _curvas(b["boceto"]) == {"linea": 5, "circulo": 1, "arco": 1}
    esquinas = {tuple(round(x, 6) for x in b["boceto"].coords(p)) for p in b["boceto"].puntos}
    assert {(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)} <= esquinas


def test_un_cuerpo_con_superficies_curvas_no_es_un_boceto():
    assert f3d_bocetos.leer_bocetos(_sab(_sab_cilindro().r)) == ([], [])
    assert f3d_bocetos.leer_bocetos(_sab(_sab_cubo().r)) == ([], [])               # seis planos, pero no coplanares


def test_un_bloque_que_no_es_sab_se_avisa_y_no_tumba_nada():
    bocetos, avisos = f3d_bocetos.leer_bocetos(b"no es un bloque SAB", "pieza")
    assert bocetos == [] and "pieza" in avisos[0]


def test_un_plano_desplazado_conserva_su_altura():
    b = f3d_bocetos.leer_bocetos(_sab(_sab_perfiles(z=2.0).r))[0][0]
    assert b["marco"]["origen"] == pytest.approx([0.0, 0.0, 20.0])


def test_la_tapa_de_una_extrusion_no_cuenta_como_otro_boceto():
    """Los perfiles guardan también las tapas de las extrusiones: la misma forma en otro plano paralelo. Queda la más
    cercana al origen."""
    uno = f3d_bocetos.leer_bocetos(_sab(_sab_perfiles(z=0.0).r))[0]
    tapa = f3d_bocetos.leer_bocetos(_sab(_sab_perfiles(z=-0.5).r))[0]
    otro = f3d_bocetos.leer_bocetos(_sab(_sab_perfiles(z=3.0, normal=(0.0, 0.0, -1.0)).r))[0]
    elegidos = f3d_bocetos.sin_repetidos(tapa + uno + otro)
    assert len(elegidos) == 1 and elegidos[0]["marco"]["origen"][2] == pytest.approx(0.0)


def test_el_tope_de_bocetos_avisa_lo_que_deja_afuera(monkeypatch):
    uno = f3d_bocetos.leer_bocetos(_sab(_sab_perfiles().r))[0] * 5
    monkeypatch.setattr(f3d_bocetos, "BOCETOS_MAX", 3)
    avisos = []
    assert len(f3d_bocetos.limitar(uno, avisos, "pieza")) == 3 and "primeros 3" in avisos[0]


def _f3d_con_bocetos(tmp_path, z=0.0):
    return _zip_f3d(tmp_path / "pieza.f3d", [(_CARPETA + "BREP.aaaa.smbh", _sab(_sab_cubo().r)),
                                             (_CARPETA + "BREP.bbbb.smb", _sab(_sab_perfiles(z=z).r))])


def test_abrir_un_f3d_crea_un_paso_boceto_con_su_plano(tmp_path):
    doc, _ = documento_desde_archivo(_f3d_con_bocetos(tmp_path))
    assert [o.TIPO for o in doc.operaciones] == ["operacion_base", "boceto"] and doc.marcador == 2
    op = doc.operaciones[1]
    assert op.nombre == "Boceto1" and op.p["plano"] == "XY"
    assert _curvas(op.boceto) == {"linea": 5, "circulo": 1, "arco": 1}
    assert len(doc.estado_final.cuerpos) == 1 and geo.volumen(next(iter(doc.estado_final.cuerpos.values())).forma) \
        == pytest.approx(1000.0, rel=1e-9)


def test_b1043_los_bocetos_de_un_f3d_entran_ocultos(tmp_path):
    doc, avisos = documento_desde_archivo(_f3d_con_bocetos(tmp_path))
    assert doc.propiedad("__navegador__", "ocultos", []) == [doc.operaciones[1].id]
    assert list(doc.estado_final.bocetos) == [doc.operaciones[1].id] and any("ocultos" in a for a in avisos)


def test_el_boceto_desplazado_va_sobre_su_marco(tmp_path):
    doc, _ = documento_desde_archivo(_f3d_con_bocetos(tmp_path, z=2.0))
    op = doc.operaciones[1]
    assert op.p["plano"] == "cara" and op.p["marco"]["origen"] == pytest.approx([0.0, 0.0, 20.0])
    assert doc.resultados[1].estado == "ok"


def test_un_f3d_con_bocetos_se_guarda_y_reabre_igual(tmp_path):
    from omnicad.io_archivos import proyecto
    doc, _ = documento_desde_archivo(_f3d_con_bocetos(tmp_path))
    ruta = tmp_path / "salida.omnicad"
    proyecto.guardar(doc, ruta)
    otro = proyecto.abrir(ruta)
    assert [o.TIPO for o in otro.operaciones] == ["operacion_base", "boceto"]
    assert _curvas(otro.operaciones[1].boceto) == {"linea": 5, "circulo": 1, "arco": 1}


def test_inspect_f3d_cuenta_los_bocetos(tmp_path):
    r = api.llamar(api.Sesion(), "inspect_f3d", {"path": str(_f3d_con_bocetos(tmp_path))})
    assert r["ok"], r
    assert r["result"]["sketches"] == {"count": 1, "curves": {"linea": 5, "circulo": 1, "arco": 1}}


def test_con_varios_componentes_los_bocetos_no_se_importan_y_se_avisa(tmp_path):
    """El bloque de bocetos no dice de qué componente es: con dos componentes no se adivina."""
    f3d = _zip_f3d(tmp_path / "dos.f3d", [(_CARPETA + "BREP.aaaa.smbh", _sab(_sab_cubo().r)),
                                          (_CARPETA + "BREP.cccc.smbh", _sab(_sab_cubo(lado=2.0).r)),
                                          (_CARPETA + "BREP.bbbb.smb", _sab(_sab_perfiles().r))])
    bocetos = []
    _, avisos = f3d_nativo.leer_componentes(f3d, bocetos=bocetos)
    assert bocetos == [] and any("1 bocetos" in a and "2 componentes" in a for a in avisos)
    doc, _ = documento_desde_archivo(f3d)
    assert [o.TIPO for o in doc.operaciones] == ["operacion_base"]


def test_el_boceto_sigue_la_matriz_del_unico_componente(tmp_path):
    """Un solo componente movido: sus bocetos van con él (aquí, 100 mm en X)."""
    from test_p11a_f3d_instancias import _Malla, _cuerpo, _f3d, _matriz, _nodo
    malla = _Malla()
    world = _nodo(0x10, 0xC0, _matriz(), _nodo(0x11, 0xC1, _matriz(10, 0, 0), _cuerpo(malla)))      # 10 cm = 100 mm
    ruta = _f3d(tmp_path, world, malla, [(_CARPETA + "BREP.aaaa.smbh", _sab(_sab_cubo().r)),
                                         (_CARPETA + "BREP.bbbb.smb", _sab(_sab_perfiles().r))])
    bocetos = []
    f3d_nativo.leer_componentes(ruta, bocetos=bocetos)
    assert len(bocetos) == 1 and bocetos[0]["marco"]["origen"] == pytest.approx([100.0, 0.0, 0.0])


def test_un_bloque_de_bocetos_que_falla_no_tumba_la_apertura(tmp_path, monkeypatch):
    def roto(*a, **k):
        raise AttributeError("entidad rara")
    monkeypatch.setattr(f3d_bocetos, "leer_bocetos", roto)
    doc, avisos = documento_desde_archivo(_f3d_con_bocetos(tmp_path))
    assert len(doc.estado_final.cuerpos) == 1 and [o.TIPO for o in doc.operaciones] == ["operacion_base"]
    assert any("bocetos de pieza no se pudieron leer" in a for a in avisos)


_FLUJO = "FusionAssetName[Active]/FusionDesignSegmentType1/BulkStream.dat"


def _con_flujo(tmp_path, orden):
    """Dos cubos (aaaa de 1 cm, cccc de 6 cm) y el bloque de bocetos bbbb, más un flujo de diseño que nombra los archivos
    en `orden`, con basura de por medio (como el de Fusion: cada componente junto a sus bocetos)."""
    flujo = b"".join(b"\x01" * 4000 + f"BREP.{n}".encode("utf-16-le") for n in orden)
    return _zip_f3d(tmp_path / "dos.f3d", [(_CARPETA + "BREP.aaaa.smbh", _sab(_sab_cubo().r)),
                                           (_CARPETA + "BREP.cccc.smbh", _sab(_sab_cubo(lado=6.0).r)),
                                           (_CARPETA + "BREP.bbbb.smb", _sab(_sab_perfiles().r)), (_FLUJO, flujo)])


def test_con_varios_componentes_el_flujo_liga_los_bocetos_con_su_componente(tmp_path):
    """P-11l: el flujo pone el bloque de bocetos junto al cubo grande y la caja lo confirma: entra."""
    f3d = _con_flujo(tmp_path, ["aaaa.smbh", "cccc.smbh", "bbbb.smb"])
    bocetos = []
    f3d_nativo.leer_componentes(f3d, bocetos=bocetos)
    assert len(bocetos) == 1
    doc, _ = documento_desde_archivo(f3d)
    assert [o.TIPO for o in doc.operaciones] == ["operacion_base", "boceto"]


def test_con_varios_componentes_si_la_caja_no_confirma_el_boceto_no_entra(tmp_path):
    """El flujo lo pone junto al cubo chico, que no contiene sus puntos: dos pruebas que no coinciden, no se importa."""
    f3d = _con_flujo(tmp_path, ["cccc.smbh", "aaaa.smbh", "bbbb.smb"])
    bocetos = []
    _, avisos = f3d_nativo.leer_componentes(f3d, bocetos=bocetos)
    assert bocetos == [] and any("1 bocetos" in a and "2 componentes" in a for a in avisos)


def _dos_bocetos_y_flujo(tmp_path, orden, extra=()):
    """Cubo aaaa de 1 cm, cubo cccc de 6 cm y bloques de bocetos: bbbb con dos bocetos (uno dentro del cubo grande y una
    copia corrida 7 cm en X, fuera de todo) y dddd con uno solo dentro del cubo grande; el flujo nombra los archivos de
    `orden`, cada uno precedido por su cantidad de bytes de relleno (un `bytes` va tal cual); `extra`, más archivos."""
    m = _sab_perfiles()
    _sab_perfiles(m=m, dx=7.0)
    def nombre(n, ident=None):      # con `ident`, el registro del formato nuevo: 0x01, id, 7 ceros y el largo
        texto = f"BREP.{n}".encode("utf-16-le")
        if ident is None:
            return texto
        return b"\x01" + ident.to_bytes(4, "little") + bytes(7) + (len(texto) // 2).to_bytes(4, "little") + texto
    flujo = b"".join(e if isinstance(e, bytes) else b"\x01" * e[0] + nombre(*e[1:]) for e in orden)
    return _zip_f3d(tmp_path / "dos.f3d", [(_CARPETA + "BREP.aaaa.smbh", _sab(_sab_cubo().r)),
                                           (_CARPETA + "BREP.cccc.smbh", _sab(_sab_cubo(lado=6.0).r)),
                                           (_CARPETA + "BREP.bbbb.smb", _sab(m.r)),
                                           (_CARPETA + "BREP.dddd.smb", _sab(_sab_perfiles(dx=0.5).r)), (_FLUJO, flujo),
                                           *extra])


def _cita(id_smb, id_smbh):
    """Registro de componente del flujo: cita el id de su `.smb` y, unos bytes después, el de su `.smbh`."""
    return b"\x01" + id_smb.to_bytes(4, "little") + bytes(20) + b"\x01" + id_smbh.to_bytes(4, "little") + bytes(8)


def test_con_par_firme_y_la_caja_que_confirma_la_mitad_entra_el_bloque_entero(tmp_path):
    """P-11l: bbbb y cccc se eligen uno al otro en el flujo (par firme) y la caja confirma uno de sus dos bocetos: la caja
    prueba el par, así que entra también el que sobresale (como los perfiles de un corte, CARTERA GOTICA)."""
    f3d = _dos_bocetos_y_flujo(tmp_path, [(9, "aaaa.smbh"), (4000, "cccc.smbh"), (500, "bbbb.smb"), (1500, "dddd.smb")])
    bocetos = []
    _, avisos = f3d_nativo.leer_componentes(f3d, bocetos=bocetos)
    assert sorted(b["marco"]["origen"] == [0.0, 0.0, 0.0] for b in bocetos) == [True, True, True]
    assert len(bocetos) == 3 and not any("no se importaron" in a for a in avisos)


def test_sin_par_firme_cada_boceto_necesita_su_caja(tmp_path):
    """dddd queda más cerca de cccc que bbbb, así que bbbb no es par firme: de sus dos bocetos entra solo el confirmado."""
    f3d = _dos_bocetos_y_flujo(tmp_path, [(9, "aaaa.smbh"), (4000, "cccc.smbh"), (500, "dddd.smb"), (1000, "bbbb.smb")])
    bocetos = []
    _, avisos = f3d_nativo.leer_componentes(f3d, bocetos=bocetos)
    assert len(bocetos) == 2 and any("1 bocetos" in a and "2 componentes" in a for a in avisos)


def test_con_la_cita_del_flujo_el_par_es_seguro_aunque_la_caja_no_alcance(tmp_path):
    """P-11l: bbbb no es par firme por cercanía, pero el registro de su componente cita su id y el de cccc (CARTERA
    GOTICA, EXTRUSOR SHERPA): entran sus dos bocetos, también el que sobresale del cubo."""
    f3d = _dos_bocetos_y_flujo(tmp_path, [_cita(207, 100), (9, "aaaa.smbh"), (4000, "cccc.smbh", 100),
                                          (500, "dddd.smb"), (1000, "bbbb.smb", 207)])
    bocetos = []
    _, avisos = f3d_nativo.leer_componentes(f3d, bocetos=bocetos)
    assert len(bocetos) == 3 and not any("no se importaron" in a for a in avisos)


def test_los_bocetos_de_una_version_vieja_del_componente_no_se_importan_ni_se_avisan(tmp_path):
    """P-11l: eeee es una versión vieja de cccc (el mismo cubo, marca de tiempo anterior: `_sin_repetidos` la descarta) y
    el flujo liga ffff con eeee: su boceto no está en el diseño actual (CARTERA GOTICA, 25 bocetos)."""
    viejo = _sab_cubo(lado=6.0)
    for _, campos in viejo.r:
        if campos and campos[-1] == 1.79e15:
            campos[-1] = 1.7e15
    f3d = _dos_bocetos_y_flujo(tmp_path, [_cita(315, 300), (9, "aaaa.smbh"), (4000, "cccc.smbh"), (500, "bbbb.smb"),
                                          (1500, "dddd.smb"), (9000, "eeee.smbh", 300), (500, "ffff.smb", 315)],
                               [(_CARPETA + "BREP.eeee.smbh", _sab(viejo.r)),
                                (_CARPETA + "BREP.ffff.smb", _sab(_sab_perfiles(dx=20.0).r))])
    bocetos = []
    _, avisos = f3d_nativo.leer_componentes(f3d, bocetos=bocetos)
    assert len(bocetos) == 3 and not any("no se importaron" in a for a in avisos)


def test_los_bocetos_de_la_raiz_van_en_el_mundo(tmp_path):
    """P-11l: el primer registro de componente del flujo cita ffff y ningún `.smbh`: es la raíz (EXTRUSOR SHERPA), sus
    bocetos van sin mover y los confirma la caja del diseño entero, aunque el `.smbh` vecino sea el cubo chico."""
    raiz = b"\x01" + (400).to_bytes(4, "little") + bytes(40)
    f3d = _dos_bocetos_y_flujo(tmp_path, [raiz, (9, "aaaa.smbh"), (10, "ffff.smb", 400), (4000, "cccc.smbh"),
                                          (500, "bbbb.smb"), (1500, "dddd.smb")],
                               [(_CARPETA + "BREP.ffff.smb", _sab(_sab_perfiles(dx=0.3).r))])
    bocetos = []
    _, avisos = f3d_nativo.leer_componentes(f3d, bocetos=bocetos)
    assert len(bocetos) == 4 and not any("no se importaron" in a for a in avisos)


# ---------------------------------------------------------------- H51: las aristas que no entran se avisan
def _abrir(tmp_path):
    return api.llamar(api.Sesion(), "open_document", {"path": str(_f3d_con_bocetos(tmp_path))})


def test_h51_pasado_el_tope_de_trazos_se_dice_cuantos_faltan(tmp_path, monkeypatch):
    monkeypatch.setattr(f3d_bocetos, "CURVAS_MAX", 3)
    r = _abrir(tmp_path)
    assert r["ok"] and any("no se pudieron traer 4 aristas: 4 por pasar el tope de 3" in a for a in r["avisos"]), r


def test_h51_una_arista_que_falla_o_de_un_tipo_desconocido_se_avisa(tmp_path, monkeypatch):
    def roto(*_a):
        raise ValueError("arista dañada")

    nuevo = _Modelo.nuevo
    monkeypatch.setattr(_Modelo, "nuevo", lambda self, tipo, *a: nuevo(self, tipo.replace("ellipse-", "rara-"), *a))
    monkeypatch.setattr(f3d_bocetos._Constructor, "_linea", roto)
    bocetos, avisos = f3d_bocetos.leer_bocetos(_sab(_sab_perfiles().r), "pieza")
    assert bocetos == [] and len(avisos) == 1                    # no entró nada: se dice igual
    assert "no se pudieron traer 7 aristas: 5 con datos que no se pudieron leer, 2 de un tipo" in avisos[0]


def test_h51_la_tapa_repetida_no_duplica_la_cuenta(monkeypatch):
    monkeypatch.setattr(f3d_bocetos, "CURVAS_MAX", 3)
    copias = [b for z in (0.0, -0.5) for b in f3d_bocetos.leer_bocetos(_sab(_sab_perfiles(z=z).r))[0]]
    avisos = []
    f3d_bocetos.limitar(f3d_bocetos.sin_repetidos(copias), avisos, "pieza")
    assert len(avisos) == 1 and "traer 4 aristas" in avisos[0]
