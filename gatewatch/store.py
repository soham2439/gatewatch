"""A single writer transaction commits each frame and its derived evidence together."""
import json
import re
import sqlite3
from pathlib import Path

from .model import instant

SCHEMA = """
CREATE TABLE IF NOT EXISTS frames(
  stream TEXT, seq INTEGER, ts REAL NOT NULL, at TEXT NOT NULL, day TEXT NOT NULL,
  zone TEXT NOT NULL, altitude_m REAL, battery_pct REAL, caption TEXT, source TEXT,
  signature TEXT, score REAL, video_s REAL, payload TEXT NOT NULL,
  PRIMARY KEY(stream, seq)
);
CREATE INDEX IF NOT EXISTS frame_clock ON frames(stream,ts);
CREATE TABLE IF NOT EXISTS objects(
  stream TEXT, seq INTEGER, label TEXT, PRIMARY KEY(stream,seq,label),
  FOREIGN KEY(stream,seq) REFERENCES frames
);
CREATE INDEX IF NOT EXISTS object_lookup ON objects(stream,label,seq);
CREATE TABLE IF NOT EXISTS alerts(
  stream TEXT, seq INTEGER, rule TEXT, start_seq INTEGER, detail TEXT, action TEXT,
  PRIMARY KEY(stream,seq,rule), FOREIGN KEY(stream,seq) REFERENCES frames
);
CREATE TABLE IF NOT EXISTS visits(
  stream TEXT, seq INTEGER, day TEXT, zone TEXT, signature TEXT,
  PRIMARY KEY(stream,seq), FOREIGN KEY(stream,seq) REFERENCES frames
);
CREATE INDEX IF NOT EXISTS visit_lookup ON visits(stream,day,zone,signature);
CREATE TABLE IF NOT EXISTS context(stream TEXT PRIMARY KEY, data TEXT NOT NULL);
"""

DWELL_SECONDS = 60
MAX_GAP = 30


class Index:
    def __init__(self, path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    def ingest(self, f):
        payload = json.dumps(f.record(), sort_keys=True, allow_nan=False)
        dt = instant(f.at)
        ts, day = dt.timestamp(), dt.date().isoformat()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            prev = self.db.execute("SELECT data FROM context WHERE stream=?", (f.stream,)).fetchone()
            prev = json.loads(prev[0]) if prev else {}
            if f.seq <= prev.get("seq", 0):
                row = self.db.execute("SELECT payload FROM frames WHERE stream=? AND seq=?",
                                      (f.stream, f.seq)).fetchone()
                if row and row[0] == payload:
                    return {"status": "replay", "alerts": []}
                raise ValueError("conflicting or out-of-order sequence")
            if prev and ts <= prev["ts"]:
                raise ValueError("event time must advance within a stream")

            self.db.execute("INSERT INTO frames VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (f.stream, f.seq, ts, f.at, day, f.zone, f.altitude_m, f.battery_pct,
                             f.caption, f.source, f.signature, f.score, f.video_s, payload))
            self.db.executemany("INSERT INTO objects VALUES (?,?,?)",
                                ((f.stream, f.seq, label) for label in f.labels))
            continuous = (prev.get("zone") == f.zone and f.seq == prev.get("seq", 0) + 1
                          and ts - prev["ts"] <= MAX_GAP)
            state = dict(seq=f.seq, ts=ts, zone=f.zone, signature=f.signature, low=f.battery_pct <= 15)
            alerts = []

            def emit(rule, start, detail, action):
                self.db.execute("INSERT INTO alerts VALUES (?,?,?,?,?,?)",
                                (f.stream, f.seq, rule, start, detail, action))
                alerts.append(dict(rule=rule, start_seq=start, seq=f.seq, detail=detail, action=action))

            if f.zone == "main gate" and (dt.hour >= 22 or dt.hour < 6) and "person" in f.labels:
                start, first, fired = prev["dwell"] if continuous and "dwell" in prev else (ts, f.seq, False)
                if ts - start >= DWELL_SECONDS and not fired:
                    emit("gate_dwell", first, f"Person observed at main gate across {int(ts-start)} seconds.",
                         "Review the referenced frames and verify gate activity.")
                    fired = True
                state["dwell"] = (start, first, fired)

            # Count only explicit, observed clear-to-present transitions. Losing coverage
            # cannot establish that the vehicle left and returned.
            clear_view = re.search(r"\b(clear|empty)\b|\bno (?:pickup|truck)\b", f.caption.lower())
            state["clear"] = bool(clear_view) and not ({"truck", "unknown"} & set(f.labels))
            if f.signature and continuous and prev["clear"]:
                self.db.execute("INSERT INTO visits VALUES (?,?,?,?,?)",
                                (f.stream, f.seq, day, f.zone, f.signature))
                matches = self.db.execute(
                    "SELECT count(*),min(seq) FROM visits WHERE stream=? AND day=? AND zone=? AND signature=?",
                    (f.stream, day, f.zone, f.signature)).fetchone()
                if matches[0] == 2:
                    emit("repeat_vehicle", matches[1], f"Second appearance matching {f.signature} at {f.zone} today.",
                         "Compare both appearances with the delivery schedule.")
            if state["low"] and not prev.get("low", False):
                emit("low_battery", f.seq, f"Battery telemetry reached {f.battery_pct:g}%.",
                     "Check the aircraft status and confirm the return-to-dock plan.")
            self.db.execute("INSERT OR REPLACE INTO context VALUES (?,?)", (f.stream, json.dumps(state)))
        return {"status": "indexed", "alerts": alerts}

    def search(self, stream, label=None, since=None, until=None, limit=50):
        where, args = ["f.stream=?"], [stream]
        join = ""
        if label:
            join = "JOIN objects o ON o.stream=f.stream AND o.seq=f.seq"
            where.append("o.label=?")
            args.append(label)
        for op, bound in ((">=", since), ("<", until)):
            if bound:
                where.append(f"f.ts {op} ?")
                args.append(instant(bound).timestamp())
        return [dict(r) for r in self.db.execute(
            "SELECT f.seq,f.at,f.zone,f.altitude_m,f.caption,f.source,f.score,f.video_s FROM frames f "
            + join + " WHERE " + " AND ".join(where) + " ORDER BY f.seq LIMIT ?", (*args, limit))]

    def alerts(self, stream):
        return [dict(r) for r in self.db.execute(
            "SELECT rule,start_seq,seq,detail,action FROM alerts WHERE stream=? ORDER BY seq,rule", (stream,))]
