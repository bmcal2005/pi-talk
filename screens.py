"""The four app pages (Weather, Stocks, Alarm, To-do) and the alarm ringing screen.

Each page is a full round screen that sits on top of the home screen. It has a big
X button at the bottom to close it. Pages are laid out relative to the screen's
centre and radius, so they fit the round display.
"""
import math
import subprocess
import threading
import time

from kivy.clock import Clock, mainthread
from kivy.graphics import Color, Ellipse, InstructionGroup, Line, Mesh, Rectangle, RoundedRectangle
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label

import apps
import tools

WHITE = (1, 1, 1, 1)
GREY = (0.8, 0.82, 0.88, 1)
GREEN = "55dd77"
RED = "ff6b6b"


# ---------------- small building blocks ----------------

class Tap(ButtonBehavior, Label):
    """A label you can tap. Dims a little while pressed."""

    def on_state(self, _w, state):
        self.opacity = 0.55 if state == "down" else 1


class RoundButton(ButtonBehavior, Label):
    """A filled circle (or pill) with text, e.g. the X close button."""

    def __init__(self, fill=(1, 1, 1, 0.18), pill=False, **kwargs):
        super().__init__(**kwargs)
        self.pill = pill
        with self.canvas.before:
            self._color = Color(*fill)
            self._shape = RoundedRectangle() if pill else Ellipse()
        self._fill = fill
        self.bind(pos=self._redraw, size=self._redraw)

    def _redraw(self, *_):
        self._shape.pos, self._shape.size = self.pos, self.size
        if self.pill:
            self._shape.radius = [self.height / 2]

    def on_state(self, _w, state):
        r, g, b, a = self._fill
        self._color.rgba = (r, g, b, min(1, a + 0.25)) if state == "down" else self._fill


def draw_weather_icon(kind: str, cx: float, cy: float, size: float) -> InstructionGroup:
    """Cute flat weather icons drawn with shapes: sun, cloud, rain, snow, storm, fog."""
    g = InstructionGroup()
    s = size

    def circle(color, x, y, d):
        g.add(Color(*color))
        g.add(Ellipse(pos=(x - d / 2, y - d / 2), size=(d, d)))

    def cloud(x, y, w, color=(1, 1, 1, 1)):
        circle(color, x - w * 0.28, y - w * 0.02, w * 0.42)
        circle(color, x + w * 0.02, y + w * 0.1, w * 0.56)
        circle(color, x + w * 0.3, y - w * 0.04, w * 0.38)
        g.add(Color(*color))
        g.add(RoundedRectangle(pos=(x - w * 0.5, y - w * 0.24), size=(w, w * 0.3), radius=[w * 0.15]))

    if kind in ("sun", "partly"):
        sx, sy = (cx, cy) if kind == "sun" else (cx - s * 0.18, cy + s * 0.16)
        d = s * (0.5 if kind == "sun" else 0.4)
        g.add(Color(1, 0.8, 0.2, 1))
        for i in range(8):  # rays
            a = i * math.pi / 4
            g.add(Line(points=[sx + math.cos(a) * d * 0.68, sy + math.sin(a) * d * 0.68,
                               sx + math.cos(a) * d * 0.95, sy + math.sin(a) * d * 0.95],
                       width=max(1.5, s * 0.03), cap="round"))
        circle((1, 0.84, 0.25, 1), sx, sy, d)
        circle((1, 0.93, 0.55, 1), sx - d * 0.12, sy + d * 0.12, d * 0.35)   # shine
        if kind == "partly":
            cloud(cx + s * 0.12, cy - s * 0.1, s * 0.62)
        return g

    dark = kind in ("rain", "storm")
    cloud(cx, cy + s * 0.08, s * 0.8, (0.78, 0.82, 0.9, 1) if dark else (1, 1, 1, 1))
    if kind == "rain":
        g.add(Color(0.35, 0.65, 1, 1))
        for i in range(4):
            x = cx - s * 0.27 + i * s * 0.18
            g.add(Line(points=[x, cy - s * 0.22, x - s * 0.05, cy - s * 0.38], width=max(1.5, s * 0.03), cap="round"))
    elif kind == "snow":
        for i in range(4):
            circle((1, 1, 1, 1), cx - s * 0.27 + i * s * 0.18, cy - s * 0.3 - (i % 2) * s * 0.08, s * 0.07)
    elif kind == "storm":
        g.add(Color(1, 0.85, 0.2, 1))
        pts = [cx + s * 0.02, cy - s * 0.12, cx - s * 0.12, cy - s * 0.3, cx - s * 0.01, cy - s * 0.3,
               cx - s * 0.08, cy - s * 0.48, cx + s * 0.12, cy - s * 0.24, cx + s * 0.01, cy - s * 0.24]
        g.add(Mesh(vertices=sum(([pts[i], pts[i + 1], 0, 0] for i in range(0, 12, 2)), []),
                   indices=list(range(6)), mode="triangle_fan"))
    elif kind == "fog":
        g.add(Color(1, 1, 1, 0.8))
        for i in range(3):
            y = cy - s * 0.25 - i * s * 0.09
            g.add(Line(points=[cx - s * 0.35, y, cx + s * 0.35, y], width=max(1.5, s * 0.025), cap="round"))
    return g


def weather_kind(words: str) -> str:
    w = words.lower()
    if "storm" in w:
        return "storm"
    if "snow" in w:
        return "snow"
    if any(k in w for k in ("rain", "drizzle", "shower")):
        return "rain"
    if "fog" in w:
        return "fog"
    if "partly" in w or "mostly clear" in w:
        return "partly"
    if "clear" in w:
        return "sun"
    return "cloud"


SKY = {  # background colour of the weather page for each kind of weather
    "sun": (0.22, 0.55, 0.93), "partly": (0.3, 0.55, 0.85), "cloud": (0.38, 0.45, 0.58),
    "fog": (0.45, 0.5, 0.58), "rain": (0.2, 0.3, 0.48), "snow": (0.45, 0.58, 0.75), "storm": (0.16, 0.16, 0.3),
}


# ---------------- the base round page ----------------

class AppPage(FloatLayout):
    """A full-screen round page with a title and an X button at the bottom."""

    title = ""
    bg = (0.09, 0.1, 0.14)

    def __init__(self, home, **kwargs):
        super().__init__(**kwargs)
        self.home = home
        with self.canvas.before:
            Color(0, 0, 0, 1)
            self._back = Rectangle()
            self._bg_color = Color(*self.bg, 1)
            self._disc = Ellipse()
        self.extra = InstructionGroup()   # drawings that pages redraw (icons, etc.)
        self.canvas.add(self.extra)
        self.title_label = Label(text=self.title, font_name="Pixel", color=WHITE, size_hint=(None, None))
        self.close_btn = RoundButton(text="X", font_name="Pixel", color=WHITE, size_hint=(None, None))
        self.close_btn.bind(on_release=lambda *_: self.close())
        self.add_widget(self.title_label)
        self.add_widget(self.close_btn)
        self.bind(pos=self._layout, size=self._layout)
        self.build()

    # pages fill these in
    def build(self):
        pass

    def arrange(self, place, r):
        pass

    def on_close(self):
        pass

    def close(self):
        self.on_close()
        if self.parent:
            self.parent.remove_widget(self)

    def set_bg(self, rgb):
        self._bg_color.rgb = rgb

    def on_touch_down(self, touch):
        super().on_touch_down(touch)
        return True   # nothing behind the page reacts to taps

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True

    def _layout(self, *_):
        cx, cy = self.center
        r = min(self.width, self.height) / 2
        self._back.pos, self._back.size = self.pos, self.size
        self._disc.pos, self._disc.size = (cx - r, cy - r), (2 * r, 2 * r)
        self.r, self.cx, self.cy = r, cx, cy

        def place(widget, dx, dy, w, h, font=None):
            widget.size = (w * r, h * r)
            widget.center = (cx + dx * r, cy + dy * r)
            if font:
                widget.font_size = font * r

        place(self.title_label, 0, 0.72, 1.2, 0.16, 0.075)
        place(self.close_btn, 0, -0.8, 0.26, 0.26, 0.07)
        self.arrange(place, r)


# ---------------- Weather ----------------

class WeatherPage(AppPage):
    title = "Weather"

    def build(self):
        self.temp = Label(bold=True, color=WHITE, size_hint=(None, None))
        self.words = Label(color=WHITE, size_hint=(None, None))
        self.details = Label(color=GREY, size_hint=(None, None), markup=True)
        self.days = [Label(color=WHITE, size_hint=(None, None), halign="center", markup=True) for _ in range(3)]
        for w in (self.temp, self.words, self.details, *self.days):
            self.add_widget(w)
        self.data = None
        self.temp.text = "..."
        self.words.text = "Loading weather"
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        try:
            data = tools.get_weather()
        except Exception as err:
            data = {"error": str(err)}
        self._show(data)

    @mainthread
    def _show(self, data):
        if "error" in data:
            self.temp.text = "--"
            self.words.text = "Couldn't load the weather"
            return
        self.data = data
        now = data["now"]
        self.title_label.text = data["place"].split(",")[0]
        self.temp.text = f"{now['temp_f']}°"
        self.words.text = now["conditions"]
        today = data["next_days"][0]
        self.details.text = (f"H {today['high_f']}°  L {today['low_f']}°   feels {now['feels_like_f']}°\n"
                             f"wind {now['wind_mph']} mph   rain {today['chance_of_rain_percent']}%")
        for label, day in zip(self.days, data["next_days"]):
            name = time.strftime("%a", time.strptime(day["date"], "%Y-%m-%d"))
            label.text = f"[b]{name}[/b]\n\n\n{day['high_f']}° [color=b8bccc]{day['low_f']}°[/color]"
        self.set_bg(SKY[weather_kind(now["conditions"])])
        self._layout()

    def arrange(self, place, r):
        place(self.temp, 0.2, 0.36, 0.7, 0.3, 0.24)
        place(self.words, 0, 0.1, 1.4, 0.12, 0.08)
        place(self.details, 0, -0.07, 1.5, 0.2, 0.06)
        self.details.halign = "center"
        self.details.text_size = self.details.size
        self.details.valign = "middle"
        self.extra.clear()
        if self.data:
            self.extra.add(draw_weather_icon(weather_kind(self.data["now"]["conditions"]),
                                             self.cx - 0.3 * r, self.cy + 0.36 * r, 0.46 * r))
        for i, (label, day) in enumerate(zip(self.days, (self.data or {}).get("next_days", []))):
            x = (i - 1) * 0.42
            place(label, x, -0.42, 0.4, 0.34, 0.05)
            self.extra.add(Color(1, 1, 1, 0.12))
            self.extra.add(RoundedRectangle(pos=(self.cx + (x - 0.19) * r, self.cy - 0.6 * r),
                                            size=(0.38 * r, 0.36 * r), radius=[0.06 * r]))
            self.extra.add(draw_weather_icon(weather_kind(day["conditions"]),
                                             self.cx + x * r, self.cy - 0.42 * r, 0.15 * r))


# ---------------- To-do ----------------

class TodoRow(ButtonBehavior, Label):
    """One to-do item: a round checkbox on the left, tap to tick it off."""

    def __init__(self, item, **kwargs):
        super().__init__(markup=True, halign="left", valign="middle", color=WHITE, shorten=True,
                         shorten_from="right", **kwargs)
        self.item = item
        with self.canvas.before:
            Color(1, 1, 1, 0.08)
            self._card = RoundedRectangle()
            self._box_color = Color(0.4, 0.85, 0.55, 1)
            self._box = Line(width=2)
            self._tick_color = Color(0.4, 0.85, 0.55, 1 if item["done"] else 0)
            self._tick = Line(width=3, cap="round", joint="round")
        self.bind(pos=self._redraw, size=self._redraw)
        self.refresh()

    def refresh(self):
        done = self.item["done"]
        self.text = f"[s][color=8a8f9c]{self.item['text']}[/color][/s]" if done else self.item["text"]
        self._tick_color.a = 1 if done else 0

    def _redraw(self, *_):
        x, y, w, h = *self.pos, *self.size
        self._card.pos, self._card.size, self._card.radius = (x, y + 3), (w, h - 6), [h * 0.3]
        d = h * 0.5
        bx, by = x + h * 0.3, y + (h - d) / 2
        self._box.circle = (bx + d / 2, by + d / 2, d / 2)
        self._tick.points = [bx + d * 0.25, by + d * 0.5, bx + d * 0.43, by + d * 0.3, bx + d * 0.78, by + d * 0.72]
        self.text_size = (w - h * 1.2, h)
        self.padding = [h * 0.95, 0, h * 0.25, 0]


class TodoPage(AppPage):
    title = "To-do"
    PAGE = 5

    def build(self):
        self.page = 0
        self.rows = []
        self.empty = Label(color=GREY, halign="center", size_hint=(None, None),
                           text='Nothing on your list!\n\nSay "add milk\nto my to-do list"')
        self.prev_btn = Tap(text="<", font_name="Pixel", color=WHITE, size_hint=(None, None))
        self.next_btn = Tap(text=">", font_name="Pixel", color=WHITE, size_hint=(None, None))
        self.clear_btn = RoundButton(text="Clear done", pill=True, color=WHITE, size_hint=(None, None))
        self.prev_btn.bind(on_release=lambda *_: self.turn(-1))
        self.next_btn.bind(on_release=lambda *_: self.turn(1))
        self.clear_btn.bind(on_release=lambda *_: (apps.todo_clear_done(), self.reload()))
        for w in (self.empty, self.prev_btn, self.next_btn, self.clear_btn):
            self.add_widget(w)
        self.reload()

    def reload(self):
        self.items = apps.todo_items()
        pages = max(1, -(-len(self.items) // self.PAGE))
        self.page = min(self.page, pages - 1)
        for row in self.rows:
            self.remove_widget(row)
        self.rows = [TodoRow(item, size_hint=(None, None))
                     for item in self.items[self.page * self.PAGE:(self.page + 1) * self.PAGE]]
        for row in self.rows:
            row.bind(on_release=self.toggle)
            self.add_widget(row)
        self.empty.opacity = 0 if self.items else 1
        self.prev_btn.opacity = 1 if self.page > 0 else 0
        self.next_btn.opacity = 1 if self.page < pages - 1 else 0
        self.prev_btn.disabled = self.page == 0
        self.next_btn.disabled = self.page >= pages - 1
        self.clear_btn.opacity = 1 if any(i["done"] for i in self.items) else 0
        self.clear_btn.disabled = self.clear_btn.opacity == 0
        open_count = sum(not i["done"] for i in self.items)
        self.title_label.text = f"To-do ({open_count})" if self.items else "To-do"
        if hasattr(self, "r"):
            self._layout()

    def toggle(self, row):
        if row.item["done"]:
            row.item["done"] = False
            apps._save(apps.TODO_FILE, self.items)
        else:
            apps.todo_complete(row.item["text"])
            row.item["done"] = True
        row.refresh()
        self.reload()

    def turn(self, step):
        self.page += step
        self.reload()

    def arrange(self, place, r):
        place(self.empty, 0, 0.1, 1.4, 0.6, 0.065)
        for i, row in enumerate(self.rows):
            place(row, 0, 0.46 - i * 0.215, 1.45, 0.19)
            row.font_size = 0.065 * r
        place(self.prev_btn, -0.88, -0.05, 0.14, 0.3, 0.07)
        place(self.next_btn, 0.88, -0.05, 0.14, 0.3, 0.07)
        place(self.clear_btn, 0, -0.575, 0.55, 0.12, 0.05)


# ---------------- Stocks ----------------

def pct_text(pct):
    return f"[color={GREEN if pct >= 0 else RED}]{'+' if pct >= 0 else ''}{pct:.2f}%[/color]"


class StocksPage(AppPage):
    title = "Stocks"
    PAGE = 6

    def build(self):
        self.page = 0
        self.quotes = []
        self.rows = []
        self.msg = Label(text="Loading prices...", color=GREY, halign="center", size_hint=(None, None))
        self.prev_btn = Tap(text="<", font_name="Pixel", color=WHITE, size_hint=(None, None))
        self.next_btn = Tap(text=">", font_name="Pixel", color=WHITE, size_hint=(None, None))
        self.prev_btn.bind(on_release=lambda *_: self.turn(-1))
        self.next_btn.bind(on_release=lambda *_: self.turn(1))
        for w in (self.msg, self.prev_btn, self.next_btn):
            self.add_widget(w)
        self.prev_btn.opacity = self.next_btn.opacity = 0
        threading.Thread(target=lambda: self._loaded(apps.get_stock_quotes()), daemon=True).start()

    @mainthread
    def _loaded(self, result):
        if "error" in result:
            self.msg.text = 'Your watchlist is empty.\n\nSay "add NVDA\nto my watchlist"'
            return
        self.msg.opacity = 0
        self.quotes = result["quotes"]
        self.show()

    def show(self):
        pages = max(1, -(-len(self.quotes) // self.PAGE))
        self.title_label.text = f"Stocks {self.page + 1}/{pages}" if pages > 1 else "Stocks"
        for row in self.rows:
            self.remove_widget(row)
        self.rows = []
        for q in self.quotes[self.page * self.PAGE:(self.page + 1) * self.PAGE]:
            if "error" in q:
                text = f"[b]{q['symbol']}[/b]    --"
            else:
                text = f"[b]{q['symbol']}[/b]    ${q['price']:,.2f}    {pct_text(q['change_percent'])}"
            row = RoundButton(text=text, markup=True, pill=True, fill=(1, 1, 1, 0.08), color=WHITE,
                              size_hint=(None, None))
            row.bind(on_release=lambda w, q=q: self.home.open_page(StockDetailPage, quote=q))
            self.rows.append(row)
            self.add_widget(row)
        self.prev_btn.opacity = 1 if self.page > 0 else 0
        self.next_btn.opacity = 1 if self.page < pages - 1 else 0
        self.prev_btn.disabled = self.page == 0
        self.next_btn.disabled = self.page >= pages - 1
        if hasattr(self, "r"):
            self._layout()

    def turn(self, step):
        pages = max(1, -(-len(self.quotes) // self.PAGE))
        self.page = min(max(0, self.page + step), pages - 1)
        self.show()

    def arrange(self, place, r):
        place(self.msg, 0, 0.1, 1.4, 0.6, 0.065)
        for i, row in enumerate(self.rows):
            place(row, 0, 0.5 - i * 0.19, 1.4, 0.16, 0.06)
        place(self.prev_btn, -0.88, 0, 0.14, 0.3, 0.07)
        place(self.next_btn, 0.88, 0, 0.14, 0.3, 0.07)


class StockDetailPage(AppPage):
    title = ""
    bg = (0.07, 0.08, 0.11)

    def __init__(self, home, quote, **kwargs):
        self.q = quote
        super().__init__(home, **kwargs)

    def build(self):
        q = self.q
        self.title_label.text = q["symbol"]
        self.name = Label(text=q.get("name", ""), color=GREY, size_hint=(None, None), shorten=True)
        self.price = Label(markup=True, color=WHITE, size_hint=(None, None))
        self.ranges = Label(color=GREY, size_hint=(None, None), halign="center")
        self.news = Label(markup=True, color=WHITE, halign="center", valign="top", size_hint=(None, None),
                          text="Loading news...")
        if "error" not in q:
            self.price.text = f"[b]${q['price']:,.2f}[/b]   {pct_text(q['change_percent'])}"
            parts = []
            if q.get("day_low") and q.get("day_high"):
                parts.append(f"Day ${q['day_low']:,.2f} - ${q['day_high']:,.2f}")
            if q.get("week52_low") and q.get("week52_high"):
                parts.append(f"52 wk ${q['week52_low']:,.2f} - ${q['week52_high']:,.2f}")
            self.ranges.text = "\n".join(parts)
        for w in (self.name, self.price, self.ranges, self.news):
            self.add_widget(w)
        threading.Thread(target=self._load_news, daemon=True).start()

    def _load_news(self):
        try:
            items = apps.stock_news(self.q["symbol"], 3)
            text = "\n\n".join(f"{self._short(n['headline'])}  [color=8a8f9c]{n['age']}[/color]" for n in items)
            text = text or "No recent news."
        except Exception as err:
            text = f"Couldn't load news ({type(err).__name__})"
        self._set_news(text)

    @staticmethod
    def _short(text, n=70):
        return text if len(text) <= n else text[:n - 3].rsplit(" ", 1)[0] + "..."

    @mainthread
    def _set_news(self, text):
        self.news.text = text

    def arrange(self, place, r):
        place(self.name, 0, 0.58, 1.2, 0.1, 0.05)
        place(self.price, 0, 0.42, 1.5, 0.16, 0.09)
        place(self.ranges, 0, 0.24, 1.5, 0.16, 0.048)
        place(self.news, 0, -0.27, 1.5, 0.75, 0.05)
        self.news.text_size = self.news.size


# ---------------- Alarm ----------------

class AlarmRow(FloatLayout):
    """One alarm or timer, with an X on the right to delete it."""

    def __init__(self, text, on_delete, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            Color(1, 1, 1, 0.08)
            self._card = RoundedRectangle()
        self.label = Label(text=text, markup=True, color=WHITE, halign="left", valign="middle", size_hint=(None, None))
        self.delete = RoundButton(text="X", font_name="Pixel", fill=(1, 0.4, 0.4, 0.25), color=WHITE,
                                  size_hint=(None, None))
        self.delete.bind(on_release=lambda *_: on_delete())
        self.add_widget(self.label)
        self.add_widget(self.delete)
        self.bind(pos=self._redraw, size=self._redraw)

    def _redraw(self, *_):
        x, y, w, h = *self.pos, *self.size
        self._card.pos, self._card.size, self._card.radius = (x, y + 3), (w, h - 6), [h * 0.3]
        self.label.size = (w - h * 1.3, h)
        self.label.pos = (x + h * 0.35, y)
        self.label.text_size = self.label.size
        self.label.font_size = h * 0.36
        d = h * 0.62
        self.delete.size = (d, d)
        self.delete.pos = (x + w - d - h * 0.2, y + (h - d) / 2)
        self.delete.font_size = d * 0.32


class AlarmPage(AppPage):
    title = "Alarm"

    def build(self):
        self.rows = []
        self.hint = Label(color=GREY, halign="center", size_hint=(None, None),
                          text='Say "wake me up at 7"\nor "set a 10 minute timer"')
        self.add_widget(self.hint)
        self.reload()
        self._tick = Clock.schedule_interval(lambda dt: self.update_timers(), 1)

    def on_close(self):
        self._tick.cancel()

    def reload(self):
        for row in self.rows:
            self.remove_widget(row)
        data = apps._alarms()
        self.timers = data["timers"]
        self.rows = []
        for t in data["timers"]:
            row = AlarmRow("", lambda t=t: self.delete(t["id"]), size_hint=(None, None))
            row.timer = t
            self.rows.append(row)
        for a in data["alarms"]:
            when = apps._clock_text(a["time"])
            extra = " / ".join(p for p in (a["label"], "every day" if a["repeat"] == "daily" else "") if p)
            text = f"[b]{when}[/b]" + (f"   [color=b8bccc]{extra}[/color]" if extra else "")
            self.rows.append(AlarmRow(text, lambda a=a: self.delete(a["id"]), size_hint=(None, None)))
        self.rows = self.rows[:5]
        for row in self.rows:
            self.add_widget(row)
        self.update_timers()
        self.hint.opacity = 1 if not self.rows else 0.8
        if hasattr(self, "r"):
            self._layout()

    def update_timers(self):
        now = time.time()
        for row in self.rows:
            t = getattr(row, "timer", None)
            if t:
                left = max(0, int(t["ends_at"] - now))
                clock = f"{left // 3600}:{left // 60 % 60:02d}:{left % 60:02d}" if left >= 3600 else f"{left // 60}:{left % 60:02d}"
                row.label.text = f"[b]{clock}[/b]   [color=b8bccc]{t['label'] or 'timer'}[/color]"
        if any(getattr(r, "timer", None) and r.timer["ends_at"] <= now for r in self.rows):
            Clock.schedule_once(lambda dt: self.reload(), 1.5)

    def delete(self, item_id):
        apps.delete_alarm(item_id)
        self.reload()

    def arrange(self, place, r):
        n = len(self.rows)
        for i, row in enumerate(self.rows):
            place(row, 0, 0.5 - i * 0.2, 1.4, 0.17)
        place(self.hint, 0, 0.5 - n * 0.2 - 0.12 if n else 0.1, 1.4, 0.3, 0.065 if n else 0.075)


# ---------------- Ringing screen ----------------

class RingingPage(AppPage):
    """Full-screen alarm: pulses, plays a tone, and stops when you tap STOP (or after 2 minutes)."""

    bg = (0.85, 0.3, 0.2)
    MAX_SECONDS = 120

    def __init__(self, home, item, **kwargs):
        self.item = item
        super().__init__(home, **kwargs)

    def build(self):
        self.title_label.text = self.item["label"]
        self.big = Label(text=self.item["text"], font_name="Pixel", color=WHITE, size_hint=(None, None))
        self.stop_btn = RoundButton(text="STOP", font_name="Pixel", fill=(1, 1, 1, 0.9), color=(0.8, 0.25, 0.15, 1),
                                    size_hint=(None, None))
        self.stop_btn.bind(on_release=lambda *_: self.close())
        self.close_btn.opacity, self.close_btn.disabled = 0, True
        self.add_widget(self.big)
        self.add_widget(self.stop_btn)
        self.stopped = threading.Event()
        self.started = time.time()
        threading.Thread(target=self._sound, daemon=True).start()
        self._pulse = Clock.schedule_interval(self._animate, 1 / 30)

    def _animate(self, _dt):
        k = 0.5 + 0.5 * math.sin(time.time() * 6)
        self.set_bg((0.75 + 0.15 * k, 0.25 + 0.1 * k, 0.18))
        if time.time() - self.started > self.MAX_SECONDS:
            self.close()

    def _sound(self):
        from talk import SPEAKER, set_volume   # same speaker and volume as Nova's voice
        import struct
        rate = 24000

        def tone(freq, secs):
            n = int(rate * secs)
            fade = int(rate * 0.01)
            return [int(12000 * min(1, i / fade, (n - i) / fade) * math.sin(2 * math.pi * freq * i / rate))
                    for i in range(n)]
        pattern = tone(988, 0.12) + [0] * int(rate * 0.06) + tone(1319, 0.12) + [0] * int(rate * 0.5)
        pcm = set_volume(struct.pack(f"<{len(pattern)}h", *pattern))
        while not self.stopped.is_set():
            subprocess.run(["aplay", "-q", "-D", SPEAKER, "-f", "S16_LE", "-r", str(rate), "-c", "1", "-t", "raw"],
                           input=pcm, stderr=subprocess.DEVNULL)

    def on_close(self):
        self.stopped.set()
        self._pulse.cancel()

    def arrange(self, place, r):
        place(self.title_label, 0, 0.45, 1.4, 0.2, 0.09)
        place(self.big, 0, 0.12, 1.6, 0.3, 0.13)
        place(self.stop_btn, 0, -0.42, 0.62, 0.62, 0.1)


PAGES = {"Weather": WeatherPage, "To-do": TodoPage, "Stocks": StocksPage, "Alarm": AlarmPage}
