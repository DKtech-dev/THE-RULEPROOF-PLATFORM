"""Stream one day of the corrected DARPA OpTC dataset (eCAR) and keep its process creations.

Benign telemetry for E6 false positives (L27). Source: "Corrected version of the DARPA OpTC
dataset", doi:10.57745/UXCWOC (CC-BY 4.0; DARPA released the original under Distribution
Statement A). The days 2019-09-16 .. 2019-09-22 are the benign collection period; the red team
operated on 2019-09-23 .. 2019-09-25 and those days are refused here.

Reads the day's tar from stdin, or with --url fetches it itself with HTTP range requests and
reconnects from the last byte received when a connection drops (a 13 GB stream was cut once at
4.5 GB). The archive (13-125 GB) is never stored. Checks its MD5 against the published one and
writes:
- <out>/events.jsonl: one line per distinct (Image, ParentImage, CommandLine, User), mapped
  to the Sigma process_creation field names, with "count" (occurrences) and "hosts" (distinct
  clients);
- <out>/meta.json: day, MD5 (expected and computed), members read, events read, PROCESS
  CREATE events, and how many lacked a command line.

The output is third-party data (CC-BY 4.0): keep it out of the public repository; publish
only aggregate counts, with attribution.

    python -I optc_benign_extract.py --day 2019-09-16 --md5 <md5> --out <dir> \
      --url https://entrepot.recherche.data.gouv.fr/api/access/datafile/<id>
"""
import argparse
import collections
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import time

BENIGN_DAYS = {f"2019-09-{d}" for d in range(16, 23)}


class HashingReader(io.RawIOBase):
    def __init__(self, f):
        self.f, self.h, self.n = f, hashlib.md5(), 0

    def readable(self):
        return True

    def readinto(self, b):
        data = self.f.read(len(b))
        if not data:
            return 0
        self.h.update(data)
        self.n += len(data)
        b[:len(data)] = data
        return len(data)


class RangeReader(io.RawIOBase):
    """Reads a URL from byte 0 to its end through curl range requests, reconnecting at the
    current offset after a dropped connection (up to `retries` times in a row without
    progress)."""

    def __init__(self, url, retries=30):
        self.url, self.retries, self.pos, self.p = url, retries, 0, None
        out = subprocess.run(["curl", "-sSL", "-r", "0-0", "-D", "-", "-o", "/dev/null", url],
                             capture_output=True, text=True, check=True).stdout
        m = re.search(r"content-range: bytes 0-0/(\d+)", out, re.I)
        if not m:
            raise RuntimeError("no Content-Range: the server does not serve byte ranges")
        self.total = int(m.group(1))
        self.reconnects = 0

    def readable(self):
        return True

    def _open(self):
        if self.p is not None:
            self.p.kill()
            self.p.wait()
        self.p = subprocess.Popen(["curl", "-sSL", "--max-time", "21600", "-r", f"{self.pos}-",
                                   self.url], stdout=subprocess.PIPE)

    def readinto(self, b):
        if self.pos >= self.total:
            return 0
        fails = 0
        while True:
            if self.p is None:
                self._open()
            data = self.p.stdout.read1(len(b)) if hasattr(self.p.stdout, "read1") else \
                self.p.stdout.read(len(b))
            if data:
                b[:len(data)] = data
                self.pos += len(data)
                return len(data)
            # EOF before the end: reconnect where we stopped
            fails += 1
            if fails > self.retries:
                raise IOError(f"stream ended at byte {self.pos} of {self.total}")
            self.reconnects += 1
            print(f"reconnect {self.reconnects} at byte {self.pos}", flush=True)
            time.sleep(min(60, 5 * fails))
            self._open()


def win_path(p):
    """\\Device\\HarddiskVolume1\\Windows\\x.exe -> C:\\Windows\\x.exe (doubled separators kept as
    they occur in the command line; only the device prefix is mapped)."""
    if not p:
        return p
    pre = "\\Device\\HarddiskVolume1\\"
    return "C:\\" + p[len(pre):] if p.startswith(pre) else p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", required=True)
    ap.add_argument("--md5", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--url", help="fetch with resumable range requests instead of reading stdin")
    a = ap.parse_args()
    if a.day not in BENIGN_DAYS:
        sys.exit(f"{a.day} is not in the benign collection period")
    os.makedirs(a.out, exist_ok=True)
    rr = RangeReader(a.url) if a.url else None
    src = HashingReader(io.BufferedReader(rr, buffer_size=1 << 20) if rr else sys.stdin.buffer)
    stream = io.BufferedReader(src, buffer_size=1 << 20)
    agg = {}
    C = collections.Counter()
    with tarfile.open(fileobj=stream, mode="r|") as t:
        for m in t:
            if not (m.isfile() and m.name.endswith(".json.gz")):
                continue
            C["members"] += 1
            host = m.name.rsplit("sysclient", 1)[-1].split(".")[0]
            with gzip.open(t.extractfile(m), "rt", encoding="utf-8", errors="replace") as g:
                for line in g:
                    C["events"] += 1
                    if '"PROCESS"' not in line or '"CREATE"' not in line:
                        continue
                    try:
                        e = json.loads(line)
                    except json.JSONDecodeError:
                        C["malformed"] += 1
                        continue
                    if e.get("object") != "PROCESS" or e.get("action") != "CREATE":
                        continue
                    C["process_create"] += 1
                    p = e.get("properties") or {}
                    cl = p.get("command_line")
                    if not cl:
                        C["process_create_without_command_line"] += 1
                        continue
                    k = (win_path(p.get("image_path")), win_path(p.get("parent_image_path")), cl,
                         p.get("user"))
                    v = agg.get(k)
                    if v is None:
                        v = agg[k] = [0, set()]
                    v[0] += 1
                    v[1].add(host)
            if C["members"] % 25 == 0:
                print(f"{C['members']} clients, {C['process_create']} creations, "
                      f"{len(agg)} distinct, {src.n / 1e9:.1f} GB", flush=True)
    # drain anything after the tar end so the MD5 covers the whole file
    while stream.read(1 << 20):
        pass
    md5 = src.h.hexdigest()
    with open(os.path.join(a.out, "events.jsonl"), "w", encoding="utf-8") as fh:
        for (img, pimg, cl, user), (n, hs) in agg.items():
            fh.write(json.dumps({"Image": img, "ParentImage": pimg, "CommandLine": cl,
                                 "User": user, "count": n, "hosts": len(hs)},
                                ensure_ascii=False) + "\n")
    meta = {"source": "doi:10.57745/UXCWOC (corrected DARPA OpTC), CC-BY 4.0", "day": a.day,
            "md5_expected": a.md5, "md5_computed": md5, "md5_ok": md5 == a.md5,
            "bytes": src.n, "distinct_events": len(agg),
            "reconnects": rr.reconnects if rr else None, **C}
    json.dump(meta, open(os.path.join(a.out, "meta.json"), "w"), indent=1)
    print(json.dumps(meta, indent=1))
    if md5 != a.md5:
        sys.exit("MD5 MISMATCH")


if __name__ == "__main__":
    main()
