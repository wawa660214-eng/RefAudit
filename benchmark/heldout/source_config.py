#!/usr/bin/env python3
"""source_config.py SET ... -- what each combination of indexes contributes, verdict policy of
version 3.1.0 held constant (offline; uses the independent look-ups stored in results/).

  matched      a consulted index holds the work
  other DOI    ... but its record carries another DOI than the record of the full tool
               (usually a preprint, reprint or second deposit; for invented items any match counts)
  flagged      accused: not found in Crossref and OpenAlex, both consulted; or title found under other authors
  warned       not found, but the combination cannot meet the rule
"""
import itertools
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ablate import ALL, FABRICATED, eligible, load  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
out = {}
for name in sys.argv[1:]:
    rows = [r for r in load(name) if eligible(r)]
    groups = {"real": [r for r in rows if r["label"] == "real"],
              "invented": [r for r in rows if r["label"] != "real" and r["stratum"] in FABRICATED
                           and not (name == "walters_wilder" and r["stratum"] == "swapped_authors")]}
    real = groups["real"]
    only = {s: sum(r["per_source"][s]["found"] and not any(r["per_source"][t]["found"] for t in ALL if t != s) for r in real) for s in ALL}
    res = {"n_real": len(real), "n_invented": len(groups["invented"]), "found_only_by": only,
           "found_by": {s: sum(r["per_source"][s]["found"] for r in real) for s in ALL}, "configurations": []}
    for k in (1, 2, 3):
        for use in itertools.combinations(ALL, k):
            o = {"sources": "+".join(use)}
            for g, rs in groups.items():
                m = f = w = d = 0
                for r in rs:
                    ps = [r["per_source"][s] for s in use]
                    hit = [p for p in ps if p["found"]]
                    if hit:
                        m += 1
                        d += g == "real" and bool(hit[0]["doi"] and r["suggested_doi"]) and hit[0]["doi"].lower() != r["suggested_doi"].lower()
                    elif any(p["chimera"] for p in ps) or {"crossref", "openalex"} <= set(use):
                        f += 1
                    else:
                        w += 1
                o[g] = {"matched": m, "other_doi": d, "flagged": f, "warned": w}
            res["configurations"].append(o)
    out[name] = res
    print("==", name, {k: v for k, v in res.items() if k != "configurations"})
    for o in res["configurations"]:
        print("%-26s real %s | invented %s" % (o["sources"], o["real"], o["invented"]))
json.dump(out, open(os.path.join(HERE, "results", "source_config.json"), "w"), indent=1)
