"""CLI entrypoint for agent-cost-anomaly-zscore-watch."""
import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import WatchConfig, WatchError, evaluate_telemetry_stream, events_from_dicts


def _demo_cases() -> List[Dict[str, Any]]:
    steady = [
        {"step": 1, "timestamp_ms": 1000, "tokens_in": 300, "tokens_out": 90, "tool_calls": 1, "cost_usd": 0.002},
        {"step": 2, "timestamp_ms": 2200, "tokens_in": 310, "tokens_out": 95, "tool_calls": 1, "cost_usd": 0.002},
        {"step": 3, "timestamp_ms": 3400, "tokens_in": 290, "tokens_out": 85, "tool_calls": 1, "cost_usd": 0.002},
        {"step": 4, "timestamp_ms": 4600, "tokens_in": 305, "tokens_out": 92, "tool_calls": 1, "cost_usd": 0.002},
    ]
    runaway = steady + [
        {"step": 5, "timestamp_ms": 4800, "tokens_in": 4800, "tokens_out": 1500, "tool_calls": 9, "cost_usd": 0.045},
    ]
    return [
        {"label": "steady_session", "events": steady},
        {"label": "runaway_spike_session", "events": runaway},
    ]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="agent-cost-anomaly-zscore-watch", description="Detect token burn & tool-velocity anomalies with robust z-scores.")
    parser.add_argument("--demo", action="store_true", help="Run built-in steady vs runaway telemetry stream demos")
    parser.add_argument("--input", type=str, help="Path to JSON {events: [...], config?: {...}}")
    parser.add_argument("--max-cost", type=float, default=1.0, help="Session USD budget cap")
    args = parser.parse_args(argv)

    if args.demo:
        cfg = WatchConfig(max_session_cost_usd=args.max_cost)
        out = []
        for case in _demo_cases():
            rep = evaluate_telemetry_stream(events_from_dicts(case["events"]), config=cfg)
            out.append({"case": case["label"], "report": rep.to_dict()})
        print(json.dumps({"demo": True, "results": out}, indent=2))
        return 0

    if not args.input:
        parser.error("Provide --input <file.json> or --demo")

    try:
        data = json.loads(Path(args.input).read_text(encoding="utf-8"))
        cfg_raw = dict(data.get("config") or {})
        cfg_raw.setdefault("max_session_cost_usd", args.max_cost)
        cfg = WatchConfig(**cfg_raw)
        rep = evaluate_telemetry_stream(events_from_dicts(data["events"]), config=cfg)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError, WatchError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(rep.to_dict(), indent=2))
    return 0 if not rep.breaker_tripped else 1


if __name__ == "__main__":
    raise SystemExit(main())
