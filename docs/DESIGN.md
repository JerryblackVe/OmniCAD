---
name: OmniCAD
description: CAD 3D paramétrico para modelar piezas que se imprimen en 3D, en un taller digital denso.
colors:
  primary: "#10b981"
  primary-hover: "#34d399"
  primary-deep: "#173c34"
  link: "#34d399"
  background: "#171b21"
  surface: "#222830"
  surface-raised: "#303740"
  surface-card: "#222830"
  surface-input: "#303740"
  surface-floating: "#222830"
  surface-floating-header: "#171b21"
  text: "#e7ebf0"
  text-muted: "#aab4c0"
  text-inactive: "#68737e"
  border: "#353e48"
  border-soft: "#2a323d"
  hover: "#3a4350"
  selection: "#173c34"
  success: "#10b981"
  warning: "#f59e0b"
  error: "#f87171"
typography:
  title:
    fontFamily: "Segoe UI, system-ui, sans-serif"
    fontSize: "9pt"
    fontWeight: 600
  body:
    fontFamily: "Segoe UI, system-ui, sans-serif"
    fontSize: "9pt"
    fontWeight: 400
  label:
    fontFamily: "Segoe UI, system-ui, sans-serif"
    fontSize: "8pt"
    fontWeight: 400
rounded:
  micro: "4px"
  field: "6px"
  card: "8px"
  group: "10px"
  panel: "12px"
spacing:
  space-1: "4px"
  space-2: "8px"
  space-3: "12px"
  space-4: "16px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "#ffffff"
    rounded: "{rounded.field}"
    padding: "5px 14px"
  button-primary-hover:
    backgroundColor: "{colors.primary-hover}"
    textColor: "#ffffff"
    rounded: "{rounded.field}"
    padding: "5px 14px"
  button-secondary:
    backgroundColor: "{colors.surface-input}"
    textColor: "{colors.text}"
    rounded: "{rounded.field}"
    padding: "5px 14px"
  input:
    backgroundColor: "{colors.surface-input}"
    textColor: "{colors.text}"
    rounded: "{rounded.field}"
    padding: "4px 8px"
  command-card:
    backgroundColor: "{colors.surface-floating}"
    textColor: "{colors.text}"
    rounded: "{rounded.card}"
  ribbon-group-card:
    backgroundColor: "{colors.surface-floating}"
    textColor: "{colors.text}"
    rounded: "{rounded.group}"
  group-menu-panel:
    backgroundColor: "{colors.surface-floating}"
    textColor: "{colors.text}"
    rounded: "{rounded.group}"
    padding: "6px 8px"
  tab-active:
    backgroundColor: "{colors.selection}"
    textColor: "{colors.text}"
    rounded: "{rounded.card}"
    padding: "4px 14px 3px 14px"
---

# Design System: OmniCAD

## 1. Overview

**Creative North Star: "El banco de trabajo"**

OmniCAD es una herramienta de taller, no una vidriera: una persona modela una pieza para imprimirla en 3D, en sesiones largas, y la interfaz tiene que desaparecer entre ella y el lienzo. Por eso la estructura es casi invisible: bordes finos, un solo acento, jerarquía por peso y tono antes que por tamaño, y ningún panel pegado al borde sin aire. La cinta y los paneles flotan como tarjetas con radio sobre la vista 3D, y cada tarea abre una sola tarjeta con máximo 5 campos visibles y el resto plegado en «Más opciones».

Este sistema rechaza de frente lo que `PRODUCT.md` marca como anti-referencia: una página de marketing o brochure, la copia de Fusion 360 como imitación, los paneles pegados al borde sin aire, la sombra decorativa o el efecto cristal, varios colores gritando a la vez, e íconos con letra suelta o siglas. La familiaridad es una virtud acá: quien conoce el género tiene que sentarse y confiar en el primer minuto.

**Key Characteristics:**

- Un tono slate que solo cambia de luz por nivel (fondo, panel, flotante, cabecera), sin sombras.
- Un solo acento verde azulado para selección, foco y acción primaria; el resto del color es semántico.
- Radios concéntricos y chicos: campo 6, tarjeta 8, grupo 10, panel grande 12.
- Densidad de taller: base tipográfica de 9 pt, espaciados múltiplos de 4, filas de menú de ~28 px.
- Todo color, radio y espaciado sale de `ui/temas.py`; ningún `#rrggbb` ni `border-radius` suelto en `ui/`.

## 2. Colors

Una paleta slate oscura con un acento verde azulado de marca. El frontmatter captura el tema de fábrica, «Identidad»; los otros nueve temas incluidos guardan las mismas claves de token en `temas.py` y se eligen en Preferencias, así que ninguna pantalla nueva puede depender de un hex suelto.

### Primary

- **Verde azulado de marca**: la acción primaria, el foco, la selección y el subrayado de la pestaña activa. Es el acento único: si aparece en dos lugares a la vez, uno de los dos sobra.
- **Verde azulado de enlace**: derivado claro del primario para texto sobre fondo oscuro, porque el tono exacto de marca se lee azul y pierde contraste en texto chico.

### Secondary

- **Semánticos de estado**: verde para correcto, ámbar para advertencia, rojo claro para error en texto. Son vocabulario de estado, nunca decoración: dicen «esto salió bien», «ojo» o «esto está mal» y nada más.

### Neutral

- **Fondo y superficies**: cuatro niveles de luz del mismo slate, del fondo de la ventana a la cabecera flotante. La profundidad se lee por nivel de luz y borde, nunca por sombra.
- **Texto**: blanco azulado pleno para valores, tono tenue para etiquetas, atajos y metadatos, tono inactivo solo para lo deshabilitado.
- **Bordes**: borde pleno para contener tarjetas, borde suave para separar adentro de una tarjeta. Un solo tono de borde por superficie.

### Named Rules

**The One Accent Rule.** El verde azulado de marca se usa para acción primaria, foco, selección y estado activo. Nunca como fondo decorativo de una superficie entera ni en texto común.

**The Raw Hex Rule.** Prohibido escribir un color o un radio fuera de `ui/temas.py`. Si una pantalla nueva necesita un valor, primero nace el token y después se usa.

## 3. Typography

**Display Font:** ninguna, la interfaz de producto no tiene tamaños de exhibición.
**Body Font:** Segoe UI (configurable en Preferencias > Apariencia), con fallback al sans del sistema.
**Label/Mono Font:** la misma familia; no hay monoespaciada en la interfaz.

**Character:** una sola familia ordena todo por peso y tono. El título pesa 600, la etiqueta baja un tono, el valor va en texto pleno. Sin tamaños sueltos: los pasos salen de la escalera del tema y los escala el porcentaje de Preferencias.

### Hierarchy

- **Title** (600, 9 pt): el nombre del comando en la cabecera de su tarjeta y los títulos de grupo de la cinta.
- **Body** (400, 9 pt): valores, opciones y textos de ayuda. Es el tamaño de trabajo de toda la app.
- **Label** (400, 8 pt): atajos en menús, metadatos y notas secundarias, siempre en tono tenue.

### Named Rules

**The One Family Rule.** Una sola familia tipográfica con peso y tono. Nada de sumar una segunda voz para «dar carácter» a una pantalla de trabajo.

## 4. Elevation

No hay sombras en este sistema, por decisión: la profundidad se construye solo con bordes finos y niveles de luz del mismo tono. Cada salto de nivel (fondo a panel, panel a flotante, flotante a su cabecera) sube apenas unos puntos de luz y suma un borde de 1 px. Una tarjeta no se despega del lienzo con sombra: se despega con su marco y su radio.

### Named Rules

**The Border-Only Rule.** La jerarquía de superficies se dice con borde y luz, nunca con sombra. Si una tarjeta necesita «flotar más», se le sube el nivel de luz un paso, no se le agrega sombra.

## 5. Components

### Buttons

- **Shape:** radio de campo (6px), el mismo en todo botón y campo de texto.
- **Primary:** fondo en el acento de marca con texto blanco y padding de 5px 14px. Es el botón Aceptar de cada tarjeta, siempre abajo a la derecha, y queda gris hasta que los datos son válidos.
- **Hover / Focus:** el primario oscurece un paso en hover; el foco marca el borde con el acento en campos y botones. Nada de sombras ni de escalas al pasar el mouse.
- **Secondary / Ghost:** fondo de entrada con borde y texto pleno para Cancelar, siempre a la izquierda del primario y siempre visible. Los botones de ícono son planos y ganan fondo de hover con borde al pasar el mouse.

### Cards / Containers

- **Corner Style:** tarjeta de comando con radio de tarjeta (8px); paneles grandes, cinta, Navegador y contenido de Preferencias con radio de panel (12px); grupos de la cinta y menú de grupo con radio de grupo (10px). Concéntrico: el radio exterior es el interior más el aire entre ambos.
- **Background:** superficie flotante, un nivel sobre el panel, con su cabecera un paso más clara.
- **Shadow Strategy:** ninguna (ver Elevation). El recorte de esquinas lo hace una máscara redondeada instalada por el tema, porque el QSS solo redondea el borde y no recorta el fondo.
- **Border:** 1 px en tono de borde para tarjetas, 1 px suave solo para separadores internos.
- **Internal Padding:** múltiplos de 4 en una escala de 4, 8, 12 y 16. Adentro de cada grupo, apretado; entre grupos, aire verdadero.

### Inputs / Fields

- **Style:** fondo de entrada, borde fino, radio de campo (6px) y padding de 4px 8px. Borde de acento cuando el campo es la selección activa de la tarea.
- **Focus:** borde en el acento, sin halo ni sombra.
- **Error / Disabled:** el campo inválido se tiñe en el dibujo y el mensaje es de 1 renglón con ícono; lo imposible va en gris con su motivo a un hover de distancia.

### Navigation

- **Style:** la cinta flota con margen sobre la ventana, cada grupo es su tarjeta sin línea divisoria y la pestaña activa va en píldora con el subrayado del acento. El título del grupo vive abajo de su tarjeta, centrado, con su ▾.
- **Signature:** los menús de grupo abren como tarjeta flotante en dos columnas divididas por secciones, sin scroll, con los atajos a la derecha de cada fila y el ⋮ de anclar y cambiar teclas al pasar el mouse o llevar el foco a la fila.

### Íconos

- **Forma:** grilla vectorial de 32×32 dibujada con QPainter, margen de 2 unidades y contorno marcado (trazo 1,25) para que la silueta se lea a 20 px; volumen sutil a tres tonos planos por cara.
- **Color por familia:** el color dice la familia y la forma dice el comando (sólido y modificar en azules, superficie en ámbar, malla en verde azulado, forma en violeta, boceto plano con `+` verde). El estado nunca depende solo del color: lleva insignia.
- **Disabled:** versión gris atenuada generada por el motor de íconos; lo imposible se explica en 1 renglón a un hover o foco de distancia.

### Tarjeta de comando (signature)

La pieza que define el sistema: cabecera con insignia del comando y título en 600, máximo 5 campos visibles en orden fijo (tipo, objetos, valor principal, opciones), «Más opciones» plegado con su resumen, la instrucción pendiente en texto plano de 1 línea, y pie fijo con Cancelar a la izquierda y Aceptar a la derecha. Una tarea abre una sola tarjeta, y la previa en vivo se ve antes de aceptar.

## 6. Do's and Don'ts

### Do:

- **Do** usar el acento de marca solo para acción primaria, foco, selección y estado activo.
- **Do** sacar todo color, radio y espaciado de los tokens de `ui/temas.py`, y regenerar la copia dorada del QSS al tocar la plantilla.
- **Do** mantener radios concéntricos: campo 6, tarjeta 8, grupo 10, panel 12, y el recorte por máscara redondeada en los objetos de tarjeta.
- **Do** verificar contraste de texto ≥ 4,5 con la prueba de temas para cada tema nuevo o tocado.
- **Do** mostrar antes/después con capturas reales de la ventana al cerrar cualquier cambio de superficie.

### Don't:

- **Don't** hacer una página de marketing o brochure: nadie viene a que lo convenzan, viene a modelar una pieza.
- **Don't** copiar a Fusion 360 como imitación: se copia su flujo y sus comandos cuando sirven, pero OmniCAD tiene características propias.
- **Don't** pegar paneles al borde sin aire, ni usar sombra decorativa o efecto cristal para despegar una tarjeta: la profundidad es borde y luz.
- **Don't** gritar con varios colores a la vez ni usar el acento como fondo decorativo de una superficie entera.
- **Don't** usar íconos con letra suelta o siglas, textos largos en el dibujo, cadenas de ventanas que repiten campos, ni más de 5 campos visibles sin «Más opciones».
- **Don't** escribir un `#rrggbb` o un `border-radius` suelto fuera de `ui/temas.py`.
