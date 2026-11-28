"""Compare the video adapter with independent labels and preserve evidence."""
import argparse
import json
from pathlib import Path
from time import perf_counter

from gatewatch.store import Index
from gatewatch.vision import video_frames


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, default=Path("runs/vision-results.json"))
    args = p.parse_args()
    expected = json.loads(Path("fixtures/visual-labels.json").read_text())
    idx = Index(":memory:")
    rows = []
    start = perf_counter()
    for frame, truth in zip(video_frames("fixtures/visual-check.mp4","fixtures/visual-telemetry.jsonl",
                                         ".models/openai/ViT-B-32.pt"), expected, strict=True):
        idx.ingest(frame)
        pred = frame.labels[0] if frame.labels else "clear"
        rows.append(dict(seq=frame.seq, video_s=frame.video_s, at=frame.at, zone=frame.zone,
                         altitude_m=frame.altitude_m, battery_pct=frame.battery_pct, expected=truth, predicted=pred,
                         score=frame.score, caption=frame.caption, correct=pred == truth))
    result = dict(frames=rows, matched=sum(r["correct"] for r in rows), total=len(rows),
                  wall_seconds_including_load=round(perf_counter()-start,2), alerts=idx.alerts("visual-check"))
    idx.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(result,indent=2))


if __name__ == "__main__":
    main()
