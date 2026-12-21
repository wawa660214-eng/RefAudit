#!/usr/bin/env python3
"""build_correction.py -- 140 citations with one known error each; the truth comes from PubMed.

PubMed's records are supplied by publishers and curated by the NLM, separately from the
Crossref deposit that RefAudit corrects from, so agreement is a test and not a tautology.
Random PMIDs (seeded) are kept when the record is an English journal article with a DOI,
at least two authors, a volume and pages.  Seven strata of 20: one field is altered per item.
"""
import json
import os
import random
import re
import sys
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))
import sources as S  # noqa: E402
import verify_references as vr  # noqa: E402
sys.path.insert(0, os.path.join(HERE, ".."))
from build_benchmark import corrupt_doi  # noqa: E402

SEED, PER = 20261221, 20
FIELDS = ["doi", "title", "authors", "journal", "year", "volume", "pages"]
rng = random.Random(SEED)


def full_pages(p):
    m = re.match(r"^(\d+)-(\d+)$", p or "")
    if m and len(m.group(2)) < len(m.group(1)):
        return m.group(1) + "-" + m.group(1)[:-len(m.group(2))] + m.group(2)
    return p


pool, seen = [], set()
while len(pool) < PER * len(FIELDS) + 60:
    ids = [str(rng.randint(10900000, 39500000)) for _ in range(150)]
    r = requests.get(S.EUTILS + "/esummary.fcgi?db=pubmed&retmode=json&tool=refcheck&id=" + ",".join(ids), timeout=60)
    time.sleep(0.5)
    if r.status_code != 200:
        continue
    res = r.json().get("result", {})
    for u in ids:
        rec = res.get(u) or {}
        if rec.get("error") or "Journal Article" not in (rec.get("pubtype") or []) or rec.get("lang") != ["eng"]:
            continue
        if any(t in (rec.get("pubtype") or []) for t in ("Published Erratum", "Retracted Publication", "Comment")):
            continue
        m = S.pubmed_extract(rec)
        if m["doi"] and m["doi"] not in seen and len(m["authors_full"]) >= 2 and m["volume"] and \
                re.match(r"^\d+-\d+$", m["page"] or "") and len(m["title"].split()) >= 6 and m["year"]:
            seen.add(m["doi"])
            pool.append({"pmid": u, "authors": "; ".join(m["authors_full"]), "year": m["year"], "title": m["title"],
                         "journal": m["container"], "journal_abbr": rec.get("source"), "volume": m["volume"],
                         "issue": m["issue"] or "", "pages": full_pages(m["page"]), "doi": m["doi"]})
items, donors = [], pool[PER * len(FIELDS):]
for k in range(PER * len(FIELDS)):
    t, f, d = pool[k], FIELDS[k % len(FIELDS)], rng.choice(donors)
    ref = {x: t[x] for x in ("authors", "year", "title", "journal", "volume", "issue", "pages", "doi") if t[x]}
    ref["journal"] = re.sub(r"\s*\(.*?\)|\s*:.*$", "", ref["journal"])          # as an author would write it
    if f == "doi":
        ref["doi"] = corrupt_doi(t["doi"], rng)
    elif f == "title":                                                          # two content words replaced
        w = ref["title"].split()
        idx = sorted(range(len(w)), key=lambda i: -len(w[i]))[:4]
        dw = [x for x in d["title"].split() if len(x) > 5] or ["analysis", "effects"]
        for i in rng.sample(idx, 2):
            w[i] = rng.choice(dw).strip(".,:;").lower()
        ref["title"] = " ".join(w)
    elif f == "authors":                                                        # first author replaced
        a = ref["authors"].split("; ")
        ref["authors"] = "; ".join([d["authors"].split("; ")[0]] + a[1:])
    elif f == "journal":
        while vr.journal_similarity(d["journal"], t["journal"]) >= 0.30:
            d = rng.choice(donors)
        ref["journal"] = re.sub(r"\s*\(.*?\)|\s*:.*$", "", d["journal"])
    elif f == "year":
        ref["year"] = t["year"] + rng.choice([-3, -2, 2, 3])
    elif f == "volume":
        ref["volume"] = str(int(re.sub(r"\D", "", t["volume"]) or 1) + rng.randint(1, 9))
    elif f == "pages":
        a, b = map(int, re.match(r"(\d+)-(\d+)", t["pages"]).groups())
        s = rng.randint(11, 300)
        ref["pages"] = "%d-%d" % (a + s, b + s)
    items.append({"id": "correction-%03d" % (k + 1), "label": "problem", "stratum": f, "truth": t, "ref": ref})
json.dump({"_seed": SEED, "_drawn_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "items": items},
          open(os.path.join(HERE, "data", "correction.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("written", len(items), "from a pool of", len(pool))
