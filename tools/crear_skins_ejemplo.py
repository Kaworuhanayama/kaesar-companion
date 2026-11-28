#!/usr/bin/env python3
"""Genera los skins de ejemplo del workshop (workshop/skins/*.zip + vista previa) y workshop/index.json.

Uso:  python3 tools/crear_skins_ejemplo.py
Tambien es un ejemplo de como se hace un skin: una carpeta con poses PNG y un skin.json.
"""

import json
import os
import shutil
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
    for meta, maker in ((MARCO, make_marco), (HIELO, make_hielo)):
        folder = tempfile.mkdtemp()
        maker(folder)
        out = os.path.join(OUT, meta["id"] + ".zip")
        skins.export(folder, meta, out)
        shutil.copy(os.path.join(folder, "preview.png"), os.path.join(OUT, meta["id"] + ".png"))
        index.append({"id": meta["id"], "name": meta["name"], "author": meta["author"], "version": meta["version"],
                      "description": meta["description"], "zip": f"workshop/skins/{meta['id']}.zip",
                      "preview": f"workshop/skins/{meta['id']}.png"})
        shutil.rmtree(folder)
        print("creado", out)
    with open(os.path.join(ROOT, "workshop", "index.json"), "w", encoding="utf-8") as f:
        json.dump({"format": 1, "skins": index}, f, ensure_ascii=False, indent=1)
    print("catálogo: workshop/index.json")


if __name__ == "__main__":
    main()
