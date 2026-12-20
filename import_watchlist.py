"""Load stock tickers into Nova's watchlist.

    python import_watchlist.py quotes.csv          # a CSV exported from Yahoo Finance (uses the Symbol column)
    python import_watchlist.py NVDA AAPL TSLA      # or just type the tickers
"""
import csv
import sys
from pathlib import Path

import apps

if len(sys.argv) < 2:
    sys.exit(__doc__)

tickers = []
for arg in sys.argv[1:]:
    if arg.lower().endswith(".csv") and Path(arg).exists():
        with open(arg, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                symbol = (row.get("Symbol") or row.get("symbol") or "").strip()
                if symbol:
                    tickers.append(symbol)
    else:
        tickers.append(arg)

for t in dict.fromkeys(t.upper() for t in tickers):   # skip duplicates, keep order
    apps.watchlist_add(t)
print("Watchlist:", ", ".join(apps.watchlist()["tickers"]))
