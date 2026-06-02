# Bus Charging Scheduler — Architecture

## What It Is

This is an **Electric Bus Charging Scheduler** — a simulation/optimization tool for scheduling charging stops on the **Bengaluru → Kochi** intercity route (540 km). Since buses have only 240 km range, they **must charge** at intermediate stations (A, B, C, D). The system decides **which stations** each bus stops at and **when** to minimize wait times, operator contention, and network congestion.

---

## PART 1: FINAL ARCHITECTURE

### Ownership Boundaries (Hardened)

```
BusState             → abstract energy state (remaining_range, bus_range)
ChargingProfile      → abstract station-level charging (energy_fraction, can_charge)
ChargingPolicy       → energy modeling: can_reach(BusState, dist, ChargingProfile)
│                       operates on abstractions only
│
DFSPlanner           → station combinations only (no charger knowledge)
│                       validates via ChargingPolicy ∘ BusState ∘ ChargingProfile
│
Scheduler            → orchestrates only (delegates everything to strategies)
│
ReservationStrategy  → concrete charger selection + charge duration
│                       operates on actual Charger objects
│
Charger              → configuration data (id, station_id, charge_minutes)
Reservation          → created via factory (impossible invalid state)
```

### Key Decoupling Achievements

```
Planner knows:              stations, ChargingPolicy, BusState, ChargingProfile
Planner does NOT know:      charger IDs, charge_minutes, charger counts per station

ReservationStrategy knows:  Charger objects, queue state, charge_minutes configs
ReservationStrategy does NOT:  BusState, energy modeling, planning decisions

Scheduler knows:            Route, Bus, strategy references
Scheduler does NOT know:    charger selection, charge duration, energy validation
```

### 1A. Project Layout

```
bus_scheduler/
├── app.py                          # Streamlit UI
├── core/
│   ├── constants.py                # Defaults
│   └── routes.py                   # Route definitions
├── models/
│   ├── bus.py                      # @dataclass Bus
│   ├── charger.py                  # @dataclass Charger + utilities
│   ├── reservation.py              # @dataclass Reservation (factory: create())
│   ├── route.py                    # @dataclass Route, Segment, Direction
│   └── scenario.py                 # @dataclass Scenario
├── planner/
│   ├── base.py                     # ABC: PlannerStrategy
│   ├── charging_policy.py          # BusState, ChargingProfile, FullRechargePolicy, PartialRechargePolicy
│   └── dfs_planner.py              # Station-level planner (no charger knowledge)
├── reservation/
│   ├── base.py                     # ABC: ReservationStrategy (minimal: station, arrival, bus, operator)
│   ├── single_charger.py           # Charger selection: 1:1 station→charger
│   └── multi_charger.py            # Charger selection: earliest-available
├── scoring/
│   ├── base.py                     # ABC: ScoringStrategy
│   └── weighted_score.py           # Independent penalties
├── scheduler/
│   └── scheduler.py                # Pure orchestrator (delegates to all strategies)
├── utils/
│   ├── loader.py                   # JSON → Scenario
│   └── time_utils.py               # Validated time conversion
├── tests/
│   ├── test_time_utils.py          # 10 tests
│   ├── test_charger.py             # 10 tests
│   └── test_scheduler.py           # 34 tests (BusState, ChargingProfile, full integration)
├── data/
│   ├── scenario1.json – scenario5.json
│   ├── scenario_curveball.json
│   └── scenario_handed_on_spot.json
└── docs/
    └── ARCHITECTURE_OVERVIEW.md
```

### 1B. The Strategy Pattern (4 Pluggable Axes, Decoupled)

```
Scheduler (orchestrates only)
  ├── planner:          PlannerStrategy         ← DFSPlanner(charging_policy=...)
  │                                               operates at station level
  ├── scorer:           ScoringStrategy         ← WeightedScore
  ├── reservation:      ReservationStrategy     ← SingleChargerStrategy
  │                                               or MultiChargerStrategy
  │                                               owns concrete charger selection
  └── charging_policy:  ChargingPolicy          ← FullRechargePolicy
                                                  or PartialRechargePolicy
                                                  operates via BusState + ChargingProfile
```

### 1C. Change Request Mapping

| Change Request             | Code Change                       | Why It Works                     |
|----------------------------|-----------------------------------|----------------------------------|
| Add Station E              | Config only                      | Planner handles N stations       |
| Add Route                  | Config only                      | Route registry                   |
| Change Battery Range       | Config only                      | Bus.range_km in JSON             |
| Change Charging Time       | Config only                      | Per-Charger in JSON              |
| Switch to Multi-Charger    | Swap ReservationStrategy         | Same reserve() interface         |
| Enable Partial Charging    | Swap ChargingPolicy              | Planner uses can_reach/profile   |
| Different Durations/Charger| Config + strategy handles it     | Strategy resolves from config    |
| 1000+ Buses (OR-Tools)     | New PlannerStrategy              | Same plan generation contract    |
| Custom Scoring             | New ScoringStrategy              | Same score() contract            |
| Station Outage             | Config only                      | Remove station from JSON         |

---

## PART 2: CORE MODEL ABSTRACTIONS

### BusState (`planner/charging_policy.py`)

```python
@dataclass
class BusState:
    remaining_range_km: float      # How far the bus can go without charging
    distance_since_charge: float   # Distance traveled since last charging stop
    bus_range_km: float            # Maximum range on a full charge (constant)
```

**Purpose:** Abstract the bus's energy state so ChargingPolicy can make decisions without knowing about the Bus dataclass. Supports future SOC-aware charging (adding `current_soc: float`, `battery_capacity_kwh: float`).

### ChargingProfile (`planner/charging_policy.py`)

```python
@dataclass
class ChargingProfile:
    energy_restored_fraction: float  # 1.0 = full, 0.5 = half, 0.0 = none
    can_charge: bool                 # Whether this station has charging capability

    @staticmethod
    def full_recharge() -> "ChargingProfile"
    @staticmethod
    def partial(fraction: float) -> "ChargingProfile"
    @staticmethod
    def no_charging() -> "ChargingProfile"
```

**Purpose:** Station-level abstraction. The Planner operates at the station level — it asks "can this station recharge the bus enough?" not "which charger at this station should the bus use?" The ReservationStrategy handles the latter.

**Design rationale:** `energy_restored_fraction` was chosen over raw kW/kWh because:
- Fraction generalizes across battery sizes
- Fraction is station-level (abstracts away individual charger differences)
- Future: `profile = ChargingProfile.partial(min(1.0, charge_kwh / battery_capacity))`

### Reservation (`models/reservation.py`)

```python
@dataclass
class Reservation:
    bus_id: str
    charger_id: str               # Primary key
    station_id: str               # Derived from charger_id (cached for performance)
    arrival_time: int
    start_time: int
    end_time: int
    wait_minutes: int

    @staticmethod
    def create(bus_id, charger_id, ...) -> "Reservation":
        """Factory method. station_id derived from charger_id.
           Impossible to create invalid state."""
        station_id = derive_station_id(charger_id)  # "CH-B1" → "B"
        ...
```

**Factory method:** `Reservation.create(charger_id="CH-B1")` → `station_id="B"`. Invariant enforced at creation time — no runtime validation needed.

---

## PART 3: COMPONENT FLOW

### Planner Flow (Station-Level, No Charger Knowledge)

```
DFSPlanner.generate_plans(route, bus):
  for each station combination:
    bus_state = BusState(full_range, 0, bus.range_km)
    for each station in combination:
      if not policy.can_reach(bus_state, leg_distance):
          return False                    # plan invalid
      bus_state = policy.travel(bus_state, leg_distance)
      profile = station_profile(policy, bus_state, distance_to_next)
      bus_state = policy.apply_charge(bus_state, profile)
    return policy.can_reach(bus_state, final_leg)
```

The Planner never sees:
- `Charger` objects
- `charge_minutes` values
- Whether a station has 1 charger or 10 chargers
- Which specific charger will be used

### Reservation Flow (Concrete Charger Selection)

```
Scheduler._simulate_journey():
  for each station in plan:
    charge_result = self.reservation.reserve(
        station_id=station,        # Scheduler provides only station
        arrival_time=arrival_time,
        bus_id=bus.id,
        operator=bus.operator,
    )
    # No charge_minutes, no charger_id passed
    # Strategy handles everything

SingleChargerStrategy.reserve(station_id, arrival_time, bus_id, operator):
    1. charger_id = resolve_charger(station_id)     # "A" → "CH-A"
    2. charge_minutes = get_charge_minutes("CH-A")  # 25
    3. start = FIFO_queue("CH-A", arrival_time)
    4. end = start + charge_minutes
    5. return {charger_id, charge_minutes, start, end, station_id}

MultiChargerStrategy.reserve(station_id, arrival_time, bus_id, operator):
    1. chargers = get_chargers("B")                 # ["CH-B1", "CH-B2"]
    2. charger_id = earliest_available(chargers)    # "CH-B2" ← 0 wait
    3. charge_minutes = get_charge_minutes("CH-B2") # 40 (different from CH-B1's 20)
    4. start = FIFO_queue("CH-B2", arrival_time)
    5. end = start + charge_minutes
    6. return {charger_id, charge_minutes, start, end, station_id}
```

### Scheduler Flow (Pure Orchestration)

```
Scheduler.schedule_bus(route, bus):
    1. plans = planner.generate_plans(route, bus)     # station-level
    2. for each plan:
         timeline = simulate_journey(...)               # delegates reserve()
         score = scorer.score(total_wait, op_penalty, network_penalty)
    3. commit best plan's reservations
```

---

## PART 4: FINAL ARCHITECTURE

```
Scheduler(planner, scorer, reservation, chargers, policy)
  └─ DFSPlanner(policy)._is_valid():
       BusState, ChargingProfile, can_reach()
       No charger knowledge
  └─ scheduler.schedule_bus():
       delegates reserve(station, arrival, bus, operator) only
       No charge_minutes anywhere

Both strategies: schedule = {"CH-A": [...], "CH-B1": [...], "CH-B2": [...]}
                 Uniform charger-keyed storage across both strategies

Reservation.create(charger_id)  → station_id derived automatically
                                 No invalid state possible

network_penalty = sum(utilization(s))
                 utilization = total_occupied / time_span
                 Independent of wait time. Formally documented.
```

---

## PART 5: EXAMPLE — Multi-Charger Station with Different Durations

### Configuration

```
Station B:
  CH-B1: charge_minutes = 20
  CH-B2: charge_minutes = 40
```

### Planner View (Station Level Only)

```
DFSPlanner validates: Can bus reach next stop after charging at "B"?
  → ChargingProfile.full_recharge()  (FullRechargePolicy always returns full)
  → can_reach(BusState, leg_distance, profile) → True/False
  → No charger IDs involved
```

### Reservation View (Concrete Charger Selection)

```
Bus-01 arrives at B, t=1000:
  _get_earliest_charger("B", 1000):
    CH-B1: queue empty → available at 1000
    CH-B2: queue empty → available at 1000
    Earliest: CH-B1
  → charger=CH-B1, charge_minutes=20, start=1000, end=1020

Bus-02 arrives at B, t=1005:
  _get_earliest_charger("B", 1005):
    CH-B1: queue=[(1000-1020)] → available at 1020
    CH-B2: queue empty         → available at 1005
    Earliest: CH-B2
  → charger=CH-B2, charge_minutes=40, start=1005, end=1045

Bus-03 arrives at B, t=1010:
  _get_earliest_charger("B", 1010):
    CH-B1: queue=[(1000-1020)] → available at 1020
    CH-B2: queue=[(1005-1045)] → available at 1045
    Earliest: CH-B1
  → charger=CH-B1, charge_minutes=20, start=1020, end=1040
```

### Storage State

```python
schedule = {
    "CH-B1": [(1000, 1020, "bus-01", "kpn", "CH-B1", "B"),
              (1020, 1040, "bus-03", "flixbus", "CH-B1", "B")],
    "CH-B2": [(1005, 1045, "bus-02", "freshbus", "CH-B2", "B")],
}
```

---

## PART 6: EXTENDING THE SYSTEM

### Multi-Charger Stations

```python
# Swap strategy, zero other changes:
from reservation.multi_charger import MultiChargerStrategy
reservation = MultiChargerStrategy(chargers=scenario.chargers)
```

No changes to Scheduler, Planner, Scorer, or models.

### Partial Charging

```python
from planner.charging_policy import PartialRechargePolicy
policy = PartialRechargePolicy(safety_margin_km=20)

planner = DFSPlanner(charging_policy=policy)
scheduler = Scheduler(
    planner=planner,
    scorer=WeightedScore(scenario.weights),
    reservation_strategy=reservation,
    chargers=scenario.chargers,
    charging_policy=policy,
)
```

Planner validates via `can_reach(BusState, distance, ChargingProfile.partial(fraction))`. No planner changes needed.

### Different Charging Durations Per Charger

Already supported. Set `charge_minutes` per Charger in JSON. The ReservationStrategy resolves duration from the selected charger's configuration. Scheduler never knows.

### OR-Tools Global Optimization

```python
# Proposed interface (same as current):
results = scheduler.schedule_all_buses(route, all_buses)

# Future OR-Tools implementation:
# Same interface, different internal planner
```

---

## PART 7: NETWORK PENALTY — DESIGN AND RATIONALE

### Formula

```python
network_penalty = sum(utilization(s)) for each visited station s

utilization(s) = total_occupied_minutes / time_span_minutes
  where total_occupied = sum(end - start) for all reservations at station s
  and time_span = max_end - min_start across all reservations at station s
```

### Rationale for `time_span` Denominator

- **Captures actual congestion period:** A station with 25 minutes of reservations across a 50-minute span has utilization = 0.5. The bus was actually busy half the time.
- **Scale-invariant:** 25 minutes across 50 minutes = 0.5, regardless of whether it's 25/50 or 250/500.
- **Comparable across stations:** A station that's busy 80% of the time is more congested than one busy 20% of the time.

### Alternatives Considered

| Alternative | Problem |
|-------------|---------|
| Planning horizon (e.g., 24h) | Too static — doesn't reflect actual busy periods |
| Queue length at arrival | Binary (queued or not) — loses congestion detail |
| Average wait per bus | Measures bus experience, not station load |
| Charger occupancy count | Integer — harder to compare across station sizes |

### Future Directions

- **Weighted charger occupancy:** Weight high-power chargers more heavily
- **Time-of-day factors:** Apply multipliers for peak vs off-peak
- **Reservation density:** Count reservations per time window
- **Quantum:** Use 15-minute or 30-minute windows instead of continuous span

---

## PART 8: TEST COVERAGE — 54 Tests

| Test File | Tests | Coverage |
|-----------|-------|----------|
| `test_time_utils.py` | 10 | Format, midnight, roundtrip, validation |
| `test_charger.py` | 10 | Creation, resolution, multi-charger, edge cases |
| `test_scheduler.py` | 34 | BusState (2), ChargingProfile (4), FullRecharge (5), PartialRecharge (2), StationProfile (1), Planner (3), SingleCharger (6), MultiCharger (3), Integration (7), Scoring (1) |

### Key Hardening Tests

| Test | What It Verifies |
|------|------------------|
| `test_planner_no_charger_knowledge` | Planner generates valid plans with zero Charger objects |
| `test_scheduler_delegates_charger_selection` | Scheduler never passes charge_minutes/charger_id to reserve() |
| `test_strategy_determines_charge_minutes` | Strategy resolves duration from its own charger config |
| `test_different_charge_durations` | MultiCharger: CH-B1=20min, CH-B2=40min, both handled |
| `test_reservation_derive_station_id` | `Reservation.create("CH-B1")` → station_id = "B" |
| `test_network_penalty_independent` | network_penalty ≠ total_wait (old bug gone) |
| `test_full_recharge_can_reach` | `policy.can_reach(BusState, dist, ChargingProfile)` |
| `test_can_reach_with_partial_charge` | PartialRechargePolicy via charging_profile argument |