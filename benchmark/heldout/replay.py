#!/usr/bin/env python3
"""replay.py -- record, replay and fault-inject the HTTP layer of verify_references.py.

    Recorder(path)   queries the live services and stores every answer (status, body, time)
    Replayer(path)   answers only from the stored file; an unknown URL raises MissingFixture
    Faulty(inner, …) wraps either of them and makes chosen hosts fail

The object replaces verify_references._session; nothing else in the checker is changed.
Fixtures are gzip-compressed JSON lines.  Bibliographies inside Crossref records (the
"reference" field) are dropped on recording: the checker never reads them.
"""
import fcntl
import gzip
import json
import os
import random
import re
import time

import requests

# published limits without a key: Crossref 1 list query or 5 single records a second, one at a time
MIN_INTERVAL = {"api.crossref.org": 0.25, "eutils.ncbi.nlm.nih.gov": 0.40}
CROSSREF_LIST_INTERVAL = 1.05


class MissingFixture(Exception):
    pass


class Response:
    def __init__(self, status, body, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}

    def json(self):
        if self._body is None:
            raise ValueError("no JSON body")
        return self._body


def host_of(url):
    return re.match(r"https?://([^/]+)", url).group(1)


def strip(body):
    if isinstance(body, dict) and isinstance(body.get("notes"), list):        # OpenReview: keep what the checker reads
        return {"notes": [dict({k: n.get(k) for k in ("id", "forum", "pdate", "cdate", "tcdate") if n.get(k)},
                               content={k: v for k, v in (n.get("content") or {}).items() if k in ("title", "authors", "venue")})
                          for n in body["notes"]]}
    if isinstance(body, dict) and isinstance(body.get("message"), dict):
        m = body["message"]
        m.pop("reference", None)
        for it in m.get("items", []) or []:
            if isinstance(it, dict):
                it.pop("reference", None)
    return body


class Replayer:
    def __init__(self, *paths):
        self.db = {}
        for p in paths:
            with gzip.open(p, "rt", encoding="utf-8") as f:
                for line in f:
                    r = json.loads(line)
                    self.db[r["url"]] = r          # the last recorded answer wins

    def get(self, url, headers=None, timeout=None):
        r = self.db.get(url)
        if r is None:
            raise MissingFixture(url)
        return Response(r["status"], r["body"])


class Recorder:
    """One request at a time per host across processes (file lock), at the published rate."""

    def __init__(self, path, lockdir="/tmp/refaudit_locks"):
        self.path, self.lockdir = path, lockdir
        os.makedirs(lockdir, exist_ok=True)
        self.db = {}
        if os.path.exists(path):
            self.db = Replayer(path).db
        self.s = requests.Session()
        self.failures = []

    def get(self, url, headers=None, timeout=None):
        if url in self.db:
            return Response(self.db[url]["status"], self.db[url]["body"])
        host = host_of(url)
        with open(os.path.join(self.lockdir, host), "a+") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            lk.seek(0)
            last = float(lk.read() or 0)
            gap = CROSSREF_LIST_INTERVAL if "crossref.org/works?" in url else MIN_INTERVAL.get(host, 0.12)
            time.sleep(max(0.0, last + gap - time.time()))
            start = time.time()
            try:
                r = self.s.get(url, headers=headers, timeout=timeout)
            finally:
                lk.seek(0); lk.truncate(); lk.write(repr(start)); lk.flush()
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        try:
            body = strip(r.json()) if r.status_code in (200, 400) else None
        except ValueError:
            body = None
        if r.status_code == 404 or (r.status_code in (200, 400) and body is not None):
            rec = {"url": url, "status": r.status_code, "utc": now, "body": body}
            self.db[url] = rec
            with gzip.open(self.path, "at", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        else:
            self.failures.append({"url": url, "status": r.status_code, "utc": now})
        return Response(r.status_code, body, r.headers)


class Faulty:
    """Fault injection.  down: hosts that always fail; rate: probability that any single
    request is answered with `status`; recover_after: outage ends after that many requests."""

    def __init__(self, inner, down=(), rate=0.0, status=429, seed=1, mode="status", recover_after=None):
        self.inner, self.down, self.rate, self.status = inner, tuple(down), rate, status
        self.rng, self.mode, self.recover_after, self.n = random.Random(seed), mode, recover_after, 0

    def get(self, url, headers=None, timeout=None):
        self.n += 1
        active = self.recover_after is None or self.n <= self.recover_after
        if active and (any(d in host_of(url) for d in self.down) or (self.rate and self.rng.random() < self.rate)):
            if self.mode == "timeout":
                raise requests.Timeout("injected")
            if self.mode == "malformed":
                return Response(200, None)
            return Response(self.status, None)
        return self.inner.get(url, headers=headers, timeout=timeout)
