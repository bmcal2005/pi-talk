"""Live-information tools Nova can use: weather, date/time, and web search.

The voice model has no internet by itself. When you ask about something live, it calls
one of these functions, the Pi fetches the real answer, and Nova speaks it.
"""
import json
import os
import time
import urllib.parse
import urllib.request

import apps
import claude_code
import hatch_light
import music

from dotenv import load_dotenv

load_dotenv()

CITY = os.getenv("NOVA_CITY", "Folsom, California")        # Nova's home town
SEARCH_MODEL = os.getenv("NOVA_SEARCH_MODEL", "gpt-5.4-mini")  # used only for web searches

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


def find_place(city: str) -> dict:
    """'Folsom, California' -> look up 'Folsom', then prefer the match in California."""
    name, _, region = (part.strip() for part in city.partition(","))
    q = urllib.parse.urlencode({"name": name, "count": 10})
    found = get_json(f"https://geocoding-api.open-meteo.com/v1/search?{q}").get("results")
    if not found:
        raise ValueError(f"City not found: {city}")
    region = region.lower()
    matches = [p for p in found if region and region in
               (p.get("admin1", "") + " " + p.get("country", "")).lower()]
    return (matches or found)[0]


def fetch_forecast(city: str, days: int = 1) -> tuple[dict, dict]:
    place = find_place(city)
    q = urllib.parse.urlencode({
        "latitude": place["latitude"], "longitude": place["longitude"],
        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m",
        "daily": "temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max",
        "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
        "timezone": "auto", "forecast_days": days,
    })
    return place, get_json(f"https://api.open-meteo.com/v1/forecast?{q}")


def fetch_weather(city: str = CITY) -> dict:
    """Current weather and today's high/low, for the home screen."""
    place, data = fetch_forecast(city)
    return {
        "city": place["name"],
        "temp": round(data["current"]["temperature_2m"]),
        "words": WEATHER_WORDS.get(data["current"]["weather_code"], ""),
        "high": round(data["daily"]["temperature_2m_max"][0]),
        "low": round(data["daily"]["temperature_2m_min"][0]),
    }


# ---------------- the tools Nova can call ----------------

def get_weather(city: str = "") -> dict:
    place, data = fetch_forecast(city or CITY, days=3)
    now, daily = data["current"], data["daily"]
    return {
        "place": ", ".join(p for p in (place.get("name"), place.get("admin1"), place.get("country")) if p),
        "now": {
            "temp_f": round(now["temperature_2m"]),
            "feels_like_f": round(now["apparent_temperature"]),
            "conditions": WEATHER_WORDS.get(now["weather_code"], "unknown"),
            "wind_mph": round(now["wind_speed_10m"]),
            "humidity_percent": now["relative_humidity_2m"],
        },
        "next_days": [
            {
                "date": daily["time"][i],
                "high_f": round(daily["temperature_2m_max"][i]),
                "low_f": round(daily["temperature_2m_min"][i]),
                "conditions": WEATHER_WORDS.get(daily["weather_code"][i], "unknown"),
                "chance_of_rain_percent": daily["precipitation_probability_max"][i],
            }
            for i in range(len(daily["time"]))
        ],
    }


def get_time() -> dict:
    return {
        "local_time": time.strftime("%I:%M %p").lstrip("0"),
        "date": time.strftime("%A, %B %d, %Y"),
        "timezone": time.strftime("%Z"),
        "home_city": CITY,
    }


def web_search(query: str) -> dict:
    """Search the web through OpenAI's web search tool and return a short summary with sources."""
    from openai import OpenAI
    name, _, region = (part.strip() for part in CITY.partition(","))
    result = OpenAI().responses.create(
        model=SEARCH_MODEL,
        tools=[{
            "type": "web_search",
            "search_context_size": "low",
            "user_location": {"type": "approximate", "city": name, "region": region, "country": "US"},
        }],
        input=f"{query}\n\nToday is {time.strftime('%A, %B %d, %Y')}. Answer in 2-4 plain sentences "
              f"with the key facts and numbers, for reading out loud. Mention the source names.",
    )
    return {"summary": result.output_text}


TOOLS = [
    {
        "type": "function",
        "name": "get_weather",
        "description": "Live weather right now plus a 3-day forecast. Use for any weather, temperature, rain or "
                       f"what-to-wear question. Leave city empty for the user's home town ({CITY}).",
        "parameters": {
            "type": "object",
            "properties": {"city": {"type": "string", "description": "City, optionally with state, e.g. 'Austin, Texas'."}},
        },
    },
    {
        "type": "function",
        "name": "get_time",
        "description": "The current local date, time and day of the week.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "web_search",
        "description": "Search the internet when the answer depends on current facts: news, sports scores, stock news, "
                       "store hours, events, places nearby, or a fact you aren't sure about. Not for opinions, "
                       "advice or personal chat.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "What to search for, in plain words."}},
            "required": ["query"],
        },
    },
]

def _item_tool(name, description, arg="item", arg_description="The to-do item, in a few words."):
    return {"type": "function", "name": name, "description": description,
            "parameters": {"type": "object", "properties": {arg: {"type": "string", "description": arg_description}},
                           "required": [arg]}}


TICKER = "Stock ticker symbol, e.g. NVDA. Convert company names to tickers yourself."
TOOLS += [
    {"type": "function", "name": "get_todo_list", "description": "Read the user's to-do list.",
     "parameters": {"type": "object", "properties": {}}},
    _item_tool("todo_add", "Add an item to the user's to-do list."),
    _item_tool("todo_complete", "Mark a to-do item as done (checked off)."),
    _item_tool("todo_remove", "Delete an item from the to-do list completely."),
    {"type": "function", "name": "todo_clear_done", "description": "Remove all checked-off items from the to-do list.",
     "parameters": {"type": "object", "properties": {}}},
    {"type": "function", "name": "get_stock_quotes",
     "description": "Live stock prices and today's % change. Leave symbols empty for the user's whole watchlist "
                    "('how are my stocks doing'). Also returns the stocks the user asks about most.",
     "parameters": {"type": "object", "properties": {
         "symbols": {"type": "array", "items": {"type": "string"}, "description": TICKER}}}},
    {"type": "function", "name": "get_stock_news",
     "description": "Latest news headlines for stocks. Leave symbols empty for news on the biggest movers in the "
                    "user's watchlist today ('any news on my stocks'). Summarize the important bits, don't read every headline.",
     "parameters": {"type": "object", "properties": {
         "symbols": {"type": "array", "items": {"type": "string"}, "description": TICKER}}}},
    {"type": "function", "name": "set_alarm",
     "description": "Set an alarm on the Nova Pod. Give the time in 24-hour HH:MM (7 am = 07:00, 7:30 pm = 19:30).",
     "parameters": {"type": "object", "properties": {
         "time_24h": {"type": "string", "description": "HH:MM, 24-hour."},
         "label": {"type": "string", "description": "Optional name, e.g. 'gym'."},
         "repeat": {"type": "string", "enum": ["once", "daily"]}}, "required": ["time_24h"]}},
    {"type": "function", "name": "set_timer", "description": "Start a countdown timer. Use this whenever the user gives a length of time, even if "
     "they call it an alarm ('set an alarm for 25 minutes', 'study timer'). Your face shows the time left.",
     "parameters": {"type": "object", "properties": {
         "minutes": {"type": "number"}, "seconds": {"type": "number"},
         "label": {"type": "string", "description": "Optional name, e.g. 'pizza'."}}}},
    {"type": "function", "name": "list_alarms", "description": "List alarms and running timers (with time left).",
     "parameters": {"type": "object", "properties": {}}},
    _item_tool("delete_alarm", "Cancel alarms or timers.", "which",
               "A time like '7:00', a label, 'timer' for timers, or 'all'."),
    _item_tool("remember", "Save a lasting fact about the user to long-term memory (name, school, likes, routines, "
               "people in their life, opinions, goals, why they care about something, preferences for how you talk). Use it whenever they share something worth "
               "remembering, or say 'remember...'. Don't save one-off requests.", "fact",
               "The fact, short, in third person, e.g. 'Bhav's favorite team is the Warriors'."),
    _item_tool("forget", "Delete memories that match some words, or 'all' to wipe them.", "fact",
               "Words from the memory to delete, or 'all'."),
    {"type": "function", "name": "talking_style",
     "description": "Control how you match the way the user talks. off: they want you to stop copying their style. "
                    "on: start again. reset: erase what you learned about how they talk and start over. For a tweak "
                    "like 'be less sarcastic', use remember instead.",
     "parameters": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["on", "off", "reset"]}}, "required": ["action"]}},
    _item_tool("watchlist_add", "Add a stock to the user's watchlist.", "symbol", TICKER),
    _item_tool("watchlist_remove", "Remove a stock from the user's watchlist.", "symbol", TICKER),
    {"type": "function", "name": "reading_light",
     "description": "Control the user's Hatch light (their reading light): turn it on or off, change brightness or "
                    "color, or check if it's on. Brighter/dimmer means change brightness by about 20. Takes a few "
                    "seconds, so say something short like 'One sec' first.",
     "parameters": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["on", "off", "status"]},
         "brightness": {"type": "integer", "description": "1 to 100 percent. Leave out to keep the current level."},
         "color": {"type": "string", "enum": sorted(hatch_light.COLORS),
                   "description": "Leave out to keep the current color (warm white if it was off)."}},
         "required": ["action"]}},
    {"type": "function", "name": "ask_claude_code",
     "description": "Hand a coding job to Claude Code on the user's GitHub repos (fix, add, change, explain code, "
                    "update a README, make commits...). It runs in the background for a few minutes, then pushes "
                    "to GitHub (main by default). Any of the user's GitHub repos works. Repeat the user's request clearly as the task. Tell the user "
                    "it started and that you'll chime when it's done.",
     "parameters": {"type": "object", "properties": {
         "task": {"type": "string", "description": "What Claude should do, in full sentences."},
         "repo": {"type": "string", "description": "Repo name if the user said one, e.g. 'pi-talk'."},
         "continue_previous": {"type": "boolean", "description": "True when the user wants to keep adding to "
                               "an earlier job ('same one as yesterday'): reuses that job's repo and branch. Call "
                               "claude_code_status first if you need to know which repo that was."},
         "confirmed": {"type": "boolean", "description": "Leave false the first time: the tool then asks you "
                       "to read the job back. Set true only on the second call, after the user said yes."}},
         "required": ["task"]}},
    {"type": "function", "name": "play_music",
     "description": "Play music on the speaker from YouTube Music: a song, artist, album or vibe ('lofi beats'). "
                    "After that song it keeps playing similar songs. Keep your reply very short.",
     "parameters": {"type": "object", "properties": {
         "query": {"type": "string", "description": "What to search, e.g. 'Blinding Lights The Weeknd'."}},
         "required": ["query"]}},
    {"type": "function", "name": "music_control",
     "description": "Control the music: pause, resume, stop, next, previous, louder, quieter, or now_playing "
                    "(what song is this).",
     "parameters": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["pause", "resume", "stop", "next", "previous", "louder",
                                                 "quieter", "now_playing"]}}, "required": ["action"]}},
    {"type": "function", "name": "claude_code_status",
     "description": "What the latest Claude Code job is doing or what it did (its answer, branch, commits).",
     "parameters": {"type": "object", "properties": {}}},
]

FUNCTIONS = {"get_weather": get_weather, "get_time": get_time, "web_search": web_search,
             "get_todo_list": apps.get_todo_list, "todo_add": apps.todo_add, "todo_complete": apps.todo_complete,
             "todo_remove": apps.todo_remove, "todo_clear_done": apps.todo_clear_done,
             "get_stock_quotes": apps.get_stock_quotes, "get_stock_news": apps.get_stock_news, "watchlist_add": apps.watchlist_add,
             "watchlist_remove": apps.watchlist_remove,
             "set_alarm": apps.set_alarm, "set_timer": apps.set_timer, "list_alarms": apps.list_alarms,
             "delete_alarm": apps.delete_alarm, "remember": apps.remember, "forget": apps.forget,
             "talking_style": apps.talking_style,
             "reading_light": hatch_light.reading_light,
             "ask_claude_code": claude_code.ask_claude_code, "claude_code_status": claude_code.claude_code_status,
             "play_music": music.play_music, "music_control": music.music_control}


def run_tool(name: str, arguments: str) -> str:
    """Run one tool call from the model and return the result as JSON text."""
    try:
        args = json.loads(arguments or "{}")
        result = FUNCTIONS[name](**args)
    except Exception as err:  # tell the model what went wrong so it can say so out loud
        result = {"error": f"{type(err).__name__}: {err}"}
    return json.dumps(result)
