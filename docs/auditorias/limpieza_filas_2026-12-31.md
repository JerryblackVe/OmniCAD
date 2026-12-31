# Limpieza de la lista de fallas (31/12/2026)

Base: `item/V052` en 4f30e1b67 (la 0.5.2 en curso). Alcance: filas de nivel 2 y 3 de `docs/seguimiento/bugs.md`
(no `despues.md`). No se cambió código.

**Revisadas 361 (185 de nivel 2, 176 de nivel 3). Sacadas 9 (5 arregladas, 4 repetidas, 0 «ya no existe»). Siguen 352.**
Fuera por estar en trabajo: B-2465, B-2469, B-2470, B-2473, B-2477 (y los ID que pidió el maestro).

«Sigue» incluye «no lo pude comprobar»: muchas piden Windows, mouse real, Fusion, medidas de la PC o no tienen un caso
exacto, y varias se miraron solo por `grep` e historial. El motivo por fila está en `~/coordinador/limpieza/res_*.tsv`.
Para integrar: `~/coordinador/limpieza/sacar.tsv` (ID, motivo, comando).

## Sacadas

| ID | Motivo | Prueba (desde la raíz del repo) |
|---|---|---|
| B-2246 | ARREGLADA | `cd clon && QT_QPA_PLATFORM=offscreen PYTHONPATH=$PWD /home/ubuntu/OmniCAD/clon/.venv/bin/python ../scripts/turno.py --lugares 5 -- /home/ubuntu/OmniCAD/clon/.venv/bin/python -m pytest tests/test_sdk_timeline.py -k "cara_curva or hoja" -q` |
| B-2247 | ARREGLADA | `cd clon && QT_QPA_PLATFORM=offscreen PYTHONPATH=$PWD /home/ubuntu/OmniCAD/clon/.venv/bin/python ../scripts/turno.py --lugares 5 -- /home/ubuntu/OmniCAD/clon/.venv/bin/python -m pytest tests/test_arrastre_sin_romper.py::test_tangente_en_la_copia_de_un_desfase_con_100_puntos -m lento -q` |
| B-2336 | ARREGLADA | `bash ~/coordinador/limpieza/prueba_04/r.sh ~/coordinador/limpieza/prueba_04/b2336.py  (cut saca 7,07 mm3 en las posiciones; antes 0: b2336_antes.txt)` |
| B-2442 | ARREGLADA | `bash ~/coordinador/limpieza/prueba_04/r.sh ~/coordinador/limpieza/prueba_04/b2442.py  (x150 y x200 ok y válidas; antes fallaban: b2442_antes.txt)` |
| B-1182 | ARREGLADA | `cd clon && QT_QPA_PLATFORM=offscreen PYTHONPATH=$PWD /home/ubuntu/OmniCAD/clon/.venv/bin/python ../scripts/turno.py --lugares 5 -- /home/ubuntu/OmniCAD/clon/.venv/bin/python -m pytest tests/test_b366_eliminar_varios.py -q` |
| B-2433 | REPETIDA de B-2463 | `grep -E '^\\| B-24(33\|63) ' docs/seguimiento/bugs.md; grep -n 'hay algo en' clon/omnicad/sdk_proceso.py` |
| B-1999 | REPETIDA de B-1927 | `grep -E '^\\| (B-1927\|B-1999\|B-2023\|B-2255) ' docs/seguimiento/bugs.md  (las cuatro: mismo test test_abrir_el_panel_y_aceptar_no_esperan)` |
| B-2023 | REPETIDA de B-1927 | `grep -E '^\\| (B-1927\|B-1999\|B-2023\|B-2255) ' docs/seguimiento/bugs.md  (las cuatro: mismo test test_abrir_el_panel_y_aceptar_no_esperan)` |
| B-2255 | REPETIDA de B-1927 | `grep -E '^\\| (B-1927\|B-1999\|B-2023\|B-2255) ' docs/seguimiento/bugs.md  (las cuatro: mismo test test_abrir_el_panel_y_aceptar_no_esperan)` |

Los tests de B-2246, B-2247, B-1182 y los guiones de B-2336 y B-2442 se volvieron a correr al cerrar: en verde.

## Para mirar

- B-1927 (queda): al sacar B-2255, conviene sumarle su dato: el test falla siempre si hay `__pycache__`.
- B-2102 y B-1107: propuestas para sacar y dejadas. B-2102 pide probar el plugin Trazador, que no es lo mismo que
  B-2332; la causa de B-1107 es inferida (la fila no guardó el mensaje).
- B-2453 y B-2458 solo esperan la prueba con un novato (UX-19).
- B-1976 tiene su cierre en `item/B-1976` (b4c3f01d5), sin integrar.
- B-1388: se cerraría si la barra de pasos no cuenta como campo (quedan 5).
- Visto de paso, sin fila comprobada: `scripts/auditoria_tarjetas.py` marca `empalme_3d` con 8 campos a la vista (UX-5).
- Un guion del lote 09 corrió sin `OMNICAD_SIN_FABRICA` y cargó los plugins de `~/.local/share/OmniCAD` del servidor
  (caso B-2317); avisó `.aislamiento` ocupada en Anotaciones y Patrones PRO.
