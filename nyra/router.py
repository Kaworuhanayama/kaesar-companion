"""Atajo local: entiende las ordenes simples sin preguntarle a la IA.

«abre Firefox», «pausa la música», «sube el volumen», «baila», «qué hora es»…
se resuelven aqui en milisegundos. Todo lo que no encaje con seguridad en una
de estas formas (o sea ambiguo) se devuelve como None y lo contesta la IA.

route(texto, cfg) -> lista de acciones, o None
    accion = {"kind": ..., "arg": ..., "reply": "frase corta para decir"}
needs_pc(texto) -> True si parece una tarea que requiere manejar el PC.
"""

import datetime
import random
import re
import unicodedata
import urllib.parse

import apps

# Paginas conocidas: se abren en el navegador si no hay una app instalada con ese nombre.
WEBSITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com",
    "gmail": "https://mail.google.com", "correo de google": "https://mail.google.com",
    "github": "https://github.com", "whatsapp": "https://web.whatsapp.com",
    "whatsapp web": "https://web.whatsapp.com", "netflix": "https://www.netflix.com",
    "twitch": "https://www.twitch.tv", "spotify": "https://open.spotify.com",
    "claude": "https://claude.ai", "chatgpt": "https://chatgpt.com", "gemini": "https://gemini.google.com",
    "instagram": "https://www.instagram.com", "facebook": "https://www.facebook.com",
    "twitter": "https://x.com", "x": "https://x.com", "reddit": "https://www.reddit.com",
    "tiktok": "https://www.tiktok.com", "wikipedia": "https://es.wikipedia.org",
    "drive": "https://drive.google.com", "google drive": "https://drive.google.com",
    "maps": "https://maps.google.com", "google maps": "https://maps.google.com",
    "traductor": "https://translate.google.com", "calendario": "https://calendar.google.com",
    "sofia plus": "https://oferta.senasofiaplus.edu.co", "territorium": "https://sena.territorio.la",
    "vercel": "https://vercel.com", "supabase": "https://supabase.com/dashboard",
}

SEARCH = {
    "youtube": "https://www.youtube.com/results?search_query={}",
    "google": "https://www.google.com/search?q={}",
    "internet": "https://www.google.com/search?q={}",
    "wikipedia": "https://es.wikipedia.org/w/index.php?search={}",
    "spotify": "https://open.spotify.com/search/{}",
    "github": "https://github.com/search?q={}",
    "mapas": "https://maps.google.com/?q={}", "google maps": "https://maps.google.com/?q={}",
}

OPEN_VERBS = r"(?:abre|abreme|abrime|abrir|abra|abri|lanza|lanzame|inicia|iniciame|arranca|ejecuta|corre|pon|ponme|muestrame|entra a|entra en|ve a|vete a)"
CLOSE_VERBS = r"(?:cierra|cierrame|cerrar|quita|mata)"
SEARCH_VERBS = r"(?:busca|buscame|buscar|googlea|pon|ponme|reproduce)"
FILLER = re.compile(
    r"^(?:(?:oye|hey|ey|hola|porfa|por favor|please|puedes|podrias|podras|me puedes|me podrias|"
    r"quiero que|necesito que|hazme el favor de|dale|venga|ya)\s+)+")
ARTICLE = re.compile(r"^(?:el|la|los|las|un|una|mi|mis|el programa|la app|la aplicacion|la pagina|la pagina de|la web de)\s+")

MEDIA_PATTERNS = [
    (r"(?:pausa|pausala|pausar|para|deten|detener|quita|calla)(?: la)? (?:musica|cancion|reproduccion|video)", "pausa"),
    (r"pausa|pausala|ponle pausa", "pausa"),
    (r"(?:siguiente|pasa(?: la)?|salta(?: la)?|cambia(?: la)?)(?: cancion| tema)?|la siguiente|otra cancion|siguiente cancion", "siguiente"),
    (r"(?:cancion |tema )?anterior|la anterior|devuelve(?: la)? cancion|vuelve a la (?:cancion )?anterior", "anterior"),
    (r"(?:reanuda|continua|sigue|play|dale play|pon(?: la)?|ponme(?: la)?|reproduce)(?: la)? (?:musica|cancion)|reanuda|reanudala|dale play|play", "play"),
]
VOLUME_PATTERNS = [
    (r"(?:sube|subele|subir|aumenta|mas)(?: el| un poco el| un poco)? (?:volumen|sonido)|subele|mas volumen|mas duro", "subir"),
    (r"(?:baja|bajale|bajar|disminuye|menos)(?: el| un poco el| un poco)? (?:volumen|sonido)|bajale|menos volumen|mas bajito", "bajar"),
    (r"(?:silencia|silencio|mutea|mute|quita el sonido|quitale el sonido)(?: el sonido| el volumen| todo)?|desmutea|activa el sonido", "silencio"),
]
DANCE = r"(?:baila|bailame|bailar|ponte a bailar|echate un baile|un bailecito|muevete|perrea)(?: un poco| algo| para mi| ya)?"
TIME = r"(?:que hora es|que horas son|dime la hora|me dices la hora|la hora)"
DATE = r"(?:que dia es hoy|que fecha es hoy|que fecha es|que dia es|a cuanto estamos|dime la fecha)"

# Palabras que indican una tarea en el PC que va mas alla de una orden simple.
PC_WORDS = re.compile(
    r"\b(abre|abreme|abrir|cierra|cerrar|escribe|escribir|teclea|haz clic|da clic|dale clic|clic|click|"
    r"pulsa|presiona|selecciona|copia|pega|guarda|descarga|envia|enviale|manda|mandale|responde|"
    r"ejecuta|corre|instala|desinstala|actualiza|crea|borra|elimina|renombra|mueve|arrastra|minimiza|maximiza|"
    r"organiza|configura|cambia el|cambia la|activa|desactiva|captura|pantalla|ventana|terminal|archivo|"
    r"archivos|carpeta|navegador|pestana|escritorio|entra a|ve a|navega|revisa|mira|lee lo|que ves|"
    r"busca en|reproduce|pon en|sube el archivo|adjunta|comando)\b")

WEEKDAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre"]


def norm(text):
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[¿?¡!,;:\"«»()]", " ", text)
    text = re.sub(r"\.(?=\s|$)", " ", text)          # el punto final, no el de «github.com»
    return re.sub(r"\s+", " ", text).strip()


def _strip(text, name):
    text = norm(text)
    names = {norm(name or "nyra"), "nyra", "naira", "nira", "kaesar", "cesar", "caesar", "kaiser"}
    words = text.split()
    while words and (words[0] in names or words[0] in ("oye", "hey", "ey")):
        words.pop(0)
    text = " ".join(words)
    text = FILLER.sub("", text)
    text = re.sub(r"\s+(?:por favor|porfa|please|ya mismo|ahora|ahorita|rapido)$", "", text)
    return text.strip()


def _say(*options):
    return random.choice(options)


def _full(pattern, text):
    return re.fullmatch(pattern, text) is not None


def _open_target(target, cfg):
    """Accion para abrir `target`: una app instalada, una pagina conocida o un dominio."""
    perms = cfg.get("permissions", {})
    target = ARTICLE.sub("", target).strip()
    if not target or len(target) > 40:
        return None
    if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?", target):           # p. ej. «abre github.com»
        if not perms.get("links"):
            return None
        return {"kind": "link", "arg": "https://" + target, "reply": _say("Abriendo " + target + ".", "Ahí va " + target + ".")}
    if perms.get("apps"):
        app, score = apps.find_scored(target)
        if app is not None and score >= 50:
            name = app.get_display_name()
            return {"kind": "app", "arg": target, "app": app,
                    "reply": _say(f"Abriendo {name}.", f"{name}, en camino.", f"Listo, abro {name}.", f"Va, {name}.")}
    site = WEBSITES.get(target) or WEBSITES.get(target.replace(" web", ""))
    if site and perms.get("links"):
        return {"kind": "link", "arg": site, "reply": _say(f"Abriendo {target}.", f"Te abro {target}.")}
    return None


def _one(text, cfg):
    perms = cfg.get("permissions", {})
    full = cfg.get("control", {}).get("level") == "full"

    if _full(DANCE, text):
        return {"kind": "dance", "reply": _say("¡Mira esto!", "Con gusto.", "Ahí te va.")}
    if _full(TIME, text):
        now = datetime.datetime.now()
        hour = now.hour % 12 or 12
        part = "de la mañana" if now.hour < 12 else "de la tarde" if now.hour < 19 else "de la noche"
        return {"kind": "say", "reply": f"Son las {hour}:{now.minute:02d} {part}."}
    if _full(DATE, text):
        now = datetime.datetime.now()
        return {"kind": "say", "reply": f"Hoy es {WEEKDAYS[now.weekday()]} {now.day} de {MONTHS[now.month - 1]}."}

    if perms.get("media"):
        for pattern, action in MEDIA_PATTERNS:
            if _full(pattern, text):
                return {"kind": "media", "arg": action,
                        "reply": {"pausa": "Pausado.", "siguiente": "Siguiente canción.",
                                  "anterior": "Canción anterior.", "play": "Dale."}[action]}
        for pattern, action in VOLUME_PATTERNS:
            if _full(pattern, text):
                return {"kind": "volume", "arg": action,
                        "reply": {"subir": "Más volumen.", "bajar": "Bajando el volumen.",
                                  "silencio": "Listo."}[action]}

    m = re.fullmatch(SEARCH_VERBS + r" (.+?) en (youtube|google|internet|wikipedia|spotify|github|mapas|google maps)", text)
    if m and perms.get("links"):
        query, site = m.group(1).strip(), m.group(2)
        query = re.sub(r"^(?:a|al|videos? de|musica de|canciones de|la cancion|el video de|sobre)\s+", "", query)
        return {"kind": "link", "arg": SEARCH[site].format(urllib.parse.quote_plus(query)),
                "reply": _say(f"Buscando «{query}» en {site}.", f"Te busco {query} en {site}.")}

    m = re.fullmatch(CLOSE_VERBS + r" (?:la ventana de |la ventana del |la app de |el programa )?(.+)", text)
    if m and full:
        target = ARTICLE.sub("", m.group(1)).strip()
        if target and len(target) <= 30 and target not in ("todo", "todas", "todas las ventanas", "esto", "eso", "sesion"):
            return {"kind": "close", "arg": target, "reply": _say(f"Cerrando {target}.", f"Fuera {target}.")}

    m = re.fullmatch(OPEN_VERBS + r" (.+)", text)
    if m:
        return _open_target(m.group(1), cfg)
    return None


def _caesar(action):
    """Kaesar responde a las ordenes rapidas como Julio Cesar."""
    kind, arg, reply = action["kind"], action.get("arg"), action.get("reply", "")
    search = re.match(r"^(?:Buscando «(.+)»|Te busco (.+)) en (.+?)\.$", reply)
    opened = re.match(r"^(?:Abriendo |Te abro |Ahí va |Listo, abro |Va, )(.+?)\.$|^(.+?), en camino\.$", reply)
    if search:
        query, site = search.group(1) or search.group(2), search.group(3)
        reply = _say(f"Envío exploradores a {site} a buscar «{query}».", f"Que busquen «{query}» en {site}.")
    elif kind in ("app", "link") and opened:
        what = opened.group(1) or opened.group(2)
        reply = _say(f"{what}. César no hace esperar.", f"Que avance la legión: abro {what}.",
                     f"{what}, a tus órdenes, legado.", f"Abro {what}. Veni, vidi, abrí.",
                     f"Ordenado: {what}.")
    elif kind == "dance":
        reply = _say("Ni en las Saturnales bailaba así.", "Que lo vea el Senado.",
                     "César también sabe celebrar un triunfo.")
    elif kind == "close" and arg:
        reply = _say(f"{arg} ha caído.", f"Cerrado {arg}. Alea iacta est.", f"{arg}, derrotado.")
    elif kind == "say" and reply.startswith("Hoy es"):
        reply += _say(" Según el calendario que yo reformé, de nada.", "", "")
    elif kind == "say" and reply.startswith("Son las"):
        reply += _say(" El tiempo no se detiene, ni siquiera por César.", "", "")
    elif kind == "media":
        reply = _say(reply, "Que suenen las trompetas." if arg == "play" else reply)
    action["reply"] = reply
    return action


def route(text, cfg):
    """Lista de acciones si TODO el texto son ordenes simples; si no, None (lo contesta la IA)."""
    actions = _route(text, cfg)
    if actions and cfg.get("avatar", "kaesar") == "kaesar":
        actions = [_caesar(a) for a in actions]
    return actions


# ---------------------------------------------------------------- amigos
_WHO = r"(?P<who>[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9][\wÁÉÍÓÚÜÑáéíóúüñ .'-]{0,30}?)"
FRIEND_PATTERNS = [
    ("friend_msg", re.compile(r"^(?:dile|d[ií]gale|m[aá]ndale|escr[ií]bele|env[ií]ale|av[ií]sale|cu[eé]ntale)\s+a\s+"
                              + _WHO + r"\s+que\s+(?P<msg>.+)$", re.I | re.S)),
    ("friend_msg", re.compile(r"^(?:manda|env[ií]a|escribe)(?:le)?\s+(?:un\s+)?mensaje\s+a\s+" + _WHO
                              + r"\s*[:,]\s*(?P<msg>.+)$", re.I | re.S)),
    ("friend_dance", re.compile(r"^(?:baila|bailemos|bailen)\s+con\s+" + _WHO + r"[.!]*$", re.I)),
    ("friend_wave", re.compile(r"^(?:saluda|sal[uú]dale|sal[uú]dame)\s+a\s+" + _WHO + r"[.!]*$", re.I)),
    ("friend_skin", re.compile(r"^(?:m[aá]nda(?:le)?|env[ií]a(?:le)?|p[aá]sa(?:le)?|comparte|ens[eé][ñn]a(?:le)?)\s+"
                               r"(?:mi|tu|este|el|su)\s+(?:skin|aspecto|personaje|disfraz)"
                               r"(?:\s+(?:de\s+)?(?P<msg>[\wÁÉÍÓÚÑáéíóúñ -]{2,30}?))?\s+(?:a|con)\s+" + _WHO + r"[.!]*$", re.I)),
    ("friend_list", re.compile(r"^(?:(?:qui[eé]n(?:es)?\s+(?:est[aá]n?|hay)\s+(?:conectad[oa]s?|en\s+l[ií]nea))"
                               r"|(?:mis\s+amigos)|(?:qui[eé]n(?:es)?\s+de\s+mis\s+amigos.*))[?¿!.]*$", re.I)),
    ("friend_inbox", re.compile(r"^(?:l[eé]e(?:me)?|mu[eé]strame|ens[eé][ñn]ame|tengo)\s+(?:mis\s+|los\s+)?"
                                r"(?:[uú]ltimos\s+)?mensajes[?¿!.]*$", re.I)),
]
_CALL = re.compile(r"^\s*(?:(?:oye|hey|ey|kaesar|c[eé]sar|caesar|kaiser|nyra)\b[\s,]*)+", re.I)


def _friends(text, cfg):
    """Ordenes para el grupo de amigos (se miran sobre la frase entera, con su texto original)."""
    f = cfg.get("friends") or {}
    if not (f.get("enabled") and f.get("group")):
        return None
    name = re.escape(cfg.get("name") or "")
    raw = _CALL.sub("", text.strip())
    if name:
        raw = re.sub(r"^\s*" + name + r"\b[\s,]*", "", raw, flags=re.I)
    raw = raw.strip().lstrip("¿¡ ")
    for kind, pattern in FRIEND_PATTERNS:
        m = pattern.match(raw)
        if m:
            groups = m.groupdict()
            msg = (groups.get("msg") or "").strip()
            if msg:
                msg = msg[0].upper() + msg[1:]
            return {"kind": kind, "who": (groups.get("who") or "").strip(" .,"), "text": msg, "reply": ""}
    return None


def _route(text, cfg):
    if not cfg.get("fast_commands", True):
        return None
    friend = _friends(text, cfg)
    if friend:
        return [friend]
    text = _strip(text, cfg.get("name"))
    if not text or len(text) > 120:
        return None
    action = _one(text, cfg)
    if action:
        return [action]
    # «abre Spotify y sube el volumen», «abre firefox y la terminal»
    parts = [p.strip() for p in re.split(r",\s*|\s+y\s+(?:luego\s+|despues\s+)?|\s+luego\s+|\s+despues\s+", text) if p.strip()]
    if 2 <= len(parts) <= 4:
        verb = re.match(OPEN_VERBS + r"\s", parts[0] + " ")
        actions = []
        for i, part in enumerate(parts):
            act = _one(part, cfg)
            if act is None and i > 0 and verb:          # «abre firefox y la terminal»
                act = _one(verb.group(0).strip() + " " + part, cfg)
            if act is None:
                return None
            actions.append(act)
        return actions
    return None


def needs_pc(text):
    """¿Parece una tarea que hay que hacer en el PC (y no solo una charla)?"""
    return bool(PC_WORDS.search(norm(text)))
