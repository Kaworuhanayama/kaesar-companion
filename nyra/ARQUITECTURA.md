# Arquitectura de Nyra (personaje por defecto: Kaesar) · versión 3.4

Nyra es el programa: un compañero de escritorio para **Linux Wayland** (GTK 4 +
gtk4-layer-shell) y para **Windows 10/11** (Qt / PySide6). Desde la 3.2 el
personaje por defecto es Kaesar (busto de mármol, `statue.py`); Nyra, la chica
cyberpunk (`sprite.py`), se elige en Ajustes. El avatar decide dibujo, colores de la
interfaz (`core.theme_colors`), personalidad (`brain.persona`) y voz por defecto.

Desde la 3.3 el comportamiento (conversación, cerebros, voz, permisos, auto-mejora,
paseo y baile) está en **`core.py`** y es el mismo en los dos sistemas. Cada interfaz
solo pone lo visible y los «ganchos» que `core.Companion` necesita (lista en la
cabecera de `core.py`). Si cambias un comportamiento, hazlo en `core.py`.
Este documento es la guía para quien modifique el código (incluida la propia Nyra
cuando se mejora a sí misma).

## Archivos

| Archivo | Qué hace |
|---|---|
| `core.py` | **Comportamiento común** (Linux y Windows): `Companion` con conversación, órdenes rápidas, cerebros, etiquetas, voz, permisos en pantalla, canal con las herramientas, auto-mejora, paseo/baile (`behave`) y dibujo (`paint`). |
| `main.py` | Interfaz de **Linux**: capa transparente (layer-shell), burbuja, chat, menú, cursor propio. Clase `Nyra(Gtk.Application, core.Companion)`. |
| `settings.py` | Ajustes en **Linux** (GTK). Clase `SettingsWindow`. |
| `win_main.py` | Interfaz de **Windows** (Qt): personaje sobre la barra de tareas, burbuja, chat, cursor propio, menú, icono en la bandeja, atajo global, se esconde con juegos a pantalla completa, una sola copia abierta. Clase `KaesarApp(core.Companion)`. |
| `win_settings.py` | Ajustes en **Windows** (Qt): incluye instalar Claude Code e iniciar sesión, atajo de teclado e inicio con Windows. |
| `win_platform.py` | Utilidades de Windows: atajo global (RegisterHotKey), inicio con Windows, pantalla completa, consolas visibles. Fuera de Windows no hace nada. |
| `sprite.py` | Poses (`build`, `pose_name`), dibujo vectorial de Nyra con cairo (`render`) y carga de dibujos propios (`SpriteSet`). |
| `statue.py` | Kaesar, el personaje por defecto: carga las poses en gris de `assets/kaesar/` y las trama en dos colores (matriz de Bayer 8x8), con cache por pose y tamaño; cortes glitch y línea de escaneo con el color de acento. |
| `../tools/render_bust.py` | Escultor del busto (numpy, raymarching de SDF). No lo usa el programa: solo regenera `assets/kaesar/*.png`. |
| `brain.py` | Cerebros: `ClaudeBrain` (Claude Code por línea de comandos) y `OllamaBrain` (HTTP). `persona()` construye las instrucciones. `clean()` quita etiquetas. |
| `apps.py` | Acciones básicas (abrir apps, enlaces, música, volumen). Elige `apps_linux.py` (Gio, .desktop) o `apps_windows.py` (menú Inicio con Get-StartApps, teclas multimedia). |
| `router.py` | Atajo local: entiende órdenes simples («abre Firefox», «pausa la música») sin llamar a la IA. |
| `nyra_mcp.py` | Servidor de herramientas (MCP) para Claude Code en modo «control total». |
| `control.py` | Linux: captura de pantalla, ratón virtual, teclado, ventanas y comandos. Lo usa `nyra_mcp.py`. |
| `win_control.py` | Windows: lo mismo con la API de Windows (mss, SendInput, EnumWindows) y PowerShell. Mismas funciones que `control.py`. |
| `ipc.py` | Canal local entre la ventana y `nyra_mcp.py`: socket Unix (Linux) o TCP 127.0.0.1 con clave secreta (Windows). |
| `voice.py` | Lado de la ventana del sistema de voz. |
| `voice_worker.py` | Proceso aparte: micrófono, detección de voz, Whisper y Piper. En Windows graba con sounddevice y suena con winsound. |
| `improve.py` | Auto-mejora: copia candidata, pruebas, aplicar y volver atrás. |
| `config.py` | Valores por defecto, rutas de cada sistema, avatares (`AVATARS`, `who`, `is_male`), migración, guardado de `config.json` y ayudas para procesos (`hidden`, `child_env`, `console_python`). |
| `friends.py` | Amigos: grupo con código, cifrado Fernet de extremo a extremo, relevo ntfy, presencia, mensajes, gestos (lista cerrada `EMOTES`) y ofertas de skins (`send_skin` / `fetch_skin`: adjunto cifrado o referencia al catálogo; siempre se pregunta antes de instalar). El texto de un amigo nunca va a la IA. |
| `updater.py` | Actualizaciones: comprueba la última release de GitHub, descarga, prueba con `improve.validate`, aplica guardando `previous` y deja `update-pending` para que el lanzador revierta si no arranca. |
| `skins.py` | Workshop: formato y validación de skins (.zip con skin.json + PNG; sin dependencias gráficas, también lo usa el bot), instalación, `pack`, catálogo `workshop/index.json` del repositorio. |
| `skin_maker.py` | Creador de skins de Ajustes (GTK y Qt): bases (busto, Nyra, skin instalado, tus dibujos), colores, vista previa animada (`Preview`), `make` (zip ya validado), versión que sube sola si cambia algo, enlace al formulario de publicación. |
| `../tools/workshop_bot.py` | Bot del Workshop en GitHub Actions (`.github/workflows/workshop.yml`): revisa los skins enviados con el formulario de incidencias, deja una hoja de poses en la rama `workshop-revision` y, con la etiqueta «aprobado», los publica en `main`. Solo lee datos. Formato completo para creadores: `workshop/MANUAL-SKINS.md`. |
| `../tools/render_bust.py` | Escultor de bustos por SDF y trazado de rayos (`--estilo kaesar|socrates|cleopatra|leonidas|hipatia`). `tools/crear_skins_ejemplo.py` genera con él los skins oficiales. |
| `selftest.py` | Pruebas sin pantalla, en Linux y en Windows. Deben pasar siempre. |
| `../windows/` | Instalador de Windows (`instalar.ps1`, lo abre `Instalar.bat`), desinstalador y lanzador `kaesar.pyw` (vuelve a la versión anterior si una mejora no arranca). |
| `wlproto/` | Código generado del protocolo de ratón virtual. No editar. |

## Cómo fluye una petición

1. El usuario escribe o habla. `Companion.ask()` (core.py) prueba primero `router.route()`; si es una orden
   simple la ejecuta al instante. Si no, llama a `brain.ask()`. `ClaudeBrain` mantiene un
   proceso de Claude Code abierto (`_Session`) para no pagar el arranque en cada mensaje, y
   usa `model` para conversar y `control_model` (con herramientas) cuando la tarea es en el PC.
   Si en modo conversación responde `[pc]`, la petición se repite en modo PC.
2. El cerebro responde con texto. Las etiquetas como `[abrir:spotify]` o `[baila]`
   las ejecuta `Companion._exec_tag()` respetando `cfg["permissions"]`.
3. En «control total», Claude Code además llama a las herramientas de `nyra_mcp.py`,
   que piden a la ventana (por `ipc.py`) mover el cursor, esconderse o mostrar un permiso.
4. La respuesta se muestra en la burbuja y, si la voz está activa, se envía a `voice_worker.py`.

## Reglas que no se rompen

- **Seguridad primero.** La IA solo actúa por las etiquetas de `_exec_tag()` y por las
  herramientas de `nyra_mcp.py`. Los comandos pasan por `confirm` salvo los programas
  aprobados. No quitar ni rebajar confirmaciones, permisos ni las listas `DANGEROUS`
  (`control.py` y `win_control.py`).
- **Nunca bloquear el hilo de la interfaz.** Todo lo lento va en hilos o procesos y vuelve
  con `self.in_ui(...)` (GLib.idle_add en Linux, señal de Qt en Windows).
- **`python main.py --smoke`** (Linux) o **`python win_main.py --smoke`** (Windows) debe
  arrancar unos segundos y salir con código 0.
- **`python selftest.py`** debe salir con código 0.
- La configuración nueva se añade a `DEFAULTS` en `config.py` (así las instalaciones
  antiguas reciben el valor por defecto) y, si es para el usuario, a `settings.py` y a
  `win_settings.py`.
- Sin dependencias nuevas. Textos y comentarios en español.
- El personaje se dibuja en un lienzo de 48x64 unidades; las poses salen de `current_pose()`.
