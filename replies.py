"""Decide when Nova should wait for your reply, and whether what it heard really was one.

Nova's mic sits next to its own speakers, so anything it records without the wake word
is checked first. Otherwise Nova can end up answering room noise or itself.
"""
import asyncio
import io
import os
import re
import wave
from difflib import SequenceMatcher

TRANSCRIBE_MODEL = os.getenv("NOVA_TRANSCRIBE_MODEL", "gpt-transcribe")
CHECK_SECONDS = 5     # if the check takes longer than this, trust the recording
RATE = 24000          # same as talk.py


def expects_reply(said: str) -> bool:
    """True when the last thing Nova said is a question."""
    return said.rstrip(" \n\"'”’)*").endswith(("?", "？", "؟"))


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower().replace("’", "").replace("'", ""))


def sounds_like_nova(heard: str, said: str) -> bool:
    """True when the recording is mostly Nova's own sentence played back.

    Short replies never count, because "hip hop" is a fair answer to "jazz or hip hop?".
    """
    mine, novas = _words(heard), _words(said)
    if len(mine) < 5:
        return False
    blocks = SequenceMatcher(None, mine, novas, autojunk=False).get_matching_blocks()
    return sum(b.size for b in blocks) / len(mine) >= 0.8


def _wav(pcm: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(pcm)
    return out.getvalue()


async def is_real_reply(client, pcm: bytes, said: str) -> bool:
    """Turn the recording into text and reject it if there are no words or it's Nova's own voice."""
    try:
        result = await asyncio.wait_for(
            client.audio.transcriptions.create(model=TRANSCRIBE_MODEL, file=("reply.wav", _wav(pcm), "audio/wav")),
            CHECK_SECONDS)
    except Exception as err:  # never ignore the user just because the check failed
        print(f"Couldn't check the reply ({type(err).__name__}), using it anyway.")
        return True
    heard = result.text.strip()
    if not _words(heard):
        print("Only heard noise.")
        return False
    if sounds_like_nova(heard, said):
        print(f"Heard myself: {heard}")
        return False
    print(f"You: {heard}")
    return True
