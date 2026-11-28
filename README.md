# Kaesar — compañero de escritorio con voz para Linux (Wayland) y Windows

Un busto de mármol agrietado que despertó con conciencia digital y vive en tu
escritorio: se desliza por la pantalla, baila, te escucha, te habla, maneja tus
aplicaciones con su propio ratón y puede mejorarse a sí mismo sin romperse.

Se dibuja con un tramado de puntos de dos tonos que eliges en Ajustes. Si
prefieres el personaje anterior, **Nyra** (cyberpunk) sigue disponible en
**Ajustes → Personaje → Personaje**, con su propia personalidad y voz. El programa
se sigue llamando `nyra` por dentro (comando, carpetas y ajustes).

> **¿Windows 10/11?** Ve directo a [Windows](#windows): doble clic en `Instalar.bat`.

![poses](preview.png)

| Control del PC con permiso | Ajustes |
|---|---|
| ![control](capturas/control.png) | ![ajustes](capturas/ajustes.png) |

## Qué hace

- **Te escucha y te habla**, todo en tu PC: Whisper para entenderte y Piper para
  responder en español. El audio nunca sale de tu equipo.
- **Cerebro Claude** con el inicio de sesión de tu cuenta (Pro o Max), **sin API key**.
  **Cerebro Ollama** opcional, local y sin internet.
- **Controla el PC** (si lo activas): ve la pantalla, usa un ratón propio que no
  mueve el tuyo más que un instante, escribe, maneja ventanas y ejecuta comandos
  pidiéndote permiso.
- **Se mejora sola de forma segura**: edita una copia de su código, la prueba, te
  pregunta, y si la versión nueva no arranca vuelve sola a la anterior.
- **Levita por toda la pantalla**, no solo por abajo.
- **Amigos**: los personajes de tu grupo se mandan mensajes, bailes y saludos, cifrados
  y sin acceso a los PCs de nadie.
- **Workshop**: skins (aspecto + personalidad) en `.zip` para descargar, compartir y crear.
- **Se actualiza** desde GitHub cuando tú lo apruebas, probando antes la versión nueva.
- **Ajustes visuales** y **entrada en el lanzador de aplicaciones**.

## Requisitos

- Linux con sesión **Wayland** y layer-shell: Hyprland, Sway, niri, river, KDE
  Plasma, COSMIC… (GNOME y X11 no sirven).
- Para el control total: un compositor con ratón y teclado virtuales (Hyprland,
  Sway y la mayoría de los basados en wlroots).
- Arch, Fedora o Debian/Ubuntu recientes.

## Instalar

```bash
unzip nyra-companion.zip
cd nyra-companion
./install.sh
```

Pide la contraseña una vez para los paquetes del sistema. La voz descarga unos
400 MB de librerías; si prefieres dejarla para luego: `./install.sh --no-voice`
(después se instala desde **Ajustes → Voz**).

Al terminar, **búscalo como «Kaesar» en tu lanzador**.

**Si ya tenías Nyra 3.1**: actualiza con `./install.sh --no-deps`. Pasarás a Kaesar con
voz masculina (`es_MX-ald-medium`, se descarga sola la primera vez que hable). Si le
habías puesto otro nombre o elegido otra voz, se respetan.

### Conectar tu cuenta de Claude (una sola vez)

```bash
curl -fsSL https://claude.ai/install.sh | bash
claude        # entra con tu cuenta; no elijas «API key»
```

Luego pulsa «Probar» en **Ajustes → Cerebro**.

## Usarla

| Acción | Qué hace |
|---|---|
| Clic izquierdo | Abre o cierra el cuadro para escribirle (con botón de micrófono) |
| Clic derecho | Menú: escribirle, hablarle, detener, bailar, ajustes, salir |
| Arrastrar | La mueves por la pantalla |
| `Esc` | Detiene lo que esté haciendo o cierra el cuadro de texto |
| Decir «para» | Detiene lo que esté haciendo |

Comandos del chat: `/voz`, `/baila`, `/dato`, `/claude`, `/ollama`, `/nuevo`,
`/mejora <qué cambiar>`, `/deshacer`, `/ajustes`, `/salir`.

Desde la terminal: `nyra`, `nyra --listen`, `nyra --settings`, `nyra --quit`.

## Velocidad

- **Órdenes rápidas**: «abre Firefox», «abre youtube», «busca lofi en youtube», «pausa la música»,
  «sube el volumen», «baila», «qué hora es»… se hacen al instante, sin preguntarle a la IA.
  Se pueden encadenar: «abre Spotify y sube el volumen».
- **Claude queda abierto** entre mensajes, así que no espera a que arranque cada vez.
- **Dos modelos**: uno rápido para conversar (Haiku recomendado) y otro para manejar el PC
  (Sonnet recomendado). Opus acierta un poco más en tareas largas pero es el más lento.
- **Habla mientras piensa**: dice cada frase en cuanto la tiene, sin esperar al final.
- El registro (Ajustes → Sistema → Ver registro) muestra cuánto tardó cada respuesta.

## Voz

Tres formas de hablarle, todas en **Ajustes → Voz**:

1. **Botón del micrófono** junto al cuadro de texto, o «Hablarle por voz» en el menú.
2. **Atajo de teclado**: asigna `nyra --listen` a una tecla. En Hyprland 0.55 o posterior
   (configuración en Lua), añade a `~/.config/hypr/hyprland.lua`:
   `hl.bind("ALT + Z", hl.dsp.exec_cmd(os.getenv("HOME") .. "/.local/bin/nyra --listen"))`
   Ajustes → Voz te da la línea exacta para tu versión.
3. **Palabra clave**: activa «Oye Kaesar» y dile «Kaesar, abre el navegador» (también
   entiende «César» o «Káiser», que es como suele escribirlo el reconocimiento de voz). El
   micrófono queda siempre abierto y usa más CPU, por eso viene apagada.

Si no te oye, elige tu micrófono en **Ajustes → Voz → Micrófono** (en Linux evita
grabar por error el «monitor» de los altavoces). Desde la 3.4 el detector de voz se
calibra solo con el ruido de tu habitación, entiende micrófonos bajitos y, cuando
pulsas para hablar, nunca tira lo que dijiste aunque no detecte la voz.

La primera vez que escucha descarga el modelo de Whisper, y la primera vez que
habla descarga la voz elegida. Puedes añadir más voces de Piper copiando sus
archivos `.onnx` y `.onnx.json` a `~/.local/share/nyra/voices/`.

## Control del PC

En **Ajustes → Permisos** hay dos niveles:

- **Básico** (de fábrica): abrir apps instaladas, abrir enlaces, música, volumen
  y buscar en internet. No ve la pantalla ni ejecuta comandos.
- **Total**: además captura la pantalla, hace clic y arrastra con su propio
  cursor, escribe, usa atajos, maneja ventanas y ejecuta comandos de terminal.

Con el nivel total conviene saber que:

- Las capturas de pantalla se envían a Claude para que pueda ver lo que hace.
- **Pedir permiso para comandos** (Ajustes → Permisos): «Solo los peligrosos» (de
  fábrica: lo normal se ejecuta directamente y solo pregunta para borrar, apagar,
  sudo, tocar el registro…), «Siempre» (pregunta todo; «Siempre «programa»» lo
  aprueba para el futuro) o «Nunca» (no pregunta nada; solo si confías del todo).
- Los clics y el teclado **no** piden permiso: una orden mal entendida puede
  hacer cambios reales en una aplicación. Mírala trabajar y detenla si se desvía.
- Para manejar aplicaciones, el modelo Sonnet u Opus acierta bastante más que Haiku.
- Solo funciona con el cerebro Claude.

## Auto-mejora

Escribe `/mejora camina más despacio`, pídeselo hablando o usa **Ajustes → Sistema**.

1. Nyra copia su código a una carpeta aparte.
2. Claude Code edita solo esa copia (no puede salir de ella ni ejecutar comandos).
3. La copia debe compilar, pasar `selftest.py` y arrancar de verdad unos segundos.
4. Te enseña el resumen; puedes ver los cambios, aplicarlos o descartarlos.
5. Al aplicar guarda la versión anterior. Si la nueva no arranca, el lanzador
   vuelve sola a la anterior. También puedes volver con `/deshacer`.

Gasta de tu plan de Claude. Reinstalar con `install.sh` restaura el código original.

## Por toda la pantalla

Kaesar levita: va a cualquier parte de la pantalla, no solo por abajo. Arrástralo con
el ratón a donde quieras. Si está arriba, su burbuja aparece debajo. Si prefieres el
modo clásico: Ajustes → Personaje → «Moverse por» → «Solo por abajo».

## Amigos

Los personajes de un grupo de amigos se mandan **mensajes, bailes y saludos**.

1. Uno abre **Ajustes → Amigos**, pulsa «Crear grupo nuevo» y luego «Unirme».
2. Pasa el código (`KSR-XXXX-…`) a los demás, que lo pegan y pulsan «Unirme».
3. Díselo al personaje: «dile a Juan que ya salgo», «manda un mensaje a todos: hoy
   jugamos», «baila con Laura», «saluda a todos», «¿quién está conectado?», «lee mis
   mensajes». También redacta él: «dile a Juan algo gracioso».

Seguridad: los mensajes van **cifrados de extremo a extremo** (la clave sale del
código del grupo) por un servidor público de relevo (ntfy.sh, o el vuestro en
Ajustes); el servidor solo ve texto ilegible. Nadie se conecta a tu PC y un amigo
**nunca** puede ejecutar nada en él: solo llegan mensajes (que lees tú, no la IA)
y bailes o saludos de una lista cerrada.

## Workshop (skins)

Un skin es un `.zip` con otro aspecto y otra personalidad. Solo lleva imágenes y una ficha
de texto, nunca programas, así que es seguro instalar el de cualquiera. En
**Ajustes → Workshop**:

- **Ver catálogo**: los skins publicados en el repositorio, con vista previa. Pulsa
  «Descargar» y luego «Usar». Vienen de serie Marco Aurelio, Sócrates, Cleopatra,
  Leónidas, Hipatia y Nyra Hielo.
- **Tus skins**: «Usar», «Editar» (lo abre en el creador), «Enviar» (se lo ofrece a tu
  grupo de Amigos) y «Borrar». «Instalar desde un .zip…» sirve para uno que te pasen.
- **Crea tu skin**: parte del busto de Kaesar, de cualquier busto que tengas, de Nyra o de
  tus propios dibujos. Elige los colores con vista previa animada y ponle nombre,
  personalidad y voz. Después pulsa **Guardar y usar**, **Enviar a mis amigos** o
  **Publicar en el Workshop**.

**Publicar para todo el mundo:** el botón abre el formulario
[Publicar un skin](https://github.com/Kaworuhanayama/kaesar-companion/issues/new?template=publicar-skin.yml).
Solo hace falta una cuenta de GitHub, que es gratis. Un bot comprueba el `.zip` y te
responde con una hoja de todas tus poses. Cuando quien mantiene el repositorio le pone la
etiqueta **aprobado**, se publica solo en el catálogo.

**Compartir con tus amigos:** dile a tu personaje *«mándale mi skin a Juan»* o *«comparte
el skin Sócrates con todos»*. Llega cifrado y a tu amigo le sale «¿Lo instalo?».
Nunca se instala sin preguntar.

Todo el formato (poses, tamaños, `skin.json`, voces, reglas y errores frecuentes) está en
el **[manual para crear skins](workshop/MANUAL-SKINS.md)**. Hay una plantilla en
[`workshop/plantilla`](workshop/plantilla).

## Actualizaciones

Kaesar mira en silencio (al arrancar y cada 6 horas) si hay una versión nueva en
github.com/Kaworuhanayama/kaesar-companion. Si la hay, te lo dice en su burbuja:
«Ahora no», «Saltar esta» o «Actualizar». Al actualizar la descarga, la **prueba en tu
equipo** antes de aplicarla y, si la nueva no arranca, vuelve sola a la anterior.
También: Ajustes → Sistema → «Buscar ahora», o escribe `/actualizar`.

### Publicar una versión (para quien mantiene el repositorio)

1. Sube los cambios al repositorio y sube `VERSION` en `nyra/config.py` (p. ej. `3.5`).
2. Crea una release con la etiqueta `v3.5` (en GitHub: Releases → Draft a new release, o
   `gh release create v3.5 --notes "Qué cambia"`). Las notas son lo que verán tus amigos.
3. En unas horas, a todos les aparecerá el aviso.

Para publicar un skin en el workshop: añade su `.zip` y su vista previa a
`workshop/skins/` y una entrada en `workshop/index.json`.

## Tus propios dibujos

En **Ajustes → Personaje → Usar mis propios dibujos** elige una carpeta con PNG
de fondo transparente, del mismo tamaño y mirando a la derecha: `idle.png`
(obligatorio) y, si quieres, `blink`, `happy`, `talk`, `wave`, `walk1`, `walk2`,
`dance1`, `dance2`. Tus dibujos mandan sobre el personaje elegido.

El busto de Kaesar se esculpe por código (`tools/render_bust.py`, necesita numpy):
si quieres cambiarle la cara o las grietas, edítalo y ejecútalo para regenerar
`nyra/assets/kaesar/*.png`.

## Compartirla

Pasa `nyra-companion.zip`. En Linux cada persona ejecuta `./install.sh`; en Windows,
`Instalar.bat`. Cada uno usa su propia cuenta de Claude: tu sesión y tus ajustes no
viajan en el zip. El control total y la palabra clave vienen apagados de fábrica.

## Windows

Funciona en Windows 10 y 11 (64 bits) con el **mismo Kaesar**: personaje sobre la
barra de tareas, chat, órdenes rápidas, voz, control total del PC con permiso y
auto-mejora. En Windows el cerebro es **solo Claude** (cuenta Pro o Max, sin API key).

1. Descomprime el zip (clic derecho → **Extraer todo**).
2. Doble clic en **`Instalar.bat`**. Si Windows avisa de que el archivo viene de
   internet, pulsa **Más información → Ejecutar de todas formas**.
3. El instalador, sin pedir permisos de administrador:
   - instala Python 3.12 si no lo tienes (con winget o desde python.org),
   - crea su entorno en `%LOCALAPPDATA%\nyra` con Qt, la voz (Whisper y Piper, ~400 MB),
   - instala **Claude Code** con el instalador oficial de Anthropic y abre el navegador
     para que **inicies sesión** con tu cuenta de Claude,
   - crea los accesos en el menú Inicio («Kaesar», «Kaesar - Ajustes», «Kaesar - Hablarle
     por voz», «Desinstalar Kaesar») y en el escritorio, y lo abre.

Para usarlo: **clic** en Kaesar para escribirle, **clic derecho** para el menú, **Alt + Z**
para hablarle por voz (se cambia en Ajustes → Voz). También vive en la **bandeja del
sistema** (junto al reloj). Se esconde solo cuando juegas o ves un video a pantalla
completa (se cambia en Ajustes → Personaje).

Diferencias con Linux:
- Windows tiene un solo puntero: en control total, Kaesar lo toma un instante para cada
  clic (verás su cursor encima) y te lo devuelve a donde estaba.
- Los comandos son de **PowerShell** y siempre piden permiso (los delicados, aunque
  hayas dicho «Siempre»). No puede usar ventanas de administrador.
- Para arrancar con Windows: Ajustes → Sistema → «Abrir al iniciar Windows».

Actualizar: descomprime la versión nueva y vuelve a abrir `Instalar.bat` (conserva tus
ajustes). Desinstalar: «Desinstalar Kaesar» en el menú Inicio o `Desinstalar.bat`.
Si algo falla, el registro está en `%LOCALAPPDATA%\nyra\cache\nyra.log` (Ajustes →
Sistema → Ver registro).

## Si algo falla

- **No aparece**: ejecuta `nyra` en una terminal, o mira `~/.cache/nyra/nyra.log`.
- **«Falta iniciar sesión»**: ejecuta `claude` y entra con tu cuenta.
- **No te oye**: Ajustes → Voz → «Probar»; revisa que tu micrófono sea el de
  entrada por defecto del sistema.
- **No habla**: revisa que la voz terminó de descargarse (Ajustes → Voz).
- **El ratón propio no hace clic**: comprueba que están instalados `python-pywayland`,
  `grim` y `wtype`.
- **La tapa tu barra**: sube «Altura sobre el borde inferior» en Ajustes → Personaje.

## Desinstalar

```bash
./uninstall.sh
```

## Código

La guía de cada archivo está en `nyra/ARQUITECTURA.md`. Python; GTK 4 +
gtk4-layer-shell en Linux, Qt (PySide6) en Windows; faster-whisper y piper-tts.
El comportamiento común está en `nyra/core.py`.
