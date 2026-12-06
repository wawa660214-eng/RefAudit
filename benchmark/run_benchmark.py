#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_benchmark.py -- run the checker over data/benchmark.json and record everything
needed for the paper's accuracy, reliability and cost analysis.

Runs (each with an EMPTY response cache, so every run queries the live services):

  --run v3_run1        v3.x, default sources (crossref, openalex, pubmed)
  --run v3_run2        identical second pass, for test-retest agreement
  --run v3_crossref    v3.0 restricted to Crossref (ablation: value of extra indexes)
  --run v2_baseline    the original v2.0 checker (Crossref only), unchanged
  --run sources        inter-source agreement: every index queried independently
                       for every item (no early stopping)

Results are appended item by item to results/<run>.jsonl, so an interrupted run
resumes where it stopped.  Timing: wall clock (perf_counter) and process CPU
time (process_time) per item; HTTP request counts per item (v3 only).

    python run_benchmark.py --run v3_run1 --mailto you@univ.edu
"""
import argparse
import importlib.util
import json
import os
import platform
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import verify_references as vr  # noqa: E402

RES = os.path.join(HERE, "results")


def load_items():
    d = json.load(open(os.path.join(HERE, "data", "benchmark.json"), encoding="utf-8"))
    return d["items"]


def load_v2():
    path = os.path.join(HERE, "baseline", "verify_references_v2.py")
    spec = importlib.util.spec_from_file_location("verify_references_v2", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def to_vr_ref(item, mod):
    keep = {k: item.get(k) for k in ("id", "authors", "year", "title", "journal",
                                     "volume", "issue", "pages", "doi")}
    return mod._normalise_entry({k: v for k, v in keep.items() if v not in (None, "")}, 0)


def done_ids(path):
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8") as f:
        return {json.loads(l)["id"] for l in f if l.strip()}


def env_info():
    return {"python": sys.version.split()[0], "platform": platform.platform(),
            "machine": platform.machine(), "processor": platform.processor(),
            "cpu_count": os.cpu_count(), "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


def run_checker(run, items, mailto, sleep):
    mod = load_v2() if run == "v2_baseline" else vr
    mod.MAILTO = mailto
    mod.SLEEP_S = sleep
    mod.QUIET = True
    mod.CACHE = {}            # in-memory only: empty at start, never persisted
    mod.CACHE_PATH = None
    if run == "v3_crossref":
        vr.SOURCES = ["crossref"]
    elif run.startswith("v3"):
        vr.SOURCES = ["crossref", "openalex", "pubmed"]
    out = os.path.join(RES, run + ".jsonl")
    skip = done_ids(out)
    with open(os.path.join(RES, run + ".env.json"), "a", encoding="utf-8") as f:
        f.write(json.dumps(env_info()) + "\n")
    n = 0
    with open(out, "a", encoding="utf-8") as f:
        for it in items:
            if it["id"] in skip:
                continue
            ref = to_vr_ref(it, mod)
            calls0 = vr.STATS["http_calls"] if mod is vr else 0
            t0, c0 = time.perf_counter(), time.process_time()
            try:
                res = mod.check_reference(ref, online=True)
                err = ""
            except Exception as e:  # recorded, never hidden
                res, err = {"verdict": "EXCEPTION", "severity": "ERROR", "issues": []}, repr(e)
            wall, cpu = time.perf_counter() - t0, time.process_time() - c0
            row = {"id": it["id"], "condition": it["condition"], "label": it["label"],
                   "verdict": res.get("verdict"), "severity": res.get("severity"),
                   "suggested_doi": res.get("suggested_doi", ""),
                   "found_title": res.get("found_title", ""),
                   "found_journal": res.get("found_journal", ""),
                   "sources_answered": res.get("sources_answered", ""),
                   "found_in": res.get("found_in", ""),
                   "corrected": res.get("corrected"),
                   "issues": res.get("issues", []),
                   "wall_s": round(wall, 4), "cpu_s": round(cpu, 4),
                   "http_calls": (vr.STATS["http_calls"] - calls0) if mod is vr else None,
                   "exception": err, "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            n += 1
            print("[%s] %-18s %-12s -> %-20s %5.1fs" % (run, it["id"], it["label"], row["verdict"], wall))
    print("%s: %d new items written to %s" % (run, n, out))


def run_sources(items, mailto, sleep):
    """Each index searched independently for each item's title (no early stop)."""
    vr.MAILTO, vr.SLEEP_S, vr.QUIET = mailto, sleep, True
    vr.CACHE, vr.CACHE_PATH = {}, None
    out = os.path.join(RES, "sources.jsonl")
    skip = done_ids(out)
    with open(out, "a", encoding="utf-8") as f:
        for it in items:
            if it["id"] in skip or it["condition"] not in ("REAL_DOI", "REAL_NODOI", "REAL_NOISY", "FAB_NODOI", "FAB_FAKEDOI"):
                continue
            ref = to_vr_ref(it, vr)
            row = {"id": it["id"], "condition": it["condition"], "label": it["label"]}
            for src in ("crossref", "openalex", "pubmed"):
                t0 = time.perf_counter()
                r = vr.search_source(ref, src)
                best = r["best"][1] if r["best"] else None
                row[src] = {"status": r["status"], "found": bool(best),
                            "doi": (best or {}).get("doi", ""),
                            "title_sim": r["best"][0]["title"] if r["best"] else None,
                            "wall_s": round(time.perf_counter() - t0, 3)}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            print("[sources] %-18s cr=%s oa=%s pm=%s" % (
                it["id"], row["crossref"]["found"], row["openalex"]["found"], row["pubmed"]["found"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True,
                    choices=["v3_run1", "v3_run2", "v3_crossref", "v2_baseline", "sources"])
    ap.add_argument("--mailto", default="")
    ap.add_argument("--sleep", type=float, default=1.0, help="pause after each API call (default 1.0 s)")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    os.makedirs(RES, exist_ok=True)
    items = load_items()
    if a.limit:
        items = items[:a.limit]
    if a.run == "sources":
        run_sources(items, a.mailto, a.sleep)
    else:
        run_checker(a.run, items, a.mailto, a.sleep)


if __name__ == "__main__":
    main()
