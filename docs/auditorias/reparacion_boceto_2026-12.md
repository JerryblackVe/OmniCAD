# Reparación de Boceto: registro (diciembre de 2026)

Los números H1 a H132 son los de `/home/ubuntu/auditoria_boceto/REPORTE_BOCETO.md` (servidor de Oracle), **no** los ítems
`H-nnn` de `docs/seguimiento/`. Estados: Pendiente, Reparado, Ya no pasa, Falta ver en Windows, Bloqueado (con el motivo y
lo que se intentó).

| Hallazgo | Gravedad | Estado | Causa | Test | Commit |
|---|---|---|---|---|---|
| H1 | bloqueante | Reparado | `terminar` desarmaba el editor antes de saber si el documento tomaba el boceto | `clon/tests/test_boceto_reparacion.py::test_h1_cita_circular_el_editor_sigue_con_todo` (y los otros `test_h1_*`) | 3d57fff3, e5fc2591, f1d84257, 5131c262, cbfafab4 |
| H2 | alta | Reparado | Cada letra se guardaba solo con firma y centroide: al cambiar el texto se repartían por cercanía | `clon/tests/test_boceto_texto_extruido.py::test_h2_el_texto_entero_sigue_al_texto` (y los otros `test_h2_*`) | 5cf12161 |
| H3 | alta | Falta ver en Windows | Transformar movía los puntos pero no la dirección, separación ni centro que guarda el patrón | `clon/tests/test_boceto_reparacion.py::test_h3_patron_rectangular_completo_va_junto` (y los otros `test_h3_*`) | 102c1602, e1cb9da8 |
| H4 | alta | Reparado | La API editaba sobre las posiciones guardadas y no sobre la geometría resuelta, que es la que se ve | `clon/tests/test_boceto_rep_api.py::test_h4_borrar_la_cota_deja_la_medida_que_se_veia` (y los otros `test_h4_*`) | 06b80701 |
| H5 | alta | Falta ver en Windows | La spline cerrada se trataba como abierta: sin extremos, `KeyError` | `clon/tests/test_boceto_reparacion.py::test_h5_cortar_una_spline_cerrada_une_por_la_costura` | b9dbc9a6, 136addd2, 9ae47e19, d91d9399 |
| H6 | alta | Falta ver en Windows | La pasada previa giraba las líneas, pero la corrida exacta seguía anclada en el dibujo viejo y acortaba la girada | `clon/tests/test_boceto_reparacion.py::test_h6_la_cota_de_angulo_gira_y_conserva_los_largos` | 55b40a98 |
| H7 | alta | Falta ver en Windows | `editar_patron` borraba las copias en cascada, con todo lo que usaba sus puntos | `clon/tests/test_boceto_reparacion.py::test_h7_la_linea_propia_sigue_unida_a_la_copia` (y los otros `test_h7_*`) | e1cb9da8 |
| H8 | alta | Falta ver en Windows | La cota del ancho iba en el arco de menor radio, que con un ancho grande no es una tapa | `clon/tests/test_boceto_reparacion.py::test_h8_el_ancho_escrito_es_el_que_sale` | c530a2ed, d7d59c04 |
| H9 | alta | Falta ver en Windows | El lienzo solo le reclamaba a Qt dígitos y signos: cada letra iba a los atajos. Después, un solo Esc cierra la caja y cancela la figura | `clon/tests/test_boceto_rep_pantalla.py::test_h9_con_algo_escrito_un_solo_esc_cancela_la_figura` (y los otros `test_h9_*`) | 6201891b, 0e74dd8c, c6423244 |
| H10 | alta | Falta ver en Windows | Los bloques y los `use` anidados se expandían sin contar cuánto se multiplicaban | `clon/tests/test_boceto_rep_api.py::test_h10_dxf_que_se_multiplica_da_error` (y los otros `test_h10_*`) | 3ab3b245 |
| H11 | alta | Falta ver en Windows | El lector pasaba por alto filas, columnas, giro de textos y unidades, y no decía qué omitía | `clon/tests/test_boceto_rep_api.py::test_h11_abrir_un_dxf_como_documento_tambien_avisa` (y los otros `test_h11_*`) | 5027ce14 |
| H12 | alta | Falta ver en Windows | El `rect` de SVG se leía sin mirar `rx` ni `ry` | `clon/tests/test_boceto_rep_api.py::test_h12_rect_redondeado_da_cuatro_lineas_y_cuatro_arcos` (y los otros `test_h12_*`) | 5815dde9 |
| H13 | media | Reparado | Al borrar una cota, las que la citaban quedaban con un nombre que ya no existe | `clon/tests/test_boceto_reparacion.py::test_h13_borrar_la_cota_citada_deja_el_numero` | 176e7cdb, 1c9e1dab |
| H14 | media | Reparado | Renombrar cambiaba solo la cota, no las expresiones que la citan | `clon/tests/test_boceto_reparacion.py::test_h14_renombrar_actualiza_las_cotas_que_la_citan` | 315b63a1 |
| H15 | media | Reparado | El editor solo resolvía acá las cotas nombradas en esa sesión; las demás leían el valor guardado | `clon/tests/test_boceto_reparacion.py::test_h15_al_reabrir_la_cota_con_expresion_se_mueve_en_el_momento` | c84b2eca |
| H16 | media | Falta ver en Windows | Con los centros a menos de un radio se elegía tangencia interior: entre radios iguales es distancia 0 | `clon/tests/test_boceto_reparacion.py::test_h16_dos_iguales_se_separan_hasta_tocarse_por_fuera` | 9505232c |
| H17 | media | Falta ver en Windows | La coincidencia se quedaba en la curva original aunque el punto cayera en otro pedazo | `clon/tests/test_boceto_reparacion.py::test_h17_partir_una_spline_deja_el_punto_donde_estaba` | 6981cf37, d91d9399 |
| H18 | media | Falta ver en Windows | La Simetría seguía atando las puntas y el solver promediaba las dos curvas | `clon/tests/test_boceto_reparacion.py::test_h18_cortar_o_alargar_quita_la_simetria_y_deja_la_otra_como_estaba` | 4a3e3bcd |
| H19 | media | Falta ver en Windows | La simetría emparejaba también las puntas de manija | `clon/tests/test_boceto_rep_calculo.py::test_h19_la_manija_se_activa_en_las_dos` (y los otros `test_h19_*`) | 20a25eaa, 96f9a3bb |
| H20 | media | Falta ver en Windows | Cada unión medía solo su último punto y el desvío se sumaba | `clon/tests/test_boceto_rep_calculo.py::test_h20_limpiar_no_acumula_el_desvio` (y los otros `test_h20_*`) | c23cf98e, 507adc36 |
| H21 | media | Falta ver en Windows | Cerrar la caja dejaba los clics o lo elegido | `clon/tests/test_boceto_rep_pantalla.py::test_h21_en_cota_esc_suelta_el_circulo_y_se_puede_volver_a_acotar` (y los otros `test_h21_*`) | 85505b49 |
| H22 | media | Falta ver en Windows | Solo radio y diámetro conservaban lo escrito | `clon/tests/test_boceto_rep_pantalla.py::test_h22_el_clic_en_vacio_mueve_la_cota_y_conserva_lo_escrito` (y los otros `test_h22_*`) | 24946dee |
| H23 | media | Falta ver en Windows | Los clics de la figura a medias sobrevivían al cambio de herramienta | `clon/tests/test_boceto_rep_pantalla.py::test_h23_al_cambiar_de_herramienta_la_figura_nace_donde_se_hizo_clic` (y los otros `test_h23_*`) | 6cdcaec2 |
| H24 | media | Falta ver en Windows | Supr no miraba lo 3D elegido | `clon/tests/test_boceto_rep_pantalla.py::test_h24_supr_borra_la_linea_3d_elegida_y_no_lo_2d_de_antes` (y los otros `test_h24_*`) | 931a9e92 |
| H25 | media | Falta ver en Windows | «Agregar» solo hacía línea, punto o spline, y el Largo solo aceptaba números con punto | `clon/tests/test_boceto_rep_pantalla.py::test_h25_agregar_hace_la_figura_de_la_herramienta` (y los otros `test_h25_*`) | fd805066 |
| H26 | media | Falta ver en Windows | Borrar no cerraba el arrastre | `clon/tests/test_boceto_rep_pantalla.py::test_h26_supr_del_punto_que_se_arrastra` (y los otros `test_h26_*`) | aaa4a5c8 |
| H27 | media | Falta ver en Windows | Soltar sacaba un paso de más | `clon/tests/test_boceto_rep_pantalla.py::test_h27_ctrl_z_en_pleno_arrastre_quita_un_solo_paso` (y los otros `test_h27_*`) | 16d18c15 |
| H28 | media | Falta ver en Windows | Con conflicto la lista venía vacía y se leía «restringido» | `clon/tests/test_boceto_rep_pantalla.py::test_h28_con_un_conflicto_no_dice_totalmente_restringido` (y los otros `test_h28_*`) | cb96a459, 2894ae0a |
| H29 | media | Falta ver en Windows | Un número pelado se guardaba como mm | `clon/tests/test_boceto_rep_pantalla.py::test_h29_dibujando_lo_escrito_son_pulgadas_y_se_ve` (y los otros `test_h29_*`) | 3f3e6c92 |
| H30 | media | Falta ver en Windows | El sentido salía solo del mouse y el 0 no se validaba | `clon/tests/test_boceto_rep_pantalla.py::test_h30_el_barrido_escrito_va_para_su_lado_y_queda_como_cota` (y los otros `test_h30_*`) | cbde494d |
| H31 | media | Falta ver en Windows | Un punto base que no se entiende conservaba el anterior | `clon/tests/test_boceto_rep_pantalla.py::test_h31_un_punto_base_que_no_se_entiende_se_marca_y_no_mueve` (y los otros `test_h31_*`) | 33236f8b |
| H32 | media | Falta ver en Windows | Sin cruce ponía el punto medio y no miraba los arcos dados vuelta | `clon/tests/test_boceto_rep_calculo.py::test_h32_desfase_que_no_entra_avisa_y_no_deja_restos` (y los otros `test_h32_*`) | 6d77d6db, f25290e9 |
| H33 | media | Falta ver en Windows | La cota pasaba a la esquina imaginaria | `clon/tests/test_boceto_rep_calculo.py::test_h33_la_cota_de_largo_sigue_midiendo_lo_mismo` (y los otros `test_h33_*`) | c3e1a21f, 1b47f745 |
| H34 | media | Falta ver en Windows | No se revisaba que el corte cayera en la línea | `clon/tests/test_boceto_rep_calculo.py::test_h34_por_la_api` (y los otros `test_h34_*`) | 26ee4da0, 56ddce72 |
| H35 | media | Falta ver en Windows | El «lado» del desfase no se invertía al espejar | `clon/tests/test_boceto_rep_calculo.py::test_h35_el_desfase_espejado_queda_del_lado_espejado` (y los otros `test_h35_*`) | 9f8863e1 |
| H36 | media | Falta ver en Windows | Copiar estaba escrito dos veces y una no cambiaba la curva del texto | `clon/tests/test_boceto_rep_calculo.py::test_h36_la_copia_del_texto_sigue_a_la_copia_de_su_curva` (y los otros `test_h36_*`) | efdcc48d |
| H37 | media | Reparado | El jacobiano de un solo lado sumaba error en piezas muy grandes o muy chicas | `clon/tests/test_boceto_rep_calculo.py::test_h37_una_paralela_repetida_no_quita_libertad` (y los otros `test_h37_*`) | 584c33be, b0bf434d |
| H38 | media | Reparado | Lo mismo que H37, con un corte de 1e-8 | `clon/tests/test_boceto_rep_calculo.py::test_h38_punto_sobre_linea_3d` (y los otros `test_h38_*`) | d3f32d5e, c08c7648 |
| H39 | media | Falta ver en Windows | El largo del rayo salía solo de los puntos, y un círculo no los tiene en el borde | `clon/tests/test_boceto_rep_calculo.py::test_h39_alargar_llega_a_una_curva_grande` (y los otros `test_h39_*`) | ef5dff15 |
| H40 | media | Falta ver en Windows | El cruce rasante quedaba entre dos cuerdas del muestreo | `clon/tests/test_boceto_rep_calculo.py::test_h40_la_tangente_toca_en_un_solo_punto` (y los otros `test_h40_*`) | f0c7c8a2 |
| H41 | media | Reparado | La tolerancia en mm se multiplicaba por la medida | `clon/tests/test_boceto_rep_calculo.py::test_h41_igual_usa_la_tolerancia_en_mm` (y los otros `test_h41_*`) | f9dd0641 |
| H42 | media | Falta ver en Windows | Solo se soltaba el grupo exacto | `clon/tests/test_boceto_rep_pantalla.py::test_h42_de_un_grupo_fijado_se_suelta_de_a_una` (y los otros `test_h42_*`) | 2bc23746 |
| H43 | media | Falta ver en Windows | En Cota, F5 contaba como texto | `clon/tests/test_boceto_rep_pantalla.py::test_h43_f5_dice_que_choca` (y los otros `test_h43_*`) | 150d0b7f |
| H44 | media | Reparado | El spec no validaba las claves ni creaba el origen y los ejes al citarlos | `clon/tests/test_boceto_rep_api.py::test_h44_el_spec_rechaza_una_clave_que_no_usa` (y los otros `test_h44_*`) | 36374b7d, bc4c952f, a0465782 |
| H45 | media | Reparado | Se exigía 1e-7 mm a coordenadas que la propia API devuelve con 4 decimales | `clon/tests/test_boceto_rep_api.py::test_h45_recortar_y_partir_aceptan_un_punto_redondeado` (y los otros `test_h45_*`) | ae8ba08d |
| H46 | media | Falta ver en Windows | El tope de 1 km no contaba dónde estaba el dibujo antes de escalar | `clon/tests/test_boceto_rep_api.py::test_h46_importar_no_pasa_de_un_kilometro` (y los otros `test_h46_*`) | 9b5acaed |
| H47 | media | Falta ver en Windows | Los indicadores de arco pegados se leían como un solo número | `clon/tests/test_boceto_rep_api.py::test_h47_trazado_compactado` (y los otros `test_h47_*`) | 7fb1586e |
| H48 | media | Falta ver en Windows | Los textos y los estilos por clase se descartaban sin decirlo | `clon/tests/test_boceto_rep_api.py::test_h48_el_svg_avisa_los_textos_que_no_trae` (y los otros `test_h48_*`) | 2624c91b |
| H49 | media | Falta ver en Windows | Los arcos de una polilínea se partían en tramitos | `clon/tests/test_boceto_rep_api.py::test_h49_dos_arcos_hacen_un_circulo_de_radio_50` (y los otros `test_h49_*`) | 1aae4aa7 |
| H50 | media | Falta ver en Windows | La elipse se escribía y se leía como polilínea | `clon/tests/test_boceto_rep_api.py::test_h50_el_arco_de_elipse_va_y_vuelve` (y los otros `test_h50_*`) | 93f04dd6 |
| H51 | media | Falta ver en Windows | Las aristas que fallaban se salteaban en silencio | `clon/tests/test_f3d_bocetos.py::test_h51_pasado_el_tope_de_trazos_se_dice_cuantos_faltan` (y los otros `test_h51_*`) | 0a210453 |
| H52 | media | Falta ver en Windows | La tarjeta nacía siempre junto a la paleta, encima del dibujo | `clon/tests/test_boceto_rep_pantalla.py::test_h52_en_ventana_angosta_la_tarjeta_no_tapa_el_dibujo` (y los otros `test_h52_*`) | 550366e4, 0ba178a8 |
| H53 | media | Falta ver en Windows | Las tarjetas no tenían «Más opciones» | `clon/tests/test_boceto_rep_pantalla.py::test_h53_cada_tarjeta_abre_con_5_campos_y_no_pierde_ninguno` (y los otros `test_h53_*`) | a3cfd5b8, 5bc94537 |
| H54 | media | Pendiente | | | |
| H55 | media | Pendiente | | | |
| H56 | media | Reparado | Con copias de patrón todo el solver corría en Python (1,65 s; ahora 0,11 s con Rust) | `clon/tests/test_boceto_rep_calculo.py::test_h56_el_jacobiano_no_repite_los_residuos` (y los otros `test_h56_*`) | cfa949ae, 19f7e8c8 |
| H57 | media | Reparado | Las siete piezas no estaban en `PIEZAS`; una además no pasaba en minimizada (activaba la ventana sin `A.activar`) | `clon/tests/test_tests_afectados.py::test_h57_las_piezas_de_boceto_siguen_en_la_lista_de_ventana` | 8fab0c3c |
| H58 | media | Falta ver en Windows | Las asas de plano vistas de canto tomaban el clic de al lado | `clon/tests/test_boceto_rep_pantalla.py::test_h58_un_clic_junto_al_asa_dibuja` (y los otros `test_h58_*`) | 41f20bcf |
| H59 | media | Falta ver en Windows | El punto se enganchaba a puntos que se movían con él | `clon/tests/test_boceto_rep_pantalla.py::test_h59_el_punto_arrastrado_sigue_al_mouse` (y los otros `test_h59_*`) | e413a84e |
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
| H77 | baja | Reparado | `true` pasaba como 1.0 | `clon/tests/test_boceto_rep_api.py::test_h77_una_cota_no_acepta_lo_que_no_es_numero_ni_expresion` (y los otros `test_h77_*`) | 9c360a93 |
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
| H104 | baja | Reparado | Usaba un boceto resuelto que no existe si el paso está suprimido | `clon/tests/test_boceto_rep_api.py::test_h104_un_boceto_suprimido_dice_que_no_esta_disponible` (y los otros `test_h104_*`) | 973a4cad |
| H105 | baja | Reparado | El informe no incluía los puntos ni el «fijo» quitado | `clon/tests/test_boceto_rep_api.py::test_h105_borrar_informa_tambien_los_puntos` (y los otros `test_h105_*`) | 20d5e812 |
| H106 | baja | Reparado | Los argumentos de otro modo se descartaban en silencio | `clon/tests/test_boceto_rep_api.py::test_h106_un_argumento_que_no_se_usa_se_rechaza` (y los otros `test_h106_*`) | 4c5b4dc5, ce6c7d3c, ba90ffe9, f7d51d67 |
| H107 | baja | Pendiente | | | |
| H108 | baja | Reparado | No miraba si la proyección estaba perdida | `clon/tests/test_boceto_rep_api.py::test_h108_no_borra_una_proyeccion_que_no_esta_perdida` (y los otros `test_h108_*`) | d497890f |
| H109 | baja | Reparado | La ayuda prometía de más, y con un conflicto contaba mal | `clon/tests/test_boceto_rep_api.py::test_h109_compute_sketch_no_promete_el_estado_de_cada_entidad` (y los otros `test_h109_*`) | 0ded2801, d5b5cc9c |
| H110 | baja | Reparado | Guardaba un paso aunque no movía nada | `clon/tests/test_boceto_rep_api.py::test_h110_mover_un_punto_determinado_no_deja_paso_de_deshacer` (y los otros `test_h110_*`) | 5c1a4405 |
| H111 | baja | Reparado | El origen y los ejes se trataban como curvas comunes | `clon/tests/test_boceto_rep_api.py::test_h111_los_ejes_del_origen_no_cambian` (y los otros `test_h111_*`) | a4ad77c6 |
| H112 | baja | Ya no pasa | El recálculo ya corta en 1 km | `clon/tests/test_boceto_rep_api.py::test_h112_la_cota_3d_tambien_corta_en_1_km` (y los otros `test_h112_*`) | e77c734f |
| H113 | baja | Falta ver en Windows | Los puntos se unían redondeando a una grilla | `clon/tests/test_boceto_rep_api.py::test_h113_dos_puntos_casi_iguales_se_unen_aunque_caigan_en_casillas_distintas` (y los otros `test_h113_*`) | 36ebca1a, 64ff1ee8 |
| H114 | baja | Falta ver en Windows | La curva se daba por cerrada con una tolerancia relativa | `clon/tests/test_boceto_rep_api.py::test_h114_lejos_del_origen_una_curva_abierta_sale_abierta` (y los otros `test_h114_*`) | e36011fe |
| H115 | baja | Pendiente | | | |
| H116 | baja | Pendiente | | | |
| H117 | baja | Pendiente | | | |
| H118 | baja | Pendiente | | | |
| H119 | baja | Reparado | Quedaba el ancla de la cara curva | `clon/tests/test_boceto_rep_api.py::test_h119_pasar_de_cara_curva_a_plana_limpia_el_ancla` (y los otros `test_h119_*`) | 0a855638 |
| H120 | baja | Reparado | No comprobaba el orden del timeline | `clon/tests/test_boceto_rep_api.py::test_h120_proyectar_algo_posterior_al_boceto_se_rechaza` (y los otros `test_h120_*`) | 1979b8b4, 4cd00561 |
| H121 | baja | Pendiente | | | |
| H122 | baja | Pendiente | | | |
| H123 | baja | Pendiente | | | |
| H124 | baja | Pendiente | | | |
| H125 | baja | Pendiente | | | |
| H126 | baja | Falta ver en Windows | El clic cerraba la caja y tiraba el valor | `clon/tests/test_boceto_rep_pantalla.py::test_h126_el_clic_en_otra_esquina_no_descarta_el_valor` (y los otros `test_h126_*`) | 8343cf3a |
| H127 | baja | Pendiente | | | |
| H128 | baja | Pendiente | | | |
| H129 | baja | Pendiente | | | |
| H130 | baja | Pendiente | | | |
| H131 | baja | Reparado | Faltaba el aviso | `clon/tests/test_boceto_rep_api.py::test_h131_una_cota_que_no_se_puede_leer_avisa` (y los otros `test_h131_*`) | 383fd9ff |
| H132 | baja | Reparado | `edit_dimension` ubicaba el texto sobre la medida vieja | `clon/tests/test_boceto_rep_api.py::test_h132_la_posicion_del_texto_de_la_cota_queda_donde_se_pide` (y los otros `test_h132_*`) | fc01a490 |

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
