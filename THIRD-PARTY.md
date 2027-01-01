# Work of others in Cosquad Typing

Cosquad Typing itself is under the GPL-3.0-or-later (see `LICENSE`). It uses the
following. The full texts of the other licenses are in `licenses/`.

| What | Where it is | License |
|---|---|---|
| [tinyasr](https://github.com/dkaraush/tinyasr), the speech recognition | Compiled into `voice-engine`. Its source is in `engine/tinyasr` | GPL-3.0-or-later |
| [TinyASR models](https://huggingface.co/TelegramMessenger/TinyASR) by Telegram: the language files and `tinylid.bin`, which tells languages apart (made from OpenAI's Whisper tiny, MIT) | `tinylid.bin` is in the package. The app downloads the language files | Apache-2.0 |
| [Silero VAD](https://github.com/snakers4/silero-vad), which finds speech in the sound (`silero_vad.onnx`) | In the package | MIT |
| [FLEURS](https://huggingface.co/datasets/google/fleurs) by Google: the recordings in `tests/clips` and the two voices in the video `docs/cosquad-typing.mp4` | Only in the source code, for the tests and the video | CC BY 4.0 |

On Linux, PyQt6 (GPL-3.0), PipeWire, xdotool and the other programs it needs come from your distribution.

The Windows installer also contains these, unchanged. Their licenses are in the folder `licenses` of the installed app:

| What | License | Source code |
|---|---|---|
| [Python](https://www.python.org) 3.14.10, with libffi | PSF License, MIT | [python.org](https://www.python.org/downloads/release/python-31410/) |
| [PyQt6](https://www.riverbankcomputing.com/software/pyqt/) 6.11.0 and PyQt6-sip 13.13.2 by Riverbank Computing | GPL-3.0, BSD-2-Clause | [PyQt6](https://pypi.org/project/PyQt6/6.11.0/#files), [sip](https://pypi.org/project/PyQt6-sip/13.13.2/#files) |
| [Qt](https://www.qt.io) 6.11.2 (Core, Gui, Network, Widgets) | LGPL-3.0 | [download.qt.io](https://download.qt.io/official_releases/qt/6.11/6.11.2/) |
| Runtime libraries of Microsoft Visual C++ | Microsoft's terms for redistributable files | |
