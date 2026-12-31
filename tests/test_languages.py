#!/usr/bin/python3
"""Checks the language list and the downloader, with a small server on this computer. Needs no desktop."""

import gzip
import hashlib
import http.server
import os
import re
import sys
import tempfile
import threading
import time
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.environ.get("APP", os.path.dirname(os.path.realpath(__file__)) + "/../app"))
from PyQt6.QtCore import QCoreApplication  # noqa: E402

import languages as l  # noqa: E402

app = QCoreApplication([])
MODEL = os.urandom(300_000) + b"model" * 50_000
FILE = gzip.compress(MODEL)


class Settings(dict):
    def value(self, key, default=None):
        return self.get(key, default)

    def setValue(self, key, value):
        self[key] = value

    def sync(self):
        pass


class Server(http.server.BaseHTTPRequestHandler):
    starts = []  # where each answer began
    answers = []  # for each request; the last one stays

    def do_GET(self):
        Server.asked.append((self.path, self.headers["User-Agent"]))
        how = Server.answers.pop(0) if len(Server.answers) > 1 else Server.answers[0]
        if how == "move":
            self.send_response(302)
            self.send_header("Location", self.path + "?moved")
            self.end_headers()
            return
        start = int((self.headers["Range"] or "bytes=0-")[6:-1]) if how != "whole" else 0
        Server.starts.append(start)
        self.send_response(how if isinstance(how, int) else 206 if start else 200)
        body = {"damaged": FILE[:1000] + b"x" + FILE[1001:], "short": FILE[:-50], "long": FILE + b"more", "html": b"<html>Log in"}.get(how, FILE)[start:]
        self.send_header("Content-Length", str(len(FILE) - start if how in ("cut", "slow") else len(body)))
        self.end_headers()
        if how == "cut":
            self.wfile.write(FILE[start:start + 100_000])
        elif how == "slow":
            for i in range(0, len(FILE), 20_000):
                self.wfile.write(FILE[i:i + 20_000])
                time.sleep(0.05)
        else:
            self.wfile.write(body)

    def handle(self):
        try:
            super().handle()
        except OSError:
            pass  # the app hung up

    def log_message(self, *_):
        pass


def until(what, seconds=8):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    return what()


class List(unittest.TestCase):
    def test_every_language(self):
        self.assertEqual(len(l.PACKS), len({x.pack for x in l.LANGUAGES.values()}))
        self.assertTrue(re.fullmatch("[0-9a-f]{40}", l.REVISION))
        for x in l.LANGUAGES.values():
            size, sha = l.PACKS[x.pack]
            self.assertTrue(20e6 < size < 60e6 and re.fullmatch("[0-9a-f]{64}", sha), x)
            self.assertIn(l.quality(x)[0], ("Very good", "Good", "Fair", "Basic", "Not tested"))
            self.assertTrue(x.name and x.native and x.variants, x)

    def test_find(self):
        for text, base in (("fran", "fr"), ("FRENCH", "fr"), ("عرب", "ar"), ("egypt", "ar"), ("рус", "ru"), ("de", "de"), (" turk", "tr"), ("中", "zh")):
            self.assertIn(base, [x.base for x in l.find(text)], text)
        self.assertEqual(l.find("klingon"), [])
        self.assertEqual(len(l.find("")), len(l.LANGUAGES))


class Download(unittest.TestCase):
    def setUp(self):
        self.packs = dict(l.PACKS)
        for pack in l.PACKS:
            l.PACKS[pack] = (len(FILE), hashlib.sha256(FILE).hexdigest())
        Server.asked, Server.answers, Server.starts = [], ["good"], []
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.folder = tempfile.TemporaryDirectory()
        self.settings = Settings()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.folder.cleanup()
        l.PACKS.update(self.packs)

    def library(self):
        return l.Library(self.settings, self.folder.name + "/languages", f"http://127.0.0.1:{self.server.server_port}/x/")

    def files(self):
        folder = self.folder.name + "/languages"
        return sorted(name.rsplit("-", 1)[0] + name[name.index("."):] for name in os.listdir(folder)) if os.path.exists(folder) else []

    def test_add_and_remove(self):
        lib, steps = self.library(), []
        lib.progress.connect(lambda pack, part: steps.append(part))
        lib.add("fr")
        self.assertTrue(until(lambda: lib.ready()))
        with open(lib.ready()[0][1], "rb") as f:
            self.assertEqual(f.read(), MODEL)
        self.assertEqual((steps[0], steps[-1], steps == sorted(steps)), (0, 1, True))
        self.assertEqual(Server.asked, [("/x/fr-de.tzf.gz", "cosquad-typing")])  # nothing about the user
        lib.add("de")  # comes with French
        self.assertEqual(([c for c, _ in lib.ready()], len(Server.asked)), (["fr", "de"], 1))
        lib.remove("fr")
        self.assertEqual((self.files(), [c for c, _ in lib.ready()]), (["fr-de.tzf"], ["de"]))
        lib.remove("de")
        self.assertEqual((self.files(), lib.ready(), self.settings["languages"]), ([], [], ""))

    def test_saved(self):
        lib = self.library()
        lib.add("ar")
        lib.add("en")
        lib.set_variant("ar-EG")
        self.assertTrue(until(lambda: len(lib.ready()) == 2))
        self.assertEqual([c for c, _ in self.library().ready()], ["ar-EG", "en"])
        self.settings["languages"] = "en,xx,,ar-EG,ar,en"
        self.assertEqual(self.library().codes, ["en", "ar-EG"])

    def test_bad_downloads(self):
        for how, why, again in (("damaged", "damaged", False), ("short", "damaged", False), ("long", "damaged", False), ("html", "damaged", False),
                                (404, "isn't offered", False), (503, "server", True), ("cut", "", True)):
            Server.answers = [how]
            lib = self.library()
            lib.add("ko")
            self.assertTrue(until(lambda: lib.problems), how)
            self.assertIn(why, lib.problems["ko"])
            left = ["ko.tzf.part"] if again else []
            self.assertEqual((lib.ready(), self.files(), lib.busy(), lib.again.isActive()), ([], left, False, again), how)
            Server.answers = ["good"]
            lib.add("ko")  # the button "Try again"
            self.assertTrue(until(lambda: lib.ready()), how)
            self.assertEqual(lib.problems, {})
            lib.remove("ko")

    def test_no_connection(self):
        lib = self.library()
        self.server.shutdown()
        self.server.server_close()
        lib.add("ko")
        self.assertTrue(until(lambda: lib.problems))
        self.assertIn("No internet", lib.problems["ko"])
        self.assertTrue(lib.again.isActive())

    def test_goes_on_after_an_interruption(self):
        for last in ("good", "whole"):
            Server.answers, Server.starts = ["cut", "cut", last], []
            lib = self.library()
            lib.again.setInterval(50)
            lib.add("ko")
            self.assertTrue(until(lambda: lib.ready()), last)
            with open(lib.path("ko"), "rb") as f:
                self.assertEqual(f.read(), MODEL)
            self.assertEqual(Server.starts, [0, 100_000, 200_000 if last == "good" else 0])
            self.assertEqual((lib.problems, self.files()), ({}, ["ko.tzf"]))
            lib.remove("ko")
        Server.answers = ["cut"]
        lib = self.library()
        lib.add("ko")
        until(lambda: lib.problems)
        lib.remove("ko")  # nothing is left of it
        self.assertEqual((self.files(), lib.interrupted), ([], None))

    def test_moved(self):
        Server.answers = ["move", "good"]
        lib = self.library()
        lib.add("ko")
        self.assertTrue(until(lambda: lib.ready()))

    def test_stopping(self):
        Server.answers = ["slow"]
        lib = self.library()
        lib.add("ko")
        lib.add("fr")
        until(lambda: lib.fraction > 0.2)
        lib.remove("ko")  # the next one starts
        self.assertEqual(lib.current, "fr-de")
        until(lambda: lib.fraction > 0.2)
        lib.shutdown()
        self.assertEqual((self.files(), lib.busy()), ([], False))
        Server.answers = ["good"]
        lib = self.library()  # the next start of the app goes on with it
        lib.start()
        self.assertTrue(until(lambda: lib.ready()))

    def test_leftovers(self):
        os.makedirs(self.folder.name + "/languages")
        for name in ("ko-00000000.tzf", "fr-de-00000000.tzf.part", "notes.txt"):
            open(f"{self.folder.name}/languages/{name}", "w").close()
        lib = self.library()
        lib.start()
        self.assertEqual(os.listdir(lib.folder), ["notes.txt"])

    def test_damaged_file(self):
        lib = self.library()
        lib.add("ko")
        until(lambda: lib.ready())
        with open(lib.path("ko"), "w") as f:
            f.write("x")
        lib.damaged("ko")
        self.assertTrue(until(lambda: lib.ready()))
        self.assertEqual((os.path.getsize(lib.path("ko")), len(Server.asked)), (len(MODEL), 2))
        lib.damaged("ko")  # again: it isn't the download
        self.assertFalse(until(lambda: lib.ready() or len(Server.asked) > 2, 0.5))
        self.assertIn("can't be loaded", lib.problems["ko"])
        lib.add("ko")  # "Try again"
        self.assertTrue(until(lambda: lib.ready()))
        self.assertEqual(len(Server.asked), 3)

    def test_no_space(self):
        lib = self.library()
        lib.SPACE = 1 << 60
        lib.add("ko")
        self.assertIn("disk is full", lib.problems["ko"])
        os.makedirs(lib.folder, exist_ok=True)
        os.chmod(lib.folder, 0o500)
        lib.SPACE = 1
        lib.add("ko")
        os.chmod(lib.folder, 0o700)
        self.assertIn("Can't save it", lib.problems["ko"])


if __name__ == "__main__":
    unittest.main()
