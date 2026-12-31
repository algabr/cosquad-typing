#!/usr/bin/python3
"""Writes the newest language packs of the model into app/languages.py: the revision, sizes and checksums.

Run it when the makers of the model publish better packs, and try the languages before a release.
"""

import json
import os
import re
import urllib.request

API = "https://huggingface.co/api/models/TelegramMessenger/TinyASR"
FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../app/languages.py")


def get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "cosquad-typing"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.load(reply)


revision = get(API)["sha"]
with open(FILE, encoding="utf-8") as f:
    source = f.read()
used = set(re.findall(r'^    _language\(.*?"([a-z]+(?:-[a-z]+)*)", (?:[\d.]+|None)', source, flags=re.M))
packs = {}
for f in get(f"{API}/tree/{revision}/models"):
    name = f["path"].split("/")[1].removesuffix(".tzf.gz")
    if name in used:
        packs[name] = (f["size"], f["lfs"]["oid"])
missing = used - set(packs)
assert not missing, f"no longer there: {missing}"
lines = [f'REVISION = "{revision}"', "PACKS = {", *(f'    "{name}": ({size}, "{sha}"),' for name, (size, sha) in sorted(packs.items())), "}"]
source = re.sub(r'REVISION = "\w*"\nPACKS = \{.*?\}\n(?=# \(end\))', lambda _: "\n".join(lines) + "\n", source, flags=re.S)
with open(FILE, "w", encoding="utf-8") as f:
    f.write(source)
print(f"{len(packs)} packs of revision {revision}")
