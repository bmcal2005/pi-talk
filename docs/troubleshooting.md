# Troubleshooting

Look at the log first. It usually names the problem:

```bash
cd ~/nova
./nova.sh log
```

Press Ctrl+C to stop watching. Before running any `python` command below, stop Nova with `./nova.sh stop` so the mic is free, and run `source .venv/bin/activate`.

## Hearing and speaking

| Problem | Try |
| --- | --- |
| "The microphone stopped sending audio" | The mic isn't at the address in `NOVA_MIC`. Run `arecord -l` and use that card number. It can change if you move USB plugs. Also check that the wireless mic is on and charged |
| Low beep, or "Didn't hear a question" | Your voice is below the talking level. Run `python mic_levels.py` and lower `NOVA_SILENCE_RMS` |
| Nova cuts you off | Look at the "Listened for" lines in `./nova.sh log`, which say why it stopped. If it was quiet, raise `NOVA_PAUSE_SECONDS`, or lower `NOVA_SILENCE_RMS` if your voice is close to it. If it was the limit, raise `NOVA_MAX_TALK_SECONDS` |
| Nova keeps listening after you stop | Tap its face, then the clock, to make it answer now. A TV or people talking nearby can still sound like you. If it happens often, raise `NOVA_SILENCE_RMS`. If `./nova.sh log` says "No voice detector", follow the install steps in [setup](setup.md) again |
| It ignores the wake word | Lower `NOVA_WAKE_THRESHOLD` to 0.35. Tap the clock to check that everything else works |
| It wakes up by itself | Raise `NOVA_WAKE_THRESHOLD` to 0.65 |
| It answers itself | Set `NOVA_FOLLOW_UP_SECONDS=0`. If it still happens after Nova asks a question, set `NOVA_REPLY_SECONDS=0` or lower `NOVA_VOLUME` |
| No sound at all | Set the Pi's audio output to HDMI, then run `speaker-test -c2 -t wav`. If that's silent, check the 4-pin plug |
| Too loud or too quiet | Change `NOVA_VOLUME` |
| Thin sound with little bass | One speaker may be reversed. Check the [speaker plug](hardware.md#speaker-plug) |

## OpenAI

| Problem | Try |
| --- | --- |
| "No OPENAI_API_KEY found" | `.env` is missing or has no key. See [setup](setup.md#3-add-your-key-and-basic-settings) |
| "OpenAI rejected the API key" | Copy the key again. It should start with `sk-` |
| "Your OpenAI account has no API credit" | Add credit on OpenAI's site and wait a few minutes. ChatGPT plans don't count |
| "Reconnecting..." once in a while | Normal. OpenAI closes long connections and Nova opens a new one |
| "Reconnecting..." that never ends | The Pi is probably offline. See below |

## The screen

| Problem | Try |
| --- | --- |
| Nova doesn't appear | Run `tail -n 20 nova.log`. Nova needs the Pi's desktop to be running |
| "another Nova still holds the lock" in the log | An old copy is still closing. Wait a few seconds and run `./nova.sh restart` |
| Picture is stretched or off-center | Follow the [Waveshare wiki](https://www.waveshare.com/wiki/5inch_1080x1080_LCD) |
| The picture is sideways or upside down | Set `NOVA_ROTATION` in `.env` to `0`, `90`, `180` or `270`, then run `./nova.sh restart` |
| Touch doesn't work | Check the USB cable between the Pi and the screen's touch port. Some cables only carry power |
| Weather is for the wrong town | Set `NOVA_CITY`, including the state or country |

## Wi-Fi and power

**The Pi seems offline.** It may just be starting slowly, so give it 3 minutes. Then, on the Pi's own desktop, see whether the Wi-Fi icon is connected, or run:

```bash
nmcli device status
sudo nmcli device wifi connect "YOUR NETWORK" --ask
```

**A lightning bolt on the screen, or random restarts.** The Pi isn't getting enough power. Use a 5 V, 3 A charger and a good cable. `vcgencmd get_throttled` should say `0x0`.

**Don't erase the SD card to fix a problem** until you've copied `.env` and `data/`. The card may hold the only copies.

## Optional features

| Problem | Try |
| --- | --- |
| Music says it can't load a song | Update the downloader: `pip install -U "yt-dlp[default]" ytmusicapi`. YouTube changes often |
| Music is silent but Nova's voice works | Run `python music.py play blinding lights` and look for errors. Then try `NOVA_MUSIC_AO=auto` |
| "Hatch rejected the login" | Check the email and password in `.env` by signing in to the Hatch app |
| Hatch stopped working | Run `pip install -U hatch-rest-api`. It's unofficial, so Hatch can break it |
| "Claude Code isn't installed on the Pi yet" | Install it. If `claude --version` works in a terminal but Nova says this, reboot so Nova picks up the new path |
| A Claude job says the repo has unsaved changes | Go to that repo in `~/code` and commit or discard them |
| A Claude job can't push | Run `gh auth setup-git` |
| A Claude job finished but GitHub looks the same | Run `python claude_code.py` to see the branch it used |

## Installing

| Problem | Try |
| --- | --- |
| pip can't find `tflite-runtime` | Install openWakeWord with `pip install --no-deps openwakeword==0.6.0` |
| `ModuleNotFoundError` | The environment isn't active. Run `source ~/nova/.venv/bin/activate` |
