"""Nova's own To-do list and stock watchlist, saved as small JSON files in data/.

Both the screen (the To-do and Stocks circles) and Nova's voice use these functions,
so "add milk to my list" shows up on screen right away.
"""
import json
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
