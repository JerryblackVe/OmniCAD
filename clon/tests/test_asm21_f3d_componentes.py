"""ASM-21: abrir un .f3d conserva los componentes (cada cuerpo en el suyo), como el ensamble de Fusion."""
import numpy as np

from omnicad.io_archivos import abrir_externo, f3d_nativo
from omnicad.nucleo import geometria as geo


def _parte(nombre, marcos=1, dx=0.0):
    forma = geo.caja(10, 10, 10, (dx, 0, 0))
    return {"forma": forma, "tipo": "solido", "bloque": 0, "nombre": nombre, "oculto": False,
            "marcos": [np.eye(4) for _ in range(marcos)]}


def _abrir(tmp_path, monkeypatch, partes):
    ruta = tmp_path / "ensamble.f3d"
    ruta.write_bytes(b"x")
    monkeypatch.setattr(f3d_nativo, "leer_componentes", lambda *a, **k: (partes, []))
    return abrir_externo.documento_desde_archivo(ruta)[0].estado_final


def test_cada_componente_del_f3d_queda_con_sus_cuerpos(tmp_path, monkeypatch):
    # «Panel» tiene 2 cuerpos (hermanos); «Perno» uno; hay 2 copias de «Tapa» (Panel:1/Tapa:2 en Fusion)
    estado = _abrir(tmp_path, monkeypatch, [_parte("Panel"), _parte("Panel", dx=20), _parte("Perno", dx=40),
                                            _parte("Tapa", marcos=2, dx=60)])
    nombres = {k: v["nombre"] for k, v in estado.componentes.items()}
    assert sorted(nombres.values()) == ["Panel", "Perno", "Tapa:1", "Tapa:2"]
    de = {}
    for c in estado.cuerpos.values():
        de.setdefault(nombres[c.componente], []).append(c.nombre)
    assert len(de["Panel"]) == 2 and len(de["Perno"]) == 1 and len(de["Tapa:1"]) == 1 and len(de["Tapa:2"]) == 1
    assert all(v["padre"] == "" for v in estado.componentes.values())
    assert all(geo.es_valida(c.forma) for c in estado.cuerpos.values())


def test_un_f3d_sin_nombres_de_componente_queda_como_antes(tmp_path, monkeypatch):
    estado = _abrir(tmp_path, monkeypatch, [_parte(None), _parte(None, dx=20)])
    assert estado.componentes == {} and all(c.componente == "" for c in estado.cuerpos.values())


def test_la_receta_vieja_sin_componentes_sigue_abriendo():
    from omnicad.timeline.operaciones import OpOperacionBase
    from omnicad.nucleo import intercambio
    op = OpOperacionBase("op1", "Base", cuerpos=[{"id": "op1.c1", "nombre": "A", "tipo": "solido", "apariencia": None,
                                                  "brep": intercambio.brep_a_texto(geo.caja(5, 5, 5))}])
    assert op.p["componentes"] == {}
    assert OpOperacionBase.PARAMS["componentes"] == {}


def test_guardar_y_reabrir_conserva_los_componentes(tmp_path, monkeypatch):
    from omnicad.io_archivos import proyecto
    ruta = tmp_path / "ensamble.f3d"
    ruta.write_bytes(b"x")
    monkeypatch.setattr(f3d_nativo, "leer_componentes",
                        lambda *a, **k: ([_parte("A"), _parte("B", dx=20)], []))
    doc = abrir_externo.documento_desde_archivo(ruta)[0]
    destino = tmp_path / "x.omnicad"
    proyecto.guardar(doc, destino)
    otra = proyecto.abrir(destino)
    assert sorted(v["nombre"] for v in otra.estado_final.componentes.values()) == ["A", "B"]
