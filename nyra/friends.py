"""Amigos: los personajes de un grupo de amigos se mandan mensajes, bailes y saludos.

Como funciona
- Un amigo crea un grupo y comparte su codigo (p. ej. KSR-7Q2M-XK4P-9DWA-HT3N).
  Del codigo salen dos cosas: el nombre del «buzon» en el servidor de relevo y
  la clave de cifrado. Sin el codigo nadie puede leer ni escribir en el grupo.
- Los mensajes viajan cifrados de extremo a extremo (Fernet: AES + HMAC) por un
  servidor publico de notificaciones (ntfy.sh, o el que pongas en Ajustes). El
  servidor solo ve texto cifrado; nadie se conecta a tu PC.

Seguridad (no se rompe)
- Un amigo NUNCA puede hacer que tu personaje ejecute nada: solo llegan mensajes
  de texto (se muestran y, si quieres, se leen en voz alta), y gestos de una
  lista cerrada (bailar, saludar). Su texto jamas se le pasa a la IA.
- Se ignora lo que no se pueda descifrar, lo que tenga mas de un dia y lo repetido.
"""

import base64
import collections
import hashlib
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import config as nyra_config

try:
    from cryptography.fernet import Fernet, InvalidToken
except ImportError:                     # sin la libreria no hay amigos (todo lo demas funciona)
    Fernet = None

    class InvalidToken(Exception):
        pass

DEFAULT_SERVER = "https://ntfy.sh"
EMOTES = ("dance", "wave")             # lo unico que un amigo puede hacer que haga tu personaje
MAX_TEXT = 500
PING_EVERY = 600                        # segundos entre avisos de «sigo conectado»
ONLINE_FOR = 16 * 60
STATE_PATH = os.path.join(nyra_config.CACHE_DIR, "amigos.json")
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # sin 0/O ni 1/I, para dictarlo sin errores


def available():
    return Fernet is not None


def new_group_code():
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(20))       # ~100 bits
    return "KSR-" + "-".join(raw[i:i + 4] for i in range(0, 20, 4))


def normalize_code(code):
    code = re.sub(r"[^A-Z0-9]", "", (code or "").upper())
    if code.startswith("KSR"):
        code = code[3:]
    if len(code) != 20 or any(c not in _ALPHABET for c in code):
        return None
    return "KSR-" + "-".join(code[i:i + 4] for i in range(0, 20, 4))


def _derive(code):
    """(nombre del buzon, clave Fernet) a partir del codigo del grupo."""
    secret = code.encode("utf-8")
    topic = "kaesar-" + hashlib.sha256(b"kaesar-amigos-buzon|" + secret).hexdigest()[:40]
    key = hashlib.pbkdf2_hmac("sha256", secret, b"kaesar-amigos-clave-v1", 120_000, dklen=32)
    return topic, base64.urlsafe_b64encode(key)


def _clean(text, limit):
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f‪-‮⁦-⁩]", "", str(text or ""))
    return text.strip()[:limit]


class Friends:
    """Conexion con el grupo. Los eventos llegan al hilo de la interfaz con on_event(tipo, datos):
    «message» (de, nombre, texto), «emote» (de, nombre, gesto), «online» (de, nombre), «error» (texto)."""

    def __init__(self, cfg, on_event, schedule):
        self.cfg = cfg
        self.on_event = on_event
        self.schedule = schedule
        self.peers = {}                     # id -> {"name", "char", "seen"}
        self.inbox = collections.deque(maxlen=40)
        self.seen_ids = collections.deque(maxlen=300)
        self.last_emote = {}
        self.thread = None
        self.stop_flag = threading.Event()
        self.topic = self.fernet = None
        self.last_id = None
        self.status = "apagado"
        self._load_state()

    # ------------------------------------------------------------ ajustes
    @property
    def settings(self):
        return self.cfg.setdefault("friends", dict(nyra_config.DEFAULTS["friends"]))

    def my_id(self):
        s = self.settings
        if not s.get("id"):
            s["id"] = secrets.token_hex(6)
            nyra_config.save(self.cfg)
        return s["id"]

    def my_name(self):
        return _clean(self.cfg.get("user_name") or "Alguien", 30)

    def ready(self):
        s = self.settings
        return bool(available() and s.get("enabled") and normalize_code(s.get("group")))

    # ------------------------------------------------------------ conexion
    def start(self):
        self.stop()
        if not self.ready():
            self.status = "sin cifrado: falta la librería «cryptography»" if not available() else "apagado"
            return False
        code = normalize_code(self.settings["group"])
        self.topic, key = _derive(code)
        self.fernet = Fernet(key)
        self.stop_flag = threading.Event()
        self.status = "conectando…"
        self.thread = threading.Thread(target=self._listen, args=(self.stop_flag, self.topic), daemon=True)
        self.thread.start()
        self.send("hello")
        return True

    def stop(self, say_bye=False):
        if self.thread and say_bye:
            self.send("bye", wait=True)
        self.stop_flag.set()
        self.thread = None

    def _server(self):
        server = (self.settings.get("server") or DEFAULT_SERVER).strip().rstrip("/")
        return server if server.startswith(("https://", "http://")) else DEFAULT_SERVER

    def _listen(self, stop, topic):
        backoff = 3
        last_ping = time.time()
        while not stop.is_set():
            since = self.last_id or "12h"
            url = f"{self._server()}/{topic}/json?since={urllib.parse.quote(since)}"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Kaesar"})
                with urllib.request.urlopen(req, timeout=90) as resp:
                    self.status = "conectado"
                    backoff = 3
                    for raw in resp:
                        if stop.is_set():
                            return
                        try:
                            ev = json.loads(raw.decode("utf-8"))
                        except ValueError:
                            continue
                        if ev.get("event") == "message":
                            self.last_id = ev.get("id") or self.last_id
                            self._receive(ev.get("id"), ev.get("message") or "")
                        if time.time() - last_ping > PING_EVERY:
                            last_ping = time.time()
                            self.send("ping")
            except (urllib.error.URLError, OSError, ValueError) as e:
                if stop.is_set():
                    return
                self.status = f"sin conexión ({getattr(e, 'reason', e)}); reintento en {backoff} s"
                stop.wait(backoff)
                backoff = min(backoff * 2, 120)

    # ------------------------------------------------------------ recibir
    def _receive(self, msg_id, token):
        if not token or msg_id in self.seen_ids:
            return
        self.seen_ids.append(msg_id)
        try:
            data = json.loads(self.fernet.decrypt(token.encode("ascii"), ttl=86400))
        except (InvalidToken, ValueError, UnicodeError):
            return                                   # no es de nuestro grupo, o esta alterado o caducado
        sender = _clean(data.get("from"), 24)
        if not sender or sender == self.my_id():
            return
        to = data.get("to") or "*"
        if to not in ("*", self.my_id()):
            return
        name = _clean(data.get("name"), 30) or "Un amigo"
        char = _clean(data.get("char"), 30)
        now = time.time()
        first_time = sender not in self.peers or now - self.peers[sender]["seen"] > ONLINE_FOR
        self.peers[sender] = {"name": name, "char": char, "seen": now if data.get("kind") != "bye" else 0}
        kind = data.get("kind")
        if kind == "msg":
            text = _clean(data.get("text"), MAX_TEXT)
            if text:
                item = {"from": sender, "name": name, "text": text, "t": float(data.get("t") or now)}
                self.inbox.append(item)
                self._save_state()
                self.schedule(self.on_event, "message", item)
        elif kind == "emote":
            emote = data.get("emote")
            if emote in EMOTES and now - self.last_emote.get(sender, 0) > 8:      # sin spam de bailes
                self.last_emote[sender] = now
                self.schedule(self.on_event, "emote", {"from": sender, "name": name, "emote": emote})
        elif kind == "hello" and first_time:
            self.schedule(self.on_event, "online", {"from": sender, "name": name, "char": char})
        self._save_state()

    # ------------------------------------------------------------ enviar
    def send(self, kind, to="*", text="", emote="", wait=False):
        """Envia algo al grupo (en segundo plano salvo wait=True). Devuelve (ok, mensaje)."""
        if not self.fernet:
            return False, "No estás en ningún grupo de amigos (Ajustes → Amigos)."
        payload = {"v": 1, "from": self.my_id(), "name": self.my_name(), "char": nyra_config.who(self.cfg),
                   "kind": kind, "to": to, "t": round(time.time())}
        if text:
            payload["text"] = _clean(text, MAX_TEXT)
        if emote:
            payload["emote"] = emote
        token = self.fernet.encrypt(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        headers = {"User-Agent": "Kaesar", "Content-Type": "text/plain"}
        if kind in ("ping", "bye"):
            headers["Cache"] = "no"                  # los avisos de presencia no se guardan en el servidor
        url = f"{self._server()}/{self.topic}"

        def post():
            try:
                req = urllib.request.Request(url, data=token, headers=headers, method="POST")
                urllib.request.urlopen(req, timeout=15).read()
                return True
            except (urllib.error.URLError, OSError) as e:
                if kind in ("msg", "emote"):
                    self.schedule(self.on_event, "error", {"text": f"No pude enviar a tus amigos: {e}"})
                return False
        if wait:
            return post(), ""
        threading.Thread(target=post, daemon=True).start()
        return True, ""

    def send_text(self, to, text):
        return self.send("msg", to=to, text=text)

    def send_emote(self, to, emote):
        if emote not in EMOTES:
            return False, "Ese gesto no existe."
        return self.send("emote", to=to, emote=emote)

    # ------------------------------------------------------------ amigos conocidos
    def online(self):
        now = time.time()
        return [dict(p, id=i) for i, p in self.peers.items() if now - p["seen"] < ONLINE_FOR]

    def known(self):
        return [dict(p, id=i) for i, p in sorted(self.peers.items(), key=lambda kv: -kv[1]["seen"])]

    def find(self, name):
        """Id de un amigo por su nombre (o el de su personaje); «todos» = "*". None si no se conoce."""
        q = _norm(name)
        if q in ("todos", "todo el mundo", "mis amigos", "los amigos", "el grupo", "todas"):
            return "*"
        best = None
        for pid, p in self.peers.items():
            for candidate in (p["name"], p.get("char", "")):
                c = _norm(candidate)
                if c and (c == q or c.split()[0] == q or (len(q) >= 3 and c.startswith(q))):
                    if best is None or p["seen"] > self.peers[best]["seen"]:
                        best = pid
        return best

    def name_of(self, pid):
        return "todos" if pid == "*" else self.peers.get(pid, {}).get("name", "tu amigo")

    # ------------------------------------------------------------ estado guardado
    def _load_state(self):
        try:
            with open(STATE_PATH, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("group") == (self.settings.get("group") or ""):
                self.peers = {k: v for k, v in data.get("peers", {}).items() if isinstance(v, dict)}
                self.inbox.extend(data.get("inbox", [])[-40:])
                if time.time() - float(data.get("saved", 0)) < 11 * 3600:
                    self.last_id = data.get("last_id")
        except (OSError, ValueError, TypeError):
            pass

    def _save_state(self):
        try:
            os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
            tmp = STATE_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"group": self.settings.get("group") or "", "peers": self.peers,
                           "inbox": list(self.inbox), "last_id": self.last_id, "saved": time.time()},
                          f, ensure_ascii=False)
            os.replace(tmp, STATE_PATH)
        except OSError:
            pass


def _norm(text):
    import unicodedata
    text = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c)).strip()
