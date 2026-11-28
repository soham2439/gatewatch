"""Incident-level ablation with expectations specified before inference."""
import json
from datetime import datetime, timedelta
from pathlib import Path

from gatewatch.model import parse_scene
from gatewatch.store import Index

# Event seconds relative to local midnight; P=person, C=clear, U=unusable.
CASES = [
    ("brief passerby", [(0,"P"),(30,"C")], False),
    ("sustained presence", [(0,"P"),(30,"P"),(60,"P"),(90,"P")], True),
    ("coverage break", [(0,"P"),(30,"P"),(61,"P"),(91,"P")], False),
    ("obscured midpoint", [(0,"P"),(30,"U"),(60,"P")], False),
    ("daytime visitor", [(43200,"P"),(43230,"P"),(43260,"P")], False),
    ("crosses midnight", [(-30,"P"),(0,"P"),(30,"P")], True),
    ("empty site", [(0,"C"),(30,"C"),(60,"C")], False),
]


def main():
    rows = []
    origin = datetime.fromisoformat("2026-11-26T00:00:00+05:30")
    for name, observations, expected in CASES:
        idx = Index(":memory:")
        instant_alerts = []
        for n,(sec,subject) in enumerate(observations,1):
            at = origin+timedelta(seconds=sec)
            caption = {"P":"Person at gate.","C":"Gate clear.","U":"Image obscured."}[subject]
            f = parse_scene(dict(stream=name,seq=n,at=at.isoformat(),zone="main gate",
                                 altitude_m=14,battery_pct=70,caption=caption))
            if "person" in f.labels and (at.hour >= 22 or at.hour < 6):
                instant_alerts.append(n)
            idx.ingest(f)
        rows.append(dict(case=name,expected=expected,instant_baseline=instant_alerts,
                         temporal=[a["seq"] for a in idx.alerts(name)]))
        idx.close()
    output = {"cases":rows, "metrics":{}}
    for mode in ("instant_baseline","temporal"):
        tp = sum(bool(r[mode]) and r["expected"] for r in rows)
        fp = sum(bool(r[mode]) and not r["expected"] for r in rows)
        fn = sum(not r[mode] and r["expected"] for r in rows)
        output["metrics"][mode] = dict(tp=tp,fp=fp,fn=fn,emissions=sum(len(r[mode]) for r in rows))
    target = Path("evaluation/rules.json")
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(output,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(output["metrics"],indent=2))


if __name__ == "__main__":
    main()
