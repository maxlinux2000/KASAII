# Localización de KASAII

KASAII funciona en **español, inglés, francés, italiano y alemán**. Este documento explica cómo se elige el idioma,
cómo se traduce el programa y qué tiene que hacer un servidor MCP para hablar el mismo idioma que KASAII.

## Qué idioma se usa

| Ajuste (`kasaii_config.json` → `kasaii.language`) | Resultado |
|---|---|
| `"auto"` (por defecto) | El idioma del sistema, si es español, inglés, francés, italiano o alemán. **Cualquier otro (sueco, portugués, japonés…) → inglés.** |
| `"es"`, `"en"`, `"fr"`, `"it"`, `"de"` | Ese idioma, sea cual sea el del sistema. |

El ajuste se cambia en la WebUI, en **⚙️ Configuración → Idioma**. La opción «Automático» indica qué ha
detectado, por ejemplo «Automático (sistema: SV → English)». Al cambiarlo, la página se recarga en el nuevo idioma
y los servidores MCP que arrancó KASAII se reinician para recibirlo.

Cómo se detecta el idioma del sistema:
- **Linux**: variables `LANGUAGE`, `LC_ALL`, `LC_MESSAGES` y `LANG`, en este orden, como hace gettext.
- **Windows**: el idioma de la interfaz del usuario (`GetUserDefaultUILanguage`).
- **macOS**: el primer idioma de Preferencias del Sistema (`AppleLanguages`).

Para pruebas, la variable `KASAII_LANGUAGE=en|fr|it|de|es` se impone al ajuste.

## Cómo está hecha la traducción

- **El texto en español es la clave.** El código sigue escrito en español y cada texto visible pasa por una
  función de traducción. Si falta una traducción, se muestra el texto en español: nunca sale un hueco ni una clave rara.
- Hay **dos diccionarios por idioma**, en JSON:
  - `webui/i18n/<idioma>.json`: la WebUI (HTML, JavaScript y los mensajes que genera `app.py`).
  - `kasaii/i18n/<idioma>.json`: el programa (mensajes del servidor, registros de tareas, terminal).
- El español no tiene fichero, porque es el idioma del código.
- **Coste para el usuario: prácticamente cero.** La WebUI incrusta en la página solo el diccionario del idioma
  activo (unos 18 KB), así que no hay peticiones extra ni parpadeo. Fechas, números y plurales los resuelve el
  propio navegador (`Intl`). No hay librerías ni dependencias.

### En el código

| Dónde | Cómo se marca un texto |
|---|---|
| JavaScript de la WebUI | `tr('Guardado.')`, `tr('Motor: {s}', {s: estado})`, plurales con `tn(n, '{n} hilo', '{n} hilos')` |
| HTML fijo de la WebUI | Nada: se traducen solos los textos y los atributos `title`, `placeholder`, `aria-label` y `alt`. Si un bloque mezcla texto y etiquetas (`<code>`), lleva `data-i18n-html` y se traduce entero |
| Python de la WebUI (`app.py`) | `_t("El motor no responde ({u}): {e}", u=url, e=err)` |
| Programa (`kasaii/`) | `from .i18n import _` y `_("Descargando {name}", name=n)`; `N_("…")` marca un texto que se traduce más tarde (por ejemplo, las notas de los modelos) |

Reglas:
1. Las partes variables van entre llaves con nombre (`{name}`), nunca pegadas con `+`. Así cada idioma puede
   ordenar la frase a su manera.
2. Una frase completa por clave: no se traducen trozos sueltos que luego se juntan.
3. Al cambiar un texto en español, su traducción queda huérfana: el script lo detecta.

### Comprobar y completar traducciones

```bash
python3 tools/i18n_check.py           # qué falta y qué sobra en cada idioma (sale con error si falta algo)
python3 tools/i18n_check.py --write   # añade las claves nuevas con valor "" y quita las que sobran
python3 tools/i18n_check.py --keys    # lista todos los textos traducibles
```

El flujo de publicación (`release.yml`) ejecuta la comprobación: no se publica una versión con traducciones pendientes.

### Añadir otro idioma (por ejemplo, alemán)

1. Añadir `"de"` a `SUPPORTED` en `kasaii/i18n.py` (con su nombre y bandera) y a `UI_LANGS`/`lang_info()` en
   `webui/app.py`, y a `LANGS` en `tools/i18n_check.py`.
2. `python3 tools/i18n_check.py --write` crea `de.json` en las dos carpetas, con todas las claves vacías.
3. Rellenar los valores y comprobar.

## Servidores MCP: cómo reciben el idioma

KASAII comunica el idioma de cuatro formas. Un servidor no tiene que usarlas todas: con la primera basta para
lo básico.

| Momento | Cómo llega | Valor |
|---|---|---|
| **Instalación** (desde el catálogo) | variable de entorno `KASAII_LANG` del instalador | `es`, `en`, `fr` o `it` |
| **Arranque** del servidor | variable de entorno `KASAII_LANG` | ídem |
| **Cada llamada MCP** desde el chat | cabeceras HTTP `Accept-Language` y `X-Kasaii-Lang` | ídem |
| **Interfaz web incrustada** (`web_url`, `setup_url`) | parámetro `?lang=` en la URL y mensaje `postMessage({type: 'kasaii:lang', lang})` al cargarla | ídem |

Si el usuario cambia de idioma, KASAII reinicia los servidores que arrancó, así que `KASAII_LANG` siempre está al
día. Las cabeceras permiten responder en el idioma correcto sin reiniciar.

Lo que debería traducir cada servidor:
- Los mensajes de su **instalador** y de su **registro**, si los ve el usuario.
- Su **interfaz web** y la **configuración inicial** (`setup_url`).
- Los textos que devuelven sus **herramientas** al usuario (errores, avisos). Las descripciones de las
  herramientas que lee el modelo pueden quedarse en un solo idioma.
- `display_name` y `description` de su `mcp.json`, que aceptan texto o una tabla por idioma:

```json
{
  "display_name": {"es": "Biblioteca", "en": "Library", "fr": "Bibliothèque", "it": "Biblioteca", "de": "Bibliothek"},
  "description": {"es": "Busca en tus documentos", "en": "Search your documents", "fr": "Cherche dans vos documents", "it": "Cerca nei tuoi documenti", "de": "Durchsucht deine Dokumente"}
}
```

Si falta el idioma activo se usa el inglés, y si tampoco está, el español. Lo mismo vale para `name`,
`description`, `size` y `system_deps` de las fichas del catálogo (`catalog.json`).

Ejemplo mínimo en Python para un servidor:

```python
import os
LANG = os.environ.get("KASAII_LANG", "en")          # al arrancar
MENSAJES = {"es": "Índice listo", "en": "Index ready", "fr": "Index prêt", "it": "Indice pronto", "de": "Index bereit"}

def idioma(request_headers) -> str:                    # en cada llamada, si se quiere seguir el cambio al momento
    return (request_headers.get("X-Kasaii-Lang") or LANG)[:2]
```

## Respuestas del modelo

La interfaz y el modelo son cosas distintas. KASAII añade al mensaje de sistema «Responde en el idioma en que
escribe el usuario» (traducido al idioma de la interfaz). La calidad de las respuestas en cada
idioma depende del modelo que se use.
