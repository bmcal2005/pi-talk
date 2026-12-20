This is a smart assistant similar to Alexa but powered by ChatGPT for deeper, more versatile response. It features a touchscreen with select apps (weather, alarm, daily news reader, and reminder/to-do app), can control smart appliances, and responds to voice input when activated by name (Habibi). This project will have a decent intensity of computer code and will be program heavy.

https://docs.google.com/document/d/1aebxPtyBnlzbNiULjDT9bF9DWX68LHMqPvhm_yfcHi4/edit?usp=sharing

## Talk test (first version of the voice loop)

`talk.py` lets you talk to Nova from the terminal: press Enter, speak, and Nova answers out loud through the speakers. It uses OpenAI's realtime voice model, which listens, thinks and talks in one connection, and it remembers the conversation until you quit.

### Setup on the Pi (once)

```bash
sudo apt install -y git python3-venv
git clone -b voice-loop https://github.com/bmcal2005/pi-talk ~/pi-talk
cd ~/pi-talk
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
nano .env        # paste your OpenAI API key after OPENAI_API_KEY=, then Ctrl+O, Enter, Ctrl+X
```

You need an OpenAI **API** key from platform.openai.com with some credit on it. A ChatGPT subscription doesn't include API access. Never commit `.env`; `.gitignore` already keeps it out of git.

### Run it

```bash
cd ~/pi-talk
source .venv/bin/activate
python talk.py
```

### If something's off

- **"Didn't hear anything" or it never stops listening:** run `python mic_levels.py`, note the number when you're quiet and when you talk, and set `NOVA_SILENCE_RMS` in `.env` to a number in between.
- **Mic not found:** run `arecord -l` and set `NOVA_MIC=plughw:<card>,0` in `.env`.
- **No sound:** set the Pi's audio output to HDMI (right-click the speaker icon in the top bar).
