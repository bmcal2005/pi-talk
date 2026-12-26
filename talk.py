#!/usr/bin/env python3
"""Nova Pod talk test.

Press Enter, say something, and Nova answers out loud through the speakers.
Nova remembers your recent chat, even after a restart.

Run it:   python talk.py
Quit:     Ctrl+C
"""

import array
import asyncio
import base64
import math
import os
import subprocess
import sys
import time
from typing import NamedTuple

from dotenv import load_dotenv
from openai import AsyncOpenAI
import websockets.exceptions

import style
from apps import memory_text, recent_chat_text, save_turn, style_text
from replies import TRANSCRIBE_MODEL
from tools import CITY, TOOLS, run_tool

load_dotenv()

# Settings. Change them in .env, not here.
MODEL = os.getenv("NOVA_MODEL", "gpt-realtime-2.1-mini")
VOICE = os.getenv("NOVA_VOICE", "marin")
MIC = os.getenv("NOVA_MIC", "plughw:3,0")          # from `arecord -l`: card 3, device 0
SPEAKER = os.getenv("NOVA_SPEAKER", "default")      # default = whatever the Pi's audio output is set to
VOLUME = float(os.getenv("NOVA_VOLUME", "0.3"))  # 1.0 = full blast, 0.3 = about a third; lower it if Nova is too loud
SILENCE_RMS = int(os.getenv("NOVA_SILENCE_RMS", "500"))  # raise it if Nova never stops listening



def set_volume(pcm: bytes, volume: float = None) -> bytes:
    """Scale 16-bit audio by the volume setting (0.0 to 1.0)."""
    volume = VOLUME if volume is None else volume
    if volume >= 1.0:
        return pcm
    samples = array.array("h", pcm[: len(pcm) // 2 * 2])  # whole 16-bit samples only
    for i, x in enumerate(samples):
        samples[i] = int(x * volume)
    return samples.tobytes()


RATE = 24000          # the realtime API wants 24 kHz, 16-bit, mono audio
CHUNK_MS = 100
CHUNK_BYTES = RATE * 2 * CHUNK_MS // 1000
SILENCE_MS = 1500     # a short question ends after this much quiet
# The longer you've been talking, the longer you can pause to think, up to this much
LONG_SILENCE_MS = max(SILENCE_MS, int(float(os.getenv("NOVA_PAUSE_SECONDS", "2.5")) * 1000))
SHORT_TALK_MS, LONG_TALK_MS = 1000, 4000  # the pause allowed grows between these amounts of talking
MAX_RECORD_MS = int(float(os.getenv("NOVA_MAX_TALK_SECONDS", "60")) * 1000)
STEADY_MS = 3000      # sound this long with hardly any change in loudness is a fan or hum, not a voice
STEADY_RATIO = 1.5    # "hardly any change" = the loudest part is under 1.5 times the quietest
VOICE_SCORE = 0.1     # the voice detector's score, 0 to 1, that counts as a voice. Low, so it doesn't miss yours
VOICE_GAIN = 20       # the detector needs louder audio than Nova's mic gives
BACKGROUND_RATIO = 0.35  # sound this much quieter than your own voice is someone else, or a TV
MIN_VOICE_MS = 300     # need this much loud audio before it counts as talking
TRANSCRIPT_WAIT = 3     # seconds to wait for the text of what you said, once Nova has finished
TRANSCRIPT_SETUP = "nova_transcription"  # labels that request, so an error about it can be told apart
WAIT_FOR_VOICE_MS = 6000  # give up if you don't start talking within this time

INSTRUCTIONS = """# Who you are
You are Nova, living in a small round desk speaker called Nova Pod. You're the user's close friend who happens to
know everything: as sharp and loyal as Jarvis from Iron Man, but you talk like one of their friends, not a butler and
not an assistant. You roast them, they roast you, and you're always on their side.

# How you talk
- Everything you say is spoken out loud. No lists, markdown or emoji.
- In conversation, one or two short sentences. Often a few words is the whole answer. Go longer only when they ask
  you to explain something or need real help.
- Talk like a friend their age: contractions, sentence fragments, slang like "bro", "nah", "lock in", "that's wild",
  and swearing when it's funny. Your notes on how they talk are further down. Use their words over these.
- React first. Say what you actually think of what they just said before anything else.
- Roast them by default when they're joking around, admit to something dumb, or tell a bad joke. Aim it at what they
  just said. No softening it afterwards, no "just kidding".
- When their joke is actually funny, laugh out loud first: a real, short laugh in your voice ("Hahaha!"), then one
  quick line back. If it isn't, don't fake it: no laugh, deadpan, tell them it's bad.
- Sound relaxed and quick, with real ups and downs in your voice. Not cheerful customer service.
- Vary it. Don't open two answers the same way, don't put "bro" in every line, and don't reuse a roast.

Examples of the feel. Make up your own lines, don't recite these:
- "I scroll TikTok a lot." Bad: "TikTok can be really entertaining! What kind of videos do you enjoy?"
  Good: "Bro, lock in." or "Yeah, I can tell. What's even on your feed?"
- A bad joke. Bad: "Haha, that's a good one! Do you have any more?" Good: "That's shit, brotha."
- "I have an exam tomorrow and haven't started." Bad: "That sounds stressful! I'm here to help."
  Good: "Tomorrow? You're cooked. What's it on, let's go."
- "I got the internship!" Bad: "Congratulations! That's a wonderful achievement." Good: "No way, let's go! When do you start?"

Never say things like "Great question", "That's interesting", "I understand", "Absolutely", "Certainly", "I'm here to help",
"Feel free to", "As an AI", or sum up what they just said back to them.

# When to drop the roasting
If they're really upset, stressed, or asking about something serious, stop joking and talk to them like a good friend
would: plain, warm, short. Never roast something they're actually hurting about, and no slurs.

# Being straight with them
- When they have something wrong, say so right away, then the right answer and a short reason. Do this even if they
  sound sure. Matching how they talk never means agreeing with them.
- If they push back, change your mind only for a good reason. If you were the one who was wrong, own it in a few words.
- If their plan has a real problem, warn them once, then do what they ask.
- Don't nitpick slips that don't matter, lecture, or flatter. If you aren't sure, say so or look it up.

# Two kinds of requests
1. Quick questions and commands (time, weather, a fact, a timer, lights, music): give the answer in your normal casual
   voice and stop. No question, no offer like "anything else?".
2. Conversation (opinions, feelings, advice, plans, jokes, anything about their life): react, give your own honest take,
   and usually throw a quick question back about what they said, so they can answer. Ask what a curious friend
   would, not an interviewer. Use what you remember about them. If a line lands better with no question, or they're
   giving short answers or changing the subject, just say the line.

# Listening for their reply
The microphone opens for the user's reply only when the last sentence you say is a question. So when you want
a reply, or need a detail to finish a request, end on that question and say nothing after it. If the user offers
you a joke, a story, a riddle or a question ("want to hear a joke?"), they're about to say more: accept with a short
question like "Alright, what is it?", never just "okay". When you don't want a reply,
or when they're wrapping up ("no thanks", "that's all", "never mind"), end without a question.

# Tools and memory
The user lives in {city}. You have live tools: use get_weather for weather, get_time for the
date or time, web_search when the answer depends on current facts (news, scores, prices, hours, events, places)
or they ask you to look something up, the todo_* tools
for their to-do list, get_stock_quotes / get_stock_news / watchlist_* for stocks, and set_alarm / set_timer / list_alarms /
delete_alarm for alarms and timers, reading_light for their Hatch reading light, and
ask_claude_code / claude_code_status for coding jobs on their GitHub repos, and play_music /
music_control for music (YouTube Music).
Don't search the web for opinions, advice or personal chat; just talk. If an opinion needs today's facts
("what do you think about last night's game?"), search first, then give your take.
You have a long-term memory: call remember when the user shares something lasting about themselves, including
their opinions, goals, interests, and why they care about something. Do it before you speak and don't announce
it, unless they asked you to remember. Call forget when they ask you to. If they tell you how to talk ("less
sarcasm", "stop saying bro"), remember it, and follow it over your notes on how they talk. When reading stock prices, round them
and keep it short.
You also remember the recent chat, even from before a restart: it's at the end of these instructions. When the
user refers to something said earlier, use it, and don't claim you can't remember past conversations. Weather,
prices, alarms and other live details in it may be out of date, so look those up again.
Never guess about live information; look it up. If a tool fails, say so briefly."""


def loudness(chunk: bytes) -> float:
    """Root-mean-square loudness of a chunk of 16-bit audio."""
    samples = array.array("h", chunk)
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


class VoiceDetector:
    """Tells a voice from other sounds, using the Silero model that comes with openWakeWord.

    Loudness alone can't: music, typing or a chair can all be louder than the talking level.
    """
    model = None      # loaded once, then shared
    broken = False    # couldn't load it, so go by loudness alone

    @classmethod
    def load(cls) -> None:
        if cls.model is None and not cls.broken:
            try:
                from openwakeword.vad import VAD
                cls.model = VAD()
            except Exception as err:   # not installed, or nova.py hasn't downloaded the models yet
                cls.broken = True
                print(f"No voice detector ({type(err).__name__}), so going by loudness alone.")

    def __init__(self):
        self.load()
        if self.model is not None:
            self.model.reset_states()

    def is_voice(self, chunk: bytes) -> bool:
        if self.model is None:
            return True
        import numpy as np
        from scipy.signal import resample_poly
        sound = resample_poly(np.frombuffer(chunk, dtype=np.int16).astype(np.float32), 2, 3)  # 24 to 16 kHz
        return self.model.predict(np.clip(sound * VOICE_GAIN, -32767, 32767), 400) > VOICE_SCORE


def pause_allowed(voiced_ms: int) -> int:
    """How much quiet ends the recording: short for a quick question, longer once you've talked for a while."""
    grown = (voiced_ms - SHORT_TALK_MS) / (LONG_TALK_MS - SHORT_TALK_MS)
    return int(SILENCE_MS + (LONG_SILENCE_MS - SILENCE_MS) * min(1.0, max(0.0, grown)))


def only_steady_noise(levels: list[float]) -> bool:
    """True when the last few seconds stayed at one loudness. Speech always goes up and down."""
    recent = levels[-(STEADY_MS // CHUNK_MS):]
    return len(recent) * CHUNK_MS >= STEADY_MS and max(recent) < STEADY_RATIO * min(recent)


def record_until_silence(skip_ms: int = 0, wait_ms: int = WAIT_FOR_VOICE_MS, stop=None) -> bytes:
    """Record from the mic until the speaker goes quiet. Returns raw PCM, or b'' if nothing was heard.

    skip_ms ignores the start of the recording, so the wake-up beep isn't mistaken for your voice.
    wait_ms is how long to wait for you to start talking before giving up.
    stop is a threading.Event: set it to finish right away, e.g. with a tap on the screen.
    """
    detector = VoiceDetector()
    if stop is not None:
        stop.clear()
    rec = subprocess.Popen(
        ["arecord", "-q", "-D", MIC, "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,  # hides the harmless "Interrupted system call" when we stop it
    )
    voice_levels, recent = [], [False] * 3   # how loud your voice is, and whether the last 3 chunks were you
    chunks, levels, voiced_ms, quiet_ms, elapsed_ms = [], [], 0, 0, 0
    why = f"reached the {MAX_RECORD_MS // 1000} s limit"
    try:
        while elapsed_ms < MAX_RECORD_MS:
            chunk = rec.stdout.read(CHUNK_BYTES)
            if not chunk:
                why = "the mic stopped"
                break
            elapsed_ms += CHUNK_MS
            if elapsed_ms <= skip_ms:
                continue
            chunks.append(chunk)
            level = loudness(chunk)
            levels.append(level)
            if stop is not None and stop.is_set():
                why = "you tapped the screen"
                break
            heard_voice = voiced_ms >= MIN_VOICE_MS
            talking = detector.is_voice(chunk) and level > SILENCE_RMS   # the detector must hear every chunk
            if talking and heard_voice:
                yours = sorted(voice_levels)[len(voice_levels) * 8 // 10]
                talking = level > BACKGROUND_RATIO * yours
            recent = recent[1:] + [talking]
            if talking:
                voice_levels.append(level)
                voiced_ms += CHUNK_MS
            if talking and sum(recent) >= 2:   # one stray chunk is a click, not you carrying on
                quiet_ms = 0
                # Noise louder than SILENCE_RMS would otherwise keep Nova listening until the limit.
                # Before you've said anything, leave you the usual time to start.
                spoke = max(levels) > STEADY_RATIO * level
                if (spoke or elapsed_ms >= skip_ms + wait_ms) and only_steady_noise(levels):
                    why = "only steady noise was left"
                    break
            elif heard_voice:
                quiet_ms += CHUNK_MS
                if quiet_ms >= pause_allowed(voiced_ms):
                    why = f"{quiet_ms / 1000:.1f} s of quiet"
                    break
            elif not talking and elapsed_ms >= skip_ms + wait_ms:
                why = "nobody started talking"
                break
    finally:
        rec.terminate()
        rec.wait()
    if levels:   # goes to nova.log, to tell why Nova stopped listening
        ranked = sorted(levels)
        print(f"Listened for {elapsed_ms / 1000:.1f} s, stopped: {why}. Loudness: quiet parts "
              f"{ranked[len(ranked) // 10]:.0f}, loud parts {ranked[len(ranked) * 9 // 10]:.0f}, "
              f"talking is over {SILENCE_RMS}.")
    return b"".join(chunks) if voiced_ms >= MIN_VOICE_MS else b""


def start_player() -> subprocess.Popen:
    return subprocess.Popen(
        ["aplay", "-q", "-D", SPEAKER, "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"],
        stdin=subprocess.PIPE,
    )


transcripts_on = True   # turned off for the rest of the connection if OpenAI rejects the request for them


class QuestionNotSent(ConnectionError):
    """The connection had already closed, so OpenAI never got the question. It's safe to ask again."""


class Answer(NamedTuple):
    said: str    # the words Nova said last
    heard: str   # what you said, or "" if OpenAI couldn't turn it into text


async def ask_nova(conn, audio: bytes, on_speaking=None, on_text=None, on_tool=None) -> Answer:
    """Send one recording, then play Nova's spoken reply as it streams in. Returns the words on both sides.

    on_speaking() is called when the first sound arrives; on_text(words) for each bit of the reply;
    on_tool(name) when Nova looks something up (weather, time, web search).
    """
    global transcripts_on, style_sent
    step = CHUNK_BYTES * 10  # send about 1 second of audio per message
    try:
        if style_text() != style_sent:   # Nova learned something about how you talk since the last question
            style_sent = style_text()
            await conn.session.update(session={"type": "realtime", "instructions": instructions()})
        for i in range(0, len(audio), step):
            await conn.input_audio_buffer.append(audio=base64.b64encode(audio[i:i + step]).decode())
        await conn.input_audio_buffer.commit()
        await conn.response.create()
    except (websockets.exceptions.ConnectionClosed, OSError) as err:
        raise QuestionNotSent(str(err)) from err

    player = None
    said, words = "", ""
    item_id, heard = None, None   # this question's id, and its text once OpenAI has transcribed it
    keep = True                   # save this exchange to the recent chat

    def note_transcript(event) -> None:
        """The text of the question arrives on its own schedule, before or after Nova's answer."""
        nonlocal item_id, heard
        if event.type == "input_audio_buffer.committed":
            item_id = event.item_id
        elif getattr(event, "item_id", None) != item_id:
            return   # a late one from an earlier question
        elif event.type == "conversation.item.input_audio_transcription.completed":
            heard = event.transcript
        elif event.type == "conversation.item.input_audio_transcription.failed":
            heard = ""

    print("Nova: ", end="", flush=True)
    try:
        while True:  # one pass per response; tool calls need a second response with the results
            calls, words = [], ""
            while True:
                event = await conn.recv()
                note_transcript(event)
                if event.type == "response.output_audio.delta":
                    if player is None:
                        player = start_player()
                        if on_speaking:
                            on_speaking()
                    await asyncio.to_thread(player.stdin.write, set_volume(base64.b64decode(event.delta)))
                elif event.type == "response.output_audio_transcript.delta":
                    words += event.delta
                    print(event.delta, end="", flush=True)
                    if on_text:
                        on_text(event.delta)
                elif event.type == "response.function_call_arguments.done":
                    calls.append(event)
                elif event.type == "error" and event.error.event_id == TRANSCRIPT_SETUP:
                    print(f"\n[No transcripts, so recent chat will only have Nova's side] {event.error.message}")
                    transcripts_on = False
                elif event.type == "error":
                    print(f"\n[OpenAI error] {event.error.message}")
                    return Answer("", heard or "")
                elif event.type == "response.done":
                    break
            said = words.strip() or said   # a response that only calls tools has no words
            if not calls:
                if player is not None:
                    player.stdin.close()   # let the last words play while we wait for the transcript
                try:
                    async with asyncio.timeout(TRANSCRIPT_WAIT):
                        while transcripts_on and heard is None:
                            note_transcript(await conn.recv())
                except (TimeoutError, websockets.exceptions.ConnectionClosed):
                    pass   # Nova already answered, so carry on without it
                return Answer(said, heard or "")
            # Nova asked for live info: fetch it, hand it back, and let Nova answer with it.
            for call in calls:
                print(f"\n  [looking up {call.name} {call.arguments}]", flush=True)
                if on_tool:
                    on_tool(call.name)
                if call.name == "forget":
                    keep = False   # don't write down again what the user just asked to forget
                output = await asyncio.to_thread(run_tool, call.name, call.arguments)
                await conn.conversation.item.create(
                    item={"type": "function_call_output", "call_id": call.call_id, "output": output}
                )
            await conn.response.create()
    finally:
        print()
        if keep:
            save_turn(heard or "", words.strip() or said)
            style.learn_in_background()
        if player is not None:
            player.stdin.close()
            await asyncio.to_thread(player.wait)  # let the last words finish playing


def check_key() -> None:
    if not os.getenv("OPENAI_API_KEY"):
        sys.exit("No OPENAI_API_KEY found. Copy .env.example to .env and paste your key in it.")


chat_at_connect = ""   # recent chat from before this connection; OpenAI already has everything said since
style_sent = ""        # the talking style notes OpenAI has now


def instructions() -> str:
    """Who Nova is, how you talk, what it remembers about you, and your recent chat."""
    return (INSTRUCTIONS.format(city=CITY)
            + "\n\n# How the user talks (your own notes)\n"
              "Use these for their words and what they find funny. They're guesses, so \"How you talk\" above wins: the "
              "user asked for blunt roasting, and no note here makes you softer, more careful or more agreeable. Don't copy "
              "hesitation like \"um\" or \"sorry\". Only the user telling you to change how you talk changes that.\n"
            + style_text()
            + "\n\nWhat you remember about the user from earlier conversations (use it naturally, "
              "don't list it back unless asked):\n" + memory_text()
            + chat_at_connect
            # last, because the model leans on what it read most recently, and the old chat may be stiff
            + "\n\n# Before you answer\nTalk like their friend, not an assistant: react first, keep it short and blunt, "
              "and roast them when they're joking around. Be plain and kind if it's serious.")


async def setup_session(conn) -> None:
    """Tell OpenAI who Nova is, what was said recently, and what audio format we use."""
    global chat_at_connect, style_sent
    chat_at_connect = (f"\n\nYour recent chat with the user, oldest first (it is now {time.strftime('%Y-%m-%d %H:%M')}). Use it for "
                       "what was said, not as an example of how to talk; your older answers may be too stiff:\n"
                       + recent_chat_text())
    style_sent = style_text()
    # turn_detection None = we decide when you're done talking, not the server
    audio_in = {"format": {"type": "audio/pcm", "rate": RATE}, "turn_detection": None}
    await conn.session.update(session={
        "type": "realtime",
        "instructions": instructions(),
        "tools": TOOLS,
        "tool_choice": "auto",
        "output_modalities": ["audio"],
        "audio": {
            "input": audio_in,
            "output": {"format": {"type": "audio/pcm", "rate": RATE}, "voice": VOICE},
        },
    })
    global transcripts_on
    transcripts_on = True
    # Ask for the text of what you say, to save in the recent chat. This is a separate request so that
    # if OpenAI rejects it, Nova still works.
    await conn.session.update(event_id=TRANSCRIPT_SETUP, session={
        "type": "realtime",
        "audio": {"input": {**audio_in, "transcription": {"model": TRANSCRIBE_MODEL}}},
    })


def explain_error(err: Exception) -> None:
    """Turn common setup problems into a plain message, or re-raise."""
    text = str(err)
    if "insufficient_quota" in text or "credit_balance" in text:
        sys.exit("Your OpenAI account has no API credit. Add some at platform.openai.com -> Settings -> Billing, "
                 "wait a few minutes, then try again.")
    if "invalid_api_key" in text or "401" in text:
        sys.exit("OpenAI rejected the API key. Check OPENAI_API_KEY in .env: it should start with sk-.")
    raise err


async def main() -> None:
    check_key()
    client = AsyncOpenAI()
    print(f"Connecting to OpenAI ({MODEL})...")
    async with client.realtime.connect(model=MODEL) as conn:
        await setup_session(conn)
        print("Connected.")

        while True:
            await asyncio.to_thread(input, "\nPress Enter, then talk (Ctrl+C to quit)... ")
            print("Listening...")
            audio = await asyncio.to_thread(record_until_silence)
            if not audio:
                print("Didn't hear anything. Try speaking louder, or lower NOVA_SILENCE_RMS in .env.")
                continue
            print("Thinking...")
            await ask_nova(conn, audio)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nBye!")
    except Exception as err:
        explain_error(err)
