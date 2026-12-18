"""Unit tests for agent-cost-anomaly-zscore-watch."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from agent_cost_anomaly_zscore_watch import (
    TelemetryEvent,
    WatchConfig,
    WatchError,
    compute_median_mad,
    evaluate_telemetry_stream,
    robust_z_score,
)
from agent_cost_anomaly_zscore_watch.cli import main as cli_main


class TestAgentCostAnomalyZscoreWatch(unittest.TestCase):
    def test_steady_stream_remains_ok(self) -> None:
        evs = [
            TelemetryEvent(i, i * 1000, tokens_in=300 + i * 5, tokens_out=100, tool_calls=1, cost_usd=0.002)
            for i in range(1, 7)
        ]
        rep = evaluate_telemetry_stream(evs)
        self.assertEqual(rep.final_action, "OK")
        self.assertFalse(rep.breaker_tripped)
        self.assertIsNone(rep.tripped_at_step)

    def test_constant_zero_mad_baseline_still_catches_spike(self) -> None:
        med, mad = compute_median_mad([400.0, 400.0, 400.0])
        self.assertEqual((med, mad), (400.0, 0.0))
        z = robust_z_score(2400.0, [400.0, 400.0, 400.0], min_scale=25.0)
        self.assertGreater(z, 6.0)
        evs = [
            TelemetryEvent(1, 1000, 300, 100, 1, 0.002),
            TelemetryEvent(2, 2000, 300, 100, 1, 0.002),
            TelemetryEvent(3, 3000, 300, 100, 1, 0.002),
            TelemetryEvent(4, 4000, 2000, 400, 1, 0.02),
        ]
        rep = evaluate_telemetry_stream(evs)
        self.assertTrue(rep.breaker_tripped)
        self.assertEqual(rep.tripped_at_step, 4)
        self.assertIn("ROBUST_ZSCORE_TRIP", rep.alerts[-1].triggers)

    def test_tool_velocity_surge_trips_breaker(self) -> None:
        evs = [
            TelemetryEvent(1, 1000, 200, 50, 1, 0.001),
            TelemetryEvent(2, 1200, 200, 50, 6, 0.001),  # 6 calls in 0.2s = 30 calls/s
        ]
        rep = evaluate_telemetry_stream(evs, config=WatchConfig(max_tool_calls_per_sec=5.0))
        self.assertTrue(rep.breaker_tripped)
        self.assertIn("TOOL_VELOCITY_SURGE", rep.alerts[-1].triggers)

    def test_budget_cap_exceeded_trips_breaker(self) -> None:
        evs = [
            TelemetryEvent(1, 1000, 500, 100, 1, 0.60),
            TelemetryEvent(2, 2000, 500, 100, 1, 0.50),
        ]
        rep = evaluate_telemetry_stream(evs, config=WatchConfig(max_session_cost_usd=1.0))
        self.assertTrue(rep.breaker_tripped)
        self.assertIn("BUDGET_CAP_EXCEEDED", rep.alerts[-1].triggers)

    def test_invalid_config_or_empty_stream(self) -> None:
        empty = evaluate_telemetry_stream([])
        self.assertEqual(empty.final_action, "OK")
        with self.assertRaises(WatchError):
            WatchConfig(z_throttle_threshold=5.0, z_trip_threshold=3.0)

    def test_cli_demo_and_input_file(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["--demo"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["results"][0]["report"]["final_action"], "OK")
        self.assertEqual(parsed["results"][1]["report"]["final_action"], "TRIP_BREAKER")

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "telemetry.json"
            p.write_text(
                json.dumps({"events": [{"step": 1, "timestamp_ms": 1000, "tokens_in": 100, "tokens_out": 50, "cost_usd": 0.001}]}),
                encoding="utf-8",
            )
            out = io.StringIO()
            with redirect_stdout(out):
                rc2 = cli_main(["--input", str(p)])
            self.assertEqual(rc2, 0)
            self.assertFalse(json.loads(out.getvalue())["breaker_tripped"])
