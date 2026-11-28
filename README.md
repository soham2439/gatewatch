# Gatewatch

A docked-drone security analyst for a single property. A property owner can review the few events that need attention, see the frames behind each alert, and distinguish several sightings of a vehicle from several arrivals.

**[Watch the narrated walkthrough](demo/gatewatch-demo.mp4)** (1 min 38 sec). The video follows the model from its first caption through a gate alert, two matching truck arrivals and a 10,000-frame load test.

| Time | In the demo |
| --- | --- |
| 0:00 | Video frames, captions and telemetry |
| 0:23 | Gate alert and an unfamiliar image |
| 0:40 | Four truck sightings, two arrivals |
| 0:58 | Analyst summary and evidence |
| 1:12 | Alert-policy comparison and throughput |

Download the [offline patrol review](docs/patrol-review.html) and open it locally to inspect individual frames, filter the log and explore the analyst's answers. The [engineering report](output/pdf/gatewatch-report.pdf) explains the design choices, experiments and limitations.

## Feature contract

1. Index every accepted frame with its stream, event time, zone, altitude, battery, caption and provenance. Support object and time-range lookup.
2. Emit a review recommendation as soon as a rule has sufficient evidence. Include the first and triggering frame IDs, and emit once per episode.
3. Preserve context across process restarts and replay. Answer a short patrol-summary question and follow-up questions from the stored evidence.

## First run

Run from the repository root with Python 3.12 and SQLite (included in Python). On Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m gatewatch replay
python -m gatewatch ask "What happened?"
python -m gatewatch ask "Did the truck return?"
python -m gatewatch ask "What should I do?"
python -m gatewatch search --object truck --since "2026-11-26T12:00:00+05:30" --until "2026-11-26T12:01:00+05:30"
```

On macOS/Linux activate with `source .venv/bin/activate`. If PowerShell blocks activation, use `.\.venv\Scripts\python.exe` directly. Replay and search also work with the Python standard library alone. The analyst uses LangGraph and LangChain Core.

The first replay writes 14 rows to `runs/patrol.sqlite`. A second identical replay reports `replay` and emits zero new alerts. Use a fresh database to watch the alerts again:

```sh
python -m gatewatch --db runs/live-example.sqlite replay --delay 0.5
python -m gatewatch --db runs/live-example.sqlite alerts
```

| Trigger | Evidence | Decision |
| --- | --- | --- |
| 00:01, main gate | Frames 1–3 contain a person at 30-second intervals | Review sustained after-hours gate presence |
| 15:10:15, garage | Clear-to-present transitions at frames 7 and 11 | Compare two matching descriptions against deliveries |
| 18:06, dock | Frame 13 reports 15% battery | Check aircraft status and return-to-dock plan |

The garage search above returns frames 7 and 8. A whole-day truck query returns four frames. Appearance counts group by local date, zone and description. Two matching blue pickups could be different vehicles.

## Run pixel inference

The bundled ten-frame H.264 MP4 is assembled from four credited photos and a blank frame. It exercises the full decode, inference, telemetry, rules and indexing path. The text fixture exercises the separate make/model-description case. The model's vocabulary covers pickup, person and open ground. A low-detail image or an ambiguous match yields `unknown`.

```sh
python -m pip install -r requirements-vision.txt
python -m scripts.fetch_weights
python -m gatewatch video
python -m gatewatch search --stream visual-check --object person
python -m gatewatch ask --stream visual-check "What should I do?"
python -m scripts.evaluate_vision --output runs/vision-results.json
```

The optional setup needs internet for the packages and the 354 MB OpenAI ViT-B/32 checkpoint. Once downloaded, inference runs locally on CPU with at most four PyTorch threads. The loader verifies the checkpoint hash before deserializing it. The [model implementation](https://github.com/openai/CLIP) and [fixture credits](fixtures/SOURCES.md) identify upstream work. Checked-in measurements and the offline review are usable without downloading weights.

**Measured result:** nine of ten frames matched the reference labels. Frame 7 produced a gate-dwell alert citing frames 5–7. Frame 9 was blank and the adapter abstained. Frame 10 showed a cat, yet the model selected “person” with a 0.9714 relative prompt score. The blank frame had already ended the previous episode, so this final error produced no additional alert. The CPU evaluation took 10.56 seconds including loading and verifying the checkpoint. Four source photos are too few to estimate field accuracy.

**Bring another input.** Pass a JSONL file to `replay PATH`. Each line follows [the simulation fixture](fixtures/night-shift.jsonl). Supply a new stream name or a new database for an independent run. The caption parser supports controlled statements such as “Blue Ford F-150 parked”, “Person at gate” and “Garage clear”. For a video, use `video PATH --telemetry SIDECAR` with one [telemetry row](fixtures/visual-telemetry.jsonl) per decoded frame in order, numbered from one. The sidecar supplies property-local ISO timestamps with an explicit offset. Video offsets identify media time independently of patrol event time. Stream/sequence keys and increasing event times protect the index from late or conflicting writes. A failed ingestion retains previously committed frames, and replay can resume from the start.

## Design

```mermaid
flowchart TD
    A[MP4 frames] --> B[OpenCV decode + CLIP prompt retrieval]
    T[Telemetry sidecar] --> J[Validated frame and capture time]
    B --> J
    S[Simulated descriptions + telemetry] --> P[Controlled caption parser]
    P --> J
    J --> I[SQLite frame transaction]
    C[(Previous patrol context)] --> I
    I --> E[(Frames, objects, visits, alerts and context)]
    I --> O[Immediate operator recommendation]
    E --> L[LangGraph question router]
    L --> Q[LangChain read tools: summary, inventory, visits, recommendations]
```

- **Event time drives decisions.** Site-local quiet hours span 22:00–06:00. The main-gate dwell rule requires 60 seconds of consecutive person-positive observations with gaps of at most 30 seconds. Missing sequence numbers, a zone change or a frame without person evidence break continuity. The rule describes zone occupancy. Individual tracking would require another signal.
- **Transitions drive arrivals.** The named vehicle rule needs an explicit clear approach immediately before a matching description. It emits once on the second arrival in the same zone and local day. A gap in coverage cannot establish an exit. Battery warnings fire at or below 15% and re-arm after a recovery above 15%.
- **Rule state and historical evidence have different lifetimes.** SQLite holds a bounded context row per stream, plus a growing indexed history. Each transaction serializes writers and commits the frame, object rows, alert and context together. Range searches use epoch timestamps while outputs retain the original offset. The read tools use parameterized SQL.
- **Language choices stay inspectable.** CLIP ranks a fixed prompt set against image embeddings. The output is a retrieved caption. BLIP or a generative VLM could describe richer scenes but would require evaluating unsupported attributes. The LangGraph agent uses an explicit intent router with four LangChain tools. Supported phrasing is advertised when a question falls outside that vocabulary. No hosted language-model service is required.

## Validation

```sh
python -m unittest discover -s tests -v
python -m scripts.evaluate_rules
python -m scripts.benchmark --output runs/benchmark.json
python -m scripts.review
```

| Check | Evidence |
| --- | --- |
| Replay, event ordering and restart | Unit tests replay identical data, reject a conflicting sequence, reject older timestamps and continue an in-progress dwell episode after reopening SQLite |
| Dynamic inputs and emergency response | Unit tests cover daytime, exact dwell boundary, dropped sequence, excessive gap, changed zone, midnight date rollover, low-battery recovery and independent streams |
| Grounded search and agent | Unit tests check offset-aware half-open ranges, truck counts, alert evidence and the response to an unsupported question |
| Rule ablation | Seven hand-labeled timelines compare a per-sighting nighttime rule with the temporal rule. [Case-level results](evaluation/rules.json) |
| Vision | The pixel adapter is scored against a separate label file. Scores express preference among three prompts. [Per-frame predictions and expected labels](evaluation/vision.json) |
| Scale | Fresh disk-backed databases at 1,000 and 10,000 frames. One transaction per frame, followed by 100 warm top-25 truck queries and an integrity check. [Host, latency, throughput and size](evaluation/benchmark.json) |

`scripts.review` regenerates the offline viewer from the local simulation index, the bundled video and the three measured result files under `evaluation/`. To replace the recorded vision or benchmark results, use their `--output` option. The rule evaluation writes its case table under `evaluation/`.

## AI assistance and scope

OpenAI Codex generated the prototype, designed the SQLite state transitions and LangGraph tools, built the fixtures and QA cases, ran the experiments and prepared the report and walkthrough. The process used the 30-to-31-second gap test and the “person seen, truck absent?” case to check how easily missing evidence can turn into a false arrival. The checkpoint, runtime libraries and credited photos are third-party inputs. Local CLIP supplies the runtime visual signal.

A production trial needs independently labeled moving-drone footage with small and overlapping objects, night exposure shifts, calibrated uncertainty and sampled telemetric outages. The supplied video is a controlled integration fixture. A single SQLite writer and a fixed-zone sidecar suit this prototype. Multiple docks would require a stream-partitioning strategy, event-time alignment and a measured retention policy.
