//! Recognizes speech for the Voice Typing window. It stays running with the models loaded, so recording starts at once.
//!
//! Messages in, on stdin: a letter, the payload's length (u32, little endian) and the payload.
//!   S  start a recording; payload: "en", "ar" or "auto"
//!   A  audio: 16 kHz mono, 16-bit little endian
//!   E  the recording is over: answer with the final text
//!   X  drop the recording
//! Messages out, on stdout, one JSON object per line:
//!   {"type":"ready"}, {"type":"partial"|"final","lang":"en","fixed":0,"text":"..."}, {"type":"error","text":"..."}
//!   fixed: how many characters at the start of the text won't change any more

use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::mpsc::{self, Receiver};

use tinyasr::{DEFAULT_BEAM, Event, Models, Session, Transcription, Word, lid};

const RATE: usize = tinyasr::SAMPLE_RATE as usize;
const LANGS: [&str; 2] = ["en", "ar"];
const FILES: [&str; 2] = ["en-ru-uk.tzf", "ar.tzf"];

/// With automatic language: a first check this early, so that the text shown is soon in the right language...
const FIRST_CHECK: usize = 2 * RATE;
/// ...and the last one here, where detection is reliable (all of 40 test clips; at 2 s, 37 of them).
const LAST_CHECK: usize = 5 * RATE;
/// On less audio than this, change language only if the detector is fairly sure.
const SHORT: usize = 3 * RATE;
const SURE: f32 = 0.6;

#[derive(Debug, PartialEq)]
enum Msg {
    Start(Option<usize>), // the language; None: automatic
    Audio(Vec<f32>),
    End,
    Cancel,
}

/// The next message; None at the end of the input.
fn read_msg(r: &mut impl Read) -> io::Result<Option<Msg>> {
    let mut head = [0u8; 5];
    match r.read_exact(&mut head) {
        Err(e) if e.kind() == io::ErrorKind::UnexpectedEof => return Ok(None),
        other => other?,
    }
    let bad = |what: &str| io::Error::new(io::ErrorKind::InvalidData, what.to_string());
    let n = u32::from_le_bytes([head[1], head[2], head[3], head[4]]) as usize;
    if n > 16 << 20 {
        return Err(bad("message too long"));
    }
    let mut body = vec![0u8; n];
    r.read_exact(&mut body)?;
    Ok(Some(match head[0] {
        b'S' if body == b"auto" => Msg::Start(None),
        b'S' => Msg::Start(Some(LANGS.iter().position(|l| l.as_bytes() == body).ok_or_else(|| bad("unknown language"))?)),
        b'A' => Msg::Audio(body.chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]]) as f32 / 32768.0).collect()),
        b'E' => Msg::End,
        b'X' => Msg::Cancel,
        _ => return Err(bad("unknown message")),
    }))
}

fn json(s: &str) -> String {
    let mut out = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn emit(kind: &str, lang: &str, fixed: usize, text: &str) {
    let mut out = io::stdout().lock();
    let line = format!("{{\"type\":{},\"lang\":{},\"fixed\":{fixed},\"text\":{}}}\n", json(kind), json(lang), json(text));
    if out.write_all(line.as_bytes()).and_then(|_| out.flush()).is_err() {
        std::process::exit(0); // the window is gone
    }
}

/// The words on one line: a line break pasted into a terminal could run a command.
fn join<'a>(words: impl IntoIterator<Item = &'a Word>) -> String {
    let mut s = String::new();
    for w in words {
        let text: String = w.text.chars().map(|c| if c.is_control() { ' ' } else { c }).collect();
        let text = text.trim();
        if !text.is_empty() {
            if !s.is_empty() && !w.join {
                s.push(' ');
            }
            s.push_str(text);
        }
    }
    s
}

/// The recognizer ends a phrase that sounds unfinished with "...", which nobody dictated.
fn finished(text: &str) -> &str {
    if text.ends_with("...") || text.ends_with('…') { text.trim_end_matches(['.', '…']) } else { text }
}

struct Engine {
    models: Vec<Models>,
    lid: lid::Model,
}

impl Engine {
    fn load(dir: &Path) -> Result<Engine, String> {
        let read = |name: &str| std::fs::read(dir.join(name)).map_err(|e| format!("can't read {}: {e}", dir.join(name).display()));
        let vad = read("silero_vad.onnx")?;
        let threads = std::thread::available_parallelism().map_or(1, |n| n.get()).min(2);
        let mut models = Vec::new();
        for file in FILES {
            let mut m = Models::load_file(dir.join(file), dir.join("silero_vad.onnx")).map_err(|e| format!("can't load {}: {e}", dir.join(file).display()))?;
            m.set_threads(threads);
            models.push(m);
        }
        let mut lid = lid::Model::from_bytes(&read("tinylid.bin")?)?;
        lid.set_vad(&vad)?;
        Ok(Engine { models, lid })
    }

    fn session(&self, lang: usize) -> Session<'_> {
        Session::new(&self.models[lang], LANGS[lang], Default::default()).expect("each model has its language")
    }
}

/// One recording.
struct Take<'e> {
    engine: &'e Engine,
    session: Session<'e>,
    lang: usize,
    done: Vec<Word>, // final words
    /// With automatic language, until it is settled: the audio so far.
    undecided: Option<Vec<f32>>,
    checked: bool,
    shown: String,
}

impl<'e> Take<'e> {
    fn new(engine: &'e Engine, lang: usize, auto: bool) -> Take<'e> {
        Take { engine, session: engine.session(lang), lang, done: vec![], undecided: auto.then(Vec::new), checked: false, shown: String::new() }
    }

    fn push(&mut self, pcm: &[f32]) {
        self.recognize(pcm);
        let Some(audio) = self.undecided.as_mut() else { return };
        audio.extend_from_slice(pcm);
        let n = audio.len();
        if n >= LAST_CHECK || (n >= FIRST_CHECK && !self.checked) {
            self.checked = true;
            if let Some(lang) = self.other_language() {
                let audio = self.undecided.clone().unwrap_or_default();
                self.lang = lang;
                self.session = self.engine.session(lang);
                self.done.clear();
                self.recognize(&audio);
            }
            if n >= LAST_CHECK {
                self.undecided = None;
            }
        }
    }

    fn recognize(&mut self, pcm: &[f32]) {
        let mut latest = None;
        for e in self.session.push(pcm) {
            match e {
                Event::Commit(words) => self.done.extend(words),
                Event::Partial { open, tail } => latest = Some((open, tail)),
                _ => {}
            }
        }
        if let Some((open, tail)) = latest {
            let text = join(self.done.iter().chain(&open).chain(&tail));
            if text != self.shown {
                emit("partial", LANGS[self.lang], join(&self.done).chars().count(), &text);
                self.shown = text;
            }
        }
    }

    /// The language heard, if it is not the one being recognized.
    fn other_language(&self) -> Option<usize> {
        let audio = self.undecided.as_ref()?;
        let (code, p) = self.engine.lid.detect(audio, &LANGS)?;
        let lang = LANGS.iter().position(|l| *l == code)?;
        (lang != self.lang && (audio.len() >= SHORT || p >= SURE)).then_some(lang)
    }

    /// The final text and its language.
    fn finish(mut self) -> (String, usize) {
        if let Some(lang) = self.other_language() {
            // A short recording that turns out to be in the other language: recognize it again, in one go.
            let mut t = Transcription::new(&self.engine.models[lang], LANGS[lang], DEFAULT_BEAM).expect("each model has its language");
            t.push(self.undecided.as_deref().unwrap_or_default());
            t.finish();
            let words: Vec<Word> = t.flatten().collect();
            return (finished(&join(&words)).to_string(), lang);
        }
        for e in self.session.finish() {
            match e {
                Event::Commit(words) => self.done.extend(words),
                Event::Replace(words) => self.done = words,
                _ => {}
            }
        }
        (finished(&join(&self.done)).to_string(), self.lang)
    }
}

fn run(engine: &Engine, input: &Receiver<Msg>) {
    let mut usual = 0; // where automatic language starts: the last one heard
    let mut take: Option<Take> = None;
    while let Ok(first) = input.recv() {
        // If recognition fell behind, catch up on all the waiting audio at once.
        let mut next = Some(first);
        while let Some(msg) = next.take() {
            match msg {
                Msg::Start(lang) => take = Some(Take::new(engine, lang.unwrap_or(usual), lang.is_none())),
                Msg::Audio(mut pcm) => {
                    while let Ok(m) = input.try_recv() {
                        match m {
                            Msg::Audio(more) => pcm.extend(more),
                            other => {
                                next = Some(other);
                                break;
                            }
                        }
                    }
                    if let Some(t) = take.as_mut() {
                        t.push(&pcm);
                    }
                }
                Msg::End => {
                    if let Some(t) = take.take() {
                        let (text, lang) = t.finish();
                        if !text.is_empty() {
                            usual = lang;
                        }
                        emit("final", LANGS[lang], text.chars().count(), &text);
                    }
                }
                Msg::Cancel => take = None,
            }
        }
    }
}

fn main() {
    let dir = PathBuf::from(std::env::args_os().nth(1).unwrap_or_else(|| "models".into()));
    // Read from the start, so that audio recorded while the models load is kept.
    let (send, input) = mpsc::channel();
    std::thread::spawn(move || {
        let mut stdin = io::stdin().lock();
        loop {
            match read_msg(&mut stdin) {
                Ok(Some(m)) => {
                    if send.send(m).is_err() {
                        return;
                    }
                }
                Ok(None) => return,
                Err(e) => {
                    emit("error", "", 0, &format!("bad input: {e}"));
                    std::process::exit(1);
                }
            }
        }
    });
    match Engine::load(&dir) {
        Ok(engine) => {
            emit("ready", "", 0, "");
            run(&engine, &input);
        }
        Err(e) => {
            emit("error", "", 0, &e);
            std::process::exit(1);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn messages() {
        let mut b: Vec<u8> = b"S\x02\0\0\0arA\x04\0\0\0\0\x40\0\xc0E\0\0\0\0X\0\0\0\0S\x04\0\0\0auto".to_vec();
        let mut r = &b[..];
        let mut got = vec![];
        while let Some(m) = read_msg(&mut r).unwrap() {
            got.push(m);
        }
        assert_eq!(got, [Msg::Start(Some(1)), Msg::Audio(vec![0.5, -0.5]), Msg::End, Msg::Cancel, Msg::Start(None)]);
        b[0] = b'?';
        assert!(read_msg(&mut &b[..]).is_err());
        assert!(read_msg(&mut &b"S\x02\0\0\0fr"[..]).is_err());
        assert!(read_msg(&mut &b"A\xff\xff\xff\xff"[..]).is_err());
    }

    #[test]
    fn text_is_one_clean_line() {
        let w = |t: &str| Word { text: t.into(), start: 0.0, end: 0.0, join: false };
        assert_eq!(join(&[w("one"), w("\n\n"), w("two\r\nthree\x1b[0m"), w("")]), "one two  three [0m");
        for (from, to) in [("Hello...", "Hello"), ("Hello.", "Hello."), ("Hello", "Hello"), ("نعم…", "نعم"), ("Why?", "Why?"), ("", ""), ("...", "")] {
            assert_eq!(finished(from), to, "{from}");
        }
        assert_eq!(json("a\"b\\c\nنعم"), "\"a\\\"b\\\\c\\u000aنعم\"");
    }
}
