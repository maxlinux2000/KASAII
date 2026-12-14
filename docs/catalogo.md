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
        "windows": ["powershell", "-ExecutionPolicy", "Bypass", "-File", "install.ps1", "-Home", "{target}", "-NoService"]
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
