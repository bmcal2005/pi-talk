# Nova Pod (Pi-Talk)

A smart speaker I'm building from scratch: a 3D-printed sphere with a round touchscreen, a Raspberry Pi 4 inside, and a voice assistant you can actually have a conversation with. Say "hey Jarvis", ask something, and Nova answers out loud.

<p align="center">
  <img src="docs/images/home.png" width="420" alt="Nova's round home screen: clock, weather, and circles for Weather, Stocks, Alarm and To-do over a colorful circuit-board drawing">
</p>

Most people who want a desk assistant buy an Alexa or a Google Home. I wanted to build one end to end: the enclosure, the wiring, the touchscreen interface, the conversation software, and a wake word I trained myself.

## What it does

- **Talks.** One OpenAI realtime voice model listens, thinks and speaks over a single connection, so replies start quickly and it remembers what you said earlier in the conversation.
- **Holds a conversation.** Quick questions get a quick answer. If Nova asks you something back, you can reply without the wake word.
- **Looks things up.** Weather, web search, stock prices and stock news.
- **Runs four touchscreen apps.** Weather, Stocks, Alarm (with timers) and To-do. Everything on them also works by voice.
- **Remembers you.** Facts you tell it are saved on the Pi and used in later conversations.
- **Controls things.** YouTube Music, a Hatch bedside light, and Claude Code jobs on your GitHub repos.

<p align="center">
  <img src="docs/images/app-pages.png" width="760" alt="Six app pages: weather, stock list, stock detail, to-do list, alarms, and a ringing alarm with a STOP button">
</p>

*Screenshots are from the real app running with sample data.*

## Status

| Part | State |
| --- | --- |
| Voice, wake word, touchscreen apps | Working on the Pi |
| Memory, Hatch light, Claude Code jobs, start on boot | Working on the Pi |
| YouTube Music | Built; sound on the Pi still to be confirmed |
| Replying to Nova's questions without the wake word | Built; still to be tested on the Pi |
| Custom "Habibi" wake word | Trained and included, off by default |
| Printed shell and final assembly | In progress |

## Hardware

- Raspberry Pi 4B on a 5 V, 3 A USB-C wall charger
- Waveshare 5" round touchscreen, 1080 × 1080
- Two small speakers, driven by the screen's built-in amplifier
- Wireless microphone with a USB receiver
- 3D-printed spherical shell, modeled in SolidWorks

Everything plugs in. The only soldering is the two speakers onto one 4-pin plug. See [Hardware and wiring](docs/hardware.md).

## Quick start

You need the hardware above, Raspberry Pi OS (64-bit, with desktop), and an [OpenAI API key](https://platform.openai.com/api-keys) with some credit. A ChatGPT subscription doesn't include API access.

```bash
sudo apt update && sudo apt install -y git python3-venv alsa-utils
git clone https://github.com/bmcal2005/pi-talk ~/nova
cd ~/nova
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install --no-deps openwakeword==0.6.0
cp .env.example .env
nano .env                # paste your OpenAI key and set NOVA_CITY and NOVA_MIC
./nova.sh start
```

The [setup guide](docs/setup.md) goes through each step with a test after it, including how to find the right `NOVA_MIC` value.

## Documentation

| Guide | What's in it |
| --- | --- |
| [Hardware and wiring](docs/hardware.md) | Parts, connections, speaker pinout, shell and assembly |
| [Setup](docs/setup.md) | From a blank SD card to Nova starting on boot, plus the optional features |
| [Using Nova](docs/usage.md) | What to say, what the sounds and ring colors mean, the touchscreen |
| [Settings](docs/configuration.md) | Every option in `.env` |
| [Wake word](docs/wake-word.md) | Switching to "Habibi", or training your own |
| [How it works](docs/architecture.md) | The code, one voice turn step by step, and how to add a skill |
| [Design notes](docs/design.md) | Why the shell and software ended up this way |
| [Troubleshooting](docs/troubleshooting.md) | Fixes for problems that came up during the build |

## Privacy

The wake word is detected on the Pi, and audio from before it isn't sent anywhere. After the wake word, your recording goes to OpenAI, along with the facts Nova has saved about you. If Nova is waiting for your reply to a question, that recording goes to OpenAI too.

Your to-do list, alarms, watchlist and memories are stored in `data/` on the Pi. Your keys and logins stay in `.env`. Git ignores both.

## Credits

[openWakeWord](https://github.com/dscripka/openWakeWord) for wake word detection, [Kivy](https://kivy.org) for the interface, [Open-Meteo](https://open-meteo.com) for weather, [ytmusicapi](https://github.com/sigma67/ytmusicapi), [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [mpv](https://mpv.io) for music, and [Press Start 2P](https://fonts.google.com/specimen/Press+Start+2P) for the pixel font ([license](assets/OFL-PressStart2P.txt)).

## License

[MIT](LICENSE)
