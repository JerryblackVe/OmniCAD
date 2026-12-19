# -*- coding: utf-8 -*-
"""Qué herramientas del catálogo puede llamar un plugin aislado (`sdk_proceso.Anfitrion._herramienta`).

Lista blanca por herramienta (B-1304): una herramienta que no está en LEE, CAMBIA o ARCHIVOS no se le abre a ningún plugin,
aunque sea nueva y diga `modifica=False` (el nombre de sus parámetros o ese indicador no deciden nada). Cada una está en una
sola lista y `tests/test_b1304_permisos_herramientas.py` falla si el catálogo y estas listas no coinciden: al agregar una
herramienta hay que decidir acá qué puede hacer un plugin con ella.

- LEE: solo mira el documento abierto; pide el permiso «lee».
- CAMBIA: cambia solo el documento abierto, en un paso de deshacer, o lo que se ve de él (componente activo, qué se muestra,
  inspección limpia: B-1320); pide «cambia».
- ARCHIVOS: lee o escribe archivos de la persona o su biblioteca; pide «archivos» y además «lee» o «cambia».
- NUNCA: toca algo que no es el documento (otras pestañas, otros plugins, preferencias, el asistente, el código de OmniCAD,
  la instalación). Un plugin usa su propia API del SDK para lo suyo.
"""

# pide «lee»
LEE = frozenset("""
    analyze_geometry analyze_mesh_features capture_viewport check_geometry check_interference
    check_printability compare_to_mesh compute_sketch describe_operation describe_plugin_card design_advice
    design_plugins drag_component estimate_carbon_footprint find_edges find_faces find_features
    find_redundant_constraints find_similar_components find_snap_points find_underconstrained fit_tolerance gear_info
    get_animation_frame get_assembly get_browser_state get_camera get_contact_sets get_cursor_ray get_drawing
    get_drawing_geometry get_drawing_image get_entity_origin get_face_grid get_guide get_mesh_info get_parameter_units
    get_parameters get_physical_properties get_plugin_capabilities get_plugin_job get_plugin_overlays
    get_profile_sketches get_properties get_recipe get_render_scene get_scene_info get_selection get_sheet_metal_info
    get_sketch get_sketch_organization get_spline_curvature get_storyboard get_timeline get_vector_objects list_vector_object_parts
    get_vector_regions get_viewport_image infer_sketch_snap infer_sketch_snap_3d inspect_stitch list_appearances
    list_examples list_fonts list_graph_nodes list_icon_packs list_materials list_operation_types list_plastic_rules
    list_plugin_showcase list_plugins list_render_environments list_sheet_metal_rules list_storyboards list_themes
    list_tool_catalog map_to_face measure_angle measure_distance motion_study motion_study_pose parameter_sweep pick_appearance
    ray_hit_bodies search_help select_bodies select_by_boundary select_by_seed_and_boundary select_entities select_vector_objects
    simplify_stroke sketch_view suggest_auto_constraints suggest_move_axes thread_info
    validate_vector_objects
""".split())

# pide «cambia»
CAMBIA = frozenset("""
    activate_component add_animation_action add_animation_annotation add_constraint add_constraint_3d add_dimension
    add_dimension_3d
    add_drawing_balloon add_drawing_center_mark add_drawing_centerline add_drawing_dimension add_drawing_note
    add_drawing_table add_drawing_text add_drawing_view add_text align_bodies align_vector_objects apply_recipe
    assign_plastic_rule auto_constrain auto_explode bake_graph boolean_operation break_projection_link
    calibrate_canvas capture_position chamfer circular_pattern clean_mesh clean_sketch clear_appearance clear_plugin_overlays
    combine_face_groups combine_meshes combine_profiles combine_vector_objects constrain_components convert_mesh
    convert_to_sheet_metal copy_sketch_entities copy_storyboard create_as_built_joint create_base_feature
    create_base_flange create_boss create_boundary_fill create_bounding_solid create_box create_clearance_test
    create_coil create_component create_construction_axis create_construction_plane create_construction_point
    create_contact_set create_contour_flange create_cylinder create_drawing create_edge_flange create_emboss
    create_face_group create_flat_pattern create_fluid_volume create_gear create_gear_pair create_geometric_pattern
    create_hem create_hole create_joint create_joint_origin create_lattice_infill create_lip_groove
    create_mesh_section_sketch create_motion_link create_organic_voronoi create_parameter create_patch create_pipe
    create_polygon create_rack create_rest create_rib create_rigid_group create_ruled_surface create_shaft
    create_sketch create_snap_fit create_sphere create_sprocket create_storyboard create_surface_box
    create_surface_coil create_surface_cylinder create_surface_extrude create_surface_loft create_surface_pipe
    create_surface_revolve create_surface_sphere create_surface_sweep create_surface_torus create_thread create_torus
    create_ucs create_vector_object create_voronoi create_web cycle_component_color delete_animation_action
    delete_contact_set delete_drawing_element delete_faces delete_feature delete_parameter delete_sketch_entities
    delete_sketch_entities_3d delete_storyboard delete_vector_objects distribute_bodies draft draw_arc draw_arc_3d
    draw_blend_curve draw_circle draw_circle_3d draw_conic draw_conic_3d draw_ellipse draw_ellipse_3d draw_line
    draw_line_3d draw_point draw_point_3d draw_rectangle draw_rectangle_3d draw_slot draw_spiral draw_spline
    draw_spline_3d draw_star draw_tangent_circle draw_text_3d drive_joint drop_to_plane duplicate_feature
    duplicate_vector_objects duplicate_with_joints edit_animation_action edit_dimension edit_drawing_annotation
    edit_drawing_view edit_face edit_feature edit_isoparametric_curve edit_sketch_pattern edit_sketch_spline edit_text
    erase_and_fill_mesh explode_text extend_sketch_curve extend_surface extrude fillet fillet_surface
    fit_curves_to_mesh_section fit_view fold generate_face_groups ground_component group_vector_objects
    include_3d_geometry insert_fastener intersect_curves isolate_bodies isolate_vector_objects isoparametric_curve
    join_by_bend loft look_at_face manage_analysis manage_browser manage_comments
    manage_configurations manage_feature_groups manage_lost_projections manage_named_views manage_selection_sets
    mirror mirror_sketch move_body move_drawing_element move_faces move_feature move_sketch_point
    move_vector_objects_to_group multi_transform offset_edges offset_faces offset_profiles offset_sketch_curves
    offset_surface offset_vector_objects path_pattern pin_component plane_cut_mesh point_pattern project_spun_profile
    project_to_sketch project_to_surface realize_copies rebuild_features recompute_all reconstruct_from_mesh
    rectangular_pattern redefine_sketch_plane redo reduce_mesh refold release_offset remesh remove_bodies
    remove_features remove_fillets remove_interference rename rename_storyboard repair_body repair_mesh
    replace_constraint replace_face replace_with_primitive reverse_mesh_normals reverse_storyboard
    reverse_surface_normal revert_position revolve rip run_operation scale_body scale_mesh section_view separate_mesh
    separate_vector_regions set_animation_camera set_appearance set_body_opacity set_browser_visibility set_clean_inspection set_circle_radius
    set_component_initial_position set_contact_mode set_document_units set_drawing_sheet set_flat_pattern_view
    set_grid set_home_view set_joint_limits set_line_type set_marker set_material set_object_visibility set_parameter
    set_render_camera set_render_scene set_sheet_metal_rule set_sketch_curve set_vector_object set_view
    set_visual_style shell shell_mesh show_deviation_map show_field_mesh silhouette_split simplify_vector_object
    sketch_chamfer sketch_circular_pattern sketch_fillet sketch_from_spec sketch_rectangular_pattern smooth_mesh
    split_body split_face split_sketch_curve stitch_surfaces suppress_feature sweep tessellate thicken
    transform_sketch transform_sketch_3d transform_vector_objects trim_sketch_curve trim_surface undo unfold
    ungroup_vector_object unstitch_surfaces untrim_surface
""".split())

# pide «archivos» y «lee» o «cambia»
ARCHIVOS = frozenset("""
    add_font_folder create_plastic_rule create_sheet_metal_rule create_volumetric_lattice decal_view define_material
    delete_material delete_plastic_rule delete_sheet_metal_rule edit_appearance edit_canvas export export_animation_video
    export_drawing export_flat_pattern_dxf export_hidden_line_svg export_mesh export_parameters export_sketch
    get_bill_of_materials get_import_report import_parameters insert_canvas insert_derive insert_dxf insert_file
    insert_svg inspect_f3d inspect_svg manage_appearance manage_carbon_materials render_image run_graph save_document set_decal
    trace_image
""".split())

# ningún plugin
NUNCA = frozenset("""
    answer_plugin_questions app_screenshot assistant_ask build_usage_report cancel_plugin_job create_plugin_signing_key
    list_plugin_signers sign_plugin trust_plugin_signer untrust_plugin_signer verify_plugin_signature
    cancel_plugin_optimization cancel_plugin_task check_plugin_package close_document_tab detect_assistant_clis
    diagnose_native_plugin discard_recoverable_document download_plugin drag_plugin_handle execute_code
    export_workspace find_in_window fire_plugin_timers forget_recent_document get_assistant_chat get_assistant_config
    get_native_isolation_status get_native_publisher_status get_plugin_data get_plugin_dependencies
    get_plugin_optimization get_plugin_permissions get_plugin_python_runtimes get_plugin_settings get_plugin_task
    get_plugin_task_result get_preferences get_project_instructions get_ribbon get_usage_log get_usage_settings
    get_usage_summary get_worst_freezes import_workspace install_native_plugin list_assistant_chats
    list_assistant_models list_document_tabs list_error_reports list_plugin_tasks list_recent_documents
    list_recoverable_documents list_shortcuts manage_command_presets manage_macros mark_usage_event
    migrate_plugin_data new_document open_document open_document_tab open_example pack_plugin read_error_report
    read_plugin_task_output record_macro recover_document reload_plugin report_issue_url reset_overlay_style reset_ribbon reset_shortcuts
    retry_plugin_task run_bench run_checks run_macro send_plugin_input set_assistant_config set_icon_pack
    set_plugin_data set_plugin_settings set_preference set_project_instructions set_ribbon_section set_shortcut
    set_theme set_tool_suggestions set_tool_visibility set_usage_logging start_plugin_optimization start_plugin_task
    solver_journal_replay solver_journal_start solver_journal_stop switch_document_tab test_plugin uninstall_native_plugin update_native_plugin visualize_plugin_data
""".split())


def nivel(nombre):
    """«lee», «cambia», «archivos» o «nunca» (lo que no está en ninguna lista)."""
    return ("lee" if nombre in LEE else "cambia" if nombre in CAMBIA else "archivos" if nombre in ARCHIVOS else "nunca")
