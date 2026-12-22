#!/usr/bin/env python3
"""build_confirm.py HALLMARK_DIR -- confirmation set F, drawn after v3.1.1 was frozen.

120 entries of test_public (machine-learning papers, a part of HALLMARK not opened before) and 120
entries of test_crossdomain that set C did not contain; one half of each valid, the other half
perturbed, stratified by error type.  Titles that occur in any earlier set are left out.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "convert_external.py"), encoding="utf-8").read().split("\nSETS = ")[0]
exec(compile(src, "convert_external.py", "exec"))          # load(), conv(), pick() exactly as for set C

key = lambda t: re.sub(r"\W", "", str(t or "").lower())
seen = set()
for f in ("dev", "dev_hallmark", "devbench", "walters_wilder", "gptzero_neurips", "crossdomain", "reallife", "correction"):
    for i in json.load(open(os.path.join(HERE, "data", f + ".json"), encoding="utf-8"))["items"]:
        seen.add(key((i.get("ref") or {}).get("title")))
        seen.add(i.get("source_key"))
out = []
for part, seed in (("test_public", 20261223), ("test_crossdomain", 20261224)):
    pool = [e for e in load(part) if key(re.sub(r"[{}]", "", e["fields"].get("title") or "")) not in seen and e["bibtex_key"] not in seen]
    chosen = pick(pool, 60, 60, seed)
    print(part, "pool", len(pool), "drawn", len(chosen), sum(e["label"] == "VALID" for e in chosen), "valid")
    out += [dict(conv(e, 0, "confirm"), part=part) for e in chosen]
for k, i in enumerate(out, 1):
    i["id"] = "confirm-%03d" % k
json.dump({"_source": "HALLMARK v1.2.5", "items": out}, open(os.path.join(HERE, "data", "confirm.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print(len(out))
