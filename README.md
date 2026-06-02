# Bus Charging Scheduler

Electric bus charging scheduler for the **Bengaluru → Kochi** route (540 km). Buses
with 240 km range must charge at intermediate stations. The system picks which
stations each bus stops at and when, scoring plans by wait time, operator
contention, and network congestion.

## Quick Start

```bash
pip install -r requirements.txt
streamlit run app.py
```

Open the URL shown in the terminal (typically `http://localhost:8501`).

### Run Tests

```bash
pytest
```

## Project Layout

```
├── app.py                    # Streamlit UI (entry point)
├── core/                     # Route definitions, constants
├── models/                   # Data classes (Bus, Charger, Route, Scenario, Reservation)
├── planner/                  # PlannerStrategy — station-level plan enumeration
├── reservation/              # ReservationStrategy — charger slot allocation
├── scoring/                  # ScoringStrategy — plan evaluation
├── scheduler/                # Scheduler — orchestrator
├── utils/                    # JSON loader, time helpers
├── data/                     # Scenario JSON files
├── tests/                    # pytest test suite
└── docs/                     # Architecture docs
```

## How to Change a Weight

Weights control how the scheduler trades off competing objectives. They live in
each scenario's JSON under `"weights"`:

```json
{
  "weights": {
    "individual": 1.5,
    "operator": 2.0,
    "overall": 1.0
  }
}
```

| Key | Controls | Effect of Increasing |
|-----|----------|---------------------|
| `individual` | Total wait time per bus | Minimizes individual delays |
| `operator` | Same-operator contention at stations | Spreads buses from same operator across stations |
| `overall` | Station congestion/utilization | Balances load across the network |

Edit any scenario JSON in `data/` and re-run — no code changes needed.

## How to Add a New Rule

Rules are scoring components computed in the scheduler and evaluated by the
scorer. To add one (e.g. a "peak hour penalty"):

### 1. Define the weight in your scenario JSON

```json
{
  "weights": {
    "individual": 1.0,
    "operator": 1.0,
    "overall": 1.0,
    "peak_hour": 0.5
  }
}
```

### 2. Compute the penalty in the scheduler

Edit `scheduler/scheduler.py` — compute the new penalty and pass it to the
scorer. The existing `score()` call accepts `**kwargs`, so no interface change
is needed:

```python
# In schedule_bus(), after computing total_wait / operator / network:
peak_penalty = self._compute_peak_penalty(timeline)

score = self.scorer.score(
    total_wait, operator_penalty, network_penalty,
    peak_penalty=peak_penalty,       # passes through **kwargs
)
```

### 3. (Optional) Read the weight from the scorer

The `WeightedScore` constructor stores unknown keys in `self.weights`, so
`peak_hour` is automatically available:

```python
# scoring/weighted_score.py
def score(self, wait_minutes, operator_penalty, network_penalty, **kwargs):
    peak_penalty = kwargs.get("peak_penalty", 0)
    peak_weight = self.weights.get("peak_hour", 1.0)
    return (
        self.weights["individual"] * wait_minutes
        + self.weights["operator"] * operator_penalty
        + self.weights["overall"] * network_penalty
        + peak_weight * peak_penalty
    )
```

The `ScoringStrategy.score()` signature already includes `**kwargs`, so any
strategy can accept arbitrary named penalties without interface changes.
