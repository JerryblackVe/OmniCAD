# -*- coding: utf-8 -*-
"""scripts/registrar_uso_video.py (P-628): filtro por ventana, agrupado de clics y lectura del registro de uso.
El gancho de Windows no se prueba acá."""
import importlib.util
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
_espec = importlib.util.spec_from_file_location("registrar_uso_video", RAIZ / "scripts" / "registrar_uso_video.py")
rv = importlib.util.module_from_spec(_espec)
_espec.loader.exec_module(rv)


def _clic(a, t, x, y, boton="izquierdo", frente=True, x2=None, y2=None, dur=0.05, texto=""):
    a.evento("abajo", t, frente, x, y, boton, texto)
    return a.evento("arriba", t + dur, frente, x if x2 is None else x2, y if y2 is None else y2, boton)


def test_solo_omnicad():
    assert rv.es_omnicad(r"C:\Program Files\OmniCAD\OmniCAD.exe", [])
    assert rv.es_omnicad(r"C:\v\Scripts\python.exe", ["python.exe", "OmniCAD.py"])
    assert rv.es_omnicad(r"C:\v\pythonw.exe", ["pythonw", "-X", "utf8", r"D:\PROGRAMA\clon\OmniCAD.py", "a.omnicad"])
    for exe, argv in ((r"C:\Windows\notepad.exe", ["notepad", "OmniCAD.py"]),
                      (r"C:\x\omnicad-cli.exe", []),
                      (r"C:\p\python.exe", ["python", "otro.py", "OmniCAD.py"]),
                      (r"C:\p\pythonw.exe", ["pythonw", "-m", "idlelib", "OmniCAD.py"]),
                      (r"C:\p\python.exe", [])):
        assert not rv.es_omnicad(exe, argv), argv


def test_clic_doble_clic_y_arrastre():
    a = rv.Agrupador(100.0, origen=(-1920, 0))
    assert _clic(a, 101, -1820, 50) == {"t": 1.0, "orden": "clic", "x": 100, "y": 50, "texto": ""}
    assert _clic(a, 101.2, -1819, 51)["orden"] == "doble_clic"
    assert _clic(a, 101.4, -1819, 51)["orden"] == "clic"          # un tercer clic no es otro doble
    assert _clic(a, 105, -1819, 51)["orden"] == "clic"            # lejos en el tiempo
    d = _clic(a, 106, -1900, 10, x2=-1800, y2=40, dur=0.5, boton="medio")
    assert d == {"t": 6.0, "orden": "arrastre", "x": 20, "y": 10, "texto": "", "x2": 120, "y2": 40,
                 "dur": 0.5, "boton": "medio"}
    assert _clic(a, 107, 0, 0, boton="derecho")["orden"] == "clic_derecho"
    assert _clic(a, 108, 0, 0, texto="shift")["texto"] == "shift"


def test_con_otra_ventana_al_frente_no_sale_nada():
    a = rv.Agrupador(0.0)
    assert _clic(a, 1, 10, 10, frente=False) is None
    for tipo in ("rueda", "tecla", "comando", "marca"):
        assert a.evento(tipo, 2, False, 5, 5, texto="secreto") is None
    a.evento("abajo", 3, False, 10, 10, "izquierdo")             # apretó afuera, soltó sobre la app
    assert a.evento("arriba", 3.1, True, 10, 10, "izquierdo") is None
    a.evento("abajo", 4, True, 10, 10, "izquierdo")              # apretó en la app, soltó con otra al frente
    assert a.evento("arriba", 4.1, False, 500, 500, "izquierdo") is None
    assert a.evento("arriba", 4.2, True, 500, 500, "izquierdo") is None


def test_rueda_y_tecla():
    a = rv.Agrupador(0.0)
    assert a.evento("rueda", 1, True, 3, 4, n=-1) == {"t": 1, "orden": "rueda", "x": 3, "y": 4, "texto": "", "n": -1}
    assert a.evento("tecla", 2, True, texto="ctrl+z") == {"t": 2, "orden": "tecla", "x": None, "y": None,
                                                          "texto": "ctrl+z"}


def test_comandos_del_registro_solo_lo_nuevo(tmp_path):
    def ev(tipo, **datos):
        return json.dumps({"tipo": tipo, "datos": datos, "ts": "2026-12-31T10:00:00.500+00:00", "seq": 1}) + "\n"

    ruta = tmp_path / "sesion_a_0001.jsonl"
    ruta.write_text(ev("atajo", accion="viejo"), encoding="utf-8")
    s = rv.Seguidor(tmp_path)
    with open(ruta, "a", encoding="utf-8") as f:
        f.write(ev("boton_cinta", accion="extruir") + ev("clic", objetivo="v") + "rota\n" + ev("atajo")[:10])
    assert [n for _, n in s.nuevos()] == ["extruir", ""]
    with open(ruta, "a", encoding="utf-8") as f:
        f.write(ev("atajo")[10:])
    (tmp_path / "sesion_b_0001.jsonl").write_text(ev("comando_resultado", comando="empalme"), encoding="utf-8")
    assert sorted(n for _, n in s.nuevos()) == ["", "empalme"]
    assert list(s.nuevos()) == []
