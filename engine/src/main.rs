//! Recognizes speech for the Cosquad Typing window. It stays running with the models loaded, so recording starts at once.
//!
//!   voice-engine DIR CODE=FILE...
//!
//! DIR has silero_vad.onnx and tinylid.bin. Each CODE is a language, such as "en" or "ar-EG", and FILE the model that has it.
//!
//! Messages in, on stdin: a letter, the payload's length (u32, little endian) and the payload.
//!   S  start a recording; payload: one of the codes, or "auto"
//!   A  audio: 16 kHz mono, 16-bit little endian
//!   E  the recording is over: answer with the final text
//!   X  drop the recording
//! Messages out, on stdout, one JSON object per line:
//!   {"type":"ready"}, {"type":"partial"|"final","lang":"en","fixed":0,"text":"..."}, {"type":"error","text":"..."}
//!   {"type":"bad","lang":"en","text":"..."}: this language can't be used; the others can
//!   fixed: how many characters at the start of the text won't change any more

use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::mpsc::{self, Receiver};

use tinyasr::{DEFAULT_BEAM, Event, Models, Session, Transcription, Word, lid};

const RATE: usize = tinyasr::SAMPLE_RATE as usize;

/// With automatic language: a first check this early, so that the text shown is soon in the right language...
const FIRST_CHECK: usize = 2 * RATE;
/// ...and the last one here, where detection is reliable (all of 40 test clips; at 2 s, 37 of them).
const LAST_CHECK: usize = 5 * RATE;
/// On less audio than this, change language only if the detector is fairly sure.
const SHORT: usize = 3 * RATE;
const SURE: f32 = 0.6;

#[derive(Debug, PartialEq)]
enum Msg {
    Start(Option<String>), // the language; None: automatic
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
        b'S' => Msg::Start(Some(String::from_utf8(body).map_err(|_| bad("unknown language"))?)),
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

/// Chinese and Japanese characters and their punctuation: written without spaces.
fn is_cjk(c: char) -> bool {
    matches!(c, '\u{3001}'..='\u{30ff}' | '\u{3400}'..='\u{4dbf}' | '\u{4e00}'..='\u{9fff}' | '！' | '？')
}

/// The words on one line: a line break pasted into a terminal could run a command.
fn join<'a>(words: impl IntoIterator<Item = &'a Word>) -> String {
    let mut s = String::new();
    for w in words {
        let text: String = w.text.chars().map(|c| if c.is_control() { ' ' } else { c }).collect();
        let text = text.trim();
        // The library doesn't know the Japanese full stop, and adds its own: "。."
        let (text, stop) = match text.strip_suffix('.') {
            Some(t) if t.ends_with(['。', '！', '？']) => (t, ""),
            Some(t) if t.ends_with(is_cjk) => (t, "。"),
            _ => (text, ""),
        };
        if !text.is_empty() {
            if !s.is_empty() && !w.join && !(s.ends_with(is_cjk) && text.starts_with(is_cjk)) {
                s.push(' ');
            }
            s.push_str(text);
            s.push_str(stop);
        }
    }
    s
}

/// The recognizer ends a phrase that sounds unfinished with "...", which nobody dictated.
fn finished(text: &str) -> &str {
    if text.ends_with("...") || text.ends_with('…') { text.trim_end_matches(['.', '…']) } else { text }
}

/// The Japanese model hears "はい。" (yes) in the noise at the end of a recording: a word without a length, long after the
/// last sentence and close to the end.
fn without_echo(words: &mut Vec<Word>, seconds: f64) {
    if let [.., before, last] = &words[..] {
        let (start, end) = (last.start as f64, last.end as f64);
        if last.text.trim_end_matches(['.', '。']) == "はい" && end - start < 0.06 && start - before.end as f64 > 1.0 && seconds - end < 1.5 {
            words.pop();
        }
    }
}

struct Lang {
    code: String,
    model: usize,
}

struct Engine {
    models: Vec<Models>,
    langs: Vec<Lang>,
    lid: Option<lid::Model>, // needed only to choose among several languages
}

/// "en=/path/to/model.tzf"
fn lang_arg(arg: &str) -> Result<(String, PathBuf), String> {
    match arg.split_once('=') {
        Some((code, file)) if !code.is_empty() && !file.is_empty() => Ok((code.into(), file.into())),
        _ => Err(format!("not CODE=FILE: {arg}")),
    }
}

/// The place among `codes` of a language the detector heard: it may say "uz" for "uz-Cyrl".
fn place(codes: &[&str], heard: &str) -> Option<usize> {
    let base = |c: &str| c.split(['-', '_']).next().unwrap_or("").to_lowercase();
    codes.iter().position(|c| *c == heard).or_else(|| codes.iter().position(|c| base(c) == base(heard)))
}

impl Engine {
    fn load(dir: &Path, wanted: &[(String, PathBuf)]) -> Result<Engine, String> {
        let read = |name: &str| std::fs::read(dir.join(name)).map_err(|e| format!("can't read {}: {e}", dir.join(name).display()));
        let vad = read("silero_vad.onnx")?;
        let threads = std::thread::available_parallelism().map_or(1, |n| n.get()).min(2);
        let (mut models, mut langs) = (Vec::new(), Vec::new());
        let mut files: Vec<(&Path, Option<usize>)> = Vec::new(); // each model once, even with several of its languages
        for (code, file) in wanted {
            let known = files.iter().find(|(f, _)| f == file).map(|(_, m)| *m);
            let model = known.unwrap_or_else(|| {
                let loaded = match Models::load_file(file, dir.join("silero_vad.onnx")) {
                    Ok(mut m) => {
                        m.set_threads(threads);
                        models.push(m);
                        Some(models.len() - 1)
                    }
                    Err(e) => {
                        eprintln!("can't load {}: {e}", file.display());
                        None
                    }
                };
                files.push((file, loaded));
                loaded
            });
            match model {
                Some(model) if Session::new(&models[model], code, Default::default()).is_ok() => langs.push(Lang { code: code.clone(), model }),
                _ => emit("bad", code, 0, "This language can't be loaded."),
            }
        }
        if langs.is_empty() {
            return Err("No language could be loaded.".into());
        }
        let lid = if langs.len() > 1 {
            let mut lid = lid::Model::from_bytes(&read("tinylid.bin")?)?;
            lid.set_vad(&vad)?;
            Some(lid)
        } else {
            None
        };
        Ok(Engine { models, langs, lid })
    }

    fn code(&self, lang: usize) -> &str {
        &self.langs[lang].code
    }

    fn model(&self, lang: usize) -> &Models {
        &self.models[self.langs[lang].model]
    }

    fn session(&self, lang: usize) -> Session<'_> {
        Session::new(self.model(lang), self.code(lang), Default::default()).expect("checked when loaded")
    }

    /// The language of the audio and how sure the detector is.
    fn detect(&self, audio: &[f32]) -> Option<(usize, f32)> {
        let codes: Vec<&str> = self.langs.iter().map(|l| l.code.as_str()).collect();
        let (heard, p) = self.lid.as_ref()?.detect(audio, &codes)?;
        Some((place(&codes, &heard)?, p))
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
    samples: usize,
}

impl<'e> Take<'e> {
    fn new(engine: &'e Engine, lang: usize, auto: bool) -> Take<'e> {
        Take { engine, session: engine.session(lang), lang, done: vec![], undecided: (auto && engine.lid.is_some()).then(Vec::new), checked: false, shown: String::new(), samples: 0 }
    }

    fn push(&mut self, pcm: &[f32]) {
        self.samples += pcm.len();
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
                emit("partial", self.engine.code(self.lang), join(&self.done).chars().count(), &text);
                self.shown = text;
            }
        }
    }

    /// The language heard, if it is not the one being recognized.
    fn other_language(&self) -> Option<usize> {
        let audio = self.undecided.as_ref()?;
        let (lang, p) = self.engine.detect(audio)?;
        (lang != self.lang && (audio.len() >= SHORT || p >= SURE)).then_some(lang)
    }

    /// The final text and its language.
    fn finish(mut self) -> (String, usize) {
        let seconds = self.samples as f64 / 16000.0;
        if let Some(lang) = self.other_language() {
            // A short recording that turns out to be in the other language: recognize it again, in one go.
            let mut t = Transcription::new(self.engine.model(lang), self.engine.code(lang), DEFAULT_BEAM).expect("checked when loaded");
            t.push(self.undecided.as_deref().unwrap_or_default());
            t.finish();
            let mut words: Vec<Word> = t.flatten().collect();
            without_echo(&mut words, seconds);
            return (finished(&join(&words)).to_string(), lang);
        }
        for e in self.session.finish() {
            match e {
                Event::Commit(words) => self.done.extend(words),
                Event::Replace(words) => self.done = words,
                _ => {}
            }
        }
        without_echo(&mut self.done, seconds);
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
                Msg::Start(None) => take = Some(Take::new(engine, usual, true)),
                Msg::Start(Some(code)) => match engine.langs.iter().position(|l| l.code == code) {
                    Some(lang) => take = Some(Take::new(engine, lang, false)),
                    None => {
                        emit("error", &code, 0, "This language isn't loaded.");
                        std::process::exit(1);
                    }
                },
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
                        emit("final", engine.code(lang), text.chars().count(), &text);
                    }
                }
                Msg::Cancel => take = None,
            }
        }
    }
}

fn main() {
    let mut args = std::env::args().skip(1);
    let dir = PathBuf::from(args.next().unwrap_or_else(|| "models".into()));
    let wanted: Vec<(String, PathBuf)> = match args.map(|a| lang_arg(&a)).collect() {
        Ok(w) => w,
        Err(e) => {
            emit("error", "", 0, &e);
            std::process::exit(2);
        }
    };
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
    match Engine::load(&dir, &wanted) {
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
        assert_eq!(got, [Msg::Start(Some("ar".into())), Msg::Audio(vec![0.5, -0.5]), Msg::End, Msg::Cancel, Msg::Start(None)]);
        b[0] = b'?';
        assert!(read_msg(&mut &b[..]).is_err());
        assert!(read_msg(&mut &b"S\x02\0\0\0\xff\xfe"[..]).is_err());
        assert!(read_msg(&mut &b"A\xff\xff\xff\xff"[..]).is_err());
    }

    #[test]
    fn languages() {
        assert_eq!(lang_arg("ar-EG=/a b/c=d.tzf"), Ok(("ar-EG".into(), PathBuf::from("/a b/c=d.tzf"))));
        for bad in ["", "en", "en=", "=x"] {
            assert!(lang_arg(bad).is_err(), "{bad}");
        }
        let codes = ["en", "ar-EG", "sr_latn", "ku-Sorani", "no-Bokmål"];
        for (heard, at) in [("en", Some(0)), ("ar", Some(1)), ("sr", Some(2)), ("ku-Sorani", Some(3)), ("no", Some(4)), ("fr", None)] {
            assert_eq!(place(&codes, heard), at, "{heard}");
        }
    }

    #[test]
    fn text_is_one_clean_line() {
        let w = |t: &str| Word { text: t.into(), start: 0.0, end: 0.0, join: false };
        assert_eq!(join(&[w("one"), w("\n\n"), w("two\r\nthree\x1b[0m"), w("")]), "one two  three [0m");
        assert_eq!(join(&[w("行きます。."), w("本当？."), w("はい.")]), "行きます。本当？はい。");
        assert_eq!(join(&[w("これは"), w("Linux"), w("です...")]), "これは Linux です...");
        assert_eq!(join(&[w("네."), w("좋아요.")]), "네. 좋아요.");
        for (from, to) in [("Hello...", "Hello"), ("Hello.", "Hello."), ("Hello", "Hello"), ("نعم…", "نعم"), ("Why?", "Why?"), ("", ""), ("...", "")] {
            assert_eq!(finished(from), to, "{from}");
        }
    }

    #[test]
    fn invented_yes() {
        let w = |t: &str, start: f32, end: f32| Word { text: t.into(), start, end, join: false };
        for (last, seconds, left) in [
            (w("はい。", 10.08, 10.12), 10.44, 1),
            (w("はい。", 10.08, 10.40), 10.44, 2), // really said
            (w("はい。", 8.60, 8.64), 9.0, 2),
            (w("はい。", 10.08, 10.12), 14.0, 2),
            (w("いいえ。", 10.08, 10.12), 10.44, 2),
        ] {
            let mut words = vec![w("行きます。.", 2.0, 8.0), last];
            without_echo(&mut words, seconds);
            assert_eq!(words.len(), left);
        }
        assert_eq!(json("a\"b\\c\nنعم"), "\"a\\\"b\\\\c\\u000aنعم\"");
    }
}
