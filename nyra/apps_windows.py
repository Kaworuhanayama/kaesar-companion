"""Acciones en Windows: abrir aplicaciones del menu Inicio, enlaces, musica y volumen.

Las aplicaciones salen de «Get-StartApps» (la misma lista del menu Inicio,
incluidas las de la Microsoft Store) y se abren con shell:AppsFolder, que es
como las abre el propio menu. Si eso falla, se leen los accesos directos .lnk.
"""

import json
import os
import re
import subprocess
import threading
import time
import unicodedata

import config as nyra_config

# palabra comun -> programa de Windows (o funcion especial)
CATEGORY_ALIASES = {
    "terminal": "@terminal", "consola": "@terminal", "powershell": "@terminal", "cmd": "@cmd",
    "simbolo del sistema": "@cmd",
    "archivos": "@explorer", "explorador": "@explorer", "explorador de archivos": "@explorer",
    "gestor de archivos": "@explorer", "mis archivos": "@explorer", "carpetas": "@explorer",
    "navegador": "@browser", "browser": "@browser", "internet": "@browser",
    "calculadora": "calc.exe", "bloc de notas": "notepad.exe", "notepad": "notepad.exe",
    "editor": "notepad.exe", "editor de texto": "notepad.exe", "paint": "mspaint.exe",
    "administrador de tareas": "taskmgr.exe", "task manager": "taskmgr.exe",
    "panel de control": "control.exe", "ajustes": "ms-settings:", "configuracion": "ms-settings:",
    "configuracion de windows": "ms-settings:", "correo": "mailto:", "email": "mailto:",
    "recortes": "ms-screenclip:", "captura": "ms-screenclip:",
}
NAME_ALIASES = {
    "vscode": "visual studio code", "vs code": "visual studio code", "code": "visual studio code",
    "chrome": "google chrome", "edge": "microsoft edge", "word": "word", "excel": "excel",
    "powerpoint": "powerpoint", "musica": "spotify", "reproductor": "reproductor multimedia",
    "fotos": "fotos", "camara": "camara", "tienda": "microsoft store", "store": "microsoft store",
    "whatsapp": "whatsapp", "teams": "microsoft teams", "xbox": "xbox",
}
LABELS = {"@terminal": "la terminal", "@cmd": "el símbolo del sistema", "@explorer": "el explorador",
          "@browser": "el navegador", "calc.exe": "la calculadora", "notepad.exe": "el Bloc de notas",
          "mspaint.exe": "Paint", "taskmgr.exe": "el Administrador de tareas", "control.exe": "el Panel de control",
          "ms-settings:": "la Configuración", "mailto:": "el correo", "ms-screenclip:": "Recortes"}

_cache = {"apps": None, "at": 0.0}
_lock = threading.Lock()
CACHE_FILE = os.path.join(nyra_config.CACHE_DIR, "start-apps.json")


def _norm(text):
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c)).strip()


class WinApp:
    """Una aplicacion del menu Inicio (o un programa conocido de Windows)."""

    def __init__(self, name, target, kind="appid"):
        self.name, self.target, self.kind = name, target, kind

    def get_display_name(self):
        return self.name

    def launch(self):
        if self.kind == "appid":
            subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + self.target], **nyra_config.hidden())
        elif self.kind == "special":
            _launch_special(self.target)
        else:                                   # ruta a un .lnk o .exe, o un protocolo (ms-settings:)
            os.startfile(self.target)

    def __repr__(self):
        return f"WinApp({self.name!r})"


def _powershell(script, timeout=20):
    proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                           "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script],
                          capture_output=True, timeout=timeout, **nyra_config.hidden())
    return proc.stdout.decode("utf-8", "replace")


def _from_powershell():
    out = _powershell("Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress")
    data = json.loads(out or "[]")
    if isinstance(data, dict):
        data = [data]
    return [{"name": d["Name"], "target": d["AppID"], "kind": "appid"}
            for d in data if d.get("Name") and d.get("AppID")]


def _from_shortcuts():
    roots = [os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
             os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs")]
    found = []
    for root in roots:
        for folder, _dirs, files in os.walk(root):
            for f in files:
                if f.lower().endswith((".lnk", ".url")):
                    name = os.path.splitext(f)[0]
                    if re.search(r"uninstall|desinstalar|readme|léame|help|ayuda", name, re.I):
                        continue
                    found.append({"name": name, "target": os.path.join(folder, f), "kind": "path"})
    return found


def _load():
    try:
        apps = _from_powershell()
    except Exception:
        apps = []
    if not apps:
        apps = _from_shortcuts()
    seen, unique = set(), []
    for a in apps:
        key = _norm(a["name"])
        if key not in seen and not re.search(r"uninstall|desinstalar", key):
            seen.add(key)
            unique.append(a)
    if unique:
        try:
            os.makedirs(nyra_config.CACHE_DIR, exist_ok=True)
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(unique, f, ensure_ascii=False)
        except OSError:
            pass
    return unique


def _refresh_async():
    def work():
        apps = _load()
        if apps:
            with _lock:
                _cache["apps"], _cache["at"] = apps, time.time()
    threading.Thread(target=work, daemon=True).start()


def installed():
    """Aplicaciones del menu Inicio. La primera vez usa la copia guardada (instantanea)
    y la actualiza en segundo plano; la lista se refresca cada 10 minutos."""
    with _lock:
        apps, at = _cache["apps"], _cache["at"]
    if apps is None:
        try:
            with open(CACHE_FILE, encoding="utf-8") as f:
                apps = json.load(f)
            with _lock:
                _cache["apps"], _cache["at"] = apps, time.time() - 540   # refrescar en un minuto
            _refresh_async()
        except (OSError, ValueError):
            apps = _load()
            with _lock:
                _cache["apps"], _cache["at"] = apps, time.time()
    elif time.time() - at > 600:
        with _lock:
            _cache["at"] = time.time()
        _refresh_async()
    return [WinApp(a["name"], a["target"], a.get("kind", "appid")) for a in apps]


def app_names(limit=120):
    return sorted({a.name for a in installed()}, key=_norm)[:limit]


def _which(exe):
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        path = os.path.join(folder, exe)
        if os.path.isfile(path):
            return path
    return None


def default_browser():
    """Ruta del navegador por defecto (registro de Windows), o None."""
    try:
        import winreg
        key = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            prog_id = winreg.QueryValueEx(k, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, prog_id + r"\shell\open\command") as k:
            command = winreg.QueryValueEx(k, "")[0]
        m = re.match(r'\s*"([^"]+)"|\s*(\S+)', command)
        path = m.group(1) or m.group(2)
        return path if os.path.isfile(path) else None
    except Exception:
        return None


def _launch_special(what):
    hidden = nyra_config.hidden()
    if what == "@terminal":
        if _which("wt.exe"):
            subprocess.Popen(["wt.exe"], cwd=os.path.expanduser("~"))
        else:
            subprocess.Popen(["cmd.exe", "/c", "start", "powershell.exe"], cwd=os.path.expanduser("~"), **hidden)
    elif what == "@cmd":
        subprocess.Popen(["cmd.exe", "/c", "start", "cmd.exe"], cwd=os.path.expanduser("~"), **hidden)
    elif what == "@explorer":
        subprocess.Popen(["explorer.exe", os.path.expanduser("~")])
    elif what == "@browser":
        browser = default_browser()
        if browser:
            subprocess.Popen([browser])
        else:
            os.startfile("https://www.google.com")
    elif what.endswith(".exe"):
        subprocess.Popen([what])
    else:
        os.startfile(what)                      # protocolos como ms-settings: o mailto:


def find(query):
    return find_scored(query)[0]


def find_scored(query):
    """(WinApp o None, puntuacion 0-100) para saber si la coincidencia es clara."""
    q = _norm(query)
    special = CATEGORY_ALIASES.get(q)
    if special:
        return WinApp(LABELS.get(special, q), special, "special"), 100
    q = NAME_ALIASES.get(q, q)
    if not q:
        return None, 0
    best, best_score = None, 0
    for app in installed():
        name = _norm(app.name)
        words = re.split(r"[\s\-_.()]+", name)
        score = 0
        if q == name:
            score = 100
        elif name.startswith(q + " ") or name.startswith(q):
            score = 85
        elif q in words:
            score = 75
        elif len(q) >= 3 and q in name:
            score = 60
        elif len(q) >= 4 and all(w in name for w in q.split()):
            score = 55
        if score:
            score -= min(len(name), 40) / 100.0
        if score > best_score:
            best, best_score = app, score
    return best, best_score


def open_app(query, app=None):
    """Abre una app instalada. Devuelve (ok, mensaje)."""
    app = app or find(query)
    if app is None:
        return False, f"No encontré una app llamada «{query}»."
    try:
        app.launch()
    except Exception as e:
        return False, f"No pude abrir {app.get_display_name()}: {e}"
    return True, app.get_display_name()


def open_link(url):
    url = (url or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        return False, "Solo puedo abrir enlaces http o https."
    try:
        os.startfile(url)
    except Exception as e:
        return False, f"No pude abrir el enlace: {e}"
    return True, url


# Teclas multimedia de Windows: funcionan con Spotify, el navegador y casi cualquier reproductor.
VK = {"play": 0xB3, "pause": 0xB3, "play-pause": 0xB3, "next": 0xB0, "previous": 0xB1,
      "vol_up": 0xAF, "vol_down": 0xAE, "mute": 0xAD}
MEDIA = {
    "play": "play", "reproducir": "play", "continuar": "play",
    "pausa": "pause", "pausar": "pause", "pause": "pause", "parar": "pause",
    "alternar": "play-pause", "play-pause": "play-pause",
    "siguiente": "next", "next": "next",
    "anterior": "previous", "previous": "previous", "atras": "previous",
}


def _tap(vk, times=1):
    import ctypes
    user32 = ctypes.windll.user32
    for _ in range(times):
        user32.keybd_event(vk, 0, 0x1, 0)          # KEYEVENTF_EXTENDEDKEY
        user32.keybd_event(vk, 0, 0x1 | 0x2, 0)    # ... | KEYEVENTF_KEYUP
        time.sleep(0.01)


def media(action):
    cmd = MEDIA.get(_norm(action))
    if not cmd:
        return False, f"No conozco la acción de música «{action}»."
    try:
        _tap(VK[cmd])
    except Exception as e:
        return False, f"No pude controlar la música: {e}"
    return True, cmd


def volume(action):
    a = _norm(action)
    if a in ("subir", "sube", "mas", "up", "+"):
        key, times = "vol_up", 3                   # cada pulsacion son 2 %
    elif a in ("bajar", "baja", "menos", "down", "-"):
        key, times = "vol_down", 3
    elif a in ("silencio", "silenciar", "mute", "mutear"):
        key, times = "mute", 1
    else:
        return False, f"No conozco la acción de volumen «{action}»."
    try:
        _tap(VK[key], times)
    except Exception as e:
        return False, f"No pude cambiar el volumen: {e}"
    return True, a
