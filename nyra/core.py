"""Logica comun del personaje (Linux y Windows): conversacion, cerebros, voz, permisos y auto-mejora.

La interfaz de cada sistema hereda de `Companion` y pone las piezas visibles:
main.py (GTK 4 + layer-shell, Linux Wayland) y win_main.py (Qt, Windows). Asi
el personaje se comporta igual en los dos sitios y una mejora hecha aqui sirve
para ambos.

La interfaz debe ofrecer estos metodos («ganchos»):
  later(ms, fn) -> id         ejecutar fn una vez dentro de ms milisegundos (hilo de la interfaz)
  cancel_later(id)
  in_ui(fn, *args)            llevar una llamada desde otro hilo al hilo de la interfaz
  ui_text(texto)              texto principal de la burbuja
  ui_status(texto | None)     linea de estado (None la esconde)
  ui_bubble(visible), ui_bubble_visible()
  ui_scroll(end)              burbuja al principio (end=False) o al final (True)
  ui_confirm(detalle, opciones | None)   botones de permiso; None los quita
  ui_mic(encendido)
  ui_keyboard(tomar)          soltar el teclado mientras maneja el PC (False) y recuperarlo (True)
  chat_visible(), open_chat(), close_chat(), focus_entry()
  menu_visible(), popup_menu()
  max_x(), max_y()            limites de movimiento (self.x desde la izquierda, self.y = altura sobre el suelo)
  apply_position()            aplicar self.x y self.y
  screen_info() -> dict       monitor del personaje en pixeles reales: x, y, w, h, layout_w, layout_h
  _set_hidden(oculto)         invisible un instante (para las capturas de pantalla)
  _move_cursor(x, y, pulsado, hecho), _hide_cursor()   su cursor propio
  open_settings(pagina=None), settings_win
  open_path(ruta), quit_app()
"""

import math
import os
import random
import re
import subprocess
import sys
import time
import unicodedata

import apps
import brain as brains
import config as nyra_config
import friends as nyra_friends
import improve
import router
import sprite
import updater
import voice as nyra_voice

HERE = os.path.dirname(os.path.abspath(__file__))
IDLE, WALK, DANCE = "idle", "walk", "dance"


def _norm(text):
    text = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def theme_colors(cfg):
    """Colores de la burbuja y el chat segun el personaje: marco, acento, tinta (texto sobre el marco)
    y fondo (r, g, b, a). None si algun color guardado no es valido."""
    skin = nyra_config.avatar(cfg).get("skin")
    if skin or cfg.get("avatar", "kaesar") == "kaesar":
        colors = (dict(skin["colors"]) if skin else
                  dict(nyra_config.DEFAULT_STATUE_COLORS, **(cfg.get("statue_colors") or {})))
        frame, accent, ink = colors["light"], colors["accent"], colors["dark"]
        try:
            r, g, b = sprite.hex_to_rgb(colors["dark"])
        except (ValueError, TypeError):
            r, g, b = sprite.hex_to_rgb(nyra_config.DEFAULT_STATUE_COLORS["dark"])
        bg = (int(r * 255 * 0.7), int(g * 255 * 0.7), int(b * 255 * 0.7), 0.96)
    else:
        colors = dict(nyra_config.DEFAULT_COLORS, **(cfg.get("colors") or {}))
        frame, accent, ink, bg = colors["hair2"], colors["neon"], "#10140a", (12, 10, 22, 0.95)
    for value in (frame, accent, ink):                 # solo colores validos llegan a la interfaz
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(value)):
            return None
    return {"frame": frame, "accent": accent, "ink": ink, "bg": bg}


class Companion:
    """Estado y comportamiento del personaje. Ver los ganchos en la cabecera del modulo."""

    def init_state(self, smoke=False):
        self.smoke = smoke
        self.cfg = nyra_config.load()
        self.brains = {"claude": brains.ClaudeBrain(self.cfg), "ollama": brains.OllamaBrain(self.cfg)}
        self.improver = improve.Improver(self.cfg)
        self.settings_win = None
        self.sprites = None
        import statue
        self.statue = statue.StatueSet()
        self._last_avatar = None
        self.scale = 3
        self.x = 0.0
        self.y = 0.0                  # altura sobre el suelo (0 = de pie sobre la barra)
        self.placed = False
        self.target_x = 0.0
        self.target_y = 0.0
        self.facing = 1
        self.state = IDLE
        self.tick = 0
        now = time.time()
        self.next_decision = now + 4
        self.dance_until = self.happy_until = self.wave_until = self.blink_until = 0
        self.next_blink = now + 3
        self.hovered = False
        self.busy = False
        self.busy_brain = None
        self.quiet = False
        self.talking = False          # mueve la boca (texto llegando o voz sonando)
        self.speaking = False         # su voz esta sonando
        self.listening = False        # el micro te esta escuchando
        self.improving = False
        self.bubble_hide_at = 0
        self.drag_ok = False
        self.drag_moved = False
        self.drag_start_x = 0.0
        self.drag_start_y = 0.0
        self.last_fact = now
        self.app_names = None
        self.app_names_at = 0
        self.req = {"t0": 0, "first": None, "text": "", "brain": None, "mode": "", "keep": True,
                    "escalated": False, "done_tags": set(), "spoken": "", "launches": 0, "notes": []}
        self.confirm_cb = None
        self.confirm_timer = 0
        self.hidden = False
        self.friends = nyra_friends.Friends(self.cfg, self.on_friend_event, lambda fn, *a: self.in_ui(fn, *a))
        self._social_key = None

    # ------------------------------------------------------------ aspecto

    def apply_avatar(self):
        """Elige como se dibuja segun Ajustes (tus dibujos, el busto o Nyra) y el tamaño."""
        cfg = self.cfg
        self.scale = max(2, min(8, int(cfg.get("scale", 3))))
        sprite.set_colors(cfg.get("colors"))
        custom = sprite.SpriteSet(cfg["sprites_dir"]) if cfg.get("sprites_dir") else None
        skin = nyra_config.avatar(cfg).get("skin")
        if custom and custom.ok():
            self.sprites = custom                        # tus propios dibujos mandan sobre el avatar
        elif skin:                                       # un skin del workshop
            if getattr(self, "_skin_key", None) != (skin["id"], skin["version"], skin["style"]):
                import statue
                self._skin_key = (skin["id"], skin["version"], skin["style"])
                poses = os.path.join(skin["folder"], "poses")
                self._skin_sprites = (statue.StatueSet(poses) if skin["style"] == "dither"
                                      else sprite.SpriteSet(poses))
            if skin["style"] == "dither":
                self._skin_sprites.set_colors(skin["colors"])
            self.sprites = self._skin_sprites if self._skin_sprites.ok() else self.statue
        elif cfg.get("avatar", "kaesar") == "kaesar" and self.statue.ok():
            self.statue.set_colors(cfg.get("statue_colors"))
            self.sprites = self.statue
        else:
            self.sprites = None                          # Nyra, dibujada en vectores
        if self._last_avatar not in (None, cfg.get("avatar")):
            for b in self.brains.values():               # otro personaje: conversacion nueva
                try:
                    b.reset()
                except Exception:
                    pass
        self._last_avatar = cfg.get("avatar")
        if cfg.get("brain") not in self.brains:
            cfg["brain"] = "claude"

    def is_dithered(self):
        """¿Se dibuja con el tramado de puntos (Kaesar o un skin «dither»)?"""
        import statue
        return isinstance(self.sprites, statue.StatueSet)

    def paint(self, ctx, headroom):
        """Dibuja el personaje con cairo en (0, 0); `headroom` es el margen de arriba en unidades de sprite."""
        if self.hidden:
            return
        bob = 0.0
        if self.y > 2 and self.state != DANCE:
            bob = 1.3 * math.sin(self.tick * 0.07)        # levitando: sube y baja despacio
        elif self.state == IDLE and not self.talking:
            bob = 0.5 * math.sin(self.tick * 0.12)
        elif self.state == DANCE:
            bob = 1.2 * abs(math.sin(self.tick * 0.45))
        elif self.state == WALK:
            bob = 0.4 * abs(math.sin(self.tick * 0.6))
        pose = self.current_pose()
        oy = (headroom + bob) * self.scale
        effects = bool(self.cfg.get("effects", True))
        if self.is_dithered():
            self.sprites.render(ctx, pose, self.scale, 0, oy, self.facing, effects=effects)
        elif self.sprites:
            self.sprites.render(ctx, pose, self.scale, 0, oy, self.facing)
        else:
            sprite.render(ctx, pose, self.scale, 0, oy, self.facing, effects=effects)

    # ------------------------------------------------------------ comportamiento

    def behave(self):
        """Un paso del bucle (cada 33 ms): parpadear, pasear, bailar, esconder la burbuja, datos curiosos."""
        self.tick += 1
        now = time.time()
        max_x = self.max_x()
        if now > self.next_blink:
            self.blink_until = now + 0.14
            self.next_blink = now + random.uniform(2.5, 6)

        chatting = (self.chat_visible() or self.busy or self.listening or self.speaking
                    or self.improving or self.confirm_cb is not None)
        still = chatting or self.hovered or self.drag_ok or self.menu_visible()
        if self.state == DANCE and now > self.dance_until:
            self.state = IDLE
            self.next_decision = now + 3
        roam_screen = self.cfg.get("roam", "screen") == "screen"
        max_y = self.max_y() if roam_screen else 0
        if self.state == WALK:
            if still or not self.cfg.get("walk", True):
                self.state = IDLE
            else:
                step = float(self.cfg.get("walk_speed", 2.0))
                dx, dy = self.target_x - self.x, self.target_y - self.y
                dist = math.hypot(dx, dy)
                if dist <= step:
                    self.x, self.y = self.target_x, self.target_y
                    self.state = IDLE
                    self.next_decision = now + random.uniform(4, 11)
                else:
                    self.x += step * dx / dist
                    self.y += step * dy / dist
                    if abs(dx) > 0.5:
                        self.facing = 1 if dx > 0 else -1
                self.apply_position()
        elif (self.state == IDLE and self.placed and not still
              and self.cfg.get("walk", True) and now > self.next_decision):
            if random.random() < 0.7:
                self.target_x = random.uniform(0, max_x)
                # Por toda la pantalla: a veces vuelve al suelo y a veces sube a cualquier altura.
                self.target_y = random.uniform(0, max_y) if roam_screen and random.random() < 0.6 else 0.0
                self.state = WALK
            else:
                self.next_decision = now + random.uniform(3, 8)
                if random.random() < 0.15:
                    self.dance(3)

        if self.y > 0 and not roam_screen and self.state != WALK and not self.drag_ok:
            self.y = max(0.0, self.y - 7)        # «solo por abajo»: si lo sueltas en el aire, baja planeando
            self.apply_position()
        if self.x > max_x or (roam_screen and self.y > max(max_y, 0)):
            self.x = min(self.x, max_x)          # cambio de resolucion o de monitor
            self.y = min(self.y, max(max_y, 0))
            self.apply_position()

        if self.bubble_hide_at and now > self.bubble_hide_at and not self.busy and self.confirm_cb is None:
            self.bubble_hide_at = 0
            self.ui_bubble(False)

        minutes = float(self.cfg.get("fun_facts_minutes") or 0)
        if (minutes > 0 and now - self.last_fact > minutes * 60 and not chatting
                and not self.ui_bubble_visible() and self.settings_win is None and not self.smoke):
            self.fun_fact()

    def click(self):
        """Clic (sin arrastrar) sobre el personaje."""
        if self.busy or self.improving:
            self.popup_menu()                  # ocupado: el clic ofrece «Detener»
        elif self.chat_visible() and self.chat_focused():
            self.close_chat()
        else:
            self.open_chat()                   # abre el chat o, si ya estaba, le devuelve el teclado

    def handle_entry(self, text):
        """Lo que escribes en el cuadro de chat: ordenes con «/» o una peticion."""
        text = (text or "").strip()
        if not text:
            return
        cmd = _norm(text)
        if cmd in ("/baila", "/bailar"):
            self.dance()
        elif cmd == "/dato":
            self.fun_fact(manual=True)
        elif cmd in ("/claude", "/ollama"):
            self.set_brain(cmd[1:])
        elif cmd == "/nuevo":
            self.reset_chat()
        elif cmd == "/ajustes":
            self.open_settings()
        elif cmd in ("/voz", "/escucha"):
            self.listen_toggle()
        elif cmd.startswith("/mejora"):
            self.start_improvement(text[len("/mejora"):].strip())
        elif cmd in ("/actualizar", "/actualizaciones"):
            self.check_updates(manual=True)
        elif cmd == "/deshacer":
            self.undo_improvement()
        elif cmd == "/salir":
            self.quit_app()
        else:
            self.ask(text)

    def greeting(self):
        user = self.cfg.get("user_name")
        if improve.consume_rollback_notice():
            return "La última mejora falló al arrancar, así que volví a mi versión anterior. Todo en orden."
        hello = f"¡Hola{', ' + user if user else ''}! Soy {nyra_config.who(self.cfg)}. "
        return hello + "Haz clic en mí para hablar, o clic derecho para ver el menú."

    # ------------------------------------------------------------ amigos
    def apply_social(self):
        """Conecta, reconecta o desconecta el grupo de amigos segun Ajustes."""
        if self.smoke:
            return
        f = self.cfg.get("friends") or {}
        key = (bool(f.get("enabled")), f.get("group") or "", f.get("server") or "")
        if key == self._social_key:
            return
        self._social_key = key
        if self.friends.ready():
            self.friends.start()
        else:
            self.friends.stop()
        self._update_friend_names()

    def stop_social(self):
        self.friends.stop(say_bye=True)

    def _update_friend_names(self):
        brains.FRIEND_NAMES[:] = sorted({p["name"] for p in self.friends.known()})[:12]

    def on_friend_event(self, kind, data):
        settings = self.cfg.get("friends") or {}
        if kind == "message":
            if self.confirm_cb is not None or self.busy:          # no interrumpir: se muestra un poco despues
                self.later(4000, lambda: self.on_friend_event(kind, data))
                return
            self.say(f"✉ {data['name']}: {data['text']}", max(8, min(30, len(data["text"]) / 10)), speak=False)
            self.happy_until = time.time() + 2
            if settings.get("speak", True):
                self.speak(f"Mensaje de {data['name']}: {data['text']}")
        elif kind == "emote" and settings.get("emotes", True):
            if data["emote"] == "dance":
                self.dance(4)
                text = f"{data['name']} me ha mandado a bailar."
            else:
                self.wave_until = time.time() + 2.5
                text = f"{data['name']} te saluda."
            if not (self.busy or self.confirm_cb):
                self.say(text, 4, speak=False)
        elif kind == "skin":
            self._skin_offer(data)
        elif kind == "online":
            self._update_friend_names()
            if settings.get("announce", True) and not (self.busy or self.confirm_cb or self.chat_visible()):
                self.say(f"{data['name']} se ha conectado.", 4, speak=False)
        elif kind == "error":
            self.say(data["text"], 6)

    def _skin_offer(self, item):
        """Un amigo te ofrece un skin: se pregunta siempre antes de instalarlo."""
        if self.busy or self.improving or self.confirm_cb is not None:
            self.later(6000, lambda: self._skin_offer(item))
            return
        sk = item["skin"]

        def answered(value):
            if value in ("install", "use"):
                self._install_offered_skin(item, use=value == "use")
                return True
            return False
        self.ask_confirm(f"{item['name']} te manda el skin «{sk['name']}» (de {sk['author']}). ¿Lo instalo?",
                         "Un skin solo trae imágenes y una forma de ser; no puede ejecutar nada en tu PC.",
                         [("No, gracias", "no", "no"), ("Instalar", "install", None), ("Instalar y usar", "use", "yes")],
                         answered, timeout=300)

    def _install_offered_skin(self, item, use):
        import threading
        import skins
        self.ui_text(f"Descargando «{item['skin']['name']}»…")
        repo = (self.cfg.get("updates") or {}).get("repo") or updater.DEFAULT_REPO

        def work():
            try:
                meta = skins.install_zip(self.friends.fetch_skin(item, repo))
                self.in_ui(self._skin_installed, meta, use)
            except Exception as e:
                self.in_ui(self.say, f"No pude instalar el skin: {e}", 8)
        threading.Thread(target=work, daemon=True).start()

    def _skin_installed(self, meta, use):
        if use:
            self.cfg["avatar"] = "skin:" + meta["id"]
            nyra_config.save(self.cfg)
            self.apply_config()
            self.say(f"Listo, ahora soy {meta['name']}.", 5)
        else:
            self.say(f"Instalé «{meta['name']}». Lo tienes en Ajustes → Workshop.", 6)
        win = self.settings_win
        if win is not None and hasattr(win, "skins_changed"):
            win.skins_changed()

    def share_skin(self, skin_id, to="*", done=None):
        """Ofrece un skin instalado a tu grupo (o a un amigo). done(ok, texto) se llama en la interfaz."""
        import threading
        import skins
        done = done or (lambda ok, text: self.say(text, 6))
        if not self.friends.ready() or not self.friends.fernet:
            done(False, "Primero únete a un grupo en Ajustes → Amigos.")
            return
        meta = skins.get(skin_id)
        if not meta:
            done(False, "Ese skin no está instalado.")
            return
        repo = (self.cfg.get("updates") or {}).get("repo") or updater.DEFAULT_REPO
        who = self.friends.name_of(to)

        def work():
            try:
                published = any(e["id"] == meta["id"] and e["version"] == meta["version"]
                                for e in skins.catalog(repo, timeout=8))
            except Exception:
                published = False
            try:
                ok, msg = self.friends.send_skin(to, meta, None if published else skins.pack(skin_id))
            except skins.SkinError as e:
                ok, msg = False, str(e)
            self.in_ui(done, ok, msg or f"Le ofrecí «{meta['name']}» a {who}. Le preguntará antes de instalarlo.")
        threading.Thread(target=work, daemon=True).start()

    def _friend_action(self, act):
        """Ordenes del router para el grupo. Devuelve (ok, texto para mostrar)."""
        f = self.friends
        if not f.ready():
            return False, "Primero únete a un grupo en Ajustes → Amigos."
        kind = act["kind"]
        if kind == "friend_list":
            online = f.online()
            if not online:
                return True, "Ahora mismo no hay ningún amigo conectado."
            return True, "Conectados: " + ", ".join(f"{p['name']} ({p.get('char') or '?'})" for p in online) + "."
        if kind == "friend_inbox":
            items = list(f.inbox)[-4:]
            if not items:
                return True, "No tienes mensajes de tus amigos."
            return True, "  ·  ".join(f"{i['name']}: {i['text']}" for i in items)
        to = f.find(act.get("who", ""))
        if to is None:
            known = ", ".join(p["name"] for p in f.known()) or "nadie todavía"
            return False, f"No conozco a «{act.get('who')}» en tu grupo. Conozco a: {known}."
        if kind == "friend_skin":
            import skins
            wanted = _norm(act.get("text") or "").strip()
            skin = None
            if wanted:
                skin = next((s for s in skins.installed()
                             if wanted in (s["id"], _norm(s["name"]), _norm(s["name"]).replace(" ", "-"))), None)
            elif (self.cfg.get("avatar") or "").startswith("skin:"):
                skin = skins.get(self.cfg["avatar"][5:])
            if not skin:
                return False, ("Ahora mismo no llevas ningún skin del Workshop. Dime cuál: «mándale el skin "
                               "Marco Aurelio a Juan», o usa Ajustes → Workshop → Enviar.")
            self.share_skin(skin["id"], to)
            return True, f"Enviándole «{skin['name']}» a {f.name_of(to)}…"
        if kind == "friend_msg":
            f.send_text(to, act["text"])
            return True, f"Enviado a {f.name_of(to)}."
        if kind in ("friend_dance", "friend_wave"):
            emote = "dance" if kind == "friend_dance" else "wave"
            f.send_emote(to, emote)
            if emote == "dance":
                self.dance(4)
            else:
                self.wave_until = time.time() + 2.5
            return True, ("¡A bailar con " if emote == "dance" else "Saludo enviado a ") + f.name_of(to) + (
                "!" if emote == "dance" else ".")
        return False, ""

    # ------------------------------------------------------------ actualizaciones
    def schedule_update_checks(self):
        """Primera comprobacion al minuto de arrancar y despues cada 6 horas (en silencio)."""
        if self.smoke:
            return
        self.later(45 * 1000, self._periodic_update_check)

    def _periodic_update_check(self):
        if (self.cfg.get("updates") or {}).get("auto", True):
            self.check_updates(manual=False)
        self.later(6 * 3600 * 1000, self._periodic_update_check)

    def check_updates(self, manual=True):
        """Mira en GitHub si hay una version nueva. En silencio salvo que la haya (o que lo pidas tu)."""
        import threading

        def work():
            try:
                release = updater.check(self.cfg)
            except Exception as e:
                if manual:
                    self.in_ui(self.say, f"No pude comprobar si hay actualizaciones: {e}", 7)
                return
            self.in_ui(self._update_found, release, manual)
        threading.Thread(target=work, daemon=True).start()

    def _update_found(self, release, manual):
        settings = self.cfg.setdefault("updates", {})
        if release is None:
            if manual:
                self.say(f"Estás en la última versión ({nyra_config.VERSION}).", 5)
            return
        if not manual and settings.get("skip") == release["version"]:
            return
        if self.busy or self.improving or self.confirm_cb is not None:       # luego, sin interrumpir
            self.later(5 * 60 * 1000, lambda: self._update_found(release, manual))
            return
        notes = release["notes"][:350] + ("…" if len(release["notes"]) > 350 else "")

        def answered(value):
            if value == "yes":
                self.later(300, lambda: self._install_update(release))
            elif value == "skip":
                settings["skip"] = release["version"]
                nyra_config.save(self.cfg)
            return False
        self.ask_confirm(f"Hay una versión nueva: {release['version']} (tienes la {nyra_config.VERSION}). "
                         "¿La instalo? La pruebo antes y, si algo falla, vuelvo sola a esta.",
                         notes or "Sin notas de la versión.",
                         [("Ahora no", "no", "no"), ("Saltar esta", "skip", None), ("Actualizar", "yes", "yes")],
                         answered, timeout=600)
        self.speak("Hay una versión nueva disponible.")

    def _install_update(self, release):
        import threading
        if self.busy or self.improving:
            self.say("Espera a que termine lo que estoy haciendo y vuelve a intentarlo.", 5)
            return
        self.improving = True
        self.ui_text(f"Actualizando a la versión {release['version']}…")
        self.ui_bubble(True)
        self.bubble_hide_at = 0

        def status(text):
            self.in_ui(self.set_status, text)

        def work():
            ok, msg = updater.prepare(release, status)
            if ok:
                ok, msg = updater.apply(status)
            self.in_ui(self._update_done, ok, msg, release)
        threading.Thread(target=work, daemon=True).start()

    def _update_done(self, ok, msg, release):
        self.improving = False
        self.ui_status(None)
        if not ok:
            self.say(msg, 14)
            return
        self.say(f"Listo: ahora soy la versión {release['version']}. Me reinicio en un momento…", 6)
        self.later(2500, self.restart)

    def restart(self):
        """Se cierra y vuelve a abrirse (a traves del lanzador, que vigila que arranque bien)."""
        launcher = os.environ.get("NYRA_LAUNCHER")
        if nyra_config.IS_WINDOWS:
            if launcher and os.path.isfile(launcher):
                cmd = [sys.executable, launcher]
            else:
                cmd = [sys.executable, os.path.join(HERE, nyra_config.ENTRY)]
            code = ("import subprocess, sys, time; time.sleep(1.5); "
                    "subprocess.Popen(sys.argv[1:], creationflags=0x00000008)")
            subprocess.Popen([nyra_config.console_python(), "-c", code] + cmd,
                             env=nyra_config.child_env(), **nyra_config.hidden())
        else:
            cmd = [launcher] if launcher and os.access(launcher, os.X_OK) else [sys.executable, os.path.join(HERE, "main.py")]
            subprocess.Popen(["sh", "-c", 'sleep 1.5; exec "$@"', "nyra-restart"] + cmd, env=nyra_config.child_env(),
                             start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.quit_app()

    # ------------------------------------------------------------ conversacion

    def current_pose(self):
        arms, legs, eyes, mouth, note = "down", "stand", "open", "closed", False
        now = time.time()
        if self.state == WALK:
            legs = "walk1" if (self.tick // 5) % 2 == 0 else "walk2"
        elif self.state == DANCE:
            seq = [("up", "apart"), ("out", "kick"), ("wave", "apart"), ("out", "stand")]
            arms, legs = seq[(self.tick // 7) % 4]
            eyes, mouth, note = "happy", "smile", True
        if now < self.wave_until:
            arms = "wave"
        if now < self.happy_until or (self.hovered and self.state == IDLE) or self.listening:
            eyes, mouth = "happy", "smile"
        if self.talking or self.speaking:
            mouth = "open" if (self.tick // 3) % 2 == 0 else "closed"
        if now < self.blink_until and eyes == "open":
            eyes = "blink"
        return sprite.build(arms=arms, legs=legs, eyes=eyes, mouth=mouth, note=note,
                            note_flip=(self.tick // 14) % 2 == 1)

    def say(self, text, seconds=None, speak=False):
        self.ui_text(text)
        self.ui_status(None)
        self.ui_bubble(True)
        if seconds is None:
            seconds = max(7, min(40, len(text) / 12))
        self.bubble_hide_at = time.time() + seconds
        self.ui_scroll(end=False)
        if speak:
            self.speak(text)

    def set_status(self, text):
        self.ui_status(text)
        self.ui_bubble(True)
        self.bubble_hide_at = 0

    def dance(self, seconds=6):
        self.state = DANCE
        self.dance_until = time.time() + seconds

    def set_brain(self, name):
        self.cfg["brain"] = name
        nyra_config.save(self.cfg)
        self.apply_config()
        ok = self.brains[name].available()
        self.say(f"Cerebro cambiado a {self.brains[name].label}." +
                 ("" if ok else " Ojo: ahora mismo no está disponible; revisa Ajustes → Cerebro."))

    def toggle_brain(self):
        self.set_brain("ollama" if self.cfg["brain"] == "claude" else "claude")

    def reset_chat(self):
        for b in self.brains.values():
            b.reset()
        self.say("Listo, empezamos de cero.", 4)

    def cancel(self):
        """Detiene lo que este haciendo: pensar, hablar, escuchar o mejorarse."""
        if self.busy and self.busy_brain:
            self.busy_brain.cancel()
        if self.improving:
            self.improver.cancel()
        if self.listening:
            self.voice.send("cancel")
        self.voice.send("shutup")
        if self.confirm_cb:
            self._answer_confirm("no")

    def fun_fact(self, manual=False):
        self.last_fact = time.time()
        if self.busy:
            return
        choice = self.cfg.get("fun_facts_brain", "ollama")
        b = self.brains.get(choice) or self.brains[self.cfg["brain"]]
        if choice == "ollama" and not b.available():
            if not manual:
                return      # sin Ollama no molesta ni gasta el plan de Claude
            b = self.brains[self.cfg["brain"]]
        if self.cfg.get("avatar", "kaesar") == "kaesar":
            prompt = ("Cuéntame, como César, un dato curioso, sorprendente y verdadero en una o dos "
                      "frases: de tu vida, de Roma o del mundo antiguo, o algo moderno que te asombre "
                      "comparado con tu época. Solo el dato, sin saludar y sin etiquetas.")
        else:
            prompt = ("Cuéntame un dato curioso, sorprendente y verdadero (ciencia, historia, "
                      "tecnología o naturaleza) en una o dos frases. Solo el dato, sin saludar "
                      "y sin etiquetas.")
        self._run_brain(b, prompt, keep_history=False, quiet=not manual)

    def ask(self, text):
        """Atiende una peticion: primero el atajo local (instantaneo); si no encaja, la IA."""
        t0 = time.time()
        actions = router.route(text, self.cfg)
        if actions:
            self._run_local(actions, t0)
            return
        b = self.brains[self.cfg["brain"]]
        wants_pc = isinstance(b, brains.ClaudeBrain) and brains.full_control(self.cfg) and router.needs_pc(text)
        self._run_brain(b, text, keep_history=True, wants_pc=wants_pc)

    def _run_local(self, actions, t0):
        """Ejecuta las ordenes simples que entendio router.py, sin preguntar a la IA."""
        if self.busy or self.improving:
            self.say("Dame un momento, sigo con lo anterior.", 4)
            return
        self.voice.send("shutup")
        replies, errors = [], []
        for act in actions:
            kind, arg = act["kind"], act.get("arg")
            ok, msg = True, ""
            if kind == "app":
                ok, msg = apps.open_app(arg, app=act.get("app"))
            elif kind == "link":
                ok, msg = apps.open_link(arg)
            elif kind == "media":
                ok, msg = apps.media(arg)
            elif kind == "volume":
                ok, msg = apps.volume(arg)
            elif kind == "dance":
                self.dance()
            elif kind.startswith("friend_"):
                ok, msg = self._friend_action(act)
                act["reply"] = msg
            elif kind == "close":
                if nyra_config.IS_WINDOWS:
                    import win_control as control
                else:
                    import control
                try:
                    control.close_window(arg)
                except control.ControlError as e:
                    ok, msg = False, str(e)
            if ok:
                replies.append(act["reply"])
            else:
                errors.append(msg)
        self.happy_until = time.time() + 2
        text = " ".join(replies + errors)
        self.say(text, 4 if not errors else 9)
        self.speak(" ".join(replies))
        print(f"[tiempos] orden local en {(time.time() - t0) * 1000:.0f} ms: {text}", flush=True)

    def _apps_for_prompt(self):
        if not self.cfg["permissions"].get("apps"):
            return None
        if self.app_names is None or time.time() - self.app_names_at > 600:
            self.app_names = apps.app_names()
            self.app_names_at = time.time()
        return self.app_names

    def prewarm(self):
        """Deja el cerebro listo de antemano (Claude abierto, modelo de Ollama en memoria)."""
        if self.smoke or self.busy:
            return False
        b = self.brains.get(self.cfg.get("brain"))
        if b is not None:
            b.prewarm(app_list=self._apps_for_prompt() if isinstance(b, brains.ClaudeBrain) else None)
        return False

    def _run_brain(self, b, text, keep_history, quiet=False, wants_pc=False, escalated=False):
        if self.busy or self.improving:
            return
        self.voice.send("shutup")
        self.busy, self.busy_brain, self.quiet = True, b, quiet
        self.state = IDLE
        mode = b.mode_for(wants_pc) if isinstance(b, brains.ClaudeBrain) else "local"
        self.req = {"t0": time.time(), "first": None, "text": text, "brain": b, "mode": mode,
                    "keep": keep_history, "escalated": escalated, "done_tags": set(), "spoken": "",
                    "launches": 0, "notes": []}
        if mode == "control" and not self.smoke:
            # Mientras maneja el PC suelta el teclado: lo que escriba debe ir a la aplicacion, no a su chat.
            self.ui_keyboard(False)
        if not quiet:
            self.ui_text("…")
            self.set_status("manos a la obra…" if mode == "control" else "pensando…")
        b.ask(text,
              on_text=lambda t: self.in_ui(self._on_text, t),
              on_status=lambda s: self.in_ui(self._on_status, s),
              on_done=lambda t, e: self.in_ui(self._on_done, t, e),
              keep_history=keep_history, wants_pc=wants_pc,
              app_list=self._apps_for_prompt() if isinstance(b, brains.ClaudeBrain) else None)

    def _on_text(self, full):
        if not self.busy:
            return False
        req = self.req
        if req["first"] is None:
            req["first"] = time.time()
        if not self.quiet:
            self._run_new_tags(full)           # actua en cuanto la etiqueta esta completa
        shown = brains.clean(full)
        if shown:
            self.ui_text(shown)
            self.ui_status(None)
            self.ui_bubble(True)
            self.talking = True
            self.ui_scroll(end=True)
            if not self.quiet:
                self._speak_ready(shown)
        return False

    def _speak_ready(self, shown):
        """Dice en voz alta cada frase en cuanto esta completa, sin esperar al final."""
        req = self.req
        if not shown.startswith(req["spoken"]):
            req["spoken"] = ""                # empezo otro mensaje (tras usar una herramienta)
        rest = shown[len(req["spoken"]):]
        m = re.match(r"^(.*[.!?…])\s", rest, re.S)
        if m and m.group(1).strip():
            self.speak(m.group(1).strip())
            req["spoken"] += rest[:m.end()]

    def _on_status(self, status):
        if self.busy and not self.quiet:
            self.set_status(status)
            self.talking = False
        return False

    def _on_done(self, full, error):
        quiet, req = self.quiet, self.req
        self.busy, self.busy_brain, self.quiet, self.talking = False, None, False, False
        self.ui_status(None)
        self._hide_cursor()
        self.ui_keyboard(True)
        now = time.time()
        first = f"{req['first'] - req['t0']:.1f} s" if req["first"] else "—"
        print(f"[tiempos] {req['brain'].label}/{req['mode']}: primera palabra {first}, total {now - req['t0']:.1f} s"
              + (f" (error: {error})" if error else ""), flush=True)
        self.later(800, self.prewarm)
        if error == "cancelled":
            self.ui_bubble(False)
            return False
        if error:
            if quiet:
                self.ui_bubble(False)
            else:
                self.say("⚠ " + error, 14)
            return False
        tags = [t[0].lower() for t in brains.TAG_RE.findall(full or "")]
        if "pc" in tags and not req["escalated"] and isinstance(req["brain"], brains.ClaudeBrain):
            # Pidio sus herramientas: repetimos la peticion en modo «manejar el PC».
            self._run_brain(req["brain"], req["text"], req["keep"], wants_pc=True, escalated=True)
            return False
        if not quiet:
            self._run_new_tags(full or "")
        notes = req["notes"]
        shown = brains.clean(full or "")
        self.say(((shown + "\n" if shown and notes else shown) + " ".join(notes)) or "…")
        if not quiet:
            if shown.startswith(req["spoken"]):
                self.speak(shown[len(req["spoken"]):].strip())
            elif not req["spoken"]:
                self.speak(shown)
        return False

    def _run_new_tags(self, text):
        """Ejecuta las etiquetas completas que aun no se ejecutaron en esta respuesta."""
        req = self.req
        for match in brains.TAG_RE.finditer(text):
            key = (_norm(match.group(1)), (match.group(2) or "").strip())
            if key in req["done_tags"] or key[0] == "pc":
                continue
            req["done_tags"].add(key)
            msg = self._exec_tag(*key)
            if msg and msg not in req["notes"]:
                req["notes"].append(msg)

    def _exec_tag(self, tag, arg):
        """Ejecuta una etiqueta respetando los permisos. Devuelve un aviso si no se pudo."""
        perms = self.cfg["permissions"]
        ok, msg = True, ""
        if tag in ("baila", "bailar"):
            self.dance()
        elif tag == "feliz":
            self.happy_until = time.time() + 4
        elif tag in ("saluda", "saludar"):
            self.wave_until = time.time() + 2.5
        elif tag == "enviar":
            who, _, text = (arg or "").partition("|")
            if not text.strip() or not self.friends.ready():
                return "(No pude enviar el mensaje: no estás en un grupo de amigos.)"
            to = self.friends.find(who.strip())
            if to is None:
                return f"(No conozco a «{who.strip()}» en tu grupo.)"
            self.friends.send_text(to, text.strip())
        elif tag == "mejora":
            if arg:
                self.later(600, lambda a=arg: self.propose_improvement(a))
        elif tag in ("abrir", "web"):
            if self.req["launches"] >= 3:
                return ""
            self.req["launches"] += 1
            if tag == "abrir":
                ok, msg = apps.open_app(arg) if perms.get("apps") else \
                    (False, "(No tengo permiso para abrir aplicaciones.)")
            else:
                ok, msg = apps.open_link(arg) if perms.get("links") else \
                    (False, "(No tengo permiso para abrir enlaces.)")
        elif tag == "musica":
            ok, msg = apps.media(arg) if perms.get("media") else \
                (False, "(No tengo permiso para controlar la música.)")
        elif tag == "volumen":
            ok, msg = apps.volume(arg) if perms.get("media") else \
                (False, "(No tengo permiso para cambiar el volumen.)")
        return "" if ok else msg

    # ------------------------------------------------------------ voz

    def speak(self, text):
        """Dice el texto en voz alta si la voz esta activada e instalada."""
        if self.smoke or not text or not self.cfg["voice"].get("speak") or not self.voice.running():
            return
        self.voice.send("say", text=text)

    def listen_toggle(self):
        if not nyra_voice.installed():
            self.say("Para hablarme por voz falta instalar mis oídos. Te abro Ajustes → Voz.", 7)
            self.open_settings("voice")
            return
        if not self.voice.running() and not self.voice.start(self.cfg):
            self.say("⚠ No pude iniciar el sistema de voz. Mira el registro en Ajustes → Sistema.", 8)
            return
        if self.listening:
            self.voice.send("stop")
        else:
            self.ui_text("")
            self.set_status("preparando el micrófono…")
            self.voice.send("listen")

    def on_voice_event(self, ev):
        kind = ev.get("ev")
        if kind == "state":
            state = ev.get("state")
            self.listening = state == "listening"
            self.ui_mic(self.listening)
            if state == "listening":
                self.state = IDLE
                self.ui_text("Te escucho…")
                self.set_status("habla; paro sola cuando termines")
            elif state == "transcribing":
                self.set_status("entendiendo lo que dijiste…")
            elif state == "loading":
                self.set_status(ev.get("detail", "preparando la voz…"))
        elif kind == "level" and self.listening:
            bars = int(min(1.0, float(ev.get("rms", 0)) * 4) * 12)
            self.ui_status("micrófono  " + "|" * bars + "·" * (12 - bars))
        elif kind == "wake":
            self.wave_until = time.time() + 1.2
        elif kind == "heard":
            text = (ev.get("text") or "").strip()
            self.ui_status(None)
            if not text:
                if not ev.get("wake"):
                    self.say("No te oí bien. ¿Me lo repites?", 4)
                return
            self.ui_text(f"«{text}»")
            if _norm(text).strip(" .!¡") in ("para", "detente", "callate", "silencio", "cancela", "basta"):
                self.cancel()
                self.ui_bubble(False)
            elif self.busy or self.improving:
                self.say("Dame un momento, sigo con lo anterior. Di «para» si quieres que lo deje.", 5)
            else:
                self.ask(text)
        elif kind == "speak_start":
            self.speaking = True
            self.bubble_hide_at = 0
        elif kind == "speak_end":
            self.speaking = False
            if not self.busy and self.confirm_cb is None:
                self.bubble_hide_at = time.time() + 5
        elif kind == "download":
            pct = ev.get("pct", 0)
            if pct >= 0 and not self.busy:
                self.set_status(f"descargando mi voz… {pct}%" if pct < 100 else "voz lista")
                if pct >= 100:
                    self.bubble_hide_at = time.time() + 3
        elif kind == "error":
            self.listening = False
            self.ui_mic(False)
            self.say("⚠ " + ev.get("msg", "Error de voz."), 10)
        if self.settings_win is not None:
            self.settings_win.on_voice_event(ev)

    # ------------------------------------------------------------ permisos en pantalla

    def ask_confirm(self, text, detail, options, callback, timeout=120):
        """Muestra una pregunta con botones en la burbuja. options: [(etiqueta, valor, clase_css)].
        callback(valor) se llama una sola vez; si nadie responde, con "no"."""
        if self.confirm_cb:
            self._answer_confirm("no")
        self.confirm_cb = callback
        self.ui_text(text)
        self.ui_status(None)
        # La interfaz pone un boton por opcion; al pulsarlo llama a self._answer_confirm(valor).
        # Los botones se activan tras 0,7 s para no aprobar nada sin querer con un doble clic.
        self.ui_confirm(detail or "", options)
        self.ui_bubble(True)
        self.bubble_hide_at = 0
        self.wave_until = time.time() + 1.5
        self.confirm_timer = self.later(timeout * 1000, lambda: self._answer_confirm("no", timed_out=True))

    def _answer_confirm(self, value, timed_out=False):
        callback, self.confirm_cb = self.confirm_cb, None
        if self.confirm_timer and not timed_out:
            self.cancel_later(self.confirm_timer)
        self.confirm_timer = 0
        self.ui_confirm(None, None)
        if self.chat_visible():
            self.focus_entry()                 # devolver el foco al cuadro de texto
        if callback is None:
            return
        keep_open = callback(value)
        if not keep_open and not self.busy and not self.improving:
            self.bubble_hide_at = time.time() + 4

    # ------------------------------------------------------------ canal con las herramientas

    def on_ipc(self, method, params, reply):
        """Peticiones del servidor de herramientas (nyra_mcp.py)."""
        if method == "info":
            reply(self.screen_info())
        elif method == "hide":          # para que no salga en la captura de pantalla
            self._set_hidden(True)
            self.later(150, lambda: reply({"ok": True}))
        elif method == "show":
            self._set_hidden(False)
            reply({"ok": True})
        elif method == "cursor":
            self._move_cursor(float(params.get("x", 0)), float(params.get("y", 0)),
                              bool(params.get("press")), lambda: reply({"ok": True}))
        elif method == "cursor_hide":
            self._hide_cursor()
            reply({"ok": True})
        elif method == "status":
            if self.busy:
                self.set_status(str(params.get("text", ""))[:80])
            reply({"ok": True})
        elif method == "confirm":
            self._confirm_command(params, reply)
        else:
            reply({"error": "desconocido"})

    def _confirm_command(self, params, reply):
        command, program = str(params.get("command", "")), params.get("program")
        dangerous = bool(params.get("dangerous"))
        options = [("Denegar", "no", "no"), ("Permitir", "yes", "yes")]
        if program and not dangerous:
            options.insert(1, (f"Siempre «{program}»", "always", None))
        title = "⚠ Este comando es delicado. ¿Lo ejecuto?" if dangerous else "¿Ejecuto este comando?"
        why = str(params.get("why") or "").strip()

        def answered(value):
            if value == "always" and program:
                allowed = self.cfg["control"].setdefault("always_allow", [])
                if program not in allowed:
                    allowed.append(program)
                    nyra_config.save(self.cfg)
            reply({"ok": value in ("yes", "always")})
            self.ui_text("…")
            return True                    # la tarea sigue: no esconder la burbuja
        self.ask_confirm(title + (f"\n{why}" if why else ""), command, options, answered)
        self.speak("Necesito tu permiso para un comando.")

    # ------------------------------------------------------------ auto-mejora

    def propose_improvement(self, description):
        """La propia Nyra (o el cerebro) sugiere mejorarse: primero te pregunta."""
        if self.improving or self.confirm_cb:
            return
        self.ask_confirm("Puedo mejorarme para hacer eso. Editaré una copia de mi código, la probaré "
                         "y te enseñaré el resultado antes de aplicar nada. ¿Empiezo?", description,
                         [("Ahora no", "no", "no"), ("Empieza", "yes", "yes")],
                         lambda v: self.start_improvement(description) if v == "yes" else None)

    def start_improvement(self, description):
        if not description:
            self.say("Dime qué quieres que mejore. Por ejemplo: /mejora camina más despacio cuando hay música.", 9)
            return True
        if self.improving or self.busy:
            self.say("Espera a que termine lo que estoy haciendo.", 4)
            return True
        self.improving = True
        self.ui_text("Voy a mejorarme. Trabajo sobre una copia, así que no puedo romperme.")
        self.set_status("mejorándome: empezando…")
        self.improver.run(description,
                          on_status=lambda s: self.in_ui(lambda: self.improving and self.set_status(s)),
                          on_done=lambda ok, msg, files: self.in_ui(self._improvement_ready, ok, msg, files))
        return True

    def _improvement_ready(self, ok, message, files):
        self.improving = False
        self.ui_status(None)
        if not ok:
            self.say(("⚠ " if message != "Cancelado." else "") + message, 14, speak=True)
            return False
        self.speak("Tengo la mejora lista y probada. ¿La aplico?")

        def answered(value):
            if value == "diff":
                self.open_path(improve.DIFF_PATH)
                self.in_ui(self._improvement_ready_again, message, files)
                return True
            if value == "yes":
                done, msg = improve.apply_candidate()
                if not done:
                    self.say("⚠ " + msg, 10)
                    return True
                self.say("Mejora aplicada. Me reinicio; si algo falla, vuelvo sola a la versión anterior.", 6, speak=True)
                self.later(2500, self.restart)
                return True
            improve.discard_candidate()
            self.say("Descartada. No cambié nada.", 4)
            return True
        self._improve_answer = answered
        self._improvement_ready_again(message, files)
        return False

    def _improvement_ready_again(self, message, files):
        self.ask_confirm("Mejora lista. Pasó las pruebas.\n" + message[:420],
                         "Archivos: " + ", ".join(files[:8]),
                         [("Descartar", "no", "no"), ("Ver cambios", "diff", None), ("Aplicar", "yes", "yes")],
                         self._improve_answer, timeout=900)
        return False

    def undo_improvement(self):
        ok, msg = improve.rollback()
        self.say(msg + (" Me reinicio." if ok else ""), 6, speak=True)
        if ok:
            self.later(2500, self.restart)
