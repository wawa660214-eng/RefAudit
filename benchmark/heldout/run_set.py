#!/usr/bin/env python3
"""run_set.py -- run the checker over one labeled set and store verdicts and HTTP fixtures.

    python run_set.py --set walters_wilder --live            # queries the services (hours)
    python run_set.py --set walters_wilder                   # replays the stored answers (seconds)

Results: results/<set>.jsonl.  With --live every index is also queried independently for
every item, so that ablate.py can recompute any consensus rule offline.
"""
import argparse
import json
import os
import platform
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# REFAUDIT_SRC points to the src/ folder of another release (used for the v3.0.3 comparison)
sys.path.insert(0, os.environ.get("REFAUDIT_SRC") or os.path.join(HERE, "..", "..", "src"))
sys.path.insert(0, HERE)
import refinput  # noqa: E402
import replay  # noqa: E402
import verify_references as vr  # noqa: E402

KEYS = ("authors", "year", "title", "journal", "volume", "issue", "pages", "doi", "url", "raw_text", "type")


def to_ref(it, k):
    if it.get("string"):                       # a printed entry: parsed by the release under test
        return vr._normalise_entry(dict(refinput.parse_text(it["string"].replace("\n", " "))[0], id=it["id"]), k)
    d = {x: it["ref"].get(x) for x in KEYS if it["ref"].get(x) not in (None, "")}
    d["id"] = it["id"]
    r = vr._normalise_entry(d, k)
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--out", default="")
    ap.add_argument("--tag", default="", help="suffix of the result and fixture files")
    ap.add_argument("--shard", default="", help="i/n: process every n-th item (live runs only)")
    a = ap.parse_args()
    items = json.load(open(os.path.join(HERE, "data", a.set + ".json"), encoding="utf-8"))["items"]
    tag = a.set + a.tag
    if a.shard:
        i, n = map(int, a.shard.split("/"))
        items, tag = items[i::n], "%s%s.shard%d" % (a.set, a.tag, i)
    fx = os.path.join(HERE, "fixtures", tag + ".jsonl.gz")
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    os.makedirs(os.path.join(HERE, "fixtures"), exist_ok=True)
    out = a.out or os.path.join(HERE, "results", tag + ".jsonl")
    vr.QUIET, vr.SLEEP_S, vr.CACHE, vr.MAILTO = True, 0.0, {}, ""
    main_fx = os.path.join(HERE, "fixtures", a.set + ".jsonl.gz")
    layers = [main_fx] * (bool(a.tag) and os.path.exists(main_fx)) + [fx]
    vr._session = replay.Recorder(fx) if a.live else replay.Replayer(*layers)
    if a.live and a.tag and os.path.exists(main_fx):     # same answers for the same questions
        vr._session.db = {**replay.Replayer(main_fx).db, **vr._session.db}
    done = set()
    if a.live and os.path.exists(out):
        done = {json.loads(l)["id"] for l in open(out, encoding="utf-8")}
    env = {"set": tag, "version": vr.__version__, "live": a.live, "python": sys.version.split()[0],
           "platform": platform.platform(), "machine": platform.machine(), "cpu_count": os.cpu_count(),
           "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if a.live:
        with open(out.replace(".jsonl", ".env.json"), "a") as f:
            f.write(json.dumps(env) + "\n")
    with open(out, "a" if a.live else "w", encoding="utf-8") as f:
        for k, it in enumerate(items, 1):
            if it["id"] in done:
                continue
            ref = to_ref(it, k)
            n0, t0 = vr.STATS["http_calls"], time.perf_counter()
            res = vr.check_reference(ref)
            first = ""
            if a.live and res["verdict"] in ("NETWORK_ERROR", "LOOKUP_INCOMPLETE") and not a.tag:
                first = res["verdict"]
                time.sleep(20)
                res = vr.check_reference(ref)
            wall = time.perf_counter() - t0
            row = {"id": it["id"], "label": it["label"], "stratum": it.get("stratum", ""),
                   "verdict": res["verdict"], "severity": res["severity"], "first_pass_verdict": first}
            for x in ("lookup", "sources_answered", "sources_failed", "found_in", "suggested_doi", "found_title",
                      "found_journal", "title_sim", "journal_sim", "corrected", "alternative_records", "issues"):
                row[x] = res.get(x)
            if a.live:
                row["wall_s"], row["http_calls"] = round(wall, 3), vr.STATS["http_calls"] - n0
            # independent look-up in every index (no early stop), for the ablation
            per = {}
            # (not for the correction set, which is scored on its proposals, nor for repeated runs)
            for src in () if a.tag or a.set in ("correction", "reallife3") else ("crossref", "openalex", "pubmed"):
                r = vr.search_source(ref, src)
                b = r["best"]
                per[src] = {"status": r["status"], "found": bool(b), "chimera": bool(r["chimera"]),
                            "doi": b[1].get("doi", "") if b else "", "title_sim": b[0]["title"] if b else None,
                            "journal_sim": b[0]["journal"] if b else None}
            row["per_source"] = per
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            if a.live and k % 20 == 0:
                print(time.strftime("%H:%M:%S"), a.set, k, "/", len(items), flush=True)
    if a.live:
        print("failures:", len(vr._session.failures))


if __name__ == "__main__":
    main()
