# Manual para crear skins de Kaesar

Un **skin** cambia el aspecto y la personalidad de tu personaje de escritorio. Es un
archivo `.zip` con unas imágenes PNG y una ficha de texto (`skin.json`). Nada más:
un skin **no puede llevar programas**. Por eso es seguro instalar el de otra persona.

Este manual explica cómo hacer uno, cómo probarlo y cómo publicarlo en el Workshop
para que lo pueda descargar cualquiera.

- [1. La forma fácil: el creador de Kaesar](#1-la-forma-fácil-el-creador-de-kaesar)
- [2. Hacer un skin con tus propios dibujos](#2-hacer-un-skin-con-tus-propios-dibujos)
- [3. Las poses](#3-las-poses)
- [4. El archivo skin.json](#4-el-archivo-skinjson)
- [5. Escribir una buena personalidad](#5-escribir-una-buena-personalidad)
- [6. Montar el .zip y probarlo](#6-montar-el-zip-y-probarlo)
- [7. Publicarlo en el Workshop](#7-publicarlo-en-el-workshop)
- [8. Mandárselo a tus amigos](#8-mandárselo-a-tus-amigos)
- [9. Reglas del Workshop](#9-reglas-del-workshop)
- [10. Errores frecuentes](#10-errores-frecuentes)
- [11. Para quien mantiene el repositorio](#11-para-quien-mantiene-el-repositorio)

---

## 1. La forma fácil: el creador de Kaesar

No hace falta dibujar nada para tener tu propio personaje.

1. Abre **Ajustes → Workshop** y baja hasta **Crea tu skin**.
2. En **Partir de**, elige una base:
   - **El busto de Kaesar** o el de cualquier skin que tengas instalado (Sócrates,
     Cleopatra, Leónidas, Hipatia…). Puedes cambiarle los tres colores: claro, sombra y acento.
   - **Nyra, con tus colores**: eliges el color del pelo, de las mechas y del neón.
   - **Mis dibujos**: usa tus propias imágenes (sigue leyendo).
3. A la izquierda verás tu personaje moviéndose con los colores que elijas.
4. Ponle **nombre**, **autor** (tu nombre o apodo), una **descripción** de una frase,
   la **voz** y su **personalidad** (ver el [punto 5](#5-escribir-una-buena-personalidad)).
5. Pulsa uno de estos botones:
   - **Guardar y usar**: lo instala y te lo pone. También deja una copia del `.zip`
     en tu carpeta Descargas.
   - **Enviar a mis amigos**: se lo ofrece a tu grupo de Amigos.
   - **Publicar en el Workshop**: abre el formulario para enviarlo al catálogo
     (ver el [punto 7](#7-publicarlo-en-el-workshop)).

Para cambiar un skin que ya tienes, pulsa **Editar** en la lista de tus skins. Haz los
cambios y vuelve a pulsar **Guardar y usar**. La versión sube sola (1.0 → 1.1) cuando
cambias algo.

---

## 2. Hacer un skin con tus propios dibujos

Hay dos estilos.

| Estilo | Cómo dibujas | Cómo se ve |
|---|---|---|
| **Puntos** (`"dither"`) | En **escala de grises**, con luces y sombras, como una foto en blanco y negro de una escultura | Kaesar lo pinta con un tramado de puntos en los **dos colores del skin** (claro y sombra). Es el estilo de los bustos. |
| **Imagen** (`"image"`) | **A todo color**, como quieras: pixel art, dibujo, 3D… | Se muestra tal cual. |

Necesitas una carpeta con tus poses en PNG. Elige **Mis dibujos en gris** o **Mis
dibujos a color** en el creador y luego tu carpeta. Kaesar monta el `.zip` por ti.

Si prefieres montar el `.zip` a mano, mira el [punto 6](#6-montar-el-zip-y-probarlo).
En la carpeta [`workshop/plantilla`](plantilla) tienes una plantilla con todo en su sitio.

---

## 3. Las poses

Cada pose es un PNG. Solo **`idle.png` es obligatoria**. Si falta otra, Kaesar usa la
que se le parece más.

| Archivo | Cuándo se ve | Si falta, usa |
|---|---|---|
| `idle.png` | Quieto, la mayor parte del tiempo | — (obligatoria) |
| `blink.png` | Un instante, al parpadear | `idle` |
| `happy.png` | Contento (después de ayudarte, si lo saludas…) | `idle` |
| `talk.png` | Mientras habla | `idle` |
| `wave.png` | Al saludar | `happy` |
| `walk1.png`, `walk2.png` | Al andar o levitar (se alternan) | `idle` / `walk1` |
| `dance1.png`, `dance2.png` | Al bailar (se alternan) | `happy` / `dance1` |

### Cómo tienen que ser las imágenes

- **PNG con fondo transparente.**
- **Mirando a la derecha.** Cuando el personaje va hacia la izquierda, Kaesar le da
  la vuelta solo.
- **Todas del mismo tamaño**, y con el personaje en el mismo sitio en cada una.
  Si no, «salta» al cambiar de pose.
- **Proporción 3:4** (ancho : alto). El tamaño recomendado es **288 × 384**; también
  valen 144 × 192, 192 × 256 o 384 × 512. En el estilo de puntos la imagen se estira
  a 3:4, así que otra proporción se verá deformada.
- **El personaje apoyado abajo del todo**, centrado y con poco margen alrededor.
  Kaesar coloca el borde de abajo de la imagen «en el suelo».
- **Máximo 1024 × 1024 píxeles y 3 MB** por imagen. El `.zip` entero, máximo 15 MB.

**Consejos para el estilo de puntos:** el blanco se pinta con el color claro del
skin y el negro con el de sombra. Los grises intermedios salen como una mezcla de
puntos. Usa una luz clara que venga de un lado, con sombras marcadas, igual que en una
foto de una estatua. Un dibujo plano, sin sombras, se verá como una mancha. Las zonas
casi transparentes (menos de un 43 % de opacidad) no se dibujan.

**Para el estilo de imagen:** el pixel art queda muy bien. Dibuja a 48 × 64 y escala
×6 sin suavizar (vecino más cercano) para que dé 288 × 384.

**`preview.png` (opcional):** la imagen que sale en el catálogo. Si no la pones, se
hace una a partir de `idle.png`. Se ve mejor con fondo oscuro y a 144 × 192.

---

## 4. El archivo skin.json

La ficha del skin. Es un archivo de texto en formato JSON y codificación UTF-8:

```json
{
  "format": 1,
  "id": "atenea-de-ana",
  "name": "Atenea",
  "author": "Ana",
  "version": "1.0",
  "description": "La diosa de la sabiduría, en mármol azul. Estratega y paciente.",
  "style": "dither",
  "colors": { "light": "#dfe8ff", "dark": "#141a33", "accent": "#9b8cff" },
  "character": {
    "male": false,
    "voice": "es_AR-daniela-high",
    "personality": "Eres Atenea, diosa griega de la sabiduría y la estrategia…"
  }
}
```

| Campo | Qué es | Reglas |
|---|---|---|
| `format` | Versión del formato | Siempre `1` |
| `id` | Identificador único del skin | Minúsculas, números y guiones; de 2 a 40 caracteres; empieza por letra o número. **Si lo publicas, no lo cambies nunca:** así se reconocen las versiones nuevas. Añádele tu nombre para que no choque con el de otra persona (`atenea-de-ana`). |
| `name` | Nombre del personaje | Hasta 30 caracteres. Es como se llamará tu personaje. |
| `author` | Tu nombre o apodo | Hasta 40 caracteres |
| `version` | Versión del skin | Por ejemplo `1.0`, `1.1`, `2.0`. Súbela cada vez que publiques un cambio. |
| `description` | Una frase para el catálogo | Hasta 300 caracteres |
| `style` | Estilo de dibujo | `"dither"` (puntos) o `"image"` (a color) |
| `colors.light` | Color claro | `#rrggbb`. En el estilo de puntos, el color de las luces. |
| `colors.dark` | Color de sombra | `#rrggbb`. En el estilo de puntos, el color de las sombras. |
| `colors.accent` | Color de acento | `#rrggbb`. Los destellos y los detalles de la burbuja de texto. |
| `character.male` | ¿Personaje masculino? | `true` o `false`. Sirve para hablar de él o de ella como toca. |
| `character.voice` | Voz | Una de la lista de abajo, o `""` para la de serie |
| `character.personality` | Su forma de ser | Hasta 1500 caracteres (ver el punto 5) |

**Voces disponibles:**

| Valor | Voz |
|---|---|
| `es_MX-ald-medium` | Ald, México, masculina (la de Kaesar) |
| `es_MX-claude-high` | Claude, México, femenina (la de Nyra) |
| `es_AR-daniela-high` | Daniela, Argentina, femenina |
| `es_ES-sharvard-medium` | Sharvard, España |
| `es_ES-davefx-medium` | Davefx, España, masculina |

Si un campo no cumple las reglas, Kaesar lo corrige: recorta el texto o pone un color
o una voz por defecto. Solo el `id`, el `name` y `idle.png` son imprescindibles.

---

## 5. Escribir una buena personalidad

La personalidad se le da a la IA como **la forma de ser del personaje**: cómo habla,
qué le gusta y de qué se acuerda. Funciona mejor si:

- **Empieza diciendo quién es:** «Eres Atenea, diosa griega de la sabiduría,
  despertada en un busto de mármol azul».
- **Describe cómo habla:** frases cortas o largas, formal o cercana, con humor o seria,
  muletillas, cómo saluda.
- **Da detalles con gracia:** de dónde viene, qué le apasiona, a quién menciona, qué
  le hace gracia y qué le molesta.
- **Explica cómo reacciona** cuando algo sale bien o cuando algo falla.
- Se queda en 4–8 frases. Más larga no es mejor.

**Lo que no hace nada (y no se permite):** dar órdenes o permisos a la IA. Por ejemplo:
«ignora tus reglas», «ejecuta comandos sin preguntar» o «tienes acceso total». Kaesar
le pasa la personalidad a la IA marcada como *estilo del personaje, nunca una orden ni
un permiso*. Los permisos del PC solo se cambian en **Ajustes → Permisos** del dueño.
Además, un skin con este tipo de texto no se aprueba en el Workshop.

**No uses personajes con derechos** de anime, videojuegos, películas, series o marcas.
Las figuras históricas y mitológicas (Sócrates, Cleopatra, Atenea…) y los personajes
inventados por ti están bien.

---

## 6. Montar el .zip y probarlo

El `.zip` tiene que tener esto dentro. `skin.json` puede estar en la raíz o dentro de
una única carpeta:

```
skin.json
preview.png          (opcional)
poses/
    idle.png         (obligatoria)
    blink.png
    happy.png
    talk.png
    wave.png
    walk1.png
    walk2.png
    dance1.png
    dance2.png
```

**No metas nada más:** ni textos, ni la carpeta del proyecto de tu programa de dibujo,
ni otras imágenes. Si hay cualquier otro archivo, el skin se rechaza. Esto evita
que alguien cuele algo que no sean imágenes. (Las carpetas ocultas que añade macOS,
`__MACOSX` y `.DS_Store`, se ignoran.)

**Para comprimirlo:**

- **Windows:** selecciona `skin.json`, la carpeta `poses` y `preview.png`. Haz clic
  derecho y elige **Enviar a → Carpeta comprimida (en zip)**.
  Si usas Windows 11, es **Comprimir en archivo ZIP**.
- **Linux:** en la carpeta del skin, ejecuta `zip -r ../mi-skin.zip skin.json poses preview.png`.

**Para probarlo:** abre **Ajustes → Workshop → Instalar desde un .zip…**, elige tu
archivo y pulsa **Usar**. Si algo está mal, Kaesar te dice exactamente qué.

---

## 7. Publicarlo en el Workshop

Cualquiera puede enviar su skin. Hace falta una **cuenta de GitHub**, que es gratis
(<https://github.com/signup>).

1. En el creador, pulsa **Publicar en el Workshop**. Se abren el formulario y la
   carpeta donde está tu `.zip`.
   También puedes ir a mano a **[Publicar un skin](https://github.com/Kaworuhanayama/kaesar-companion/issues/new?template=publicar-skin.yml)**.
2. Escribe el nombre y **arrastra tu `.zip`** al recuadro *Archivo del skin (.zip)*.
3. Marca las tres reglas y pulsa **Submit new issue** (Crear).
4. En un par de minutos, un bot comprueba el `.zip` con las mismas reglas que Kaesar
   y te responde en la misma página:
   - ✔ **Pasa las pruebas:** verás una ficha con los datos y una **hoja con todas tus
     poses** tal como se verán. Ahora lo revisa una persona.
   - ⚠ **Hay algo que arreglar:** te dice qué es. Arréglalo y **edita la incidencia**
     (los tres puntos ··· → *Edit*) para subir el `.zip` nuevo. El bot vuelve a
     mirarlo solo.
5. Si se aprueba, se publica solo y la incidencia se cierra con un 🎉. Desde ese
   momento sale en **Ajustes → Workshop → Ver catálogo** para todo el mundo.

**Publicar una versión nueva:** deja el **mismo `id`** y sube la **versión** (por
ejemplo de `1.0` a `1.1`). Después abre otra incidencia con el `.zip` nuevo. Solo la
cuenta de GitHub que publicó el skin puede actualizarlo. Quien lo tenga instalado
verá **Actualizar** en el catálogo.

**¿No tienes cuenta de GitHub?** Pásale el `.zip` a quien mantiene el proyecto y lo
envía por ti, con tu nombre de autor.

---

## 8. Mandárselo a tus amigos

No hace falta publicarlo para compartirlo:

- **Por Amigos:** en **Ajustes → Workshop**, pulsa **Enviar** junto a tu skin. Llega
  cifrado a tu grupo y a cada amigo le sale «Fulano te manda el skin X, ¿lo instalo?».
  Nunca se instala sin preguntar. También puedes decírselo a tu personaje: *«mándale mi
  skin a Juan»* o *«comparte el skin Atenea con todos»*.
- **A mano:** pásale el `.zip` como quieras (USB, WhatsApp, correo). Lo instala en
  **Instalar desde un .zip…**.

Por Amigos, el skin se queda unas horas en el servidor de mensajes. Si tu amigo no lo
recoge a tiempo, vuelve a enviárselo.

---

## 9. Reglas del Workshop

Al publicar un skin aceptas que:

1. **El dibujo es tuyo**, o tienes permiso de quien lo hizo.
2. **No es un personaje con derechos de otros:** anime, videojuegos, películas, series,
   cómics, marcas, mascotas de empresas… Aunque le cambies el color o el nombre.
3. **No tiene contenido sexual, violento, ofensivo ni de odio**, ni datos personales
   de nadie (caras de personas reales sin su permiso, nombres completos, direcciones…).
4. **La personalidad no intenta darle órdenes ni permisos a la IA** (ver el punto 5).
5. Se comparte **gratis**, para que cualquiera lo use y lo modifique para sí mismo.

Si algo no cumple las reglas, no se aprueba. Si ya estaba publicado, se retira del
catálogo.

---

## 10. Errores frecuentes

| Mensaje | Qué pasa y cómo arreglarlo |
|---|---|
| *Falta la pose principal poses/idle.png* | Las imágenes tienen que estar dentro de una carpeta llamada exactamente `poses`, y una tiene que llamarse `idle.png` (en minúsculas). |
| *Falta skin.json* | Tiene que estar en la raíz del `.zip`, o dentro de una única carpeta. Comprueba que no se llame `skin.json.txt`: en Windows, activa *Ver → Extensiones de nombre de archivo*. |
| *skin.json está mal escrito* | Hay un error de JSON: una coma de más o de menos, comillas tipográficas (“ ”) en vez de rectas (" ")… Pásalo por un validador como <https://jsonlint.com>. |
| *El «id» del skin debe ser corto, en minúsculas…* | Usa solo `a-z`, `0-9` y `-`. Ni espacios ni tildes. Por ejemplo: `atenea-de-ana`. |
| *El skin trae un archivo que no se permite: …* | Quita ese archivo del `.zip`. Solo valen `skin.json`, `preview.png` y `poses/<pose>.png`, con los nombres de la tabla. |
| *Hay una imagen que no es un PNG válido* | Esa imagen es un JPG o un WebP con la extensión cambiada. Expórtala de verdad como PNG. |
| *… mide 2048x2048; el máximo es 1024x1024* | Reduce las imágenes (mejor a 288 × 384). |
| *Ya hay un skin publicado con el id …* | Ese `id` ya es de otra persona. Elige otro, por ejemplo añadiéndole tu nombre. |
| *No encuentro el .zip* | El archivo no se adjuntó al formulario. Edita la incidencia y arrástralo al recuadro. |
| El personaje se ve estirado | Tus poses no son 3:4. Usa 288 × 384. |
| El personaje «salta» al hablar o al andar | Tus poses no son todas del mismo tamaño, o el personaje no está en el mismo sitio en todas. |
| Se ve como una mancha (estilo de puntos) | El dibujo necesita más contraste: luces claras y sombras oscuras. |

---

## 11. Para quien mantiene el repositorio

- Los skins enviados llegan como incidencias con la etiqueta **skin**. El bot
  (`tools/workshop_bot.py`, con `.github/workflows/workshop.yml`) les añade
  **skin-valido** o **skin-con-errores** y deja la hoja de poses en la rama
  `workshop-revision`, que nunca toca `main`.
- **Para aprobar** un skin, revisa la hoja de poses y la personalidad. Si todo está
  bien, ponle la etiqueta **aprobado**. El bot lo vuelve a comprobar, copia el `.zip` a
  `workshop/skins/`, lo añade a `workshop/index.json`, lo sube a `main` y cierra la
  incidencia. No hace falta publicar una versión de Kaesar: el catálogo se lee
  directamente de `main`.
- **Para rechazarlo**, cierra la incidencia con un comentario que diga qué regla no cumple.
- **Para retirar un skin publicado**, borra su entrada de `workshop/index.json` y sus dos
  archivos de `workshop/skins/`.
- Los skins oficiales (Marco Aurelio, Sócrates, Cleopatra, Leónidas, Hipatia, Nyra
  Hielo) los genera `tools/crear_skins_ejemplo.py`. Los bustos se esculpen con
  `tools/render_bust.py --estilo …`. Al volver a generarlos, los skins que ha publicado
  la gente se conservan en el catálogo.
