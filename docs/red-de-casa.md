# El modelo de KASAII en la red de casa

Desde KASAII 2.8.0, otros equipos de casa (un portátil, otro PC, un móvil con una app compatible) pueden usar el
modelo que tienes en uso, con cualquier programa compatible con la API de OpenAI: Open WebUI, editores de código con
IA, scripts, etc.

## Activarlo

1. Panel de control → tarjeta **🌐 Modelo en la red de casa** → «Ofrecer el modelo en la red».
2. Si tienes más de una conexión (wifi y cable), elige la tarjeta de red en el desplegable.
3. Copia la **dirección** (por ejemplo `http://192.168.0.10:9999/v1`) y la **clave**.

En el otro programa:

| Campo | Valor |
| --- | --- |
| Base URL / API base | la dirección, terminada en `/v1` |
| API key | la clave |
| Modelo | cualquier nombre (se usa siempre el modelo en uso de KASAII) |

Prueba rápida desde otro equipo:

```sh
curl http://192.168.0.10:9999/v1/chat/completions \
  -H "Authorization: Bearer <clave>" -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Hola"}]}'
```

## Qué se ofrece y qué no

- Solo la API del modelo: `/v1/models`, `/v1/chat/completions`, `/v1/completions` y `/v1/embeddings`. La WebUI, los
  servidores MCP y el motor siguen escuchando solo en este equipo.
- Sin la clave correcta, la respuesta es «401». Con «Cambiar clave», la anterior deja de valer al momento.
- Si el motor está dormido, la primera petición lo despierta (puede tardar unos segundos).
- Mientras esté activado, KASAII no se apaga al cerrar las pestañas (la barra superior lo dice). ⏻ Apagar lo apaga
  todo igualmente.
- Si la IP cambia (el router la asigna de nuevo), KASAII lo nota en un minuto y vuelve a abrir la nueva.

## Seguridad

- Cualquiera con la clave en tu red puede usar el modelo. No lo actives en una wifi compartida, pública o sin
  contraseña, ni si tu router tiene puertos abiertos hacia este equipo.
- La conexión no va cifrada: dentro de casa es aceptable; fuera, no.
- Windows y macOS preguntarán la primera vez si permiten las conexiones entrantes: hay que aceptarlo en redes
  privadas.
