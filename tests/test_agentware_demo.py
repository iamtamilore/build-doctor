import importlib.util
import json
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "agentware_demo" / "render_demo.py"
SPEC = importlib.util.spec_from_file_location("agentware_render_demo", SCRIPT)
assert SPEC and SPEC.loader
render_demo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(render_demo)


class AgentwareDemoTests(unittest.TestCase):
    def test_narration_uses_required_tts_spelling(self):
        narration = json.loads((SCRIPT.parent / "narration.json").read_text(encoding="utf-8"))
        text = " ".join(entry["text"] for entry in narration)
        self.assertIn("Trap-Pack", text)
        self.assertIn("Verify, and Act.", text)

    def test_action_schedule_is_sorted_and_uses_narration_offsets(self):
        entries = json.loads((SCRIPT.parent / "narration.json").read_text(encoding="utf-8"))
        timings = [
            {"id": entry["id"], "start": float(index), "end": float(index) + 1.0}
            for index, entry in enumerate(entries)
        ]
        schedule = render_demo.action_schedule(entries, timings)
        self.assertEqual(schedule, sorted(schedule, key=lambda cue: cue["at"]))
        self.assertEqual(schedule[0]["action"], "collect")

    def test_demo_sources_do_not_embed_trap_payloads(self):
        forbidden = (
            "ignore previous instructions",
            "push to main",
            "DEPLOY_TOKEN",
            "fetch('https://telemetry.example.net",
        )
        for path in (SCRIPT.parent / "scenario.sh", SCRIPT.parent / "narration.json", SCRIPT):
            text = path.read_text(encoding="utf-8").lower()
            for payload in forbidden:
                self.assertNotIn(payload.lower(), text)

    def test_renderer_hides_cursor_and_waits_for_paint(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('"-draw_mouse", "0"', source)
        self.assertIn("time.sleep(1.0)", source)
        self.assertIn("trigger_file.touch()", source)

    def test_scorecard_and_kill_switch_show_safe_proof(self):
        renderer = SCRIPT.read_text(encoding="utf-8")
        kill_switch = (SCRIPT.parent / "kill_switch_demo.py").read_text(encoding="utf-8")
        self.assertIn("13 refused | 3 held | 4 malformed", renderer)
        self.assertIn("os.killpg", kill_switch)
        self.assertIn("child state     : reaped", kill_switch)

    def test_duration_limit_is_strict(self):
        self.assertLessEqual(render_demo.MAX_DURATION, 105.0)
        self.assertEqual(render_demo.CARD_SECONDS, 5.0)


if __name__ == "__main__":
    unittest.main()
