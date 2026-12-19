# Pendiente para la próxima versión de KASAII

## Hecho en 2.7.0
- [x] Barra de progreso en la cabecera mientras corre una tarea; «Arrancar KASAII» informa de sus pasos reales
      (cada servidor MCP y el motor hasta que el modelo está cargado, como mucho 2 min).
- [x] Asistente de primeros pasos (sustituye al cartel de bienvenida): idioma con banderas → modelo ternario (con
      motor y barra de progreso; no se sigue hasta que termine) → servidores sin configuración (recomendados y
      opcionales marcados; los extra, solo en la Tienda) → fin con la Tienda. Tarjetas deslizantes, «Atrás»/«Siguiente».
- [x] Tienda: ventana de instalación por servidor (resumen → progreso → su configuración incrustada si tiene
      `setup_url`), refresco de la tienda al cerrarla, programas del sistema en la misma cola, `needs_setup` en el
      catálogo (Wikipedia, Mapas).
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
- [x] `tools/build-appimage.sh` (local y en `packages.yml`): la primera vez instala en `~/IA/app/runtime` + lanzador
  `~/IA/app/kasaii`; después solo lanza. Sin compilador, motor con binarios oficiales. Guía: `docs/appimage.md`.
- [x] Nombres genéricos (Maple es solo un modelo): paquete `maple_ai` → `kasaii` (`python -m kasaii`),
      `maple_config.json` → `kasaii_config.json`, `maple_launch.py` → `kasaii_launch.py`, `MapleError` → `KasaiiError`,
      variables `MAPLE_*` → `KASAII_*`, cabecera `X-Kasaii-Admin`. Fuera `maple.sh`, `maple.cmd` e
      `install_maple_ai.sh`. Compatibilidad: se leen las variables `MAPLE_*`, se renombran la configuración y el
      marcador, se borra la copia vieja de `IA_DIR/app` y los iconos se rehacen solos si apuntan a otro lanzador.
- [x] AppImage: lanzador `~/IA/app/kasaii-launcher`, programa en `runtime/app`, identificador de compilación
      (`usr/BUILD`): la misma versión con otra compilación se reinstala.
- [x] Descargas con velocidad y tiempo restante (media de 8 s), en la WebUI, el asistente y la terminal.
- [x] Puerto del motor ocupado: si es un `llama-server` lanzado desde `IA_DIR`, se cierra; si es otro programa, el
      error dice cuál y su PID (Linux `/proc`, macOS `lsof`, Windows `netstat`).
- [x] Motor en los paquetes (AppImage, .app, Windows): binarios oficiales por defecto; compilar es opcional. Si la
      compilación automática falla, se instalan los binarios oficiales (plan B).
- [x] Registro de tareas en `IA_DIR/logs/tareas.log` (rota a 4 MiB); los errores del asistente y de la ventana de
      instalación muestran las últimas líneas y la ruta del registro completo.
- [x] WebUI huérfana (se borró `IA_DIR` o su PID con ella abierta): al reiniciar se busca por el puerto; si es de
      KASAII para esa carpeta, se le pide que lo pare todo y se cierra. Antes seguía sirviendo la versión vieja.
- [x] llama.cpp v1.x (desde el 13-11-2026): las versiones estables no traen binarios, solo `nightly-tag.txt` con su
      compilación bNNNN. KASAII la sigue (v1.2.0 → b13368); si no, la bNNNN más reciente con paquetes.
- [x] Binarios oficiales en Linux: si falta una biblioteca conocida (libgomp1, libssl3, libcurl4), se instala con
      contraseña y se reintenta.
- [x] `downloads` en `kasaii.json`: modelos que declara un servidor, descargados por KASAII en la cola de instalación
      (barra, reanudación, tamaño y sha256, solo https, destino dentro de `{models}` o `{target}`). Contrato actualizado.
- [x] Nada viejo en marcha: `kasaii shutdown` cierra también lo que quedó suelto de esta carpeta IA (WebUI, motores,
      servidores MCP; por línea de órdenes y, en Linux, por carpeta de trabajo sin terminal). Se hace en la primera
      ejecución, al reiniciar por versión nueva, en el AppImage antes de instalar/actualizar y en el instalador de
      Windows antes de copiar ficheros.
- [x] `KASAII_PYTHON` y `KASAII_LLAMA_SERVER` en el entorno de los servidores MCP y sus instaladores.

## Modos de trabajo (prompts de sistema por tarea)

Un modo = instrucciones de sistema + las herramientas que usa. Mismo formato que las recetas de debate: un JSON
por modo (`kasaii/modos/*.json` incluidos, `IA_DIR/modos/*.json` del usuario), instalables desde la tienda más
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
- [ ] macOS Intel: la b13368 ya no trae `llama-…-bin-macos-x64`; KASAII cae en la última bNNNN que lo tenga.
      Revisar si llama.cpp dejó de publicarlo y qué hacer (compilar en `packages.yml`, o solo Apple Silicon).
- [x] mcp-rag v0.15.0 en el catálogo (con `downloads`); Windows: `-Target … -Yes -NoModels` (antes `-TargetDir`, que no
      existe en su install.ps1).
- [ ] mcp-rag: añadir `size` y `sha256` a su bloque `downloads`. Si se descarga solo al arrancar (sin KASAII), KASAII no ve ese progreso.
- [x] mcp-rag (v0.15.0): declarar bge-m3 en `downloads` (con su tamaño y sha256 reales) y que su instalador no lo descargue
      cuando lo lanza KASAII (`KASAII=1`); entonces puede quitarse `setup_url` si solo servía para eso.
- [ ] Contrato MCP: documentar `"setup": true` en `kasaii.json` (lo usa el asistente y la ventana de instalación).
- [ ] AppImage: ya probado en Debian 13; falta probarlo en otra distro (Ubuntu 22.04/24.04, Fedora) y la
  actualización con un AppImage más nuevo.
- [ ] Probar el asistente de primeros pasos con descargas reales (Maple y motor) en una instalación limpia.
- [ ] Primera ejecución de `packages.yml` al publicar `v2.7.0`: revisar los tres paquetes en sus sistemas.
- [ ] Probar en macOS y Windows reales la instalación desde el catálogo de todos los servidores (Wikipedia, Calculadora,
      RAG, Mapas, Office, Transcripción de YouTube): hasta ahora solo se han probado en Linux.
- [ ] Decidir la firma: certificado de firma de código para Windows; Apple Developer Program (99 USD/año) para
      firmar y notarizar en macOS.
- [ ] Debate: que el usuario pueda escribir en mitad del debate (tercer participante).
- [ ] Debate: probar `--slot-save-path` para no releer el historial al cambiar de modelo en modo «turnos»
      (comprobar con la arquitectura híbrida de Nemotron).
- [ ] mcp-rag: añadir a `tesseract` y `ocrmypdf` en su `kasaii.json` un `check` y los nombres de paquete
      (`"apt": ["tesseract-ocr"]`, `"apt": ["ocrmypdf"]`) y enlaces de descarga, para que KASAII pueda instalarlos.
- [ ] Más modelos en el catálogo si hacen falta (p. ej. Bonsai 2.5 27B Q2_0 como revisor para equipos con GPU o
      Apple Silicon; Qwen3-Coder 30B-A3B para una receta de revisión de código).

## Decisiones
- mcp-sandbox (contenedor Linux con internet para la IA) **no entra en la tienda**: al usuario de casa u oficina
  no le sirve y no sabría qué hacer con él, y quien programa no lo necesita. Tampoco se menciona en la interfaz.
