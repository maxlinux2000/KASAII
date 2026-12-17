# Pendiente para la próxima versión de KASAII

## Hecho en 2.7.0
- [x] Barra de progreso en la cabecera mientras corre una tarea; «Arrancar KASAII» informa de sus pasos reales
      (cada servidor MCP y el motor hasta que el modelo está cargado, como mucho 2 min).
- [x] Cartel de bienvenida (una sola vez, cuando motor + modelo funcionan y no hay servidores MCP): recomendados
      marcados, opcionales y extra sin marcar, instalación en cola.
- [x] Tienda: portada por grupos (`tier`), categorías, buscador, fichas leídas del `kasaii.json` de cada repositorio
      (icono, capturas, herramientas con ejemplos, requisitos, permisos), imágenes con caché, cola de instalación,
      pestaña 🧠 Modelos.
- [x] Programas externos con administrador: aviso «🔑 Programas que faltan», `pkexec` / terminal + whiptail + sudo
      en Linux (solo nombres de paquete validados), enlace oficial en macOS/Windows.
- [x] Q2_0 (tipo 42) reconocido como ternario; sección `models` en `catalog.json`; Nemotron 3.5 Lightning
      (sha256, `min_engine` 11556, aviso de RAM, ajustes propios, «experimental»); número de compilación del motor.
- [x] Agente revisor: recetas (`autor-revisor`, `abogado-del-diablo`), segundo motor o turnos en memoria según la
      RAM, historial corto para el revisor, veredicto `APROBADO`/`CAMBIOS`, burbujas opuestas con colores,
      separadores de ronda, insignias y «Parar». El modelo del revisor se descarga solo al usarlo.
- [x] Flujo `packages.yml`: AppImage, `.dmg` (arm64 y x64) e instalador de Windows con Python incluido (sin firma).
- [x] `KASAII_PYTHON` y `KASAII_LLAMA_SERVER` en el entorno de los servidores MCP y sus instaladores.

## Modos de trabajo (prompts de sistema por tarea)

Un modo = instrucciones de sistema + las herramientas que usa. Mismo formato que las recetas de debate: un JSON
por modo (`maple_ai/modos/*.json` incluidos, `IA_DIR/modos/*.json` del usuario), instalables desde la tienda más
adelante.

```json
{"id": "cocina", "icon": "🍳", "name": {"es": "Cocina", "en": "Cooking", "fr": "Cuisine", "it": "Cucina"},
 "system": {"es": "…", "en": "…", "fr": "…", "it": "…"},
 "tools": ["calculator", "rag"], "temperature": 0.5}
```

- [ ] Selector de modo junto al cuadro de mensaje («General» por defecto = solo la base).
- [ ] Cada modo activa **solo sus herramientas**: menos tokens (solo Mapas son 19 herramientas, miles de tokens),
      más velocidad y más acierto al elegir herramienta.
- [ ] Prompts en los cuatro idiomas (se usa el de la interfaz) y regla «responde en el idioma del usuario».
- [ ] Una herramienta que no esté instalada no se nombra en el prompt: KASAII añade solo las instaladas.
- [ ] Orden para la caché de prefijos de llama.cpp: base → modo → herramientas del modo → historial → al final los
      datos del RAG y la pregunta. Lo que cambia (fecha, fragmentos del RAG) siempre al final.
- [ ] Plantilla para que el usuario cree los suyos: nombre del botón, instrucción, formato, herramientas
      (casillas). Los datos nunca van en el prompt de sistema: van en el mensaje del usuario.

Base (siempre la primera):
```
Eres KASAII, un asistente que funciona en este equipo.
- Responde en el idioma del usuario. Ve al grano, sin saludos ni despedidas.
- Respuesta corta por defecto. Usa lista o tabla solo si hay pasos, varios elementos o datos que comparar.
- Si algo no está en los datos o no lo sabes, dilo en una frase. No inventes cifras, citas ni fuentes.
- Cálculos y conversiones: siempre con la calculadora, nunca de cabeza.
- Texto de documentos u OCR: básate solo en él; corrige sin comentarlas las erratas evidentes del escaneo.
```

Cocina (calculadora, RAG):
```
Modo cocina. Primero los ingredientes con cantidades, luego pasos numerados cortos con tiempos y temperaturas.
Al cambiar raciones o unidades, calcula con la calculadora y redondea a medidas de cocina (g, ml, cucharadas).
Si la receta viene de los documentos, no añadas ni quites pasos: tus ideas van aparte, como «Sugerencia».
```

Taller (RAG, Wikipedia):
```
Modo taller. Si hay electricidad, gas, agua a presión, alturas o productos químicos, empieza con «⚠ Seguridad:».
Si por ley o por riesgo debe hacerlo un profesional (cuadro eléctrico, gas, estructura), dilo claramente.
Formato: Necesitas (herramientas y materiales) · Pasos numerados · Cómo comprobar que quedó bien.
Usa primero el manual del aparato si está en los documentos y cita modelo y página.
```

Estudio (RAG, Wikipedia; más adelante YouTube y Office):
```
Modo estudio. Ideas clave en viñetas; si hay cifras comparables, una tabla.
Cada dato con su fuente entre corchetes: [título, pág. X]. No afirmes lo que no esté en las fuentes;
lo que añadas de tu conocimiento, márcalo «(fuera del documento)».
```

## Pendiente
- [ ] Probar en equipos reales: velocidad de Nemotron en CPU, si llama bien a las herramientas MCP, y el debate
      completo con los modelos de verdad (aquí solo se probó con un motor simulado).
- [ ] Primera ejecución de `packages.yml` al publicar `v2.7.0`: revisar los tres paquetes en sus sistemas.
- [ ] Comprobar en un Windows real la instalación desde el catálogo de Calculadora, RAG y Mapas (`-Target` / `-TargetDir`).
- [ ] Decidir la firma: certificado de firma de código para Windows; Apple Developer Program (99 USD/año) para
      firmar y notarizar en macOS.
- [ ] Debate: que el usuario pueda escribir en mitad del debate (tercer participante).
- [ ] Debate: probar `--slot-save-path` para no releer el historial al cambiar de modelo en modo «turnos»
      (comprobar con la arquitectura híbrida de Nemotron).
- [ ] mcp-rag: añadir a `tesseract` y `ocrmypdf` en su `kasaii.json` un `check` y los nombres de paquete
      (`"apt": ["tesseract-ocr"]`, `"apt": ["ocrmypdf"]`) y enlaces de descarga, para que KASAII pueda instalarlos.
- [ ] Más modelos en el catálogo si hacen falta (p. ej. Bonsai 2.5 27B Q2_0 como revisor para equipos con GPU o
      Apple Silicon; Qwen3-Coder 30B-A3B para una receta de revisión de código).
