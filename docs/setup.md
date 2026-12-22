# Setup

This goes from a blank SD card to Nova starting when you plug it in. Do the steps in order; most end with a check. Wire everything first using [Hardware and wiring](hardware.md).

Commands go in a terminal on the Pi, or in a remote shell.

## 1. Prepare the Pi

1. Install **Raspberry Pi OS (64-bit, with desktop)** using [Raspberry Pi Imager](https://www.raspberrypi.com/software/). Set your Wi-Fi and a username in the Imager before writing the card. Nova needs the desktop because it draws on it.
2. Start the Pi and update it:

   ```bash
   sudo apt update && sudo apt full-upgrade -y
   sudo apt install -y git python3-venv alsa-utils
   ```

3. Optional: set up [Raspberry Pi Connect](https://www.raspberrypi.com/documentation/services/connect.html) or [Tailscale](https://tailscale.com/download/linux) so you can work on the Pi from your laptop.

**Check:** the [hardware tests](hardware.md#test-each-part) for touch, speakers and mic all pass.

## 2. Install Nova

```bash
git clone https://github.com/bmcal2005/pi-talk ~/nova
cd ~/nova
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install --no-deps openwakeword==0.6.0
```

Keep `--no-deps` on the last line. openWakeWord asks for `tflite-runtime`, which has no version for Python 3.13. Nova doesn't use it.

These guides assume Nova is in `~/nova`. Run `source .venv/bin/activate` again whenever you open a new terminal and want to use a `python` or `pip` command below. `nova.sh` does it for you.

## 3. Add your key and basic settings

Create a key at [platform.openai.com](https://platform.openai.com/api-keys) and add some credit under Billing. API use is billed separately from ChatGPT. Prices are on OpenAI's [model page](https://developers.openai.com/api/docs/models/gpt-realtime-2.1-mini).

```bash
cp .env.example .env
nano .env
```

Set these, removing the `#` at the start of a line to turn it on:

```bash
OPENAI_API_KEY=sk-...
NOVA_CITY=Austin, Texas     # your town
NOVA_MIC=plughw:3,0         # use your card number from: arecord -l
```

Save with Ctrl+O and Enter, then exit with Ctrl+X. Never commit `.env` or share it.

## 4. Tune the microphone

```bash
python mic_levels.py
```

Stay quiet for a few seconds, then talk normally. Press Ctrl+C and set `NOVA_SILENCE_RMS` in `.env` to a number between the two levels. On my mic, quiet was about 100 and talking was 200 to 470, so I use 170. The default of 500 was too high for it.

## 5. Test the voice

```bash
python talk.py
```

Press Enter, ask something, and Nova should answer through the speakers. This tests the key, mic and speakers without the wake word. Press Ctrl+C to quit.

Then try it hands-free:

```bash
python nova.py
```

Say "hey Jarvis", wait for the beep, and ask. The first run downloads the wake word files.

## 6. Start the full app

```bash
./nova.sh start
```

The home screen should appear in about 20 seconds. If it doesn't, run `./nova.sh log`.

| Command | What it does |
| --- | --- |
| `./nova.sh start` | Start Nova in the background |
| `./nova.sh stop` | Stop it |
| `./nova.sh restart` | Restart it. Do this after editing `.env` or updating |
| `./nova.sh log` | Watch what Nova prints. Ctrl+C stops watching |
| `./nova.sh autostart` | Start Nova whenever the Pi turns on |
| `./nova.sh no-autostart` | Undo that |

## 7. Start on boot

```bash
./nova.sh autostart
sudo reboot
```

**Check:** the home screen comes up by itself about a minute after the reboot. If Nova crashes later, `nova.sh` restarts it after 5 seconds.

## Optional features

Nova works without these. Restart it with `./nova.sh restart` after setting one up.

### Stock watchlist

Say "add Nvidia to my watchlist", or import several at once:

```bash
python import_watchlist.py NVDA AAPL MSFT
python import_watchlist.py quotes.csv     # a CSV exported from Yahoo Finance
```

### Music

```bash
sudo apt install -y mpv
curl -fsSL https://deno.land/install.sh | sh
python music.py play blinding lights
```

yt-dlp uses deno to load YouTube songs. Press Ctrl+C to stop the test song. This uses unofficial tools without a YouTube account, so your own playlists aren't available, and it can break when YouTube changes something.

### Hatch light

Add your Hatch app login to `.env`:

```bash
HATCH_EMAIL=you@example.com
HATCH_PASSWORD=your-hatch-password
```

If you have more than one Hatch, set `HATCH_DEVICE` to its name in the app. Test it with `python hatch_light.py on 60` and `python hatch_light.py off`. This also relies on an unofficial library.

### Claude Code jobs

Nova can hand a coding task to [Claude Code](https://code.claude.com/docs/en/setup) running on the Pi. You need a paid Claude plan or a Console account, and a Pi with at least 4 GB of memory.

> [!WARNING]
> By default, finished work is pushed **straight to the main branch** of whichever repo you name. To have Nova push to a new `nova/...` branch for you to review, add `NOVA_CODE_DIRECT_REPOS=` (with nothing after the `=`) to `.env`.

1. Install Claude Code, open a new terminal, and sign in:

   ```bash
   curl -fsSL https://claude.ai/install.sh | bash
   claude          # sign in, then type /exit
   ```

2. Connect GitHub:

   ```bash
   sudo apt install -y gh
   BROWSER=false gh auth login      # open the link it prints on your laptop
   gh auth setup-git
   ```

3. Check it from Nova's folder:

   ```bash
   cd ~/nova && source .venv/bin/activate
   python claude_code.py
   ```

   This lists the repos already on the Pi and the last job. Other repos download to `~/code` the first time you use them.

Don't test with `python claude_code.py "some task"` unless you want it done. That runs the task right away without asking you to confirm.

## Updating

```bash
cd ~/nova
git pull
source .venv/bin/activate
pip install -r requirements.txt
./nova.sh restart
```

## Backing up and shutting down

Your settings and data exist only on the SD card, in `~/nova/.env` and `~/nova/data/`. Copy both somewhere private before you reinstall the card.

Before unplugging the Pi, run `sudo shutdown now` and wait for the green light to stop blinking. Cutting the power while it's running can damage the card.
