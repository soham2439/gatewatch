import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from gatewatch.agent import make_agent
from gatewatch.model import parse_scene
from gatewatch.store import Index


def frame(seq=1, seconds=0, caption="Person near the gate.", **overrides):
    start = datetime.fromisoformat("2026-11-26T00:00:00+05:30")
    row = dict(stream="test", seq=seq, at=(start+timedelta(seconds=seconds)).isoformat(),
               zone="main gate", altitude_m=15, battery_pct=80, caption=caption)
    return parse_scene(row | overrides)


class PatrolTests(unittest.TestCase):
    def setUp(self):
        self.idx = Index(":memory:")
        self.addCleanup(self.idx.close)

    def dwell(self, times, **kwargs):
        for i,t in enumerate(times, 1):
            self.idx.ingest(frame(i,t,**kwargs))
        return self.idx.alerts("test")

    def test_exact_boundary_and_single_emission(self):
        self.assertEqual([(a["start_seq"],a["seq"]) for a in self.dwell([0,29,59,60,89])], [(1,4)])

    def test_daytime(self):
        self.assertEqual(self.dwell([21600,21630,21660]), [])

    def test_coverage_gap(self):
        self.assertEqual(self.dwell([0,30,61,91]), [])

    def test_sequence_gap(self):
        for n,t in [(1,0),(2,30),(4,60)]:
            self.idx.ingest(frame(n,t))
        self.assertEqual(self.idx.alerts("test"), [])

    def test_zone_change(self):
        self.idx.ingest(frame())
        self.idx.ingest(frame(2,30,zone="dock"))
        self.idx.ingest(frame(3,60))
        self.assertEqual(self.idx.alerts("test"), [])

    def test_clear_view_resets_dwell(self):
        self.idx.ingest(frame())
        self.idx.ingest(frame(2,30,"Gate clear. No person."))
        self.idx.ingest(frame(3,60))
        self.assertEqual(self.idx.alerts("test"), [])

    def test_negative_and_mixed_scene(self):
        self.assertEqual(frame(caption="No truck visible, but a person is present.").labels,("person",))
        self.assertEqual(frame(caption="No person or truck visible.").labels,())
        self.assertEqual(frame(caption="Image obscured.").labels,("unknown",))
        self.assertEqual(set(frame(caption="A truck and a pedestrian.").labels),{"truck","person"})

    def test_single_initial_sighting_is_not_an_arrival(self):
        self.idx.ingest(frame(caption="Blue Ford F-150."))
        self.assertEqual(self.idx.db.execute("SELECT count(*) FROM visits").fetchone()[0],0)

    def test_unknown_or_person_only_cannot_establish_clear_approach(self):
        for n,c in enumerate(["Empty approach.","Blue Ford F150.","Image obscured.","Blue Ford F150.",
                              "Person standing.","Blue Ford F150."],1):
            self.idx.ingest(frame(n,n*10,c))
        self.assertEqual(self.idx.db.execute("SELECT count(*) FROM visits").fetchone()[0],1)

    def test_repeat_visit_grouped_by_local_date(self):
        for n,sec in enumerate([-25,-15,0,10],1):
            self.idx.ingest(frame(n,sec,"Empty approach." if n%2 else "Blue Ford F150."))
        self.assertEqual(self.idx.alerts("test"), [])

    def test_battery_recovers_then_recrosses(self):
        for n,b in enumerate([16,15,13,19,14],1):
            self.idx.ingest(frame(n,n,caption="Empty.",battery_pct=b))
        self.assertEqual([a["seq"] for a in self.idx.alerts("test")],[2,5])

    def test_stream_isolation(self):
        self.idx.ingest(frame())
        self.idx.ingest(frame(2,30))
        self.idx.ingest(frame(3,60,stream="other"))
        self.assertEqual(self.idx.alerts("other"), [])
        self.assertEqual(len(self.idx.search("test")),2)

    def test_idempotence_conflict_and_late_time(self):
        first = frame()
        self.idx.ingest(first)
        self.assertEqual(self.idx.ingest(first)["status"],"replay")
        with self.assertRaises(ValueError):
            self.idx.ingest(replace(first,battery_pct=10))
        with self.assertRaises(ValueError):
            self.idx.ingest(frame(2,-10))
        self.assertEqual(len(self.idx.search("test")),1)

    def test_timezone_and_range(self):
        self.idx.ingest(frame())
        self.idx.ingest(frame(2,30))
        rows = self.idx.search("test","person","2026-11-25T18:30:00Z","2026-11-25T18:30:30Z")
        self.assertEqual([r["seq"] for r in rows],[1])

    def test_invalid_telemetry(self):
        for args in [dict(battery_pct=101),dict(altitude_m=float("nan")),dict(at="2026-01-01T00:00:00")]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                frame(**args)

    def test_restart_preserves_pending_episode(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)/"patrol.db"
            before = Index(path)
            before.ingest(frame())
            before.ingest(frame(2,30))
            before.close()
            after = Index(path)
            try:
                event = after.ingest(frame(3,60))["alerts"][0]
                self.assertEqual((event["start_seq"],event["seq"]), (1,3))
            finally:
                after.close()

    def test_night_shift_and_agent(self):
        for line in Path("fixtures/night-shift.jsonl").read_text().splitlines():
            self.idx.ingest(parse_scene(json.loads(line)))
        stream = "night-shift"
        self.assertEqual([a["rule"] for a in self.idx.alerts(stream)],["gate_dwell","repeat_vehicle","low_battery"])
        agent = make_agent(self.idx)
        for question, phrase in [("What happened?","14 frames"),("What objects?","truck: 4 frame"),
                                 ("Did the truck return?","frames 7,11"),("What should I do?","delivery schedule"),
                                 ("Who is this person?","Try:")]:
            with self.subTest(question=question):
                self.assertIn(phrase,agent.invoke({"question":question,"stream":stream})["answer"])
