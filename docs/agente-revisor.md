# Agente revisor (debate entre dos modelos)

Con el interruptor **🥊 Agente revisor** (debajo del cuadro de mensaje) cada pregunta se responde en un debate por
turnos: el **autor** (el modelo activo, con todas las herramientas MCP activadas) responde, el **revisor** (otro
modelo, de otra familia, para que no compartan los mismos fallos) busca errores, y el autor corrige… hasta que el
revisor escribe `APROBADO` o se acaban las rondas de la receta. Todo se ve en una sola conversación con burbujas
opuestas, cada papel con su color, nombre y emoji.

## Primera vez

El modelo del revisor **no se descarga hasta que se usa el agente**. Al activarlo, KASAII comprueba la receta y, si
falta algo, explica qué (tamaño, RAM necesaria frente a la del equipo, versión del motor) y ofrece
«⬇ Preparar el agente»: actualiza el motor si es demasiado antiguo y descarga el modelo con su sha256.

## Memoria

- Si la RAM da para los dos modelos (más 2 GB de margen), el revisor va en un **segundo motor** (puerto siguiente
  al del motor, `IA_DIR/run/aux.pid`, registro `logs/aux.log`) y el autor sigue en el de siempre.
- Si no, **se turnan**: antes de cada turno se para el otro modelo. Cada cambio tarda lo que se tarda en leer el
  modelo del disco (segundos con SSD); con RAM libre el sistema lo guarda en caché y es casi inmediato.
- Al acabar el debate se para el segundo motor. El principal se despierta solo con la siguiente pregunta.

## Reglas del bucle

- Al autor se le reenvía siempre la tarea original; al revisor solo le llegan la tarea, la **última respuesta** del
  autor y sus críticas anteriores resumidas (nunca el razonamiento interno ni las llamadas a herramientas).
- El revisor termina con `APROBADO` o `CAMBIOS: …` (también vale en inglés, francés, italiano o alemán: `GENEHMIGT` / `ÄNDERUNGEN: …`).
- En el historial que se manda al modelo después del debate solo queda la última respuesta del autor.

## Si el revisor no escribe nada

Algunos modelos piensan tanto que gastan toda la respuesta sin llegar a escribir la revisión (visto con Nemotron). El
tope de razonamiento de llama.cpp no siempre los frena, porque solo actúa si reconoce las marcas de razonamiento de
la plantilla. Por eso KASAII:

- corta el turno del revisor cuando lleva unos 3,5 caracteres por token de «máx. tokens − 1024» pensando sin escribir;
- se lo pide otra vez con razonamiento corto (y «low» si el modelo tiene niveles de razonamiento), pidiéndole la
  revisión en pocas líneas;
- si tampoco escribe, marca el turno como **∅ SIN RESPUESTA** y el debate termina con la última respuesta del autor.

Al autor nunca le llega una revisión vacía, ni los pensamientos del revisor.

## Recetas

Incluidas: `kasaii/debates/autor-revisor.json` (3 rondas) y `abogado-del-diablo.json` (2 rondas). Las del
usuario van en `IA_DIR/debates/*.json` (una con el mismo `id` sustituye a la incluida).

```json
{
  "schema": 1, "id": "autor-revisor", "order": 10, "rounds": 3,
  "name": {"es": "Autor y revisor", "en": "…"}, "description": {"es": "…"},
  "roles": {
    "author":   {"model": "active", "name": {"es": "Autor"}, "emoji": "🍁",
                 "color": {"light": "#E6EFFA", "dark": "#1E2B3B"}, "tools": "all", "system": {"es": "…"}},
    "reviewer": {"model": "nemotron-3.5-lightning", "name": {"es": "Revisor"}, "emoji": "🦅",
                 "color": {"light": "#FBECE4", "dark": "#3B261F"}, "tools": ["wikipedia", "calculator"],
                 "chat_template_kwargs": {"reasoning_effort": "medium"}, "system": {"es": "…"}}
  }
}
```

| Clave | Qué es |
|---|---|
| `model` | `active` (el modelo activo) o el `id` de un modelo (del catálogo o propio) |
| `tools` | `all` = las herramientas MCP que el usuario tenga activadas; o la lista de carpetas de servidores (solo consulta, p. ej. `wikipedia`, `calculator`) |
| `system` | instrucciones del papel, por idioma |
| `color` | fondo de la burbuja en tema claro y oscuro (`#RRGGBB`) |
| `chat_template_kwargs` | se envían en cada petición de ese papel (p. ej. `reasoning_effort`) |
| `rounds` | de 1 a 8 |

## Elegir el revisor (KASAII 2.8.0)

En la lista de modelos, el botón **🦅 Revisor** elige qué modelo revisa en los debates; sustituye al revisor de todas
las recetas (`debate_reviewer` en la configuración). Solo puede haber uno y nunca el modelo en uso: en su fila el botón
sale desactivado, y si pulsas «★ Usar» en el modelo revisor, vuelve el de cada receta. Si es de la misma familia que el
modelo en uso (por ejemplo dos Maple), KASAII avisa: comparten fallos y un revisor de otra familia los detecta mejor.

El nivel de razonamiento del revisor es el que elijas en la fila del modelo (por ejemplo «low» en Nemotron); el de la
receta solo se usa si el modelo no tiene uno propio.

