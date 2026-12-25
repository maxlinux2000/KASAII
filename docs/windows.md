# Instalador de Windows

`KASAII-Setup-x64.exe` es un instalador normal de Windows (Inno Setup) con su propio Python: el usuario no necesita
instalar nada antes. **Estado: en pruebas** (todavía no se ha probado en un Windows real).

## Cómo se genera

- **GitHub lo genera solo** con cada etiqueta `vX.Y.Z`, junto a la AppImage (`.github/workflows/release.yml`, trabajo
  `windows`). El `.exe` y su `.sha256` se suben a la release.
- **Para probarlo sin publicar:** *Actions → release → Run workflow*. Al terminar, el instalador está en los
  *Artifacts* de esa ejecución (zip «windows»).
- **En un Windows propio** (con Git e Inno Setup 6):
  ```powershell
  powershell -ExecutionPolicy Bypass -File tools\windows\build.ps1 -Out dist
  ```

Ficheros: `tools/windows/build.ps1` (prepara y compila), `tools/windows/kasaii.iss` (el instalador) y
`tools/windows/KASAII.pyw` (el lanzador).

## Qué hace al instalar

- Se instala **solo para el usuario, sin pedir administrador**, en `%LOCALAPPDATA%\Programs\KASAII`:
  ```
  python\        Python 3.12 (python-build-standalone, con venv y pip para los servidores MCP)
  app\kasaii\    el programa
  app\webui\     la WebUI
  KASAII.pyw     lanzador (lo abren los iconos con python\pythonw.exe, sin ventana negra)
  kasaii.cmd     para usar KASAII desde la terminal
  kasaii.ico
  ```
- Crea el icono en el menú Inicio y, si se deja marcado, en el escritorio. Son los mismos sitios y nombres que usa
  KASAII, así que no salen duplicados.
- Al terminar abre KASAII: el navegador con el asistente de inicio.
- Los datos (modelos, chats, servidores MCP) van, como en Linux, a `%USERPROFILE%\IA`.

**Actualizar:** se ejecuta el instalador nuevo encima. Antes de copiar ficheros apaga KASAII (motor, servidores MCP y
WebUI); los datos de `IA` no se tocan. El botón «Actualizar» de KASAII abre la página de la release.

**Desinstalar:** *Configuración → Aplicaciones → KASAII → Desinstalar*. Apaga KASAII y borra el programa; la carpeta
`%USERPROFILE%\IA` se queda (se puede borrar a mano).

## Sin firma: el aviso de SmartScreen

El instalador no está firmado. La primera vez Windows muestra «Windows protegió su PC»: hay que pulsar
**«Más información» → «Ejecutar de todas formas»**. Para quitar el aviso hace falta firmar el `.exe` (ver PENDIENTE).

## Lista de pruebas en un Windows real

1. Descargar el `.exe` y comprobar el aviso de SmartScreen.
2. Instalar sin ser administrador: ¿aparecen el icono del menú Inicio y el del escritorio?
3. Al terminar, ¿se abre el navegador con el asistente? Elegir idioma.
4. Paso del modelo: ¿se descargan el motor (binarios oficiales `win-cpu-x64`) y el modelo, con barra de progreso?
   Si `llama-server` no arranca: falta el *Microsoft Visual C++ Redistributable (x64)*.
5. Paso de herramientas: instalar Calculadora, DOC y Office. ¿Se crean sus `.venv` con el Python incluido?
6. Hacer una pregunta en el chat que use una herramienta.
7. Cerrar el navegador y volver a abrir desde el icono: ¿abre sin ventana negra?
8. «⏻ Apagar» y volver a abrir.
9. Instalar encima la misma versión (actualización): ¿apaga KASAII antes y todo sigue funcionando?
10. Desinstalar: ¿desaparecen el programa y los iconos, y se queda `%USERPROFILE%\IA`?

Si algo falla: el registro de tareas está en `%USERPROFILE%\IA\logs\tareas.log` y los de la WebUI, el motor y los
servidores en la misma carpeta.
