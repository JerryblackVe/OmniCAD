# Reparación de Boceto: registro (diciembre de 2026)

Los números H1 a H132 son los de `/home/ubuntu/auditoria_boceto/REPORTE_BOCETO.md` (servidor de Oracle), **no** los ítems
`H-nnn` de `docs/seguimiento/`. Estados: Pendiente, Reparado, Ya no pasa, Falta ver en Windows, Bloqueado (con el motivo y
lo que se intentó). El 23/12/2026 se probaron con mouse real en Windows los 83 que faltaban: 68 bien, 5 mal (cada uno con su
ítem) y 10 sin mouse (9 con su test corrido en Windows; H121 es una pieza de prueba de Linux).

| Hallazgo | Gravedad | Estado | Causa | Test | Commit |
|---|---|---|---|---|---|
| H1 | bloqueante | Reparado | `terminar` desarmaba el editor antes de saber si el documento tomaba el boceto | `clon/tests/test_boceto_reparacion.py::test_h1_cita_circular_el_editor_sigue_con_todo` (y los otros `test_h1_*`) | 3d57fff3, e5fc2591, f1d84257, 5131c262, cbfafab4 |
| H2 | alta | Reparado | Cada letra se guardaba solo con firma y centroide: al cambiar el texto se repartían por cercanía | `clon/tests/test_boceto_texto_extruido.py::test_h2_el_texto_entero_sigue_al_texto` (y los otros `test_h2_*`) | 5cf12161 |
| H3 | alta | Reparado | Transformar movía los puntos pero no la dirección, separación ni centro que guarda el patrón | `clon/tests/test_boceto_reparacion.py::test_h3_patron_rectangular_completo_va_junto` (y los otros `test_h3_*`) | 102c1602, e1cb9da8 |
| H4 | alta | Reparado | La API editaba sobre las posiciones guardadas y no sobre la geometría resuelta, que es la que se ve | `clon/tests/test_boceto_rep_api.py::test_h4_borrar_la_cota_deja_la_medida_que_se_veia` (y los otros `test_h4_*`) | 06b80701 |
| H5 | alta | Reparado | La spline cerrada se trataba como abierta: sin extremos, `KeyError` | `clon/tests/test_boceto_reparacion.py::test_h5_cortar_una_spline_cerrada_une_por_la_costura` | b9dbc9a6, 136addd2, 9ae47e19, d91d9399 |
| H6 | alta | Reparado | La pasada previa giraba las líneas, pero la corrida exacta seguía anclada en el dibujo viejo y acortaba la girada | `clon/tests/test_boceto_reparacion.py::test_h6_la_cota_de_angulo_gira_y_conserva_los_largos` | 55b40a98 |
| H7 | alta | Reparado | `editar_patron` borraba las copias en cascada, con todo lo que usaba sus puntos | `clon/tests/test_boceto_reparacion.py::test_h7_la_linea_propia_sigue_unida_a_la_copia` (y los otros `test_h7_*`) | e1cb9da8 |
| H8 | alta | Reparado | La cota del ancho iba en el arco de menor radio, que con un ancho grande no es una tapa | `clon/tests/test_boceto_reparacion.py::test_h8_el_ancho_escrito_es_el_que_sale` | c530a2ed, d7d59c04 |
| H9 | alta | Reparado | El lienzo solo le reclamaba a Qt dígitos y signos: cada letra iba a los atajos. Después, un solo Esc cierra la caja y cancela la figura | `clon/tests/test_boceto_rep_pantalla.py::test_h9_con_algo_escrito_un_solo_esc_cancela_la_figura` (y los otros `test_h9_*`) | 6201891b, 0e74dd8c, c6423244 |
| H10 | alta | Reparado | Los bloques y los `use` anidados se expandían sin contar cuánto se multiplicaban | `clon/tests/test_boceto_rep_api.py::test_h10_dxf_que_se_multiplica_da_error` (y los otros `test_h10_*`) | 3ab3b245 |
| H11 | alta | Reparado | El lector pasaba por alto filas, columnas, giro de textos y unidades, y no decía qué omitía | `clon/tests/test_boceto_rep_api.py::test_h11_abrir_un_dxf_como_documento_tambien_avisa` (y los otros `test_h11_*`) | 5027ce14 |
| H12 | alta | Reparado | El `rect` de SVG se leía sin mirar `rx` ni `ry` | `clon/tests/test_boceto_rep_api.py::test_h12_rect_redondeado_da_cuatro_lineas_y_cuatro_arcos` (y los otros `test_h12_*`) | 5815dde9 |
| H13 | media | Reparado | Al borrar una cota, las que la citaban quedaban con un nombre que ya no existe | `clon/tests/test_boceto_reparacion.py::test_h13_borrar_la_cota_citada_deja_el_numero` | 176e7cdb, 1c9e1dab |
| H14 | media | Reparado | Renombrar cambiaba solo la cota, no las expresiones que la citan | `clon/tests/test_boceto_reparacion.py::test_h14_renombrar_actualiza_las_cotas_que_la_citan` | 315b63a1 |
| H15 | media | Reparado | El editor solo resolvía acá las cotas nombradas en esa sesión; las demás leían el valor guardado | `clon/tests/test_boceto_reparacion.py::test_h15_al_reabrir_la_cota_con_expresion_se_mueve_en_el_momento` | c84b2eca |
| H16 | media | Reparado | Con los centros a menos de un radio se elegía tangencia interior: entre radios iguales es distancia 0 | `clon/tests/test_boceto_reparacion.py::test_h16_dos_iguales_se_separan_hasta_tocarse_por_fuera` | 9505232c |
| H17 | media | Reparado | La coincidencia se quedaba en la curva original aunque el punto cayera en otro pedazo | `clon/tests/test_boceto_reparacion.py::test_h17_partir_una_spline_deja_el_punto_donde_estaba` | 6981cf37, d91d9399 |
| H18 | media | Reparado | La Simetría seguía atando las puntas y el solver promediaba las dos curvas | `clon/tests/test_boceto_reparacion.py::test_h18_cortar_o_alargar_quita_la_simetria_y_deja_la_otra_como_estaba` | 4a3e3bcd |
| H19 | media | Reparado con B-2005 (falta repetirlo con mouse) | La simetría emparejaba también las puntas de manija | `clon/tests/test_boceto_rep_calculo.py::test_h19_la_manija_se_activa_en_las_dos` (y los otros `test_h19_*`) | 20a25eaa, 96f9a3bb |
| H20 | media | Reparado (test en Windows, sin mouse) | Cada unión medía solo su último punto y el desvío se sumaba | `clon/tests/test_boceto_rep_calculo.py::test_h20_limpiar_no_acumula_el_desvio` (y los otros `test_h20_*`) | c23cf98e, 507adc36 |
| H21 | media | Reparado | Cerrar la caja dejaba los clics o lo elegido | `clon/tests/test_boceto_rep_pantalla.py::test_h21_en_cota_esc_suelta_el_circulo_y_se_puede_volver_a_acotar` (y los otros `test_h21_*`) | 85505b49 |
| H22 | media | Reparado | Solo radio y diámetro conservaban lo escrito | `clon/tests/test_boceto_rep_pantalla.py::test_h22_el_clic_en_vacio_mueve_la_cota_y_conserva_lo_escrito` (y los otros `test_h22_*`) | 24946dee |
| H23 | media | Reparado | Los clics de la figura a medias sobrevivían al cambio de herramienta | `clon/tests/test_boceto_rep_pantalla.py::test_h23_al_cambiar_de_herramienta_la_figura_nace_donde_se_hizo_clic` (y los otros `test_h23_*`) | 6cdcaec2 |
| H24 | media | Reparado | Supr no miraba lo 3D elegido | `clon/tests/test_boceto_rep_pantalla.py::test_h24_supr_borra_la_linea_3d_elegida_y_no_lo_2d_de_antes` (y los otros `test_h24_*`) | 931a9e92 |
| H25 | media | Reparado | «Agregar» solo hacía línea, punto o spline, y el Largo solo aceptaba números con punto | `clon/tests/test_boceto_rep_pantalla.py::test_h25_agregar_hace_la_figura_de_la_herramienta` (y los otros `test_h25_*`) | fd805066 |
| H26 | media | Reparado (test en Windows, sin mouse) | Borrar no cerraba el arrastre | `clon/tests/test_boceto_rep_pantalla.py::test_h26_supr_del_punto_que_se_arrastra` (y los otros `test_h26_*`) | aaa4a5c8 |
| H27 | media | Reparado (test en Windows, sin mouse) | Soltar sacaba un paso de más | `clon/tests/test_boceto_rep_pantalla.py::test_h27_ctrl_z_en_pleno_arrastre_quita_un_solo_paso` (y los otros `test_h27_*`) | 16d18c15 |
| H28 | media | Reparado | Con conflicto la lista venía vacía y se leía «restringido» | `clon/tests/test_boceto_rep_pantalla.py::test_h28_con_un_conflicto_no_dice_totalmente_restringido` (y los otros `test_h28_*`) | cb96a459, 2894ae0a |
| H29 | media | Reparado | Un número pelado se guardaba como mm | `clon/tests/test_boceto_rep_pantalla.py::test_h29_dibujando_lo_escrito_son_pulgadas_y_se_ve` (y los otros `test_h29_*`) | 3f3e6c92 |
| H30 | media | Reparado | El sentido salía solo del mouse y el 0 no se validaba | `clon/tests/test_boceto_rep_pantalla.py::test_h30_el_barrido_escrito_va_para_su_lado_y_queda_como_cota` (y los otros `test_h30_*`) | cbde494d |
| H31 | media | Reparado | Un punto base que no se entiende conservaba el anterior | `clon/tests/test_boceto_rep_pantalla.py::test_h31_un_punto_base_que_no_se_entiende_se_marca_y_no_mueve` (y los otros `test_h31_*`) | 33236f8b |
| H32 | media | Reparado | Sin cruce ponía el punto medio y no miraba los arcos dados vuelta | `clon/tests/test_boceto_rep_calculo.py::test_h32_desfase_que_no_entra_avisa_y_no_deja_restos` (y los otros `test_h32_*`) | 6d77d6db, f25290e9 |
| H33 | media | Reparado | La cota pasaba a la esquina imaginaria | `clon/tests/test_boceto_rep_calculo.py::test_h33_la_cota_de_largo_sigue_midiendo_lo_mismo` (y los otros `test_h33_*`) | c3e1a21f, 1b47f745 |
| H34 | media | Reparado | No se revisaba que el corte cayera en la línea | `clon/tests/test_boceto_rep_calculo.py::test_h34_por_la_api` (y los otros `test_h34_*`) | 26ee4da0, 56ddce72 |
| H35 | media | Reparado | El «lado» del desfase no se invertía al espejar | `clon/tests/test_boceto_rep_calculo.py::test_h35_el_desfase_espejado_queda_del_lado_espejado` (y los otros `test_h35_*`) | 9f8863e1 |
| H36 | media | Reparado | Copiar estaba escrito dos veces y una no cambiaba la curva del texto | `clon/tests/test_boceto_rep_calculo.py::test_h36_la_copia_del_texto_sigue_a_la_copia_de_su_curva` (y los otros `test_h36_*`) | efdcc48d |
| H37 | media | Reparado | El jacobiano de un solo lado sumaba error en piezas muy grandes o muy chicas | `clon/tests/test_boceto_rep_calculo.py::test_h37_una_paralela_repetida_no_quita_libertad` (y los otros `test_h37_*`) | 584c33be, b0bf434d |
| H38 | media | Reparado | Lo mismo que H37, con un corte de 1e-8 | `clon/tests/test_boceto_rep_calculo.py::test_h38_punto_sobre_linea_3d` (y los otros `test_h38_*`) | d3f32d5e, c08c7648 |
| H39 | media | Reparado | El largo del rayo salía solo de los puntos, y un círculo no los tiene en el borde | `clon/tests/test_boceto_rep_calculo.py::test_h39_alargar_llega_a_una_curva_grande` (y los otros `test_h39_*`) | ef5dff15 |
| H40 | media | Reparado | El cruce rasante quedaba entre dos cuerdas del muestreo | `clon/tests/test_boceto_rep_calculo.py::test_h40_la_tangente_toca_en_un_solo_punto` (y los otros `test_h40_*`) | f0c7c8a2 |
| H41 | media | Reparado | La tolerancia en mm se multiplicaba por la medida | `clon/tests/test_boceto_rep_calculo.py::test_h41_igual_usa_la_tolerancia_en_mm` (y los otros `test_h41_*`) | f9dd0641 |
| H42 | media | Reparado | Solo se soltaba el grupo exacto | `clon/tests/test_boceto_rep_pantalla.py::test_h42_de_un_grupo_fijado_se_suelta_de_a_una` (y los otros `test_h42_*`) | 2bc23746 |
| H43 | media | Reparado | En Cota, F5 contaba como texto | `clon/tests/test_boceto_rep_pantalla.py::test_h43_f5_dice_que_choca` (y los otros `test_h43_*`) | 150d0b7f |
| H44 | media | Reparado | El spec no validaba las claves ni creaba el origen y los ejes al citarlos | `clon/tests/test_boceto_rep_api.py::test_h44_el_spec_rechaza_una_clave_que_no_usa` (y los otros `test_h44_*`) | 36374b7d, bc4c952f, a0465782 |
| H45 | media | Reparado | Se exigía 1e-7 mm a coordenadas que la propia API devuelve con 4 decimales | `clon/tests/test_boceto_rep_api.py::test_h45_recortar_y_partir_aceptan_un_punto_redondeado` (y los otros `test_h45_*`) | ae8ba08d |
| H46 | media | Reparado | El tope de 1 km no contaba dónde estaba el dibujo antes de escalar | `clon/tests/test_boceto_rep_api.py::test_h46_importar_no_pasa_de_un_kilometro` (y los otros `test_h46_*`) | 9b5acaed |
| H47 | media | Reparado | Los indicadores de arco pegados se leían como un solo número | `clon/tests/test_boceto_rep_api.py::test_h47_trazado_compactado` (y los otros `test_h47_*`) | 7fb1586e |
| H48 | media | Reparado | Los textos y los estilos por clase se descartaban sin decirlo | `clon/tests/test_boceto_rep_api.py::test_h48_el_svg_avisa_los_textos_que_no_trae` (y los otros `test_h48_*`) | 2624c91b |
| H49 | media | Reparado | Los arcos de una polilínea se partían en tramitos | `clon/tests/test_boceto_rep_api.py::test_h49_dos_arcos_hacen_un_circulo_de_radio_50` (y los otros `test_h49_*`) | 1aae4aa7 |
| H50 | media | Reparado | La elipse se escribía y se leía como polilínea | `clon/tests/test_boceto_rep_api.py::test_h50_el_arco_de_elipse_va_y_vuelve` (y los otros `test_h50_*`) | 93f04dd6 |
| H51 | media | Reparado (test en Windows, sin mouse) | Las aristas que fallaban se salteaban en silencio | `clon/tests/test_f3d_bocetos.py::test_h51_pasado_el_tope_de_trazos_se_dice_cuantos_faltan` (y los otros `test_h51_*`) | 0a210453 |
| H52 | media | Reparado en parte: sigue en B-2020 | La tarjeta nacía siempre junto a la paleta, encima del dibujo | `clon/tests/test_boceto_rep_pantalla.py::test_h52_en_ventana_angosta_la_tarjeta_no_tapa_el_dibujo` (y los otros `test_h52_*`) | 550366e4, 0ba178a8 |
| H53 | media | Reparado | Las tarjetas no tenían «Más opciones» | `clon/tests/test_boceto_rep_pantalla.py::test_h53_cada_tarjeta_abre_con_5_campos_y_no_pierde_ninguno` (y los otros `test_h53_*`) | a3cfd5b8, 5bc94537 |
| H54 | media | Reparado | Las ayudas y los avisos no tenían tope de largo | `clon/tests/test_boceto_rep_pantalla.py::test_h54_ningun_aviso_del_boceto_pasa_de_un_renglon` (y los otros `test_h54_*`) | 4788d874 |
| H55 | media | Bloqueado | Casi todo se rehacía en Python en cada cuadro. Con 400 curvas en Windows: repintar 19-33 → 10-12 ms y rearmar 93 → 72 ms; arrastrar (servidor) 40 → 7 ms. Rearmar no llega a los 8 ms: solo trazar las curvas con QPainter cuesta unos 30; tres intentos distintos en D1 y uno en P5. Bajarlo pide dibujar con la placa de video | `clon/tests/test_boceto_rep_d1.py::test_h55_arrastrando_solo_se_retraza_lo_que_se_mueve` | 759fb9b9, 77261874 |
| H56 | media | Reparado | Con copias de patrón todo el solver corría en Python (1,65 s; ahora 0,11 s con Rust) | `clon/tests/test_boceto_rep_calculo.py::test_h56_el_jacobiano_no_repite_los_residuos` (y los otros `test_h56_*`) | cfa949ae, 19f7e8c8 |
| H57 | media | Reparado | Las siete piezas no estaban en `PIEZAS`; una además no pasaba en minimizada (activaba la ventana sin `A.activar`) | `clon/tests/test_tests_afectados.py::test_h57_las_piezas_de_boceto_siguen_en_la_lista_de_ventana` | 8fab0c3c |
| H58 | media | Reparado | Las asas de plano vistas de canto tomaban el clic de al lado | `clon/tests/test_boceto_rep_pantalla.py::test_h58_un_clic_junto_al_asa_dibuja` (y los otros `test_h58_*`) | 41f20bcf |
| H59 | media | Reparado | El punto se enganchaba a puntos que se movían con él | `clon/tests/test_boceto_rep_pantalla.py::test_h59_el_punto_arrastrado_sigue_al_mouse` (y los otros `test_h59_*`) | e413a84e |
| H60 | baja | Reparado | Boceto ponía Aceptar antes que Cancelar, al revés que Sólido | `clon/tests/test_boceto_rep_p6.py::test_h60_aceptar_va_a_la_derecha_de_cancelar` (y los otros `test_h60_*`) | b0ce95af |
| H61 | baja | Reparado | Las tarjetas de Boceto no usaban la ayuda común | `clon/tests/test_boceto_rep_p6.py::test_h61_cada_tarjeta_tiene_su_ayuda` (y los otros `test_h61_*`) | 3817f285, dbce194e |
| H62 | baja | Reparado | Palabras de programa en la paleta, tarjetas, globos y listas | `clon/tests/test_boceto_rep_l3.py::test_h62_la_lista_de_restringir_automaticamente_no_muestra_codigos` (y los otros `test_h62_*`) | bbc06f5d, 12984c8d, 739a0130 |
| H63 | baja | Ya no pasa | Resuelto con H53 | `clon/tests/test_boceto_rep_p6.py::test_h63_la_isoparametrica_de_una_sola_no_muestra_distancia_ni_cantidad` (y los otros `test_h63_*`) | d5b75ace |
| H64 | baja | Reparado | La paleta tenía ancho fijo y la cinta soltaba el nombre antes que el aire entre tarjetas | `clon/tests/test_boceto_rep_p7.py::test_h64_en_ventana_chica_cada_grupo_de_la_cinta_dice_su_nombre_entero` (y los otros `test_h64_*`) | 4dc75c78, e50952cd |
| H65 | baja | Reparado | El error no llegaba a la caja que lo causaba | `clon/tests/test_boceto_rep_l1.py::test_h65_un_valor_rechazado_pone_roja_su_caja` (y los otros `test_h65_*`) | a13c5701, fe5fd077 |
| H66 | baja | Reparado | El rojo iba a Vueltas y el error era de Paso | `clon/tests/test_boceto_rep_l1.py::test_h66_la_espiral_pinta_la_caja_equivocada_de_verdad` (y los otros `test_h66_*`) | a13c5701 |
| H67 | baja | Reparado | El núcleo no miraba la segunda distancia | `clon/tests/test_boceto_rep_calculo.py::test_h67_el_chaflan_no_admite_la_segunda_distancia_sin_largo` (y los otros `test_h67_*`) | 721b80fd |
| H68 | baja | Reparado | Cada figura hacía algo distinto. Por decisión de Gerardo (22/12), la caja vacía usa la medida del mouse en todas | `clon/tests/test_boceto_rep_l3.py::test_enter_con_la_caja_vacia_toma_la_medida_del_raton` | d6c82585, 75870d46 |
| H69 | baja | Reparado | Aceptar guardaba aunque nada hubiera cambiado | `clon/tests/test_boceto_rep_p6.py::test_h69_aceptar_sin_cambiar_nada_no_suma_un_paso_de_deshacer` (y los otros `test_h69_*`) | 34b2823d |
| H70 | baja | Reparado | El texto decía «angosta» en vez de «corta» | `clon/tests/test_boceto_rep_calculo.py::test_h70_la_ranura_total_corta_lo_dice` (y los otros `test_h70_*`) | a50f76ed |
| H71 | baja | Reparado | La cota iba entre centros, no de punta a punta | `clon/tests/test_boceto_rep_l1.py::test_h71_la_cota_dice_el_largo_total_y_el_doble_clic_lo_muestra` (y los otros `test_h71_*`) | 98567673, c8a1af33, 9e432823, d8b0ef2a |
| H72 | baja | Reparado en parte: sigue en B-2019 | La cota se guardaba redondeada para mostrar | `clon/tests/test_boceto_rep_l1.py::test_h72_una_elipse_muy_chica_no_dice_que_choca` (y los otros `test_h72_*`) | 98567673 |
| H73 | baja | Reparado | No se comparaban las direcciones dadas por una línea | `clon/tests/test_boceto_rep_calculo.py::test_h73_patron_con_direcciones_iguales_por_linea_se_rechaza` (y los otros `test_h73_*`) | a2ec55ea |
| H74 | baja | Reparado | Borrar un punto no seguía la cascada de borrar su curva | `clon/tests/test_boceto_rep_calculo.py::test_h74_borrar_un_extremo_no_deja_el_otro_suelto` (y los otros `test_h74_*`) | f1bfeb59 |
| H75 | baja | Reparado | Solo se comparaban los ids de los puntos, no las coordenadas | `clon/tests/test_boceto_rep_calculo.py::test_h75_no_se_crea_una_linea_sin_largo` (y los otros `test_h75_*`) | 346d783e |
| H76 | baja | Reparado | Se cargaban curvas con puntos que el archivo no trae | `clon/tests/test_boceto_rep_calculo.py::test_h76_archivo_con_una_curva_sin_su_punto` (y los otros `test_h76_*`) | 5d86a913, 3c9e2ad8 |
| H77 | baja | Reparado | `true` pasaba como 1.0 | `clon/tests/test_boceto_rep_api.py::test_h77_una_cota_no_acepta_lo_que_no_es_numero_ni_expresion` (y los otros `test_h77_*`) | 9c360a93 |
| H78 | baja | Reparado | El tope se miraba después de armar la lista | `clon/tests/test_boceto_rep_calculo.py::test_h78_demasiadas_isoparametricas_se_rechazan_enseguida` (y los otros `test_h78_*`) | e4d01bee |
| H79 | baja | Reparado | El paso no avisaba que el contorno nuevo quedaba afuera | `clon/tests/test_boceto_rep_i4.py::test_h79_un_agujero_en_un_perfil_ya_extruido_avisa_y_la_pieza_sigue_igual` (y los otros `test_h79_*`) | 93b589a7, 563643e6, de949911 |
| H80 | baja | Reparado | La ayuda decía que Enter acepta; hace un renglón nuevo | `clon/tests/test_boceto_rep_l1.py::test_h80_la_ayuda_del_texto_dice_ctrl_enter` (y los otros `test_h80_*`) | 347054aa |
| H81 | baja | Reparado | El aviso escribía «mm» a mano y no se borraba al corregir | `clon/tests/test_boceto_rep_p6.py::test_h81_el_interior_de_la_estrella_avisa_en_porcentaje_y_se_borra_al_corregir` (y los otros `test_h81_*`) | b7419fac |
| H82 | baja | Reparado | El ángulo elegido antes de crear el texto no se guardaba | `clon/tests/test_boceto_rep_p6.py::test_h82_el_angulo_elegido_antes_de_crear_el_texto_vale` (y los otros `test_h82_*`) | 1a94e6dd |
| H83 | baja | Reparado | La previa leía Rho como número, no como expresión | `clon/tests/test_boceto_rep_l1.py::test_h83_la_previa_de_la_conica_no_desaparece` (y los otros `test_h83_*`) | 9962239c |
| H84 | baja | Reparado | El radio que no llega a los extremos se aceptaba y movía los puntos | `clon/tests/test_boceto_rep_l1.py::test_h84_radio_menor_que_media_cuerda_se_rechaza` (y los otros `test_h84_*`) | 064a6b6b |
| H85 | baja | Reparado | El ángulo escrito no dejaba cota en varias figuras | `clon/tests/test_boceto_rep_l1.py::test_h85_el_angulo_escrito_queda_como_cota` (y los otros `test_h85_*`) | 98567673, 4a52bd7e |
| H86 | baja | Reparado (test en Windows, sin mouse) | Esc no llegaba al arrastre del marco ni al 3D | `clon/tests/test_boceto_rep_l1.py::test_h86_esc_en_pleno_arrastre_del_marco_no_mueve_nada` (y los otros `test_h86_*`) | 1054b654 |
| H87 | baja | Reparado | Usaba Deshacer por dentro y dejaba un rehacer | `clon/tests/test_boceto_rep_l1.py::test_h87_un_movimiento_que_vuelve_no_deja_rehacer` (y los otros `test_h87_*`) | 4a4776af |
| H88 | baja | Reparado | Una referencia repetida cortaba el lote entero | `clon/tests/test_boceto_rep_l1.py::test_h88_una_referencia_ya_proyectada_no_frena_a_las_demas` (y los otros `test_h88_*`) | fa664d03 |
| H89 | baja | Reparado | El diálogo se reabría sin mirar si el lienzo seguía abierto | `clon/tests/test_boceto_rep_l1.py::test_h89_terminar_mientras_se_elige_el_punto_no_reabre_el_cuadro` (y los otros `test_h89_*`) | e76a2678 |
| H90 | baja | Reparado | El arco sin solución salía en silencio | `clon/tests/test_boceto_rep_l1.py::test_h90_el_arco_tangente_alineado_avisa` (y los otros `test_h90_*`) | 398736f6 |
| H91 | baja | Reparado | El estado solo contaba curvas 2D | `clon/tests/test_boceto_rep_p6.py::test_h91_un_conflicto_en_3d_no_se_tapa` (y los otros `test_h91_*`) | 6467ca4e |
| H92 | baja | Reparado | El atajo no miraba Mayús | `clon/tests/test_boceto_rep_l1.py::test_h92_ctrl_mayus_z_rehace` (y los otros `test_h92_*`) | 0fd027b4 |
| H93 | baja | Reparado con B-2027 (falta repetirlo con mouse) | «Aceptar» del menú radial solo cambiaba de herramienta | `clon/tests/test_boceto_rep_l2.py::test_h93_aceptar_del_menu_radial_acepta_lo_armado` (y los otros `test_h93_*`) | b0ddd55b, 35f9c70d, f594b577 |
| H94 | baja | Reparado | El comando no estaba en el menú Restricciones | `clon/tests/test_boceto_rep_p6.py::test_h94_que_choca_esta_en_el_menu_de_restricciones_y_nombra_lo_que_choca` (y los otros `test_h94_*`) | e0ebb7f2, f18118a9, c7d870ad |
| H95 | baja | Reparado (test en Windows, sin mouse) | Colores escritos a mano fuera de temas.py | `clon/tests/test_boceto_rep_p6.py::test_h95_los_archivos_del_boceto_no_traen_colores_sueltos` (y los otros `test_h95_*`) | 4829abba |
| H96 | baja | Reparado | Las líneas de las manijas quedaban al cambiar la spline | `clon/tests/test_boceto_rep_calculo.py::test_h96_cortar_o_alargar_una_spline_se_lleva_sus_manijas` (y los otros `test_h96_*`) | 465b2710 |
| H97 | baja | Reparado | Ninguna restricción unía las copias con la línea guía | `clon/tests/test_boceto_rep_d2.py::test_arrastrar_la_linea_gira_las_copias` | 399835f8 |
| H98 | baja | Reparado | Corte exacto de 1e-12 para decidir si dos líneas son paralelas | `clon/tests/test_boceto_rep_calculo.py::test_h98_paralelas_casi_exactas_admiten_el_empalme` (y los otros `test_h98_*`) | 71aef24b |
| H99 | baja | Reparado | Limpiar comparaba splines sin mirar sus pesos | `clon/tests/test_boceto_rep_calculo.py::test_h99_limpiar_conserva_splines_de_distinta_forma` (y los otros `test_h99_*`) | 051681a3 |
| H100 | baja | Reparado | La guarda de Tangente solo miraba «coincidente», no la cuerda | `clon/tests/test_boceto_rep_calculo.py::test_h100_la_cuerda_de_un_arco_no_admite_tangente` (y los otros `test_h100_*`) | 57661d0d |
| H101 | baja | Reparado | Solo escalaba las curvas | `clon/tests/test_boceto_rep_i4.py::test_h101_escalar_un_boceto_entero_escala_los_puntos_sueltos` (y los otros `test_h101_*`) | fa87c126 |
| H102 | baja | Reparado | Partir un arco sumaba un «Igual» ya dado por el centro común | `clon/tests/test_boceto_rep_calculo.py::test_h102_partir_un_arco_no_agrega_restricciones_que_sobran` (y los otros `test_h102_*`) | 7e98d18f |
| H103 | baja | Reparado | Al fallar no devolvía las líneas infinitas | `clon/tests/test_boceto_rep_i4.py::test_h103_revincular_que_falla_deja_la_proyeccion_como_estaba` (y los otros `test_h103_*`) | d3d02260 |
| H104 | baja | Reparado | Usaba un boceto resuelto que no existe si el paso está suprimido | `clon/tests/test_boceto_rep_api.py::test_h104_un_boceto_suprimido_dice_que_no_esta_disponible` (y los otros `test_h104_*`) | 973a4cad |
| H105 | baja | Reparado | El informe no incluía los puntos ni el «fijo» quitado | `clon/tests/test_boceto_rep_api.py::test_h105_borrar_informa_tambien_los_puntos` (y los otros `test_h105_*`) | 20d5e812 |
| H106 | baja | Reparado | Los argumentos de otro modo se descartaban en silencio | `clon/tests/test_boceto_rep_api.py::test_h106_un_argumento_que_no_se_usa_se_rechaza` (y los otros `test_h106_*`) | 4c5b4dc5, ce6c7d3c, ba90ffe9, f7d51d67 |
| H107 | baja | Reparado | Siempre usaba 64 muestras | `clon/tests/test_boceto_rep_i4.py::test_h107_un_arco_grande_cumple_la_tolerancia` (y los otros `test_h107_*`) | 24918bcc |
| H108 | baja | Reparado | No miraba si la proyección estaba perdida | `clon/tests/test_boceto_rep_api.py::test_h108_no_borra_una_proyeccion_que_no_esta_perdida` (y los otros `test_h108_*`) | d497890f |
| H109 | baja | Reparado | La ayuda prometía de más, y con un conflicto contaba mal | `clon/tests/test_boceto_rep_api.py::test_h109_compute_sketch_no_promete_el_estado_de_cada_entidad` (y los otros `test_h109_*`) | 0ded2801, d5b5cc9c |
| H110 | baja | Reparado | Guardaba un paso aunque no movía nada | `clon/tests/test_boceto_rep_api.py::test_h110_mover_un_punto_determinado_no_deja_paso_de_deshacer` (y los otros `test_h110_*`) | 5c1a4405 |
| H111 | baja | Reparado | El origen y los ejes se trataban como curvas comunes | `clon/tests/test_boceto_rep_api.py::test_h111_los_ejes_del_origen_no_cambian` (y los otros `test_h111_*`) | a4ad77c6 |
| H112 | baja | Ya no pasa | El recálculo ya corta en 1 km | `clon/tests/test_boceto_rep_api.py::test_h112_la_cota_3d_tambien_corta_en_1_km` (y los otros `test_h112_*`) | e77c734f |
| H113 | baja | Reparado | Los puntos se unían redondeando a una grilla | `clon/tests/test_boceto_rep_api.py::test_h113_dos_puntos_casi_iguales_se_unen_aunque_caigan_en_casillas_distintas` (y los otros `test_h113_*`) | 36ebca1a, 64ff1ee8 |
| H114 | baja | Reparado | La curva se daba por cerrada con una tolerancia relativa | `clon/tests/test_boceto_rep_api.py::test_h114_lejos_del_origen_una_curva_abierta_sale_abierta` (y los otros `test_h114_*`) | e36011fe |
| H115 | baja | Reparado (test en Windows, sin mouse) | El fallo de perfiles se tragaba en el clic | `clon/tests/test_boceto_rep_l1.py::test_h115_si_los_perfiles_fallan_el_clic_avisa` (y los otros `test_h115_*`) | be90c16a |
| H116 | baja | Reparado (test en Windows, sin mouse) | La cota sin medida se salteaba sin avisar | `clon/tests/test_boceto_rep_l1.py::test_h116_una_cota_que_no_se_puede_medir_avisa_una_vez` (y los otros `test_h116_*`) | b45e60a6 |
| H117 | baja | Reparado | Guardaba en memoria el fallo de la letra | `clon/tests/test_boceto_rep_i4.py::test_h117_una_letra_que_fallo_no_queda_vacia_en_memoria` (y los otros `test_h117_*`) | de47c4dc |
| H118 | baja | Reparado | Una elipse fija sacaba a todo el boceto de la vía rápida | `clon/tests/test_boceto_rep_calculo.py::test_h118_una_elipse_fija_no_pierde_la_via_rust` (y los otros `test_h118_*`) | 68535c0e |
| H119 | baja | Reparado | Quedaba el ancla de la cara curva | `clon/tests/test_boceto_rep_api.py::test_h119_pasar_de_cara_curva_a_plana_limpia_el_ancla` (y los otros `test_h119_*`) | 0a855638 |
| H120 | baja | Reparado | No comprobaba el orden del timeline | `clon/tests/test_boceto_rep_api.py::test_h120_proyectar_algo_posterior_al_boceto_se_rechaza` (y los otros `test_h120_*`) | 1979b8b4, 4cd00561 |
| H121 | baja | Reparado (pieza de prueba de Linux, no es de la app) | Color de error escrito a mano y medidas de Arial | piezas de `scripts/prueba_ui` | af11cae6 |
| H122 | baja | Reparado | Bastaba con nombrar el comando para contarlo como cubierto | `clon/tests/test_boceto_rep_i4.py::test_h122_nombrar_un_comando_no_alcanza_para_darlo_por_probado` (y los otros `test_h122_*`) | c1b2e96f, 563643e6 |
| H123 | baja | Reparado | La pieza esperaba un clic que nunca daba | piezas de `scripts/prueba_ui` | 16d3db15 |
| H124 | baja | Reparado | El símbolo de una restricción tapaba el vértice | `clon/tests/test_boceto_rep_l1.py::test_h124_un_poligono_de_la_api_se_arrastra_o_lo_dice` (y los otros `test_h124_*`) | 7cc47b7e |
| H125 | baja | Reparado | El desfase no tenía mínimo | `clon/tests/test_boceto_rep_calculo.py::test_h125_un_desfase_casi_cero_se_rechaza` (y los otros `test_h125_*`) | 6aa28e67, 686c3dfb |
| H126 | baja | Reparado | El clic cerraba la caja y tiraba el valor | `clon/tests/test_boceto_rep_pantalla.py::test_h126_el_clic_en_otra_esquina_no_descarta_el_valor` (y los otros `test_h126_*`) | 8343cf3a |
| H127 | baja | Reparado en parte: sigue en B-2026 | Las casillas y botones de la paleta no tenían globo | `clon/tests/test_boceto_rep_p6.py::test_h127_todo_lo_de_la_paleta_dice_su_nombre_al_pasar_el_mouse` (y los otros `test_h127_*`) | 54e63f1f |
| H128 | baja | Reparado (test en Windows, sin mouse) | Con una cota 3D rota se movía sin el solver | `clon/tests/test_boceto_rep_l1.py::test_h128_con_una_cota_3d_rota_no_se_arrastra_y_lo_dice` (y los otros `test_h128_*`) | 93a7b082 |
| H129 | baja | Ya no pasa | La API ya informa lo que quita | `clon/tests/test_boceto_rep_calculo.py::test_h129_la_api_informa_lo_que_se_quita_al_empalmar_o_cortar` (y los otros `test_h129_*`) | 5a380f49 |
| H130 | baja | Ya no pasa | Toda curva ya admite la unión en el corte | `clon/tests/test_boceto_rep_calculo.py::test_h130_toda_curva_admite_la_union_del_punto_de_corte` (y los otros `test_h130_*`) | 5a380f49 |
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
