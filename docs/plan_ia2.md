# Plan: IA-2, proveedores por API completos (streaming, razonamiento de Claude y Ollama)

Pedido de Gerardo (5/12): el Asistente IA sin nada en Parcial. Para OpenCode, con un modelo gratis. Fila: IA-2 en
`docs/seguimiento/despues.md`. Este archivo es la especificación: no lleva estados.

## 0. Antes de empezar (obligatorio)

1. Invocá con la herramienta Skill las skills de [docs/brief.md](brief.md), punto 1: al empezar `plan-then-do`,
   `tool-calling-guard`, `fable-method` y `ponytail`; antes de cerrar, `ponytail-review`.
2. Leé `AGENTS.md` y estos archivos enteros (son cortos): `clon/omnicad/asistente/proveedores/base.py`,
   `anthropic.py`, `openai_compat.py` y `clon/omnicad/asistente/bucle.py`. En `clon/omnicad/ui/asistente.py` leé
   solo `_al_evento` (busca `elif tipo == "texto"`) y `_agregar_texto`.
3. La forma de la API de Anthropic (eventos SSE, parámetro de razonamiento, cómo se devuelven los bloques de
   razonamiento) **no se escribe de memoria**: buscala en la documentación oficial actual (context7 o la web) y
   citá la URL en el docstring.
4. No instales paquetes: alcanza con `urllib` de la librería estándar.
5. **Sin gastar plata:** los tests usan respuestas grabadas. La prueba real con la API paga de Anthropic u OpenAI
   necesita el OK de Gerardo y no la hacés vos.

## 1. Qué tiene que ver el usuario

- **Streaming:** con un proveedor por API (Anthropic, OpenAI, OpenRouter u Ollama), el texto del Asistente aparece
  mientras se escribe, en la misma burbuja, en vez de llegar todo junto al final.
- **Razonamiento de Claude:** con Anthropic, el razonamiento del modelo se puede ver plegado (una línea «Pensó…» que
  se abre con un clic, como la línea de herramienta). Por defecto está plegado.
- Nada cambia con los CLI (Claude Code, Codex, OpenCode).

## 2. Código, un paso por vez

1. `base.py`: `pedir_sse(url, cuerpo, encabezados, timeout, clave=None)`, un generador de eventos `(evento, datos)`
   que lee la respuesta línea por línea. Mismos errores claros que `pedir_json` (reusá su manejo de errores).
2. `Proveedor.responder(sistema, mensajes, herramientas, al_trozo=None)`. Sin `al_trozo` todo sigue igual. Con
   `al_trozo`, pide `"stream": true` y llama `al_trozo(texto)` con cada trozo.
   - **Anthropic:** `content_block_delta` con `text_delta` (texto), `input_json_delta` (argumentos de herramienta,
     se juntan y se parsean al cerrar el bloque) y el delta de razonamiento. El uso sale de `message_start` y
     `message_delta`.
   - **OpenAI compatible:** `choices[0].delta.content` y `delta.tool_calls` (se juntan por `index`); el uso, con
     `"stream_options": {"include_usage": true}`. La línea `data: [DONE]` cierra.
   - La `Respuesta` final es la misma que hoy, con el campo `cache` del uso.
3. `bucle.py`: pasa `al_trozo=lambda t: emitir("texto_parcial", t)`. Si hubo trozos, no vuelve a emitir el texto
   completo. Si el proveedor no acepta `al_trozo`, sigue como hoy.
4. `ui/asistente.py`: `texto_parcial` suma el trozo a la última burbuja del Asistente (o abre una). El repintado se
   junta cada 50 ms como mucho: la ventana no se traba (F11, `UMBRALES["bloqueo_ui_ms"]`).
5. **Razonamiento:** se activa con el parámetro de la documentación actual, solo en los modelos que lo admiten.
   Los bloques de razonamiento vuelven tal cual en el historial del pedido. Eso lo exige la API cuando hay
   herramientas: buscá en la documentación cómo se devuelven sin cambiarlos. En la UI van plegados.
6. **Ollama:** el proveedor `local` (OpenAI compatible en `http://localhost:11434/v1`) usa el mismo streaming. Si
   Ollama está instalado, probalo de verdad con un modelo chico. Si no está, decilo en el informe: no lo instales.
7. MCP y CLI (regla 10): nada nuevo; `assistant_ask` usa el streaming solo si le sirve. Doc regenerada si cambió algo.

## 3. Tests (`clon/tests/test_asistente_proveedores.py` y `test_asistente_ui.py`)

- Streams SSE **grabados** (texto en el test) de Anthropic y OpenAI:
  - texto en 3 trozos;
  - una herramienta con los argumentos partidos en 2 deltas;
  - el uso con caché;
  - un error a mitad del stream, que da `ErrorProveedor` con mensaje en español.
- El razonamiento llega plegado a la UI y vuelve igual en el historial del pedido siguiente.
- UI: 3 `texto_parcial` quedan en **una** burbuja con el texto completo.
- `[DONE]` y las líneas vacías o de comentario (`:`) no rompen nada.

## 4. Verificar y cerrar

1. Desde `clon/`: `ruff check .` y `../scripts/tests_afectados.py --correr` en verde. Pegá la salida real.
2. Lista de control de `docs/protocolo_ux.md` con evidencia (la burbuja que crece y la línea «Pensó…»).
3. Entrada de 300 caracteres como mucho en `PROJECT_LOG.md › Registro` y una línea en `CHANGELOG.md` › «No publicada»
   (AGENTS.md › «Novedades»).
4. La fila IA-2 se borra solo si quedó todo, Ollama incluido. Si falta la prueba real de Ollama o de la API paga,
   queda Parcial y dice qué falta.
5. Sin commit y sin push: entregá `git diff > evidencias/IA-2.patch` y un informe de 10 líneas con los hallazgos de
   `ponytail-review`.
6. Tope: 6 iteraciones. Si algo no sale, anotalo en el informe y seguí con el resto.
