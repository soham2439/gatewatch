# Candidate voiceover

Play `gatewatch-demo.mp4` while recording your microphone. Use your own words and describe your understanding of the choices and evidence. The screen recording is silent until a narration track is added. These cues follow its five sections.

| Playback | Suggested talking points |
| --- | --- |
| 00:00–00:18 | “Gatewatch helps a property owner review a patrol. This first view shows a controlled photo sequence. OpenCV decodes the actual pixels. CLIP chooses among three scene descriptions. The time and zone beside each frame come from a simulated telemetry feed.” |
| 00:18–00:36 | “At the gate, one person-positive frame starts an episode. At frame seven the evidence spans sixty seconds, so the agent recommends review. It keeps the first and triggering frame. The blank image breaks continuity. The last image tests what happens when the scene falls outside the vocabulary.” |
| 00:36–00:54 | “This second patrol uses text descriptions. The filter returns four truck frames. Only two follow a clear approach. Both descriptions match a blue Ford F-150, so the agent suggests checking the delivery schedule. This is an appearance match and does not establish vehicle identity.” |
| 00:54–01:10 | “The analyst can summarize the patrol and return the evidence behind each recommendation. The battery alert comes directly from telemetry. The operator can inspect both the record and the proposed response.” |
| 01:10–01:30 | “Seven labeled scenarios compare two alert policies. Alerting on every nighttime sighting produced fourteen notifications. Requiring sustained evidence produced two, both on expected incidents. The larger benchmark indexes ten thousand simulated frames. Its throughput measures the text and database path only. My next evaluation would use independently labeled drone footage.” |

Record to `narration.m4a` or WAV. From the repository root, combine your recording with the visuals using FFmpeg. The example preserves all 90 seconds of video and pads short audio with silence. Check synchronisation and audible speech before sharing the final copy.

```sh
ffmpeg -i demo/gatewatch-demo.mp4 -i narration.m4a -map 0:v:0 -map 1:a:0 -c:v copy -c:a aac -af apad -shortest -movflags +faststart demo/gatewatch-narrated.mp4
```
