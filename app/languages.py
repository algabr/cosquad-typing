"""The languages Cosquad Typing can recognize: their names, how well each works, and getting their files.

A file ("pack") has one or more languages. It is downloaded once, checked, and kept in ~/.local/share/cosquad-typing/languages.
"""

import collections
import hashlib
import os
import shutil
import sys
import zlib

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from texts import later, tr

SOURCE = "https://huggingface.co/TelegramMessenger/TinyASR/resolve/{revision}/models/"

Language = collections.namedtuple(tr("Language"), "base name native pack error unit variants")


def _language(base, name, native, pack, error, unit="words", variants=()):
    """error: of 100 words (or characters) of the FLEURS test, how many are wrong; from Common Voice where FLEURS lacks the
    language; None: not tested. All as measured by the makers of the models. variants: (code, name); the first is the usual one."""
    return Language(base, name, native, pack, error, unit, tuple(variants) or ((base, ""),))


LANGUAGES = {language.base: language for language in (
    _language("af", "Afrikaans", "Afrikaans", "nl-sv-no-da-is-af", 18.8),
    _language("sq", "Albanian", "Shqip", "ro-sq", 12.8),
    _language("am", "Amharic", "አማርኛ", "am", 17.8),
    _language("ar", "Arabic", "العربية", "ar", 5.0, variants=(
        ("ar", "Standard"), ("ar-EG", "Egyptian"), ("ar-Levantine", "Levantine"), ("ar-Gulf", "Gulf"), ("ar-IQ", "Iraqi"),
        ("ar-MA", "Moroccan"), ("ar-DZ", "Algerian"), ("ar-TN", "Tunisian"), ("ar-LY", "Libyan"), ("ar-SD", "Sudanese"),
        ("ar-YE", "Yemeni"), ("ar-MR", "Mauritanian"))),
    _language("hy", "Armenian", "Հայերեն", "ka-hy", 13.5),
    _language("as", "Assamese", "অসমীয়া", "gu-bn-pa-si-or-as", 19.5),
    _language("az", "Azerbaijani", "Azərbaycanca", "tr-az", 10.6),
    _language("ba", "Bashkir", "Башҡортса", "tt-ba", 6.3),
    _language("be", "Belarusian", "Беларуская", "be", 10.6),
    _language("bn", "Bengali", "বাংলা", "bn", 14.4),
    _language("bs", "Bosnian", "Bosanski", "bg-sr-hr-bs-sl-mk", 8.2),
    _language("bg", "Bulgarian", "Български", "bg-sr-hr-bs-sl-mk", 9.2),
    _language("my", "Burmese", "မြန်မာ", "my", 6.8, "characters"),
    _language("yue", "Cantonese", "粵語", "yue", 11.1, "characters"),
    _language("zh", "Chinese", "中文", "zh", 10.0, "characters", (("zh-Hans", "Simplified"), ("zh-Hant", "Traditional"))),
    _language("hr", "Croatian", "Hrvatski", "bg-sr-hr-bs-sl-mk", 8.7),
    _language("cs", "Czech", "Čeština", "pl-cs-sk", 7.5),
    _language("da", "Danish", "Dansk", "nl-sv-no-da-is-af", 16.8),
    _language("nl", "Dutch", "Nederlands", "nl-sv-no-da-is-af", 11.3),
    _language("en", "English", "English", "en-ru-uk", 7.8),
    _language("et", "Estonian", "Eesti", "hu-fi-et", 9.7),
    _language("fi", "Finnish", "Suomi", "hu-fi-et", 9.1),
    _language("fr", "French", "Français", "fr-de", 8.8),
    _language("ka", "Georgian", "ქართული", "ka-hy", 13.2),
    _language("de", "German", "Deutsch", "fr-de", 7.7),
    _language("el", "Greek", "Ελληνικά", "el", 10.6),
    _language("gu", "Gujarati", "ગુજરાતી", "gu-bn-pa-si-or-as", 17.6),
    _language("he", "Hebrew", "עברית", "he", 20.3),
    _language("hi", "Hindi", "हिन्दी", "hi-mr-ur", 10.4),
    _language("hu", "Hungarian", "Magyar", "hu-fi-et", 13.6),
    _language("is", "Icelandic", "Íslenska", "nl-sv-no-da-is-af", 10.8),
    _language("id", "Indonesian", "Bahasa Indonesia", "id-ms", 5.9),
    _language("it", "Italian", "Italiano", "en-es-it-pt", 4.9),
    _language("ja", "Japanese", "日本語", "ja", 7.7, "characters", (("ja", "Kanji and kana"), ("ja-Hira", "Hiragana"), ("ja-Kana", "Katakana"))),
    _language("kn", "Kannada", "ಕನ್ನಡ", "ta-te-kn-ml", 19.0),
    _language("kk", "Kazakh", "Қазақша", "kk-ky", 7.9),
    _language("km", "Khmer", "ខ្មែរ", "en-km", 8.6, "characters"),
    _language("ko", "Korean", "한국어", "ko", 5.5, "characters"),
    _language("ku", "Kurdish", "Kurdî", "ku", 34.8, variants=(("ku-Kurmanji", "Kurmanji"), ("ku-Sorani", "Sorani"))),
    _language("ky", "Kyrgyz", "Кыргызча", "kk-ky", 10.4),
    _language("lo", "Lao", "ລາວ", "th-lo", 15.0, "characters"),
    _language("lv", "Latvian", "Latviešu", "lt-lv", 6.8),
    _language("lt", "Lithuanian", "Lietuvių", "lt-lv", 12.1),
    _language("mk", "Macedonian", "Македонски", "bg-sr-hr-bs-sl-mk", 6.0),
    _language("ms", "Malay", "Bahasa Melayu", "id-ms", 8.5),
    _language("ml", "Malayalam", "മലയാളം", "ta-te-kn-ml", 18.7),
    _language("mr", "Marathi", "मराठी", "hi-mr-ur", 18.2),
    _language("mn", "Mongolian", "Монгол", "mn", 11.9),
    _language("no", "Norwegian", "Norsk", "nl-sv-no-da-is-af", 9.5, variants=(("no-Bokmål", "Bokmål"), ("no-Nynorsk", "Nynorsk"))),
    _language("or", "Odia", "ଓଡ଼ିଆ", "gu-bn-pa-si-or-as", 19.7),
    _language("fa", "Persian", "فارسی", "fa", 5.5),
    _language("pl", "Polish", "Polski", "pl-cs-sk", 7.0),
    _language("pt", "Portuguese", "Português", "en-es-it-pt", 6.5),
    _language("pa", "Punjabi", "ਪੰਜਾਬੀ", "gu-bn-pa-si-or-as", 16.6),
    _language("ro", "Romanian", "Română", "ro-sq", 10.9),
    _language("ru", "Russian", "Русский", "en-ru-uk", 5.1),
    _language("sr", "Serbian", "Српски", "bg-sr-hr-bs-sl-mk", 6.4, variants=(("sr", "Cyrillic"), ("sr_latn", "Latin"))),
    _language("si", "Sinhala", "සිංහල", "gu-bn-pa-si-or-as", None),
    _language("sk", "Slovak", "Slovenčina", "pl-cs-sk", 5.6),
    _language("sl", "Slovenian", "Slovenščina", "bg-sr-hr-bs-sl-mk", 10.3),
    _language("es", "Spanish", "Español", "en-es-it-pt", 5.7),
    _language("sv", "Swedish", "Svenska", "nl-sv-no-da-is-af", 14.5),
    _language("tg", "Tajik", "Тоҷикӣ", "tg", 11.8),
    _language("ta", "Tamil", "தமிழ்", "ta-te-kn-ml", 25.0),
    _language("tt", "Tatar", "Татарча", "tt-ba", 6.5),
    _language("te", "Telugu", "తెలుగు", "ta-te-kn-ml", 21.2),
    _language("th", "Thai", "ไทย", "th-lo", 8.7, "characters"),
    _language("tr", "Turkish", "Türkçe", "tr-az", 7.5),
    _language("tk", "Turkmen", "Türkmençe", "tk", 14.9),
    _language("uk", "Ukrainian", "Українська", "en-ru-uk", 6.5),
    _language("ur", "Urdu", "اردو", "hi-mr-ur", 13.1),
    _language("uz", "Uzbek", "Oʻzbekcha", "uz", 10.1, variants=(("uz-Latn", "Latin"), ("uz-Cyrl", "Cyrillic"), ("uz-Latin-Russian", "Mixed with Russian"))),
    _language("vi", "Vietnamese", "Tiếng Việt", "vi", 6.8),
)}
BASES = {code: language.base for language in LANGUAGES.values() for code, _ in language.variants}

# What follows is written by packaging/update-packs.py: the size of each download and the SHA-256 it must have.
REVISION = "0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239"
PACKS = {
    "am": (36730123, "51a75b6df8bdc1b1d220015c5a9849499dfe63b8e1c59b7e9d4fa5777f6bb827"),
    "ar": (31288180, "ab77dcb6a17fd2b4b0d0ecf1534f6b1147ab28dbabcd6e5a4c4340bdd5eeb4e3"),
    "be": (36771925, "550c75a2e67f7d9a8f9a294a30d174ea3d4e6823035ce7905581f034c406f744"),
    "bg-sr-hr-bs-sl-mk": (36792910, "5a0818f88129b4ca15a6e5684901329a056661d9b8b8025d69ac8bb242d9d189"),
    "bn": (35834382, "acf676cdf33b97072f83224a5af7af105f1a4d86d7e448b6a4afc5d387cba791"),
    "el": (35845004, "d3f8672c1908d2bcc34c92ee33b32ea89deea0c0e94559b923d5b4a7f3cc2361"),
    "en-es-it-pt": (32201841, "7f2dcfcf16abd076769291aff538afa48ae08697c1ec69b90c7b9896f28b2e20"),
    "en-km": (30127841, "3c967ecf85208ef859f8610084df306b844f01a82f072aeda1413f960774d590"),
    "en-ru-uk": (33400935, "5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53"),
    "fa": (35815690, "88dce8f9af55e337f325834222808017fe5764a35e5a8ac52375b4779808e71f"),
    "fr-de": (32274593, "bad824503ae2250abab9004e36e863746e540209e01200a2294314e185a6b226"),
    "gu-bn-pa-si-or-as": (38290793, "5199fb8981ed019731d7baa1b078043607814b9c10ee76f0ef741a4583d9c83d"),
    "he": (37799563, "dcda824d137c690816796803af6dfccaab82beb3a1d9387e446803b12aa2d365"),
    "hi-mr-ur": (31845582, "e3e961db0dfb0fc7508b70015280a1e7aae97d5a458840ca08b7d475e59a94ed"),
    "hu-fi-et": (37774766, "1a9748a89206e1dd0d34111d36e9c26e6ce81118da9258287601adcaaebca353"),
    "id-ms": (31307736, "5f4dc3a9a59b4ffbac3dfcef3cbd487c1859cb3967f38c1400e7a85230ae7eac"),
    "ja": (38764152, "a45ae9ceefd835f445129186d305162ee40a2c7603b2c8bd762e4a51cbb303d7"),
    "ka-hy": (36813389, "28977ea8f4dae34968e1bc8f717dc8c34773fdbad97e5991c4fa369e22e5d73b"),
    "kk-ky": (37766858, "9af0bc3bb49824d7c5e02a9f81118b19d5d8984af75479a8ab18e8e0ccc7bd12"),
    "ko": (37771646, "90628502ceb88b0d06f7d47a0d01f2a2c5be7ff5df940050c8a58837396a24f0"),
    "ku": (36787158, "142e1985f19571e75761fecd7d40d27d67f6c21090e4245cdebbb28205b08ae8"),
    "lt-lv": (36807639, "908d833e27a77289c20ff114b9567e45836d33eb7b79af037df649906b7d6991"),
    "mn": (36715471, "4ad0c074a4996f2e7de27a96504b5967fb53dc218b1c701c7c7b34d87f50f295"),
    "my": (35838550, "d0deec7b8c745e5f66424c3b98e745d300b0c5f881372a040216dfcbdffda7ce"),
    "nl-sv-no-da-is-af": (38278216, "f3953e13b986071c11fc333ae6d9ca973fc0a67e9364fb5203e4ac7082e8d234"),
    "pl-cs-sk": (31813763, "66ecf9a7b787e9dc77e8b1eb56357e38f309101ea8c531825b34961f8da891fd"),
    "ro-sq": (36809390, "3ded1e7a2330cf38ebabbf1521d90f91ab6f3c32fbf01be009910fc190546d91"),
    "ta-te-kn-ml": (38749394, "650a602c38c3472f0edc7aed79419fa059dc1b8887dc2e49e2333503add04853"),
    "tg": (36742394, "362f72d70df36b7c7dfeb78b440165d2c3035468dcb39eed0997aa371ebe2f69"),
    "th-lo": (36804870, "0293cfe94a3a344c308365e348570427d6436f7bcc737da961d69eedc4c2b7d8"),
    "tk": (36778359, "17c8a03f92f6a80f3d20536fea81b685b8fe801f7b2226c767cf0f27fb27c967"),
    "tr-az": (31313496, "8c24de3262e4615cb0734a32be7ebf9e48eaddf60d9a9bfd4f95d16bb0691a78"),
    "tt-ba": (37754681, "3417ec872ce7cd9fff0935534a01d788d05b66d5c3e1b6c84f2b46d020442052"),
    "uz": (34192838, "28593eb4d94907077162a508c3953913e25ee1ae7e1c49888812e86e4a955546"),
    "vi": (36794068, "57435cb0ccc03aabd571b15fe550dcb5474f7abc75d4e7f541aaa7d5cf6d25fe"),
    "yue": (39728127, "8e7cce5aed5c546930259bb7f0eb5073b72194c2a403775b5b30e00c32fec29e"),
    "zh": (37248428, "533cd1ccf30fc6f4e0308dfa81f80f0323bacc51a927c1850a24e7a8e176bb59"),
}
# (end)


def quality(language):
    """A word for how good the text will be, and what it is based on."""
    if language.error is None:
        return tr("Not tested"), tr("The makers of the model give no numbers for this language.")
    limits = (9, 15, 22) if language.unit == "words" else (6, 10, 15)
    word = (later("Very good"), later("Good"), later("Fair"), later("Basic"))[sum(language.error > limit for limit in limits)]
    test = (later("In a test by the makers of the model, about {number} of 100 words were wrong.") if language.unit == "words" else
            later("In a test by the makers of the model, about {number} of 100 characters were wrong."))
    return tr(word), tr(test, number=round(language.error))


def find(text, also=lambda language: language.name):
    """The languages whose English or own name, another one, a variant or the code fits the text."""
    text = text.strip().lower()

    def fits(language):
        names = [language.name, language.native, also(language), *(n for _, name in language.variants if name for n in (name, tr(name)))]
        return any(text in name.lower() for name in names) or text == language.base

    return [language for language in LANGUAGES.values() if fits(language)]


def megabytes(pack):
    return max(1, round(PACKS[pack][0] / 1e6))


class Library(QObject):
    """The user's languages, and the files they need."""

    changed = pyqtSignal()  # the user's languages, or which of them can be used
    progress = pyqtSignal(str, float)  # a pack, and how much of it is here: 0 to 1

    SPACE = 150_000_000  # needed on the disk for one more

    def __init__(self, settings, folder=None, source=None):
        super().__init__()
        self.settings = settings
        if sys.platform == "win32":
            own = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Cosquad Typing")
        elif sys.platform == "darwin":
            own = os.path.expanduser("~/Library/Application Support/Cosquad Typing")
        else:
            own = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "cosquad-typing")
        self.folder = folder or os.path.join(own, "languages")
        # Any copy of the files will do, since each has to have the right checksum.
        self.source = source or os.environ.get("COSQUAD_TYPING_SOURCE") or SOURCE.format(revision=REVISION)
        self.codes = []  # one of each language, in the order they were added
        for code in str(settings.value("languages", "") or "").split(","):
            if code in BASES and BASES[code] not in self.bases():
                self.codes.append(code)
        self.waiting = []  # packs to get
        self.current = None  # the one being downloaded
        self.fraction = 0.0
        self.interrupted = None  # a download to go on with: the pack and what is needed for that
        self.problems = {}  # for each pack that couldn't be had: why
        self.unusable = {}  # for each pack the engine couldn't load: how often
        self.network = None
        self.again = QTimer(self, singleShot=True, interval=10_000)
        self.again.timeout.connect(self._retry)

    # ---- which

    def bases(self):
        return [BASES[code] for code in self.codes]

    def code(self, base):
        return next((code for code in self.codes if BASES[code] == base), None)

    def path(self, pack):
        return os.path.join(self.folder, f"{pack}-{PACKS[pack][1][:8]}.tzf")

    def has(self, pack):
        return os.path.exists(self.path(pack))

    def ready(self):
        """The languages that can be used now, as (code, file)."""
        packs = [(code, LANGUAGES[BASES[code]].pack) for code in self.codes]
        return [(code, self.path(pack)) for code, pack in packs if self.has(pack) and self.unusable.get(pack, 0) < 2]

    def busy(self):
        return self.current is not None

    def _save(self):
        self.settings.setValue("languages", ",".join(self.codes))
        self.settings.sync()

    # ---- what the user does

    def start(self):
        """Gets what is missing and removes what isn't needed any more."""
        needed = {LANGUAGES[base].pack for base in self.bases()}
        try:
            for name in os.listdir(self.folder):
                if name.endswith((".tzf", ".part")) and name not in {os.path.basename(self.path(pack)) for pack in needed}:
                    os.remove(os.path.join(self.folder, name))
        except OSError:
            pass  # there is no folder yet
        for pack in sorted(needed):
            self._get(pack)

    def add(self, base):
        language = LANGUAGES[base]
        if base not in self.bases():
            self.codes.append(language.variants[0][0])
            self._save()
        self.problems.pop(language.pack, None)
        if self.unusable.pop(language.pack, 0) > 1:
            self._drop(language.pack)
        self._get(language.pack)
        self.changed.emit()

    def remove(self, base):
        pack = LANGUAGES[base].pack
        self.codes = [code for code in self.codes if BASES[code] != base]
        self._save()
        if all(LANGUAGES[other].pack != pack for other in self.bases()):
            self.problems.pop(pack, None)
            self._drop(pack)
        self.changed.emit()

    def set_variant(self, code):
        self.codes = [code if BASES[c] == BASES[code] else c for c in self.codes]
        self._save()
        self.changed.emit()

    def damaged(self, code):
        """The engine couldn't load it: get it again, but only once."""
        pack = LANGUAGES[BASES[code]].pack
        self.unusable[pack] = self.unusable.get(pack, 0) + 1
        if self.unusable[pack] == 1:
            self._drop(pack)
            self._get(pack)
        else:
            self.problems[pack] = tr("This language can't be loaded on this computer.")
        self.changed.emit()

    def _drop(self, pack):
        if pack in self.waiting:
            self.waiting.remove(pack)
        if pack == self.current:
            self._close()
            self._next()
        if self.interrupted and self.interrupted[0] == pack:
            self.interrupted = None
        for file in (self.path(pack), self.path(pack) + ".part"):
            try:
                os.remove(file)
            except OSError:
                pass

    # ---- downloading, one at a time

    def _get(self, pack):
        if not self.has(pack) and pack != self.current and pack not in self.waiting:
            self.waiting.append(pack)
            self._next()

    def _retry(self):
        for base in self.bases():
            self._get(LANGUAGES[base].pack)

    def _next(self):
        if self.current or not self.waiting:
            return
        pack = self.current = self.waiting.pop(0)
        self.part = self.path(pack) + ".part"
        before, self.interrupted = self.interrupted, None
        resumed = before is not None and before[0] == pack and os.path.exists(self.part)
        if resumed:
            _, self.received, self.sum, self.unpack = before
        else:
            self._begin()
        self.fraction = self.received / PACKS[pack][0]
        try:
            os.makedirs(self.folder, exist_ok=True)
            if shutil.disk_usage(self.folder).free < self.SPACE:
                return self._failed(tr("The disk is full: {size} MB are needed.", size=self.SPACE // 1000000))
            self.file = open(self.part, "ab" if resumed else "wb")
        except OSError as e:
            return self._failed(tr("Can't save it: {why}.", why=e.strerror))
        if self.network is None:
            self.network = QNetworkAccessManager(self)
        request = QNetworkRequest(QUrl(self.source.rstrip("/") + f"/{pack}.tzf.gz"))
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "cosquad-typing")
        request.setTransferTimeout(30_000)  # without any data for this long
        if resumed:
            request.setRawHeader(b"Range", b"bytes=%d-" % self.received)
        self.whole = False
        self.reply = self.network.get(request)
        self.reply.readyRead.connect(self._read)
        self.reply.finished.connect(self._finished)
        self.progress.emit(pack, self.fraction)

    def _begin(self):
        self.received, self.sum, self.unpack = 0, hashlib.sha256(), zlib.decompressobj(31)

    def _read(self):
        data, status = bytes(self.reply.readAll()), self.reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if status not in (200, 206) or not data:
            return  # an error page
        if status == 200 and self.reply.request().hasRawHeader(b"Range") and not self.whole:
            self.whole = True  # this server can't go on from the middle
            self._begin()
            self.file.truncate(0)
        self.received += len(data)
        if self.received > PACKS[self.current][0]:
            return self._failed(tr("The download was damaged."))
        self.sum.update(data)
        try:
            self.file.write(self.unpack.decompress(data))
        except zlib.error:
            return self._failed(tr("The download was damaged."))
        except OSError as e:
            return self._failed(tr("Can't save it: {why}.", why=e.strerror))
        self.fraction = self.received / PACKS[self.current][0]
        self.progress.emit(self.current, self.fraction)

    def _finished(self):
        reply, error = self.reply, self.reply.error()
        if error != QNetworkReply.NetworkError.NoError:
            errors = QNetworkReply.NetworkError
            if error in (errors.ContentNotFoundError, errors.ContentGoneError, errors.ContentAccessDenied):
                return self._failed(tr("This file isn't offered any more. Update Cosquad Typing."))
            if error in (errors.OperationCanceledError, errors.TimeoutError):
                return self._failed(tr("The connection was lost."), again=True)
            if reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute):
                return self._failed(tr("The server has a problem."), again=True)
            return self._failed(tr("No internet connection."), again=True)
        self._read()
        if self.current is None:
            return  # failed while reading the rest
        pack = self.current
        if self.sum.hexdigest() != PACKS[pack][1]:
            return self._failed(tr("The download was damaged."))
        try:
            self.file.write(self.unpack.flush())
            self.file.close()  # without waiting for the disk: a file lost in a power cut is noticed and downloaded again
            os.replace(self.part, self.path(pack))
        except OSError as e:
            return self._failed(tr("Can't save it: {why}.", why=e.strerror))
        self.problems.pop(pack, None)
        self._close()
        self.changed.emit()
        self._next()

    def _failed(self, why, again=False):
        self.problems[self.current] = tr("{problem} Trying again soon.", problem=why) if again else why
        if again:
            self.again.start()
            if self.received:
                self.interrupted = self.current, self.received, self.sum, self.unpack
        self._close(keep=again)
        self.changed.emit()
        self._next()

    def _close(self, keep=False):
        """Ends the current download, whatever its state."""
        self.current = None
        reply, self.reply = getattr(self, "reply", None), None
        if reply is not None:
            reply.blockSignals(True)
            reply.abort()
            reply.deleteLater()
        file = getattr(self, "file", None)
        if file is not None and not file.closed:
            try:
                file.close()
            except OSError:
                pass  # the disk is full
        self.file = None
        if not keep:
            try:
                os.remove(self.part)
            except OSError:
                pass

    def shutdown(self):
        self.waiting.clear()
        self.again.stop()
        if self.current:
            self._close()
