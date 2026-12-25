#!/usr/bin/env python3
"""Nova Pod home screen for the 5" round display, with Nova's voice built in.

Shows the clock, the weather and four app circles over the circuit-board background.
A ring around the edge glows while Nova listens (blue), thinks (orange) and talks (green).
Tap the clock to talk to Nova without the wake word.

Run it:   python nova_app.py
Quit:     Ctrl+C in the terminal (or Esc on a keyboard)
"""

import asyncio
import math
import os
import threading
import time
from pathlib import Path

from dotenv import load_dotenv

import apps
import claude_code
import music
from tools import CITY, fetch_weather

load_dotenv()
os.environ.setdefault("KIVY_NO_ARGS", "1")
# Started from a remote shell? Then draw on the Pi's own screen.
if not os.getenv("DISPLAY") and not os.getenv("WAYLAND_DISPLAY"):
    os.environ["DISPLAY"] = ":0"
    os.environ.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
os.environ.setdefault("KIVY_LOG_MODE", "PYTHON")

from kivy.config import Config  # noqa: E402  (Kivy must be configured before other imports)

FULLSCREEN = os.getenv("NOVA_FULLSCREEN", "1") == "1"   # set NOVA_FULLSCREEN=0 to test in a window
# Degrees to turn the picture clockwise, to match how the screen is mounted in the shell. Touch turns with it.
ROTATION = os.getenv("NOVA_ROTATION", "270" if FULLSCREEN else "0").strip()
if ROTATION not in ("0", "90", "180", "270"):
    print(f"NOVA_ROTATION must be 0, 90, 180 or 270, not {ROTATION!r}. Using 0.")
    ROTATION = "0"
Config.set("graphics", "rotation", str(-int(ROTATION) % 360))   # Kivy counts counter-clockwise
Config.set("graphics", "width", "1080")
Config.set("graphics", "height", "1080")
Config.set("graphics", "fullscreen", "auto" if FULLSCREEN else "0")
Config.set("graphics", "show_cursor", "0" if FULLSCREEN else "1")
# The touchscreen shows up twice (as a touch device and as a mouse), so every tap was counted twice.
# disable_on_activity ignores the mouse copy while a real touch is happening.
Config.set("input", "mouse", "mouse,multitouch_on_demand,disable_on_activity")

from kivy.app import App  # noqa: E402
from kivy.clock import Clock, mainthread  # noqa: E402
from kivy.core.text import LabelBase  # noqa: E402
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle  # noqa: E402
from kivy.uix.behaviors import ButtonBehavior  # noqa: E402
from kivy.uix.floatlayout import FloatLayout  # noqa: E402
from kivy.uix.label import Label  # noqa: E402

import screens  # noqa: E402  (needs Kivy configured first)

HERE = Path(__file__).parent
ASSETS = HERE / "assets"
BACKGROUND = ASSETS / "background.jpg"   # circuit-board picture, cropped square

LabelBase.register(name="Pixel", fn_regular=str(ASSETS / "PressStart2P-Regular.ttf"))

INK = (0, 0, 0, 1)
RING_COLORS = {             # r, g, b for the glowing ring
    "listening": (0.20, 0.60, 1.00),
    "thinking": (1.00, 0.62, 0.15),
    "speaking": (0.25, 0.85, 0.35),
}
STATUS_TEXT = {
    "loading": "Starting up...",
    "connecting": "Connecting...",
    "reconnecting": "Reconnecting...",
    "listening": "Listening...",
    "thinking": "Thinking...",
    "speaking": "",
}

class AppCircle(ButtonBehavior, Label):
    """One of the four black circles on the home screen."""

    def __init__(self, **kwargs):
        super().__init__(font_name="Pixel", color=(1, 1, 1, 1), halign="center", **kwargs)
        with self.canvas.before:
            self._fill = Color(0, 0, 0, 1)
            self._dot = Ellipse()
        self.bind(pos=self._redraw, size=self._redraw, state=self._pressed)

    def _redraw(self, *_):
        self._dot.pos, self._dot.size = self.pos, self.size
        self.font_size = self.width * 0.11

    def _pressed(self, *_):
        self._fill.rgba = (0.25, 0.25, 0.25, 1) if self.state == "down" else (0, 0, 0, 1)


class TapLabel(ButtonBehavior, Label):
    pass


class Home(FloatLayout):
    def __init__(self, talk_trigger: threading.Event, **kwargs):
        super().__init__(**kwargs)
        self.talk_trigger = talk_trigger
        self.weather = None
        self.state = "loading"
        self.ring_rgb = (1, 1, 1)
        self.reply = ""

        with self.canvas.before:
            Color(1, 1, 1, 1)
            self.bg = Rectangle(source=str(BACKGROUND)) if BACKGROUND.exists() else Rectangle()
            # soft white card behind the clock and text so they stay readable on the busy background
            Color(1, 1, 1, 0.85)
            self.card = RoundedRectangle()
        with self.canvas.after:
            self.ring_color = Color(1, 1, 1, 0)
            self.ring = Line(width=12)

        self.clock = TapLabel(font_name="Pixel", color=INK, size_hint=(None, None))
        self.clock.bind(on_release=lambda *_: self.talk_trigger.set())
        self.temp = Label(color=INK, bold=True, size_hint=(None, None))
        self.status = Label(color=INK, size_hint=(None, None), halign="center", valign="top")
        self.status.bind(size=lambda w, s: setattr(w, "text_size", s))
        for w in (self.clock, self.temp, self.status):
            self.add_widget(w)

        self.apps = {}
        for name in ("Weather", "Stocks", "Alarm", "To-do"):
            circle = AppCircle(text=name, size_hint=(None, None))
            circle.bind(on_release=lambda w: self.open_app(w.text))
            self.apps[name] = circle
            self.add_widget(circle)

        # music bar: shows while a song plays, with previous / pause / next / stop
        self.song = screens.RoundButton(fill=(0, 0, 0, 0.85), pill=True, size_hint=(None, None),
                                        color=(1, 1, 1, 1), halign="center", valign="middle",
                                        shorten=True, shorten_from="right")
        self.song.bind(size=lambda w, s: setattr(w, "text_size", (s[0] * 0.88, s[1])))
        self.music_buttons = {}
        for action, label in (("previous", "<<"), ("pause", "||"), ("next", ">>"), ("stop", "[]")):
            b = screens.RoundButton(text=label, fill=(0, 0, 0, 0.85), size_hint=(None, None),
                                    font_name="Pixel", color=(1, 1, 1, 1))
            b.bind(on_release=lambda w, a=action: self.music_tap(a))
            self.music_buttons[action] = b
        self.music_widgets = [self.song, *self.music_buttons.values()]
        self.music_shown = False

        # pop-up notification (e.g. "Pushed 10 commits"): tap it to close
        self.toast = screens.RoundButton(fill=(0.07, 0.35, 0.18, 1), pill=True, size_hint=(None, None),
                                         color=(1, 1, 1, 1), halign="center", valign="middle", markup=True)
        self.toast.bind(size=lambda w, s: setattr(w, "text_size", (s[0] * 0.86, s[1] * 0.9)),
                        on_release=lambda *_: self.hide_toast())
        self.toast_event = None

        self.bind(pos=self.layout, size=self.layout)
        Clock.schedule_interval(self.tick, 1)
        Clock.schedule_interval(self.animate_ring, 1 / 30)
        Clock.schedule_once(lambda dt: self.refresh_weather(), 0)
        Clock.schedule_interval(lambda dt: self.refresh_weather(), 15 * 60)
        Clock.schedule_interval(self.check_alarms, 1)
        self.tick(0)

    # ---- layout: everything is placed relative to the round screen's centre and radius ----
    def layout(self, *_):
        cx, cy = self.center
        r = min(self.width, self.height) / 2
        side = 2 * r
        self.bg.pos, self.bg.size = (cx - r, cy - r), (side, side)

        cw, ch = 1.36 * r, 0.80 * r
        self.card.pos, self.card.size = (cx - cw / 2, cy - 0.42 * r), (cw, ch)
        self.card.radius = [0.18 * r]

        def place(widget, dx, dy, w, h):
            widget.size = (w * r, h * r)
            widget.center = (cx + dx * r, cy + dy * r)

        self.clock.font_size = r * 0.15
        place(self.clock, 0, 0.22, 1.6, 0.25)
        self.temp.font_size = r * 0.09
        place(self.temp, 0, -0.06, 1.0, 0.14)
        self.status.font_size = r * 0.065
        place(self.status, 0, -0.27, 1.0, 0.26)
        circle = 0.36   # circle diameter, as a fraction of the screen radius
        place(self.apps["Weather"], -0.66, -0.15, circle, circle)
        place(self.apps["To-do"], 0.66, -0.15, circle, circle)
        place(self.apps["Stocks"], -0.33, -0.60, circle, circle)
        place(self.apps["Alarm"], 0.33, -0.60, circle, circle)
        self.ring_center = (cx, cy, r - 8)
        self.toast.font_size = r * 0.05
        place(self.toast, 0, 0.62, 1.4, 0.34)
        self.song.font_size = r * 0.055
        place(self.song, 0, 0.72, 1.0, 0.13)
        for i, b in enumerate(self.music_buttons.values()):
            b.font_size = r * 0.05
            place(b, -0.3 + 0.2 * i, 0.535, 0.16, 0.16)

    # ---- clock and weather ----
    def tick(self, _dt):
        self.clock.text = time.strftime("%I:%M %p").lstrip("0")
        self.show_music()
        while claude_code.notifications:
            self.show_toast(**claude_code.notifications.pop(0))

    # ---- pop-up notification ----
    def show_toast(self, title, body="", seconds=60):
        esc = lambda t: t.replace("&", "&amp;").replace("[", "&bl;").replace("]", "&br;")
        self.toast.text = f"[b]{esc(title)}[/b]\n{esc(body)}" if body else f"[b]{esc(title)}[/b]"
        if self.toast.parent:
            self.remove_widget(self.toast)
        self.add_widget(self.toast)   # on top of everything, even an open app page
        if self.toast_event:
            self.toast_event.cancel()
        self.toast_event = Clock.schedule_once(lambda dt: self.hide_toast(), seconds)

    def hide_toast(self):
        if self.toast.parent:
            self.remove_widget(self.toast)

    # ---- music bar ----
    def show_music(self):
        now = music.status()
        if bool(now) != self.music_shown:
            self.music_shown = bool(now)
            for w in self.music_widgets:
                if now and not w.parent:
                    self.add_widget(w, index=len(self.children))  # under any open app page
                elif not now and w.parent:
                    self.remove_widget(w)
        if now:
            self.song.text = f"{now['title']} - {now['artist']}" if now["artist"] else now["title"]
            self.music_buttons["pause"].text = ">" if now["paused"] else "||"

    def music_tap(self, action):
        now = music.status()
        if action == "pause" and now and now["paused"]:
            action = "resume"
        threading.Thread(target=music.music_control, args=(action,), daemon=True).start()
        Clock.schedule_once(lambda dt: self.show_music(), 0.3)

    def refresh_weather(self):
        def work():
            try:
                self.show_weather(fetch_weather(CITY))
            except Exception as err:  # no internet, unknown city, ...
                print(f"Weather update failed: {err}")
        threading.Thread(target=work, daemon=True).start()

    @mainthread
    def show_weather(self, weather):
        self.weather = weather
        self.temp.text = f"{weather['temp']}° F  {weather['words']}"

    # ---- Nova's state, called from the voice thread ----
    @mainthread
    def set_state(self, state, detail=""):
        self.state = state
        if state in RING_COLORS:
            self.ring_rgb = RING_COLORS[state]
        if state == "thinking":
            self.reply = ""
        if state == "idle":
            self.status.text = f'Say "{detail}"'
        elif state in ("error", "thinking", "listening") and detail:
            self.status.text = detail   # e.g. "Searching the web..."
        elif state != "speaking":
            self.status.text = STATUS_TEXT.get(state, "")

    @mainthread
    def add_reply_text(self, words):
        self.reply += words
        # only the last bit fits between the circles
        self.status.text = self.reply if len(self.reply) <= 110 else "..." + self.reply[-107:].lstrip()

    def animate_ring(self, _dt):
        cx, cy, r = getattr(self, "ring_center", (0, 0, 0))
        self.ring.circle = (cx, cy, r)
        if self.state in RING_COLORS:
            pulse = 0.55 + 0.45 * math.sin(time.time() * 5)
            self.ring_color.rgba = (*self.ring_rgb, pulse)
        else:
            self.ring_color.a = 0

    # ---- the four app circles open full-screen pages (see screens.py) ----
    def open_app(self, name):
        self.open_page(screens.PAGES[name])

    def open_page(self, page_class, **kwargs):
        page = page_class(self, **kwargs)
        self.add_widget(page)
        return page

    # ---- alarms and timers: checked every second, even while another page is open ----
    def check_alarms(self, _dt):
        for item in apps.alarms_due():
            for child in list(self.children):
                if isinstance(child, screens.AlarmPage):
                    child.reload()
            self.open_page(screens.RingingPage, item=item)


class NovaApp(App):
    title = "Nova Pod"

    def build(self):
        self.talk_trigger = threading.Event()
        self.home = Home(self.talk_trigger)
        threading.Thread(target=self.run_voice, daemon=True).start()
        return self.home

    def run_voice(self):
        import nova  # imported here so the screen shows up while the voice parts load
        try:
            asyncio.run(nova.run(on_state=self.home.set_state, on_text=self.home.add_reply_text,
                                 trigger=self.talk_trigger))
        except SystemExit as err:   # missing key, no credit, ...
            self.home.set_state("error", str(err))
        except Exception as err:
            self.home.set_state("error", f"Voice stopped: {err}")
            raise


if __name__ == "__main__":
    NovaApp().run()
