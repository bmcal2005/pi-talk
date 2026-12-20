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
