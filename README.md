# Gatewatch

Gatewatch reviews a docked drone’s patrol and shows a property owner which frames explain an alert. In the sample patrol, a blue Ford F-150 appears in four frames. Only two sightings follow a clear view of the garage approach, so the analyst reports two arrivals and points to frames 7 and 11. A matching description alone cannot establish vehicle identity.

[Watch my narrated demo (1 min 38 sec)](demo/gatewatch-demo.mp4) · [Read the engineering report](output/pdf/gatewatch-report.pdf) · [Download the offline frame viewer](docs/patrol-review.html)

## Run the sample patrol

From the repository root, create a Python 3.12 virtual environment with `python -m venv .venv`. Activate it with `.\.venv\Scripts\Activate.ps1` on Windows or `source .venv/bin/activate` on macOS and Linux, then run:

```sh
python -m pip install -r requirements.txt
python -m gatewatch replay
python -m gatewatch search --object truck
python -m gatewatch ask "Did the truck return?"
```

The replay indexes 14 simulated frames and raises three alerts: sustained presence at the main gate, a second matching truck arrival, and a battery reading of 15%. Rerunning it with the same database skips frames already processed.

## How it works

Simulated descriptions and decoded video frames feed the same SQLite index. It stores each frame’s event time, zone, altitude and battery alongside the observation. Saving the frame, alert and patrol context in one transaction lets an interrupted patrol resume without duplicating an alert.

The gate rule needs 60 seconds of nighttime person sightings. A gap longer than 30 seconds resets the timer because the camera cannot establish what happened between observations. LangGraph routes follow-up questions to four LangChain tools that read the index and return a summary, object inventory, visit count or recommendation.

## Try the vision model

The bundled video uses ten frames assembled from credited photos and a blank image. OpenCV decodes the frames, and CLIP ranks three descriptions: pickup, person and open ground. Inference runs on CPU after the initial 354 MB checkpoint download. [Fixture credits](fixtures/SOURCES.md)

```sh
python -m pip install -r requirements-vision.txt
python -m scripts.fetch_weights
python -m gatewatch video
python -m gatewatch ask --stream visual-check "What should I do?"
```

## Validation

- **Alert rules:** Across seven labeled scenarios, alerting on every nighttime sighting produced 14 notifications. The 60-second rule produced two, one for each expected incident. [Case results](evaluation/rules.json)
- **Vision:** Nine of ten frames matched their labels. CLIP classified a cat as a person with a 0.9714 score. That score reflects preference among three prompts and shows the risk of using it as a confidence threshold in an unfamiliar scene. [Frame results](evaluation/vision.json)
- **Scale:** SQLite indexed 10,000 simulated text frames in 5.88 seconds on the test machine. Video inference was timed separately. [Benchmark](evaluation/benchmark.json)

Run the 17 automated tests with `python -m unittest discover -s tests -v`. They cover alert timing, missing frames, battery recovery, replay and restart behavior.

## Development

I narrated the walkthrough, including why four truck sightings count as two arrivals. OpenAI Codex generated the prototype and tests and helped run and document the evaluations.
