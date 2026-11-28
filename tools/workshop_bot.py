#!/usr/bin/env python3
"""Bot del Workshop: revisa y publica los skins que la gente envia al repositorio.

Lo ejecuta GitHub Actions (.github/workflows/workshop.yml) cuando alguien abre una
incidencia con el formulario «Publicar un skin»:

    revisar   comprueba el .zip adjunto con las mismas reglas que Kaesar, hace una
              hoja con todas las poses (para que el mantenedor vea el skin sin
              descargarlo) y responde en la incidencia.
    publicar  cuando un mantenedor le pone la etiqueta «aprobado», vuelve a
              comprobarlo, lo copia a workshop/skins/, lo añade a workshop/index.json,
              lo sube a main y cierra la incidencia.

Nunca ejecuta nada de lo que trae el skin: solo lee el .zip, el JSON y los PNG.
Uso local (pruebas): GITHUB_EVENT_PATH=evento.json GITHUB_REPOSITORY=yo/repo GITHUB_TOKEN=… \\
                     python tools/workshop_bot.py revisar|publicar
"""

import io
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nyra"))

import skins  # noqa: E402  (solo la parte de validar; no necesita graficos)

API = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
REPO = os.environ.get("GITHUB_REPOSITORY", "")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
MARK = "<!-- kaesar-workshop -->"
REVIEW_BRANCH = "workshop-revision"
MANUAL = "workshop/MANUAL-SKINS.md"
ZIP_URL = re.compile(r"https://(?:github\.com/(?:user-attachments/files|[\w.-]+/[\w.-]+/files)/\d+/[^\s)\]\"'<>]+?\.zip"
                     r"|private-user-images\.githubusercontent\.com/[^\s)\]\"'<>]+?\.zip[^\s)\]\"'<>]*)", re.I)
LABELS = {"skin": ("5319e7", "Skin enviado al Workshop"),
          "skin-valido": ("0e8a16", "El skin pasa las pruebas; falta la revisión"),
          "skin-con-errores": ("d93f0b", "El skin tiene algo que arreglar"),
          "aprobado": ("1d76db", "Un mantenedor lo aprueba: se publica solo"),
          "publicado": ("6f42c1", "Ya está en el catálogo del Workshop")}


# ---------------------------------------------------------------- GitHub
def gh(method, path, data=None):
    req = urllib.request.Request(f"{API}{path}", method=method,
                                 data=None if data is None else json.dumps(data).encode("utf-8"),
                                 headers={"Authorization": f"Bearer {TOKEN}", "User-Agent": "kaesar-workshop",
                                          "Accept": "application/vnd.github+json",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read()
            return json.loads(body) if body else None
    except urllib.error.HTTPError as e:
        if e.code in (404, 422):                    # etiqueta que ya existe / que no estaba puesta
            return None
        raise


def ensure_labels():
    for name, (color, desc) in LABELS.items():
        gh("POST", f"/repos/{REPO}/labels", {"name": name, "color": color, "description": desc})


def set_labels(number, add=(), remove=()):
    if add:
        gh("POST", f"/repos/{REPO}/issues/{number}/labels", {"labels": list(add)})
    for name in remove:
        gh("DELETE", f"/repos/{REPO}/issues/{number}/labels/{urllib.request.quote(name)}")


def reply(number, text):
    """Una sola respuesta del bot por incidencia: si ya existe, se actualiza."""
    body = MARK + "\n" + text
    for c in gh("GET", f"/repos/{REPO}/issues/{number}/comments?per_page=100") or []:
        if MARK in (c.get("body") or ""):
            gh("PATCH", f"/repos/{REPO}/issues/comments/{c['id']}", {"body": body})
            return
    gh("POST", f"/repos/{REPO}/issues/{number}/comments", {"body": body})


def git(*args):
    subprocess.run(["git", *args], cwd=ROOT, check=True)


# ---------------------------------------------------------------- el skin
def find_zip(body):
    found = ZIP_URL.findall(body or "")
    return found[0] if found else None


def download(url):
    req = urllib.request.Request(url, headers={"User-Agent": "kaesar-workshop"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read(skins.MAX_ZIP + 1)
    if len(data) > skins.MAX_ZIP:
        raise skins.SkinError("El .zip pesa más de 15 MB.")
    return data


def load_index():
    path = os.path.join(ROOT, "workshop", "index.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"format": 1, "skins": []}


def owner_problem(meta, submitter, index):
    """¿El id ya es de otra persona? (Actualizar tu propio skin si se puede.)"""
    for entry in index.get("skins", []):
        if entry.get("id") == meta["id"]:
            if entry.get("submitter") and entry["submitter"].lower() == (submitter or "").lower():
                return None
            return (f"Ya hay un skin publicado con el id «{meta['id']}». Cambia el «id» de tu skin.json "
                    "por otro (por ejemplo añadiéndole tu nombre) y vuelve a subir el .zip.")
    return None


def render_pose(data, meta, size=None):
    """Una pose como se verá en Kaesar: a color, o con el tramado de puntos en los colores del skin."""
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    if size:
        im.thumbnail(size, Image.LANCZOS)
    if meta["style"] == "dither":
        light = tuple(int(meta["colors"]["light"][i:i + 2], 16) for i in (1, 3, 5))
        dark = tuple(int(meta["colors"]["dark"][i:i + 2], 16) for i in (1, 3, 5))
        bayer = [[0, 32, 8, 40, 2, 34, 10, 42], [48, 16, 56, 24, 50, 18, 58, 26],
                 [12, 44, 4, 36, 14, 46, 6, 38], [60, 28, 52, 20, 62, 30, 54, 22],
                 [3, 35, 11, 43, 1, 33, 9, 41], [51, 19, 59, 27, 49, 17, 57, 25],
                 [15, 47, 7, 39, 13, 45, 5, 37], [63, 31, 55, 23, 61, 29, 53, 21]]
        px = im.load()
        out = Image.new("RGBA", im.size, (0, 0, 0, 0))
        po = out.load()
        for y in range(im.height):
            row = bayer[y % 8]
            for x in range(im.width):
                r, g, b, a = px[x, y]
                if a < 128:
                    continue
                gray = (r + g + b) / (3 * 255)
                po[x, y] = (*(light if gray > (row[x % 8] + 0.5) / 64 else dark), 255)
        im = out
    return im


def contact_sheet(meta, files):
    """Hoja con todas las poses, para revisar el skin de un vistazo."""
    from PIL import Image, ImageDraw
    cell = (180, 240)
    sheet = Image.new("RGB", (cell[0] * 3, (cell[1] + 18) * 3), (24, 26, 34))
    draw = ImageDraw.Draw(sheet)
    for i, pose in enumerate(skins.POSES):
        x, y = (i % 3) * cell[0], (i // 3) * (cell[1] + 18)
        data = files.get(f"poses/{pose}.png")
        draw.text((x + 6, y + 3), pose + ("" if data else "  (usa otra pose)"), fill=(200, 200, 210))
        if data:
            im = render_pose(data, meta, cell)
            sheet.paste(im, (x + (cell[0] - im.width) // 2, y + 18 + (cell[1] - im.height) // 2), im)
    return sheet


def preview_png(meta, files):
    from PIL import Image
    if "preview.png" in files:
        return files["preview.png"]
    im = render_pose(files["poses/idle.png"], meta, (144, 192))
    bg = Image.new("RGBA", (144, 192), (20, 16, 14, 255))
    bg.alpha_composite(im, ((144 - im.width) // 2, 192 - im.height))
    buf = io.BytesIO()
    bg.save(buf, "PNG")
    return buf.getvalue()


def normalized_zip(meta, files):
    """El .zip que se publica: los mismos archivos con un skin.json ya limpio."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, data in sorted(files.items()):
            if rel == "skin.json":
                data = json.dumps(meta, ensure_ascii=False, indent=1).encode("utf-8")
            z.writestr(rel, data)
    blob = buf.getvalue()
    skins.read_zip(blob)
    return blob


def warnings(meta, files):
    """Avisos que no impiden publicar, pero que conviene arreglar."""
    sizes = {skins._png_size(data) for rel, data in files.items() if rel.startswith("poses/")}
    out = []
    if len(sizes) > 1:
        out.append("Las poses no tienen todas el mismo tamaño: el personaje «saltará» al cambiar de pose.")
    if any(abs(w / h - 0.75) > 0.04 for w, h in sizes):
        w, h = next(iter(sizes))
        out.append(f"Las poses miden {w}x{h}, que no es 3:4 (por ejemplo 288x384)" +
                   (": en el estilo de puntos se verán estiradas." if meta["style"] == "dither" else "."))
    return out


def _cell(text):
    """Un valor dentro de una tabla de Markdown (sin barras ni saltos de linea que la rompan)."""
    return str(text).replace("|", "\\|").replace("\r", "").replace("\n", " ").replace("<", "&lt;")


def summary(meta, files, blob):
    poses = [p for p in skins.POSES if f"poses/{p}.png" in files]
    missing = [p for p in skins.POSES if p not in poses]
    pers = meta["character"]["personality"]
    rows = [("Nombre", meta["name"]), ("id", f"`{meta['id']}`"), ("Autor", meta["author"]),
            ("Versión", meta["version"]),
            ("Estilo", "tramado de puntos (busto)" if meta["style"] == "dither" else "imagen a color"),
            ("Poses", f"{len(poses)} de 9" + (f" (faltan: {', '.join(missing)}; se usan otras en su lugar)"
                                               if missing else "")),
            ("Voz", meta["character"]["voice"] or "la de serie"), ("Tamaño", f"{len(blob) // 1024} KB")]
    if meta["description"]:
        rows.append(("Descripción", meta["description"]))
    if pers:
        rows.append(("Personalidad", pers[:600] + ("…" if len(pers) > 600 else "")))
    table = "| | |\n|---|---|\n" + "\n".join(f"| **{k}** | {_cell(v)} |" for k, v in rows)
    notes = warnings(meta, files)
    return table + ("\n\n" + "\n".join("⚠ " + n for n in notes) if notes else "")


# ---------------------------------------------------------------- acciones
def revisar(issue):
    number, author = issue["number"], issue["user"]["login"]
    ensure_labels()
    set_labels(number, add=["skin"])
    url = find_zip(issue.get("body"))
    if not url:
        set_labels(number, add=["skin-con-errores"], remove=["skin-valido"])
        reply(number, "### ⚠ No encuentro el .zip\nArrastra tu archivo **.zip** al recuadro «Archivo del skin» "
              "(editando la incidencia) y lo reviso otra vez solo.\n\n"
              f"¿Dudas? Mira el [manual para crear skins](../blob/main/{MANUAL}).")
        return 1
    try:
        blob = download(url)
        meta, files = skins.read_zip(blob)
        problem = owner_problem(meta, author, load_index())
        if problem:
            raise skins.SkinError(problem)
        blob = normalized_zip(meta, files)
    except skins.SkinError as e:
        set_labels(number, add=["skin-con-errores"], remove=["skin-valido"])
        reply(number, f"### ⚠ El skin tiene algo que arreglar\n\n**{e}**\n\nArréglalo, vuelve a crear el .zip "
              f"y edita la incidencia para subir el nuevo. Todas las reglas están en el "
              f"[manual para crear skins](../blob/main/{MANUAL}).")
        return 1
    sheet_url = publish_sheet(number, meta, files)
    set_labels(number, add=["skin-valido"], remove=["skin-con-errores"])
    reply(number, "### ✔ El skin pasa las pruebas\n\n" + summary(meta, files, blob) +
          (f"\n\n**Así se ve en Kaesar** (todas las poses):\n\n![poses]({sheet_url})" if sheet_url else "") +
          "\n\nAhora lo revisa una persona del proyecto. Cuando le ponga la etiqueta **aprobado**, "
          "se publica solo en el catálogo del Workshop y se cierra esta incidencia.")
    return 0


def publish_sheet(number, meta, files):
    """Sube la hoja de poses a una rama aparte (no toca main) y devuelve su URL."""
    try:
        sheet = contact_sheet(meta, files)
    except ImportError:
        return ""
    import base64
    buf = io.BytesIO()
    sheet.save(buf, "PNG")
    path = f"revision/{number}.png"
    if gh("GET", f"/repos/{REPO}/branches/{REVIEW_BRANCH}") is None:
        main = gh("GET", f"/repos/{REPO}/git/ref/heads/main")
        gh("POST", f"/repos/{REPO}/git/refs", {"ref": f"refs/heads/{REVIEW_BRANCH}", "sha": main["object"]["sha"]})
    old = gh("GET", f"/repos/{REPO}/contents/{path}?ref={REVIEW_BRANCH}")
    data = {"message": f"Hoja de poses de la incidencia #{number}", "branch": REVIEW_BRANCH,
            "content": base64.b64encode(buf.getvalue()).decode("ascii")}
    if old and old.get("sha"):
        data["sha"] = old["sha"]
    res = gh("PUT", f"/repos/{REPO}/contents/{path}", data)
    sha = (res or {}).get("commit", {}).get("sha", REVIEW_BRANCH)
    return f"https://raw.githubusercontent.com/{REPO}/{sha}/{path}"


def publicar(issue):
    number, author = issue["number"], issue["user"]["login"]
    url = find_zip(issue.get("body"))
    try:
        if not url:
            raise skins.SkinError("No encuentro el .zip en la incidencia.")
        meta, files = skins.read_zip(download(url))
        index = load_index()
        problem = owner_problem(meta, author, index)
        if problem:
            raise skins.SkinError(problem)
        blob = normalized_zip(meta, files)
    except skins.SkinError as e:
        set_labels(number, add=["skin-con-errores"], remove=["aprobado", "skin-valido"])
        reply(number, f"### ⚠ No lo pude publicar\n\n**{e}**")
        return 1
    folder = os.path.join(ROOT, "workshop", "skins")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, meta["id"] + ".zip"), "wb") as f:
        f.write(blob)
    with open(os.path.join(folder, meta["id"] + ".png"), "wb") as f:
        f.write(preview_png(meta, files))
    entry = {"id": meta["id"], "name": meta["name"], "author": meta["author"], "version": meta["version"],
             "description": meta["description"], "zip": f"workshop/skins/{meta['id']}.zip",
             "preview": f"workshop/skins/{meta['id']}.png", "submitter": author, "issue": number}
    items = [e for e in index.get("skins", []) if e.get("id") != meta["id"]]
    items.append(entry)
    index = {"format": 1, "skins": items}
    with open(os.path.join(ROOT, "workshop", "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
        f.write("\n")
    git("add", "workshop")
    git("-c", "user.name=Kaesar Workshop", "-c", "user.email=workshop@users.noreply.github.com",
        "commit", "-m", f"Workshop: {meta['name']} v{meta['version']} de {meta['author']} (#{number})")
    for _ in range(3):                                     # si main avanzo mientras tanto
        if subprocess.run(["git", "push", "origin", "HEAD:main"], cwd=ROOT).returncode == 0:
            break
        git("pull", "--rebase", "origin", "main")
    else:
        raise RuntimeError("No pude subir el skin a main.")
    set_labels(number, add=["publicado"], remove=["skin-valido", "skin-con-errores"])
    reply(number, f"### 🎉 ¡Publicado!\n\n«{meta['name']}» ya está en el catálogo. En Kaesar: "
          "**Ajustes → Workshop → Cargar catálogo**. Para sacar una versión nueva, sube la versión en tu "
          "skin.json y abre otra incidencia con el mismo id.")
    gh("PATCH", f"/repos/{REPO}/issues/{number}", {"state": "closed", "state_reason": "completed"})
    return 0


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as f:
        event = json.load(f)
    issue = event["issue"]
    if mode == "revisar":
        return revisar(issue)
    if mode == "publicar":
        return publicar(issue)
    print("uso: workshop_bot.py revisar|publicar")
    return 2


if __name__ == "__main__":
    sys.exit(main())
