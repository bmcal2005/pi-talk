# Wake word

Nova listens for its wake word with [openWakeWord](https://github.com/dscripka/openWakeWord), which runs entirely on the Pi. The default is "hey Jarvis", one of openWakeWord's built-in words.

## Switching to "Habibi"

The repo includes a "Habibi" model I trained. To use it, add this to `.env` and run `./nova.sh restart`:

```bash
NOVA_WAKE_MODEL=models/habibi.onnx
```

The home screen will say `Say "Habibi"`. Remove the line to go back to "hey Jarvis". `alexa` and `hey_mycroft` also work as built-in names.

If it misses you, lower `NOVA_WAKE_THRESHOLD` to 0.35. If it wakes up by itself, raise it to 0.65.

## Training your own

You can train a new word in your browser, for free, without recording anything. The training notebook makes its own voice clips with text-to-speech.

1. Download [`training/habibi_wake_word.ipynb`](../training/habibi_wake_word.ipynb) from this repo.
2. Go to [Google Colab](https://colab.research.google.com), choose **File → Upload notebook**, and pick it.
3. In section 1, change the target word. Spell it the way it sounds, with underscores between the parts. "Habibi" is `ha_bee_bee`. Run the cell and listen to check it.
4. Choose **Runtime → Run all** and keep the tab open. It takes about an hour, then downloads an `.onnx` file. If Colab asks you to restart the session, do that and choose **Run all** again.
5. Put the file in Nova's `models/` folder and point `NOVA_WAKE_MODEL` at it. The file name becomes the name on the home screen, so `hey_nova.onnx` shows as "Hey Nova".

The notebook is openWakeWord's own training notebook with fixes for problems I hit in Colab in December 2026. If training is interrupted and then complains about missing or existing feature files, delete the `.npy` files in `/content/my_custom_model/<your word>/` and run section 3 again.

A longer phrase usually works better than a short word, because less everyday speech sounds like it.
