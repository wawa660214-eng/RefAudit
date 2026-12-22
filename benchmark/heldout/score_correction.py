#!/usr/bin/env python3
"""score_correction.py -- field-level accuracy of the proposed corrections (offline).

Definitions
  proposed        the checker attached a corrected record to the citation
  right work      the DOI of the record is the DOI of the work that was cited (PubMed's DOI)
  field correct   the value in the proposal equals PubMed's value after normalisation
                  (case, accents, punctuation, HTML; journal names may be abbreviated;
                  '1273-96' equals '1273-1296'; authors: same family names in the same order)
  fully correct   right work and all seven fields correct
  repaired        the one altered field is correct in the proposal
  announced       the report names the altered field, so a reader can see what was wrong
Differences from PubMed are not always errors of the proposal: publishers deposit online and
print years, and article numbers instead of pages.  They are counted as differences all the same.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "..", "src"), HERE]
import verify_references as vr  # noqa: E402
from stats import prop  # noqa: E402

TAG = sys.argv[1] if len(sys.argv) > 1 else ""          # e.g. .v330
FIELDS = ["doi", "title", "authors", "journal", "year", "volume", "pages"]
NAMES = {"doi": ("doi", "DOI"), "title": ("title",), "authors": ("author", "AUTHOR"), "journal": ("journal", "JOURNAL"),
         "year": ("year",), "volume": ("volume",), "pages": ("pages",)}


def families(authors):
    """Family names in order; 'Roberson JB Jr' = 'Roberson, J. B.', curly quotes and hyphens = straight."""
    out = []
    for c in str(authors or "").split(";"):
        c = re.sub(r"\s+(Jr|Sr|2nd|3rd|II|III)\.?\s*$", "", vr.strip_accents(c.strip()))
        c = c.split(",")[0] if "," in c else re.sub(r"\s+[A-Z\u00d8]{1,3}$", "", c)
        out.append(re.sub(r"[^a-z\u00f8]", "", c.lower()))
    return out


def same(f, a, t):
    x, y = a.get(f), t.get(f)
    if f == "doi":
        return vr.norm_doi(x) == vr.norm_doi(y)
    if f == "title":
        return vr.title_similarity(x or "", y) >= 0.93
    if f == "authors":
        return families(x) == families(y)
    if f == "journal":
        return max(vr.journal_similarity(x or "", y), vr.journal_similarity(x or "", t.get("journal_abbr") or "")) >= vr.JOURNAL_OK
    if f == "year":
        return str(x) == str(y)
    if f == "pages":
        return bool(x) and not vr._pages_differ(x, y)
    return re.sub(r"\D", "", str(x or "")) == re.sub(r"\D", "", str(y or ""))


items = {i["id"]: i for i in json.load(open(os.path.join(HERE, "data", "correction.json"), encoding="utf-8"))["items"]}
rows = [json.loads(l) for l in open(os.path.join(HERE, "results", "correction%s.jsonl" % TAG), encoding="utf-8")]
n = len(rows)
per = {f: [0, 0] for f in FIELDS}
strata = {f: dict(n=0, proposed=0, right_work=0, repaired=0, announced=0, fully=0) for f in FIELDS}
diffs, wrong, tot = [], [], dict(proposed=0, right_work=0, fully=0, alternatives=0)
for r in rows:
    it = items[r["id"]]
    t, f, c = it["truth"], it["stratum"], r["corrected"]
    s = strata[f]
    s["n"] += 1
    if not c:
        diffs.append((r["id"], f, "no proposal", r["verdict"]))
        continue
    ok = {k: same(k, c, t) for k in FIELDS}
    s["proposed"] += 1
    tot["proposed"] += 1
    tot["alternatives"] += bool(r["alternative_records"])
    if ok["doi"]:
        s["right_work"] += 1
        tot["right_work"] += 1
    else:
        wrong.append((r["id"], f, t["doi"], c.get("doi"), c.get("title"), t["title"]))
    for k in FIELDS:
        per[k][0] += ok[k]
        per[k][1] += 1
        if not ok[k]:
            diffs.append((r["id"], k, str(t.get(k))[:90], str(c.get(k))[:90]))
    s["repaired"] += ok[f]
    s["fully"] += all(ok.values())
    tot["fully"] += all(ok.values())
    s["announced"] += any(any(w in i for w in NAMES[f]) for i in r["issues"] if not i.startswith("[INFO]"))
out = {"n": n, "proposed": prop(tot["proposed"], n), "right_work": prop(tot["right_work"], tot["proposed"]),
       "fully_correct": prop(tot["fully"], tot["proposed"]), "with_alternatives": tot["alternatives"],
       "per_field": {k: prop(*v) for k, v in per.items()}, "strata": strata, "differences": diffs, "other_doi": wrong}
json.dump(out, open(os.path.join(HERE, "results", "correction_scores%s.json" % TAG), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in out.items() if k not in ("differences", "other_doi")}, indent=1))
for d in diffs + wrong:
    print(d)
