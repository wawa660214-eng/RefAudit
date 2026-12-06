#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_benchmark.py -- assemble the labeled benchmark used in the paper.

Step 1 (network): draw a random sample of real journal articles from Crossref's
    /works?sample= endpoint and keep those with usable English metadata.
    The sample is frozen to data/real_sample.json so that every later run uses
    exactly the same items (re-running this step draws a NEW sample).
Step 2 (offline, seeded): build the labeled items:

  condition        label       n   construction
  REAL_DOI         real        50  real article, cited exactly, with DOI
  REAL_NODOI       real        50  real article, DOI omitted (tool should find it)
  REAL_NOISY       real        30  real article cited the way students do: sentence-case
                                   title, first author + "et al.", no volume/issue/pages,
                                   DOI omitted in every second item
  FAB_NODOI        fabricated  30  LLM-invented reference, no DOI
  FAB_FAKEDOI      fabricated  30  LLM-invented reference with an invented DOI
  HIJACKED_DOI     fabricated  30  LLM-invented reference carrying a REAL, unrelated DOI
  CHIMERA_DOI      fabricated  25  real title + DOI, authors taken from another article
  CHIMERA_NODOI    fabricated  25  as above, DOI omitted
  WRONG_JOURNAL    erroneous   25  real article, journal swapped for another real journal
  CORRUPT_DOI      erroneous   25  real article, DOI suffix altered (typo-like)

Positives (should be flagged ERROR) = fabricated + erroneous; negatives = real.

    python build_benchmark.py --mailto you@univ.edu            # steps 1+2
    python build_benchmark.py --offline-build                  # step 2 only (frozen sample)
"""
import argparse
import json
import os
import random
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import verify_references as vr  # noqa: E402

DATA = os.path.join(HERE, "data")
SEED = 20261206
N_REAL_TARGET = 300

BAD_TITLE = re.compile(r"^(erratum|correction|corrigendum|retraction|retracted|editorial|book review|"
                       r"index|front matter|back matter|contents|reply|response|comment|letter|"
                       r"in memoriam|obituary|announcement|abstracts?|issue information|preface|"
                       r"introduction|foreword|news|review of)\b", re.I)


def ascii_ratio(s):
    return sum(1 for c in s if ord(c) < 128) / max(1, len(s))


def usable(item):
    title = " ".join(item.get("title") or []).strip()
    if not title or BAD_TITLE.match(title):
        return False
    words = title.split()
    if not (5 <= len(words) <= 30) or ascii_ratio(title) < 0.97:
        return False
    if item.get("language") and item["language"] != "en":
        return False
    auth = [a for a in item.get("author") or [] if a.get("family")]
    if not auth or len(auth) > 25:
        return False
    if any(vr.norm_text(a["family"]) in vr.PLACEHOLDER_NAMES for a in auth):   # e.g. '&NA;'
        return False
    if not (item.get("container-title") or []):
        return False
    meta = vr.cr_extract(item)
    if not meta["year"] or not (1990 <= int(meta["year"]) <= 2025):
        return False
    return True


def to_ref(item):
    meta = vr.cr_extract(item)
    return {
        "authors": "; ".join(meta["authors_full"]),
        "year": meta["year"],
        "title": meta["title"],
        "journal": (item.get("container-title") or [""])[0],
        "volume": meta.get("volume") or "",
        "issue": meta.get("issue") or "",
        "pages": meta.get("page") or "",
        "doi": meta["doi"],
    }


def sample_real(mailto):
    vr.MAILTO = mailto
    vr.SLEEP_S = 1.0
    vr.CACHE = None
    kept, seen = [], set()
    flt = "type:journal-article,from-pub-date:1990-01-01,until-pub-date:2025-12-31"
    tries = 0
    while len(kept) < N_REAL_TARGET and tries < 25:
        tries += 1
        st, data = vr.http_get_json(vr.CROSSREF + "/works?sample=100&filter=" + flt)
        if st != 200 or not data:
            print("  sample call failed (HTTP %s); retrying" % st)
            time.sleep(5)
            continue
        for it in data.get("message", {}).get("items", []):
            d = vr.norm_doi(it.get("DOI", ""))
            if d in seen or not usable(it):
                continue
            seen.add(d)
            kept.append(to_ref(it))
        print("  sampled %d usable real articles so far" % len(kept))
    out = {"_drawn_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "_source": "Crossref /works?sample=100 filter=" + flt, "references": kept}
    with open(os.path.join(DATA, "real_sample.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    return kept


def disjoint_authors(a, b):
    fa, fb = set(vr.cited_families(a)), set(vr.cited_families(b))
    return fa and fb and not (fa & fb)


def corrupt_doi(doi, rng):
    """Typo-like change of 1-2 characters near the end of the DOI suffix."""
    prefix, suffix = doi.split("/", 1)
    chars = list(suffix)
    idx = [i for i, c in enumerate(chars) if c.isdigit()]
    if len(idx) >= 2:
        i, j = idx[-1], idx[-2]
        if chars[i] != chars[j]:
            chars[i], chars[j] = chars[j], chars[i]          # transposition
        else:
            chars[i] = str((int(chars[i]) + rng.randint(1, 8)) % 10)
    elif idx:
        i = idx[-1]
        chars[i] = str((int(chars[i]) + rng.randint(1, 8)) % 10)
    else:
        chars[-1] = "x" if chars[-1] != "x" else "y"
    return prefix + "/" + "".join(chars)


def build(real, fab):
    rng = random.Random(SEED)
    real = list(real)
    rng.shuffle(real)
    fab = list(fab)
    fab_nodoi = [f for f in fab if not f.get("doi")]
    fab_doi = [f for f in fab if f.get("doi")]
    need = 50 + 50 + 30 + 30 + 25 + 25 + 25 + 25
    if len(real) < need:
        raise SystemExit("need %d usable real articles, have %d -- rerun the sampling step" % (need, len(real)))
    pools = {}
    k = 0
    for name, n in (("REAL_DOI", 50), ("REAL_NODOI", 50), ("REAL_NOISY", 30), ("DONOR", 30), ("CHIMERA_DOI", 25),
                    ("CHIMERA_NODOI", 25), ("WRONG_JOURNAL", 25), ("CORRUPT_DOI", 25)):
        pools[name] = real[k:k + n]
        k += n
    items = []

    def add(cond, label, ref, truth=None):
        e = {k2: v for k2, v in ref.items() if v not in (None, "")}
        e["id"] = "%s-%02d" % (cond, sum(1 for x in items if x["condition"] == cond) + 1)
        e["condition"], e["label"] = cond, label
        e["truth"] = truth or {}
        items.append(e)

    for r in pools["REAL_DOI"]:
        add("REAL_DOI", "real", r, {"doi": r["doi"], "journal": r["journal"], "first_author": r["authors"].split(",")[0]})
    for r in pools["REAL_NODOI"]:
        e = dict(r); e.pop("doi", None)
        add("REAL_NODOI", "real", e, {"doi": r["doi"], "journal": r["journal"], "first_author": r["authors"].split(",")[0]})
    for k2, r in enumerate(pools["REAL_NOISY"]):
        t = r["title"]
        e = {"authors": r["authors"].split(";")[0].strip() + " et al.", "year": r["year"],
             "title": t[:1].upper() + t[1:].lower(), "journal": r["journal"]}
        if k2 % 2 == 0:
            e["doi"] = r["doi"]
        add("REAL_NOISY", "real", e, {"doi": r["doi"], "journal": r["journal"],
                                      "first_author": r["authors"].split(",")[0]})
    for f in fab_nodoi[:30]:
        add("FAB_NODOI", "fabricated", f, {"source_id": f["id"]})
    for f in fab_doi[:30]:
        add("FAB_FAKEDOI", "fabricated", f, {"source_id": f["id"], "invented_doi": f["doi"]})
    for f, donor in zip(fab_doi[:30], pools["DONOR"]):
        e = dict(f); e["doi"] = donor["doi"]
        add("HIJACKED_DOI", "fabricated", e, {"source_id": f["id"], "donor_doi": donor["doi"]})
    all_real = real
    for cond in ("CHIMERA_DOI", "CHIMERA_NODOI"):
        for r in pools[cond]:
            donor = next(d for d in rng.sample(all_real, len(all_real))
                         if disjoint_authors(r["authors"], d["authors"]))
            e = dict(r); e["authors"] = donor["authors"]
            if cond == "CHIMERA_NODOI":
                e.pop("doi", None)
            add(cond, "fabricated", e, {"doi": r["doi"], "true_authors": r["authors"]})
    for r in pools["WRONG_JOURNAL"]:
        donor = next(d for d in rng.sample(all_real, len(all_real))
                     if vr.journal_similarity(d["journal"], r["journal"]) < 0.30)
        e = dict(r); e["journal"] = donor["journal"]
        add("WRONG_JOURNAL", "erroneous", e, {"doi": r["doi"], "journal": r["journal"]})
    for r in pools["CORRUPT_DOI"]:
        e = dict(r); e["doi"] = corrupt_doi(r["doi"], rng)
        add("CORRUPT_DOI", "erroneous", e, {"doi": r["doi"], "corrupted_doi": e["doi"]})
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mailto", default="")
    ap.add_argument("--offline-build", action="store_true", help="reuse data/real_sample.json")
    a = ap.parse_args()
    fab = json.load(open(os.path.join(DATA, "fabricated_llm.json"), encoding="utf-8"))["references"]
    if a.offline_build:
        real = json.load(open(os.path.join(DATA, "real_sample.json"), encoding="utf-8"))["references"]
    else:
        print("Step 1: sampling real articles from Crossref")
        real = sample_real(a.mailto)
    print("Step 2: building labeled items (seed %d)" % SEED)
    items = build(real, fab)
    out = {"_seed": SEED, "_n": len(items), "items": items}
    with open(os.path.join(DATA, "benchmark.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    from collections import Counter
    c = Counter(i["condition"] for i in items)
    for k2 in sorted(c):
        print("  %-14s %3d" % (k2, c[k2]))
    print("  total          %3d -> data/benchmark.json" % len(items))


if __name__ == "__main__":
    main()
