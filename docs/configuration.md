# Settings

Settings live in `.env` in Nova's folder. Edit it with `nano ~/nova/.env`, then run `./nova.sh restart`. Lines that start with `#` are off, so Nova uses the default.

Only `OPENAI_API_KEY` is required. Most people also need to set `NOVA_CITY`, `NOVA_MIC` and `NOVA_SILENCE_RMS`.

## OpenAI

| Setting | Default | What it does |
| --- | --- | --- |
| `OPENAI_API_KEY` | none | Your API key |
| `NOVA_MODEL` | `gpt-realtime-2.1-mini` | The voice model. `gpt-realtime-2.1` is the bigger one; its audio costs about 3 times as much |
| `NOVA_VOICE` | `marin` | Nova's voice |
| `NOVA_SEARCH_MODEL` | `gpt-5.4-mini` | The model used for web searches |
| `NOVA_STYLE_MODEL` | `gpt-5.4-mini` | The model that learns how you talk |
| `NOVA_EMOTION_MODEL` | `gpt-5.4-mini` | Picks Nova's expression for each answer. Without it, Nova guesses from single words |
| `NOVA_TRANSCRIBE_MODEL` | `gpt-transcribe` | Writes down what you say for the recent chat, and checks that a reply given without the wake word is really speech |

## Sound

| Setting | Default | What it does |
| --- | --- | --- |
| `NOVA_MIC` | `plughw:3,0` | The microphone. Replace `3` with your card number from `arecord -l` |
| `NOVA_SPEAKER` | `default` | Where sound plays |
| `NOVA_VOLUME` | `0.3` | Voice, beep and alarm volume, from 0 to 1 |
| `NOVA_SILENCE_RMS` | `500` | Sound louder than this counts as talking. Find yours with `python mic_levels.py` |
| `NOVA_PAUSE_SECONDS` | `2.5` | How long you can stop to think once you've been talking for a while. Short questions always end after about 1.5 seconds of quiet |
| `NOVA_MAX_TALK_SECONDS` | `60` | The longest you can talk in one go |

## Wake word and listening

| Setting | Default | What it does |
| --- | --- | --- |
| `NOVA_WAKE_MODEL` | `hey_jarvis` | The wake word. Use a built-in name or the path to a model file |
| `NOVA_WAKE_THRESHOLD` | `0.5` | How sure Nova must be, from 0 to 1. Raise it if Nova wakes by itself; lower it if it ignores you |
| `NOVA_REPLY_SECONDS` | `8` | How long you have to start replying when Nova asks you something. `0` turns this off |
| `NOVA_FOLLOW_UP_SECONDS` | `0` | Keep listening this long after *every* answer. Off by default because Nova's mic can pick up its own voice |

## Location and screen

| Setting | Default | What it does |
| --- | --- | --- |
| `NOVA_CITY` | set in `tools.py` | Your town, like `Austin, Texas`. Used for weather and local searches |
| `NOVA_FULLSCREEN` | `1` | `0` runs the app in a window, for testing on another computer |
| `NOVA_FACE` | `1` | Show Nova's face while you talk to it. `0` turns the face off |
| `NOVA_FACE_SECONDS` | `0` | Also show the face after this many seconds without a touch. `0` means only while you talk |
| `NOVA_ROTATION` | `270` | Turns the picture clockwise to match how the screen is mounted: `0`, `90`, `180` or `270`. Touch turns with it. In a window the default is `0` |

## Music

| Setting | Default | What it does |
| --- | --- | --- |
| `NOVA_MUSIC_VOLUME` | `35` | Starting volume, from 0 to 100 |
| `NOVA_MUSIC_AO` | `alsa` | mpv's audio output. Try `auto` if music is silent but Nova's voice works |

## Hatch light

| Setting | Default | What it does |
| --- | --- | --- |
| `HATCH_EMAIL` | none | Your Hatch app email |
| `HATCH_PASSWORD` | none | Your Hatch app password |
| `HATCH_DEVICE` | first light found | Which Hatch to use, by its name in the app |

## Claude Code

| Setting | Default | What it does |
| --- | --- | --- |
| `NOVA_CODE_DIR` | `~/code` | Where repos are kept |
| `NOVA_CODE_REPO` | none | The repo to use when you don't name one |
| `NOVA_CODE_DIRECT_REPOS` | `*` | Which repos get pushed **straight to main**. `*` is all of them, an empty value is none, or list names separated by commas. The rest get a new `nova/...` branch |
| `NOVA_CLAUDE_MINUTES` | `15` | Stop a job after this many minutes |

## Files Nova writes

Git ignores all of these.

| File | Contents |
| --- | --- |
| `data/todo.json` | To-do list |
| `data/alarms.json` | Alarms and running timers |
| `data/watchlist.json` | Watchlist, and how often you ask about each stock |
| `data/memory.json` | What Nova remembers about you |
| `data/recent_chat.json` | The last 20 things you said, with Nova's answers |
| `data/style.json` | Notes on how you talk, and up to 40 recent exchanges it hasn't learned from yet |
| `data/claude_jobs.json` | The last 20 Claude Code jobs |
| `nova.log` | Everything Nova prints, **including what it says and what you reply** |
