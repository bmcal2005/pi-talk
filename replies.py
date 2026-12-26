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


# Nova telling you to go on, without asking a question: "Sure, let's hear it."
_GO_ON = re.compile(
    r"\b(go ahead|go for it|go on|hit me|fire away|shoot|lay it on me|bring it on|try me|do your worst|"
    r"let(s| us| me) (hear|have) (it|one|your|this|that)|tell me|im (listening|ready|all ears|curious)|all ears|"
    r"ready when you are|your turn|you have my (full |undivided )?attention)\b")

# You announcing that there's more to come: "Want to hear a joke?", "Can I ask you something?"
_MORE_TO_COME = re.compile(
    r"((?<!\bi )(?<!\bid )\b(want|wanna|like|ready) (to )?(hear|know) (a|an|another|my|something|this|about my)\b"
    r"|\b(can|could|may|let|lemme|gonna|going to|want to|want|wanna)( i| me to| me)? (tell|ask|show) (you |u )?"
    r"((a (quick )?|another )(joke|story|riddle|secret)\b|(something|a (quick )?question|another one)$)"
    r"|\bi(ve)? (got|have) ((a|an|another) (\w+ )?(joke|story|riddle)\b|(a|another) (quick )?question( for you)?$|one for you$)"
    r"|\bguess (what|who)$|\bknock knock$)")


def expects_reply(said: str, heard: str = "") -> bool:
    """True when it's your turn to talk.

    That's when Nova's last sentence is a question or tells you to go on, or when you (heard) said
    there's more to come, like offering a joke, and Nova gave a short answer such as "Okay."
    """
    if said.rstrip(" \n\"'”’)*").endswith(("?", "？", "؟")):
        return True
    sentences = [s for s in re.split(r"[.!…\n]+", said) if _words(s)]
    if not sentences:
        return False
    last = _words(sentences[-1])
    # "Tell me if you need anything" and long sentences are goodbyes or advice, not an invitation
    if len(last) <= 10 and not {"if", "whenever"} & set(last) and _GO_ON.search(" ".join(last)):
        return True
    return len(_words(said)) <= 12 and bool(_MORE_TO_COME.search(" ".join(_words(heard))))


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
