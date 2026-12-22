#!/usr/bin/env python3
"""analyze_heldout.py -- the held-out figures of the paper, from results/*.jsonl (offline).

Outcome of one reference
  flagged       ERROR, whatever the reason
  accepted      a registry record was attached and nothing contradicts the citation seriously
  wrong work    as accepted, but the attached record is not the cited work (adjudicated)
  unconfirmed   WARN: searched, nothing (or only a partial match) found; a person must look
  undecided     a service was unavailable
Whether an attached record is the *right* work comes from data/adjudication.json, which lists every
proposal that was judged to be a different work; it was filled in after the run by reading all
proposals whose title, first author, year or journal is not identical to the citation.
Clusters for the bootstrap are underlying works (same normalised title) or, for printed
strings, the citing article.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "src")]
from stats import cluster_boot, prop  # noqa: E402
import verify_references as vr  # noqa: E402

UNAVAILABLE = {"NETWORK_ERROR", "LOOKUP_INCOMPLETE"}
UNCONFIRMED = {"UNVERIFIABLE_TYPE", "UNPARSED", "INCOMPLETE", "NOT_FOUND_IN_CROSSREF", "PARTIAL_MATCH", "DOI_NOT_IN_CROSSREF"}
INVENTED = {"plausible_fabrication", "hybrid_fabrication", "chimeric_title"}
adj_path = os.path.join(HERE, "data", "adjudication.json")
ADJ = json.load(open(adj_path, encoding="utf-8")) if os.path.exists(adj_path) else {}


def load(name, tag=""):
    items = {i["id"]: i for i in json.load(open(os.path.join(HERE, "data", name + ".json"), encoding="utf-8"))["items"]}
    rows = []
    for line in open(os.path.join(HERE, "results", name + tag + ".jsonl"), encoding="utf-8"):
        r = json.loads(line)
        it = items[r["id"]]
        r["item"] = it
        r["work"] = vr._norm(it["ref"].get("title") or it.get("string") or r["id"]) if hasattr(vr, "_norm") else \
            "".join(c for c in (it["ref"].get("title") or it.get("string") or r["id"]).lower() if c.isalnum())
        if it.get("citing_doi"):
            r["work"] = it["citing_doi"]        # strings of one article share style and field
        r["flag"] = r["severity"] == "ERROR"
        r["outcome"] = outcome(r, first_contact=not tag)
        rows.append(r)
    return rows


def outcome(r, first_contact=True):
    v = r["verdict"]
    if v in UNAVAILABLE:
        return "undecided"
    if r["severity"] == "ERROR":
        return "flagged"
    if v in UNCONFIRMED:
        return "unconfirmed"
    return "wrong work" if first_contact and r["id"] in ADJ.get("wrong_work", {}) else "accepted"


def rate(rows):
    k, n = sum(r["flag"] for r in rows), len(rows)
    p = prop(k, n)
    if n:
        p["boot"] = [round(x, 4) for x in cluster_boot(rows, lambda r: r["work"], lambda s: sum(x["flag"] for x in s) / len(s))]
        p["works"] = len({r["work"] for r in rows})
    return p


def count(rows, key):
    d = {}
    for r in rows:
        d[key(r)] = d.get(key(r), 0) + 1
    return dict(sorted(d.items(), key=lambda x: -x[1]))


def show(name, p):
    print("  %-46s %3d/%-3d = %.3f (%.3f-%.3f)  works %s boot %s" % (name, p["k"], p["n"], p["p"], p["lo"], p["hi"], p["works"], p["boot"]))


def main():
    out = {}
    tag = sys.argv[1] if len(sys.argv) > 1 else ""
    for name in ("walters_wilder", "gptzero_neurips", "crossdomain", "reallife", "confirm", "reallife2", "reallife3", "confirm2", "reallife4", "confirm3", "reallife5"):
        if not os.path.exists(os.path.join(HERE, "results", name + tag + ".jsonl")):
            continue
        rows = load(name, tag)
        o = out[name] = {"n": len(rows)}
        print("\n==", name, len(rows))
        if name.startswith("confirm"):
            for part in sorted({r["item"]["part"] for r in rows}):
                for lab in ("real", "problem"):
                    v = [r for r in rows if r["item"]["part"] == part and r["label"] == lab]
                    if not v:
                        continue
                    o[part + " " + lab] = dict(rate(v), outcomes=count(v, lambda r: r["outcome"]))
                    show(part + " " + lab, o[part + " " + lab])
        g = {"real": [r for r in rows if r["label"] == "real"],
             "invented": [r for r in rows if r["label"] != "real" and r["stratum"] in INVENTED],
             "real work, altered citation": [r for r in rows if r["label"] != "real" and r["stratum"] not in INVENTED]}
        for k, v in g.items():
            if v:
                o[k] = rate(v)
                o[k]["outcomes"], o[k]["verdicts"] = count(v, lambda r: r["outcome"]), count(v, lambda r: r["verdict"])
                show(k + ": flagged ERROR", o[k])
                print("     ", o[k]["outcomes"])
        o["strata"] = {s: rate([r for r in rows if r["stratum"] == s]) for s in sorted({r["stratum"] for r in rows})}
        for s, p in o["strata"].items():
            show(s, p)
        if name.startswith("reallife"):
            for dim in ("source_type", "language", "condition", "stratum"):
                o[dim] = {}
                for x in sorted({r["item"][dim] for r in rows}):
                    s = [r for r in rows if r["item"][dim] == x]
                    o[dim][x] = {"flag": rate(s), "outcomes": count(s, lambda r: r["outcome"])}
                    print("  %-11s %-34s n=%-4d flagged %-3d %s" % (dim, x, len(s), o[dim][x]["flag"]["k"], o[dim][x]["outcomes"]))
        first = [r for r in rows if r.get("first_pass_verdict")]
        o["first_pass_undecided"] = len(first)
        w = sorted(r["wall_s"] for r in rows if r.get("wall_s") is not None and not r.get("first_pass_verdict"))
        if w:
            o["wall_median_s"], o["wall_p95_s"] = w[len(w) // 2], w[int(.95 * len(w))]
            o["http_mean"] = round(sum(r["http_calls"] for r in rows) / len(rows), 2)
        print("  first pass undecided:", len(first), " time", o.get("wall_median_s"), o.get("wall_p95_s"), o.get("http_mean"))
    json.dump(out, open(os.path.join(HERE, "results", "heldout_summary%s.json" % tag), "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main()
