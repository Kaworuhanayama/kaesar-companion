"""Ventana de Ajustes (Kaesar / Nyra).

Todo cambio se aplica al instante sobre el personaje y se guarda solo.
"""

import os
import shutil
import sys
import threading
import time

from gi.repository import Gdk, Gio, GLib, Gtk

import brain as brains
import config as nyra_config
import friends as nyra_friends
import improve
import skins
import sprite
import voice as nyra_voice

CSS = b"""
window.nyra-settings { background-color: #12111b; color: #ece9f8; }
.nyra-settings headerbar { background: #12111b; border-bottom: 1px solid #2c2942; box-shadow: none; }
.nyra-settings .side { background-color: #0d0c14; border-right: 1px solid #2c2942; }
.nyra-settings .stage { background-color: #17152400; }
.nyra-settings .big-name { font-size: 15pt; font-weight: 800; letter-spacing: 2px; color: #ff2e87; }
.nyra-settings .dim { opacity: 0.62; font-size: 0.88em; }
.nyra-settings .heading { color: #c9f76a; font-weight: 700; font-size: 0.8em; letter-spacing: 1.5px;
                          margin: 14px 4px 6px 4px; }
.nyra-settings .card { background-color: #1b1929; border: 1px solid #2c2942; border-radius: 12px; }
.nyra-settings .card > .rowbox { padding: 10px 14px; border-bottom: 1px solid #2a2740; }
.nyra-settings .card > .rowbox:last-child { border-bottom: none; }
.nyra-settings .row-title { font-weight: 600; }
.nyra-settings .welcome { background-color: #2a0f1c; border: 1px solid #ff2e87; border-radius: 12px;
                          padding: 12px 14px; margin-bottom: 4px; }
.nyra-settings .ok { color: #6ee7a0; }
.nyra-settings .bad { color: #ff7a8a; }
.nyra-settings .mono { font-family: monospace; font-size: 0.9em; }
.nyra-settings textview, .nyra-settings textview text { background-color: #100f18; color: #ece9f8; }
.nyra-settings textview { border-radius: 8px; padding: 6px; }
"""

CLAUDE_MODELS = [("Rápido · Haiku (recomendado)", "haiku"), ("Equilibrado · Sonnet", "sonnet"),
                 ("Más listo · Opus", "opus"), ("El que use tu Claude Code", "")]
BRAINS = [("Claude  ·  tu cuenta, sin API key", "claude"), ("Ollama  ·  local, sin internet", "ollama")]
STT_MODELS = [("Equilibrado (recomendado)", "small"), ("Rápido, menos preciso", "base"),
              ("Muy preciso, lento", "medium"), ("Mínimo", "tiny")]
LEVELS = [("Básico  ·  solo las acciones de arriba", "basic"),
          ("Total  ·  pantalla, ratón, teclado y terminal", "full")]
FACT_BRAINS = [("Ollama (no gasta tu plan de Claude)", "ollama"), ("Claude", "claude"),
               ("El cerebro principal", "main")]


def launcher_command():
    """Comando con el que se abre Nyra (para el inicio automatico)."""
    found = os.environ.get("NYRA_LAUNCHER") or shutil.which("nyra")
    if found:
        return found
    return f"{sys.executable} {os.path.join(os.path.dirname(os.path.abspath(__file__)), 'main.py')}"


def hypr_lua():
    """True si Hyprland se configura en Lua (version 0.55 o posterior)."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.exists(os.path.join(base, "hypr", "hyprland.lua"))


def hypr_file():
    return "~/.config/hypr/hyprland.lua" if hypr_lua() else "~/.config/hypr/hyprland.conf"


def hypr_bind_line(keys_lua, keys_conf, command):
    if hypr_lua():
        return f'hl.bind("{keys_lua}", hl.dsp.exec_cmd("{command}"))'
    return f"bind = {keys_conf}, exec, {command}"


def hypr_autostart_line(command):
    if hypr_lua():
        return f'hl.on("hyprland.start", function() hl.exec_cmd("{command}") end)'
    return "exec-once = " + command


AUTOSTART_PATH = os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart", "nyra.desktop")


class SettingsWindow(Gtk.Window):
    def __init__(self, app):
        # Tamaño fijo: asi los gestores en mosaico (Hyprland, Sway) la muestran flotando
        # en vez de encajarla en una franja donde no cabria.
        super().__init__(application=app, title="Ajustes de " + nyra_config.who(app.cfg),
                         default_width=900, default_height=660, resizable=False)
        self.app = app
        self.cfg = app.cfg
        self._loading = True
        self._save_id = 0
        self._preview_dance_until = 0
        self._preview_wave_until = 0
        self._tick = 0
        self.add_css_class("nyra-settings")

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, hexpand=True)
        header = Gtk.HeaderBar()
        header.set_title_widget(Gtk.StackSwitcher(stack=self.stack))
        self.set_titlebar(header)

        body = Gtk.Box()
        body.append(self._build_side())
        body.append(self.stack)
        self.set_child(body)

        self.stack.add_titled(self._page_character(), "character", "Personaje")
        self.stack.add_titled(self._page_brain(), "brain", "Cerebro")
        self.stack.add_titled(self._page_voice(), "voice", "Voz")
        self.stack.add_titled(self._page_permissions(), "permissions", "Permisos")
        self.stack.add_titled(self._page_friends(), "friends", "Amigos")
        self.stack.add_titled(self._page_workshop(), "workshop", "Workshop")
        self.stack.add_titled(self._page_system(), "system", "Sistema")

        self._loading = False
        self._timer = GLib.timeout_add(50, self._on_tick)
        self.connect("close-request", self._on_close)
        self.refresh_status()

    # ------------------------------------------------------------ utilidades
    def changed(self):
        """Aplica el cambio en vivo y programa el guardado."""
        if self._loading:
            return
        self.app.apply_config()
        self.side_name.set_text(nyra_config.who(self.cfg).upper())
        if self._save_id:
            GLib.source_remove(self._save_id)
        self._save_id = GLib.timeout_add(400, self._save)

    def _save(self):
        self._save_id = 0
        try:
            nyra_config.save(self.cfg)
        except OSError as e:
            print(f"[nyra] No pude guardar la configuración: {e}")
        return False

    def _on_close(self, *_):
        GLib.source_remove(self._timer)
        if self._save_id:
            GLib.source_remove(self._save_id)
        self._save()
        return False

    def _page(self, *children):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0,
                      margin_top=10, margin_bottom=24, margin_start=22, margin_end=22)
        for child in children:
            if child is not None:
                box.append(child)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        scroll.set_child(box)
        return scroll

    def _heading(self, text):
        label = Gtk.Label(label=text.upper(), xalign=0)
        label.add_css_class("heading")
        return label

    def _card(self, *rows):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.add_css_class("card")
        for row in rows:
            if row is not None:
                card.append(row)
        return card

    def _row(self, title, subtitle=None, control=None, below=None):
        """Fila: titulo y descripcion a la izquierda, control a la derecha (o debajo)."""
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.add_css_class("rowbox")
        line = Gtk.Box(spacing=14)
        labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True,
                         valign=Gtk.Align.CENTER)
        if title:
            t = Gtk.Label(label=title, xalign=0, wrap=True)
            t.add_css_class("row-title")
            labels.append(t)
        if subtitle:
            s = Gtk.Label(label=subtitle, xalign=0, wrap=True, max_width_chars=46)
            s.add_css_class("dim")
            labels.append(s)
            outer.subtitle = s
        line.append(labels)
        if control is not None:
            control.set_valign(Gtk.Align.CENTER)
            line.append(control)
        outer.append(line)
        if below is not None:
            outer.append(below)
        return outer

    def _switch(self, get, set_):
        sw = Gtk.Switch(active=bool(get()))
        sw.connect("notify::active", lambda w, _p: (set_(w.get_active()), self.changed()))
        return sw

    def _entry(self, get, set_, placeholder="", width=210):
        e = Gtk.Entry(text=get() or "", placeholder_text=placeholder, width_request=width)
        e.connect("changed", lambda w: (set_(w.get_text().strip()), self.changed()))
        return e

    def _slider(self, get, set_, lo, hi, step, digits=0, marks=None):
        s = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
        s.set_digits(digits)
        s.set_draw_value(True)
        s.set_value_pos(Gtk.PositionType.RIGHT)
        s.set_size_request(230, -1)
        s.set_value(float(get()))
        for value, text in (marks or []):
            s.add_mark(value, Gtk.PositionType.BOTTOM, text)
        cast = int if digits == 0 else float
        s.connect("value-changed", lambda w: (set_(cast(round(w.get_value(), digits))), self.changed()))
        return s

    def _spin(self, get, set_, lo, hi, step):
        sp = Gtk.SpinButton.new_with_range(lo, hi, step)
        sp.set_value(float(get()))
        sp.connect("value-changed", lambda w: (set_(int(w.get_value())), self.changed()))
        return sp

    def _dropdown(self, options, get, set_, width=250):
        dd = Gtk.DropDown.new_from_strings([label for label, _v in options])
        dd.set_size_request(width, -1)
        values = [v for _l, v in options]
        dd._values = values                    # se puede cambiar despues (ver _refresh_avatar_choices)
        current = get()
        dd.set_selected(values.index(current) if current in values else 0)

        def on_change(w, _p):
            if self._loading or w.get_selected() >= len(w._values):
                return
            set_(w._values[w.get_selected()])
            self.changed()
        dd.connect("notify::selected", on_change)
        return dd

    def _set(self, *path):
        """Devuelve una funcion que guarda un valor en self.cfg[path...]."""
        def setter(value):
            node = self.cfg
            for key in path[:-1]:
                node = node.setdefault(key, {})
            node[path[-1]] = value
        return setter

    # ------------------------------------------------------------ panel lateral
    def _build_side(self):
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, width_request=250)
        side.add_css_class("side")
        self.preview = Gtk.DrawingArea(content_width=sprite.W * 4, content_height=sprite.H * 4 + 12,
                                       halign=Gtk.Align.CENTER, margin_top=26)
        self.preview.set_draw_func(self._draw_preview)
        side.append(self.preview)
        self.side_name = Gtk.Label(label=nyra_config.who(self.cfg).upper())
        self.side_name.add_css_class("big-name")
        side.append(self.side_name)
        hint = Gtk.Label(label="Los cambios se aplican\nal instante y se guardan solos.",
                         justify=Gtk.Justification.CENTER)
        hint.add_css_class("dim")
        side.append(hint)

        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, margin_top=6)
        dance = Gtk.Button(label="Bailar")
        dance.connect("clicked", lambda *_: (setattr(self, "_preview_dance_until", time.time() + 4),
                                            self.app.dance(4)))
        wave = Gtk.Button(label="Saludar")
        wave.connect("clicked", lambda *_: (setattr(self, "_preview_wave_until", time.time() + 2.5),
                                           setattr(self.app, "wave_until", time.time() + 2.5)))
        buttons.append(dance)
        buttons.append(wave)
        side.append(buttons)

        spacer = Gtk.Box(vexpand=True)
        side.append(spacer)
        version = Gtk.Label(label=f"Versión {nyra_config.VERSION}", margin_bottom=12)
        version.add_css_class("dim")
        side.append(version)
        return side

    def _on_tick(self):
        self._tick += 1
        self.preview.queue_draw()
        if self._tick % 40 == 0 and hasattr(self, "friends_list"):
            self._refresh_friends()
        return True

    def _draw_preview(self, area, ctx, w, h):
        now = time.time()
        pose = dict(arms="down", legs="stand", eyes="open", mouth="closed", note=False)
        if now < self._preview_dance_until:
            arms, legs = [("up", "apart"), ("out", "kick"), ("wave", "apart"), ("out", "stand")][
                (self._tick // 6) % 4]
            pose.update(arms=arms, legs=legs, eyes="happy", mouth="smile", note=True,
                        note_flip=(self._tick // 12) % 2 == 1)
        elif now < self._preview_wave_until:
            pose.update(arms="wave", eyes="happy", mouth="smile")
        elif self._tick % 80 < 3:
            pose.update(eyes="blink")
        custom = self.app.sprites
        if self.app.is_dithered():
            custom.render(ctx, sprite.build(**pose), 4, 0, 12, 1,
                          effects=bool(self.cfg.get("effects", True)))
        elif custom:
            custom.render(ctx, pose, 4, 0, 12, 1)
        else:
            sprite.render(ctx, sprite.build(**pose), 4, 0, 12, 1,
                          effects=bool(self.cfg.get("effects", True)))

    # ------------------------------------------------------------ Personaje
    def _page_character(self):
        cfg = self.cfg
        welcome = None
        if not cfg.get("setup_done"):
            welcome = Gtk.Label(
                label="¡Hola! Así se configura tu compañero de escritorio. Elige su aspecto, ponle nombre, dile cómo llamarte y "
                      "elige su cerebro en la pestaña «Cerebro». Cuando termines, cierra esta ventana.",
                wrap=True, xalign=0)
            welcome.add_css_class("welcome")

        identity = self._card(
            self._row("Nombre del personaje", None, self._name_entry()),
            self._row("Cómo te llama a ti", "Déjalo vacío si prefieres que no use tu nombre.",
                      self._entry(lambda: cfg["user_name"], self._set("user_name"), "Tu nombre")),
            self._row("Personalidad extra",
                      "Opcional. Por ejemplo: «habla como pirata» o «sé más seria».",
                      below=self._personality_view()),
        )

        look = self._card(
            self._row("Personaje", "Cada uno tiene su propia personalidad y voz. Consigue más en Workshop.",
                      self._avatar_dropdown()),
            self._row("Tamaño", None,
                      self._slider(lambda: cfg["scale"], self._set("scale"), 2, 6, 1,
                                   marks=[(2, "pequeño"), (6, "grande")])),
            self._row("Colores", "Kaesar: mármol, sombra y acento. Nyra: pelo, mechas y neón.",
                      self._color_buttons()),
            self._row("Efectos glitch", "Cortes y destellos de color. Apágalo si prefieres una imagen limpia.",
                      self._switch(lambda: cfg["effects"], self._set("effects"))),
            self._row("Usar mis propios dibujos",
                      "Carpeta con imágenes PNG de fondo transparente. Obligatoria: idle.png. "
                      "Opcionales: blink, happy, talk, wave, walk1, walk2, dance1, dance2.",
                      self._sprites_control()),
        )

        behavior = self._card(
            self._row("Moverse por", "Levita: puede subir a cualquier parte de la pantalla.",
                      self._dropdown([("Toda la pantalla", "screen"), ("Solo por abajo", "floor")],
                                lambda: cfg.get("roam", "screen"), self._set("roam"), 220)),
            self._row("Caminar por la pantalla", "Si lo apagas se queda donde lo dejes.",
                      self._switch(lambda: cfg["walk"], self._set("walk"))),
            self._row("Velocidad al caminar", None,
                      self._slider(lambda: cfg["walk_speed"], self._set("walk_speed"),
                                   0.5, 6, 0.5, digits=1)),
            self._row("Altura sobre el borde inferior",
                      "Súbela si tu barra o dock la tapa (en píxeles).",
                      self._spin(lambda: cfg["floor_offset"], self._set("floor_offset"), 0, 400, 5)),
            self._row("Mostrar encima de juegos y pantalla completa", None,
                      self._switch(lambda: cfg["over_fullscreen"], self._set("over_fullscreen"))),
        )
        return self._page(welcome, self._heading("Identidad"), identity,
                          self._heading("Aspecto"), look,
                          self._heading("Comportamiento"), behavior)

    def _voice_picker(self, voice):
        self._voice_dropdown = self._dropdown(nyra_voice.voice_choices(), lambda: voice["tts_voice"],
                                              self._set("voice", "tts_voice"), 290)
        return self._voice_dropdown

    def _personality_view(self):
        view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, height_request=64)
        buf = view.get_buffer()
        buf.set_text(self.cfg.get("personality") or "")

        def on_change(b):
            self.cfg["personality"] = b.get_text(b.get_start_iter(), b.get_end_iter(), False).strip()
            self.changed()
        buf.connect("changed", on_change)
        return view

    COLOR_SETS = {
        "nyra": ("colors", nyra_config.DEFAULT_COLORS,
                 (("hair1", "Pelo"), ("hair2", "Mechas"), ("neon", "Neón"))),
        "kaesar": ("statue_colors", nyra_config.DEFAULT_STATUE_COLORS,
                   (("light", "Mármol"), ("dark", "Sombra"), ("accent", "Acento"))),
    }

    def _color_buttons(self):
        self._color_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self._color_widgets = {}
        for avatar, (cfg_key, defaults, keys) in self.COLOR_SETS.items():
            box = Gtk.Box(spacing=6)
            colors = self.cfg.setdefault(cfg_key, dict(defaults))
            for key, tip in keys:
                rgba = Gdk.RGBA()
                rgba.parse(colors.get(key, defaults[key]))
                if hasattr(Gtk, "ColorDialogButton"):
                    btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False, title=tip))
                    btn.set_rgba(rgba)
                    btn.connect("notify::rgba", self._on_color, (cfg_key, key))
                else:
                    btn = Gtk.ColorButton(rgba=rgba, title=tip)
                    btn.connect("color-set", self._on_color, None, (cfg_key, key))
                btn.set_tooltip_text(tip)
                self._color_widgets[(cfg_key, key)] = btn
                box.append(btn)
            reset = Gtk.Button(label="↺", tooltip_text="Colores originales")
            reset.connect("clicked", self._reset_colors, cfg_key)
            box.append(reset)
            self._color_stack.add_named(box, avatar)
        note = Gtk.Label(label="Los colores los trae el skin.", xalign=1)
        note.add_css_class("dim")
        self._color_stack.add_named(note, "skin")
        self._color_stack.set_visible_child_name(self._color_page(self.cfg.get("avatar", "kaesar")))
        return self._color_stack

    def _color_page(self, avatar):
        return avatar if avatar in self.COLOR_SETS else "skin"

    def _avatar_dropdown(self):
        self._avatar_dd = self._dropdown(skins.avatar_choices(), lambda: self.cfg.get("avatar", "kaesar"),
                                         lambda v: self._set_avatar(v), 270)
        return self._avatar_dd

    def _refresh_avatar_choices(self):
        """Tras instalar o borrar un skin: rehacer la lista del selector «Personaje»."""
        choices = skins.avatar_choices()
        values = [v for _l, v in choices]
        self._loading = True
        self._avatar_dd._values = values
        self._avatar_dd.set_model(Gtk.StringList.new([label for label, _v in choices]))
        current = self.cfg.get("avatar", "kaesar")
        self._avatar_dd.set_selected(values.index(current) if current in values else 0)
        self._loading = False

    def _on_color(self, btn, _pspec, where):
        if self._loading:
            return
        cfg_key, key = where
        c = btn.get_rgba()
        self.cfg.setdefault(cfg_key, {})[key] = sprite.rgb_to_hex((c.red, c.green, c.blue))
        self.changed()

    def _reset_colors(self, _btn, cfg_key):
        defaults = nyra_config.DEFAULT_COLORS if cfg_key == "colors" else nyra_config.DEFAULT_STATUE_COLORS
        self.cfg[cfg_key] = dict(defaults)
        self._loading = True
        for (ck, key), btn in self._color_widgets.items():
            if ck == cfg_key:
                rgba = Gdk.RGBA()
                rgba.parse(defaults[key])
                btn.set_rgba(rgba)
        self._loading = False
        self.changed()

    def _name_entry(self):
        self._name_widget = self._entry(lambda: self.cfg["name"], self._set("name"),
                                        nyra_config.avatar(self.cfg)["name"])
        return self._name_widget

    def _set_avatar(self, value):
        """Cambia de personaje; si tenia el nombre y la voz de fabrica, pasan a los del nuevo."""
        old = nyra_config.avatar(self.cfg)
        self.cfg["avatar"] = value
        new = nyra_config.avatar(self.cfg)
        if (self.cfg.get("name") or old["name"]) == old["name"]:
            self.cfg["name"] = new["name"]
            self._loading = True
            self._name_widget.set_text(new["name"])
            self._loading = False
        self._name_widget.set_placeholder_text(new["name"])
        voice = self.cfg.setdefault("voice", {})
        if voice.get("tts_voice") == old["voice"]:
            voice["tts_voice"] = new["voice"]
            dd = getattr(self, "_voice_dropdown", None)
            values = [v for _l, v in nyra_voice.voice_choices()]
            if dd is not None and new["voice"] in values:
                self._loading = True
                dd.set_selected(values.index(new["voice"]))
                self._loading = False
        self._color_stack.set_visible_child_name(self._color_page(value))

    def _sprites_control(self):
        box = Gtk.Box(spacing=6)
        self.sprites_btn = Gtk.Button()
        self.sprites_btn.connect("clicked", self._choose_sprites)
        clear = Gtk.Button(label="✕", tooltip_text="Volver al personaje original")
        clear.connect("clicked", lambda *_: self._set_sprites(""))
        box.append(self.sprites_btn)
        box.append(clear)
        self._update_sprites_label()
        return box

    def _update_sprites_label(self):
        folder = self.cfg.get("sprites_dir") or ""
        if not folder:
            self.sprites_btn.set_label("Elegir carpeta…")
        elif sprite.SpriteSet(folder).ok():
            self.sprites_btn.set_label("✔ " + os.path.basename(folder.rstrip("/")))
        else:
            self.sprites_btn.set_label("✘ falta idle.png")

    def _set_sprites(self, folder):
        self.cfg["sprites_dir"] = folder
        self._update_sprites_label()
        self.changed()

    def _choose_sprites(self, *_):
        if hasattr(Gtk, "FileDialog"):
            dialog = Gtk.FileDialog(title="Carpeta con tus dibujos")

            def done(dlg, result):
                try:
                    folder = dlg.select_folder_finish(result)
                except GLib.Error:
                    return
                if folder and folder.get_path():
                    self._set_sprites(folder.get_path())
            dialog.select_folder(self, None, done)
        else:
            chooser = Gtk.FileChooserNative(title="Carpeta con tus dibujos", transient_for=self,
                                            action=Gtk.FileChooserAction.SELECT_FOLDER)

            def response(dlg, code):
                if code == Gtk.ResponseType.ACCEPT and dlg.get_file():
                    self._set_sprites(dlg.get_file().get_path())
                self._chooser = None
            chooser.connect("response", response)
            self._chooser = chooser
            chooser.show()

    # ------------------------------------------------------------ Cerebro
    def _page_brain(self):
        cfg = self.cfg
        main = self._card(
            self._row("Cerebro principal", "Con cuál piensa cuando le hablas.",
                      self._dropdown(BRAINS, lambda: cfg["brain"], self._set("brain"), 290)),
            self._row("Órdenes rápidas", "«Abre Firefox», «pausa la música», «sube el volumen», «qué hora "
                      "es»… se hacen al instante, sin preguntarle a la IA.",
                      self._switch(lambda: cfg.get("fast_commands", True), self._set("fast_commands"))),
        )

        self.claude_status = Gtk.Label(xalign=0, wrap=True, max_width_chars=60)
        self.claude_help = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, visible=False)
        steps = Gtk.Label(
            label="1. Abre una terminal y pega este comando para instalar Claude Code:", xalign=0, wrap=True)
        self.claude_help.append(steps)
        self.claude_help.append(self._copy_line(brains.CLAUDE_INSTALL_CMD))
        self.claude_help.append(Gtk.Label(
            label="2. Luego escribe  claude  y entra con tu cuenta de Claude (plan Pro o Max). "
                  "No elijas «API key».\n3. Vuelve aquí y pulsa «Comprobar».", xalign=0, wrap=True))
        self.claude_test = Gtk.Label(xalign=0, wrap=True, max_width_chars=60, visible=False)
        claude = self._card(
            self._row("Claude Code", None, self._test_buttons("claude"),
                      below=self._vbox(self.claude_status, self.claude_help, self.claude_test)),
            self._row("Modelo para conversar", "Haiku contesta mucho más rápido y gasta menos de tu límite. "
                      "Opus es el más lento.",
                      self._dropdown(CLAUDE_MODELS, lambda: cfg["claude"].get("model", ""),
                                     self._set("claude", "model"), 290)),
            self._row("Modelo para manejar el PC", "Solo con «Control total». Sonnet es el mejor equilibrio "
                      "entre rapidez y acierto; Opus acierta más en tareas largas pero tarda bastante más.",
                      self._dropdown(CLAUDE_MODELS[:3], lambda: cfg["claude"].get("control_model", "sonnet"),
                                     self._set("claude", "control_model"), 290)),
        )

        self.ollama_status = Gtk.Label(xalign=0, wrap=True, max_width_chars=60)
        self.ollama_test = Gtk.Label(xalign=0, wrap=True, max_width_chars=60, visible=False)
        self.model_dd = Gtk.DropDown.new_from_strings([cfg["ollama"]["model"]])
        self.model_dd.set_size_request(290, -1)
        self._models = [cfg["ollama"]["model"]]
        self.model_dd.connect("notify::selected", self._on_model)
        ollama = self._card(
            self._row("Ollama", None, self._test_buttons("ollama"),
                      below=self._vbox(self.ollama_status, self.ollama_test)),
            self._row("Modelo", "Aparecen los que tengas descargados.", self.model_dd),
            self._row("Dirección del servidor", None,
                      self._entry(lambda: cfg["ollama"]["url"], self._set_ollama_url,
                                  "http://localhost:11434", 290)),
            self._row("Pensar antes de responder", "Más acertado, pero más lento.",
                      self._switch(lambda: cfg["ollama"]["think"], self._set("ollama", "think"))),
        )

        facts = self._card(
            self._row("Dato curioso cada…", "En minutos. 0 = nunca.",
                      self._spin(lambda: cfg["fun_facts_minutes"], self._set("fun_facts_minutes"),
                                 0, 240, 5)),
            self._row("Cerebro para los datos curiosos", None,
                      self._dropdown(FACT_BRAINS, lambda: cfg["fun_facts_brain"],
                                     self._set("fun_facts_brain"), 290)),
        )
        return self._page(self._heading("Principal"), main,
                          self._heading("Claude · con tu cuenta"), claude,
                          self._heading("Ollama · modelo local"), ollama,
                          self._heading("Datos curiosos"), facts)

    def _vbox(self, *children):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for c in children:
            box.append(c)
        return box

    def _copy_line(self, text):
        line = Gtk.Box(spacing=8)
        label = Gtk.Label(label=text, xalign=0, selectable=True, hexpand=True, wrap=True)
        label.add_css_class("mono")
        btn = Gtk.Button(label="Copiar")

        def copy(*_):
            self.get_clipboard().set(text)
            btn.set_label("✔ Copiado")
            GLib.timeout_add(1500, lambda: btn.set_label("Copiar") or False)
        btn.connect("clicked", copy)
        line.append(label)
        line.append(btn)
        return line

    def _test_buttons(self, which):
        box = Gtk.Box(spacing=6)
        check = Gtk.Button(label="Comprobar")
        check.connect("clicked", lambda *_: self.refresh_status())
        test = Gtk.Button(label="Probar")
        test.set_tooltip_text("Le envía un mensaje de prueba")
        test.connect("clicked", lambda *_: self._test_brain(which))
        box.append(check)
        box.append(test)
        return box

    def _set_ollama_url(self, value):
        self.cfg["ollama"]["url"] = value or "http://localhost:11434"

    def _mark(self, label, ok, text):
        label.set_text(("✔ " if ok else "✘ ") + text)
        label.remove_css_class("ok")
        label.remove_css_class("bad")
        label.add_css_class("ok" if ok else "bad")
        label.set_visible(True)

    def refresh_status(self):
        """Comprueba (sin bloquear la ventana) si Claude Code y Ollama estan disponibles."""
        exe = brains.find_claude()
        if exe:
            self._mark(self.claude_status, True, f"Claude Code instalado ({exe}). "
                       "Pulsa «Probar» para confirmar que tu sesión está iniciada.")
        else:
            self._mark(self.claude_status, False, "Claude Code no está instalado.")
        self.claude_help.set_visible(not exe)
        self.ollama_status.set_text("Buscando Ollama…")
        url = self.cfg["ollama"]["url"]

        def work():
            models = brains.ollama_models(url)
            GLib.idle_add(self._show_models, models)
        threading.Thread(target=work, daemon=True).start()

    def _show_models(self, models):
        current = self.cfg["ollama"]["model"]
        if models is None:
            self._mark(self.ollama_status, False,
                       "Ollama no responde. Instálalo desde ollama.com e inícialo "
                       "(sudo systemctl enable --now ollama).")
            models = [current]
        elif not models:
            self._mark(self.ollama_status, False,
                       f"Ollama está activo pero sin modelos. Descarga uno: ollama pull {current}")
            models = [current]
        else:
            self._mark(self.ollama_status, True, f"Ollama activo · {len(models)} modelo(s) descargado(s).")
            if current not in models:
                models = [current] + models
        self._loading = True
        self._models = models
        self.model_dd.set_model(Gtk.StringList.new(models))
        self.model_dd.set_selected(models.index(current))
        self._loading = False
        return False

    def _on_model(self, dd, _pspec):
        if self._loading or dd.get_selected() >= len(self._models):
            return
        self.cfg["ollama"]["model"] = self._models[dd.get_selected()]
        self.changed()

    def _test_brain(self, which):
        label = self.claude_test if which == "claude" else self.ollama_test
        label.remove_css_class("ok")
        label.remove_css_class("bad")
        label.set_text("Enviando mensaje de prueba…")
        label.set_visible(True)

        def done(text, error):
            if error:
                self._mark(label, False, error)
            else:
                self._mark(label, True, "Respondió: " + (brains.clean(text) or "(vacío)")[:160])
            return False
        self.app.brains[which].ask(
            "Preséntate en una sola frase corta.", on_text=lambda t: None, on_status=lambda s: None,
            on_done=lambda t, e: GLib.idle_add(done, t, e), keep_history=False)

    # ------------------------------------------------------------ Permisos
    def _page_permissions(self):
        perms = self.cfg["permissions"]
        note = Gtk.Label(
            label="Nyra no puede ejecutar comandos ni tocar tus archivos: solo lo que actives aquí. "
                  "Cada permiso se puede apagar cuando quieras.", wrap=True, xalign=0)
        note.add_css_class("dim")
        card = self._card(
            self._row("Abrir aplicaciones", "Solo apps que ya tienes instaladas («abre Spotify»).",
                      self._switch(lambda: perms["apps"], self._set("permissions", "apps"))),
            self._row("Abrir enlaces en el navegador", "Páginas web http y https.",
                      self._switch(lambda: perms["links"], self._set("permissions", "links"))),
            self._row("Controlar música y volumen", "Pausar, siguiente canción, subir o bajar volumen.",
                      self._switch(lambda: perms["media"], self._set("permissions", "media"))),
            self._row("Buscar en internet", "Solo con el cerebro Claude. Para preguntas de actualidad.",
                      self._switch(lambda: perms["web"], self._set("permissions", "web"))),
        )
        control = self.cfg["control"]
        self.level_note = Gtk.Label(wrap=True, xalign=0, max_width_chars=70)
        self.allowed_label = Gtk.Label(xalign=0, wrap=True, max_width_chars=44)
        self.allowed_label.add_css_class("mono")
        forget = Gtk.Button(label="Olvidar")
        forget.connect("clicked", self._forget_allowed)

        def set_level(value):
            control["level"] = value
            self._update_level_note()
        full = self._card(
            self._row("Nivel de control", "Solo funciona con el cerebro Claude.",
                      self._dropdown(LEVELS, lambda: control["level"], set_level, 330),
                      below=self.level_note),
            self._row("Pedir permiso para comandos",
                      "Con «Solo los peligrosos» lo demás se ejecuta directamente. «Nunca» no pregunta ni para borrar o apagar: úsalo solo si confías del todo.",
                      self._dropdown(nyra_config.ASK_LEVELS, lambda: control.get("ask", "dangerous"),
                                     self._set("control", "ask"), 330)),
            self._row("Programas que aprobaste con «Siempre»", None, forget, below=self.allowed_label),
        )
        self._update_level_note()
        return self._page(self._heading("Qué puede hacer en tu PC"), note,
                          Gtk.Box(height_request=8), card,
                          self._heading("Control total del PC"), full)

    def _update_level_note(self):
        control = self.cfg["control"]
        if control["level"] == "full":
            self.level_note.set_text(
                "⚠ Con control total, Nyra puede ver tu pantalla (las capturas se envían a Claude), "
                "usar su propio ratón y el teclado en cualquier aplicación, y ejecutar comandos. "
                "Una orden mal entendida puede hacer cambios reales: deja activado el permiso para "
                "comandos y di «para» o pulsa Esc para detenerla. En Ajustes → Cerebro conviene "
                "elegir Sonnet u Opus: aciertan más al manejar aplicaciones.")
            self.level_note.add_css_class("bad")
        else:
            self.level_note.set_text("Nyra solo abre apps, enlaces y controla la música. No ve tu pantalla "
                                     "ni ejecuta comandos.")
            self.level_note.remove_css_class("bad")
        allowed = control.get("always_allow") or []
        self.allowed_label.set_text(", ".join(allowed) if allowed else "Ninguno todavía.")

    def _forget_allowed(self, *_):
        self.cfg["control"]["always_allow"] = []
        self._update_level_note()
        self.changed()

    # ------------------------------------------------------------ Voz
    def _page_voice(self):
        cfg, voice = self.cfg, self.cfg["voice"]
        self.voice_status = Gtk.Label(xalign=0, wrap=True, max_width_chars=60)
        self.voice_log = Gtk.Label(xalign=0, wrap=True, max_width_chars=64, visible=False)
        self.voice_log.add_css_class("dim")
        self.install_btn = Gtk.Button(label="Instalar")
        self.install_btn.connect("clicked", self._install_voice)
        parts = self._card(
            self._row("Componentes de voz", "Whisper (para entenderte) y Piper (para hablar). "
                      "Funcionan en tu PC, sin internet. Ocupan unos 400 MB más los modelos.",
                      self.install_btn, below=self._vbox(self.voice_status, self.voice_log)))

        mic_test = Gtk.Button(label="Probar")
        mic_test.connect("clicked", lambda *_: self.app.listen_toggle())
        shortcut = launcher_command() + " --listen"
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            shortcut_row = self._row("Atajo de teclado", f"Pega esta línea al final de {hypr_file()} y "
                                     "ejecuta «hyprctl reload». Alt+Z empieza y termina de escuchar; si esa "
                                     "tecla ya la usas, cámbiala en la línea.",
                                     below=self._copy_line(hypr_bind_line("ALT + Z", "ALT, Z", shortcut)))
        else:
            shortcut_row = self._row("Atajo de teclado", "Asigna este comando a una tecla en los ajustes "
                                     "de tu escritorio:", below=self._copy_line(shortcut))
        listen = self._card(
            self._row("Hablarle por voz", "Con el botón del micrófono, el menú o el atajo de teclado.",
                      self._switch(lambda: voice["listen"], self._set("voice", "listen"))),
            self._row("Probar el micrófono", "Habla y mira si te entiende.", mic_test),
            shortcut_row,
            self._row("Palabra clave «Oye " + nyra_config.who(cfg) + "»",
                      "Te escucha sin tocar nada. El micrófono queda siempre abierto y usa más CPU; "
                      "el audio nunca sale de tu PC.",
                      self._switch(lambda: voice["wake"], self._set("voice", "wake"))),
            self._row("Otra palabra clave", "Vacío = su nombre.",
                      self._entry(lambda: voice["wake_word"], self._set("voice", "wake_word"), nyra_config.who(cfg))),
            self._row("Micrófono", "Si no te oye, prueba a elegir aquí tu micrófono.",
                      self._dropdown(nyra_voice.list_mics(), lambda: voice.get("mic", ""),
                                self._set("voice", "mic"), 290)),
            self._row("Precisión al entenderte", "Los modelos grandes aciertan más pero tardan más.",
                      self._dropdown(STT_MODELS, lambda: voice["stt_model"], self._set("voice", "stt_model"), 290)),
        )

        say_test = Gtk.Button(label="Probar")
        say_test.connect("clicked", self._test_voice)
        speak = self._card(
            self._row("Responder en voz alta", None,
                      self._switch(lambda: voice["speak"], self._set("voice", "speak"))),
            self._row("Voz", "Se descarga sola la primera vez (60–110 MB).",
                      self._voice_picker(voice)),
            self._row("Velocidad", None,
                      self._slider(lambda: voice["tts_speed"], self._set("voice", "tts_speed"),
                                   0.7, 1.5, 0.05, digits=2)),
            self._row("Escuchar cómo suena", None, say_test),
        )
        self._update_voice_status()
        return self._page(self._heading("Instalación"), parts, self._heading("Escucharte"), listen,
                          self._heading("Hablarte"), speak)

    def _update_voice_status(self):
        if nyra_voice.installed():
            ready = self.app.voice.ready
            missing = [label for key, label in (("stt", "Whisper"), ("tts", "Piper"), ("mic", "grabar el micrófono"),
                                                ("player", "reproducir audio")) if ready and not ready.get(key)]
            if missing:
                self._mark(self.voice_status, False, "Instalado, pero falta: " + ", ".join(missing) + ".")
            else:
                self._mark(self.voice_status, True, "Voz instalada.")
            self.install_btn.set_label("Reinstalar")
        else:
            self._mark(self.voice_status, False, "Aún no están instalados. Pulsa «Instalar» (tarda unos minutos).")
            self.install_btn.set_label("Instalar")

    def _install_voice(self, *_):
        self.install_btn.set_sensitive(False)
        self.voice_log.set_visible(True)
        self.voice_log.set_text("Empezando…")

        def line(text):
            self.voice_log.set_text(text)
            return False

        def done(ok, message):
            self.install_btn.set_sensitive(True)
            self.voice_log.set_text(message)
            if ok:
                self.app.voice.restarts = 0
                self.app.voice.start(self.cfg)
            GLib.timeout_add(800, lambda: self._update_voice_status() or False)
            return False
        nyra_voice.install_components(line, done)

    def _test_voice(self, *_):
        if not nyra_voice.installed():
            self._mark(self.voice_status, False, "Primero instala los componentes de voz.")
            return
        if not self.app.voice.running():
            self.app.voice.start(self.cfg)
        self.app.voice.configure(self.cfg)
        name = nyra_config.who(self.cfg)
        self.app.voice.send("say", text=f"Hola, soy {name}. Así sueno cuando te hablo.")

    def on_voice_event(self, ev):
        """La ventana principal reenvia aqui los eventos de voz para mostrarlos."""
        kind = ev.get("ev")
        if kind == "ready":
            self._update_voice_status()
        elif kind == "download":
            pct = ev.get("pct", 0)
            self.voice_log.set_visible(True)
            self.voice_log.set_text(f"Descargando la voz {ev.get('what', '')}… {max(0, pct)}%" if pct < 100
                                    else "Voz descargada.")
        elif kind == "error":
            self.voice_log.set_visible(True)
            self.voice_log.set_text(ev.get("msg", ""))
        elif kind == "heard" and ev.get("text"):
            self.voice_log.set_visible(True)
            self.voice_log.set_text("Entendí: «" + ev["text"] + "»")

    # ------------------------------------------------------------ Sistema
    # ------------------------------------------------------------ Amigos
    def _page_friends(self):
        f = self.cfg.setdefault("friends", dict(nyra_config.DEFAULTS["friends"]))
        intro = Gtk.Label(label=f"{nyra_config.who(self.cfg)} puede mandarse mensajes, bailes y saludos con los "
                          "personajes de tus amigos. Todo viaja cifrado de extremo a extremo (el servidor solo ve "
                          "texto ilegible) y un amigo NUNCA puede ejecutar nada en tu PC: solo mostrarte un mensaje "
                          "o hacer bailar a tu personaje.", xalign=0, wrap=True, margin_bottom=8)
        intro.add_css_class("dim")
        self.group_entry = Gtk.Entry(text=f.get("group", ""), placeholder_text="KSR-XXXX-XXXX-XXXX-XXXX-XXXX",
                                     width_chars=30)
        self.group_entry.add_css_class("mono")
        create = Gtk.Button(label="Crear grupo nuevo")
        create.connect("clicked", lambda *_: self.group_entry.set_text(nyra_friends.new_group_code()))
        join = Gtk.Button(label="Unirme")
        join.add_css_class("suggested-action")
        join.connect("clicked", self._join_group)
        copy = Gtk.Button(label="Copiar")
        copy.connect("clicked", lambda *_: self.get_clipboard().set(self.group_entry.get_text().strip()))
        buttons = Gtk.Box(spacing=8)
        for b in (create, join, copy):
            buttons.append(b)
        self.friends_status = Gtk.Label(xalign=0, wrap=True)
        self.friends_status.add_css_class("dim")
        group = self._card(
            self._row("Código del grupo", "Uno de vosotros pulsa «Crear grupo nuevo», le da a «Unirme» y pasa el "
                      "código a los demás (por WhatsApp, por ejemplo). Los demás lo pegan aquí y pulsan «Unirme». "
                      "Quien tenga el código está dentro: compártelo solo con tus amigos.", None,
                      below=self._vbox(self.group_entry, buttons, self.friends_status)),
            self._row("Conectado al grupo", None,
                      self._switch(lambda: f.get("enabled"), self._set("friends", "enabled"))),
        )
        self.friends_list = Gtk.Label(xalign=0, wrap=True)
        self.friends_list.add_css_class("mono")
        hello = Gtk.Button(label="Saludar al grupo")
        hello.connect("clicked", lambda *_: self.app.friends.send_emote("*", "wave"))
        who = self._card(self._row("Amigos", "Conectados en los últimos minutos y los que ya conoces.", hello,
                                   below=self.friends_list))
        options = self._card(
            self._row("Leer en voz alta los mensajes que llegan", None,
                      self._switch(lambda: f.get("speak", True), self._set("friends", "speak"))),
            self._row("Aceptar bailes y saludos", "Tu personaje baila o saluda cuando un amigo se lo manda.",
                      self._switch(lambda: f.get("emotes", True), self._set("friends", "emotes"))),
            self._row("Avisar cuando un amigo se conecta", None,
                      self._switch(lambda: f.get("announce", True), self._set("friends", "announce"))),
            self._row("Servidor de relevo", "Avanzado. ntfy.sh es público y gratuito; también podéis montar el "
                      "vuestro. Todos los del grupo deben usar el mismo.",
                      self._entry(lambda: f.get("server", "https://ntfy.sh"), self._set("friends", "server"),
                                  "https://ntfy.sh", 230)),
        )
        how = Gtk.Label(label="Para usarlo, díselo a tu personaje: «dile a Juan que ya salgo», «manda un mensaje a "
                        "todos: hoy jugamos», «baila con Laura», «saluda a todos», «¿quién está conectado?», "
                        "«lee mis mensajes». También puede redactarlo él: «dile a Juan algo gracioso».",
                        xalign=0, wrap=True, margin_top=10)
        how.add_css_class("dim")
        self._refresh_friends()
        return self._page(intro, self._heading("Grupo"), group, self._heading("Tus amigos"), who,
                          self._heading("Opciones"), options, how)

    def _join_group(self, *_):
        code = nyra_friends.normalize_code(self.group_entry.get_text())
        if not code:
            self.friends_status.set_text("Ese código no es válido. Debe parecerse a KSR-7Q2M-XK4P-9DWA-HT3N-…")
            return
        if not nyra_friends.available():
            self.friends_status.set_text("Falta la librería de cifrado. Instala «python-cryptography» y reinicia.")
            return
        f = self.cfg["friends"]
        f["group"], f["enabled"] = code, True
        self.group_entry.set_text(code)
        self.changed()
        GLib.timeout_add(2500, lambda: self._refresh_friends() or False)

    def _refresh_friends(self):
        fr = self.app.friends
        if not nyra_friends.available():
            status = "⚠ Falta la librería de cifrado «python-cryptography»."
        elif not (self.cfg["friends"].get("enabled") and self.cfg["friends"].get("group")):
            status = "Sin grupo todavía."
        else:
            status = "Estado: " + fr.status
        self.friends_status.set_text(status)
        online = {p["id"] for p in fr.online()}
        rows = [("● " if p["id"] in online else "○ ") + p["name"] + (f"  ({p['char']})" if p.get("char") else "")
                for p in fr.known()]
        self.friends_list.set_text("\n".join(rows) if rows else "Aún no ha aparecido nadie.")

    # ------------------------------------------------------------ Workshop
    def _page_workshop(self):
        intro = Gtk.Label(label="Skins: otros aspectos y personalidades para tu personaje, en un archivo .zip. Un skin "
                          "son solo imágenes y texto (nunca programas), así que no puede tocar tu PC.",
                          xalign=0, wrap=True, margin_bottom=8)
        intro.add_css_class("dim")
        self._ws_installed = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        from_file = Gtk.Button(label="Instalar desde un .zip…")
        from_file.connect("clicked", self._ws_pick_zip)
        self._ws_note = Gtk.Label(xalign=0, wrap=True)
        self._ws_note.add_css_class("dim")
        installed = self._card(self._row("Instalados", "Kaesar y Nyra vienen de serie (en Personaje). «Enviar» se lo "
                                         "ofrece a tu grupo de Amigos.", from_file,
                                         below=self._vbox(self._ws_note, self._ws_installed)))
        load = Gtk.Button(label="Ver catálogo")
        load.add_css_class("suggested-action")
        load.connect("clicked", lambda *_: self._ws_load_catalog())
        self._ws_catalog_status = Gtk.Label(xalign=0, wrap=True)
        self._ws_catalog_status.add_css_class("dim")
        self._ws_catalog = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        repo = (self.cfg.get("updates") or {}).get("repo", "")
        catalog = self._card(self._row("Catálogo del workshop", f"Los skins publicados en github.com/{repo} "
                                       "(carpeta workshop).", load,
                                       below=self._vbox(self._ws_catalog_status, self._ws_catalog)))
        self._ws_refresh_installed()
        return self._page(intro, self._heading("Tus skins"), installed, self._heading("Descargar"), catalog,
                          self._heading("Crea tu skin"), self._ws_creator())

    def _ws_refresh_installed(self):
        child = self._ws_installed.get_first_child()
        while child:
            self._ws_installed.remove(child)
            child = self._ws_installed.get_first_child()
        items = skins.installed()
        if not items:
            empty = Gtk.Label(label="Aún no tienes skins.", xalign=0)
            empty.add_css_class("dim")
            self._ws_installed.append(empty)
        current = self.cfg.get("avatar", "")
        for sk in items:
            use = Gtk.Button(label="En uso" if current == "skin:" + sk["id"] else "Usar",
                             sensitive=current != "skin:" + sk["id"])
            use.connect("clicked", lambda *_a, i=sk["id"]: self._ws_use(i))
            edit = Gtk.Button(label="Editar", tooltip_text="Abrirlo en «Crea tu skin» para cambiarlo")
            edit.connect("clicked", lambda *_a, i=sk["id"]: self._cr_load(i))
            send = Gtk.Button(label="Enviar", tooltip_text="Ofrecérselo a tu grupo de Amigos",
                              sensitive=self.app.friends.ready())
            send.connect("clicked", lambda b, i=sk["id"]: self._ws_send(i, b))
            delete = Gtk.Button(label="Borrar")
            delete.connect("clicked", lambda *_a, i=sk["id"]: self._ws_remove(i))
            box = Gtk.Box(spacing=6)
            for b in (use, edit, send, delete):
                box.append(b)
            sub = f"de {sk['author']} · v{sk['version']}" + (f" · {sk['description']}" if sk["description"] else "")
            if sk["character"]["personality"]:
                sub += "\nPersonalidad: " + sk["character"]["personality"][:180] + (
                    "…" if len(sk["character"]["personality"]) > 180 else "")
            self._ws_installed.append(self._row(sk["name"], sub, box))

    def _ws_send(self, skin_id, button):
        button.set_sensitive(False)
        self._ws_note.set_text("Enviando a tu grupo…")
        self.app.share_skin(skin_id, "*", done=lambda ok, text: (
            self._ws_note.set_text(("✔ " if ok else "⚠ ") + text), button.set_sensitive(True)))

    def _ws_use(self, skin_id):
        self._set_avatar("skin:" + skin_id)
        self._refresh_avatar_choices()
        self.changed()
        self._ws_refresh_installed()

    def _ws_remove(self, skin_id):
        if self.cfg.get("avatar") == "skin:" + skin_id:
            self._set_avatar("kaesar")
        skins.remove(skin_id)
        self._refresh_avatar_choices()
        self.changed()
        self._ws_refresh_installed()

    def _ws_installed_ok(self, meta):
        self._refresh_avatar_choices()
        self._ws_refresh_installed()
        self._ws_note.set_text(f"✔ Instalado «{meta['name']}». Pulsa «Usar» para ponértelo.")

    def _ws_pick_zip(self, *_):
        def install(path):
            try:
                self._ws_installed_ok(skins.install_file(path))
            except (skins.SkinError, OSError) as e:
                self._ws_note.set_text(f"⚠ No pude instalar ese skin: {e}")
        if hasattr(Gtk, "FileDialog"):
            dialog = Gtk.FileDialog(title="Elige el skin (.zip)")
            filt = Gtk.FileFilter()
            filt.add_pattern("*.zip")
            filt.set_name("Skins (.zip)")
            store = Gio.ListStore.new(Gtk.FileFilter)
            store.append(filt)
            dialog.set_filters(store)

            def done(dlg, result):
                try:
                    f = dlg.open_finish(result)
                except GLib.Error:
                    return
                if f and f.get_path():
                    install(f.get_path())
            dialog.open(self, None, done)
        else:
            chooser = Gtk.FileChooserNative(title="Elige el skin (.zip)", transient_for=self,
                                            action=Gtk.FileChooserAction.OPEN)

            def response(dlg, code):
                if code == Gtk.ResponseType.ACCEPT and dlg.get_file():
                    install(dlg.get_file().get_path())
                self._chooser = None
            chooser.connect("response", response)
            self._chooser = chooser
            chooser.show()

    def _ws_load_catalog(self):
        self._ws_catalog_status.set_text("Cargando el catálogo…")
        repo = (self.cfg.get("updates") or {}).get("repo", "")

        def work():
            try:
                items = skins.catalog(repo)
                previews = {}
                for it in items[:30]:
                    if it["preview"]:
                        try:
                            previews[it["id"]] = skins.download(it["preview"], 600 * 1024)
                        except Exception:
                            pass
                GLib.idle_add(lambda: self._ws_show_catalog(items, previews) or False)
            except Exception as e:
                msg = f"No pude cargar el catálogo: {e}"
                GLib.idle_add(lambda: self._ws_catalog_status.set_text(msg) or False)
        threading.Thread(target=work, daemon=True).start()

    def _ws_show_catalog(self, items, previews):
        child = self._ws_catalog.get_first_child()
        while child:
            self._ws_catalog.remove(child)
            child = self._ws_catalog.get_first_child()
        self._ws_catalog_status.set_text(f"{len(items)} skins en el catálogo." if items else
                                         "El catálogo está vacío por ahora.")
        have = {s["id"]: s["version"] for s in skins.installed()}
        for it in items:
            label = "Descargar" if it["id"] not in have else (
                "Actualizar" if it["version"] and it["version"] != have[it["id"]] else "Reinstalar")
            btn = Gtk.Button(label=label)
            btn.connect("clicked", lambda b, item=it: self._ws_download(item, b))
            row = self._row(it["name"], f"de {it['author'] or 'anónimo'}" + (
                f" · v{it['version']}" if it["version"] else "") + (
                f"\n{it['description']}" if it["description"] else ""), btn)
            data = previews.get(it["id"])
            if data:
                try:
                    texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
                    pic = Gtk.Picture.new_for_paintable(texture)
                    pic.set_size_request(56, 72)
                    pic.set_can_shrink(True)
                    line = row.get_first_child()
                    line.prepend(pic)
                except GLib.Error:
                    pass
            self._ws_catalog.append(row)

    def _ws_download(self, item, button):
        button.set_sensitive(False)
        button.set_label("Descargando…")

        def work():
            try:
                meta = skins.install_zip(skins.download(item["zip"]))
                GLib.idle_add(lambda: (self._ws_installed_ok(meta), button.set_label("Instalado")) and False)
            except Exception as e:
                msg = f"⚠ No pude instalar «{item['name']}»: {e}"
                GLib.idle_add(lambda: (button.set_label("Reintentar"), button.set_sensitive(True),
                                       self._ws_note.set_text(msg)) and False)
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ creador de skins
    def _ws_creator(self):
        """Crea tu skin: parte de un busto, de Nyra o de tus dibujos; elige colores, personalidad y voz."""
        import skin_maker
        self._sm = skin_maker
        self._cr = {"base": "kaesar", "folder": "", "colors": skin_maker.default_colors("kaesar"),
                    "id": "", "version": "", "frame": 0}
        self._cr_preview = skin_maker.Preview()
        area = Gtk.DrawingArea(content_width=168, content_height=224)
        area.set_draw_func(self._cr_draw)
        self._cr_area = area
        shown = Gtk.Frame(child=area, valign=Gtk.Align.START)
        shown.add_css_class("card")

        self._cr_base = Gtk.DropDown.new_from_strings(["…"])
        self._cr_base.set_size_request(250, -1)
        self._cr_base.connect("notify::selected", self._cr_base_changed)
        self._cr_colors = Gtk.Box(spacing=6)
        self._cr_folder_label = Gtk.Label(label="Ninguna carpeta elegida.", xalign=0, wrap=True, max_width_chars=34)
        self._cr_folder_label.add_css_class("dim")
        pick = Gtk.Button(label="Elegir carpeta…")
        pick.connect("clicked", self._cr_choose_folder)
        self._cr_folder_row = self._vbox(pick, self._cr_folder_label)
        self._cr_status = Gtk.Label(xalign=0, wrap=True, max_width_chars=34)
        self._cr_status.add_css_class("dim")
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, hexpand=True)
        for title, widget in (("Partir de", self._cr_base), ("Colores", self._cr_colors), (None, self._cr_folder_row),
                              (None, self._cr_status)):
            if title:
                t = Gtk.Label(label=title, xalign=0)
                t.add_css_class("row-title")
                side.append(t)
            side.append(widget)
        top = Gtk.Box(spacing=16, margin_bottom=6)
        top.append(shown)
        top.append(side)

        self._cr_name = Gtk.Entry(placeholder_text="Nombre del personaje", width_chars=24)
        self._cr_author = Gtk.Entry(text=self.cfg.get("user_name") or "", placeholder_text="Tu nombre", width_chars=24)
        self._cr_desc = Gtk.Entry(placeholder_text="Una frase que lo describa", width_chars=24)
        self._cr_voices = nyra_voice.voice_choices()
        self._cr_voice = Gtk.DropDown.new_from_strings([label for label, _v in self._cr_voices])
        self._cr_voice.set_size_request(250, -1)
        self._cr_male = Gtk.Switch(active=True)
        self._cr_persona = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, height_request=96)
        self._cr_persona.add_css_class("card")
        count = Gtk.Label(label=f"0 / {skins.MAX_PERSONALITY}", xalign=1)
        count.add_css_class("dim")

        def counted(buf):
            n = buf.get_char_count()
            count.set_text(f"{n} / {skins.MAX_PERSONALITY}" + ("  (se recortará)" if n > skins.MAX_PERSONALITY else ""))
        self._cr_persona.get_buffer().connect("changed", counted)

        save = Gtk.Button(label="Guardar y usar")
        save.add_css_class("suggested-action")
        save.connect("clicked", lambda *_: self._cr_save(use=True))
        send = Gtk.Button(label="Enviar a mis amigos")
        send.connect("clicked", lambda *_: self._cr_send())
        publish = Gtk.Button(label="Publicar en el Workshop")
        publish.connect("clicked", lambda *_: self._cr_publish())
        new = Gtk.Button(label="Empezar de cero")
        new.connect("clicked", lambda *_: self._cr_load(None))
        actions = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, column_spacing=6,
                              row_spacing=6, homogeneous=False)
        for b in (save, send, publish, new):
            actions.append(b)
        self._cr_result = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self._cr_result.add_css_class("dim")
        guide = Gtk.Label(xalign=0, wrap=True, use_markup=True, label=(
            "¿Vas a dibujar tus propias poses? Lee el <a href=\"https://github.com/"
            f"{(self.cfg.get('updates') or {}).get('repo', '')}/blob/main/workshop/MANUAL-SKINS.md\">"
            "manual para crear skins</a>: tamaños, nombres de las poses y cómo publicarlo."))
        guide.add_css_class("dim")

        self._cr_refresh_bases()
        self._cr_rebuild_colors()
        self._cr_refresh()
        GLib.timeout_add(850, self._cr_tick)
        return self._card(
            self._row(None, None, None, below=top),
            self._row("Nombre", None, self._cr_name),
            self._row("Autor", "Sale en el Workshop junto al skin.", self._cr_author),
            self._row("Descripción", None, self._cr_desc),
            self._row("Voz", None, self._cr_voice),
            self._row("Personaje masculino", "Para hablar de él o de ella como toca.", self._cr_male),
            self._row("Personalidad", "Quién es, cómo habla, qué le gusta. Es su forma de ser, no órdenes: "
                      "nunca le da permisos.", count, below=self._cr_persona),
            self._row(None, None, None, below=self._vbox(actions, self._cr_result, guide)),
        )

    def _cr_tick(self):
        if self._cr_area.get_root() is None:
            self._cr_preview.close()
            return False
        if self._cr_area.get_mapped():
            self._cr["frame"] += 1
            self._cr_area.queue_draw()
        return True

    def _cr_draw(self, _area, ctx, width, height):
        pose = self._sm.ANIMATION[self._cr["frame"] % len(self._sm.ANIMATION)]
        self._cr_preview.draw(ctx, width, height, pose, background="#17141b")

    def _cr_refresh(self):
        self._cr_preview.update(self._cr["base"], self._cr["folder"], self._cr["colors"],
                                restore=self.cfg.get("colors"))
        self._cr_status.set_text(("⚠ " + self._cr_preview.error) if self._cr_preview.error else "")
        self._cr_folder_row.set_visible(self._sm.needs_folder(self._cr["base"]))
        self._cr_area.queue_draw()

    def _cr_refresh_bases(self):
        self._cr_bases = self._sm.bases()
        values = [v for _l, v in self._cr_bases]
        self._loading = True
        self._cr_base.set_model(Gtk.StringList.new([label for label, _v in self._cr_bases]))
        self._cr_base.set_selected(values.index(self._cr["base"]) if self._cr["base"] in values else 0)
        self._loading = False
        if self._cr["base"] not in values:
            self._cr["base"] = values[0]

    def _cr_base_changed(self, dd, _p):
        if self._loading or dd.get_selected() >= len(self._cr_bases):
            return
        self._cr["base"] = self._cr_bases[dd.get_selected()][1]
        self._cr["colors"] = self._sm.default_colors(self._cr["base"])
        self._cr_rebuild_colors()
        self._cr_refresh()

    def _cr_rebuild_colors(self):
        child = self._cr_colors.get_first_child()
        while child:
            self._cr_colors.remove(child)
            child = self._cr_colors.get_first_child()
        keys = self._sm.color_keys(self._cr["base"])
        if not keys:
            note = Gtk.Label(label="Este dibujo ya trae sus colores.", xalign=0)
            note.add_css_class("dim")
            self._cr_colors.append(note)
            return
        for key, tip in keys:
            rgba = Gdk.RGBA()
            rgba.parse(self._cr["colors"].get(key) or "#ffffff")
            if hasattr(Gtk, "ColorDialogButton"):
                btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False, title=tip))
                btn.set_rgba(rgba)
                btn.connect("notify::rgba", lambda b, _p, k=key: self._cr_color(k, b.get_rgba()))
            else:
                btn = Gtk.ColorButton(rgba=rgba, title=tip)
                btn.connect("color-set", lambda b, k=key: self._cr_color(k, b.get_rgba()))
            btn.set_tooltip_text(tip)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            box.append(btn)
            label = Gtk.Label(label=tip)
            label.add_css_class("dim")
            box.append(label)
            self._cr_colors.append(box)
        reset = Gtk.Button(label="↺", tooltip_text="Colores originales", valign=Gtk.Align.START)
        reset.connect("clicked", lambda *_: (self._cr.__setitem__("colors", self._sm.default_colors(self._cr["base"])),
                                             self._cr_rebuild_colors(), self._cr_refresh()))
        self._cr_colors.append(reset)

    def _cr_color(self, key, c):
        self._cr["colors"][key] = sprite.rgb_to_hex((c.red, c.green, c.blue))
        self._cr_refresh()

    def _cr_choose_folder(self, *_):
        def chosen(path):
            self._cr["folder"] = path
            found = [p for p in skins.POSES if os.path.isfile(os.path.join(path, p + ".png"))]
            self._cr_folder_label.set_text(path + "\nPoses: " + (", ".join(found) or "ninguna (falta idle.png)"))
            self._cr_refresh()
        if hasattr(Gtk, "FileDialog"):
            def done(dlg, result):
                try:
                    f = dlg.select_folder_finish(result)
                except GLib.Error:
                    return
                if f and f.get_path():
                    chosen(f.get_path())
            Gtk.FileDialog(title="Carpeta con tus poses (idle.png, talk.png…)").select_folder(self, None, done)
        else:
            chooser = Gtk.FileChooserNative(title="Carpeta con tus poses", transient_for=self,
                                            action=Gtk.FileChooserAction.SELECT_FOLDER)

            def response(dlg, code):
                if code == Gtk.ResponseType.ACCEPT and dlg.get_file():
                    chosen(dlg.get_file().get_path())
                self._chooser = None
            chooser.connect("response", response)
            self._chooser = chooser
            chooser.show()

    def _cr_fields(self):
        buf = self._cr_persona.get_buffer()
        i = self._cr_voice.get_selected()
        return {"id": self._cr["id"], "version": self._cr["version"], "name": self._cr_name.get_text().strip(),
                "author": self._cr_author.get_text().strip(), "description": self._cr_desc.get_text().strip(),
                "personality": buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip(),
                "voice": self._cr_voices[i][1] if i < len(self._cr_voices) else "",
                "male": self._cr_male.get_active()}

    def _cr_make(self):
        """Crea e instala el skin. Devuelve su meta, o None (y explica el problema)."""
        try:
            meta, blob = self._sm.make(self._cr_fields(), self._cr["base"], self._cr["folder"], self._cr["colors"],
                                       restore=self.cfg.get("colors"))
            skins.install_zip(blob)
            path = self._sm.save_zip(meta, blob)
        except (skins.SkinError, OSError) as e:
            self._cr_result.set_text(f"⚠ {e}")
            return None
        self._cr["id"], self._cr["version"] = meta["id"], meta["version"]      # guardar otra vez lo actualiza
        self._cr_refresh_bases()
        self._refresh_avatar_choices()
        self._ws_refresh_installed()
        meta["path"] = path
        return meta

    def _cr_save(self, use=True):
        meta = self._cr_make()
        if not meta:
            return
        if use:
            self._set_avatar("skin:" + meta["id"])
            self._refresh_avatar_choices()
            self.changed()
            self._ws_refresh_installed()
        self._cr_result.set_text(f"✔ «{meta['name']}» v{meta['version']} guardado" + (" y puesto" if use else "") +
                                 f". Copia del .zip: {meta['path']}")

    def _cr_send(self):
        if not self.app.friends.ready():
            self._cr_result.set_text("⚠ Para enviarlo, primero únete a un grupo en Ajustes → Amigos.")
            return
        meta = self._cr_make()
        if meta:
            self._cr_result.set_text(f"Enviando «{meta['name']}» a tu grupo…")
            self.app.share_skin(meta["id"], "*", done=lambda ok, text: self._cr_result.set_text(
                ("✔ " if ok else "⚠ ") + text))

    def _cr_publish(self):
        meta = self._cr_make()
        if not meta:
            return
        import apps
        repo = (self.cfg.get("updates") or {}).get("repo", "")
        apps.open_link(self._sm.publish_url(repo, meta))
        self._open_path(os.path.dirname(meta["path"]))
        self._cr_result.set_text(
            f"Se abrió el formulario del Workshop en GitHub (necesitas una cuenta gratis) y la carpeta donde está "
            f"«{os.path.basename(meta['path'])}». Arrastra ese archivo al recuadro «Archivo del skin», marca las "
            "reglas y pulsa «Submit new issue». Un bot lo revisa en minutos y, cuando se apruebe, saldrá en el "
            "catálogo para todos.")

    def _cr_load(self, skin_id):
        """Carga un skin instalado en el creador (o lo deja en blanco con None)."""
        f = self._sm.fields_of(skin_id) if skin_id else None
        f = f or {"id": "", "version": "", "name": "", "author": self.cfg.get("user_name") or "", "description": "",
                  "personality": "", "voice": "", "male": True, "base": "kaesar", "colors": {}}
        self._cr.update(id=f["id"], version=f["version"], base=f["base"], folder="")
        self._cr["colors"] = f["colors"] or self._sm.default_colors(f["base"])
        self._cr_name.set_text(f["name"])
        self._cr_author.set_text(f["author"])
        self._cr_desc.set_text(f["description"])
        self._cr_persona.get_buffer().set_text(f["personality"])
        self._cr_male.set_active(f["male"])
        voices = [v for _l, v in self._cr_voices]
        self._cr_voice.set_selected(voices.index(f["voice"]) if f["voice"] in voices else 0)
        self._cr_refresh_bases()
        self._cr_rebuild_colors()
        self._cr_refresh()
        self._cr_result.set_text(f"Editando «{f['name']}». Cambia lo que quieras y pulsa «Guardar y usar»."
                                 if skin_id else "")
        self._cr_name.grab_focus()

    def skins_changed(self):
        """Lo llama el personaje cuando instala un skin que te ha mandado un amigo."""
        self._refresh_avatar_choices()
        self._ws_refresh_installed()
        if hasattr(self, "_cr_base"):
            self._cr_refresh_bases()

    def _page_system(self):
        autostart = Gtk.Switch(active=os.path.exists(AUTOSTART_PATH))
        autostart.connect("notify::active", self._on_autostart)
        rows = [self._row("Abrir Nyra al iniciar sesión", "Crea una entrada de inicio automático.",
                          autostart)]
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            rows.append(self._row(
                "¿Usas Hyprland?",
                f"Si no arranca sola, pega esta línea al final de {hypr_file()}:",
                below=self._copy_line(hypr_autostart_line(launcher_command()))))
        start = self._card(*rows)

        folder = Gtk.Button(label="Abrir carpeta")
        folder.connect("clicked", lambda *_: self._open_path(nyra_config.CONFIG_DIR))
        log = Gtk.Button(label="Ver registro")
        log.connect("clicked", lambda *_: self._open_path(nyra_config.LOG_PATH))
        self.reset_btn = Gtk.Button(label="Restablecer")
        self.reset_btn.connect("clicked", self._on_reset)
        quit_btn = Gtk.Button(label="Cerrar Nyra")
        quit_btn.connect("clicked", lambda *_: self.app.quit())
        upd = self.cfg.setdefault("updates", dict(nyra_config.DEFAULTS["updates"]))
        check_now = Gtk.Button(label="Buscar ahora")
        check_now.connect("clicked", lambda *_: self.app.check_updates(manual=True))
        updates = self._card(
            self._row("Avisarme de las versiones nuevas", "Mira en silencio cada 6 horas si hay una versión "
                      "nueva en GitHub y te pregunta antes de instalarla.",
                      self._switch(lambda: upd.get("auto", True), self._set("updates", "auto"))),
            self._row(f"Versión instalada: {nyra_config.VERSION}", "Repositorio: " + upd.get("repo", ""), check_now),
        )
        files = self._card(
            self._row("Carpeta de configuración", nyra_config.CONFIG_DIR, folder),
            self._row("Registro de errores", "Útil si algo falla y quieres pedir ayuda.", log),
            self._row("Volver a los ajustes de fábrica", None, self.reset_btn),
            self._row("Cerrar a Nyra", "Puedes abrirla otra vez desde el lanzador de aplicaciones.",
                      quit_btn),
        )

        about = Gtk.Label(
            label=f"Nyra {nyra_config.VERSION} · Sesión: {os.environ.get('XDG_SESSION_TYPE', '?')} · "
                  f"Escritorio: {os.environ.get('XDG_CURRENT_DESKTOP', '?')}", xalign=0, wrap=True,
            margin_top=14)
        about.add_css_class("dim")
        self.improve_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, height_request=58)
        go = Gtk.Button(label="Mejorar")
        go.connect("clicked", self._start_improvement)
        undo = Gtk.Button(label="Volver atrás", sensitive=improve.has_previous())
        undo.connect("clicked", lambda *_: self.app.undo_improvement())
        upgrades = self._card(
            self._row("Pídele una mejora",
                      "Describe el cambio. Nyra edita una copia de su código con Claude Code, la prueba y "
                      "te pregunta antes de aplicarla. Gasta de tu plan de Claude.",
                      go, below=self.improve_view),
            self._row("Volver a la versión anterior", "Deshace la última mejora aplicada.", undo),
        )
        return self._page(self._heading("Inicio"), start, self._heading("Actualizaciones"), updates,
                          self._heading("Mejoras"), upgrades, self._heading("Mantenimiento"), files, about)

    def _start_improvement(self, *_):
        buf = self.improve_view.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
        if text:
            buf.set_text("")
            self.app.start_improvement(text)

    def _on_autostart(self, switch, _pspec):
        try:
            if switch.get_active():
                os.makedirs(os.path.dirname(AUTOSTART_PATH), exist_ok=True)
                with open(AUTOSTART_PATH, "w", encoding="utf-8") as f:
                    f.write("[Desktop Entry]\nType=Application\nName=Nyra\n"
                            "Comment=Compañera de escritorio\n"
                            f"Exec={launcher_command()}\nX-GNOME-Autostart-enabled=true\n")
            elif os.path.exists(AUTOSTART_PATH):
                os.remove(AUTOSTART_PATH)
        except OSError as e:
            print(f"[nyra] No pude cambiar el inicio automático: {e}")

    def _open_path(self, path):
        try:
            if not os.path.exists(path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                if path.endswith(".log"):
                    open(path, "a").close()
                else:
                    os.makedirs(path, exist_ok=True)
            Gio.AppInfo.launch_default_for_uri("file://" + path, None)
        except (OSError, GLib.Error) as e:
            print(f"[nyra] No pude abrir {path}: {e}")

    def _on_reset(self, btn):
        if btn.get_label() != "¿Seguro? Pulsa otra vez":
            btn.set_label("¿Seguro? Pulsa otra vez")
            GLib.timeout_add(4000, lambda: btn.set_label("Restablecer") or False)
            return
        fresh = nyra_config.reset()
        self.cfg.clear()
        self.cfg.update(fresh)
        nyra_config.save(self.cfg)
        self.app.apply_config()
        self.app.settings_win = None
        self.close()
        self.app.open_settings()
