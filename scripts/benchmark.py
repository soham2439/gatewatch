"""Disk-backed event path benchmark. Measures committed writes and indexed reads."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import platform
import sqlite3
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter

from gatewatch.model import parse_scene
from gatewatch.store import Index


def trial(n, path):
    idx = Index(path)
    start = datetime(2026, 11, 1, tzinfo=timezone.utc)
    ms = []
    wall = perf_counter()
    for i in range(n):
        begin = perf_counter()
        frame = parse_scene(dict(stream="load", seq=i+1, at=(start+timedelta(seconds=i)).isoformat(),
                                 zone="garage", altitude_m=18, battery_pct=80,
                                 caption="Blue Ford F-150 parked." if i % 8 in (1, 2) else "Garage clear."))
        idx.ingest(frame)
        ms.append((perf_counter()-begin)*1000)
    elapsed = perf_counter()-wall
    reads = []
    for _ in range(100):
        begin = perf_counter()
        idx.search("load", "truck", limit=25)
        reads.append((perf_counter()-begin)*1000)
    assert idx.db.execute("SELECT count(*) FROM frames").fetchone()[0] == n
    assert idx.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    idx.close()
    return dict(frames=n, seconds=round(elapsed,3), frames_per_s=round(n/elapsed,1),
                write_p50_ms=round(median(ms),3), write_p95_ms=round(quantiles(ms,n=100)[94],3),
                query_p95_ms=round(quantiles(reads,n=100)[94],3), disk_mib=round(path.stat().st_size/2**20,2))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000])
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    if min(args.sizes) < 2:
        p.error("each size must be at least two")
    with TemporaryDirectory() as folder:
        result = dict(python=platform.python_version(), os=platform.system(), processor=platform.processor(),
                      sqlite=sqlite3.sqlite_version, trials=[trial(n,Path(folder)/f"{i}.db") for i,n in enumerate(args.sizes)])
    report = json.dumps(result, indent=2)
    print(report)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
