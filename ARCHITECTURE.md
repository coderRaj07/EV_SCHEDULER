# Architecture

> **For a detailed codebase walkthrough with dry runs for all 5 scenarios,
> see [`docs/ARCHITECTURE_OVERVIEW.md`](docs/ARCHITECTURE_OVERVIEW.md).**
>
> **For the design journey — how the architecture was derived from state,
> decisions, and boundaries — see
> [`docs/THOUGHT_PROCESS.md`](docs/THOUGHT_PROCESS.md).**

## Framework / Approach

The scheduler uses the **Strategy pattern** with constructor injection across
four independently varying axes:

| Axis | Abstract Class | Responsibility |
|------|---------------|----------------|
| Planner | `PlannerStrategy` | Generates station-level charging plans |
| Scorer | `ScoringStrategy` | Evaluates plan quality (lower score = better) |
| Reservation | `ReservationStrategy` | Allocates concrete charger time slots |
| Charging Policy | `ChargingPolicy` | Models energy/range behavior |

### Why the Strategy pattern fits this problem

1. **Independent variation.** Each axis can change without affecting the others:
   swapping `SingleChargerStrategy` for `MultiChargerStrategy` does not touch
   the planner, scorer, or scheduler. Adding `PartialRechargePolicy` does not
   touch the reservation logic.

2. **Configuration-driven common cases.** Station counts, charge durations,
   battery ranges, and weights are all driven by JSON — no code changes needed
   for the most frequent modifications.

3. **Testability in isolation.** Each strategy is tested independently
   (`test_scheduler.py` has separate test classes for Planner, SingleCharger,
   MultiCharger, Scoring, etc.) and also in integration.

4. **Extensibility via new strategies.** Adding OR-Tools global optimization
   means writing a new `PlannerStrategy` — the scheduler interface stays the
   same. Adding a new scoring factor means a new `ScoringStrategy` or extending
   `WeightedScore`.

### Why local greedy instead of OR-Tools / global optimization

- **Scenario sizes don't justify global solving.** 10–20 buses, ≤4 stations,
  ≤15 plans per bus → milliseconds. OR-Tools model setup alone would take
  longer than the entire greedy run.

- **Fixed departure times make this sequential allocation, not NP-hard
  scheduling.** Buses are not reorderable — each new bus slots into existing
  charger queues. The coupling between buses is FIFO wait time, not a
  combinatorial ordering problem.

- **Greedy mirrors real dispatch logic.** A human scheduler does the same:
  first bus gets first pick. If earlier choices penalize later buses, the
  scoring weights need tuning, not the solver.

- **Reproducible and debuggable.** Same input → same output. No solver
  nondeterminism. Each bus's decision is traceable through ≤15 plan
  evaluations against a deterministic reservation state.

- **Architecture ready for OR-Tools upgrade.** The `PlannerStrategy`
  interface already isolates plan generation. A future `GlobalPlanner` would
  plug in via `schedule_all_buses()` (`scheduler.py:95`) — reservation,
  scoring, and energy modeling stay untouched.

### MultiChargerStrategy doubles as a single-charger strategy

- **Native single-charger support.** `_get_earliest_charger()` iterates
  whatever chargers exist at a station — with one charger it trivially selects
  that one. No special casing needed.

- **Identical storage format.** Both strategies use charger_id-keyed queues
  (e.g., `schedule["CH-A"] = [...]`). Storage is unified.

- **Strict superset.** MultiChargerStrategy works everywhere regardless of
  charger count. SingleChargerStrategy exists only because it is simpler to
  read for the common single-charger case.

---

## Data Structure Design

### Charger-level schedule (primary data structure)

```python
# Each strategy owns a schedule dict:
schedule: dict[str, list[tuple]] = {
    "CH-A":  [(1000, 1025, "bus-01", "kpn",  "CH-A",  "A"),
              (1025, 1050, "bus-04", "kpn",  "CH-A",  "A")],
    "CH-B1": [(1020, 1040, "bus-01", "kpn",  "CH-B1", "B")],
    "CH-B2": [(1005, 1045, "bus-02", "freshbus", "CH-B2", "B")],
}
```

**Keyed by `charger_id`**, not by station. This unifies single-charger and
multi-charger storage — both strategies use the same format. Queue entries are
tuples of `(start_minutes, end_minutes, bus_id, operator, charger_id, station_id)`.

### BusState (energy abstraction)

```python
@dataclass
class BusState:
    remaining_range_km: float     # How far the bus can go without charging
    distance_since_charge: float  # Distance since last charge
    bus_range_km: float           # Maximum range on full charge
```

Abstracts bus energy so `ChargingPolicy` can operate without knowing about the
`Bus` dataclass. Future SOC-aware charging can add fields like `current_soc`
or `battery_capacity_kwh` without changing policy signatures.

### ChargingProfile (station-level charging abstraction)

```python
@dataclass
class ChargingProfile:
    energy_restored_fraction: float  # 1.0 = full, 0.5 = half, 0.0 = none
    can_charge: bool                 # Whether this station can charge
```

The planner operates at the station level and never sees individual chargers.
It validates plans via `ChargingPolicy.can_reach(BusState, distance, ChargingProfile)`.
The reservation strategy later resolves the actual charger.

### Reservation (factory-enforced invariant)

```python
@dataclass
class Reservation:
    bus_id: str
    charger_id: str        # Primary key
    station_id: str        # Derived from charger_id, cached for display
    arrival_time: int
    start_time: int
    end_time: int
    wait_minutes: int
```

Created exclusively through `Reservation.create(charger_id=...)`, which derives
`station_id` from the charger ID convention (`"CH-B1"` → `"B"`). This makes it
impossible to create a reservation with inconsistent charger/station state.

### Scenario / Weights

```python
@dataclass
class Scenario:
    name: str
    route_id: str
    buses: list[Bus]
    chargers: list[Charger]
    weights: dict  # {"individual": 1.0, "operator": 1.0, "overall": 1.0}
```

Weights are stored as a dict for extensibility — new keys can be added without
changing the data class.

---

## Anticipated Future Changes (and How the Design Handles Them)

| Change | Code Change Required | How the Design Handles It |
|--------|---------------------|---------------------------|
| **Multi-charger stations** | Swap strategy in `app.py` (one import line) | `MultiChargerStrategy` uses same `reserve()` interface; planner never knows about chargers |
| **Different charge durations per charger** | Config only (`charge_minutes` per charger in JSON) | Strategy resolves duration from selected charger's config — scheduler never sees it |
| **Partial charging (SOC-aware)** | Swap `ChargingPolicy` to `PartialRechargePolicy` | Planner validates via `can_reach(BusState, dist, ChargingProfile)` — policy swap is the only change |
| **New stations / routes** | Config only (JSON + route registry entry) | Planner generates combinations for N stations — no code change |
| **Different battery ranges per bus** | Config only (`range_km` per bus in JSON) | `Bus.range_km` is per-instance; planner reads it via `BusState` |
| **New operators** | Config only (add bus JSON with new operator name) | Operator is just a string — no lookups or registries |
| **Global optimization (OR-Tools)** | New `PlannerStrategy` implementation | Same `generate_plans()` contract; scheduler interface unchanged |
| **Custom scoring factor** | New `ScoringStrategy` or extend `WeightedScore` | `score()` accepts `**kwargs`; scheduler computes penalty and passes it through |
| **Station outage / removal** | Config only (remove station from scenario JSON) | Planner only considers stations in the route config |
| **Time-of-day pricing** | New `ScoringStrategy` | Compute time-based penalty in scheduler, pass via `**kwargs` to `score()` |
| **Charger speed tiers (50kW/150kW)** | Config only (add `power_kw` to Charger model) | Strategy uses power to compute effective duration; scheduler unchanged |
| **Bidirectional charging (V2G)** | New `ChargingPolicy` | Energy modeling changes; planner/reservation interfaces unchanged |

---

## How to Change a Weight

Weights are in the `"weights"` object of each scenario JSON file:

```json
{
  "weights": {
    "individual": 1.0,
    "operator": 2.0,
    "overall": 1.0
  }
}
```

Edit the file and re-run the app. The `WeightedScore` constructor reads them:

```python
# scoring/weighted_score.py
class WeightedScore(ScoringStrategy):
    def __init__(self, weights: dict):
        self.weights = {
            "individual": weights.get("individual", 1.0),
            "operator": weights.get("operator", 1.0),
            "overall": weights.get("overall", 1.0),
        }

    def score(self, wait_minutes, operator_penalty, network_penalty, **kwargs):
        return (
            self.weights["individual"] * wait_minutes
            + self.weights["operator"] * operator_penalty
            + self.weights["overall"] * network_penalty
        )
```

To add a new weight (e.g., `"peak_hour": 0.5`), add the key to the JSON and
read it in `__init__` — no other changes needed.

---

## How to Add a New Rule

A "rule" is a scoring factor — a penalty term that influences plan selection.
Here is a complete example adding a **peak-hour penalty** that disincentivizes
charging between 18:00 and 22:00.

### 1. Add the weight to the scenario JSON

```json
{
  "weights": {
    "individual": 1.0,
    "operator": 1.0,
    "overall": 1.0,
    "peak_hour": 2.0
  }
}
```

### 2. Compute the penalty in the scheduler

Edit `scheduler/scheduler.py` to compute a new penalty per bus:

```python
# In Scheduler class, add this method:
def _compute_peak_penalty(self, timeline):
    """Count charging minutes during peak hours (18:00-22:00)."""
    peak_start = 18 * 60   # 1080 minutes
    peak_end = 22 * 60     # 1320 minutes
    peak_minutes = 0
    for entry in timeline:
        if entry["event"] == "charge":
            charge_start = entry["_start_minutes"]
            charge_end = entry["_end_minutes"]
            overlap_start = max(charge_start, peak_start)
            overlap_end = min(charge_end, peak_end)
            if overlap_end > overlap_start:
                peak_minutes += overlap_end - overlap_start
    return peak_minutes
```

Pass it to the scorer in `schedule_bus()`:

```python
# Inside schedule_bus(), before scoring:
peak_penalty = self._compute_peak_penalty(timeline)

score = self.scorer.score(
    total_wait, operator_penalty, network_penalty,
    peak_penalty=peak_penalty,       # forwarded via **kwargs
)
```

### 3. Apply the weight in the scorer

Edit `scoring/weighted_score.py`:

```python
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

No interface changes needed — `score()` already accepts `**kwargs`, and the
scheduler `_compute_*_penalty` methods are private to the class.

**Alternative: implement a completely new `ScoringStrategy`**

If the new rule fundamentally changes how scoring works, write a new class:

```python
class PeakAwareScore(ScoringStrategy):
    def __init__(self, weights: dict):
        self.weights = weights

    def score(self, wait_minutes, operator_penalty, network_penalty, **kwargs):
        peak = kwargs.get("peak_penalty", 0) * self.weights.get("peak_hour", 1.0)
        return (
            self.weights["individual"] * wait_minutes
            + self.weights["operator"] * operator_penalty
            + self.weights["overall"] * network_penalty
            + peak
        )
```

Swap it in `app.py`:

```python
scheduler = Scheduler(
    planner=DFSPlanner(),
    scorer=PeakAwareScore(scenario.weights),
    reservation_strategy=reservation,
    chargers=scenario.chargers,
)
```

---

## Assumptions

### Route and distance assumptions
- All forward-direction buses travel the same route (Bengaluru → Kochi, 540 km)
- Reverse-direction buses travel the same segments in reverse order
- Route distances are fixed and known ahead of time
- Segments are contiguous (no gaps or overlaps between stations)
- Speed is constant at 60 km/h across the entire route for all buses

### Battery and charging assumptions
- Full recharge at every charging stop (unless `PartialRechargePolicy` is swapped in)
- Charging takes exactly `charge_minutes` regardless of battery state of charge
- No energy recovery from regenerative braking
- Default battery range is 240 km (per-bus override in JSON is supported)
- Battery capacity is homogeneous across buses (unless overridden per bus)

### Scheduling assumptions
- Scheduling is sequential greedy per bus — buses are scheduled one at a time
  and earlier buses' reservations are locked when later buses are planned
- Bus departure times are fixed inputs (not decision variables)
- All buses depart on the same calendar day
- Time is measured in minutes since midnight Day 0 (display values can exceed
  24:00 to represent midnight crossing)
- Chargers have no downtime — always available when not occupied
- No preemption: once a charging slot starts, it runs to completion
- Buses cannot skip stations in their plan (travel is strictly monotonic)

### Scoring assumptions
- Lower scores are better (minimization)
- Three independent penalty components are sufficient for current scenarios
- Operator penalty counts same-operator overlaps at the same station
- Network penalty uses charger utilization as a proxy for congestion
- Weights are linear multipliers (not exponential or logarithmic)

### Data assumptions
- Each scenario has exactly one route (specified by `route_id`)
- Charger IDs follow the convention `CH-{STATION_ID}[N]` (e.g., `CH-A`, `CH-B1`)
- JSON files are the single source of truth for scenario configuration
- All required scenario fields (buses, chargers) are present in the JSON

### Future-proofing assumptions
- New planner strategies will implement the same `generate_plans()` interface
- New scoring strategies will implement the same `score()` interface with
  `**kwargs` for extensibility
- New reservation strategies will implement the same `reserve()` interface
- New charging policies will use `BusState` and `ChargingProfile` abstractions
- The strategy pattern is flexible enough for all anticipated extensions
  (multi-charger, partial charge, global optimization, time-based pricing)
