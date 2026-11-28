"""Ventana de Ajustes en Windows (Qt). Todo se configura aqui: no hay que editar archivos.

Los cambios se aplican al instante y se guardan solos.
"""

import os
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

import brain as brains
import config as nyra_config
import friends as nyra_friends
import improve
import skins
import sprite
import voice as nyra_voice
import win_platform

CLAUDE_MODELS = [("Rápido · Haiku (recomendado)", "haiku"), ("Equilibrado · Sonnet", "sonnet"),
                 ("Más listo · Opus", "opus"), ("El que use tu Claude Code", "")]
STT_MODELS = [("Equilibrado (recomendado)", "small"), ("Rápido, menos preciso", "base"),
              ("Muy preciso, lento", "medium"), ("Mínimo", "tiny")]
LEVELS = [("Básico  ·  solo abrir apps, enlaces y música", "basic"),
          ("Total  ·  pantalla, ratón, teclado y PowerShell", "full")]
PAGES = [("character", "Personaje"), ("brain", "Cerebro"), ("voice", "Voz"),
         ("permissions", "Permisos"), ("friends", "Amigos"), ("workshop", "Workshop"), ("system", "Sistema")]
COLOR_SETS = {
    "nyra": ("colors", nyra_config.DEFAULT_COLORS, (("hair1", "Pelo"), ("hair2", "Mechas"), ("neon", "Neón"))),
    "kaesar": ("statue_colors", nyra_config.DEFAULT_STATUE_COLORS,
               (("light", "Mármol"), ("dark", "Sombra"), ("accent", "Acento"))),
}

STYLE = """
QWidget#settings { background-color: #15121b; color: #ece9f8; font-size: 10pt; }
QWidget#side { background-color: #100e15; }
QListWidget { background: transparent; border: none; color: #cfcbe0; font-size: 10.5pt; outline: 0; }
QListWidget::item { padding: 8px 14px; border-radius: 8px; margin: 1px 8px; }
QListWidget::item:selected { background-color: #2a2438; color: #ffffff; }
QFrame#card { background-color: #1e1a27; border-radius: 12px; }
QLabel#heading { color: #ffffff; font-size: 13pt; font-weight: bold; padding: 6px 2px 2px 2px; }
QLabel#title { color: #f3f1fb; font-weight: 600; }
QLabel#sub, QLabel#dim { color: #9d97b3; font-size: 9pt; }
QLabel#bad { color: #ffb4c8; font-size: 9pt; }
QLabel#good { color: #b9f7a8; font-size: 9pt; }
QLabel#mono { color: #d9d4ee; font-family: Consolas, monospace; font-size: 9pt; }
QLabel#name { color: #ffffff; font-size: 14pt; font-weight: bold; font-family: Consolas, monospace; }
QPushButton { background-color: #2c2738; color: #f1eefb; border: none; border-radius: 7px; padding: 6px 14px; }
QPushButton:hover { background-color: #3a3349; }
QPushButton:disabled { color: #6d6780; }
QPushButton#accent { background-color: #e9dccf; color: #1b1416; font-weight: bold; }
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox { background-color: #100e16; color: #ece9f8; border: 1px solid #332c42;
    border-radius: 7px; padding: 5px 8px; selection-background-color: #ff2e87; }
QComboBox QAbstractItemView { background-color: #1e1a27; color: #ece9f8; selection-background-color: #2a2438; }
QCheckBox::indicator { width: 34px; height: 18px; border-radius: 9px; background-color: #3a3349; }
QCheckBox::indicator:checked { background-color: #e9dccf; }
QSlider::groove:horizontal { height: 6px; background: #332c42; border-radius: 3px; }
QSlider::handle:horizontal { background: #e9dccf; width: 16px; margin: -6px 0; border-radius: 8px; }
QScrollArea { border: none; background-color: #15121b; }
QWidget#page { background-color: #15121b; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: #3a3349; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


class _Bridge(QObject):
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda fn: fn(), Qt.QueuedConnection)


class SettingsWindow(QWidget):
    def __init__(self, app):
        super().__init__(None, Qt.Window)
        self.app = app
        self.cfg = app.cfg
        self.bridge = _Bridge()
        self._loading = False
        self._save_timer = QTimer(self, singleShot=True, interval=400)
        self._save_timer.timeout.connect(self._save_now)
        self.setObjectName("settings")
        self.setStyleSheet(STYLE)
        self.setWindowTitle("Ajustes de " + nyra_config.who(self.cfg))
        self.resize(940, 680)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        side = QWidget(objectName="side")
        side.setFixedWidth(230)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 18, 0, 14)
        self.preview = QLabel(alignment=Qt.AlignCenter)
        self.preview.setFixedHeight(290)
        self.side_name = QLabel(nyra_config.who(self.cfg).upper(), objectName="name", alignment=Qt.AlignCenter)
        sl.addWidget(self.preview)
        sl.addWidget(self.side_name)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(14, 6, 14, 10)
        for label, fn in (("Bailar", lambda: self.app.dance(4)), ("Saludar", self._wave)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            buttons.addWidget(b)
        sl.addLayout(buttons)
        self.nav = QListWidget()
        for _key, label in PAGES:
            self.nav.addItem(label)
        sl.addWidget(self.nav, 1)
        hint = QLabel("Los cambios se aplican al instante\ny se guardan solos.", objectName="dim",
                      alignment=Qt.AlignCenter)
        sl.addWidget(hint)
        sl.addWidget(QLabel(f"Versión {nyra_config.VERSION}", objectName="dim", alignment=Qt.AlignCenter))
        root.addWidget(side)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        builders = {"character": self._page_character, "brain": self._page_brain, "voice": self._page_voice,
                    "permissions": self._page_permissions, "friends": self._page_friends,
                    "workshop": self._page_workshop,
                    "system": self._page_system}
        self.page_index = {}
        for key, _label in PAGES:
            self.page_index[key] = self.stack.count()
            self.stack.addWidget(self._scroll(builders[key]()))
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

        self.preview_timer = QTimer(self, interval=80)
        self.preview_timer.timeout.connect(self._draw_preview)
        self.preview_timer.start()
        self.friends_timer = QTimer(self, interval=3000)
        self.friends_timer.timeout.connect(self._refresh_friends)
        self.friends_timer.start()
        self._draw_preview()
        self._refresh_claude()

    # ------------------------------------------------------------ utilidades
    def show_page(self, key):
        if key in self.page_index:
            self.nav.setCurrentRow(self.page_index[key])

    def closeEvent(self, ev):
        self._save_now()
        self.preview_timer.stop()
        self.friends_timer.stop()
        self.app.settings_closed()
        super().closeEvent(ev)

    def in_ui(self, fn, *args):
        self.bridge.call.emit(lambda: fn(*args))

    def changed(self):
        """Algo cambio: aplicarlo ya y guardarlo enseguida."""
        if self._loading:
            return
        self.app.apply_config()
        self.side_name.setText(nyra_config.who(self.cfg).upper())
        self.setWindowTitle("Ajustes de " + nyra_config.who(self.cfg))
        self._save_timer.start()

    def _save_now(self):
        try:
            nyra_config.save(self.cfg)
        except OSError as e:
            print(f"[kaesar] No pude guardar los ajustes: {e}", flush=True)

    def _set(self, *path):
        def setter(value):
            target = self.cfg
            for key in path[:-1]:
                target = target.setdefault(key, {})
            target[path[-1]] = value
            self.changed()
        return setter

    @staticmethod
    def _scroll(widget):
        area = QScrollArea(widgetResizable=True)
        area.setWidget(widget)
        return area

    @staticmethod
    def _page(*items):
        page = QWidget(objectName="page")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(26, 20, 26, 24)
        lay.setSpacing(10)
        for it in items:
            lay.addWidget(it)
        lay.addStretch(1)
        return page

    @staticmethod
    def _heading(text):
        return QLabel(text, objectName="heading")

    @staticmethod
    def _note(text, kind="dim"):
        label = QLabel(text, objectName=kind, wordWrap=True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        return label

    @staticmethod
    def _card(*rows):
        card = QFrame(objectName="card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(0)
        for i, row in enumerate(rows):
            if i:
                line = QFrame()
                line.setFixedHeight(1)
                line.setStyleSheet("background-color: #2a2436;")
                lay.addWidget(line)
            lay.addWidget(row)
        return card

    @staticmethod
    def _row(title, subtitle, widget, below=None):
        row = QWidget()
        outer = QVBoxLayout(row)
        outer.setContentsMargins(0, 9, 0, 9)
        outer.setSpacing(6)
        top = QHBoxLayout()
        text = QVBoxLayout()
        text.setSpacing(2)
        if title:
            text.addWidget(QLabel(title, objectName="title", wordWrap=True))
        if subtitle:
            text.addWidget(QLabel(subtitle, objectName="sub", wordWrap=True))
        top.addLayout(text, 1)
        if widget is not None:
            top.addWidget(widget, 0, Qt.AlignRight | Qt.AlignVCenter)
        outer.addLayout(top)
        if below is not None:
            outer.addWidget(below)
        return row

    def _switch(self, getter, setter):
        box = QCheckBox()
        box.setChecked(bool(getter()))
        box.toggled.connect(lambda v: setter(bool(v)))
        return box

    def _combo(self, choices, getter, setter, width=280):
        combo = QComboBox()
        combo.setFixedWidth(width)
        values = [v for _l, v in choices]
        for label, _v in choices:
            combo.addItem(label)
        current = getter()
        combo.setCurrentIndex(values.index(current) if current in values else 0)
        combo.values = values                  # se puede cambiar despues (ver _refresh_avatar_choices)
        combo.currentIndexChanged.connect(
            lambda i: setter(combo.values[i]) if 0 <= i < len(combo.values) and not self._loading else None)
        return combo

    def _entry(self, getter, setter, placeholder="", width=280):
        entry = QLineEdit(getter() or "")
        entry.setPlaceholderText(placeholder)
        entry.setFixedWidth(width)
        entry.textChanged.connect(lambda t: setter(t))
        return entry

    def _slider(self, lo, hi, getter, setter, scale=1, width=230):
        s = QSlider(Qt.Horizontal)
        s.setRange(int(lo * scale), int(hi * scale))
        s.setValue(int(round(float(getter()) * scale)))
        s.setFixedWidth(width)
        s.valueChanged.connect(lambda v: setter(v / scale if scale != 1 else v))
        return s

    # ------------------------------------------------------------ vista previa
    def _draw_preview(self):
        a = self.app
        k = 4
        w, h = sprite.W * k, (sprite.H + 3) * k
        saved = (a.scale, a.facing, a.hidden)
        a.scale, a.facing, a.hidden = k, 1, False
        try:
            from win_main import render_qimage
            img = render_qimage(lambda ctx: a.paint(ctx, 3), w, h, self.devicePixelRatioF())
        finally:
            a.scale, a.facing, a.hidden = saved
        self.preview.setPixmap(QPixmap.fromImage(img))

    def _wave(self):
        import time
        self.app.wave_until = time.time() + 2.5
        self.app.happy_until = time.time() + 2.5

    # ------------------------------------------------------------ Personaje
    def _page_character(self):
        cfg = self.cfg
        items = []
        if not cfg.get("setup_done"):
            items.append(self._note("¡Hola! Así se configura tu compañero de escritorio. Elige su aspecto, "
                                    "ponle nombre, dile cómo llamarte y revisa Cerebro para conectar tu cuenta "
                                    "de Claude. Todo se guarda solo.", "good"))
        self.name_entry = self._entry(lambda: cfg["name"], self._set("name"), nyra_config.avatar(cfg)["name"])
        personality = QPlainTextEdit(cfg.get("personality", ""))
        personality.setPlaceholderText("Por ejemplo: habla como un comentarista de fútbol, usa más latín…")
        personality.setFixedHeight(70)
        personality.textChanged.connect(lambda: self._set("personality")(personality.toPlainText()))
        identity = self._card(
            self._row("Personaje", "Cada uno tiene su propia personalidad y voz. Consigue más en Workshop.",
                      self._avatar_combo()),
            self._row("Nombre del personaje", None, self.name_entry),
            self._row("Cómo te llama a ti", "Déjalo vacío si prefieres que no use tu nombre.",
                      self._entry(lambda: cfg["user_name"], self._set("user_name"), "Tu nombre")),
            self._row("Personalidad extra", "Se suma a su forma de ser.", None, below=personality),
        )
        self.color_stack = QStackedWidget()
        self.color_buttons = {}
        for avatar, (cfg_key, defaults, keys) in COLOR_SETS.items():
            box = QWidget()
            row = QHBoxLayout(box)
            row.setContentsMargins(0, 0, 0, 0)
            cfg.setdefault(cfg_key, dict(defaults))
            for key, tip in keys:
                btn = QPushButton()
                btn.setToolTip(tip)
                btn.setFixedSize(34, 26)
                btn.clicked.connect(lambda _c=False, ck=cfg_key, k=key, t=tip: self._pick_color(ck, k, t))
                self.color_buttons[(cfg_key, key)] = btn
                row.addWidget(btn)
            reset = QPushButton("↺", toolTip="Colores originales")
            reset.setFixedWidth(36)
            reset.clicked.connect(lambda _c=False, ck=cfg_key, d=defaults: self._reset_colors(ck, d))
            row.addWidget(reset)
            self.color_stack.addWidget(box)
            self.color_stack.setProperty(avatar, self.color_stack.count() - 1)
        skin_note = QLabel("Los colores los trae el skin.", objectName="dim")
        self.color_stack.addWidget(skin_note)
        self.color_stack.setProperty("skin", self.color_stack.count() - 1)
        self._paint_color_buttons()
        self._show_color_page(cfg.get("avatar", "kaesar"))
        self.sprites_label = QLabel(objectName="mono")
        pick = QPushButton("Elegir carpeta")
        pick.clicked.connect(self._pick_sprites)
        clear = QPushButton("✕", toolTip="Volver al personaje original")
        clear.clicked.connect(lambda: self._set_sprites(""))
        sprite_buttons = QWidget()
        sb = QHBoxLayout(sprite_buttons)
        sb.setContentsMargins(0, 0, 0, 0)
        sb.addWidget(pick)
        sb.addWidget(clear)
        self._update_sprites_label()
        look = self._card(
            self._row("Tamaño", None, self._slider(2, 6, lambda: cfg["scale"], self._set("scale"))),
            self._row("Colores", "Kaesar: mármol, sombra y acento. Nyra: pelo, mechas y neón.", self.color_stack),
            self._row("Efectos glitch", "Cortes y destellos de color. Apágalo si prefieres una imagen limpia.",
                      self._switch(lambda: cfg["effects"], self._set("effects"))),
            self._row("Usar mis propios dibujos", "Una carpeta con idle.png (y si quieres blink, talk, wave, "
                      "walk1, walk2, dance1, dance2…), fondo transparente, mirando a la derecha.",
                      sprite_buttons, below=self.sprites_label),
        )
        behavior = self._card(
            self._row("Moverse por", "Levita: puede subir a cualquier parte de la pantalla.",
                      self._combo([("Toda la pantalla", "screen"), ("Solo por abajo", "floor")],
                                lambda: cfg.get("roam", "screen"), self._set("roam"), 220)),
            self._row("Pasear por la pantalla", "Si lo apagas se queda donde lo dejes.",
                      self._switch(lambda: cfg["walk"], self._set("walk"))),
            self._row("Velocidad al caminar", None,
                      self._slider(0.5, 5, lambda: cfg["walk_speed"], self._set("walk_speed"), scale=10)),
            self._row("Altura sobre la barra de tareas", "En píxeles.", self._spin(0, 300, ("floor_offset",))),
            self._row("Mostrar encima de juegos y pantalla completa",
                      "Si está apagado, se esconde mientras juegas o ves un video a pantalla completa.",
                      self._switch(lambda: cfg["over_fullscreen"], self._set("over_fullscreen"))),
        )
        return self._page(*items, self._heading("Quién es"), identity, self._heading("Aspecto"), look,
                          self._heading("Comportamiento"), behavior)

    def _spin(self, lo, hi, path):
        spin = QSpinBox()
        spin.setRange(lo, hi)
        target = self.cfg
        for key in path[:-1]:
            target = target[key]
        spin.setValue(int(target.get(path[-1], 0) or 0))
        spin.valueChanged.connect(lambda v: self._set(*path)(int(v)))
        spin.setFixedWidth(110)
        return spin

    def _set_avatar(self, value):
        """Cambia de personaje; si tenia el nombre y la voz de fabrica, pasan a los del nuevo."""
        old = nyra_config.avatar(self.cfg)
        self.cfg["avatar"] = value
        new = nyra_config.avatar(self.cfg)
        self._loading = True
        if (self.cfg.get("name") or old["name"]) == old["name"]:
            self.cfg["name"] = new["name"]
            self.name_entry.setText(new["name"])
        self.name_entry.setPlaceholderText(new["name"])
        voice = self.cfg.setdefault("voice", {})
        if voice.get("tts_voice") == old["voice"]:
            voice["tts_voice"] = new["voice"]
            combo = getattr(self, "voice_combo", None)
            if combo is not None and new["voice"] in combo.values:
                combo.setCurrentIndex(combo.values.index(new["voice"]))
        self._loading = False
        self._show_color_page(value)
        self.changed()

    def _show_color_page(self, avatar):
        page = avatar if avatar in COLOR_SETS else "skin"
        self.color_stack.setCurrentIndex(self.color_stack.property(page) or 0)

    def _avatar_combo(self):
        self.avatar_combo = self._combo(skins.avatar_choices(), lambda: self.cfg.get("avatar", "kaesar"),
                                        self._set_avatar, 290)
        return self.avatar_combo

    def _refresh_avatar_choices(self):
        """Tras instalar o borrar un skin: rehacer la lista del selector «Personaje»."""
        choices = skins.avatar_choices()
        self._loading = True
        self.avatar_combo.clear()
        self.avatar_combo.values = [v for _l, v in choices]
        for label, _v in choices:
            self.avatar_combo.addItem(label)
        current = self.cfg.get("avatar", "kaesar")
        values = self.avatar_combo.values
        self.avatar_combo.setCurrentIndex(values.index(current) if current in values else 0)
        self._loading = False

    def _paint_color_buttons(self):
        for (cfg_key, key), btn in self.color_buttons.items():
            value = self.cfg.get(cfg_key, {}).get(key) or COLOR_SETS["kaesar" if cfg_key == "statue_colors"
                                                                        else "nyra"][1][key]
            btn.setStyleSheet(f"background-color: {value}; border: 2px solid #3a3349; border-radius: 6px;")

    def _pick_color(self, cfg_key, key, title):
        current = QColor(self.cfg.get(cfg_key, {}).get(key, "#ffffff"))
        color = QColorDialog.getColor(current, self, title)
        if color.isValid():
            self.cfg.setdefault(cfg_key, {})[key] = color.name()
            self._paint_color_buttons()
            self.changed()

    def _reset_colors(self, cfg_key, defaults):
        self.cfg[cfg_key] = dict(defaults)
        self._paint_color_buttons()
        self.changed()

    def _pick_sprites(self):
        folder = QFileDialog.getExistingDirectory(self, "Carpeta con tus dibujos")
        if folder:
            self._set_sprites(folder)

    def _set_sprites(self, folder):
        if folder and not sprite.SpriteSet(folder).ok():
            QMessageBox.warning(self, "Faltan dibujos", "En esa carpeta no hay un idle.png que pueda usar.")
            return
        self.cfg["sprites_dir"] = folder
        self._update_sprites_label()
        self.changed()

    def _update_sprites_label(self):
        folder = self.cfg.get("sprites_dir")
        self.sprites_label.setText(folder if folder else "Ahora: el personaje elegido arriba.")

    # ------------------------------------------------------------ Cerebro
    def _page_brain(self):
        cfg = self.cfg
        self.claude_status = self._note("Comprobando Claude Code…")
        install = QPushButton("Instalar Claude Code")
        install.clicked.connect(self._install_claude)
        login = QPushButton("Iniciar sesión", objectName="accent")
        login.clicked.connect(self._login_claude)
        check = QPushButton("Comprobar")
        check.clicked.connect(self._refresh_claude)
        actions = QWidget()
        al = QHBoxLayout(actions)
        al.setContentsMargins(0, 0, 0, 0)
        for b in (install, login, check):
            al.addWidget(b)
        al.addStretch(1)
        steps = self._note("Necesitas una cuenta de Claude Pro o Max (el plan gratis no incluye Claude Code). "
                           "1) «Instalar Claude Code» abre una ventana azul que lo instala; ciérrala al terminar. "
                           "2) «Iniciar sesión» abre otra ventana y el navegador: entra con tu cuenta. "
                           "3) Pulsa «Comprobar». No se usa ninguna API key.")
        account = self._card(self._row("Claude Code", None, None, below=self.claude_status),
                             self._row(None, None, None, below=actions),
                             self._row("Cómo conectarlo", None, None, below=steps))
        models = self._card(
            self._row("Modelo para conversar", "Haiku contesta mucho más rápido y gasta menos de tu límite.",
                      self._combo(CLAUDE_MODELS, lambda: cfg["claude"].get("model", ""), self._set("claude", "model"))),
            self._row("Modelo para manejar el PC", "Solo con «Control total». Sonnet es el mejor equilibrio; "
                      "Opus acierta más en tareas largas pero tarda bastante más.",
                      self._combo(CLAUDE_MODELS[:3], lambda: cfg["claude"].get("control_model", "sonnet"),
                                  self._set("claude", "control_model"))),
            self._row("Modelo para mejorarse a sí mismo", None,
                      self._combo(CLAUDE_MODELS[:3], lambda: cfg["claude"].get("improve_model", "sonnet"),
                                  self._set("claude", "improve_model"))),
            self._row("Órdenes rápidas", "«Abre Spotify», «pausa la música», «sube el volumen», «qué hora es»… "
                      "se hacen al instante sin preguntarle a la IA.",
                      self._switch(lambda: cfg.get("fast_commands", True), self._set("fast_commands"))),
            self._row("Dato curioso cada…", "En minutos. 0 = nunca. Usa Claude (poco, con Haiku).",
                      self._spin(0, 240, ("fun_facts_minutes",))),
        )
        return self._page(self._heading("Tu cuenta de Claude"), account, self._heading("Modelos"), models)

    def _refresh_claude(self):
        self.claude_status.setText("Comprobando Claude Code…")
        self.claude_status.setObjectName("dim")

        def work():
            exe = brains.find_claude()
            if not exe:
                result = ("No está instalado. Pulsa «Instalar Claude Code».", "bad")
            else:
                version = brains.claude_version(exe)
                v = ".".join(map(str, version)) if version else "?"
                logged = brains.logged_in(exe)
                if logged is True:
                    result = (f"✓ Instalado (versión {v}) y con la sesión iniciada. Todo listo.", "good")
                elif logged is False:
                    result = (f"Instalado (versión {v}), pero falta iniciar sesión.", "bad")
                else:
                    result = (f"Instalado (versión {v}). Si te pide iniciar sesión, pulsa «Iniciar sesión».", "dim")
            self.in_ui(self._show_claude, *result)
        threading.Thread(target=work, daemon=True).start()

    def _show_claude(self, text, kind):
        self.claude_status.setText(text)
        self.claude_status.setObjectName(kind)
        self.claude_status.setStyleSheet(self.claude_status.styleSheet())
        self.claude_status.style().unpolish(self.claude_status)
        self.claude_status.style().polish(self.claude_status)

    def _install_claude(self):
        if not win_platform.open_console(brains.CLAUDE_INSTALL_CMD + "; Write-Host ''; "
                                         "Write-Host 'Listo. Ya puedes cerrar esta ventana y pulsar Iniciar sesion.'",
                                         "Instalar Claude Code"):
            QMessageBox.information(self, "Claude Code", "Ejecuta en una terminal:\n" + brains.CLAUDE_INSTALL_CMD)

    def _login_claude(self):
        exe = brains.find_claude()
        if not exe:
            QMessageBox.information(self, "Claude Code", "Primero pulsa «Instalar Claude Code».")
            return
        win_platform.open_console(f"& '{exe}' auth login; Write-Host ''; "
                                  "Write-Host 'Cuando diga que entraste, cierra esta ventana y pulsa Comprobar.'",
                                  "Iniciar sesion en Claude")

    # ------------------------------------------------------------ Voz
    def _page_voice(self):
        cfg, voice = self.cfg, self.cfg["voice"]
        self.voice_status = self._note("")
        self.voice_log = QLabel(objectName="mono", wordWrap=True)
        self.voice_log.setVisible(False)
        self.install_btn = QPushButton("Instalar")
        self.install_btn.clicked.connect(self._install_voice)
        self._update_voice_status()
        parts = self._card(self._row("Componentes de voz", "Whisper (para entenderte) y Piper (para hablar). "
                                     "Funcionan en tu PC: el audio no sale de tu equipo. Unos 400 MB.",
                                     self.install_btn, below=self.voice_status),
                           self._row(None, None, None, below=self.voice_log))
        mic_test = QPushButton("Probar")
        mic_test.clicked.connect(self.app.listen_toggle)
        self.hotkey_note = self._note(getattr(self.app, "hotkey_error", "") or "", "bad")
        listen = self._card(
            self._row("Hablarle por voz", "Con el botón del micrófono, el menú o el atajo de teclado.",
                      self._switch(lambda: voice["listen"], self._set("voice", "listen"))),
            self._row("Atajo de teclado", "Funciona aunque estés en otro programa: púlsalo, habla y espera.",
                      self._combo(win_platform.HOTKEYS, lambda: cfg.get("hotkey", "alt+z"), self._set_hotkey),
                      below=self.hotkey_note),
            self._row("Probar el micrófono", "Habla y mira si te entiende.", mic_test),
            self._row("Palabra clave «Oye " + nyra_config.who(cfg) + "»",
                      "Te escucha siempre esperando su nombre. Usa más CPU.",
                      self._switch(lambda: voice["wake"], self._set("voice", "wake"))),
            self._row("Otra palabra clave", "Vacío = su nombre.",
                      self._entry(lambda: voice.get("wake_word", ""), self._set("voice", "wake_word"),
                                  nyra_config.who(cfg))),
            self._row("Micrófono", "Si no te oye, prueba a elegir aquí tu micrófono.",
                      self._combo(nyra_voice.list_mics(), lambda: voice.get("mic", ""),
                                self._set("voice", "mic"), 290)),
            self._row("Precisión al entenderte", "Los modelos grandes aciertan más pero tardan más.",
                      self._combo(STT_MODELS, lambda: voice["stt_model"], self._set("voice", "stt_model"))),
        )
        say_test = QPushButton("Probar")
        say_test.clicked.connect(lambda: self.app.speak(f"Hola, soy {nyra_config.who(self.cfg)}. Así sueno."))
        self.voice_combo = self._combo(nyra_voice.voice_choices(), lambda: voice["tts_voice"],
                                       self._set("voice", "tts_voice"))
        speak = self._card(
            self._row("Responder en voz alta", None, self._switch(lambda: voice["speak"], self._set("voice", "speak"))),
            self._row("Voz", "Se descarga sola la primera vez (60–110 MB).", self.voice_combo),
            self._row("Velocidad", None,
                      self._slider(0.6, 1.6, lambda: voice.get("tts_speed", 1.0), self._set("voice", "tts_speed"),
                                   scale=100)),
            self._row("Escuchar cómo suena", None, say_test),
        )
        return self._page(self._heading("Instalación"), parts, self._heading("Escucharte"), listen,
                          self._heading("Hablar"), speak)

    def _set_hotkey(self, value):
        self._set("hotkey")(value)
        self.hotkey_note.setText(getattr(self.app, "hotkey_error", "") or "")

    def _update_voice_status(self):
        if nyra_voice.installed():
            self.voice_status.setText("✓ Instalados.")
            self.install_btn.setText("Reinstalar")
        else:
            self.voice_status.setText("Sin instalar: sin esto no puede escucharte ni hablarte.")
            self.install_btn.setText("Instalar")

    def _install_voice(self):
        self.install_btn.setEnabled(False)
        self.voice_log.setVisible(True)
        self.voice_log.setText("Instalando… (puede tardar unos minutos)")
        nyra_voice.install_components(self._voice_line, self._voice_done, schedule=self.in_ui)

    def _voice_line(self, line):
        self.voice_log.setText(line)

    def _voice_done(self, ok, msg):
        self.install_btn.setEnabled(True)
        self.voice_log.setText(msg)
        self._update_voice_status()
        if ok:
            self.app.voice.stop()
            self.app.voice = nyra_voice.Voice(self.app.on_voice_event, schedule=self.app.in_ui)
            self.app.voice.start(self.cfg)

    def on_voice_event(self, ev):
        pass

    # ------------------------------------------------------------ Permisos
    def _page_permissions(self):
        perms, control = self.cfg["permissions"], self.cfg["control"]
        note = self._note(f"{nyra_config.who(self.cfg)} no puede ejecutar comandos ni tocar tus archivos: solo lo "
                          "que actives aquí. Cada permiso se puede apagar cuando quieras.")
        card = self._card(
            self._row("Abrir aplicaciones", "Solo apps que ya tienes instaladas («abre Spotify»).",
                      self._switch(lambda: perms["apps"], self._set("permissions", "apps"))),
            self._row("Abrir enlaces en el navegador", "Páginas web http y https.",
                      self._switch(lambda: perms["links"], self._set("permissions", "links"))),
            self._row("Controlar música y volumen", "Pausar, siguiente canción, subir o bajar volumen.",
                      self._switch(lambda: perms["media"], self._set("permissions", "media"))),
            self._row("Buscar en internet", "Para preguntas de actualidad.",
                      self._switch(lambda: perms["web"], self._set("permissions", "web"))),
        )
        self.level_note = self._note("")
        self.allowed_label = QLabel(objectName="mono", wordWrap=True)
        forget = QPushButton("Olvidar")
        forget.clicked.connect(self._forget_allowed)

        def set_level(value):
            control["level"] = value
            self._update_level_note()
            self.changed()
        full = self._card(
            self._row("Nivel de control", None, self._combo(LEVELS, lambda: control["level"], set_level, 330),
                      below=self.level_note),
            self._row("Pedir permiso para comandos",
                      "Con «Solo los peligrosos» lo demás se ejecuta directamente. «Nunca» no pregunta ni para borrar o apagar: úsalo solo si confías del todo.",
                      self._combo(nyra_config.ASK_LEVELS, lambda: control.get("ask", "dangerous"),
                                  self._set("control", "ask"), 330)),
            self._row("Programas que aprobaste con «Siempre»", None, forget, below=self.allowed_label),
        )
        self._update_level_note()
        return self._page(self._heading("Qué puede hacer en tu PC"), note, card,
                          self._heading("Control total del PC"), full)

    def _update_level_note(self):
        control, name = self.cfg["control"], nyra_config.who(self.cfg)
        if control["level"] == "full":
            self.level_note.setObjectName("bad")
            self.level_note.setText(
                f"⚠ Con control total, {name} puede ver tu pantalla (las capturas se envían a Claude), usar el "
                "ratón y el teclado en cualquier aplicación, y ejecutar comandos de PowerShell. En Windows solo "
                "hay un puntero: lo toma un instante para cada clic (verás su cursor) y te lo devuelve. Una orden "
                "mal entendida puede hacer cambios reales: deja «Solo los peligrosos» en el permiso para comandos y di «para» o "
                "pulsa Esc para detenerlo. No puede usar ventanas de administrador.")
        else:
            self.level_note.setObjectName("dim")
            self.level_note.setText(f"{name} solo abre apps, enlaces y controla la música. No ve tu pantalla "
                                    "ni ejecuta comandos.")
        self.level_note.style().unpolish(self.level_note)
        self.level_note.style().polish(self.level_note)
        allowed = control.get("always_allow") or []
        self.allowed_label.setText(", ".join(allowed) if allowed else "Ninguno.")

    def _forget_allowed(self):
        self.cfg["control"]["always_allow"] = []
        self._update_level_note()
        self.changed()

    # ------------------------------------------------------------ Amigos
    def _page_friends(self):
        f = self.cfg.setdefault("friends", dict(nyra_config.DEFAULTS["friends"]))
        intro = self._note(f"{nyra_config.who(self.cfg)} puede mandarse mensajes, bailes y saludos con los personajes "
                           "de tus amigos. Todo viaja cifrado de extremo a extremo (el servidor solo ve texto "
                           "ilegible) y un amigo NUNCA puede ejecutar nada en tu PC: solo mostrarte un mensaje o "
                           "hacer bailar a tu personaje.")
        self.group_entry = QLineEdit(f.get("group", ""))
        self.group_entry.setPlaceholderText("KSR-XXXX-XXXX-XXXX-XXXX-XXXX")
        self.group_entry.setStyleSheet("font-family: Consolas, monospace;")
        create = QPushButton("Crear grupo nuevo")
        create.clicked.connect(lambda: self.group_entry.setText(nyra_friends.new_group_code()))
        join = QPushButton("Unirme", objectName="accent")
        join.clicked.connect(self._join_group)
        copy = QPushButton("Copiar")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.group_entry.text().strip()))
        buttons = QWidget()
        bl = QHBoxLayout(buttons)
        bl.setContentsMargins(0, 0, 0, 0)
        for b in (create, join, copy):
            bl.addWidget(b)
        bl.addStretch(1)
        self.friends_status = self._note("")
        box = QWidget()
        vl = QVBoxLayout(box)
        vl.setContentsMargins(0, 0, 0, 0)
        for w in (self.group_entry, buttons, self.friends_status):
            vl.addWidget(w)
        group = self._card(
            self._row("Código del grupo", "Uno de vosotros pulsa «Crear grupo nuevo», le da a «Unirme» y pasa el "
                      "código a los demás (por WhatsApp, por ejemplo). Los demás lo pegan aquí y pulsan «Unirme». "
                      "Quien tenga el código está dentro: compártelo solo con tus amigos.", None, below=box),
            self._row("Conectado al grupo", None, self._switch(lambda: f.get("enabled"),
                                                               self._set("friends", "enabled"))),
        )
        self.friends_list = QLabel(objectName="mono", wordWrap=True)
        hello = QPushButton("Saludar al grupo")
        hello.clicked.connect(lambda: self.app.friends.send_emote("*", "wave"))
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
                                  "https://ntfy.sh", 240)),
        )
        how = self._note("Para usarlo, díselo a tu personaje: «dile a Juan que ya salgo», «manda un mensaje a todos: "
                         "hoy jugamos», «baila con Laura», «saluda a todos», «¿quién está conectado?», «lee mis "
                         "mensajes». También puede redactarlo él: «dile a Juan algo gracioso».")
        self._refresh_friends()
        return self._page(intro, self._heading("Grupo"), group, self._heading("Tus amigos"), who,
                          self._heading("Opciones"), options, how)

    def _join_group(self):
        code = nyra_friends.normalize_code(self.group_entry.text())
        if not code:
            self.friends_status.setText("Ese código no es válido. Debe parecerse a KSR-7Q2M-XK4P-9DWA-HT3N-…")
            return
        if not nyra_friends.available():
            self.friends_status.setText("Falta la librería de cifrado. Vuelve a ejecutar Instalar.bat.")
            return
        f = self.cfg["friends"]
        f["group"], f["enabled"] = code, True
        self.group_entry.setText(code)
        self.changed()
        QTimer.singleShot(2500, self._refresh_friends)

    def _refresh_friends(self):
        if not hasattr(self, "friends_list"):
            return
        fr = self.app.friends
        f = self.cfg.get("friends") or {}
        if not nyra_friends.available():
            status = "⚠ Falta la librería de cifrado (vuelve a ejecutar Instalar.bat)."
        elif not (f.get("enabled") and f.get("group")):
            status = "Sin grupo todavía."
        else:
            status = "Estado: " + fr.status
        self.friends_status.setText(status)
        online = {p["id"] for p in fr.online()}
        rows = [("● " if p["id"] in online else "○ ") + p["name"] + (f"  ({p['char']})" if p.get("char") else "")
                for p in fr.known()]
        self.friends_list.setText("\n".join(rows) if rows else "Aún no ha aparecido nadie.")

    # ------------------------------------------------------------ Workshop
    def _page_workshop(self):
        intro = self._note("Skins: otros aspectos y personalidades para tu personaje, en un archivo .zip. Un skin son "
                           "solo imágenes y texto (nunca programas), así que no puede tocar tu PC.")
        self.ws_installed = QWidget()
        QVBoxLayout(self.ws_installed).setContentsMargins(0, 0, 0, 0)
        from_file = QPushButton("Instalar desde un .zip…")
        from_file.clicked.connect(self._ws_pick_zip)
        self.ws_note = self._note("")
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(self.ws_note)
        bl.addWidget(self.ws_installed)
        installed = self._card(self._row("Instalados", "Kaesar y Nyra vienen de serie (en Personaje).", from_file,
                                         below=box))
        load = QPushButton("Ver catálogo", objectName="accent")
        load.clicked.connect(self._ws_load_catalog)
        self.ws_catalog_status = self._note("")
        self.ws_catalog = QWidget()
        QVBoxLayout(self.ws_catalog).setContentsMargins(0, 0, 0, 0)
        cbox = QWidget()
        cl = QVBoxLayout(cbox)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(self.ws_catalog_status)
        cl.addWidget(self.ws_catalog)
        repo = (self.cfg.get("updates") or {}).get("repo", "")
        catalog = self._card(self._row("Catálogo del workshop", f"Los skins publicados en github.com/{repo} "
                                       "(carpeta workshop).", load, below=cbox))
        self._ws_refresh_installed()
        return self._page(intro, self._heading("Tus skins"), installed, self._heading("Descargar"), catalog,
                          self._heading("Crea tu skin"), self._ws_creator())

    @staticmethod
    def _clear(widget):
        lay = widget.layout()
        while lay.count():
            w = lay.takeAt(0).widget()
            if w:
                w.deleteLater()

    def _ws_refresh_installed(self):
        self._clear(self.ws_installed)
        lay = self.ws_installed.layout()
        items = skins.installed()
        if not items:
            lay.addWidget(self._note("Aún no tienes skins."))
        current = self.cfg.get("avatar", "")
        for sk in items:
            in_use = current == "skin:" + sk["id"]
            use = QPushButton("En uso" if in_use else "Usar")
            use.setEnabled(not in_use)
            use.clicked.connect(lambda _c=False, i=sk["id"]: self._ws_use(i))
            delete = QPushButton("Borrar")
            delete.clicked.connect(lambda _c=False, i=sk["id"]: self._ws_remove(i))
            buttons = QWidget()
            hl = QHBoxLayout(buttons)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.addWidget(use)
            hl.addWidget(delete)
            sub = f"de {sk['author']} · v{sk['version']}" + (f" · {sk['description']}" if sk["description"] else "")
            if sk["character"]["personality"]:
                sub += "\nPersonalidad: " + sk["character"]["personality"][:180] + (
                    "…" if len(sk["character"]["personality"]) > 180 else "")
            lay.addWidget(self._row(sk["name"], sub, buttons))

    def _ws_use(self, skin_id):
        self._set_avatar("skin:" + skin_id)
        self._refresh_avatar_choices()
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
        self.ws_note.setText(f"✔ Instalado «{meta['name']}». Pulsa «Usar» para ponértelo.")

    def _ws_pick_zip(self):
        path, _f = QFileDialog.getOpenFileName(self, "Elige el skin (.zip)", skins.downloads_dir(), "Skins (*.zip)")
        if not path:
            return
        try:
            self._ws_installed_ok(skins.install_file(path))
        except (skins.SkinError, OSError) as e:
            self.ws_note.setText(f"⚠ No pude instalar ese skin: {e}")

    def _ws_load_catalog(self):
        self.ws_catalog_status.setText("Cargando el catálogo…")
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
                self.in_ui(self._ws_show_catalog, items, previews)
            except Exception as e:
                self.in_ui(self.ws_catalog_status.setText, f"No pude cargar el catálogo: {e}")
        threading.Thread(target=work, daemon=True).start()

    def _ws_show_catalog(self, items, previews):
        self._clear(self.ws_catalog)
        lay = self.ws_catalog.layout()
        self.ws_catalog_status.setText(f"{len(items)} skins en el catálogo." if items else
                                       "El catálogo está vacío por ahora.")
        have = {s["id"]: s["version"] for s in skins.installed()}
        for it in items:
            label = "Descargar" if it["id"] not in have else (
                "Actualizar" if it["version"] and it["version"] != have[it["id"]] else "Reinstalar")
            btn = QPushButton(label)
            btn.clicked.connect(lambda _c=False, item=it, b=btn: self._ws_download(item, b))
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            data = previews.get(it["id"])
            if data:
                pix = QPixmap()
                if pix.loadFromData(data):
                    pic = QLabel()
                    pic.setPixmap(pix.scaled(56, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                    hl.addWidget(pic)
            hl.addWidget(self._row(it["name"], f"de {it['author'] or 'anónimo'}" + (
                f" · v{it['version']}" if it["version"] else "") + (
                f"\n{it['description']}" if it["description"] else ""), btn), 1)
            lay.addWidget(row)

    def _ws_download(self, item, button):
        button.setEnabled(False)
        button.setText("Descargando…")

        def work():
            try:
                meta = skins.install_zip(skins.download(item["zip"]))
                self.in_ui(lambda: (self._ws_installed_ok(meta), button.setText("Instalado")))
            except Exception as e:
                msg = f"⚠ No pude instalar «{item['name']}»: {e}"
                self.in_ui(lambda: (button.setText("Reintentar"), button.setEnabled(True),
                                    self.ws_note.setText(msg)))
        threading.Thread(target=work, daemon=True).start()

    def _ws_creator(self):
        state = {"folder": "", "style": "dither", "male": True}
        name = QLineEdit()
        name.setPlaceholderText("Nombre del personaje")
        author = QLineEdit(self.cfg.get("user_name") or "")
        author.setPlaceholderText("Tu nombre")
        desc = QLineEdit()
        desc.setPlaceholderText("Una frase que lo describa")
        for w in (name, author, desc):
            w.setFixedWidth(280)
        persona = QPlainTextEdit()
        persona.setFixedHeight(70)
        style = self._combo([("Puntos (dibujos en gris, como Kaesar)", "dither"), ("Imagen a color, tal cual", "image")],
                            lambda: "dither", lambda v: state.__setitem__("style", v))
        male = QCheckBox()
        male.setChecked(True)
        male.toggled.connect(lambda v: state.__setitem__("male", bool(v)))
        folder_label = QLabel("Ninguna carpeta elegida.", objectName="mono", wordWrap=True)
        pick = QPushButton("Elegir carpeta")

        def choose():
            path = QFileDialog.getExistingDirectory(self, "Carpeta con las poses")
            if path:
                state["folder"] = path
                found = [p for p in skins.POSES if os.path.isfile(os.path.join(path, p + ".png"))]
                folder_label.setText(path + "\nPoses: " + (", ".join(found) or "ninguna (falta idle.png)"))
        pick.clicked.connect(choose)
        result = self._note("")
        export = QPushButton("Crear el .zip", objectName="accent")

        def do_export():
            import re
            import unicodedata
            title = name.text().strip()
            plain = "".join(c for c in unicodedata.normalize("NFKD", title.lower()) if not unicodedata.combining(c))
            meta = {"id": re.sub(r"[^a-z0-9]+", "-", plain)[:40].strip("-") or "mi-skin", "name": title,
                    "author": author.text().strip(), "version": "1.0", "description": desc.text().strip(),
                    "style": state["style"], "colors": dict(nyra_config.DEFAULT_STATUE_COLORS),
                    "character": {"male": state["male"], "personality": persona.toPlainText()}}
            if not state["folder"]:
                result.setText("Elige primero la carpeta con las poses.")
                return
            out = os.path.join(skins.downloads_dir(), f"skin-{meta['id']}.zip")
            try:
                skins.export(state["folder"], meta, out)
                result.setText(f"✔ Creado: {out}\nPruébalo con «Instalar desde un .zip…» y pásalo a tus amigos. "
                               "Para publicarlo en el workshop, súbelo a la carpeta workshop del repositorio.")
            except (skins.SkinError, OSError) as e:
                result.setText(f"⚠ {e}")
        export.clicked.connect(do_export)
        return self._card(
            self._row("Nombre", None, name),
            self._row("Autor", None, author),
            self._row("Descripción", None, desc),
            self._row("Personalidad", "Cómo es y cómo habla (máximo 1500 letras).", None, below=persona),
            self._row("Estilo de dibujo", "Las poses son PNG transparentes mirando a la derecha: idle.png "
                      "(obligatoria) y, si quieres, blink, happy, talk, wave, walk1, walk2, dance1, dance2.", style),
            self._row("Personaje masculino", "Elige la voz por defecto.", male),
            self._row("Carpeta con las poses", None, pick, below=folder_label),
            self._row(None, None, export, below=result),
        )

    # ------------------------------------------------------------ Sistema
    def _page_system(self):
        auto = QCheckBox()
        auto.setChecked(win_platform.autostart_enabled())

        def toggle(value):
            ok, msg = win_platform.set_autostart(bool(value))
            if not ok:
                QMessageBox.warning(self, "Inicio con Windows", msg)
        auto.toggled.connect(toggle)
        start = self._card(self._row("Abrir al iniciar Windows", "Crea un acceso directo en la carpeta Inicio.",
                                     auto))
        self.improve_text = QPlainTextEdit()
        self.improve_text.setPlaceholderText("Por ejemplo: que camine más despacio cuando suena música.")
        self.improve_text.setFixedHeight(60)
        go = QPushButton("Mejorar")
        go.clicked.connect(self._start_improvement)
        undo = QPushButton("Volver atrás")
        undo.setEnabled(improve.has_previous())
        undo.clicked.connect(self.app.undo_improvement)
        upgrades = self._card(
            self._row("Pídele una mejora", f"Describe el cambio. {nyra_config.who(self.cfg)} edita una copia de su "
                      "código con Claude Code, la prueba y te pregunta antes de aplicarla. Gasta de tu plan.",
                      go, below=self.improve_text),
            self._row("Volver a la versión anterior", "Deshace la última mejora aplicada.", undo),
        )
        folder = QPushButton("Abrir carpeta")
        folder.clicked.connect(lambda: win_platform.open_path(nyra_config.CONFIG_DIR))
        log = QPushButton("Ver registro")
        log.clicked.connect(lambda: win_platform.open_path(nyra_config.LOG_PATH)
                            if os.path.exists(nyra_config.LOG_PATH) else None)
        reset = QPushButton("Restablecer")
        reset.clicked.connect(self._reset)
        quit_btn = QPushButton("Cerrar")
        quit_btn.clicked.connect(self.app.quit_app)
        upd = self.cfg.setdefault("updates", dict(nyra_config.DEFAULTS["updates"]))
        check_now = QPushButton("Buscar ahora")
        check_now.clicked.connect(lambda: self.app.check_updates(manual=True))
        updates = self._card(
            self._row("Avisarme de las versiones nuevas", "Mira en silencio cada 6 horas si hay una versión "
                      "nueva en GitHub y te pregunta antes de instalarla.",
                      self._switch(lambda: upd.get("auto", True), self._set("updates", "auto"))),
            self._row(f"Versión instalada: {nyra_config.VERSION}", "Repositorio: " + upd.get("repo", ""), check_now),
        )
        files = self._card(
            self._row("Carpeta de configuración", nyra_config.CONFIG_DIR, folder),
            self._row("Registro de errores", "Útil si algo falla y quieres pedir ayuda.", log),
            self._row("Volver a los ajustes de fábrica", None, reset),
            self._row("Cerrar " + nyra_config.who(self.cfg), "Puedes abrirlo otra vez desde el menú Inicio.",
                      quit_btn),
        )
        return self._page(self._heading("Inicio"), start, self._heading("Actualizaciones"), updates,
                          self._heading("Mejoras"), upgrades, self._heading("Mantenimiento"), files)

    def _start_improvement(self):
        text = self.improve_text.toPlainText().strip()
        if text:
            self.app.start_improvement(text)
            self.improve_text.clear()

    def _reset(self):
        answer = QMessageBox.question(self, "Restablecer", "¿Volver a los ajustes de fábrica? "
                                      "Se pierden nombre, colores, permisos y voz elegida.")
        if answer != QMessageBox.Yes:
            return
        fresh = nyra_config.reset()
        self.cfg.clear()
        self.cfg.update(fresh)
        nyra_config.save(self.cfg)
        self.app.apply_config()
        self.close()
        self.app.open_settings()

