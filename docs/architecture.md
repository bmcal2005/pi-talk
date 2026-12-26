# How it works

Nova is one Python program. The screen runs on the main thread and the voice runs on a second one, so a slow internet request doesn't freeze the display.

```mermaid
flowchart TB
    subgraph pi["Raspberry Pi"]
        sh["nova.sh<br>starts and restarts the app"] --> app["nova_app.py<br>home screen"]
        app --- screens["screens.py<br>app pages"]
        app --- face["face.py<br>Nova's face"]
        app <-->|"status, text, taps"| nova["nova.py<br>wake word and main loop"]
        nova --> talk["talk.py<br>record, send, play"]
        nova --> replies["replies.py<br>is this a real reply?"]
        talk --> tools["tools.py<br>everything Nova can do"]
        tools --> apps["apps.py<br>to-do, stocks, alarms, memory"]
        tools --> more["music.py, hatch_light.py,<br>claude_code.py"]
        screens --> apps
        apps <--> data[("data/*.json")]
    end
    talk <-->|"audio and tool calls"| openai["OpenAI realtime model"]
    tools --> web["Open-Meteo and<br>OpenAI web search"]
    apps --> yahoo["Yahoo Finance"]
```

## One voice turn

1. **Wait.** `nova.py` reads the mic at 16 kHz and checks every 80 ms for the wake word. This all happens on the Pi.
2. **Record.** After a beep, `talk.py` records at 24 kHz until you go quiet: 1.2 seconds for a short question, rising to 2.5 after a longer one. It skips the first 400 ms so the beep isn't mistaken for you.
3. **Send.** The recording goes to OpenAI over a connection that stays open. One model does the listening, thinking and speaking, so there are no separate speech-to-text and text-to-speech steps.
4. **Use tools.** If the model needs something, such as the weather, it names a function and its inputs. `run_tool` in `tools.py` runs it on the Pi and sends back the result. This can repeat.
5. **Speak.** Audio plays as it arrives, and the words appear on the screen.
6. **Continue or stop.** If the answer ends with a question or an invitation ("go ahead"), or you said there was more to come ("want to hear a joke?"), Nova listens for a reply. Otherwise it goes back to step 1.

### Avoiding talking to itself

The mic sits near the speakers, so anything recorded without the wake word is suspect. Before Nova answers such a reply, `replies.py` turns the recording into text and drops it if it has no words or is mostly Nova's own last sentence. If that check fails or takes over 5 seconds, Nova trusts the recording.

### What it remembers

- **During a conversation:** OpenAI keeps the history while the connection is open, which is an hour at most.
- **Recent chat:** the text of the last 20 exchanges is saved in `data/recent_chat.json` and added to Nova's instructions when it reconnects or restarts. If the connection had already closed when you asked something, Nova reconnects and asks it again.
- **For good:** facts saved by the `remember` tool go in `data/memory.json` and are added to Nova's instructions each time it connects.

- **How you talk:** `style.py` sends new exchanges to a small text model in the background, which keeps up to 12 short notes on your slang, humor and rhythm in `data/style.json`. They're added to the instructions too, and Nova uses new ones from your next question. The notes cover style only. Correcting you when you're wrong is part of `INSTRUCTIONS`, so they can't switch it off.

## Files

| File | What it does |
| --- | --- |
| `nova.sh` | Start, stop, logs and start-on-boot. Allows only one copy at a time |
| `nova_app.py` | The Kivy app: home screen, ring, music bar, notifications, and the once-a-second alarm check |
| `face.py` | Nova's face: the eyes, how they move, and picking an expression for each answer |
| `screens.py` | The Weather, Stocks, Alarm and To-do pages, and the ringing screen |
| `nova.py` | The main loop: wake word, listening and replies. Runs without a screen too |
| `talk.py` | Recording, playback, the OpenAI connection and Nova's personality (`INSTRUCTIONS`) |
| `replies.py` | Decides when to wait for a reply and filters out noise and echo |
| `style.py` | Learns how you talk, and shows what it has learned |
| `tools.py` | Weather, time and web search, plus the list of every tool the model can call |
| `apps.py` | To-do, stocks, alarms and memory, saved as JSON |
| `music.py` | Finds songs and plays them with mpv |
| `hatch_light.py` | Hatch light control |
| `claude_code.py` | Runs Claude Code jobs in the background |
| `mic_levels.py` | Shows how loud the mic hears you |
| `import_watchlist.py` | Adds stocks from a list or a CSV file |
| `models/`, `training/` | The "Habibi" model and the notebook that trains it |
| `hardware/` | Screen and speaker models for CAD |

`talk.py`, `music.py`, `hatch_light.py` and `claude_code.py` can each be run alone, which helps when tracking down a problem.

## Claude Code jobs

A misheard request could change real code, so there are limits:

- Nova reads the job back, and the code refuses to start it until a second call confirms it within 60 seconds.
- Claude can edit files, commit, and run a few read-only git commands and a Python syntax check. It can't push.
- Nova pushes when Claude finishes, and never force-pushes.
- If the repo has unsaved changes, the job stops before touching anything.

It still pushes to main by default. [Settings](configuration.md#claude-code) shows how to use review branches.

## Adding a skill

Say you want Nova to flip a coin. In `tools.py`:

1. Write a function that returns a dictionary:

   ```python
   def flip_coin() -> dict:
       import random
       return {"result": random.choice(["heads", "tails"])}
   ```

2. Describe it to the model by adding this after the `TOOLS` list:

   ```python
   TOOLS.append({
       "type": "function",
       "name": "flip_coin",
       "description": "Flip a coin. Use when the user asks for heads or tails.",
       "parameters": {"type": "object", "properties": {}},
   })
   ```

3. Connect the name to the function, after `FUNCTIONS`:

   ```python
   FUNCTIONS["flip_coin"] = flip_coin
   ```

Restart Nova and ask it to flip a coin. The description is how the model decides when to use the tool, so be specific. If your function raises an error, Nova is told what went wrong and can say so.
