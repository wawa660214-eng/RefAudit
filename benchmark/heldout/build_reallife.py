#!/usr/bin/env python3
"""build_reallife.py -- real reference strings, exactly as printed in published papers.

Source: the bibliographies that publishers deposit with Crossref ("reference" field,
"unstructured" text).  Citing papers are journal articles published 2010-2021, i.e. before
ChatGPT was released (30 November 2022), so every string is a human-written citation of a
work its authors used.  The cited work itself need not be in Crossref: books, reports,
theses, web pages and regional journals appear in their natural proportions.
Two strata of citing papers: "general" (random over Crossref) and "regional" (random over
publishers outside the Anglophone world).  At most 3 references are drawn per paper.
    python build_reallife.py dev 80 SEED | python build_reallife.py reallife 240 SEED
"""
import json
import os
import random
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
sys.path.insert(0, HERE)
import replay  # noqa: E402
import refinput  # noqa: E402

# SciELO (Brazil), CSIC (Spain), Airiti (Taiwan), and publishers found by country name
COUNTRIES = ["Taiwan", "Brazil", "Spain", "Korea", "Indonesia", "Turkey", "Mexico", "Ukraine", "Colombia", "Poland",
             "Japan", "Russia"]
name, n_target, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
rng = random.Random(seed)
import requests


def api(path):
    for k in range(6):
        with open("/tmp/refaudit_locks/api.crossref.org", "a+") as lk:
            import fcntl
            fcntl.flock(lk, fcntl.LOCK_EX)
            time.sleep(1.05)
            r = requests.get("https://api.crossref.org" + path, timeout=90)
        if r.status_code == 200:
            return r.json()["message"]
        time.sleep(3 * (k + 1))
    raise SystemExit("Crossref did not answer: " + path)


os.makedirs("/tmp/refaudit_locks", exist_ok=True)
FLT = "has-references:true,type:journal-article,from-pub-date:2010-01-01,until-pub-date:2021-12-31"
exclude = set()
for f in ("dev", "reallife", "reallife2", "reallife3", "reallife4", "reallife5"):
    p = os.path.join(HERE, "data", f + ".json")
    if os.path.exists(p) and f != name:
        exclude |= {i["citing_doi"] for i in json.load(open(p))["items"]}

members = []
for c in COUNTRIES:
    ms = [m for m in api("/members?rows=100&query=" + c)["items"]
          if c.lower() in (m.get("location") or "").lower() and m["counts"]["total-dois"] > 300]
    members += [(c, m["id"]) for m in rng.sample(ms, min(4, len(ms)))]
print(len(members), "regional publishers")


def draw(stratum, need):
    got, tries = [], 0
    while len(got) < need and tries < 120:
        tries += 1
        if stratum == "general":
            items = api("/works?sample=60&select=DOI,reference,container-title&filter=" + FLT)["items"]
        else:
            c, mid = rng.choice(members)
            items = api("/works?sample=20&select=DOI,reference,container-title&filter=%s,member:%s" % (FLT, mid))["items"]
        for w in items:
            if w["DOI"].lower() in exclude or len(got) >= need:
                continue
            strings = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", r["unstructured"])).strip()
                       for r in w.get("reference") or [] if r.get("unstructured")]
            strings = [s for s in strings if 40 <= len(s) <= 500 and re.search(r"\b(1[89]|20)\d\d\b", s)]
            if not strings:
                continue
            exclude.add(w["DOI"].lower())
            for s in rng.sample(strings, min(3, len(strings))):
                if len(got) < need:
                    got.append({"stratum": stratum, "citing_doi": w["DOI"].lower(), "string": s,
                                "citing_journal": (w.get("container-title") or [""])[0]})
        print(stratum, tries, len(got), flush=True)
    return got


rows = draw("general", n_target // 2) + draw("regional", n_target - n_target // 2)
items = []
for k, r in enumerate(rows, 1):
    ref = refinput.parse_text(r["string"])[0]      # the tool's own plain-text parser, one entry at a time
    items.append({"id": "%s-%03d" % (name, k), "label": "real", "stratum": r["stratum"],
                  "citing_doi": r["citing_doi"], "citing_journal": r["citing_journal"],
                  "string": r["string"], "ref": ref})
json.dump({"_drawn_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "_seed": seed, "_filter": FLT,
           "_members": members, "items": items},
          open(os.path.join(HERE, "data", name + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("written", len(items))
