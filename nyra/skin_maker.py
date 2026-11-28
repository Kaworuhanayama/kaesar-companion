"""Creador de skins (lo usan las ventanas de Ajustes de Linux y de Windows).

Un skin se crea a partir de una «base»:
    kaesar          el busto de Kaesar, teñido con tus colores
    nyra            Nyra, con tu pelo, mechas y neón (dibujo a color)
    skin:<id>       un skin que ya tienes (para editarlo o hacer una variante)
    folder:dither   tus dibujos en gris, que se tiñen con el tramado de puntos
    folder:image    tus dibujos a color, tal cual
y se le añaden nombre, autor, descripción, personalidad y voz. El resultado es el
mismo .zip que se comparte en el Workshop (ver skins.py y workshop/MANUAL-SKINS.md).
"""

import io
import json
import os
import re
import shutil
import tempfile
import unicodedata
import urllib.parse
import zipfile

import cairo

import config as nyra_config
import skins
import sprite
import statue

POSE_ARGS = {"idle": {}, "blink": {"eyes": "blink"}, "happy": {"eyes": "happy", "mouth": "smile"},
             "talk": {"mouth": "open"}, "wave": {"arms": "wave", "eyes": "happy", "mouth": "smile"},
             "walk1": {"legs": "walk1"}, "walk2": {"legs": "walk2"},
             "dance1": {"arms": "up", "legs": "apart", "note": True},
             "dance2": {"arms": "out", "legs": "kick", "note": True}}
ANIMATION = ("idle", "blink", "idle", "happy", "talk", "idle", "dance1", "dance2", "wave")
STATUE_KEYS = (("light", "Claro"), ("dark", "Sombra"), ("accent", "Acento"))
NYRA_KEYS = (("hair1", "Pelo"), ("hair2", "Mechas"), ("neon", "Neón"))
KAESAR_POSES = statue.ASSETS


def bases():
    """Opciones para «Partir de»: (etiqueta, clave)."""
    out = [("El busto de Kaesar", "kaesar"), ("Nyra, con tus colores", "nyra")]
    for s in skins.installed():
        out.append((("Busto de " if s["style"] == "dither" else "Dibujo de ") + s["name"], "skin:" + s["id"]))
    out += [("Mis dibujos en gris (se tiñen con puntos)", "folder:dither"), ("Mis dibujos a color", "folder:image")]
    return out


def _skin(base):
    return skins.get(base[5:]) if base.startswith("skin:") else None


def style_of(base):
    if base == "kaesar":
        return "dither"
    if base == "nyra":
        return "image"
    if base.startswith("folder:"):
        return "image" if base == "folder:image" else "dither"
    s = _skin(base)
    return s["style"] if s else "dither"


def needs_folder(base):
    return base.startswith("folder:")


def color_keys(base):
    """Qué colores se pueden elegir con esta base ((clave, etiqueta)…), o () si el dibujo ya trae los suyos."""
    if base == "nyra":
        return NYRA_KEYS
    return STATUE_KEYS if style_of(base) == "dither" else ()


def default_colors(base):
    if base == "nyra":
        return dict(nyra_config.DEFAULT_COLORS)
    s = _skin(base)
    if s and s["style"] == "dither":
        return dict(s["colors"])
    return dict(nyra_config.DEFAULT_STATUE_COLORS)


def _darken(hex_color, k=0.16):
    r, g, b = sprite.hex_to_rgb(hex_color)
    return sprite.rgb_to_hex((r * k, g * k, b * k))


def theme_colors(base, colors):
    """Los colores que guarda el skin (burbuja, acento y tramado)."""
    colors = colors or {}
    if base == "nyra":
        c = dict(nyra_config.DEFAULT_COLORS, **colors)
        return {"light": c["hair1"], "dark": _darken(c["hair2"]), "accent": c["neon"]}
    if style_of(base) == "dither":
        return dict(default_colors(base), **{k: v for k, v in colors.items() if k in ("light", "dark", "accent")})
    s = _skin(base)
    return dict(s["colors"]) if s else dict(nyra_config.DEFAULT_STATUE_COLORS)


def _png(surface):
    buf = io.BytesIO()
    surface.write_to_png(buf)
    return buf.getvalue()


def pose_files(base, folder="", colors=None, restore=None):
    """Las poses de la base, como {nombre: bytes PNG}. Lanza skins.SkinError si falta algo."""
    files = {}
    if base == "nyra":
        k = 6
        try:
            sprite.set_colors(colors)
            for pose, args in POSE_ARGS.items():
                surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, sprite.W * k, sprite.H * k)
                sprite.render(cairo.Context(surf), sprite.build(**args), k, 0, 0, 1, effects=False)
                files[pose] = _png(surf)
        finally:
            sprite.set_colors(restore)           # Nyra en pantalla vuelve a sus colores
        return files
    if base == "kaesar":
        src = KAESAR_POSES
    elif base.startswith("skin:"):
        s = _skin(base)
        if not s:
            raise skins.SkinError("Ese skin ya no está instalado.")
        src = os.path.join(s["folder"], "poses")
    else:
        src = folder
        if not src:
            raise skins.SkinError("Elige la carpeta con tus dibujos.")
    for pose in skins.POSES:
        path = os.path.join(src, pose + ".png")
        if os.path.isfile(path):
            with open(path, "rb") as f:
                data = f.read(skins.MAX_PNG + 1)
            if len(data) > skins.MAX_PNG:
                raise skins.SkinError(f"{pose}.png pesa más de 3 MB.")
            w, h = skins._png_size(data)
            if not (0 < w <= skins.MAX_SIDE and 0 < h <= skins.MAX_SIDE):
                raise skins.SkinError(f"{pose}.png mide {w}x{h}; el máximo es {skins.MAX_SIDE}x{skins.MAX_SIDE}.")
            files[pose] = data
    if "idle" not in files:
        raise skins.SkinError("En esa carpeta falta idle.png (la pose principal).")
    return files


class Preview:
    """Dibuja el skin que estás creando, con sus poses de verdad."""

    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="kaesar-creador-")
        self.key = None
        self.renderer = None
        self.error = ""

    def update(self, base, folder="", colors=None, restore=None):
        key = (base, folder, json.dumps(colors or {}, sort_keys=True), _folder_stamp(base, folder))
        if key == self.key:
            return
        self.key = key
        self.error = ""
        try:
            files = pose_files(base, folder, colors, restore)
        except (skins.SkinError, OSError) as e:
            self.renderer, self.error = None, str(e)
            return
        shutil.rmtree(self.tmp, ignore_errors=True)
        os.makedirs(self.tmp)
        for pose, data in files.items():
            with open(os.path.join(self.tmp, pose + ".png"), "wb") as f:
                f.write(data)
        if style_of(base) == "dither":
            self.renderer = statue.StatueSet(self.tmp)
            self.renderer.set_colors(theme_colors(base, colors))
        else:
            self.renderer = sprite.SpriteSet(self.tmp)

    def draw(self, ctx, width, height, pose="idle", background=None):
        if background:
            ctx.set_source_rgb(*sprite.hex_to_rgb(background))
            ctx.paint()
        if not self.renderer or not self.renderer.ok():
            return False
        scale = max(1, int(min(width / sprite.W, height / sprite.H)))
        ox, oy = (width - sprite.W * scale) / 2, height - sprite.H * scale
        args = sprite.build(**POSE_ARGS.get(pose, {}))
        if isinstance(self.renderer, statue.StatueSet):
            self.renderer.render(ctx, args, scale, ox, oy, effects=False, t=0)
        else:
            self.renderer.render(ctx, args, scale, ox, oy)
        return True

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def _folder_stamp(base, folder):
    if not needs_folder(base) or not folder or not os.path.isdir(folder):
        return 0
    return sum(os.path.getmtime(os.path.join(folder, n)) for n in os.listdir(folder) if n.endswith(".png"))


def slug(text):
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:40].strip("-")


def next_version(skin_id, current="", meta=None, files=None):
    """Si ya tienes un skin con ese id y has cambiado algo, la versión sube (1.0 → 1.1),
    para que el catálogo y tus amigos noten el cambio. Sin cambios, se queda igual."""
    old = skins.get(skin_id)
    if not old:
        return current or "1.0"
    if meta is not None and files is not None and not _changed(old, meta, files):
        return old["version"]
    m = re.fullmatch(r"(\d+)\.(\d+)", old["version"])
    return f"{m.group(1)}.{int(m.group(2)) + 1}" if m else "1.1"


def _changed(old, meta, files):
    keys = ("name", "author", "description", "style", "colors", "character")
    if any(old.get(k) != meta.get(k) for k in keys):
        return True
    for pose in skins.POSES:
        path = os.path.join(old["folder"], "poses", pose + ".png")
        mine = files.get(pose)
        if os.path.isfile(path) != (mine is not None):
            return True
        if mine is not None:
            with open(path, "rb") as f:
                if f.read() != mine:
                    return True
    return False


def make(fields, base, folder="", colors=None, restore=None):
    """Crea el skin. fields: name, author, description, personality, voice, male, (id), (version).
    Devuelve (meta, bytes del .zip), ya comprobado con las mismas reglas que el Workshop."""
    name = (fields.get("name") or "").strip()
    if not name:
        raise skins.SkinError("Ponle un nombre a tu personaje.")
    skin_id = fields.get("id") or slug(name) or "mi-skin"
    if len(skin_id) < 2:
        skin_id = (skin_id + "-skin")[:40]
    files = pose_files(base, folder, colors, restore)
    meta = skins.normalize_meta({
        "format": 1, "id": skin_id, "name": name, "author": fields.get("author") or "",
        "version": fields.get("version") or "1.0",
        "description": fields.get("description") or "", "style": style_of(base),
        "colors": theme_colors(base, colors),
        "character": {"male": bool(fields.get("male", True)), "voice": fields.get("voice") or "",
                      "personality": fields.get("personality") or ""}})
    meta["version"] = next_version(skin_id, meta["version"], meta, files)
    prev = Preview()
    try:
        prev.update(base, folder, colors, restore)
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, sprite.W * 3, sprite.H * 3)
        prev.draw(cairo.Context(surf), sprite.W * 3, sprite.H * 3, "idle", background="#14100e")
        preview = _png(surf)
    finally:
        prev.close()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("skin.json", json.dumps(meta, ensure_ascii=False, indent=1))
        for pose, data in files.items():
            z.writestr(f"poses/{pose}.png", data)
        z.writestr("preview.png", preview)
    blob = buf.getvalue()
    skins.read_zip(blob)
    return meta, blob


def save_zip(meta, blob, folder=None):
    """Guarda el .zip en Descargas (o donde digas). Devuelve la ruta."""
    path = os.path.join(folder or skins.downloads_dir(), f"skin-{meta['id']}.zip")
    with open(path, "wb") as f:
        f.write(blob)
    return path


def fields_of(skin_id):
    """Los datos de un skin instalado, para editarlo en el creador."""
    s = skins.get(skin_id)
    if not s:
        return None
    return {"id": s["id"], "name": s["name"], "author": s["author"], "version": s["version"],
            "description": s["description"], "personality": s["character"]["personality"],
            "voice": s["character"]["voice"], "male": s["character"]["male"], "base": "skin:" + s["id"],
            "colors": dict(s["colors"]) if s["style"] == "dither" else {}}


def publish_url(repo, meta):
    """Formulario de GitHub para enviar el skin al Workshop (con el nombre ya puesto)."""
    query = urllib.parse.urlencode({"template": "publicar-skin.yml", "title": f"[Skin] {meta['name']}",
                                    "nombre": meta["name"]})
    return f"https://github.com/{repo}/issues/new?{query}"
