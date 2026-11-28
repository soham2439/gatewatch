import argparse
import json
import sys
import time
from pathlib import Path

from .model import parse_scene
from .store import Index


def parser():
    p = argparse.ArgumentParser(description="Gatewatch drone patrol analyst")
    p.add_argument("--db", default="runs/patrol.sqlite")
    commands = p.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("replay", help="ingest text frames, in event-time order")
    demo.add_argument("path", nargs="?", default="fixtures/night-shift.jsonl")
    demo.add_argument("--delay", type=float, default=0, help="wall seconds between frames")
    video = commands.add_parser("video", help="run a VLM on every indexed frame of a video")
    video.add_argument("video", nargs="?", default="fixtures/visual-check.mp4")
    video.add_argument("--telemetry", default="fixtures/visual-telemetry.jsonl")
    video.add_argument("--weights", default=".models/openai/ViT-B-32.pt")
    for name in ("search", "alerts", "ask"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--stream", default="night-shift")
        if name == "search":
            cmd.add_argument("--object", choices=("person", "truck", "unknown"))
            cmd.add_argument("--since", help="inclusive offset-aware ISO time")
            cmd.add_argument("--until", help="exclusive offset-aware ISO time")
            cmd.add_argument("--limit", type=int, default=50)
        if name == "ask":
            cmd.add_argument("question")
    return p


def run(args, index):
    if args.command in ("replay", "video"):
        if args.command == "video":
            from .vision import video_frames
            frames = video_frames(args.video, args.telemetry, args.weights)
        else:
            if args.delay < 0:
                raise ValueError("delay must be nonnegative")
            def read():
                with Path(args.path).open(encoding="utf-8") as file:
                    for line in file:
                        if line.strip():
                            yield parse_scene(json.loads(line))
            frames = read()
        for frame in frames:
            result = index.ingest(frame)
            print(f"#{frame.seq:03}  {frame.at}  {frame.zone:12}  {frame.caption}  [{result['status']}]", flush=True)
            for a in result["alerts"]:
                print(f"  ALERT {a['rule']} | {a['detail']} {a['action']} [#{a['start_seq']}, #{a['seq']}]", flush=True)
            if getattr(args, "delay", 0):
                time.sleep(args.delay)
    elif args.command == "search":
        if not 1 <= args.limit <= 1000:
            raise ValueError("limit must be 1..1000")
        for row in index.search(args.stream, args.object, args.since, args.until, args.limit):
            print(json.dumps(row))
    elif args.command == "alerts":
        print(json.dumps(index.alerts(args.stream), indent=2))
    else:
        from .agent import make_agent
        answer = make_agent(index).invoke({"question": args.question, "stream": args.stream})
        print(answer["answer"])


def main():
    args = parser().parse_args()
    index = Index(args.db)
    try:
        run(args, index)
    except (ValueError, KeyError, OSError, RuntimeError, ImportError) as exc:
        print(f"gatewatch: {exc}", file=sys.stderr)
        return 1
    finally:
        index.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
