#!/usr/bin/env python3
"""Nova Pod home screen for the 5" round display, with Nova's voice built in.

Shows the clock, the weather and four app circles over the circuit-board background.
A ring around the edge glows while Nova listens (blue), thinks (orange) and talks (green).
Tap the clock to talk to Nova without the wake word.

Run it:   python nova_app.py
Quit:     Ctrl+C in the terminal (or Esc on a keyboard)
"""

import asyncio
import json
import math
import os
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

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
Config.set("input", "mouse", "mouse,multitouch_on_demand")

from kivy.app import App  # noqa: E402
from kivy.clock import Clock, mainthread  # noqa: E402
from kivy.core.text import LabelBase  # noqa: E402
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle  # noqa: E402
from kivy.uix.behaviors import ButtonBehavior  # noqa: E402
from kivy.uix.floatlayout import FloatLayout  # noqa: E402
from kivy.uix.label import Label  # noqa: E402
from kivy.uix.modalview import ModalView  # noqa: E402

HERE = Path(__file__).parent
ASSETS = HERE / "assets"
BACKGROUND = ASSETS / "background.jpg"   # circuit-board picture, cropped square
CITY = os.getenv("NOVA_CITY", "Folsom, California")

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

# Open-Meteo weather codes -> short words (https://open-meteo.com/en/docs)
WEATHER_WORDS = {
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog",
    51: "Drizzle", 53: "Drizzle", 55: "Drizzle", 56: "Icy drizzle", 57: "Icy drizzle",
    61: "Rain", 63: "Rain", 65: "Heavy rain", 66: "Icy rain", 67: "Icy rain",
    71: "Snow", 73: "Snow", 75: "Heavy snow", 77: "Snow", 80: "Showers", 81: "Showers",
    82: "Heavy showers", 85: "Snow showers", 86: "Snow showers", 95: "Storms", 96: "Storms", 99: "Storms",
}


def get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10) as resp:
        return json.load(resp)


def fetch_weather(city: str) -> dict:
    """Current weather and today's high/low from Open-Meteo (free, no key)."""
    # "Folsom, California" -> look up "Folsom", then prefer the match in California.
    name, _, region = (part.strip() for part in city.partition(","))
    q = urllib.parse.urlencode({"name": name, "count": 10})
    found = get_json(f"https://geocoding-api.open-meteo.com/v1/search?{q}").get("results")
    if not found:
        raise ValueError(f"City not found: {city}")
    region = region.lower()
    matches = [p for p in found if region and region in
               (p.get("admin1", "") + " " + p.get("country", "")).lower()]
    place = (matches or found)[0]
    q = urllib.parse.urlencode({
        "latitude": place["latitude"], "longitude": place["longitude"],
        "current": "temperature_2m,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min",
        "temperature_unit": "fahrenheit", "timezone": "auto", "forecast_days": 1,
    })
    data = get_json(f"https://api.open-meteo.com/v1/forecast?{q}")
    return {
        "city": place["name"],
        "temp": round(data["current"]["temperature_2m"]),
        "words": WEATHER_WORDS.get(data["current"]["weather_code"], ""),
        "high": round(data["daily"]["temperature_2m_max"][0]),
        "low": round(data["daily"]["temperature_2m_min"][0]),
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
        elif state == "error":
            self.status.text = detail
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
        else:
            text = f"{name}\n\nComing soon"
        view = ModalView(size_hint=(0.62, 0.62), background_color=(0, 0, 0, 0.55))
        body = TapLabel(text=text, font_size=self.height * 0.04, halign="center", color=(1, 1, 1, 1))
        body.bind(on_release=lambda *_: view.dismiss())
        view.add_widget(body)
        view.open()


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
