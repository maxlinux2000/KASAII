# Catálogo de servidores MCP

`catalog.json` (raíz del repositorio de KASAII, rama `main`) lista los servidores que KASAII ofrece instalar.
Para añadir uno basta con una entrada nueva y un commit: los KASAII instalados la ven en su próxima comprobación.

```json
{
  "schema": 1,
  "updated": "2026-12-13",
  "servers": [
    {
      "id": "office",
      "name": "Office",
      "icon": "📄",
      "description": "Crea y edita documentos, hojas y presentaciones.",
      "repo": "https://github.com/usuario/mcp-office",
      "ref": "v1.4.0",
      "folder": "office",
      "min_kasaii": "2.5.0",
      "size": "40 MB",
      "system_deps": "LibreOffice",
      "install": {
        "posix":   ["bash", "install.sh", "--home", "{target}", "--no-service", "-y"],
        "windows": ["powershell", "-ExecutionPolicy", "Bypass", "-File", "install.ps1", "-Target", "{target}", "-NoService"]
      }
    }
  ]
}
```

| Clave | Obligatoria | Qué es |
|---|---|---|
| `id` | sí | identificador único (no cambiarlo nunca: es lo que recuerda «instalado» y «visto») |
| `name`, `icon`, `description` | | lo que se ve en la tarjeta |
| `repo` | sí | repositorio en GitHub; el código se descarga como zip de `ref` |
| `ref` | sí | etiqueta (o commit) fijada. Cambiarla es publicar una actualización del servidor |
| `folder` | | carpeta en `IA_DIR/MCP/` (por defecto, `id`) |
| `install` | sí | orden del instalador, como lista o por sistema: `linux`, `macos`, `windows`, `posix`, `default` |
| `uninstall` | | orden de desinstalación; si no hay, la carpeta se mueve a `MCP/.papelera/` |
| `zip` | | otra dirección del código si no está en GitHub |
| `min_kasaii` | | versión mínima de KASAII; si no se cumple, el botón sale desactivado |
| `size`, `system_deps`, `homepage` | | información para el usuario |
| `tier` | | grupo en la tienda y en el asistente de primeros pasos: `recommended` (marcado por defecto), `optional`, `extra`. Sin `tier`, un servidor que necesita programas del sistema no incluidos va a `extra` |
| `category` | | categoría si el `kasaii.json` del servidor no la da (`utilities`, `knowledge`…) |
| `needs_setup` | | `true` si pide una configuración inicial (elegir mapa, Wikipedia…). No sale en el asistente de primeros pasos y, al instalarlo desde la tienda, su configuración se abre en la misma ventana. También vale `"setup": true` en su `kasaii.json` |

Marcadores en `install`/`uninstall`: `{python}` (el Python de KASAII), `{target}` (carpeta de destino),
`{ia_dir}`, `{src}` (código descargado), `{folder}`. La orden se ejecuta dentro del código descargado, con
`IA_DIR`, `KASAII=1`, `KASAII_TARGET`, `KASAII_VERSION`, `KASAII_LANG` y, si el motor está instalado,
`KASAII_LLAMA_SERVER` (ruta del `llama-server` de KASAII) en el entorno. Al arrancar, cada servidor recibe
`IA_DIR`, `KASAII_LANG` y `KASAII_LLAMA_SERVER`.

## Requisitos para el instalador de un servidor

1. **No interactivo**: sin preguntas (KASAII no tiene terminal). Acepta la carpeta de destino y `-y`.
2. **Sin servicios**: nada de systemd/LaunchAgents/tareas programadas; KASAII arranca el servidor.
3. **Reinstalable encima**: ejecutarlo sobre una instalación existente actualiza el código y **conserva datos y
   configuración** (así funciona «Actualizar»).
4. Deja en la carpeta un **lanzador** (`kasaii-launch.json` o `start-*.sh` / `start-*.bat`) y, al arrancar, el
   servidor escribe su `mcp.json` (con `icon`, `web_url` y, si hace falta, `setup_url`).
5. Si necesita una configuración inicial (p. ej. descargar una Wikipedia), anuncia `setup_url` en `mcp.json`
   mientras falte y lo quita al terminar.
6. Versiones con **etiquetas** (`v1.4.0`) para poder fijarlas en `ref`.

Probar una entrada sin publicarla: sirve la carpeta con `python3 -m http.server 8000` y ejecuta
`KASAII_CATALOG_URL=http://127.0.0.1:8000/catalog.json kasaii catalog refresh`.

## La tienda (🧩 Tienda)

La tienda pinta cada servidor con su **ficha** `kasaii.json` (formato en el contrato de servidores MCP): nombre,
resumen, descripción larga, icono, capturas, categoría, herramientas con ejemplos, requisitos, programas externos
y permisos. KASAII la descarga de `raw.githubusercontent.com/<usuario>/<repo>/<ref>/kasaii.json` (la versión fijada
en el catálogo) y la guarda en `IA_DIR/run/store/`; las imágenes pasan por KASAII
(`/api/admin/store/asset`) y también se guardan, así la tienda funciona sin conexión con lo que ya se vio.
Al instalar, KASAII deja una copia de la ficha en `IA_DIR/MCP/<carpeta>/.kasaii-manifest.json`.

- **Cola de instalación**: se pueden marcar varios servidores; se instalan uno detrás de otro y un fallo no para los
  siguientes.
- **Ventana de instalación**: al pulsar «⬇ Instalar» en un servidor se abre una ventana con lo que va a pasar
  (programas del sistema que instalará, si luego pide configuración). Tras instalarlo, si el servidor anuncia
  `setup_url` en su `mcp.json`, su configuración se abre dentro de esa misma ventana. Al cerrarla, la tienda se
  refresca. Los programas del sistema que le faltan entran en la misma cola (ver abajo).
- **Descargas declaradas**: si la ficha `kasaii.json` trae `downloads` (modelos…), KASAII los descarga tras el
  instalador y antes de arrancar el servidor, con barra de progreso y comprobación (ver «Descargas grandes» en
  `docs/contrato-mcp.md`). La ventana de instalación y el asistente dicen qué se descargará y cuánto ocupa.
- **Asistente de primeros pasos**: en una instalación nueva, cuatro tarjetas con «Atrás» y «Siguiente»:
  1. idioma (banderas);
  2. modelo ternario (Maple y los ternarios del catálogo; se instala el motor si falta y no se sigue hasta que
     termine la descarga);
  3. servidores `recommended` y `optional` sin `needs_setup` (se mira también en el catálogo incluido), todos
     marcados; los `extra` se quedan en la Tienda;
  4. fin, con el recordatorio de la Tienda.

  Sale hasta que se termina (`IA_DIR/run/welcome.json`). La tarjeta en curso se recuerda en el navegador, también
  tras cambiar de idioma.

### Programas externos que necesitan administrador

Para cada servidor instalado KASAII lee `requirements.programs` de su ficha. Un programa con `"bundled": false` se
comprueba con su `check` (o, si su nombre es una palabra simple, buscándolo en el `PATH`). Si falta, el panel
«🧠 Modelos y motor» muestra un aviso **🔑 Programas que faltan**:

- **Linux** con `apt`/`dnf`/`pacman` y nombres de paquete en la ficha (`"apt": ["tesseract-ocr"]`): se instala
  en la misma cola que el servidor, justo después de él (si se cancela la contraseña, la cola sigue y queda el aviso
  con su botón «🔑 Instalar»). KASAII construye la orden él mismo (solo nombres de paquete válidos, nunca texto del servidor) y la
  lanza con `pkexec` (ventana del sistema que pide la contraseña). Sin agente gráfico, abre una terminal con
  `whiptail` + `sudo`.
- **macOS / Windows** con `"download": {"macos": "https://…", "windows": "https://…"}`: botón con el enlace oficial.
- Sin esos datos: se indica el nombre del programa para instalarlo a mano.

Nada se instala con permisos de administrador durante la instalación de un servidor: solo al pulsar el botón.

## Modelos en el catálogo (`models`)

La sección `models` añade modelos que KASAII ofrece sin publicar un paquete nuevo. **No se descargan solos**: salen
en la lista de modelos y en la tienda (🧠 Modelos) y se descargan cuando el usuario lo pide o cuando una receta del
agente revisor los necesita por primera vez.

```json
"models": [{
  "id": "nemotron-3.5-lightning", "icon": "🦅", "family": "nemotron", "experimental": true, "roles": ["reviewer"],
  "name": {"es": "…"}, "summary": {"es": "…"}, "alias": "nemotron-3.5-lightning",
  "url": "https://huggingface.co/…/resolve/main/fichero.gguf", "file": "fichero.gguf",
  "size_bytes": 9472656320, "size": "9.5 GB", "sha256": "…",
  "ram_gb": 12, "min_engine": 11556, "quant": "Q2_0 + Q8_0", "tools": "unknown",
  "license": "OpenMDW-1.1", "attribution": "NVIDIA · Nota AI · boro64", "homepage": "https://…",
  "settings": {"context_size": 32768, "temperature": 0.6, "top_p": 0.95,
               "chat_template_kwargs": {"reasoning_effort": "medium"}, "reasoning_efforts": ["low", "medium"],
               "extra_args": ["-fa", "on", "--cache-type-k", "q8_0", "--cache-type-v", "q8_0"]}
}]
```

| Clave | Qué es |
|---|---|
| `url`, `file`, `size_bytes`, `sha256` | descarga (solo `https`). Se comprueba el tamaño exacto y la suma sha256 al terminar |
| `ram_gb` | memoria necesaria; si el equipo tiene menos, KASAII avisa antes de descargar |
| `min_engine` | compilación mínima de llama.cpp (`bNNNN`). Si el motor es más antiguo, «Preparar» lo actualiza antes (Q2_0 necesita b11556: las versiones anteriores dan respuestas sin sentido) |
| `settings` | ajustes propios del modelo al arrancar el motor (contexto, muestreo, `chat_template_kwargs`). El usuario puede cambiar el razonamiento en la lista de modelos (`model_settings` en `kasaii_config.json`) |
| `extra_args` | opciones de `llama-server`, **solo** de una lista permitida (`-fa`, `--cache-type-k/v`, `-ub`, `-b`, `--swa-full`, `--no-context-shift`) con valores validados: el catálogo viene de internet |
| `experimental`, `roles`, `license`, `attribution` | información para el usuario |

Un catálogo remoto sin sección `models` (anterior a KASAII 2.7) no oculta los modelos que trae KASAII incluidos.
