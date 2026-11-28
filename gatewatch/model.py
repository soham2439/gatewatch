"""Two ingestion adapters produce the same validated observation."""
from dataclasses import dataclass, asdict
from datetime import datetime
import math
import re


def instant(value):
    dt = datetime.fromisoformat(value)
    if dt.utcoffset() is None:
        raise ValueError("timestamp needs an explicit UTC offset")
    return dt


@dataclass(frozen=True)
class Frame:
    stream: str
    seq: int
    at: str
    zone: str
    altitude_m: float
    battery_pct: float
    caption: str
    labels: tuple[str, ...]
    source: str
    signature: str = ""
    score: float | None = None
    video_s: float | None = None

    def __post_init__(self):
        instant(self.at)
        if type(self.seq) is not int or self.seq < 1:
            raise ValueError("seq must be a positive integer")
        if any(not isinstance(v, str) or not v.strip() for v in
               (self.stream, self.zone, self.caption, self.source)):
            raise ValueError("stream, zone, caption and source are required")
        if not math.isfinite(self.altitude_m) or self.altitude_m < 0:
            raise ValueError("altitude must be nonnegative and finite")
        if not 0 <= self.battery_pct <= 100:
            raise ValueError("battery percentage outside 0..100")
        if set(self.labels) - {"truck", "person", "unknown"}:
            raise ValueError("unsupported label")
        if self.signature and "truck" not in self.labels:
            raise ValueError("a vehicle description requires truck evidence")

    def record(self):
        return asdict(self)


def parse_scene(row):
    """Controlled simulation grammar. Explicit negative clauses suppress a label."""
    caption = row["caption"]
    parts = re.split(r"[.;,]|\bbut\b", caption.lower())
    names = {"truck": r"trucks?|pickups?|ford f-?150", "person": r"persons?|people|pedestrians?"}
    labels = []
    for name, pattern in names.items():
        for part in parts:
            # Scope negation to the current noun phrase in the simulation grammar.
            phrases = re.split(r"\band\b", part)
            if any(re.search(r"\b(?:" + pattern + r")\b", p) and
                   not re.search(r"\b(no|without|absent)\b|\bnot (seen|visible|present)\b", p)
                   for p in phrases):
                labels.append(name)
                break
    signature = ""
    for part in parts:
        if ("truck" in labels and re.search(r"\bblue ford f-?150\b", part)
                and not re.search(r"\b(no|without|absent|not)\b", part)):
            signature = "blue Ford F-150"
    if not labels and not re.search(r"\b(clear|empty|no|without)\b", caption.lower()):
        labels.append("unknown")
    fields = {k: row[k] for k in ("stream", "seq", "at", "zone", "altitude_m", "battery_pct")}
    return Frame(**fields, caption=caption, labels=tuple(labels), source="simulation", signature=signature)
