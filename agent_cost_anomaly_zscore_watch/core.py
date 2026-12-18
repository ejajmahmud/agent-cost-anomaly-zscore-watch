"""Core rolling median/MAD robust z-score, step-delta, and velocity circuit breaker."""
import statistics
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple


class WatchError(ValueError):
    """Raised when telemetry stream or watch configuration is invalid."""


MAD_CONSISTENCY_CONSTANT = 1.4826


@dataclass(frozen=True)
class WatchConfig:
    """Configuration for rolling window robust z-scores and circuit breaker limits."""

    window_size: int = 8
    min_baseline_points: int = 3
    z_throttle_threshold: float = 3.5
    z_trip_threshold: float = 6.0
    step_delta_ratio_threshold: float = 4.0
    min_step_delta_tokens: int = 500
    max_tool_calls_per_sec: float = 5.0
    max_session_cost_usd: float = 1.0
    min_mad_scale_tokens: float = 25.0

    def __post_init__(self) -> None:
        if self.window_size < 2 or self.min_baseline_points < 2:
            raise WatchError("window_size and min_baseline_points must be >= 2")
        if self.z_trip_threshold < self.z_throttle_threshold:
            raise WatchError("z_trip_threshold must be >= z_throttle_threshold")


@dataclass(frozen=True)
class TelemetryEvent:
    """Single step telemetry sample from an active agent session."""

    step: int
    timestamp_ms: int
    tokens_in: int = 0
    tokens_out: int = 0
    tool_calls: int = 0
    cost_usd: float = 0.0

    @property
    def total_tokens(self) -> int:
        return max(0, self.tokens_in) + max(0, self.tokens_out)


@dataclass(frozen=True)
class StepAlert:
    """Anomaly evaluation record for a single telemetry step."""

    step: int
    action: str
    total_tokens: int
    cumulative_cost_usd: float
    robust_z_tokens: float
    step_delta_ratio: float
    tool_calls_per_sec: float
    triggers: Tuple[str, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step": self.step,
            "action": self.action,
            "total_tokens": self.total_tokens,
            "cumulative_cost_usd": self.cumulative_cost_usd,
            "robust_z_tokens": self.robust_z_tokens,
            "step_delta_ratio": self.step_delta_ratio,
            "tool_calls_per_sec": self.tool_calls_per_sec,
            "triggers": list(self.triggers),
        }


@dataclass(frozen=True)
class WatchReport:
    """Session-level cost and velocity observability report."""

    final_action: str
    breaker_tripped: bool
    tripped_at_step: Optional[int]
    total_steps: int
    total_tokens: int
    total_cost_usd: float
    peak_robust_z: float
    alerts: Tuple[StepAlert, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "final_action": self.final_action,
            "breaker_tripped": self.breaker_tripped,
            "tripped_at_step": self.tripped_at_step,
            "total_steps": self.total_steps,
            "total_tokens": self.total_tokens,
            "total_cost_usd": self.total_cost_usd,
            "peak_robust_z": self.peak_robust_z,
            "alerts": [a.to_dict() for a in self.alerts],
        }


def compute_median_mad(values: Sequence[float]) -> Tuple[float, float]:
    """Return (median, unscaled_mad) for a non-empty numeric sequence."""
    if not values:
        raise WatchError("values cannot be empty")
    med = float(statistics.median(values))
    devs = [abs(float(v) - med) for v in values]
    mad = float(statistics.median(devs))
    return med, mad


def robust_z_score(value: float, baseline: Sequence[float], min_scale: float = 1.0) -> float:
    """Compute modified z-score using median and scaled MAD with zero-MAD floor."""
    med, mad = compute_median_mad(baseline)
    scale = max(MAD_CONSISTENCY_CONSTANT * mad, float(min_scale))
    return round((float(value) - med) / scale, 4)


def events_from_dicts(raw: Sequence[Dict[str, Any]]) -> List[TelemetryEvent]:
    """Parse JSON dicts into TelemetryEvent objects."""
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise WatchError("events must be a sequence")
    out: List[TelemetryEvent] = []
    for idx, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise WatchError(f"event at index {idx - 1} must be a dict")
        out.append(
            TelemetryEvent(
                step=int(item.get("step", idx)),
                timestamp_ms=int(item.get("timestamp_ms", idx * 1000)),
                tokens_in=int(item.get("tokens_in", 0)),
                tokens_out=int(item.get("tokens_out", 0)),
                tool_calls=int(item.get("tool_calls", 0)),
                cost_usd=float(item.get("cost_usd", 0.0)),
            )
        )
    return out


def evaluate_telemetry_stream(
    events: Sequence[TelemetryEvent],
    config: Optional[WatchConfig] = None,
) -> WatchReport:
    """Stream telemetry events through rolling median/MAD, step-delta, velocity, and budget gates."""
    cfg = config or WatchConfig()
    ev_list = list(events)
    if not ev_list:
        return WatchReport(
            final_action="OK",
            breaker_tripped=False,
            tripped_at_step=None,
            total_steps=0,
            total_tokens=0,
            total_cost_usd=0.0,
            peak_robust_z=0.0,
            alerts=(),
        )

    history_tokens: List[float] = []
    alerts: List[StepAlert] = []
    cum_cost = 0.0
    cum_tokens = 0
    tripped_step: Optional[int] = None
    final_action = "OK"
    peak_z = 0.0

    for idx, ev in enumerate(ev_list):
        tok = ev.total_tokens
        cum_tokens += tok
        cum_cost = round(cum_cost + max(0.0, ev.cost_usd), 8)
        triggers: List[str] = []

        rz = 0.0
        if len(history_tokens) >= cfg.min_baseline_points:
            window = history_tokens[-cfg.window_size :]
            rz = robust_z_score(tok, window, min_scale=cfg.min_mad_scale_tokens)
            peak_z = max(peak_z, rz)
            if rz >= cfg.z_trip_threshold:
                triggers.append("ROBUST_ZSCORE_TRIP")
            elif rz >= cfg.z_throttle_threshold:
                triggers.append("ROBUST_ZSCORE_THROTTLE")

        delta_ratio = 1.0
        if idx > 0:
            prev_tok = max(1, ev_list[idx - 1].total_tokens)
            delta = tok - ev_list[idx - 1].total_tokens
            delta_ratio = round(tok / float(prev_tok), 3)
            if delta >= cfg.min_step_delta_tokens and delta_ratio >= cfg.step_delta_ratio_threshold:
                triggers.append("STEP_DELTA_SPIKE")

        rate = 0.0
        if idx > 0:
            dt_ms = max(100, ev.timestamp_ms - ev_list[idx - 1].timestamp_ms)
            rate = round(ev.tool_calls / (dt_ms / 1000.0), 3)
            if rate > cfg.max_tool_calls_per_sec:
                triggers.append("TOOL_VELOCITY_SURGE")

        if cum_cost > cfg.max_session_cost_usd:
            triggers.append("BUDGET_CAP_EXCEEDED")

        if any(t in ("ROBUST_ZSCORE_TRIP", "TOOL_VELOCITY_SURGE", "BUDGET_CAP_EXCEEDED") for t in triggers):
            action = "TRIP_BREAKER"
        elif len(triggers) >= 2:
            action = "TRIP_BREAKER"
        elif triggers:
            action = "THROTTLE"
        else:
            action = "OK"

        if action == "TRIP_BREAKER" and tripped_step is None:
            tripped_step = ev.step
        if action == "TRIP_BREAKER":
            final_action = "TRIP_BREAKER"
        elif action == "THROTTLE" and final_action == "OK":
            final_action = "THROTTLE"

        alerts.append(
            StepAlert(
                step=ev.step,
                action=action,
                total_tokens=tok,
                cumulative_cost_usd=cum_cost,
                robust_z_tokens=rz,
                step_delta_ratio=delta_ratio,
                tool_calls_per_sec=rate,
                triggers=tuple(triggers),
            )
        )
        # Keep baseline clean if step already tripped so anomaly does not poison future median
        if action == "OK":
            history_tokens.append(float(tok))

    return WatchReport(
        final_action=final_action,
        breaker_tripped=(tripped_step is not None),
        tripped_at_step=tripped_step,
        total_steps=len(ev_list),
        total_tokens=cum_tokens,
        total_cost_usd=cum_cost,
        peak_robust_z=round(peak_z, 4),
        alerts=tuple(alerts),
    )
