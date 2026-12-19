# Construir el AppImage de KASAII (Linux x86_64)

Probado para Debian 13 (trixie) amd64. Sirve igual en Debian 12, Ubuntu 22.04+ y derivadas. No hace falta root
para construirlo, salvo para instalar tres paquetes la primera vez.

## 1. Paquetes del sistema (una sola vez)

```bash
sudo apt install curl git python3 libfuse2t64
```

- `curl`, `git`, `python3`: para el script de construcción.
- `libfuse2t64`: para **abrir** AppImages con doble clic. Construir no lo necesita.

## 2. Código de KASAII

Desde el tarball:

```bash
tar -xzf kasaii-2.7.0.tar.gz && cd kasaii
```

O con `git clone` de tu repositorio de KASAII y `cd` a su carpeta.

## 3. Construir

```bash
tools/build-appimage.sh
```

El script:

1. descarga Python 3.12 portable (python-build-standalone) y appimagetool, y los guarda en `~/.cache/kasaii-build`;
2. monta el AppDir con Python, `kasaii/`, `webui/`, icono, `.desktop` y `AppRun`;
3. comprueba que el programa arranca;
4. deja el resultado en `dist/KASAII-2.7.0-x86_64.AppImage` (unos 30 MB).

Las siguientes veces no vuelve a descargar nada. Para otra serie de Python: `PY_SERIES=3.13 tools/build-appimage.sh`.

## 4. Probarlo como lo vería un usuario nuevo

Lo mejor es un usuario de prueba, para no tocar tu `~/IA`:

```bash
sudo adduser --disabled-password --gecos "" prueba
sudo cp dist/KASAII-*-x86_64.AppImage /home/prueba/
sudo chown prueba: /home/prueba/KASAII-*.AppImage
```

Entra en una sesión gráfica como `prueba` (o usa `machinectl shell prueba@`) y:

1. **Primera vez:** doble clic en el AppImage (o `chmod +x KASAII-*.AppImage && ./KASAII-*.AppImage`).
   - Se crea `~/IA/app/runtime` (Python + programa) y el lanzador `~/IA/app/kasaii-launcher`.
   - KASAII crea el resto de `~/IA` (`webui/`, `logs/`, `run/`, `Modelos/`…).
   - Aparecen los iconos «KASAII» en el menú y en el escritorio.
   - Se abre el navegador con el asistente de primeros pasos: idioma, modelo (con el motor), herramientas y fin.
2. **Segunda vez:** abre KASAII desde el icono del menú. Ya no pasa por el AppImage: el icono ejecuta
   `~/IA/app/kasaii-launcher open`. Puedes borrar el `.AppImage` y los iconos siguen funcionando.
3. **Actualización:** con un AppImage de una versión más nueva (o de la misma versión pero otra compilación), ábrelo una vez. Sustituye `~/IA/app/runtime`, avisa
   «actualizado de X a Y» y los iconos ya usan la nueva. Uno más viejo no toca nada.

Comprobaciones rápidas desde una terminal de `prueba`:

```bash
cat ~/IA/app/runtime/VERSION              # versión instalada
grep Exec ~/.local/share/applications/kasaii.desktop   # → Exec=/home/prueba/IA/app/kasaii-launcher open
~/IA/app/kasaii-launcher status                    # estado de motor, modelo y WebUI
~/IA/app/kasaii-launcher webui stop                # parar todo
```

Para borrar al usuario de prueba al acabar: `sudo deluser --remove-home prueba`.

## 5. Cómo funciona por dentro

```
KASAII-2.7.0-x86_64.AppImage
├── AppRun               instala o actualiza ~/IA/app/runtime y lanza ~/IA/app/kasaii-launcher
├── kasaii.desktop, kasaii.png
└── usr/
    ├── VERSION
    ├── python/          python-build-standalone 3.12
    └── kasaii/          kasaii/ + webui/
```

- **Por qué se instala en `~/IA/app` y no corre desde la imagen:** el AppImage se monta en `/tmp/.mount_…` y se
  desmonta al salir el lanzador. La WebUI, el motor y los servidores MCP siguen en marcha después y necesitan su
  Python en un sitio fijo.
- **Variables del lanzador:**
  - `IA_DIR` y `PYTHONPATH`/`KASAII_HOME` (el código instalado);
  - `PYTHONNOUSERSITE=1`, para no mezclar paquetes del usuario;
  - `KASAII_PACKAGED=1`: las actualizaciones se hacen descargando el paquete nuevo;
  - `KASAII_LAUNCHER`: los iconos apuntan al lanzador.
- **Motor:** si no hay `git`, `cmake` y `c++`, KASAII usa los binarios oficiales de llama.cpp. Si los hay, compila
  como siempre (binarios `-march=native`, más rápidos).
- **Otra carpeta:** `IA_DIR=/otra/ruta ./KASAII-*.AppImage` instala y lanza ahí.

## El icono del fichero .AppImage

El icono de KASAII va dentro del AppImage. Cómo se ve el fichero depende del escritorio:

- **GNOME, Cinnamon, MATE, XFCE**: un icono genérico hasta la primera vez que se abre; desde entonces, el de KASAII
  (el AppImage lo marca con `gio set … metadata::custom-icon`).
- **KDE (Dolphin)**: el de KASAII si está activada la vista previa de AppImage (kio-extras).
- **AppImageLauncher, Gear Lever**: lo toman de dentro al integrarlo.

Los iconos del menú y del escritorio que crea KASAII llevan siempre su icono.

## Problemas típicos

| Síntoma | Solución |
|---|---|
| El doble clic no hace nada | `chmod +x` al fichero, o activar «Permitir ejecutar como programa» en sus propiedades. |
| `dlopen(): error loading libfuse.so.2` | `sudo apt install libfuse2t64`, o `./KASAII-*.AppImage --appimage-extract-and-run`. |
| Falla la descarga de Python o appimagetool | Reintentar. Lo ya descargado está en `~/.cache/kasaii-build` (bórralo si quedó a medias). |
| El navegador no se abre | La dirección es `http://127.0.0.1:9999` (o el `WEBUI_PORT` de `~/IA/webui/webui.env`). |
