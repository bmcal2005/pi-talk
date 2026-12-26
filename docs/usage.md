# Using Nova

## Talking to it

1. Say **"hey Jarvis"**, or tap the clock on the home screen.
2. Wait for the beep, then ask.
3. Stop talking. Nova notices the quiet and answers: after about 1.5 seconds for a short question, or up to 2.5 seconds if you've been talking for a while, so you can stop to think.

You get about 6 seconds to start talking, and up to a minute per question. If Nova is still listening after you've finished, for example because a TV is on, tap its face and then the clock, and it answers right away. You can't interrupt an answer yet.

**Replying to Nova.** If Nova asks you something, says "go ahead", or agrees to hear your joke or story, you'll hear a short, high blip. Just answer; you have 8 seconds to start, and you don't need the wake word. After any other answer, say "hey Jarvis" again.

### Sounds

| Sound | Meaning |
| --- | --- |
| Beep | Nova heard the wake word and is listening |
| Low beep | It didn't hear a question |
| Short, high blip | Your turn to reply, no wake word needed |
| Two rising notes | A Claude Code job finished |

### Ring colors

<p align="center">
  <img src="images/voice-states.png" width="760" alt="Three home screens side by side with a blue ring while listening, an orange ring while thinking and a green ring while speaking">
</p>

Blue is listening, orange is thinking or looking something up, and green is talking. There's no ring while Nova waits for the wake word.

## Nova's face

<p align="center">
  <img src="images/faces.png" width="760" alt="Twelve faces made of two blue eyes on a black screen, including happy, sad, smug, annoyed, surprised, heart eyes and dizzy spirals">
</p>

Say "hey Jarvis" and Nova's face appears: two eyes that blink and look straight at you while you talk. While Nova answers, its expression matches what it's saying. A few seconds after you're done, the home screen comes back. There's no camera, so Nova can't actually see you.

<p align="center">
  <img src="images/timer-face.png" width="480" alt="Two screens with small blue eyes above a study timer, with a blue ring that is full at 44:56 and shorter at 28:13">
</p>

- **Timers:** say "set a 45 minute study timer" and the face stays up until it ends, with the time left and a ring that shrinks. Tap it to use the home screen; the face comes back 20 seconds after your last touch.
- **Tap** the face to go back to the home screen early.
- **Stroke** it to make it happy. **Scribble** on it to make it dizzy.
- **Want it up all the time?** Set `NOVA_FACE_SECONDS=20` in `.env` and it also appears after 20 seconds without a touch, with the time underneath. It glances around, bobs along to music, and gets sleepy between 11 pm and 7 am. `NOVA_FACE=0` turns the face off.

## Things to say

You don't need exact phrases.

| For | Try |
| --- | --- |
| Jokes | Tell it one. If it's funny, Nova laughs out loud and its eyes shake; if it's bad, you get roasted |
| Conversation | "What do you think about…", "Help me decide…", "Explain…" |
| Weather | "Do I need a jacket?", "What's the weather in Seattle this weekend?" (3 days at most) |
| Time | "What time is it?", "What day is it?" |
| Web search | "Who won last night?", "Look up when the library closes" |
| To-do | "Add milk to my list", "I finished the lab report", "What's on my list?" |
| Alarms | "Wake me up at 7 every day", "Set a 10 minute pizza timer", "Cancel my 7 o'clock alarm" |
| Stocks | "How are my stocks doing?", "Any news on Apple?", "Add Nvidia to my watchlist" |
| Memory | "Remember that I'm allergic to peanuts", "Forget what I said about peanuts" |
| Talking style | "What have you noticed about how I talk?", "Roast me less", "Stop swearing", "Stop talking like me", "Start over on how I talk" |
| Music | "Play Blinding Lights", "Next song", "Turn it down", "What song is this?" |
| Hatch light | "Turn on my reading light", "Make it dimmer", "Make it red" |
| Claude Code | "Ask Claude to add a license to my website repo", "What did Claude do?" |

Some details:

- **Memory:** Nova also saves lasting facts and opinions you mention without being asked. It keeps the newest 150. It also keeps your last 20 exchanges, so it can pick up where you left off after a restart. Say "forget everything" to erase it all.
- **Talking style:** Nova picks up your slang, humor and how short you like things. It starts after about 3 exchanges and updates every 6 after that. It also notes which of its lines you liked and which fell flat. It matches your style, not your opinions, so it still tells you when you're wrong. For a head start, put messages you've sent in a file in `data/`, one per line, and run `python style.py data/my_texts.txt`. `python style.py` alone shows what it has picked up and whether learning is working.
- **Alarms** repeat daily or ring once, and there can be only one at any given time of day. They need the full app running, because the screen is what rings.
- **Music** keeps going with similar songs after the one you asked for, and gets quieter while Nova listens and talks.
- **Claude Code:** Nova reads the job back and waits for you to say yes before starting. One job runs at a time, and it stops after 15 minutes if it isn't done. Unless you [changed the setting](configuration.md#claude-code), the result goes straight to the repo's main branch.

## The touchscreen

Tap a circle to open an app and the X to close it.

| Screen | What you can do |
| --- | --- |
| Face | Tap it to go back to the home screen |
| Home | Tap the clock to talk to Nova |
| Weather | See today and a 3-day forecast |
| Stocks | Tap a stock for its price range and headlines. `<` and `>` change pages |
| Alarm | See alarms and timers, and delete them with the red X. Add them by voice |
| To-do | Tap an item to check it off, and "Clear done" to tidy up. Add items by voice |

A ringing alarm fills the screen. Tap STOP, or it stops by itself after 2 minutes.

<p align="center">
  <img src="images/music-and-notifications.png" width="560" alt="Two home screens: one with a song name and playback buttons at the top, one with a green notification about a finished Claude Code job">
</p>

While music plays, the top of the home screen shows the song with previous, pause, next and stop buttons. When a Claude Code job finishes, a green message appears for a minute. Tap it to close it sooner.
