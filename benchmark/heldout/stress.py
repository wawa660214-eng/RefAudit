#!/usr/bin/env python3
"""stress.py -- behaviour under service failure, replayed offline from the stored answers.

    python stress.py SET [--src ../../src] [--tag .v330]

Every scenario runs the unmodified checker, including its retry, cache and recheck logic, over
recorded answers with faults injected into the HTTP layer.  Waiting is simulated, not slept:
"virtual minutes" is what a user would have waited (pauses, back-off and timeouts; answer
times of the live run are not included).  Reported per scenario:
  false alarms     real references that end as ERROR although they do not without faults
  still flagged    problem references flagged without faults that are flagged under them
  undecided        verdict NETWORK_ERROR or LOOKUP_INCOMPLETE: unavailable, not "not found"
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("set")
ap.add_argument("--src", default=os.path.join(HERE, "..", "..", "src"))
ap.add_argument("--tag", default="", help="suffix of a second fixture file, laid over the first")
ap.add_argument("--seeds", type=int, default=3)
a = ap.parse_args()
sys.path[:0] = [a.src, HERE]
import replay  # noqa: E402
import run_set  # noqa: E402
import verify_references as vr  # noqa: E402

CR, OA, PM, DOI = "api.crossref.org", "api.openalex.org", "eutils.ncbi.nlm.nih.gov", "//doi.org"
OR = "openreview.net"
UND = ("NETWORK_ERROR", "LOOKUP_INCOMPLETE")
items = json.load(open(os.path.join(HERE, "data", a.set + ".json"), encoding="utf-8"))["items"]
FX = os.path.join(HERE, "fixtures", a.set)
base_net = replay.Replayer(*[p for p in (FX + ".jsonl.gz", FX + a.tag + ".jsonl.gz") if os.path.exists(p)])
label = {i["id"]: i["label"] for i in items}
clock = [0.0]
real_time, real_sleep = vr.time.time, vr.time.sleep


class Clock:
    """Stands in for the time module inside the checker."""
    def __getattr__(self, k):
        return getattr(sys.modules["time"], k)

    def sleep(self, s):
        clock[0] += s

    def time(self):
        return real_time() + clock[0]


vr.time = Clock()
vr.QUIET, vr.SLEEP_S, vr.MAILTO = True, 1.0, ""


class Timed:
    """Adds the time a timeout costs and counts requests and unknown URLs."""
    def __init__(self, inner):
        self.inner, self.n, self.missing = inner, 0, 0

    def get(self, url, headers=None, timeout=None):
        self.n += 1
        try:
            return self.inner.get(url, headers=headers, timeout=timeout)
        except replay.MissingFixture:
            self.missing += 1
            raise
        except Exception:
            clock[0] += timeout or 30
            raise


def run(net, rounds=1, cache=None):
    clock[0] = 0.0
    t = Timed(net)
    vr._session, vr.CACHE = t, {} if cache is None else cache
    refs = [run_set.to_ref(i, k) for k, i in enumerate(items, 1)]
    res = [vr.check_reference(r) for r in refs]
    if rounds and hasattr(vr, "recheck_undecided"):
        vr.recheck_undecided(refs, res, {}, rounds, 20.0)
    return res, t, clock[0] / 60


def summary(name, res, t, mins, ref):
    real = [r for r in res if label[r["id"]] == "real"]
    prob = [r for r in res if label[r["id"]] != "real" and ref[r["id"]][1] == "ERROR"]
    o = {"scenario": name, "n_real": len(real), "n_problem_flagged_without_faults": len(prob),
         "false_alarms_added": sum(r["severity"] == "ERROR" and ref[r["id"]][1] != "ERROR" for r in real),
         "still_flagged": sum(r["severity"] == "ERROR" for r in prob),
         "undecided": sum(r["verdict"] in UND for r in res),
         "same_verdict": sum(r["verdict"] == ref[r["id"]][0] for r in res), "n": len(res),
         "wrong_silence": sum(r["severity"] != "ERROR" and r["verdict"] not in UND for r in prob),
         "settled_by_recheck": sum(bool(r.get("first_pass_verdict")) and r["verdict"] not in UND for r in res),
         "requests": t.n, "unknown_urls": t.missing, "virtual_min": round(mins, 1)}
    return o


out = []
res0, t0, m0 = run(base_net)
ref = {r["id"]: (r["verdict"], r["severity"]) for r in res0}
out.append(summary("no fault", res0, t0, m0, ref))
F = replay.Faulty
S = [("HTTP 429 on %d%% of requests" % (100 * p), lambda s, p=p: F(base_net, rate=p, status=429, seed=s))
     for p in (0.05, 0.2, 0.5)]
S += [("HTTP 503 on 20% of requests", lambda s: F(base_net, rate=0.2, status=503, seed=s)),
      ("time-outs on 10% of requests", lambda s: F(base_net, rate=0.1, mode="timeout", seed=s)),
      ("malformed bodies on 10% of answers", lambda s: F(base_net, rate=0.1, mode="malformed", seed=s))]
for name, down in (("Crossref down", (CR,)), ("OpenAlex down", (OA,)), ("PubMed down", (PM,)), ("OpenReview down", (OR,)),
                   ("OpenAlex and PubMed down", (OA, PM)), ("Crossref and OpenAlex down", (CR, OA)),
                   ("all indexes down", (CR, OA, PM, OR))):
    S.append((name, lambda s, d=down: F(base_net, down=d, status=503)))
S.append(("OpenAlex down, back before the recheck", None))
for name, mk in S:
    seeds = range(1, a.seeds + 1) if mk and "%" in name else [1]
    runs = []
    for s in seeds:
        if mk:
            r = run(mk(s))
        else:
            clock[0] = 0.0
            f = F(base_net, down=(OA,), status=503)
            t = Timed(f)
            vr._session, vr.CACHE = t, {}
            refs = [run_set.to_ref(i, k) for k, i in enumerate(items, 1)]
            res = [vr.check_reference(x) for x in refs]
            f.down = ()
            if hasattr(vr, "recheck_undecided"):
                vr.recheck_undecided(refs, res, {}, 1, 20.0)
            r = (res, t, clock[0] / 60)
        runs.append(summary(name, *r, ref))
    o = runs[0] if len(runs) == 1 else {k: (v if isinstance(v, str) else round(sum(x[k] for x in runs) / len(runs), 1))
                                        for k, v in runs[0].items()}
    o["runs"] = len(runs)
    o["max_false_alarms_added"] = max(x["false_alarms_added"] for x in runs)
    out.append(o)

# cache: a repeat run costs nothing; after an outage only the failed queries are repeated;
# expired entries are fetched again, so a record that changed is seen
cache = {}
_, t1, _ = run(base_net, cache=cache)
_, t2, _ = run(base_net, cache=cache)
c = {"requests_first_run": t1.n, "requests_repeat_run": t2.n}
cache = {}
_, t1, _ = run(F(base_net, down=(OA,), status=503), rounds=0, cache=cache)
r, t2, _ = run(base_net, rounds=0, cache=cache)
c.update(requests_during_outage=t1.n, requests_after_outage=t2.n,
         verdicts_equal_to_clean_run=sum(x["verdict"] == ref[x["id"]][0] for x in r))
if hasattr(vr, "CACHE_MAX_AGE_S"):
    cache = {}
    run(base_net, cache=cache)
    old = {u: v[:2] + [v[2] - 8 * 86400] for u, v in cache.items()}
    _, t3, _ = run(base_net, cache=old)
    c["requests_with_8_day_old_cache"] = t3.n
json.dump({"set": a.set, "version": vr.__version__, "scenarios": out, "cache": c},
          open(os.path.join(HERE, "results", "stress_%s_v%s.json" % (a.set, vr.__version__)), "w"), indent=1)
print(vr.__version__, a.set)
for o in out:
    print("%-42s FA+ %-5s flagged %5s/%-4s undec %-6s same %6s/%d silent %-4s settled %-5s req %-6s miss %-4s min %s" % (
        o["scenario"], o["false_alarms_added"], o["still_flagged"], o["n_problem_flagged_without_faults"], o["undecided"],
        o["same_verdict"], o["n"], o["wrong_silence"], o["settled_by_recheck"], o["requests"], o["unknown_urls"],
        o["virtual_min"]))
print(c)
