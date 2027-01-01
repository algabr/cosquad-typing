# Cosquad Typing

**English** · [العربية](README.ar.md) · [中文](README.zh.md) · [Español](README.es.md)

> **Built on [TinyASR](https://huggingface.co/TelegramMessenger/TinyASR), the open-source speech recognition model by Telegram.**
> Cosquad Typing is an independent project and not an app by Telegram.

Speak, and the text goes where your cursor is: a terminal, a browser or any other app. It knows 73 languages. Each one is
downloaded once (30 to 40 MB); after that everything runs on this computer, without internet. Recordings are never saved,
and the microphone is open only while you record or test it.

**On Windows**

![Video: speaking English into Notepad and Arabic into a web page on Windows 11, then the settings](docs/cosquad-typing-windows.gif)

[Get this video with sound](../../raw/main/docs/cosquad-typing-windows.mp4) (60 seconds, 1.7 MB)

**On Linux**

![Video: speaking English into a terminal and Arabic into an editor, then the settings](docs/cosquad-typing.gif)

[Get this video with sound](../../raw/main/docs/cosquad-typing.mp4) (53 seconds, 1 MB)

**[Download](../../releases/latest)** for Windows 10 and 11, and for Debian, Ubuntu, Linux Mint and Kali. How to install it:
[below](#install-update-and-remove).

## Use

1. Start **Cosquad Typing** from the applications menu or the Start menu. The first time, a window helps you to choose your language, test the
   microphone and say a first sentence. Then a small bar stays on top of the other windows.
2. Click where the text should go.
3. **Hold Ctrl+Shift+Space while you speak**, and let go to finish. Or tap it to start and tap it again to finish. A click
   on the logo in the bar does the same.
4. The text appears at your cursor. Enter is never pressed for you.

The bar: **logo** (records; red while recording) | **status** | **language** | **settings** | **quit**. While you record, the last
two are **finish** (✓) and **cancel** (✕), which takes the text away again. Drag the bar to move it. Right-click it for a
quick menu.

The settings have five pages: **General** (shortcut, language, start at login, the bar's shape and colours), **Languages**,
**Writing style**, **My words** and **Recent texts**.

![The settings](docs/settings.png)

### Languages

- **Add** on the page Languages downloads a language, checks it and makes it ready; the app needn't be restarted. A lost
  connection is no problem: the download goes on where it stopped. **Remove** gives the space back.
- The language button in the bar shows your languages. **Automatic** chooses among them by itself. It needs about 3 seconds of
  speech to be reliable, so choose the language yourself for short phrases. Each recording is in one language.
- Some languages have variants, such as the Arabic dialects or traditional Chinese. Choose one next to **Remove**.
- "Very good", "Good", "Fair" and "Basic" come from tests by the makers of the models. Point at the word to see the number.
- Every added language needs about 50 MB of memory.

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
**If a window is very slow,** it can lose words. The app notices how slow it is and tells you; the full text is in **Recent
texts**.

### More

- **My words:** correct what it often gets wrong. Give the words it writes and the words you want, such as
  `engine x` and `nginx`. Select the wrong words in your last text, type them, or click the first box and say them.
  Capital letters and Arabic spellings such as ا/أ and ه/ة don't matter in the first box; the second is used exactly.
- **Write commands in terminals** (page Writing style): one sentence is written like a command: `list all files`, not
  `List all files.` Several sentences are left as they are. VS Code isn't included, since its editor and terminal look the
  same from outside.
- **Shortcut:** click **Change** and press the new keys.
- **Recent texts** has the last 10, to copy again; they are forgotten when you quit.
- **The bar's shape** (page General): the whole bar, only the round **logo** that opens when you point at it, or nothing
  until you record. The icon in your panel (on Windows: next to the clock) shows or hides the bar.
- **Colours:** dark, light, or automatic, like your desktop.
- **Language of the app:** its pages and messages are in English, Arabic, Chinese or Spanish. Automatic follows your system.
- **Nothing is heard?** The bars next to the time move when the microphone hears something. In VMware, check that the sound card is
  connected and that the host lets VMware use the microphone.
- A recording stops by itself after 10 minutes.

Check numbers, times and names before you send: they are the most common mistakes.

### On Windows

Everything above is the same. A few things are good to know:

- The text is typed as keys, so what you have in the clipboard stays there.
- While you dictate, the app watches the keyboard to notice your own typing. It doesn't save or send any of it, and stops when the
  text is written.
- Windows lets no app write into a program that **runs as administrator**. The app tells you and copies the text instead.
- **Windows doesn't let it use the microphone?** Allow it in the Windows settings: Privacy > Microphone > "Let desktop apps access
  your microphone".

### On Wayland

The app works on X11 desktops (such as Xfce and Cinnamon) and on Wayland desktops that have XWayland. On Wayland, programs can't see
your keys and windows, so a few things are different:

| | GNOME, KDE | Sway, labwc, Hyprland, niri, river |
|---|---|---|
| **Shortcut** | Your desktop asks once if the app may have it. Hold or tap | Add the line from the page General to the settings of your desktop. Tap to start and to finish |
| **Typing** | Your desktop asks once if the app may type. On GNOME, switch on "Allow Remote Interaction" | Works without a question |
| **Commands in terminals** | No: the desktop doesn't tell which app is in use | Yes |

- The text always appears **when you finish**, in one go. The other two writing styles need X11.
- If you say no, the text is only copied. The button **Allow** on the page General asks again.
- The app pastes with Shift+Insert. If a window doesn't take the text, the app says so and leaves the text in the clipboard.
- What you had in the clipboard comes back about a second later, or after up to 6 seconds if a window may still be busy.
- Tested with GNOME 51, KDE (KWin 6.7), Sway 1.12 and labwc 0.20. The lines for Hyprland, niri and river are untested.

## Install, update and remove

### Windows

Download the file that ends in `_windows.exe` from the [newest release](../../releases/latest) and open it. It installs the app for
you alone and asks for no administrator password. It is for Windows 10 and 11, 64-bit. On computers with an ARM processor it works
too, but the text comes a few seconds later.

Windows may show a blue window, **"Windows protected your PC"**, because the app isn't signed yet. Click **More info**, then **Run
anyway**. To be sure that you have the right file, compare its SHA-256 with the one on the release page:
`Get-FileHash <file>` in PowerShell.

To update, open the installer of the new version: it ends the running app by itself. To remove the app, use the list of apps in the
Windows settings. Your languages, words and settings are in `%LOCALAPPDATA%\Cosquad Typing`.

### Linux

Download the `.deb` file from the [newest release](../../releases/latest), open a terminal in the folder where it is, and install it:

    sudo apt install ./cosquad-typing_*_amd64.deb

It is for Debian 12, Ubuntu 24.04, Kali, Linux Mint 22 and newer, on 64-bit Intel and AMD computers. It hears the microphone through
PipeWire; computers that still use only PulseAudio are untested. To remove the app: `sudo apt remove cosquad-typing`

Until 0.8, this app was called Voice Typing. The new package replaces the old one, and the first start of Cosquad Typing takes
over your settings, words and languages. Start it once yourself, also if the old one started when you logged in.

The app restarts itself a few seconds after an update. The first start after an update from 0.5 or older downloads English
and Arabic once, because they are no longer part of the package. The languages are in `~/.local/share/cosquad-typing`.

## Build

You need git, curl, dpkg and [Rust](https://rustup.rs) 1.85 or newer. The first line builds the engine, the second downloads two small
models (6 MB) and makes the package:

    (cd engine && cargo build --release)
    packaging/build-deb.sh

After that, `python3 app/cosquad_typing.py` starts the app without installing it.

The Windows installer is built on Linux too. It needs `mingw-w64`, `nsis`, `unzip` and the Rust target `x86_64-pc-windows-gnu`:

    packaging/build-windows.sh

- `engine/`: the recognizer, a Rust program built on [tinyasr](https://github.com/dkaraush/tinyasr). An unchanged copy of it is in
  `engine/tinyasr`
- `app/`: the bar, shortcut, microphone and writing (Python, PyQt6)
- `packaging/update-packs.py`: looks up the newest language files and writes their sizes and checksums to `app/languages.py`
- `app/wayland.py`: the clipboard, the paste keys and the shortcut on Wayland desktops
- `app/windows.py`: the shortcut, the writing, the microphone and the start at login on Windows
- `app/texts.py`: the translations of the app's own texts. A new language is a new column there
- `tests/`: `test_text.py` checks the text rules, `test_texts.py` the translations, `test_languages.py` the downloads.
  `test_desktop.py` tries the app on invisible X11 desktops, and `test_wayland.py` on the Wayland desktops that are installed.
  `test_windows.py` tries the installed app on Windows; GitHub runs it on Windows 11 and Windows Server (`.github/workflows`).
  They need unpacked language files (`ar.tzf`, `en-ru-uk.tzf` and so on) in the folder that `MODELS` names. The clips are from
  [FLEURS](https://huggingface.co/datasets/google/fleurs) (CC BY 4.0)

The languages come from [TinyASR](https://huggingface.co/TelegramMessenger/TinyASR) on Hugging Face. The app asks that server
only for the files, and sends nothing about you or your speech.

## License

Made by Cosquad. GPL-3.0-or-later, see [LICENSE](LICENSE). The work of others in it is listed in [THIRD-PARTY.md](THIRD-PARTY.md).
