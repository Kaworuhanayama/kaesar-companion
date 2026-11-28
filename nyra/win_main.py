#!/usr/bin/env python3
"""Kaesar para Windows (Qt): el personaje vive encima de la barra de tareas.

Mismo comportamiento que en Linux (core.Companion); aqui solo esta lo visible:
ventanas transparentes siempre encima para el personaje, su burbuja, el cuadro
de chat y su cursor propio, mas un icono en la bandeja del sistema.

Uso:  win_main.py              lo abre (si ya esta abierto, muestra Ajustes)
      win_main.py --listen     empieza (o termina) de escucharte por voz
      win_main.py --settings   abre Ajustes
      win_main.py --quit       lo cierra
      win_main.py --smoke      arranque de prueba de unos segundos (lo usa la auto-mejora)
"""

import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SMOKE = "--smoke" in sys.argv

import config as nyra_config  # noqa: E402

if nyra_config.IS_WINDOWS:
    # Asi Windows no lo agrupa con otros programas de Python en la barra de tareas.
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Kaesar.Companion")
    except Exception:
        pass

import cairo  # noqa: E402
from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal  # noqa: E402
from PySide6.QtGui import QAction, QCursor, QFont, QGuiApplication, QIcon, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu,  # noqa: E402
                               QPushButton, QScrollArea, QSizePolicy, QSystemTrayIcon, QVBoxLayout, QWidget)

import core  # noqa: E402
import improve  # noqa: E402
import ipc  # noqa: E402
import sprite  # noqa: E402
import voice as nyra_voice  # noqa: E402
import win_platform  # noqa: E402

RIG_W = 340          # ancho del bloque burbuja + personaje + cuadro de texto
TICK_MS = 40
CURSOR_SIZE = 30
HEADROOM = 3         # unidades libres sobre la cabeza
ENTRY_H = 44
BUBBLE_W = RIG_W - 12


def render_qimage(draw, w, h, dpr=1.0):
    """Dibuja con cairo (draw(ctx)) en una QImage transparente de w x h (pixeles logicos)."""
    pw, ph = max(1, int(math.ceil(w * dpr))), max(1, int(math.ceil(h * dpr)))
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, pw, ph)
    ctx = cairo.Context(surf)
    if dpr != 1.0:
        ctx.scale(dpr, dpr)
    draw(ctx)
    surf.flush()
    img = QImage(bytes(surf.get_data()), pw, ph, surf.get_stride(), QImage.Format_ARGB32_Premultiplied).copy()
    img.setDevicePixelRatio(dpr)
    return img


class Overlay(QWidget):
    """Ventana sin marco, transparente y siempre encima, que no aparece en la barra de tareas."""

    def __init__(self, focusable=False, click_through=False):
        flags = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.NoDropShadowWindowHint
        if not focusable:
            flags |= Qt.WindowDoesNotAcceptFocus
        if click_through:
            flags |= Qt.WindowTransparentForInput
        super().__init__(None, flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating, not focusable)
        self.setWindowTitle("Kaesar")


class CharacterView(Overlay):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setMouseTracking(True)
        self.press = None

    def paintEvent(self, _ev):
        if self.app.hidden:
            return
        dpr = self.devicePixelRatioF()
        img = render_qimage(lambda ctx: self.app.paint(ctx, HEADROOM), self.width(), self.height(), dpr)
        p = QPainter(self)
        p.drawImage(0, 0, img)
        p.end()

    def enterEvent(self, _ev):
        self.app.hovered = True

    def leaveEvent(self, _ev):
        self.app.hovered = False
        self.app.next_decision = max(self.app.next_decision, time.time() + 2)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.RightButton:
            self.app.popup_menu()
            return
        if ev.button() == Qt.LeftButton:
            self.press = (ev.globalPosition().x(), ev.globalPosition().y(), self.app.x, self.app.y)
            self.app.drag_ok, self.app.drag_moved = True, False

    def mouseMoveEvent(self, ev):
        a = self.app
        if self.press and a.drag_ok:
            off_x = ev.globalPosition().x() - self.press[0]
            off_y = ev.globalPosition().y() - self.press[1]
            if abs(off_x) > 6 or abs(off_y) > 6:
                a.drag_moved = True
            if a.drag_moved:
                a.state = core.IDLE
                a.x = self.press[2] + off_x
                a.y = self.press[3] - off_y            # en pantalla, hacia abajo es positivo
                a.apply_position()
        elif a.state == core.IDLE:
            a.facing = 1 if ev.position().x() > self.width() / 2 else -1

    def mouseReleaseEvent(self, ev):
        if ev.button() != Qt.LeftButton or not self.press:
            return
        a = self.app
        self.press = None
        a.drag_ok = False
        if a.drag_moved:
            a.next_decision = time.time() + 8
            a.drag_moved = False
        else:
            a.click()


class Bubble(Overlay):
    """Burbuja: un solo texto que se reemplaza, una linea de estado y, si hace falta, botones de permiso."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.frame = QFrame(objectName="bubble")
        outer.addWidget(self.frame)
        lay = QVBoxLayout(self.frame)
        lay.setContentsMargins(11, 8, 11, 9)
        lay.setSpacing(4)
        self.who = QLabel(objectName="who")
        self.text = QLabel(objectName="text", wordWrap=True)
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.text.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.text)
        self.scroll.setMaximumHeight(170)
        self.status = QLabel(objectName="status")
        self.status.setVisible(False)
        self.detail = QLabel(objectName="detail", wordWrap=True)
        self.detail.setVisible(False)
        self.buttons = QWidget()
        self.button_row = QHBoxLayout(self.buttons)
        self.button_row.setContentsMargins(0, 2, 0, 0)
        self.button_row.addStretch(1)
        self.buttons.setVisible(False)
        for w in (self.who, self.scroll, self.status, self.detail, self.buttons):
            w.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            lay.addWidget(w)
        self.setFixedWidth(BUBBLE_W)

    def refit(self):
        """Ajusta el alto al texto (hasta 170 px de texto, despues con barra de desplazamiento)."""
        self.text.setFixedWidth(BUBBLE_W - 30)
        text_h = self.text.heightForWidth(BUBBLE_W - 30)
        self.scroll.setFixedHeight(max(18, min(170, text_h + 2)))
        self.frame.layout().activate()
        self.setFixedHeight(self.frame.sizeHint().height())
        self.app.layout_windows()


class ChatBar(Overlay):
    def __init__(self, app):
        super().__init__(focusable=True)
        self.app = app
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 4, 6, 6)
        row.setSpacing(5)
        self.mic = QPushButton("🎤", objectName="mic", toolTip="Hablarle por voz")
        self.mic.setFixedSize(38, 34)
        self.mic.setFocusPolicy(Qt.NoFocus)
        self.mic.clicked.connect(app.listen_toggle)
        self.entry = QLineEdit(objectName="entry")
        self.entry.setMinimumHeight(34)
        self.entry.returnPressed.connect(self._send)
        row.addWidget(self.mic)
        row.addWidget(self.entry, 1)
        self.setFixedSize(RIG_W, ENTRY_H)

    def _send(self):
        text = self.entry.text()
        self.entry.clear()
        self.app.handle_entry(text)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:
            a = self.app
            if a.busy or a.speaking or a.listening or a.improving:
                a.cancel()
            else:
                a.close_chat()
            return
        super().keyPressEvent(ev)


class CursorView(Overlay):
    """El cursor propio del personaje (no intercepta clics)."""

    def __init__(self, app):
        super().__init__(click_through=True)
        self.app = app
        self.pressed = False
        self.setFixedSize(CURSOR_SIZE, CURSOR_SIZE)

    def paintEvent(self, _ev):
        if self.app.hidden:
            return
        img = render_qimage(lambda ctx: sprite.draw_cursor(ctx, CURSOR_SIZE - 4, self.pressed),
                            CURSOR_SIZE, CURSOR_SIZE, self.devicePixelRatioF())
        p = QPainter(self)
        p.drawImage(0, 0, img)
        p.end()


class _Bridge(QObject):
    """Lleva llamadas de otros hilos al hilo de la interfaz."""
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda fn: fn(), Qt.QueuedConnection)


class KaesarApp(core.Companion):
    """La interfaz de Windows. El comportamiento esta en core.Companion."""

    def __init__(self, qapp):
        self.qapp = qapp
        self.init_state(smoke=SMOKE)
        self.cfg["brain"] = "claude"                 # en Windows el cerebro es solo Claude
        if self.cfg.get("fun_facts_brain") != "claude":
            self.cfg["fun_facts_brain"] = "claude"
        self.bridge = _Bridge()
        self.timers = {}
        self.timer_seq = 0
        self.voice = nyra_voice.Voice(self.on_voice_event, schedule=self.in_ui)
        self.ipc_server = None
        self.exit_code = 0
        self.prev_foreground = None
        self.cursor_pos = None
        self.cursor_anim = None
        self.cursor_hide_timer = 0
        self._was_visible = (False, False, False)
        self.fullscreen_hidden = False
        self.hotkey = win_platform.GlobalHotkey(lambda: self.in_ui(self.listen_toggle))
        self.hotkey_error = ""

        self.char = CharacterView(self)
        self.bubble = Bubble(self)
        self.chat = ChatBar(self)
        self.cursor = CursorView(self)
        self._build_menu()
        self._build_tray()
        self.apply_config(first=True)

    # ------------------------------------------------------------ arranque
    def start(self):
        screen = self.screen()
        avail = screen.availableGeometry()
        self.x = self.target_x = max(0.0, (avail.width() - RIG_W) * 0.8)
        self.placed = True
        self.layout_windows()
        self.char.show()
        self.tick_timer = QTimer()
        self.tick_timer.timeout.connect(self.on_tick)
        self.tick_timer.start(TICK_MS)
        self.slow_timer = QTimer()
        self.slow_timer.timeout.connect(self.on_slow_tick)
        self.slow_timer.start(1000)

        if self.smoke:
            self.say("Arranque de prueba.", 2)
            self.dance(1)
            QTimer.singleShot(2600, self.quit_app)
            return
        try:
            self.ipc_server = ipc.Server(self.on_ipc, self.in_ui)
            self.ipc_server.start()
        except OSError as e:
            print(f"[kaesar] No pude abrir el canal interno: {e}", flush=True)
        if self.cfg["voice"].get("listen") or self.cfg["voice"].get("speak"):
            self.voice.start(self.cfg)
        self.say(self.greeting(), 8)
        self.wave_until = time.time() + 2.5
        QTimer.singleShot(25000, improve.mark_healthy)
        QTimer.singleShot(1500, self.prewarm)
        QTimer.singleShot(2500, self.apply_social)
        self.schedule_update_checks()
        if not self.cfg.get("setup_done"):
            QTimer.singleShot(400, self.open_settings)

    def shutdown(self):
        if not self.smoke:
            self.stop_social()
        self.hotkey.stop()
        self.voice.stop()
        for b in self.brains.values():
            b.shutdown()
        if self.ipc_server:
            self.ipc_server.close()
        if hasattr(self, "tray"):
            self.tray.hide()

    def screen(self):
        center = QPoint(int(self.char.x() + self.char.width() / 2), int(self.char.y() + self.char.height() / 2))
        return QGuiApplication.screenAt(center) if self.char.isVisible() and QGuiApplication.screenAt(center) \
            else QGuiApplication.primaryScreen()

    # ------------------------------------------------------------ menu y bandeja
    def _build_menu(self):
        self.menu = QMenu()
        self.menu.setObjectName("menu")

        def item(label, fn):
            act = QAction(label, self.menu)
            act.triggered.connect(fn)
            self.menu.addAction(act)
            return act
        item("Escribirle", self.open_chat)
        item("Hablarle por voz", self.listen_toggle)
        self.stop_act = item("Detener", self.cancel)
        item("Bailar", self.dance)
        item("Dato curioso", lambda: self.fun_fact(manual=True))
        item("Nueva conversación", self.reset_chat)
        self.menu.addSeparator()
        item("Ajustes…", self.open_settings)
        item("Salir", self.quit_app)

    def _build_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = QIcon(os.path.join(HERE, "assets", "kaesar.png"))
        self.tray = QSystemTrayIcon(icon)
        self.tray.setToolTip("Kaesar")
        tray_menu = QMenu()
        for label, fn in (("Mostrar / esconder", self.toggle_visible), ("Hablarle por voz", self.listen_toggle),
                          ("Ajustes…", self.open_settings), ("Salir", self.quit_app)):
            act = QAction(label, tray_menu)
            act.triggered.connect(fn)
            tray_menu.addAction(act)
        self.tray.setContextMenu(tray_menu)
        self.tray.activated.connect(lambda reason: self.open_chat()
                                    if reason == QSystemTrayIcon.Trigger else None)
        self.tray_menu = tray_menu
        self.tray.show()

    def toggle_visible(self):
        visible = not self.char.isVisible()
        self.char.setVisible(visible)
        if not visible:
            self.bubble.hide()
            self.chat.hide()

    def set_brain(self, name):
        if name != "claude":
            self.say("En Windows uso solo Claude.", 4)
            return
        super().set_brain(name)

    def popup_menu(self):
        self.stop_act.setVisible(self.busy or self.speaking or self.improving or self.listening)
        self.menu.popup(QCursor.pos())

    def menu_visible(self):
        return self.menu.isVisible()

    # ------------------------------------------------------------ ajustes
    def apply_config(self, first=False):
        """Aplica la configuracion actual en caliente (la llama la ventana de Ajustes)."""
        cfg = self.cfg
        if not first and self._social_key is not None:
            self.apply_social()
        self.apply_avatar()
        self.char.setFixedSize(sprite.W * self.scale, (sprite.H + HEADROOM) * self.scale)
        name = nyra_config.who(cfg)
        self.bubble.who.setText(name.upper())
        self.chat.entry.setPlaceholderText(f"Escríbele a {name}…  (Esc cierra)")
        if hasattr(self, "tray"):
            self.tray.setToolTip(name)
        self._apply_style()
        wanted = cfg.get("hotkey", "") if not self.smoke else ""
        if wanted != getattr(self, "_hotkey_now", None):          # solo si cambio
            self._hotkey_now = wanted
            self.hotkey_error = "" if self.hotkey.set(wanted) else (
                self.hotkey.error or "No pude registrar el atajo de teclado.")
        self.app_names = None
        if not first and not self.smoke:
            if cfg["voice"].get("listen") or cfg["voice"].get("speak"):
                self.voice.configure(cfg)
            elif self.voice.running():
                self.voice.send("config", **nyra_voice.voice_settings(cfg))
        self.layout_windows()
        self.char.update()

    def _apply_style(self):
        t = core.theme_colors(self.cfg) or core.theme_colors({})
        bg = "rgba(%d, %d, %d, %.2f)" % t["bg"]
        style = f"""
        QFrame#bubble {{ background-color: {bg}; border: 2px solid {t['frame']}; border-radius: 10px; }}
        QLabel#who {{ color: {t['accent']}; font-weight: bold; font-family: Consolas, monospace; font-size: 9pt; }}
        QLabel#text {{ color: #eef2ff; font-size: 10.5pt; background: transparent; }}
        QLabel#status {{ color: {t['frame']}; font-family: Consolas, monospace; font-size: 8.5pt; }}
        QLabel#detail {{ color: #ffe9a8; font-family: Consolas, monospace; font-size: 9pt;
                         background-color: rgba(255, 255, 255, 0.06); border-radius: 6px; padding: 5px 7px; }}
        QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}
        QPushButton {{ padding: 3px 10px; border-radius: 6px; background: #3a3542; color: #eef2ff; border: none; }}
        QPushButton[role="yes"] {{ background: {t['frame']}; color: {t['ink']}; font-weight: bold; }}
        QPushButton[role="no"] {{ background: #3a2233; color: #ffd5e4; }}
        QPushButton:disabled {{ color: #8a8592; }}
        QLineEdit#entry {{ background-color: {bg}; color: #eef2ff; border: 2px solid {t['accent']};
                           border-radius: 10px; padding: 3px 8px; font-size: 10.5pt;
                           selection-background-color: {t['accent']}; }}
        QPushButton#mic {{ background: {bg}; border: 2px solid {t['frame']}; border-radius: 10px; font-size: 12pt; }}
        QPushButton#mic[on="true"] {{ background: {t['accent']}; border-color: {t['accent']}; }}
        """
        for w in (self.bubble, self.chat):
            w.setStyleSheet(style)
        menu_style = f"""
        QMenu {{ background-color: #12101c; color: #eef2ff; border: 1px solid {t['frame']}; border-radius: 8px;
                 padding: 5px; }}
        QMenu::item {{ padding: 5px 18px; border-radius: 5px; }}
        QMenu::item:selected {{ background-color: #2a2540; }}
        QMenu::separator {{ height: 1px; background: #2a2540; margin: 4px 8px; }}
        """
        self.menu.setStyleSheet(menu_style)
        if hasattr(self, "tray_menu"):
            self.tray_menu.setStyleSheet(menu_style)

    def open_settings(self, page=None):
        import win_settings
        if self.settings_win is None:
            self.settings_win = win_settings.SettingsWindow(self)
        if page:
            self.settings_win.show_page(page)
        self.settings_win.show()
        self.settings_win.raise_()
        self.settings_win.activateWindow()

    def settings_closed(self):
        self.settings_win = None
        if not self.cfg.get("setup_done"):
            self.cfg["setup_done"] = True
            nyra_config.save(self.cfg)

    # ------------------------------------------------------------ posicion
    def max_x(self):
        return max(0, self.screen().availableGeometry().width() - RIG_W)

    def max_y(self):
        """Lo mas alto que puede levitar (el chat tiene que caber debajo)."""
        avail = self.screen().availableGeometry()
        return max(0, avail.height() - int(self.cfg.get("floor_offset", 0)) - self.char.height() - ENTRY_H)

    def apply_position(self):
        self.x = max(0.0, min(float(self.max_x()), self.x))
        self.y = max(0.0, min(float(self.max_y()), self.y))
        self.layout_windows()

    def layout_windows(self):
        """Coloca personaje, cuadro de chat y burbuja. La burbuja va encima si cabe; si no, debajo."""
        if not hasattr(self, "chat"):
            return
        avail = self.screen().availableGeometry()
        floor = avail.bottom() + 1 - int(self.cfg.get("floor_offset", 0)) - int(self.y)
        left = avail.left() + int(self.x)
        chat_h = ENTRY_H if self.chat.isVisible() else 0
        cw, ch = self.char.width(), self.char.height()
        char_pos = QPoint(left + (RIG_W - cw) // 2, floor - chat_h - ch)
        if self.char.pos() != char_pos:
            self.char.move(char_pos)
        if self.chat.isVisible():
            self.chat.move(left, floor - ENTRY_H)
        if self.bubble.isVisible():
            bh = self.bubble.height()
            by = char_pos.y() + int(HEADROOM * self.scale * 0.5) - bh
            if by < avail.top():                      # no cabe encima: debajo del personaje
                by = floor + 2
                if by + bh > avail.bottom():
                    by = max(avail.top(), avail.bottom() - bh)
            bx = min(max(avail.left(), left + 6), avail.right() - BUBBLE_W)
            self.bubble.move(bx, by)

    # ------------------------------------------------------------ bucle
    def on_tick(self):
        self.behave()
        self.char.update()

    def on_slow_tick(self):
        """Cada segundo: se esconde si hay un juego o video a pantalla completa (salvo que lo permitas)."""
        if self.cfg.get("over_fullscreen") or self.hidden:
            fs = False
        else:
            fs = win_platform.foreground_is_fullscreen()
        if fs != self.fullscreen_hidden:
            self.fullscreen_hidden = fs
            if fs:
                self._fs_visible = (self.char.isVisible(), self.bubble.isVisible())
                self.char.hide()
                self.bubble.hide()
            else:
                was_char, was_bubble = getattr(self, "_fs_visible", (True, False))
                self.char.setVisible(was_char)
                self.bubble.setVisible(was_bubble and self.ui_bubble_wanted)
        self.layout_windows()

    # ------------------------------------------------------------ ganchos para core.Companion
    def later(self, ms, fn):
        self.timer_seq += 1
        tid = self.timer_seq
        timer = QTimer()
        timer.setSingleShot(True)

        def fire():
            self.timers.pop(tid, None)
            fn()
        timer.timeout.connect(fire)
        timer.start(int(ms))
        self.timers[tid] = timer
        return tid

    def cancel_later(self, tid):
        timer = self.timers.pop(tid, None)
        if timer:
            timer.stop()

    def in_ui(self, fn, *args):
        self.bridge.call.emit(lambda: fn(*args))

    def ui_text(self, text):
        self.bubble.text.setText(text)
        self.bubble.refit()

    def ui_status(self, text):
        if text is None:
            self.bubble.status.setVisible(False)
        else:
            self.bubble.status.setText(text)
            self.bubble.status.setVisible(True)
        self.bubble.refit()

    ui_bubble_wanted = False

    def ui_bubble(self, visible):
        self.ui_bubble_wanted = visible
        if visible and (self.hidden or self.fullscreen_hidden):
            return
        if visible:
            self.bubble.refit()
            self.bubble.show()
            self.bubble.raise_()
        else:
            self.bubble.hide()
        self.layout_windows()

    def ui_bubble_visible(self):
        return self.ui_bubble_wanted

    def ui_scroll(self, end):
        bar = self.bubble.scroll.verticalScrollBar()
        QTimer.singleShot(0, lambda: bar.setValue(bar.maximum() if end else 0))

    def ui_confirm(self, detail, options):
        row = self.bubble.button_row
        while row.count() > 1:
            w = row.takeAt(1).widget()
            if w:
                w.deleteLater()
        if options is None:
            self.bubble.detail.setVisible(False)
            self.bubble.buttons.setVisible(False)
            self.bubble.refit()
            return
        self.bubble.detail.setText(detail or "")
        self.bubble.detail.setVisible(bool(detail))
        buttons = []
        for label, value, role in options:
            btn = QPushButton(label)
            if role:
                btn.setProperty("role", role)
            btn.setEnabled(False)               # evita aprobar sin querer con un doble clic
            btn.clicked.connect(lambda _c=False, v=value: self._answer_confirm(v))
            row.addWidget(btn)
            buttons.append(btn)
        QTimer.singleShot(700, lambda: [b.setEnabled(True) for b in buttons if b is not None])
        self.bubble.buttons.setVisible(True)
        self.bubble.setStyleSheet(self.bubble.styleSheet())     # aplicar el estilo de los botones nuevos
        self.bubble.refit()

    def ui_mic(self, on):
        self.chat.mic.setProperty("on", "true" if on else "false")
        self.chat.mic.style().unpolish(self.chat.mic)
        self.chat.mic.style().polish(self.chat.mic)

    def ui_keyboard(self, grab):
        if not grab and self.chat.isVisible() and self.chat.isActiveWindow():
            # Va a manejar el PC: lo que teclee debe ir a la aplicacion, no a su chat.
            self.chat.hide()
            win_platform.set_foreground(self.prev_foreground)
            self.layout_windows()

    def chat_visible(self):
        return self.chat.isVisible()

    def chat_focused(self):
        return self.chat.isActiveWindow()

    def open_chat(self):
        if not self.chat.isVisible():
            self.prev_foreground = win_platform.foreground()
        self.chat.show()
        self.layout_windows()
        self.chat.raise_()
        self.chat.activateWindow()
        self.chat.entry.setFocus()
        self.state = core.IDLE

    def close_chat(self):
        self.chat.hide()
        win_platform.set_foreground(self.prev_foreground)
        self.next_decision = time.time() + 5
        self.layout_windows()

    def focus_entry(self):
        if self.chat.isVisible():
            self.chat.activateWindow()
            self.chat.entry.setFocus()

    def open_path(self, path):
        win_platform.open_path(path)

    def quit_app(self):
        self.qapp.quit()

    def screen_info(self):
        """Monitor del personaje en pixeles reales (lo que usan las capturas y el raton)."""
        screen = self.screen()
        g, dpr = screen.geometry(), screen.devicePixelRatio()
        layout_w = layout_h = 0
        for s in QGuiApplication.screens():
            sg, sd = s.geometry(), s.devicePixelRatio()
            layout_w = max(layout_w, sg.x() + int(round(sg.width() * sd)))
            layout_h = max(layout_h, sg.y() + int(round(sg.height() * sd)))
        return {"x": g.x(), "y": g.y(), "w": int(round(g.width() * dpr)), "h": int(round(g.height() * dpr)),
                "layout_w": layout_w, "layout_h": layout_h, "connector": None}

    def on_ipc(self, method, params, reply):
        if method == "cmdline":                  # otra copia del programa nos pasa sus argumentos
            self.handle_args(params.get("args") or [], first=False)
            reply({"ok": True})
        else:
            super().on_ipc(method, params, reply)

    def handle_args(self, args, first):
        if "--quit" in args:
            self.quit_app()
        elif "--listen" in args:
            self.listen_toggle()
        elif "--settings" in args or not first:
            self.open_settings()

    # ------------------------------------------------------------ escondido para capturas
    def _set_hidden(self, hidden):
        if hidden == self.hidden:
            return
        self.hidden = hidden
        if hidden:
            self._was_visible = (self.char.isVisible(), self.chat.isVisible(), self.cursor.isVisible())
            for w in (self.char, self.bubble, self.chat, self.cursor):
                w.hide()
        else:
            char, chat, cursor = self._was_visible
            self.char.setVisible(char and not self.fullscreen_hidden)
            self.chat.setVisible(chat)
            self.cursor.setVisible(cursor)
            if self.ui_bubble_wanted:
                self.ui_bubble(True)
            self.layout_windows()

    # ------------------------------------------------------------ su propio raton
    def _to_logical(self, px, py):
        """Pixeles reales de la pantalla -> coordenadas de Qt."""
        for s in QGuiApplication.screens():
            g, d = s.geometry(), s.devicePixelRatio()
            if g.x() <= px < g.x() + g.width() * d and g.y() <= py < g.y() + g.height() * d:
                return g.x() + (px - g.x()) / d, g.y() + (py - g.y()) / d
        return px, py

    def _move_cursor(self, phys_x, phys_y, pressed, done):
        """Desliza el cursor del personaje hasta un punto de la pantalla y avisa al llegar."""
        tx, ty = self._to_logical(phys_x, phys_y)
        self.cursor.pressed = pressed
        self._step_aside(tx, ty)
        if self.cursor_hide_timer:
            self.cancel_later(self.cursor_hide_timer)
        self.cursor_hide_timer = self.later(6000, self._hide_cursor)
        if self.cursor_anim:
            self.cursor_anim.stop()
        if self.cursor_pos is None:                      # sale de la mano del personaje
            self.cursor_pos = (self.char.x() + self.char.width() / 2, self.char.y() + self.char.height() * 0.55)
        sx, sy = self.cursor_pos
        steps = max(1, min(14, int(math.hypot(tx - sx, ty - sy) / 40)))
        state = {"i": 0}
        self.cursor.show()
        self.cursor.raise_()
        timer = QTimer()

        def step():
            state["i"] += 1
            k = 1 - (1 - state["i"] / steps) ** 2       # frena al llegar
            x, y = sx + (tx - sx) * k, sy + (ty - sy) * k
            self.cursor_pos = (x, y)
            self.cursor.move(int(round(x)), int(round(y)))
            if state["i"] >= steps:
                timer.stop()
                self.cursor_anim = None
                self.cursor.update()
                done()
        timer.timeout.connect(step)
        timer.start(16)
        self.cursor_anim = timer

    def _step_aside(self, x, y):
        """Si va a hacer clic justo donde esta el, se aparta para no taparlo."""
        r = self.char.geometry().adjusted(-20, -20, 20, 20)
        if r.contains(int(x), int(y)):
            avail = self.screen().availableGeometry()
            rel = x - avail.left()
            self.x = rel + 60 if rel + 60 + RIG_W < avail.width() else max(0.0, rel - RIG_W - 60)
            self.apply_position()

    def _hide_cursor(self):
        if self.cursor_hide_timer:
            self.cancel_later(self.cursor_hide_timer)
            self.cursor_hide_timer = 0
        self.cursor.hide()
        self.cursor_pos = None


def _already_running(args):
    """Si ya hay una copia abierta, le pasa los argumentos y devuelve True."""
    try:
        reply = ipc.call("cmdline", timeout=3, args=args)
        return bool(reply.get("ok"))
    except (OSError, ValueError, KeyError):
        return False


def main():
    args = [a for a in sys.argv[1:] if a != "--smoke"]
    if not SMOKE and _already_running(args):
        return 0
    if "--quit" in args and not SMOKE:
        return 0
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    qapp = QApplication(sys.argv[:1])
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setApplicationName("Kaesar")
    qapp.setWindowIcon(QIcon(os.path.join(HERE, "assets", "kaesar.png")))
    qapp.setFont(QFont("Segoe UI", 9))
    app = KaesarApp(qapp)
    errors = []
    if SMOKE:
        def hook(kind, value, tb):          # cualquier excepcion en la interfaz invalida la prueba
            sys.__excepthook__(kind, value, tb)
            errors.append(value)
        sys.excepthook = hook
    app.start()
    if not SMOKE:
        app.handle_args(args, first=True)
    code = qapp.exec()
    app.shutdown()
    return 3 if errors else code


if __name__ == "__main__":
    sys.exit(main())
