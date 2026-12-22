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

## Hands-free with a wake word

`nova.py` listens for a wake word, beeps, then takes your question. Until your own "Habibi" model is trained, the wake word is **"hey Jarvis"**.

### Extra setup (once)

```bash
cd ~/nova
source .venv/bin/activate
git pull
pip install -r requirements.txt
pip install --no-deps openwakeword==0.6.0
```

`--no-deps` matters: openWakeWord asks for `tflite-runtime`, which doesn't exist for Python 3.13 on the Pi. Nova uses its ONNX models instead, which `onnxruntime` runs.

### Run it

```bash
python nova.py
```

Say "hey Jarvis", wait for the beep, ask your question. A low beep means it didn't hear a question.

When Nova's answer ends with a question, you'll hear a short high blip and can just reply, no wake word needed. After any other answer, say the wake word again.

### Settings in `.env`

- `NOVA_REPLY_SECONDS=8`: how long Nova waits for your reply after it asks you something. `0` turns this off.
- `NOVA_WAKE_THRESHOLD=0.5`: raise it (0.6, 0.7) if Nova wakes up on its own; lower it (0.3, 0.4) if it ignores you.
- `NOVA_WAKE_MODEL=hey_jarvis`: set it to your own model file once you have one, e.g. `NOVA_WAKE_MODEL=models/habibi.onnx`.

### Training "Habibi"

1. Open openWakeWord's [training notebook in Google Colab](https://colab.research.google.com/drive/1q1oe2zOyZp7UsB3jJiQ1IFn8z5YfjwEb?usp=sharing) (free, runs in your browser, about an hour).
2. Set the target word to `habibi` and run all the cells. It makes the training clips itself with text-to-speech.
3. Download the `.onnx` file it produces, rename it `habibi.onnx`, and put it in `~/nova/models/` on the Pi.
4. In `.env`, set `NOVA_WAKE_MODEL=models/habibi.onnx` and run `python nova.py`.
