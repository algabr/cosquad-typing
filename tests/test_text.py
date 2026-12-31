#!/usr/bin/python3
"""Checks the rules for the text and the shortcuts. Needs no desktop."""

import os
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.environ.get("APP", os.path.dirname(os.path.realpath(__file__)) + "/../app"))
import cosquad_typing as v  # noqa: E402

COMMANDS = [
    ('List all files.', 'list all files'),
    ('Git status', 'git status'),
    ('SSH into the server.', 'SSH into the server'),
    ('GitHub is down.', 'GitHub is down'),
    ('I want this.', 'I want this'),
    ("I'm here.", "I'm here"),
    ('If it works.', 'if it works'),
    ('A test.', 'a test'),
    ('What is my IP?', 'what is my IP?'),
    ('Go to example.com.', 'go to example.com'),
    ('Use version 3.5.', 'use version 3.5'),
    ('Wait...', 'wait...'),
    ('First one. Second one.', 'First one. Second one.'),
    ('Is it on? Yes.', 'Is it on? Yes.'),
    ('اعرض كل الملفات.', 'اعرض كل الملفات'),
    ('هل يعمل؟ نعم.', 'هل يعمل؟ نعم.'),
    ('.', '.'),
    ('', ''),
]
WORDS = [
    ('engine x', 'nginx'),
    ('engine', 'motor'),
    ('cube control', 'kubectl'),
    ('c plus plus', 'C++'),
    ('get hub', 'GitHub'),
    ('back slash', '\\1\\g<0>'),
    ('الاطلسي', 'الأطلسي!'),
    ('مدرسه', 'كلية'),
    ("don't", 'do not'),
    ('a.b', 'AxB'),
    ('jason', 'JSON'),
]
FIXED = [
    ('Engine X.', 'nginx.'),
    ('Restart engine-x and the engine now', 'Restart nginx and the motor now'),
    ('engine  xylophone', 'motor  xylophone'),
    ('engines', 'engines'),
    ("Cube control, get hub's page", "kubectl, GitHub's page"),
    ('I like C plus plus!', 'I like C++!'),
    ('a back slash here', 'a \\1\\g<0> here'),
    ('في الأطلسي اليوم', 'في الأطلسي! اليوم'),
    ('في الأَطْلَسِي.', 'في الأطلسي!.'),
    ('المدرسة مدرسة', 'المدرسة كلية'),
    ('Don’t go', 'do not go'),
    ('a.b axb', 'AxB axb'),
    ('Jason and jasons', 'JSON and jasons'),
]
# written so far, the text, what still has to be written
FOLLOWS = [
    ('', 'one two', 'one two'),
    ('one two', 'one two three', ' three'),
    ('one tw', 'one two', 'o'),
    ('One, two', 'one two three', ' three'),
    ('one too', 'one two three four', ' three four'),
    ('one two three', 'one two', ''),
    ('one X two', 'one two three', ' three'),
    ('one two', 'one and two three', ' three'),
    ('zzz', 'one two', ' two'),
    ('a b c', '', ''),
]


class Settings(dict):
    def value(self, key, default=None):
        return self.get(key, default)

    def setValue(self, key, value):
        self[key] = value

    def sync(self):
        pass


class Text(unittest.TestCase):
    def test_terminal_style(self):
        for text, wanted in COMMANDS:
            self.assertEqual(v.as_command(text), wanted)
        # In live text only a full stop that is final ends a sentence.
        self.assertEqual(v.as_command("One. Two", 0), "one. Two")
        self.assertEqual(v.as_command("One. Two", 4), "One. Two")

    def test_terminal_style_in_other_languages(self):
        for lang, text, wanted in (("de", "Dateien anzeigen.", "Dateien anzeigen"), ("tr", "Işık aç.", "ışık aç"), ("tr", "İndir.", "indir"),
                                   ("hi", "फ़ाइलें दिखाओ।", "फ़ाइलें दिखाओ"), ("zh", "列出文件。", "列出文件"), ("zh", "列出。删除。", "列出。删除。"),
                                   ("ru", "Покажи файлы.", "покажи файлы"), ("ur", "فائل دکھاؤ۔", "فائل دکھاؤ")):
            self.assertEqual(v.as_command(text, lang=lang), wanted)

    def test_gap(self):
        for text, wanted in (("Hello.", " "), ("نعم", " "), ("你好。", ""), ("はい", ""), ("네.", " "), ("สวัสดี", " "), ("", " ")):
            self.assertEqual(v.gap(text), wanted)

    def test_my_words_in_other_scripts(self):
        words = v.Words(Settings())
        for heard, wanted in (("कम", "KAM"), ("克劳德", "Claude"), ("สวัส", "X"), ("istanbul", "Istanbul")):
            words.add(heard, wanted)
        for text, wanted in (("कमी कम है", "कमी KAM है"), ("我用克劳德写", "我用Claude写"), ("สวัสดี", "Xดี"), ("bir İstanbul", "bir Istanbul"),
                             ("istanbullu", "istanbullu")):
            self.assertEqual(words.fix(text), wanted)

    def test_my_words(self):
        saved = Settings()
        words = v.Words(saved)
        self.assertEqual(words.fix("Engine x."), "Engine x.")
        for heard, wanted in WORDS:
            words.add(v.Words.clean(heard), wanted)
        for text, wanted in FIXED:
            self.assertEqual(words.fix(text), wanted)
        words.add("Engine-X", "NGINX")  # the same words: replaces the old correction
        self.assertEqual(v.Words(saved).fix("engine x"), "NGINX")
        words.remove("Engine-X")
        self.assertEqual(v.Words(saved).fix("engine x"), "motor x")

    def test_my_words_in_live_text(self):
        words = v.Words(Settings())
        words.add("engine x", "nginx")
        text = "Restart engine x now"
        for end, wanted in ((7, "Restart"), (14, "Restart"), (16, "Restart nginx"), (None, "Restart nginx now")):
            self.assertEqual(words.fix(text, end), wanted)

    def test_my_words_are_one_line(self):
        self.assertEqual(v.Words.one_line("rm\n-rf\r\x1b[A x"), "rm -rf [A x")
        self.assertEqual(v.Words(Settings(words='[["a b","x\\ny"]]')).fix("A b"), "x y")

    def test_damaged_settings(self):
        for junk in ("", "{", "5", "null", '[["a"]]', "[[1,2]]", '{"a":1}'):
            self.assertEqual(v.Words(Settings(words=junk)).fix("some a b text"), "some a b text")

    def test_stable_words(self):
        s = v.Stable()
        s.update("a b c d e", 0)
        self.assertEqual((s.length(1), s.length(1.5)), (0, 3))
        s.update("a b c d e f", 1)
        self.assertEqual(s.length(1.5), 5)
        s.update("a X c d e f g", 2)
        self.assertEqual((s.length(3), s.length(3.5)), (1, 7))
        s.update("a b", 5)
        self.assertEqual(s.length(99), 0)

    def test_going_on_after_other_text(self):
        for written, text, wanted in FOLLOWS:
            self.assertEqual(text[v.follows(written, text):], wanted)

    def test_erasable(self):
        for text, wanted in (("abc é", True), ("عاصفة", True), ("عَ", False), ("की", False), ("你好", True), ("😀", False), ("", True)):
            self.assertEqual(v.erasable(text), wanted)

    def test_shortcuts(self):
        for keys, wanted in (("Ctrl+Shift+Space", (5, "space")), ("F9", (0, "F9")), ("Alt+Q", (8, "q")), ("Ctrl+Shift+D", (5, "d"))):
            self.assertEqual(v.parse_shortcut(keys), wanted)
        for keys in ("a", "", "Ctrl+", "Foo+a", "Space", "Shift+a", "Shift+Space", "Ctrl+c", "Ctrl+V", "Ctrl+Shift+V", "Shift+Insert", "Tab"):
            with self.assertRaises(ValueError, msg=keys):
                v.parse_shortcut(keys)

    def test_paste_keys(self):
        for classes, keys, terminal in ((["qterminal", "QTerminal"], "ctrl+shift+v", True), (["Navigator", "firefox"], "ctrl+v", False),
                                        (["code", "Code"], "shift+Insert", False), (["xterm", "XTerm"], "shift+Insert", True),
                                        ([], "ctrl+v", False)):
            self.assertEqual((v.paste_keys(classes), v.is_terminal(classes)), (keys, terminal))


if __name__ == "__main__":
    unittest.main()
