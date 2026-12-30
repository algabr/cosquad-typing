# Voice Typing

Speak English or Arabic and the text goes where your cursor is: a terminal, a browser or any other app. Everything runs
on this computer. Recordings are never saved, and the microphone is open only while you record.

## Use

1. Start **Voice Typing** from the applications menu.
2. Click where the text should go.
3. **Hold Ctrl+Shift+Space while you speak**, and let go to finish. Or tap it to start and tap it again to finish. The
   **Record** button does the same.
4. The text appears at your cursor. Enter is never pressed for you.

- **My words** (in the ⋮ menu): correct what it often gets wrong. Give the words it writes and the words you want, such as
  `engine x` and `nginx`. Select the wrong words in your last text, type them, or click the first box and say them.
  Capital letters and Arabic spellings such as ا/أ and ه/ة don't matter in the first box; the second is used exactly.
- **Terminal style:** in a terminal, one sentence is written like a command: `list all files`, not `List all files.`
  Several sentences are left as they are. VS Code isn't included, since its editor and terminal look the same from
  outside. Turn it off in Settings.
- **Settings** (in the ⋮ menu): choose another shortcut by pressing it, start the app when you log in, or show the bar
  only while you record.
- **Copy** copies the last text. ⋮ > *Copy a recent text* has the last 10; they are forgotten when you quit.
- **✕** throws a recording away.
- **The icon in your panel** shows or hides the bar, and is red while recording.
- **Language:** the button cycles through Auto, English and Arabic. Auto needs about 3 seconds of speech to be reliable,
  so choose the language for short phrases. Each recording is in one language.
- **If you change windows** before the text is ready, it is copied instead of pasted.
- **Move the bar** by dragging it.
- **Nothing is heard?** The green line moves when the microphone hears something. In VMware, check that the sound card is
  connected and that the host lets VMware use the microphone.
- A recording stops by itself after 10 minutes.

Check numbers, times and names before you send: they are the most common mistakes. Needs an X11 desktop.

## Install, update and remove

    sudo apt install ./voice-typing_0.3.0_amd64.deb
    sudo apt remove voice-typing

From 0.2.0 on, the app restarts itself a few seconds after an update.

## Build

    export RUSTUP_HOME=$PWD/../.rust/rustup CARGO_HOME=$PWD/../.rust/cargo
    (cd engine && ../../.rust/cargo/bin/cargo build --release)
    packaging/build-deb.sh

- `engine/`: the recognizer, a Rust program built on [tinyasr](https://github.com/dkaraush/tinyasr) (`../tinyasr`)
- `app/`: the window, shortcut, microphone and pasting (Python, PyQt6)

GPL-3.0-or-later, like tinyasr.
