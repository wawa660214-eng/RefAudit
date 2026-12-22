#!/usr/bin/env python3
"""convert_external.py HALLMARK_DIR -- convert externally labeled sets, labels untouched.

Source: HALLMARK v1.2.5 (Reizinger, MIT license, arXiv:2607.18360), folder data/v1.2.
  dev_hallmark     60 entries of dev_public, used while preparing v3.1.0 (NOT held out)
  walters_wilder  341 journal-article citations written by ChatGPT-3.5/GPT-4 for 84 literature
                  reviews; labels by Walters & Wilder (Sci Rep 2023;13:14045), by hand
  gptzero_neurips  invented references found by GPTZero in papers accepted at NeurIPS 2025
  crossdomain     200 entries of test_crossdomain (biology, medicine and other fields):
                  100 valid, 100 perturbed, stratified by error type
"""
import json
import os
import random
import re
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(sys.argv[1], "data", "v1.2")


def load(name):
    L = [json.loads(l) for l in open(os.path.join(SRC, name + ".jsonl"), encoding="utf-8") if l.strip()]
    return [e for e in L if e.get("generation_method") != "canary"]


def conv(e, k, setname):
    f = e["fields"]
    clean = lambda v: re.sub(r"\s+", " ", re.sub(r"[{}]", "", str(v or ""))).strip()
    ref = {"title": clean(f.get("title")), "authors": "; ".join(a.strip() for a in re.split(r"\s+and\s+", clean(f.get("author"))) if a.strip()),
           "journal": clean(f.get("journal") or f.get("booktitle")), "year": clean(f.get("year")),
           "volume": clean(f.get("volume")), "issue": clean(f.get("number")), "pages": clean(f.get("pages")).replace("--", "-"),
           "doi": clean(f.get("doi")), "url": clean(f.get("url")), "type": e.get("bibtex_type")}
    return {"id": "%s-%03d" % (setname, k), "source_key": e["bibtex_key"],
            "label": "real" if e["label"] == "VALID" else "problem",
            "stratum": e.get("hallucination_type") or "valid", "explanation": e.get("explanation"),
            "ref": {a: b for a, b in ref.items() if b}}


def pick(L, n_valid, n_bad, seed):
    rng = random.Random(seed)
    valid = [e for e in L if e["label"] == "VALID"]
    by = defaultdict(list)
    for e in L:
        if e["label"] != "VALID":
            by[e["hallucination_type"]].append(e)
    for v in by.values():
        rng.shuffle(v)
    bad, kinds = [], sorted(by)
    while len(bad) < n_bad and any(by.values()):
        for t in kinds:
            if by[t] and len(bad) < n_bad:
                bad.append(by[t].pop())
    out = rng.sample(valid, min(n_valid, len(valid))) + bad
    rng.shuffle(out)
    return out


SETS = {"dev_hallmark": lambda: pick(load("dev_public"), 30, 30, 5),
        "walters_wilder": lambda: load("supplement_chatgpt_citations"),
        "gptzero_neurips": lambda: load("gptzero_neurips2025"),
        "crossdomain": lambda: pick(load("test_crossdomain"), 100, 100, 2026)}
for name, fn in SETS.items():
    items = [conv(e, k, name) for k, e in enumerate(fn(), 1)]
    json.dump({"_source": "HALLMARK v1.2.5", "items": items},
              open(os.path.join(HERE, "data", name + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(name, len(items), sum(i["label"] == "real" for i in items), "real")
