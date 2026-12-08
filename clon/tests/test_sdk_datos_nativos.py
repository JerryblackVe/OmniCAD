"""P-274: validación, copia y lectura de datos sin motor ni OCC."""
import json

import pytest

from omnicad import sdk_datos_nativos as datos


def _archivo(tmp_path, formato, contenido):
    ruta = tmp_path / f"medición.{formato}"
    ruta.write_bytes(contenido)
    return ruta


@pytest.mark.parametrize("valor", [{}, [], {"x": {"a": [1, 2.5]}}])
def test_json(tmp_path, valor):
    contenido = json.dumps(valor).encode()
    origen = _archivo(tmp_path, "json", contenido)
    resultado = datos.leer_datos(origen, "json")
    assert resultado.leer() == valor
    assert resultado.resumen == {"bytes": len(contenido), "keys": list(valor) if isinstance(valor, dict) else []}
    copia = tmp_path / "copia.json"
    datos.copiar_datos(origen, copia, "json")
    assert copia.read_bytes() == origen.read_bytes() == contenido


@pytest.mark.parametrize("contenido,mensaje", [
    (b'{"x":{"a":1,"a":2}}', "Clave repetida"),
    (b"[" * 65 + b"0" + b"]" * 65, "profundo"),
    (b'{"x":NaN}', "Número no finito"),
    (b'{"x":1e999}', "Número no finito"),
    (b'"\\ud800"', "Texto inválido"),
    (b'{"\\ud800": 1}', "Texto inválido"),
    (b"9" * 5000, "Número JSON inválido"),
    (b'"\xff"', "UTF-8"),
    (b'{"x":}', "fila 1"),
])
def test_json_invalido(tmp_path, contenido, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        datos.leer_datos(_archivo(tmp_path, "json", contenido), "json")


def test_json_profundidad_64_y_claves(tmp_path):
    contenido = b"[" * 64 + b"0" + b"]" * 64
    assert datos.leer_datos(_archivo(tmp_path, "json", contenido), "json").resumen["keys"] == []
    valor = {str(i): i for i in range(100)}
    resultado = datos.leer_datos(_archivo(tmp_path, "json", json.dumps(valor).encode()), "json")
    assert resultado.resumen["keys"] == list(valor)[:50]


def test_json_grande_exportable(tmp_path):
    contenido = json.dumps({"x": "a" * (2**21)}).encode()
    resultado = datos.leer_datos(_archivo(tmp_path, "json", contenido), "json")
    with pytest.raises(datos.SalidaDemasiadoGrande, match="exportalo"):
        resultado.leer()
    assert resultado.exportar(tmp_path / "copia.json").read_bytes() == contenido


@pytest.mark.parametrize("contenido,filas", [(b"a,b\n", []),
    (b'\xef\xbb\xbfa,b\r\n"uno,dos",=CMD(1)\r\n', [["uno,dos", "=CMD(1)"]]),
    (b'a,b\n"uno\ndos",3\n', [["uno\ndos", "3"]])])
def test_csv(tmp_path, contenido, filas):
    resultado = datos.leer_datos(_archivo(tmp_path, "csv", contenido), "csv")
    assert resultado.resumen == {"bytes": len(contenido), "rows": len(filas), "columns": 2, "header": ["a", "b"]}
    assert resultado.leer() == filas


@pytest.mark.parametrize("contenido,mensaje", [(b"", "encabezado"), (b",b\n", "encabezado"),
    (b"a,b\n1\n", "fila 2"), (b'a,b\n"1,2\n', "CSV inválido"), (b"a,b\n\xff,2\n", "UTF-8")])
def test_csv_invalido(tmp_path, contenido, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        datos.leer_datos(_archivo(tmp_path, "csv", contenido), "csv")


def test_pagina_csv(tmp_path):
    contenido = ("a,b\n" + "".join(f"{i},{i * 2}\n" for i in range(10000))).encode()
    resultado = datos.leer_datos(_archivo(tmp_path, "csv", contenido), "csv")
    assert resultado.resumen["rows"] == 10000
    assert resultado.leer(9990, 100) == [[str(i), str(i * 2)] for i in range(9990, 10000)]
    assert resultado.leer(10000, 100) == []
    for offset, limit in [(-1, 1), (0, 0), (0, 1001), (True, 1)]:
        with pytest.raises(ValueError, match="Página"):
            resultado.leer(offset, limit)


def test_topes_y_archivo_borrado(tmp_path, monkeypatch):
    ruta = _archivo(tmp_path, "csv", b"a,b\n1,2\n3,4\n")
    monkeypatch.setattr(datos, "TOPE_FILAS", 1)
    with pytest.raises(ValueError, match="demasiadas filas"):
        datos.leer_datos(ruta, "csv")
    monkeypatch.setattr(datos, "TOPE_COLUMNAS", 1)
    with pytest.raises(ValueError, match="demasiadas columnas"):
        datos.leer_datos(ruta, "csv")
    monkeypatch.setattr(datos, "TOPE_CSV", 1)
    with pytest.raises(ValueError, match="tamaño"):
        datos.leer_datos(ruta, "csv")
    ruta.unlink()
    with pytest.raises(ValueError, match="No se encuentra"):
        datos.copiar_datos(ruta, tmp_path / "copia.csv", "csv")
    assert not (tmp_path / "copia.csv").exists()


def test_previa_json_acotada(tmp_path):
    resultado = datos.leer_datos(_archivo(tmp_path, "json", b'{"x":[1,2]}'), "json")
    assert datos.vista_previa(resultado) == '{\n  "x": [\n    1,\n    2\n  ]\n}'
    contenido = json.dumps(list(range(1000))).encode()
    resultado = datos.leer_datos(_archivo(tmp_path, "json", contenido), "json")
    previa = datos.vista_previa(resultado)
    assert len(previa.splitlines()) == 200 and previa.endswith("…")
    resultado = datos.leer_datos(_archivo(tmp_path, "json", b'"' + b'x' * (2**21) + b'"'), "json")
    assert "exportá" in datos.vista_previa(resultado)


def test_previa_csv_texto_y_20_filas(tmp_path):
    contenido = ('a,b\n' + '"<b>texto</b>",=CMD(1)\n' + '1,2\n' * 18 + '20,20\n21,21\n').encode()
    resultado = datos.leer_datos(_archivo(tmp_path, "csv", contenido), "csv")
    previa = datos.vista_previa(resultado)
    assert "<b>texto</b> | =CMD(1)" in previa
    assert "20 | 20" in previa and "21 | 21" not in previa
    assert len(previa.splitlines()) == 22


def test_previa_csv_celdas_grandes(tmp_path):
    contenido = (','.join('c' + str(i) for i in range(1000)) + '\n' + ','.join('x' * 200 for _ in range(1000))).encode()
    resultado = datos.leer_datos(_archivo(tmp_path, "csv", contenido), "csv")
    previa = datos.vista_previa(resultado)
    assert len(previa) <= 32_000 and previa.endswith("…")
    assert "x" * 127 + "…" in previa
