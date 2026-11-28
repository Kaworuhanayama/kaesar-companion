"""Actualizaciones desde el repositorio de GitHub del proyecto.

- Comprueba en silencio (sin ventanas) la ultima «release» publicada.
- Si es mas nueva que esta version, el personaje te lo dice y tu decides.
- Al aceptar: descarga el codigo de esa version, lo PRUEBA en una copia
  (selftest + arranque de prueba, igual que la auto-mejora), guarda la version
  actual como «anterior» y aplica la nueva. Si la nueva no arranca, el lanzador
  vuelve solo a la anterior.

Para publicar una version nueva: sube el codigo, cambia VERSION en config.py y
crea una release en GitHub con la etiqueta vX.Y (ver README → «Publicar una version»).
"""

import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
import zipfile

import config as nyra_config
import improve

DEFAULT_REPO = "Kaworuhanayama/kaesar-companion"
API = "https://api.github.com/repos/{repo}/releases/latest"
MAX_DOWNLOAD = 60 * 1024 * 1024
UA = {"User-Agent": "Kaesar-updater", "Accept": "application/vnd.github+json"}


def parse_version(text):
    nums = re.findall(r"\d+", str(text or ""))
    return tuple(int(n) for n in nums[:4]) or (0,)


def repo_of(cfg):
    repo = ((cfg.get("updates") or {}).get("repo") or DEFAULT_REPO).strip()
    repo = re.sub(r"^https?://github\.com/", "", repo).strip("/")
    return repo if re.fullmatch(r"[\w.-]+/[\w.-]+", repo) else DEFAULT_REPO


def check(cfg, timeout=15):
    """Ultima version publicada si es mas nueva que la instalada: dict(version, notes, zip, url) o None.
    Lanza OSError si no hay conexion (quien llama decide si avisar)."""
    req = urllib.request.Request(API.format(repo=repo_of(cfg)), headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:                      # el repositorio aun no tiene ninguna version publicada
            return None
        raise
    version = (data.get("tag_name") or "").lstrip("vV")
    if not version or data.get("draft") or data.get("prerelease"):
        return None
    if parse_version(version) <= parse_version(nyra_config.VERSION):
        return None
    return {"version": version, "notes": (data.get("body") or "").strip(), "zip": data.get("zipball_url"),
            "url": data.get("html_url") or f"https://github.com/{repo_of(cfg)}/releases"}


def _download(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Kaesar-updater"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read(MAX_DOWNLOAD + 1)
    if len(data) > MAX_DOWNLOAD:
        raise OSError("la descarga es demasiado grande")
    return data


def prepare(release, on_status=lambda s: None):
    """Descarga la version y la deja probada en la carpeta candidata. Devuelve (ok, mensaje)."""
    on_status("descargando la versión " + release["version"] + "…")
    try:
        blob = _download(release["zip"])
    except (OSError, urllib.error.URLError) as e:
        return False, f"No pude descargar la actualización: {e}"
    work = tempfile.mkdtemp(prefix="kaesar-update-")
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            for name in z.namelist():                  # nada fuera de la carpeta temporal
                if name.startswith("/") or ".." in name.replace("\\", "/").split("/"):
                    return False, "El paquete de la actualización no es válido."
            z.extractall(work)
        roots = [os.path.join(work, d) for d in os.listdir(work)]
        root = next((r for r in roots if os.path.isfile(os.path.join(r, "nyra", "core.py"))), None)
        if root is None:
            return False, "El paquete descargado no contiene el programa."
        shutil.rmtree(improve.CANDIDATE, ignore_errors=True)
        shutil.copytree(os.path.join(root, "nyra"), improve.CANDIDATE, ignore=improve._ignore)
        extras = os.path.join(nyra_config.DATA_DIR, "update-extras")
        shutil.rmtree(extras, ignore_errors=True)
        if os.path.isdir(os.path.join(root, "windows")):
            shutil.copytree(os.path.join(root, "windows"), extras)
        on_status("probando la versión nueva…")
        ok, report = improve.validate(improve.CANDIDATE)
        if not ok:
            shutil.rmtree(improve.CANDIDATE, ignore_errors=True)
            return False, "La versión nueva no pasó las pruebas en este equipo, así que no la apliqué. " + report[:200]
        return True, "lista"
    except (OSError, zipfile.BadZipFile) as e:
        return False, f"No pude preparar la actualización: {e}"
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _install_requirements(on_status):
    """Windows: si la version nueva pide librerias nuevas, las instala en el entorno."""
    extras = os.path.join(nyra_config.DATA_DIR, "update-extras")
    new_req = os.path.join(extras, "requirements.txt")
    old_req = os.path.join(nyra_config.DATA_DIR, "requirements.txt")
    if not (nyra_config.IS_WINDOWS and os.path.isfile(new_req)):
        return True, ""
    try:
        with open(new_req, encoding="utf-8") as f:
            new = f.read()
        old = open(old_req, encoding="utf-8").read() if os.path.isfile(old_req) else ""
    except OSError:
        return True, ""
    if new.strip() == old.strip():
        return True, ""
    on_status("instalando librerías nuevas…")
    proc = subprocess.run([nyra_config.console_python(), "-m", "pip", "install", "--upgrade", "--prefer-binary",
                           "--disable-pip-version-check", "-r", new_req], capture_output=True, text=True,
                          errors="replace", timeout=1800, env=nyra_config.child_env(), **nyra_config.hidden())
    if proc.returncode != 0:
        return False, "No pude instalar las librerías que necesita la versión nueva: " + proc.stdout[-200:]
    shutil.copy2(new_req, old_req)
    return True, ""


def apply(on_status=lambda s: None):
    """Aplica la version preparada (guardando la actual como «anterior»). Devuelve (ok, mensaje)."""
    candidate, app = improve.CANDIDATE, nyra_config.APP_DIR
    if not os.path.isfile(os.path.join(candidate, "core.py")):
        return False, "No hay ninguna actualización preparada."
    ok, msg = _install_requirements(on_status)
    if not ok:
        return False, msg
    try:
        shutil.rmtree(improve.PREVIOUS, ignore_errors=True)
        shutil.copytree(app, improve.PREVIOUS, ignore=improve._ignore)
        new_files = set()
        for folder, dirs, files in os.walk(candidate):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                rel = os.path.relpath(os.path.join(folder, name), candidate)
                new_files.add(rel)
                dst = os.path.join(app, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(os.path.join(folder, name), dst)
        for folder, dirs, files in os.walk(app):        # lo que la version nueva ya no tiene
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                rel = os.path.relpath(os.path.join(folder, name), app)
                if rel not in new_files and not rel.endswith(".pyc"):
                    try:
                        os.remove(os.path.join(folder, name))
                    except OSError:
                        pass
        extras = os.path.join(nyra_config.DATA_DIR, "update-extras")
        if nyra_config.IS_WINDOWS:                       # lanzador y desinstalador al dia
            for name in ("kaesar.pyw", "desinstalar.ps1"):
                src = os.path.join(extras, name)
                if os.path.isfile(src):
                    shutil.copy2(src, os.path.join(nyra_config.DATA_DIR, name))
        shutil.rmtree(extras, ignore_errors=True)
        open(improve.PENDING, "w").close()               # el lanzador revierte si no arranca
        shutil.rmtree(candidate, ignore_errors=True)
    except OSError as e:
        return False, f"No pude aplicar la actualización: {e}"
    return True, "Actualización aplicada."
