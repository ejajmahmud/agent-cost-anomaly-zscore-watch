# Agent Cost Anomaly Z-Score Watch ⚡

<p align="center">
  <img src="assets/architecture.svg" alt="Agent Cost Anomaly Z-Score Watch Architecture" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ejajmahmud/agent-cost-anomaly-zscore-watch/releases"><img src="https://img.shields.io/github/v/release/ejajmahmud/agent-cost-anomaly-zscore-watch?color=blue&label=version" alt="GitHub release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.9+-3776AB.svg?style=flat&logo=python&logoColor=white" alt="Python 3.9+"></a>
  <a href="https://github.com/ejajmahmud/agent-cost-anomaly-zscore-watch/actions"><img src="https://img.shields.io/badge/tests-passing-brightgreen.svg" alt="Tests"></a>
</p>

**Agent Cost Anomaly Z-Score Watch** is a production-ready developer tool and connector: Monitors agent token burn and tool-call velocity streams using rolling median/MAD robust z-scores and step-delta spikes for circuit breaking.

---

## 🚀 Problem Statement

Standard mean/stddev alerts get skewed by outliers or stay silent on runaway loops; agents need robust median/MAD z-scores, tool-velocity surge guards, and step-delta circuit breakers.

---

## ⚡ Architecture Flow

```mermaid
flowchart LR
    Stream["Step Telemetry Events"] --> Win["Rolling Baseline Window"]
    Win --> MAD["Median & Scaled MAD Estimator"]
    MAD --> Z["Robust Z-Score & Step-Delta Check"]
    Stream --> Vel["Tool-Call Velocity & Budget Check"]
    Z --> Breaker{"Circuit Breaker Policy"}
    Vel --> Breaker
    Breaker -- "Normal" --> OK["OK"]
    Breaker -- "Spike" --> Trip["THROTTLE / TRIP_BREAKER"]
```

---

## 📊 Performance Benchmarks

| Metric | Static Total Cap | Mean/Stddev Z-Score | Median/MAD Z-Score Watch | Improvement |
|---|---|---|---|---|
| Outlier Resistance | Fires too late | Single spike inflates stddev | Breakdown point up to 50% | **Immune to window masking** |
| Zero-Variance Baseline | N/A | Divides by zero (`NaN`) | Safe epsilon scale fallback | **Zero NaN crashes** |
| Runaway Tool Storm | Waits for token limit | Blind to call frequency | Tool-velocity & delta gates | **Early loop interruption** |

---

## 🛠️ Installation & Quickstart

```bash
pip install agent_cost_anomaly_zscore_watch
```

### Python API

```python
from agent_cost_anomaly_zscore_watch import TelemetryEvent, WatchConfig, evaluate_telemetry_stream

events = [
    TelemetryEvent(1, 1000, tokens_in=300, tokens_out=100, tool_calls=1, cost_usd=0.002),
    TelemetryEvent(2, 2000, tokens_in=310, tokens_out=105, tool_calls=1, cost_usd=0.002),
    TelemetryEvent(3, 3000, tokens_in=295, tokens_out=95, tool_calls=1, cost_usd=0.002),
    TelemetryEvent(4, 3200, tokens_in=4500, tokens_out=1800, tool_calls=12, cost_usd=0.045),
]
report = evaluate_telemetry_stream(events, WatchConfig())
print(report.final_action, report.tripped_at_step, report.alerts[-1].triggers)
```

### CLI Usage

```bash
agent-cost-anomaly-zscore-watch --help
```

---

## 📄 License

MIT License © 2026 Ejaj Mahmud
