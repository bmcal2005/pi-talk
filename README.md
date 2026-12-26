# Nova Pod (Pi-Talk)

Nova Pod is a smart speaker I designed and built from scratch. It's a 200 mm 3D-printed sphere with a round touchscreen on the front, two speakers in the sides, and a Raspberry Pi 4 inside. Say "hey Jarvis" and you can ask it for the weather, have it wake you up, play a song, talk through a decision, or send a coding job to one of your GitHub repos.

<p align="center">
  <img src="docs/images/nova-finished.jpg" width="480" alt="The finished Nova on a desk: a white sphere on a black round base, with the round screen showing the time, the weather and four app circles">
</p>

*The finished build, running on my desk.*

Most people who want a desk assistant buy an Alexa or a Google Home. I wanted to build one end to end, because it touches every layer of a real product: mechanical design, electronics, an interface, conversation software, and a small machine-learning model for the wake word.

**At a glance**

| | |
| --- | --- |
| Computer | Raspberry Pi 4B, about 2,900 lines of Python |
| Voice | Speech-to-speech over one streaming OpenAI connection, with 24 callable functions |
| Wake word | On-device neural network checked 12.5 times a second, plus a custom "Habibi" model I trained |
| Audio | 16 kHz for the wake word, 24 kHz for speech, with voice detection and echo rejection |
| Interface | Multithreaded Kivy app on a 5" round touchscreen, 1080 × 1080 |
| Enclosure | Ø 200 mm sphere, 12.5° screen tilt, modeled in SolidWorks |

**Full write-up:** the [Pi-Talk design document](https://docs.google.com/document/d/1aebxPtyBnlzbNiULjDT9bF9DWX68LHMqPvhm_yfcHi4/edit?usp=sharing) has the hand calculations, CAD, wiring and problems I solved.

**Contents:** [What it does](#what-it-does) · [Requirements](#requirements) · [System design](#system-design) · [Voice pipeline](#voice-pipeline) · [Wake word model](#wake-word-model) · [Software engineering](#software-engineering) · [Electronics](#electronics) · [Enclosure](#enclosure) · [The interface](#the-interface) · [Problems I ran into](#problems-i-ran-into) · [Status](#status) · [Test plan](#test-plan) · [Quick start](#quick-start) · [Documentation](#documentation)

## What it does

- **Conversation:** quick questions get a short answer. For anything more open, Nova gives its own take and asks you something back, and you can reply without the wake word.
- **Live information:** weather, web search, stock prices and stock headlines.
- **Apps:** alarms, timers, a to-do list and a watchlist, by voice or by touch.
- **Long-term memory:** facts you tell it carry over to later conversations.
- **Your sense of humor:** it learns how you talk, roasts you like a friend, and still tells you when you're wrong.
- **Control:** YouTube Music, a Hatch bedside light, and coding jobs on GitHub repos through Claude Code.

<p align="center">
  <img src="docs/images/app-pages.png" width="760" alt="Six app pages: weather, stock list, stock detail, to-do list, alarms, and a ringing alarm with a STOP button">
</p>

*Screenshots are from the real app running with sample data.*

## Requirements

These are the needs that shaped the design, and how far each one has been proven.

| Need | Design value | Evidence |
| --- | --- | --- |
| Readable from a desk without tilting your head up | Screen tilted 12.5°, inside the 10 to 15° resting gaze range | Calculated: 16° off my line of sight, down from 29° upright |
| Holds the Ø 150 mm screen | Ø 200 mm sphere, cut 66.1 mm from its center | Calculated |
| Tells speech from room noise | Threshold of 170, between a quiet room near 100 and speech at 200 to 470 | Measured on the Pi |
| Wakes without sending audio to the internet | Wake word network runs on the Pi | Working on the Pi |
| Never answers itself | Drop a reply if 80% of its words match Nova's last sentence | Works on sample text |
| Recovers without help | Restart 5 seconds after a crash, start on boot | Start on boot confirmed on the Pi |
| Stays cool in a closed shell | Below 80 °C, where a Pi 4 starts to slow down | Estimated: air in a sealed shell gets about 29 °C warmer than the room under full load |

## System design

```mermaid
flowchart TB
    mic["Wireless mic"] --> wake["Wake word<br>neural network"]
    subgraph pi["Raspberry Pi 4B"]
        wake --> rec["Recorder with<br>voice detection"]
        rec --> loop["Conversation loop"]
        loop <--> tools["24 functions"]
        tools <--> data[("JSON files")]
        loop <--> ui["Kivy interface"]
        ui <--> data
    end
    loop <-->|"24 kHz audio,<br>function calls"| ai["OpenAI<br>realtime model"]
    tools <--> net["Weather, stocks,<br>web, music"]
    loop --> spk["Speakers"]
    ui <--> touch["Round touchscreen"]
```

The wake word, recording, interface, alarms and stored data all run on the Pi. The cloud model handles understanding and speech, and asks the Pi to run a function whenever it needs live data or has to change something.

## Voice pipeline

```mermaid
stateDiagram-v2
    [*] --> Waiting
    Waiting --> Listening: wake word or tap
    Listening --> Waiting: 6 s with no speech
    Listening --> Thinking: 1.5 to 2.5 s of quiet
    Thinking --> Thinking: run a function
    Thinking --> Speaking: first audio arrives
    Speaking --> Waiting: answer is a statement
    Speaking --> Reply: answer is a question
    Reply --> Thinking: real reply
    Reply --> Waiting: silence, noise or echo
```

### Knowing when you've finished talking

Audio is captured in 100 ms blocks at 24 kHz, 16-bit, mono. Each block has $N = 2400$ samples, and Nova measures its loudness as the root mean square:

```math
\text{RMS} = \sqrt{\frac{1}{N}\sum_{i=1}^{N} x_i^2}
```

Loudness alone isn't enough: with room noise near the threshold, Nova once listened for the full 60 seconds after a short question. So a block counts as speech only if it's louder than the threshold, a small voice detection model ([Silero VAD](https://github.com/snakers4/silero-vad), run on the Pi) hears a voice in it, and it's at least 35% as loud as the rest of what you said. Five rules turn that into a clean recording:

| Rule | Value | Why |
| --- | --- | --- |
| Speech needed to start | 300 ms in total | A click or cough doesn't count as a question |
| Quiet needed to stop | 1.5 s, rising to 2.5 s after 4 s of speech | Quick questions stay quick, and long ones leave room to think |
| Speech needed to carry on after a pause | 2 blocks out of 3 | One click doesn't restart the wait for quiet |
| Steady noise needed to stop | 3 s | A fan louder than the threshold can't keep Nova listening |
| Start of recording ignored | 400 ms | Skips Nova's own beep |

I set the threshold by measuring my mic. The room sat near 100 and my voice reached 200 to 470, so mine is 170.

### One model instead of three

A common design chains speech-to-text, a chat model, and text-to-speech. Each hop adds delay and another place to fail. Nova sends your recording to one realtime model that takes in audio and produces audio. Playback starts when the first piece arrives, not when the whole answer is ready.

### Function calling

The model can't reach the internet or your lists. It gets a typed description of 24 functions and replies with the name and arguments of the one it wants. The Pi runs it and returns JSON, and the model either asks for another or answers. An error goes back as data too, so Nova can say what went wrong instead of crashing.

```mermaid
sequenceDiagram
    actor You
    participant Pi as Nova on the Pi
    participant AI as Realtime model
    participant API as Weather service
    You->>Pi: "Do I need a jacket?"
    Pi->>AI: Recorded audio
    AI->>Pi: get_weather()
    Pi->>API: Forecast request
    API->>Pi: Temperature, wind, rain
    Pi->>AI: Result as JSON
    AI->>Pi: Spoken answer, streamed
    Pi->>You: Voice and on-screen text
```

### Rejecting its own voice

When Nova asks a question, it opens the mic without a wake word, right next to its own speakers. Every reply recorded that way has to pass a check before Nova answers it:

1. Turn the recording into text. If it has no words, it was noise.
2. Match its words, in order, against the sentence Nova just said.
3. Drop it if at least 80% of the words match.

Replies under five words skip the match, because "hip hop" is a fair answer to "jazz or hip hop?" For example, after Nova says *"It's 64 and partly cloudy. Are you heading out today?"*:

| What the mic picked up | Result |
| --- | --- |
| "it's sixty four and partly cloudy are you heading out today" | Dropped as echo |
| "yeah going for a run" | Accepted |

## Wake word model

Waking up has to work without streaming your room to the internet, so it runs on the Pi using [openWakeWord](https://github.com/dscripka/openWakeWord). A shared network turns sound into 96-number summaries, one every 80 ms. A small classifier then looks at the last 16 of them, covering roughly 2 seconds of sound, and scores how likely it is that you said the wake word.

I trained that classifier for "Habibi" on synthetic speech in Google Colab, using generated voices mixed with background noise and room echo.

| Layer | Size | Trained parameters |
| --- | --- | --- |
| Input | 16 × 96, flattened to 1,536 | |
| Fully connected, LayerNorm, ReLU | 1,536 → 32 | 49,248 |
| Fully connected, LayerNorm, ReLU | 32 → 32 | 1,120 |
| Fully connected, sigmoid | 32 → 1 | 33 |
| **Total** | **203 KB file** | **50,401** |

Colab's newer Python and PyTorch versions broke the original training notebook. My [fixed copy](training/habibi_wake_word.ipynb) patches the audio library, pins a data package, and replaces a pronunciation model that no longer downloads. After trying "Habibi" on the device I went back to the built-in "hey Jarvis", and one setting switches between them.

## Software engineering

**Threads.** Kivy owns the main thread. The voice loop runs on a second thread with its own asyncio event loop, and moves blocking work such as recording and web requests onto worker threads. Updates to the screen are handed back to the main thread, so a slow request never freezes the display.

**Safe storage.** The screen and voice can both change the to-do list. Changes made through Nova's functions take a lock, and every save writes a temporary file and then swaps it in, so losing power mid-save doesn't leave half a file.

**Music without race conditions.** Skipping songs quickly could leave two players running. Each play request gets a generation number, and a player that finds it's out of date stops itself. Nova controls mpv through a Unix socket, and drops the music from 35% to 8% volume while it listens or talks.

**Coding jobs with guardrails.** A misheard request could change real code, so:

- Nova reads the job back, and the code won't start it without a confirmation within 60 seconds.
- Repo names are matched loosely, so a misheard name becomes "did you mean…?"
- Claude Code gets a short list of allowed commands. It can edit and commit but not push.
- Nova pushes the result itself, never by force.

**Recovery.** `nova.sh` restarts Nova 5 seconds after a crash, uses a file lock so only one copy runs, and waits for Wi-Fi at boot. If OpenAI closes the connection, Nova opens a new one.

[How it works](docs/architecture.md) goes file by file and shows how to add a function.

## Electronics

```mermaid
flowchart LR
    wall["USB-C charger<br>5 V, 3 A"] --> pi["Raspberry Pi 4B"]
    mic["Wireless mic receiver"] -->|USB| pi
    pi -->|"micro-HDMI: picture and sound"| screen["Round touchscreen<br>with built-in amplifier"]
    pi <-->|"USB: power and touch"| screen
    screen -->|"4-pin plug: + − − +"| spk["Two speakers"]
```

The screen board has its own amplifier, so sound shares the HDMI cable with the picture. That removed a separate amp board and all the GPIO wiring.

The speaker port's pins run + − − +, so the second speaker's wires go on in the opposite order from the first. If one is reversed, its cone moves in while the other moves out, and the low notes partly cancel.

Volume is a power limit too. The screen and its amplifier run from one of the Pi's USB ports, and all four ports share 1.2 A. I scale Nova's voice to 30%, and power goes with the square of that:

| | Voice at 100% | Voice at 30% |
| --- | --- | --- |
| Two 8 Ω, 2 W speakers | 4 W | 0.36 W |
| Drawn by the amplifier, assuming 85% efficiency | 4.7 W | 0.4 W |
| USB current with the 2 W screen | 1.34 A, over the limit | 0.48 A |

These are calculated for a full-scale signal, not measured.

I first planned to use two 18650 cells. In series they give 7.4 to 8.4 V, which would destroy a Pi that expects 5 V, so they need a step-down converter and a separate charger. By my estimate, a charge would last only 2 to 3.5 hours. For something that stays on a desk, wall power was the better trade.

<p align="center">
  <img src="docs/images/bench-wiring.jpg" width="440" alt="The Pi sitting on the back of the round screen, with USB cables and two round speakers connected by thin colored wires">
</p>

*Testing the electronics on a desk before they went in the shell.*

[Hardware and wiring](docs/hardware.md) has the parts list, pinout, dimensions, and a test for each part.

## Enclosure

**Screen angle.** My first design held the screen upright, which makes you tilt your head up to read it on a desk. A relaxed gaze falls about 10 to 15° below horizontal, so I tilted the screen 12.5°, the middle of that range.

![CAD views of the shell before and after tilting the screen](docs/images/design-screen-angle.jpg)

*Before and after the tilt.*

**Fitting a flat screen to a sphere.** Slicing a sphere of radius $R$ at a distance $d$ from its center leaves a flat circle of radius $a$. For a face that matches the 150 mm glass on a 200 mm sphere:

```math
d = \sqrt{R^2 - a^2} = \sqrt{100^2 - 75^2} \approx 66.1\ \text{mm}
```

**Speaker mounts.** With shallow mounts, the whole shell buzzed when sound played. Deeper ones give each speaker more air and pass less vibration into the shell.

**Assembly.** The speakers now sit behind grilles on the sides, and the screen is the lid. It fastens to crossbars with four M4 screws on a 75 × 75 mm square, so the shell can print in one piece and still open.

**Printing without splitting it.** Printed with the flat face down, the wall starts at an overhang of $\arcsin(66.1/100) \approx 41.4°$ from vertical, just under the usual 45° limit. It passes 45° again near the top, so only the last 29 mm of the dome needs supports.

![The current shell in CAD, see-through and cut away](docs/images/shell-current.jpg)

*The final model, see-through and cut in half. The photo at the top is the printed version.*

## The interface

<p align="center">
  <img src="docs/images/ui-mockup.jpg" width="250" alt="The first mockup, with a pixel clock and four blank circles">
  <img src="docs/images/first-prototype.jpg" width="313" alt="An early version running on the round display">
  <img src="docs/images/home.png" width="250" alt="The current home screen">
</p>

*From left: my mockup in Canva, an early version on the real screen, and the home screen today.*

A round display has no corners, so the layout uses the circle itself as the coordinate system. Every element has a position $(d_x, d_y)$ and size in units of the screen radius $r$, and its center lands at:

```math
x = c_x + d_x\,r \qquad y = c_y + d_y\,r
```

Nothing is tied to 1080 pixels, so the same code works in a small test window. The display packs those pixels into 127.6 mm, about 215 per inch.

The clock sits on a light card because the circuit-board drawing made text hard to read. A pulsing ring, redrawn 30 times a second, shows what Nova is doing from across the room: blue for listening, orange for thinking, and green for talking.

<p align="center">
  <img src="docs/images/voice-states.png" width="760" alt="Three home screens with a blue ring while listening, an orange ring while thinking and a green ring while speaking">
</p>

## Problems I ran into

| Problem | Cause | Fix |
| --- | --- | --- |
| Nova kept answering itself | It listened after every answer, and its mic heard its own speakers | Listen again only after asking a question, and check each reply for echo |
| One tap counted as two | The touchscreen reports each touch as both a touch and a mouse click | Ignore the mouse copy while a finger is down |
| It missed my voice | The speech threshold was 500, but my voice peaked near 470 | Wrote a live level meter and set the threshold from measurements |
| The wake word library wouldn't install | It needs `tflite-runtime`, which has no build for Python 3.13 | Skip that dependency and run the ONNX versions of the models |
| Nova said music was playing, but it was silent | It answered before checking that the song had loaded | Load the first song before answering, and report errors |
| Lists wouldn't scroll | Dragging was unreliable on this touchscreen | Replaced scrolling with pages |
| The shell buzzed | Shallow speaker mounts passed vibration into it | Deepened the mounts |

I also lost my original CAD files partway through, so the current shell is a rebuild with a simpler flat front.

The [design notes](docs/design.md) explain more of the choices.

## Status

| Part | State |
| --- | --- |
| Voice, wake word, touchscreen apps | Working on the Pi |
| Memory, Hatch light, Claude Code jobs, start on boot | Working on the Pi |
| YouTube Music | Done |
| Replying to Nova's questions without the wake word | Done |
| Custom "Habibi" wake word | Trained and included, off by default |
| Printed shell and final assembly | Done |

## Test plan

These are the tests I set for the finished build. The measured results aren't posted here yet.

| Test | How | Pass |
| --- | --- | --- |
| Heat | Run conversation and music for 30 minutes with the shell closed, logging `vcgencmd measure_temp` | Stays below 80 °C |
| Power | Check `vcgencmd get_throttled` after the heat test | `0x0` |
| Vibration | Play low notes at normal volume, with the shell open and closed | No buzz |
| Wake word | Say it 20 times each from 1, 2 and 3 m | At least 18 of 20 at each distance |
| False wakes | Leave it on for an evening of normal talking | No more than one |
| Echo rejection | Let Nova ask 20 questions and stay silent | It never answers itself |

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
| [Full design document](https://docs.google.com/document/d/1aebxPtyBnlzbNiULjDT9bF9DWX68LHMqPvhm_yfcHi4/edit?usp=sharing) | Hand calculations, CAD, wiring, voice pipeline, problems and tests, in one Google Doc |
| [Hardware and wiring](docs/hardware.md) | Parts, connections, speaker pinout, shell and assembly |
| [Setup](docs/setup.md) | From a blank SD card to Nova starting on boot, plus the optional features |
| [Using Nova](docs/usage.md) | What to say, what the sounds and ring colors mean, the touchscreen |
| [Settings](docs/configuration.md) | Every option in `.env` |
| [Wake word](docs/wake-word.md) | Switching to "Habibi", or training your own |
| [How it works](docs/architecture.md) | The code, one voice turn step by step, and how to add a skill |
| [Design notes](docs/design.md) | Why the shell and software ended up this way |
| [Troubleshooting](docs/troubleshooting.md) | Fixes for problems that came up during the build |

## Privacy

The wake word is detected on the Pi, and audio from before it isn't sent anywhere. After the wake word, your recording goes to OpenAI, along with the facts Nova has saved about you and your last 20 exchanges. Every so often, OpenAI also gets the text of your recent exchanges to update its notes on how you talk. If Nova is waiting for your reply to a question, that recording goes to OpenAI too.

Your to-do list, alarms, watchlist, memories, talking style notes and recent chat are stored in `data/` on the Pi. Your keys and logins stay in `.env`. Git ignores both.

## Credits

[openWakeWord](https://github.com/dscripka/openWakeWord) for wake word detection, [Kivy](https://kivy.org) for the interface, [Open-Meteo](https://open-meteo.com) for weather, [ytmusicapi](https://github.com/sigma67/ytmusicapi), [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [mpv](https://mpv.io) for music, and [Press Start 2P](https://fonts.google.com/specimen/Press+Start+2P) for the pixel font ([license](assets/OFL-PressStart2P.txt)).

## License

[MIT](LICENSE)
