"""Every text of the app has to exist in all its languages."""
import ast
import os
import re
import sys
import unittest

sys.dont_write_bytecode = True
APP = os.path.realpath(os.environ.get("APP", os.path.dirname(os.path.realpath(__file__)) + "/../app"))
sys.path.insert(0, APP)
import languages  # noqa: E402
import texts as t  # noqa: E402


def used():
    """The texts given to tr() and later(), with their places."""
    found = {}
    for file in ("cosquad_typing.py", "languages.py", "windows.py", "mac.py", "microphone.py"):
        with open(f"{APP}/{file}") as f:
            tree = ast.parse(f.read())
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("tr", "later") and isinstance(n.args[0], ast.Constant):
                found[n.args[0].value] = f"{file}:{n.lineno}", {k.arg for k in n.keywords}
    return found


class Texts(unittest.TestCase):
    def tearDown(self):
        t.texts.choose("en")

    def test_all_translated(self):
        known = {row[0] for row in t.TEXTS}
        variants = {name for language in languages.LANGUAGES.values() for _, name in language.variants if name}
        self.assertEqual({text: place for text, (place, _) in used().items() if text not in known}, {})
        self.assertEqual(variants - known, set())
        self.assertEqual(known - set(used()) - variants, set(), "not used any more")
        self.assertEqual([row[0] for row in t.TEXTS if len(row) != 4 or not all(map(str.strip, row))], [])

    def test_values(self):
        values = lambda text: set(re.findall(r"\{(\w+)\}", text))
        for row in t.TEXTS:
            self.assertEqual([values(text) for text in row], [values(row[0])] * 4, row[0])
        for text, (place, given) in used().items():
            if given:
                self.assertEqual(values(text), given, place)

    def test_script(self):
        """Catches a text in the wrong column."""
        for english, arabic, chinese, spanish in t.TEXTS:
            if len(english) > 3 and english not in ("AUTO",):
                self.assertRegex(arabic, "[\u0600-\u06ff]")
                self.assertRegex(chinese, "[\u4e00-\u9fff]")
            self.assertNotRegex(spanish, "[\u0600-\u06ff\u4e00-\u9fff]")

    def test_names(self):
        for ui, names in t.SPOKEN.items():
            self.assertEqual(set(names), set(languages.LANGUAGES), ui)
            self.assertEqual(len(set(names.values())), len(names), ui)
            own = languages.LANGUAGES[ui]  # each language calls itself what the list calls it
            self.assertEqual(names[ui].lower(), own.native.lower())

    def test_choose(self):
        t.texts.choose("ar")
        self.assertEqual(t.tr("Ready"), "جاهز")
        self.assertIn("\u2068F9\u2069", t.tr("✓ Saved. {shortcut} works now.", shortcut="F9"))
        self.assertEqual([x.base for x in languages.find("الفرنسية", t.texts.language)], ["fr"])
        self.assertEqual([x.base for x in languages.find("French", t.texts.language)], ["fr"])
        t.texts.choose("es")
        names = [t.texts.language(x) for x in t.texts.sorted(languages.LANGUAGES.values())]
        self.assertLess(names.index("Árabe"), names.index("Bengalí"))
        t.texts.choose("nonsense")
        self.assertEqual(t.texts.choice, "auto")
        t.texts.choose("en")
        self.assertEqual(t.tr("Loading {percent}", percent="5%"), "Loading 5%")

    def test_examples(self):
        for ui, example in t.EXAMPLES.items():
            for style in ("careful", "fast"):
                self.assertEqual(example[style][-1], example["said"], (ui, style))


if __name__ == "__main__":
    unittest.main()
