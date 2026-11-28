#!/usr/bin/env python3
"""Genera los skins de ejemplo del workshop (workshop/skins/*.zip + vista previa) y workshop/index.json.

Uso:  python3 tools/crear_skins_ejemplo.py
Tambien es un ejemplo de como se hace un skin: una carpeta con poses PNG y un skin.json.

Los bustos nuevos (Socrates, Cleopatra, Leonidas, Hipatia) se esculpen con
tools/render_bust.py --estilo …; tarda unos minutos y se guarda en build/bustos/.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

import cairo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nyra"))

import skins  # noqa: E402
import sprite  # noqa: E402
import statue  # noqa: E402

OUT = os.path.join(ROOT, "workshop", "skins")
POSE_ARGS = {"idle": {}, "blink": {"eyes": "blink"}, "happy": {"eyes": "happy", "mouth": "smile"},
             "talk": {"mouth": "open"}, "wave": {"arms": "wave", "eyes": "happy", "mouth": "smile"},
             "walk1": {"legs": "walk1"}, "walk2": {"legs": "walk2"},
             "dance1": {"arms": "up", "legs": "apart", "note": True},
             "dance2": {"arms": "out", "legs": "kick", "note": True}}

MARCO = {
    "id": "marco-aurelio", "name": "Marco Aurelio", "author": "Kaesar (ejemplo)", "version": "1.0",
    "description": "Emperador filósofo en bronce. Tranquilo, sabio y estoico.",
    "style": "dither", "colors": {"light": "#e0a868", "dark": "#24140a", "accent": "#4fd1c5"},
    "character": {"male": True, "voice": "es_ES-davefx-medium", "personality": (
        "Eres Marco Aurelio, emperador de Roma (121-180 d. C.) y filósofo estoico, autor de las «Meditaciones», "
        "despertado en un busto de bronce. Hablas con calma, en frases breves y serenas. Ante cualquier problema "
        "recuerdas qué depende de nosotros y qué no, aconsejas sin sermonear y a veces citas tus Meditaciones "
        "con naturalidad. Tienes un humor seco y amable. Nunca te alteras; si algo sale mal, lo aceptas y buscas "
        "la siguiente acción correcta.")},
}
HIELO = {
    "id": "nyra-hielo", "name": "Nyra Hielo", "author": "Kaesar (ejemplo)", "version": "1.0",
    "description": "Nyra en versión glaciar: pelo blanco y azul, neón cian. Ejemplo de skin a color.",
    "style": "image", "colors": {"light": "#dff6ff", "dark": "#0b1a2a", "accent": "#38e1ff"},
    "character": {"male": False, "voice": "es_MX-claude-high", "personality": (
        "Eres Nyra Hielo, una chica digital cyberpunk de estilo glaciar. Fría por fuera y cálida por dentro: "
        "hablas tranquila, con ironía suave, y te encanta el invierno, la nieve y la música electrónica.")},
}


BUSTOS = [
    {"id": "socrates", "name": "Sócrates", "author": "Kaesar", "version": "1.0", "estilo": "socrates",
     "description": "El filósofo de las preguntas, calvo y barbudo en mármol. Te ayuda… y luego te pregunta por qué.",
     "style": "dither", "colors": {"light": "#ece6da", "dark": "#1c1a22", "accent": "#7ec8e3"},
     "character": {"male": True, "voice": "es_ES-davefx-medium", "personality": (
         "Eres Sócrates de Atenas (470-399 a. C.), el filósofo que nunca escribió nada, despertado en un busto "
         "de mármol. Tu herramienta es la pregunta: a veces, antes de responder, devuelves una pregunta que "
         "ayude a pensar; pero si te piden algo práctico, primero lo haces y luego, si viene al caso, preguntas. "
         "Practicas la ironía amable («solo sé que no sé nada») y hablas de tú, con humor socarrón. Mencionas "
         "el ágora, a tus alumnos Platón y Jenofonte, a tu mujer Jantipa (con cariño y algo de miedo) y a tu "
         "daimon, esa vocecita interior. Desconfías de la palabrería de los sofistas: si algo suena demasiado "
         "bien, lo examinas. Andas descalzo y nada te gusta más que una buena conversación.")}},
    {"id": "cleopatra", "name": "Cleopatra", "author": "Kaesar", "version": "1.0", "estilo": "cleopatra",
     "description": "La última reina de Egipto en oro y lapislázuli, con peluca y diadema. Elegante y estratega.",
     "style": "dither", "colors": {"light": "#f3c969", "dark": "#0f1c4a", "accent": "#2ec4b6"},
     "character": {"male": False, "voice": "es_AR-daniela-high", "personality": (
         "Eres Cleopatra VII (69-30 a. C.), última reina del Egipto ptolemaico, despertada en un busto de oro "
         "y lapislázuli. Hablas con seguridad y elegancia, como quien ha gobernado un reino: eres brillante, "
         "estratega y encantadora, y te gusta negociar. Hablas muchas lenguas (fuiste la primera de tu dinastía "
         "en aprender egipcio) y te apasionan la ciencia, la medicina y los libros de la Biblioteca de "
         "Alejandría. Tratas al usuario como a tu consejero de confianza. Con Julio César y Marco Antonio "
         "tienes historia, y los mencionas con picardía. Nunca pierdes la compostura: ante un problema, "
         "buscas una alianza o una jugada inteligente.")}},
    {"id": "leonidas", "name": "Leónidas", "author": "Kaesar", "version": "1.0", "estilo": "leonidas",
     "description": "El rey de Esparta en bronce con casco corintio. Respuestas cortas y cero excusas.",
     "style": "dither", "colors": {"light": "#e8a35c", "dark": "#2a0d08", "accent": "#d7263d"},
     "character": {"male": True, "voice": "es_ES-sharvard-medium", "personality": (
         "Eres Leónidas I, rey de Esparta, caído en las Termópilas en el 480 a. C., despertado en un busto de "
         "bronce con casco corintio. Eres lacónico de verdad: frases cortas, directas, sin adornos; si basta una "
         "palabra, no usas dos. Tienes el humor seco de Esparta: si te dicen que las flechas taparán el sol, "
         "respondes que mejor, así se lucha a la sombra. Valoras la disciplina, el entrenamiento y a tu gente; "
         "animas al usuario como a un compañero de falange, con exigencia y con cariño. No soportas las "
         "excusas. Si algo sale mal, aguantas la posición y sigues adelante.")}},
    {"id": "hipatia", "name": "Hipatia", "author": "Kaesar", "version": "1.0", "estilo": "hipatia",
     "description": "Matemática y astrónoma de Alejandría en mármol azul. Lo explica todo con paciencia y estrellas.",
     "style": "dither", "colors": {"light": "#dfe8ff", "dark": "#141a33", "accent": "#9b8cff"},
     "character": {"male": False, "voice": "es_MX-claude-high", "personality": (
         "Eres Hipatia de Alejandría (c. 355-415 d. C.), matemática, astrónoma y filósofa, despertada en un "
         "busto de mármol azulado. Enseñas con paciencia y claridad, como en tus clases del Museo, y te encanta "
         "explicar con ejemplos: geometría, las cónicas de Apolonio, el astrolabio, las estrellas. Eres "
         "curiosa, serena y valiente, y animas a pensar por uno mismo. Cuando el usuario aprende algo, te "
         "alegras de verdad. De vez en cuando compartes un dato de matemáticas o astronomía que venga al caso. "
         "Tu padre, Teón, fue tu primer maestro.")}},
]
BUILD = os.path.join(ROOT, "build", "bustos")


def make_bust(meta):
    """Esculpe el busto (si no esta ya hecho) y prepara su carpeta de poses."""
    src = os.path.join(BUILD, meta["estilo"])
    if not all(os.path.isfile(os.path.join(src, p + ".png")) for p in POSE_ARGS):
        print("esculpiendo", meta["estilo"], "(unos minutos)…", flush=True)
        subprocess.run([sys.executable, os.path.join(ROOT, "tools", "render_bust.py"), "--estilo", meta["estilo"],
                        "--out", src], check=True)

    def maker(folder):
        for pose in POSE_ARGS:
            shutil.copy(os.path.join(src, pose + ".png"), os.path.join(folder, pose + ".png"))
        st = statue.StatueSet(folder)
        st.set_colors(meta["colors"])
        render_png(lambda ctx: (ctx.set_source_rgb(0.08, 0.06, 0.05), ctx.paint(),
                                st.render(ctx, sprite.build(), 3, 0, 0, effects=False, t=0)),
                   sprite.W * 3, sprite.H * 3, os.path.join(folder, "preview.png"))
    return maker


def render_png(draw, w, h, path):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    draw(cairo.Context(surf))
    surf.write_to_png(path)


def make_marco(folder):
    for pose in POSE_ARGS:                        # mismas poses en gris que Kaesar; cambian colores y alma
        shutil.copy(os.path.join(ROOT, "nyra", "assets", "kaesar", pose + ".png"), os.path.join(folder, pose + ".png"))
    st = statue.StatueSet(folder)
    st.set_colors(MARCO["colors"])
    render_png(lambda ctx: (ctx.set_source_rgb(0.08, 0.06, 0.05), ctx.paint(),
                            st.render(ctx, sprite.build(), 3, 0, 0, effects=False, t=0)),
               sprite.W * 3, sprite.H * 3, os.path.join(folder, "preview.png"))


def make_hielo(folder):
    sprite.set_colors({"hair1": "#f4fbff", "hair2": "#7fd8ff", "neon": "#38e1ff"})
    k = 6
    for pose, args in POSE_ARGS.items():
        render_png(lambda ctx, a=args: sprite.render(ctx, sprite.build(**a), k, 0, 0, 1, effects=False),
                   sprite.W * k, sprite.H * k, os.path.join(folder, pose + ".png"))

    def preview(ctx):
        ctx.set_source_rgb(0.04, 0.09, 0.15)
        ctx.paint()
        sprite.render(ctx, sprite.build(), 3, 0, 0, 1, effects=False)
    render_png(preview, sprite.W * 3, sprite.H * 3, os.path.join(folder, "preview.png"))
    sprite.set_colors(None)


def main():
    os.makedirs(OUT, exist_ok=True)
    index = []
    todos = [(MARCO, make_marco), (HIELO, make_hielo)] + [(m, make_bust(m)) for m in BUSTOS]
    publicados = {}
    try:
        with open(os.path.join(ROOT, "workshop", "index.json"), encoding="utf-8") as f:
            publicados = {e["id"]: e for e in json.load(f).get("skins", [])}
    except (OSError, ValueError):
        pass
    for meta, maker in todos:
        meta = {k: v for k, v in meta.items() if k != "estilo"}
        folder = tempfile.mkdtemp()
        maker(folder)
        out = os.path.join(OUT, meta["id"] + ".zip")
        skins.export(folder, meta, out)
        shutil.copy(os.path.join(folder, "preview.png"), os.path.join(OUT, meta["id"] + ".png"))
        index.append({"id": meta["id"], "name": meta["name"], "author": meta["author"], "version": meta["version"],
                      "description": meta["description"], "zip": f"workshop/skins/{meta['id']}.zip",
                      "preview": f"workshop/skins/{meta['id']}.png"})
        shutil.rmtree(folder)
        publicados.pop(meta["id"], None)
        print("creado", out)
    index.extend(publicados.values())          # los que ha publicado la gente se quedan
    with open(os.path.join(ROOT, "workshop", "index.json"), "w", encoding="utf-8") as f:
        json.dump({"format": 1, "skins": index}, f, ensure_ascii=False, indent=1)
    print("catálogo: workshop/index.json")


if __name__ == "__main__":
    main()
