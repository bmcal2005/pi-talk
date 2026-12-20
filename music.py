"""Play YouTube Music on Nova's speakers ("Habibi, play Blinding Lights").

YouTube Music has no official API, so this uses two unofficial tools:
  - ytmusicapi finds songs (no login needed)
  - yt-dlp gets the audio, and mpv plays it
After the song you asked for, Nova keeps going with YouTube Music's "radio" of
similar songs, like the app does. Music gets quiet while Nova is listening or
talking, then comes back.

Setup on the Pi:  sudo apt install -y mpv   and   pip install ytmusicapi "yt-dlp[default]"
plus deno (yt-dlp needs it for YouTube):  curl -fsSL https://deno.land/install.sh | sh

Test it by itself:  python music.py play blinding lights     (Ctrl+C stops it)
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

VOLUME = int(os.getenv("NOVA_MUSIC_VOLUME", "35"))   # 0-100, mpv's volume
DUCK_VOLUME = 8                                      # while Nova listens or talks
SOCKET = "/tmp/nova-mpv.sock"
# Where mpv plays: by default the same ALSA "default" output Nova's voice uses (the HDMI speakers).
# Set NOVA_MUSIC_AO=auto to let mpv choose.
_ao = os.getenv("NOVA_MUSIC_AO", "alsa")
AUDIO_OUT = [] if _ao == "auto" else ["--ao=alsa", "--audio-device=alsa/default"] if _ao == "alsa" else [f"--ao={_ao}"]
# deno installs into ~/.deno/bin, which the autostart PATH may not include
os.environ["PATH"] = f"{Path.home() / '.deno' / 'bin'}:{os.environ.get('PATH', '')}"

_lock = threading.Lock()
_state = {"queue": [], "index": 0, "proc": None, "paused": False, "volume": VOLUME, "ducked": False,
          "generation": 0}


# ---------- finding songs ----------

def _ytmusic():
    from ytmusicapi import YTMusic
    return YTMusic()


def _artists(item) -> str:
    return ", ".join(a["name"] for a in item.get("artists") or [] if a.get("name"))


def _search(query: str) -> list[dict]:
    """The best matching song plus a radio of similar songs after it."""
    yt = _ytmusic()
    results = yt.search(query, filter="songs", limit=5)
    if not results:
        results = yt.search(query, filter="videos", limit=5)
    results = [r for r in results if r.get("videoId")]
    if not results:
        return []
    first = results[0]
    queue = [{"id": first["videoId"], "title": first.get("title", "?"), "artist": _artists(first)}]
    try:
        radio = yt.get_watch_playlist(videoId=first["videoId"], limit=25, radio=True)
        for t in radio.get("tracks", [])[1:]:
            if t.get("videoId"):
                queue.append({"id": t["videoId"], "title": t.get("title", "?"), "artist": _artists(t)})
    except Exception:
        pass   # no radio: just play the one song
    return queue


def _stream_url(video_id: str) -> str:
    import yt_dlp
    opts = {"format": "bestaudio/best", "quiet": True, "no_warnings": True, "noplaylist": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"https://music.youtube.com/watch?v={video_id}", download=False)
    return info["url"]


# ---------- the player ----------

def _mpv(command: list) -> None:
    """Send one command to the running mpv, if any."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(1)
            s.connect(SOCKET)
            s.sendall((json.dumps({"command": command}) + "\n").encode())
    except OSError:
        pass


def _current_volume() -> int:
    return DUCK_VOLUME if _state["ducked"] else _state["volume"]


def _player(generation: int, first_url: str | None = None) -> None:
    """Play the queue one song at a time until it ends, or a newer play() replaces us."""
    while True:
        with _lock:
            if generation != _state["generation"] or _state["index"] >= len(_state["queue"]):
                if generation == _state["generation"]:
                    _state["proc"] = None
                return
            song = _state["queue"][_state["index"]]
        try:
            url, first_url = first_url or _stream_url(song["id"]), None
        except Exception as err:
            print(f"Music: couldn't get {song['title']}: {err}", flush=True)
            with _lock:
                _state["index"] += 1
            continue
        proc = subprocess.Popen(
            ["mpv", "--no-video", "--no-terminal", "--msg-level=all=error", f"--input-ipc-server={SOCKET}",
             f"--volume={_current_volume()}", *AUDIO_OUT, url],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        with _lock:
            if generation != _state["generation"]:
                proc.terminate()
                return
            _state["proc"], _state["paused"] = proc, False
        _, err = proc.communicate()
        if proc.returncode not in (0, -15) and err:
            print(f"Music: mpv problem: {err.strip()[-300:]}", flush=True)
        with _lock:
            if generation != _state["generation"]:
                return
            _state["index"] += 1


def _stop_locked() -> None:
    _state["generation"] += 1
    if _state["proc"] and _state["proc"].poll() is None:
        _state["proc"].terminate()
    _state["proc"] = None


def play_music(query: str) -> dict:
    """Voice tool: search YouTube Music and start playing."""
    if not shutil.which("mpv"):
        return {"error": "mpv isn't installed on the Pi. Run: sudo apt install -y mpv"}
    try:
        queue = _search(query)
    except ImportError:
        return {"error": 'Music isn\'t set up. Run: pip install ytmusicapi "yt-dlp[default]"'}
    if not queue:
        return {"error": f"I couldn't find '{query}' on YouTube Music."}
    try:
        first_url = _stream_url(queue[0]["id"])
    except Exception as err:
        print(f"Music: couldn't get {queue[0]['title']}: {err}", flush=True)
        return {"error": f"Found {queue[0]['title']} but couldn't load the audio ({str(err)[:150]})"}
    with _lock:
        _stop_locked()
        _state.update(queue=queue, index=0, paused=False)
        generation = _state["generation"]
    threading.Thread(target=_player, args=(generation, first_url), daemon=True).start()
    first = queue[0]
    return {"playing": first["title"], "artist": first["artist"], "songs_after": len(queue) - 1}


def music_control(action: str) -> dict:
    """Voice tool: pause, resume, stop, next, previous, louder, quieter, now_playing."""
    with _lock:
        playing = _state["proc"] is not None and _state["proc"].poll() is None
        queue, index = _state["queue"], _state["index"]
        if action == "now_playing":
            if not queue or index >= len(queue):
                return {"playing": None}
            song = queue[index]
            nxt = queue[index + 1]["title"] if index + 1 < len(queue) else None
            return {"playing": song["title"], "artist": song["artist"], "paused": _state["paused"], "next": nxt}
        if action == "stop":
            _stop_locked()
            _state["queue"] = []
            return {"ok": True, "music": "stopped"}
        if action in ("pause", "resume"):
            _state["paused"] = action == "pause"
            _mpv(["set_property", "pause", _state["paused"]])
            return {"ok": playing, "music": "paused" if _state["paused"] else "playing"}
        if action in ("next", "previous"):
            if not queue:
                return {"error": "Nothing is playing."}
            new = index + (1 if action == "next" else -1)
            if not 0 <= new < len(queue):
                return {"error": "No more songs that way."}
            _stop_locked()
            _state["index"], generation = new, _state["generation"]
            threading.Thread(target=_player, args=(generation,), daemon=True).start()
            return {"playing": queue[new]["title"], "artist": queue[new]["artist"]}
        if action in ("louder", "quieter"):
            step = 10 if action == "louder" else -10
            _state["volume"] = max(5, min(100, _state["volume"] + step))
            if not _state["ducked"]:
                _mpv(["set_property", "volume", _state["volume"]])
            return {"ok": True, "music_volume": _state["volume"]}
    return {"error": f"Unknown action {action}"}


def status() -> dict | None:
    """For the screen: the song playing now, or None."""
    with _lock:
        if not _state["queue"] or _state["index"] >= len(_state["queue"]):
            return None
        song = _state["queue"][_state["index"]]
        return {"title": song["title"], "artist": song["artist"], "paused": _state["paused"]}


def duck(on: bool) -> None:
    """Make music quiet while Nova listens/talks (on=True), then bring it back."""
    with _lock:
        if _state["ducked"] == on:
            return
        _state["ducked"] = on
    _mpv(["set_property", "volume", _current_volume()])


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "play":
        print(play_music(" ".join(sys.argv[2:])))
        try:
            while True:
                time.sleep(5)
                print(music_control("now_playing"))
        except KeyboardInterrupt:
            music_control("stop")
    else:
        print(__doc__)
