"""Control a Hatch Restore / Rest light (bhav's reading light) by voice.

Hatch has no official API for other devices, so this uses the unofficial
hatch-rest-api library (the same one the Home Assistant Hatch add-on uses).
It logs in with your Hatch app email and password, which live only in the
Pi's .env file:

    HATCH_EMAIL=you@example.com
    HATCH_PASSWORD=your-hatch-password
    HATCH_DEVICE=Reading light     # optional: the device name in the Hatch app

Each command logs in, changes the light, and disconnects, so it takes a few
seconds. If Hatch changes their servers this can stop working until the
library is updated (pip install -U hatch-rest-api).

Test it by itself:  python hatch_light.py on 60    /   python hatch_light.py off
"""

import asyncio
import json
import os
import sys
import time

from dotenv import load_dotenv

load_dotenv()

# Named colors Nova understands: (red, green, blue, white)
COLORS = {
    "warm": (255, 160, 70, 0), "warm white": (255, 160, 70, 0), "reading": (255, 160, 70, 0),
    "white": (255, 255, 255, 0), "cool white": (200, 220, 255, 0),
    "red": (255, 0, 0, 0), "orange": (255, 90, 0, 0), "yellow": (255, 200, 0, 0),
    "green": (0, 255, 0, 0), "blue": (0, 60, 255, 0), "purple": (140, 0, 255, 0),
    "pink": (255, 60, 150, 0), "teal": (0, 200, 180, 0),
}
DEFAULT_BRIGHTNESS = 60


def _pick_device(devices):
    """Use HATCH_DEVICE if set, else the first device with a light."""
    wanted = os.getenv("HATCH_DEVICE", "").strip().lower()
    lights = [d for d in devices if hasattr(d, "set_color")]
    if wanted:
        for d in lights:
            if wanted in (d.device_name or "").lower():
                return d
    if not lights:
        raise RuntimeError("No Hatch device with a light was found on your account")
    return lights[0]


async def _control(action: str, brightness: int | None, color: str | None) -> dict:
    from hatch_rest_api import get_rest_devices  # imported here so Nova still runs without it

    email, password = os.getenv("HATCH_EMAIL"), os.getenv("HATCH_PASSWORD")
    if not email or not password:
        return {"error": "Hatch login is not set up. Add HATCH_EMAIL and HATCH_PASSWORD to the .env file."}

    api, mqtt_connection, devices, _ = await get_rest_devices(email=email, password=password)
    try:
        device = _pick_device(devices)
        await asyncio.sleep(2)  # let the current state arrive
        name = device.device_name

        if action == "off":
            await asyncio.to_thread(device.turn_light_off)
            result = {"ok": True, "device": name, "light": "off"}
        elif action == "status":
            result = {"device": name, "light": "on" if device.is_light_on else "off",
                      "brightness": getattr(device, "brightness", None)}
        else:  # on / brightness / color
            if color and color.lower() in COLORS:
                rgbw = COLORS[color.lower()]
            elif device.is_light_on and not color:  # keep the color it already has
                rgbw = (device.red, device.green, device.blue, getattr(device, "white", 0))
            else:
                rgbw = COLORS["warm"]
            if brightness is None:
                brightness = device.brightness if device.is_light_on and device.brightness else DEFAULT_BRIGHTNESS
            brightness = max(1, min(100, int(brightness)))
            await asyncio.to_thread(device.set_color, *rgbw[:3], white=rgbw[3], brightness=brightness)
            result = {"ok": True, "device": name, "light": "on", "brightness": brightness,
                      "color": color or "same as before"}
        await asyncio.sleep(1)  # give the command time to reach the Hatch
        return result
    finally:
        for d in devices:
            try:
                await asyncio.to_thread(d.unsubscribe)
            except Exception:
                pass
        try:
            await asyncio.to_thread(lambda: mqtt_connection.disconnect().result(10))
        except Exception:
            pass
        await api.cleanup_client_session()


def reading_light(action: str = "on", brightness: int | None = None, color: str | None = None) -> dict:
    """Voice tool: turn the Hatch light on/off, set brightness (1-100) or color."""
    action = (action or "on").lower()
    if action not in ("on", "off", "status"):
        action = "on"
    started = time.time()
    try:
        result = asyncio.run(asyncio.wait_for(_control(action, brightness, color), timeout=40))
    except ImportError:
        return {"error": "The Hatch library isn't installed. Run: pip install hatch-rest-api"}
    except TimeoutError:
        return {"error": "The Hatch didn't answer in time. Is it plugged in and on Wi-Fi?"}
    except Exception as err:
        if type(err).__name__ == "AuthError":
            return {"error": "Hatch rejected the login. Check HATCH_EMAIL and HATCH_PASSWORD in .env."}
        return {"error": f"Couldn't reach the Hatch ({type(err).__name__}: {err})"}
    result["seconds"] = round(time.time() - started, 1)
    return result


if __name__ == "__main__":
    args = sys.argv[1:] or ["status"]
    level = int(args[1]) if len(args) > 1 and args[1].isdigit() else None
    color = " ".join(a for a in args[1:] if not a.isdigit()) or None
    print(json.dumps(reading_light(args[0], level, color), indent=2))
