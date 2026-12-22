#!/usr/bin/env python3
"""build_confirm2.py HALLMARK_DIR -- confirmation set J, drawn after v3.2.0 was frozen.

60 valid and 60 perturbed entries of test_public (machine-learning papers), 60 valid entries of
raw_crossdomain_valid and 60 perturbed ones of test_crossdomain (journal articles of many fields),
the perturbed ones stratified by error type.  Titles that occur in any earlier set are left out,
and no title is drawn twice.
"""
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "convert_external.py"), encoding="utf-8").read().split("\nSETS = ")[0]
exec(compile(src, "convert_external.py", "exec"))          # load(), conv(), pick() exactly as for set C

key = lambda t: re.sub(r"\W", "", str(t or "").lower())
seen = set()
for f in ("dev", "dev_hallmark", "devbench", "walters_wilder", "gptzero_neurips", "crossdomain", "reallife", "correction", "confirm", "reallife2", "reallife3"):
    for i in json.load(open(os.path.join(HERE, "data", f + ".json"), encoding="utf-8"))["items"]:
        seen.add(key((i.get("ref") or {}).get("title")))
        seen.add(i.get("source_key"))
out = []
rng = random.Random(20261227)
for part, seed, n_valid, n_problem in (("test_public", 20261227, 60, 60), ("raw_crossdomain_valid", 20261228, 60, 0), ("test_crossdomain", 20261229, 0, 60)):
    pool = [e for e in load(part) if key(re.sub(r"[{}]", "", e["fields"].get("title") or "")) not in seen and e["bibtex_key"] not in seen]
    first = {}                                      # one entry per title, chosen at random
    rng.shuffle(pool)
    for e in pool:
        first.setdefault(key(re.sub(r"[{}]", "", e["fields"].get("title") or "")), e)
    chosen = pick(list(first.values()), n_valid, n_problem, seed)
    seen |= {key(re.sub(r"[{}]", "", e["fields"].get("title") or "")) for e in chosen}
    print(part, "pool", len(pool), "drawn", len(chosen), sum(e["label"] == "VALID" for e in chosen), "valid")
    out += [dict(conv(e, 0, "confirm2"), part=part) for e in chosen]
for k, i in enumerate(out, 1):
    i["id"] = "confirm2-%03d" % k
json.dump({"_source": "HALLMARK v1.2.5", "items": out}, open(os.path.join(HERE, "data", "confirm2.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print(len(out))
