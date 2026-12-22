# Reparación de Boceto: registro (diciembre de 2026)

Los números H1 a H132 son los de `/home/ubuntu/auditoria_boceto/REPORTE_BOCETO.md` (servidor de Oracle), **no** los ítems
`H-nnn` de `docs/seguimiento/`. Estados: Pendiente, Reparado, Ya no pasa, Falta ver en Windows, Bloqueado (con el motivo y
lo que se intentó).

| Hallazgo | Gravedad | Estado | Causa | Test | Commit |
|---|---|---|---|---|---|
| H1 | bloqueante | Reparado | `terminar` desarmaba el editor antes de saber si el documento tomaba el boceto | `clon/tests/test_boceto_reparacion.py::test_h1_cita_circular_el_editor_sigue_con_todo` (y los otros `test_h1_*`) | 3d57fff3, e5fc2591, f1d84257, 5131c262, cbfafab4 |
| H2 | alta | Reparado | Cada letra se guardaba solo con firma y centroide: al cambiar el texto se repartían por cercanía | `clon/tests/test_boceto_texto_extruido.py::test_h2_el_texto_entero_sigue_al_texto` (y los otros `test_h2_*`) | 5cf12161 |
| H3 | alta | Falta ver en Windows | Transformar movía los puntos pero no la dirección, separación ni centro que guarda el patrón | `clon/tests/test_boceto_reparacion.py::test_h3_patron_rectangular_completo_va_junto` (y los otros `test_h3_*`) | 102c1602, e1cb9da8 |
| H4 | alta | Pendiente | | | |
| H5 | alta | Falta ver en Windows | La spline cerrada se trataba como abierta: sin extremos, `KeyError` | `clon/tests/test_boceto_reparacion.py::test_h5_cortar_una_spline_cerrada_une_por_la_costura` | b9dbc9a6, 136addd2, 9ae47e19, d91d9399 |
| H6 | alta | Falta ver en Windows | La pasada previa giraba las líneas, pero la corrida exacta seguía anclada en el dibujo viejo y acortaba la girada | `clon/tests/test_boceto_reparacion.py::test_h6_la_cota_de_angulo_gira_y_conserva_los_largos` | 55b40a98 |
| H7 | alta | Falta ver en Windows | `editar_patron` borraba las copias en cascada, con todo lo que usaba sus puntos | `clon/tests/test_boceto_reparacion.py::test_h7_la_linea_propia_sigue_unida_a_la_copia` (y los otros `test_h7_*`) | e1cb9da8 |
| H8 | alta | Falta ver en Windows | La cota del ancho iba en el arco de menor radio, que con un ancho grande no es una tapa | `clon/tests/test_boceto_reparacion.py::test_h8_el_ancho_escrito_es_el_que_sale` | c530a2ed, d7d59c04 |
| H9 | alta | Falta ver en Windows | El lienzo solo le reclamaba a Qt dígitos y signos: cada letra iba a los atajos de la ventana | `clon/tests/test_boceto_reparacion.py::test_h9_con_una_medida_en_curso_las_letras_van_a_la_caja` (y los otros `test_h9_*`) | 6201891b |
| H10 | alta | Pendiente | | | |
| H11 | alta | Pendiente | | | |
| H12 | alta | Pendiente | | | |
| H13 | media | Reparado | Al borrar una cota, las que la citaban quedaban con un nombre que ya no existe | `clon/tests/test_boceto_reparacion.py::test_h13_borrar_la_cota_citada_deja_el_numero` | 176e7cdb, 1c9e1dab |
| H14 | media | Reparado | Renombrar cambiaba solo la cota, no las expresiones que la citan | `clon/tests/test_boceto_reparacion.py::test_h14_renombrar_actualiza_las_cotas_que_la_citan` | 315b63a1 |
| H15 | media | Reparado | El editor solo resolvía acá las cotas nombradas en esa sesión; las demás leían el valor guardado | `clon/tests/test_boceto_reparacion.py::test_h15_al_reabrir_la_cota_con_expresion_se_mueve_en_el_momento` | c84b2eca |
| H16 | media | Falta ver en Windows | Con los centros a menos de un radio se elegía tangencia interior: entre radios iguales es distancia 0 | `clon/tests/test_boceto_reparacion.py::test_h16_dos_iguales_se_separan_hasta_tocarse_por_fuera` | 9505232c |
| H17 | media | Falta ver en Windows | La coincidencia se quedaba en la curva original aunque el punto cayera en otro pedazo | `clon/tests/test_boceto_reparacion.py::test_h17_partir_una_spline_deja_el_punto_donde_estaba` | 6981cf37, d91d9399 |
| H18 | media | Falta ver en Windows | La Simetría seguía atando las puntas y el solver promediaba las dos curvas | `clon/tests/test_boceto_reparacion.py::test_h18_cortar_o_alargar_quita_la_simetria_y_deja_la_otra_como_estaba` | 4a3e3bcd |
| H19 | media | Pendiente | | | |
| H20 | media | Pendiente | | | |
| H21 | media | Pendiente | | | |
| H22 | media | Pendiente | | | |
| H23 | media | Pendiente | | | |
| H24 | media | Pendiente | | | |
| H25 | media | Pendiente | | | |
| H26 | media | Pendiente | | | |
| H27 | media | Pendiente | | | |
| H28 | media | Pendiente | | | |
| H29 | media | Pendiente | | | |
| H30 | media | Pendiente | | | |
| H31 | media | Pendiente | | | |
| H32 | media | Pendiente | | | |
| H33 | media | Pendiente | | | |
| H34 | media | Pendiente | | | |
| H35 | media | Pendiente | | | |
| H36 | media | Pendiente | | | |
| H37 | media | Pendiente | | | |
| H38 | media | Pendiente | | | |
| H39 | media | Pendiente | | | |
| H40 | media | Pendiente | | | |
| H41 | media | Pendiente | | | |
| H42 | media | Pendiente | | | |
| H43 | media | Pendiente | | | |
| H44 | media | Pendiente | | | |
| H45 | media | Pendiente | | | |
| H46 | media | Pendiente | | | |
| H47 | media | Pendiente | | | |
| H48 | media | Pendiente | | | |
| H49 | media | Pendiente | | | |
| H50 | media | Pendiente | | | |
| H51 | media | Pendiente | | | |
| H52 | media | Pendiente | | | |
| H53 | media | Pendiente | | | |
| H54 | media | Pendiente | | | |
| H55 | media | Pendiente | | | |
| H56 | media | Pendiente | | | |
| H57 | media | Reparado | Las siete piezas no estaban en `PIEZAS`; una además no pasaba en minimizada (activaba la ventana sin `A.activar`) | `clon/tests/test_tests_afectados.py::test_h57_las_piezas_de_boceto_siguen_en_la_lista_de_ventana` | 8fab0c3c |
| H58 | media | Pendiente | | | |
| H59 | media | Pendiente | | | |
| H60 | baja | Pendiente | | | |
| H61 | baja | Pendiente | | | |
| H62 | baja | Pendiente | | | |
| H63 | baja | Pendiente | | | |
| H64 | baja | Pendiente | | | |
| H65 | baja | Pendiente | | | |
| H66 | baja | Pendiente | | | |
| H67 | baja | Pendiente | | | |
| H68 | baja | Pendiente | | | |
| H69 | baja | Pendiente | | | |
| H70 | baja | Pendiente | | | |
| H71 | baja | Pendiente | | | |
| H72 | baja | Pendiente | | | |
| H73 | baja | Pendiente | | | |
| H74 | baja | Pendiente | | | |
| H75 | baja | Pendiente | | | |
| H76 | baja | Pendiente | | | |
| H77 | baja | Pendiente | | | |
| H78 | baja | Pendiente | | | |
| H79 | baja | Pendiente | | | |
| H80 | baja | Pendiente | | | |
| H81 | baja | Pendiente | | | |
| H82 | baja | Pendiente | | | |
| H83 | baja | Pendiente | | | |
| H84 | baja | Pendiente | | | |
| H85 | baja | Pendiente | | | |
| H86 | baja | Pendiente | | | |
| H87 | baja | Pendiente | | | |
| H88 | baja | Pendiente | | | |
| H89 | baja | Pendiente | | | |
| H90 | baja | Pendiente | | | |
| H91 | baja | Pendiente | | | |
| H92 | baja | Pendiente | | | |
| H93 | baja | Pendiente | | | |
| H94 | baja | Pendiente | | | |
| H95 | baja | Pendiente | | | |
| H96 | baja | Pendiente | | | |
| H97 | baja | Pendiente | | | |
| H98 | baja | Pendiente | | | |
| H99 | baja | Pendiente | | | |
| H100 | baja | Pendiente | | | |
| H101 | baja | Pendiente | | | |
| H102 | baja | Pendiente | | | |
| H103 | baja | Pendiente | | | |
| H104 | baja | Pendiente | | | |
| H105 | baja | Pendiente | | | |
| H106 | baja | Pendiente | | | |
| H107 | baja | Pendiente | | | |
| H108 | baja | Pendiente | | | |
| H109 | baja | Pendiente | | | |
| H110 | baja | Pendiente | | | |
| H111 | baja | Pendiente | | | |
| H112 | baja | Pendiente | | | |
| H113 | baja | Pendiente | | | |
| H114 | baja | Pendiente | | | |
| H115 | baja | Pendiente | | | |
| H116 | baja | Pendiente | | | |
| H117 | baja | Pendiente | | | |
| H118 | baja | Pendiente | | | |
| H119 | baja | Pendiente | | | |
| H120 | baja | Pendiente | | | |
| H121 | baja | Pendiente | | | |
| H122 | baja | Pendiente | | | |
| H123 | baja | Pendiente | | | |
| H124 | baja | Pendiente | | | |
| H125 | baja | Pendiente | | | |
| H126 | baja | Pendiente | | | |
| H127 | baja | Pendiente | | | |
| H128 | baja | Pendiente | | | |
| H129 | baja | Pendiente | | | |
| H130 | baja | Pendiente | | | |
| H131 | baja | Pendiente | | | |
| H132 | baja | Pendiente | | | |

## Propuestas de configuración (skill `buenas_practicas`, 2026-12-22; sin aplicar)

Se usó para organizar este trabajo: una sola sesión escribe, otra distinta revisa, y cada brief dice qué es «listo».

| # | Qué hay | Propuesta |
|---|---|---|
| 1 | `.claude/settings.json` solo tiene `hooks`: ninguna regla `deny` | `deny` para `git push`, `git reset --hard`, `git clean` y leer `.env*` y claves |
| 2 | La configuración personal tiene `skipDangerousModePermissionPrompt` y las sesiones corren sin pedir permiso | Pasar a modo automático en las sesiones que no lo necesiten |
| 3 | No hay hook `Stop`: «listo» depende de que la sesión corra los tests | Hook `Stop` con ruff y `tests_afectados.py --correr`, que salga con 2 si falla y con tope de 3 intentos |
| 4 | `CLAUDE.md` (252 líneas) y `AGENTS.md` (200) se cargan enteros y guardan reglas vencidas (cupo «hasta el 30/11», «del 3 al 5/12») | Sacar lo vencido y pasar los procedimientos largos a skills |
| 5 | No hay `CODEOWNERS` y un push a `main` no corre la CI | Marcar las rutas de riesgo (`restricciones/`, `timeline/`, servidor MCP) |

No se miró: `settings.local.json` ni los valores de la configuración personal (la skill lo prohíbe). El sandbox de Claude Code
no existe en Windows nativo; en el servidor (Linux) se podría probar.
