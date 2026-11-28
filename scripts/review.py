"""Export an offline, shareable review of measured results and indexed evidence."""
import argparse
import base64
import json
from pathlib import Path

from gatewatch.agent import make_agent
from gatewatch.store import Index


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="runs/patrol.sqlite")
    p.add_argument("--output", type=Path, default=Path("docs/patrol-review.html"))
    args = p.parse_args()
    idx = Index(args.db)
    try:
        rows = idx.search("night-shift", limit=1000)
        if not rows:
            p.error("run python -m gatewatch replay first")
        by_object = {label:{r["seq"] for r in idx.search("night-shift",label,limit=1000)}
                     for label in ("person","truck")}
        for row in rows:
            row["labels"] = [label for label,seqs in by_object.items() if row["seq"] in seqs]
        agent = make_agent(idx)
        questions = ["What happened?", "What objects?", "Did the truck return?", "What should I do?"]
        answers = {q:agent.invoke({"stream":"night-shift","question":q})["answer"] for q in questions}
        data = dict(patrol=rows, alerts=idx.alerts("night-shift"), answers=answers)
    finally:
        idx.close()
    for key in ("vision","benchmark","rules"):
        data[key] = json.loads(Path(f"evaluation/{key}.json").read_text(encoding="utf-8"))
    data["video"] = base64.b64encode(Path("fixtures/visual-check.mp4").read_bytes()).decode("ascii")
    template = Path("scripts/review-template.html").read_text(encoding="utf-8")
    html = template.replace("<!--RESULTS-->",json.dumps(data).replace("<","\\u003c"))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(html,encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
