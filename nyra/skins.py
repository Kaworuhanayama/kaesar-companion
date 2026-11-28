"""Workshop: skins (aspecto + personalidad) que se comparten como un archivo .zip.

Formato de un skin (.zip):
    skin.json            datos del skin (ver abajo)
    poses/idle.png       obligatoria; opcionales: blink, happy, talk, wave, walk1, walk2, dance1, dance2
    preview.png          opcional, para el catalogo

skin.json:
    {"format": 1, "id": "marco-aurelio", "name": "Marco Aurelio", "author": "Santi", "version": "1.0",
     "description": "…", "style": "dither" | "image",
     "colors": {"light": "#d9a066", "dark": "#24140a", "accent": "#4fd1c5"},
     "character": {"male": true, "voice": "es_MX-ald-medium", "personality": "…"}}

style «dither»: poses en escala de grises que se dibujan con el tramado de puntos de
Kaesar en los colores del skin. style «image»: PNG a color, tal cual.

Seguridad: un skin son DATOS, nunca codigo. Solo se aceptan skin.json y PNG
(comprobados por dentro), con limites de tamaño, y la personalidad del skin se le
pasa a la IA como «estilo del personaje», nunca como ordenes ni permisos.
El catalogo vive en el repositorio del proyecto: workshop/index.json.
"""

import io
import json
import os
import re
import shutil
import struct
import urllib.request
import zipfile

import config as nyra_config

SKINS_DIR = os.path.join(nyra_config.DATA_DIR, "skins")
# Las mismas que sprite.POSE_FILES (aqui sin importar la parte grafica, para validar en cualquier sitio)
POSES = ("idle", "blink", "happy", "talk", "wave", "walk1", "walk2", "dance1", "dance2")
MAX_ZIP = 15 * 1024 * 1024
MAX_PNG = 3 * 1024 * 1024
MAX_SIDE = 1024
MAX_PERSONALITY = 1500
INDEX_URL = "https://raw.githubusercontent.com/{repo}/main/workshop/index.json"
RAW_URL = "https://raw.githubusercontent.com/{repo}/main/{path}"
VOICES_OK = re.compile(r"^[a-z]{2}_[A-Z]{2}-[\w-]+$")


class SkinError(Exception):
    pass


def _png_size(data):
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise SkinError("Hay una imagen que no es un PNG válido.")
    return struct.unpack(">II", data[16:24])


def _clean(text, limit):
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(text or "")).strip()[:limit]


def _color(value, fallback):
    return value if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) else fallback


def normalize_meta(raw):
    """Valida y limpia skin.json. Devuelve el dict limpio o lanza SkinError."""
    if not isinstance(raw, dict) or raw.get("format", 1) != 1:
        raise SkinError("skin.json no tiene el formato esperado.")
    skin_id = str(raw.get("id") or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,39}", skin_id):
        raise SkinError("El «id» del skin debe ser corto, en minúsculas y sin espacios (p. ej. «marco-aurelio»).")
    name = _clean(raw.get("name"), 30)
    if not name:
        raise SkinError("El skin no tiene nombre.")
    char = raw.get("character") if isinstance(raw.get("character"), dict) else {}
    defaults = nyra_config.DEFAULT_STATUE_COLORS
    colors = raw.get("colors") if isinstance(raw.get("colors"), dict) else {}
    voice = str(char.get("voice") or "")
    return {
        "format": 1, "id": skin_id, "name": name, "author": _clean(raw.get("author"), 40) or "anónimo",
        "version": _clean(raw.get("version"), 12) or "1.0", "description": _clean(raw.get("description"), 300),
        "style": "image" if raw.get("style") == "image" else "dither",
        "colors": {k: _color(colors.get(k), defaults[k]) for k in ("light", "dark", "accent")},
        "character": {"male": bool(char.get("male", True)),
                      "voice": voice if VOICES_OK.match(voice) else "",
                      "personality": _clean(char.get("personality"), MAX_PERSONALITY)},
    }


def read_zip(blob):
    """Comprueba un .zip de skin. Devuelve (meta, {ruta: bytes}) o lanza SkinError."""
    if len(blob) > MAX_ZIP:
        raise SkinError("El skin pesa demasiado (máximo 15 MB).")
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise SkinError("Ese archivo no es un .zip válido.")
    files = {}
    with z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        if len(names) > 40:
            raise SkinError("El skin tiene demasiados archivos.")
        prefix = ""
        if "skin.json" not in names:                   # admitir una carpeta envolvente
            tops = {n.split("/")[0] for n in names}
            if len(tops) == 1 and f"{next(iter(tops))}/skin.json" in names:
                prefix = next(iter(tops)) + "/"
        for name in names:
            rel = name[len(prefix):] if name.startswith(prefix) else name
            if rel.startswith("__MACOSX/") or os.path.basename(rel).startswith("."):
                continue
            allowed = rel in ("skin.json", "preview.png") or (
                rel.startswith("poses/") and rel[6:-4] in POSES and rel.endswith(".png"))
            if not allowed:
                raise SkinError(f"El skin trae un archivo que no se permite: {rel}")
            info = z.getinfo(name)
            if info.file_size > (64 * 1024 if rel == "skin.json" else MAX_PNG):
                raise SkinError(f"{rel} es demasiado grande.")
            data = z.read(name)
            if rel.endswith(".png"):
                w, h = _png_size(data)
                if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE):
                    raise SkinError(f"{rel} mide {w}x{h}; el máximo es {MAX_SIDE}x{MAX_SIDE}.")
            files[rel] = data
    if "skin.json" not in files:
        raise SkinError("Falta skin.json.")
    if "poses/idle.png" not in files:
        raise SkinError("Falta la pose principal poses/idle.png.")
    try:
        meta = normalize_meta(json.loads(files["skin.json"].decode("utf-8")))
    except ValueError:
        raise SkinError("skin.json está mal escrito.")
    return meta, files


def install_zip(blob):
    """Instala (o actualiza) un skin desde los bytes de su .zip. Devuelve su meta."""
    meta, files = read_zip(blob)
    target = os.path.join(SKINS_DIR, meta["id"])
    tmp = target + ".nuevo"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(os.path.join(tmp, "poses"), exist_ok=True)
    for rel, data in files.items():
        if rel == "skin.json":
            data = json.dumps(meta, ensure_ascii=False, indent=1).encode("utf-8")
        with open(os.path.join(tmp, *rel.split("/")), "wb") as f:
            f.write(data)
    shutil.rmtree(target, ignore_errors=True)
    os.replace(tmp, target)
    _cache.clear()
    return meta


def install_file(path):
    with open(path, "rb") as f:
        return install_zip(f.read(MAX_ZIP + 1))


def remove(skin_id):
    shutil.rmtree(os.path.join(SKINS_DIR, skin_id), ignore_errors=True)
    _cache.clear()


_cache = {}


def installed():
    """Skins instalados: lista de meta (con «folder»)."""
    if "list" not in _cache:
        found = []
        if os.path.isdir(SKINS_DIR):
            for name in sorted(os.listdir(SKINS_DIR)):
                folder = os.path.join(SKINS_DIR, name)
                try:
                    with open(os.path.join(folder, "skin.json"), encoding="utf-8") as f:
                        meta = normalize_meta(json.load(f))
                except (OSError, ValueError, SkinError):
                    continue
                if os.path.isfile(os.path.join(folder, "poses", "idle.png")):
                    found.append(dict(meta, folder=folder))
        _cache["list"] = found
    return _cache["list"]


def get(skin_id):
    return next((s for s in installed() if s["id"] == skin_id), None)


def avatar_choices():
    """Opciones del selector «Personaje»: los de serie y los skins instalados."""
    out = [(v["label"], k) for k, v in nyra_config.AVATARS.items()]
    for s in installed():
        out.append((f"{s['name']} · skin de {s['author']}", "skin:" + s["id"]))
    return out


def avatar_info(skin_id):
    s = get(skin_id)
    if not s:
        return None
    return {"label": s["name"], "name": s["name"], "male": s["character"]["male"],
            "voice": s["character"]["voice"] or ("es_MX-ald-medium" if s["character"]["male"]
                                                 else "es_MX-claude-high"),
            "skin": s}


# ---------------------------------------------------------------- catalogo del workshop
def catalog(repo, timeout=15):
    """Lista de skins publicados en el repositorio (workshop/index.json)."""
    req = urllib.request.Request(INDEX_URL.format(repo=repo), headers={"User-Agent": "Kaesar"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read(512 * 1024).decode("utf-8"))
    items = []
    for raw in data.get("skins", [])[:200]:
        if not isinstance(raw, dict) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,39}", str(raw.get("id", ""))):
            continue
        items.append({"id": raw["id"], "name": _clean(raw.get("name"), 30) or raw["id"],
                      "author": _clean(raw.get("author"), 40), "description": _clean(raw.get("description"), 300),
                      "version": _clean(raw.get("version"), 12), "zip": _url(repo, raw.get("zip")),
                      "preview": _url(repo, raw.get("preview"))})
    return items


def _url(repo, value):
    value = str(value or "")
    if value.startswith("https://"):
        return value
    if value and not value.startswith(("/", "..")) and ".." not in value:
        return RAW_URL.format(repo=repo, path=value)
    return ""


def download(url, limit=MAX_ZIP):
    req = urllib.request.Request(url, headers={"User-Agent": "Kaesar"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise SkinError("La descarga es demasiado grande.")
    return data


# ---------------------------------------------------------------- crear un skin
def export(folder, meta, out_path):
    """Crea un .zip de skin con los PNG de una carpeta (idle.png, talk.png…). Devuelve la ruta."""
    meta = normalize_meta(meta)
    poses = {p: os.path.join(folder, p + ".png") for p in POSES if os.path.isfile(os.path.join(folder, p + ".png"))}
    if "idle" not in poses:
        raise SkinError("En esa carpeta falta idle.png (la pose principal).")
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("skin.json", json.dumps(meta, ensure_ascii=False, indent=1))
        for pose, path in poses.items():
            with open(path, "rb") as f:
                data = f.read()
            _png_size(data)
            z.writestr(f"poses/{pose}.png", data)
        if os.path.isfile(os.path.join(folder, "preview.png")):
            z.write(os.path.join(folder, "preview.png"), "preview.png")
    with open(out_path, "rb") as f:
        read_zip(f.read())                               # el .zip creado debe pasar sus propias pruebas
    return out_path


def pack(skin_id):
    """Los bytes del .zip de un skin instalado (para enviarlo o publicarlo)."""
    s = get(skin_id)
    if not s:
        raise SkinError("Ese skin no está instalado.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        meta = {k: v for k, v in s.items() if k != "folder"}
        z.writestr("skin.json", json.dumps(meta, ensure_ascii=False, indent=1))
        for pose in POSES:
            path = os.path.join(s["folder"], "poses", pose + ".png")
            if os.path.isfile(path):
                z.write(path, f"poses/{pose}.png")
        if os.path.isfile(os.path.join(s["folder"], "preview.png")):
            z.write(os.path.join(s["folder"], "preview.png"), "preview.png")
    blob = buf.getvalue()
    read_zip(blob)
    return blob


def downloads_dir():
    for name in ("Descargas", "Downloads"):
        path = os.path.join(os.path.expanduser("~"), name)
        if os.path.isdir(path):
            return path
    return os.path.expanduser("~")
