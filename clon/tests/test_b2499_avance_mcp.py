"""B-2499: `export_animation_video` y `motion_study` informan avance por MCP cuando el cliente lo pide."""
import pytest
from mcp.client import Client
from test_api_ensamble import dos_cajas
from test_servidor_mcp import correr, memoria

from omnicad import api


def _llamar(sesion, nombre, args):
    avances = []

    async def anotar(progreso, total, mensaje):
        avances.append((progreso, total, mensaje))

    async def caso():
        async with Client(memoria(sesion)) as c:
            return await c.call_tool(nombre, args, progress_callback=anotar)

    r = correr(caso())
    assert not r.is_error, r.content[0].text
    assert sesion.al_avanzar is None                  # no queda enganchado a un pedido que ya terminó
    return avances


def test_motion_study_informa_un_avance_por_valor():
    s, base, bloque = dos_cajas()
    assert api.llamar(s, "create_joint", {"origin1": "<Z", "body1": bloque, "origin2": ">Z", "body2": base,
                                          "joint_type": "revolute"})["ok"]
    avances = _llamar(s, "motion_study", {"joint": "Unión1", "values": [0, 90, 180]})
    assert [(p, t) for p, t, _ in avances] == [(1, 3), (2, 3), (3, 3)] and "2 de 3" in avances[1][2]


@pytest.mark.parametrize("formato", ["gif", "png"])
def test_export_animation_video_informa_un_avance_por_cuadro(tmp_path, formato):
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 5, "width": 5, "height": 5})["ok"]
    assert api.llamar(s, "create_storyboard", {"name": "Video"})["ok"]
    cid = next(iter(s.doc.estado_final.cuerpos))
    assert api.llamar(s, "add_animation_action", {"storyboard": "Video", "bodies": [cid], "translation": [20, 0, 0],
                                                  "start": 0, "duration": 2})["ok"]
    ruta = tmp_path / ("a.gif" if formato == "gif" else "cuadros")
    avances = _llamar(s, "export_animation_video", {"path": str(ruta), "format": formato, "width": 32,
                                                    "height": 24, "fps": 1})
    total = 4 if formato == "gif" else 3              # el GIF suma el paso de escribir el archivo
    assert [(p, t) for p, t, _ in avances] == [(n, total) for n in range(1, total + 1)]
