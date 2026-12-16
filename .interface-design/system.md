# Sistema de interfaz de OmniCAD

Guardado el 2026-12-15 desde la rama `item/UX-TARJETAS` (tarjetas redondeadas, tema Identidad,
cinta flotante y menús en dos columnas). Aplicar en toda superficie nueva o tocada.

## Dirección y sensación

- **Quién:** quien modela piezas para imprimir en 3D, una mano en el mouse, en sesiones largas.
  Viene de pensar la pieza (qué forma, qué medida) y va a verificarla en la vista 3D.
- **Verbo principal:** encontrar el comando y correrlo en segundos; verificar la pieza sin perderla de vista.
- **Sensación:** taller digital denso — banco de trabajo, no brochure. Estructura casi invisible:
  bordes finos, un solo acento, jerarquía por peso y tono, no por tamaño.
- **Firma:** la cinta y los paneles **flotan como tarjetas con radio sobre el lienzo 3D** (nunca
  pegados al borde sin aire), y todo comando vive en la tarjeta común (cabecera, ≤5 campos,
  «Más opciones», pie con Cancelar izquierda / Aceptar derecha).

## Profundidad y radios

- Estrategia única: **solo bordes** (sin sombras). Superficies: fondo → panel → flotante →
  cabecera, de a pocos puntos de luz por nivel (`fondo`, `panel`, `flotante`, `flotante_cabecera`
  en `temas.py`). Un solo tono (slate), solo cambia la luz.
- Escala de radios (`RADIO_CHICO/MEDIANO/GRANDE` en `temas.py`): campos y botones **6 px**,
  tarjetas de comando **8 px** (`radio_mediano`), cinta / navegador / paneles grandes **12 px**
  (`radio_grande`), grupos de la cinta **10 px**. Concéntrico: el radio exterior = interior + aire.
- El recorte real de esquinas lo hace una **máscara redondeada** instalada en `temas.aplicar_a_app`
  (el QSS solo redondea el borde, no recorta el fondo): objetos `panel_comando`, `panel_flotante`,
  `cinta`, `navegador`, `menu_grupo_flotante`, `contenido_preferencias`, `arbol_preferencias`. Al cambiarla: comparar la región antes de `setMask`
  (sin ese corte hay recursión Resize↔setMask) y muestrear el arco fino (cada 6°; con pocos puntos
  sale chaflán, no redondo).

## Espaciado y densidad

- Base **4 px**, múltiplos (`ESPACIO_1..4` = 4/8/12/16 en `temas.py`).
- Densidad de taller: letra 9 pt, campos con padding 4×8, filas de menú de ~28 px.
- Ritmo: grupos apretados adentro y acomodados a la izquierda en una fila predecible, juntos y
  en orden, con el aire entre tarjetas desde la escala de temas (`ESPACIO_GRUPOS =
  temas.ESPACIO_2`, 8 px) y el excedente solo al final de la fila (pedido del usuario, 2026-12-15).

## Jerarquía tipográfica

- Un tamaño base (9 pt) y tres niveles por peso+tono: **título 600** (`#titulo_comando`),
  etiquetas en `texto_tenue`, valores en `texto` pleno. Atajos y metadatos en `texto_tenue`.
- Nada de tamaños sueltos: los pasos salen de `_TAMANOS_QSS` y los escala Preferencias › Apariencia.

## Paleta (tema de fábrica: «Graphite Emerald», desde 2026-12-15)

Definida como datos en `temas.py` (`INCLUIDOS["graphite_emerald"]`, `DEFECTO = "graphite_emerald"`):

| Rol | Valor | Nota |
|---|---|---|
| Principal / acento / botón primario / selección | `#10b981` | verde esmeralda protagonista |
| Fondo oscuro | `#171b21` (paneles `#222830`) | |
| Texto / tenue | `#e7ebf0` / `#aab4c0` | |
| Enlace (verde claro) | `#34d399` | |
| Fondo de la vista 3D | `#78988d` a `#67887d`, rejilla `#a9c46c` | solo el preset de fábrica; el fondo personalizado guardado manda |
| Correcto | `#10b981` | |
| Advertencia | `#f59e0b` | |
| Error (texto en oscuro) | `#f87171` | derivado claro del `#ef4444` (contraste ≥ 4,5; el exacto da 3,95) |

- Los otros diez temas quedan intactos y elegibles («Identidad» incluido). Quien ya tenga un tema guardado conserva el suyo; el de fábrica nuevo rige para instalaciones nuevas y restablecimiento.
- Todo texto ≥ 4,5:1 lo verifica `test_temas` (pares en `temas.PARES_CONTRASTE`) para **cada** tema.
- Estilos **solo** desde `temas.py` (regla 14): nada de `#rrggbb` ni `border-radius` sueltos en `ui/`.
  Al tocar la plantilla: regenerar `clon/tests/datos/qss_base.qss` (es la copia dorada del QSS de fábrica).

## Patrones clave (medidas)

- **Tarjeta de comando** (`PanelComando`, `#panel_comando`): cabecera con insignia `#icono_cmd`
  26×26 radio 6 fondo `seleccion` (pixmap ≤18 px, ver docstring de `armar_cabecera`), título 600,
  extras «☆ ⋯ ? ✕». Campos radio 6, padding 4×8; el de selección activo con borde `acento`,
  fondo `activo` y texto `texto` (no `enlace`). «Más opciones» plegado en simple y recordado en
  experto. Pie fijo: Cancelar con caja a la izquierda, Aceptar primario a la derecha; Aceptar gris
  hasta que los datos sean válidos. Foco: borde del acento en campos y botones.
- **Cinta flotante** (`#cinta` + `#grupo_cinta`): barra con margen 8/10, borde y radio 12;
  cada grupo, su tarjeta (fondo `flotante`, borde suave, radio 10) sin línea divisoria;
  pestaña activa tipo píldora (`seleccion` + borde `seleccion_borde` + subrayado `acento`);
  el Asistente IA va `destacado` (borde de acento, fondo `seleccion`). Título del grupo abajo,
  centrado, con ▾. Los grupos se acomodan a la izquierda, juntos y en orden, con el Asistente
  pegado al grupo SELECCIONAR y un único stretch al final de la fila; la compactación a
  solo-ícono cubre B-495.
  El fondo de cada tarjeta de grupo es el token `flotante` al 40 % de opacidad sobre la barra
  (`flotante_40`, derivado en `temas.generar_qss`).
- **Menú de grupo en dos columnas** (`_PanelMenuGrupo`): tarjeta flotante radio 10, columnas
  divididas por línea vertical, secciones separadas horizontalmente, reparto a la columna más
  corta y filas de alto fijo (el aire sobrante va al final de la columna, nunca entre filas).
  Fila: ícono + texto, atajo a la derecha en tenue, ⋮ al pasar el mouse (anclar/cambiar teclas
  vía `FiltroMas`), arrastre de la fila a un grupo (MIME_COMANDO). Submenús como `QMenu` al lado.
  El `QMenu` del botón queda como modelo de acciones (las pruebas lo leen); la cara del botón
  abre el panel.
- **Navegador** (`#navegador`): tarjeta flotante radio 12 sobre el visor; cabecera con las
  esquinas superiores de la tarjeta; buscador inset con radio 6 y margen propio.
- **Preferencias**: árbol y contenido como tarjetas (`#arbol_preferencias`, `#contenido_preferencias`)
  y pie en banda (`#pie_preferencias`) con Aplicar/Cancelar como `#boton_secundario` con caja.
  General conserva solo lo de cada día; lo técnico vive en la subpágina «Avanzado» bajo General
  (la búsqueda lo encuentra igual). Casillas con indicador propio desde la plantilla QSS.
- **Barra de estado / mensajes:** una línea, símbolo + texto; la instrucción pendiente en texto
  plano con su flecha (sin banda de fondo — decisión tras revisión visual).

## Referencias visuales que fijaron la dirección

- Tarjeta clara de Extruir (Fusion): insignia, campo activo teñido, radios, pie fijo.
- Cinta flotante con grupos-tarjeta y Asistente destacado (imagen del coordinador, 2026-12-14).
- Paleta de identidad pedida: `#007F78 / #F8FAFC / #20262E / #CBD5E1 / #0891B2 / #16A34A / #D97706 / #DC2626`.

## Antes de mostrar un cambio

- `test_temas` (contraste de todos los temas) + la prueba del componente tocado, en verde y con salida real.
- Captura real antes/después en `Desktop\MODIFICADO\` (la ventana de la app, no un mockup).
- Squint test: entrecerrando los ojos se lee la jerarquía y nada grita (bordes quietos, un acento).
