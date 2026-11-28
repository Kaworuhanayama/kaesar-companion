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
        if hasattr(self, "cr_timer"):
            self.cr_timer.stop()
            self._cr_preview.close()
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
        installed = self._card(self._row("Instalados", "Kaesar y Nyra vienen de serie (en Personaje). «Enviar» se lo "
                                         "ofrece a tu grupo de Amigos.", from_file,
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
            edit = QPushButton("Editar")
            edit.setToolTip("Abrirlo en «Crea tu skin» para cambiarlo")
            edit.clicked.connect(lambda _c=False, i=sk["id"]: self._cr_load(i))
            send = QPushButton("Enviar")
            send.setToolTip("Ofrecérselo a tu grupo de Amigos")
            send.setEnabled(self.app.friends.ready())
            send.clicked.connect(lambda _c=False, i=sk["id"], b=send: self._ws_send(i, b))
            delete = QPushButton("Borrar")
            delete.clicked.connect(lambda _c=False, i=sk["id"]: self._ws_remove(i))
            buttons = QWidget()
            hl = QHBoxLayout(buttons)
            hl.setContentsMargins(0, 0, 0, 0)
            for b in (use, edit, send, delete):
                hl.addWidget(b)
            sub = f"de {sk['author']} · v{sk['version']}" + (f" · {sk['description']}" if sk["description"] else "")
            if sk["character"]["personality"]:
                sub += "\nPersonalidad: " + sk["character"]["personality"][:180] + (
                    "…" if len(sk["character"]["personality"]) > 180 else "")
            lay.addWidget(self._row(sk["name"], sub, buttons))

    def _ws_send(self, skin_id, button):
        button.setEnabled(False)
        self.ws_note.setText("Enviando a tu grupo…")
        self.app.share_skin(skin_id, "*", done=lambda ok, text: (
            self.ws_note.setText(("✔ " if ok else "⚠ ") + text), button.setEnabled(True)))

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

    # ------------------------------------------------------------ creador de skins
    def _ws_creator(self):
        """Crea tu skin: parte de un busto, de Nyra o de tus dibujos; elige colores, personalidad y voz."""
        import skin_maker
        self._sm = skin_maker
        self._cr = {"base": "kaesar", "folder": "", "colors": skin_maker.default_colors("kaesar"),
                    "id": "", "version": "", "frame": 0}
        self._cr_preview = skin_maker.Preview()
        self.cr_view = QLabel(alignment=Qt.AlignCenter)
        self.cr_view.setFixedSize(168, 224)
        self.cr_view.setStyleSheet("background-color: #17141b; border: 1px solid #2a2436; border-radius: 10px;")
        self.cr_base = QComboBox()
        self.cr_base.setFixedWidth(300)
        self.cr_base.currentIndexChanged.connect(self._cr_base_changed)
        self.cr_colors = QWidget()
        QHBoxLayout(self.cr_colors).setContentsMargins(0, 0, 0, 0)
        self.cr_folder_label = self._note("Ninguna carpeta elegida.")
        pick = QPushButton("Elegir carpeta…")
        pick.clicked.connect(self._cr_choose_folder)
        self.cr_folder_row = QWidget()
        fl = QVBoxLayout(self.cr_folder_row)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.addWidget(pick, 0, Qt.AlignLeft)
        fl.addWidget(self.cr_folder_label)
        self.cr_status = self._note("")
        side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        for title, widget in (("Partir de", self.cr_base), ("Colores", self.cr_colors), (None, self.cr_folder_row),
                              (None, self.cr_status)):
            if title:
                sl.addWidget(QLabel(title, objectName="title"))
            if widget is self.cr_status:
                sl.addWidget(widget)
            else:
                sl.addWidget(widget, 0, Qt.AlignLeft)
        sl.addStretch(1)
        top = QWidget()
        tl = QHBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(16)
        tl.addWidget(self.cr_view, 0, Qt.AlignTop)
        tl.addWidget(side, 1)

        self.cr_name = QLineEdit()
        self.cr_name.setPlaceholderText("Nombre del personaje")
        self.cr_author = QLineEdit(self.cfg.get("user_name") or "")
        self.cr_author.setPlaceholderText("Tu nombre")
        self.cr_desc = QLineEdit()
        self.cr_desc.setPlaceholderText("Una frase que lo describa")
        for w in (self.cr_name, self.cr_author, self.cr_desc):
            w.setFixedWidth(280)
        self.cr_voices = nyra_voice.voice_choices()
        self.cr_voice = QComboBox()
        self.cr_voice.setFixedWidth(280)
        for label, _v in self.cr_voices:
            self.cr_voice.addItem(label)
        self.cr_male = QCheckBox()
        self.cr_male.setChecked(True)
        self.cr_persona = QPlainTextEdit()
        self.cr_persona.setFixedHeight(96)
        count = QLabel(f"0 / {skins.MAX_PERSONALITY}", objectName="dim")

        def counted():
            n = len(self.cr_persona.toPlainText())
            count.setText(f"{n} / {skins.MAX_PERSONALITY}" + ("  (se recortará)" if n > skins.MAX_PERSONALITY else ""))
        self.cr_persona.textChanged.connect(counted)

        save = QPushButton("Guardar y usar", objectName="accent")
        save.clicked.connect(lambda: self._cr_save(use=True))
        send = QPushButton("Enviar a mis amigos")
        send.clicked.connect(self._cr_send)
        publish = QPushButton("Publicar en el Workshop")
        publish.clicked.connect(self._cr_publish)
        new = QPushButton("Empezar de cero")
        new.clicked.connect(lambda: self._cr_load(None))
        actions = QWidget()
        al = QHBoxLayout(actions)
        al.setContentsMargins(0, 0, 0, 0)
        for b in (save, send, publish, new):
            al.addWidget(b)
        al.addStretch(1)
        self.cr_result = self._note("")
        repo = (self.cfg.get("updates") or {}).get("repo", "")
        guide = QLabel(f'¿Vas a dibujar tus propias poses? Lee el <a style="color:#ff6fb1" href="https://github.com/'
                       f'{repo}/blob/main/workshop/MANUAL-SKINS.md">manual para crear skins</a>: tamaños, nombres de '
                       'las poses y cómo publicarlo.', objectName="dim", wordWrap=True)
        guide.setOpenExternalLinks(True)
        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        for w in (actions, self.cr_result, guide):
            bl.addWidget(w)

        self._cr_refresh_bases()
        self._cr_rebuild_colors()
        self._cr_refresh()
        self.cr_timer = QTimer(self, interval=850)
        self.cr_timer.timeout.connect(self._cr_tick)
        self.cr_timer.start()
        return self._card(
            self._row(None, None, None, below=top),
            self._row("Nombre", None, self.cr_name),
            self._row("Autor", "Sale en el Workshop junto al skin.", self.cr_author),
            self._row("Descripción", None, self.cr_desc),
            self._row("Voz", None, self.cr_voice),
            self._row("Personaje masculino", "Para hablar de él o de ella como toca.", self.cr_male),
            self._row("Personalidad", "Quién es, cómo habla, qué le gusta. Es su forma de ser, no órdenes: nunca "
                      "le da permisos.", count, below=self.cr_persona),
            self._row(None, None, None, below=bottom),
        )

    def _cr_tick(self):
        if not self.cr_view.isVisible():
            return
        self._cr["frame"] += 1
        self._cr_paint()

    def _cr_paint(self):
        from win_main import render_qimage
        pose = self._sm.ANIMATION[self._cr["frame"] % len(self._sm.ANIMATION)]
        img = render_qimage(lambda ctx: self._cr_preview.draw(ctx, 166, 222, pose, background="#17141b"),
                            166, 222, self.devicePixelRatioF())
        self.cr_view.setPixmap(QPixmap.fromImage(img))

    def _cr_refresh(self):
        self._cr_preview.update(self._cr["base"], self._cr["folder"], self._cr["colors"],
                                restore=self.cfg.get("colors"))
        self.cr_status.setText(("⚠ " + self._cr_preview.error) if self._cr_preview.error else "")
        self.cr_folder_row.setVisible(self._sm.needs_folder(self._cr["base"]))
        self._cr_paint()

    def _cr_refresh_bases(self):
        self._cr_bases = self._sm.bases()
        values = [v for _l, v in self._cr_bases]
        if self._cr["base"] not in values:
            self._cr["base"] = values[0]
        self._loading = True
        self.cr_base.clear()
        for label, _v in self._cr_bases:
            self.cr_base.addItem(label)
        self.cr_base.setCurrentIndex(values.index(self._cr["base"]))
        self._loading = False

    def _cr_base_changed(self, index):
        if self._loading or not (0 <= index < len(self._cr_bases)):
            return
        self._cr["base"] = self._cr_bases[index][1]
        self._cr["colors"] = self._sm.default_colors(self._cr["base"])
        self._cr_rebuild_colors()
        self._cr_refresh()

    def _cr_rebuild_colors(self):
        self._clear(self.cr_colors)
        lay = self.cr_colors.layout()
        keys = self._sm.color_keys(self._cr["base"])
        if not keys:
            lay.addWidget(self._note("Este dibujo ya trae sus colores."))
            return
        for key, tip in keys:
            box = QWidget()
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.setSpacing(2)
            btn = QPushButton()
            btn.setFixedSize(44, 30)
            btn.setToolTip(tip)
            btn.setStyleSheet(f"background-color: {self._cr['colors'].get(key) or '#ffffff'}; "
                              "border: 2px solid #3a3349; border-radius: 6px;")
            btn.clicked.connect(lambda _c=False, k=key, t=tip: self._cr_pick_color(k, t))
            bl.addWidget(btn)
            bl.addWidget(QLabel(tip, objectName="dim", alignment=Qt.AlignCenter))
            lay.addWidget(box)
        reset = QPushButton("↺")
        reset.setToolTip("Colores originales")
        reset.clicked.connect(lambda: (self._cr.__setitem__("colors", self._sm.default_colors(self._cr["base"])),
                                       self._cr_rebuild_colors(), self._cr_refresh()))
        lay.addWidget(reset, 0, Qt.AlignTop)

    def _cr_pick_color(self, key, title):
        color = QColorDialog.getColor(QColor(self._cr["colors"].get(key) or "#ffffff"), self, title)
        if color.isValid():
            self._cr["colors"][key] = color.name()
            self._cr_rebuild_colors()
            self._cr_refresh()

    def _cr_choose_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Carpeta con tus poses (idle.png, talk.png…)")
        if path:
            self._cr["folder"] = path
            found = [p for p in skins.POSES if os.path.isfile(os.path.join(path, p + ".png"))]
            self.cr_folder_label.setText(path + "\nPoses: " + (", ".join(found) or "ninguna (falta idle.png)"))
            self._cr_refresh()

    def _cr_fields(self):
        i = self.cr_voice.currentIndex()
        return {"id": self._cr["id"], "version": self._cr["version"], "name": self.cr_name.text().strip(),
                "author": self.cr_author.text().strip(), "description": self.cr_desc.text().strip(),
                "personality": self.cr_persona.toPlainText().strip(),
                "voice": self.cr_voices[i][1] if 0 <= i < len(self.cr_voices) else "",
                "male": self.cr_male.isChecked()}

    def _cr_make(self):
        """Crea e instala el skin. Devuelve su meta, o None (y explica el problema)."""
        try:
            meta, blob = self._sm.make(self._cr_fields(), self._cr["base"], self._cr["folder"], self._cr["colors"],
                                       restore=self.cfg.get("colors"))
            skins.install_zip(blob)
            path = self._sm.save_zip(meta, blob)
        except (skins.SkinError, OSError) as e:
            self.cr_result.setText(f"⚠ {e}")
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
        self.cr_result.setText(f"✔ «{meta['name']}» v{meta['version']} guardado" + (" y puesto" if use else "") +
                               f". Copia del .zip: {meta['path']}")

    def _cr_send(self):
        if not self.app.friends.ready():
            self.cr_result.setText("⚠ Para enviarlo, primero únete a un grupo en Ajustes → Amigos.")
            return
        meta = self._cr_make()
        if meta:
            self.cr_result.setText(f"Enviando «{meta['name']}» a tu grupo…")
            self.app.share_skin(meta["id"], "*", done=lambda ok, text: self.cr_result.setText(
                ("✔ " if ok else "⚠ ") + text))

    def _cr_publish(self):
        meta = self._cr_make()
        if not meta:
            return
        import apps
        repo = (self.cfg.get("updates") or {}).get("repo", "")
        apps.open_link(self._sm.publish_url(repo, meta))
        self.app.open_path(os.path.dirname(meta["path"]))
        self.cr_result.setText(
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
        self.cr_name.setText(f["name"])
        self.cr_author.setText(f["author"])
        self.cr_desc.setText(f["description"])
        self.cr_persona.setPlainText(f["personality"])
        self.cr_male.setChecked(f["male"])
        voices = [v for _l, v in self.cr_voices]
        self.cr_voice.setCurrentIndex(voices.index(f["voice"]) if f["voice"] in voices else 0)
        self._cr_refresh_bases()
        self._cr_rebuild_colors()
        self._cr_refresh()
        self.cr_result.setText(f"Editando «{f['name']}». Cambia lo que quieras y pulsa «Guardar y usar»."
                               if skin_id else "")
        self.cr_name.setFocus()

    def skins_changed(self):
        """Lo llama el personaje cuando instala un skin que te ha mandado un amigo."""
        self._refresh_avatar_choices()
        self._ws_refresh_installed()
        if hasattr(self, "cr_base"):
            self._cr_refresh_bases()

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

