#!/usr/bin/env python3
"""Show how loud the mic hears you, to tune NOVA_SILENCE_RMS.

Run it, stay quiet for a few seconds, then talk. Set NOVA_SILENCE_RMS in .env
to a number between the quiet level and the talking level. Ctrl+C to stop.
"""

import subprocess

from talk import CHUNK_BYTES, MIC, RATE, loudness

rec = subprocess.Popen(
    ["arecord", "-q", "-D", MIC, "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"],
    stdout=subprocess.PIPE,
)
try:
    while chunk := rec.stdout.read(CHUNK_BYTES * 3):
        level = int(loudness(chunk))
        print(f"{level:6d} " + "#" * min(level // 100, 60))
except KeyboardInterrupt:
    pass
finally:
    rec.terminate()
