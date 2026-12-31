# Work of others in Cosquad Typing

Cosquad Typing itself is under the GPL-3.0-or-later (see `LICENSE`). It uses the
following. The full texts of the other licenses are in `licenses/`.

| What | Where it is | License |
|---|---|---|
| [tinyasr](https://github.com/dkaraush/tinyasr), the speech recognition | Compiled into `voice-engine`. Its source is in `engine/tinyasr` | GPL-3.0-or-later |
| [TinyASR models](https://huggingface.co/TelegramMessenger/TinyASR) by Telegram: the language files and `tinylid.bin`, which tells languages apart (made from OpenAI's Whisper tiny, MIT) | `tinylid.bin` is in the package. The app downloads the language files | Apache-2.0 |
| [Silero VAD](https://github.com/snakers4/silero-vad), which finds speech in the sound (`silero_vad.onnx`) | In the package | MIT |
| [FLEURS](https://huggingface.co/datasets/google/fleurs) by Google: the recordings in `tests/clips` and the two voices in the video `docs/cosquad-typing.mp4` | Only in the source code, for the tests and the video | CC BY 4.0 |

PyQt6 (GPL-3.0), PipeWire, xdotool and the other programs it needs come from your Linux distribution.
