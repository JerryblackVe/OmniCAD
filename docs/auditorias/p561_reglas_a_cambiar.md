# P-561 · Reglas de CLAUDE.md y AGENTS.md a cambiar por el recorte de impresión 3D (idea 17)

Buscado con `grep -niE "chapa|sustentab|sheet|\.shx|generativ|fabricaci|electr[óo]nica"` en `CLAUDE.md` y `AGENTS.md`
(19/12/2026, sobre la rama `item/P-560`). Esta sesión no edita `CLAUDE.md`: lo edita el chat maestro.

## `CLAUDE.md`: 1 línea

| Línea | Hoy | Pasa a |
|---|---|---|
| 56 (REGLA ESTRICTA › Prioridad 2) | `- **Prioridad 2**, después: render, animación, simulación, malla, plástico, chapa, dibujo y el resto.` | `- **Prioridad 2**, después: render, animación, simulación, malla, plástico, dibujo y el resto.` |

## `AGENTS.md`: nada

- La fila `clon/omnicad/nucleo/` del mapa de carpetas ya no nombra la chapa (`sólidos, malla, superficies, análisis, fijaciones`).
- La receta A ya usa `ops_calibracion` como ejemplo del import al pie de `operaciones.py` (ya no `ops_chapa`).
- Ninguna otra línea nombra chapa, sustentabilidad ni .shx.

## Lo que NO cambia (a propósito)

- `docs/coordinacion.md:164` y `:166`: la tabla de carpetas de `docs/fusion_docs/` nombra CHAPA, FABRICACIÓN, ELECTRÓNICA y
  GENERATIVO porque son carpetas de la ayuda de Fusion, que sigue existiendo como referencia (regla 6).
- `docs/auditoria_extruir.md`, `auditoria_herramientas_3d.md`, `auditoria_modificar.md` y `auditorias/auditoria_patrones_2026-11-16.md`
  (y sus filas en `docs/README.md`): auditorías históricas contra Fusion; dicen «CHAPA» como el espacio que se auditó entonces.
- `TIPOS_QUITADOS` (`timeline/operaciones.py`) y `tests/test_p559_tipo_quitado.py`: el aviso a un proyecto viejo con chapa.
- Las tres fuentes `OmniCAD … SHX` propias (`nucleo/fuentes.py`): se quitaron solo los `.shx` de usuario.
