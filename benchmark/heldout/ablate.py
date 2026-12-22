#!/usr/bin/env python3
"""ablate.py -- which consensus rule?  Offline: uses the independent look-ups stored in results/.

The verdict policy is held constant.  Only two things vary: which indexes are consulted, and how
many silent answers turn "not found" into an accusation (ERROR).
  * a work found in any consulted index is never accused of being invented;
  * a title match with entirely different authors is an accusation under every rule;
  * otherwise the item is accused if the rule is met, and gets a warning if it is not.
Only references that reach the search path (no DOI, or a DOI that does not exist) are used.
Outages are not simulated by sampling: every combination of answering and silent-by-failure
indexes is enumerated and weighted by its probability, so the outage figures are exact.
    python ablate.py SET [SET ...]
"""
import itertools
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from stats import prop  # noqa: E402

C, O, P = "crossref", "openalex", "pubmed"
ALL = (C, O, P)


def weights(rows):
    """Weight of one silent index = -log(1 - coverage), coverage measured on real development items."""
    real = [r for r in rows if r["label"] == "real"]
    return {s: -math.log(max(0.01, 1 - sum(r["per_source"][s]["found"] for r in real) / len(real))) for s in ALL}


def rules(w):
    need = 0.9 * (w[C] + w[O])
    return [
        ("Crossref alone", (C,), lambda up: C in up),
        ("OpenAlex alone", (O,), lambda up: O in up),
        ("PubMed alone", (P,), lambda up: P in up),
        ("any one silent index", ALL, lambda up: len(up) >= 1),
        ("any two (v3.0.3)", ALL, lambda up: len(up) >= 2),
        ("Crossref and OpenAlex (adopted)", ALL, lambda up: C in up and O in up),
        ("all three", ALL, lambda up: len(up) == 3),
        ("coverage-weighted", ALL, lambda up: sum(w[s] for s in up) >= need),
    ]


def accused(r, used, ok, up):
    ps = r["per_source"]
    up = [s for s in used if s in up]
    if any(ps[s]["found"] for s in up):
        return False
    if any(ps[s]["chimera"] for s in up):
        return True
    return ok(up)


def outage(rows, used, ok, p):
    """Expected share of `rows` accused when each index fails independently with probability p."""
    tot = 0.0
    for k in range(4):
        for up in itertools.combinations(ALL, k):
            tot += (1 - p) ** k * p ** (3 - k) * sum(accused(r, used, ok, up) for r in rows)
    return tot / len(rows) if rows else None


def eligible(r):
    ps = r["per_source"]
    return all(ps[s]["status"] == "ok" for s in ALL) and r["on_search_path"]


def load(name):
    items = json.load(open(os.path.join(HERE, "data", name + ".json"), encoding="utf-8"))["items"]
    doi = {i["id"]: i["ref"].get("doi") or "" for i in items}
    rows = [json.loads(l) for l in open(os.path.join(HERE, "results", name + ".jsonl"), encoding="utf-8")]
    for r in rows:
        r["on_search_path"] = not doi[r["id"]] or r["verdict"] in ("DOI_NOT_FOUND", "BAD_DOI_SYNTAX")
    return rows


def analyse(rows, w, absent):
    """absent(row): the ground truth is that no such work exists (or the authors are wrong)."""
    real = [r for r in rows if r["label"] == "real"]
    fab = [r for r in rows if absent(r)]
    out = []
    for name, used, ok in rules(w):
        o = {"rule": name,
             "false_accusations": prop(sum(accused(r, used, ok, ALL) for r in real), len(real)),
             "invented_flagged": prop(sum(accused(r, used, ok, ALL) for r in fab), len(fab))}
        for p in (0.1, 0.3):
            o["false_accusations_p%.1f" % p] = round(outage(real, used, ok, p), 4)
            o["invented_flagged_p%.1f" % p] = round(outage(fab, used, ok, p), 4)
        out.append(o)
    return out


FABRICATED = {"plausible_fabrication", "hybrid_fabrication", "chimeric_title", "INVENTED_NODOI", "FAB_NODOI",
              "FAB_FAKEDOI", "FAB_REALDOI", "CHIMERA_NODOI", "swapped_authors", "placeholder_authors"}

if __name__ == "__main__":
    w = weights([r for r in load("devbench") if eligible(r)])
    print("weights from the development benchmark:", {k: round(v, 2) for k, v in w.items()})
    res = {}
    for name in sys.argv[1:]:
        rows = [r for r in load(name) if eligible(r)]
        res[name] = analyse(rows, w, lambda r: r["label"] != "real" and r["stratum"] in FABRICATED
                            and not (name == "walters_wilder" and r["stratum"] == "swapped_authors"))
        # (in walters_wilder "swapped_authors" are real works with a slip in the author list)
        print("\n==", name, len(rows), "items on the search path")
        for o in res[name]:
            a, b = o["false_accusations"], o["invented_flagged"]
            print("%-32s false %3d/%-3d  invented %3d/%-3d | outage 10%%: %.3f %.3f | 30%%: %.3f %.3f" % (
                o["rule"], a["k"], a["n"], b["k"], b["n"], o["false_accusations_p0.1"], o["invented_flagged_p0.1"],
                o["false_accusations_p0.3"], o["invented_flagged_p0.3"]))
    json.dump({"weights": w, "sets": res}, open(os.path.join(HERE, "results", "ablation.json"), "w"), indent=1)
