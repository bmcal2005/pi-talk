"""Nova's own To-do list and stock watchlist, saved as small JSON files in data/.

Both the screen (the To-do and Stocks circles) and Nova's voice use these functions,
so "add milk to my list" shows up on screen right away.
"""
import email.utils
import json
import time
import xml.etree.ElementTree as ET
import threading
import urllib.parse
import urllib.request
from pathlib import Path

DATA = Path(__file__).parent / "data"
TODO_FILE = DATA / "todo.json"
WATCHLIST_FILE = DATA / "watchlist.json"
_lock = threading.Lock()   # the screen and the voice thread may save at the same time


def _load(path: Path, empty):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return empty


def _save(path: Path, data) -> None:
    DATA.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(path)   # never leaves a half-written file


# ---------------- To-do ----------------

def todo_items() -> list[dict]:
    return _load(TODO_FILE, [])


def todo_add(item: str) -> dict:
    with _lock:
        items = todo_items()
        items.append({"text": item.strip(), "done": False})
        _save(TODO_FILE, items)
    return {"added": item, "open_items": [i["text"] for i in items if not i["done"]]}


def _match(items: list[dict], item: str) -> dict | None:
    want = item.lower().strip()
    for i in items:
        if i["text"].lower() == want:
            return i
    for i in items:   # "milk" matches "buy milk"
        if want in i["text"].lower() or i["text"].lower() in want:
            return i
    return None


def todo_complete(item: str) -> dict:
    with _lock:
        items = todo_items()
        found = _match([i for i in items if not i["done"]], item)
        if not found:
            return {"error": f"No open to-do matching '{item}'", "open_items": [i["text"] for i in items if not i["done"]]}
        found["done"] = True
        _save(TODO_FILE, items)
    return {"completed": found["text"]}


def todo_remove(item: str) -> dict:
    with _lock:
        items = todo_items()
        found = _match(items, item)
        if not found:
            return {"error": f"No to-do matching '{item}'"}
        items.remove(found)
        _save(TODO_FILE, items)
    return {"removed": found["text"]}


def todo_clear_done() -> dict:
    with _lock:
        items = [i for i in todo_items() if not i["done"]]
        _save(TODO_FILE, items)
    return {"open_items": [i["text"] for i in items]}


def get_todo_list() -> dict:
    items = todo_items()
    return {"open": [i["text"] for i in items if not i["done"]],
            "done": [i["text"] for i in items if i["done"]]}


# ---------------- Stocks ----------------

def watchlist() -> dict:
    return _load(WATCHLIST_FILE, {"tickers": [], "asked": {}})


def watchlist_add(symbol: str) -> dict:
    symbol = symbol.upper().strip()
    with _lock:
        w = watchlist()
        if symbol not in w["tickers"]:
            w["tickers"].append(symbol)
        _save(WATCHLIST_FILE, w)
    return {"watchlist": w["tickers"]}


def watchlist_remove(symbol: str) -> dict:
    symbol = symbol.upper().strip()
    with _lock:
        w = watchlist()
        w["tickers"] = [t for t in w["tickers"] if t != symbol]
        _save(WATCHLIST_FILE, w)
    return {"watchlist": w["tickers"]}


def _note_asked(symbols: list[str]) -> None:
    """Remember which stocks you ask about, so Nova learns what you follow."""
    with _lock:
        w = watchlist()
        for s in symbols:
            w["asked"][s] = w["asked"].get(s, 0) + 1
        _save(WATCHLIST_FILE, w)


def quote(symbol: str) -> dict:
    """Latest price and today's change. Uses Yahoo Finance's public chart data (no account needed)."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}"
           "?range=1d&interval=1d")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        meta = json.load(resp)["chart"]["result"][0]["meta"]
    price = meta["regularMarketPrice"]
    prev = meta.get("chartPreviousClose") or meta.get("previousClose") or price
    return {
        "symbol": symbol,
        "name": meta.get("shortName") or meta.get("longName") or symbol,
        "price": round(price, 2),
        "change_percent": round((price - prev) / prev * 100, 2) if prev else 0.0,
        "currency": meta.get("currency", "USD"),
        "day_low": meta.get("regularMarketDayLow"),
        "day_high": meta.get("regularMarketDayHigh"),
        "week52_low": meta.get("fiftyTwoWeekLow"),
        "week52_high": meta.get("fiftyTwoWeekHigh"),
    }


def get_stock_quotes(symbols: list[str] | None = None) -> dict:
    """Quotes for the given tickers, or for the whole watchlist if none are given."""
    w = watchlist()
    symbols = [s.upper().strip() for s in (symbols or w["tickers"])]
    if not symbols:
        return {"error": "The watchlist is empty. Ask the user which stocks to add."}
    if symbols != w["tickers"]:
        _note_asked(symbols)
    quotes = []
    for s in symbols:
        try:
            quotes.append(quote(s))
        except Exception as err:
            quotes.append({"symbol": s, "error": f"no quote ({type(err).__name__})"})
    asked = watchlist()["asked"]
    favourites = sorted(asked, key=asked.get, reverse=True)[:5]
    return {"quotes": quotes, "most_asked_about": favourites}


def stock_news(symbol: str, limit: int = 5) -> list[dict]:
    """Latest headlines for one stock, from Yahoo Finance's free RSS feed."""
    q = urllib.parse.urlencode({"s": symbol.upper(), "region": "US", "lang": "en-US"})
    req = urllib.request.Request(f"https://feeds.finance.yahoo.com/rss/2.0/headline?{q}",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        root = ET.fromstring(resp.read())
    news = []
    for item in root.iter("item"):
        when = item.findtext("pubDate") or ""
        try:
            hours = (time.time() - email.utils.parsedate_to_datetime(when).timestamp()) / 3600
            age = f"{int(hours)}h ago" if hours < 48 else f"{int(hours // 24)}d ago"
        except (TypeError, ValueError):
            age = ""
        news.append({"headline": (item.findtext("title") or "").strip(),
                     "summary": (item.findtext("description") or "").strip()[:300],
                     "age": age})
        if len(news) >= limit:
            break
    return news


def get_stock_news(symbols: list[str] | None = None) -> dict:
    """Headlines for the given tickers, or for the biggest movers in the watchlist today."""
    if symbols:
        symbols = [s.upper().strip() for s in symbols]
        _note_asked(symbols)
        per_stock = 4
    else:
        quotes = [q for q in get_stock_quotes().get("quotes", []) if "error" not in q]
        quotes.sort(key=lambda q: abs(q["change_percent"]), reverse=True)
        symbols = [q["symbol"] for q in quotes[:4]]
        per_stock = 2
        if not symbols:
            return {"error": "No watchlist prices available to pick stocks from."}
    result = {}
    for s in symbols[:6]:
        try:
            result[s] = stock_news(s, per_stock)
        except Exception as err:
            result[s] = {"error": f"no news ({type(err).__name__})"}
    return {"news": result}


# ---------------- Alarms and timers ----------------

ALARMS_FILE = DATA / "alarms.json"


def _alarms() -> dict:
    return _load(ALARMS_FILE, {"alarms": [], "timers": [], "last_fired": ""})


def _new_id() -> str:
    return format(int(time.time() * 1000) % 10**9, "x")


def _clock_text(hhmm: str) -> str:
    h, m = map(int, hhmm.split(":"))
    return f"{(h % 12) or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"


def _parse_time(when: str) -> str:
    """'7', '7:30', '07:30', '19:05', '7:30 pm', '7pm' -> 'HH:MM' (24 hour)."""
    text = when.strip().lower().replace(".", "")
    pm, am = text.endswith("pm"), text.endswith("am")
    text = text.removesuffix("pm").removesuffix("am").strip()
    h, _, m = text.partition(":")
    h, m = int(h), int(m or 0)
    if pm and h < 12:
        h += 12
    if am and h == 12:
        h = 0
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(f"Not a valid time: {when}")
    return f"{h:02d}:{m:02d}"


def set_alarm(time_24h: str, label: str = "", repeat: str = "once") -> dict:
    hhmm = _parse_time(time_24h)
    with _lock:
        a = _alarms()
        a["alarms"] = [x for x in a["alarms"] if x["time"] != hhmm]   # one alarm per time
        a["alarms"].append({"id": _new_id(), "time": hhmm, "label": label.strip(),
                            "repeat": "daily" if repeat == "daily" else "once"})
        a["alarms"].sort(key=lambda x: x["time"])
        _save(ALARMS_FILE, a)
    return {"alarm_set": _clock_text(hhmm), "repeat": repeat, "label": label}


def set_timer(minutes: float = 0, seconds: float = 0, label: str = "") -> dict:
    total = int(round(float(minutes or 0) * 60 + float(seconds or 0)))
    if total <= 0:
        return {"error": "The timer needs a length, like 5 minutes."}
    with _lock:
        a = _alarms()
        a["timers"].append({"id": _new_id(), "ends_at": time.time() + total, "seconds": total, "label": label.strip()})
        _save(ALARMS_FILE, a)
    return {"timer_set_for_seconds": total, "label": label}


def list_alarms() -> dict:
    a, now = _alarms(), time.time()
    return {
        "alarms": [{"time": _clock_text(x["time"]), "repeat": x["repeat"], "label": x["label"]} for x in a["alarms"]],
        "timers": [{"label": t["label"], "seconds_left": max(0, int(t["ends_at"] - now))} for t in a["timers"]],
    }


def next_timer() -> dict | None:
    """The running timer that ends soonest, for the countdown on Nova's face."""
    running = [t for t in _alarms()["timers"] if t["ends_at"] > time.time()]
    return min(running, key=lambda t: t["ends_at"]) if running else None


def countdown_text(seconds: int) -> str:
    """90 -> '1:30', 3700 -> '1:01:40'"""
    h, m, s = seconds // 3600, seconds // 60 % 60, seconds % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def delete_alarm(which: str = "") -> dict:
    """Delete alarms or timers by id, time ('7:00', '7am') or label. 'all' clears everything."""
    which = which.strip().lower()
    try:
        hhmm = _parse_time(which)
    except (ValueError, TypeError):
        hhmm = None
    with _lock:
        a = _alarms()
        before = len(a["alarms"]) + len(a["timers"])

        def keep(x):
            if which in ("all", "everything"):
                return False
            return not (x["id"] == which or (hhmm and x.get("time") == hhmm)
                        or (which and which in x.get("label", "").lower())
                        or (which in ("timer", "timers", "the timer") and "ends_at" in x))
        a["alarms"] = [x for x in a["alarms"] if keep(x)]
        a["timers"] = [x for x in a["timers"] if keep(x)]
        _save(ALARMS_FILE, a)
        removed = before - len(a["alarms"]) - len(a["timers"])
    return {"removed": removed} if removed else {"error": f"Nothing matched '{which}'", **list_alarms()}


def alarms_due() -> list[dict]:
    """Called every second by the screen. Returns alarms/timers that should ring now (each only once)."""
    now = time.time()
    minute = time.strftime("%Y-%m-%d %H:%M")
    due = []
    with _lock:
        a = _alarms()
        changed = False
        for t in [t for t in a["timers"] if t["ends_at"] <= now]:
            due.append({"kind": "timer", "label": t["label"] or "Timer", "text": "Time's up!"})
            a["timers"].remove(t)
            changed = True
        if a.get("last_fired") != minute:
            for x in [x for x in a["alarms"] if x["time"] == minute[-5:]]:
                due.append({"kind": "alarm", "label": x["label"] or "Alarm", "text": _clock_text(x["time"])})
                if x["repeat"] == "once":
                    a["alarms"].remove(x)
                a["last_fired"] = minute
                changed = True
        if changed:
            _save(ALARMS_FILE, a)
    return due


# ---------------- Memory: things Nova remembers about you ----------------

MEMORY_FILE = DATA / "memory.json"
MAX_MEMORIES = 150


def memories() -> list[dict]:
    return _load(MEMORY_FILE, [])


def remember(fact: str) -> dict:
    fact = fact.strip()[:200]
    with _lock:
        facts = [m for m in memories() if m["fact"].lower() != fact.lower()]
        facts.append({"fact": fact, "added": time.strftime("%Y-%m-%d")})
        facts = facts[-MAX_MEMORIES:]   # keep the newest ones
        _save(MEMORY_FILE, facts)
    return {"remembered": fact, "total_memories": len(facts)}


def forget(fact: str) -> dict:
    want = fact.lower().strip()
    with _lock:
        facts = memories()
        if want in ("all", "everything"):
            kept = []
        else:
            kept = [m for m in facts if want not in m["fact"].lower()]
        _save(MEMORY_FILE, kept)
        # the recent chat is saved too, so take it out of there as well
        turns = recent_chat()
        kept_turns = [] if want in ("all", "everything") else [
            t for t in turns if want not in f"{t['user']} {t['nova']}".lower()]
        _save(CHAT_FILE, kept_turns)
        # and out of the talking style notes, plus the chat waiting to be learned from
        s = style()
        old_traits = s["traits"]
        if want in ("all", "everything"):
            s["traits"], s["to_learn"] = [], []
        else:
            s["traits"] = [t for t in old_traits if want not in t.lower()]
            s["to_learn"] = [t for t in s["to_learn"] if want not in f"{t['user']} {t['nova']}".lower()]
        _save(STYLE_FILE, s)
    removed = (len(facts) - len(kept) + len(turns) - len(kept_turns) + len(old_traits) - len(s["traits"]))
    return {"forgotten": removed} if removed else {"error": f"No memory matching '{fact}'",
                                                   "memories": [m["fact"] for m in facts]}


def memory_text() -> str:
    facts = memories()
    if not facts:
        return "You don't know anything about the user yet."
    return "\n".join(f"- {m['fact']} (since {m['added']})" for m in facts)


# ---------------- Recent chat: the last things you and Nova said ----------------
# OpenAI forgets the conversation when the connection closes (after an hour at most, or when Nova
# restarts), so the Pi keeps the last few exchanges and hands them back on the next connection.

CHAT_FILE = DATA / "recent_chat.json"
MAX_TURNS = 20         # one turn = what you said plus Nova's answer
MAX_TURN_CHARS = 500   # per side, so one long answer doesn't make every connection expensive


def recent_chat() -> list[dict]:
    return _load(CHAT_FILE, [])


def save_turn(user: str, nova: str) -> None:
    user, nova = user.strip()[:MAX_TURN_CHARS], nova.strip()[:MAX_TURN_CHARS]
    if not (user or nova):
        return
    with _lock:
        turns = recent_chat() + [{"at": time.strftime("%Y-%m-%d %H:%M"), "user": user, "nova": nova}]
        _save(CHAT_FILE, turns[-MAX_TURNS:])
        s = style()
        if user and s["on"]:
            s["to_learn"] = (s["to_learn"] + [{"user": user, "nova": nova}])[-MAX_TO_LEARN:]
            _save(STYLE_FILE, s)


def recent_chat_text() -> str:
    turns = recent_chat()
    if not turns:
        return "Nothing yet."
    lines = []
    for t in turns:
        lines.append(f"[{t['at']}] User: {t['user'] or '(not transcribed)'}")
        if t["nova"]:
            lines.append(f"[{t['at']}] You: {t['nova']}")
    return "\n".join(lines)


# ---------------- Talking style: how you talk, so Nova can match it ----------------
# style.py turns the chat in "to_learn" into "traits", a short list of notes like
# "Jokes by exaggerating". Nova gets the list with its instructions.

STYLE_FILE = DATA / "style.json"
MAX_TRAITS = 12
MAX_TRAIT_CHARS = 200
MAX_TO_LEARN = 40


def style() -> dict:
    return {"on": True, "traits": [], "to_learn": [], **_load(STYLE_FILE, {})}


def save_traits(traits: list[str], before: dict, used_chat: bool = True) -> bool:
    """Save new notes made from `before` (what style() returned then).

    Returns False and saves nothing if the notes or that chat were erased in the meantime,
    so "forget that" can't be undone by an update that was already running.
    """
    with _lock:
        s = style()
        used = before["to_learn"] if used_chat else []
        if not s["on"] or s["traits"] != before["traits"] or any(t not in s["to_learn"] for t in used):
            return False
        s["traits"] = [t.strip()[:MAX_TRAIT_CHARS] for t in traits if t.strip()][:MAX_TRAITS]
        s["to_learn"] = [t for t in s["to_learn"] if t not in used]
        _save(STYLE_FILE, s)
    return True


def talking_style(action: str) -> dict:
    """on, off, or reset (erase the notes and start learning again)."""
    if action not in ("on", "off", "reset"):
        return {"error": "action must be on, off or reset"}
    with _lock:
        s = style()
        if action == "reset":
            s["traits"], s["to_learn"] = [], []
        else:
            s["on"] = action == "on"
            if not s["on"]:
                s["to_learn"] = []
        _save(STYLE_FILE, s)
    return {"learning_style": s["on"], "notes_kept": len(s["traits"])}


def style_text() -> str:
    s = style()
    if not s["on"]:
        return "The user turned this off. Use your own style."
    if not s["traits"]:
        return "Nothing yet. Use your own style, and pick up on how they talk in this conversation."
    return "\n".join(f"- {t}" for t in s["traits"])
