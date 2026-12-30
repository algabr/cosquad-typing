# Voice Typing

Speak English or Arabic and the text goes where your cursor is: a terminal, a browser or any other app. Everything runs
on this computer. Recordings are never saved, and the microphone is open only while you record.

## Use

1. Start **Voice Typing** from the applications menu. A small bar appears and stays on top of the other windows.
2. Click where the text should go.
3. **Hold Ctrl+Shift+Space while you speak**, and let go to finish. Or tap it to start and tap it again to finish. A click
   on the microphone in the bar does the same.
4. The text appears at your cursor. Enter is never pressed for you.

The bar: **microphone** (red while recording) | **status** | **language** | **settings** | **quit**. While you record, the last
two are **finish** (✓) and **cancel** (✕), which takes the text away again. Drag the bar to move it. Right-click it for a
quick menu.

The settings have four pages: **General** (shortcut, language, start at login, hide the bar), **Writing style**, **My words** and
**Recent texts**.

### Writing styles

Choose one in the settings; the page shows an example of each:

| Style | When the text is written | Good to know |
|---|---|---|
| **While I speak: careful** (usual) | About 2 seconds behind you | Wrong words are corrected after each sentence and at the end |
| **While I speak: fast** | Every word at once | Words are often deleted and written again |
| **When I finish** | In one go at the end | Nothing is ever deleted |

The final text is the same in all three. The app corrects with Backspace, and only text it has just written: if you type or
click while you speak, everything before that stays as it is, and you can copy the correct text from **Recent texts**.
**If you change windows** before the text is complete, it stops writing there and copies the whole text instead.

### More

- **My words:** correct what it often gets wrong. Give the words it writes and the words you want, such as
  `engine x` and `nginx`. Select the wrong words in your last text, type them, or click the first box and say them.
  Capital letters and Arabic spellings such as ا/أ and ه/ة don't matter in the first box; the second is used exactly.
- **Write commands in terminals** (page Writing style): one sentence is written like a command: `list all files`, not
  `List all files.` Several sentences are left as they are. VS Code isn't included, since its editor and terminal look the
  same from outside.
- **Shortcut:** click **Change** and press the new keys.
- **Recent texts** has the last 10, to copy again; they are forgotten when you quit.
- **The icon in your panel** shows or hides the bar.
- **Language:** AUTO, EN (English) or AR (Arabic). AUTO needs about 3 seconds of speech to be reliable, so choose the language
  for short phrases. Each recording is in one language.
- **Nothing is heard?** The green bars move when the microphone hears something. In VMware, check that the sound card is
  connected and that the host lets VMware use the microphone.
- A recording stops by itself after 10 minutes.

Check numbers, times and names before you send: they are the most common mistakes. Needs an X11 desktop.

## Install, update and remove

    sudo apt install ./voice-typing_0.5.0_amd64.deb
    sudo apt remove voice-typing

From 0.2.0 on, the app restarts itself a few seconds after an update.

## Build

    export RUSTUP_HOME=$PWD/../.rust/rustup CARGO_HOME=$PWD/../.rust/cargo
    (cd engine && ../../.rust/cargo/bin/cargo build --release)
    packaging/build-deb.sh

- `engine/`: the recognizer, a Rust program built on [tinyasr](https://github.com/dkaraush/tinyasr) (`../tinyasr`)
- `app/`: the bar, shortcut, microphone and writing (Python, PyQt6)
- `tests/`: `test_text.py` checks the text rules, `test_desktop.py` tries the app on invisible desktops. The clips are from
  [FLEURS](https://huggingface.co/datasets/google/fleurs) (CC BY 4.0)

GPL-3.0-or-later, like tinyasr.
