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
from kivy.uix.boxlayout import BoxLayout  # noqa: E402
from kivy.uix.floatlayout import FloatLayout  # noqa: E402
from kivy.uix.label import Label  # noqa: E402
from kivy.uix.modalview import ModalView  # noqa: E402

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

        self.bind(pos=self.layout, size=self.layout)
        Clock.schedule_interval(self.tick, 1)
        Clock.schedule_interval(self.animate_ring, 1 / 30)
        Clock.schedule_once(lambda dt: self.refresh_weather(), 0)
        Clock.schedule_interval(lambda dt: self.refresh_weather(), 15 * 60)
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

    # ---- clock and weather ----
    def tick(self, _dt):
        self.clock.text = time.strftime("%I:%M %p").lstrip("0")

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
        elif state in ("error", "thinking") and detail:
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

    # ---- the four app circles ----
    def open_app(self, name):
        if name == "Weather" and self.weather:
            w = self.weather
            text = f"{w['city']}\n\n{w['temp']}° F\n{w['words']}\n\nHigh {w['high']}°  Low {w['low']}°"
        elif name == "Weather":
            text = "Weather\n\nLoading..."
        elif name == "To-do":
            text = self.todo_text()
        elif name == "Stocks":
            return self.open_stocks()
        else:
            text = f"{name}\n\nComing soon"
        view = ModalView(size_hint=(0.62, 0.62), background_color=(0, 0, 0, 0.55))
        body = TapLabel(text=text, font_size=self.height * 0.035, halign="center", color=(1, 1, 1, 1))
        body.bind(on_release=lambda *_: view.dismiss())
        view.add_widget(body)
        view.open()

    @staticmethod
    def todo_text():
        items = apps.todo_items()
        open_items = [i["text"] for i in items if not i["done"]]
        if not open_items:
            return 'To-do\n\nNothing on your list!\n\nSay "add ... to my list"'
        lines = [f"[  ] {t}" for t in open_items[:8]]
        if len(open_items) > 8:
            lines.append(f"+ {len(open_items) - 8} more")
        return "To-do\n\n" + "\n".join(lines)

    # ---- Stocks: pages of 7 (tap Next / Back); tap a stock for its details and news ----
    PAGE = 7

    def open_stocks(self):
        fs = self.height * 0.032
        view = ModalView(size_hint=(0.66, 0.66), background_color=(0, 0, 0, 0.9))
        box = BoxLayout(orientation="vertical", spacing=self.height * 0.005)
        title = TapLabel(text="Stocks", font_name="Pixel", font_size=fs, size_hint_y=None, height=fs * 2.2)
        title.bind(on_release=lambda *_: view.dismiss())   # tap the title to close
        rows = BoxLayout(orientation="vertical")
        rows.add_widget(Label(text="Loading prices...", font_size=fs))
        nav = BoxLayout(size_hint_y=None, height=fs * 2.2)
        back = TapLabel(text="< Back", font_size=fs, color=(0.6, 0.8, 1, 1))
        close = TapLabel(text="Close", font_size=fs, color=(0.8, 0.8, 0.8, 1))
        nxt = TapLabel(text="Next >", font_size=fs, color=(0.6, 0.8, 1, 1))
        close.bind(on_release=lambda *_: view.dismiss())
        for w in (back, close, nxt):
            nav.add_widget(w)
        for w in (title, rows, nav):
            box.add_widget(w)
        view.add_widget(box)
        view.open()

        state = {"page": 0, "quotes": []}

        def show():
            quotes, page = state["quotes"], state["page"]
            pages = max(1, -(-len(quotes) // self.PAGE))
            title.text = f"Stocks {page + 1}/{pages}" if pages > 1 else "Stocks"
            back.opacity = 1 if page > 0 else 0.25
            nxt.opacity = 1 if page < pages - 1 else 0.25
            rows.clear_widgets()
            for q in quotes[page * self.PAGE:(page + 1) * self.PAGE]:
                row = TapLabel(text=self.stock_row(q), markup=True, font_size=fs)
                row.bind(on_release=lambda w, q=q: self.open_stock_detail(q))
                rows.add_widget(row)
            for _ in range(self.PAGE - len(rows.children)):   # keep rows the same height on the last page
                rows.add_widget(Label())

        def turn(step):
            pages = max(1, -(-len(state["quotes"]) // self.PAGE))
            state["page"] = min(max(0, state["page"] + step), pages - 1)
            show()

        back.bind(on_release=lambda *_: turn(-1))
        nxt.bind(on_release=lambda *_: turn(1))

        @mainthread
        def loaded(result):
            if "error" in result:
                rows.clear_widgets()
                rows.add_widget(Label(text='Your watchlist is empty.\nSay "add NVDA to my watchlist"',
                                      font_size=fs, halign="center"))
                return
            state["quotes"] = result["quotes"]
            show()

        threading.Thread(target=lambda: loaded(apps.get_stock_quotes()), daemon=True).start()

    @staticmethod
    def stock_row(q):
        if "error" in q:
            return f"[b]{q['symbol']}[/b]   --"
        pct = q["change_percent"]
        color = "55dd77" if pct >= 0 else "ff6b6b"
        return (f"[b]{q['symbol']}[/b]   ${q['price']:,.2f}   "
                f"[color={color}]{'+' if pct >= 0 else ''}{pct:.2f}%[/color]")

    def open_stock_detail(self, q):
        fs = self.height * 0.026
        view = ModalView(size_hint=(0.66, 0.66), background_color=(0, 0, 0, 0.92))
        body = TapLabel(markup=True, font_size=fs, halign="center", valign="middle")
        body.bind(size=lambda w, v: setattr(w, "text_size", (v[0] * 0.95, v[1])))
        body.bind(on_release=lambda *_: view.dismiss())   # tap anywhere to go back to the list
        body.text = self.stock_header(q, fs) + "\n\nLoading news..."
        view.add_widget(body)
        view.open()

        def work():
            try:
                news = apps.stock_news(q["symbol"], 4)
                lines = [f"[b]{self.shorten(n['headline'], 80)}[/b]  [color=aaaaaa]{n['age']}[/color]"
                         for n in news] or ["No recent news."]
            except Exception as err:
                lines = [f"Couldn't load news ({type(err).__name__})"]
            self.set_label(body, self.stock_header(q, fs) + "\n\n" + "\n\n".join(lines))
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def shorten(text, n):
        return text if len(text) <= n else text[:n - 3].rsplit(" ", 1)[0] + "..."

    @staticmethod
    def stock_header(q, fs=30):
        if "error" in q:
            return f"[b]{q['symbol']}[/b]"
        pct = q["change_percent"]
        color = "55dd77" if pct >= 0 else "ff6b6b"
        text = (f"[size={int(fs * 1.6)}][b]{q['symbol']}[/b][/size]\n{q.get('name', '')}\n\n"
                f"[b]${q['price']:,.2f}[/b]   [color={color}]{'+' if pct >= 0 else ''}{pct:.2f}%[/color]")
        if q.get("day_low") and q.get("day_high"):
            text += f"\nDay  ${q['day_low']:,.2f} - ${q['day_high']:,.2f}"
        if q.get("week52_low") and q.get("week52_high"):
            text += f"\n52 wk  ${q['week52_low']:,.2f} - ${q['week52_high']:,.2f}"
        return text

    @mainthread
    def set_label(self, label, text):
        label.text = text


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
