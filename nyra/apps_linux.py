"""Acciones que el personaje puede hacer en el PC (Linux: aplicaciones .desktop via Gio).

Esta es la UNICA puerta entre la IA y tu sistema, y es estrecha a proposito:
  - abrir una aplicacion que ya este instalada (sin argumentos)
  - abrir un enlace http/https en el navegador
  - controlar la musica y el volumen
La IA nunca ejecuta comandos: solo escribe etiquetas como [abrir:spotify]
y este modulo decide si son validas.
"""

import shutil
import subprocess
import unicodedata

from gi.repository import Gio

# palabra comun -> categoria de escritorio (freedesktop)
CATEGORY_ALIASES = {
    "terminal": "TerminalEmulator", "consola": "TerminalEmulator",
    "musica": "Player", "reproductor": "Player",
    "correo": "Email", "email": "Email",
    "calculadora": "Calculator",
    "editor": "TextEditor", "editor de texto": "TextEditor",
    "archivos": "FileManager", "explorador": "FileManager",
    "explorador de archivos": "FileManager", "gestor de archivos": "FileManager",
    "navegador": "WebBrowser", "browser": "WebBrowser", "internet": "WebBrowser",
}


# Nombres populares que no coinciden con el nombre del programa.
NAME_ALIASES = {
    "vscode": "code", "vs code": "code", "visual": "code", "visual studio": "code",
    "chrome": "google chrome", "zen": "zen browser", "word": "libreoffice writer",
    "excel": "libreoffice calc", "powerpoint": "libreoffice impress", "ajustes": "settings",
    "configuracion": "settings", "monitor del sistema": "system monitor", "btop": "btop++",
}


def _norm(text):
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c)).strip()


def _get(app, method):
    fn = getattr(app, method, None)
    try:
        return fn() if fn else None
    except Exception:
        return None


def installed():
    """Aplicaciones visibles en el launcher."""
    try:
        return [a for a in Gio.AppInfo.get_all() if a.should_show()]
    except Exception:
        return []


def app_names(limit=120):
    names = sorted({a.get_display_name() for a in installed() if a.get_display_name()},
                   key=_norm)
    return names[:limit]


def _default_for_alias(q):
    try:
        if CATEGORY_ALIASES.get(q) == "WebBrowser":
            return Gio.AppInfo.get_default_for_uri_scheme("https")
        if CATEGORY_ALIASES.get(q) == "FileManager":
            return Gio.AppInfo.get_default_for_type("inode/directory", False)
    except Exception:
        pass
    return None


def find(query):
    """Busca la app instalada que mejor coincide con `query`. Devuelve AppInfo o None."""
    return find_scored(query)[0]


def find_scored(query):
    """Como find(), pero devuelve (AppInfo o None, puntuacion 0-100) para saber si la coincidencia es clara."""
    q = _norm(query)
    q = NAME_ALIASES.get(q, q)
    if not q:
        return None, 0
    default = _default_for_alias(q)
    if default is not None:
        return default, 100

    category = CATEGORY_ALIASES.get(q)
    best, best_score = None, 0
    for app in installed():
        name = _norm(app.get_display_name())
        app_id = _norm((app.get_id() or "").rsplit(".desktop", 1)[0])
        exe = _norm((app.get_executable() or "").rsplit("/", 1)[-1])
        generic = _norm(_get(app, "get_generic_name"))
        keywords = [_norm(k) for k in (_get(app, "get_keywords") or [])]
        cats = (_get(app, "get_categories") or "").split(";")

        score = 0
        if q in (name, exe, app_id, app_id.rsplit(".", 1)[-1]):
            score = 100
        elif name.startswith(q):
            score = 85
        elif q in name.split():
            score = 75
        elif len(q) >= 3 and q in name:
            score = 60
        elif len(q) >= 3 and exe.startswith(q):
            score = 55
        elif len(q) >= 3 and q in app_id:
            score = 50
        elif len(q) >= 4 and q in generic:
            score = 40
        elif q in keywords:
            score = 30
        if category and category in cats:
            score = max(score, 70)          # «terminal», «archivos»… es una coincidencia clara
        if score:
            score -= min(len(name), 40) / 100.0   # desempate: nombre mas corto
        if score > best_score:
            best, best_score = app, score
    return best, best_score


def open_app(query, app=None):
    """Abre una app instalada. Devuelve (ok, mensaje)."""
    app = app or find(query)
    if app is None:
        return False, f"No encontré una app llamada «{query}»."
    try:
        app.launch([], None)
    except Exception as e:
        return False, f"No pude abrir {app.get_display_name()}: {e}"
    return True, app.get_display_name()


def open_link(url):
    url = (url or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        return False, "Solo puedo abrir enlaces http o https."
    try:
        Gio.AppInfo.launch_default_for_uri(url, None)
    except Exception as e:
        return False, f"No pude abrir el enlace: {e}"
    return True, url


def _run(cmd):
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


MEDIA = {
    "play": "play", "reproducir": "play", "continuar": "play",
    "pausa": "pause", "pausar": "pause", "pause": "pause", "parar": "pause",
    "alternar": "play-pause", "play-pause": "play-pause",
    "siguiente": "next", "next": "next",
    "anterior": "previous", "previous": "previous", "atras": "previous",
}


def media(action):
    cmd = MEDIA.get(_norm(action))
    if not cmd:
        return False, f"No conozco la acción de música «{action}»."
    if not shutil.which("playerctl"):
        return False, "Para controlar la música instala playerctl."
    return _run(["playerctl", cmd]), cmd


def volume(action):
    a = _norm(action)
    if a in ("subir", "sube", "mas", "up", "+"):
        wp, pa = ["set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+"], ["set-sink-volume", "@DEFAULT_SINK@", "+5%"]
    elif a in ("bajar", "baja", "menos", "down", "-"):
        wp, pa = ["set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"], ["set-sink-volume", "@DEFAULT_SINK@", "-5%"]
    elif a in ("silencio", "silenciar", "mute", "mutear"):
        wp, pa = ["set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"], ["set-sink-mute", "@DEFAULT_SINK@", "toggle"]
    else:
        return False, f"No conozco la acción de volumen «{action}»."
    if shutil.which("wpctl"):
        return _run(["wpctl"] + wp), a
    if shutil.which("pactl"):
        return _run(["pactl"] + pa), a
    return False, "No encontré wpctl ni pactl para cambiar el volumen."
