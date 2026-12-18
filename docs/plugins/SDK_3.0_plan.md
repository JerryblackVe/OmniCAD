# SDK 3.0 — plan por ítems

**Decisión de Gerardo (2026-12-10): el SDK 3.0 va primero en la cola**, antes que Solevación. El encargo original
(«Encargo maestro SDK 3.0», 510 líneas, fuera del repo) es la especificación de fondo; este archivo es el plan que
se ejecuta. Cada ítem tiene su fila en [mejoras.md](../seguimiento/mejoras.md) y su lugar en
[ahora.md](../seguimiento/ahora.md). Analizado el 10/12 contra el código y con una segunda opinión de Fable.

## Qué es SDK 3.0

Que un plugin (o una IA) arme herramientas con tarjeta, selección de cualquier geometría, asas en la vista y previa,
sin tocar OmniCAD. Las herramientas nativas y las de plugins conviven en un solo catálogo. «SDK 3.0» es el nombre de
trabajo: no cambia números. El SDK Python sube su `VERSION_SDK` (en `clon/omnicad/sdk.py`) por cada
capacidad nueva sin romper la `VERSION_API` vigente; el SDK de motores nativos (`sdk_paquetes_nativos.py`, `"2"`, SDK 2.1)
no se toca por esto.

## Reglas de diseño (valen para todos los ítems)

1. **Fachada sobre lo que ya existe.** La selección (`ui/comando.py` › `Seleccion`, `visor3d.FILTROS`), las asas
   (`ui/manipuladores.py`, `ui/comandos/asas_*.py`) y la resolución de perfiles sin Qt (`timeline/entidades.py`) ya
   están. No se duplica ningún motor.
2. **Descriptores de datos, no código.** Campos, asas y anclas («centro del perfil», «normal de la cara») se declaran
   como datos validados y serializables a JSON. Así un motor externo (Rust, C++) podrá usar el mismo contrato más
   adelante. Sin Qt en `sdk*.py`.
3. **Cada capacidad con su versión MCP/CLI, test y doc** (regla 10), y la lista UX de
   [protocolo_ux.md](../protocolo_ux.md) si toca la UI.
4. **Un ítem por sesión**, en su worktree. Lo que aparece fuera del ítem va como fila nueva.

## Ítems, en orden

| Orden | ID | Qué | Listo cuando |
|---|---|---|---|
| 1 | P-391 | Selección universal en tarjetas de plugin | Tipos nuevos `perfil`/`perfiles`, `curva_boceto`, `plano`, `eje`, `punto` y campos con **varios tipos a la vez** (perfil + cara plana), hoy imposible porque `ui/comandos/plugins.py` exige un solo tipo por campo. Resolvedor público en el SDK que devuelve las caras de uno o varios perfiles del mismo boceto (envuelve `resolver_todas` de `timeline/entidades.py`). Referencia borrada o ambigua: error claro, nunca otra elegida en silencio |
| 2 | P-392 | Ejemplo de extrusión de perfiles por API pública, MCP y CLI | Plugin de ejemplo en `clon/tests/plugins_prueba/` empaquetado con `pack_plugin` y validado con `check_plugin_package`: rectángulo 20×30×10 = 6000 mm³, anillo 40×60 con hueco 10×20 × 10 = 22000 mm³, `geo.es_valida`; editar la cota del boceto actualiza el sólido; guardar/abrir conserva las referencias; un agente pasa el perfil por MCP/CLI. OminiExtruder fue solo un experimento para probar el SDK (Gerardo, 10/12): no se desarrolla |
| 3 | P-393 | Asas declarativas para plugins | Descriptores `Flecha`, `AsaRadial`, `Angulo`/`AnilloAngulo` y `CajaValor` ligados a un campo de la tarjeta, sobre el gancho de asas de `ui/comando.py`. Arrastrar cambia el campo y la previa; teclear mueve el asa; Esc no deja nada; una prueba por tipo. Solo plugins en proceso (`.whl`) |
| 4 | P-400 | Acción de plugin (tarjeta sin paso) y `sdk.llamar` a cualquier herramienta | Desde un botón del ejemplo: dibuja un boceto, crea una unión y cambia un color en un solo deshacer |
| 5 | P-394 | Catálogo único de herramientas | Primero auditar lo que ya hay (`ui/cinta.py` › personalizar/anclar, `ui/sugerencias.py`, lista central de deshabilitados P-169, atajos). Después: ID estable por herramienta nativa o de plugin, mostrar/ocultar sin desregistrar, ubicar en la cinta y en las sugerencias por contexto (un plugin que acepta perfiles aparece al elegir un perfil, junto a Extruir), restaurar de fábrica. Por MCP/CLI. El plugin declara pestaña, grupo y contexto |
| 6 | P-403 | Herramienta compuesta: comandos que ya existen en un solo paso editable | Un ejemplo arma extruir + empalme + agujero como un paso que se edita y recalcula |
| 7 | P-404 | Abrir un archivo aunque falte el plugin (cambia lo decidido en P-243) | Abre y se ve igual; el paso queda congelado y se avisa |
| 8 | P-405 | Funciones públicas y estables de geometría y pasos | Los ejemplos importan solo de `omnicad.sdk`; un test cuida las firmas |
| 9 | P-401 | Campos de tarjeta que faltan (archivo, color, calculado, condicional, deslizador) | Un ejemplo exporta a un archivo elegido y muestra un campo según otro |
| 10 | P-406 | El plugin guarda sus datos dentro del archivo | El dato sobrevive guardar, reabrir y deshacer |
| 11 | P-407 | Probar un plugin sin reiniciar OmniCAD | Un cambio del plugin se ve sin cerrar la app |
| 12 | P-395 | Eventos, superposiciones, controles en el visor y comandos de boceto | Entregado en SDK 1.10 y 1.14 (eventos, dibujos, controles, herramientas de boceto); el resto de las fases 3 y 7.3–7.5 se partió en P-425…P-430. Selectores y tarjetas avanzadas (P-426) entregados en SDK 1.20. Sin ventanas de desarrollo nuevas |
| 13 | P-402 | Formatos de plugin en Abrir y Exportar | Un formato de plugin aparece en Archivo › Exportar |
| 14 | P-396 | Protocolo multilenguaje y plugins híbridos | Un plugin interactivo con motor externo usando los mismos descriptores de datos; ejemplos reales en Python y Rust. Previa contra un proceso externo sin trabar la ventana. Respeta el aislamiento del SDK 2.1 |
| 15 | P-425 | Enganches e inferencias para plugins | Entregado en SDK 1.19: `trazo.candidato` / `trazo.enganchar`, `infer_sketch_snap` (puntos, rejilla, `persistent`, `show`) y `snap` en las herramientas de boceto; ejemplo `13_enganches` |
| 16 | P-426 | Selectores y tarjetas avanzadas | Entregado en SDK 1.20: `ampliar` (cadena, tipo, radio, tamaño), lista de selecciones, `rango`, `habilitado_si` con motivo, ventana y lazo; ejemplo `17_selectores` |
| 17 | P-427 | Eventos de puntero, teclado y arrastre para plugins | Entregado en SDK 1.22: `plugin.evento("puntero")` y `("tecla")` en la vista y el boceto (quien devuelve `True` se queda con el gesto; Esc lo cancela), `send_plugin_input`; ejemplo `15_arrastre` |
| 18 | P-428 | Cámara y navegación | Entregado en SDK 1.21: `get_camera`, `get_cursor_ray`, `fit_view` y `look_at_face`; ejemplo `14_camara` |
| 19 | P-429 | Manipuladores propios y controles compuestos | Entregado en SDK 1.24: `sdk.AsaPropia` (varias por campo) y `sdk.AsaBoceto`, dibujos de pantalla y de plano, fantasmas, siluetas, controles en grupo, `drag_plugin_handle`; ejemplo `16_manipuladores` |
| 20 | P-430 | Extensiones de interfaz: clic derecho, barras, tablas, gráficos e imágenes | Entregado en SDK 1.23: `contexto` en `accion` y `panel`, `plugin.barra` y `Tabla` / `Grafico` / `Imagen` en el texto de un panel; ejemplo `18_interfaz` |
| 21 | P-397 | Temas, menús e íconos por plugin, espacio de trabajo exportable y motores de la fase 4 | Entregado en SDK 1.37 a 1.39: `plugin.tema`, `plugin.menu` y `plugin.iconos`; `export_workspace` / `import_workspace` y los botones de Preferencias › General; ejemplos `19_motores` y `20_personalizar`. Deformación, pincel de malla y FEA no tienen motor: P-479 a P-481 |

## Postergado

- **Fase 4 del encargo, revisada el 12/12 (P-397).** Con motor y expuestos al SDK por `sdk.llamar`: revisión de impresión
  (`check_printability`), render (`render_image`), animación (`motion_study`, `create_storyboard`, `export_animation_video`),
  malla (`smooth_mesh`, `remesh`, `reduce_mesh`) y fabricación (`create_lattice_infill`, `export_flat_pattern_dxf`);
  ejemplo `19_motores` y sección «Motores de la app» de la guía. Sin motor, y por eso sin control en el SDK (serían botones
  que no hacen nada): deformación libre ([P-479](../seguimiento/despues.md)), pincel de malla
  ([P-480](../seguimiento/despues.md)) y cargas FEA ([P-481](../seguimiento/despues.md)).

## Fuera de alcance (decisión de Gerardo en el encargo)

Plugin Studio, editor de código o de nodos, depurador, grabador, asistente de plugins, marketplace, tienda, cuentas
o descargas automáticas. La IA externa hace los plugins; OmniCAD los hace posibles y sigue simple.
