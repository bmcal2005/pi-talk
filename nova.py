#!/usr/bin/env python3
"""Nova Pod, hands-free.

Say the wake word, wait for the beep, ask your question, and Nova answers out loud.
Until your own "Habibi" model is trained, the wake word is "hey Jarvis".

Run it:   python nova.py
Quit:     Ctrl+C
"""

import asyncio
import math
import os
import struct
import subprocess
import time
from pathlib import Path

import numpy as np
import openwakeword
import websockets.exceptions
from openai import AsyncOpenAI
from openwakeword.model import Model

import claude_code
import music
import replies
from talk import (MIC, MODEL, SPEAKER, QuestionNotSent, VoiceDetector, ask_nova, set_volume, check_key, explain_error,
                  record_until_silence, setup_session)

TOOL_WORDS = {"get_weather": "Checking the weather...", "get_time": "Checking the time...",
              "web_search": "Searching the web...", "get_stock_quotes": "Checking stocks...", "get_stock_news": "Reading stock news...",
              "get_todo_list": "Checking your list...",
              "remember": "Remembering that...", "reading_light": "Talking to your Hatch...", "ask_claude_code": "Sending it to Claude...",
              "claude_code_status": "Checking on Claude...", "play_music": "Finding that song...", "forget": "Forgetting that..."}

# After Nova answers, it keeps listening this long for a follow-up question (0 turns it off)
FOLLOW_UP_MS = int(float(os.getenv("NOVA_FOLLOW_UP_SECONDS", "0")) * 1000)   # off: say the wake word every time

# When it's your turn to talk (Nova asked something or said "go ahead"), it waits this long for you to start,
# without the wake word (0 turns it off)
REPLY_MS = int(float(os.getenv("NOVA_REPLY_SECONDS", "8")) * 1000)

# NOVA_WAKE_MODEL is either a built-in name (hey_jarvis, alexa, hey_mycroft)
# or the path to your own trained model file, e.g. models/habibi.onnx
# Default is "hey jarvis". Your trained Habibi model is kept: NOVA_WAKE_MODEL=models/habibi.onnx turns it on.
WAKE_MODEL = os.getenv("NOVA_WAKE_MODEL") or "hey_jarvis"
WAKE_THRESHOLD = float(os.getenv("NOVA_WAKE_THRESHOLD", "0.5"))  # 0 to 1; raise it if Nova wakes up by itself

WAKE_RATE = 16000     # openWakeWord listens at 16 kHz
FRAME = 1280          # 80 ms of audio per check

RESEND_SECONDS = 60   # a question that hit a closed connection is asked again if we reconnect within this time


def load_wake_model() -> tuple[Model, str]:
    """Load the wake word model, downloading the built-in ones the first time."""
    if WAKE_MODEL.endswith((".onnx", ".tflite")):
        path = Path(WAKE_MODEL)
        if not path.exists():
            raise SystemExit(f"Wake word model not found: {path}")
        openwakeword.utils.download_models(["hey_jarvis"])  # also fetches the shared feature models
        model = Model(wakeword_models=[str(path)], inference_framework="onnx")
        return model, path.stem.replace("_", " ").title()   # models/habibi.onnx -> "Habibi"
    openwakeword.utils.download_models([WAKE_MODEL])
    model = Model(wakeword_models=[WAKE_MODEL], inference_framework="onnx")
    return model, WAKE_MODEL


def wait_for_wake_word(model: Model, trigger=None) -> None:
    """Listen at 16 kHz until the wake word is heard, or until trigger (a threading.Event) is set. Blocks."""
    model.reset()
    if trigger is not None:
        trigger.clear()
    rec = subprocess.Popen(
        ["arecord", "-q", "-D", MIC, "-f", "S16_LE", "-r", str(WAKE_RATE), "-c", "1", "-t", "raw"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        while True:
            chunk = rec.stdout.read(FRAME * 2)
            if len(chunk) < FRAME * 2:
                raise RuntimeError("The microphone stopped sending audio. Is it still plugged in?")
            if trigger is not None and trigger.is_set():
                return
            scores = model.predict(np.frombuffer(chunk, dtype=np.int16))
            if max(scores.values()) >= WAKE_THRESHOLD:
                return
    finally:
        rec.terminate()
        rec.wait()


def beep(freq: float = 880, seconds: float = 0.15) -> None:
    """Play a short tone so you know Nova is listening."""
    rate = 24000
    n = int(rate * seconds)
    fade = int(rate * 0.01)
    samples = []
    for i in range(n):
        env = min(1.0, i / fade, (n - i) / fade)  # fade in and out, no clicks
        samples.append(int(8000 * env * math.sin(2 * math.pi * freq * i / rate)))
    subprocess.run(
        ["aplay", "-q", "-D", SPEAKER, "-f", "S16_LE", "-r", str(rate), "-c", "1", "-t", "raw"],
        input=set_volume(struct.pack(f"<{n}h", *samples)),
        stderr=subprocess.DEVNULL,
    )


async def run(on_state=None, on_text=None, trigger=None) -> None:
    """Nova's main loop. The home screen app passes callbacks to show what Nova is doing.

    on_state(state, detail) gets: loading, connecting, idle, listening, thinking, speaking, reconnecting.
    on_text(words) gets Nova's reply as it is spoken.
    trigger is a threading.Event: set it to wake Nova without the wake word (e.g. a tap on the screen),
    or while it's listening to say you've finished.
    """
    def state(name, detail=""):
        if on_state:
            on_state(name, detail)

    check_key()
    print("Loading the wake word model...")
    state("loading")
    model, wake_name = await asyncio.to_thread(load_wake_model)
    wake_words = wake_name.replace("_", " ")
    await asyncio.to_thread(VoiceDetector.load)   # now, so the first question doesn't wait for it
    client = AsyncOpenAI()
    unsent, unsent_at = b"", 0.0   # a question OpenAI never got because the connection had closed

    while True:  # reconnect if OpenAI ends the session (they time out after a while)
        print(f"Connecting to OpenAI ({MODEL})...")
        state("connecting")
        try:
            async with client.realtime.connect(model=MODEL) as conn:
                await setup_session(conn)
                while True:
                    audio, unsent = unsent, b""
                    resending = bool(audio)
                    if audio and time.monotonic() - unsent_at > RESEND_SECONDS:
                        audio = b""   # too old, you've moved on
                    if not audio:
                        print(f'\nSay "{wake_words}" to wake Nova (Ctrl+C to quit)...')
                        music.duck(False)   # music back to normal while waiting
                        state("idle", wake_words)
                        await asyncio.to_thread(wait_for_wake_word, model, trigger)
                        music.duck(True)    # music quiet while Nova listens and talks
                        await asyncio.to_thread(beep)
                        print("Listening...")
                        state("listening")
                        audio = await asyncio.to_thread(record_until_silence, 400, stop=trigger)  # skip the beep
                        if not audio:
                            print("Didn't hear a question.")
                            await asyncio.to_thread(beep, 440)
                            continue
                    # Keep the conversation going: if it's your turn to talk, listen for the reply without
                    # needing the wake word again. Other answers end here, unless FOLLOW_UP_MS is set.
                    asked_at = None   # when Nova last asked to confirm a Claude job
                    while audio:
                        print("Thinking...")
                        state("thinking")
                        said, heard = await ask_nova(conn, audio, on_speaking=lambda: state("speaking"), on_text=on_text,
                                                     on_tool=lambda name: state("thinking", TOOL_WORDS.get(name, "")))
                        if claude_code.awaiting_confirmation() and claude_code.pending["at"] != asked_at:
                            # Nova just asked "should I go ahead?": hear the answer without the wake word
                            asked_at = claude_code.pending["at"]
                            await asyncio.to_thread(beep, 1320, 0.08)
                            print("Waiting for yes or no...")
                            state("listening")
                            audio = await asyncio.to_thread(record_until_silence, 200, 8000, stop=trigger)
                            if not audio:
                                claude_code.pending.update(task=None, at=0.0)
                            continue
                        claude_code.pending.update(task=None, at=0.0)   # said no: forget the job
                        asked = REPLY_MS > 0 and replies.expects_reply(said, heard)
                        wait_ms = max(REPLY_MS, FOLLOW_UP_MS) if asked else FOLLOW_UP_MS
                        if wait_ms <= 0:
                            break
                        await asyncio.to_thread(beep, 1320, 0.08)  # short high blip = still listening
                        print(f"Your turn. (listening for {wait_ms // 1000} s)")
                        state("listening", "Your turn...")
                        audio = await asyncio.to_thread(record_until_silence, 400, wait_ms, stop=trigger)
                        if audio:
                            state("thinking")
                            if not await replies.is_real_reply(client, audio, said):
                                break   # noise or Nova's own voice: back to waiting for the wake word
        except (websockets.exceptions.ConnectionClosed, OSError) as err:
            resend = isinstance(err, QuestionNotSent) and not resending   # only try each question twice
            if resend:
                unsent, unsent_at = audio, time.monotonic()
            text = str(err)
            if "insufficient_quota" in text or "credit_balance" in text or "invalid_api_key" in text:
                explain_error(err)
            if resend:
                print("The connection had timed out. Reconnecting to ask your question...")
                state("reconnecting")
                continue
            print(f"Lost the connection to OpenAI ({type(err).__name__}). Reconnecting in 3 seconds...")
            state("reconnecting")
            await asyncio.sleep(3)


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\nBye!")
