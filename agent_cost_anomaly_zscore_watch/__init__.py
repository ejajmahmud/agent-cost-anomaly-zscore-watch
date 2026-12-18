"""Agent Cost Anomaly Z-Score Watch: rolling median/MAD robust z-score circuit breaker."""
from .core import (
    StepAlert,
    TelemetryEvent,
    WatchConfig,
    WatchError,
    WatchReport,
    compute_median_mad,
    evaluate_telemetry_stream,
    events_from_dicts,
    robust_z_score,
)

__version__ = "0.1.0"
__all__ = [
    "StepAlert",
    "TelemetryEvent",
    "WatchConfig",
    "WatchError",
    "WatchReport",
    "compute_median_mad",
    "evaluate_telemetry_stream",
    "events_from_dicts",
    "robust_z_score",
]
