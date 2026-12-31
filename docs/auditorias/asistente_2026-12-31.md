# Auditoría del Asistente de IA (31/12/2026)

La pidió Gerardo: «pasale la auditoría del asistente de IA, y quiero que me mejore la UI por algo más adecuado; me gustaría poder cambiar el modelo dentro de la herramienta y no ir a configuración, además de los esfuerzos; que revise bien la configuración de los diferentes harness y que pueda funcionar bien en cualquier PC de cualquier usuario; agregá la herramienta como ventana flotante y que se pueda mover». Solo auditoría y muestra: no se cambió código. Base: `6ed106488` (`item/V052`).

**Resultado:** el Asistente anda bien cuando la PC ya tiene un programa de IA instalado y con la sesión iniciada. En una PC nueva no hay forma de empezar sin saber qué es una variable de entorno. Modelo y esfuerzo solo se cambian en Preferencias. La ventana ya se puede soltar y mover, pero casi nadie lo descubre y no recuerda dónde quedó. Salieron 12 fallas y 6 mejoras. Muestra para aprobar: `~/coordinador/asistente/muestra.html` y `muestra.png` (fuera de git).

## Cómo se probó

- **Linux** (ventana real con xvfb, 1600 × 950, 1024 × 700 y panel de 190 px): clics en Enviar y Cancelar, texto tecleado, medidas de cada control. La «PC limpia» se simuló con una carpeta de usuario vacía y un PATH sin programas. Script: `evidencias/aud_asistente_2026-12-31/a1.py`.
- **Windows 11** (VM del servidor, limpia: sin Claude Code, Codex, OpenCode, node ni git): lo mismo, más carpeta temporal con espacios, «ñ» y «&». Script: `w1.py`. La VM quedó apagada y sin los archivos de prueba.
- **Programas simulados**: guiones que imitan a un programa sin sesión, viejo, mudo o colgado. No se usó ninguna cuenta ni clave.
- **Documentación oficial** de cada programa, leída el 31/12 (enlaces abajo).
- **Pieza que ya existía** (`scripts/prueba_ui/asistente.py`): 59 pasos bien, 4 mal y se corta (B-2545).
- Salidas y capturas, fuera de git: `evidencias/aud_asistente_2026-12-31/`.

### Lo que no se probó ⚠
- Un pedido de verdad a ninguna IA (pide cuenta o clave): Claude Code, Codex, OpenCode y las cuatro API quedan **sin comprobar** de punta a punta.
- Codex y OpenCode instalados: no están en el servidor ni en la VM y no se instaló nada. Lo de sus opciones sale de la documentación.
- La app instalada (instalador de Windows y AppImage): se probó desde el código.
- Letra al 150 %, tema claro y macOS.
- Lo que ya cubre la pieza existente (adjuntar, tarjeta Aplicar, antes y después, deshacer el pedido) no se repitió a mano.

## Qué hay hoy en el panel

| Control | Qué hace | ¿Anda? |
|---|---|---|
| Texto «OpenCode · modelo…» | Dice con qué IA habla. No se puede tocar | Se corta sin «…»: pide 288 px y tiene 194 (B-2538) |
| «+» | Chat nuevo | Sí. Es una letra, sin dibujo (P-679) |
| «Chat» ▾ | Biblioteca de prompts, instrucciones del proyecto, historial | Sí |
| «✦» | Nada: solo muestra un aviso al pasar el mouse | No hace nada al clic (B-2539) |
| Campo y clip | Escribir, Enter manda, adjuntar hasta 10 archivos | Sí (pieza existente) |
| Permisos ▾ | Preguntar en cada paso / una vez / no preguntar | Sí. «No preguntar» muestra su aviso entero en 320 y en 190 px |
| Modo ▾ | Explicar, Mostrar, Guiar, Hacer | Sí. La lista sale cortada (ya anotado: B-2404) |
| Enviar / Cancelar | Manda; mientras trabaja pasa a Cancelar | Sí. Cancelar tardó 0,6 s en Linux y 0,5–0,7 s en Windows y no dejó procesos sueltos |
| Soltar la ventana | Botón de 12 px en la barra del título, o arrastrarla | Sí, pero no se recuerda al reabrir (B-2543) y en Windows la barra sale blanca (B-2542) |

Con el panel acoplado, la ventana pierde 320 px de ancho en todo su alto y la cinta se achica (por ejemplo «INSPECCIONAR» pasa a «MEDIR»).

## Los programas de IA, uno por uno

| Programa | Cómo se busca | Qué pasa en una PC limpia | Riesgos vistos |
|---|---|---|---|
| Claude Code | PATH, 21 carpetas típicas de Windows y 17 de Linux, y el PATH guardado en el registro | «Claude Code no está instalado o no se encuentra en el PATH…» | Si es anterior a la 2.1.259 falla con un error en inglés (B-2540). Las opciones que usa OmniCAD existen en la 2.1.358 (`claude --help`) |
| Codex | Igual, más la carpeta de la extensión de VS Code y la app de la Store | El mismo mensaje | Las opciones figuran en la documentación; sin comprobar con el programa |
| OpenCode | Igual | El mismo mensaje | La documentación de la versión 2 no nombra varias opciones que OmniCAD usa (B-2546) |
| Claude por API | Variable `ANTHROPIC_API_KEY` | «definí la variable ANTHROPIC_API_KEY» y nada más (B-2535) | Es el que queda elegido si no hay ningún programa |
| OpenAI, OpenRouter | Su variable | El mismo tipo de mensaje | El modelo de fábrica `gpt-6.1-sol` no figura en la lista de OpenAI (B-2544) |
| Local (Ollama, LM Studio) | Dirección `127.0.0.1:11434` | «[WinError 10061] No connection could be made…» en inglés (B-2541) | Si el servidor no tiene modelos, la lista queda vacía sin decir por qué |

Lo que anda bien y se comprobó:
- La búsqueda tarda 2,2 s en Windows la primera vez y corre fuera del hilo de la ventana.
- Carpeta temporal con espacios, «ñ» y «&» en Windows: el programa recibe sus opciones enteras y el pedido llega por la entrada estándar sin cambios.
- Sin sesión iniciada: avisa «¿Claude Code está logueado? Abrí una terminal, corré «claude»…».
- Ninguna clave aparece en mensajes, argumentos ni archivos temporales (leído en `agente_local.py` y visto en los argumentos que recibió el programa simulado).

## Fallas

| ID | Qué | Prueba |
|---|---|---|
| B-2535 | PC sin ninguna IA: queda elegido «Claude por API» y lo único que dice es «definí la variable ANTHROPIC_API_KEY». No hay dónde poner la clave ni ayuda para instalar algo | `a1.py` T1 y T2; `w1.py` W2 (igual en Windows) |
| B-2536 | Si el programa termina sin contestar nada, el chat queda mudo: ni respuesta ni aviso | `a1.py` T3 «mudo»: después de «hola» no aparece nada; `w1.py` W3 «eco» |
| B-2537 | El tope de gasto por pedido no corta cuando no se conoce el precio: `claude-opus-5-6`, `claude-sonnet-5-6` y `claude-fable-5-2` dan costo «None», igual que OpenAI, local y los tres programas | `costo_usd("claude-opus-5-6", …)` → `None`; `ui/asistente.py` (`sobre_tope` solo mira el costo informado) |
| B-2538 | El nombre de la IA se corta sin «…» | `a1.py` T4: texto 288 px en 194 px (70 px con el panel angosto); captura de Gerardo |
| B-2539 | El botón «✦» no hace nada al clic | `a1.py` T6: 0 conexiones al clic y sin menú |
| B-2540 | Con un Claude Code viejo el error sale crudo: «unknown option '--permission-prompts'», sin decir que hay que actualizar | `a1.py` T3 «version_vieja»; la opción existe desde la 2.1.259 según [la documentación](https://code.claude.com/docs/en/headless) |
| B-2541 | Errores en inglés y técnicos: «[WinError 10061] No connection could be made…», «HTTP 404. Detalle: model 'qwen3' not found», «Not logged in · Please run /login». Un modelo que no existe no muestra la pista «elegí otro modelo» | `a1.py` T2 y T3; `w1.py` W2; `MODELO_NO_VA` no cubre «not found» |
| B-2542 | Windows: la ventana suelta tiene la barra del título blanca con letra gris sobre el tema oscuro, y sus dos botones casi no se ven | `evidencias/aud_asistente_2026-12-31/win/w_flotante.png` |
| B-2543 | Al reabrir OmniCAD el Asistente vuelve pegado a la derecha: no se guarda si estaba suelto, dónde ni su tamaño | `ui/ventana.py` no guarda el estado de los paneles (`a1.py` T5) |
| B-2544 | Nombres de modelos fijos que ya quedaron viejos: la lista de Claude Code no trae `claude-opus-5-6` ni `claude-sonnet-5-6`; el de fábrica por API es `claude-opus-5-5`; `gpt-6.1-sol` no figura en [los modelos de OpenAI](https://developers.openai.com/api/docs/models) | `asistente/modelos.py` (`CLAUDE_CODE`), `asistente/config.py` (`PROVEEDORES`); [modelos de Anthropic](https://platform.claude.com/docs/en/models/overview). ⚠ Sin comprobar con cuenta |
| B-2545 | La pieza `scripts/prueba_ui/asistente.py` falla en el servidor: al elegir Codex u OpenCode en Preferencias quedan los modelos de Claude y se corta; además falla «cabecera con proveedor y modelo» y «ventana 800 × 520: el panel agranda la ventana a 835 px» (4 pasos mal) | `evidencias/aud_asistente_2026-12-31/pieza.log`. ⚠ Sin analizar si es de la prueba o del programa |
| B-2546 | OpenCode 2: su documentación no nombra `--title`, `--variant`, `-m`, `-s`, `-f`, `models --verbose` ni `OPENCODE_CONFIG_CONTENT`, y cambió nombres de la configuración (`agent` → `agents`, `prompt` → `system`) | [Comandos](https://opencode.ai/docs/cli/commands/), [migración](https://opencode.ai/docs/migrate-v1/). ⚠ Sin comprobar con OpenCode instalado: puede que sigan andando |

Ya estaban anotadas y siguen: B-2403 (aviso de OpenCode en inglés), B-2404 (lista de modos cortada), B-1086 (modo Explicar).

## Mejoras

| ID | Qué |
|---|---|
| P-675 | El Asistente como ventana que se mueve desde su barra, con «Pegar» y «Soltar», y que recuerda lugar y tamaño. Según la muestra |
| P-676 | Elegir la IA, el modelo y «cuánto piensa» (Rápido · Normal · A fondo) dentro del Asistente. Para agentes ya existe `set_assistant_config` |
| P-677 | Primera vez: tarjeta «Falta elegir una IA» con el estado de cada programa, «Cómo se instala», «Buscar de nuevo» y «Pegar la clave» |
| P-678 | Antes de mandar, comprobar sesión y versión: `claude auth status`, `codex login status`, `opencode auth list` |
| P-679 | Botones de la cabecera con dibujo y nombre (hoy «+», «Chat», «✦», «✕» de 26 × 21 px); una sola fila abajo; el renglón de «tokens» solo cuando hay datos |
| P-680 | Leer la lista de modelos del servicio cuando se pueda y tener al día la tabla de precios, en vez de nombres fijos |

⚠ **P-677 pide una decisión de Gerardo:** hoy la regla es que OmniCAD nunca guarda la clave. «Pegar la clave» solo sirve si se guarda en el llavero de Windows o de Linux. La alternativa sin guardar nada es explicar con dibujos cómo poner la variable, que para una persona común es difícil.

## Propuesta visual

`muestra.html` (se prueba con el mouse) y `muestra.png`:
- Ventana de 410 × 640 px que se arrastra desde su barra. «Pegar» la acopla a la derecha y «Soltar» la devuelve a donde estaba.
- Arriba: «Con qué IA», «Modelo» y «Cuánto piensa». Lo que la IA elegida no tiene queda gris con su motivo.
- Botones con dibujo y nombre: Nuevo, Historial, Pegar, Cerrar.
- Abajo, una fila: adjuntar, modo, permisos y Enviar. El aviso de «No preguntar», en un renglón.
- PC nueva: la tarjeta «Falta elegir una IA» en lugar del error.
- ⚠ «Rápido · Normal · A fondo» esconde los niveles extra (`xhigh`, `max`): quedan en Preferencias. Los nombres se apartan de los de cada programa a propósito (regla 6: gana lo simple).
- ⚠ La ventana suelta tapa parte del dibujo: por eso se puede mover y pegar. Hay que mirarla en captura de Windows antes de aceptar (regla 20).

## Enlaces oficiales usados

- Claude Code: [instalación](https://code.claude.com/docs/en/setup), [opciones](https://code.claude.com/docs/en/cli-reference), [sin ventana](https://code.claude.com/docs/en/headless), [problemas de instalación](https://code.claude.com/docs/en/troubleshoot-install). El instalador propio deja el programa en `~/.local/bin` (Linux) y `%USERPROFILE%\.local\bin` (Windows) y no toca el PATH: OmniCAD ya busca en las dos.
- Codex: [programa](https://learn.chatgpt.com/docs/codex/cli.md), [configuración](https://learn.chatgpt.com/docs/config-file/config-reference), [Windows](https://learn.chatgpt.com/docs/windows/windows-sandbox.md). Windows sin WSL está soportado.
- OpenCode: [documentación](https://opencode.ai/docs/), [comandos](https://opencode.ai/docs/cli/commands/), [migración a la 2](https://opencode.ai/docs/migrate-v1/). El paquete de npm ahora es `@opencode/cli`.
- Modelos: [Anthropic](https://platform.claude.com/docs/en/models/overview), [OpenAI](https://developers.openai.com/api/docs/models), [Ollama](https://docs.ollama.com/api/openai-compatibility), [LM Studio](https://lmstudio.ai/docs/developer/openai-compat).
