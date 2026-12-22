#!/usr/bin/env python3
"""comparators.py -- write a labeled set as BibTeX for three published checkers and read their verdicts.
    comparators.py bib SET OUT.bib [N SEED]        comparators.py hallucinator SET OUT.jsonl
"""
import json, os, random, re, sys
H = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "heldout")
def items(name):
    return json.load(open(f"{H}/data/{name}.json"))["items"]
def esc(s): return re.sub(r"([&%#_])", r"\\\1", re.sub(r"[{}\\]", "", str(s)))
def bib(its, out):
    with open(out, "w") as f:
        for i in its:
            r = i["ref"]; t = r.get("type") or "article"
            t = t if t in ("article", "inproceedings", "book", "misc", "incollection") else "article"
            f.write("@%s{%s,\n" % (t, i["id"].replace("_", "-")))
            f.write("  title = {%s},\n  author = {%s},\n" % (esc(r.get("title", "")), esc(re.sub(r"\s*;\s*", " and ", str(r.get("authors", ""))))))
            if r.get("journal"): f.write("  %s = {%s},\n" % ("journal" if t in ("article", "misc") else "booktitle", esc(r["journal"])))
            for k, b in (("year", "year"), ("volume", "volume"), ("issue", "number"), ("pages", "pages"), ("doi", "doi")):
                if r.get(k): f.write("  %s = {%s},\n" % (b, r[k]))
            f.write("}\n\n")
if sys.argv[1] == "bib":
    its = items(sys.argv[2])
    bib(its, sys.argv[3])
elif sys.argv[1] == "hallucinator":
    from hallucinator import Reference, Validator, ValidatorConfig
    its = items(sys.argv[2]); done = set()
    if os.path.exists(sys.argv[3]): done = {json.loads(l)["id"] for l in open(sys.argv[3])}
    c = ValidatorConfig()                        # default settings: 4 workers, 3 retries on HTTP 429
    v = Validator(c); its = [i for i in its if i["id"] not in done]
    with open(sys.argv[3], "a") as f:
        for k in range(0, len(its), 8):
            part = its[k:k + 8]
            R = [Reference(i["ref"].get("title", ""), authors=[a.strip() for a in str(i["ref"].get("authors", "")).split(";") if a.strip()],
                           doi=i["ref"].get("doi") or None) for i in part]
            for i, x in zip(part, v.check(R)):
                assert x.title == i["ref"].get("title", "")
                f.write(json.dumps({"id": i["id"], "label": i["label"], "stratum": i["stratum"], "status": x.status, "source": x.source,
                                    "found_authors": x.found_authors, "failed_dbs": x.failed_dbs, "mismatch_kind": str(x.mismatch_kind),
                                    "doi_info": str(x.doi_info)[:300], "retraction_info": str(x.retraction_info)[:200]}) + "\n")
            f.flush()
